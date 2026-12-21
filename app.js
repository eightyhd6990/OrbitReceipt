"use strict";
const byId = id => document.getElementById(id);
const form = byId("order");
let checked = "";
const data = () => JSON.stringify(Object.fromEntries(new FormData(form)));
function status(text, title, note, bad=false) {
  byId("label").textContent=text;
  byId("result").textContent=title;
  byId("note").textContent=note;
  byId("actual").replaceChildren();
  byId("record").hidden=true;
  byId("proof").hidden=true;
  byId("result").closest("section").classList.toggle("bad",bad);
  checked="";
}
function update(sample) {
  for(const [i,button] of [...byId("choices").children].entries()) {
    button.setAttribute("aria-pressed",String(i===sample));
  }
  status("READY TO CHECK","Review this claim","Check the receipt against the amount, destination and exact memo on the left.");
}
function freeze(flag) {
  document.querySelectorAll("button,input,textarea").forEach(e=>e.disabled=flag);
}
async function compare(record) {
  const payload=data();
  if(record && (!checked || checked!==payload)) return update(-1);
  freeze(true);
  status("STELLAR TESTNET","Reading the ledger…","Checking the transaction and payment operation.");
  try {
    const res=await fetch(record?"/record":"/check",{method:"POST",headers:{"Content-Type":"application/json","X-Orbit":"checkout"},body:payload});
    const out=await res.json();
    if(!res.ok) return status("NO DECISION","Check unavailable",out.error || "Unable to read this receipt.",true);
    status(out.ok?"MATCHED":"HOLD ORDER",out.recorded?"Recorded locally":out.ok?"Receipt matches":"Do not fulfill",
      out.recorded?"Replay protection is active for this receipt and order until the server restarts.":
      out.ok?"The payment matches. Mark it used to prevent a second claim during this session.":out.reasons.join(" "),!out.ok);
    for(const [name,v] of Object.entries({"Paid":out.actual.amount,"Asset":out.actual.asset,"Memo":out.actual.memo,
       "Destination":out.actual.destination,"Ledger":out.actual.ledger,"Time":out.actual.time})) {
      const dt=document.createElement("dt"),dd=document.createElement("dd");
      dt.textContent=name;dd.textContent=v??"—";byId("actual").append(dt,dd);
    }
    byId("proof").href="https://horizon-testnet.stellar.org/transactions/"+JSON.parse(payload).hash.toLowerCase();
    byId("proof").hidden=false;
    if(out.ok&&!out.recorded) {checked=payload;byId("record").hidden=false;}
  }catch {
    status("NO DECISION","Connection interrupted","Check the receipt again. A previous request may have been recorded.",true);
  }finally {freeze(false);}
}
form.addEventListener("input",()=>update(-1));
form.addEventListener("submit",e=>{e.preventDefault();compare(false);});
byId("record").onclick=()=>compare(true);
async function start() {
  const demo=await (await fetch("/demo.json")).json();
  const names=["1 · Exact payment","2 · Short by 0.05 XLM","3 · Different memo"];
  const select=i=>{
    byId("hash").value=demo.cases[i].hash;
    byId("destination").value=demo.destination;
    byId("amount").value="1.25"; byId("memo").value="ORDER-42"; update(i);
  };
  demo.cases.forEach((c,i)=>{
    const button=document.createElement("button");
    button.textContent=names[i]??"Sample "+(i+1);button.onclick=()=>select(i);
    byId("choices").append(button);
  });
  if(demo.cases.length)select(0);
}
start().catch(()=>status("MANUAL MODE","Sample data missing","Paste a public test payment and a trusted order.",true));

