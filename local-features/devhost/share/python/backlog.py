#!/usr/bin/env python3
"""The backlog's four small operations (`devhost-backlog`; `task backlog:*`): list, add, tick, amend.

Usage:
  backlog.py list [filter]                          the open items, one per line; a filter is a word the line holds
  backlog.py add <id> "<title>" [owner] ["<body>"]  append a well-formed item ending "Added <date>."
  backlog.py tick <id> ["<outcome>"]                [ ] to [x] and " Done <date>[: outcome]." at the end
  backlog.py amend <id> "<what changes>"            append an `amend-<id>` item; the item itself is never rewritten

The file is the backlog (`DEVHOST_RECORDS_DIR/TODO.md`, else `TODO.md` in the repository, `DEVHOST_BACKLOG`
when set) and nothing else: no operation takes a path. The way of working lets a back only add and tick;
a change to an existing item is a new `amend-<id>` item, so this tool has no edit and no delete. It
refuses (exit 2) a duplicate id, an id that is not lower-case kebab-case, an unknown id, an item already
ticked, and text with a line break or a bold marker. The write is atomic (a temporary file beside it, then
a rename); where the file is a mount that cannot be replaced, it is rewritten in place. New items go at
the end of the "Next" section's last sub-section, before "Decisions for the Operator" (the end of the file
when there is no such heading). Standard library only.
"""
from __future__ import annotations

import datetime
import errno
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from devhost_common import backlog_path, repo_root  # noqa: E402

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
ITEM_RE = re.compile(r"^- \[( |x)\] \*\*(\S+) ")
MAX_ID, MAX_TITLE, MAX_BODY, MAX_OWNER = 60, 200, 2000, 40
DECISIONS = "## Decisions for the Operator"


class Refused(Exception):
    pass


def today() -> str:
    return os.environ.get("DEVHOST_TODAY", "").strip() or datetime.date.today().isoformat()


def one_line(text: str, what: str, limit: int) -> str:
    text = text.strip()
    if not text:
        raise Refused(f"{what} is empty")
    if "\n" in text or "\r" in text:
        raise Refused(f"{what} has a line break; an item is one line")
    if "**" in text:
        raise Refused(f"{what} has a bold marker (**); the id and title are the only bold text of an item")
    if len(text) > limit:
        raise Refused(f"{what} is {len(text)} characters; at most {limit}")
    return text


def check_id(item: str) -> str:
    if len(item) > MAX_ID or not ID_RE.match(item):
        raise Refused(f"'{item}' is not an id: lower-case words joined by hyphens (a short descriptive slug, at most {MAX_ID} characters)")
    return item


def load(path: Path) -> list[str]:
    if not path.is_file():
        raise Refused(f"no backlog at {path}")
    return path.read_text(encoding="utf-8").split("\n")


def save(path: Path, lines: list[str]) -> None:
    data = "\n".join(lines)
    fd, tmp = tempfile.mkstemp(prefix=".backlog-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(data)
        try:
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        except OSError:
            pass
        os.replace(tmp, path)
    except OSError as err:
        # a file mount cannot be replaced: write it where it is
        if err.errno not in (errno.EBUSY, errno.EXDEV):
            raise
        path.write_text(data, encoding="utf-8", newline="\n")
        try:
            os.unlink(tmp)
        except OSError:
            pass
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def find(lines: list[str], item: str) -> int | None:
    for index, line in enumerate(lines):
        match = ITEM_RE.match(line)
        if match and match.group(2) == item:
            return index
    return None


def cmd_list(lines: list[str], args: list[str]) -> int:
    word = " ".join(args).lower()
    shown = 0
    for line in lines:
        match = ITEM_RE.match(line)
        if not match or match.group(1) != " ":
            continue
        if word and word not in line.lower():
            continue
        print(line)
        shown += 1
    if not shown:
        print("no open items" + (f" matching '{word}'" if word else ""))
    return 0


def insert_at(lines: list[str]) -> int:
    for index, line in enumerate(lines):
        if line.strip() == DECISIONS:
            at = index
            while at > 0 and not lines[at - 1].strip():
                at -= 1
            return at
    at = len(lines)
    while at > 0 and not lines[at - 1].strip():
        at -= 1
    return at


def add_item(lines: list[str], item: str, title: str, owner: str, body: str) -> None:
    check_id(item)
    if find(lines, item) is not None:
        raise Refused(f"the id '{item}' is in the backlog already (ids are never reused)")
    title = one_line(title, "the title", MAX_TITLE)
    owner = one_line(owner, "the owner", MAX_OWNER)
    text = f"- [ ] **{item} {title}** ({owner})."
    if body.strip():
        body = one_line(body, "the body", MAX_BODY)
        text += f" {body if body.endswith(('.', '!', '?')) else body + '.'}"
    text += f" Added {today()}."
    lines.insert(insert_at(lines), text)


def cmd_add(path: Path, lines: list[str], args: list[str]) -> int:
    if len(args) < 2 or len(args) > 4:
        raise Refused('usage: add <id> "<title>" [owner] ["<body>"]')
    item, title = args[0], args[1]
    owner = args[2] if len(args) > 2 else "host"
    body = args[3] if len(args) > 3 else ""
    add_item(lines, item, title, owner, body)
    save(path, lines)
    print(f"added {item}")
    return 0


def cmd_tick(path: Path, lines: list[str], args: list[str]) -> int:
    if not args or len(args) > 2:
        raise Refused('usage: tick <id> ["<outcome>"]')
    item = check_id(args[0])
    index = find(lines, item)
    if index is None:
        raise Refused(f"no item '{item}' in the backlog")
    if lines[index].startswith("- [x]"):
        raise Refused(f"'{item}' is ticked already")
    outcome = one_line(args[1], "the outcome", MAX_BODY) if len(args) > 1 else ""
    done = f" Done {today()}" + (f": {outcome.rstrip('.')}" if outcome else "") + "."
    lines[index] = "- [x]" + lines[index][5:].rstrip() + done
    save(path, lines)
    print(f"ticked {item}")
    return 0


def cmd_amend(path: Path, lines: list[str], args: list[str]) -> int:
    if len(args) != 2:
        raise Refused('usage: amend <id> "<what changes>"')
    item = check_id(args[0])
    if find(lines, item) is None:
        raise Refused(f"no item '{item}' in the backlog to amend")
    change = one_line(args[1], "the change", MAX_TITLE)
    new = f"amend-{item}"
    if len(new) > MAX_ID + 6:
        raise Refused("the amend id would be too long")
    title = f"Amend {item}: {change}"
    n = 1
    while find(lines, new) is not None:  # a second amend of one item
        n += 1
        new = f"amend-{item}-{n}"
    add_item(lines, new, title, "host", "")
    save(path, lines)
    print(f"added {new}")
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0 if argv else 2
    verb, args = argv[0], argv[1:]
    path = backlog_path(repo_root())
    try:
        lines = load(path)
        if verb == "list":
            return cmd_list(lines, args)
        if verb == "add":
            return cmd_add(path, lines, args)
        if verb == "tick":
            return cmd_tick(path, lines, args)
        if verb == "amend":
            return cmd_amend(path, lines, args)
        raise Refused(f"unknown operation '{verb}' (list, add, tick or amend)")
    except Refused as err:
        print(f"backlog: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
