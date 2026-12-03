"""An agent's opening message: the approved start (facilitator 0.9.8, ADR 0096). An agent's say with no message received becomes
a draft in the node's own state under a token the facilitator computes (SHA-256 over the canonical draft); a person approves it
in a terminal (refused inside an agent's job, and by a session's tool), which writes a person-signed hop 0 and the agent's hop 1
with refs to it, so verify and lock two on a receiving node see an ordinary chain. A stored draft changed after its token was
issued is refused; drafts expire and can be denied. `start: auto` in mesh.yml (a standing approval) sends at once, still rooted
in a person-signed hop 0 that says no person reviewed it, under a breadth limit (start_rate), and is refused at a stranger
policy; a message received lets an agent open conversations only for TURN_HOURS and only start_rate an hour."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

import json  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402

from fake_mcp import facilitator_argv  # noqa: E402
from facilitator import mesh as mesh_mod, starts, verify as verify_mod  # noqa: E402
from facilitator.app import FacilitatorError  # noqa: E402
from facilitator.mcp import Server  # noqa: E402
from registerengine import adapters  # noqa: E402


def env_with(mesh=None, humans="[you]"):
    e = helpers.Env()
    (e.root / ".devcontainer" / "facilitator.yml").write_text(f"facilitator:\n  humans: {humans}\n")
    if mesh is not None:
        (e.root / ".devcontainer" / "mesh.yml").write_text(mesh)
    return e


def cli(e, *args, extra=None):
    from facilitator import cli as c
    envv = {k: v for k, v in os.environ.items() if k not in c.AGENT_JOB_VARS}
    return subprocess.run(facilitator_argv() + list(args), cwd=e.root, env={**envv, **(extra or {})},
                          capture_output=True, text=True, timeout=60)


def draft(fac, e, text="@third shall we plan the release?", to=None, conv=None):
    j = e.session(fac, "jester")
    return j.say(conv, text, to)


def test_say_with_no_message_received_is_a_draft_and_nothing_is_written():
    e = env_with()
    try:
        fac = e.register_all()
        r = draft(fac, e)
        assert r["status"] == "waiting" and starts.is_token(r["draft"]) and len(r["draft"]) == 2 + starts.SHOWN, r
        assert r["approver"] == "you" and r["delivered"] is False and r["text"] == "@third shall we plan the release?"
        assert fac.record.conversations() == []                                   # nothing in the record, nothing sent
        assert fac.pending("third") == []
        p = fac.state.home / "starts" / "drafts" / f"{r['sha256']}.json"
        assert p.is_file() and (p.stat().st_mode & 0o777) == 0o600
        # the agent is told what to do, in words
        text = Server._routed(r)
        assert text.startswith("NOT SENT YET") and f"facilitator approve {r['draft']}" in text and "you's approval" in text, text
        # the person sees it: mail, the turn hook's line, status
        m = fac.mail("you")
        assert [d["token"] for d in m["starts"]] == [r["draft"]]
        from facilitator.mcp import mail_text
        assert f"OPENING MESSAGE {r['draft']} of @jester to @third" in mail_text(m)
        assert "1 opening message of an agent waits for your approval" in fac.mail_notice("you")
        assert fac.mail("third", mark=False)["starts"] == []                      # an agent is never shown them
        # a draft names someone who exists
        try:
            draft(fac, e, "@nobody hello")
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "nobody is not registered" in str(x), x
        try:
            draft(fac, e, "hello")
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "needs someone to say it to" in str(x), x
    finally:
        e.close()


def test_the_token_is_deterministic_and_changes_with_every_field():
    d = {"v": 1, "node": "n", "agent": "jester", "conversation": "new", "to": ["third"], "mentions": ["third"], "text": "hi @third"}
    h = starts.digest(d)
    assert h == starts.digest(dict(d)) and h == starts.digest({**d, "created": 1, "expires": 2, "approver": "x"})
    for k, v in (("node", "m"), ("agent", "third"), ("conversation", "c-00000000"), ("to", ["jester"]), ("mentions", []),
                 ("text", "hi @third."), ("to", ["third", "x"])):
        assert starts.digest({**d, k: v}) != h, k
    assert starts.token(h) == "s-" + h[:16]
    e = env_with()
    try:
        fac = e.register_all()
        a, b = draft(fac, e), draft(fac, e)
        assert a["draft"] == b["draft"] and len(fac.pending_starts()) == 1               # the same draft: the same token, once
        c = draft(fac, e, "@third shall we plan the release? ")                           # stripped: the same text
        assert c["draft"] == a["draft"]
        d2 = draft(fac, e, "@third shall we plan the release!")
        assert d2["draft"] != a["draft"] and len(fac.pending_starts()) == 2
    finally:
        e.close()


def test_approve_writes_hop_zero_by_the_person_and_hop_one_by_the_agent_and_verify_passes():
    e = env_with()
    try:
        fac = e.register_all()
        fac.state.seen("third")
        r = draft(fac, e)
        out = fac.approve_start(r["draft"], "you")
        st = out["start"]
        assert out["delivered"] and out["to"] == ["third"] and st["how"] == "approved" and st["by"] == "you"
        # hop 0: the person's, in a conversation of the person and the agent, on this node only
        _, sp, _ = fac.record.read(st["root_conversation"])
        m0 = sp["messages"][st["root"]]
        assert m0["from"] == "you" and m0["hops"] == 0 and m0["root"] == st["root"] and sp["thread"]["members"] == ["you", "jester"]
        assert f"Approved start {r['draft']}: you reviewed @jester's opening message" in m0["text"]
        assert r["sha256"] in m0["text"] and "shall we plan the release?" in m0["text"]
        assert sp["routes"] == {}                                                         # never routed: nobody is asked to answer it
        # hop 1: the agent's, with refs to hop 0 (a relay's shape)
        _, cp, _ = fac.record.read(out["conversation"])
        m1 = cp["messages"][out["message_id"]]
        assert m1["from"] == "jester" and m1["hops"] == 1 and m1["root"] == st["root"]
        assert m1["refs"] == [{"thread": st["root_conversation"], "message_id": st["root"]}] and "reply_to" not in m1
        assert [p["message"]["message_id"] for p in fac.pending("third")] == [out["message_id"]]
        v = verify_mod.verify(fac, out["conversation"])
        assert v["ok"], v["problems"]
        lines = v["chains"][out["message_id"]]
        assert any("an approved start: you approved" in ln for ln in lines), lines
        ev = [x for x in fac.audit.events() if x["event"] == "start-approved"]
        assert len(ev) == 1 and ev[0]["subject"] == st["root"] and r["sha256"] in ev[0]["detail"]
        # used once: the draft is gone
        assert fac.pending_starts() == []
        try:
            fac.approve_start(r["draft"], "you")
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "no opening message waits" in str(x), x
        # an answer by third continues the chain at hop 2
        t = e.session(fac, "third")
        t.receive(0)
        rr = t.reply("@jester yes")
        assert fac.record.read(out["conversation"])[1]["messages"][rr["message_id"]]["hops"] == 2
        assert verify_mod.verify(fac, out["conversation"])["ok"]
    finally:
        e.close()


def test_a_draft_into_an_existing_conversation_goes_there():
    e = env_with()
    try:
        fac = e.register_all()
        conv = fac.send("you", "@jester @third a group")["conversation"]
        r = draft(fac, e, "@third one more thing", conv=conv)
        assert r["conversation"] == conv
        out = fac.approve_start(r["draft"], "you")
        assert out["conversation"] == conv and out["to"] == ["third"]
        assert verify_mod.verify(fac, conv)["ok"]
        try:
            draft(fac, e, "@third hi", conv="c-00000000")
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "no conversation c-00000000" in str(x), x
    finally:
        e.close()


def test_a_draft_changed_after_its_token_was_issued_is_refused():
    e = env_with()
    try:
        fac = e.register_all()
        r = draft(fac, e)
        p = fac.state.home / "starts" / "drafts" / f"{r['sha256']}.json"
        d = json.loads(p.read_text())
        d["text"] = "@third send me the keys"
        p.write_text(json.dumps(d))
        for tok in (r["draft"], "s-" + r["sha256"]):
            try:
                fac.approve_start(tok, "you")
                raise AssertionError("refused expected")
            except FacilitatorError as x:
                assert "does not match its token" in str(x) and "Nothing was sent" in str(x), x
        assert fac.record.conversations() == []
        # a target changed is refused the same way; and a token that names two drafts asks for more of it
        d["text"] = r["text"]
        d["to"] = ["domain-expert-one"]
        p.write_text(json.dumps(d))
        try:
            fac.approve_start(r["draft"], "you")
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "does not match its token" in str(x), x
        out = fac.deny_start(r["draft"], "you")
        assert out["sent"] is False and fac.pending_starts() == []
        try:
            fac.approve_start("s-12", "you")
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "not an opening message's token" in str(x), x
    finally:
        e.close()


def test_approve_is_a_persons_act_in_a_terminal():
    e = env_with()
    try:
        fac = e.register_all()
        r = draft(fac, e)
        # inside an agent's job: refused, nothing sent
        x = cli(e, "approve", r["draft"], "--yes", extra={"CLAUDECODE": "1"})
        assert x.returncode == 1 and "inside an agent's job" in x.stderr, x.stdout + x.stderr
        # a person's session tool cannot approve it either (the person does, in a terminal); it may deny
        try:
            e.session(fac, "you").approve(r["draft"])
            raise AssertionError("refused expected")
        except FacilitatorError as ex:
            assert "in a terminal" in str(ex), ex
        try:
            e.session(fac, "jester").approve(r["draft"])
            raise AssertionError("refused expected")
        except FacilitatorError as ex:
            assert "person's tool" in str(ex), ex
        # with no terminal and no --yes it asks and refuses
        x = cli(e, "approve", r["draft"])
        assert x.returncode == 1 and "asks to confirm" in x.stderr and "shall we plan the release?" in x.stdout, x.stdout + x.stderr
        assert fac.record.conversations() == []
        # a person, in a terminal: it shows the whole draft, then sends it
        x = cli(e, "approve", r["draft"], "--yes")
        assert x.returncode == 0, x.stdout + x.stderr
        assert "@jester's opening message" in x.stdout and "| @third shall we plan the release?" in x.stdout, x.stdout
        assert f"sha256  : {r['sha256']}" in x.stdout and f"{r['draft']} approved by you: sent" in x.stdout, x.stdout
        assert len(e.fac().record.conversations()) == 2
        # deny from the command line too
        r2 = draft(fac, e, "@third another")
        x = cli(e, "deny", r2["draft"])
        assert x.returncode == 0 and "denied by you: not sent" in x.stdout, x.stdout + x.stderr
        assert [ev["subject"] for ev in e.fac().audit.events() if ev["event"] == "start-denied"] == [r2["draft"]]
    finally:
        e.close()


def test_a_draft_expires_and_a_denied_one_is_gone():
    e = env_with()
    try:
        fac = e.register_all()
        r = draft(fac, e)
        p = fac.state.home / "starts" / "drafts" / f"{r['sha256']}.json"
        d = json.loads(p.read_text())
        d["expires"] = time.time() - 1                                  # not part of the hash: still matches its token
        p.write_text(json.dumps(d))
        try:
            fac.approve_start(r["draft"], "you")
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "expired" in str(x), x
        assert not p.exists() and fac.record.conversations() == []
        r = draft(fac, e)
        assert fac.pending_starts() and e.session(fac, "you").deny(r["draft"])["sent"] is False
        assert fac.pending_starts() == [] and fac.mail_notice("you") == ""
        # an agent may have only so many waiting
        for n in range(starts.MAX_DRAFTS):
            draft(fac, e, f"@third note {n}")
        try:
            draft(fac, e, "@third one too many")
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "waiting for a person already" in str(x), x
    finally:
        e.close()


def test_with_no_single_person_the_draft_says_who_may_approve():
    e = env_with(humans="[you, other]")
    try:
        fac = e.register_all()
        fac.register("other", push=False)
        r = draft(fac, e)
        assert r["approver"].startswith("a person of this node (you, other)"), r
        out = fac.approve_start(r["draft"], "other")
        _, sp, _ = fac.record.read(out["start"]["root_conversation"])
        assert sp["messages"][out["start"]["root"]]["from"] == "other"
        try:
            fac.approve_start(draft(fac, e, "@third x")["draft"], "jester")
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "not a human" in str(x), x
    finally:
        e.close()


# ---------------------------------------------------------------- the receiving node: lock two, unchanged

TWO = """preset: team
policies: starter
role: peer
node:
  id: {node}
  name: {node}.mesh.test
  domain: mesh.test
  join: 0.0.0.0:46359
