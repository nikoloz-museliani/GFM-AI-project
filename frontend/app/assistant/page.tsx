"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  BrainCircuit,
  CheckCircle2,
  ChevronDown,
  ClipboardCheck,
  Loader2,
  Lock,
  PackageCheck,
  Search,
  ShieldCheck,
  ShoppingBasket,
  Sparkles,
  TriangleAlert,
  Wallet,
  XCircle,
} from "lucide-react";
import clsx from "clsx";
import { api, dateKa, getUserId, money } from "@/lib/api";
import type { AgentRun, Basket, Order, RunStep } from "@/lib/types";
import { useApp } from "@/components/AppProvider";
import { ApprovalBox } from "@/components/ApprovalBox";
import { Badge, Card, CardHeader, EmptyState, KeyValue, StatusBadge } from "@/components/ui";

const EXAMPLES = [
  "ოჯახის ყოველკვირეული შესყიდვა — ბიუჯეტი 250 ლარი, იპოვე საუკეთესო ფასები",
  "მთვის პროდუქტები 1500 ლარის ბიუჯეტში, ალკოჰოლის გარეშე",
  "პარაცეტამოლი და ვიტამინები — აფთიაქი",
];

const STEP_ICONS: Record<string, React.ElementType> = {
  understanding: BrainCircuit,
  history: ClipboardCheck,
  search: Search,
  compare: ShoppingBasket,
  optimize: Sparkles,
  security_check: ShieldCheck,
  recovery: TriangleAlert,
  financial: Wallet,
  approval: Lock,
  payment: Wallet,
  verification: PackageCheck,
  done: CheckCircle2,
};

function stepTone(status: string) {
  if (status === "done") return "bg-emerald-50 text-emerald-700 border-emerald-200";
  if (status === "running") return "bg-brand-50 text-brand-700 border-brand-100";
  if (status === "waiting") return "bg-amber-50 text-amber-700 border-amber-200";
  if (status === "warning") return "bg-amber-50 text-amber-800 border-amber-200";
  if (status === "blocked") return "bg-rose-50 text-rose-700 border-rose-200";
  return "bg-slate-50 text-slate-600 border-slate-200";
}

