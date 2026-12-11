#!/bin/bash
# אולפן הפקה AI — התקנת מנוע תמלול מקומי (רשות). לחיצה כפולה ב־Finder.
# מה הסקריפט עושה: מציג בדיוק מה יורד ולאן, ורק אחרי אישורך (y) יוצר סביבה מבודדת .venv-speech
# ליד הקובץ ומוריד מודל Whisper לתיקיית studio-data/models/whisper. בלי sudo, בלי שינוי הגדרות מערכת,
# בלי לגעת ב־Python של המערכת או בפרויקטים אחרים. מחיקה: למחוק את שתי התיקיות האלה.
cd "$(dirname "$0")" || exit 1
APP_DIR="$(pwd)"
DATA="${STUDIO_DATA:-$APP_DIR/studio-data}"
VENV="$APP_DIR/.venv-speech"
REPO="mobiuslabsgmbh/faster-whisper-large-v3-turbo"
REV="0c94664816ec82be77b20e824c8e8675995b0029"
DEST="$DATA/models/whisper/faster-whisper-large-v3-turbo"
say() { printf '%s\n' "$*"; }

UNO="$HOME/Library/Application Support/Ono/v2/venv/bin/python"
if [ -x "$UNO" ]; then
  say "נמצא מנוע תמלול של Uno במחשב: $UNO"
  say "האולפן יכול להשתמש בו כמו שהוא (מסך ״שורט מדבר״ ← מנוע תמלול ← בחר). אין צורך להתקין שוב."
  read -r -p "להתקין בכל זאת מנוע נפרד לאולפן? (y/n) " a
  if [ "$a" != "y" ] && [ "$a" != "Y" ]; then say "לא הותקן דבר."; exit 0; fi
fi

PY=""
for c in "$APP_DIR/.venv/bin/python" /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if [ -x "$c" ]; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then say "לא נמצא python3. הפעל קודם את Start-Studio.command."; read -r -p "Enter" _; exit 1; fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)'; then
  say "נדרש Python 3.9 ומעלה."; read -r -p "Enter" _; exit 1
fi
FREE_GB=$(df -g "$APP_DIR" | awk 'NR==2{print $4}')

say "התקנת מנוע תמלול מקומי (עברית ושפות נוספות):"
say ""
say "  1) חבילות Python"
say "     מקור:   PyPI (pypi.org), חבילות מוכנות בלבד (בלי הידור)"
say "     גרסה:   faster-whisper 1.1.1 + ctranslate2, onnxruntime, av, tokenizers, huggingface-hub"
say "     גודל:   כ־150–250MB הורדה"
say "     יעד:    $VENV"
say ""
say "  2) מודל"
say "     מקור:   Hugging Face — $REPO"
say "     גרסה:   revision $REV (נעולה)"
say "     גודל:   כ־1.6GB"
say "     יעד:    $DEST"
say ""
say "  שטח נדרש: כ־2.2GB. פנוי בדיסק עכשיו: ${FREE_GB}GB"
say "  פייתון:   $PY ($("$PY" --version 2>&1))"
say "  אחרי ההתקנה התמלול רץ מקומית בלבד, בלי אינטרנט."
read -r -p "להתקין? (y/n) " ans
if [ "$ans" != "y" ] && [ "$ans" != "Y" ]; then say "בוטל. דבר לא הותקן."; exit 1; fi

"$PY" -m venv "$VENV" || { say "יצירת הסביבה נכשלה."; read -r -p "Enter" _; exit 1; }
"$VENV/bin/python" -m pip install --disable-pip-version-check --only-binary=:all: "faster-whisper==1.1.1" || {
  rm -rf "$VENV"; say "התקנת החבילות נכשלה. לא נשאר דבר מחוץ לתיקייה."; read -r -p "Enter" _; exit 1; }
mkdir -p "$DEST"
"$VENV/bin/python" -I - "$REPO" "$REV" "$DEST" <<'PYEOF' || { say "הורדת המודל נכשלה. אפשר להריץ שוב (ממשיך מאיפה שעצר)."; read -r -p "Enter" _; exit 1; }
import sys
from huggingface_hub import snapshot_download
repo, rev, dest = sys.argv[1:4]
snapshot_download(repo_id=repo, revision=rev, local_dir=dest)
print("OK", dest)
PYEOF
if [ ! -f "$DEST/model.bin" ]; then say "המודל לא הושלם (חסר model.bin)."; read -r -p "Enter" _; exit 1; fi
say ""
say "הותקן. באולפן: פרויקט ← טאב ״שורט מדבר״ ← מנוע תמלול ← בחר."
read -r -p "Enter לסגירה" _
