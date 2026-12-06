"use client";
import {useEffect,useState} from "react";
import {api,money,dateKa} from "@/lib/api";
import {Card,CardHeader} from "@/components/ui";
import {useApp} from "@/components/AppProvider";

type Rule = {id:string;product_id:string;name:string;quantity:number;interval_days:number;max_total:number;enabled:boolean;next_due:string};
type Data = {enabled:boolean;rules:Rule[];products:{id:string;name:string;size:string}[]};
export function AutoShopping({isOwner}:{isOwner:boolean}) {
 const {refresh}=useApp();
 const [data,setData]=useState<Data|null>(null),[product,setProduct]=useState(""),[quantity,setQuantity]=useState(1),[days,setDays]=useState(3),[cap,setCap]=useState(20),[error,setError]=useState(""),[busy,setBusy]=useState(false);
 async function load(){setData(await api<Data>("/family/auto-shopping"));}
 useEffect(()=>{load().catch(e=>setError(String(e)));},[isOwner]);
 async function act(path:string,method:string,body?:object){
   setBusy(true);setError("");
   try {await api(path,{method,...(body?{body:JSON.stringify(body)}:{})});await load();await refresh();}
   catch(e){setError(e instanceof Error?e.message:String(e));}
   finally{setBusy(false);}
 }
 return <Card>
 <CardHeader title="ავტომატური შესყიდვები" subtitle="აირჩიეთ პროდუქტები და მაქსიმალური თანხა. შემდეგი საჭიროება ისტორიიდან ფასდება."/>
 <div className="space-y-3 p-4">
 <p className="text-sm">{data?.enabled?"პერიოდული შემოწმება ჩართულია":"სერვისი გამორთულია — AUTO_SHOPPING_ENABLED"}</p>
 {isOwner&&data?<form className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5" onSubmit={e=>{e.preventDefault();void act("/family/auto-shopping","PUT",{product_id:product,quantity,interval_days:days,max_total:cap,enabled:true});}}>
 <label className="text-xs">პროდუქტი<select className="input" required value={product} onChange={e=>setProduct(e.target.value)}><option value="">აირჩიეთ</option>{data.products.map(p=><option key={p.id} value={p.id}>{p.name} · {p.size}</option>)}</select></label>
 <label className="text-xs">რაოდენობა<input className="input" type="number" min="1" max="10" required value={quantity} onChange={e=>setQuantity(Number(e.target.value))}/></label>
 <label className="text-xs">საწყისი ინტერვალი (დღე)<input className="input" type="number" min="1" max="120" required value={days} onChange={e=>setDays(Number(e.target.value))}/></label>
 <label className="text-xs">ლიმიტი (₾)<input className="input" type="number" min="0.01" step="0.01" required value={cap} onChange={e=>setCap(Number(e.target.value))}/></label>
 <button className="btn-primary self-end" disabled={busy||!product}>შენახვა / განახლება</button>
 </form>:null}
 {data?.rules.filter(r=>r.enabled).map(r=><div key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm"><div><strong>{r.name}</strong><p>{r.quantity} შეფუთვა · {money(r.max_total)} მაქს.</p><p className="text-xs text-slate-500">სავარაუდო საჭიროება: {dateKa(r.next_due)}</p></div>{isOwner?<button type="button" className="btn-secondary" disabled={busy} onClick={()=>act("/family/auto-shopping/"+r.id,"DELETE")}>გამორთვა</button>:null}</div>)}
 {isOwner?<button type="button" className="btn-secondary" disabled={busy||!data?.enabled} onClick={()=>act("/family/auto-shopping/check","POST")}>საჭიროებების შემოწმება ახლა</button>:null}
 {error?<p role="alert" className="text-sm text-red-700">{error}</p>:null}
 <p className="text-xs text-slate-500">შესყიდვები მხოლოდ დემოა. მედიკამენტები და Flitt გადახდები დასტურს საჭიროებს. რეალური მარაგი უცნობია.</p>
 </div></Card>;
}
