#!/bin/bash
#===============================================================================
# LANCEUR FINAL PAPERLESS-NGX - DÉTAIL EXTENSIONS (2026-01-22) - TELEGRAM CONDITIONNEL
# Extract_pour_paperless_013_Doc_Stan_Pro.py
#===============================================================================

# ===================================================
# CONFIGURATION
# ===================================================
SCRIPT_DIR="/volume2/JLS46/025_Projet_Python/13_Paperless"
PYTHON_SCRIPT="Extract_pour_paperless_018_Activites_Loisirs.py"
LOGFILE="/volume2/JLS46/025_Projet_Python/13_Paperless/Copy_Paperless_018_Activites_Loisirs_python.log"

TELEGRAM_TOKEN="8494341342:AAFv-9-6WFWk3GInF5X_aMeflr6Y9Ge0kyE"
TELEGRAM_CHAT_ID="8137882123"
PROJECT_NAME="Paperless 018Activites_Loisirs"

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
# VÉRIFICATIONS / EXÉCUTION PYTHON
# ===================================================
log "🚀 ===== DÉBUT EXTRACTION $PROJECT_NAME ====="

if [ ! -f "$PYTHON_SCRIPT" ]; then
    log "❌ ERREUR: $PYTHON_SCRIPT introuvable"
    EXIT_CODE=1
    DURATION=0
else
    log "✅ Python script trouvé: $PYTHON_SCRIPT"
    log "📂 Dossier: $(pwd)"
    log "🐍 Python: $(python3 --version 2>/dev/null || echo 'N/A')"

    START_TIME=$(date +%s)
    python3 "$PYTHON_SCRIPT" 2>&1 | tee -a "$LOGFILE"
    EXIT_CODE=$?
    END_TIME=$(date +%s)
    DURATION=$((END_TIME - START_TIME))
fi

log "⏱️  Durée: ${DURATION}s | Code sortie: $EXIT_CODE"

# ===================================================
# EXTRACTION STATS GLOBALES
# ===================================================
LINE_NEW=$(grep "Fichiers nouveaux copiés" "$LOGFILE" | tail -1)
LINE_MOD=$(grep "Fichiers modifiés copiés" "$LOGFILE" | tail -1)

FILES_NEW=$(echo "$LINE_NEW" | awk '{print $NF}')
FILES_MOD=$(echo "$LINE_MOD" | awk '{print $NF}')
[ -z "$FILES_NEW" ] && FILES_NEW="0"
[ -z "$FILES_MOD" ] && FILES_MOD="0"

# ===================================================
# EXTRACTION BLOC RESUME (avec timestamps)
# ===================================================
BLOCK_EXT=$(tail -100 "$LOGFILE" | awk '
/RESUME PAR EXTENSION/ {in_block=1; next}
/STATISTIQUES GÉNÉRALES/ {in_block=0}
in_block {print}
')

# ===================================================
# DÉTAIL NOUVEAUX PAR EXTENSION
# ===================================================
NEW_EXTS=$(echo "$BLOCK_EXT" | awk '
/NOUVEAUX fichiers copiés/ {in_new=1; next}
/MODIFIÉS fichiers copiés/ {in_new=0}
in_new && $0 ~ /\.[^:]+:[ \t]*[0-9]+/ && $0 !~ /Total/ {
    # enlève le timestamp entre crochets
    sub(/^\[[^]]*\][ \t]*/, "", $0)
    gsub(/^[ \t]+|[ \t]+$/, "", $0)
    if (match($0, /^\.([^:]+):[ \t]*([0-9]+)$/, a)) {
        printf "  • .%s: `%s`\n", a[1], a[2]
    }
}
')

# ===================================================
# DÉTAIL MODIFIÉS PAR EXTENSION
# (pour l’instant ton log n’a pas les lignes .ext pour modifiés,
# mais la partie est prête si tu les ajoutes dans le Python)
# ===================================================
MOD_EXTS=$(echo "$BLOCK_EXT" | awk '
/MODIFIÉS fichiers copiés/ {in_mod=1; next}
/STATISTIQUES GÉNÉRALES/ {in_mod=0}
in_mod && $0 ~ /\.[^:]+:[ \t]*[0-9]+/ && $0 !~ /Total/ {
    sub(/^\[[^]]*\][ \t]*/, "", $0)
    gsub(/^[ \t]+|[ \t]+$/, "", $0)
    if (match($0, /^\.([^:]+):[ \t]*([0-9]+)$/, a)) {
        printf "  • .%s: `%s`\n", a[1], a[2]
    }
}
')

log "DEBUG NEW_EXTS (${#NEW_EXTS} chars)"
log "DEBUG MOD_EXTS (${#MOD_EXTS} chars)"

# ===================================================
# CONSTRUCTION MESSAGE TELEGRAM
# ===================================================
STATUS=$([ "$EXIT_CODE" -eq 0 ] && echo "✅ SUCCÈS" || echo "⚠️ ERREUR")

TEXT="🚀 $PROJECT_NAME

Statut : $STATUS
Durée : ${DURATION}s

✅ Fichiers nouveaux copiés     : $FILES_NEW
🔄 Fichiers modifiés copiés     : $FILES_MOD"

if [ -n "$NEW_EXTS" ]; then
    TEXT="$TEXT

📋 *Nouveaux par extension :*
$NEW_EXTS"
fi

if [ -n "$MOD_EXTS" ]; then
    TEXT="$TEXT

🔄 *Modifiés par extension :*
$MOD_EXTS"
fi

if [ "$EXIT_CODE" -ne 0 ]; then
    TEXT="$TEXT

⚠️ Code erreur : $EXIT_CODE"
fi

# ===================================================
# ENVOI TELEGRAM UNIQUEMENT SI ACTIVITÉ (>0 NOUVEAUX OU MODIFIÉS)
# ===================================================
if [ "$FILES_NEW" -gt 0 ] || [ "$FILES_MOD" -gt 0 ]; then
    log "📱 Envoi Telegram (${#TEXT} caractères)..."

    HTTP_CODE=$(curl -s -w "%{http_code}" -o /tmp/tg_resp.json \
         -X POST "https://api.telegram.org/bot$TELEGRAM_TOKEN/sendMessage" \
         -d chat_id="$TELEGRAM_CHAT_ID" \
         --data-urlencode "text=$TEXT" \
         --data-urlencode "parse_mode=Markdown" \
         -m 30 2>/tmp/tg_error.log)

    if [ "$HTTP_CODE" = "200" ]; then
        log "✅ Telegram OK (HTTP $HTTP_CODE)"
    else
        log "❌ Telegram ÉCHEC HTTP $HTTP_CODE"
        log "Réponse: $(cat /tmp/tg_resp.json 2>/dev/null)"
        log "Erreur: $(cat /tmp/tg_error.log 2>/dev/null)"
    fi
else
    log "⏭️  Aucun changement (nouveaux=$FILES_NEW, modifiés=$FILES_MOD) → Telegram ignoré"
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
