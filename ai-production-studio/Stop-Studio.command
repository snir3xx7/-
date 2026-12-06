#!/bin/bash
# עוצר את שרת אולפן הפקה AI (רק את התהליך שלו — לפי קובץ ה־PID שהשרת כתב).
cd "$(dirname "$0")" || exit 1
DATA="${STUDIO_DATA:-$(pwd)/studio-data}"
PIDF="$DATA/.server.pid"
if [ ! -f "$PIDF" ]; then echo "השרת לא פועל (אין קובץ PID)."; exit 0; fi
PID=$(cat "$PIDF")
if ps -p "$PID" -o command= 2>/dev/null | grep -q "backend.app"; then
  kill -TERM "$PID" && echo "השרת נעצר (PID $PID). עבודות פתוחות ימשיכו מהשלב האחרון בהפעלה הבאה."
else
  echo "השרת לא פועל."
fi
rm -f "$PIDF"
