#!/bin/bash
# אולפן הפקה AI — התקנת מנוע "דמויות זהות" ל־ComfyUI (רשות). לחיצה כפולה ב־Finder.
# מה הסקריפט עושה: מציג לכל קובץ מקור, גודל ותיקיית יעד, ומוריד רק אחרי אישורך (y).
# הקבצים נכנסים לתיקיות models של ComfyUI שלך. קובץ שכבר קיים בגודל הנכון לא יורד שוב, וקובץ קיים לא נדרס.
# תוסף ComfyUI-GGUF (רק לאפשרות 1) מותקן רק אחרי אישור נפרד. בלי sudo ובלי שינוי הגדרות מערכת.
# הסרה: למחוק את הקבצים שברשימה (ואת custom_nodes/ComfyUI-GGUF אם הותקן).
cd "$(dirname "$0")" || exit 1
say() { printf '%s\n' "$*"; }
pause() { read -r -p "Enter לסגירה" _; }
HF="https://huggingface.co"

# ---------------------------------------------------------------- the options (same list as backend/builtin_wf.py)
# folder|file|size in bytes|url
OPT1_NAME="Qwen-Image-Edit 2511 — רישיון Apache 2.0, מותר מסחרי, עד 3 תמונות רפרנס"
OPT1=(
"diffusion_models|qwen-image-edit-2511-Q6_K.gguf|17947757152|$HF/unsloth/Qwen-Image-Edit-2511-GGUF/resolve/main/qwen-image-edit-2511-Q6_K.gguf"
"text_encoders|qwen_2.5_vl_7b.safetensors|16584415576|$HF/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/text_encoders/qwen_2.5_vl_7b.safetensors"
"vae|qwen_image_vae.safetensors|253806246|$HF/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/vae/qwen_image_vae.safetensors"
"loras|Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors|849608296|$HF/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors"
)
OPT2_NAME="Qwen-Image 2.1 Turbo — חדש יותר, עד 4 תמונות רפרנס, אבל רישיון לא מסחרי בלבד"
OPT2=(
"diffusion_models|qwen_image_2.1_turbo_bf16.safetensors|14230280616|$HF/Comfy-Org/Qwen-Image-2.1/resolve/main/diffusion_models/qwen_image_2.1_turbo_bf16.safetensors"
"text_encoders|qwen3vl_8b_bf16.safetensors|17534334616|$HF/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3vl_8b_bf16.safetensors"
"vae|qwen_image_2.1_vae_bf16.safetensors|675509688|$HF/Comfy-Org/Qwen-Image-2.1/resolve/main/vae/qwen_image_2.1_vae_bf16.safetensors"
)
OPT3_NAME="Z-Image Turbo — תמונה מטקסט, מהיר וריאליסטי, רישיון Apache 2.0 (בלי תמונות רפרנס)"
OPT3=(
"diffusion_models|z_image_turbo_bf16.safetensors|12309866400|$HF/Comfy-Org/Z-Image-Turbo/resolve/main/split_files/diffusion_models/z_image_turbo_bf16.safetensors"
"text_encoders|qwen_3_4b.safetensors|8044982048|$HF/Comfy-Org/Z-Image-Turbo/resolve/main/split_files/text_encoders/qwen_3_4b.safetensors"
"vae|ae.safetensors|335304388|$HF/Comfy-Org/Z-Image-Turbo/resolve/main/split_files/vae/ae.safetensors"
)
GGUF_REPO="https://github.com/city96/ComfyUI-GGUF"
GGUF_COMMIT="6ea2651e7df66d7585f6ffee804b20e92fb38b8a"
GGUF_PIP="gguf==0.19.0"

gb() { awk -v b="$1" 'BEGIN{printf "%.2f", b/1000000000}'; }
fsize() { stat -f%z "$1" 2>/dev/null || stat -c%s "$1" 2>/dev/null || echo 0; }

