---
title: Scenario chooser - what approach for X
category: scenarios
tags: [chooser, decision-guide, index, problem-to-topic, router]
use_cases:
  - "I have a concrete engineering problem and do not know which topic to read"
  - "which approach or pattern should I use for this requirement"
  - "map a project requirement to the right knowledge-base files"
  - "start a system design or architecture decision and find the relevant building blocks"
status: stable
last_verified: 2026-12-24
sources:
  - https://www.oreilly.com/library/view/designing-data-intensive-applications/9781491903063/
  - https://www.oreilly.com/library/view/fundamentals-of-software/9781492043447/
  - https://sre.google/sre-book/table-of-contents/
  - https://bytebytego.com/courses/system-design-interview/a-framework-for-system-design-interviews
---

# Scenario chooser - what approach for X

## Summary
A router from concrete problems and requirements to the topic files that answer them. Find the row closest to your situation, read the linked topics in order, and apply them. For the big cross-cutting decisions there are dedicated guides: [[choosing-a-database]], [[choosing-communication-style]], [[scaling-from-zero-to-millions]], [[choosing-an-auth-approach]], [[choosing-a-caching-strategy]], [[background-jobs-and-queues]], [[choosing-a-multi-tenancy-model]], [[migrating-monolith-to-services]], [[choosing-realtime-updates]], [[choosing-file-and-media-storage]], and [[choosing-a-compute-platform]].

## Key concepts
- Match on the **problem**, not on a technology name. Requirements (latency, consistency, volume, team size) decide the approach.
- Most rows list 2-4 topics: the first is the main answer, the rest are what you will trip over next.
- If two rows apply, start with the one about **correctness or data loss**, then performance, then cost.
- Default to the simplest option that meets stated numbers; get numbers with [[back-of-envelope-estimation]].

## When to use / scenarios
Use this file as the first stop for any "how should we..." question. For "design system X" go to [[system-design-interview-framework]] and check the case studies table below. If nothing fits, use the closest row and say so.

## How it works / example
Read the tables by category. Each row: situation, then topics to read.

### Architecture and structure
| Situation | Read |
|---|---|
| New product, small team, unsure about boundaries | [[monolith-vs-microservices]], [[layered-hexagonal-clean-architecture]] |
| Business rules are complex, language differs per team | [[domain-driven-design]], [[coupling-cohesion-and-design-principles]] |
| Business logic tangled with framework and DB, tests are slow | [[layered-hexagonal-clean-architecture]], [[unit-testing-and-test-doubles]], [[solid-principles]] |
| One action must trigger many independent side effects | [[event-driven-architecture]], [[message-queues-and-streams]], [[idempotency-and-exactly-once]] |
| Need full audit trail or separate read/write shapes | [[cqrs-and-event-sourcing]], [[event-driven-architecture]] |
| Who changed this record and what was it on a past date; soft delete and restore | [[audit-logs-and-temporal-data]], [[data-modeling-and-schema-design]], [[privacy-and-pii-handling]] |
| Spiky or low traffic, tiny ops team | [[serverless-architecture]], [[twelve-factor-app]] |
| Make a service portable and cloud-ready | [[twelve-factor-app]], [[containers-and-docker]], [[kubernetes-basics]] |
| Choose how services talk | [[choosing-communication-style]], [[rest-api-design]], [[grpc-and-protobuf]] |
| Split an existing monolith into services incrementally | [[migrating-monolith-to-services]], [[monolith-vs-microservices]], [[distributed-transactions-and-sagas]] |
| Slow work (emails, reports, media) should leave the request path | [[background-jobs-and-queues]], [[message-queues-and-streams]], [[idempotency-and-exactly-once]] |
| Many customers share one SaaS, data must stay isolated | [[choosing-a-multi-tenancy-model]], [[authorization-models]], [[partitioning-and-sharding]] |
| Order, payment or ticket lifecycle; tangle of status booleans | [[state-machines]], [[domain-driven-design]] |
| Business rules hard to test without mocks, DB or network | [[functional-core-imperative-shell]], [[dependency-injection]], [[unit-testing-and-test-doubles]] |
| Swap algorithms, wrap a third-party SDK, add retries or caching around calls | [[design-patterns-gof]], [[dependency-injection]] |
| Shared internal package: change signatures without breaking callers | [[library-api-design]], [[api-versioning-and-evolution]] |
| Where to run it: VMs, containers, Kubernetes, functions or PaaS | [[choosing-a-compute-platform]], [[serverless-architecture]], [[kubernetes-basics]] |
| Phone app that works offline and ships through app stores | [[mobile-app-architecture]], [[offline-first-and-service-workers]] |
| Users write their own formulas or rules | [[compilers-and-interpreters]] |
| Reuse native code in the browser, or run untrusted plug-ins | [[webassembly]] |
| Every team builds its own buttons; dark mode or a second brand | [[design-systems-and-component-libraries]] |

