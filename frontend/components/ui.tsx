"use client";

import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import type { ReactNode } from "react";
import clsx from "clsx";

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={clsx("rounded-2xl border border-slate-200 bg-white shadow-sm", className)}>{children}</div>
  );
}

export function CardHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-4">
      <div>
        <h2 className="text-base font-semibold text-slate-900">{title}</h2>
        {subtitle ? <p className="mt-1 text-xs text-slate-500">{subtitle}</p> : null}
      </div>
      {right}
    </div>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  tone?: "default" | "good" | "warn" | "bad";
}) {
  const tones = {
    default: "text-slate-900",
    good: "text-emerald-600",
    warn: "text-amber-600",
    bad: "text-rose-600",
  };
  return (
    <div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className={clsx("mt-1 text-2xl font-semibold tabular-nums", tones[tone])}>{value}</p>
      {hint ? <p className="mt-1 text-[11px] leading-4 text-slate-500">{hint}</p> : null}
    </div>
  );
}

const badgeTones: Record<string, string> = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  amber: "bg-amber-50 text-amber-700 ring-amber-600/20",
  red: "bg-rose-50 text-rose-700 ring-rose-600/20",
  blue: "bg-sky-50 text-sky-700 ring-sky-600/20",
  slate: "bg-slate-100 text-slate-600 ring-slate-500/20",
  violet: "bg-violet-50 text-violet-700 ring-violet-600/20",
};

export function Badge({ children, tone = "slate" }: { children: ReactNode; tone?: keyof typeof badgeTones }) {
  return (
    <span className={clsx("inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset", badgeTones[tone])}>
      {children}
    </span>
  );
}

export function statusTone(status: string | null | undefined): keyof typeof badgeTones {
  const s = (status || "unknown").toLowerCase();
  if (["done", "pass", "completed", "allowed", "approved", "confirmed", "succeeded", "allow", "delivered", "refund_confirmed"].includes(s)) return "green";
  if (["waiting", "awaiting_approval", "processing", "pending", "warning", "flag", "refund_processing", "dispute_prepared", "approved_pending_transfer"].includes(s)) return "amber";
  if (["failed", "blocked", "cancelled", "rejected", "unknown", "block", "declined", "error"].includes(s)) return "red";
  if (["unknown"].includes(s)) return "violet";
  return "slate";
}

const statusLabels: Record<string, string> = {
  blocked: "დაბლოკილი",
  warning: "გაფრთხილება",
  error: "შეცდომა",
  pass: "გავლილი",
  allowed: "დაშვებული",
  draft: "მონახაზი",
  awaiting_approval: "ელოდება დამტკიცებას",
  approved: "დამტკიცებული",
  processing: "მუშავდება",
  completed: "დასრულებული",
  failed: "წარუმატებელი",
  unknown: "უცნობი",
  refunded: "დაბრუნებული",
  cancelled: "გაუქმებული",
  pending: "მოლოდინში",
  rejected: "უარყოფილი",
  not_required: "არ საჭიროებს",
  succeeded: "წარმატებული",
  confirmed: "დადასტურებული",
  dispute_prepared: "სადავო პაკეტი მზადაა",
  refund_processing: "დაბრუნება მუშავდება",
  refund_confirmed: "დაბრუნება დადასტურებული",
  allow: "დაშვებული",
  block: "დაბლოკილი",
  flag: "მონიშნული",
  approval: "დამტკიცება",
  running: "მიმდინარეობს",
  waiting: "მოლოდინში",
  done: "დასრულებული",
  skipped: "გამოტოვებული",
  needs_verification: "საჭიროებს გადამოწმებას",
  open: "ღია",
  normal: "ნორმალური",
  late: "დაგვიანებული",
  missing: "არასრული",
};

export function StatusBadge({ status }: { status?: string | null }) {
  const key = (status || "unknown").toLowerCase();
  return <Badge tone={statusTone(key)}>{statusLabels[key] || key}</Badge>;
}

export function Progress({ value, tone = "brand" }: { value: number; tone?: "brand" | "amber" | "rose" | "emerald" }) {
  const tones = { brand: "bg-brand-500", amber: "bg-amber-500", rose: "bg-rose-500", emerald: "bg-emerald-500" };
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
      <div className={clsx("h-full rounded-full transition-all", tones[tone])} style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
    </div>
  );
}

export function Spinner({ label = "იტვირთება…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-slate-500">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-slate-300 border-t-brand-600" />
      {label}
    </div>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-slate-200 bg-slate-50 px-6 py-10 text-center">
      <p className="text-sm font-medium text-slate-700">{title}</p>
      {hint ? <p className="max-w-md text-xs text-slate-500">{hint}</p> : null}
    </div>
  );
}

export function Toast() {
  return null;
}

export function ToastBanner({ kind, text, onClose }: { kind: "error" | "success" | "info"; text: string; onClose: () => void }) {
  const icons = {
    error: <AlertCircle className="h-4 w-4" />,
    success: <CheckCircle2 className="h-4 w-4" />,
    info: <Info className="h-4 w-4" />,
  };
  const tones = {
    error: "border-rose-200 bg-rose-50 text-rose-800",
    success: "border-emerald-200 bg-emerald-50 text-emerald-800",
    info: "border-sky-200 bg-sky-50 text-sky-800",
  };
  return (
    <div className={clsx("fixed bottom-5 left-1/2 z-50 flex max-w-lg -translate-x-1/2 items-start gap-2 rounded-xl border px-4 py-3 text-sm shadow-lg", tones[kind])}>
      {icons[kind]}
      <span className="flex-1">{text}</span>
      <button aria-label="დახურვა" onClick={onClose} className="rounded p-0.5 hover:bg-black/5">
        <X className="h-4 w-4" />
      </button>
    </div>
  );
}

export function Alert({ tone = "info", title, children }: { tone?: "info" | "warn" | "error" | "success"; title?: string; children?: ReactNode }) {
  const tones = {
    info: "border-sky-200 bg-sky-50 text-sky-900",
    warn: "border-amber-200 bg-amber-50 text-amber-900",
    error: "border-rose-200 bg-rose-50 text-rose-900",
    success: "border-emerald-200 bg-emerald-50 text-emerald-900",
  };
  return (
    <div className={clsx("mt-3 rounded-xl border px-3 py-2 text-xs leading-5", tones[tone])}>
      {title ? <p className="font-semibold">{title}</p> : null}
      {children ? <div className="mt-0.5">{children}</div> : null}
    </div>
  );
}

export function KeyValue({ rows }: { rows: [string, ReactNode][] }) {  return (
    <dl className="divide-y divide-slate-100">
      {rows.map(([key, value]) => (
        <div key={key} className="flex items-start justify-between gap-4 py-2 text-sm">
          <dt className="text-slate-500">{key}</dt>
          <dd className="text-right font-medium text-slate-800">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Toggle({ checked, onChange, disabled, label }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={clsx(
        "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus:outline-none focus:ring-2 focus:ring-brand-500 focus:ring-offset-2",
        checked ? "bg-brand-600" : "bg-slate-300",
        disabled && "opacity-50",
      )}
    >
      <span className={clsx("inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform", checked ? "translate-x-6" : "translate-x-1")} />
    </button>
  );
}