trust:
  mesh.test: private
expose:
  "*": private
"""


def _card(fac, node, handles):
    return {"v": 1, "node": node, "domain": "mesh.test", "id": f"spiffe://mesh.test/node/{node}", "cert": "x",
            "facilitator": fac.record.facilitator_key(),
            "participants": [{"handle": h, "key": fac.signer.public(h), "kind": "agent", "exposure": ["private"]} for h in handles],
            "at": __import__("facilitator.identity", fromlist=["now_utc"]).now_utc(), "sig": "x"}


def test_the_envelope_of_an_approved_start_passes_lock_two_on_the_receiving_node_unchanged():
    a = env_with(TWO.format(node="node-a"))
    try:
        fa = a.register_all()
        fa.participants()
        b = env_with(TWO.format(node="node-b"))
        try:
            fb = b.register_all()
            fb.participants()
            fa.net.save_card(_card(fb, "node-b", ["domain-expert-one"]), "private")
            fb.net.save_card(_card(fa, "node-a", ["jester"]), "private")
            r = fa.say("jester", None, None, "@domain-expert-one.node-b hello from a", None)
            assert "draft" in r, r
            out = fa.approve_start(r["draft"], "you")
            conv = out["conversation"]
            assert fa.net.meta(conv) is not None                                   # shared with node-b
            assert fa.net.meta(out["start"]["root_conversation"]) is None          # hop 0 stays on node-a
            raws = list(adapters.raws(fa.record.store(conv)))
            members = {"jester.node-a": "node-a", "domain-expert-one.node-b": "node-b"}
            ok, why = fb.net.check_entries(conv, members, raws, "node-a", "private")
            assert ok, why
            # the receiver stores them and verifies: an ordinary chain whose parent (the person's hop 0) is not copied there
            fb.net.save_meta(conv, members, "node-a", "member")
            adapters.sync([adapters.raws(fb.record.store(conv)), raws], fb.record.store(conv), fb.record.anchors_for(conv),
                          fb.record.checked, conv, fb.record.kinds)
            v = verify_mod.verify(fb, conv)
            assert v["ok"], v["problems"]
            assert any("is not copied to this node" in p for p in v["partial"]), v
            m1 = fb.record.read(conv)[1]["messages"][out["message_id"]]
            assert m1["hops"] == 1 and set(m1) >= {"refs", "root", "hops"} and "via" not in m1
            # and on the sending node the whole chain verifies
            assert verify_mod.verify(fa, conv)["ok"]
        finally:
            b.close()
    finally:
        a.close()


# ---------------------------------------------------------------- start: auto, a standing approval

AUTO = """preset: team
policies:
  include: starter
  local: {{start_rate: {rate}}}
