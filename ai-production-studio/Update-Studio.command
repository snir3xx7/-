#!/bin/bash
# אולפן הפקה AI — עדכון לגרסה האחרונה, באותה תיקייה. לחיצה כפולה ב־Finder (או: bash Update-Studio.command).
# מה הסקריפט עושה:
#   1. בודק ב־GitHub (מאגר ציבורי, בלי התחברות) מה הגרסה האחרונה ומה חדש בה.
#   2. מציג מקור, גודל ומה יוחלף — ומעדכן רק אחרי אישורך (y).
#   3. שומר גיבוי של הקוד הנוכחי ב־.backups (3 האחרונים), ומחליף רק את קבצי הקוד.
#      לא נוגע ב: studio-data (הפרויקטים), CLAUDE.md, .claude, .venv, .venv-speech, frontend/node_modules.
#   4. אם רשימת החבילות השתנתה — שואל לפני התקנה. בלי sudo ובלי שינוי הגדרות מערכת.
# חזרה לגרסה הקודמת:  bash Update-Studio.command rollback
# the whole script is one block: bash reads all of it before running, so replacing this file mid-run is safe
{
cd "$(dirname "$0")" || exit 1
APP_DIR="$(pwd)"
REPO="snir3xx7/-"
BRANCH="claude/wonderful-franklin-gelian"
SUB="ai-production-studio"
DATA="${STUDIO_DATA:-$APP_DIR/studio-data}"
STATE="$APP_DIR/.update-state"
BK="$APP_DIR/.backups"
# what an update never touches (names inside the studio folder)
KEEP="studio-data|CLAUDE.md|.claude|.venv|.venv39|.venv-speech|frontend/node_modules|.backups|.update-state|.auto-update-check|אולפן הפקה AI.app"
# a data folder kept somewhere else inside the studio folder (STUDIO_DATA) is never replaced either
case "$DATA" in "$APP_DIR"/*) KEEP="$KEEP|${DATA#"$APP_DIR"/}" ;; esac
say() { printf '%s\n' "$*"; }
# sync SRC DST: make DST's code exactly SRC's, leaving the KEEP folders alone (no rsync: macOS versions differ)
sync() {
  "$PY" -I - "$1" "$2" "$KEEP" <<'PYEOF'
import os, shutil, sys
src, dst, keep = os.path.realpath(sys.argv[1]), os.path.realpath(sys.argv[2]), set(sys.argv[3].split("|"))
def kept(rel):
    return any(rel == k or rel.startswith(k + "/") for k in keep) or os.path.basename(rel) == ".DS_Store"
def rel_of(root, base):
    r = os.path.relpath(root, base)
    return "" if r == "." else r + "/"
os.makedirs(dst, exist_ok=True)
for root, dirs, files in os.walk(dst):          # 1. remove what the new version no longer has
    rr = rel_of(root, dst)
    for d in list(dirs):
        p, rel = os.path.join(root, d), rr + d
        if kept(rel):
            dirs.remove(d)
        elif os.path.islink(p) or not os.path.isdir(os.path.join(src, rel)):
            os.unlink(p) if os.path.islink(p) else shutil.rmtree(p)
            dirs.remove(d)
    for f in files:
        rel = rr + f
        if not kept(rel) and not os.path.isfile(os.path.join(src, rel)):
            os.unlink(os.path.join(root, f))
for root, dirs, files in os.walk(src):          # 2. copy the new version (links are skipped)
    rr = rel_of(root, src)
    dirs[:] = [d for d in dirs if not kept(rr + d) and not os.path.islink(os.path.join(root, d))]
    os.makedirs(os.path.join(dst, rr), exist_ok=True)
    for f in files:
        s, rel = os.path.join(root, f), rr + f
        if kept(rel) or os.path.islink(s):
            continue
        t = os.path.join(dst, rel)
        # write a new file and swap it in: a script that is running right now (this one, Start-Studio)
        # keeps reading its old copy instead of new bytes at an old position
        tmp = t + ".studio-new"
        shutil.copy2(s, tmp)
        os.replace(tmp, t)
PYEOF
}
[ -n "$STUDIO_GUI" ] && NO_PAUSE=1
pause() { [ -n "$NO_PAUSE" ] || read -r -p "Enter לסגירה" _; }
# yes/no: in Terminal a y/n line, from the app a macOS dialog
ask() {
  if [ -n "$AUTO_YES" ]; then say "$2 y  [--yes]"; return 0; fi
  if [ -n "$STUDIO_GUI" ]; then
    osascript - "$1" >/dev/null 2>&1 <<'AS'
on run argv
  display dialog (item 1 of argv) buttons {"לא", "כן"} default button "כן" cancel button "לא" with title "אולפן הפקה AI"
end run
AS
    return $?
  fi
  local a; read -r -p "$2 (y/n) " a; [ "$a" = "y" ] || [ "$a" = "Y" ]
}
QUIET=""; [ "$1" = "--check" ] && { QUIET=1; NO_PAUSE=1; }
# --yes: for an agent that runs it for you — update and install changed packages without questions, start nothing
AUTO_YES=""; [ "$1" = "--yes" ] && { AUTO_YES=1; NO_PAUSE=1; }   # called from Start-Studio: short, no extra pauses
# --from-app: the "עדכן עכשיו" button inside the studio — no Terminal; the studio starts again by itself afterwards
FROM_APP=""; [ "$1" = "--from-app" ] && { FROM_APP=1; AUTO_YES=1; NO_PAUSE=1; }

if [ ! -f "$APP_DIR/backend/app.py" ]; then say "הקובץ הזה צריך להיות בתיקיית האולפן."; pause; exit 1; fi
PY=""
for c in "$APP_DIR/.venv/bin/python" /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  if [ -x "$c" ]; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then say "לא נמצא python3 (מפעילים קודם את Start-Studio.command)."; pause; exit 1; fi

stop_server() {
  local pidf="$DATA/.server.pid"
  [ -f "$pidf" ] || return 0
  local pid; pid=$(cat "$pidf")
  if ps -p "$pid" -o command= 2>/dev/null | grep -q "backend.app"; then
    say "עוצר את האולפן שרץ עכשיו (עבודות פתוחות ימשיכו מהשלב האחרון בהפעלה הבאה)…"
    kill -TERM "$pid"
    for _ in $(seq 1 40); do ps -p "$pid" >/dev/null 2>&1 || break; sleep 0.25; done
  fi
  rm -f "$pidf"
}

# ---------------------------------------------------------------- rollback
if [ "$1" = "rollback" ]; then
  last=$(ls -1d "$BK"/*/ 2>/dev/null | sort | tail -1)
  if [ -z "$last" ]; then say "אין גיבוי לחזור אליו."; pause; exit 1; fi
  say "חזרה לגרסה מהגיבוי: $last"
  ask "לחזור לגרסה מהגיבוי $(basename "$last")?" "להחזיר?" || { say "בוטל."; pause; exit 1; }
  stop_server
  sync "$last" "$APP_DIR" || { say "השחזור נכשל."; pause; exit 1; }
  [ -f "$last/.update-state" ] && cp "$last/.update-state" "$STATE" || rm -f "$STATE"
  say "✓ הוחזר. הפעל את Start-Studio.command."; pause; exit 0
