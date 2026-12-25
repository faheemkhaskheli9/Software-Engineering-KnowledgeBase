---
title: WebRTC and real-time media (P2P, SFU, MCU)
category: system-design
tags: [webrtc, video-calls, sfu, mcu, stun, turn, ice, nat-traversal, realtime, media]
use_cases:
  - "add one-to-one video calls to our web app"
  - "group calls break down once more than a few people join"
  - "calls connect at home but fail on corporate networks"
  - "choose between WebRTC, WebSockets and HLS for live audio or video"
  - "estimate the bandwidth and servers needed for video meetings"
status: draft
last_verified: 2026-12-25
sources:
  - https://datatracker.ietf.org/doc/html/rfc8835
  - https://developer.mozilla.org/en-US/docs/Web/API/WebRTC_API/Protocols
  - https://developer.mozilla.org/en-US/docs/Web/API/WebRTC_API/Connectivity
  - https://www.freecodecamp.org/news/how-webrtc-scales-signaling-nat-traversal-and-the-mesh-sfu-mcu-tradeoff/
---

# WebRTC and real-time media (P2P, SFU, MCU)

## Summary
WebRTC lets browsers and apps exchange encrypted audio, video and data with the low delay a conversation needs, directly between peers when the network allows it. You must still build signalling (how peers find each other), run STUN and TURN servers for NAT traversal, and choose a topology. Peer-to-peer mesh works for two or three people; larger calls send one stream to a selective forwarding unit (SFU) that relays it. For one-way broadcast to a big audience, a CDN and HTTP streaming are cheaper.

## Key concepts
- **Signalling:** exchanging session descriptions and network candidates. WebRTC deliberately leaves it to you; a WebSocket is usual ([[realtime-websockets-sse]]).
- **Offer and answer (SDP):** each side lists its codecs, streams and security fingerprints.
- **ICE:** gathers possible addresses (local, public, relayed), tests pairs and picks one that works.
- **STUN:** tells a client its public address and port. Light and cheap.
- **TURN:** relays all media when no direct path exists, as with strict corporate firewalls or some NAT types. It carries the full bandwidth, so it dominates cost.
- **Transport:** media runs over SRTP, normally on UDP, and data channels over SCTP inside DTLS. Encryption is mandatory.
- **UDP on purpose:** for speech, a late packet is worthless. Receivers use a **jitter buffer**, hide small losses, and adapt bitrate instead of waiting for retransmission.
- **Mesh, SFU, MCU:** everyone sends to everyone; a server forwards streams without decoding; a server decodes and mixes into one stream.
- **Simulcast and SVC:** the sender offers several quality layers, and the SFU gives each receiver the one that fits its link and window size.

## When to use / scenarios
- **One-to-one calls, telehealth, support:** peer to peer with TURN as a fallback.
- **Meetings and classes:** an SFU. Forward video only for visible participants and the active speakers.
- **Old hardware phones, or recording to a single file:** mixing on a server (MCU), at least for that output.
- **Remote control and fast game state:** data channels configured as unordered and unreliable ([[design-multiplayer-game-backend]]).
- **When NOT to use it:** for chat or notifications, use WebSockets or SSE. For a broadcast where several seconds of delay are fine, use HLS or DASH through a CDN ([[design-video-streaming]]). If calls are not your product, a hosted service is usually cheaper than running media servers in many regions.

## How it works / example
```
 A                       signalling server                      B
 |-- offer (SDP) ------------->|--------------------------------->|
 |<----------------------------|<------------- answer (SDP) ------|
 |-- ICE candidates ---------->|--------------------------------->|   (trickled as found)
 |   ask STUN: "what is my public address?"                       |
 |<======== connectivity checks, then DTLS handshake ============>|
 |<======== SRTP media, direct (or through TURN) ================>|

 mesh: n-1 uploads each      SFU: 1 upload, n-1 downloads     MCU: 1 up, 1 down, server mixes
```

Sizing decides the topology. This compares streams per client and the bandwidth the servers must pay for:

