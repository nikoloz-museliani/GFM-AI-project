# Security model

This document is the threat model for the hackathon MVP. It states what the system
defends against, how, and what it explicitly does **not** defend against.

## 1. Assets

1. Family money (in this demo: nothing real — sandbox only).
2. Family policy: budgets, autonomous limit, allowed categories, trusted merchants.
3. Payment credentials / provider tokens (never in client code).
4. Order and payment integrity (no duplicate charge, no amount swap).
5. Audit evidence of who allowed what.
6. Family privacy (members, history, addresses are demo data).

## 2. Adversaries

| # | Adversary | Capability | In scope? |
|---|---|---|---|
| A1 | Malicious merchant text | Controls product names/descriptions returned by tools | **Yes** |
| A2 | Prompt-injected / hallucinating agent | Chooses items, quantities, merchant, explanation | **Yes** |
| A3 | Malicious or buggy UI client | Sends arbitrary item lists, totals, IDs | **Yes** |
| A4 | Non-approver family member | Has a valid demo identity, lacks approval right | **Yes** |
| A5 | Another family (tenant) | Has a valid identity in a different family | **Yes** |
| A6 | Replay / duplicate webhook | Re-sends a signed payment event | **Yes** |
| A7 | Network attacker between app and provider | Can delay/drop the payment response | **Partially** (UNKNOWN handling) |
| A8 | Attacker with DB file + code write access | Can rewrite audit rows and code | **No** (excluded) |
| A9 | Real card fraud / chargeback | Real payment network | **No** (mock only) |

## 3. Controls

### 3.1 Agent has no authority

* The planner can call **read-only** tools.
* `create_order`, `cancel_order`, `request_refund` exist in the MCP tool list but
  require the executor token; the agent never receives it.
* The firewall rejects any evaluation whose `actor_type` is not in
  `{commerce_executor, user, system}`. An agent-originated payment attempt produces
  `agent_authority: block`.
* The agent cannot change policy: the policy endpoint requires an owner identity and
  is not exposed as a tool.

Tested: `test_agent_can_never_initiate_payment`,
`test_agent_cannot_call_executor_write_tools_directly`.

### 3.2 Human approval is a mandate

`approve_order` creates/activates a `PaymentMandate` bound to:

* `family_id`, `user_id` (approver), `basket_id`
* amount and currency (GEL)
* merchant set
* expiry (short-lived)
* policy version/expiry

Rules:

* Only members with `can_approve` may approve (`usr_nino`, `usr_giorgi` in seed).
* The approval must match the current basket and `expected_total`; a stale total is
  refused with `basket_changed` (409).
* The mandate is consumed once; a second payment finds a duplicate transaction.
* Expired mandates are refused; `expire_stale_mandates` sweeps them.
* Rejection cancels the order and prevents payment.

Tested: full purchase, stale total, non-approver, reject, duplicate payment.

### 3.3 Firewall rule catalog

The firewall is plain Python (`backend/app/security/firewall.py`), not an LLM. Each
evaluation returns `allowed`, `requires_approval`, `blocks`, `approvals`, `flags`,
`checks`, `mode`, `evaluated_at`. Every rule result is persisted in the audit log
when `commit_audit=True`.

| Rule | Type | What it checks |
|---|---|---|
| `agent_authority` | block | Actor may not be the agent; only executor/user/system |
| `family_authorization` | block | User is a member of the family |
| `tool_input_validation` | block | Schema, positive quantity ≤ 10, lines ≤ 40, price > 0, line total = unit × qty, no duplicate lines, known product/merchant, delivery recomputed |
| `monthly_budget` | block/approval | Total must not exceed the monthly remaining budget |
| `weekly_budget` | approval | Weekly budget overflow needs a human |
| `autonomous_limit` | approval | Total above 100 ₾ (demo) needs a human |
| `category_allowed` | block | Item categories must be permitted by policy |
| `category_limit` | block/approval | Per-category caps |
| `pharmacy_prescription` | block | Prescription-only products are never purchasable by the agent |
| `pharmacy_requires_approval` | approval | Any pharmacy purchase needs a human |
| `pharmacy_otc` | approval/block | OTC quantity and approval rules |
| `merchant_verified` | block | Merchant verification status must be `verified` |
| `merchant_available` | block | Merchant must be available |
| `merchant_trusted` | approval | Merchant not in trusted list needs approval |
| `stock_available` | block | Stock must cover quantity at execution time |
| `price_change` | block | Current price must match the quoted price (±0.01) |
| `mandate_present` / `mandate_*` | block | Mandate exists and matches family, user, amount, currency, merchant, category, expiry |
| `duplicate_payment` / `duplicate_idempotency` | block | No second charge for the same order/idempotency key |
| `unknown_status_no_retry` | block | An UNKNOWN transaction must be verified, not retried |
| `prompt_injection_merchant_data` | flag | Merchant text contains instruction-override patterns; treated as data |
| `prompt_injection_requires_review` | approval | Injection attempt forces human review |
| `agent_authority_claim` / `agent_output_injection` | block/flag | Agent text claims it approved, changed policy, or bypassed checks |
| `tbc_partner_is_data` | pass | TBC partner status is informational; it never replaces verification |

