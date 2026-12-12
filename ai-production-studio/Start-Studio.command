#!/bin/bash
# אולפן הפקה AI — הפעלה מקומית. לחיצה כפולה ב־Finder מריצה את הקובץ הזה ב־Terminal.
# מה הסקריפט עושה: מוצא python3 קיים, יוצר סביבה מבודדת בתיקייה .venv שליד הקובץ (רק בפעם הראשונה,
# ורק אחרי אישורך), מפעיל את השרת על 127.0.0.1 בלבד ופותח את הדפדפן. לא נוגע בהגדרות מערכת ולא ב־sudo.
cd "$(dirname "$0")" || exit 1
APP_DIR="$(pwd)"
PORT="${STUDIO_PORT:-8765}"
DATA="${STUDIO_DATA:-$APP_DIR/studio-data}"
VENV="$APP_DIR/.venv"

say() { printf '%s\n' "$*"; }

# כבר רץ? פשוט לפתוח את הדפדפן.
code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/session" 2>/dev/null)
if [ "$code" = "401" ] || [ "$code" = "200" ]; then
  if [ -f "$DATA/.launch-url" ]; then open "$(cat "$DATA/.launch-url")"; else open "http://127.0.0.1:$PORT"; fi
  say "האולפן כבר פועל: http://127.0.0.1:$PORT"
  exit 0
fi

# בדיקת עדכונים — רק אם בחרת בזה (הקובץ .auto-update-check מכיל on). העדכון עצמו תמיד שואל קודם.
if [ -z "$STUDIO_SKIP_UPDATE" ] && [ -f "$APP_DIR/Update-Studio.command" ] && [ "$(cat "$APP_DIR/.auto-update-check" 2>/dev/null)" = "on" ]; then
  bash "$APP_DIR/Update-Studio.command" --check
  if [ $? -eq 10 ]; then STUDIO_SKIP_UPDATE=1 exec bash "$APP_DIR/Start-Studio.command"; fi
fi

# מציאת python3 (3.9 ומעלה) בלי להפעיל התקנה. /usr/bin/python3 נחשב רק אם כלי הפיתוח של Apple מותקנים.
PY=""
for c in /opt/homebrew/bin/python3 /usr/local/bin/python3 /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11; do
  if [ -x "$c" ]; then PY="$c"; break; fi
done
if [ -z "$PY" ] && xcode-select -p >/dev/null 2>&1 && [ -x /usr/bin/python3 ]; then PY=/usr/bin/python3; fi
if [ -z "$PY" ]; then
  say "לא נמצא python3 במחשב."
  say "אפשרות א: התקנת Homebrew (https://brew.sh) ואז:  brew install python"
  say "אפשרות ב: כלי הפיתוח של Apple:  xcode-select --install"
  say "הסקריפט לא מתקין דבר בעצמו."
  read -r -p "Enter לסגירה" _; exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)'; then
  say "נמצא $PY אבל הגרסה ישנה מ־3.9. התקן גרסה חדשה (brew install python)."; read -r -p "Enter לסגירה" _; exit 1
fi

if [ ! -x "$VENV/bin/python" ] || ! "$VENV/bin/python" -c 'import fastapi, uvicorn, multipart' 2>/dev/null; then
  say "התקנה ראשונה של רכיבי השרת (פעם אחת בלבד):"
  say "  מקור:   PyPI (pypi.org) — הגרסאות הנעולות ב־requirements.txt"
  say "  חבילות: fastapi 0.115.6, uvicorn 0.32.1, pydantic 2.10.4, python-multipart 0.0.20 ותלויות"
  say "  גודל:   כ־10–15MB הורדה, כ־40MB בדיסק"
  say "  יעד:    $VENV  (מבודד; לא נוגע ב־Python של המערכת או בפרויקטים אחרים)"
  say "  פייתון: $PY ($("$PY" --version 2>&1))"
  read -r -p "להתקין? (y/n) " ans
  if [ "$ans" != "y" ] && [ "$ans" != "Y" ]; then say "בוטל. דבר לא הותקן."; exit 1; fi
  rm -rf "$VENV"
  "$PY" -m venv "$VENV" || { say "יצירת הסביבה נכשלה."; read -r -p "Enter" _; exit 1; }
    # only ready-made packages (wheels): never compile from source, never install Rust or compilers
  "$VENV/bin/python" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt || {
    rm -rf "$VENV"; say "ההתקנה נכשלה (בדוק חיבור לאינטרנט). לא הותקן דבר מחוץ לתיקייה."; read -r -p "Enter" _; exit 1; }
fi

if ! command -v ffmpeg >/dev/null 2>&1 && [ ! -x /opt/homebrew/bin/ffmpeg ] && [ ! -x /usr/local/bin/ffmpeg ]; then
  say "שים לב: FFmpeg לא נמצא. האולפן ייפתח, אבל רינדור, ניתוח וידאו וייצוא MP4 יהיו חסומים."
  say "         להתקנה (באישורך, לא אוטומטי):  brew install ffmpeg   — פרטים במסך 'חיבורים'."
fi

if [ ! -f "$APP_DIR/frontend/dist/index.html" ]; then
  say "חסרה בניית הממשק (frontend/dist). הורד שוב את התיקייה המלאה."; read -r -p "Enter" _; exit 1
fi

say ""
say "מפעיל את אולפן הפקה AI על http://127.0.0.1:$PORT  (לעצירה: Ctrl+C בחלון הזה, או 'כבה שרת' בממשק)"
say "הפרויקטים נשמרים ב: $DATA/projects"
rm -f "$DATA/.launch-url"
(
  for _ in $(seq 1 60); do
    if [ -f "$DATA/.launch-url" ] && curl -s -o /dev/null "http://127.0.0.1:$PORT/api/session"; then
      open "$(cat "$DATA/.launch-url")"; exit 0
    fi
    sleep 0.5
  done
  say "השרת לא עלה תוך 30 שניות — ראה הודעות למעלה."
) &
STUDIO_PORT="$PORT" STUDIO_DATA="$DATA" exec "$VENV/bin/python" -m backend.app
