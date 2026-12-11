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

# ---------------------------------------------------------------- the two options (same list as backend/builtin_wf.py)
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
GGUF_REPO="https://github.com/city96/ComfyUI-GGUF"
GGUF_COMMIT="6ea2651e7df66d7585f6ffee804b20e92fb38b8a"
GGUF_PIP="gguf==0.19.0"

gb() { awk -v b="$1" 'BEGIN{printf "%.2f", b/1000000000}'; }
fsize() { stat -f%z "$1" 2>/dev/null || stat -c%s "$1" 2>/dev/null || echo 0; }

# ---------------------------------------------------------------- where is ComfyUI
COMFY=""
for c in "${COMFYUI_DIR:-}" "$HOME/ComfyUI" "$HOME/Documents/ComfyUI" "$HOME/comfy/ComfyUI" "$HOME/AI/ComfyUI" "$HOME/Desktop/ComfyUI"; do
  if [ -n "$c" ] && [ -d "$c/models" ]; then COMFY="$c"; break; fi
done
if [ -n "$COMFY" ]; then
  say "נמצאה תיקיית ComfyUI: $COMFY"
  read -r -p "להשתמש בה? (y = כן / n = להקליד נתיב אחר) " a
  if [ "$a" != "y" ] && [ "$a" != "Y" ]; then COMFY=""; fi
fi
if [ -z "$COMFY" ]; then
  read -r -p "הדבק את הנתיב לתיקיית ComfyUI (התיקייה שיש בה models): " COMFY
  COMFY="${COMFY%/}"
fi
if [ ! -d "$COMFY/models" ]; then say "לא נמצאה תיקיית models בתוך: $COMFY"; pause; exit 1; fi

# ---------------------------------------------------------------- which option
say ""
say "איזה מנוע להתקין?"
say "  1) $OPT1_NAME"
say "  2) $OPT2_NAME"
say "  (אם הסרטונים מיועדים ללקוח או לפרסום — בחר 1)"
read -r -p "1 או 2: " pick
case "$pick" in
  1) LIST=("${OPT1[@]}"); NAME="$OPT1_NAME"; NEED_GGUF=1 ;;
  2) LIST=("${OPT2[@]}"); NAME="$OPT2_NAME"; NEED_GGUF=0 ;;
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
FREE_GB=$(df -g "$COMFY/models" | awk 'NR==2{print $4}')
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
if [ "$NEED_GGUF" = 1 ]; then
  NODE="$COMFY/custom_nodes/ComfyUI-GGUF"
  if [ -d "$NODE" ]; then
    say ""; say "תוסף ComfyUI-GGUF כבר מותקן ב־$NODE — לא נוגעים בו."
  else
    CPY=""
    for c in "$COMFY/.venv/bin/python" "$COMFY/venv/bin/python" "$COMFY/../.venv/bin/python"; do
      if [ -x "$c" ]; then CPY="$c"; break; fi
    done
    say ""
    say "אפשרות 1 צריכה את התוסף ComfyUI-GGUF (טוען את המודל בגרסה דחוסה; במק אין תמיכה בגרסת fp8):"
    say "  מקור:  $GGUF_REPO"
    say "  גרסה:  commit $GGUF_COMMIT (נעולה)"
    say "  יעד:   $NODE"
    if [ -n "$CPY" ]; then
      say "  + חבילת Python: $GGUF_PIP (מ־pypi.org, כ־1MB) לתוך הפייתון של ComfyUI: $CPY"
    else
      say "  לא נמצא הפייתון של ComfyUI. אחרי ההתקנה צריך להריץ בסביבה של ComfyUI: pip install $GGUF_PIP"
    fi
    say "  זה משנה את התקנת ComfyUI (מוסיף תוסף). אפשר להתקין אותו גם בעצמך דרך ComfyUI Manager."
    read -r -p "להתקין את התוסף? (y/n) " g
    if [ "$g" = "y" ] || [ "$g" = "Y" ]; then
      git clone --quiet "$GGUF_REPO" "$NODE" && git -C "$NODE" -c advice.detachedHead=false checkout --quiet "$GGUF_COMMIT" || {
        rm -rf "$NODE"; say "התקנת התוסף נכשלה. לא נשאר דבר."; pause; exit 1; }
      if [ -n "$CPY" ]; then
        "$CPY" -m pip install --disable-pip-version-check "$GGUF_PIP" || say "התקנת $GGUF_PIP נכשלה — הרץ אותה ידנית בסביבה של ComfyUI."
      fi
      say "✓ ComfyUI-GGUF הותקן."
    else
      say "התוסף לא הותקן. בלעדיו ComfyUI לא יוכל לטעון את המודל (האולפן יראה ״חסר צומת UnetLoaderGGUF״)."
    fi
  fi
fi

say ""
say "סיום. עכשיו:"
say "  1) הפעל מחדש את ComfyUI (כדי שיראה את הקבצים החדשים)."
say "  2) באולפן: פרויקט ← ״לוק ויזואלי״ ← ״מנוע דמויות זהות״ ← ״הוסף לאולפן״ ליד האפשרות שבחרת."
say "  3) צור תמונה לכל דמות, אשר את המראה, ואז צור את הפריימים."
pause
