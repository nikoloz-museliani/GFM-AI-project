"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card, CardHeader } from "@/components/ui";

type State = { connected: boolean; pending: boolean; enabled: boolean };
export function FlittCard() {
  const [state, setState] = useState<State | null>(null);
  const [url, setUrl] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { api<State>("/family/flitt-card").then(setState).catch(e => setError(String(e))); }, []);
  async function act(kind: "connect" | "confirm" | "disconnect") {
    setBusy(true); setError("");
    try {
      if (kind === "connect") {
        const result = await api<{checkout_url:string}>("/family/flitt-card/connect", { method:"POST" });
        setUrl(result.checkout_url);
        setState(await api<State>("/family/flitt-card"));
      } else {
        const result = await api<State>(kind === "confirm" ? "/family/flitt-card/confirm" : "/family/flitt-card", { method:kind === "confirm" ? "POST" : "DELETE" });
        setState(result);
        if (result.connected || kind === "disconnect") setUrl("");
        if (kind === "confirm" && !result.connected) setError("ბარათი ჯერ არ დადასტურებულა.");
      }
    } catch(e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  if (state && !state.enabled) return null;
  return <Card>
    <CardHeader title="Flitt · ავტომატური გადახდები" subtitle="მხოლოდ სატესტო ბარათი — რეალური თანხა არ იხარჯება." />
    <div className="space-y-3 p-4 text-sm">
      {state?.connected ? <><p className="font-semibold text-basil">სატესტო ბარათი დაკავშირებულია</p><button className="btn-secondary" disabled={busy} onClick={()=>act("disconnect")}>ავტომატური გადახდის გაუქმება</button></> : <>
        <label className="flex items-start gap-2"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/> ვეთანხმები ოჯახის წესების ფარგლებში სატესტო ავტომატურ გადახდებს.</label>
        <button className="btn-primary" disabled={busy||!consent||!state} onClick={()=>act("connect")}>სატესტო ბარათის დაკავშირება</button>
        {url ? <a href={url} target="_blank" rel="noopener noreferrer" className="btn-secondary ml-2">Flitt ვერიფიკაციის გახსნა</a> : null}
        {state?.pending ? <button className="btn-secondary ml-2" disabled={busy} onClick={()=>act("confirm")}>ბარათის დადასტურება</button> : null}
      </>}
      {error ? <p role="alert" className="text-rose-700">{error}</p> : null}
      <p className="text-xs text-slate-500">ტოკენი ინახება მხოლოდ Backend-ის მეხსიერებაში. გადატვირთვის შემდეგ საჭიროა ხელახლა დაკავშირება.</p>
    </div>
  </Card>;
}