fi

# ---------------------------------------------------------------- what is new
TMP=$(mktemp -d "${TMPDIR:-/tmp}/studio-update.XXXXXX") || exit 1
# from the app: whatever happened (updated, nothing new, a failure), bring the studio back up in the background
restart_studio() {
  [ -n "$FROM_APP" ] || return 0
  curl -s -o /dev/null --max-time 3 "http://127.0.0.1:${STUDIO_PORT:-8765}/api/session" && return 0
  STUDIO_SKIP_UPDATE=1 STUDIO_NO_BROWSER=1 bash "$APP_DIR/Start-Studio.command" --app
}
trap 'rm -rf "$TMP"; restart_studio' EXIT
API="https://api.github.com/repos/$REPO/commits?sha=$BRANCH&path=$SUB&per_page=30"
ZAPI="https://api.github.com/repos/$REPO/commits?sha=$BRANCH&path=$SUB.zip&per_page=1"
if ! curl -fsSL --max-time 20 -H "Accept: application/vnd.github+json" "$API" -o "$TMP/commits.json" \
   || ! curl -fsSL --max-time 20 -H "Accept: application/vnd.github+json" "$ZAPI" -o "$TMP/zip.json"; then
  say "לא הצלחתי לבדוק עדכונים (אין אינטרנט, או GitHub לא עונה). לא שונה דבר."
  [ -n "$QUIET" ] && exit 0; pause; exit 1
