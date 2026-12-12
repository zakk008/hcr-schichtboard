#!/bin/bash
# Publie l'app sur le VPS (https://hcr.187-124-172-79.sslip.io/, protégée par mot de passe).
# Copie le dépôt vers /var/www/hcr-astra6 sans les fichiers de développement.
# Usage : bash scripts/deploy_vps.sh   (depuis n'importe où)
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
DST=/var/www/hcr-astra6
mkdir -p "$DST"
rsync -a --delete \
  --exclude '.git' --exclude '.gitignore' --exclude 'scripts/' --exclude 'tests/' \
  --exclude 'output/' --exclude 'docs/' --exclude '.playwright/' \
  --exclude 'CLAUDE.md' --exclude 'DESIGN.md' \
  "$SRC/" "$DST/"
chown -R root:www-data "$DST"; find "$DST" -type d -exec chmod 750 {} +; find "$DST" -type f -exec chmod 640 {} +
echo "Déployé : $(git -C "$SRC" log --oneline -1) → $DST ($(du -sh "$DST" | cut -f1))"
