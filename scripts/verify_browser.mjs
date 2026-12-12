#!/usr/bin/env node
/**
 * Vérifie l'app dans un Chromium headless déjà lancé (profil vierge) :
 *   chromium --headless=new --remote-debugging-port=9335 --user-data-dir=<dossier non caché> about:blank
 *   node scripts/verify_browser.mjs 9335 <url_app/> [page_planning.html] [jj.mm ...]
 * Affiche : nombre de services, tableau de bord du jour, codes aux dates demandées, erreurs console/réseau.
 * N'écrit rien dans le dépôt. Utiliser un profil de test, jamais celui d'un vrai téléphone.
 */
const [port, base, setupPage, ...dates] = process.argv.slice(2)
if (!port || !base) { console.error('Usage : node scripts/verify_browser.mjs <port> <url/> [page_planning.html] [jj.mm ...]'); process.exit(1) }
const sleep = ms => new Promise(r => setTimeout(r, ms))
let tabs; for (let i = 0; i < 40; i++) { try { tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); break } catch { await sleep(500) } }
const ws = new WebSocket(tabs.find(x => x.type === 'page').webSocketDebuggerUrl); await new Promise(r => ws.onopen = r)
let id = 0; const pend = {}, logs = []
ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && pend[m.id]) { pend[m.id](m.result); delete pend[m.id] }
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') logs.push('console : ' + m.params.args.map(a => a.value ?? a.description).join(' '))
  if (m.method === 'Runtime.exceptionThrown') logs.push('EXCEPTION : ' + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text))
  if (m.method === 'Network.responseReceived' && m.params.response.status >= 400 && !/favicon/.test(m.params.response.url)) logs.push('HTTP ' + m.params.response.status + ' ' + m.params.response.url) }
const send = (method, params = {}) => new Promise(r => { const i = ++id; pend[i] = r; ws.send(JSON.stringify({ id: i, method, params })) })
const ev = async ex => { const r = await send('Runtime.evaluate', { expression: ex, awaitPromise: true, returnByValue: true }); return r.result?.value ?? r.exceptionDetails?.exception?.description }
await send('Runtime.enable'); await send('Network.enable'); await send('Page.enable')
if (setupPage) { await send('Page.navigate', { url: base + setupPage }); await sleep(1500); console.log('Page planning :', await ev(`(document.getElementById('msg')||document.body).textContent`)) }
await send('Page.navigate', { url: base }); await sleep(4000)
console.log('Services (DB) :', await ev('Object.keys(DB).length'), '| roulements :', await ev('Object.keys(JP_PLANS).join(" ")'), '| jp_group :', await ev(`localStorage.getItem('jp_group')`))
console.log('Tableau de bord :', await ev(`['astra-status','astra-code','astra-times','astra-next-code','astra-next-date'].map(i=>i.replace('astra-','')+'='+((document.getElementById(i)||{}).textContent||'').trim()).join(' | ')`))
for (const d of dates) console.log('  ' + d + ' →', await ev(`(function(e){return e?e.s+(e.h0?' '+e.h0+'-'+e.h1:''):'(rien)'})(getPlanAll().find(e=>e.d==='${d}'))`))
await send('Page.reload'); await sleep(3500)
console.log('Après rechargement, entrées du planning :', await ev('getPlanAll().length'))
console.log('Erreurs :', logs.length ? '\n' + logs.join('\n') : 'aucune')
ws.close(); process.exit(0)
