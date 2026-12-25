---
title: Design a real-time leaderboard
category: case-studies
tags: [leaderboard, ranking, redis-sorted-set, zset, top-k, percentile, sharding, gaming, system-design-interview]
use_cases:
  - "show the top 100 players and a player's own rank, updated in real time"
  - "rank tens of millions of users by score without scanning a table"
  - "run daily, weekly and all-time leaderboards"
  - "rank friends or a region rather than everyone"
status: stable
last_verified: 2026-12-24
sources:
  - https://redis.io/docs/latest/develop/data-types/sorted-sets/
  - https://redis.io/docs/latest/commands/zrevrank
  - https://valkey.io/topics/sorted-sets/
  - "Skip Lists: A Probabilistic Alternative to Balanced Trees, William Pugh, CACM 1990"
---

# Design a real-time leaderboard

## Summary
A leaderboard answers three questions: who is on top, what is my rank, and who is just around me. The top list is easy; the rank of an arbitrary player among tens of millions is the hard part, because a plain database index finds a row by score but does not count the rows above it. The standard answer is an ordered structure that stores counts, such as a Redis sorted set, fed from a durable score store, with approximate ranks once one node is no longer enough.

## Key concepts
- **Rank query:** number of players with a better score, plus one. A B-tree index alone needs a scan of all better entries.
- **Sorted set (ZSET):** members ordered by score; update and rank are O(log N), and a range of M members is O(log N + M).
- **Source of truth vs serving view:** scores live durably in a database or event log. The sorted set is a rebuildable projection.
- **Time-boxed boards:** one key per period (`lb:2026-W52`), expiring after a retention time.
- **Tie-break rule:** decide it explicitly (who reached the score first, say), or ranks look random.
- **Approximate rank:** a histogram of scores gives "top 12%" very cheaply.

## When to use / scenarios
- Games, fitness challenges, sales contests, course completion, seller ranking.
- "Rank of X among many" with frequent updates.
- When NOT: fewer than some tens of thousands of rows, or a board refreshed hourly. `ORDER BY score DESC LIMIT 100` with an index, plus a window function in a scheduled job, is enough. If you only need the most frequent items in a stream, see [[probabilistic-data-structures]].

## How it works / example
**1. Requirements.** Submit a score; top 100; a player's rank with 5 neighbours either side; daily, weekly and all-time boards; friends board. Update visible within about a second; reads p99 under 50 ms; no accepted score is lost.

**2. Estimate** (assumptions, see [[back-of-envelope-estimation]]). 50 M players on the all-time board, 5 M active a day, 10 score updates each: 50 M updates a day, about 600/s on average and perhaps 6,000/s at peak. At roughly 100 bytes per member including overhead (measure it), 50 M members take about 5 GB. That fits one node with replicas, so do not shard at the start.

**3. API**
```
POST /v1/scores            {match_id, player_id, points}     from the game server, not the client
GET  /v1/boards/{id}/top?limit=100
GET  /v1/boards/{id}/players/{player_id}?around=5
```

**4. Architecture**
```
game server -> score service -> DB: scores(match_id, player_id, points, at)      PK (match_id, player_id): durable, idempotent
                                  | outbox / change stream
                                  v
                               projector -> sorted sets: lb:all, lb:day:2026-12-24, lb:week:2026-W52
reader <- API (caches top 100 for 1 s) <- replicas
```
The key `(match_id, player_id)` makes retries harmless and allows several players per match ([[idempotency-and-exactly-once]]). The projector writes the player's *total* rather than an increment, so that replays are safe as well; it applies one player's events in order, or an older total could overwrite a newer one.

**5. Data structure.** Redis commands: `ZADD lb:all 4200 p17`, `ZREVRANK lb:all p17`, `ZRANGE lb:all 0 99 REV WITHSCORES`. What makes the rank fast is a count kept at each level. The same idea as a runnable Fenwick tree over bounded scores:

