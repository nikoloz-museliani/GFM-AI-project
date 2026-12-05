"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  CalendarClock,
  CheckCircle2,
  CircleDollarSign,
  FileWarning,
  Package,
  RefreshCcw,
  RotateCcw,
  Truck,
} from "lucide-react";
import clsx from "clsx";
import { api, dateKa, money } from "@/lib/api";
import type { Order } from "@/lib/types";
import { useApp } from "@/components/AppProvider";
import { ApprovalBox } from "@/components/ApprovalBox";
import { Badge, Card, CardHeader, EmptyState, KeyValue, Spinner, StatusBadge } from "@/components/ui";

const FILTERS = [
  { key: "", label: "ყველა" },
  { key: "awaiting_approval", label: "მოლოდინში" },
  { key: "completed", label: "დასრულებული" },
  { key: "unknown", label: "უცნობი" },
  { key: "failed", label: "წარუმატებელი" },
  { key: "refunded", label: "დაბრუნებული" },
];

const ISSUE_KINDS = [
  { key: "late_delivery", label: "დაგვიანებული მიტანა" },
  { key: "missing_item", label: "აკლია პროდუქტი" },
  { key: "damaged_item", label: "დაზიანებული პროდუქტი" },
  { key: "wrong_item", label: "არასწორი პროდუქტი" },
  { key: "other", label: "სხვა" },
];