fi
CUR=$(cat "$STATE" 2>/dev/null)
INFO=$("$PY" -I - "$TMP/commits.json" "$TMP/zip.json" "$CUR" <<'PYEOF'
import json, sys
cs = json.load(open(sys.argv[1]))
zs = json.load(open(sys.argv[2]))
cur = sys.argv[3].strip()
if not isinstance(cs, list) or not cs or not isinstance(zs, list) or not zs:
    sys.exit(2)
# the packaged ZIP must be at least as new as the latest code change
ready = zs[0]["commit"]["committer"]["date"] >= cs[0]["commit"]["committer"]["date"]
print(cs[0]["sha"])
print(zs[0]["sha"] if ready else "")
new = []
for c in cs:
    if c["sha"] == cur:
        break
    msg = c["commit"]["message"]
    he = [l[3:].strip() for l in msg.splitlines() if l.startswith("HE:")]
    new.append((c["commit"]["author"]["date"][:10], he[0] if he else msg.splitlines()[0]))
print(len(new))
for d, m in new[:15]:
    print(f"  • {d}  {m}")
PYEOF
) || { say "תשובה לא צפויה מ־GitHub. לא שונה דבר."; [ -n "$QUIET" ] && exit 0; pause; exit 1; }
LATEST=$(printf '%s\n' "$INFO" | sed -n 1p)
ZSHA=$(printf '%s\n' "$INFO" | sed -n 2p)
NNEW=$(printf '%s\n' "$INFO" | sed -n 3p)
if [ "$LATEST" = "$CUR" ]; then
  [ -n "$QUIET" ] && exit 0
  say "יש לך כבר את הגרסה האחרונה (${LATEST:0:7})."; pause; exit 0
fi
if [ -z "$ZSHA" ]; then
  say "יש עדכון בדרך, אבל החבילה שלו עוד לא מוכנה. נסה שוב בעוד כמה דקות."
  [ -n "$QUIET" ] && exit 0; pause; exit 0
fi
URL="https://raw.githubusercontent.com/$REPO/$ZSHA/$SUB.zip"
SUMMARY="יש עדכון לאולפן.
$([ -z "$CUR" ] && echo "(עדכון ראשון דרך הסקריפט — מוצגים השינויים האחרונים)")
מה חדש:
$(printf '%s\n' "$INFO" | sed -n '4,$p')$([ "$NNEW" -gt 15 ] 2>/dev/null && printf '\n  … ועוד %s' "$((NNEW-15))")

  מקור:   github.com/$REPO (ענף $BRANCH, גרסה ${LATEST:0:7})
  גודל:   פחות מ־2MB
  יעד:    $APP_DIR (מחליף רק קבצי קוד)
  נשמר:   studio-data (הפרויקטים), .venv, .venv-speech, frontend/node_modules
  גיבוי:  $BK (אפשר לחזור: bash Update-Studio.command rollback)"
say ""
say "$SUMMARY"
if ! ask "$SUMMARY

לעדכן עכשיו?" "לעדכן עכשיו?"; then say "לא עודכן."; [ -n "$QUIET" ] && exit 0; pause; exit 1; fi

