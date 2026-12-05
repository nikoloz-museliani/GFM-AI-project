"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  BadgeCheck,
  CalendarClock,
  CircleDollarSign,
  PiggyBank,
  ShieldAlert,
  Sparkles,
  TrendingDown,
  Wallet,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, dateKa, money } from "@/lib/api";
import type { Dashboard } from "@/lib/types";
import { useApp } from "@/components/AppProvider";
import { Badge, Card, CardHeader, EmptyState, Progress, Spinner, Stat, StatusBadge } from "@/components/ui";

const CATEGORY_KA: Record<string, string> = {
  dairy: "რძის პროდუქტები",
  bakery: "პური და ცომეული",
  meat: "ხორცი და ფრინველი",
  produce: "ბოსტნეული და ხილი",
  pantry: "სასურსათო",
  beverages: "სასმელები",
  household: "საყოფაცხოვრებო",
  personal_care: "პირადი მოვლა",
  baby: "ბავშვის პროდუქტები",
  pharmacy: "აფთიაქი",
  alcohol: "ალკოჰოლი",
};

const COLORS = ["#1c7ed6", "#12b886", "#f59f00", "#e64980", "#7950f2", "#15aabf", "#fa5252"];

export default function DashboardPage() {
  const { userId, bootstrap } = useApp();
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setData(null);
    api<Dashboard>("/dashboard")
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e instanceof Error ? e.message : "შეცდომა"));
    return () => {
      alive = false;
    };
  }, [userId]);

  if (error) return <EmptyState title="დაფის მონაცემები ვერ ჩაიტვირთა" hint={error} />;
  if (!data) return <Spinner label="დაფა იტვირთება…" />;

  const b = data.budget;
  const categoryData = Object.entries(data.category_spend)
    .filter(([, v]) => v > 0)
    .map(([k, v]) => ({ name: CATEGORY_KA[k] || k, value: Number(v.toFixed(2)) }))
    .sort((a, z) => z.value - a.value);
  const monthPct = b.monthly_budget ? (b.month_spent / b.monthly_budget) * 100 : 0;
  const weekPct = b.weekly_budget ? (b.week_spent / b.weekly_budget) * 100 : 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">{data.family.name}</h1>
            <Badge tone="blue">{data.family.city}</Badge>
            <Badge tone="slate">{data.family.members_count} წევრი</Badge>
          </div>
          <p className="mt-1 text-sm text-slate-500">
            დემო რეჟიმი · ბიუჯეტი, ხარჯები და შეკვეთები რეალურ ბაზაში ინახება · განახლდა {dateKa(data.generated_at)}
          </p>
        </div>
        <Link href="/assistant" className="btn-primary">
          <Sparkles className="h-4 w-4" /> ახალი შესყიდვა
        </Link>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          label="თვიური ბიუჯეტი"
          value={money(b.monthly_budget)}
          hint={`გამოყენებულია ${money(b.month_spent)} · დარჩა ${money(b.month_remaining)}`}
        />
        <Stat
          label="კვირეული ბიუჯეტი"
          value={money(b.week_remaining)}
          hint={`დარჩენილია ${b.week_used_pct}% გამოყენებულის შემდეგ`}
          tone={b.week_used_pct >= 85 ? "warn" : "default"}
        />
        <Stat
          label="ავტონომიური ლიმიტი"
          value={money(b.autonomous_limit)}
          hint="ამ თანხამდე აგენტი დამოუკიდებლად იხდის; ზემოთ — ადამიანი ამტკიცებს"
        />
        <Stat
          label="დაზოგვა ამ თვეში"
          value={money(b.savings_month)}
          hint="ოპტიმიზატორის მიერ ყველაზე ძვირ ვარიანტთან შედარებით"
          tone="good"
        />
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="ბიუჯეტის მდგომარეობა"
            subtitle="ყველა თანხა გამოითვლება შეკვეთებიდან — არ არის დემო ციფრები"
            right={<Wallet className="h-5 w-5 text-slate-400" />}
          />
          <div className="space-y-5 p-5">
            <div>
              <div className="mb-1.5 flex items-center justify-between text-xs">
                <span className="font-medium text-slate-600">თვიური</span>
                <span className="tabular-nums text-slate-500">
                  {money(b.month_spent)} / {money(b.monthly_budget)}
                </span>
              </div>
              <Progress value={monthPct} tone={monthPct > 90 ? "rose" : "brand"} />
            </div>
            <div>
              <div className="mb-1.5 flex items-center justify-between text-xs">
                <span className="font-medium text-slate-600">კვირეული</span>
                <span className="tabular-nums text-slate-500">
                  {money(b.week_spent)} / {money(b.weekly_budget)}
                </span>
              </div>
              <Progress value={weekPct} tone={weekPct > 90 ? "rose" : weekPct > 70 ? "amber" : "emerald"} />
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-xl bg-slate-50 p-3">
                <p className="text-[11px] text-slate-500">დაკავებული (მოლოდინში)</p>
                <p className="mt-0.5 text-sm font-semibold text-slate-800">{money(b.month_committed)}</p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <p className="text-[11px] text-slate-500">უცნობი გადახდები</p>
                <p className="mt-0.5 text-sm font-semibold text-slate-800">{money(b.month_reserved_unknown)}</p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <p className="text-[11px] text-slate-500">დამტკიცების მოლოდინში</p>
                <p className="mt-0.5 text-sm font-semibold text-slate-800">{b.pending_approvals} შეკვეთა</p>
              </div>
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader title="ხარჯები კატეგორიებით" subtitle="მიმდინარე თვე" right={<CircleDollarSign className="h-5 w-5 text-slate-400" />} />
          <div className="h-56 p-3">
            {categoryData.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={categoryData} dataKey="value" nameKey="name" innerRadius={44} outerRadius={78} paddingAngle={2}>
                    {categoryData.map((_, i) => (
                      <Cell key={i} fill={COLORS[i % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip formatter={(v: number) => money(v)} />
                </PieChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center text-xs text-slate-400">ამ თვეში ხარჯი ჯერ არ არის</div>
            )}
          </div>
          <div className="space-y-1 px-5 pb-5">
            {categoryData.slice(0, 4).map((c, i) => (
              <div key={c.name} className="flex items-center justify-between text-xs">
                <span className="flex items-center gap-1.5 text-slate-600">
                  <span className="h-2 w-2 rounded-full" style={{ background: COLORS[i % COLORS.length] }} />
                  {c.name}
                </span>
                <span className="tabular-nums font-medium">{money(c.value)}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="თვიური დინამიკა" subtitle="ბოლო 6 თვე · შეკვეთების ჯამი" right={<TrendingDown className="h-5 w-5 text-slate-400" />} />
          <div className="h-64 p-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.monthly_history}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: "#64748b" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64748b" }} width={48} />
                <Tooltip formatter={(v: number) => money(v)} />
                <Bar dataKey="spent" fill="#1c7ed6" radius={[6, 6, 0, 0]} maxBarSize={44} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <CardHeader title="მაღაზიების ხარჯი" subtitle="მიმდინარე თვე · შედარება" right={<BadgeCheck className="h-5 w-5 text-slate-400" />} />
          {data.spend_by_merchant.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>მაღაზია</th>
                    <th>დახარჯული</th>
                    <th className="w-1/3">წილი</th>
                  </tr>
                </thead>
                <tbody>
                  {data.spend_by_merchant.map((m) => {
                    const total = data.spend_by_merchant.reduce((s, x) => s + x.spent, 0) || 1;
                    const pct = (m.spent / total) * 100;
                    return (
                      <tr key={m.merchant}>
                        <td className="font-medium text-slate-800">{m.merchant}</td>
                        <td className="tabular-nums">{money(m.spent)}</td>
                        <td>
                          <div className="flex items-center gap-2">
                            <Progress value={pct} />
                            <span className="w-10 text-right text-[11px] text-slate-500">{pct.toFixed(0)}%</span>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-5">
              <EmptyState title="მაღაზიების ხარჯი ჯერ არ არის" hint="შეკვეთის დასრულების შემდეგ აქ გამოჩნდება რეალური განაწილება." />
            </div>
          )}
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="მოლოდინში მყოფი შეკვეთები"
            subtitle="ადამიანის გადაწყვეტილება საჭიროა"
            right={<Link href="/assistant" className="text-xs font-medium text-brand-600 hover:underline">ასისტენტი →</Link>}
          />
          {data.pending_orders.length ? (
            <ul className="divide-y divide-slate-100">
              {data.pending_orders.map((o) => (
                <li key={o.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs text-slate-500">{o.id}</span>
                      <StatusBadge status={o.status} />
                    </div>
                    <p className="mt-1 text-xs text-slate-500">{dateKa(o.created_at)} · {o.approval_reasons?.[0] || "—"}</p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-sm font-semibold tabular-nums">{money(o.total)}</span>
                    <Link href={`/assistant?order=${o.id}`} className="btn-secondary text-xs">
                      გადახედვა
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <div className="p-5">
              <EmptyState title="დამტკიცების მოლოდინში შეკვეთა არ არის" hint="ახალი მოთხოვნის შექმნა ასისტენტის გვერდიდან შეგიძლიათ." />
            </div>
          )}
        </Card>

        <Card>
          <CardHeader title="რეკომენდაციები" subtitle="წესებზე დაფუძნებული, ცოცხალი მონაცემებიდან" right={<Sparkles className="h-5 w-5 text-slate-400" />} />
          <div className="space-y-3 p-4">
            {data.recommendations.length ? (
              data.recommendations.map((r) => (
                <Link key={r.kind + r.title_ka} href={r.action} className="block rounded-xl border border-slate-100 bg-slate-50 p-3 transition-colors hover:border-brand-200 hover:bg-brand-50/50">
                  <p className="text-xs font-semibold text-slate-800">{r.title_ka}</p>
                  <p className="mt-0.5 text-[11px] leading-4 text-slate-500">{r.body_ka}</p>
                </Link>
              ))
            ) : (
              <EmptyState title="რეკომენდაცია ჯერ არ არის" />
            )}
          </div>
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="მალე ამოიწურება" subtitle="ისტორიიდან შეფასებული" right={<CalendarClock className="h-5 w-5 text-slate-400" />} />
          <ul className="divide-y divide-slate-100">
            {data.recurring_due.slice(0, 6).map((r) => (
              <li key={r.product_id} className="flex items-center justify-between px-5 py-2.5 text-sm">
                <div>
                  <p className="font-medium text-slate-800">{r.name_ka}</p>
                  <p className="text-[11px] text-slate-500">~{r.avg_interval_days} დღე · სიზუსტე {(r.confidence * 100).toFixed(0)}%</p>
                </div>
                <Badge tone={r.due_in_days !== null && r.due_in_days <= 2 ? "amber" : "slate"}>
                  {r.due_in_days === null ? "—" : r.due_in_days <= 0 ? "ვადა ახლა" : `${r.due_in_days} დღეში`}
                </Badge>
              </li>
            ))}
            {!data.recurring_due.length && <li className="px-5 py-6 text-xs text-slate-400">მონაცემი არ არის</li>}
          </ul>
        </Card>

        <Card>
          <CardHeader title="უსაფრთხოების სიგნალები" subtitle="ბოლო დაბლოკვები/მონიშვნები" right={<ShieldAlert className="h-5 w-5 text-slate-400" />} />
          <ul className="divide-y divide-slate-100">
            {data.security_alerts.slice(0, 6).map((a) => (
              <li key={a.id} className="px-5 py-2.5">
                <div className="flex items-center gap-2">
                  <StatusBadge status={a.result} />
                  <span className="text-[11px] font-medium text-slate-700">{a.rule}</span>
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] text-slate-500">{a.message_ka}</p>
              </li>
            ))}
            {!data.security_alerts.length && <li className="px-5 py-6 text-xs text-slate-400">სიგნალი არ არის</li>}
          </ul>
          <div className="border-t border-slate-100 px-5 py-2.5">
            <Link href="/security" className="text-xs font-medium text-brand-600 hover:underline">სრული ჟურნალი →</Link>
          </div>
        </Card>

        <Card>
          <CardHeader title="ბოლო აგენტის გაშვებები" subtitle="დეტერმინისტული ან LLM დაგეგმვა" right={<ArrowRight className="h-5 w-5 text-slate-400" />} />
          <ul className="divide-y divide-slate-100">
            {data.agent_runs.map((r) => (
              <li key={r.id} className="px-5 py-2.5">
                <div className="flex items-center gap-2">
                  <StatusBadge status={r.status} />
                  <Badge tone={r.planner === "llm" ? "violet" : "slate"}>{r.planner}</Badge>
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] text-slate-600">{r.request_text}</p>
                <p className="mt-0.5 text-[10px] text-slate-400">{dateKa(r.created_at)}</p>
              </li>
            ))}
            {!data.agent_runs.length && <li className="px-5 py-6 text-xs text-slate-400">გაშვება ჯერ არ არის</li>}
          </ul>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="პრობლემები და დაბრუნებები"
          subtitle="მიწოდების შემდგომი მონიტორინგი"
          right={<AlertTriangle className="h-5 w-5 text-slate-400" />}
        />
        {data.issues.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>შეკვეთა</th>
                  <th>ტიპი</th>
                  <th>სტატუსი</th>
                  <th>მტკიცებულება</th>
                  <th>აღმოჩენილია</th>
                </tr>
              </thead>
              <tbody>
                {data.issues.map((i) => (
                  <tr key={i.id}>
                    <td className="font-mono text-xs">{i.order_id}</td>
                    <td>{i.kind}</td>
                    <td><StatusBadge status={i.status} /></td>
                    <td><Badge tone={i.confidence === "verified" ? "green" : "amber"}>{i.confidence === "verified" ? "სისტემური" : "მომხმარებლის განაცხადი"}</Badge></td>
                    <td className="text-xs text-slate-500">{dateKa(i.detected_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-5">
            <EmptyState title="პრობლემა არ დაფიქსირებულა" hint="დასრულებული შეკვეთის შემდეგ ტრეკინგი ავტომატურად მოწმდება." />
          </div>
        )}
      </Card>

      <p className="text-[11px] leading-5 text-slate-400">
        {data.data_note_ka} · მიმდინარე მომხმარებელი: {bootstrap?.identity.name} ({bootstrap?.identity.role}). ყველა თანხა GEL-შია.
      </p>
    </div>
  );
}