export default function OrdersPage() {
  const { bootstrap, userId, notify, refresh } = useApp();
  const [orders, setOrders] = useState<Order[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [order, setOrder] = useState<Order | null>(null);
  const [filter, setFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [issueKind, setIssueKind] = useState("late_delivery");
  const [issueText, setIssueText] = useState("");
  const [refundAmount, setRefundAmount] = useState("");
  const [refundReason, setRefundReason] = useState("მომხმარებლის მოთხოვნა");
  const [busy, setBusy] = useState<string | null>(null);

  const loadOrders = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api<Order[]>(`/orders${filter ? `?status=${filter}` : ""}`);
      setOrders(data);
      setError(null);
      if (data.length && !data.find((o) => o.id === selectedId)) {
        const fromUrl = new URLSearchParams(window.location.search).get("order");
        const pick = data.find((o) => o.id === fromUrl) || data[0];
        setSelectedId(pick.id);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "შეკვეთები ვერ ჩაიტვირთა");
    } finally {
      setLoading(false);
    }
  }, [filter, selectedId]);

  useEffect(() => {
    void loadOrders();
  }, [userId, filter]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!selectedId) {
      setOrder(null);
      return;
    }
    let alive = true;
    setDetailLoading(true);
    api<Order>(`/orders/${selectedId}`)
      .then((o) => {
        if (!alive) return;
        setOrder(o);
        setRefundAmount(String(o.total));
      })
      .catch((e) => alive && notify({ kind: "error", text: e instanceof Error ? e.message : "დეტალები ვერ ჩაიტვირთა" }))
      .finally(() => alive && setDetailLoading(false));
    return () => {
      alive = false;
    };
  }, [selectedId, notify]);

  async function act(kind: "simulate" | "issue" | "refund" | "verify", extra?: string) {
    if (!order) return;
    setBusy(kind + (extra || ""));
    try {
      let result: any;
      if (kind === "simulate") {
        result = await api(`/orders/${order.id}/simulate-delivery?scenario=${extra}`, { method: "POST" });
        notify({ kind: "success", text: `მიწოდების სიმულაცია: ${extra}. გამოვლენილი პრობლემები: ${result.detected_issues?.length || 0}` });
      } else if (kind === "issue") {
        result = await api(`/orders/${order.id}/report-issue`, {
          method: "POST",
          body: JSON.stringify({ kind: issueKind, description: issueText, evidence: {} }),
        });
        notify({ kind: "info", text: result.report?.message_ka || "განაცხადი დაფიქსირდა." });
        setIssueText("");
      } else if (kind === "refund") {
        result = await api(`/orders/${order.id}/refund`, {
          method: "POST",
          body: JSON.stringify({ amount: Number(refundAmount), reason: refundReason }),
        });
        notify({ kind: result.refund?.status === "confirmed" ? "success" : "info", text: result.refund?.message_ka || "დაბრუნება დამუშავდა." });
      } else {
        result = await api(`/orders/${order.id}/verify-status`, { method: "POST" });
        notify({ kind: result.verification?.ok ? "success" : "info", text: result.verification?.message_ka || "სტატუსი შემოწმდა." });
      }
      const fresh = await api<Order>(`/orders/${order.id}`);
      setOrder(fresh);
      await loadOrders();
      await refresh();
    } catch (e) {
      notify({ kind: "error", text: e instanceof Error ? e.message : "ოპერაცია ვერ შესრულდა." });
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">შეკვეთები და ტრეკინგი</h1>
          <p className="mt-1 text-sm text-slate-500">ყველა შეკვეთა, გადახდა, ტრეკინგი, პრობლემა და სანდბოქსის დაბრუნება.</p>
        </div>
        <Link href="/assistant" className="btn-primary"><Package className="h-4 w-4" /> ახალი შეკვეთა</Link>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            onClick={() => setFilter(f.key)}
            className={clsx(
              "rounded-full px-3 py-1 text-xs font-medium transition-colors",
              filter === f.key ? "bg-brand-600 text-white" : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50",
            )}
          >
            {f.label}
          </button>
        ))}
      </div>

      {error ? <EmptyState title="შეკვეთები ვერ ჩაიტვირთა" hint={error} /> : null}
      {loading ? <Spinner label="შეკვეთები იტვირთება…" /> : null}

      {!loading && !orders.length ? (
        <EmptyState title="შეკვეთა არ არის" hint="გაუშვით ასისტენტი — შეკვეთა ავტომატურად შეიქმნება." />
      ) : null}

      <div className="grid gap-5 xl:grid-cols-5">
        <Card className="xl:col-span-2">
          <CardHeader title="სია" subtitle={`${orders.length} შეკვეთა`} />
          <ul className="max-h-[38rem] divide-y divide-slate-100 overflow-auto">
            {orders.map((o) => (
              <li key={o.id}>
                <button
                  type="button"
                  onClick={() => setSelectedId(o.id)}
                  className={clsx("w-full px-4 py-3 text-left transition-colors hover:bg-slate-50", selectedId === o.id && "bg-brand-50/60")}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] text-slate-500">{o.id}</span>
                    <StatusBadge status={o.status} />
                  </div>
                  <div className="mt-1 flex items-center justify-between text-xs">
                    <span className="text-slate-500">{dateKa(o.created_at)}</span>
                    <span className="font-semibold tabular-nums text-slate-800">{money(o.total)}</span>
                  </div>
                  {o.approval_reasons?.[0] ? <p className="mt-1 line-clamp-1 text-[10px] text-amber-700">{o.approval_reasons[0]}</p> : null}
                </button>
              </li>
            ))}
          </ul>
        </Card>

        <div className="space-y-5 xl:col-span-3">
          {detailLoading ? <Spinner label="დეტალები იტვირთება…" /> : null}
          {!detailLoading && !order ? <EmptyState title="აირჩიეთ შეკვეთა" hint="სიიდან აირჩიეთ შეკვეთა დეტალების სანახავად." /> : null}
          {order ? (
            <>
              <Card>
                <CardHeader
                  title={`შეკვეთა ${order.id}`}
                  subtitle={`${dateKa(order.created_at)} · ${order.merchant_names?.join(", ") || order.merchant_ids.join(", ")}`}
                  right={<StatusBadge status={order.status} />}
                />
                <div className="grid gap-4 p-4 lg:grid-cols-2">
                  <div>
                    <KeyValue
                      rows={[
                        ["ჯამი", money(order.total)],
                        ["პროდუქტები", money(order.items_total)],
                        ["მიწოდება", money(order.delivery_total)],
                        ["დამტკიცება", order.approval_status],
                        ["აღდგენის ცდები", String(order.recovery_count)],
                        ["გადახდის პროვაიდერი", order.transactions[0]?.provider || "—"],
                      ]}
                    />
                    {order.failure_reason ? <p className="mt-2 text-xs text-rose-700">მიზეზი: {order.failure_reason}</p> : null}
                    <p className="mt-2 text-xs leading-5 text-slate-600">{order.explanation_ka}</p>
                  </div>
                  <div>
                    <ApprovalBox order={order} basketId={order.basket_id} onDone={() => { void loadOrders(); void refresh(); }} />
                  </div>
                </div>
              </Card>

              <Card>
                <CardHeader title="პროდუქტები" subtitle={`${order.items.length} ერთეული`} right={<Badge tone="blue">{money(order.items_total)}</Badge>} />
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr><th>პროდუქტი</th><th>მაღაზია</th><th className="text-right">რაოდ.</th><th className="text-right">ფასი</th><th className="text-right">ჯამი</th></tr>
                    </thead>
                    <tbody>
                      {order.items.map((i) => (
                        <tr key={`${i.product_id}-${i.merchant_id}`}>
                          <td className="font-medium text-slate-800">{i.name_ka}</td>
                          <td className="text-xs">{i.merchant_id}</td>
                          <td className="text-right">{i.quantity}</td>
                          <td className="text-right tabular-nums">{money(i.unit_price)}</td>
                          <td className="text-right font-medium tabular-nums">{money(i.line_total)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>

              <div className="grid gap-5 lg:grid-cols-2">
                <Card>
                  <CardHeader title="ტრეკინგი" subtitle="სანდბოქსის მოვლენები" right={<Truck className="h-4 w-4 text-slate-400" />} />
                  {order.tracking.length ? (
                    <ol className="space-y-3 p-4">
                      {order.tracking.map((t, idx) => (
                        <li key={`${t.code}-${idx}`} className="flex gap-3">
                          <span className={clsx("mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full", t.verified ? "bg-emerald-50 text-emerald-600" : "bg-amber-50 text-amber-700")}>
                            {t.verified ? <CheckCircle2 className="h-3.5 w-3.5" /> : <CalendarClock className="h-3.5 w-3.5" />}
                          </span>
                          <div>
                            <p className="text-xs font-medium text-slate-800">{t.description_ka}</p>
                            <p className="text-[10px] text-slate-400">{t.code} · {dateKa(t.occurred_at)} · {t.verified ? "დადასტურებული" : "მონიშნული"}</p>
                          </div>
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <div className="p-4 text-xs text-slate-400">ტრეკინგი ჯერ არ არის. გადახდის დასრულებისას ავტომატურად შეიქმნება.</div>
                  )}
                  {order.status === "completed" || order.status === "refunded" ? (
                    <div className="border-t border-slate-100 p-4">
                      <p className="mb-2 text-xs font-medium text-slate-600">მიწოდების სიმულაცია (სანდბოქსი)</p>
                      <div className="flex flex-wrap gap-2">
                        {["normal", "late", "missing"].map((s) => (
                          <button key={s} type="button" disabled={busy !== null} onClick={() => act("simulate", s)} className="btn-secondary text-xs">
                            {busy === `simulate${s}` ? "…" : s === "normal" ? "ნორმალური" : s === "late" ? "დაგვიანება" : "არასრული"}
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : null}
                </Card>

                <Card>
                  <CardHeader title="გადახდები" subtitle="HMAC და იდემპოტენტობა" right={<CircleDollarSign className="h-4 w-4 text-slate-400" />} />
                  {order.transactions.length ? (
                    <ul className="divide-y divide-slate-100">
                      {order.transactions.map((t) => (
                        <li key={t.id} className="px-4 py-3">
                          <div className="flex flex-wrap items-center gap-2">
                            <StatusBadge status={t.status} />
                            <Badge tone={t.is_sandbox ? "amber" : "green"}>{t.is_sandbox ? "სანდბოქსი" : "რეალური"}</Badge>
                            <span className="ml-auto text-sm font-semibold tabular-nums">{money(t.amount)}</span>
                          </div>
                          <p className="mt-1 font-mono text-[10px] text-slate-400">{t.provider} · {t.provider_ref}</p>
                          <p className="text-[11px] text-slate-500">{t.provider_status} · {t.result_code || "—"} · {dateKa(t.created_at)}</p>
                          {t.status === "unknown" ? (
                            <button type="button" onClick={() => act("verify")} disabled={busy !== null} className="mt-2 btn-secondary text-xs">
                              <RefreshCcw className="h-3 w-3" /> სტატუსის შემოწმება (ხელახალი გადახდა აკრძალულია)
                            </button>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <div className="p-4 text-xs text-slate-400">ტრანზაქცია ჯერ არ არის.</div>
                  )}
                  <div className="border-t border-slate-100 p-4">
                    <p className="mb-2 flex items-center gap-1 text-xs font-medium text-slate-600"><RotateCcw className="h-3.5 w-3.5" /> სანდბოქსის დაბრუნება</p>
                    <div className="flex flex-wrap gap-2">
                      <input value={refundAmount} onChange={(e) => setRefundAmount(e.target.value)} className="input w-28" inputMode="decimal" aria-label="თანხა" />
                      <input value={refundReason} onChange={(e) => setRefundReason(e.target.value)} className="input min-w-40 flex-1" aria-label="მიზეზი" />
                      <button
                        type="button"
                        disabled={!bootstrap?.identity.can_approve || busy !== null || !order.transactions.length}
                        onClick={() => act("refund")}
                        className="btn-secondary text-xs"
                      >
                        {busy === "refund" ? "…" : "დაბრუნება"}
                      </button>
                    </div>
                    <p className="mt-1 text-[10px] text-slate-400">დაბრუნება სრულდება მხოლოდ პროვაიდერის დადასტურების შემდეგ. ეს არის სანდბოქსი.</p>
                  </div>
                </Card>
              </div>

              <Card>
                <CardHeader title="პრობლემის შეტყობინება" subtitle="მომხმარებლის განაცხადი ≠ დადასტურებული მტკიცებულება" right={<FileWarning className="h-4 w-4 text-slate-400" />} />
                <div className="grid gap-3 p-4 sm:grid-cols-[10rem_1fr_auto]">
                  <select value={issueKind} onChange={(e) => setIssueKind(e.target.value)} className="input" aria-label="პრობლემის ტიპი">
                    {ISSUE_KINDS.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
                  </select>
                  <input value={issueText} onChange={(e) => setIssueText(e.target.value)} className="input" placeholder="აღწერეთ პრობლემა…" maxLength={1000} />
                  <button type="button" disabled={busy !== null} onClick={() => act("issue")} className="btn-primary text-xs">
                    {busy === "issue" ? "…" : "გაგზავნა"}
                  </button>
                </div>
                {order.issues.length ? (
                  <ul className="divide-y divide-slate-100 border-t border-slate-100">
                    {order.issues.map((i) => (
                      <li key={i.id} className="px-4 py-3 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={i.confidence === "verified" ? "green" : "amber"}>{i.confidence === "verified" ? "სისტემურად დადასტურებული" : "მომხმარებლის განაცხადი"}</Badge>
                          <StatusBadge status={i.status} />
                          <span className="font-medium text-slate-700">{i.kind}</span>
                          <span className="ml-auto text-[10px] text-slate-400">{dateKa(i.detected_at)}</span>
                        </div>
                        <p className="mt-1 text-slate-600">{i.description_ka}</p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="border-t border-slate-100 px-4 py-3 text-xs text-slate-400">პრობლემა არ არის დაფიქსირებული.</div>
                )}
              </Card>

              {order.refunds.length ? (
                <Card>
                  <CardHeader title="დაბრუნებები" subtitle="პროვაიდერის დადასტურებით" right={<RotateCcw className="h-4 w-4 text-slate-400" />} />
                  <ul className="divide-y divide-slate-100">
                    {order.refunds.map((r) => (
                      <li key={r.id} className="px-4 py-3 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge status={r.status} />
                          <Badge tone={r.is_sandbox ? "amber" : "green"}>{r.is_sandbox ? "სანდბოქსი" : "რეალური"}</Badge>
                          <span className="ml-auto font-semibold tabular-nums">{money(r.amount)}</span>
                        </div>
                        <p className="mt-1 text-slate-600">{r.reason}</p>
                        <p className="text-[10px] text-slate-400">{r.provider_ref || "—"} · {dateKa(r.created_at)} {r.confirmed_at ? `· დადასტურდა ${dateKa(r.confirmed_at)}` : "· დადასტურებას ელოდება"}</p>
                        {Object.keys(r.dispute_package || {}).length ? (
                          <details className="mt-1">
                            <summary className="cursor-pointer text-[11px] text-brand-600">სადავო პაკეტის ნახვა</summary>
                            <pre className="mt-1 max-h-48 overflow-auto rounded-lg bg-slate-50 p-2 text-[10px] text-slate-600">{JSON.stringify(r.dispute_package, null, 2)}</pre>
                          </details>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </Card>
              ) : null}

              {order.recovery_notes?.length ? (
                <Card>
                  <CardHeader title="აღდგენის ისტორია" subtitle="Never-Stop Recovery" />
                  <ul className="divide-y divide-slate-100">
                    {order.recovery_notes.map((n, i) => (
                      <li key={i} className="px-4 py-3 text-xs">
                        <p className="text-slate-700">{n.note_ka}</p>
                        <p className="mt-0.5 text-[10px] text-slate-400">{n.at} · ცვლილებები: {n.changes.join(", ")} · ახალი ჯამი {money(n.new_total)}</p>
                      </li>
                    ))}
                  </ul>
                </Card>
              ) : null}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