### Data
| Situation | Read |
|---|---|
| Pick a datastore | [[choosing-a-database]], [[sql-vs-nosql]], [[data-modeling-and-schema-design]] |
| Queries are slow | [[database-indexing]], [[orm-and-n-plus-one]], [[caching-strategies]] |
| Concurrent updates corrupt data, double bookings, lost updates | [[transactions-and-isolation-levels]], [[idempotency-and-exactly-once]] |
| Change a schema with zero downtime | [[schema-migrations]], [[deployment-strategies]] |
| Analytics and reporting on large data | [[data-warehousing-and-olap]], [[batch-and-stream-processing]] |
| Process events or logs continuously | [[batch-and-stream-processing]], [[message-queues-and-streams]] |
| Keep a search index, cache or warehouse in sync with the main database | [[change-data-capture]], [[batch-and-stream-processing]], [[idempotency-and-exactly-once]] |
| Add or change fields in events or stored files without breaking other teams' consumers | [[schema-evolution-and-serialization]], [[api-versioning-and-evolution]], [[message-queues-and-streams]] |
| Requests wait for DB connections, or "too many clients" after scaling out | [[database-connection-pooling]], [[capacity-planning-and-autoscaling]] |
| Dashboards show wrong numbers after an upstream change; bad, duplicate or stale batches reach reports or ML training | [[data-quality-and-data-contracts]], [[schema-evolution-and-serialization]], [[batch-and-stream-processing]] |
| Full-text or relevance search | [[search-systems]], [[choosing-a-database]] |
| Garbled characters (mojibake), emoji cut in half, lookalike strings | [[strings-and-text-encoding]] |
| Totals off by a cent, money stored as floats, splits that do not add up | [[floating-point-and-money]], [[data-modeling-and-schema-design]], [[design-payment-system]] |
| Store images, videos, backups | [[blob-object-storage]], [[cdn-and-edge]] |
| Payloads, logs or backups too large; many small messages; zip bombs in uploads | [[data-compression]], [[web-performance]], [[cloud-cost-optimization]] |
| User uploads: validate, process, serve public or private files | [[choosing-file-and-media-storage]], [[blob-object-storage]], [[cdn-and-edge]] |
| The database ignores an index, or a query suddenly got slow; read an EXPLAIN plan | [[query-optimization-and-explain]], [[database-indexing]] |
| Analytics tables as Parquet files on object storage, shared by several query engines, with updates and deletes | [[lakehouse-and-table-formats]], [[data-warehousing-and-olap]] |
| Appointments, recurring events, local days and clock changes | [[dates-times-and-time-zones]] |
| Central data team is a bottleneck for every analytics request | [[data-mesh]] |