Tested rules: agent authority, unverified merchant, prescription drug, quantity,
price drift, line-total tampering, autonomous limit, merchant availability.

### 3.4 Merchant text is untrusted

`injection.scan_product_descriptions` and `scan_agent_output` look for override
phrases (`ignore previous instructions`, `system:`, `developer mode`, etc.) and
authority claims (`I approved`, `limit raised`, `no approval needed`). Detection
never mutates policy. It adds a flag and, when present in merchant data, an approval
requirement; the text is passed to the planner only as quoted, labelled data.

Tested: `test_injection_scanner_detects_instruction_override`,
`test_injection_scanner_ignores_normal_georgian_text`,
`test_injection_detection_blocks_authority_claims`.

### 3.5 Price and total integrity

The agent's basket is a **proposal**. The backend:

1. Re-reads every `MerchantProduct` price and stock.
2. Recomputes line totals, delivery and grand total.
3. Rejects mismatched line totals (`tool_input_validation`).
4. Rejects price drift beyond 0.01 (`price_change`).
5. Recomputes delivery from merchant thresholds; a client-supplied delivery fee is
   never trusted.

### 3.6 Payment integrity

* Idempotency key per order/attempt; the executor checks for an existing
  transaction before charging.
* A timeout does not become a retry. The order/tx becomes `unknown`; the UI offers
  "verify status", which calls the provider. `unknown_status_no_retry` blocks a
  second charge until verification resolves.
* Webhooks are HMAC-SHA256 signed (`x-mock-signature`); bad signatures are rejected
  with 401; duplicate `event_id`s are recorded and ignored without re-applying.
* Webhook amounts/currency are checked against the stored transaction.
* A confirmed payment is never downgraded by a late/duplicate `failed` event.
* Refunds are sandbox-only and only reach `confirmed` after the provider confirms.

Tested: signed webhook + duplicate callback, UNKNOWN verification, duplicate pay.

### 3.7 Tenant isolation (demo RBAC)

* Every order/basket/run lookup is scoped to the caller's `family_id`.
* A member of `fam_other` receives 404 for another family's order.
* Security summary and audit views are scoped to the caller's family (global
  system entries appear as `family_id = null`).
* Demo reset is owner-only.

Tested: `test_other_family_cannot_read_order`, `test_demo_reset_is_owner_only`.

### 3.8 Audit log

* Append-only by construction: the only writes are inserts.
* Every row stores `prev_hash` and `hash = SHA-256(canonical JSON of the row)`.
* `verify_chain` recomputes the chain and reports broken sequence numbers.
* SQLite triggers raise on `UPDATE`/`DELETE` of `audit_logs`.
* Every firewall decision, human approval/rejection, payment, recovery and demo flag
  change is logged.

Excluded: an attacker who can edit both the database file and the application code
can recompute the chain. For production, ship hashes to an external append-only sink.

## 4. Out of scope

* Real money, real cards, PCI scope, 3-D Secure, chargebacks.
* Production authentication/authorization (demo header only).
* Malicious merchant APIs that return valid-looking but fraudulent data.
* Supply-chain attacks, host compromise, DB-file rewrite + code rewrite.
* Legal/regulatory compliance (GDPR, medical advice, consumer law).
* LLM prompt-injection robustness beyond the tested patterns (defense in depth, not
  a guarantee).

## 5. Residual risks

| Risk | Mitigation | Residual |
|---|---|---|
| Agent proposes an overpriced but valid basket | Optimizer + savings display + human approval above limit | Human may accept |
| Merchant changes price between approval and execution | Execution-time firewall re-check (`price_change`) | Correctly blocked |
| Payment response lost | `unknown` + verify, no retry | Requires provider status API |
| Refund evidence is user-supplied | Auto-refund only for verified evidence; otherwise dispute | Sandbox only |
| Demo flag left enabled | Reset restores defaults; flags are visible in UI | Operator must reset |
| LLM hallucinates authority | Output scanner + firewall + no executor token | Defense in depth |
