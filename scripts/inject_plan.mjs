#!/usr/bin/env node
/**
 * Injecte un plan HCR (sorties de parse_dienste.py / parse_plans.py) dans l'app :
 * remplace les blocs `var DB`, `var FK`, `var FK_PLANS`, `var JP_PLANS` de chaque fichier HTML donné.
 * HCR_STOPS et tout le reste du fichier restent intacts.
 *
 * Usage : node scripts/inject_plan.mjs <dossier_json> index.html zak2026-offline.html
 *   <dossier_json> contient normal.json, jahresende.json (optionnel) et plans.json
 *
 * À ADAPTER à chaque nouveau plan : PLAN_ORDER, ABRECHNUNG, TYPE_DEFAUT, START_DATE, START_DATE_PERSO.
 */
import fs from 'fs'
import path from 'path'

// --- Paramètres du plan ab 13.12.2026 -------------------------------------
const PLAN_ORDER = ['650', '675', '1B', '1C', '2A', '3B', '3C', '4B', '4C', '5B', '5C', '7B']
// Abrechnungstage : page « Dienstlängen-Errechnung und Abrechnung » de la Diensterklärung
const ABRECHNUNG = { '1B': 'Mi oder Do', '1C': 'Mi oder Do', '2A': 'Do oder Fr', '3B': 'Mo oder Di', '3C': 'Mo oder Di',
  '4B': 'Di oder Do', '4C': 'Di oder Do', '5B': 'Mi oder Do', '5C': 'Mi oder Do', '650': 'vor 1. freien Tag',
  '675': 'vor 1. freien Tag', '7B': 'voir plan' }
// Type quand le titre du plan n'en donne pas (ex. « Dienstplan 2 A » sans parenthèses)
const TYPE_DEFAUT = { '2A': 'Standard', '650': 'Geteilte Dienste', '675': 'Geteilte Dienste' }
// Lundi de la semaine où le plan entre en vigueur = semaine 1 du roulement
const START_DATE = '2026-12-07'
// Roulements calés sur un planning réel (semaine 1 décalée). 3B : So 13.12.2026 = semaine 28.
const START_DATE_PERSO = { '3B': '2026-06-01' }
const COMMENT = 'Plan HCR ab 13.12.2026'
// ---------------------------------------------------------------------------

const [dir, ...files] = process.argv.slice(2)
if (!dir || !files.length) { console.error('Usage : node scripts/inject_plan.mjs <dossier_json> fichier.html [...]'); process.exit(1) }
const read = (f, opt) => { const p = path.join(dir, f); if (!fs.existsSync(p)) { if (opt) return {}; throw new Error('manquant : ' + p) } return JSON.parse(fs.readFileSync(p, 'utf8')) }
const normal = read('normal.json'), jahresende = read('jahresende.json', true), plans = read('plans.json')
const clean = v => Object.fromEntries(Object.entries(v).filter(([k]) => !k.startsWith('_')))

// DB : services normaux (les doublons « CODE#Betriebstag » sont ignorés), puis fin d'année si le code n'existe pas déjà
const DB = {}, ignores = []
for (const [k, v] of Object.entries(normal)) { if (k.includes('#')) { ignores.push(k); continue } DB[k] = clean(v) }
let ajoutes = 0
for (const [k, v] of Object.entries(jahresende)) {
  if (DB[k]) { if (JSON.stringify(DB[k]) !== JSON.stringify(clean(v))) console.warn('⚠ ' + k + ' diffère entre plan normal et fin d\'année (normal gardé)'); continue }
  DB[k] = clean(v); ajoutes++
}
const JP = {}
for (const k of PLAN_ORDER) {
  if (!plans[k]) throw new Error('roulement absent de plans.json : ' + k)
  JP[k] = { name: 'Dienstplan ' + k.replace(/^(\d)([A-Z])$/, '$1 $2'), type: plans[k].type || TYPE_DEFAUT[k],
    startDate: START_DATE_PERSO[k] || START_DATE, abrechnung: ABRECHNUNG[k], weeks: plans[k].weeks }
}
const extra = Object.keys(plans).filter(k => !PLAN_ORDER.includes(k))
if (extra.length) console.warn('⚠ roulements non repris (ajouter à PLAN_ORDER) : ' + extra.join(' '))
// Codes des roulements sans Diensterklärung (le « + » des services 6xx est résolu par getSvc)
const manquants = new Set()
for (const k of PLAN_ORDER) for (const w of JP[k].weeks) for (const c of Object.values(w))
  if (!['F', 'VFG', ''].includes(c) && !DB[c] && !DB[c + '+']) manquants.add(k + ':' + c)

const NEW = {
  DB: 'var DB = ' + JSON.stringify(DB) + ';',
  FK: 'var FK={};',
  FK_PLANS: 'var FK_PLANS={"schule":{},"ferien":{},"samstag":{},"sonntag":{}};',
  JP_PLANS: '/* ' + COMMENT + ' — généré par scripts/inject_plan.mjs */\nvar JP_PLANS = ' + JSON.stringify(JP) + ';'
}
function finLitteral(s, i) { // i = position du { ou [ ; renvoie la position après la fermeture (et le ; éventuel)
  let prof = 0, q = null
  for (; i < s.length; i++) {
    const ch = s[i]
    if (q) { if (ch === '\\') { i++; continue } if (ch === q) q = null; continue }
    if (ch === '"' || ch === "'" || ch === '`') { q = ch; continue }
    if (ch === '{' || ch === '[') prof++
    else if (ch === '}' || ch === ']') { prof--; if (prof === 0) { i++; if (s[i] === ';') i++; return i } }
  }
  throw new Error('littéral non fermé')
}
// Le commentaire inséré avant JP_PLANS est retiré avant réinjection pour que le script soit rejouable
const ANCIEN_COMMENTAIRE = /\/\* Plan HCR ab [^*]*\*\/\n(?=var JP_PLANS)/g
for (const f of files) {
  let s = fs.readFileSync(f, 'utf8').replace(ANCIEN_COMMENTAIRE, ''), rapport = []
  for (const name of ['DB', 'FK', 'FK_PLANS', 'JP_PLANS']) {
    const hits = [...s.matchAll(new RegExp('(^|\\n)var ' + name + '\\s*=\\s*', 'g'))]
    if (hits.length !== 1) throw new Error(f + ' : var ' + name + ' trouvé ' + hits.length + ' fois')
    const debut = hits[0].index + hits[0][1].length, fin = finLitteral(s, hits[0].index + hits[0][0].length)
    rapport.push(name + ' ' + (fin - debut) + '→' + NEW[name].length + ' car.')
    s = s.slice(0, debut) + NEW[name] + s.slice(fin)
  }
  fs.writeFileSync(f, s)
  console.log(path.basename(f) + ' : ' + rapport.join(', '))
}
console.log(`DB ${Object.keys(DB).length} services (fin d'année ajoutés : ${ajoutes}, doublons ignorés : ${ignores.length}) · ${PLAN_ORDER.length} roulements`)
console.log('Codes des roulements sans Diensterklärung : ' + ([...manquants].join(' ') || 'aucun'))