# ---------------------------------------------------------------- where is ComfyUI
# the ComfyUI that is running now (its folder and its Python) comes first; then the usual places
RUN_DIR=""; RUN_PY=""; RUN_CMD=""
RUN_PID=$(ps -axo pid=,command= 2>/dev/null | grep -E "[m]ain\.py" | grep -iv grep | head -1 | awk '{print $1}')
if [ -n "$RUN_PID" ]; then
  RUN_CMD=$(ps -o command= -p "$RUN_PID" 2>/dev/null)
  RUN_DIR=$(lsof -a -p "$RUN_PID" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)
  RUN_PY=$(printf '%s' "$RUN_CMD" | awk '{print $1}')
  case "$RUN_PY" in /*) ;; *) RUN_PY=$(command -v "$RUN_PY" 2>/dev/null) ;; esac
  [ -d "$RUN_DIR/models" ] || RUN_DIR=""
fi
FOUND=()
for c in "$RUN_DIR" "${COMFYUI_DIR:-}" "$HOME/ai-video-agent/ComfyUI" "$HOME/ComfyUI" "$HOME/Documents/ComfyUI" \
         "$HOME/comfy/ComfyUI" "$HOME/AI/ComfyUI" "$HOME/Desktop/ComfyUI"; do
  [ -n "$c" ] && [ -d "$c/models" ] || continue
  dup=0; for f in "${FOUND[@]}"; do [ "$f" = "$c" ] && dup=1; done
  [ "$dup" = 0 ] && FOUND+=("$c")
done
COMFY=""
if [ "${#FOUND[@]}" -gt 0 ]; then
  say "נמצאו תיקיות ComfyUI:"
  i=0
  for f in "${FOUND[@]}"; do
    i=$((i+1)); tag=""; [ "$f" = "$RUN_DIR" ] && tag="  ← רץ עכשיו"
    say "  $i) $f$tag"
  done
  say "  0) להקליד נתיב אחר"
  read -r -p "לאיזו תיקייה להתקין? (מספר, ברירת מחדל 1): " k
  k="${k:-1}"
  if [ "$k" != "0" ] && [ "$k" -ge 1 ] 2>/dev/null && [ "$k" -le "${#FOUND[@]}" ]; then COMFY="${FOUND[$((k-1))]}"; fi
fi
if [ -z "$COMFY" ]; then
  read -r -p "הדבק את הנתיב לתיקיית ComfyUI (התיקייה שיש בה models): " COMFY
  COMFY="${COMFY%/}"
fi
if [ ! -d "$COMFY/models" ]; then say "לא נמצאה תיקיית models בתוך: $COMFY"; pause; exit 1; fi
if [ -n "$RUN_DIR" ] && [ "$COMFY" != "$RUN_DIR" ]; then
  say "שים לב: ה־ComfyUI שרץ עכשיו הוא $RUN_DIR — הקבצים ייכנסו ל־$COMFY, ויעבדו רק כשתפעיל את ה־ComfyUI שבתיקייה הזו."
fi
case " $RUN_CMD " in *" --force-fp16 "*)
  say ""
  say "⚠ ה־ComfyUI שרץ עכשיו הופעל עם הדגל --force-fp16. עם המודל הזה במק הוא גורם לתמונות שחורות."
  say "  הסקריפט לא משנה את פקודת ההפעלה שלך — הסר את הדגל בעצמך (מהפקודה או מסקריפט ההפעלה) והפעל מחדש." ;;
esac
# ComfyUI's own Python: the running one if it is this folder, else a venv inside it
CPY=""
if [ -n "$RUN_PY" ] && [ "$COMFY" = "$RUN_DIR" ] && [ -x "$RUN_PY" ]; then CPY="$RUN_PY"; fi
if [ -z "$CPY" ]; then
  for c in "$COMFY/.venv/bin/python" "$COMFY/venv/bin/python" "$COMFY/../.venv/bin/python" "$COMFY/../venv/bin/python"; do
    if [ -x "$c" ]; then CPY="$c"; break; fi
  done
fi

# ---------------------------------------------------------------- which option
say ""
say "איזה מנוע להתקין?"
say "  1) $OPT1_NAME"
say "  2) $OPT2_NAME"
say "  3) $OPT3_NAME"
say "  (אם הסרטונים מיועדים ללקוח או לפרסום — בחר 1)"
read -r -p "1, 2 או 3: " pick
case "$pick" in
  1) LIST=("${OPT1[@]}"); NAME="$OPT1_NAME"; NEED_GGUF=1 ;;
  2) LIST=("${OPT2[@]}"); NAME="$OPT2_NAME"; NEED_GGUF=0 ;;
  3) LIST=("${OPT3[@]}"); NAME="$OPT3_NAME"; NEED_GGUF=0 ;;
  *) say "לא נבחר דבר. לא הותקן דבר."; pause; exit 1 ;;
esac

# ---------------------------------------------------------------- show exactly what will happen
say ""
say "מנוע: $NAME"
say ""
TOTAL=0
TODO=()
n=0
for row in "${LIST[@]}"; do
  IFS='|' read -r folder file size url <<<"$row"
  dst="$COMFY/models/$folder/$file"
  n=$((n+1))
  say "  $n) $file"
  say "     מקור:  $url"
  say "     גודל:  $(gb "$size")GB"
  say "     יעד:   $dst"
  if [ -f "$dst" ] && [ "$(fsize "$dst")" = "$size" ]; then
    say "     מצב:   כבר קיים בגודל הנכון — לא יורד שוב"
  elif [ -f "$dst" ]; then
    say "     מצב:   קיים קובץ בשם הזה בגודל אחר — לא נוגעים בו. העבר אותו ידנית אם הוא לא שלם, והרץ שוב"
  else
    TODO+=("$row"); TOTAL=$((TOTAL+size))
  fi
done
FREE_GB=$(df -k "$COMFY/models" | awk 'NR==2{print int($4/1048576)}')
say ""
say "  להורדה עכשיו: ${#TODO[@]} קבצים, $(gb "$TOTAL")GB. פנוי בדיסק: ${FREE_GB}GB"
if [ "$NEED_GGUF" = 1 ]; then
  say "  + תוסף ComfyUI-GGUF ($GGUF_REPO, commit ${GGUF_COMMIT:0:7}) — אישור נפרד בהמשך"
fi
NEED_GB=$(( TOTAL / 1000000000 + 2 ))
if [ "${FREE_GB:-0}" -lt "$NEED_GB" ]; then say "אין מספיק מקום פנוי (צריך כ־${NEED_GB}GB)."; pause; exit 1; fi

if [ "${#TODO[@]}" -gt 0 ]; then
  read -r -p "להוריד את הקבצים האלה? (y/n) " ans
  if [ "$ans" != "y" ] && [ "$ans" != "Y" ]; then say "בוטל. דבר לא הורד."; pause; exit 1; fi
  for row in "${TODO[@]}"; do
    IFS='|' read -r folder file size url <<<"$row"
    dir="$COMFY/models/$folder"; dst="$dir/$file"; part="$dst.part"
    mkdir -p "$dir"
    say ""; say "מוריד $file ($(gb "$size")GB)…  (אפשר לעצור ולהריץ שוב — ממשיך מאיפה שעצר)"
    if ! curl -L --fail -C - --retry 3 -o "$part" "$url"; then
      say "ההורדה של $file נכשלה. הקובץ החלקי נשאר ב־$part — הרצה נוספת תמשיך אותו."; pause; exit 1
    fi
    got=$(fsize "$part")
    if [ "$got" != "$size" ]; then
      say "הגודל של $file לא תואם (התקבל $got, צפוי $size). הקובץ לא הועבר למקומו."; pause; exit 1
    fi
    mv -n "$part" "$dst"
    say "✓ $dst"
  done
fi

# ---------------------------------------------------------------- the GGUF loader (option 1 only)
pip_gguf() {
  if [ -z "$CPY" ]; then
    say "לא נמצא הפייתון של ComfyUI. בסביבה שממנה ComfyUI רץ צריך להריץ: pip install $GGUF_PIP"; return
  fi
  if "$CPY" -c "import gguf" 2>/dev/null; then say "חבילת gguf כבר מותקנת ב־$CPY"; return; fi
  say ""
  say "חסרה חבילת Python בשם gguf בסביבה של ComfyUI (בלעדיה התוסף לא נטען):"
  say "  מקור:  pypi.org — $GGUF_PIP (כ־1MB)"
  say "  יעד:   $CPY"
  read -r -p "להתקין אותה? (y/n) " g2
  if [ "$g2" = "y" ] || [ "$g2" = "Y" ]; then
    "$CPY" -m pip install --disable-pip-version-check "$GGUF_PIP" && say "✓ gguf הותקנה" || \
      say "ההתקנה נכשלה — הרץ ידנית: \"$CPY\" -m pip install $GGUF_PIP"
  else
    say "לא הותקנה. בלעדיה ComfyUI יראה שגיאה בטעינת ComfyUI-GGUF."
  fi
}
if [ "$NEED_GGUF" = 1 ]; then
  NODE="$COMFY/custom_nodes/ComfyUI-GGUF"
  if [ -d "$NODE" ]; then
    say ""; say "תוסף ComfyUI-GGUF כבר מותקן ב־$NODE — לא נוגעים בו."
    pip_gguf
  else
    say ""
    say "אפשרות 1 צריכה את התוסף ComfyUI-GGUF (טוען את המודל בגרסה דחוסה; במק אין תמיכה בגרסת fp8):"
    say "  מקור:  $GGUF_REPO"
    say "  גרסה:  commit $GGUF_COMMIT (נעולה)"
    say "  יעד:   $NODE"
    say "  זה משנה את התקנת ComfyUI (מוסיף תוסף). אפשר להתקין אותו גם בעצמך דרך ComfyUI Manager."
    read -r -p "להתקין את התוסף? (y/n) " g
    if [ "$g" = "y" ] || [ "$g" = "Y" ]; then
      git clone --quiet "$GGUF_REPO" "$NODE" && git -C "$NODE" -c advice.detachedHead=false checkout --quiet "$GGUF_COMMIT" || {
        rm -rf "$NODE"; say "התקנת התוסף נכשלה. לא נשאר דבר."; pause; exit 1; }
      say "✓ ComfyUI-GGUF הותקן."
      pip_gguf
    else
      say "התוסף לא הותקן. בלעדיו ComfyUI לא יוכל לטעון את המודל (האולפן יראה ״חסר צומת UnetLoaderGGUF״)."
    fi
  fi
fi

say ""
say "סיום. עכשיו:"
say "  1) הפעל מחדש את ComfyUI מהתיקייה $COMFY (בלי --force-fp16), כדי שיראה את הקבצים החדשים."
say "  2) באולפן: פרויקט ← ״לוק ויזואלי״ ← ״מנוע דמויות זהות״ ← ״הוסף לאולפן״ ליד האפשרות שבחרת."
say "  3) צור תמונה לכל דמות, אשר את המראה, ואז צור את הפריימים."
pause
