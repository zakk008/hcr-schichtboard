# Scripts — refaire les données au prochain plan HCR

Ces scripts lisent les **Diensterklärungen HCR en PDF texte** (exportées d'Excel, pas des scans) et remplacent le plan dans l'app :
`DB` (services), `JP_PLANS` (roulements), `FK`/`FK_PLANS` (Fahrerkarten, vidées) dans `index.html` et `zak2026-offline.html`.
`HCR_STOPS` et le reste du code ne sont pas touchés.

Ils ont servi pour le plan **ab 13.12.2026** (737 services normaux + 225 de fin d'année, 12 roulements).

| Script | Rôle |
|---|---|
| `parse_dienste.py` | PDF Diensterklärung → `services.json` (format `DB` : `tag, lg, ul, deb, fin, dur, bs, be, pr, nx, parts`) |
| `parse_plans.py` | pages « Dienstreihenfolge » du même PDF → `plans.json` (roulements) |
| `inject_plan.mjs` | JSON → remplace les blocs de données dans les fichiers HTML (rejouable) |
| `verify_browser.mjs` | contrôle dans un Chromium headless : services, tableau de bord, dates, erreurs |

Pré-requis : `pdftotext` (poppler-utils), Python 3 (bibliothèque standard seulement), Node 22.

## Procédure

```bash
P=~/HCR_Plan_<date>            # dossier des PDF du nouveau plan (garder les PDF HORS du dépôt)
T=$(mktemp -d)                 # sorties intermédiaires, hors du dépôt
cd /root/deploy-hcr-schichtboard

# 0. Archiver l'ancien plan
tar czf ~/archives/hcr_github_pages_plan_avant_<date>.tar.gz index.html zak2026-offline.html sw-3.js

# 1. Services (chaque PDF séparément ; les avertissements s'affichent sur stderr)
python3 -I scripts/parse_dienste.py $T/normal.json     $P/Diensterklaerungen_<date>.pdf
python3 -I scripts/parse_dienste.py $T/jahresende.json $P/Diensterklaerungen_Jahresende_<...>.pdf   # si fourni

# 2. Roulements : trouver les pages « Dienstreihenfolge » (en 2026 : pages 70 à 79)
pdftotext -layout $P/Diensterklaerungen_<date>.pdf - | grep -n "Dienstreihenfolge"
python3 -I scripts/parse_plans.py $P/Diensterklaerungen_<date>.pdf 70 79 $T/plans.json

# 3. Adapter le haut de inject_plan.mjs (voir plus bas), puis injecter
node scripts/inject_plan.mjs $T index.html zak2026-offline.html

# 4. Monter la version du cache : CACHE_NAME dans sw-3.js (hcr-fahrer-astra-vNN → vNN+1)

# 5. Vérifier (voir « Contrôles »), puis commit + push sur main (= GitHub Pages)
```

## À adapter dans `inject_plan.mjs` à chaque plan

- `PLAN_ORDER` : liste des roulements (le script prévient si `plans.json` en contient un nouveau).
- `ABRECHNUNG` : jours d'Abrechnung (page « Dienstlängen-Errechnung und Abrechnung » du PDF).
- `TYPE_DEFAUT` : type des plans dont le titre n'a pas de parenthèses (2A, 650, 675…).
- `START_DATE` : lundi de la semaine d'entrée en vigueur (= semaine 1 du roulement).
- `START_DATE_PERSO` : roulement calé sur un planning réel. Calcul : lundi de la semaine où l'on est
  en semaine *n* du roulement, moins *(n − 1)* semaines. Exemple 2026 : 3B, semaine 28 = 07.12.2026 → `2026-06-01`.
- `COMMENT` : libellé du plan.

## Contrôles

1. **Avertissements du parseur** (stderr de `parse_dienste.py`) :
   - `durée X ≠ début→fin` : en 2026, la Dienstdauer imprimée dans le PDF diffère parfois d'1 minute. On garde la valeur du PDF.
   - `doublon` / clés `CODE#Betriebstag` : un même code (K00x, VMA7, VMF1) existe pour plusieurs Betriebstage. Seule la première occurrence est gardée.
   - `pas d'en-tête` sur les pages de roulements : normal, ces pages sont lues par `parse_plans.py`.
   - Tout autre avertissement (`heure illisible`, `ligne orpheline`, `incomplet`) : regarder la page indiquée.
2. **Sortie de `inject_plan.mjs`** : « Codes des roulements sans Diensterklärung : aucun ».
3. **Comparer 3 services au hasard avec le PDF** : `pdftotext -layout fichier.pdf - | grep -A3 " A381 "`.
4. **Navigateur** (profil de test vierge, dans un dossier non caché : Chromium snap n'écrit pas dans `~/.cache`) :
   ```bash
   chromium --headless=new --no-sandbox --remote-debugging-port=9335 --user-data-dir=/root/test-profil about:blank &
   python3 -m http.server 8768 --bind 127.0.0.1 &          # depuis la racine du dépôt
   node scripts/verify_browser.mjs 9335 http://localhost:8768/ plan-13-12.html 13.12 16.12
   ```
   Arrêter ensuite Chromium et le serveur, et supprimer le profil de test.

## Règles de conversion (pour comprendre les données)

- `deb`/`fin`/`dur` = colonnes Dienstbeginn / Dienstende / Dienstdauer.
- `parts` : `dep` « Vorbereitung » si le service commence au Betriebshof ; `svc` par ligne de la Diensterklärung ;
  `pau` « Unbezahlte Pause » si le PDF l'indique, sinon `pau` « Pause » pour un trou ≥ 15 min ;
  `chg` « Standortwechsel » ; `dep` « Dienstende · Abrechnungszeit » à la fin.
- `pr` = premier « vorher. Dienst », `nx` = dernier « nächst. Dienst » (`—` si aucun).
- Fin d'année 2026/27 : préfixes H = 24.12., S = 31.12., W = 25.12.2026–01.01.2027, J571–574 / J554Ä = SF (NE).
- `---F---` devient `F` dans les roulements, `VFG` reste `VFG`.

## Limites connues

- Les **Fahrerkarten** (arrêts et horaires par Umlauf) ne sont pas dans les Diensterklärungen : `FK`/`FK_PLANS` sont vidés.
- Les **cases grises** des roulements (F-Frei si férié) ne sont pas lisibles dans le texte du PDF.
- Le parseur repère les colonnes par la position des en-têtes : si HCR change la mise en page du PDF, revérifier.
- Ne pas mettre les PDF HCR ni les JSON intermédiaires dans ce dépôt public.

## Publier sur le VPS

`bash scripts/deploy_vps.sh` copie l'app vers `/var/www/hcr-astra6`, servie sur
https://hcr.187-124-172-79.sslip.io/ (nginx `sites-available/hcr-astra6`, mot de passe : `/etc/nginx/hcr-astra6.htpasswd`).
Penser à monter `CACHE_NAME` dans `sw-3.js` avant de publier une nouvelle version.
