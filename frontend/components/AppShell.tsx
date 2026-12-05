"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Brain,
  LayoutDashboard,
  Loader2,
  Package,
  ShieldCheck,
  ShoppingBasket,
  Sparkles,
  WifiOff,
} from "lucide-react";
import clsx from "clsx";
import { DEMO_USERS, money } from "@/lib/api";
import { useApp } from "@/components/AppProvider";
import { ToastBanner } from "@/components/ui";

const NAV = [
  { href: "/", label: "დაფა", icon: LayoutDashboard },
  { href: "/assistant", label: "AI ასისტენტი", icon: Sparkles },
  { href: "/basket", label: "კალათა", icon: ShoppingBasket },
  { href: "/orders", label: "შეკვეთები", icon: Package },
  { href: "/security", label: "უსაფრთხოება", icon: ShieldCheck },
  { href: "/family", label: "ოჯახი", icon: Brain },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { bootstrap, loading, error, userId, switchUser, toast, clearToast } = useApp();

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-3 px-4 py-3 sm:px-6">
          <Link href="/" className="flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-600 text-white">
              <Sparkles className="h-5 w-5" />
            </span>
            <span>
              <span className="block text-sm font-bold tracking-tight text-slate-900">FAMILY AI</span>
              <span className="block text-[10px] text-slate-500">ოჯახის ავტონომიური შოპინგი · დემო</span>
            </span>
          </Link>

          <div className="ml-auto flex flex-wrap items-center gap-3">
            {bootstrap ? (
              <div className="hidden rounded-lg bg-slate-50 px-3 py-1.5 text-right sm:block">
                <p className="text-[10px] text-slate-500">{bootstrap.family.name}</p>
                <p className="text-xs font-semibold text-slate-800">
                  კვირა: {money(bootstrap.budget.week_remaining)} დარჩა
                </p>
              </div>
            ) : null}
            <label className="flex items-center gap-2 text-[11px] text-slate-500">
              <span className="hidden sm:inline">მომხმარებელი</span>
              <select
                value={userId}
                onChange={(e) => switchUser(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-medium text-slate-700 focus:outline-none focus:ring-2 focus:ring-brand-500"
              >
                {DEMO_USERS.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} · {u.role}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>

        <nav className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-3 pb-2 sm:px-6">
          {NAV.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={clsx(
                  "flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors",
                  active ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                )}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </Link>
            );
          })}
        </nav>
      </header>

      {error ? (
        <div className="mx-auto mt-4 max-w-7xl px-4 sm:px-6">
          <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            <WifiOff className="h-4 w-4" />
            <span>
              {error} — დარწმუნდით, რომ ბექენდი გაშვებულია <code className="rounded bg-white/60 px-1">127.0.0.1:8000</code>-ზე.
            </span>
          </div>
        </div>
      ) : null}

      <main className="mx-auto max-w-7xl px-4 py-5 sm:px-6">
        {loading && !bootstrap ? (
          <div className="flex items-center gap-2 py-20 text-sm text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin" /> მონაცემები იტვირთება…
          </div>
        ) : (
          children
        )}
      </main>

      <footer className="mx-auto max-w-7xl px-4 pb-6 pt-2 text-[11px] leading-5 text-slate-400 sm:px-6">
        FAMILY AI · ჰაკათონის MVP · ყველა ფასი და მაღაზიის მონაცემი დემოა, გადახდა სანდბოქსში ხდება. რეალური ბარათის მონაცემი არ გამოიყენება.
      </footer>

      {toast ? <ToastBanner kind={toast.kind} text={toast.text} onClose={clearToast} /> : null}
    </div>
  );
}
