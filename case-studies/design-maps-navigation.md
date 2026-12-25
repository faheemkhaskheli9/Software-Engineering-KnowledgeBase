---
title: Design a maps and navigation service
category: case-studies
tags: [maps, navigation, routing, shortest-path, contraction-hierarchies, vector-tiles, eta, geospatial, case-study]
use_cases:
  - "practice the Google Maps system design interview question"
  - "compute driving routes over a continent in milliseconds"
  - "serve map tiles to millions of users cheaply"
  - "estimate arrival times from live traffic"
status: draft
last_verified: 2026-12-25
sources:
  - https://pubsonline.informs.org/doi/10.1287/trsc.1110.0401
  - https://arxiv.org/pdf/1402.0402
  - https://docs.mapbox.com/vector-tiles/specification/
  - https://docs.mapbox.com/api/maps/vector-tiles
  - https://unpkg.com/@project-osrm/osrm@26.10.0/README.md
  - "System Design Interview, Vol. 2 (Alex Xu, Sahn Lam), 2022, ch. 3 'Google Maps'"
---

# Design a maps and navigation service

## Summary
A maps product is three systems that share data. Map display serves pre-built tiles from a CDN. Routing finds the fastest path on a road graph, using heavy preprocessing so that each query touches only a tiny part of it. Navigation follows a moving phone, matches its position to a road and updates the arrival time from live traffic. Display is a storage and caching problem, routing an algorithms problem, and traffic a streaming problem. Keep their data pipelines and release cycles separate.

## Key concepts
- **Tile:** the world is projected on a square and split into four at each zoom level; a tile's address is `z/x/y`. **Vector tiles** carry geometry and attributes that the client draws, so style and rotation need no new download.
- **Road graph:** junctions are nodes; road segments are directed edges with a length, class, restrictions and a cost.
- **Edge cost (weight):** usually travel time, which depends on traffic and time of day.
- **Dijkstra and A\*:** exact searches that explore too much for long routes ([[graph-algorithms]]).
- **Contraction hierarchies (CH):** preprocessing ranks nodes and adds *shortcut* edges that skip unimportant ones. A query then searches from both ends, only towards more important nodes.
- **Customisable approaches (CCH, MLD):** split preprocessing into a slow part that depends on the road layout and a fast part that depends on weights, so traffic can be applied often. The open-source engine OSRM offers both CH and multi-level Dijkstra (MLD).
- **Map matching:** finding the most likely road for a noisy series of GPS points.
- **ETA:** estimated time of arrival: the route's edge times plus turns, corrected with a learned model.

## When to use / scenarios
Use it for navigation, delivery routing, fleet tools or travel-time search. Matching riders with nearby drivers is a different problem: see [[design-ride-sharing]] and [[geospatial-indexing]].
**When NOT to build:** if you only need a map in a page or a few thousand routes a day, use a hosted API or run an open-source engine on OpenStreetMap data. The hard part is keeping the map right, not the algorithm.

## How it works / example

### 1. Requirements
**Functional:** show a map at any zoom; search an address; route between points with alternatives; turn-by-turn guidance with rerouting; live traffic; offline areas.
**Non-functional:** tiles in well under 100 ms from the edge; routes in a few hundred ms; low mobile data and battery use; high availability; fresh closures; location privacy.

### 2. Estimation (assumptions)
- Tiles at zoom z: 4^z. Level 14 has about 268 million, and most are empty sea or desert that can share one tile.
- 100 million daily users who load 50 tiles each: 5 billion a day, about 58,000 per second on average, nearly all served by CDN.
- 20 million navigation hours a day with a position every 5 seconds: 14.4 billion points a day, about 167,000 per second. Clients batch them.

### 3. API
```
GET /tiles/{version}/{z}/{x}/{y}.mvt                  immutable, cached for long
GET /routes?from=..&to=..&mode=car&depart_at=..       -> [route: geometry, steps, eta]
POST /locations   [{lat, lon, t, speed, accuracy}]    batched, no account id
GET /search?q=..&near=..                              -> places
```

### 4. Architecture
```
 map sources -> validate, conflate -> road graph + places + geometry   (versioned build)
                      |                   |                  |
                      v                   v                  v
                 tile builder       preprocess (CH/MLD)   search index
                      v                   v                  v
                object store+CDN    routing servers       search service
                                          ^
 phones --batched GPS--> stream -> map matching -> speed per edge -> weight update
```

### 5. Tiles
Generate vector tiles for lower zoom levels, stop at a maximum such as 14, and let clients scale ("overzoom") beyond it. Put a data version in the URL, so tiles never need purging ([[cdn-and-edge]]). A style file is separate and small.

### 6. Routing with contraction hierarchies

