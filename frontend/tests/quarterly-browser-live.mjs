// Optional local browser smoke check. Requires a running DuoMind backend/frontend and Microsoft Edge.
import { spawn } from "node:child_process";
import { mkdir, mkdtemp, readdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const browser = process.env.DUOMIND_TEST_BROWSER ?? "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const base = process.env.DUOMIND_TEST_FRONTEND ?? "http://localhost:3000";
const api = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const root = path.resolve(".browser-tests");
const shots = path.resolve(process.env.DUOMIND_TEST_SCREENSHOTS ?? "../docs/rapport/screenshots");
await mkdir(root, { recursive: true });
const profile = await mkdtemp(path.join(root, "profile-"));
const port = Number(process.env.DUOMIND_TEST_CDP_PORT ?? 19347);
const processHandle = spawn(browser, ["--headless=new", "--disable-gpu", "--no-first-run", "--disable-background-mode", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, "about:blank"], { windowsHide: true, stdio: "ignore" });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let ws;
try {
  let target;
  for (let attempt = 0; attempt < 80; attempt++) {
    try {
      const response = await fetch(`http://127.0.0.1:${port}/json/new?${encodeURIComponent(base + "/#financial-comparison")}`, { method: "PUT" });
      if (response.ok) { target = await response.json(); break; }
    } catch { /* Wait for Edge to start. */ }
    await sleep(250);
  }
  if (!target) throw new Error("Edge debugging endpoint unavailable");
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.addEventListener("open", resolve, { once: true }); ws.addEventListener("error", reject, { once: true }); });
  let id = 0;
  const pending = new Map();
  ws.addEventListener("message", event => { const message = JSON.parse(event.data); if (pending.has(message.id)) { const { resolve, reject } = pending.get(message.id); pending.delete(message.id); if (message.error) reject(new Error(message.error.message)); else resolve(message.result); } });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const current = ++id;
    const deadline = setTimeout(() => { pending.delete(current); reject(new Error(`Edge CDP timed out on ${method}`)); }, 15000);
    pending.set(current, { resolve: value => { clearTimeout(deadline); resolve(value); }, reject: error => { clearTimeout(deadline); reject(error); } });
    ws.send(JSON.stringify({ id: current, method, params }));
  });
  const evaluate = async expression => { const result = await send("Runtime.evaluate", { expression, returnByValue: true }); if (result.exceptionDetails) throw new Error(result.exceptionDetails.text); return result.result.value; };
  const waitFor = async (expression, timeout = 30_000) => {
    const deadline = Date.now() + timeout;
    while (Date.now() < deadline) {
      if (await evaluate(expression)) return;
      await sleep(250);
    }
    throw new Error(`Timed out waiting for ${expression}`);
  };
  const compareButton = "document.querySelector('[data-testid=apply-comparison]')";
  const compareBanks = async () => {
    await waitFor(`(${compareButton})?.disabled === false`, 70_000);
    await evaluate(`(${compareButton}).click()`);
  };
  const setLanguage = async language => {
    await evaluate(`(() => { const select = document.querySelector('main > label select'); select.value = '${language}'; select.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await waitFor(`localStorage.getItem('duomind-language') === '${language}'`);
  };
  const capture = async (folder, name) => {
    await sleep(200);
    const image = await send("Page.captureScreenshot", { format: "png" });
    await writeFile(path.join(folder, `${name}.png`), Buffer.from(image.data, "base64"));
  };
  await send("Page.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await waitFor(`document.querySelector('#financial-comparison') !== null`);
  await sleep(3000); // Wait for client hydration before interacting with server-rendered controls.
  if (process.argv.includes("--risk-briefing")) {
    await mkdir(shots, {recursive:true});
    const trends = "[...document.querySelectorAll('h3')].find(h=>h.textContent.trim()==='Tendances financières')?.closest('section')";
    await waitFor(`!!(${trends})`);
    await evaluate(`(${trends}).scrollIntoView({block:'start'})`);
    await waitFor(`!!(${trends})?.querySelector('canvas') && (${trends}).innerText.includes('Historique SEC chargé')`, 75000);
    await waitFor(`(${trends}).innerText.includes('Interprétation du graphique')`, 105000);
    await sleep(1000);
    await capture(shots,"historical-trends");
    await evaluate(`document.querySelector('a[href="#ai-research"][aria-label]').click()`);
    await waitFor(`document.querySelector('#ai-research').innerText.includes('Index prêt')`);
    await evaluate(`document.querySelector('#ai-research input[value=agentic]').click()`);
    await evaluate(`(() => { const q=document.querySelector('#ai-research textarea');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(q,'Que dit BAC sur le risque de marché en 2024 ?');q.dispatchEvent(new Event('input',{bubbles:true})); })()`);
    await evaluate(`document.querySelector('#ai-research form').requestSubmit()`);
    await waitFor(`document.querySelector('#ai-research').innerText.includes('Preuves SEC sélectionnées par Ollama')`,120000);
    await evaluate(`[...document.querySelectorAll('#ai-research h4')].find(h=>h.textContent.includes('Ollama')).scrollIntoView({block:'start'})`);
    await capture(shots,"recherche-agentique");
    await setLanguage("en");
    await waitFor(`document.querySelector('#ai-research').innerText.includes('Ollama-selected SEC evidence') && !!document.querySelector('#ai-research a[href*="sec.gov/Archives"]')`);
    console.log("Edge: annual history rendered, verified BAC documentary briefing in French and English with original SEC links.");
  } else if (process.argv.includes("--financial-exports")) {
    const downloads = await mkdtemp(path.join(root, "exports-"));
    await send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: downloads });
    const panel = `document.querySelector('#financial-comparison').parentElement.querySelector('[aria-label="AI Financial Insights"]')`;
    await waitFor(`!!(${panel})`, 60_000);
    await evaluate(`(${panel}).scrollIntoView({block:'center'})`);
    await waitFor(`(${panel})?.getAttribute('aria-busy') === 'false' && !!(${panel})?.querySelector('[role="status"] p')`, 80_000);
    const download = async (label, suffix) => {
      await evaluate(`[...(${panel}).querySelectorAll('details:not([open]) > summary')].find(e=>/ensemble des indicateurs|across indicators/.test(e.textContent))?.click()`);
      const existing = new Set(await readdir(downloads));
      await evaluate(`(${panel}).querySelector('[data-testid="financial-downloads"] summary').click()`);
      const button = `[...(${panel}).querySelectorAll('[data-testid="financial-downloads"] details button')].find(b => b.textContent.includes(${JSON.stringify(label)}))`;
      await waitFor(`(${button})?.disabled === false`);
      await evaluate(`(${button}).click()`);
      const deadline = Date.now() + 145000;
      while (Date.now() < deadline) {
        const file = (await readdir(downloads)).find(name => name.endsWith(suffix) && !existing.has(name));
        if (file) return { file, bytes: await readFile(path.join(downloads, file)) };
        const failure = await evaluate(`(${panel})?.querySelector('span[role="status"]:not(.sr-only)')?.textContent ?? ""`);
        if (failure) throw new Error(`The export failed for ${label}: ${failure}`);
        await sleep(200);
      }
      throw new Error(`The browser did not download ${label}`);
    };
    for (const [label, suffix, prefix] of [
      ["Rapport de la sélection active", ".pdf", "%PDF"], ["Rapport financier global", ".pdf", "%PDF"],
      ["Analyses IA", ".pdf", "%PDF"],
      ["(Excel)", ".xlsx", "PK"], ["(CSV)", ".csv", "\ufeff"],
    ]) {
      const { file, bytes } = await download(label, suffix);
      if (!file.includes("JPM-BAC-FY2025") || !bytes.toString("utf8").startsWith(prefix)) {
        throw new Error(`Unexpected file downloaded for ${label}: ${file}`);
      }
    }
    await evaluate(`document.querySelector('[data-period=quarterly]').click()`);
    await waitFor(`!!document.querySelector('#quarter')`);
    await evaluate(`(() => { const field = document.querySelector('#quarter'); field.value='2';
      field.dispatchEvent(new Event('change',{bubbles:true})); })()`);
    await compareBanks();
    await waitFor(`!!(${panel}) && [...document.querySelectorAll('button')].some(b => b.textContent.trim() === 'Interest and Dividend Income, Operating')`);
    await setLanguage("en");
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 1, mobile: false });
    await evaluate(`(${panel}).scrollIntoView({block:'center'})`);
    const quarter = await download("Export Financial Data (CSV)", ".csv");
    if (!quarter.file.includes("JPM-BAC-Q22025") || !quarter.bytes.toString("utf8").includes("Bank,Period,Metric key")) {
      throw new Error("Quarterly English export has the wrong scope or language");
    }
    await waitFor(`(${panel}).getBoundingClientRect().right <= innerWidth + 2`);
    console.log("Financial exports in Edge: active / global / AI PDFs, XLSX, CSV, quarter, language and mobile.");
  } else if (process.argv.includes("--financial-insights")) {
    const comparison = `document.querySelector('#financial-comparison').parentElement`;
    const panel = `(${comparison}).querySelector('[aria-label="AI Financial Insights"]')`;
    await evaluate(`(() => {
      const original = window.fetch;
      window.insightRequests = [];
      window.fetch = (resource, options) => {
        if (String(resource).endsWith('/api/insights/financial')) {
          window.insightRequests.push(JSON.parse(options.body));
        }
        return original(resource, options);
      };
    })()`);
    const show = async () => {
      await waitFor(`(() => {
        const found = ${panel};
        if (!found) return false;
        if (window.duoMindInsightPanel !== found) {
          window.duoMindInsightPanel = found;
          found.scrollIntoView({block:'center', behavior:'instant'});
        }
        return found.getAttribute('aria-busy') === 'false' && !!found.querySelector('[data-testid="financial-narrative"] p');
      })()`, 105_000);
    };
    const select = async (selector, value) => {
      await evaluate(`(() => { const field = document.querySelector(${JSON.stringify(selector)}); field.value = ${JSON.stringify(value)}; field.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    };
    await show();
    const initialRequests = await evaluate("window.insightRequests.length");
    await waitFor(`Array.from((${panel}).querySelectorAll('h4')).some(heading => heading.textContent === 'Interprétation du graphique')`);
    if (!await evaluate(`(${panel}).innerText.includes('2025') && !!(${panel}).querySelector('a[href*="sec.gov/Archives/"]')`)) {
      throw new Error("Initial insight is missing the selected period or SEC sources");
    }
    await evaluate(`(() => {
      const button = label => [...(${comparison}).querySelectorAll('button')].find(b => b.textContent.trim() === label);
      button('Résultat net').click();
    })()`);
    await waitFor(`(${panel}).querySelector('h4')?.parentElement.innerText.includes('résultat net')`);
    await evaluate(`[...(${comparison}).querySelectorAll('button')].find(b=>b.textContent.trim()==='Total des passifs').click()`);
    await waitFor(`(${panel}).querySelector('h4')?.parentElement.innerText.includes('passifs')`);
    await sleep(700);
    if (await evaluate("window.insightRequests.length") !== initialRequests) {
      throw new Error("A metric-only change submitted an unnecessary executive request");
    }
    await show();
    await evaluate(`[...(${panel}).querySelectorAll('summary')].find(e=>e.textContent.includes('ensemble des indicateurs')).click()`);
    await evaluate(`(${panel}).querySelector('button').click()`);
    await waitFor(`window.insightRequests.some(item => item.view === 'executive' && item.regenerate)`);
    await show();
    await select("#bank-a", "WFC");
    await select("#fiscal-year", "2024");
    await compareBanks();
    await waitFor(`window.insightRequests.some(item => item.view === 'executive' && item.banks[0] === 'WFC' && item.year === 2024)`);
    await show();
    if (!await evaluate(`[...(${panel}).querySelectorAll('[data-testid="financial-narrative"] p, details li')].some(item => item.textContent.includes('WFC') && item.textContent.includes('2024') && !item.textContent.includes('2025'))`)) {
      throw new Error("Stale insight survived the bank and period change");
    }
    await setLanguage("en");
    await show();
    await waitFor(`window.insightRequests.some(item => item.view === 'executive' && item.language === 'en' && item.banks[0] === 'WFC')`);
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 1, mobile: false });
    await waitFor(`(${panel}).getBoundingClientRect().right <= innerWidth + 2`);
    console.log("Financial insights in Edge: metric, bank, year, language, regeneration, SEC links and mobile.");
  } else if (process.argv.includes("--documentary-quality")) {
    const go = async id => {
      await evaluate(`document.querySelector('a[href="#${id}"][aria-label]').click()`);
      await waitFor(`!!document.querySelector('#${id}')?.getClientRects().length`);
    };
    await go("duomind-assistant");
    const question = "Analyse le résultat net de Wells Fargo en 2024 et explique les facteurs qui influencent sa performance financière selon son rapport annuel.";
    await evaluate(`(() => {
      const form = document.querySelector('#duomind-assistant form');
      const select = form.querySelector('select'); select.value='documentary'; select.dispatchEvent(new Event('change',{bubbles:true}));
      const field = form.querySelector('textarea'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(field, ${JSON.stringify(question)});
      field.dispatchEvent(new Event('input', {bubbles:true}));
    })()`);
    await evaluate(`document.querySelector('#duomind-assistant form').requestSubmit()`);
    await waitFor(`!!document.querySelector('#duomind-assistant [data-testid="analyst-narrative"] strong')`);
    await evaluate(`document.querySelector('#duomind-assistant [data-testid="analyst-narrative"]').closest('details').open = true`);
    await waitFor(`(() => { const n=document.querySelector('#duomind-assistant [data-testid="analyst-narrative"]'); return !!n.querySelector('li') && !n.innerText.includes('**') && n.innerText.split(String.fromCharCode(10)).every(line=>!line.startsWith('- ')); })()`);
    await waitFor(`document.querySelector('#duomind-assistant [aria-label="Synthèse fondée sur les preuves"]')?.innerText.includes('Facteurs cités dans le rapport')`);
    await go("evaluation-lab");
    await waitFor(`!!document.querySelector('[data-lab-page="3"]')`);
    await evaluate(`document.querySelector('[data-lab-page="3"]').click()`);
    const panel = '#evaluation-lab [aria-label="Qualité documentaire avant et après"]';
    await waitFor(`!!document.querySelector('${panel} button')`);
    await evaluate(`document.querySelector('${panel} button').click()`);
    await waitFor(`document.querySelectorAll('${panel} tbody tr').length === 8`);
    await evaluate(`document.querySelector('${panel} details > summary').click()`);
    await waitFor(`document.querySelector('${panel} tbody').innerText.includes('→')`);
    await evaluate(`document.querySelector('${panel} tbody summary').click()`);
    await waitFor(`document.querySelector('${panel} details[open]')?.innerText.includes('Avant') && document.querySelector('${panel} details[open]')?.innerText.includes('Après')`);
    await evaluate(`document.querySelector('${panel}').scrollIntoView({block:'start'})`);
    await capture(shots, "evaluation-documentaire");
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 1, mobile: false });
    await waitFor(`document.documentElement.scrollWidth <= innerWidth + 2`, 5000);
    console.log("Documentary quality comparison: eight cases, details, mobile layout and formatted Analyst narrative.");
  } else {
  if (process.argv.includes("--assistant-regressions")) {
    const dest = shots;
    const openPage = async id => {
      await evaluate(`document.querySelector('a[href="#${id}"][aria-label]').click()`);
      await waitFor(`!!document.querySelector('#${id}')?.getClientRects().length`);
    };
    const runs = await (await fetch(base + "/evaluation-assistant-regressions.json")).json();
    const questions = runs.filter(run => run.mode === "documentary").map(run => run.question);
    if (questions.length !== 8) throw new Error("Eight documentary scenarios are required");
    await openPage("duomind-assistant");
    const el = "#duomind-assistant";
    const summary = `${el} :is([aria-label="Synthèse fondée sur les preuves"], [aria-label="Evidence-based summary"])`;
    await evaluate(`(() => { const select = document.querySelector('${el} select'); select.value='documentary'; select.dispatchEvent(new Event('change',{bubbles:true})); })()`);
    const expected = [
      ["résultat net", "jpm", "2025"], ["résultat net", "jpm", "2024"], ["bac", "fy2024", "market risk"],
      ["comparaison des informations sec", "jpm", "bac", "fy2022"],
      ["résultat net", "comparaison des informations sec", "jpm", "bac", "2025"],
      ["wfc", "19,7 md$", "facteurs cités dans le rapport", "hausse des revenus hors intérêts"],
      ["comparaison des informations sec", "jpm", "bac", "fy2024"],
    ];
    for (const [i, question] of questions.entries()) {
      if (i === 7) await evaluate(`Array.from(document.querySelectorAll('${el} button')).find(b => b.textContent === 'Nouvelle conversation').click()`);
      await evaluate(`(() => { const field = document.querySelector('${el} textarea'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(field, ${JSON.stringify(question)}); field.dispatchEvent(new Event('input', {bubbles:true})); })()`);
      await evaluate(`document.querySelector('${el} form').requestSubmit()`);
      if (i === 7) {
        await waitFor(`document.querySelector('${el} [role=region]')?.innerText.includes('Précisez les deux banques')`);
        if (await evaluate(`!!document.querySelector('${summary}')`)) throw new Error("Unexpected synthesis without a resolved comparison");
      } else {
        await waitFor(`(() => {const t=document.querySelector('${summary}')?.innerText; return !!t && ${JSON.stringify(expected[i])}.every(word=>t.toLowerCase().includes(word));})()`);
        if (await evaluate(`!!document.querySelector('${el} [role=region] details[open]')`)) throw new Error("Technical details opened by default");
        if (i === 4) {
          const findings = `document.querySelector('${summary} > details')`;
          await evaluate(`(${findings}).querySelector('summary').click()`);
          await waitFor(`(${findings}).open && (${findings}).innerText.includes('Écart')`);
          await evaluate(`(${findings}).querySelector('summary').click()`);
        }
        if (i === 4 || i === 5) {
          await evaluate(`document.querySelector('${summary}').scrollIntoView({block:'start'})`);
          await capture(dest, i === 4 ? "assistant-regression-comparison" : "assistant-regression-wfc");
        }
        if (i === 6) {
          const refs = await evaluate(`Array.from(document.querySelectorAll('${summary} figure a')).map(a=>a.textContent.split(']')[0].slice(1))`);
          if (!refs.some(ref => ref?.includes("-JPM-")) || !refs.some(ref => ref?.includes("-BAC-"))) throw new Error("Both citation namespaces are required");
          await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 1, mobile: false });
          await waitFor(`document.documentElement.scrollWidth <= innerWidth + 2`, 5000);
          await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
        }
      }
      console.log("Assistant in Edge: scenario", i + 1);
    }
    await openPage("evaluation-lab");
    await waitFor(`!!document.querySelector('[data-lab-page="3"]')`);
    await evaluate(`document.querySelector('[data-lab-page="3"]').click()`);
    const section = '#evaluation-lab [aria-label="Régressions Assistant"]';
    await waitFor(`!!document.querySelector('${section} button')`);
    await evaluate(`document.querySelector('${section} button').click()`);
    await waitFor(`document.querySelectorAll('${section} tbody tr').length === 16`);
    await evaluate(`document.querySelector('${section} tbody tr:nth-child(11) summary').click()`);
    await waitFor(`document.querySelector('${section} details[open]')?.innerText.includes('Reflection')`);
    await evaluate(`document.querySelector('${section}').scrollIntoView({block:'start'})`);
    await capture(dest, "evaluation-assistant-regressions");
    await openPage("financial-comparison");
  }
  if (process.argv.includes("--delivery")) {
    const dest = shots;
    await mkdir(dest, {recursive:true});
    const go = async id => {
      await evaluate(`document.querySelector('a[href="#${id}"][aria-label]').click()`);
      await waitFor(`document.querySelector('a[href="#${id}"][aria-current="page"]') && document.querySelector('#${id}')?.getClientRects().length`);
    };
    const snap = async name => capture(dest, name);
    for (const width of [1440,390]) {
      await send("Emulation.setDeviceMetricsOverride",{width,height:900,deviceScaleFactor:1,mobile:false});
      for(const id of ["overview","company-explorer","financial-comparison","risk-intelligence","ai-research","duomind-assistant","evaluation-lab","ai-agent-system","guide","glossary","settings"]){
        await go(id);
        const size=await evaluate("({width:innerWidth, scroll:document.documentElement.scrollWidth})");
        if (size.scroll > size.width + 2) throw new Error(`Horizontal overflow in ${id} at ${width}px: ${size.scroll}px`);
        console.log("Navigation",width,id);
      }
    }
    await send("Emulation.setDeviceMetricsOverride",{width:1440,height:900,deviceScaleFactor:1,mobile:false});
    await evaluate(`(() => {const s=document.querySelector('#settings select');s.value='expert';s.dispatchEvent(new Event('change',{bubbles:true}))})()`);
    await waitFor(`localStorage.getItem('duomind-mode')==='expert'`);
    await go("overview");
    await waitFor(`document.querySelector('#data-integrity')?.getClientRects().length && document.querySelectorAll('#data-integrity li').length === 6`);
    await evaluate(`document.querySelector('#data-integrity').scrollIntoView({block:'start'})`);
    await snap("data-integrity");
    await go("company-explorer");
    await evaluate(`document.querySelector('#company-explorer form').requestSubmit()`);
    await waitFor(`!!document.querySelector('#company-explorer a[href*="sec.gov/Archives"]')`);
    await waitFor(`document.querySelector('#company-explorer [data-data-status="published"]')?.textContent.includes('Publié')`);
    await snap("bank-explorer");
    await setLanguage("en");
    await waitFor(`document.querySelector('#company-explorer form').innerText.includes('Key figures')`);
    await go("financial-comparison");
    const multi = `document.querySelector('#financial-comparison').parentElement.querySelector('details')`;
    await evaluate(`(${multi}).querySelector('summary').click()`);
    await waitFor(`(${multi}).querySelector('summary').innerText.includes('Compare two to six banks')`);
    await evaluate(`(${multi}).querySelectorAll('input[type="checkbox"]')[2].click()`);
    await evaluate(`(${multi}).querySelector('form').requestSubmit()`);
    await waitFor(`(${multi}).querySelectorAll('tbody tr').length === 3 && (${multi}).innerText.includes('WFC')`);
    await setLanguage("fr");
    await go("risk-intelligence");
    await evaluate(`document.querySelector('#risk-intelligence form').requestSubmit()`);
    await waitFor(`!!document.querySelector('#risk-intelligence a[href*="sec.gov/Archives"]')`,65000);
    await waitFor(`/Preuves sélectionnées par Ollama|Repli extractif/.test(document.querySelector('#risk-intelligence').innerText)`,65000);
    await evaluate(`document.querySelector('#risk-intelligence input[type=checkbox]').click();document.querySelector('#risk-intelligence form').requestSubmit()`);
    await waitFor(`document.querySelector('#risk-intelligence').innerText.includes('Synthèse extractive')`);
    await snap("risk-intelligence");

    await go("ai-agent-system");
    await waitFor(`(() => { const s=document.querySelector('#ai-agent-system'); return s.innerText.includes('DuoMind Analyst') && s.innerText.includes('Ollama') && !!s.querySelector('a[href="#duomind-assistant"]'); })()`);
    await evaluate(`document.querySelector('#ai-agent-system').scrollIntoView({block:'start'})`);
    await evaluate(`[...document.querySelectorAll('#ai-agent-system button')].find(b=>b.textContent==='Serveur MCP').click()`);
    await waitFor(`document.querySelector('#ai-agent-system article').innerText.includes('search_sec')`);
    await evaluate(`[...document.querySelectorAll('#ai-agent-system button')].find(b=>b.textContent.includes('révision enregistrée')).click()`);
    await waitFor(`document.querySelector('#ai-agent-system ol')?.innerText.includes('Reflection')`);
    await snap("architecture-systeme");
    await send("Emulation.setDeviceMetricsOverride",{width:390,height:900,deviceScaleFactor:1,mobile:false});
    await evaluate(`document.querySelector('#ai-agent-system h2').scrollIntoView({block:'start'})`);
    await snap("architecture-mobile");
    await send("Emulation.setDeviceMetricsOverride",{width:1440,height:900,deviceScaleFactor:1,mobile:false});

    await go("ai-research");
    await waitFor(`document.querySelector('#ai-research').innerText.includes('Index prêt') && document.querySelectorAll('#ai-research dd').length === 4`);
    await evaluate(`document.querySelector('#ai-research h2').scrollIntoView({block:'start'})`);
    await snap("sec-research-workspace");
    await evaluate(`Array.from(document.querySelectorAll('#ai-research button')).find(b => b.innerText.includes('Que dit BAC sur le risque de crédit')).click()`);
    await waitFor(`document.querySelector('#ai-research textarea').value.includes('BAC') && document.querySelector('#ai-research [name=bank]').value === 'BAC' && document.querySelector('#ai-research [name=year]').value === '2025' && document.querySelector('#ai-research [name=report]').value === '10-Q' && document.querySelector('#ai-research [name=quarter]').value === '2' && document.querySelector('#ai-research [value=agentic]').disabled`);
    if (await evaluate(`!!document.querySelector('#ai-research [aria-label="Résultats de recherche"]')`)) throw new Error("A suggested question must remain editable before a search is executed");
    const fillResearch = async value => evaluate(`(() => { const field = document.querySelector('#ai-research textarea'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(field, ${JSON.stringify(value)}); field.dispatchEvent(new Event('input', {bubbles:true})); })()`);
    const submitResearch = async () => evaluate(`document.querySelector('#ai-research form').requestSubmit()`);
    await fillResearch("Que dit BAC sur le risuqe de credti au T2 2025 ?");
    await submitResearch();
    await waitFor(`document.querySelectorAll('#ai-research article').length === 6 && !!document.querySelector('#ai-research article a[href*="sec.gov/Archives"]')`);
    await evaluate(`document.querySelector('#ai-research article').scrollIntoView({block:'start'})`);
    await snap("sec-research-sources");
    await evaluate(`(() => { const field = document.querySelector('#ai-research input[placeholder="Nom du fichier ou référence SEC"]'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(field, 'fichier-ne-correspondant-a-aucun-depot'); field.dispatchEvent(new Event('input', {bubbles:true})); })()`);
    await waitFor(`document.querySelector('#ai-research').innerText.includes('masquent tous les résultats récupérés') && !document.querySelector('#ai-research article')`);
    await evaluate(`Array.from(document.querySelectorAll('#ai-research button')).find(b => b.textContent.trim() === 'Effacer les filtres des passages').click()`);
    await waitFor(`document.querySelectorAll('#ai-research article').length === 6`);
    await evaluate(`(() => { const field = document.querySelector('#ai-research input[placeholder="Terme anglais, ex. credit risk"]'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(field, 'terme-absent-de-tous-les-extraits'); field.dispatchEvent(new Event('input', {bubbles:true})); })()`);
    await waitFor(`document.querySelector('#ai-research').innerText.includes('masquent tous les résultats récupérés') && !document.querySelector('#ai-research article')`);
    await evaluate(`Array.from(document.querySelectorAll('#ai-research button')).find(b => b.textContent.trim() === 'Effacer les filtres des passages').click()`);
    await waitFor(`document.querySelectorAll('#ai-research article').length === 6`);
    await setLanguage("en");
    await waitFor(`document.querySelector('#ai-research').innerText.includes('Open original SEC filing')`);
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 1, mobile: false });
    await waitFor(`document.documentElement.scrollWidth <= innerWidth + 2`, 4_000);
    await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
    await setLanguage("fr");
    await evaluate(`Array.from(document.querySelectorAll('#ai-research button')).find(b => b.textContent.trim() === 'Réinitialiser les filtres').click()`);
    await waitFor(`document.querySelector('#ai-research [name=bank]').value === '' && document.querySelector('#ai-research [name=report]').value === 'auto' && !document.querySelector('#ai-research [value=agentic]').disabled`);
    await fillResearch("Que dit le rapport ?");
    await submitResearch();
    await waitFor(`document.querySelector('#ai-research').innerText.includes('Précision nécessaire')`);
    await fillResearch("sinusoidequasar bancoplanete");
    await submitResearch();
    await waitFor(`document.querySelector('#ai-research').innerText.includes('Aucun passage pertinent') && document.querySelector('#ai-research').innerText.includes('Reformuler la question')`);
    await evaluate(`document.querySelector('#ai-research [aria-label="Résultats de recherche"]').scrollIntoView({block:'center'})`);
    await snap("sec-research-no-evidence");
    console.log("SEC Research: real index, synchronized question, typo, six scoped 10-Q passages, restrictive filter, reset, bilingual mobile results, clarification and zero evidence");

    await go("evaluation-lab");
    await waitFor(`!!document.querySelector('[data-lab-page="3"]')`);
    await evaluate(`document.querySelector('[data-lab-page="3"]').click()`);
    await waitFor(`document.querySelectorAll('#evaluation-lab figure [role="img"]').length===4 && document.querySelector('#evaluation-lab').innerText.includes('Exécutions non évaluées')`);
    await waitFor(`document.querySelectorAll('#evaluation-lab tbody tr').length===35`);
    for (const ext of ["json", "csv"]) {
      const exportUrl = `/evaluation-20.${ext}`;
      if (!await evaluate(`!!document.querySelector('#evaluation-lab a[download][href="${exportUrl}"]')`)) throw new Error(`Missing ${ext} export`);
      const exportResponse = await fetch(base + exportUrl);
      if (!exportResponse.ok || (await exportResponse.text()).length === 0) throw new Error(`Unavailable ${ext} export`);
    }
    await evaluate(`[...document.querySelectorAll('#evaluation-lab summary')].find(e=>e.textContent.includes('Exécutions et traces détaillées')).click()`);
    await evaluate(`Array.from(document.querySelectorAll('#evaluation-lab tbody tr')).find(r => r.innerText.includes('7. What does BAC') && r.innerText.includes('tools_reflection')).querySelector('summary').click()`);
    await waitFor(`document.querySelector('#evaluation-lab details[open]').innerText.includes('PERIOD_NOT_STATED_IN_CLAIM')`);
    await evaluate(`document.querySelector('#evaluation-lab').scrollIntoView({block:'start'})`);
    await snap("evaluation-20");
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 1, mobile: false });
    if (!await evaluate(`document.documentElement.scrollWidth <= innerWidth + 2`)) throw new Error("Loaded benchmark table overflows the page");
    await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
    await evaluate(`Array.from(document.querySelectorAll('#evaluation-lab button')).find(b => b.textContent.includes('contrôle JPM')).click()`);
    await waitFor(`!!document.querySelector('#evaluation-lab [aria-label="Preuves du contrôle"] a[href*="sec.gov/Archives"]')`);
    console.log("Evaluation Lab: 35 rows, four strategies, two exports, reflection trace and live SEC evidence");
    await go("financial-comparison");
    await compareBanks();
    await waitFor(`Array.from(document.querySelectorAll('h3')).some(e=>e.textContent.trim()==='Tendances financières')`, 70_000);
    await evaluate(`Array.from(document.querySelectorAll('h3')).find(e=>e.textContent.trim()==='Tendances financières').scrollIntoView()`);
    await sleep(750);
    await snap("historical-trends");
  }
  await evaluate(`document.querySelector('[data-period=quarterly]').click()`);
  await waitFor(`document.querySelector('#quarter') !== null`);
  await evaluate(`(() => { const el = document.querySelector('#quarter'); el.value = '2'; el.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  await compareBanks();
  await waitFor(`Array.from(document.querySelectorAll('button')).some(b => b.textContent.trim() === 'Interest and Dividend Income, Operating')`, 70_000);
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Interest and Dividend Income, Operating').click()`);
  const kpis = '[data-testid="financial-kpis"]';
  await waitFor(`!!document.querySelector('${kpis} [data-data-status="notComparable"]')`);
  const state = await evaluate(`(() => { const panel = document.querySelector('${kpis}'); panel.scrollIntoView({block:'start'}); return {reported: panel.querySelectorAll('[data-data-status="published"]').length, noDifference: !panel.querySelector('[data-testid="financial-difference"]'), incompatible: panel.innerText.includes('Non comparable')}; })()`);
  if (state.reported !== 2 || !state.noDifference || !state.incompatible) throw new Error(JSON.stringify(state));
  await capture(root, "partial-metric");
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Loans and Leases Receivable, Net').click()`);
  await waitFor(`document.querySelectorAll('${kpis} [data-data-status="unidentified"]').length === 2`);
  if (!await evaluate(`document.querySelectorAll('${kpis} p.tabular-nums').length === 0 && document.querySelector('${kpis}').innerText.includes('Données trimestrielles insuffisantes')`)) throw new Error("Missing quarterly values rendered with a number or without their context");
  if (process.argv.includes("--delivery")) {
    await evaluate(`document.querySelector('${kpis}').scrollIntoView({block:'start'})`);
    await capture(shots, "financial-missing");
    await setLanguage("en");
    await waitFor(`document.querySelector('${kpis}').innerText.includes('Not identified in the sources reviewed')`);
    await evaluate(`Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Show coverage · BAC 2025').click()`);
    await waitFor(`Array.from(document.querySelectorAll('table')).some(t => t.innerText.includes('Calculated — SEC source') && t.innerText.includes('Not identified in the sources reviewed'))`, 70_000);
    const coverage = `Array.from(document.querySelectorAll('table')).find(t => t.innerText.includes('Metric / configured concept') && t.innerText.includes('Calculated — SEC source'))`;
    await evaluate(`(() => { const s=(${coverage}).querySelector('[data-data-status="unidentified"]').parentElement.querySelector('summary'); s.focus(); s.click(); })()`);
    await waitFor(`(${coverage}).querySelector('details[open] p')?.textContent.includes('No usable fact for the configured concept')`);
    await evaluate(`(${coverage}).querySelector('[data-data-status="unidentified"]').closest('tr').scrollIntoView({block:'center', inline:'nearest'})`);
    await capture(shots, "integrity-coverage-en");
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 1, mobile: false });
    try {
      await waitFor(`document.documentElement.scrollWidth <= innerWidth + 2`, 4000);
    } catch {
      const dimensions = await evaluate(`(() => ({ viewport: innerWidth, page: document.documentElement.scrollWidth, overflow: [...document.querySelectorAll('main *')].filter(e => e.getBoundingClientRect().right > innerWidth + 4 && !e.closest('.overflow-x-auto')).slice(0, 10).map(e => [e.tagName, e.id, typeof e.className === 'string' ? e.className : '', Math.round(e.getBoundingClientRect().right)]) }))()`);
      throw new Error(`Loaded coverage overflows the page on mobile: ${JSON.stringify(dimensions)}`);
    }
    await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
    await setLanguage("fr");
  }
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Consulter les ratios publiés').click()`);
  await waitFor(`document.body.innerText.includes('Return on assets · 1.35 %')`);
  const ratio = await evaluate(`(() => { const heading = Array.from(document.querySelectorAll('h3')).find(h => h.textContent.includes('Ratios publiés documentés')); const section = heading.closest('section'); section.scrollIntoView({block:'start'}); return {published: !!section.querySelector('[data-data-status="published"]'), blocked: section.innerText.includes('Comparaison bloquée'), source: !!section.querySelector('a[href*="sec.gov/Archives/"]')}; })()`);
  if (!ratio.published || !ratio.blocked || !ratio.source) throw new Error(JSON.stringify(ratio));
  await sleep(500);
  const ratioScreenshot = await send("Page.captureScreenshot", { format: "png" });
  await writeFile(path.join(root, "quarterly-ratio.png"), Buffer.from(ratioScreenshot.data, "base64"));
  await evaluate(`location.hash = '#duomind-assistant'`);
  await waitFor(`document.querySelector('#duomind-assistant textarea') !== null`);
  await evaluate(`(() => { const field = document.querySelector('#duomind-assistant textarea'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(field, 'What does BAC report about credit risk in Q2 2025?'); field.dispatchEvent(new Event('input', {bubbles:true})); })()`);
  await sleep(300);
  const question = "What does BAC report about credit risk in Q2 2025?";
  const reply = await fetch(api + "/api/assistant/ask", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({question, research_mode:"documentary"})});
  const expected = (await reply.json()).results[0].data.answer;
  await evaluate(`(() => { const s=document.querySelector('#duomind-assistant select'); s.value='documentary'; s.dispatchEvent(new Event('change',{bubbles:true})); })()`);
  await evaluate(`document.querySelector('#duomind-assistant form').requestSubmit()`);
  await waitFor(`document.querySelector('#duomind-assistant [data-testid="backend-answer"]') !== null`);
  const actual = await evaluate(`document.querySelector('#duomind-assistant [data-testid="backend-answer"]').textContent`);
  if (!expected || actual !== expected) throw new Error("Rendered answer differs from backend");
  await evaluate(`document.querySelector('#duomind-assistant [data-testid="backend-answer"]').closest('details').open = true`);
  const assistant = await evaluate(`(() => { const element = document.querySelector('#duomind-assistant'); const text = element.innerText; element.scrollIntoView({block:'start'}); return {quarterly: text.includes('10-Q SEC research'), no_llm: text.includes('Documentary retrieval without an LLM'), citation: text.includes('[SEC:S1]')}; })()`);
  if (!assistant.quarterly || !assistant.no_llm || !assistant.citation) throw new Error(JSON.stringify(assistant));
  await sleep(500);
  const second = await send("Page.captureScreenshot", { format: "png" });
  await writeFile(path.join(root, "quarterly-assistant.png"), Buffer.from(second.data, "base64"));
  if (process.argv.includes("--delivery")) {
    await evaluate(`document.querySelector('a[href="#financial-comparison"][aria-label]').click()`);
    await waitFor(`document.querySelector('#financial-comparison')?.getClientRects().length`);
    await evaluate(`document.querySelector('[data-period=annual]').click()`);
    await evaluate(`(() => { const field=document.querySelector('#fiscal-year'); field.value='2024'; field.dispatchEvent(new Event('change',{bubbles:true})); })()`);
    await compareBanks();
    await waitFor(`document.body.innerText.includes('Contrôle de cohérence des résultats')`, 70_000);
    await evaluate(`Array.from(document.querySelectorAll('summary')).find(s => s.textContent.trim() === 'Voir les détails et sources SEC').click()`);
    await waitFor(`!!document.querySelector('details[open] a[href*="000007085825000139"]') && !!document.querySelector('details[open] a[href*="000007085826000157"]')`);
    const quality = await evaluate(`(() => { const section=Array.from(document.querySelectorAll('h3')).find(h => h.textContent.trim() === 'Contrôle de cohérence des résultats').closest('section'); section.scrollIntoView({block:'start'}); return section.innerText.includes('+159'); })()`);
    if (!quality) throw new Error("BAC FY2024 reconciliation is missing the observed gap");
    await sleep(500);
    const qualityShot = await send("Page.captureScreenshot", { format: "png" });
    await writeFile(path.join(shots, "bac-reconciliation.png"), Buffer.from(qualityShot.data, "base64"));
    console.log("BAC FY2024: reconciliation +159 M$ and both annual filing links");
  }
  console.log(JSON.stringify({ status: "passed", state, ratio, assistant, screenshots: ["partial-metric.png", "quarterly-ratio.png", "quarterly-assistant.png"] }));
  }
} finally {
  ws?.close();
  processHandle.kill();
}
