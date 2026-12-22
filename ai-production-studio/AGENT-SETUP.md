# הוראות לסוכן ה־Claude Code המקומי: שילוב "אולפן הפקה AI" עם ai-video-agent והתקנת Wan 2.2

> המשתמש לא מתכנת וביקש **אוטומציה מלאה**: אתה מבצע הכול לבד, מתחילה ועד סוף.
> **הדבר היחיד שהוא עושה:** הוא נותן לך את ההנחיה להריץ את המסמך הזה.
> **ההנחיה הזו היא האישור שלו** לכל מה שכתוב כאן במפורש:
> - הורדות: רק הקבצים שבשלב 5, בסך הכול 30.3GB.
> - תוסף ComfyUI-GGUF וחבילת gguf, אם חסרים.
> - עדכון ComfyUI, בתנאים של שלב 5.
> - קובץ `extra_model_paths.yaml`.
> - שינוי של דגל אחד בסקריפט ההפעלה, בתנאים של שלב 4.
>
> כל דבר אחר דורש לעצור ולשאול. **דבר עם המשתמש בעברית בלבד**, בשפה פשוטה.

## כללי ברזל (גוברים על כל שלב)
1. **בלי `sudo`, בלי שינוי הגדרות מערכת, בלי מחיקת קבצים של המשתמש.** "ניקוי" מותר רק ב־`output/.recycle/` של ai-video-agent, ורק אם המשתמש ביקש.
2. **גיבוי לפני כל עריכה:** לפני שאתה משנה קובץ קיים, שמור עותק בשם `<file>.bak-YYYYMMDD-HHMM` לידו. ai-video-agent **אינו git repo**, אז הגיבוי הוא הדרך היחידה לחזור אחורה.
3. **אסור לגעת ב:** הפוד ב־RunPod (לא להפעיל, לא לעצור, לא למחוק), טוקן Civitai, וקבצי `.comfy_url` ו־`loras.json`.
4. **רק קבצים מותאמים ל־Mac:** אסור להוריד קבצי `fp8`, `fp8_scaled`, `fp4`, `nvfp4` או `int8`. אסור להתקין `xformers`, `triton`, `sageattention`, `flash-attn`, `bitsandbytes`, `tensorrt` או `ComfyUI-AppleSilicon-Optimized`. אסור להשתמש ב־`PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.0`.
5. **לא לעצור עבודה שרצה.** לפני שאתה עוצר ComfyUI או שרת, ודא שהתור ריק: `curl -s http://127.0.0.1:8188/queue` מחזיר `queue_running` ריק. אם הוא לא ריק, חכה.
6. **יומן:** כל פעולה נרשמת ב־`~/studio-integration-log.md`: זמן, פקודה ותוצאה, בלי טוקנים.
7. **עוצרים ושואלים את המשתמש** רק אם:
   - אין מספיק מקום בדיסק.
   - צריך לעדכן ComfyUI שאינו git checkout נקי.
   - בדיקה נכשלת פעמיים.
   - משהו כאן לא תואם את מה שאתה רואה בפועל.

---

## אם המחשב קרס באמצע: קרא את זה קודם
בהרצה הקודמת המחשב קרס בשלב האחרון של רנדר Wan, ב־VAE decode, כשה־swap היה 42.8GB.
הקריסה קרתה אחרי ששני חלקי המודל כבר סיימו לייצר את הווידאו.
**אל תתחיל מההתחלה.** פעל כך:

1. **מאיפה ממשיכים:** קרא את `~/studio-integration-log.md` ואת הקבצים בתיקיית `models` של A.
   - שלב שנרשם כמוצלח וקבצים שקיימים בגודל המלא לא עושים שוב.
   - הורדה שנקטעה ממשיכה מאותה נקודה.