```python
import random

class Board:
    """Exact rank in O(log S) for integer scores below S, whatever the number of players."""
    def __init__(self, max_score):
        self.size, self.tree, self.score = max_score + 1, [0] * (max_score + 2), {}

    def _add(self, score, n):
        i = score + 1
        while i <= self.size:
            self.tree[i] += n
            i += i & -i

    def _count_upto(self, score):
        i, total = score + 1, 0
        while i > 0:
            total += self.tree[i]
            i -= i & -i
        return total

    def submit(self, player, score):                 # sets the total: safe to repeat
        if player in self.score:
            self._add(self.score[player], -1)
        self.score[player] = score
        self._add(score, 1)

    def rank(self, player):                          # 1 + number of players with a strictly better score
        return 1 + len(self.score) - self._count_upto(self.score[player])

rng = random.Random(1)
board = Board(max_score=10_000)
for p in range(5_000):
    board.submit(p, rng.randrange(10_001))
for p in range(1_000):
    board.submit(p, rng.randrange(10_001))           # updates
board.submit(7, board.score[7])                      # a replayed event changes nothing
for p in rng.sample(range(5_000), 200):
    assert board.rank(p) == 1 + sum(s > board.score[p] for s in board.score.values())
print("rank of player 7:", board.rank(7))
```

**6. Ties.** Sorted sets order equal scores by member name. To rank the earlier achiever higher, pack time into the score: `score * 10^7 + (10^7 - 1 - seconds_since_season_start)`. Scores are 64-bit floats, exact only up to 2^53, so check that the packed value fits: this layout covers about 115 days and scores up to about 900 million. A longer season needs coarser time or a smaller score range.

**7. Growing past one node.**
- *By board* (region, league, season): the natural split, since most products do not need one global exact rank.
- *By score range:* rank = members in higher shards + local rank. Exact, but the ranges need rebalancing and top scores make a hot shard.
- *By player hash:* each shard returns its local count of better scores and the API sums them. Balanced, but every rank read asks all shards.
- *Exact at the top, approximate below:* keep the top 100k exactly and a score histogram for everyone else. Nobody notices whether they are number 8,412,337 or 8,412,519.

**8. Friends board.** Fetch the friends' scores in one multi-get and sort in memory; a board per player would multiply writes by the number of friends.

**9. Failure.** Lost sorted set: rebuild from the database, serving the previous copy or "ranks are updating" meanwhile. Run a periodic comparison between the store and the board.

## Trade-offs
- **Sorted set vs SQL:** SQL is one system fewer and fine for small or slow-moving boards; the sorted set gives cheap ranks and adds a projection to keep in step.
- **Exact vs approximate rank:** exact costs memory and limits sharding. Offer it only where players care.
- **Synchronous vs asynchronous projection:** writing both in the request gives read-your-own-score but can leave them inconsistent when one fails. Through an outbox it lags slightly and always converges ([[change-data-capture]]).
- **Push vs poll:** polling a cached top list once a second is simple; pushing suits a live event ([[choosing-realtime-updates]]).

## Gotchas
- Accepting scores from the client: they will be faked. The server computes or validates them.
- `ZINCRBY` on a retried event adds the points twice.
- Period boundaries need one defined time zone, and late events must go to the period in which they happened.
- A single all-time key is one hot key on one shard; clustering does not spread it.
- Forgetting expiry on daily keys, so memory grows forever.
- Removing banned or deleted users must also remove them from every board and cache.
- `ZREVRANK` is zero-based.

## Related
- [[caching-strategies]] - caching the top list and projections.
- [[probabilistic-data-structures]] - heavy hitters and approximate counts.
- [[idempotency-and-exactly-once]] - safe score submission.
- [[partitioning-and-sharding]] - hot keys and shard choice.
- [[core-data-structures]] - trees and skip lists behind the ranking.
- [[system-design-interview-framework]] - the method used here.
- [[design-multiplayer-game-backend]] - the matches that produce the scores

## References
- Redis documentation: "Sorted sets", `ZREVRANK`; Valkey documentation, "Sorted Sets".
- Pugh, "Skip Lists: A Probabilistic Alternative to Balanced Trees" (CACM, 1990).
