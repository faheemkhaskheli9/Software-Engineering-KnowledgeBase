---
title: DNS for engineers
category: fundamentals
tags: [dns, domain-name, ttl, cname, a-record, resolver, negative-caching, nxdomain, dns-migration, service-discovery, https-record]
use_cases:
  - "move a domain to a new server or provider without downtime"
  - "some users still reach the old server after a DNS change"
  - "choose between A, CNAME, ALIAS and HTTPS records"
  - "service calls fail or go to dead hosts because an app cached DNS"
status: stable
last_verified: 2026-12-24
sources:
  - https://www.rfc-editor.org/rfc/rfc1034
  - https://www.rfc-editor.org/rfc/rfc9499
  - https://www.rfc-editor.org/rfc/rfc2308
  - https://www.rfc-editor.org/rfc/rfc8767
  - https://www.rfc-editor.org/rfc/rfc9460
  - https://docs.aws.amazon.com/sdk-for-java/latest/developer-guide/jvm-ttl-dns.html
  - https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/
---

# DNS for engineers

## Summary
DNS is a distributed, cached database that maps names to records such as IP addresses. Nearly every request depends on it, and its answers are cached by resolvers, operating systems and applications for a time you set (the TTL). There is no push: a change becomes visible as old copies expire. So migrations are planned around the TTL, and many "random" outages are stale or failed lookups.

## Key concepts
- **Authoritative server vs recursive resolver:** the first holds the zone's truth; the second (your ISP, 1.1.1.1, a cloud VPC resolver) looks it up for clients and caches it.
- **Delegation:** root, then `.com`, then the name servers of `example.com`. The registrar sets the last step.
- **TTL:** how many seconds a cache may keep the answer.
- **Negative caching:** "does not exist" (NXDOMAIN) is cached too, for a time taken from the zone's SOA record.
- **A / AAAA:** name to IPv4 / IPv6 address. **CNAME:** name to another name. **MX:** mail. **TXT:** verification, SPF, DKIM. **NS:** delegation. **CAA:** which certificate authorities may issue. **SRV:** host and port.
- **CNAME rule:** it cannot sit next to other records, so not at the zone apex (`example.com`). Providers offer ALIAS or flattening; HTTPS records solve it for clients that support them.
- **HTTPS / SVCB record (RFC 9460):** tells clients the target, supported protocols such as HTTP/3, and more, before they connect.
- **DNS load balancing:** return several, weighted, nearest or only healthy addresses. Coarse, because of caching.

## When to use / scenarios
- Moving hosting, CDN or DNS provider; failing over between regions ([[multi-region-architecture]]).
- Debugging "works for me, not for them", or errors that vanish after a restart.
- Service discovery inside a cluster (Kubernetes gives each Service a name).
- When NOT: fast failover or precise traffic splitting. Clients keep old answers, so put a load balancer or anycast address behind a stable record ([[load-balancing]]).

## How it works / example
Zero-downtime move of `www.example.com`:

1. At least one old TTL before the change, lower the TTL (for example 3600 to 60).
2. Bring up the new server with a valid certificate and test it without DNS: `curl --resolve www.example.com:443:203.0.113.9 https://www.example.com/`
3. Change the record. Both servers now receive traffic.
4. Keep the old server working until its traffic stops, which takes longer than the TTL because some clients ignore it.
5. Raise the TTL again.

```
dig www.example.com +noall +answer        # current answer and remaining TTL
dig @1.1.1.1 www.example.com              # ask one specific resolver
dig +trace www.example.com                # follow the delegation from the root, bypassing caches
dig example.com SOA                       # negative-cache time is the smaller of the SOA TTL and its last number
```

Why lowering the TTL at the moment of the change is too late:

```python
class Resolver:
    def __init__(self, zone):
        self.zone, self.cache = zone, {}
    def lookup(self, name, now):
        if name in self.cache and now < self.cache[name][1]:
            return self.cache[name][0]
        ip, ttl = self.zone[name]
        self.cache[name] = (ip, now + ttl)
        return ip

def last_stale(lower_ttl_at, change_at=10_000):
    """Seconds after the change during which some resolver still returns the old address."""
    worst = 0
    for first_query in range(0, change_at, 50):            # resolvers that cached at different times
        zone = {"www": ("old", 3600)}
        r = Resolver(zone)
        for now in range(first_query, change_at + 4000, 10):
            if now >= change_at:
                zone["www"] = ("new", 60)
            elif lower_ttl_at is not None and now >= lower_ttl_at:
                zone["www"] = ("old", 60)
            if r.lookup("www", now) == "old" and now >= change_at:
                worst = max(worst, now - change_at)
    return worst

assert last_stale(lower_ttl_at=None) > 3000                # up to the old TTL of an hour
assert last_stale(lower_ttl_at=10_000 - 3600) <= 60        # lowered one old TTL in advance
print(last_stale(None), last_stale(10_000 - 3600))
```

## Trade-offs
- **Short vs long TTL:** short gives quick changes and failover, with more lookups and more dependence on the provider being up; long is resilient and slow to change. A common habit is minutes for service records and a day for NS and MX.
- **CNAME vs A record:** a CNAME follows the provider's address changes, at the cost of an extra lookup and the apex restriction.
- **One DNS provider vs two:** two survive a provider outage, but both must serve identical zones, which conflicts with provider-specific features and complicates DNSSEC.
- **DNS failover vs load balancer or anycast failover:** DNS is cheap and works across providers, but slow for clients with cached answers.

## Gotchas
- "DNS propagation" is cache expiry; nothing is being pushed. Clearing your own cache changes nothing for users.
- Querying a name before creating it caches the NXDOMAIN, so the new record seems not to work for a while.
- Applications cache too: a JVM can be configured to cache lookups for its whole lifetime, and connection pools keep using the old address until connections close. Set a TTL and a maximum connection age.
- Changing name servers without copying every record (MX, TXT, CAA, subdomains) breaks mail and certificate renewal.
- A CNAME pointing at a deleted cloud resource can be claimed by someone else (subdomain takeover). Delete the DNS record first.
- Changing DNS provider with DNSSEC enabled and a stale DS record at the registrar makes the domain fail for validating resolvers.
- In Kubernetes, the default `ndots:5` makes external names try several cluster suffixes first; end the name with a dot or lower `ndots`.
- Forgetting to renew the domain. Use auto-renew and an alert on expiry.

## Related
- [[networking-fundamentals]] - what happens after the name is resolved.
- [[cdn-and-edge]] - usually entered through a CNAME or anycast address.
- [[load-balancing]] - balancing that reacts faster than DNS.
- [[multi-region-architecture]] - geo and failover routing.
- [[deployment-strategies]] - traffic shifting during a move.
- [[design-email-service]] - MX, SPF, DKIM and DMARC records in use

## References
- RFC 1034 (concepts), RFC 9499 (terminology), RFC 2308 (negative caching), RFC 8767 (serving stale data), RFC 9460 (SVCB and HTTPS records).
- AWS SDK for Java, "Set the JVM TTL for DNS name lookups"; Kubernetes, "DNS for Services and Pods".
