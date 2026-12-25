---
title: Design a multiplayer game backend
category: case-studies
tags: [multiplayer, game-server, matchmaking, netcode, client-prediction, lag-compensation, tick-rate, agones, case-study]
use_cases:
  - "practice the online game or Fortnite style system design interview question"
  - "choose between peer to peer, lockstep and authoritative servers"
  - "players see lag, rubber-banding or shots that do not register"
  - "run and scale thousands of game server processes"
  - "design matchmaking by skill and region"
status: draft
last_verified: 2026-12-25
sources:
  - https://developer.valvesoftware.com/wiki/Source_Multiplayer_Networking
  - https://gabrielgambetta.com/client-side-prediction-server-reconciliation.html
  - https://gabrielgambetta.com/entity-interpolation.html
  - https://gabrielgambetta.com/lag-compensation.html
  - https://agones.dev/site/docs/advanced/scheduling-and-autoscaling/
---

# Design a multiplayer game backend

## Summary
A real-time multiplayer game has two backends. The *online services* (accounts, matchmaking, inventory, rankings) are ordinary web systems. The *game servers* are stateful processes that simulate one match many times per second and hold it in memory. The server is the authority: clients send inputs, not results. Delay cannot be removed, so clients hide it: they predict their own player, show others slightly in the past, and the server looks back in time to judge hits. Scale by running more matches, each on one process near its players.

## Key concepts
- **Authoritative server:** it alone decides positions, hits and rewards. This is the basis of protection against cheating.
- **Tick:** one simulation step. A server at 30 ticks per second has 33 ms for each step, always.
- **Snapshot and delta:** the state sent to clients, usually only the changes since the last version the client acknowledged.
- **Client-side prediction and reconciliation:** the client applies its own input immediately, then corrects itself when the server's answer arrives by replaying inputs not yet processed.
- **Entity interpolation:** other players are drawn a little in the past, between two known snapshots.
- **Lag compensation:** the server rewinds other players to where the shooter saw them when firing.
- **Lockstep and rollback:** clients exchange only inputs and run identical deterministic simulations. Common in strategy and fighting games.
- **Interest management:** send each client only what it could see. This saves bandwidth and defeats some cheats.
- **Fleet and allocation:** a set of warm game server processes, from which a match takes one. Agones does this on Kubernetes and protects allocated servers from being scaled away.

## When to use / scenarios
- **Shooters, sports, action:** authoritative server with prediction, over UDP.
- **Turn-based and card games:** a normal request-response backend with a database and WebSockets. No ticks are needed.
- **Strategy with many units, or fighting games:** lockstep or rollback, because sending inputs is cheaper than sending state.
- **Small cooperative games:** one player hosts through a relay. Accept that the host can cheat and that the match ends when the host leaves.
- **When NOT to build it all:** matchmaking, accounts and server hosting can be bought. Spend your time on what makes your game different.

## How it works / example

### 1. Requirements
**Functional:** sign in, parties, matchmaking, playing, reconnecting, results, rankings, chat, spectating.
**Non-functional:** steady ticks; low delay by region; a crash ends one match only; results are recorded exactly once; resistance to cheating and denial of service.

### 2. Estimation (assumptions)
- 1 million concurrent players in matches of 50: 20,000 game server processes.
- One process uses a full core, and 14 fit on a 16-core machine: about 1,430 machines at the peak.
- 30 snapshots per second of 400 bytes: 96 kbit/s per player, 96 Gbit/s in total. Outgoing traffic is a main cost, so delta compression matters.
- Matches last 20 minutes: about 17 start each second. The control plane has little load.

### 3. API and protocol
```
HTTPS  POST /matchmaking/tickets {mode, party, region_latencies}     -> ticket
WS     ticket -> matched {server_ip, port, session_token}
UDP    client -> server: {seq, inputs since last ack, last snapshot ack}
       server -> client: {tick, last_input_seq, delta snapshot}
HTTPS  game server -> POST /matches/{id}/result  (server identity, idempotent)
```
UDP carries state, because a newer snapshot replaces a lost one. Repeating recent inputs in each packet covers losses. Add a reliable channel for events such as chat and purchases.

### 4. Architecture
```
 client --HTTPS/WS--> gateway -> accounts | matchmaker | inventory | rankings -> databases
    |                                |  match found
    |                                v
    |                         allocator -> fleet per region [ready][ready][allocated]...
    +------------- UDP, near the players ------------> game server (one match, in memory)
                                                         | result, telemetry
                                                         v
                                                queue -> result service
```

### 5. Netcode core
Movement in one dimension is enough to show prediction, reconciliation and rewinding:

