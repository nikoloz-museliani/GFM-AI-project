"use client";

import { useState } from "react";
import { api, money } from "@/lib/api";
import { Card, CardHeader, Badge } from "@/components/ui";

type Analysis = {
  cost: number; demo_cash: number; policy_available: number; available: number;
  cash_gap: number; policy_gap: number; shortfall: number;
  options: { id: string; title_ka: string; amount: number | null; detail_ka: string }[];
  illustrative_schedule: number[]; explanation_ka: string; explanation_source: string;
};

export function FinancialRecovery({ initialCost = 120 }: { initialCost?: number }) {
  const [cost, setCost] = useState(String(initialCost));
  const [cash, setCash] = useState("80");
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function analyze() {
    setBusy(true); setError(""); setAnalysis(null);
    try {
      setAnalysis(await api<Analysis>(`/family/financial-recovery?cost=${encodeURIComponent(cost)}&demo_cash=${encodeURIComponent(cash)}`));
    } catch (e) {
      setError(e instanceof Error ? e.message : "ანალიზი ვერ შესრულდა.");
    } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader title="ჭკვიანი ფინანსური აღდგენა · TBC კონცეფცია" subtitle="სატესტო თანხა, რეალური ოჯახის ბიუჯეტის წესები — საბანკო კავშირის გარეშე" right={<Badge tone="blue">DEMO</Badge>} />
      <div className="space-y-4 p-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-sm">სასურველი შესყიდვის ღირებულება (₾)
            <input className="input mt-1" type="number" min="0.01" max="100000" step="0.01" value={cost} disabled={busy} onChange={e => { setCost(e.target.value); setAnalysis(null); }} />
          </label>
          <label className="text-sm">ხელმისაწვდომი თანხა (სიმულაცია, ₾)
            <input className="input mt-1" type="number" min="0" max="100000" step="0.01" value={cash} disabled={busy} onChange={e => { setCash(e.target.value); setAnalysis(null); }} />
          </label>
        </div>
        <button className="btn-primary" type="button" onClick={analyze} disabled={busy || !Number.isFinite(Number(cost)) || Number(cost) <= 0 || Number(cost) > 100000 || cash === "" || !Number.isFinite(Number(cash)) || Number(cash) < 0 || Number(cash) > 100000}>{busy ? "ანალიზი მიმდინარეობს…" : "ფინანსური გამოსავლის მოძიება"}</button>
        {error && <p className="text-sm text-rose-700">{error}</p>}
        {analysis && <div className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-3">
            <div className="rounded-lg bg-slate-50 p-3">დასაშვები თანხა<br/><strong>{money(analysis.available)}</strong></div>
            <div className="rounded-lg bg-slate-50 p-3">თანხის დანაკლისი<br/><strong>{money(analysis.cash_gap)}</strong></div>
            <div className="rounded-lg bg-slate-50 p-3">ბიუჯეტის დანაკლისი<br/><strong>{money(analysis.policy_gap)}</strong></div>
          </div>
          <p className="text-sm text-slate-700"><strong>{analysis.explanation_source === "llm" ? "Gemini" : "წესებზე დაფუძნებული ანალიზი"}:</strong> {analysis.explanation_ka}</p>
          {analysis.options.map(o => <div key={o.id} className="rounded-lg border border-slate-200 p-3">
            <p className="font-semibold">{o.title_ka}{o.amount !== null ? " · " + money(o.amount) : ""}</p>
            <p className="text-sm text-slate-600">{o.detail_ka}</p>
          </div>)}
          {analysis.illustrative_schedule.length > 0 && <div className="rounded-lg border border-sky-200 bg-sky-50 p-3">
            <p className="font-semibold text-sky-900">თიბისი — განაწილების საილუსტრაციო კონცეფცია</p>
            <p className="mt-1 text-sm">{analysis.illustrative_schedule.map((v, i) => `${i + 1}: ${money(v)}`).join(" · ")}</p>
            <p className="mt-2 text-xs text-slate-700">მხოლოდ მათემატიკური მაგალითი, არა ბანკის შეთავაზება. პროცენტი, საკომისიო, შესაბამისობა და გადახდისუნარიანობა არ არის დადასტურებული. დაფინანსება არ აქტიურდება.</p>
          </div>}
          <p className="text-xs text-slate-500">ანალიზი არ ცვლის ბიუჯეტს, არ იწყებს გადარიცხვას და არ ქმნის ფინანსურ ვალდებულებას.</p>
        </div>}
      </div>
    </Card>
  );
}