const SHORT_TITLES: Record<string, string> = {understanding: "მოთხოვნის გაგება", history: "ოჯახის საჭიროებები", search: "პროდუქტების მოძიება", compare: "ფასების შედარება", optimize: "კალათის შედგენა", security_check: "უსაფრთხოება", approval: "დადასტურება", payment: "გადახდა", verification: "გადამოწმება", done: "შედეგი", financial: "თანხის დანაკლისი"};
const SHORT_DONE: Record<string, string> = {history: "შესყიდვების ისტორია გათვალისწინებულია.", search: "ხელმისაწვდომი შეთავაზებები მოძიებულია.", compare: "ფასები და მიწოდება შედარებულია.", security_check: "უსაფრთხოების შემოწმება დასრულდა.", verification: "გადახდის სტატუსი შემოწმებულია."};
function StepRow({ step }: { step: RunStep }) {
  const [open, setOpen] = useState(false);
  const Icon = STEP_ICONS[step.key] || ClipboardCheck;
  const checks = (step.data?.checks as { rule: string; status: string; message_ka: string }[] | undefined) || [];
  return (
    <li className="relative pl-10">
      <span className={clsx("absolute left-0 top-0 flex h-8 w-8 items-center justify-center rounded-full border", stepTone(step.status))}>
        {step.status === "running" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Icon className="h-4 w-4" />}
      </span>
      <div className="pb-5">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm font-semibold text-slate-800">{SHORT_TITLES[step.key] || step.title_ka}</p>
          <StatusBadge status={step.status} />
        </div>
        <p className="mt-1 text-sm leading-5 text-slate-600">{step.status === "done" && step.key === "optimize" && step.data?.total != null ? "კალათის ჯამი: " + money(Number(step.data.total)) : step.status === "done" && SHORT_DONE[step.key] ? SHORT_DONE[step.key] : step.detail_ka}</p>
        {step.status === "done" && (SHORT_DONE[step.key] || step.key === "optimize") ? <details className="mt-1 text-xs text-slate-500"><summary className="cursor-pointer">დეტალები</summary><p>{step.detail_ka}</p></details> : null}
        {checks.length ? (
          <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-brand-600 hover:underline">
            <ChevronDown className={clsx("h-3 w-3 transition-transform", open && "rotate-180")} />
            {open ? "შემოწმებების დამალვა" : `${checks.length} შემოწმების ნახვა`}
          </button>
        ) : null}
        {open ? (
          <div className="mt-2 overflow-hidden rounded-lg border border-slate-200">
            <table className="min-w-full divide-y divide-slate-100 text-[11px]">
              <tbody className="divide-y divide-slate-100 bg-white">
                {checks.map((c, index) => (
                  <tr key={`${c.rule}-${index}`}>
                    <td className="px-2.5 py-1.5 font-mono text-slate-500">{c.rule}</td>
                    <td className="px-2.5 py-1.5">
                      <Badge tone={c.status === "pass" ? "green" : c.status === "block" ? "red" : c.status === "approval" ? "amber" : "slate"}>
                        {c.status}
                      </Badge>
                    </td>
                    <td className="px-2.5 py-1.5 text-slate-600">{c.message_ka}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {step.data?.mcp_transport ? <p className="mt-1 text-[10px] text-slate-400">MCP ტრანსპორტი: {String(step.data.mcp_transport)}</p> : null}
      </div>
    </li>
  );
}

function BasketTable({ basket }: { basket: Basket }) {
  return (
    <div className="overflow-hidden rounded-xl border border-slate-200">
      <table className="min-w-full divide-y divide-slate-100 text-xs">
        <thead className="bg-slate-50">
          <tr>
            <th className="px-3 py-2 text-left font-semibold text-slate-500">პროდუქტი</th>
            <th className="px-3 py-2 text-right font-semibold text-slate-500">რაოდ.</th>
            <th className="px-3 py-2 text-right font-semibold text-slate-500">ფასი</th>
            <th className="px-3 py-2 text-right font-semibold text-slate-500">ჯამი</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 bg-white">
          {basket.items.map((item) => (
            <tr key={`${item.product_id}-${item.merchant_id}`}>
              <td className="px-3 py-2">
                <p className="font-medium text-slate-800">{item.name_ka}</p>
                <p className="text-[10px] text-slate-400">{item.merchant_id} · {item.category}{item.is_essential ? " · აუცილებელი" : ""}</p>
              </td>
              <td className="px-3 py-2 text-right tabular-nums">{item.quantity}</td>
              <td className="px-3 py-2 text-right tabular-nums">{money(item.unit_price)}</td>
              <td className="px-3 py-2 text-right font-medium tabular-nums">{money(item.line_total)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot className="bg-slate-50 text-xs">
          <tr>
            <td colSpan={3} className="px-3 py-1.5 text-right text-slate-500">პროდუქტები</td>
            <td className="px-3 py-1.5 text-right tabular-nums">{money(basket.items_total)}</td>
          </tr>
          <tr>
            <td colSpan={3} className="px-3 py-1.5 text-right text-slate-500">მიწოდება</td>
            <td className="px-3 py-1.5 text-right tabular-nums">{money(basket.delivery_total)}</td>
          </tr>
          <tr>
            <td colSpan={3} className="px-3 py-1.5 text-right font-semibold text-slate-700">სულ</td>
            <td className="px-3 py-1.5 text-right font-bold tabular-nums text-slate-900">{money(basket.total)}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

export default function AssistantPage() {
  const { bootstrap, refresh, notify } = useApp();
  const [message, setMessage] = useState(EXAMPLES[0]);
  const [demoCash, setDemoCash] = useState("");
  const [steps, setSteps] = useState<RunStep[]>([]);
  const [run, setRun] = useState<AgentRun | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadedOrder, setLoadedOrder] = useState<Order | null>(null);
  const [loadingOrder, setLoadingOrder] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const orderId = params.get("order");
    if (!orderId) return;
    setLoadingOrder(true);
    api<Order>(`/orders/${orderId}`)
      .then((o) => setLoadedOrder(o))
      .catch((e) => setError(e instanceof Error ? e.message : "შეკვეთა ვერ ჩაიტვირთა"))
      .finally(() => setLoadingOrder(false));
  }, []);

  async function runAgent(text: string) {
    if (!text.trim() || running || abortRef.current) return;
    if (demoCash.trim() !== "" && (!Number.isFinite(Number(demoCash)) || Number(demoCash) < 0 || Number(demoCash) > 100000)) { setError("მიუთითეთ სწორი თანხა."); return; }
    setRunning(true);
    setError(null);
    setSteps([]);
    setRun(null);
    setLoadedOrder(null);
    abortRef.current = new AbortController();
    try {
      const response = await fetch("/api/agent/runs/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-User-Id": getUserId() },
        body: JSON.stringify({ message: text.trim(), ...(demoCash.trim() !== "" ? { demo_cash: Number(demoCash) } : {}) }),
        signal: abortRef.current.signal,
      });
      if (!response.ok || !response.body) {
        throw new Error(`ნაკადი ვერ გაიხსნა (HTTP ${response.status})`);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let finished = false;
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() || "";
        for (const chunk of chunks) {
          const line = chunk.split("\n").find((l) => l.startsWith("data: "));
          if (!line) continue;
          const payload = JSON.parse(line.slice(6));
          if (payload.type === "step") {
            setSteps((prev) => {
              const existing = prev.findIndex((s) => s.key === payload.step.key);
              if (existing >= 0) {
                const copy = [...prev];
                copy[existing] = payload.step;
                return copy;
              }
              return [...prev, payload.step];
            });
          } else if (payload.type === "result") {
            const resultRun = payload.run?.run ?? payload.run;
            if (!resultRun || typeof resultRun.status !== "string" || typeof resultRun.id !== "string") {
              throw new Error("აგენტის პასუხის ფორმატი არასწორია");
            }
            setRun(resultRun);
            finished = true;
            await refresh();
            notify({ kind: resultRun.status === "completed" ? "success" : "info", text: "აგენტის გაშვება დასრულდა." });
          } else if (payload.type === "error") {
            throw new Error(payload.error?.message || "აგენტის შეცდომა");
          }
        }
      }
      if (!finished) {
        throw new Error("კავშირი დასრულდა საბოლოო პასუხის გარეშე. ახალი შესყიდვის გაშვებამდე შეამოწმეთ შეკვეთები.");
      }
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError(err instanceof TypeError ? "კავშირი გაწყდა. აგენტი შესაძლოა კვლავ მუშაობდეს — ხელახლა გაშვებამდე შეამოწმეთ შეკვეთები." : err instanceof Error ? err.message : "აგენტი ვერ გაეშვა.");
      }
    } finally {
      abortRef.current = null;
      setRunning(false);
    }
  }

  const firewallChecks = useMemo(() => {
    const security = steps.find((s) => s.key === "security_check");
    return (security?.data?.checks as { rule: string; status: string; message_ka: string }[] | undefined) || [];
  }, [steps]);

  const result = run?.result || {};
  const order = loadedOrder || run?.order || null;
  const basket: Basket | null = run?.basket || null;
  const transport = (result.mcp_transport as string) || (steps.find((s) => s.key === "search")?.data?.transport as string) || bootstrap?.mcp_transport;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">AI ასისტენტი</h1>
        <p className="mt-1 text-sm text-slate-500">
          მითხარით, რა გჭირდებათ და რა თანხის ფარგლებში.
        </p>
      </div>

      <div className="grid items-start gap-5 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader title="რა გსურთ შეიძინოთ?" />
          <div className="space-y-3 p-4">
            <textarea
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              aria-label="შესყიდვის მოთხოვნა"
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  if (!running && message.trim()) void runAgent(message);
                }
              }}
              rows={4}
              maxLength={2000}
              className="input resize-none"
              placeholder="მაგ: იყიდე რძე, პური და კვერცხი 30 ლარამდე…"
            />
            <p className="text-xs text-slate-500">Enter — გაგზავნა · Shift + Enter — ახალი ხაზი</p>
            <details className="text-xs text-slate-600"><summary className="cursor-pointer">მოთხოვნის მაგალითები</summary><div className="mt-2 flex flex-wrap gap-1.5">
              {EXAMPLES.map((ex) => (
                <button key={ex} type="button" onClick={() => setMessage(ex)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs text-left text-slate-600 hover:border-brand-300 hover:bg-brand-50">
                  {ex}
                </button>
              ))}
            </div></details>
            <label className="block text-xs text-slate-600">ხელმისაწვდომი თანხა (დემო, სურვილისამებრ)
              <input aria-label="ხელმისაწვდომი თანხა" type="number" min="0" max="100000" step="0.01" value={demoCash} disabled={running} onChange={e => setDemoCash(e.target.value)} placeholder="მაგ. 50 ₾" className="input mt-1" />
            </label>
            <button type="button" onClick={() => runAgent(message)} disabled={running || !message.trim()} className="btn-primary w-full">
              {running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
              {running ? "მუშავდება…" : "შესყიდვის დაწყება"}
            </button>
            <details className="rounded-xl bg-slate-50 p-3 text-xs leading-5 text-slate-600">
              <summary className="cursor-pointer font-medium">ტექნიკური დეტალები</summary>
              <p><strong>დაგეგმვა:</strong> {bootstrap?.llm.configured ? `LLM (${bootstrap.llm.model})` : "დეტერმინისტული fallback"}</p>
              <p><strong>MCP ტრანსპორტი:</strong> {transport || "—"}</p>
              <p><strong>უსაფრთხოება:</strong> კოდში დამოუკიდებელი ფარიკაობა — აგენტი ვერ ცვლის ბიუჯეტს ან ლიმიტებს.</p>
              <p><strong>ფასები:</strong> დემო კატალოგი.</p>
            </details>
            {error ? (
              <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" /> {error}
              </div>
            ) : null}
          </div>
        </Card>

        <Card className="lg:col-span-3">
          <CardHeader
            title="შესყიდვის მიმდინარეობა"
            subtitle={running ? "მიმდინარეობს…" : run ? undefined : "დაწერეთ მოთხოვნა დასაწყებად"}
            right={run ? <StatusBadge status={run.status} /> : <Badge tone="slate">მოლოდინი</Badge>}
          />
          <div className="p-4" aria-live="polite">
            {steps.length ? (
              <ol className="relative border-l border-slate-200 pl-1">
                {steps.map((s) => (
                  <StepRow key={s.key} step={s} />
                ))}
              </ol>
            ) : (
              <EmptyState title={running ? "აგენტი მუშაობს…" : "მოთხოვნა ჯერ არ გაშვებულა"} hint="შესყიდვის დაწყების შემდეგ შედეგებს აქ ნახავთ." />
            )}
            {run?.error ? (
              <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                <p className="font-semibold">გაშვება ვერ დასრულდა</p>
                <p className="mt-0.5">{run.error}</p>
              </div>
            ) : null}
          </div>
        </Card>
      </div>

      {steps.filter(s => s.key === "financial" && Number(s.data?.shortfall || 0) > 0).map(s => <Card key={s.key}>
        <div className="p-5 space-y-3">
          <h2 className="font-semibold text-basil">თანხა არასაკმარისია</h2>
          <p className="text-sm">დანაკლისი: <strong>{money(Number(s.data?.shortfall || 0))}</strong></p>
          <details className="rounded-xl border border-brand-100 bg-brand-50 p-4">
            <summary className="cursor-pointer font-semibold text-basil">TBC ბანკი — დახმარების ვარიანტები</summary>
            <div className="mt-4 space-y-3 text-sm">
              <details className="rounded-lg bg-white p-3"><summary className="cursor-pointer font-medium">მეგობრისგან თანხის მოთხოვნა</summary><p className="mt-2">მოითხოვეთ დანაკლისის დაფარვა. მოთხოვნა ავტომატურად არ იგზავნება.</p><button type="button" className="btn-secondary mt-2" onClick={async()=>{try{await navigator.clipboard.writeText("შეგიძლია დამეხმარო "+money(Number(s.data?.shortfall || 0))+"-ით ოჯახის შესყიდვისთვის?");notify({kind:"success",text:"მოთხოვნის ტექსტი დაკოპირდა."});}catch{notify({kind:"error",text:"კოპირება ვერ შესრულდა."});}}}>ტექსტის კოპირება</button></details>
              <details className="rounded-lg bg-white p-3"><summary className="cursor-pointer font-medium">სესხის განხილვა</summary><p className="mt-2">საჭირო თანხა: {money(Number(s.data?.shortfall || 0))}. პირობებს, პროცენტსა და დასაშვებობას ბანკი განსაზღვრავს. რეალური განაცხადი არ იგზავნება.</p></details>
              <details className="rounded-lg bg-white p-3"><summary className="cursor-pointer font-medium">თანხის განაწილება</summary><p className="mt-2">ორ ადამიანზე: {money(Math.floor(Number(s.data?.shortfall || 0)*100/2)/100)} + {money(Math.ceil(Number(s.data?.shortfall || 0)*100/2)/100)}. ეს მხოლოდ თანაბარი გაყოფის მაგალითია, არა საბანკო განვადება.</p></details>
            </div>
          </details>
          <p className="text-xs text-slate-600">დემო კონცეფცია. დაფინანსება არ გააქტიურებულა; ბიუჯეტი არ შეცვლილა. დამატებითი თანხის მიღების შემდეგ ხელახლა დაგეგმეთ კალათა.</p>
        </div>
      </Card>)}

      {loadingOrder ? <p className="text-xs text-slate-500">შეკვეთა იტვირთება…</p> : null}

      {basket ? (
        <div className="grid gap-5 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader
              title="შემოთავაზებული კალათა"
              subtitle={`${basket.items.length} პროდუქტი`}
              right={<Badge tone="blue">{money(basket.total)}</Badge>}
            />
            <div className="space-y-3 p-4">
              <BasketTable basket={basket} />
              <div className="grid gap-2 sm:grid-cols-3">
                <div className="rounded-lg bg-slate-50 p-2.5 text-xs">
                  <p className="text-slate-500">დაზოგვა</p>
                  <p className="font-semibold text-emerald-700">{money(basket.savings)}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5 text-xs">
                  <p className="text-slate-500">მაღაზიები</p>
                  <p className="font-semibold text-slate-800">{basket.merchant_ids.join(", ") || "—"}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5 text-xs">
                  <p className="text-slate-500">მიწოდება</p>
                  <p className="font-semibold text-slate-800">{money(basket.delivery_total)}</p>
                </div>
              </div>
              <details className="text-xs leading-5 text-slate-600"><summary className="cursor-pointer font-medium">რატომ ეს კალათა?</summary><p className="mt-2">{basket.explanation_ka}</p></details>
              <p className="text-[10px] text-slate-400">{basket.price_note_ka || "ფასები დემო კატალოგიდან — რეალური მაღაზიის ფასები არ არის დადასტურებული."}</p>
              <div className="flex gap-2">
                <Link href="/basket" className="btn-secondary text-xs">კალათის გვერდი</Link>
                {run?.order_id ? <Link href={`/orders?order=${run.order_id}`} className="btn-secondary text-xs">შეკვეთა</Link> : null}
              </div>
            </div>
          </Card>

          <div className="space-y-5">
            {order ? (
              <Card>
                <CardHeader title="შეკვეთის სტატუსი" right={<StatusBadge status={order.status} />} />
                <div className="p-4">
                  <KeyValue
                    rows={[
                      ["ჯამი", money(order.total)],

                    ]}
                  />
                  <div className="mt-3">
                    <ApprovalBox order={{ ...order, approval_reasons: order.approval_reasons || [] }} basketId={order.basket_id || basket?.id} onDone={() => { void (async () => {
                      try {
                        const updated = await api<Order>(`/orders/${order.id}`);
                        setRun((prev) => prev ? { ...prev, order: updated } : prev);
                        if (updated.basket_id && updated.basket_id !== basket?.id) {
                          const response = await api<{ basket: Basket }>(`/baskets/${updated.basket_id}`);
                          setRun((prev) => prev ? { ...prev, basket: response.basket } : prev);
                        }
                      } catch (err) {
                        setError(err instanceof Error ? err.message : "შეკვეთის განახლება ვერ მოხერხდა");
                      }
                    })(); }} />
                  </div>
                </div>
              </Card>
            ) : null}

            {firewallChecks.length ? (
              <Card>
                <CardHeader title="უსაფრთხოების შემოწმებები"  />
                <div className="max-h-72 overflow-auto p-3">
                  <ul className="space-y-1.5">
                    {firewallChecks.map((c, index) => (
                      <li key={`${c.rule}-${index}`} className="flex items-start gap-2 text-[11px]">
                        <span className={clsx("mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full", c.status === "pass" ? "bg-emerald-500" : c.status === "block" ? "bg-rose-500" : c.status === "approval" ? "bg-amber-500" : "bg-slate-300")} />
                        <div>
                          <span className="font-mono text-slate-500">{c.rule}</span>
                          <p className="text-slate-600">{c.message_ka}</p>
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              </Card>
            ) : null}
          </div>
        </div>
      ) : null}

      {loadedOrder ? (
        <Card>
          <CardHeader title="ჩატვირთული შეკვეთა" subtitle={`${loadedOrder.id} · ${dateKa(loadedOrder.created_at)}`} right={<StatusBadge status={loadedOrder.status} />} />
          <div className="grid gap-4 p-4 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <div className="overflow-hidden rounded-xl border border-slate-200">
                <table className="min-w-full divide-y divide-slate-100 text-xs">
                  <thead className="bg-slate-50">
                    <tr>
                      <th className="px-3 py-2 text-left">პროდუქტი</th>
                      <th className="px-3 py-2 text-right">რაოდ.</th>
                      <th className="px-3 py-2 text-right">ჯამი</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {loadedOrder.items.map((i) => (
                      <tr key={`${i.product_id}-${i.merchant_id}`}>
                        <td className="px-3 py-2">{i.name_ka}</td>
                        <td className="px-3 py-2 text-right">{i.quantity}</td>
                        <td className="px-3 py-2 text-right">{money(i.line_total)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {Array.isArray((loadedOrder.firewall_summary as any)?.blocks) || (loadedOrder.firewall_summary as any)?.blocks ? (
                <p className="mt-2 text-xs text-rose-700">დაბლოკვები: {JSON.stringify((loadedOrder.firewall_summary as any).blocks)}</p>
              ) : null}
            </div>
            <div>
              <ApprovalBox order={loadedOrder} basketId={loadedOrder.basket_id} onDone={() => { window.location.reload(); }} />
            </div>
          </div>
        </Card>
      ) : null}

      {run && !basket ? (
        <Card>
          <CardHeader title="გაშვების შედეგი" subtitle={run.status} />
          <div className="p-4 text-sm text-slate-600">
            <p>{(result as any)?.payment?.message_ka || (result as any)?.plan?.explanation_ka || "შედეგი დეტალურად ჩანს ნაბიჯებში."}</p>
            {(result as any)?.firewall?.blocks?.length ? (
              <div className="mt-2 flex flex-wrap gap-1">
                {(result as any).firewall.blocks.map((b: string) => <Badge key={b} tone="red">{b}</Badge>)}
              </div>
            ) : null}
          </div>
        </Card>
      ) : null}

      <p className="text-[11px] leading-5 text-slate-400">
        გაფრთხილება: მაღაზიის ტექსტი განიხილება როგორც არასანდო მონაცემი. აგენტს არ აქვს უფლება შეცვალოს ბიუჯეტი, ლიმიტი, მანდატი ან გადაიხადოს დამტკიცების გარეშე.
        გადახდა ხდება მხოლოდ სანდბოქსის mock პროვაიდერით.
      </p>
    </div>
  );
}