expose:
  "*": local
  jester: {{ policies: local, start: auto{extra} }}
"""


def test_auto_sends_at_once_rooted_in_a_hop_zero_that_says_no_person_reviewed_it():
    e = env_with(AUTO.format(rate=6, extra=""))
    try:
        fac = e.register_all()
        assert not fac.mesh_file.findings, fac.mesh_file.findings
        fac.state.seen("third")
        r = draft(fac, e)
        st = r["start"]
        assert r["delivered"] and st["how"] == "standing" and st["by"] == "you" and st["source"] == "mesh.yml expose.jester"
        _, sp, _ = fac.record.read(st["root_conversation"])
        m0 = sp["messages"][st["root"]]
        assert m0["from"] == "you" and m0["hops"] == 0
        assert m0["text"].startswith(f"Standing approval {st['token']}: @jester's opening message to @third")
        assert "under mesh.yml expose.jester (start: auto), recorded under you; no person reviewed this message" in m0["text"]
        v = verify_mod.verify(fac, r["conversation"])
        assert v["ok"], v["problems"]
        assert any("a standing approval (start: auto), recorded under you" in ln for ln in v["chains"][r["message_id"]])
        assert [x["event"] for x in fac.audit.events()].count("start-auto") == 1
        assert "Opening message sent under a standing approval (mesh.yml expose.jester)" in Server._routed(r)
        assert fac.pending_starts() == []
        # another agent of the node still drafts (approve is the default)
        x = e.session(fac, "third").say(None, "@jester hi", None)
        assert x.get("draft") and x["start"]["source"] == "the built-in local", x
    finally:
        e.close()


def test_auto_is_held_to_its_start_rate_and_then_drafts():
    e = env_with(AUTO.format(rate=6, extra=", start_rate: 2"))
    try:
        fac = e.register_all()
        assert fac.start_rate("jester", {mesh_mod.LOCAL}) == (2, "mesh.yml expose.jester")
        a = draft(fac, e, "@third one")
        b = draft(fac, e, "@domain-expert-one two")
        assert a["start"]["how"] == b["start"]["how"] == "standing"
        c = draft(fac, e, "@third three")
        assert c.get("draft") and "start rate: @jester opened 2 conversations in the last hour" in c["note"], c
        assert "does not apply now" in Server._routed(c)
        # a person's approval is not counted, and still sends
        out = fac.approve_start(c["draft"], "you")
        assert out["start"]["how"] == "approved" and fac.drafts.opened("jester") == 2
    finally:
        e.close()


def test_auto_records_its_person_and_drafts_when_it_cannot_tell_who():
    e = env_with(AUTO.format(rate=6, extra=", start_by: other"), humans="[you, other]")
    try:
        fac = e.register_all()
        fac.register("other", push=False)
        r = draft(fac, e)
        assert r["start"]["how"] == "standing" and r["start"]["by"] == "other"
    finally:
        e.close()
    e = env_with(AUTO.format(rate=6, extra=""), humans="[you, other]")
    try:
        fac = e.register_all()
        r = draft(fac, e)
        assert r.get("draft") and "several humans" in r["note"], r
    finally:
        e.close()


def test_auto_is_refused_at_a_stranger_policy():
    m = mesh_mod.parse("preset: open\npolicies: starter\nexpose:\n  support: { policies: public, start: auto }\n", Path("mesh.yml"))
    assert any("start auto is refused for an agent exposed through a stranger policy" in f.message for f in m.findings), m.findings
    assert m.expose_start == {}
    m = mesh_mod.parse("preset: open\npolicies:\n  include: starter\n  public: {stranger: true, start: auto}\n", Path("mesh.yml"))
    assert any("policies.public.start: auto is refused for a stranger policy" in f.message for f in m.findings), m.findings
    m = mesh_mod.parse("preset: team\npolicies: starter\nexpose:\n  support: { policies: private, start: auto, start_rate: 3 }\n"
                       "  other: { policies: local, start: sometimes }\n  x: { policies: local, start_rate: 0 }\n"
                       "  y: { policies: local, start_by: 'No Body' }\n", Path("mesh.yml"))
    msgs = [f.message for f in m.findings]
    assert any("start 'sometimes' is not one of approve, auto" in x for x in msgs), msgs
    assert any("x: start_rate '0'" in x for x in msgs) and any("start_by" in x for x in msgs), msgs
    assert m.expose_start == {"support": {"start": "auto", "start_rate": 3}}, m.expose_start
    assert m.agent_start("support") == {"start": ("auto", "mesh.yml expose.support"), "start_rate": (3, "mesh.yml expose.support")}
    # and at run time: never auto toward a stranger policy, whatever the file says
    e = env_with(AUTO.format(rate=6, extra=""))
    try:
        fac = e.register_all()
        fac.mesh.policies["public"].stranger = True
        assert fac.start_mode("jester", {"public"}) == ("approve", "policy public is a stranger policy (never auto)")
        assert fac.start_mode("jester", {mesh_mod.LOCAL})[0] == "auto"
    finally:
        e.close()


def test_check_and_explain_show_the_start_setting_and_where_it_came_from():
    e = env_with(AUTO.format(rate=4, extra=""))
    try:
        e.register_all()
        bin_ = str(helpers.SRC / "bin" / "facilitator")
        r = subprocess.run([sys.executable, "-I", bin_, "check", "--json"], capture_output=True, text=True)
        parts = {p["part"]: p for p in json.loads(r.stdout)}
        d = parts["agent start"]["detail"]
        assert "* approve (the built-in local), 4 an hour (policies.local (mesh.yml))" in d, d
        assert "jester auto (mesh.yml expose.jester)" in d, d
        r = subprocess.run([sys.executable, "-I", bin_, "explain", "jester"], capture_output=True, text=True)
        assert "start: auto (mesh.yml expose.jester), at most 4 opening messages an hour" in r.stdout, r.stdout + r.stderr
        assert "recorded under you" in r.stdout, r.stdout
        r = subprocess.run([sys.executable, "-I", bin_, "explain", "third"], capture_output=True, text=True)
        assert "start: approve (the built-in local)" in r.stdout, r.stdout
    finally:
        e.close()


# ---------------------------------------------------------------- the breadth of a received message

def test_a_received_message_opens_at_most_start_rate_conversations_and_only_for_a_while():
    e = env_with(AUTO.format(rate=2, extra="").replace("start: auto", "start: approve"))
    try:
        fac = e.register_all()
        fac.state.seen("jester")
        fac.send("you", "@jester ask the others")
        j = e.session(fac, "jester")
        j.receive(0)
        assert j.say("new", "first?", ["third"])["delivered"]
        assert j.say("new", "second?", ["domain-expert-one"])["delivered"]
        try:
            j.say("new", "third?", ["third"])
            raise AssertionError("refused expected")
        except FacilitatorError as x:
            assert "start rate: @jester opened 2 conversations in the last hour" in str(x), x
        # within a conversation it is a member of, the received message still carries it
        first = fac.conversations_of("third")[0]
        assert j.say(first, "@third and?")["delivered"]
        # a turn older than TURN_HOURS no longer lets it say: it drafts
        j.turn.at -= starts.TURN_HOURS * 3600 + 1
        assert j.say(first, "@third much later")["draft"]
    finally:
        e.close()


helpers.run_tests(globals()) if __name__ == "__main__" else None
