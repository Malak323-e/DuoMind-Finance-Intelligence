// Standalone production smoke test. Requires a local build and Edge. No DuoMind API.
import { spawn } from "node:child_process";
import { mkdir, mkdtemp, writeFile } from "node:fs/promises";
import { setTimeout as sleep } from "node:timers/promises";
import path from "node:path";
import assert from "node:assert/strict";
const base="http://127.0.0.1:3154", cdp="http://127.0.0.1:19554";
const dest=path.resolve("../.validation-temp/evaluation");
await mkdir(dest,{recursive:true});
await mkdir(".browser-tests",{recursive:true});
const profile=await mkdtemp(path.resolve(".browser-tests/lab-"));
const server=spawn(process.execPath,["node_modules/next/dist/bin/next","start","-H","127.0.0.1","-p","3154"],{windowsHide:true,stdio:"inherit",env:{...process.env,NEXT_TELEMETRY_DISABLED:"1"}});
const edge=spawn(process.env.DUOMIND_TEST_BROWSER??"C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
 ["--headless=new","--disable-gpu","--disable-background-networking","--disable-background-mode","--no-first-run","--remote-debugging-port=19554","--user-data-dir="+profile,"about:blank"],{windowsHide:true,stdio:"ignore"});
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
  await send("Page.navigate",{url:base+"/#evaluation-lab"});
  await wait('!!document.querySelector("[data-testid=evaluation-summary]")');
  await evaluate('window.scrollTo(0,0)');
  await snap("01-resultats");
  await named("Latences");
  await snap("02-latences","#evaluation-lab figure");
  await click('[data-testid="strategy-comparison"] summary');
  await snap("08-wells-fargo",'[data-testid="strategy-comparison"]');
  await click('#evaluation-lab article button:nth-child(3)');
  await wait('document.querySelectorAll("#evaluation-lab tbody tr").length===4');
  await click('#evaluation-lab tbody tr:nth-child(3) button');
  await wait('!!document.querySelector("dialog a[href*=\'sec.gov\']")');
  await snap("03-WFC");
  assert(await evaluate('document.querySelector("dialog").textContent.includes("S3-P1")'));
  await named("Fermer");
  await named("Résultats");
  await named("corrections réussies");
  await click("#evaluation-lab tbody button");
  await wait('document.querySelector("dialog")?.textContent.includes("Reflection")');
  await named("Fermer");
  await named("Réévaluation");
  await click("#evaluation-lab tbody button");
  await wait('document.querySelector("dialog")?.textContent.includes("us-gaap:Assets")');
  await named("Fermer");
  await named("Résultats");
  await named("Consulter les cas inédits");
  await wait('document.querySelector("#evaluation-lab tbody")?.textContent.includes("N5")');
  await click("#evaluation-lab tbody tr:last-child button");
  await wait('document.querySelector("dialog")?.textContent.includes("Relecture v4")');
  await named("Fermer");
  await device(390,844);
  await named("Résultats");
  await snap("04-mobile","#evaluation-lab");
  await named("Explorer les résultats");
  await snap("05-executions-mobile","#evaluation-lab");
  await click("#evaluation-lab tbody button");
  await wait('document.querySelector("dialog")?.textContent.includes("us-gaap:Assets")');
  await snap("06-fiche-mobile");
  await named("Fermer");
  await named("Réinitialiser");
  await click('#evaluation-lab [aria-label="Page suivante"]');
  await wait('document.querySelector("#evaluation-lab tbody")?.innerText.includes("Q11")');
  await evaluate(`(() => {const field=document.querySelector('#evaluation-lab input[type="search"]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(field,"WFC");field.dispatchEvent(new Event("input",{bubbles:true}))})()`);
  await wait('document.querySelector("#evaluation-lab tbody")?.innerText.includes("Q26")');
  await evaluate(`(()=>{const s=document.querySelector('#evaluation-lab select');s.value='tools_once';s.dispatchEvent(new Event("change",{bubbles:true}))})()`);
  await wait('document.querySelectorAll("#evaluation-lab tbody tr").length===1');
  await named("Réinitialiser");
  for(const w of [320,768,1024]){
    await device(w,900);
    await sleep(200);
    assert(await evaluate("document.documentElement.scrollWidth <= innerWidth + 1"),"Horizontal overflow at "+w);
  }
  await device(390,844);
  await evaluate('localStorage.setItem("duomind-language","en");window.dispatchEvent(new Event("duomind-language"))');
  await named("Method");
  await snap("07-method-en","#evaluation-lab");
  await device(1280,900);
  await named("Results");
  await named("LLM-only answers");
  await click("#evaluation-lab tbody button");
  await wait('document.querySelector("dialog")?.innerText.includes("Free generation")');
  await named("Close");
  await named("Archives");
  await wait('!!document.querySelector("#evaluation-legacy tbody tr")');
  await named("Show Assistant regression tests");
  await named("Compare documentary quality");
  await wait('document.querySelectorAll("#evaluation-legacy section tbody tr").length>0');
  await wait('document.querySelector("#evaluation-legacy")?.innerText.includes("Paired scenarios only")');
  assert.deepEqual(unexpected,[]);
  assert.deepEqual(failures,[]);
  console.log("FR/EN · v1,v2,v3,v4 · earlier archive · 0 external or API requests · 0 uncaught exceptions");
}finally{
  if(send && ws?.readyState===1)await send("Browser.close").catch(()=>{});
  ws?.close();edge.kill();server.kill();
}
