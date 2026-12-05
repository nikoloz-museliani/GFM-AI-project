# Architecture

## 1. Components

| Component | Location | Responsibility | Authority |
|---|---|---|---|
| Next.js UI | `frontend/` | Georgian UI, 6 pages, SSE timeline, approval UX | None |
| API | `backend/app/api/routes.py` | HTTP, SSE, RBAC checks, serialization | Reads/writes via services |
| Planner | `backend/app/agents/planner.py` | Intent → tool calls → proposed basket | Proposes only |
| Agent tools | `backend/app/agents/tools.py` | Tool schemas + dispatch | Read-only for agent |
| MCP server | `backend/app/mcp/server.py` | Merchant tools over stdio, separate process | Read-only + executor-gated writes |
| MCP client | `backend/app/mcp/client.py` | JSON-RPC over stdio; in-process fallback if spawn fails | Transport only |
| Catalog | `backend/app/merchants/catalog.py` | Search, offers, comparison, delivery | Demo data |
| Optimizer | `backend/app/services/optimizer.py` | Basket construction, totals, savings | Deterministic |
| Firewall | `backend/app/security/firewall.py` | Policy checks, allow/approval/block | Independent of agent |
| Injection scanner | `backend/app/security/injection.py` | Merchant text + agent output scanning | Detection only |
| Mandates | `backend/app/services/mandates.py` | Approve/reject, one-time mandate lifecycle | Human-owned |
| Executor | `backend/app/services/orders.py` | Re-validate, charge, verify, idempotency | Requires executor token |
| Payments | `backend/app/payments/` | Mock + TBC adapters, webhooks, reconciliation | Sandbox |
| Recovery | `backend/app/recovery/engine.py` | Failure classification, re-basket, re-firewall | Deterministic |
| Post-purchase | `backend/app/services/postpurchase.py` | Delivery events, issues, refunds/disputes | Sandbox |
| Audit | `backend/app/services/audit.py` | Append-only SHA-256 hash chain | Append-only |
| Store | `backend/app/models.py`, `db.py` | SQLAlchemy models, SQLite/Postgres | — |

## 2. Request flow

```
User message (Georgian)
  │
  ▼
Planner
  ├─ deterministic parser (default)  ── or ──  LLM tool calling (optional)
  ├─ MCP: search_products / compare_prices / check_stock / calculate_delivery
  ├─ MCP: get_family_budget / get_family_preferences / get_recurring_purchases
  ▼
Proposed basket (merchant, lines, prices, delivery, notes)
  │  ← backend recomputes every price from the catalog
  ▼
Firewall (plain Python, commit audit)
  ├─ block   → run ends, no mandate
  ├─ approval→ order awaiting_approval + one-time mandate
  └─ allow   → executor may charge within policy
  ▼
Human approval (owner/adult with can_approve)
  └─ binds mandate to basket_id + expected_total (+ currency, merchant set, expiry)
  ▼
Executor
  ├─ re-runs firewall at execution time (price drift, stock, duplicates, mandate)
  ├─ creates transaction with idempotency key
  ├─ calls payment adapter (mock sandbox)
  └─ verifies status before declaring success
  ▼
Recovery (if catalog/payment failure)
  ├─ rebuild basket → validate → full firewall → new approval if required
  └─ never blind-retry UNKNOWN
  ▼
Post-purchase
  ├─ tracking events / delivery simulation
  ├─ detect late, missing, status mismatch
  ├─ verified evidence → sandbox refund (confirmed only after provider)
  └─ otherwise → dispute package for the user
  ▼
Memory (history, recurring estimates, notifications)
```

## 3. Why MCP

MCP gives merchant capabilities a **typed, narrow interface** instead of letting the
planner construct SQL or HTTP calls. The same tool contracts can later point at real
merchant APIs without changing the planner or the firewall. The server runs as a
child process (`python -m app.mcp.server`) so a bug in tool code is not the same
process as the API. If the environment cannot spawn it, the client falls back
in-process and records `transport: local` honestly in the run.

## 4. Why the firewall is separate

The planner is probabilistic and may be influenced by merchant text. The firewall is
deterministic, has no tool access, and writes every decision to an append-only log.
It receives only data (items, totals, merchant IDs, mandate, actor type) and returns
allow / requires_approval / block plus rule-level checks. It cannot be edited by the
agent, and the agent cannot call it with `actor_type=commerce_executor`.

## 5. Data model (main tables)

* `families`, `users`, `family_members` — roles and approval rights.
* `family_policies` — budgets, autonomous limit, categories, trusted merchants,
  pharmacy rules.
* `merchants`, `merchant_products`, `products` — demo catalog (5 / 370 / 100).
* `baskets`, `basket_items` — proposed and recovered baskets with price snapshots.
* `orders`, `order_items` — execution state, approval state, failure reason.
* `payment_mandates` — one-time authorization bound to basket/amount/expiry.
* `transactions` — provider refs, status, idempotency key, raw provider payload.
* `refunds`, `order_issues`, `tracking_events` — post-purchase.
* `audit_logs` — seq, prev_hash, entry_hash; triggers reject UPDATE/DELETE.
* `demo_flags`, `notifications`, `agent_runs`, `webhook_events`.

## 6. Deployment topology

Local demo:

```
Next.js :3000  ──rewrite /api/*──▶  FastAPI :8000  ──spawn──▶  MCP server (stdio)
                                        │
                                        └──▶ SQLite file
```

Optional (documented, not executed here): PostgreSQL 16 via `docker-compose.yml`,
same app processes. The schema uses portable SQLAlchemy types; SQLite-specific
triggers are created only for SQLite.