```python
def plan(topology, people, mbps=1.5, turn_share=0.2):
    """turn_share is an assumption: measure your own share of relayed sessions."""
    others = people - 1
    if topology == "mesh":
        pair_streams = people * others
        return {"up": others * mbps, "down": others * mbps,
                "server_out": pair_streams * mbps * turn_share, "transcodes": 0}
    if topology == "sfu":
        return {"up": mbps, "down": others * mbps,
                "server_out": people * others * mbps, "transcodes": 0}
    if topology == "mcu":
        return {"up": mbps, "down": mbps, "server_out": people * mbps, "transcodes": people}
    raise ValueError(topology)

for n in (2, 4, 10):
    for topology in ("mesh", "sfu", "mcu"):
        p = plan(topology, n)
        print(f"{n:>2} {topology:4} up {p['up']:5.1f} down {p['down']:5.1f} "
              f"server {p['server_out']:6.1f} Mbit/s transcodes {p['transcodes']}")

assert plan("mesh", 10)["up"] == 13.5            # beyond many home uplinks
assert plan("sfu", 10)["up"] == 1.5
assert plan("sfu", 20)["server_out"] / plan("sfu", 10)["server_out"] > 4   # quadratic

def sfu_layers(receiver_mbps, visible, layers=(0.15, 0.5, 1.5)):
    """Active speaker (first) gets the best layer that still leaves everyone the lowest."""
    spare = receiver_mbps - layers[0] * len(visible)
    if spare < 0:
        return {p: layers[0] for p in visible[: int(receiver_mbps / layers[0] + 1e-9)]}
    chosen = {}
    for person in visible:
        best = max(l for l in layers if l - layers[0] <= spare + 1e-9)
        spare -= best - layers[0]
        chosen[person] = best
    return chosen

got = sfu_layers(2.5, ["speaker", "b", "c", "d"])
print(got)
assert got["speaker"] == 1.5 and sum(got.values()) <= 2.5 and len(got) == 4
```

The browser side, assuming `signal` sends and receives JSON through your own server:

```js
const pc = new RTCPeerConnection({ iceServers: [
  { urls: "stun:stun.example.com" },
  { urls: "turns:turn.example.com:443?transport=tcp", username, credential }] });
const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: true });
stream.getTracks().forEach(t => pc.addTrack(t, stream));
pc.onicecandidate = e => e.candidate && signal.send({ candidate: e.candidate });
pc.ontrack = e => { remoteVideo.srcObject = e.streams[0]; };
await pc.setLocalDescription(await pc.createOffer());
signal.send({ sdp: pc.localDescription });
```

**Architecture for many meetings:** a stateless signalling and room service, media servers placed near users, and each room assigned to one SFU by load. Very large or worldwide rooms cascade several SFUs, with one link between regions instead of one per participant.

## Trade-offs
- **Mesh:** no media server and lowest delay; upload and encoding work grow with every participant.
- **SFU:** low server CPU and per-person quality; clients decode several streams, and egress grows with the square of the room size.
- **MCU:** kindest to weak clients; expensive decoding and encoding, extra delay, and one layout for all.
- **End-to-end encryption:** plain WebRTC is encrypted hop by hop, so an SFU could read the media. A second layer of frame encryption fixes that and prevents server-side recording and transcription.

## Gotchas
- Works on one laptop, fails in the field: no TURN server, or TURN offered only over UDP. Offer TLS on port 443 as well.
- TURN credentials in public code get used by strangers at your cost. Issue short-lived ones per user.
- Camera and microphone access needs HTTPS and a user's permission. Handle refusal and missing devices.
- When a phone moves from Wi-Fi to mobile data, the path dies. Restart ICE instead of dropping the call.
- Media servers hold live state: drain rooms before a deploy, and scale on bandwidth and packet rate rather than CPU alone.
- Echo, noise and bad audio end calls sooner than bad video. Protect audio bitrate first.
- Collect `getStats()` data (loss, jitter, round trip, relay use) from the first release. Complaints cannot be diagnosed without it.

## Related
- [[realtime-websockets-sse]] - signalling, chat and presence next to the call
- [[choosing-realtime-updates]] - picking a transport by requirement
- [[design-video-streaming]] - one-to-many delivery through a CDN
- [[networking-fundamentals]] - UDP, NAT and latency
- [[design-chat-system]] - rooms, presence and message history

## References
- RFC 8835, Transports for WebRTC: https://datatracker.ietf.org/doc/html/rfc8835
- MDN, WebRTC protocols: https://developer.mozilla.org/en-US/docs/Web/API/WebRTC_API/Protocols
- MDN, WebRTC connectivity: https://developer.mozilla.org/en-US/docs/Web/API/WebRTC_API/Connectivity
- freeCodeCamp, How WebRTC scales: https://www.freecodecamp.org/news/how-webrtc-scales-signaling-nat-traversal-and-the-mesh-sfu-mcu-tradeoff/
