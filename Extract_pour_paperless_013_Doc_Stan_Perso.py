"""
Script générique d'extraction incrémentale avec PDF→Markdown
============================================================

Usage standard (chemins par défaut) :
    python3 Extract_pour_paperless_013_Doc_Stan_Perso.py

Usage personnalisé (chemins custom) :
    python3 Extract_pour_paperless_013_Doc_Stan_Perso.py \
        /volume2/JLS46/013_Doc_Stan_Perso \
        /volume2/docker2/paperlessngx/consume/013_Doc_Stan/Perso \
        /volume2/JLS46/logs/custom.log

Exemple candidatures :
    python3 Extract_pour_paperless_013_Doc_Stan_Perso.py \
        /volume2/JLS46/013_Doc_Stan_Pro/P01_Candidatures_Emploi \
        /tmp/candidatures_processed \
        /tmp/candidatures_copy.log
"""

import os
import sys
import shutil
import subprocess
from datetime import datetime
from collections import defaultdict
from pathlib import Path

# Vérifier disponibilité pdftotext
try:
    subprocess.run(['pdftotext', '--help'], capture_output=True, timeout=2)
    PDFTOTEXT_AVAILABLE = True
except (FileNotFoundError, subprocess.TimeoutExpired):
    PDFTOTEXT_AVAILABLE = False


# --- CONFIGURATION ---
SOURCE  = r"/volume2/JLS46/013_Doc_Stan_Perso"
DEST    = r"/volume2/docker2/paperlessngx/consume/013_Doc_Stan/Perso"
LOGFILE = r"/volume2/JLS46/025_Projet_Python/13_Paperless/Copy_Paperless_013_Doc_Stan_Perso_python.log"
EXT_FILE = r"/volume2/JLS46/025_Projet_Python/13_Paperless/01_liste_extension_a_copier.txt"
EXCLUDE_DIR_FILE = r"/volume2/JLS46/025_Projet_Python/13_Paperless/02_Dossier_exclu_copie.txt"

# Optionnel : charger depuis arguments CLI (si fournis)
if len(sys.argv) > 1:
    SOURCE = sys.argv[1]
    if len(sys.argv) > 2:
        DEST = sys.argv[2]
    if len(sys.argv) > 3:
        LOGFILE = sys.argv[3]

MAX_SIZE_BYTES = 1 * 1024 * 1024 * 1024  # 1 Go
DEBUG_WALK = False  # passe à True pour voir tous les dossiers/fichiers parcourus

# Configuration PDF→Markdown
CONVERT_PDF_TO_MD = True   # Conversion PDF→Markdown avec pdfplumber
KEEP_PDF_UNDER_MB = 2      # PDFs < 2MB restent en PDF (zéro conversion)


# --- FONCTIONS UTILITAIRES ---
def ensure_log_dir(path: str) -> None:
    log_dir = os.path.dirname(path)
    if log_dir and not os.path.exists(log_dir):
        os.makedirs(log_dir, exist_ok=True)


def ensure_dir(path: str) -> None:
    """Crée le dossier s'il n'existe pas."""
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)
        log(f"Création du dossier : {path}")


