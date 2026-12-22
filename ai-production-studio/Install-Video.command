#!/bin/bash
# אולפן הפקה AI — התקנת מנוע וידאו של Wan 2.2 ל־ComfyUI שכבר מותקן אצלך. לחיצה כפולה ב־Finder.
#   1) מפריים לווידאו (Wan 2.2 I2V A14B, 4 צעדים)   2) תנועה מסרטון לדמות (Wan 2.2 Animate, 6 צעדים)
# מה הסקריפט עושה: מציג לכל קובץ מקור, גודל ותיקיית יעד, ומוריד רק אחרי אישורך (y). כ־30GB בסך הכול.
# הקבצים נכנסים לתיקיות models של ComfyUI שלך. קובץ שכבר קיים בגודל הנכון לא יורד שוב, וקובץ קיים לא נדרס.
# לא מתקין ComfyUI חדש, לא מתקין PyTorch, ולא מוסיף תוספים מלבד ComfyUI-GGUF, ובאפשרות 2 גם comfyui_controlnet_aux
# (זיהוי תנוחה) — כל תוסף באישור נפרד, בגרסה נעולה.
# מותאם ל־Mac (Apple silicon): רק קבצי GGUF ו־safetensors רגילים — בלי fp8/fp4/int8, שלא עובדים על MPS;
# ה־VAE הוא wan_2.1_vae (ה־VAE של 2.2 מיועד רק למודל ה־5B). בלי sudo ובלי שינוי הגדרות מערכת.
# הסרה: למחוק את הקבצים שברשימה.
cd "$(dirname "$0")" || exit 1
say() { printf '%s\n' "$*"; }
# for an agent that runs it for you (no typing): --comfy <ComfyUI folder> [--engine 1|2] --yes
#   --yes means: download the files listed below, and add the add-ons listed for that engine if missing. Nothing else.
COMFY_ARG=""; AUTO_YES=""; ENGINE_ARG=""
while [ $# -gt 0 ]; do
  case "$1" in --comfy) COMFY_ARG="${2%/}"; shift ;; --engine) ENGINE_ARG="$2"; shift ;; --yes) AUTO_YES=1 ;; esac; shift
done
pause() { [ -n "$AUTO_YES" ] || read -r -p "Enter לסגירה" _; }
# yes/no: y from the keyboard, or yes already given with --yes
agree() { if [ -n "$AUTO_YES" ]; then say "$1 (y/n) y  [--yes]"; return 0; fi
          local a; read -r -p "$1 (y/n) " a; [ "$a" = "y" ] || [ "$a" = "Y" ]; }
HF="https://huggingface.co"

