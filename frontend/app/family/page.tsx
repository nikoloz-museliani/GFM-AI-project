"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { AutoShopping } from "@/components/AutoShopping";
import { FlittCard } from "@/components/FlittCard";
import {
  BookOpen,
  Brain,
  CalendarClock,
  Check,
  History,
  PiggyBank,
  Save,
  ShieldCheck,
  ShoppingBasket,
  Sparkles,
  Users,
  Wallet,
} from "lucide-react";
import clsx from "clsx";
import { api, dateKa, money } from "@/lib/api";
import type { FamilyMemory } from "@/lib/types";
import { useApp } from "@/components/AppProvider";
import { Alert, Badge, Card, CardHeader, EmptyState, Progress, Spinner, Stat } from "@/components/ui";

const CATEGORY_KA: Record<string, string> = {
  dairy: "რძის პროდუქტები",
  bakery: "პური და ცომეული",
  meat: "ხორცი",
  seafood: "თევზი",
  produce: "ბოსტნეული და ხილი",
  pantry: "სასურსათო",
  beverages: "სასმელები",
  household: "საყოფაცხოვრებო",
  baby: "ბავშვის",
  pharmacy: "აფთიაქი",
  eggs: "კვერცხი",
  alcohol: "ალკოჰოლი",
  personal_care: "პირადი მოვლა",
};

const ROLE_KA: Record<string, string> = {
  owner: "მფლობელი",
  adult: "უფროსი",
  teen: "მოზარდი",
  child: "ბავშვი",
};

