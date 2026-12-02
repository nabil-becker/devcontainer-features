#!/usr/bin/env bash
# copilot-home: resolve Copilot's state directory for the remote user and make it usable: it exists,
# belongs to that user and is mode 700 (Copilot refuses a home writable by group or other, and fails
# its first session with "failed to register ownership for session ... Permission denied" when it
# cannot write there). Run by copilot-setup (post-create, `task copilot:setup`) and by the login-shell
# snippet /etc/profile.d/copilot-home.sh, so a builder that runs no Feature hook (Envbuilder) still
# gets a working copilot in the first terminal. Idempotent, never fatal, prints no secret.
#
#   copilot-home [--quiet] [--path] [--self] [--user <name>]
#
#   --path   print only the resolved COPILOT_HOME on stdout (for `export COPILOT_HOME=...`)
#   --quiet  no report lines (an actionable problem is still said on stderr)
#   --self   act only for the caller: as root, do nothing unless the Feature's user is root
#   --user   act for this user (root only); default: the caller, or, for root, the remote user
#            recorded at build (_REMOTE_USER, else _CONTAINER_USER), else the account with uid 1000
#
# Where the state lives, in order (F is the Feature path, /var/lib/devcontainer-features/copilot,
# which containerEnv names as COPILOT_HOME):
#   1. COPILOT_HOME set to another path (a repo's own choice): that path.
#   2. F is a symbolic link (an earlier run redirected it): F, and the folder it points to.
#   3. F is a mount (the Feature's named volume, or a bind mount a repo put there) and usable: F,
#      with ~/.copilot linked to it (a real ~/.copilot is copied in without overwriting, then kept
#      beside it as ~/.copilot.before-copilot-feature).
#   4. Otherwise (Envbuilder ignores Feature mounts, so F is a folder of the image or missing):
#      ~/.copilot. With root or passwordless sudo, F becomes a link to it, so every process that
#      reads containerEnv agrees; without, login shells export COPILOT_HOME=~/.copilot (the
#      profile.d snippet) and a one-line hint says how to make it hold for everything else.
# A mount that stays unusable (owned by someone else, no root to fix it) is said in one line with
# the command that fixes it, and login shells fall back to ~/.copilot meanwhile.
#
# Test seams: COPILOT_FEATURE_HOME replaces F; COPILOT_FEATURE_MOUNTED=yes|no replaces the mount
# check; COPILOT_FEATURE_OPTIONS replaces the options file install.sh writes.
set -u

F="${COPILOT_FEATURE_HOME:-/var/lib/devcontainer-features/copilot}"
options="${COPILOT_FEATURE_OPTIONS:-/usr/local/share/copilot-feature/options.env}"

quiet=0 want_path=0 self=0 user=""
while [ $# -gt 0 ]; do
  case "$1" in
    --quiet) quiet=1 ;;
    --path) want_path=1 ;;
    --self) self=1 ;;
    --user) user="${2:-}"; shift ;;
    *) echo "usage: copilot-home [--quiet] [--path] [--self] [--user <name>]" >&2; exit 0 ;;
  esac
  shift
done

say() { [ "$quiet" = 1 ] || [ "$want_path" = 1 ] || echo "copilot: $*"; }
warn() { echo "copilot: $*" >&2; }
note() { [ "$quiet" = 1 ] || warn "$@"; } # a degraded but working state: said by copilot-setup, not by every shell
done_with() { # <path> [report]: the resolved path, printed for --path
  [ "$want_path" = 1 ] && printf '%s\n' "$1"
  exit 0
}

me_uid="$(id -u)"
as_root() { # a command as root: directly, or through passwordless sudo
  if [ "$me_uid" -eq 0 ]; then "$@"
  elif command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then sudo -n "$@"
  else return 1
  fi
}
can_root() { [ "$me_uid" -eq 0 ] || { command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; }; }

# ------------------------------------------------------------ the user ----
built_user=""
if [ -r "$options" ]; then
  built_user="$(sed -n 's/^REMOTE_USER=//p' "$options" | head -n 1)"
  built_user="${built_user#\'}"; built_user="${built_user%\'}"
fi
if [ "$me_uid" -ne 0 ]; then
  user="$(id -un)" # a non-root caller acts for itself only
elif [ -z "$user" ]; then
  user="$built_user"
  [ -n "$user" ] || user="$(getent passwd 1000 2>/dev/null | cut -d: -f1)"
  [ -n "$user" ] || user=root
  if [ "$self" = 1 ] && [ "$user" != root ]; then exit 0; fi # root's own shell: not the Feature's user
