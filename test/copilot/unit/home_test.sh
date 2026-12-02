#!/usr/bin/env bash
# Docker-free tests of the copilot Feature's copilot-home (src/copilot/copilot-home.sh), run as the
# calling user over temp folders, with a fake sudo that either runs the command or refuses
# (FAKE_SUDO=deny), and the mount check replaced by COPILOT_FEATURE_MOUNTED:
#   a mounted Feature folder: kept, mode 700, ~/.copilot linked to it; a real ~/.copilot copied in
#     without overwriting and kept aside; an existing link elsewhere left alone
#   no mount, root available (Envbuilder with sudo): ~/.copilot made 700, what the image folder held
#     copied there, the Feature path replaced by a link to it, the same on a second run
#   no mount, no root: ~/.copilot as the path, the hint on stderr only without --quiet
#   a COPILOT_HOME of the repo's own: made and kept; the fallback given up once the Feature path works
#   a foreign-owned mount (simulated: not writable and no root): one actionable line, ~/.copilot meanwhile
#   no token or other secret in any output
# Part of `task lint` (`task test:copilot-unit`). HOME_SH points the test at another copy.
set -u

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../../.." && pwd)"
home_sh="${HOME_SH:-$root/src/copilot/copilot-home.sh}"

T="$(mktemp -d)"
trap 'chmod -R u+rwx "$T" 2>/dev/null; rm -rf "$T"' EXIT
T="$(cd "$T" && pwd -P)"

pass=0 fail=0
check() { if [ "$2" = "$3" ]; then pass=$((pass + 1)); echo "ok   - $1"; else fail=$((fail + 1)); echo "FAIL - $1 (expected '$2', got '$3')"; fi; }
contains() { case "$2" in *"$3"*) pass=$((pass + 1)); echo "ok   - $1" ;; *) fail=$((fail + 1)); echo "FAIL - $1 (no '$3' in '$2')" ;; esac; }
lacks() { case "$2" in *"$3"*) fail=$((fail + 1)); echo "FAIL - $1 ('$3' found in '$2')" ;; *) pass=$((pass + 1)); echo "ok   - $1" ;; esac; }

mkdir -p "$T/bin"
cp "$home_sh" "$T/bin/copilot-home"; chmod +x "$T/bin/copilot-home"
cat > "$T/bin/sudo" <<'FAKE'
#!/usr/bin/env bash
[ "${FAKE_SUDO:-allow}" = deny ] && exit 1
[ "${1:-}" = -n ] && shift
exec "$@"
FAKE
chmod +x "$T/bin/sudo"
export PATH="$T/bin:$PATH" COPILOT_FEATURE_OPTIONS="$T/none.env" GH_TOKEN=ghp_secretvalue

fresh() { # a new case: a home and a parent for the Feature folder
  C="$T/$1"; mkdir -p "$C/home" "$C/var"
  export HOME="$C/home" COPILOT_FEATURE_HOME="$C/var/copilot" COPILOT_HOME="$C/var/copilot"
  F="$C/var/copilot"
}
run() { copilot-home "$@" 2>"$C/err"; }
mode() { stat -c %a "$1"; }

# ---- a mounted Feature folder ----
fresh mounted; mkdir -p "$F"; chmod 755 "$F"
out="$(COPILOT_FEATURE_MOUNTED=yes run)"
check "mounted: the folder is mode 700" 700 "$(mode "$F")"
contains "mounted: reported writable" "$out" "copilot: $F ("
contains "mounted: reported writable (state)" "$out" ", writable)"
check "mounted: ~/.copilot links to it" "$F" "$(readlink "$HOME/.copilot")"
check "mounted: --path prints the Feature path" "$F" "$(COPILOT_FEATURE_MOUNTED=yes run --path)"
out2="$(COPILOT_FEATURE_MOUNTED=yes run)"
lacks "mounted: a second run links nothing again" "$out2" "links to $F"
lacks "mounted: no token in the output" "$out$out2" secretvalue

fresh mounted-home; mkdir -p "$F" "$HOME/.copilot"; echo old > "$HOME/.copilot/config.json"; echo keep > "$HOME/.copilot/session"; echo vol > "$F/session"
out="$(COPILOT_FEATURE_MOUNTED=yes run)"
check "a real ~/.copilot: its file copied in" old "$(cat "$F/config.json")"
check "a real ~/.copilot: nothing in the volume overwritten" vol "$(cat "$F/session")"
check "a real ~/.copilot: kept aside" keep "$(cat "$HOME/.copilot.before-copilot-feature/session")"
check "a real ~/.copilot: replaced by the link" "$F" "$(readlink "$HOME/.copilot")"
contains "a real ~/.copilot: said" "$out" "copied $HOME/.copilot into $F"

