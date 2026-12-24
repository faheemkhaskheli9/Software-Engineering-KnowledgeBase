---
title: HTTP caching and conditional requests
category: apis
tags: [http-caching, cache-control, etag, if-none-match, if-match, stale-while-revalidate, vary, 304-not-modified, cdn, rfc-9111]
use_cases:
  - "set the right Cache-Control headers on API responses and static files"
  - "stop a CDN or browser from serving private data to the wrong user"
  - "return 304 Not Modified so clients do not download unchanged data"
  - "prevent lost updates in a REST API with If-Match"
status: stable
last_verified: 2026-12-24
sources:
  - https://www.rfc-editor.org/rfc/rfc9111
  - https://www.rfc-editor.org/rfc/rfc9110
  - https://www.rfc-editor.org/rfc/rfc5861
  - https://www.rfc-editor.org/rfc/rfc8246
  - https://www.rfc-editor.org/rfc/rfc9211
  - https://www.rfc-editor.org/rfc/rfc9213
  - https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching
---

# HTTP caching and conditional requests

## Summary
HTTP has caching built in: a response says who may store it and for how long (`Cache-Control`), and carries a validator (`ETag` or `Last-Modified`) with which a client can ask "has this changed?" and get an empty `304`. The same validators make writes safe through `If-Match`. Correct headers remove load at every layer at once; wrong ones leak private data or pin an old version in browsers you cannot reach.

## Key concepts
- **Private vs shared cache:** a browser is private to one user; a CDN or proxy is shared by all of them.
- **Fresh vs stale:** fresh responses are reused without asking; stale ones must normally be revalidated.
- **`max-age` / `s-maxage`:** seconds of freshness; `s-maxage` applies to shared caches only and overrides `max-age` there.
- **`no-store` vs `no-cache`:** `no-store` means do not keep it. `no-cache` means keep it but revalidate before every use.
- **`private` / `public`:** `private` keeps it out of shared caches. `public` allows shared storage even in cases that are otherwise restricted, such as requests with `Authorization`.
- **`immutable`:** the content will not change while it is fresh, so a client need not revalidate it even on reload; use it with hashed file names.
- **`stale-while-revalidate`, `stale-if-error`:** serve stale while refreshing in the background, or when the origin fails. Caches may ignore them.
- **`Vary`:** request headers that are part of the cache key, for example `Accept-Encoding`.
- **Strong vs weak ETag:** `"abc"` means byte-identical; `W/"abc"` means equivalent. `If-Match` requires a strong match.

## When to use / scenarios

| Response | Header |
|---|---|
| Hashed asset (`app.3f9c1.js`) | `Cache-Control: public, max-age=31536000, immutable` |
| HTML page | `Cache-Control: no-cache` plus an `ETag` |
| Public API data, a little staleness is fine | `Cache-Control: public, max-age=60, stale-while-revalidate=300` |
| Per-user data | `Cache-Control: private, no-cache` plus an `ETag` |
| Secrets, tokens, bank statements | `Cache-Control: no-store` |

- Use `If-Match` on `PUT`, `PATCH` and `DELETE` when two clients may edit the same resource.
- When NOT: data that must be correct at read time (balance before a debit) belongs in a transaction, not a cache. To cache inside the backend, see [[caching-strategies]].

## How it works / example

```
GET /v1/items/7                      200 OK
                                     ETag: "v5"
                                     Cache-Control: private, no-cache
GET /v1/items/7
If-None-Match: "v5"                  304 Not Modified            (no body)

PUT /v1/items/7
If-Match: "v5"                       204 No Content, ETag: "v6"  (or 412 if someone changed it first)
```

```python
import hashlib
import json

store = {7: {"name": "Lamp", "price": 1900}}

def etag(item):
    body = json.dumps(item, sort_keys=True, separators=(",", ":"))   # canonical form
    return f'"{hashlib.sha256(body.encode()).hexdigest()[:16]}"'

def matches(header, tag, weak):
    if header.strip() == "*":
        return True
    tags = [t.strip() for t in header.split(",")]
    return tag in ([t.removeprefix("W/") for t in tags] if weak else tags)

def get(item_id, headers):
    tag = etag(store[item_id])
    out = {"ETag": tag, "Cache-Control": "private, no-cache"}
    if "If-None-Match" in headers and matches(headers["If-None-Match"], tag, weak=True):
        return 304, out, None
    return 200, out, dict(store[item_id])

def put(item_id, headers, body):
    if "If-Match" not in headers:
        return 428, {}, None                       # Precondition Required: refuse blind overwrites
    if not matches(headers["If-Match"], etag(store[item_id]), weak=False):
        return 412, {}, None                       # Precondition Failed: re-read, then retry
    store[item_id] = body                          # check and write must be atomic in a real store
    return 204, {"ETag": etag(body)}, None

status, headers, item = get(7, {})
assert status == 200 and get(7, {"If-None-Match": headers["ETag"]})[0] == 304

# Alice and Bob both read this version. Alice saves first; Bob must not overwrite her change.
assert put(7, {"If-Match": headers["ETag"]}, {**item, "price": 2100})[0] == 204
assert put(7, {"If-Match": headers["ETag"]}, {**item, "name": "Desk lamp"})[0] == 412
assert store[7] == {"name": "Lamp", "price": 2100}
assert get(7, {"If-None-Match": headers["ETag"]})[0] == 200          # changed, so a full response
print("ok")
```

In a database, make the check atomic: `UPDATE items SET ..., version = version + 1 WHERE id = 7 AND version = 5`, then return `412` when no row was updated.

## Trade-offs
- **Long TTL vs freshness:** you can purge a CDN but not browsers. Keep the browser `max-age` short and `s-maxage` long, and put long lifetimes only on URLs that change with their content.
- **ETag from content vs from a version column:** hashing works for anything but the server still builds the body; a version column answers `304` with a cheap lookup.
- **Expiry vs revalidation:** expiry saves the whole round trip; revalidation saves only the body but never shows old data.
- **More `Vary` vs hit rate:** each header splits the cache. `Vary: User-Agent` or `Vary: Cookie` practically disables a shared cache.

## Gotchas
- No `Cache-Control` does not mean "not cached": caches may guess a lifetime from `Last-Modified`. Always send an explicit policy.
- A response with `Set-Cookie` or personal data marked `public` can be served to other users.
- `Access-Control-Allow-Origin` that echoes the request origin needs `Vary: Origin` ([[browser-security-cors-csp-headers]]).
- Unkeyed input that changes the response (for example `X-Forwarded-Host`) allows cache poisoning.
- Compression at a proxy can change or weaken the ETag, so `If-Match` then fails with `412`.
- ETags built from inode or build time differ between servers and never match behind a load balancer.
- `must-revalidate` does not mean "revalidate every time"; that is `no-cache`.
- Debug with the `Age` and `Cache-Status` response headers before changing TTLs.

## Related
- [[caching-strategies]] - application and Redis caches, invalidation and stampedes.
- [[cdn-and-edge]] - shared caches, purging and cache keys.
- [[choosing-a-caching-strategy]] - which layer to cache at.
- [[rest-api-design]] - status codes and resource design around these headers.
- [[web-performance]] - what caching does for page load.
- [[transactions-and-isolation-levels]] - optimistic locking, the database side of `If-Match`.

## References
- RFC 9111 (HTTP Caching), RFC 9110 (HTTP Semantics: validators and conditional requests).
- RFC 5861 (stale-while-revalidate, stale-if-error), RFC 8246 (immutable), RFC 9211 (Cache-Status), RFC 9213 (Targeted Cache Control), RFC 6585 (428 status).
- MDN, "HTTP caching".