2. **מקום בדיסק:** `df -h ~` צריך להראות לפחות 40GB פנויים, כי ה־swap נכתב לדיסק. אם יש פחות, עצור ושאל.
3. **ניקוי שאריות של מה שאתה עצמך הפעלת:**
   - בדוק בעזרת `ps aux | grep -E "main.py|studio"` שלא נשאר ComfyUI שני או שרת ישן.
   - עצור רק תהליכים שהופעלו בהרצה הקודמת לפי היומן, ורק אם התור שלהם ריק.
   - חלון ComfyUI ידני של המשתמש: אל תסגור אותו. תגיד לו שכדאי לסגור.
4. **עדכון האולפן שוב (שלב 1).** הגרסה החדשה מוסיפה הגנות זיכרון:
   - פענוח הווידאו בחלקים (`VAEDecodeTiled`).
   - גודל ברירת מחדל קטן יותר, 640x368.
   - שחרור מודלים מהזיכרון לפני כל רנדר וגם אחריו.
   - workflow של Wan שכבר נוסף מתעדכן לבד כשהאולפן עולה. אין צורך להוסיף אותו שוב.
5. **ComfyUI חייב לכלול את `VAEDecodeTiled` עם `temporal_size`.** בדוק: `curl -s http://127.0.0.1:8188/object_info/VAEDecodeTiled`. אם הוא חסר, זה ComfyUI ישן: חזור לתנאי העדכון בשלב 5.
6. **לפני הרנדר:**
   - הרץ `ollama ps`, ולכל מודל טעון הרץ `ollama stop <name>`.
   - תגיד למשתמש **בשורה אחת** שכדאי לסגור תוכנות כבדות כמו Premiere, דפדפנים עם הרבה לשוניות ו־ChatGPT.
   - אל תסגור אותן בעצמך.
7. **בזמן הרנדר עקוב כל 15 שניות** בעזרת `sysctl vm.swapusage`.
   - אם ה־swap עובר 20GB, בטל את העבודה דרך `POST /api/jobs/{id}/cancel` לפני שהמחשב נתקע.
   - אחר כך נסה שוב רנדר קצר של 49 פריימים: שוט של 3 שניות.
   - אם גם זה עובר 20GB, עצור ודווח.
8. אחר כך המשך משלב 7 (בדיקה מקצה לקצה). שלב 8 רק אם שלב 7 עבר בלי קריסה.

---

## שלב 1: לעדכן את האולפן
```bash
# תיקיית האולפן היא זו שיש בה את האפליקציה "אולפן הפקה AI.app"
S=$(dirname "$(find "$HOME/Downloads" "$HOME/Desktop" "$HOME/Documents" -maxdepth 2 -name 'אולפן הפקה AI.app' -print -quit 2>/dev/null)")
echo "$S"   # בדרך כלל: ~/Downloads/ai-production-studio 4
cd "$S" && bash Update-Studio.command --yes
```
- הדגל `--yes` מעדכן בלי שאלות. הוא שומר את `studio-data` ואת `.venv`, ויוצר גיבוי ב־`.backups`.
- **חשוב:** אם יש גם תיקייה `~/Downloads/ai-production-studio`, בלי המספר 4, **לא לגעת בה.** עובדים רק עם `$S`.

## שלב 2: מיפוי, רק קריאה
אסוף את המידע הבא, ורשום אותו ביומן:
```bash
for d in ~/ComfyUI ~/ai-video-agent/ComfyUI; do
  echo "=== $d"; git -C "$d" log -1 --format='%h %cd' 2>/dev/null; git -C "$d" status --porcelain 2>/dev/null | head -5
  du -sh "$d"/models/* 2>/dev/null | sort -h | tail -15
  ls "$d/custom_nodes" 2>/dev/null
  ls "$d"/venv/bin/python "$d"/.venv/bin/python 2>/dev/null
  grep -rlsE "class (WanImageToVideo|CreateVideo|SaveVideo)[(:]" "$d/comfy_extras" | head -3
  cat "$d/extra_model_paths.yaml" 2>/dev/null
done
cat ~/ai-video-agent/scripts/start_comfyui.sh
ps -axo pid=,command= | grep -E "[m]ain\.py|[b]ackend\.app|[s]tudio_web\.py"
df -h ~ | tail -1
```

