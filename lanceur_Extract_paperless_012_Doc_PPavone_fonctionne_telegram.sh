#!/bin/bash
#===============================================================================
# LANCEUR FINAL PAPERLESS-NGX - Production (CORRIGÉ 2026-01-20)
# Extract_pour_paperless_012_Doc_PPavone.py
# Compatible Synology DSM + Cron + Docker
# Telegram toujours envoyé
#===============================================================================

# ===================================================
# CONFIGURATION
# ===================================================
SCRIPT_DIR="/volume2/JLS46/025_Projet_Python/13_Paperless"
PYTHON_SCRIPT="Extract_pour_paperless_012_Doc_PPavone.py"
LOGFILE="$SCRIPT_DIR/synchro.log"

# Telegram
TELEGRAM_TOKEN="8494341342:AAFv-9-6WFWk3GInF5X_aMeflr6Y9Ge0kyE"
TELEGRAM_CHAT_ID="8137882123"

# ===================================================
# INITIALISATION
# ===================================================
cd "$SCRIPT_DIR" || { echo "❌ ERREUR: Dossier $SCRIPT_DIR introuvable" >&2; exit 1; }

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/syno/sbin:/usr/syno/bin"
mkdir -p "$(dirname "$LOGFILE")"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOGFILE"
}

# ===================================================
# VÉRIFICATIONS
# ===================================================
log "🚀 ===== DÉBUT EXTRACTION PAPERLESS 012_PPavone ====="

if [ ! -f "$PYTHON_SCRIPT" ]; then
    log "❌ ERREUR: $PYTHON_SCRIPT introuvable"
    EXIT_CODE=1
    DURATION=0
else
    log "✅ Python script trouvé: $PYTHON_SCRIPT"
    log "📂 Dossier: $(pwd)"
    log "🐍 Python: $(python3 --version 2>/dev/null || echo 'N/A')"

    # ===================================================
    # EXÉCUTION PRINCIPALE
    # ===================================================
    log "⚙️  Lancement extraction XML/PDF..."
    START_TIME=$(date +%s)
    python3 "$PYTHON_SCRIPT" 2>&1 | tee -a "$LOGFILE"
    EXIT_CODE=$?
    END_TIME=$(date +%s)
    DURATION=$((END_TIME - START_TIME))
fi

log "⏱️  Durée: ${DURATION}s | Code sortie: $EXIT_CODE"

# ===================================================
# EXTRACTION STATS (sans arithmétique)
# ===================================================
# on récupère juste la dernière ligne et on la laisse telle quelle
LINE_NEW=$(grep "Fichiers nouveaux copiés" "$LOGFILE" | tail -1)
LINE_MOD=$(grep "Fichiers modifiés copiés" "$LOGFILE" | tail -1)

# pour affichage simplifié dans le Telegram, on extrait le dernier champ si possible
FILES_NEW=$(echo "$LINE_NEW" | awk '{print $NF}')
FILES_MOD=$(echo "$LINE_MOD" | awk '{print $NF}')

# ===================================================
# ENVOI TELEGRAM (TOUJOURS)
# ===================================================
SUMMARY=$(tail -40 "$LOGFILE" | grep -E "(📊 RÉSUMÉ DÉTAILLÉ PAR EXTENSION|✅ NOUVEAUX fichiers copiés|🔄 MODIFIÉS fichiers copiés|📈 STATISTIQUES GÉNÉRALES|⏱️  Durée:|Code sortie:)")
SUMMARY_ESCAPED=$(printf '%s\n' "$SUMMARY" | sed 's/^/• /')

STATUS=$([ "$EXIT_CODE" -eq 0 ] && echo "✅ SUCCÈS" || echo "⚠️ ERREUR")

TEXT="🚀 Paperless 012_Doc_PPavone

Statut : $STATUS (code $EXIT_CODE)
Durée : ${DURATION}s

$LINE_NEW
$LINE_MOD

Résumé:
$SUMMARY_ESCAPED"

# limite de taille Telegram
if [ ${#TEXT} -gt 4000 ]; then
    TEXT="${TEXT:0:4000}... [tronqué]"
fi

log "📱 Envoi Telegram..."

HTTP_CODE=$(curl -s -w "%{http_code}" -o /tmp/tg_resp.json \
     -X POST "https://api.telegram.org/bot$TELEGRAM_TOKEN/sendMessage" \
     -d chat_id="$TELEGRAM_CHAT_ID" \
     --data-urlencode "text=$TEXT" \
     --data-urlencode "parse_mode=HTML" \
     -m 30 2>/tmp/tg_error.log)

if [ "$HTTP_CODE" = "200" ]; then
    log "✅ Telegram OK (HTTP $HTTP_CODE)"
else
    log "❌ Telegram ÉCHEC HTTP $HTTP_CODE"
    log "Réponse: $(cat /tmp/tg_resp.json 2>/dev/null)"
    log "Erreur curl: $(cat /tmp/tg_error.log 2>/dev/null)"
fi

# ===================================================
# FIN
# ===================================================
if [ "$EXIT_CODE" -eq 0 ]; then
    log "🎉 ===== EXTRACTION TERMINÉE SANS ERREUR ====="
else
    log "⚠️  ===== ERREUR détectée (code $EXIT_CODE) ====="
    exit "$EXIT_CODE"
fi

log "=============================================="
log ""
