# Recovery state machine and payment lifecycle

## 1. Principle

> A family agent that stops at the first out-of-stock item is useless. A family agent
> that retries a lost payment is dangerous.

The recovery engine is deterministic, bounded, and re-runs the **full** firewall on
every rebuilt basket. It can never raise a budget, bypass approval, or retry an
UNKNOWN payment.

## 2. States

```
                 ┌──────────┐
 request ───────▶│ DETECTING│
                 └────┬─────┘
                      ▼
                 ┌──────────┐
                 │DIAGNOSING│  catalog? payment? policy?
                 └────┬─────┘
                      ▼
                 ┌──────────┐
                 │REPLANNING│  optimizer rebuilds from needs
                 └────┬─────┘
                      ▼
                 ┌────────────┐
                 │REVALIDATING│  full firewall, new basket ID
                 └────┬───────┘
          ┌───────────┼────────────┬─────────────┐
          ▼           ▼            ▼             ▼
    AWAITING_     RESUMED       BLOCKED        FAILED
    APPROVAL     (allowed)   (firewall)   (no alternative /
          │                                     limit reached)
          ▼
     human approves ──▶ executor ──▶ payment
```

Implemented in `backend/app/recovery/engine.py`; the module docstring lists the same
states. `MAX_RECOVERY = 3`.

## 3. Triggers and behavior

| Trigger | Detection | Recovery |
|---|---|---|
| Out of stock | `stock_available` block at execution | Rebuild basket from original needs; may switch merchant/product; re-firewall; approval |
| Price changed | `price_change` block (current price ≠ quoted) | Rebuild basket with current prices; re-firewall; approval |
| Merchant unavailable | `merchant_available` block | Rebuild without that merchant; re-firewall; approval |
| Delivery unavailable | Delivery calculation fails / no slot | Rebuild with merchant that can deliver; re-firewall; approval |
| Budget overflow | `monthly_budget` / `weekly_budget` | Rebuild dropping optional items; re-firewall; approval if still over autonomous limit |
| Merchant unverified | `merchant_verified` block | Rebuild excluding unverified merchant; re-firewall; approval |
| Card decline | Provider `failed` with decline code | Drop non-essential items, rebuild, re-firewall; new approval; optional installment/split offers |
| Timeout / UNKNOWN | Provider exception or `unknown` status | **No retry.** Order → `unknown`; `verify-status` queries the provider; only a confirmed failure may be recovered |
| Insufficient funds, no optional items | Decline with empty essential set | Stop and offer installment/split/human help (`insufficient_funds`) |
| Recovery limit | `recovery_count >= 3` | `failed` / `recovery_limit_reached` |

Catalog failures are injected at execution time (the catalog is mutated after the
basket was proposed), which is exactly the "changed between proposal and payment"
scenario the firewall is meant to catch.

## 4. Invariants

1. Every recovered basket gets a **new `basket_id`** and a new `idempotency_key`
   (`{run_id}:{basket.id}`).
2. Every recovered basket is validated by `evaluate(..., mode="pre")` before it can
   be approved. The result is stored in `order.firewall_summary` with
   `stage: post_recovery`.
3. A recovered basket that the firewall blocks moves the order to `failed`
   (`recovered_basket_blocked`), never to payment.
4. Recovery always increments `recovery_count`; at 3 the order is failed.
5. The original approval/mandate is widened but the order returns to
   `awaiting_approval` with `approval_status = pending`. A human must approve again.
6. The audit log records `recovery_basket_rebuilt`, `recovery_blocked`,
   `recovery_failed`, `recovery_basket_blocked`, `recovery_requires_human`.

## 5. Payment lifecycle

### Order status

```
draft ──▶ awaiting_approval ──▶ approved ──▶ processing ──▶ completed
  │              │                  │            │
  │              │                  │            ├──▶ failed
  │              │                  │            └──▶ unknown ──verify──▶ completed | failed
  │              │                  └──▶ failed (decline, recoverable or terminal)
  │              └──▶ cancelled (human rejection / expiry)
  └──▶ cancelled
```

### Transaction status

`created → processing → succeeded | failed | unknown`, plus `refunded` after a
confirmed refund.

### Rules

* **Idempotency.** A key is derived from the order/basket/attempt. The executor
  returns `duplicate: true` instead of creating a second transaction.
* **No blind retry.** `unknown` blocks `/pay`; the client must call
  `/api/orders/{id}/verify-status`.
* **Webhook signature.** HMAC-SHA256 over the raw body with
  `MOCK_WEBHOOK_SECRET`; invalid signatures → 401.
* **Idempotent callbacks.** `event_id` is persisted in `webhook_events`; a duplicate
  is acknowledged with `duplicate: true` and does not re-apply.
* **No downgrade.** A late `failed` event cannot overwrite a `succeeded`
  transaction.
* **Amount check.** Webhook amount/currency must match the stored transaction.
* **Refund confirmation.** A refund is `processing` until the provider confirms;
  only then does it become `confirmed`. No refund is reported complete early.

## 6. Post-purchase

`backend/app/services/postpurchase.py`.

| Signal | Source | Result |
|---|---|---|
| Late delivery | Tracking event age vs. promised window (`late_delivery` flag / simulation) | Issue `late_delivery`, `user_report` confidence unless evidence |
| Missing item | Delivery simulation `missing` / item scan | Issue `missing_item`, `verified` confidence |
| Status mismatch | Provider/order status vs. internal status | Issue, reconciliation |
| User report | `POST /orders/{id}/report-issue` | Issue with `user_claim` confidence; **no automatic refund** |
| Evidence | `POST /orders/{id}/evidence` | May upgrade confidence; refund only when verified |

Outcomes:

* **Verified evidence** → sandbox refund (`is_sandbox: true`), status moves to
  `confirmed` only after the mock provider confirms.
* **Unverified user claim** → dispute package prepared (`dispute_prepared`), no
  money movement.
* **Manual refund** endpoint exists for the demo owner; still sandbox and still
  provider-confirmed.

Tested: `missing` simulation → verified issue → sandbox refund `confirmed`;
manual `damaged_item` report → `user_claim` / `dispute_prepared` with no confirmed
refund.

## 7. Demo failure toggles

`demo_flags` (9): `out_of_stock` (prd_002), `price_changed` (prd_040),
`merchant_unavailable` (mer_market24), `unverified_merchant_cheapest`,
`payment_declined`, `payment_timeout`, `payment_unknown_result`, `late_delivery`,
`missing_item`.

* Catalog flags are applied **at execution** by `apply_demo_injections`.
* Payment failures are one-shot: only on `order.recovery_count == 0`, so a demo can
  complete after one recovery.
* Reset (`POST /api/demo/reset`) restores the seeded defaults.
