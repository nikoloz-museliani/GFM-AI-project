"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, BadgeCheck, Info, ShoppingBasket, Store, Truck } from "lucide-react";
import { api, dateKa, money } from "@/lib/api";
import type { Basket } from "@/lib/types";
import { useApp } from "@/components/AppProvider";
import { Badge, Card, CardHeader, EmptyState, Progress, Spinner } from "@/components/ui";

export default function BasketPage() {
  const { userId } = useApp();
  const [basket, setBasket] = useState<Basket | null>(null);
  const [orderId, setOrderId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api<{ basket: Basket | null; run: { order_id: string | null } | null }>("/baskets/latest")
      .then((data) => {
        if (!alive) return;
        setBasket(data.basket);
        setOrderId(data.run?.order_id || null);
      })
      .catch((e) => alive && setError(e instanceof Error ? e.message : "კალათა ვერ ჩაიტვირთა"))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [userId]);

  const bestTotal = useMemo(() => {
    if (!basket) return 0;
    return basket.items.reduce((sum, item) => {
      const verified = (item.alternatives || []).filter(
        (a) => a.merchant.verification_status === "verified" && a.merchant.available && a.stock > 0,
      );
      const cheapest = verified.length ? Math.min(...verified.map((a) => a.price)) : item.unit_price;
      return sum + cheapest * item.quantity;
    }, 0);
  }, [basket]);

  if (loading) return <Spinner label="კალათა იტვირთება…" />;
  if (error) return <EmptyState title="კალათა ვერ ჩაიტვირთა" hint={error} />;
  if (!basket) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">კალათა და ფასების შედარება</h1>
        <EmptyState title="ჯერ არ არის შექმნილი კალათა" hint="გაუშვით AI ასისტენტი ქართული მოთხოვნით — კალათა ავტომატურად აშენდება." />
        <Link href="/assistant" className="btn-primary"><ShoppingBasket className="h-4 w-4" /> ასისტენტში გადასვლა</Link>
      </div>
    );
  }

  const deliveries = basket.deliveries || [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">კალათა და ფასების შედარება</h1>
          <p className="mt-1 text-sm text-slate-500">
            {basket.id} · შექმნილია {dateKa(basket.created_at)} · {basket.items.length} პროდუქტი · რეჟიმი: {basket.mode}
          </p>
        </div>
        <div className="flex gap-2">
          <Link href="/assistant" className="btn-secondary"><ShoppingBasket className="h-4 w-4" /> ახალი კალათა</Link>
          {orderId ? <Link href={`/orders?order=${orderId}`} className="btn-primary">შეკვეთა <ArrowRight className="h-4 w-4" /></Link> : null}
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs text-slate-500">კალათის ჯამი</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{money(basket.total)}</p>
          <p className="mt-1 text-[11px] text-slate-500">პროდუქტები {money(basket.items_total)} + მიწოდება {money(basket.delivery_total)}</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs text-slate-500">დაზოგვა</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-emerald-600">{money(basket.savings)}</p>
          <p className="mt-1 text-[11px] text-slate-500">საბაზისო ვარიანტი {money(basket.baseline_total ?? 0)}</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs text-slate-500">მაღაზიები</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{basket.merchant_ids.length}</p>
          <p className="mt-1 text-[11px] text-slate-500">{basket.merchant_names?.join(", ") || basket.merchant_ids.join(", ")}</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-xs text-slate-500">ყველაზე იაფი ვერიფიცირებული</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{money(bestTotal)}</p>
          <p className="mt-1 text-[11px] text-slate-500">მხოლოდ პროდუქტები, მიწოდების გარეშე</p>
        </div>
      </div>

      <Card>
        <CardHeader
          title="კალათის შემადგენლობა"
          subtitle="ფასები ხელახლა გამოითვლება კატალოგიდან; აგენტის მიერ შემოთავაზებული ფასი არ გამოიყენება"
          right={<Badge tone="blue">{money(basket.total)}</Badge>}
        />
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>პროდუქტი</th>
                <th>მაღაზია</th>
                <th className="text-right">რაოდ.</th>
                <th className="text-right">ერთეული</th>
                <th className="text-right">ჯამი</th>
                <th>სხვა შეთავაზებები</th>
              </tr>
            </thead>
            <tbody>
              {basket.items.map((item) => {
                const verified = (item.alternatives || []).filter(
                  (a) => a.merchant.verification_status === "verified" && a.merchant.available && a.stock > 0,
                );
                const cheapest = verified.length ? Math.min(...verified.map((a) => a.price)) : null;
                const others = verified.filter((a) => a.merchant.id !== item.merchant_id).sort((a, z) => a.price - z.price);
                const unverified = (item.alternatives || []).filter((a) => a.merchant.verification_status !== "verified");
                return (
                  <tr key={`${item.product_id}-${item.merchant_id}`}>
                    <td>
                      <p className="font-medium text-slate-800">{item.name_ka}</p>
                      <p className="text-[11px] text-slate-400">{item.category} · {item.product_id}</p>
                    </td>
                    <td>
                      <p className="text-xs font-medium text-slate-700">{item.merchant_name || item.merchant_id}</p>
                      {item.is_essential ? <Badge tone="slate">აუცილებელი</Badge> : null}
                    </td>
                    <td className="text-right tabular-nums">{item.quantity}</td>
                    <td className="text-right tabular-nums">{money(item.unit_price)}</td>
                    <td className="text-right font-medium tabular-nums">{money(item.line_total)}</td>
                    <td>
                      <div className="flex flex-wrap gap-1">
                        {others.slice(0, 3).map((o) => (
                          <span
                            key={o.merchant.id}
                            className={`rounded-full px-2 py-0.5 text-[10px] ${cheapest !== null && o.price === cheapest ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}`}
                          >
                            {o.merchant.name}: {money(o.price)}
                          </span>
                        ))}
                        {!others.length ? <span className="text-[11px] text-slate-400">ერთადერთი ვერიფიცირებული შეთავაზება</span> : null}
                        {unverified.length ? <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] text-amber-700">+{unverified.length} არავერიფიცირებული (დაბლოკილი)</span> : null}
                      </div>
                      {item.reason_ka ? <p className="mt-1 text-[10px] text-slate-400">{item.reason_ka}</p> : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {deliveries.length ? (
          <div className="border-t border-slate-100 p-4">
            <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-600"><Truck className="h-3.5 w-3.5" /> მიწოდება</p>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {deliveries.map((d) => (
                <div key={d.merchant_id} className="rounded-xl bg-slate-50 p-3 text-xs">
                  <p className="font-medium text-slate-800">{d.merchant_name}</p>
                  <p className="text-slate-500">ქვეჯამი {money(d.subtotal)} · მიწოდება {money(d.delivery_fee)}</p>
                  <p className="text-[10px] text-slate-400">უფასო მიწოდება {money(d.free_threshold)}-დან · ETA {d.eta_minutes} წთ</p>
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="რატომ ეს კალათა" subtitle="ოპტიმიზატორის განმარტება" right={<Info className="h-4 w-4 text-slate-400" />} />
          <div className="space-y-3 p-4 text-sm leading-6 text-slate-600">
            <p>{basket.explanation_ka || basket.notes_ka || "განმარტება მიუწვდომელია."}</p>
            <div className="rounded-xl bg-slate-50 p-3 text-xs">
              <p className="font-medium text-slate-700">უსაფრთხოების შეზღუდვები</p>
              <ul className="mt-1 space-y-0.5 text-slate-500">
                <li>• მხოლოდ ვერიფიცირებული მაღაზიები; არავერიფიცირებული შეთავაზებები იბლოკება.</li>
                <li>• ალკოჰოლი და რეცეპტული მედიკამენტები დაბლოკილია პოლიტიკით.</li>
                <li>• ფასი გადამოწმდება გადახდის მომენტში — ცვლილება იწვევს აღდგენას.</li>
              </ul>
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader title="შედარების ვიზუალი" subtitle="ვერიფიცირებული უმცირესი ფასი vs კალათის ფასი" right={<BadgeCheck className="h-4 w-4 text-slate-400" />} />
          <div className="space-y-3 p-4">
            {basket.items.slice(0, 8).map((item) => {
              const verified = (item.alternatives || []).filter(
                (a) => a.merchant.verification_status === "verified" && a.merchant.available && a.stock > 0,
              );
              const cheapest = verified.length ? Math.min(...verified.map((a) => a.price)) : null;
              if (cheapest === null) return null;
              const diff = item.unit_price - cheapest;
              const max = Math.max(item.unit_price, cheapest) || 1;
              return (
                <div key={item.product_id} className="text-xs">
                  <div className="mb-1 flex justify-between">
                    <span className="font-medium text-slate-700">{item.name_ka}</span>
                    <span className={diff > 0.01 ? "text-amber-600" : "text-emerald-600"}>
                      {diff > 0.01 ? `+${money(diff)}` : "საუკეთესო"}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Progress value={(cheapest / max) * 100} tone="emerald" />
                    <span className="w-16 text-right tabular-nums text-slate-500">{money(cheapest)}</span>
                  </div>
                </div>
              );
            })}
            <p className="text-[10px] leading-4 text-slate-400">შედარება მხოლოდ პროდუქტის ფასს ითვლის; საბოლოო არჩევანი მიწოდების ღირებულებასაც ითვალისწინებს.</p>
            {basket.price_note_ka ? <p className="text-[10px] text-slate-400">{basket.price_note_ka}</p> : null}
          </div>
        </Card>
      </div>

      <div className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
        <Store className="h-4 w-4 shrink-0" />
        ყველა ფასი დემო კატალოგიდანაა (თარიღი 2026-12-05) და არ არის რეალური მაღაზიის ცოცხალი ფასი. რეალური ფასის ინტეგრაცია P2 გეგმაშია.
      </div>
    </div>
  );
}