# ---------------------------------------------------------------- the files (same list as backend/builtin_wf.py)
# folder|file|size in bytes|url
NAME1="Wan 2.2 I2V A14B — מפריים מאושר לווידאו, 4 צעדים, רישיון Apache 2.0 (מותר מסחרי)"
LIST1=(
"diffusion_models|Wan2.2-I2V-A14B-HighNoise-Q5_K_M.gguf|10792055296|$HF/QuantStack/Wan2.2-I2V-A14B-GGUF/resolve/main/HighNoise/Wan2.2-I2V-A14B-HighNoise-Q5_K_M.gguf"
"diffusion_models|Wan2.2-I2V-A14B-LowNoise-Q5_K_M.gguf|10792055296|$HF/QuantStack/Wan2.2-I2V-A14B-GGUF/resolve/main/LowNoise/Wan2.2-I2V-A14B-LowNoise-Q5_K_M.gguf"
"loras|wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors|1226977424|$HF/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"
"loras|wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors|1226977424|$HF/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"
"text_encoders|umt5-xxl-encoder-Q8_0.gguf|6043068256|$HF/city96/umt5-xxl-encoder-gguf/resolve/main/umt5-xxl-encoder-Q8_0.gguf"
"vae|wan_2.1_vae.safetensors|253815318|$HF/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors"
)
NAME2="Wan 2.2 Animate — הדמות מהתמונה המאושרת זזה כמו האדם בסרטון תנועה, 6 צעדים, Apache 2.0 (מותר מסחרי)"
LIST2=(
"diffusion_models|Wan2.2-Animate-14B-Q5_K_M.gguf|13003659072|$HF/QuantStack/Wan2.2-Animate-14B-GGUF/resolve/main/Wan2.2-Animate-14B-Q5_K_M.gguf"
"loras|lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors|738005744|$HF/Kijai/WanVideo_comfy/resolve/main/Lightx2v/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"
"clip_vision|clip_vision_h.safetensors|1264219396|$HF/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/clip_vision/clip_vision_h.safetensors"
"text_encoders|umt5-xxl-encoder-Q8_0.gguf|6043068256|$HF/city96/umt5-xxl-encoder-gguf/resolve/main/umt5-xxl-encoder-Q8_0.gguf"
"vae|wan_2.1_vae.safetensors|253815318|$HF/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors"
)
# the pose detector's files, into the add-on's own folder (so it never downloads anything by itself)
POSE=(
"../custom_nodes/comfyui_controlnet_aux/ckpts/hr16/yolox-onnx|yolox_l.torchscript.pt|217697649|$HF/hr16/yolox-onnx/resolve/main/yolox_l.torchscript.pt"
"../custom_nodes/comfyui_controlnet_aux/ckpts/hr16/DWPose-TorchScript-BatchSize5|dw-ll_ucoco_384_bs5.torchscript.pt|135059124|$HF/hr16/DWPose-TorchScript-BatchSize5/resolve/main/dw-ll_ucoco_384_bs5.torchscript.pt"
)
AUX_REPO="https://github.com/Fannovel16/comfyui_controlnet_aux"
AUX_COMMIT="31f5a0558a8453ba1305d5fc10b4f75ed8f82b7c"
AUX_PIP="opencv-python-headless==5.1.0.95 matplotlib==3.11.2 scikit-image==0.26.0"

ENGINE="$ENGINE_ARG"
if [ -z "$ENGINE" ] && [ -z "$AUTO_YES" ]; then
  say "איזה מנוע להתקין?"
  say "  1) $NAME1"
  say "  2) $NAME2"
  read -r -p "1 או 2 (ברירת מחדל 1): " ENGINE
fi
case "${ENGINE:-1}" in
  2) NAME="$NAME2"; LIST=("${LIST2[@]}"); NEED_AUX=1; NODES="WanAnimateToVideo LoadVideo GetVideoComponents CreateVideo SaveVideo TrimVideoLatent ImageFromBatch" ;;
  *) NAME="$NAME1"; LIST=("${LIST1[@]}"); NEED_AUX=0; NODES="WanImageToVideo CreateVideo SaveVideo KSamplerAdvanced VAEDecodeTiled" ;;
esac
NEED_GGUF=1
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
COMFY="$COMFY_ARG"
if [ -z "$COMFY" ] && [ -n "$AUTO_YES" ]; then say "עם --yes צריך גם --comfy <תיקיית ComfyUI>."; exit 2; fi
if [ -z "$COMFY" ] && [ "${#FOUND[@]}" -gt 0 ]; then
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
# ComfyUI's own Python: a venv inside the folder first. On macOS a venv's python shows in the process list as
# Homebrew's Python.app, so the running command would point pip at the system Python instead of the venv.
CPY=""
for c in "$COMFY/.venv/bin/python" "$COMFY/venv/bin/python" "$COMFY/../.venv/bin/python" "$COMFY/../venv/bin/python"; do
  if [ -x "$c" ]; then CPY="$c"; break; fi
done
if [ -z "$CPY" ] && [ -n "$RUN_PY" ] && [ "$COMFY" = "$RUN_DIR" ] && [ -x "$RUN_PY" ]; then CPY="$RUN_PY"; fi