# ---------------------------------------------------------------- download and check
say "מוריד…"
curl -fL --max-time 300 --retry 2 "$URL" -o "$TMP/new.zip" || { say "ההורדה נכשלה. לא שונה דבר."; pause; exit 1; }
mkdir -p "$TMP/x" && unzip -q "$TMP/new.zip" -d "$TMP/x" || { say "הקובץ שירד פגום. לא שונה דבר."; pause; exit 1; }
NEW="$TMP/x/$SUB"
if [ ! -f "$NEW/backend/app.py" ] || [ ! -f "$NEW/frontend/dist/index.html" ]; then
  say "בגרסה שירדה חסרים קבצים. לא שונה דבר."; pause; exit 1
fi
# the new copy must not carry local folders of its own
rm -rf "$NEW/studio-data" "$NEW/.venv" "$NEW/.venv-speech" "$NEW/frontend/node_modules"

# ---------------------------------------------------------------- backup, replace
stop_server
STAMP=$(date +%Y%m%d-%H%M%S)
mkdir -p "$BK/$STAMP"
sync "$APP_DIR" "$BK/$STAMP" || { say "הגיבוי נכשל. לא שונה דבר."; pause; exit 1; }
[ -f "$STATE" ] && cp "$STATE" "$BK/$STAMP/.update-state"
NB=$(ls -1d "$BK"/*/ 2>/dev/null | wc -l | tr -d ' ')
[ "$NB" -gt 3 ] && ls -1d "$BK"/*/ | sort | head -n $((NB-3)) | while read -r old; do rm -rf "$old"; done
OLD_REQ=$(cat "$APP_DIR/requirements.txt" 2>/dev/null)
if ! sync "$NEW" "$APP_DIR"; then
  say "ההחלפה נכשלה — מחזיר את הגיבוי…"
  sync "$BK/$STAMP" "$APP_DIR"; pause; exit 1
fi
chmod +x "$APP_DIR"/*.command 2>/dev/null
printf '%s\n' "$LATEST" > "$STATE"
say "✓ עודכן לגרסה ${LATEST:0:7}."

# ---------------------------------------------------------------- packages (only if the list changed)
if [ "$OLD_REQ" != "$(cat "$APP_DIR/requirements.txt" 2>/dev/null)" ] && [ -x "$APP_DIR/.venv/bin/python" ]; then
  say ""
  say "רשימת החבילות של השרת השתנתה (requirements.txt):"
  diff <(printf '%s\n' "$OLD_REQ") "$APP_DIR/requirements.txt" | sed -n -e 's/^< /  - /p' -e 's/^> /  + /p'
  say "  מקור: pypi.org (חבילות מוכנות בלבד) · יעד: $APP_DIR/.venv"
  if ask "רשימת החבילות של השרת השתנתה. להתקין את החבילות החדשות מ־pypi.org לתוך $APP_DIR/.venv?" "להתקין?"; then
    "$APP_DIR/.venv/bin/python" -m pip install --disable-pip-version-check --only-binary=:all: -r "$APP_DIR/requirements.txt" \
      || say "ההתקנה נכשלה. Start-Studio.command יציע להתקין שוב."
  fi
fi

# ---------------------------------------------------------------- next time
if [ ! -f "$APP_DIR/.auto-update-check" ] && [ -z "$QUIET" ] && [ -z "$AUTO_YES" ]; then
  say ""
  say "לבדוק עדכונים בכל הפעלה של האולפן? (בקשה אחת ל־api.github.com, רק שואלת אם יש גרסה חדשה;"
  say " שום מידע מהפרויקטים לא נשלח. העדכון עצמו תמיד מחכה לאישורך.)"
  if ask "לבדוק עדכונים בכל הפעלה של האולפן?" ""; then echo on > "$APP_DIR/.auto-update-check"; else echo off > "$APP_DIR/.auto-update-check"; fi
fi
[ -n "$QUIET" ] && exit 10   # Start-Studio restarts itself with the new files
[ -n "$AUTO_YES" ] && exit 0
if ask "להפעיל את האולפן עכשיו?" "להפעיל את האולפן עכשיו?"; then exec bash "$APP_DIR/Start-Studio.command"; fi
pause
exit
}