fi
entry="$(getent passwd "$user" 2>/dev/null || true)"
if [ -z "$entry" ]; then
  warn "user '$user' does not exist here; COPILOT_HOME left as it is"
  done_with "${COPILOT_HOME:-$F}"
fi
uid="$(printf '%s' "$entry" | cut -d: -f3)"
gid="$(printf '%s' "$entry" | cut -d: -f4)"
home="$(printf '%s' "$entry" | cut -d: -f6)"
[ "$me_uid" -eq "$uid" ] && home="${HOME:-$home}"
H="$home/.copilot"

# ------------------------------------------------------------- helpers ----
is_mounted() { # <dir>: a mount point (volume or bind), not a folder of the image
  case "${COPILOT_FEATURE_MOUNTED:-}" in yes) return 0 ;; no) return 1 ;; esac
  [ -d "$1" ] && [ ! -L "$1" ] || return 1
  if command -v mountpoint >/dev/null 2>&1 && mountpoint -q "$1" 2>/dev/null; then return 0; fi
  if command -v findmnt >/dev/null 2>&1 && [ "$(findmnt -no TARGET --target "$1" 2>/dev/null | head -n 1)" = "$1" ]; then return 0; fi
  [ "$(stat -c %d "$1" 2>/dev/null)" != "$(stat -c %d "$(dirname "$1")" 2>/dev/null)" ]
}

usable() { # <dir>: the user can keep state in it (checked as the user, or by owner and mode for root)
  [ -d "$1" ] || return 1
  if [ "$me_uid" -eq "$uid" ]; then [ -w "$1" ] && [ -x "$1" ]
  else [ "$(stat -L -c %u "$1" 2>/dev/null)" = "$uid" ] && [ $((0$(stat -L -c %a "$1") & 0700)) -eq $((0700)) ]
  fi
}

prepare() { # <dir>: exists, the user's, mode 700; never creates a missing home folder
  local d="$1" parent
  parent="$(dirname "$d")"
  if [ ! -d "$d" ]; then
    if [ "$parent" = "$home" ] && [ ! -d "$home" ]; then return 1; fi
    if [ "$me_uid" -eq "$uid" ]; then mkdir -p "$d" 2>/dev/null || as_root mkdir -p "$d" 2>/dev/null || return 1
    else as_root mkdir -p "$d" 2>/dev/null || return 1
    fi
  fi
  # Only the top level is checked, so a large folder is not walked on every start; -R because the
  # contents of a volume or bind mount come with the same foreign owner.
  if [ "$(stat -L -c %u "$d" 2>/dev/null)" != "$uid" ]; then
    as_root chown -R "$uid:$gid" "$d" 2>/dev/null || true
  fi
  if [ "$(stat -L -c %a "$d" 2>/dev/null)" != 700 ]; then
    chmod 700 "$d" 2>/dev/null || as_root chmod 700 "$d" 2>/dev/null || true
  fi
  usable "$d"
}

as_user_link() { # <target> <link>: a symbolic link owned by the user
  ln -s "$1" "$2" 2>/dev/null || as_root ln -s "$1" "$2" 2>/dev/null || return 1
  [ "$me_uid" -eq "$uid" ] || as_root chown -h "$uid:$gid" "$2" 2>/dev/null || true
}

copy_in() { # <from> <to>: what Copilot already wrote, without overwriting anything, then the user's
  [ -d "$1" ] && [ -n "$(ls -A "$1" 2>/dev/null)" ] || return 0
  cp -a -n "$1/." "$2/" 2>/dev/null || as_root cp -a -n "$1/." "$2/" 2>/dev/null || return 1
  # cp -a gives the target the source folder's own mode and owner: put back the user's and 700.
  chmod 700 "$2" 2>/dev/null || as_root chmod 700 "$2" 2>/dev/null || true
  [ "$me_uid" -eq "$uid" ] && [ -z "$(find "$2" ! -user "$uid" -print -quit 2>/dev/null)" ] && return 0
  as_root chown -R "$uid:$gid" "$2" 2>/dev/null || true
}

