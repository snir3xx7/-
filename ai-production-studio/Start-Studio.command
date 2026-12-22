#!/bin/bash
# אולפן הפקה AI — הפעלה מקומית, ברקע.
# מה הסקריפט עושה: מוצא python3 קיים, יוצר סביבה מבודדת בתיקייה .venv שליד הקובץ (רק בפעם הראשונה,
# ורק אחרי אישורך), מפעיל את השרת ברקע על 127.0.0.1 בלבד, פותח את הדפדפן וסוגר את חלון ה־Terminal.
# בפעם הראשונה הוא גם יוצר ליד עצמו את האפליקציה "אולפן הפקה AI" — לחיצה עליה מפעילה את האולפן בלי שום חלון.
# לא נוגע בהגדרות מערכת ולא ב־sudo. לכיבוי: הכפתור "כבה הכול" בממשק (או Stop-Studio.command).
#   --app         הופעל מהאפליקציה: בלי Terminal, שאלות בחלונית של macOS
#   --foreground  להריץ את השרת בחלון הזה (לאבחון תקלות)
# the whole script is one block: bash reads all of it before running, so replacing this file mid-run is safe
{
cd "$(dirname "$0")" || exit 1
APP_DIR="$(pwd)"
PORT="${STUDIO_PORT:-8765}"
DATA="${STUDIO_DATA:-$APP_DIR/studio-data}"
VENV="$APP_DIR/.venv"
APP_NAME="אולפן הפקה AI"
MODE="terminal"
[ "$1" = "--app" ] && { MODE="app"; export STUDIO_GUI=1; }
[ "$1" = "--foreground" ] && MODE="foreground"
mkdir -p "$DATA/logs"
[ "$MODE" = "app" ] && exec >>"$DATA/logs/launcher.log" 2>&1 </dev/null

say() { printf '%s\n' "$*"; }
# a message box when there is no Terminal window
note() {
  if [ "$MODE" = "app" ]; then
    osascript - "$1" >/dev/null 2>&1 <<'AS'
on run argv
  display dialog (item 1 of argv) buttons {"אישור"} default button "אישור" with title "אולפן הפקה AI"
end run
AS
  else say "$1"; fi
}
pause() { [ "$MODE" = "app" ] || read -r -p "Enter לסגירה" _; }
fail() { note "$1"; pause; exit 1; }

# the app next to this file: a double-click starts the studio with no Terminal at all (made once, locally)
make_app() {
  local app="$APP_DIR/$APP_NAME.app"
  [ -d "$app" ] && return 0
  command -v osacompile >/dev/null 2>&1 || return 0
  osacompile -o "$app" \
    -e 'set d to do shell script "dirname " & quoted form of POSIX path of (path to me)' \
    -e 'do shell script "/bin/bash " & quoted form of (d & "/Start-Studio.command") & " --app >/dev/null 2>&1 &"' \
    >/dev/null 2>&1 || return 0
  touch "$app"
  NEW_APP=1
}

# close this Terminal window once the script has ended (only the window that ran this script)
close_window() {
  [ "$MODE" = "terminal" ] && [ -t 1 ] || return 0
  local t; t=$(tty)
  ( trap '' HUP; sleep 1
    osascript - "$t" >/dev/null 2>&1 <<'AS'
on run argv
  tell application "Terminal"
    repeat with w in windows
      repeat with tb in tabs of w
        if tty of tb is (item 1 of argv) then
          close w
          return
        end if
      end repeat
    end repeat
  end tell
end run
AS
  ) </dev/null >/dev/null 2>&1 &
  disown 2>/dev/null
}

open_browser() {
  [ -n "$STUDIO_NO_BROWSER" ] && return 0   # restarted by the in-app update: the open tab reloads by itself
  if [ -f "$DATA/.launch-url" ]; then open "$(cat "$DATA/.launch-url")"; else open "http://127.0.0.1:$PORT"; fi
}

make_app

# כבר רץ? פשוט לפתוח את הדפדפן.
code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/session" 2>/dev/null)
if [ "$code" = "401" ] || [ "$code" = "200" ]; then
  open_browser
  say "האולפן כבר פועל: http://127.0.0.1:$PORT"
  close_window; exit 0
fi

# בדיקת עדכונים — רק אם בחרת בזה (הקובץ .auto-update-check מכיל on). העדכון עצמו תמיד שואל קודם.
if [ -z "$STUDIO_SKIP_UPDATE" ] && [ -f "$APP_DIR/Update-Studio.command" ] && [ "$(cat "$APP_DIR/.auto-update-check" 2>/dev/null)" = "on" ]; then
  bash "$APP_DIR/Update-Studio.command" --check
  if [ $? -eq 10 ]; then STUDIO_SKIP_UPDATE=1 exec bash "$APP_DIR/Start-Studio.command" "$@"; fi
fi

# מציאת python3 (3.9 ומעלה) בלי להפעיל התקנה. /usr/bin/python3 נחשב רק אם כלי הפיתוח של Apple מותקנים.
PY=""
for c in /opt/homebrew/bin/python3 /usr/local/bin/python3 /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11; do
  if [ -x "$c" ]; then PY="$c"; break; fi
done
if [ -z "$PY" ] && xcode-select -p >/dev/null 2>&1 && [ -x /usr/bin/python3 ]; then PY=/usr/bin/python3; fi
if [ -z "$PY" ]; then
  fail "לא נמצא python3 במחשב.
אפשרות א: התקנת Homebrew (https://brew.sh) ואז:  brew install python
אפשרות ב: כלי הפיתוח של Apple:  xcode-select --install
הסקריפט לא מתקין דבר בעצמו."
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)'; then
  fail "נמצא $PY אבל הגרסה ישנה מ־3.9. התקן גרסה חדשה (brew install python)."
fi

if [ ! -x "$VENV/bin/python" ] || ! "$VENV/bin/python" -c 'import fastapi, uvicorn, multipart' 2>/dev/null; then
  if [ "$MODE" = "app" ]; then
    # the first install asks questions: do it once in a Terminal window
    open -a Terminal "$APP_DIR/Start-Studio.command"; exit 0
  fi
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
  fail "חסרה בניית הממשק (frontend/dist). הורד שוב את התיקייה המלאה."
fi

rm -f "$DATA/.launch-url"
if [ "$MODE" = "foreground" ]; then
  say "מפעיל את אולפן הפקה AI על http://127.0.0.1:$PORT  (לעצירה: Ctrl+C בחלון הזה)"
  ( for _ in $(seq 1 60); do
      if [ -f "$DATA/.launch-url" ] && curl -s -o /dev/null "http://127.0.0.1:$PORT/api/session"; then open_browser; exit 0; fi
      sleep 0.5
    done ) &
  STUDIO_PORT="$PORT" STUDIO_DATA="$DATA" exec "$VENV/bin/python" -m backend.app
fi

# ברקע: השרת ממשיך לרוץ גם אחרי שהחלון נסגר. ההודעות שלו נשמרות ב־studio-data/logs/server.log
say "מפעיל את האולפן ברקע…"
STUDIO_PORT="$PORT" STUDIO_DATA="$DATA" nohup "$VENV/bin/python" -m backend.app \
  >>"$DATA/logs/server.log" 2>&1 </dev/null &
disown 2>/dev/null
for _ in $(seq 1 60); do
  if [ -f "$DATA/.launch-url" ] && curl -s -o /dev/null "http://127.0.0.1:$PORT/api/session"; then
    open_browser
    say "✓ האולפן פועל ברקע: http://127.0.0.1:$PORT  (לכיבוי: \"כבה הכול\" בממשק)"
    if [ -n "$NEW_APP" ]; then
      say ""
      say "נוצרה האפליקציה \"$APP_NAME\" בתיקייה הזו. מעכשיו אפשר להפעיל דרכה — בלי חלון Terminal."
      say "טיפ: גרור אותה ל־Dock."
      open -R "$APP_DIR/$APP_NAME.app" 2>/dev/null
      sleep 4
    fi
    close_window; exit 0
  fi
  sleep 0.5
done
fail "השרת לא עלה תוך 30 שניות. פרטים בקובץ: $DATA/logs/server.log"
exit
}