### APIs
| Situation | Read |
|---|---|
| Public HTTP API for third parties | [[rest-api-design]], [[api-versioning-and-evolution]], [[pagination-filtering-sorting]] |
| Internal service-to-service, strict contracts, streaming | [[grpc-and-protobuf]], [[integration-and-contract-testing]] |
| Many clients with different data needs | [[graphql]], [[rest-api-design]] |
| Notify customers' systems about events | [[webhooks]], [[idempotency-and-exactly-once]] |
| Evolving an API without breaking clients | [[api-versioning-and-evolution]] |
| Large result sets and listing endpoints | [[pagination-filtering-sorting]] |
| One entry point for auth, routing, throttling | [[api-gateway-and-service-mesh]], [[rate-limiting]] |
| Let AI agents or LLM assistants call our system; build an MCP server | [[mcp-and-agent-facing-apis]], [[api-security]], [[oauth2-and-oidc]] |
| Right Cache-Control and ETag headers; two clients overwrite each other's update | [[http-caching]], [[caching-strategies]], [[rest-api-design]] |
| Consumers break when an event's fields change | [[asyncapi-and-event-contracts]] |

### Scaling and performance
| Situation | Read |
|---|---|
| Growing from one server to millions of users | [[scaling-from-zero-to-millions]] |
| Distribute traffic across servers | [[load-balancing]], [[consistent-hashing]] |
| Reads dominate and the DB is the bottleneck | [[caching-strategies]], [[replication]], [[database-indexing]] |
| Single DB cannot hold the data or write rate | [[partitioning-and-sharding]], [[consistent-hashing]] |
| Global users, static assets, latency | [[cdn-and-edge]], [[caching-strategies]] |
| Absorb bursts, smooth load | [[message-queues-and-streams]], [[rate-limiting]], [[capacity-planning-and-autoscaling]] |
| Where and how to cache (HTTP, CDN, in-process, Redis) | [[choosing-a-caching-strategy]], [[caching-strategies]], [[cdn-and-edge]] |
| Live updates, chat, presence | [[realtime-websockets-sse]], [[design-chat-system]] |
| Polling vs SSE vs WebSockets for live updates | [[choosing-realtime-updates]], [[realtime-websockets-sse]] |
| Need ids that are unique across machines | [[unique-id-generation]] |
| Count uniques, dedup or find top items in huge streams with fixed memory | [[probabilistic-data-structures]], [[batch-and-stream-processing]] |
| Find things near a location (drivers, stores) or group events by map area | [[geospatial-indexing]], [[database-indexing]], [[design-ride-sharing]] |
| Estimate size, QPS, storage | [[back-of-envelope-estimation]] |
| Code is slow or memory-hungry | [[big-o-complexity]], [[memory-and-performance]], [[concurrency-and-parallelism]] |
| SPA vs server rendering vs static site; slow first paint or empty pages for crawlers | [[rendering-strategies-csr-ssr-ssg]], [[browser-rendering-and-core-web-vitals]], [[cdn-and-edge]] |
| Same API data shows different values on one screen; global store copies the backend; filters lost on reload | [[frontend-state-management]], [[caching-strategies]], [[rendering-strategies-csr-ssr-ssg]] |
| Web app must work offline or on flaky networks; queue edits and sync; users stuck on an old service worker | [[offline-first-and-service-workers]], [[frontend-state-management]], [[idempotency-and-exactly-once]] |
| Pick a data structure or algorithm for an in-memory problem | [[core-data-structures]], [[algorithm-patterns]], [[graph-algorithms]] |
| Server falls over with many idle connections; threads vs event loop | [[processes-threads-and-io-models]], [[concurrency-and-parallelism]] |
| Several teams block each other releasing one web app; split a frontend | [[micro-frontends]], [[monorepo-vs-polyrepo]] |
| Change DNS or move a domain without downtime; some users still reach the old server | [[dns]], [[cdn-and-edge]] |
| Process killed or swapping, memory numbers do not add up | [[virtual-memory-and-paging]], [[memory-and-performance]] |
| CPU is high and nobody knows which code causes it | [[profiling-and-benchmarking]] |
| Add voice or video calls | [[webrtc-and-peer-to-peer-media]] |