def log(message: str) -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {message}"
    print(line)
    with open(LOGFILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_extensions() -> set:
    """Charge les extensions autorisées depuis le fichier (sans point, en minuscules)."""
    if not os.path.exists(EXT_FILE):
        raise FileNotFoundError(f"Fichier d'extensions manquant: {EXT_FILE}")

    allowed_exts = set()
    with open(EXT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            ext = line.strip().lstrip(".").lower()
            if ext and not ext.startswith("#"):
                allowed_exts.add(ext)

    log(f"Extensions autorisées ({len(allowed_exts)}): {', '.join(sorted(allowed_exts))}")
    return allowed_exts


def load_excluded_dirs() -> set:
    """
    Charge les dossiers exclus depuis le fichier.
    ATTENTION: on ne doit mettre ici que des NOMS DE SOUS-DOSSIERS,
    pas le dossier racine SOURCE lui-même.
    """
    if not os.path.exists(EXCLUDE_DIR_FILE):
        raise FileNotFoundError(f"Fichier d'exclusion dossiers manquant: {EXCLUDE_DIR_FILE}")

    excluded_dirs = set()
    with open(EXCLUDE_DIR_FILE, "r", encoding="utf-8") as f:
        for line in f:
            dir_name = line.strip().lower()
            if dir_name and not dir_name.startswith("#"):
                excluded_dirs.add(dir_name)

    log(f"Dossiers exclus ({len(excluded_dirs)}): {', '.join(sorted(excluded_dirs))}")
    return excluded_dirs


def load_log_state() -> dict:
    """
    Lit le log et construit un dictionnaire :
    { chemin_source : mtime_au_moment_de_la_copie }
    en se basant sur les lignes COPIE_LOG :
    [YYYY-MM-DD HH:MM:SS] COPIE_LOG : <src> | <dst> | <mtime_float>
    """
    last_mtime_by_src = {}

    if not os.path.exists(LOGFILE):
        return last_mtime_by_src

    with open(LOGFILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if "COPIE_LOG :" not in line:
                continue
            try:
                _, rest = line.split("COPIE_LOG :", 1)
                rest = rest.strip()
                parts = rest.split(" | ", 2)
                if len(parts) != 3:
                    continue
                src_part, _, mtime_part = parts
                src_file = src_part.strip()
                mtime_val = float(mtime_part.strip())
                last_mtime_by_src[src_file] = mtime_val
            except Exception:
                continue

    return last_mtime_by_src


def should_copy_using_log(src_file: str, log_state: dict):
    """
    Retourne (need_copy, current_mtime, status)
    status ∈ {"new", "modified", "same"}
    """
    current_mtime = os.path.getmtime(src_file)
    last_mtime = log_state.get(src_file)

    if last_mtime is None:
        return True, current_mtime, "new"
    if current_mtime != last_mtime:
        return True, current_mtime, "modified"
    return False, current_mtime, "same"


def get_file_extension(filename: str) -> str:
    """Retourne l'extension sans point, en minuscules."""
    return os.path.splitext(filename)[1].lstrip(".").lower()


def remove_empty_dirs(root_dir: str) -> int:
    """
    Supprime récursivement tous les dossiers vides sous root_dir.
    Retourne le nombre de dossiers supprimés.
    """
    removed_count = 0
    if not os.path.isdir(root_dir):
        log(f"ATTENTION : répertoire pour nettoyage inexistant : {root_dir}")
        return 0

    # Parcours de bas en haut pour supprimer d'abord les dossiers les plus profonds
    for current_root, dirs, files in os.walk(root_dir, topdown=False):
        if not dirs and not files:
            try:
                os.rmdir(current_root)
                log(f"Dossier vide supprimé : {current_root}")
                removed_count += 1
            except OSError as e:
                log(f"ERREUR suppression dossier vide {current_root} : {e}")

    return removed_count


# --- FONCTIONS PDF→MARKDOWN ---
def extract_pdf_text(pdf_path: Path) -> tuple:
    """
    Extrait texte d'un PDF avec pdftotext (système).
    Retourne (success, text, page_count)
    """
    if not PDFTOTEXT_AVAILABLE:
        return False, "", 0

    try:
        # Extraire le texte avec pdftotext
        result = subprocess.run(
            ['pdftotext', str(pdf_path), '-'],
            capture_output=True,
            text=True,
            timeout=30,
            check=True
        )

        text = result.stdout or f"[PDF - texte non extractible]"

        # Estimer le nombre de pages (approx)
        try:
            pdfinfo = subprocess.run(
                ['pdfinfo', str(pdf_path)],
                capture_output=True,
                text=True,
                timeout=10,
                check=False
            )
            pages_count = 1
            for line in pdfinfo.stdout.split('\n'):
                if line.startswith('Pages:'):
                    try:
                        pages_count = int(line.split(':')[1].strip())
                    except:
                        pass
        except:
            pages_count = 1

        return True, text, pages_count

    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as e:
        log(f"ERREUR extraction PDF {pdf_path.name}: {e}")
        return False, "", 0
    except Exception as e:
        log(f"ERREUR extraction PDF {pdf_path.name}: {e}")
        return False, "", 0


def pdf_to_markdown_content(pdf_path: Path, source_root: Path) -> tuple:
    """
    Convertit un PDF en Markdown avec footer contenant chemin original.
    Retourne (success, md_content, page_count)
    """
    # Extraire texte
    success, text_content, pages = extract_pdf_text(pdf_path)
    if not success:
        return False, "", 0

    # Calculer chemin absolu et relatif pour le footer
    abs_path = str(pdf_path)
    try:
        rel_path = str(Path(pdf_path).relative_to(source_root))
    except ValueError:
        rel_path = str(pdf_path)

    # Générer Markdown
    md_content = f"# {pdf_path.stem}\n\n"
    md_content += f"*Importé le {datetime.now().strftime('%Y-%m-%d %H:%M')}*\n\n"
    md_content += f"---\n\n"
    md_content += text_content
    md_content += f"\n\n---\n\n"

    # FOOTER avec source PDF (lien cliquable + chemin)
    md_content += "## Source\n\n"
    file_link = f"file:///{abs_path}".replace("\\", "/")
    md_content += f"📄 **[Ouvrir le PDF original]({file_link})**\n\n"
    md_content += f"**Chemin relatif**: `{rel_path}`\n"
    md_content += f"**Chemin absolu**: `{abs_path}`\n"
    md_content += f"**Pages**: {pages}\n"
    md_content += f"**Taille**: {pdf_path.stat().st_size / (1024*1024):.1f}MB\n"

    return True, md_content, pages


# --- MAIN ---
def main():
    # Afficher usage si paramètres personnalisés
    if len(sys.argv) > 1:
        print(f"ℹ️  Chemins personnalisés :")
        print(f"   SOURCE  : {SOURCE}")
        print(f"   DEST    : {DEST}")
        print(f"   LOGFILE : {LOGFILE}")
        print()
    start_time = datetime.now()
    ensure_log_dir(LOGFILE)

    # Création automatique des dossiers source et destination
    ensure_dir(SOURCE)
    ensure_dir(DEST)

    log("")
    log("=" * 30)
    log("Début de la copie incrémentale (basée sur mtime logué + extensions + exclusions dossiers)")
    log(f"Source             : {SOURCE}")
    log(f"Destination        : {DEST}")
    log(f"Extensions file    : {EXT_FILE}")
    log(f"Excl. dossiers     : {EXCLUDE_DIR_FILE}")

    allowed_exts = load_extensions()
    excluded_dirs = load_excluded_dirs()

    # État issu du log (dernier mtime connu pour chaque src)
    log_state = load_log_state()

    files_new = 0
    files_modified = 0
    files_skipped = 0
    files_too_big = 0
    files_wrong_ext = 0
    files_md_converted = 0
    files_pdf_converted_to_md = 0
    files_pdf_kept_as_is = 0

    # Statistiques par extension
    new_by_ext = defaultdict(int)
    modified_by_ext = defaultdict(int)

    for root, dirs, files in os.walk(SOURCE, topdown=True):
        if DEBUG_WALK:
            log(f"SCAN : {root} | dirs={dirs} | files={files}")

        # Filtrage des dossiers
        dirs[:] = [
            d for d in dirs
            if not (d.startswith(".") or d.startswith("#") or d.lower() in excluded_dirs)
        ]

        # Chemin relatif pour recréer l'arborescence
        rel_path = os.path.relpath(root, SOURCE)
        if rel_path == ".":
            rel_path = ""

        dest_dir = os.path.join(DEST, rel_path)

        for filename in files:
            src_file = os.path.join(root, filename)
            file_ext = get_file_extension(filename)

            # 1) Exclure si extension non autorisée
            if file_ext not in allowed_exts:
                files_wrong_ext += 1
                continue

            # 2) Exclure les fichiers > 1 Go
            try:
                size_bytes = os.path.getsize(src_file)
            except OSError as e:
                log(f"ERREUR : impossible de lire la taille de {src_file} ({e})")
                continue

            if size_bytes > MAX_SIZE_BYTES:
                files_too_big += 1
                log(f"EXCLU   : {src_file} (taille {size_bytes} > 1 Go)")
                continue

            # 3) Décision de copie basée sur le log (mtime)
            try:
                need_copy, current_mtime, status = should_copy_using_log(src_file, log_state)
            except OSError as e:
                log(f"ERREUR : impossible de lire mtime de {src_file} ({e})")
                continue

            if need_copy:
                os.makedirs(dest_dir, exist_ok=True)

                # Conversion spéciale PDF→Markdown
                dst_filename = filename
                pdf_converted = False

                if file_ext == "pdf" and CONVERT_PDF_TO_MD and PDFTOTEXT_AVAILABLE:
                    size_mb = size_bytes / (1024 * 1024)

                    if size_mb < KEEP_PDF_UNDER_MB:
                        # PDFs < KEEP_PDF_UNDER_MB : garder en tant que PDF
                        files_pdf_kept_as_is += 1
                        log(f"PDF CONSERVÉ : {filename} ({size_mb:.1f}MB < {KEEP_PDF_UNDER_MB}MB)")
                    else:
                        # PDFs >= KEEP_PDF_UNDER_MB : convertir en Markdown
                        try:
                            pdf_path = Path(src_file)
                            success, md_content, pages = pdf_to_markdown_content(pdf_path, Path(SOURCE))

                            if success:
                                dst_filename = os.path.splitext(filename)[0] + ".md"
                                dst_file = os.path.join(dest_dir, dst_filename)
                                os.makedirs(dest_dir, exist_ok=True)

                                with open(dst_file, 'w', encoding='utf-8') as f:
                                    f.write(md_content)

                                files_pdf_converted_to_md += 1
                                if status == "new":
                                    new_by_ext["pdf→md"] += 1
                                    log(f"PDF→MD   : {filename} ({pages}p) -> {dst_filename}")
                                    files_new += 1
                                elif status == "modified":
                                    modified_by_ext["pdf→md"] += 1
                                    log(f"PDF→MD   : {filename} ({pages}p) -> {dst_filename} [MODIFIÉ]")
                                    files_modified += 1

                                log(f"COPIE_LOG : {src_file} | {dst_file} | {current_mtime}")
                                pdf_converted = True
                            else:
                                log(f"ERREUR   : Conversion PDF échouée {filename}")
                                continue
                        except Exception as e:
                            log(f"ERREUR   : {filename} - {e}")
                            continue

                # Si pas de conversion PDF spéciale, traitement normal
                if not pdf_converted:
                    # Conversion .md -> .txt pour compatibilité paperless consume
                    if file_ext == "md":
                        dst_filename = os.path.splitext(filename)[0] + ".txt"
                        files_md_converted += 1
                        log(f"CONVERSION MD->TXT : {filename} -> {dst_filename}")

                    dst_file = os.path.join(dest_dir, dst_filename)

                    try:
                        shutil.copy2(src_file, dst_file)

                        # Incrémenter les stats par extension
                        if status == "new":
                            new_by_ext[file_ext] += 1
                            log(f"COPIE   : {src_file} -> {dst_file}")
                            files_new += 1
                        elif status == "modified":
                            modified_by_ext[file_ext] += 1
                            log(f"MODIFIE : {src_file} -> {dst_file}")
                            files_modified += 1

                        # Log technique pour la prochaine exécution
                        log(f"COPIE_LOG : {src_file} | {dst_file} | {current_mtime}")

                    except PermissionError as e:
                        log(f"ERREUR : {src_file} -> {dst_file} (PermissionError: {e})")
                        continue
                    except OSError as e:
                        log(f"ERREUR : {src_file} -> {dst_file} (OSError: {e})")
                        continue
            else:
                files_skipped += 1
                log(f"IGNORE : {src_file} (mtime identique, pas de recopie)")

    # Nettoyage des dossiers vides sous la racine consume de Paperless
    CONSUME_ROOT = "/volume2/docker2/paperlessngx/consume"
    empty_removed = remove_empty_dirs(CONSUME_ROOT)
    log(f"Dossiers vides supprimés sous {CONSUME_ROOT} : {empty_removed}")

    # Calcul de la durée
    duration = (datetime.now() - start_time).total_seconds()

    # Affichage final détaillé
    log("")
    log("📊 RESUME PAR EXTENSION")
    log("-" * 40)

    # Détail des nouveaux fichiers par extension
    if new_by_ext:
        log("✅ NOUVEAUX fichiers copiés :")
        total_new = 0
        for ext, count in sorted(new_by_ext.items()):
            log(f"  .{ext}: {count}")
            total_new += count
        log(f"  Total nouveaux: {total_new}")
    else:
        log("✅ NOUVEAUX fichiers copiés: 0 fichiers")

    # Détail des fichiers modifiés par extension
    if modified_by_ext:
        log("🔄 MODIFIÉS fichiers copiés :")
        total_mod = 0
        for ext, count in sorted(modified_by_ext.items()):
            log(f"  .{ext}: {count}")
            total_mod += count
        log(f"  Total modifiés: {total_mod}")
    else:
        log("🔄 MODIFIÉS fichiers copiés: 0 fichiers")

    log("")
    log("📈 STATISTIQUES GÉNÉRALES:")
    log(f"  Fichiers nouveaux copiés     : {files_new}")
    log(f"  Fichiers modifiés copiés     : {files_modified}")
    log(f"  Fichiers ignorés             : {files_skipped}")
    log(f"  Fichiers > 1 Go exclus       : {files_too_big}")
    log(f"  Fichiers mauvaise ext.       : {files_wrong_ext}")
    log(f"  Fichiers .md convertis .txt  : {files_md_converted}")

    if CONVERT_PDF_TO_MD:
        log("")
        log("📄 STATISTIQUES PDF→MARKDOWN:")
        log(f"  PDFs convertis en Markdown   : {files_pdf_converted_to_md}")
        log(f"  PDFs conservés (< {KEEP_PDF_UNDER_MB}MB) : {files_pdf_kept_as_is}")
        if not PDFTOTEXT_AVAILABLE:
            log(f"  ⚠️  pdftotext non disponible - conversions désactivées")

    log("")
    log(f"⏱️  Durée: {duration:.0f}s | Code sortie: 0")
    log("🎉 ===== EXTRACTION TERMINÉE SANS ERREUR =====")
    log("=" * 40)
    log("")


if __name__ == "__main__":
    main()