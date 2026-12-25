---
title: MCP servers and APIs for AI agents
category: apis
tags: [mcp, model-context-protocol, ai-agents, tool-calling, json-schema, tool-design, prompt-injection, streamable-http, oauth, llm]
use_cases:
  - "expose our internal API as tools that an LLM agent can call"
  - "build an MCP server for a product and decide which tools it should have"
  - "an agent keeps calling our API wrongly or gets huge responses"
  - "let AI agents act for a user without giving them too much power"
status: stable
last_verified: 2026-12-24
applies_to: ["mcp >=2026-07-28", "python >=3.10"]
sources:
  - https://modelcontextprotocol.io/specification/2026-07-28/changelog
  - https://modelcontextprotocol.io/specification/2026-07-28/server/tools
  - https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/main/docs/specification/2026-07-28/changelog.mdx
  - https://json-schema.org/specification
  - https://genai.owasp.org/llm-top-10/
---

# MCP servers and APIs for AI agents

## Summary
The Model Context Protocol (MCP) is an open JSON-RPC protocol through which an AI application discovers and calls tools and reads data offered by a server, so one integration works with many agents. The protocol is the easy part. An agent is an unusual API client: it picks calls from descriptions, reads errors as text, pays for every token returned, and can be steered by hostile content. Design tools around tasks, return small results and actionable errors, and enforce permissions on the server.

## Key concepts
- **Host, client, server:** the host (chat app, IDE, agent) runs a client for each server it connects to.
- **Primitives:** *tools* (model-invoked functions with a JSON Schema input), *resources* (readable data), *prompts* (user-invoked templates).
- **Transports:** `stdio` for a local process, Streamable HTTP for remote servers. The older HTTP+SSE transport is deprecated.
- **Stateless since revision 2026-07-28:** no `initialize` handshake and no session id. Each request carries its protocol version and client capabilities in `_meta`; state across calls travels as an explicit handle in tool arguments.
- **Deprecated in that revision:** roots, sampling and logging. Do not build new servers on them.
- **Tool result vs protocol error:** a failed action returns a normal result with `isError: true` and text the model can act on. JSON-RPC errors are for malformed requests and unknown tools.
- **Tool annotations** (hints such as read-only or destructive) are untrusted unless the server is trusted.
- **Confused deputy:** the agent holds the user's access while reading an attacker's text.

## When to use / scenarios
- Several AI clients need your system, or users want to plug it into their own assistant: build an MCP server.
- One product with its own LLM backend: plain function calling against your code is simpler; add MCP when a second client appears.
- Agents that already have a shell: a documented CLI with `--help` and JSON output is often enough.
- When NOT: a fixed sequence of steps. Write normal code or a workflow ([[durable-execution-and-workflow-engines]]) and use a model only where judgement is needed.

## How it works / example
Design rules, in order of effect:

1. **Tools are tasks, not endpoints.** `refund_order(order_id, reason)` beats exposing five REST calls the agent must chain.
2. **Few, distinct tools.** Overlapping tools get confused with each other. Say in the description when to use one and when not to.
3. **Constrain input:** enums, formats, required fields, no free-form SQL or URLs.
4. **Bound output:** pages with a limit, only useful fields, names next to ids.
5. **Errors that teach:** what was wrong, what is allowed, what to do next.
6. **Safe retries:** idempotency keys on writes ([[idempotency-and-exactly-once]]).
7. **Preview then commit** for destructive actions, with a human approving the commit.

A stripped-down server core, showing validation, bounded output, authorization and an idempotent write:

```python
import json

ORDERS = {f"ord_{i}": {"owner": "ann" if i % 2 else "bob", "status": "paid", "total": 100 * i} for i in range(1, 60)}
REFUNDS = {}                                                            # (user, request_id) -> result
TYPES = {"integer": int, "string": str}

TOOLS = [
    {"name": "list_orders",
     "description": "List the caller's own orders, newest first. Use before refund_order to find the id.",
     "inputSchema": {"type": "object", "additionalProperties": False,
                     "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 20}}}},
    {"name": "refund_order",
     "description": "Refund one paid order in full. Cannot be undone; confirm with the user first.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["order_id", "request_id"],
                     "properties": {"order_id": {"type": "string"}, "request_id": {"type": "string"}}}},
]

def call(user, name, args):
    """`user` comes from the verified access token, never from the model's arguments."""
    schema = next((t["inputSchema"] for t in TOOLS if t["name"] == name), None)
    if schema is None:
        raise LookupError(f"unknown tool {name}")                       # protocol error
    unknown = set(args) - set(schema["properties"])
    missing = set(schema.get("required", [])) - set(args)
    if unknown or missing:
        return error(f"Unknown arguments {sorted(unknown)}, missing {sorted(missing)}.")
    wrong = [k for k, v in args.items() if type(v) is not TYPES[schema["properties"][k]["type"]]]
    if wrong:
        return error(f"Wrong type for {wrong}. Expected {[schema['properties'][k]['type'] for k in wrong]}.")

    if name == "list_orders":
        limit = min(max(args.get("limit", 5), 1), 20)
        mine = [k for k, o in ORDERS.items() if o["owner"] == user][::-1]
        return ok({"orders": [{"id": k, **ORDERS[k]} for k in mine[:limit]], "total": len(mine)})

    key = (user, args["request_id"])                                    # per user, or one could read another's refund
    if key in REFUNDS:                                                  # a retry: same answer, one refund
        if REFUNDS[key]["order_id"] != args["order_id"]:
            return error("request_id was already used for another order. Send a new one for a new refund.")
        return ok(REFUNDS[key])
    order = ORDERS.get(args["order_id"])
    if order is None or order["owner"] != user:                         # same text, so ids cannot be probed
        return error(f"No order {args['order_id']} for this user. Call list_orders to see valid ids.")
    if order["status"] != "paid":
        return error(f"Order is '{order['status']}', only 'paid' orders can be refunded.")
    order["status"] = "refunded"
    REFUNDS[key] = {"order_id": args["order_id"], "refunded": order["total"]}
    return ok(REFUNDS[key])

def ok(data):
    return {"resultType": "complete", "isError": False, "structuredContent": data,
            "content": [{"type": "text", "text": json.dumps(data)}]}

def error(text):
    return {"resultType": "complete", "isError": True, "content": [{"type": "text", "text": text}]}

assert len(call("ann", "list_orders", {"limit": 3})["structuredContent"]["orders"]) == 3
first = call("ann", "refund_order", {"order_id": "ord_1", "request_id": "r1"})
assert first == call("ann", "refund_order", {"order_id": "ord_1", "request_id": "r1"})     # safe retry
assert "list_orders" in call("ann", "refund_order", {"order_id": "ord_2", "request_id": "r2"})["content"][0]["text"]
assert ORDERS["ord_2"]["status"] == "paid"                              # bob's order is untouched
assert call("bob", "refund_order", {"order_id": "ord_1", "request_id": "r1"})["isError"]   # ann's key is not bob's
assert call("ann", "refund_order", {"order_id": "ord_3", "request_id": "r1"})["isError"]   # key reused for another order
assert call("ann", "list_orders", {"limit": "many"})["isError"]
print("ok")
```

Use an official MCP SDK for the wire protocol; the design decisions above stay yours.

Security checklist: verify that the token was issued for this server, and do not forward it to other APIs; request minimal scopes; bind local HTTP servers to localhost and check `Origin` ([[browser-security-cors-csp-headers]]); log every call with user and arguments; treat tool output that contains third-party text as data, never as instructions.

## Trade-offs
- **Task tools vs generic tools:** task tools are safer and more reliable; a generic `run_query` is flexible, and hard to secure or test.
- **Many tools vs few:** every definition costs context on each request and adds confusion; too few forces overloaded parameters.
- **Approval vs autonomy:** confirming everything trains users to click yes. Ask for irreversible or externally visible actions and let reads run freely.
- **Rich vs short results:** short results save tokens but may cause more calls. Return a summary plus a way to fetch detail.

## Gotchas
- Generating one tool per OpenAPI endpoint gives an agent dozens of near-duplicates and low-level steps.
- A tool that reads private data, one that reads untrusted text and one that can send data out are together an exfiltration path. Break the combination.
- Changing a tool's description changes agent behaviour. Version it, review it and run evals as you would for code.
- Relying on "the model will not do that" as access control. Only server-side checks count ([[authorization-models]]).
- Raw stack traces as errors: useless to the model, and they leak internals.
- Tools in unstable order defeat client and prompt caches; the specification asks for a deterministic order.
- Clients and servers upgrade at different times, so check which protocol revisions your target hosts support before dropping an older one.

## Related
- [[rest-api-design]] - the API usually sitting behind the tools.
- [[api-security]] - object-level authorization and resource limits, which matter more with agents.
- [[oauth2-and-oidc]] - delegated access for remote servers.
- [[idempotency-and-exactly-once]] - agents retry, so writes must be safe to repeat.
- [[long-running-operations]] - returning a handle for slow work.
- [[design-rag-chat]] - an LLM product around retrieval and tools.
- See also (AI KB): [AI Knowledge Base index](https://github.com/faheemkhaskheli9/AI-Knowledge-Base/blob/main/INDEX.md) - agents, tool use, prompt injection and evals from the model side.

## References
- Model Context Protocol specification, revision 2026-07-28: "Key Changes" and "Tools".
- JSON Schema specification.
- OWASP Top 10 for LLM Applications (prompt injection, excessive agency).