### Distributed systems and reliability
| Situation | Read |
|---|---|
| Choose consistency vs availability | [[cap-and-pacelc]], [[consistency-models]] |
| Replicas disagree, stale reads | [[replication]], [[consistency-models]], [[time-clocks-and-ordering]] |
| Multi-service business transaction | [[distributed-transactions-and-sagas]], [[idempotency-and-exactly-once]] |
| Multi-step process with long waits (approvals, reminders) must survive crashes and deploys; retry cron jobs everywhere | [[durable-execution-and-workflow-engines]], [[distributed-transactions-and-sagas]], [[idempotency-and-exactly-once]] |
| Replicas silently drift apart; verify a copy or migration matches; prove a record is in an append-only log | [[merkle-trees-and-anti-entropy]], [[replication]], [[design-key-value-store]] |
| Leader election, locks, agreement | [[consensus-raft-paxos]], [[time-clocks-and-ordering]] |
| Cluster membership and failure detection without a coordinator | [[gossip-and-failure-detection]], [[failure-modes-and-fallacies]], [[consistent-hashing]] |
| Dependency is slow or down, cascading failure | [[resilience-patterns]], [[failure-modes-and-fallacies]] |
| Traffic spike makes every request time out; queues grow without bound | [[backpressure-and-load-shedding]], [[resilience-patterns]], [[rate-limiting]] |
| Intermittent timeouts or connection resets between services | [[networking-fundamentals]], [[resilience-patterns]] |
| Retries produce duplicates | [[idempotency-and-exactly-once]], [[resilience-patterns]] |
| Know when the system is unhealthy | [[observability-logs-metrics-traces]], [[slis-slos-error-budgets]] |
| Ship safely and roll back | [[deployment-strategies]], [[ci-cd-pipelines]] |
| A config push broke every instance; change limits or timeouts at runtime safely; ConfigMap change not picked up | [[configuration-management]], [[feature-flags]], [[deployment-strategies]] |
| Errors spike during deploys or scale-in; health checks restart the whole fleet | [[health-checks-and-graceful-shutdown]], [[kubernetes-basics]], [[load-balancing]] |
| Run containers in production | [[containers-and-docker]], [[kubernetes-basics]], [[infrastructure-as-code]] |
| Outage happened | [[incident-response-and-postmortems]], [[observability-logs-metrics-traces]] |
| Prove timeouts, retries and failover work before an outage does | [[chaos-engineering]], [[resilience-patterns]], [[slis-slos-error-budgets]] |
| Survive a region outage, serve users on several continents, keep data in-country | [[multi-region-architecture]], [[replication]], [[backup-and-disaster-recovery]] |
| How many servers will we need | [[capacity-planning-and-autoscaling]], [[back-of-envelope-estimation]] |
| Cloud bill grows faster than traffic; commit, use spot or rightsize | [[cloud-cost-optimization]], [[capacity-planning-and-autoscaling]], [[serverless-architecture]] |
| User saves, reloads and sees the old value (read-your-own-writes) | [[replication]], [[consistency-models]] |
| Concurrent edits from offline devices or several regions must merge without losing one | [[crdts-and-conflict-resolution]], [[offline-first-and-service-workers]], [[replication]] |
| Too many pages, or outages nobody was paged for | [[on-call-and-alerting]] |

### Security
| Situation | Read |
|---|---|
| Review a web app for vulnerabilities | [[owasp-top-10]], [[threat-modeling]] |
| Browser blocks cross-origin API calls; add CSP and security headers | [[browser-security-cors-csp-headers]], [[authentication-and-sessions]] |
| Malformed or hostile request data reaches business logic; mass assignment, path traversal | [[input-validation-and-parsing]], [[owasp-top-10]], [[rest-api-design]] |
| Pick an auth approach (sessions, JWT, OIDC/SSO, API keys, mTLS) | [[choosing-an-auth-approach]], [[authentication-and-sessions]], [[oauth2-and-oidc]] |
| Login, sessions, passwords, MFA | [[authentication-and-sessions]], [[cryptography-and-tls]] |
| Login with Google, API access delegation | [[oauth2-and-oidc]] |
| Who can do what (roles, ownership, tenants) | [[authorization-models]] |
| API keys and credentials management | [[secrets-management]] |
| New feature touching sensitive data | [[threat-modeling]], [[cryptography-and-tls]] |
| User can open another customer's record by changing an id; review an API before launch | [[api-security]], [[authorization-models]], [[owasp-top-10]] |
| Passwordless login with fingerprint, face or security key | [[passkeys-and-webauthn]], [[authentication-and-sessions]] |
| Replace the VPN; internal services trust anything on the network | [[zero-trust-architecture]], [[authorization-models]], [[api-gateway-and-service-mesh]] |
| Patterns or long strings from users hang a regex | [[regular-expressions]] |
| A customer asks for SOC 2, ISO 27001 or PCI evidence | [[compliance-and-soc2]] |