# ---------------------------------------------------------------- ComfyUI must be new enough for Wan 2.2 (built-in nodes)
for node in $NODES; do
  if ! grep -rqsE "class $node[(:]|\"$node\"" "$COMFY/comfy_extras" "$COMFY/nodes.py" 2>/dev/null; then
    say ""
    say "⚠ ה־ComfyUI בתיקייה $COMFY ישן מדי: חסר בו הצומת $node."
    say "  צריך לעדכן אותו (למשל: cd \"$COMFY\" && git pull, או דרך ComfyUI Manager). הסקריפט לא מעדכן אותו בשבילך."
    [ -n "$AUTO_YES" ] && { say "בוטל: קודם לעדכן את ComfyUI. דבר לא הורד."; exit 3; }
    agree "להמשיך בכל זאת בהורדת הקבצים?" || { say "בוטל. דבר לא הורד."; pause; exit 1; }
    break
  fi
done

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
if [ "$NEED_AUX" = 1 ]; then
  say "  + תוסף comfyui_controlnet_aux לזיהוי תנוחה ($AUX_REPO, commit ${AUX_COMMIT:0:7}),"
  say "    חבילות Python: $AUX_PIP, וקובצי DWPose (כ־0.35GB) — אישור נפרד בהמשך"
fi
NEED_GB=$(( TOTAL / 1000000000 + 2 ))
if [ "${FREE_GB:-0}" -lt "$NEED_GB" ]; then say "אין מספיק מקום פנוי (צריך כ־${NEED_GB}GB)."; pause; exit 1; fi

if [ "${#TODO[@]}" -gt 0 ]; then
  if ! agree "להוריד את הקבצים האלה?"; then say "בוטל. דבר לא הורד."; pause; exit 1; fi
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