export default function FamilyPage() {
  const { bootstrap, refresh, notify } = useApp();
  const [memory, setMemory] = useState<FamilyMemory | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [monthly, setMonthly] = useState("");
  const [weekly, setWeekly] = useState("");
  const [autonomous, setAutonomous] = useState("");
  const [exclusions, setExclusions] = useState("");
  const [notes, setNotes] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const m = await api<FamilyMemory>("/family/memory");
      setMemory(m);
      setMonthly(String(m.policy.monthly_budget));
      setWeekly(String(m.policy.weekly_budget));
      setAutonomous(String(m.policy.autonomous_limit));
      setExclusions((m.preferences.exclusions || []).join(", "));
      setNotes(m.preferences.notes_ka || "");
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "ოჯახის მონაცემები ვერ ჩაიტვირთა");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const isOwner = bootstrap?.identity.is_owner ?? false;
  const budget = bootstrap?.budget;

  async function save() {
    if (!memory) return;
    setSaving(true);
    try {
      await api("/family/policy", {
        method: "PUT",
        body: JSON.stringify({
          policy: {
            monthly_budget: Number(monthly),
            weekly_budget: Number(weekly),
            autonomous_limit: Number(autonomous),
          },
          preferences: {
            exclusions: exclusions.split(",").map((s) => s.trim()).filter(Boolean),
            notes_ka: notes,
          },
        }),
      });
      await Promise.all([load(), refresh()]);
      notify({ kind: "success", text: "ოჯახის პოლიტიკა განახლდა და აუდიტში დაფიქსირდა." });
    } catch (e) {
      notify({ kind: "error", text: e instanceof Error ? e.message : "შენახვა ვერ შესრულდა" });
    } finally {
      setSaving(false);
    }
  }

  const topCategories = useMemo(() => {
    if (!memory) return [];
    const total = memory.category_frequency.reduce((s, c) => s + c.purchases, 0) || 1;
    return [...memory.category_frequency].sort((a, b) => b.purchases - a.purchases).slice(0, 6).map((c) => ({ ...c, pct: (c.purchases / total) * 100 }));
  }, [memory]);

  if (loading && !memory) return <Spinner label="ოჯახის მეხსიერება იტვირთება…" />;
  if (error) return <EmptyState title="ოჯახის მეხსიერება ვერ ჩაიტვირთა" hint={error} />;
  if (!memory || !bootstrap) return null;

  const b = memory.policy;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">ოჯახი და ბიუჯეტი</h1>
        <p className="mt-1 text-sm text-slate-500">
          ბიუჯეტი, წესები, წევრები და ისტორიიდან შეფასებული ჩვევები. პოლიტიკის შეცვლა მხოლოდ ადამიან მფლობელს შეუძლია — აგენტს ამის კოდ-გზა არ აქვს.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="თვიური ბიუჯეტი" value={money(b.monthly_budget)} hint={`დარჩა ${money(budget?.month_remaining ?? 0)}`} />
        <Stat label="კვირეული ბიუჯეტი" value={money(b.weekly_budget)} hint={`დარჩა ${money(budget?.week_remaining ?? 0)}`} tone={(budget?.week_used_pct ?? 0) > 80 ? "warn" : "default"} />
        <Stat label="ავტონომიური ლიმიტი" value={money(b.autonomous_limit)} hint="ამ ზღვარზე ზემოთ — ადამიანის დამტკიცება" tone="good" />
        <Stat label="შვილობილი ვადა" value={`${b.mandate_expiry_days} დღე`} hint="მანდატის ვადა გადახდის დროს მოწმდება" />
      </div>

      {isOwner ? <FlittCard /> : null}
      <AutoShopping isOwner={isOwner} />
      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="ბიუჯეტის პარამეტრები"
            subtitle={isOwner ? "შეცვალეთ ოჯახის ბიუჯეტი და ლიმიტები" : "მხოლოდ მფლობელს შეუძლია ცვლილება"}
            right={<Wallet className="h-5 w-5 text-slate-400" />}
          />
          <div className="grid gap-4 p-5 sm:grid-cols-3">
            <label>
              <span className="label">თვიური (₾)</span>
              <input value={monthly} onChange={(e) => setMonthly(e.target.value)} inputMode="decimal" disabled={!isOwner} className="input" />
            </label>
            <label>
              <span className="label">კვირეული (₾)</span>
              <input value={weekly} onChange={(e) => setWeekly(e.target.value)} inputMode="decimal" disabled={!isOwner} className="input" />
            </label>
            <label>
              <span className="label">ავტონომიური (₾)</span>
              <input value={autonomous} onChange={(e) => setAutonomous(e.target.value)} inputMode="decimal" disabled={!isOwner} className="input" />
            </label>
          </div>
          <div className="grid gap-4 border-t border-slate-100 p-5 sm:grid-cols-2">
            <label>
              <span className="label">გამორიცხვები (მძიმით)</span>
              <input value={exclusions} onChange={(e) => setExclusions(e.target.value)} disabled={!isOwner} className="input" placeholder="ალკოჰოლი, ენერგეტიკული" />
            </label>
            <label>
              <span className="label">შენიშვნა ოჯახისთვის</span>
              <input value={notes} onChange={(e) => setNotes(e.target.value)} disabled={!isOwner} className="input" maxLength={400} />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 px-5 py-3">
            <button type="button" onClick={save} disabled={!isOwner || saving} className="btn-primary text-xs">
              <Save className="h-3.5 w-3.5" /> {saving ? "ინახება…" : "შენახვა"}
            </button>
            <span className="text-[11px] text-slate-500">წესი: 0 &lt; ავტონომიური ≤ კვირეული ≤ თვიური</span>
          </div>
          {!isOwner ? (
            <div className="px-5 pb-4">
              <Alert tone="info" title="შეზღუდული წვდომა">
                მიმდინარე მომხმარებელი ({bootstrap.identity.name}) არ არის მფლობელი. შეცვალეთ მომხმარებელი ზედა მენიუდან.
              </Alert>
            </div>
          ) : null}
          <div className="border-t border-slate-100 p-5">
            <div className="mb-3 flex items-center gap-1.5 text-xs font-semibold text-slate-600"><ShieldCheck className="h-3.5 w-3.5" /> დაშვებული და სავალდებულო კატეგორიები</div>
            <div className="flex flex-wrap gap-1.5">
              {b.allowed_categories.map((c) => (
                <Badge key={c} tone={b.approval_categories.includes(c) ? "amber" : "slate"}>
                  {CATEGORY_KA[c] || c}
                  {b.approval_categories.includes(c) ? " · დამტკიცება" : ""}
                </Badge>
              ))}
            </div>
            <p className="mt-2 text-[11px] leading-4 text-slate-500">
              ალკოჰოლი დაბლოკილია პოლიტიკით. რეცეპტული მედიკამენტები ყოველთვის იბლოკება; აფთიაქის ნებისმიერი კალათა მოითხოვს ადამიანის დამტკიცებას.
            </p>
          </div>
        </Card>

        <Card>
          <CardHeader title="ოჯახის წევრები" subtitle={`${memory.members.length} წევრი`} right={<Users className="h-5 w-5 text-slate-400" />} />
          <ul className="divide-y divide-slate-100">
            {memory.members.map((m) => (
              <li key={m.id} className="flex items-center justify-between gap-2 px-4 py-2.5">
                <div>
                  <p className="text-sm font-medium text-slate-800">{m.name}</p>
                  <p className="text-[10px] text-slate-400">{m.email}</p>
                </div>
                <div className="text-right">
                  <Badge tone={m.role === "owner" ? "blue" : m.can_approve ? "green" : "slate"}>{ROLE_KA[m.role] || m.role}</Badge>
                  <p className="mt-0.5 text-[10px] text-slate-400">{m.can_approve ? "ამტკიცების უფლება" : "მხოლოდ მოთხოვნა"}</p>
                </div>
              </li>
            ))}
          </ul>
          <div className="border-t border-slate-100 p-4 text-[11px] leading-4 text-slate-500">
            <p className="flex items-start gap-1.5"><Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0" /> დემო ავტორიზაცია: მომხმარებელი ირჩევა ზედა მენიუდან (`X-User-Id`). რეალურ პროდუქტში — OAuth/სესია.</p>
          </div>
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="მალე ამოიწურება" subtitle="სავარაუდო მარაგი, შესყიდვების მიხედვით" right={<CalendarClock className="h-5 w-5 text-slate-400" />} />
          <div className="max-h-96 overflow-auto">
            <table className="min-w-full divide-y divide-slate-100 text-xs">
              <thead className="sticky top-0 bg-slate-50">
                <tr>
                  <th className="px-3 py-2 text-left font-semibold text-slate-500">პროდუქტი</th>
                  <th className="px-3 py-2 text-left font-semibold text-slate-500">ინტერვალი</th>
                  <th className="px-3 py-2 text-left font-semibold text-slate-500">მოლოდინი</th>
                  <th className="px-3 py-2 text-right font-semibold text-slate-500">სიზუსტე</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {[...memory.recurring].sort((a, z) => (a.due_in_days ?? 99) - (z.due_in_days ?? 99)).map((r) => (
                  <tr key={r.product_id}>
                    <td className="px-3 py-2">
                      <p className="font-medium text-slate-800">{r.name_ka}</p>
                      <p className="text-[10px] text-slate-400">{CATEGORY_KA[r.category] || r.category} · {r.size_label}</p>
                    </td>
                    <td className="px-3 py-2 tabular-nums text-slate-600">{r.interval_days.toFixed(1)} დღე</td>
                    <td className="px-3 py-2">
                      <Badge tone={r.due_in_days !== null && r.due_in_days <= 2 ? "amber" : "slate"}>
                        {r.due_in_days === null ? "—" : r.due_in_days <= 0 ? "ვადა ახლა" : `${r.due_in_days.toFixed(1)} დღეში`}
                      </Badge>
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums text-slate-500">{(r.confidence * 100).toFixed(0)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="border-t border-slate-100 px-4 py-2 text-[10px] leading-4 text-slate-400">{memory.estimate_note_ka}</p>
        </Card>

        <Card>
          <CardHeader title="კატეგორიების სიხშირე" subtitle="ისტორიული შესყიდვები" right={<BookOpen className="h-5 w-5 text-slate-400" />} />
          <div className="space-y-3 p-4">
            {topCategories.map((c) => (
              <div key={c.category}>
                <div className="mb-1 flex items-center justify-between text-xs">
                  <span className="font-medium text-slate-700">{CATEGORY_KA[c.category] || c.category}</span>
                  <span className="tabular-nums text-slate-500">{c.purchases} ყიდვა · {money(c.total)}</span>
                </div>
                <Progress value={c.pct} />
              </div>
            ))}
            {!topCategories.length ? <EmptyState title="ისტორია ცარიელია" /> : null}
          </div>
          <div className="border-t border-slate-100 p-4 text-[11px] leading-4 text-slate-500">
            <p className="flex items-start gap-1.5"><ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {memory.privacy_note_ka}</p>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="ბოლო შესყიდვების ისტორია"
          subtitle={`${memory.recent_history.length} ჩანაწერი · დემო მონაცემები`}
          right={
            <div className="flex gap-2">
              <Link href="/assistant" className="btn-secondary text-xs"><Sparkles className="h-3.5 w-3.5" /> ახალი შესყიდვა</Link>
              <Link href="/basket" className="btn-secondary text-xs"><ShoppingBasket className="h-3.5 w-3.5" /> კალათა</Link>
            </div>
          }
        />
        {memory.recent_history.length ? (
          <div className="max-h-80 overflow-auto">
            <table className="min-w-full divide-y divide-slate-100 text-xs">
              <thead className="sticky top-0 bg-slate-50">
                <tr>
                  <th className="px-3 py-2 text-left font-semibold text-slate-500">პროდუქტი</th>
                  <th className="px-3 py-2 text-left font-semibold text-slate-500">კატეგორია</th>
                  <th className="px-3 py-2 text-right font-semibold text-slate-500">რაოდ.</th>
                  <th className="px-3 py-2 text-right font-semibold text-slate-500">ფასი</th>
                  <th className="px-3 py-2 text-left font-semibold text-slate-500">მაღაზია</th>
                  <th className="px-3 py-2 text-left font-semibold text-slate-500">თარიღი</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {memory.recent_history.map((h, i) => (
                  <tr key={`${h.product_id}-${h.purchased_at}-${i}`}>
                    <td className="px-3 py-2 font-medium text-slate-800">{h.name_ka}</td>
                    <td className="px-3 py-2 text-slate-500">{CATEGORY_KA[h.category] || h.category}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{h.quantity}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{money(h.unit_price)}</td>
                    <td className="px-3 py-2 font-mono text-[10px] text-slate-500">{h.merchant_id}</td>
                    <td className="whitespace-nowrap px-3 py-2 text-[10px] text-slate-500">{dateKa(h.purchased_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-5"><EmptyState title="ისტორია ცარიელია" hint="დემოს გადატვირთვისას ისტორია ხელახლა იქმნება." /></div>
        )}
        <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 px-4 py-2.5 text-[10px] text-slate-400">
          <span className="flex items-center gap-1"><History className="h-3 w-3" /> ისტორია გამოიყენება მხოლოდ შეთავაზებების შესაქმნელად — არა ავტომატური გადახდისთვის.</span>
          <span className="flex items-center gap-1"><PiggyBank className="h-3 w-3" /> დაზოგვა ამ თვეში: {money(budget?.savings_month ?? 0)}</span>
          <span className="flex items-center gap-1"><Check className="h-3 w-3" /> პოლიტიკა განახლდა {dateKa(b.updated_at)}</span>
        </div>
      </Card>

      <p className="text-[11px] leading-5 text-slate-400">
        ოჯახის მეხსიერება არის ლოკალური დემო მონაცემები. რეალურ პროდუქტში საჭიროა მონაცემთა მინიმიზაცია, თანხმობა და წაშლის უფლება — იხ. README-ის P2 გეგმა.
      </p>
    </div>
  );
}
