"""An agent's opening message: the approved start (facilitator 0.9.8, ADR 0096).

An agent's `say` with no message received to derive from (or whose turn is older than TURN_HOURS) used to be refused: every chain
begins with a person. It now becomes a **draft** kept in this node's own state (never the replicated record), under a **token**
the facilitator computes: SHA-256 over a canonical encoding of the exact draft (the node, the agent, the conversation, the
targets, the mentions, the text). The agent is told to show the text to its person, who runs `facilitator approve <token>` in a
terminal. Approving recomputes the hash from the stored draft and refuses it when they differ; then a person-signed hop-0 message
(in a conversation of the person and the agent, this node only) records the approval, and the agent's message is written at hop 1
with `refs` to it: the shape a relay has always had, so `verify` and every receiving node see an ordinary chain rooted in a
person.

    starts/drafts/<sha256>.json   one draft per file (mode 600), named by the hash it had when it was made
    starts/rate/<handle>.json     when the agent last opened a conversation on its own (the breadth limit, start_rate)

A draft's token is `s-` and the first SHOWN hex digits of its hash; approve and deny take any prefix of at least MIN_TOKEN digits
that names one draft."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

PREFIX = "s-"
SHOWN = 16                   # hex digits of the hash a token shows (64 bits: unambiguous among one node's drafts)
MIN_TOKEN = 12
DRAFT_HOURS = 24             # a draft nobody approves is dropped after this long
TURN_HOURS = 24              # a received message lets an agent open conversations for this long; after it, say drafts
MAX_DRAFTS = 20              # drafts one agent may have waiting at once
RATE_WINDOW = 3600           # start_rate counts openings in this window (an hour)
TOKEN_RE = re.compile(r"s-[0-9a-f]{%d,64}" % MIN_TOKEN)
START_MODES = ("approve", "auto")
FIELDS = ("v", "node", "agent", "conversation", "to", "mentions", "text")


class StartError(RuntimeError):
    pass


def canonical(d: dict) -> bytes:
    """The exact bytes the token hashes: every field that ends up in the agent's message or decides where it goes, and nothing
    else (no time, no approver), so the same draft always has the same token and any change to it gives another."""
    body = {"v": 1, "node": d["node"], "agent": d["agent"], "conversation": d["conversation"],
            "to": list(d["to"]), "mentions": list(d["mentions"]), "text": d["text"]}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(d: dict) -> str:
    return hashlib.sha256(canonical(d)).hexdigest()


def token(h: str) -> str:
    return PREFIX + h[:SHOWN]


def is_token(text: str) -> bool:
    return bool(TOKEN_RE.fullmatch(text or ""))


class Drafts:
    """The drafts and the opening log of one node (its state folder)."""

    def __init__(self, state):
        self.state = state
        self.dir = Path(state.home) / "starts" / "drafts"
        self.rate = Path(state.home) / "starts" / "rate"

    # ------------------------------------------------------------ drafts

    def put(self, d: dict) -> tuple[str, dict, bool]:
        """(hash, the stored draft, whether it is new). The same draft again is the same file: its token is not renewed."""
        h = digest(d)
        p = self.dir / f"{h}.json"
        with self.state.lock("starts"):
            try:
                return h, json.loads(p.read_text()), False
            except (OSError, ValueError):
                pass
            mine = [x for x in self.all(prune=False) if x[1].get("agent") == d["agent"]]
            if len(mine) >= MAX_DRAFTS:
                raise StartError(f"@{d['agent']} has {len(mine)} opening messages waiting for a person already (at most "
                                 f"{MAX_DRAFTS}); a person approves or denies them (facilitator mail lists them) before another")
            self.state.write_private(p, json.dumps(d, sort_keys=True, ensure_ascii=False) + "\n")
            os.chmod(self.dir, 0o700)
        return h, d, True

    def all(self, prune: bool = True, now: float | None = None) -> list[tuple[str, dict]]:
        """(hash, draft) of every draft, oldest first; with `prune`, an expired one is removed (and not listed)."""
        out = []
        now = now or time.time()
        try:
            names = sorted(os.listdir(self.dir))
        except OSError:
            return out
        for n in names:
            if not n.endswith(".json"):
                continue
            p = self.dir / n
            try:
                d = json.loads(p.read_text())
            except (OSError, ValueError):
                continue
            if prune and d.get("expires", 0) <= now:
                try:
                    p.unlink()
                except OSError:
                    pass
                continue
            out.append((n[:-5], d))
        out.sort(key=lambda x: x[1].get("created", 0))
        return out

    def find(self, tok: str) -> list[tuple[str, dict]]:
        """The drafts (expired ones too) whose hash begins with the token's digits."""
        want = tok[len(PREFIX):] if tok.startswith(PREFIX) else tok
        return [(h, d) for h, d in self.all(prune=False) if h.startswith(want)]

    def drop(self, h: str) -> None:
        try:
            (self.dir / f"{h}.json").unlink()
        except OSError:
            pass

    def stamp(self) -> int:
        try:
            return self.dir.stat().st_mtime_ns
        except OSError:
            return 0

    # ------------------------------------------------------------ the breadth limit

    def _times(self, agent: str, now: float) -> list[float]:
        try:
            t = json.loads((self.rate / f"{agent}.json").read_text())
        except (OSError, ValueError):
            return []
        return [x for x in t if isinstance(x, (int, float)) and now - x < RATE_WINDOW]

    def opened(self, agent: str, now: float | None = None) -> int:
        """How many conversations the agent opened on its own in the last RATE_WINDOW seconds."""
        return len(self._times(agent, now or time.time()))

    def note_opened(self, agent: str, now: float | None = None) -> None:
        now = now or time.time()
        with self.state.lock(f"start-rate-{agent}"):
            t = self._times(agent, now) + [now]
            self.state.write_private(self.rate / f"{agent}.json", json.dumps(t) + "\n")
