"""Custom policies (0.9.4), with no network: a node's policies come from its mesh.yml (or a starter it includes), never from names in
the code, and they are not ordered. `local` is the one built-in: no policy, the node's own agents. Defines a custom policy, several
policies sharing one purpose with different settings and domains, the reach rule by membership (an agent is reachable through a
policy only if exposed there; many agents per policy, many policies per agent), an unknown policy in trust, expose, limits or
node.listen refused with its line, a policy's own approval and limits, a starter policy replaced by name, no `policies:` block
meaning the starter, an empty one refused saying what is missing, a sender at an unknown policy refused, `check` and `explain`
showing policies, node join refusing a mesh.yml with no policies block, and that the core names no policy (mesh.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers  # noqa: E402

import json  # noqa: E402,F401
import re  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

from facilitator import mesh  # noqa: E402

OWN = """preset: open
policies:
  family: {approval: none}
  vendor: {approval: per-conversation, hops: 3, budget: 7}
  world: {stranger: true, http: true}
trust:
  fam.test: family
  ven.test: vendor
expose:
  "*": []
  a: family
  b: [family, vendor]
  c: [vendor, world]
  d: local
"""


def m_(text):
    return mesh.parse(text, Path("mesh.yml"))


def run(*args):
    return subprocess.run([sys.executable, "-I", str(helpers.SRC / "bin" / "facilitator"), *args], capture_output=True, text=True)


def rules(m):
    return sorted(f.rule for f in m.findings)


def test_a_custom_policy_is_defined_with_its_own_settings():
    m = m_(OWN)
    assert not m.findings, m.findings
    assert m.names() == "family, vendor, world" and m.http_policy() == "world" and m.stranger_policy() == "world"
    assert m.limit("vendor", "approval") == ("per-conversation", "policy vendor (mesh.yml)")
    assert m.limit("vendor", "hops")[0] == 3 and m.limit("vendor", "budget")[0] == 7 and m.limit("family", "approval")[0] == "none"
    assert m.policy_of_domain("ven.test") == "vendor" and m.policy_of_domain(m.home_domain) == mesh.LOCAL
    m = m_(OWN.replace("vendor: {approval", "vendor: {hops: 9, approval").replace("hops: 3, ", ""))   # one place: its policies entry
    assert m.limit("vendor", "hops") == (9, "policy vendor (mesh.yml)")
    assert m.limit(mesh.LOCAL, "copy")[0] == "full"                              # the built-in local


def test_the_starter_is_data_and_the_default():
    for text in ("policies: starter\n", "preset: team\n", "policies:\n  include: starter\n"):
        s = m_(text)
        assert not s.findings and s.names() == "private, public", (text, s.findings)
    s = m_("policies: starter\n")
    assert s.limit("public", "approval")[0] == "first-contact" and s.limit("public", "hops")[0] == 2
    assert s.limit("private", "copy")[0] == "member" and s.limit("private", "svid_ttl")[0] == "24h"
    assert s.is_stranger("public") and s.http_policy() == "public" and not s.is_stranger("private")
    assert "local" not in s.policies                                              # local is built in, not a starter policy
    assert s.limit(mesh.LOCAL, "max_packet")[0] == "1MiB" and s.limit(mesh.LOCAL, "approval")[0] == "none"


def test_policies_have_no_order_and_may_be_alike_in_purpose_but_differ_in_settings_and_domains():
    m = m_("policies:\n  workstation: {approval: none}\n  intranet: {approval: every-message, hops: 3}\n"
           "  vpn: {copy: addressed, approval: first-contact}\n"
           "trust:\n  ws.test: workstation\n  in.test: intranet\n  vpn.test: vpn\nexpose:\n  a: [vpn, intranet]\n  b: workstation\n")
    assert not m.findings, m.findings
    assert [m.limit(n, "approval")[0] for n in ("workstation", "intranet", "vpn")] == ["none", "every-message", "first-contact"]
    assert m.admit("spiffe://vpn.test/node/x", "vpn.test")[1] == "vpn"
    assert m.reaches("vpn", "a") and m.reaches("intranet", "a") and not m.reaches("workstation", "a")
    assert m.reaches("workstation", "b") and not m.reaches("vpn", "b") and not m.reaches("intranet", "b")
    for gone in ("rank", "wider", "ordered", "reach_ok", "home"):
        assert not hasattr(m, gone), gone                                         # no ordering anywhere in the model


def test_the_reach_rule_is_membership_many_agents_per_policy_and_many_policies_per_agent():
    m = m_(OWN)
    assert m.exposure("a") == ("family",) and m.exposure("b") == ("family", "vendor") and m.exposure("zzz") == ()
    assert m.exposure("d") == ()                                                   # `local` in expose is no policy
    assert [h for h in "abcd" if m.reaches("family", h)] == ["a", "b"]              # one policy holds many agents
    assert [h for h in "abcd" if m.reaches("vendor", h)] == ["b", "c"]
    assert [h for h in "abcd" if m.reaches("world", h)] == ["c"]
    assert [p for p in ("family", "vendor", "world") if m.reaches(p, "c")] == ["vendor", "world"]   # one agent, many policies
    assert all(m.reaches(mesh.LOCAL, h) for h in "abcdz")                           # a caller at local reaches all
    assert not m.reaches("nowhere", "a") and not m.known("nowhere") and m.known(mesh.LOCAL)
    ok, pol, _ = m.admit("spiffe://ven.test/node/x", "ven.test")
    assert ok and pol == "vendor"
    ok, _, why = m.admit("spiffe://other.test/node/x", "other.test")
    assert not ok and "not in mesh.yml's trust" in why


def test_an_unknown_policy_in_trust_expose_limits_and_listen_is_refused_with_its_line():
    base = "policies:\n  a: {}\n  b: {}\n"
    for tail, key, line in [("trust:\n  x.test: gold\n", "trust", 5), ("expose:\n  h: gold\n", "expose", 5),
                            ("expose:\n  h: [a, gold]\n", "expose", 5), ("limits:\n  gold:\n    hops: 1\n", "limits", 5)]:
        m = m_(base + tail)
        f = [x for x in m.findings if x.rule == "unknown-policy"]
        assert f and "a, b" in f[0].message and key in f[0].message and f[0].line == line, (tail, m.findings)
    hub = OWN.replace("preset: open", "preset: open\nrole: hub\nnode:\n  id: h\n  name: h.test\n  listen:\n    gold: 0.0.0.0:1\n"
                      "  issuer:\n    domain: fam.test\n")
    assert "unknown-policy" in rules(m_(hub))
    m = m_(hub.replace("gold: 0.0.0.0:1", "vendor: 0.0.0.0:1\n    world: 0.0.0.0:2").replace("trust:", "trust:\n  fam2.test: family"))
    assert [f.message for f in m.findings if f.rule == "role-needs" and "world" in f.message], m.findings   # needs node.public.domain
    assert m.listeners() == {}                                                       # with findings nothing opens
    assert "bad-value" in rules(m_("policies:\n  local: {stranger: true}\n"))         # local takes settings only, never marks


def test_local_settings_live_in_policies_local_settings_only():
    m = m_("policies:\n  include: starter\n  local: {hops: 9, max_packet: 2MiB}\n")
    assert not m.findings, m.findings
    assert m.limit(mesh.LOCAL, "hops") == (9, "policies.local (mesh.yml)") and m.limit(mesh.LOCAL, "max_packet")[0] == "2MiB"
    assert m.limit(mesh.LOCAL, "copy")[0] == "full" and "local" not in m.policies          # still no policy definition
    assert m.names() == "private, public"
    for bad in ("policies:\n  local: {stranger: true}\n", "policies:\n  local: {approval: every-message}\n",
                "policies:\n  local: {colour: red}\n"):
        assert "bad-value" in rules(m_(bad)), bad


def test_a_limits_block_still_loads_merged_over_the_policy_and_warns_with_its_line():
    text = "policies:\n  include: starter\nlimits:\n  private:\n    hops: 4\n  local:\n    hops: 8\n"
    m = m_(text)
    assert not m.findings, m.findings                                                  # a warning, never a refusal
    assert m.limit("private", "hops") == (4, "mesh.yml limits.private.hops (deprecated: move it into policies.private)")
    assert m.limit(mesh.LOCAL, "hops")[0] == 8
    w = [(x.rule, x.line) for x in m.warnings]
    assert w == [("deprecated", 4), ("deprecated", 6)], w
    assert "limits.private is deprecated: move it into policies.private" in m.warnings[0].message
    # it wins over the policy's own entry, as limits always did
    m = m_("policies:\n  p: {hops: 2}\nlimits:\n  p:\n    hops: 5\n")
    assert m.limit("p", "hops")[0] == 5
    # `check <file>` prints the warning and still exits 0; an unknown name in limits is still refused
    r = subprocess.run([sys.executable, "-I", str(helpers.SRC / "bin" / "facilitator"), "check", "-"], input=text,
                       capture_output=True, text=True)
    assert r.returncode == 0 and "-:4: deprecated: limits.private is deprecated" in r.stdout, (r.returncode, r.stdout, r.stderr)
    assert "unknown-policy" in rules(m_("policies: starter\nlimits:\n  gold:\n    hops: 1\n"))


def test_policy_names_and_shape_are_checked():
    assert "bad-value" in rules(m_("policies:\n  Bad_Name: {}\n"))
    assert "unknown-key" in rules(m_("policies:\n  a: {colour: red}\n"))
    assert "unknown-key" in rules(m_("policies:\n  a: {rank: 1}\n"))                  # rank is gone
    assert "unknown-key" in rules(m_("policies:\n  a: {preset: team}\n"))             # so is the per-policy preset
    assert "bad-value" in rules(m_("policies:\n  a: {stranger: yes please}\n"))
    assert "bad-value" in rules(m_("policies:\n  a: {http: true}\n  b: {http: true}\n"))
    assert "bad-value" in rules(m_("policies: nonsense\n"))
    assert "bad-value" in rules(m_("policies: {include: nope}\n"))
    assert "bad-value" in rules(m_("policies:\n  s: {stranger: true, copy: full}\n"))


def test_a_starter_policy_is_replaced_by_name_and_nothing_gates_a_policy_but_its_name():
    m = m_("preset: solo\npolicies:\n  include: starter\n  private: {approval: every-message, copy: full}\n"
           "trust:\n  x.test: private\n")
    assert not m.findings, m.findings
    assert m.limit("private", "approval")[0] == "every-message" and m.limit("private", "copy")[0] == "full"
    assert m.limit("private", "max_packet")[0] == "16KiB"                           # replaced, not merged: the generic default
    assert m.policies["private"].source == "mesh.yml" and m.policies["public"].source == "starter starter"
    assert not m_("preset: solo\npolicies: starter\ntrust:\n  x.test: public\nexpose:\n  a: public\n").findings   # no floors


def test_an_empty_policies_block_is_refused_saying_what_is_missing():
    for text in ("preset: team\npolicies:\ntrust:\n  x.test: private\n", "preset: team\npolicies:\nrole: hub\n",
                 "policies:\nexpose:\n  a: local\n", "policies:\nlimits:\n  private:\n    hops: 2\n"):
        m = m_(text)
        f = [x for x in m.findings if x.rule == "no-policies"]
        assert f and "policies: starter" in f[0].message, (text, m.findings)
        assert mesh.effective(m).role == "standalone"                                # fail narrow
    n = mesh.Mesh(None)                                                              # no mesh.yml at all: nothing crosses it
    assert n.policies == {} and n.exposure("x") == () and n.reaches(mesh.LOCAL, "x") and not n.reaches("private", "x")


def test_a_sender_at_an_unknown_policy_is_refused_on_the_sender_and_the_receiver():
    e = helpers.Env()
    try:
        (e.root / ".devcontainer" / "mesh.yml").write_text(
            "preset: team\npolicies: starter\nrole: peer\nnode:\n  id: node-a\n  name: a.t\n  domain: a.t\n  join: 0.0.0.0:1\n"
            "trust:\n  a.t: private\nexpose:\n  \"*\": private\n")
        e.register_all()
        fac = e.fac()
        r = fac.net.check_entries("c" * 8, {}, [], "node-b", "gold")
        assert r[0] is False and "gold" in r[1] and "unknown policy" in r[1] and "private, public" in r[1], r
        src = (Path(helpers.SRC) / "facilitator" / "app.py").read_text()
        assert "which this node does not define" in src                              # the sender's own check in share
    finally:
        e.close()


def test_limits_of_a_lineage_that_crossed_several_policies_are_the_tightest():
    e = helpers.Env()
    try:
        (e.root / ".devcontainer" / "mesh.yml").write_text("policies:\n  a: {hops: 5, budget: 20, rate: 4}\n  b: {hops: 3, budget: 30, rate: 9}\n")
        fac = e.fac()
        lim = fac.limits_for(frozenset({"a", "b"}))
        assert (lim.hop_limit, lim.message_budget, lim.rate_limit) == (3, 20, 4), lim
        assert fac.limits_for(frozenset()) == fac.limits                              # local alone: the Feature options
    finally:
        e.close()


def test_check_and_explain_show_the_policies():
    e = helpers.Env()
    try:
        (e.root / ".devcontainer" / "mesh.yml").write_text(OWN)
        txt = run("check", "--json").stdout
        assert "vendor [mesh.yml]" in txt and "world (stranger) (HTTP clients)" in txt, txt[-1500:]
        assert "family none" in txt and "vendor per-conversation (mesh.yml)" in txt, txt[-1500:]
        r = run("explain", "spiffe://ven.test/node/x")
        assert "policy: vendor" in r.stdout and "vendor: mesh.yml" in r.stdout and "approval: per-conversation" in r.stdout, r.stdout + r.stderr
        assert "local: the built-in" in r.stdout and "reaches:" in r.stdout, r.stdout
        assert "refused" in run("explain", "spiffe://zzz.test/node/x").stdout
    finally:
        e.close()


def test_check_on_a_node_without_policies_says_what_is_missing():
    e = helpers.Env()
    try:
        (e.root / ".devcontainer" / "mesh.yml").write_text("preset: team\npolicies:\nrole: spoke\n")
        r = run("check")
        assert "no-policies" in r.stdout + r.stderr and "policies: starter" in r.stdout + r.stderr, r.stdout + r.stderr
        assert "standalone" in r.stdout + r.stderr
    finally:
        e.close()


def test_a_joining_node_maps_the_domain_to_its_own_member_policy_and_never_edits_its_policies():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "mesh.yml"
        p.write_text("preset: team\npolicies:\n  tier2: {}\n  strangers: {stranger: true}\n")
        mesh.write_node(p, {"id": "n1"}, role="spoke", trust={"corp.test": "@member"})
        assert mesh.parse(p.read_text(), p).trust == {"corp.test": "tier2"}, p.read_text()
        mesh.write_node(p, {"id": "n1"}, trust={"open.test": "@stranger"}, preset="open")
        assert mesh.parse(p.read_text(), p).trust["open.test"] == "strangers"
        q = Path(t) / "new.yml"
        mesh.write_node(q, {"id": "n2"}, role="spoke", trust={"corp.test": "@member"})   # a new file: nothing says policies
        assert "policies" not in q.read_text() and mesh.parse(q.read_text(), q).trust == {"corp.test": "private"}
        old = Path(t) / "old.yml"
        old.write_text("preset: team\nexpose:\n  a: private\n")
        try:
            mesh.write_node(old, {"id": "n4"}, role="spoke", trust={"corp.test": "@member"})
            raise AssertionError("a mesh.yml with no policies block is refused by join")
        except mesh.MeshError as err:
            assert "no policies: block" in str(err) and "never edits" in str(err)
        assert old.read_text() == "preset: team\nexpose:\n  a: private\n"
        r = Path(t) / "none.yml"
        r.write_text("preset: team\npolicies:\n  s: {stranger: true}\n")
        try:
            mesh.write_node(r, {"id": "n3"}, trust={"c.test": "@member"})
            raise AssertionError("no member policy to map to")
        except mesh.MeshError as err:
            assert "member" in str(err)


def test_the_core_names_no_policy_and_has_no_order():
    src = (Path(helpers.SRC) / "facilitator" / "mesh.py").read_text()
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    body = re.sub(r'"""(.|\n)*?"""', "", code)
    for n in ("private", "public"):
        hits = [l for l in body.splitlines() if re.search(rf'["\']{n}["\']', l) and not re.search(r'node|PUBLIC_KEYS|"public"\)$|\.public|pub\b', l)]
        assert not hits, (n, hits)
    assert not re.search(r"\bORDER\b|\bDEFAULT_LIMITS\b|\bLEVELS\b|\brank\b|\bwider\b|\bordered\b", body)


helpers.run_tests(globals())
