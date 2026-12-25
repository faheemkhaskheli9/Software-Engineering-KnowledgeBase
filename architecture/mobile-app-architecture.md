---
title: Mobile app architecture
category: architecture
tags: [mobile, android, ios, offline-first, sync, unidirectional-data-flow, staged-rollout, app-release, push]
use_cases:
  - "structure a new Android or iOS app so screens, state and data access stay separate"
  - "make our phone app usable in a tunnel and sync changes afterwards"
  - "choose between native apps, a cross-platform framework and a web app"
  - "old app versions still call our API and we cannot force users to update"
  - "a bad app release is live in the store and there is no rollback button"
status: draft
last_verified: 2026-12-25
sources:
  - https://developer.android.com/topic/architecture
  - https://support.google.com/googleplay/android-developer/answer/6346149
  - https://support.google.com/googleplay/android-developer/answer/16285429
---

# Mobile app architecture

## Summary
A mobile app is a client you cannot redeploy at will. The network is unreliable, the operating system may kill the process at any moment, and people keep old versions for months. Good architecture follows from those three facts: a local database as the source of truth for the screen, state flowing in one direction, a durable queue for writes, and releases protected by staged rollout, remote flags and a server that tolerates every version still in use.

## Key concepts
- **Layers:** UI (screens and state holders), an optional domain layer (reusable rules), and data (repositories over local and remote sources). Dependencies point towards data.
- **Single source of truth:** one owner per piece of data. In an offline-first app that is typically the local database; network responses update it, and the UI only observes it.
- **Unidirectional data flow (UDF):** state goes down to the UI and events go up to the state holder. The screen is a function of one immutable state object ([[frontend-state-management]]).
- **Lifecycle and process death:** the system reclaims background apps. Anything held only in memory is gone when the user returns, so keep drafts on disk and small UI state in the saved-state mechanism.
- **Outbox:** pending writes stored locally, each with a client-made ID, sent by a background worker with retry.
- **Background limits:** the OS decides when deferred work runs, based on battery, network and usage. "Every five minutes" is a wish, not a schedule.
- **Staged rollout:** publish to a percentage of users and raise it. Halting stops new installs of the release; people who already have it keep it.
- **Remote configuration:** flags fetched from your server that turn features off without a store release ([[feature-flags]]).
- **Minimum supported version:** a server-side value that lets the app ask for an update when it is too old.

## When to use / scenarios
- **Field work, travel, messaging, notes:** offline-first with an outbox and explicit conflict rules.
- **Mostly reading a feed or catalogue:** cache-then-refresh; block writes while offline and say so.
- **Payments and stock levels:** the server decides. Show pending states and never claim success locally.
- **Native, cross-platform or web:** native for deep platform integration, widgets, and heavy camera or graphics use. Cross-platform for one team and mostly standard screens. An installable web app when links and instant updates matter more than device features ([[offline-first-and-service-workers]]).
- **When NOT to add layers:** for a small app with a few screens a repository and a state holder are plenty. Skip a domain layer that only forwards calls, and skip full sync when users are online nearly all the time.

## How it works / example
```
 Screen <-- state -- State holder <-- observe -- Repository <-- Local DB  (source of truth)
    \--- event -->        |  -- call -->           |   \--> Outbox -- worker --> API
                                                   \<------- pull changes since cursor --/
```

The core of the data layer, reduced to plain Python: writes are applied locally at once, queued durably, sent idempotently, and merged with changes pulled from the server.

