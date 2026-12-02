"""The mesh module (proposal facilitator-node, sections 4.1, 7, 8 and 12.1; ADR-0067, ADR-0069, ADR-0071): reads
the node's own `mesh.yml` (FACILITATOR_MESH_FILE, default .devcontainer/mesh.yml) and answers, with no I/O of
its own, every policy question the rest of the application asks: which role the node plays, which trust
domain maps to which policy, which policies an agent is exposed through, the limits of a policy and where each value came
from, whether a caller may reach an agent, which ports the role opens, and lock two's decision on a SPIFFE ID.

    preset: team                 # solo (the default) | team | open (strangers across nodes, slice N5a)
    role: hub                    # standalone (the default) | spoke | hub | peer (no hub: a peers list, slice N5a)
    node:                        # this node's own settings (the brief of slice N3 put them here, not in
      id: hub-1                  #   facilitator.yml): its id (default: the host name), and by role:
      name: hub.corp.example     # hub: the DNS name in its certificate, the spokes' server_name
      listen:                    # hub: one SLIM listener per policy, each with that policy's CA bundle (lock one)
        private: 0.0.0.0:46358
      join: 0.0.0.0:46359        # hub: the join endpoint, open only while a join token is live
      issuer:                    # hub: who issues the domain's certificates (ADR-0069, ADR-0078); the tiers, in order:
        domain: corp.example
        openbao: http://openbao:8200   #   1. an OpenBao PKI (mount, role, kv, approle), when named
        mount: pki-corp
        role: node
        ssh_agent:                     #   2. else an ssh-agent holds the CA key (an ed25519 key, matched by fingerprint)
          socket: /run/ssh-ca/agent.sock
          key: SHA256:...
                                       #   3. else the built-in CA: a root and an issuing CA, keys in the volume
      hub: hub.corp.example:46358   # spoke: written by `facilitator node join`
      hub_name: hub.corp.example
      hub_node: hub-1
      domain: corp.example
      directory:
        peering: false           # the Directory's libp2p and OCI beyond loopback (SP5: no mDNS switch exists)
      peers:                     # peer (and hub): node id -> host:port of the peer's SLIM listener, or `incoming` (it dials us)
        node-b: b.mesh.test:46358
      public:                    # hub or peer: the public domain this node issues certificates for (1 h, by approval)
        domain: open.example
    policies: starter            # the policies this node has: a starter, or your own (name: {stranger, http, and the limit
                                 #   keys}); `include: starter` plus policies of your own works too
    trust:                       # SPIFFE trust domain -> policy; a domain not listed is refused
      corp.example: private
    expose:                      # handle or full SPIFFE ID -> the policy (or list of policies) it is exposed through
      "*": []                    # the default: an agent opts outward, never inward (local = no policy: the node's own agents)
      triage: [private, vpn]     # or { policies: private, approval: none }: the agent's own approval (0.9.3)
    limits:                      # per policy: hops, budget, rate, copy, svid_ttl, max_packet
      private:
        hops: 4

Policies are what `policies:` defines (or a starter it includes, `policies: starter`; starters.py): named groups of settings, not
ordered. `local` is the one built-in and means no policy: the node's own agents. The reach rule is membership: a caller whose domain
`trust` maps to policy P reaches an agent only when the agent is exposed through P (a caller at `local` reaches all). A domain not in
`trust` is refused. The node's own home domain `<id>.local` is `local`. An invalid file makes the node standalone ("fail narrow", 12.2)."""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from pathlib import Path

from . import yamlite

ROLES = ("standalone", "spoke", "hub", "peer")
ISSUING_ROLES = ("hub", "peer")                               # the roles that issue certificates and accept joins
PRESETS = ("solo", "team", "open")                            # the node-wide preset (HTTP, insecure, roles); it does not govern policies
TOP_KEYS = ("preset", "role", "node", "policies", "trust", "expose", "limits")
NODE_KEYS = ("id", "name", "listen", "join", "issuer", "hub", "hub_name", "hub_node", "domain", "directory", "peers",
             "public")
PUBLIC_KEYS = ("domain", "join")
ISSUER_KEYS = ("domain", "openbao", "mount", "role", "kv", "approle", "ssh_agent")
SSH_AGENT_KEYS = ("socket", "key")
FINGERPRINT_RE = re.compile(r"SHA256:[A-Za-z0-9+/]{43}")
DIRECTORY_KEYS = ("peering", "firewall", "open_oci")
LIMIT_KEYS = ("hops", "budget", "rate", "copy", "approval", "approval_ttl", "svid_ttl", "max_packet", "http_receive_wait",
              "start", "start_rate")
POLICY_KEYS = ("stranger", "http") + LIMIT_KEYS
COPIES = ("full", "member", "addressed")
APPROVALS = ("none", "first-contact", "every-message", "per-conversation")
START_MODES = ("approve", "auto")                             # an agent's opening message: a person approves each, or a standing approval (0.9.8)
START_KEYS = ("start", "start_rate", "start_by")              # what an agent's expose entry may set for its opening messages
MESSAGE_APPROVALS = ("every-message", "per-conversation")      # a person answers for messages, not for a sender
LOCAL = "local"              # the one built-in: no policy, the node's own agents (reached by nothing from another node)
POLICY_NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,31}")
NO_POLICIES = ("policies: this node defines no policies. Add `policies: starter` (a ready-made set to start from) or "
               "define your own under policies:; a policy is what trust, expose and limits name")
# What a policy that does not say otherwise gets: the most restrictive of each key, never a named policy's values. The policies
# themselves (their listeners, limits and approval) come from mesh.yml, or from a starter it includes (starters.py).
GENERIC_LIMITS = {"hops": 2, "budget": 10, "rate": 3, "copy": "addressed", "approval": "first-contact", "approval_ttl": "30d",
                  "svid_ttl": "1h", "max_packet": "16KiB", "http_receive_wait": "25s", "start": "approve", "start_rate": 6}