link_home() { # ~/.copilot -> F, so tools that look there find the same state
  if [ -L "$H" ]; then
    [ "$(readlink -f "$H")" = "$(readlink -f "$F")" ] || say "$H links elsewhere ($(readlink "$H")); left as it is, COPILOT_HOME wins"
    return 0
  fi
  if [ -d "$H" ]; then
    if [ -n "$(ls -A "$H" 2>/dev/null)" ]; then
      local aside="$H.before-copilot-feature"
      [ -e "$aside" ] && { say "$H is a folder and $aside exists; left as it is, COPILOT_HOME wins"; return 0; }
      copy_in "$H" "$F" || { say "could not copy $H into $F; left as it is"; return 0; }
      mv "$H" "$aside" 2>/dev/null || as_root mv "$H" "$aside" 2>/dev/null || return 0
      say "copied $H into $F (nothing overwritten); the old folder is $aside"
    else
      rmdir "$H" 2>/dev/null || as_root rmdir "$H" 2>/dev/null || return 0
    fi
  fi
  [ -d "$home" ] || return 0
  as_user_link "$F" "$H" && say "$H links to $F"
}

report() { # <dir>: the one line copilot-setup has always printed, plus the volume advice
  local d="$1" src fstype backing
  src="$(findmnt -no SOURCE --target "$d" 2>/dev/null || true)"
  fstype="$(findmnt -no FSTYPE --target "$d" 2>/dev/null || true)"
  case "$fstype" in overlay | "") backing=image ;; *) case "$src" in *"/volumes/"*) backing=volume ;; *) backing=bind ;; esac ;; esac
  if usable "$d"; then say "$d ($backing, writable)"; else say "$d ($backing, NOT writable by $user)"; fi
  case "$backing" in
    volume) say "a named volume is deleted by a container-engine storage reset; for the host disk, bind-mount the same target in devcontainer.json (see the Feature README)." ;;
  esac
}

# ----------------------------------------------------------- resolution ----
cur="${COPILOT_HOME:-}"

# 1. A repo's own COPILOT_HOME (and the fallback a login shell exported earlier) is kept as given,
#    unless it is the fallback and the Feature path has since become usable.
if [ -n "$cur" ] && [ "$cur" != "$F" ] && { [ "$cur" != "$H" ] || ! usable "$F"; }; then
  if prepare "$cur"; then report "$cur"
  else warn "$cur (COPILOT_HOME) is not usable by $user; run: sudo mkdir -p '$cur' && sudo chown -R $user '$cur' && chmod 700 '$cur'"
  fi
  done_with "$cur"
fi

# 2. F already redirected to the user's home by an earlier run.
if [ -L "$F" ]; then
  t="$(readlink -f "$F")"
  if prepare "$t"; then
    report "$t"
    say "COPILOT_HOME ($F) links to $t"
    done_with "$F"
  fi
  warn "$F links to $t, which is not usable by $user; run: sudo chown -R $user '$t' && chmod 700 '$t'"
  done_with "$F"
fi

# 3. The Feature's volume (or a repo's bind mount on the same target).
if is_mounted "$F"; then
  if prepare "$F"; then
    report "$F"
    link_home
    done_with "$F"
  fi
  owner="$(stat -c %U "$F" 2>/dev/null || echo '?')"
  warn "$F (COPILOT_HOME, a mount) is owned by $owner and $user cannot fix it; run: sudo chown -R $user '$F' && sudo chmod 700 '$F' (or rebuild); login shells use $H meanwhile"
  prepare "$H" || true
  done_with "$H"
fi

# 4. No mount: the image folder, or nothing (Envbuilder). The state goes to ~/.copilot.
if ! prepare "$H"; then
  if usable "$F"; then report "$F"; say "$H could not be made; Copilot keeps its state in the image folder $F, lost at the next rebuild"; done_with "$F"; fi
  warn "neither $F nor $H is usable by $user (is $home missing?); run: sudo mkdir -p '$F' && sudo chown $user '$F' && sudo chmod 700 '$F'"
  done_with "$F"
fi
if can_root; then
  # Only a folder of the image is removed (is_mounted said no), and only after its content is safe.
  if [ -d "$F" ] && copy_in "$F" "$H"; then as_root rm -rf "$F" 2>/dev/null || true; fi
  as_root mkdir -p "$(dirname "$F")" 2>/dev/null || true
  if [ ! -e "$F" ] && as_root ln -s "$H" "$F" 2>/dev/null; then
    report "$H"
    say "COPILOT_HOME ($F) links to $H: $F is not a mount here (Envbuilder ignores Feature mounts), so the state is kept in the home folder"
    done_with "$F"
  fi
fi
copy_in "$F" "$H" || true
report "$H"
note "$F is not a mount and cannot be redirected without root; login shells use COPILOT_HOME=$H. For every other process, set \"COPILOT_HOME\": \"$H\" in the repo's remoteEnv, or mount a volume at $F"
done_with "$H"