fresh mounted-other; mkdir -p "$F" "$C/elsewhere"; ln -s "$C/elsewhere" "$HOME/.copilot"
out="$(COPILOT_FEATURE_MOUNTED=yes run)"
check "a ~/.copilot link elsewhere is left alone" "$C/elsewhere" "$(readlink "$HOME/.copilot")"
contains "a ~/.copilot link elsewhere is said" "$out" "links elsewhere"

# ---- no mount, root available (Envbuilder with sudo) ----
fresh redirect; mkdir -p "$F"; echo image > "$F/mcp-config.json"
out="$(COPILOT_FEATURE_MOUNTED=no run)"
check "no mount + root: the Feature path is a link" "$HOME/.copilot" "$(readlink "$F")"
check "no mount + root: ~/.copilot is a real folder, mode 700" "700" "$(test -d "$HOME/.copilot" && ! test -L "$HOME/.copilot" && mode "$HOME/.copilot")"
check "no mount + root: what the image folder held is kept" image "$(cat "$HOME/.copilot/mcp-config.json")"
contains "no mount + root: said" "$out" "links to $HOME/.copilot"
check "no mount + root: --path is the Feature path (containerEnv agrees)" "$F" "$(COPILOT_FEATURE_MOUNTED=no run --path)"
out="$(COPILOT_FEATURE_MOUNTED=no run)"
check "no mount + root: a second run keeps the link" "$HOME/.copilot" "$(readlink "$F")"
check "no mount + root: no nested link inside ~/.copilot" "" "$(find "$HOME/.copilot" -type l)"

fresh redirect-missing; rmdir "$C/var"
COPILOT_FEATURE_MOUNTED=no run >/dev/null
check "no mount + root, nothing at the Feature path: the link and its parent made" "$HOME/.copilot" "$(readlink "$F")"

# ---- no mount, no root (Envbuilder without sudo) ----
fresh noroot
p="$(FAKE_SUDO=deny COPILOT_FEATURE_MOUNTED=no run --path --quiet)"
check "no mount, no root: --path is ~/.copilot" "$HOME/.copilot" "$p"
check "no mount, no root: ~/.copilot mode 700" 700 "$(mode "$HOME/.copilot")"
check "no mount, no root: --quiet says nothing" "" "$(cat "$C/err")"
check "no mount, no root: the Feature path not created" no "$(test -e "$F" && echo yes || echo no)"
FAKE_SUDO=deny COPILOT_FEATURE_MOUNTED=no run >/dev/null
contains "no mount, no root: the hint without --quiet names remoteEnv" "$(cat "$C/err")" '"COPILOT_HOME": "'"$HOME/.copilot"'"'

fresh noroot-image; mkdir -p "$F"; echo image > "$F/config.json"
FAKE_SUDO=deny COPILOT_FEATURE_MOUNTED=no run --quiet >/dev/null
check "no mount, no root: a user-owned image folder's content copied to ~/.copilot" image "$(cat "$HOME/.copilot/config.json")"

# ---- COPILOT_HOME of the repo's own, and the shell fallback ----
fresh override; export COPILOT_HOME="$C/mine/cfg"
out="$(run)"; p="$(run --path)"
check "override: --path is the repo's path" "$C/mine/cfg" "$p"
check "override: made mode 700" 700 "$(mode "$C/mine/cfg")"
contains "override: reported" "$out" "copilot: $C/mine/cfg ("
check "override: ~/.copilot not touched" no "$(test -e "$HOME/.copilot" && echo yes || echo no)"

fresh fallback-gone; mkdir -p "$F" "$HOME/.copilot"; export COPILOT_HOME="$HOME/.copilot"
check "the shell fallback is given up once the Feature mount works" "$F" "$(COPILOT_FEATURE_MOUNTED=yes run --path)"

# ---- a mount the user cannot use (no root to fix it) ----
fresh foreign; mkdir -p "$F"; chmod 500 "$F"
# The owner could chmod its own folder; a foreign owner is simulated by a chmod that fails.
cat > "$T/bin/chmod" <<'FAKE'
#!/usr/bin/env bash
for a in "$@"; do [ "$a" = "$COPILOT_FEATURE_HOME" ] && exit 1; done
exec /bin/chmod "$@"
FAKE
chmod +x "$T/bin/chmod"
p="$(FAKE_SUDO=deny COPILOT_FEATURE_MOUNTED=yes run --path --quiet)"
rm -f "$T/bin/chmod"
check "unusable mount: login shells use ~/.copilot" "$HOME/.copilot" "$p"
contains "unusable mount: one actionable line, even with --quiet" "$(cat "$C/err")" "sudo chown -R $(id -un) '$F'"
check "unusable mount: exactly one line" 1 "$(wc -l < "$C/err")"

# ---- never fatal ----
fresh usage
copilot-home --bogus >/dev/null 2>&1; check "a wrong call exits 0" 0 "$?"

echo "copilot-home: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