### Testing and practices
| Situation | Read |
|---|---|
| What tests should we write | [[testing-strategy-and-pyramid]], [[unit-testing-and-test-doubles]] |
| Services break each other | [[integration-and-contract-testing]] |
| Hard-to-specify logic, parsers, invariants | [[property-based-and-fuzz-testing]] |
| A test fails sometimes and passes on rerun | [[flaky-tests]] |
| High coverage, but do the tests catch bugs | [[mutation-testing]] |
| Catch type errors and bug patterns before tests; add a linter or type checker to legacy code | [[static-analysis-and-type-checking]], [[ci-cd-pipelines]] |
| Lock down legacy output before refactoring | [[snapshot-and-golden-testing]], [[refactoring-and-code-smells]] |
| Fixtures break on every model change; safe production-like test data | [[test-data-management]] |
| Will it handle launch day | [[performance-and-load-testing]], [[capacity-planning-and-autoscaling]] |
| Does this change actually improve conversion; how many users and days the A/B test needs | [[ab-testing-and-experimentation]], [[feature-flags]], [[observability-logs-metrics-traces]] |
| Requirements unclear, want executable specs | [[tdd-and-bdd]] |
| Messy code, hard to change | [[refactoring-and-code-smells]], [[clean-code-and-naming]], [[technical-debt-management]] |
| Team branching and release flow | [[git-workflows-and-branching]], [[ci-cd-pipelines]] |
| One repository or many; monorepo CI runs everything on every change | [[monorepo-vs-polyrepo]], [[ci-cd-pipelines]], [[git-workflows-and-branching]] |
| Every team builds its own CI, deploy and monitoring; new services take weeks; nobody knows who owns a service | [[platform-engineering-and-developer-platforms]], [[ci-cd-pipelines]], [[infrastructure-as-code]] |
| Improve review quality | [[code-review]] |
| Use Claude, ChatGPT, Copilot or coding agents to speed up development safely | [[ai-assisted-software-development]], [[code-review]], [[tdd-and-bdd]] |
| Record why we chose X | [[architecture-decision-records]], [[documentation-practices]] |
| Planning and estimating work | [[estimation-and-planning]], [[agile-scrum-kanban]] |
| Choose error handling approach | [[error-handling-strategies]] |
| Browser tests for signup, checkout and other critical journeys | [[end-to-end-and-ui-testing]], [[testing-strategy-and-pyramid]], [[flaky-tests]] |
| Find the cause of a bug; which commit broke it; cannot reproduce it | [[debugging-methodology]], [[observability-logs-metrics-traces]] |
| Vague request; write a spec, design doc or RFC before building | [[requirements-and-design-docs]], [[architecture-decision-records]] |
| Prove that delivery is getting faster or safer | [[dora-metrics-and-delivery-performance]] |
| Every feature needs several teams | [[team-topologies-and-conways-law]] |
| May we use or publish code under this license | [[open-source-licensing]] |
| Slow builds, or builds that differ between machines | [[build-systems-and-caching]] |

