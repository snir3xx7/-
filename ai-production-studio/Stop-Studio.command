#!/bin/bash
# עוצר את שרת אולפן הפקה AI (רק את התהליך שלו — לפי קובץ ה־PID שהשרת כתב).
cd "$(dirname "$0")" || exit 1
DATA="${STUDIO_DATA:-$(pwd)/studio-data}"
PIDF="$DATA/.server.pid"
PID=$(cat "$PIDF" 2>/dev/null)
if [ -n "$PID" ] && ps -p "$PID" -o command= 2>/dev/null | grep -q "backend.app"; then
  kill -TERM "$PID" && echo "השרת נעצר (PID $PID). עבודות פתוחות ימשיכו מהשלב האחרון בהפעלה הבאה."
else
  echo "השרת לא פועל."
fi
rm -f "$PIDF"
# ComfyUI that the studio started in the background (the server stops it too; this is in case it was killed)
CPF="$DATA/comfyui.pid"
if [ -f "$CPF" ]; then
  CP=$(cat "$CPF")
  if ps -p "$CP" -o command= 2>/dev/null | grep -q "main.py"; then sleep 2; kill -TERM "$CP" 2>/dev/null; fi
  rm -f "$CPF"
fi