## שלב 3: ComfyUI אחד לשני הפרויקטים
**איזה ComfyUI לבחור (נקרא לו A):**
- **ברירת המחדל:** `~/ComfyUI`. בו מנוע הדמויות (Qwen-Image-Edit 2511) כבר עבד בהצלחה, עם ציוני זהות 8/8/7.
- **מתי לבחור דווקא את `~/ai-video-agent/ComfyUI`:** רק אם `~/ComfyUI` חסר, או שאין בו python עם torch.
- רשום ביומן למה בחרת.

**לחבר את המודלים של B ל־A, בלי להעתיק ובלי להזיז:**
- B הוא ה־ComfyUI השני.
- צור או הרחב את `A/extra_model_paths.yaml`, וגבה אותו קודם אם הוא קיים:
```yaml
ai_video_agent:
    base_path: /Users/mymac/ai-video-agent/ComfyUI/
    checkpoints: models/checkpoints
    diffusion_models: |
        models/diffusion_models
        models/unet
    text_encoders: |
        models/text_encoders
        models/clip
    clip_vision: models/clip_vision
    vae: models/vae
    loras: models/loras
    upscale_models: models/upscale_models
    controlnet: models/controlnet
```
- הוסף רק תיקיות שקיימות ב־B.
- **מה לא לעשות:** לא למחוק כפילויות. דיווח על מקום שאפשר לחסוך, בלי למחוק, נכנס לסיכום הסופי.

**ai-video-agent צריך להשתמש ב־A:**
- `comfy_client.py` מדבר עם `127.0.0.1:8188`, אז כל ComfyUI שרץ שם ישרת אותו.
- ב־`scripts/start_comfyui.sh`, אחרי גיבוי, החלף את התיקייה וה־python לאלה של A.
- **את הדגלים לא משנים בשלב הזה.** הם נקבעים בשלב 4.

## שלב 4: דגלי הפעלה (בודקים, לא מנחשים)
**הסתירה:**
- ai-video-agent מפעיל עם `--force-fp16 --fp32-vae`.
- באולפן התגלה ש־`--force-fp16` גורם לכל תמונה של Qwen לצאת **שחורה**.
- ה־HANDOFF של ai-video-agent אומר ש־`--fp32-vae` הוא הדגל הקריטי.

**איך בודקים:**
1. עצור כל ComfyUI שרץ, אחרי שווידאת שהתור ריק. הפעל את A עם `--fp32-vae` **בלבד**:
```bash
cd <A> && <python של A> main.py --listen 127.0.0.1 --port 8188 --fp32-vae > /tmp/comfy-test.log 2>&1 &
until curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8188/system_stats | grep -q 200; do sleep 3; done
```
2. **בדיקה ב־ai-video-agent:**
   - הפעל את `studio_web.py` אם הוא לא רץ (§0 ב־HANDOFF).
   - הרץ את בדיקת ה־smoke של תמונה ושל דמות מ־§5 ב־HANDOFF, ואת `/api/health_check`.
   - כל פלט צריך לעבור את הבדיקה "לא שחור": ממוצע בהירות גדול מ־10.
3. **בדיקה באולפן:** תמונת דמות אחת עם Qwen. ראה שלב 7, סעיף "בדיקה קצרה".
4. **תוצאה:**
   - **אם שתי הבדיקות עוברות:** ב־`start_comfyui.sh` של ai-video-agent השאר רק `--fp32-vae`, בלי `--force-fp16`. גבה את הקובץ קודם.
   - **אם ai-video-agent יוצא שחור בלי `--force-fp16`:** אל תשנה את הסקריפט שלו. רשום את התוצאה, ודווח למשתמש שהשניים צריכים דגלים שונים ולכן ירוצו אחד בכל פעם. האולפן מפעיל את ComfyUI בעצמו ובלי `--force-fp16`.

