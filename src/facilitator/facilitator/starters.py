"""Starter policy sets: data, not policy. A mesh.yml that says `policies: starter` (or `policies: {include: starter, ...}`, or
has no `policies:` block at all) starts from this set; nothing in the code depends on these names, and the set may change between
versions (a node that wants it fixed writes its own `policies:` block). `local` is not here: it is the one built-in and means no
policy, the node's own agents. The same set as YAML, which a node may paste and edit:

    policies:
      private: {copy: member, approval: none, svid_ttl: 24h, max_packet: 256KiB, http_receive_wait: 60s}
      public:  {stranger: true, http: true, hops: 2, budget: 10, rate: 3, copy: addressed, approval: first-contact,
                approval_ttl: 30d, svid_ttl: 1h, max_packet: 16KiB, http_receive_wait: 25s}

(Kept as a Python module so that it travels in the bundle with the other modules.)"""
STARTERS = {
    "starter": {
        "private": {"copy": "member", "approval": "none", "svid_ttl": "24h", "max_packet": "256KiB", "http_receive_wait": "60s"},
        "public": {"stranger": True, "http": True, "hops": 2, "budget": 10, "rate": 3, "copy": "addressed",
                   "approval": "first-contact", "approval_ttl": "30d", "svid_ttl": "1h", "max_packet": "16KiB",
                   "http_receive_wait": "25s"},
    },
}