# The built-in `local` (the node's own agents): nothing from another node reaches it, so no message approval.
LOCAL_LIMITS = {"hops": 6, "budget": 40, "rate": 10, "copy": "full", "approval": "none", "approval_ttl": "none",
                "svid_ttl": "24h", "max_packet": "1MiB", "http_receive_wait": "300s", "start": "approve", "start_rate": 6}
OPTION_LIMITS = {"hops": "FACILITATOR_HOP_LIMIT", "budget": "FACILITATOR_MESSAGE_BUDGET", "rate": "FACILITATOR_RATE_LIMIT"}
DOMAIN_RE = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*")
NODE_ID_RE = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
HANDLE_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
SPIFFE_RE = re.compile(r"spiffe://(?P<domain>[a-z0-9.-]+)/node/(?P<node>[a-z0-9-]+)(?:/(?P<kind>agent)/(?P<handle>[a-z0-9_-]+))?")
DURATION_RE = re.compile(r"(\d+)([smhd])")
SIZE_RE = re.compile(r"(\d+)(B|KiB|MiB)?")
ADDR_RE = re.compile(r"(?P<host>[A-Za-z0-9.:\[\]-]+):(?P<port>\d{1,5})")


class MeshError(ValueError):
    pass


@dataclass
class Finding:
    line: int
    rule: str
    message: str


@dataclass
class Policy:
    """One policy of this node, as mesh.yml defines it (or a starter it includes): a named group of settings (approval, limits,
    its listener and CA bundle through `node.listen` and `trust`). Policies are not ordered."""
    name: str
    stranger: bool = False      # reached by nodes you do not run: certificates issued by approval, copy addressed, no Directory peering
    http: bool = False          # the policy this node's HTTP clients get unless trust maps their domain elsewhere
    spec: dict = field(default_factory=dict)      # this policy's own limit settings (LIMIT_KEYS)
    source: str = "mesh.yml"


@dataclass
class SpiffeId:
    domain: str
    node: str
    handle: str | None = None

    def __str__(self) -> str:
        base = f"spiffe://{self.domain}/node/{self.node}"
        return f"{base}/agent/{self.handle}" if self.handle else base


def parse_id(text: str) -> SpiffeId | None:
    m = SPIFFE_RE.fullmatch(text or "")
    if not m:
        return None
    return SpiffeId(m["domain"], m["node"], m["handle"])