```python
from collections import deque

SPEED, HIT_RADIUS = 1.0, 0.6

def step(x, move):                                 # shared by client and server
    return x + SPEED * max(-1, min(1, move))       # clamps a cheating client's input

class Server:
    def __init__(self, players, history=32):
        self.x, self.done, self.tick = dict(players), {p: 0 for p in players}, 0
        self.history = deque(maxlen=history)

    def simulate(self, inputs):
        for player, seq, move in inputs:
            if seq > self.done[player]:            # ignores repeated packets
                self.x[player], self.done[player] = step(self.x[player], move), seq
        self.tick += 1
        self.history.append((self.tick, dict(self.x)))
        return {"tick": self.tick, "x": dict(self.x), "done": dict(self.done)}

    def shoot(self, shooter, target, aimed_at, seen_tick, max_rewind=10):
        oldest = max(self.tick - max_rewind, self.history[0][0])
        tick = min(max(seen_tick, oldest), self.tick)       # never trust the claimed time fully
        past = next(state for t, state in self.history if t == tick)
        return abs(past[target] - aimed_at) <= HIT_RADIUS

class Client:
    def __init__(self, me, x):
        self.me, self.x, self.seq, self.pending = me, x, 0, []

    def press(self, move):
        self.seq += 1
        self.pending.append((self.seq, move))
        self.x = step(self.x, move)                # immediate feedback
        return (self.me, self.seq, move)

    def receive(self, snapshot):
        self.x = snapshot["x"][self.me]            # accept the server's truth
        self.pending = [(s, m) for s, m in self.pending if s > snapshot["done"][self.me]]
        for _, move in self.pending:
            self.x = step(self.x, move)            # replay what it has not processed

server, client = Server({"ann": 0.0, "bob": 10.0}), Client("ann", 0.0)
packets = [client.press(1) for _ in range(5)]
assert client.x == 5.0                             # no waiting for the network
snap = server.simulate(packets[:3])                # two inputs are still travelling
client.receive(snap)
assert server.x["ann"] == 3.0 and client.x == 5.0  # reconciled with no visible jump
client.receive(server.simulate(packets))           # packets repeated: applied once
assert client.x == server.x["ann"] == 5.0 and client.pending == []

for seq in range(1, 6):                            # bob runs while ann aims at an old picture
    server.simulate([("bob", seq, 1)])
seen = server.tick - 3
aimed = dict(server.history)[seen]["bob"]
assert server.shoot("ann", "bob", aimed, seen)                       # hit, as ann saw it
assert not server.shoot("ann", "bob", aimed, server.tick)            # a miss without rewinding

def interpolate(a, b, render_tick):
    (t0, x0), (t1, x1) = a, b
    return x0 + (x1 - x0) * (render_tick - t0) / (t1 - t0)
assert interpolate((10, 4.0), (12, 6.0), 11) == 5.0
print("netcode checks passed")
```

### 6. Matchmaking
Put tickets into a pool for each mode and region. Search near the player's skill and widen the range the longer they wait. Optimise three things that conflict: skill difference, network delay and waiting time. Keep the pool in memory with one owner per partition, which avoids matching a player twice; lost tickets are simply sent again by the client.

### 7. Operating game servers
- **Capacity:** keep a buffer of ready servers per region, sized for matches started during the time a new machine needs to boot. Scale on the buffer, not on CPU.
- **Deployment:** never stop a server with players. Stop allocating to the old version and let matches end ([[health-checks-and-graceful-shutdown]]).
- **Version match:** client and server protocol versions must agree, so matchmaking filters by build.
- **Crash:** the match is lost, or restarted from a periodic checkpoint for long sessions. Return any stake to the players.
- **Results:** sent with the match ID as an idempotency key and retried from local disk or a queue. Only the server's own identity may post them.
- **Denial of service:** hide servers behind relays or filtering, and require a session token in the first packet.

## Trade-offs
- **Higher tick rate:** more precise and responsive; more CPU and bandwidth, and fewer matches per machine.
- **Lag compensation:** fair for the shooter, but the target can be hit just after reaching cover. Limit how far back you rewind.
- **State sync or lockstep:** state sync allows late joining and hides less information from the server; lockstep needs very little bandwidth and full determinism on every device.
- **More regions:** lower delay, and smaller pools with longer waits. Merge them at quiet hours.
- **One process per match or many:** one is simple and isolated; sharing saves memory for small matches.

## Gotchas
- Trusting the client for damage, position, speed or time.
- TCP for movement: one lost packet delays every later one.
- Simulating with the time between frames gives different results at different frame rates. Use a fixed step.
- Saving to a database inside the tick loop. Send it to a background task.
- Garbage-collection pauses that are longer than one tick.
- Testing only on a local network. Add artificial delay, jitter and loss from the first week.
- Launch-day queues: load-test sign-in and matchmaking, not only the match, and keep a login queue ready ([[performance-and-load-testing]]).

## Related
- [[webrtc-and-peer-to-peer-media]] - voice chat, and data channels for browser games
- [[design-leaderboard]] - rankings and seasons
- [[design-ride-sharing]] - a similar matching problem
- [[kubernetes-basics]] - the platform beneath a fleet
- [[networking-fundamentals]] - UDP, latency and packet loss

## References
- Valve, Source Multiplayer Networking: https://developer.valvesoftware.com/wiki/Source_Multiplayer_Networking
- Gabriel Gambetta, Client-side prediction and server reconciliation: https://gabrielgambetta.com/client-side-prediction-server-reconciliation.html
- Gabriel Gambetta, Entity interpolation: https://gabrielgambetta.com/entity-interpolation.html
- Gabriel Gambetta, Lag compensation: https://gabrielgambetta.com/lag-compensation.html
- Agones, Scheduling and autoscaling: https://agones.dev/site/docs/advanced/scheduling-and-autoscaling/
