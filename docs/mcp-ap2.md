# MCP tools and AP2-inspired mandates

## 1. MCP server

`backend/app/mcp/server.py` is a JSON-RPC 2.0 server over stdio. It implements:

* `initialize`
* `tools/list`
* `tools/call`

The API spawns `python -m app.mcp.server` as a child process
(`MCPClient.start()`), performs the handshake, and closes the process on shutdown.
If spawning fails, `MCPClient` falls back to an in-process dispatcher and records
`transport: local` plus a visible note in the agent run. The tested demo uses the
real stdio transport (`transport: stdio`).

Why a separate process:

* Tool code cannot import the API's in-memory objects accidentally.
* A crash in a merchant tool does not take down the API.
* The boundary mirrors a future remote MCP deployment.

## 2. Tool catalog

Read tools (agent-accessible):

| Tool | Input | Output |
|---|---|---|
| `search_products` | `query`, `category?`, `merchant_id?`, `max_price?`, `limit?` | `{results: [{product, merchant, price, stock, ...}]}` |
| `get_product_details` | `product_id` | product + offers |
| `get_merchant_info` | `merchant_id` | verification, delivery terms, rating |
| `compare_prices` | `product_id` | offers sorted by effective price |
| `check_stock` | `merchant_id`, `product_id`, `quantity` | available, stock |
| `calculate_delivery` | `merchant_id`, `subtotal` | fee, free-delivery threshold |
| `calculate_basket` | `items` | authoritative line totals + delivery |
| `get_family_budget` | — | monthly/weekly/autonomous state |
| `get_family_preferences` | — | categories, brands, notes |
| `get_recurring_purchases` | — | estimated recurring items |
| `get_order_status` | `order_id` | status, total, approval state |

Write tools (executor-only):

| Tool | Extra required input | Purpose |
|---|---|---|
| `create_order` | `executor_token` | create a draft order from a basket |
| `cancel_order` | `executor_token` | cancel an unpaid order |
| `request_refund` | `executor_token` | create a sandbox refund request |

`_executor_ok` compares the token using a constant-time comparison against
`settings.executor_token`. A denied call writes an audit entry
(`tool_permission_denied`, result `block`) and returns a structured error. The agent
never receives the token: it is not in the prompt, the tool schema only declares it
as a string, and the planner's tool loop never injects it.

## 3. AP2-inspired mandate model

AP2 (Agent Payments Protocol) separates **intent**, **cart**, and **payment** with
verifiable mandates. This MVP implements the same idea in a single backend, without
cryptographic credentials:

```
Agent proposal ──▶ Basket (basket_id, items, total, currency)
                        │
                        ▼
              Firewall decision (allow / approval / block)
                        │
                        ▼
         Human approval ──▶ PaymentMandate
                             ├─ mandate_id
                             ├─ family_id / user_id (approver)
                             ├─ basket_id
                             ├─ amount + currency
                             ├─ merchant_ids
                             ├─ policy_version / expiry
                             └─ approval_status = approved
                        │
                        ▼
         Executor checks mandate at payment time
         (amount, basket, merchant, expiry, single use)
                        │
                        ▼
                    Transaction
```

Properties enforced in code:

1. **Bound amount.** The executor compares the total to the mandate amount; a
   changed basket must be re-approved.
2. **Bound basket.** `basket_id` must match the order's basket.
3. **Bound merchants.** The mandate stores the merchant set; a substituted merchant
   is refused (`mandate_merchant`).
4. **Bound family/user.** Another family cannot use the mandate.
5. **Expiry.** Short-lived; `expire_stale_mandates` sweeps expired rows.
6. **Single use.** A second payment finds an existing transaction and is treated as
   a duplicate.
7. **Currency.** GEL only; a mismatch blocks.
8. **Policy version.** If policy changed after approval, the mandate is refused and
   re-approval is required.

What is **not** implemented (P2): verifiable credentials, signatures, DID keys,
cross-provider mandate exchange. The demo is intentionally a server-side reference
implementation, not a protocol implementation.

## 4. Example MCP exchange

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"family-ai","version":"1.0"}}}
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_products","arguments":{"query":"ბანანი","limit":3}}}
```

Response shape:

```json
{"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"{\"results\":[...]}"}],"isError":false}}
```

The client unwraps `result.content[0].text` and parses it as JSON.

## 5. Why the agent cannot use write tools even if it tries

Three independent layers:

1. The planner's system prompt and tool loop only expose read tools to the model.
2. The MCP dispatcher rejects write tools without the executor token.
3. The firewall rejects any payment evaluation with `actor_type=agent`.

A compromised model would need to guess a secret it never sees, and even then the
firewall would reject the actor type. This is defense in depth, not a claim that
prompt injection is solved.