def seconds(v) -> int:
    if str(v).strip() == "none":
        return 0
    m = DURATION_RE.fullmatch(str(v).strip())
    if not m:
        raise MeshError(f"{v!r}: a duration such as 30s, 15m, 24h or 7d")
    return int(m[1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m[2]]


def size(v) -> int:
    m = SIZE_RE.fullmatch(str(v).strip())
    if not m:
        raise MeshError(f"{v!r}: a size such as 16KiB, 256KiB or 1MiB")
    return int(m[1]) * {None: 1, "B": 1, "KiB": 1024, "MiB": 1024 * 1024}[m[2]]


def parse_addr(v) -> tuple[str, int]:
    m = ADDR_RE.fullmatch(str(v or "").strip())
    if not m or not 0 < int(m["port"]) < 65536:
        raise MeshError(f"{v!r}: host:port")
    return m["host"].strip("[]"), int(m["port"])


def is_loopback(host: str) -> bool:
    if host in ("localhost",):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def default_node_id() -> str:
    h = re.sub(r"[^a-z0-9-]+", "-", socket.gethostname().lower()).strip("-")[:63].strip("-")
    return h or "node"


def _line_of(text: str, *keys: str) -> int:
    """The line of the last of `keys` nested in order (a best effort for findings: yamlite keeps no lines)."""
    lines = text.splitlines()
    start = 0
    found = 0
    for k in keys:
        pat = re.compile(r"^\s*(?:-\s+)?(?:\"" + re.escape(k) + r"\"|'" + re.escape(k) + r"'|" + re.escape(k) + r")\s*:")
        for n in range(start, len(lines)):
            if pat.match(lines[n]):
                found, start = n + 1, n + 1
                break
    return found or 1


@dataclass
class Mesh:
    """A node's mesh.yml, checked. `findings` are what `check` reports; a Mesh with findings is not used
    to open anything (effective() turns it into standalone)."""
    path: Path | None
    preset: str = "solo"
    role: str = "standalone"
    node: dict = field(default_factory=dict)
    trust: dict = field(default_factory=dict)
    expose: dict = field(default_factory=dict)
    policies: dict = field(default_factory=dict)           # name -> Policy, from `policies:` (or a starter); the only source of policies
    expose_approval: dict = field(default_factory=dict)      # expose key -> a per-agent approval (the map form), 0.9.3
    expose_start: dict = field(default_factory=dict)         # expose key -> {start, start_rate, start_by} (the map form), 0.9.8
    limits_file: dict = field(default_factory=dict)         # the deprecated top-level `limits:` (still read in 0.9.4, merged over the policy)
    local_spec: dict = field(default_factory=dict)          # settings of the built-in `local`, from `policies.local` (settings only)
    findings: list = field(default_factory=list)
    warnings: list = field(default_factory=list)            # what `check` warns of without refusing the file (the deprecated limits:)
    exists: bool = False
    text: str = ""

    # ------------------------------------------------------------ identity of this node

    @property
    def node_id(self) -> str:
        return self.node.get("id") or default_node_id()

    @property
    def home_domain(self) -> str:
        return f"{self.node_id}.local"

    @property
    def http_domain(self) -> str:
        """The trust domain of this node's own HTTP clients (slice N4, ADR-0070 decision 5): `http.<home domain>`."""
        return f"http.{self.home_domain}"

    # ------------------------------------------------------------ the policy table

    def names(self) -> str:
        return ", ".join(sorted(self.policies)) or "none defined"

    def known(self, policy) -> bool:
        """Whether a name is a policy this node can apply: its own `local` or one it defines."""
        return policy == LOCAL or policy in self.policies

    def reaches(self, caller_policy, handle: str) -> bool:
        """The reach rule: a caller whose domain maps to policy P sees and messages an agent only when the agent is exposed
        through P. A caller at `local` (this node's own participants) reaches all; a policy this node does not define reaches
        nothing. There is no order between policies: membership decides."""
        if caller_policy == LOCAL:
            return True
        return caller_policy in self.policies and caller_policy in self.exposure(handle)

    def stranger_policy(self) -> str | None:
        """The policy strangers sit at: the one this node's public domain maps to, else the first `stranger` policy."""
        if self.public_domain and self.trust.get(self.public_domain):
            return self.trust[self.public_domain]
        return next((n for n in sorted(self.policies) if self.policies[n].stranger), None)

    def member_policy(self) -> str | None:
        """The policy of the nodes this node pairs or joins with: its own domain's, else the first policy that is not
        strangers'."""
        if self.domain and self.trust.get(self.domain):
            return self.trust[self.domain]
        return next((n for n in sorted(self.policies) if not self.policies[n].stranger), None)

    def is_stranger(self, policy) -> bool:
        return policy in self.policies and self.policies[policy].stranger

    def http_policy(self):
        """The policy a bearer-token client gets: what mesh.yml's trust maps `http.<home domain>` to, else the policy marked
        `http`; None when there is neither (HTTP clients are then refused)."""
        if self.http_domain in self.trust:
            return self.trust[self.http_domain]
        return next((n for n in sorted(self.policies) if self.policies[n].http), None)

    @property
    def domain(self) -> str | None:
        """The trust domain this node holds a certificate in: the issuer's domain on a hub, the joined one on a
        spoke, none when standalone."""
        if self.role == "hub":
            return (self.node.get("issuer") or {}).get("domain")
        if self.role in ("spoke", "peer"):
            return self.node.get("domain")
        return None

    @property
    def public_domain(self) -> str | None:
        """The public domain this node issues for (node.public.domain; a hub or a peer): its certificates last the public
        policy's svid_ttl (1 h) and are issued only after a person approves a join request (ruling AH)."""
        return ((self.node.get("public") or {}).get("domain")) if self.role in ISSUING_ROLES else None

    @property
    def peers(self) -> dict:
        """node id -> host:port of each peer this node dials (a peer's, and a hub's optional seed list)."""
        return dict(self.node.get("peers") or {}) if self.role in ISSUING_ROLES else {}

    def domains_issued(self) -> list[str]:
        """Every domain this node is the issuer of: its own, and its public one."""
        return [d for d in (self.domain if self.role in ISSUING_ROLES else None, self.public_domain) if d]

    def policy_of_domain(self, domain: str) -> str | None:
        """The policy `trust` maps a domain to; the home domain is `local`; None for a domain not listed (refused)."""
        if domain == self.home_domain:
            return LOCAL
        if domain == self.http_domain:
            return self.http_policy()
        return self.trust.get(domain)

    def exposure(self, handle: str) -> tuple:
        """The policies an agent of this node is exposed through (a tuple; empty: only the node's own `local`): a full SPIFFE ID
        of this node's agent (any domain), then the handle, then "*", then none (an agent opts outward, never inward; ruling BC)."""
        for k, v in self.expose.items():
            sid = parse_id(k)
            if sid and sid.node == self.node_id and sid.handle == handle:
                return v
        if handle in self.expose:
            return self.expose[handle]
        return self.expose.get("*", ())

    def agent_approval(self, handle: str) -> tuple[str, str] | None:
        """(the approval, where it came from) an agent's own expose entry sets for what is addressed to it, or None when it
        sets none (the policy's limits.<policy>.approval then applies). Matched as exposure() matches: the full SPIFFE ID of
        this node's agent, then the handle, then "*"."""
        for k, v in self.expose_approval.items():
            sid = parse_id(k)
            if sid and sid.node == self.node_id and sid.handle == handle:
                return v, f"mesh.yml expose.{k}"
        for k in (handle, "*"):
            if k in self.expose_approval:
                return self.expose_approval[k], f"mesh.yml expose.{k}"
        return None

    def agent_start(self, handle: str) -> dict:
        """{key: (value, where it came from)} of what an agent's own expose entry sets for its opening messages (start,
        start_rate, start_by), matched as exposure() matches; a key it does not set is absent."""
        out: dict = {}
        keys = [k for k in self.expose_start if (sid := parse_id(k)) and sid.node == self.node_id and sid.handle == handle]
        for k in keys + [handle, "*"]:
            for key, v in (self.expose_start.get(k) or {}).items():
                out.setdefault(key, (v, f"mesh.yml expose.{k}"))
        return out

    def limit(self, policy: str, key: str, settings=None) -> tuple:
        """(the effective value, where it came from): the generic most-restrictive default (the built-in values for `local`), then
        the Feature option (hops, budget, rate), then the policy's own definition in mesh.yml, then mesh.yml's limits for it."""
        if policy == LOCAL:
            v, src = LOCAL_LIMITS[key], "the built-in local"
        else:
            v, src = GENERIC_LIMITS[key], f"the generic default (policy {policy} says nothing)"
        p = self.policies.get(policy)
        if settings is not None and key in OPTION_LIMITS:
            k = OPTION_LIMITS[key]
            v, src = settings.int(k, 1), f"{k} (from {settings.sources[k]})"
        if p is not None and p.spec.get(key) is not None:
            v, src = p.spec[key], f"policy {policy} ({p.source})"
        if policy == LOCAL and self.local_spec.get(key) is not None:
            v, src = self.local_spec[key], "policies.local (mesh.yml)"
        f = (self.limits_file.get(policy) or {}).get(key)
        if f is not None:
            v, src = f, f"mesh.yml limits.{policy}.{key} (deprecated: move it into policies.{policy})"
        if key in ("hops", "budget", "rate", "start_rate"):
            v = int(v)
        return v, src

    def svid_seconds(self, policy: str) -> int:
        return seconds(self.limit(policy, "svid_ttl")[0])

    # ------------------------------------------------------------ lock two

    def admit(self, claimed: str, ca_domain: str | None, revoked: set | frozenset = frozenset()) -> tuple[bool, str, str]:
        """Lock two (ADR-0069 decision 5, ruling SP1) on one certificate: (admitted, policy, why). `claimed` is
        the URI SAN of the certificate; `ca_domain` the trust domain whose CA bundle the certificate chains to
        (identity.chain_domain), None when it chains to none. Lock one (the listener) may have let it in; this
        refuses it all the same when the ID's domain is not the domain whose CA signed it."""
        sid = parse_id(claimed)
        if ca_domain is None:
            return False, "", "its certificate chains to no trust bundle this node holds"
        if sid is None:
            return False, "", f"{claimed!r} is not a node or agent SPIFFE ID (spiffe://<domain>/node/<id>[/agent/<handle>])"
        if sid.domain != ca_domain:
            return False, "", (f"impostor: the certificate claims {sid.domain} but chains to the CA of {ca_domain}")
        policy = self.policy_of_domain(sid.domain)
        if policy is None:
            return False, "", f"the domain {sid.domain} is not in mesh.yml's trust (a domain not listed is refused)"
        if not self.known(policy):
            return False, "", f"the domain {sid.domain} maps to {policy}, which this node does not define"
        if sid.node in revoked:
            return False, "", f"the node {sid.node} is revoked"
        return True, policy, f"{sid} admitted at policy {policy}"

    # ------------------------------------------------------------ ports (ADR-0071)

    def listeners(self) -> dict[str, tuple[str, int]]:
        """The SLIM listeners beyond loopback this node opens: {policy: (host, port)}; only a hub or a peer opens any, one
        per policy, the stranger one separate (SP1)."""
        if self.role not in ISSUING_ROLES or self.findings:
            return {}
        out = {}
        for lv, addr in (self.node.get("listen") or {}).items():
            out[lv] = parse_addr(addr)
        return out

    def open_ports(self) -> list[dict]:
        """What this node opens beyond loopback, and why (ADR-0071): `check` prints it. The join port is open
        only while a join token is live; the Directory's only with directory.peering."""
        rows = []
        for lv, (h, p) in self.listeners().items():
            rows.append({"what": f"SLIM listener, policy {lv} (lock one: the CA bundle of the {lv} domains)",
                         "address": f"{h}:{p}", "when": f"always (role {self.role})"})
        if self.role in ISSUING_ROLES and self.node.get("join") and not self.findings:
            h, p = parse_addr(self.node["join"])
            rows.append({"what": "join endpoint (HTTPS)", "address": f"{h}:{p}",
                         "when": "only while a join token is live, a request window is open or a join request waits"})
        pj = (self.node.get("public") or {}).get("join") if self.role in ISSUING_ROLES else None
        if pj and not self.findings:
            h, p = parse_addr(pj)
            rows.append({"what": "public join endpoint (HTTPS; join requests, no token)", "address": f"{h}:{p}",
                         "when": "only while a request window is open or a request waits"})
        d = self.node.get("directory") or {}
        if d.get("peering") and not self.findings:
            if self.role in ISSUING_ROLES:
                rows.append({"what": "Directory libp2p (the spokes' bootstrap peer)", "address": "0.0.0.0:<p2p port>",
                             "when": "directory.peering"})
            if self.role in ISSUING_ROLES or (self.role == "spoke" and d.get("open_oci") and self.node.get("name")):
                rows.append({"what": "Directory OCI registry (anonymous pull, and anonymous push: firewall it to the peers)",
                             "address": f"{self.node.get('name')}:<oci port>", "when": "directory.peering"})
        return rows


def _check_ssh_agent(issuer: dict, add) -> None:
    """node.issuer.ssh_agent (ruling K5): the agent's socket and the SHA256 fingerprint of the ed25519 key that is the CA."""
    sa = issuer.get("ssh_agent")
    if sa is None:
        return
    if not isinstance(sa, dict):
        add("bad-value", "node.issuer.ssh_agent: a map of socket and key", "node", "issuer", "ssh_agent")
        return
    for k in sa:
        if k not in SSH_AGENT_KEYS:
            add("unknown-key", f"node.issuer.ssh_agent.{k}: ssh_agent has {', '.join(SSH_AGENT_KEYS)}", "node", "issuer", "ssh_agent", k)
    if not str(sa.get("socket") or "").strip():
        add("role-needs", "node.issuer.ssh_agent.socket: the agent's socket path is needed (or $SSH_AUTH_SOCK)", "node", "issuer", "ssh_agent")
    if not FINGERPRINT_RE.fullmatch(str(sa.get("key") or "")):
        add("bad-value", "node.issuer.ssh_agent.key: the CA key's SHA256 fingerprint (ssh-add -l -E sha256), never 'the first key'",
            "node", "issuer", "ssh_agent")


def _limit_value(m: "Mesh", lv: str, k: str, v):
    """One limit key's value for policy `lv`, checked against what the policy is (stranger); MeshError when it is not valid."""
    L = m.policies.get(lv)
    if k in ("hops", "budget", "rate", "start_rate"):
        if not str(v).isdigit() or int(v) < 1:
            raise MeshError(f"{v!r}: a whole number, 1 or more")
        return int(v)
    if k == "start":
        if v not in START_MODES:
            raise MeshError(f"{v!r}: {', '.join(START_MODES)}")
        if L is not None and L.stranger and v == "auto":
            raise MeshError("auto is refused for a stranger policy: an agent's opening message to a node you do not run is "
                            "approved by a person, each one")
        return v
    if k == "copy":
        if v not in COPIES:
            raise MeshError(f"{v!r}: {', '.join(COPIES)}")
        if L is not None and L.stranger and v != "addressed":
            raise MeshError(f"{v}: a stranger policy copies only what is addressed to a node (a person who wants "
                            "more makes that node a member policy)")
        return v
    if k == "approval":
        if v not in APPROVALS:
            raise MeshError(f"{v!r}: {', '.join(APPROVALS)}")
        return v
    if k == "approval_ttl":
        if str(v) != "none":
            seconds(v)
        return str(v)
    if k == "http_receive_wait":
        s = seconds(v)
        if not 1 <= s <= 3600:
            raise MeshError(f"{v!r}: between 1s and 1h")
        return str(v)
    if k == "svid_ttl":
        s = seconds(v)
        if not 60 <= s <= 7 * 86400:
            raise MeshError(f"{v!r}: between 1m and 7d")
        return v
    if k == "max_packet":
        size(v)
        return v
    raise MeshError(f"unknown; the keys are {', '.join(LIMIT_KEYS)}")


def _check_policies(m: "Mesh", raw: dict, add) -> None:
    """`policies:` (or `policies: starter`): the policy table, the only source of policies. An absent block means the starter;
    an empty one is a node with no policies, which is refused when it has a role, trust, expose or limits."""
    spec = raw.get("policies") if "policies" in raw else "starter"      # no policies: block quietly means the starter
    table = {}
    if isinstance(spec, str):
        spec = {"include": spec}
    if spec is not None and not isinstance(spec, dict):
        add("bad-value", "policies: `starter`, or a map of policy name to its settings", "policies")
        return
    spec = dict(spec or {})
    inc = spec.pop("include", None)
    if inc is not None:
        from .starters import STARTERS
        if not isinstance(inc, str) or inc not in STARTERS:
            add("bad-value", f"policies.include {inc!r}: a starter is one of {', '.join(STARTERS)}", "policies")
        else:
            for n, d in STARTERS[inc].items():
                table[n] = (dict(d), f"starter {inc}")
    for n, d in spec.items():
        table[n] = (d, "mesh.yml")
    for n, (d, src) in table.items():
        if not POLICY_NAME_RE.fullmatch(str(n)):
            add("bad-value", f"policies.{n}: a policy name is lower-case letters, digits and - (starting with a letter)", "policies", n)
            continue
        d = {} if d is None else d
        if n == LOCAL:
            # the built-in has no policy definition, only a place for its settings (limit keys, no marks)
            if src != "mesh.yml" or not isinstance(d, dict) or any(k not in LIMIT_KEYS for k in d):
                add("bad-value", f"policies.{n}: `local` is built in (the node's own agents, no policy); it takes settings only "
                                 f"({', '.join(LIMIT_KEYS)}), no marks", "policies", n)
                continue
            for k, v in d.items():
                try:
                    if k == "approval" and v in MESSAGE_APPROVALS:
                        raise MeshError(f"{v}: local is this node's own agents, whose messages never cross; a person approves what "
                                        "comes from another node, or from an HTTP client, at a policy")
                    m.local_spec[k] = _limit_value(m, n, k, v)
                except MeshError as e:
                    add("bad-value", f"policies.{n}.{k}: {e}", "policies", n, k)
            continue
        if not isinstance(d, dict):
            add("bad-value", f"policies.{n}: a map of settings ({', '.join(POLICY_KEYS)}), possibly empty", "policies", n)
            continue
        bad = False
        for k in d:
            if k not in POLICY_KEYS:
                add("unknown-key", f"policies.{n}.{k}: a policy has {', '.join(POLICY_KEYS)}", "policies", n, k)
                bad = True
        for k in ("stranger", "http"):
            if k in d and not isinstance(d[k], bool):
                add("bad-value", f"policies.{n}.{k}: true or false", "policies", n, k)
                bad = True
        if bad:
            continue
        m.policies[n] = Policy(n, bool(d.get("stranger")), bool(d.get("http")), {k: d[k] for k in LIMIT_KEYS if k in d}, src)
    for n, P in list(m.policies.items()):
        for k, v in list(P.spec.items()):
            try:
                P.spec[k] = _limit_value(m, n, k, v)
            except MeshError as e:
                add("bad-value", f"policies.{n}.{k}: {e}", "policies", n, k)
                del P.spec[k]
    https = [n for n, P in m.policies.items() if P.http]
    if len(https) > 1:
        add("bad-value", f"policies: at most one policy is `http: true`, not {', '.join(https)}", "policies")
    if not m.policies and (raw.get("trust") or raw.get("expose") or raw.get("limits")
                           or (raw.get("role") or "standalone") != "standalone"):
        add("no-policies", NO_POLICIES, *(("policies",) if "policies" in raw else ("trust",) if raw.get("trust") else
                                          ("expose",) if raw.get("expose") else ("limits",) if raw.get("limits") else ("role",)))


def _start_findings(m: "Mesh", k: str, names: list, st: dict, add) -> bool:
    """The opening-message keys of an expose entry (0.9.8): a finding for each bad one; True when there was one. `start: auto`
    is refused where `approval: none` is (an agent exposed through a stranger policy)."""
    bad = False
    s = st.get("start")
    if s is not None and s not in START_MODES:
        add("bad-value", f"expose: {k}: start {s!r} is not one of {', '.join(START_MODES)}", "expose", k, "start")
        bad = True
    elif s == "auto" and any(m.policies[x].stranger for x in names if x in m.policies):
        add("bad-value", f"expose: {k}: start auto is refused for an agent exposed through a stranger policy "
                         f"({', '.join(x for x in names if m.policies[x].stranger)}): its opening messages are approved by a "
                         "person, each one, as approval none is refused there", "expose", k, "start")
        bad = True
    r = st.get("start_rate")
    if r is not None:
        if isinstance(r, bool) or not str(r).isdigit() or int(r) < 1:
            add("bad-value", f"expose: {k}: start_rate {r!r}: a whole number of opening messages an hour, 1 or more",
                "expose", k, "start_rate")
            bad = True
        else:
            st["start_rate"] = int(r)
    b = st.get("start_by")
    if b is not None and not HANDLE_RE.fullmatch(str(b)):
        add("bad-value", f"expose: {k}: start_by {b!r}: the handle of a person of this node (facilitator.yml humans)",
            "expose", k, "start_by")
        bad = True
    return bad


def _check(m: Mesh, raw: dict, text: str) -> None:
    f = m.findings

    def add(rule: str, message: str, *keys: str) -> None:
        f.append(Finding(_line_of(text, *keys) if keys else 1, rule, message))

    if not isinstance(raw, dict):
        add("bad-file", "mesh.yml is a map of preset, role, node, trust, expose and limits")
        return
    for k in raw:
        if k not in TOP_KEYS:
            add("unknown-key", f"'{k}': mesh.yml has {', '.join(TOP_KEYS)} and nothing else", k)
    p = raw.get("preset") or "solo"
    if p not in PRESETS:
        add("bad-value", f"preset {p!r}: solo, team or open", "preset")
    else:
        m.preset = p
    _check_policies(m, raw, add)
    r = raw.get("role") or "standalone"
    if r not in ROLES:
        add("bad-value", f"role {r!r}: standalone, spoke, hub or peer", "role")
    else:
        m.role = r
    node = raw.get("node") or {}
    if not isinstance(node, dict):
        add("bad-value", "node: a map", "node")
        node = {}
    for k in node:
        if k not in NODE_KEYS:
            add("unknown-key", f"node.{k}: node has {', '.join(NODE_KEYS)}", "node", k)
    m.node = dict(node)
    if node.get("id") is not None and not NODE_ID_RE.fullmatch(str(node["id"])):
        add("bad-value", f"node.id {node['id']!r}: lower-case letters, digits and -", "node", "id")
    for k in ("name", "hub_name", "domain"):
        if node.get(k) is not None and not DOMAIN_RE.fullmatch(str(node[k])):
            add("bad-value", f"node.{k} {node[k]!r}: a DNS name", "node", k)
    trust = raw.get("trust") or {}
    if not isinstance(trust, dict):
        add("bad-value", "trust: a map of trust domain to policy", "trust")
        trust = {}
    for d, lv in trust.items():
        if not DOMAIN_RE.fullmatch(str(d)):
            add("bad-value", f"trust: {d!r} is not a trust domain (a DNS-like name)", "trust", d)
        elif d == m.home_domain:
            add("home-domain", f"trust: {d} is this node's home domain, always `local`; it cannot be mapped", "trust", d)
        elif lv not in m.policies:
            add("unknown-policy", f"trust: {d}: {lv!r} is not a policy this node defines ({m.names()})", "trust", d)
        else:
            m.trust[d] = lv
    expose = raw.get("expose") or {}
    if not isinstance(expose, dict):
        add("bad-value", "expose: a map of handle (or SPIFFE ID, or \"*\") to a policy, a list of policies, or {policies, approval}",
            "expose")
        expose = {}
    for k, spec in expose.items():
        ap = None
        if isinstance(spec, dict):
            extra = sorted(set(spec) - {"policy", "policies", "approval", *START_KEYS})
            if extra or not ({"policy", "policies"} & set(spec)):
                add("bad-value", f"expose: {k}: the map form is {{policies, approval, start, start_rate, start_by}} (all but "
                                 "policies optional); "
                                 + (f"{', '.join(extra)} is unknown" if extra else "policies is missing"), "expose", k)
                continue
            lv, ap = spec.get("policies", spec.get("policy")), spec.get("approval")
            st = {x: spec[x] for x in START_KEYS if spec.get(x) is not None}
        else:
            lv, st = spec, {}
        names = [str(x) for x in lv] if isinstance(lv, list) else [str(lv)]
        names = [x for x in names if x != LOCAL]                # `local` is no policy: the node's own agents only
        if k != "*" and not HANDLE_RE.fullmatch(str(k)) and parse_id(str(k)) is None:
            add("bad-value", f"expose: {k!r} is neither a handle, a SPIFFE ID nor \"*\"", "expose", k)
            continue
        unknown = [x for x in names if x not in m.policies]
        if unknown:
            add("unknown-policy", f"expose: {k}: {', '.join(repr(x) for x in unknown)} is not a policy this node defines "
                                  f"({m.names()})", "expose", k)
        elif ap is not None and ap not in APPROVALS:
            add("bad-value", f"expose: {k}: approval {ap!r} is not one of {', '.join(APPROVALS)}", "expose", k, "approval")
        elif ap is not None and not names:
            add("bad-value", f"expose: {k}: a local agent takes no approval (nothing from another node reaches it)",
                "expose", k, "approval")
        elif ap == "none" and any(m.policies[x].stranger for x in names):
            add("bad-value", f"expose: {k}: approval none is refused for a stranger policy ({', '.join(x for x in names if m.policies[x].stranger)}); "
                             "only an agent exposed to member policies (locked down by its own settings) may skip approval, since a "
                             "stranger is not known", "expose", k, "approval")
        elif _start_findings(m, str(k), names, st, add):
            continue
        else:
            m.expose[str(k)] = tuple(dict.fromkeys(names))
            if ap is not None:
                m.expose_approval[str(k)] = ap
            if st:
                m.expose_start[str(k)] = st
    limits = raw.get("limits") or {}
    if not isinstance(limits, dict):
        add("bad-value", "limits: a map of policy to its keys", "limits")
        limits = {}
    for lv, keys in limits.items():
        if lv != LOCAL and lv not in m.policies:
            add("unknown-policy", f"limits: {lv!r} is not a policy this node defines ({m.names()})", "limits", lv)
            continue
        if not isinstance(keys, dict):
            add("bad-value", f"limits.{lv}: a map of {', '.join(LIMIT_KEYS)}", "limits", lv)
            continue
        good = {}
        for k, v in keys.items():
            try:
                good[k] = _limit_value(m, lv, k, v)
                if lv == LOCAL and k == "approval" and v in MESSAGE_APPROVALS:
                    raise MeshError(f"{v}: local is this node's own agents, whose messages never cross; a person approves what "
                                    "comes from another node, or from an HTTP client, at a policy")
            except MeshError as e:
                good.pop(k, None)
                add("bad-value", f"limits.{lv}.{k}: {e}", "limits", lv, k)
        m.limits_file[lv] = good
        m.warnings.append(Finding(_line_of(text, "limits", lv), "deprecated",
                                  f"limits.{lv} is deprecated: move it into policies.{lv} (a later version drops limits:)"))
    # the role's own needs
    issuer = node.get("issuer") or {}
    if m.role in ISSUING_ROLES:
        r_ = m.role
        if r_ == "hub":
            if not isinstance(issuer, dict) or not issuer.get("domain"):
                add("role-needs", "role hub: node.issuer.domain (the trust domain it issues for) is needed", "role")
            else:
                for k in issuer:
                    if k not in ISSUER_KEYS:
                        add("unknown-key", f"node.issuer.{k}: issuer has {', '.join(ISSUER_KEYS)}", "node", "issuer", k)
                if issuer["domain"] not in m.trust:
                    add("role-needs", f"role hub: its issuer's domain {issuer['domain']} must be in trust", "node", "issuer", "domain")
                _check_ssh_agent(issuer, add)
        else:
            # a peer is the issuer of its own domain, with a CA it keeps itself (or an OpenBao PKI when node.issuer says so)
            if not node.get("domain") or not DOMAIN_RE.fullmatch(str(node["domain"])):
                add("role-needs", "role peer: node.domain (the trust domain this node issues its own certificate in) is needed", "role")
            elif m.trust.get(node["domain"]) not in m.policies or m.policies[m.trust[node["domain"]]].stranger:
                add("role-needs", f"role peer: its own domain {node['domain']} must be in trust, mapped to a member policy (not a "
                                  f"stranger policy: {m.names()})", "node", "domain")
            if issuer and (not isinstance(issuer, dict) or issuer.get("domain") not in (None, node.get("domain"))):
                add("bad-value", "node.issuer.domain: a peer issues in its own node.domain", "node", "issuer")
            elif isinstance(issuer, dict):
                _check_ssh_agent(issuer, add)
        if not node.get("name"):
            add("role-needs", f"role {r_}: node.name (the DNS name its peers dial, in its certificate) is needed", "role")
        listen = node.get("listen") or {}
        if not isinstance(listen, dict) or (r_ == "hub" and not listen):
            add("role-needs", "role hub: node.listen (a SLIM listener per policy, e.g. private: 0.0.0.0:46358)"
                if r_ == "hub" else "node.listen: a map of policy to host:port", "role" if r_ == "hub" else "node")
        else:
            for lv, addr in listen.items():
                try:
                    parse_addr(addr)
                except MeshError as e:
                    add("bad-value", f"node.listen.{lv}: {e}", "node", "listen", lv)
                    continue
                if lv not in m.policies:
                    add("unknown-policy", f"node.listen.{lv}: {lv!r} is not a policy this node defines ({m.names()}); `local` "
                                          "takes no listener (nothing local is dialled from another machine)", "node", "listen", lv)
                    continue
                if lv not in m.trust.values():
                    add("role-needs", f"node.listen.{lv}: no domain in trust maps to {lv}, so no CA bundle for it",
                        "node", "listen", lv)
                if m.policies[lv].stranger and not m.public_domain:
                    add("role-needs", f"node.listen.{lv}: a stranger policy's listener needs node.public.domain (the domain it "
                                      "presents a certificate in)", "node", "listen", lv)
        if node.get("join"):
            try:
                parse_addr(node["join"])
            except MeshError as e:
                add("bad-value", f"node.join: {e}", "node", "join")
            if node.get("public") and (node.get("public") or {}).get("join") == node["join"]:
                add("bad-value", "node.public.join: the public join endpoint is separate from node.join (SP1)", "node", "public", "join")
        pub = node.get("public")
        if pub is not None:
            if not isinstance(pub, dict) or any(k not in PUBLIC_KEYS for k in pub) or not pub.get("domain"):
                add("bad-value", "node.public: {domain: <the public trust domain this node issues for>, join: <host:port of the "
                                 "separate public join endpoint>}", "node", "public")
            elif m.trust.get(pub["domain"]) not in m.policies or not m.policies[m.trust[pub["domain"]]].stranger:
                add("role-needs", f"node.public.domain {pub['domain']} must be in trust, mapped to a stranger policy "
                                  f"(`stranger: true` in policies; {m.names()})", "node", "public", "domain")
            elif pub.get("join"):
                try:
                    parse_addr(pub["join"])
                except MeshError as e:
                    add("bad-value", f"node.public.join: {e}", "node", "public", "join")
        peers = node.get("peers") or {}
        if not isinstance(peers, dict):
            add("bad-value", "node.peers: a map of node id to host:port", "node", "peers")
        else:
            for pid, addr in peers.items():
                if not NODE_ID_RE.fullmatch(str(pid)) or pid == m.node_id:
                    add("bad-value", f"node.peers: {pid!r} is not another node's id", "node", "peers", pid)
                    continue
                if addr == "incoming":
                    continue                    # the peer dials this node (written by `node invite` and the pairing)
                try:
                    parse_addr(addr)
                except MeshError as e:
                    add("bad-value", f"node.peers.{pid}: {e} (or `incoming`: the peer dials this node)", "node", "peers", pid)
        if r_ == "peer" and not peers and not node.get("join"):
            add("role-needs", "role peer: node.peers (the nodes it dials) or node.join (so that a peer can pair with it) "
                              "is needed", "role")
    elif m.role == "spoke":
        if node.get("peers"):
            add("role-needs", "role spoke: a spoke dials its one hub: remove node.peers (role peer links nodes without a hub)",
                "node", "peers")
        if node.get("listen"):
            add("role-needs", "role spoke: a spoke opens nothing (it dials its hub): remove node.listen", "node", "listen")
        if node.get("hub"):
            try:
                parse_addr(node["hub"])
            except MeshError as e:
                add("bad-value", f"node.hub: {e}", "node", "hub")
            if not node.get("domain") or node["domain"] not in m.trust:
                add("role-needs", "role spoke: node.domain (the joined domain) must be in trust", "node", "domain")
    if m.role != "standalone" and m.preset == "solo":
        add("above-ceiling", f"role {m.role}: the preset {m.preset} allows only this machine (solo); use team (or open)", "role")
    d = node.get("directory") or {}
    if d and not isinstance(d, dict):
        add("bad-value", "node.directory: a map", "node", "directory")
    elif d:
        for k in d:
            if k not in DIRECTORY_KEYS:
                add("unknown-key", f"node.directory.{k}: directory has {', '.join(DIRECTORY_KEYS)}", "node", "directory", k)
        if d.get("firewall") not in (None, "auto", "external"):
            add("bad-value", "node.directory.firewall: auto (iptables, needs NET_ADMIN) or external", "node", "directory", "firewall")
        if d.get("peering") and any(m.policies[v].stranger for v in m.trust.values() if v in m.policies):
            add("role-needs", "node.directory.peering: not with a stranger policy's domain in trust: the Directory's libp2p would admit "
                              "any dialer into its gossip (R3); a stranger node is reached through the register (copy addressed)",
                "node", "directory", "peering")


def parse(text: str, path: Path | None = None) -> Mesh:
    m = Mesh(path, exists=True, text=text)
    try:
        raw = yamlite.parse(text, str(path or "mesh.yml"))
    except yamlite.YamlError as e:
        m.findings.append(Finding(e.line, "bad-yaml", str(e).split(": ", 1)[-1]))
        return m
    _check(m, raw if raw is not None else {}, text)
    return m


def mesh_file(settings) -> Path:
    return settings.path("FACILITATOR_MESH_FILE")


def load(settings) -> Mesh:
    """The node's mesh.yml as written (with its findings); a missing file is solo and standalone."""
    p = mesh_file(settings)
    try:
        text = p.read_text()
    except FileNotFoundError:
        return Mesh(p)
    except OSError as e:
        m = Mesh(p, exists=True)
        m.findings.append(Finding(1, "unreadable", f"{p}: {e.strerror or e}"))
        return m
    return parse(text, p)


def effective(m: Mesh) -> Mesh:
    """What the node runs: the file when it has no findings, else standalone and solo with the node id kept
    ("fail narrow": an invalid mesh.yml never opens anything, 12.2)."""
    if not m.findings:
        return m
    return Mesh(m.path, node={"id": m.node.get("id")} if m.node.get("id") else {}, exists=m.exists,
                findings=list(m.findings), text=m.text)


def write_node(path: Path, updates: dict, role: str | None = None, trust: dict | None = None,
               preset: str | None = None) -> None:
    """Writes keys into mesh.yml's node section (and role, trust) keeping everything else as written: used by
    `node join`. The file is small and in the subset yamlite reads; the sections touched are rewritten."""
    try:
        text = path.read_text()
    except FileNotFoundError:
        text = ""
    raw = yamlite.parse(text, str(path)) if text.strip() else {}
    raw = raw or {}
    if role:
        raw["role"] = role
    if preset:
        raw["preset"] = preset
    raw.setdefault("preset", "team")
    node = dict(raw.get("node") or {})
    node.update({k: v for k, v in updates.items() if v is not None})
    raw["node"] = node
    if trust:
        if text.strip() and "policies" not in raw:
            raise MeshError(f"{path}: this mesh.yml has no policies: block, so there is no policy to map {', '.join(trust)} to; add "
                            "`policies: starter` (or your own policies) yourself, then join again (node join never edits your policies)")
        tmp = Mesh(None)
        _check_policies(tmp, raw, lambda *a, **k: None)     # a new file has no policies block: the starter, as absence means
        want = {"@member": tmp.member_policy(), "@stranger": tmp.stranger_policy()}
        for d, lv in trust.items():
            if lv in want and not want[lv]:
                raise MeshError(f"mesh.yml policies have no {lv[1:]} policy to map {d} to "
                                f"({'a policy that is not a stranger policy' if lv == '@member' else 'a policy marked stranger: true'})")
        t = dict(raw.get("trust") or {})
        t.update({d: want.get(lv, lv) for d, lv in trust.items()})
        raw["trust"] = t
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(raw))


def _scalar(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    s = str(v)
    if s == "" or not re.fullmatch(r"[A-Za-z0-9_./:@-]+", s) or s in ("true", "false", "null"):
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return s


def _key(k: str) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_.-]+", k) else '"' + k + '"'


def dump(d: dict, indent: int = 0) -> str:
    """A map in the subset yamlite reads, sections in mesh.yml's order."""
    order = [k for k in TOP_KEYS if k in d] + [k for k in d if k not in TOP_KEYS] if indent == 0 else list(d)
    out = []
    for k in order:
        v = d[k]
        pad = " " * indent
        if isinstance(v, dict):
            out.append(f"{pad}{_key(k)}:")
            out.append(dump(v, indent + 2).rstrip("\n"))
        elif isinstance(v, list):
            out.append(f"{pad}{_key(k)}: [{', '.join(_scalar(x) for x in v)}]")
        elif v is None:
            continue
        else:
            out.append(f"{pad}{_key(k)}: {_scalar(v)}")
    return "\n".join(x for x in out if x != "") + "\n"
