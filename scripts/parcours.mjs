// Standalone production smoke test. Requires a local build and Edge. No DuoMind API.
import { spawn } from "node:child_process";
import { mkdir, mkdtemp, writeFile } from "node:fs/promises";
import { setTimeout as sleep } from "node:timers/promises";
import path from "node:path";
import assert from "node:assert/strict";
const base="http://127.0.0.1:3000", cdp="http://127.0.0.1:19554";
const dest=path.resolve("../.validation-temp/captures");
await mkdir(dest,{recursive:true});
await mkdir(".browser-tests",{recursive:true});
const profile=await mkdtemp(path.resolve(".browser-tests/lab-"));
const edge=spawn(process.env.DUOMIND_TEST_BROWSER??"C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
 ["--headless=new","--window-size=1536,1120","--disable-background-networking","--disable-background-mode","--no-first-run","--remote-debugging-port=19554","--user-data-dir="+profile,"about:blank"],{windowsHide:true,stdio:"ignore"});
let ws,send;
try{
  let target;
  for(let i=0;i<80&&!target;i++){
    await sleep(250);
    try{
      if(!(await fetch(base)).ok)continue;
      target=await (await fetch(cdp+"/json/new?about:blank",{method:"PUT"})).json();
    }catch{}
  }
  assert(target);
  ws=new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((ok,no)=>{ws.onopen=ok;ws.onerror=no});
  let id=0;
  const pending=new Map(),unexpected=[],failures=[];
  ws.onmessage=({data})=>{
    const m=JSON.parse(data);
    if(m.method==="Network.requestWillBeSent"){
      const url=m.params.request.url;
      if(!url.startsWith(base+"/")&&!url.startsWith("data:")||url.startsWith(base+"/api/"))unexpected.push(url.split("?")[0]);
    }
    if(m.method==="Runtime.exceptionThrown")failures.push(m.params.exceptionDetails.text);
    if(pending.has(m.id)){pending.get(m.id)(m);pending.delete(m.id)}
  };
  send=(method,params={})=>new Promise((ok,no)=>{
    const i=++id, timer=setTimeout(()=>no(Error("Timed out "+method)),12000);
    pending.set(i,m=>{clearTimeout(timer);if(m.error)no(Error(m.error.message));else ok(m.result)});
    ws.send(JSON.stringify({id:i,method,params}));
  });
  const evaluate=async expression=>{
    const value=await send("Runtime.evaluate",{expression,returnByValue:true});
    if(value.exceptionDetails)throw Error(value.exceptionDetails.exception?.description??expression);
    return value.result.value;
  };
  const wait=async condition=>{
    for(let i=0;i<100;i++){if(await evaluate(condition))return;await sleep(100)}
    throw Error("Missing "+condition+" "+await evaluate("document.querySelector('#evaluation-lab')?.innerText.slice(0,330)"));
  };
  const click=async selector=>{await wait('!!document.querySelector('+JSON.stringify(selector)+')');await evaluate('document.querySelector('+JSON.stringify(selector)+').click()');await sleep(170)};
  const named=async label=>{
    const btn='[...document.querySelectorAll("#evaluation-lab button")].find(b=>b.innerText.includes('+JSON.stringify(label)+'))';
    await wait('!!'+btn);await evaluate(btn+'.click()');await sleep(170);
  };
  const device=(width,height)=>send("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile:width<600});
  const snap=async(name,selector)=>{
    if(selector)await evaluate('document.querySelector('+JSON.stringify(selector)+').scrollIntoView({block:"start"})');
    await sleep(350);
    const size=await evaluate("({width:innerWidth,scroll:document.documentElement.scrollWidth,dialog:document.querySelector('dialog')?.scrollWidth,visible:document.querySelector('dialog')?.clientWidth})");
    const shot=await send("Page.captureScreenshot",{format:"png"});
    await writeFile(path.join(dest,name+".png"),Buffer.from(shot.data,"base64"));
    console.log(name,size);
    assert(size.scroll<=size.width+1 && (!size.dialog||size.dialog<=size.visible+1));
  };
  for(const part of ["Page","Network","Runtime"])await send(part+".enable");
  await device(1440,1000);
  await send("Page.navigate",{url:base+"/#overview"});
  await wait("!!document.querySelector('#data-integrity')");
  await sleep(1200);
  for(const lang of ['fr','en']){
    await evaluate("(()=>{const e=document.querySelector('main > label select');e.value='"+lang+"';e.dispatchEvent(new Event('change',{bubbles:true}))})()");
    await click('a[href="#settings"][aria-label]');
    const mode=lang==='fr'?'standard':'expert';
    await evaluate("(()=>{const e=document.querySelector('#settings select');e.value='"+mode+"';e.dispatchEvent(new Event('change',{bubbles:true}))})()");
    await wait("localStorage.getItem('duomind-mode')==='"+mode+"'");
    for(const page of ["overview","company-explorer","financial-comparison","duomind-assistant","risk-intelligence","ai-research","evaluation-lab","ai-agent-system","guide","glossary","settings"]){
      await click('a[href="#'+page+'"][aria-label]');
      await wait("document.querySelector('#"+page+"')?.getClientRects().length>0");
      if(page==='financial-comparison' && lang==='fr'){
        await click('[data-testid=apply-comparison]');
        await wait("!!document.querySelector('[data-testid=financial-kpis] [data-data-status]')");
        await sleep(1400);
        console.log(await evaluate("document.querySelector('[data-testid=financial-kpis]').innerText.slice(0,380)"));
        await snap("kpis","[data-testid=financial-kpis]");
      }
      if(page==='evaluation-lab')await wait('!!document.querySelector("[data-testid=evaluation-summary]")');
      await evaluate("window.scrollTo(0,0)");
      if (page==='overview') {
        await wait("document.querySelector('main').innerText.includes('2020–2025')");
        await evaluate("[...document.querySelectorAll('main details')].find(d=>d.textContent.includes('Company Facts')).open=true");
        await sleep(350);
        assert(await evaluate("document.querySelector('main').innerText.includes('2026-11-03')"));
      }
      await snap(lang+'-'+page);
      console.log(await evaluate("document.querySelector('#"+page+"').innerText.slice(0,48)"));
    }
  }
  console.log({failures,external:[...new Set(unexpected.filter(x=>/^https?:/.test(x)&&!x.startsWith('http://127.0.0.1:8000')&&!x.startsWith('http://localhost:8000')))]});
  assert.deepEqual(failures,[]);
}finally{if(send && ws?.readyState===1)await send("Browser.close").catch(()=>{});ws?.close();edge.kill()}