# ---------------------------------------------------------------- the GGUF loader
pip_gguf() {
  if [ -z "$CPY" ]; then
    say "לא נמצא הפייתון של ComfyUI. בסביבה שממנה ComfyUI רץ צריך להריץ: pip install $GGUF_PIP"; return
  fi
  if "$CPY" -c "import gguf" 2>/dev/null; then say "חבילת gguf כבר מותקנת ב־$CPY"; return; fi
  say ""
  say "חסרה חבילת Python בשם gguf בסביבה של ComfyUI (בלעדיה התוסף לא נטען):"
  say "  מקור:  pypi.org — $GGUF_PIP (כ־1MB)"
  say "  יעד:   $CPY"
  if agree "להתקין אותה?"; then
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
    say "המנוע צריך את התוסף ComfyUI-GGUF (טוען את המודל בגרסה דחוסה; במק אין תמיכה בגרסת fp8):"
    say "  מקור:  $GGUF_REPO"
    say "  גרסה:  commit $GGUF_COMMIT (נעולה)"
    say "  יעד:   $NODE"
    say "  זה משנה את התקנת ComfyUI (מוסיף תוסף). אפשר להתקין אותו גם בעצמך דרך ComfyUI Manager."
    if agree "להתקין את התוסף?"; then
      git clone --quiet "$GGUF_REPO" "$NODE" && git -C "$NODE" -c advice.detachedHead=false checkout --quiet "$GGUF_COMMIT" || {
        rm -rf "$NODE"; say "התקנת התוסף נכשלה. לא נשאר דבר."; pause; exit 1; }
      say "✓ ComfyUI-GGUF הותקן."
      pip_gguf
    else
      say "התוסף לא הותקן. בלעדיו ComfyUI לא יוכל לטעון את המודל (האולפן יראה ״חסר צומת UnetLoaderGGUF״)."
    fi
  fi
fi

# ---------------------------------------------------------------- pose detection (Wan Animate only)
if [ "$NEED_AUX" = 1 ]; then
  NODE="$COMFY/custom_nodes/comfyui_controlnet_aux"
  say ""
  if [ -d "$NODE" ]; then
    say "תוסף comfyui_controlnet_aux כבר מותקן ב־$NODE — לא נוגעים בו."
  else
    say "Wan Animate צריך את התוסף comfyui_controlnet_aux (מזהה בסרטון התנועה את תנוחת הגוף והפנים — DWPose):"
    say "  מקור:  $AUX_REPO"
    say "  גרסה:  commit $AUX_COMMIT (נעולה)"
    say "  יעד:   $NODE"
    say "  זה משנה את התקנת ComfyUI (מוסיף תוסף). הוא טוען רק את הזיהויים שהחבילות שלהם קיימות; השאר מדולגים."
    if agree "להתקין את התוסף?"; then
      git clone --quiet "$AUX_REPO" "$NODE" && git -C "$NODE" -c advice.detachedHead=false checkout --quiet "$AUX_COMMIT" || {
        rm -rf "$NODE"; say "התקנת התוסף נכשלה. לא נשאר דבר."; pause; exit 1; }
      say "✓ comfyui_controlnet_aux הותקן."
    else
      say "התוסף לא הותקן. בלעדיו האולפן יראה ״חסר צומת DWPreprocessor״."
    fi
  fi
  if [ -d "$NODE" ]; then
    if [ -z "$CPY" ]; then
      say "לא נמצא הפייתון של ComfyUI. בסביבה שממנה ComfyUI רץ צריך להריץ: pip install $AUX_PIP"
    elif "$CPY" -c "import cv2, matplotlib" 2>/dev/null; then
      say "החבילות cv2 ו־matplotlib כבר מותקנות ב־$CPY"
    else
      say ""
      say "זיהוי התנוחה צריך שתי חבילות Python (רק אלה, בלי לשנות חבילות קיימות):"
      say "  מקור:  pypi.org — $AUX_PIP (כ־80MB)"
      say "  יעד:   $CPY"
      if agree "להתקין אותן?"; then
        # shellcheck disable=SC2086
        "$CPY" -m pip install --disable-pip-version-check $AUX_PIP && say "✓ החבילות הותקנו" || \
          say "ההתקנה נכשלה — הרץ ידנית: \"$CPY\" -m pip install $AUX_PIP"
      fi
    fi
    for row in "${POSE[@]}"; do
      IFS='|' read -r folder file size url <<<"$row"
      dir="$COMFY/models/$folder"; dst="$dir/$file"; part="$dst.part"
      if [ -f "$dst" ] && [ "$(fsize "$dst")" = "$size" ]; then say "✓ $file כבר קיים"; continue; fi
      [ -f "$dst" ] && { say "קיים $dst בגודל אחר — לא נוגעים בו."; continue; }
      say ""; say "קובץ לזיהוי תנוחה: $file"
      say "  מקור:  $url"
      say "  גודל:  $(gb "$size")GB"
      say "  יעד:   $dst"
      agree "להוריד?" || continue
      mkdir -p "$dir"
      if curl -L --fail -C - --retry 3 -o "$part" "$url" && [ "$(fsize "$part")" = "$size" ]; then
        mv -n "$part" "$dst"; say "✓ $dst"
      else
        say "ההורדה של $file נכשלה או לא שלמה. הרצה נוספת תמשיך אותה."
      fi
    done
  fi
fi

say ""
say "סיום. עכשיו:"
say "  1) באולפן: לחץ ״כבה הכול״ ואז הפעל שוב את האפליקציה — ComfyUI יופעל מחדש ויראה את הקבצים החדשים."
say "     (אם אתה מפעיל את ComfyUI בעצמך: הפעל אותו מחדש מהתיקייה $COMFY, בלי --force-fp16.)"
if [ "$NEED_AUX" = 1 ]; then
say "  2) באולפן: פרויקט ← ״לוק ויזואלי״ ← ״Wan 2.2 Animate״ ← ״הוסף לאולפן״."
say "  3) העלה לפרויקט סרטון של אדם זז, ובלוח השוטים בחר אותו כ״סרטון תנועה״ של השוט. הדמות מהפריים המאושר תזוז כמוהו."
else
say "  2) באולפן: פרויקט ← ״לוק ויזואלי״ ← ״מנוע מפריים לווידאו״ ← ״הוסף לאולפן״."
say "  3) אשר פריים לכל שוט, ואז ״הפק״: כל שוט ייווצר מהפריים המאושר שלו (אותן דמויות)."
fi
say ""
say "ציפייה לזמנים ב־M1 Max: כמה דקות עד כ־20 דקות לשוט של 5 שניות ב־480p. הניסיון הראשון יראה את הזמן האמיתי."
pause