## שלב 5: התקנת Wan 2.2 I2V A14B ל־A
```bash
cd "$S" && bash Install-Video.command --comfy <A> --yes
```
**מה הוא עושה:**
- מוריד 6 קבצים. קבצים שכבר קיימים בגודל הנכון לא יורדים שוב:
  - `Wan2.2-I2V-A14B-HighNoise-Q5_K_M.gguf` ו־`Wan2.2-I2V-A14B-LowNoise-Q5_K_M.gguf`, 10.79GB כל אחד, מ־QuantStack.
  - שני LoRA של lightx2v ל־4 צעדים, 1.23GB כל אחד.
  - `umt5-xxl-encoder-Q8_0.gguf`, 6.04GB.
  - `wan_2.1_vae.safetensors`, 0.25GB.
- **רישיון:** הכול Apache 2.0.
- **קוד יציאה 3:** ה־ComfyUI ישן מדי. אז:
  1. **אם A הוא git checkout בלי שינויים מקומיים:** רשום ביומן את ה־SHA הנוכחי. אחר כך `git -C <A> pull`, ואז `<python של A> -m pip install -r <A>/requirements.txt`, והפעל מחדש.
  2. **אם משהו נשבר:** `git -C <A> checkout <SHA הישן>`, ועצור.
  3. **אם A לא git checkout נקי:** עצור ושאל את המשתמש.
- **ההורדה ארוכה.** אפשר להמשיך בשלבים אחרים בזמן שהיא רצה. אם היא נקטעת, הרצה חוזרת ממשיכה מאיפה שהפסיקה.

## שלב 6: לחבר את האולפן ל־A
עצור את ComfyUI של הבדיקה, אחרי שהתור ריק. כך האולפן יפעיל את A בעצמו, ברקע. אחר כך:
```bash
URL=$(cat "$S/studio-data/.launch-url"); TOK=${URL##*token=}; H=(-H "x-studio-token: $TOK" -H "Origin: http://127.0.0.1:8765" -H "Content-Type: application/json")
B=http://127.0.0.1:8765
curl -s "${H[@]}" -X PATCH $B/api/settings -d '{"comfyui":{"dir":"<A>","python":"<python של A>","extra_args":["--fp32-vae"],"autostart":true}}'
curl -s "${H[@]}" -X POST $B/api/comfyui/start -d '{}'
until curl -s "${H[@]}" $B/api/comfyui/launcher | grep -q '"running": *true'; do sleep 5; done
curl -s "${H[@]}" -X POST $B/api/workflows/builtin/wan22_i2v_a14b -d '{}'
curl -s "${H[@]}" $B/api/workflows/builtin   # ב־wan22_i2v_a14b ‏status.ok צריך להיות true
```
- **אם האולפן לא רץ:** `open "$S/אולפן הפקה AI.app"`, וחכה עד שהקובץ `.launch-url` מתעדכן.
- **אם `status.ok` שווה false:** הרשימות `missing_nodes` ו־`missing_models` אומרות מה חסר. תקן לפי שלב 5.
- **אל תדפיס את הטוקן** ליומן או למשתמש.

## שלב 7: בדיקה מקצה לקצה באולפן
1. צור פרויקט: `POST /api/projects {"name":"בדיקת Wan"}`.
2. שלח לצ'אט שלו: `{"text":"תכנן קליפ של 5 שניות ב־16:9, שוט אחד: אישה צועדת בחוף בשקיעה"}`.
3. **בדיקה קצרה (Qwen):** מצא את ה־`workflow_id` של `qwen_edit_2511` ב־`/api/workflows/builtin`. אם הוא חסר, הוסף אותו ב־`POST /api/workflows/builtin/qwen_edit_2511`. אחר כך:
   - `POST /api/projects/{pid}/lookbook/generate {"engine":"comfyui","workflow_id":"<qwen>"}`
   - חכה שכל העבודות יסתיימו: `GET /api/jobs?project_id={pid}`.
   - ודא שהתמונות לא שחורות. האולפן בודק את זה בעצמו ונכשל אם הן שחורות.