```python
import heapq, random
from itertools import count

def dijkstra(adj, source, target):
    dist, heap, settled = {source: 0}, [(0, source)], 0
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist[u]:
            continue
        settled += 1
        if u == target:
            return d, settled
        for v, w in adj[u].items():
            if d + w < dist.get(v, float("inf")):
                dist[v] = d + w
                heapq.heappush(heap, (d + w, v))
    return float("inf"), settled

def witness(adj, source, target, skip, limit):
    """Is there a path source -> target of cost <= limit that avoids `skip`?"""
    dist, heap = {source: 0}, [(0, source)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > limit:
            return False
        if u == target:
            return True
        if d > dist[u]:
            continue
        for v, w in adj[u].items():
            if v != skip and d + w < dist.get(v, float("inf")):
                dist[v] = d + w
                heapq.heappush(heap, (d + w, v))
    return False

def shortcuts(adj, u):
    items = list(adj[u].items())
    return [(a, b, wa + wb) for i, (a, wa) in enumerate(items) for b, wb in items[i + 1:]
            if not witness(adj, a, b, u, wa + wb)]

def contract(graph):
    """Undirected CH: returns, per node, the edges to more important nodes."""
    adj = {u: dict(es) for u, es in graph.items()}
    upward, tie = {}, count()
    importance = lambda u: len(shortcuts(adj, u)) - len(adj[u])
    heap = [(importance(u), next(tie), u) for u in adj]
    heapq.heapify(heap)
    while heap:
        _, _, u = heapq.heappop(heap)
        now = importance(u)
        if heap and now > heap[0][0]:                # priority went stale: put it back
            heapq.heappush(heap, (now, next(tie), u))
            continue
        for a, b, w in shortcuts(adj, u):
            adj[a][b] = adj[b][a] = min(w, adj[a].get(b, float("inf")))
        upward[u] = adj.pop(u)
        for v in upward[u]:
            del adj[v][u]
    return upward

def ch_query(upward, s, t):
    def climb(start):
        dist, heap = {start: 0}, [(0, start)]
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist[u]:
                continue
            for v, w in upward[u].items():
                if d + w < dist.get(v, float("inf")):
                    dist[v] = d + w
                    heapq.heappush(heap, (d + w, v))
        return dist
    a, b = climb(s), climb(t)
    return min((a[n] + b[n] for n in a.keys() & b.keys()), default=float("inf")), len(a) + len(b)

rng, side = random.Random(7), 22
graph = {(x, y): {} for x in range(side) for y in range(side)}
for (x, y) in graph:
    for v in ((x + 1, y), (x, y + 1)):
        if v in graph:
            fast = x % 7 == 0 and v[0] == x or y % 7 == 0 and v[1] == y      # main roads
            graph[(x, y)][v] = graph[v][(x, y)] = rng.randint(1, 3) if fast else rng.randint(8, 14)
upward = contract(graph)
plain = hierarchy = 0
nodes = list(graph)
for _ in range(100):
    s, t = rng.sample(nodes, 2)
    d1, n1 = dijkstra(graph, s, t)
    d2, n2 = ch_query(upward, s, t)
    assert d1 == d2                                  # exact, not approximate
    plain, hierarchy = plain + n1, hierarchy + n2
print(f"nodes visited per query: dijkstra {plain / 100:.0f}, hierarchy {hierarchy / 100:.0f}")
assert hierarchy < plain
```

The gain grows with the graph: a small grid shows a modest one, while on a country-size network only a few hundred nodes are typically relevant. Real engines also store turn costs, unpack shortcuts back into roads, and keep the graph in memory on every routing server.

### 7. Traffic, ETA and rerouting
1. Phones send batched points; the pipeline removes identity and trims the ends of trips.
2. Map matching assigns points to edges, and a stream job computes speeds per edge over short windows ([[batch-and-stream-processing]]).
3. Combine live speed with the historical profile for that hour; fall back to history when few samples exist.
4. Publish new weights every few minutes. Routing servers run the customisation step and swap versions atomically.
5. On the phone, guidance runs locally. It asks for a new route when the user leaves the road or when a clearly faster option appears.

## Trade-offs
- **CH or CCH/MLD:** CH answers fastest with fixed weights; the customisable family is somewhat slower per query and takes new traffic quickly.
- **Vector or raster tiles:** vector is smaller and flexible but uses the client's processor; raster works everywhere, and each style needs its own set.
- **Server or on-device routing:** the server has live traffic; the device works offline. Good apps do both.
- **Fastest or most sensible route:** saving 20 seconds through a school street is a poor answer. Add penalties for turns, small roads and complexity.

## Gotchas
- Turn restrictions belong to pairs of edges, so a plain node graph can suggest illegal turns.
- Sending every driver along the same detour creates the next jam. Spread alternatives.
- GPS in tunnels and between tall buildings jumps. Use speed, heading and route history before you declare someone off route.
- Trip traces identify people even without names. Aggregate, set minimum counts and limit retention ([[privacy-and-pii-handling]]).
- Changing node IDs between map versions breaks saved routes and historical speeds. Keep stable segment references.
- Map errors are safety issues. Stage releases by region and keep a fast path for closures.
- Longitude wraps at 180 degrees, and the usual web projection does not reach the poles.

## Related
- [[graph-algorithms]] - Dijkstra, A* and their limits
- [[geospatial-indexing]] - finding things near a point
- [[design-ride-sharing]] - a consumer of routes and arrival times
- [[cdn-and-edge]] - delivering tiles
- [[offline-first-and-service-workers]] - maps without a connection

## References
- Geisberger et al., Exact Routing in Large Road Networks Using Contraction Hierarchies: https://pubsonline.informs.org/doi/10.1287/trsc.1110.0401
- Dibbelt, Strasser and Wagner, Customizable Contraction Hierarchies: https://arxiv.org/pdf/1402.0402
- Mapbox, Vector tile specification: https://docs.mapbox.com/vector-tiles/specification/
- OSRM README: https://unpkg.com/@project-osrm/osrm@26.10.0/README.md
- Alex Xu and Sahn Lam, *System Design Interview, Vol. 2* (2022)