```python
import sqlite3, uuid

class Server:
    def __init__(self):
        self.rows, self.seen, self.rev, self.online = {}, set(), 0, True
        self.drop_reply = False
    def push(self, op_id, note_id, text):
        if not self.online:
            raise ConnectionError
        if op_id not in self.seen:                    # idempotent by client operation ID
            self.seen.add(op_id)
            self.rev += 1
            self.rows[note_id] = (text, self.rev)
        if self.drop_reply:                           # applied, but the phone never hears it
            self.drop_reply = False
            raise ConnectionError
    def pull(self, cursor):
        if not self.online:
            raise ConnectionError
        return [(i, t, r) for i, (t, r) in self.rows.items() if r > cursor], self.rev

class NotesRepository:
    def __init__(self, path, server):
        self.db, self.server = sqlite3.connect(path), server
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS note(id TEXT PRIMARY KEY, text TEXT);
          CREATE TABLE IF NOT EXISTS outbox(seq INTEGER PRIMARY KEY, op TEXT, note TEXT, text TEXT);
          CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v INTEGER);
          INSERT OR IGNORE INTO meta VALUES('cursor', 0);""")
    def save(self, note_id, text):
        with self.db:                                 # row and outbox in one transaction
            self.db.execute("INSERT OR REPLACE INTO note VALUES(?,?)", (note_id, text))
            self.db.execute("INSERT INTO outbox(op,note,text) VALUES(?,?,?)",
                            (str(uuid.uuid4()), note_id, text))
    def read(self):
        return dict(self.db.execute("SELECT id, text FROM note"))
    def sync(self):
        try:
            for seq, op, note, text in self.db.execute(
                    "SELECT seq, op, note, text FROM outbox ORDER BY seq").fetchall():
                self.server.push(op, note, text)
                with self.db:
                    self.db.execute("DELETE FROM outbox WHERE seq=?", (seq,))
            cursor = self.db.execute("SELECT v FROM meta WHERE k='cursor'").fetchone()[0]
            changes, cursor = self.server.pull(cursor)
            with self.db:
                self.db.executemany("INSERT OR REPLACE INTO note VALUES(?,?)",
                                    [(i, t) for i, t, _ in changes])
                self.db.execute("UPDATE meta SET v=? WHERE k='cursor'", (cursor,))
            return True
        except ConnectionError:
            return False                              # the worker retries later

server = Server()
phone, tablet = NotesRepository(":memory:", server), NotesRepository(":memory:", server)
server.online = False
phone.save("n1", "written in a tunnel")
assert phone.read() == {"n1": "written in a tunnel"}  # the UI never waited for the network
assert phone.sync() is False
server.online, server.drop_reply = True, True
assert phone.sync() is False                          # reply lost after the write was applied
assert phone.sync() is True and server.rev == 1       # the retry did not apply it twice
assert tablet.sync() and tablet.read() == phone.read()
print("synced", tablet.read())
```

This version is last-write-wins per note. When two devices edit the same record, send the base revision and let the server report a conflict, or merge by field ([[design-file-sync]], [[design-collaborative-editor]]).

**Release checklist:** automated UI tests on a small device matrix; internal track; staged rollout while watching crash rate and key actions by version; new behaviour behind a remote flag; a fix-forward build with a higher version number ready, because a halted release does not uninstall itself.

## Trade-offs
- **Offline-first or online-first:** offline-first feels instant and survives bad networks; it needs local migrations, conflict rules and sync tests.
- **Native or shared code:** shared code saves duplicated features and adds a framework between you and each new OS version. Sharing only the logic and keeping native UI is a middle way.
- **Thin or thick client:** rules on the server change instantly for everyone; rules in the app work offline but stay wrong until users update.
- **Forced update:** simplifies the API, and locks out people whose phones cannot install the new version. Keep it for security and data-loss cases.

## Gotchas
- API changes must stay additive for as long as old versions are active. Track traffic by app version before removing a field ([[api-versioning-and-evolution]]).
- A crash at start-up runs before remote flags load. Keep start-up code minimal and cache the last known flags.
- Secrets inside an app package can be extracted. Call third parties through your server ([[secrets-management]]).
- Local database migrations run on devices you cannot see, sometimes skipping several versions. Test upgrades from every released schema.
- Push messages can be late, merged or dropped. Use them as a hint to sync, never as the data itself.
- Many phones regaining signal or receiving one push will call at the same moment. Add jitter ([[resilience-patterns]]).
- Device clocks are wrong or altered by users. Do not order edits by them.

## Related
- [[offline-first-and-service-workers]] - the same ideas inside a browser
- [[frontend-state-management]] - one-way state and where to keep it
- [[layered-hexagonal-clean-architecture]] - the general form of these layers
- [[idempotency-and-exactly-once]] - why the outbox can retry safely
- [[feature-flags]] - switching features without a store release

## References
- Android, Guide to app architecture: https://developer.android.com/topic/architecture
- Play Console, staged roll-outs: https://support.google.com/googleplay/android-developer/answer/6346149
- Play Console help on releases: https://support.google.com/googleplay/android-developer/answer/16285429
