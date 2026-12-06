"use client";

import { useState } from "react";
import { Check, RefreshCcw, ShieldCheck, X } from "lucide-react";
import { api, money } from "@/lib/api";
import type { AgentRun } from "@/lib/types";
import { useApp } from "@/components/AppProvider";
import { Badge, StatusBadge, Alert } from "@/components/ui";

type OrderLite = {
  id: string;
  status: string;
  approval_status: string;
  total: number;
  recovery_count?: number;
  approval_reasons?: string[];
};

export function ApprovalBox({
  order,
  basketId,
  onDone,
}: {
  order: OrderLite;
  basketId?: string | null;
  onDone?: (run: AgentRun | null) => void;
}) {
  const { bootstrap, refresh, notify } = useApp();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | "verify" | "pay" | null>(null);
  const [execution, setExecution] = useState<Record<string, any> | null>(null);
  const [localOrder, setLocalOrder] = useState(order);

  const canApprove = bootstrap?.identity.can_approve ?? false;

  async function act(kind: "approve" | "reject" | "verify" | "pay") {
    setBusy(kind);
    try {
      let payload: any;
      if (kind === "approve") {
        payload = await api(`/orders/${localOrder.id}/approve`, {
          method: "POST",
          body: JSON.stringify({ expected_total: localOrder.total, basket_id: basketId || undefined, note }),
        });
        setExecution(payload.execution || null);
        if (payload.execution?.ok) notify({ kind: "success", text: "დამტკიცება შესრულდა და გადახდა დამუშავდა." });
        else if (payload.execution?.requires_approval) notify({ kind: "info", text: payload.execution.message_ka || "საჭიროა ახალი დამტკიცება." });
        else if (payload.execution?.requires_verification) notify({ kind: "info", text: payload.execution.message_ka || "საჭიროა სტატუსის გადამოწმება." });
        else if (payload.execution?.blocked_by_firewall) notify({ kind: "error", text: payload.execution.message_ka || "დაბლოკილია." });
        else notify({ kind: "info", text: payload.execution?.message_ka || "დამუშავდა." });
        if (payload.order) setLocalOrder(payload.order);
      } else if (kind === "reject") {
        payload = await api(`/orders/${localOrder.id}/reject`, { method: "POST", body: JSON.stringify({ note }) });
        setLocalOrder(payload.order);
        notify({ kind: "info", text: "შეკვეთა უარყოფილია." });
      } else if (kind === "verify") {
        payload = await api(`/orders/${localOrder.id}/verify-status`, { method: "POST" });
        setExecution({ verification: payload.verification });
        setLocalOrder(payload.order);
        notify({ kind: payload.verification?.ok ? "success" : "info", text: payload.verification?.message_ka || "სტატუსი გადამოწმდა." });
      } else {
        payload = await api(`/orders/${localOrder.id}/pay`, { method: "POST", body: JSON.stringify({ provider: "mock" }) });
        setExecution(payload.execution || null);
        setLocalOrder(payload.order);
        notify({ kind: payload.execution?.ok ? "success" : "info", text: payload.execution?.message_ka || "გადახდა დამუშავდა." });
      }
      await refresh();
      onDone?.(payload.run || null);
    } catch (err) {
      notify({ kind: "error", text: err instanceof Error ? err.message : "ოპერაცია ვერ შესრულდა." });
    } finally {
      setBusy(null);
    }
  }

  const awaiting = localOrder.status === "awaiting_approval";
  const isUnknown = ["unknown", "processing"].includes(localOrder.status);
  const payable = ["approved", "failed", "draft"].includes(localOrder.status);

  return (
    <div className="rounded-2xl border border-amber-200 bg-amber-50/60 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-amber-700" />
          <h3 className="text-sm font-semibold text-slate-900">შეკვეთის დამტკიცება</h3>
          <StatusBadge status={localOrder.status} />
        </div>
        <span className="text-sm font-semibold tabular-nums text-slate-900">{money(localOrder.total)}</span>
      </div>

      {localOrder.approval_reasons?.length ? (
        <ul className="mt-2 space-y-1">
          {localOrder.approval_reasons.map((r, i) => (
            <li key={i} className="flex gap-1.5 text-xs text-amber-900">
              <span className="mt-1 h-1 w-1 shrink-0 rounded-full bg-amber-600" />
              {r}
            </li>
          ))}
        </ul>
      ) : null}

      {localOrder.recovery_count ? (
        <p className="mt-2 text-[11px] text-amber-800">
          კალათა ავტომატურად აღდგა ({localOrder.recovery_count} ცდა). დამტკიცება ვრცელდება მხოლოდ მიმდინარე კალათაზე — თანხა {money(localOrder.total)}.
        </p>
      ) : null}

      {!canApprove && awaiting ? (
        <Alert tone="info" title="დამტკიცების უფლება არ არის">
          დამტკიცება შეუძლია მხოლოდ უფლებამოსილ ოჯახის წევრს.
        </Alert>
      ) : null}

      <div className="mt-3 flex flex-col gap-2">
        {awaiting ? <input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="კომენტარი (არასავალდებულო)"
          className="input w-full"
          maxLength={200}
        /> : null}
        {awaiting ? (
          <>
            <button type="button" disabled={!canApprove || busy !== null} onClick={() => act("approve")} className="btn-success">
              <Check className="h-4 w-4" /> {busy === "approve" ? "მუშავდება…" : "დადასტურება და გადახდა"}
            </button>
            <button type="button" disabled={!canApprove || busy !== null} onClick={() => act("reject")} className="btn-danger">
              <X className="h-4 w-4" /> {busy === "reject" ? "მუშავდება…" : "უარყოფა"}
            </button>
          </>
        ) : null}
        {isUnknown ? (
          <button type="button" disabled={busy !== null} onClick={() => act("verify")} className="btn-primary">
            <RefreshCcw className="h-4 w-4" /> {busy === "verify" ? "მოწმდება…" : "სტატუსის შემოწმება"}
          </button>
        ) : null}
        {payable ? (
          <button type="button" disabled={busy !== null} onClick={() => act("pay")} className="btn-primary">
            <RefreshCcw className="h-4 w-4" /> {busy === "pay" ? "მუშავდება…" : "გადახდის ხელახალი მცდელობა"}
          </button>
        ) : null}
      </div>

      {execution?.redirect_url ? <a className="btn-primary mt-3" href={execution.redirect_url} target="_blank" rel="noopener noreferrer">Flitt — სატესტო გადახდა</a> : null}
      {execution?.error === "card_not_connected" ? <a href="/family" className="btn-primary mt-3">სატესტო ბარათის დაკავშირება</a> : null}
      {execution ? (
        <div className="mt-3 rounded-xl border border-slate-200 bg-white p-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-medium text-slate-700">შედეგი:</span>
            {"ok" in execution ? <Badge tone={execution.ok ? "green" : "amber"}>{execution.ok ? "წარმატება" : "ყურადღება"}</Badge> : null}
            {execution.recovered ? <Badge tone="violet">აღდგენა</Badge> : null}
            {execution.duplicate ? <Badge tone="slate">დუბლიკატი დაბლოკილია</Badge> : null}
            {execution.requires_verification ? <Badge tone="amber">საჭიროა გადამოწმება</Badge> : null}
          </div>
          <p className="mt-1.5 text-xs leading-5 text-slate-600">{execution.message_ka || execution.verification?.message_ka || "ოპერაცია დასრულდა."}</p>
          {execution.actions?.length ? (
            <div className="mt-2 flex flex-wrap gap-1">
              {execution.actions.map((a: string) => (
                <Badge key={a} tone="slate">{a}</Badge>
              ))}
            </div>
          ) : null}
          {execution.new_total ? (
            <p className="mt-1 text-xs font-medium text-slate-800">ახალი ჯამი: {money(execution.new_total)} — საჭიროა ხელახალი დამტკიცება.</p>
          ) : null}
          {execution.installment_offers?.length ? (
            <div className="mt-2 rounded-lg bg-slate-50 p-2 text-[11px] text-slate-600">
              <p className="font-medium">შემოთავაზებული გადახდის ვარიანტები (სანდბოქსი, ავტომატურად არ გააქტიურდება):</p>
              <ul className="mt-1 space-y-0.5">
                {(execution.installment_offers as any[]).map((o) => (
                  <li key={o.months}>{o.months} თვე · {money(o.monthly_amount)}/თვე · სულ {money(o.total_amount)}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