### Case studies (design system X)
| Design | Read |
|---|---|
| Short links | [[design-url-shortener]] |
| Messaging app | [[design-chat-system]] |
| Social timeline | [[design-news-feed]] |
| Push/email/SMS | [[design-notification-system]] |
| Search-engine crawler | [[design-web-crawler]] |
| YouTube/Netflix style | [[design-video-streaming]] |
| Uber/Lyft style | [[design-ride-sharing]] |
| Payments and ledgers | [[design-payment-system]] |
| Distributed KV store | [[design-key-value-store]] |
| Several users edit one document at once (Google Docs style) | [[design-collaborative-editor]] |
| Files appear on all of a user's devices (Dropbox style) | [[design-file-sync]] |
| Run delayed, recurring or cron jobs reliably | [[design-job-scheduler]] |
| Collect metrics and logs from every service, dashboards, alerts | [[design-metrics-logging-pipeline]] |
| Chat answers grounded in private documents (LLM + retrieval) | [[design-rag-chat]] |
| Shared quota service for an API fleet | [[design-rate-limiter]] |
| Suggestions as the user types (typeahead) | [[design-search-autocomplete]] |
| Sell limited seats under contention without double booking | [[design-ticket-booking]] |
| Any new design | [[system-design-interview-framework]] |
| Rank players or sellers, top 100 and "my rank" | [[design-leaderboard]] |
| Count clicks or usage events per minute for dashboards and billing | [[design-ad-click-aggregator]] |
| Stock or crypto exchange, order matching | [[design-stock-exchange]] |
| Maps, routing and navigation | [[design-maps-navigation]] |
| Mailbox or bulk email sending | [[design-email-service]] |
| Distributed cache (Redis/Memcached style) | [[design-distributed-cache]] |
| Object storage (S3 style) | [[design-object-storage]] |
| Online judge, code playground, untrusted code | [[design-online-judge]] |
| Multiplayer game servers and matchmaking | [[design-multiplayer-game-backend]] |
| Shop checkout, stock and flash sales | [[design-ecommerce-checkout-inventory]] |

## Trade-offs
- Tables compress nuance; read the linked topic's "When NOT" section before committing.
- Some rows are symptoms with several causes (e.g. "slow"): measure first ([[observability-logs-metrics-traces]]).
- Reading breadth vs depth: for a design review, read the main topic fully and skim the rest.

## Gotchas
- Choosing the technology first ("we will use Kafka") then hunting for a problem. Start from the requirement row.
- Skipping the estimation step. Many "scale" rows are moot at your real numbers.
- Using the case studies as templates rather than as worked examples of the trade-offs.
- Treating this table as complete; combine rows when a requirement has several facets.

## Related
- [[scaling-from-zero-to-millions]] - ordered growth path across many of these rows.
- [[choosing-a-database]] - the data decision in detail.
- [[choosing-communication-style]] - the interaction-style decision in detail.
- [[choosing-an-auth-approach]], [[choosing-a-caching-strategy]], [[background-jobs-and-queues]], [[choosing-a-multi-tenancy-model]], [[migrating-monolith-to-services]], [[choosing-realtime-updates]], [[choosing-file-and-media-storage]] - further problem-to-approach guides.
- [[system-design-interview-framework]] - structured method for open-ended design.
- [[monolith-vs-microservices]] - the first architecture decision most projects face.
- [[owasp-top-10]] - the security baseline that applies to every row.
- See also (AI KB): [AI scenario chooser](https://github.com/faheemkhaskheli9/AI-Knowledge-Base/blob/main/scenarios/scenario-chooser.md) - the same router for LLM and ML features (RAG, agents, model choice, serving, evals).

## References
- Martin Kleppmann, *Designing Data-Intensive Applications* (1st ed., 2017), Part II "Distributed Data" (ch. 5-9) and Part III "Derived Data" (ch. 10-12).
- Mark Richards and Neal Ford, *Fundamentals of Software Architecture* (1st ed., 2020), Part II "Architecture Styles", ch. 18 "Choosing the Appropriate Architecture Style".
- Betsy Beyer et al., *Site Reliability Engineering* (sre.google), Part III "Practices".
- Alex Xu, *System Design Interview - An Insider's Guide*, vol. 1, ch. 3 "A Framework for System Design Interviews".