4. אשר את הדמות ואת הפריים של S01: `PATCH /api/projects/{pid}/lookbook/{iid} {"approved":true}`.
5. רנדר: `POST /api/projects/{pid}/shots/S01/action {"action":"render","engine":"comfyui"}`, אחרי שהגדרת `workflow_id` של הפרויקט ל־Wan: `PATCH /api/projects/{pid} {"section":"workflow_id","value":"<wan>"}`.
6. **מדוד את זמן הרנדר.** בטייק שנוצר בדוק:
   - `settings.start_frame_used` קיים.
   - `qc.technical.status` שונה מ־`fail`.
   - הקובץ מתנגן.
7. **בזמן הרנדר בדוק זיכרון:** `memory_pressure | tail -1` ו־`sysctl vm.swapusage`. רשום את השיא.

## שלב 8 (רק אם שלבים 1–7 עברו): Wan 14B מקומי גם ב־ai-video-agent
**הפיצ'ר:** היום ai-video-agent מייצר וידאו ב־5B מקומי (איטי, 24fps) או ב־14B בפוד (בתשלום). המטרה היא להוסיף לו אפשרות בשם `local-14b`.
- **הגרף:** אותו גרף בדיוק כמו `$S/comfy-workflows/wan22_i2v_a14b_gguf.json`:
  - UnetLoaderGGUF ×2 ו־LoRA של lightx2v ×2.
  - ModelSamplingSD3 עם shift 5.
  - CLIPLoaderGGUF עם umt5 Q8.
  - wan_2.1_vae ו־WanImageToVideo.
  - KSamplerAdvanced: צעדים 0–2 ואז 2–4, עם cfg 1, euler/simple.
  - CreateVideo ב־**16fps**, ואז SaveVideo.
- **הקבצים שמשנים:** `scripts/generate_wan_video.py`, וב־`studio_web.py` / `studio_web.html` את הבורר "היכן לרנדר".
- **לפני העריכה:** גבה כל קובץ שאתה משנה.
- **מה לא משנים:** לא מוחקים ולא משנים את המסלולים הקיימים, 5B ו־pod.
- **אחרי השינוי:** אתחל את `studio_web.py`, כי שינוי בקובץ `.py` דורש אתחול. אחר כך הרץ קליפ בדיקה אחד מתמונה קיימת, ובדוק שהוא לא שחור ושהוא 16fps.

## שלב 9: סיכום למשתמש (בעברית, קצר ופשוט)
- **מה בוצע:**
  - איזה ComfyUI נבחר ולמה.
  - אילו דגלים נקבעו.
  - מה הותקן.
- **תוצאות הבדיקות:** זמן רנדר לשוט, שיא הזיכרון, ותמונות ושוט לדוגמה (הנתיבים שלהם).
- **מקום שאפשר לחסוך:** רשימת קבצים כפולים בין A ל־B, עם גודל לכל אחד. **לא למחוק:** רק להציע. מחיקה רק באישור.
- **מה נכשל, אם משהו נכשל:** מה בדיוק, ומה נעשה כדי לחזור אחורה.
- **איך המשתמש עובד מעכשיו:**
  - האולפן נפתח מהאפליקציה ב־Dock, ו־ComfyUI עולה לבד.
  - ai-video-agent נפתח כמו קודם.
  - לא להריץ את שניהם בבת אחת. הם חולקים את אותו ComfyUI, אז העבודות שלהם ממילא ירוצו אחת אחרי השנייה.
