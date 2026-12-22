# מיפוי האולפן וסוכן האתרים (דצמבר 2026)

## מה כבר קיים באולפן (מהקוד)
| יכולת | איפה | מצב |
|---|---|---|
| תור עבודות עמיד (שורד רענון והפעלה מחדש, חיבור מחדש לפי מזהה חיצוני) | `backend/jobs.py:1` | עובד, יש בדיקות |
| ComfyUI: Wan 2.2 I2V/T2V/Animate, Qwen-Image-Edit, Z-Image | `backend/comfy.py`, `comfy-workflows/*.json` | עובד במק |
| LTX-2.3 דרך ltx-2-mlx (q4) | `backend/ltx_adapter.py` | עובד במק |
| MiniMax H3 (וידאו עם סאונד) דרך MLX-Serve | `backend/h3_adapter.py` | בקוד, תלוי בהתקנה |
| תמונה אחת ← סרטון אנכי | `backend/photo_video.py` | נבדק בבדיקה מדומה |
| שיר ← קליפ (ניתוח קצב ומילים) | `backend/media.py:188`, `backend/lyrics.py` | יש בדיקות |
| הרבה קליפים ← הרגעים הטובים | `backend/moments.py` | יש בדיקות |
| עורך טיוטה, מיקס וייצוא MP4 | `backend/editor.py` | יש בדיקות |
| ייצוא ל־Premiere Pro (XML + קבצי מקור) | `backend/exports.py:163`, `:360` | בקוד; לא נפתח ב־Premiere |
| ייבוא מ־Turbo MLX (קריאה בלבד) | `backend/turbomlx.py` | עובד |
| קריינות, תמלול וכתוביות | `backend/speech.py`, `backend/whisper_run.py`, `backend/wordcaps.py` | בקוד |
| חדר סוכנים 2D ו־3D מתוך אירועי העבודה | `frontend/src/AgentRoom.tsx`, `frontend/src/StudioRoom3D.tsx`, `backend/activity.py` | קיים |
| OpenCode | — | אין חיבור בקוד (האפליקציה מותקנת במק) |

## המק (נמדד בחיבור למק)
- macOS 26.5.2, ‏64GB, כ־513GB פנויים.
- מותקנים: Wan2.2 I2V A14B Q5 (שני חלקים), Wan2.2 Animate Q5, ‏Qwen-Image-Edit 2511 Q6, ‏Z-Image Turbo, ‏Qwen-Image 2.1 Turbo, ‏LTX-2.3 MLX q4, ‏SkyReels-V2 1.3B, ‏Whisper, ‏MusicGen-small, ‏BlueTTS.
- אפליקציות: Premiere Pro 2026, ‏Ollama, ‏OpenCode, ‏Turbo MLX. ‏ComfyUI, ‏Ollama והאולפן רצו בזמן הבדיקה.

## LTX Desktop (מהתיעוד ב־GitHub, לא הותקן)
- מקומי ב־Mac: דורש macOS 26 ומעלה, Apple Silicon, ו־48GB ומעלה לכל העבודות. המק עומד בכל זה.
- דיסק: 100GB ומעלה, ועד 160GB עם LoRA.
- מודלים:
  - "LTX 2.5 Fast": ברירת המחדל, מודל distilled של 22B.
  - "LTX 2.3 Fast": הדור הקודם.
  - גרסאות ה־Pro זמינות רק דרך API.
- רישיונות:
  - האפליקציה: Apache-2.0.
  - המשקלים: LTX-2 Community License. סף ההכנסות המסחרי לא נבדק.
  - משקלי 2.5 מוגבלים ב־Hugging Face: צריך להתחבר ולאשר את הרישיון.

## סוכן האתרים: מה נבנה
- `backend/webgen.py`:
  - כל בקשה נשמרת בטבלה נפרדת, כך שמבנה מסמך הפרויקט לא משתנה.
  - המצבים: ממתין, נשלח, בתור, נוצר, דורש פעולה, נכשל, הושלם, בוטל.
  - סוגי התקלות נשמרים בנפרד: תקלה, מכסה, התחברות, חסימה, פסק זמן.
- **מניעת כפילות:**
  - בקשה פתוחה זהה מוחזרת במקום ליצור חדשה.
  - מזהה שונה מאותו ספק נדחה.
  - ייבוא חוזר מחזיר את אותו טייק.
- **פרטיות:**
  - לפני ששולחים תמונה לאתר, מוצגים היעד וברירת המחדל של החשיפה, ונדרש אישור.
- **ייבוא:**
  - מקבלים קובץ רק מתיקיית `studio-data/inbox` או מ־Downloads.
  - הקובץ נבדק שהוא מדיה אמיתית.
  - הוא נכנס כטייק חדש של אותו שוט, כשהטייקים הקודמים נשמרים.
  - לצדו נשמר `.source.json` עם הספק, המודל, הפרומפט, ההגדרות והזמנים.
  - הטייק נשלח לבקרת איכות.
- **מסך:** "קבצים" ← "🌐 יצירה באתרים חינמיים".
- **Claude Code:** הכישור `.claude/skills/web-generate/SKILL.md`.
- **בדיקה:** `tests/test_studio.py`, ‏`test_33_web_request_tracked_and_imported_as_take`, עם קליפ סינתטי ובלי שום שליחה החוצה.

## מה לא אומת
- ZSky:
  - לא היה חיבור MCP של ZSky בסשן.
  - הסביבה בענן חסומה ל־zsky.ai ול־huggingface.co, לכן גם המדיניות, המכסות וה־API לא נקראו מכאן.
- Hugging Face Space ‏LTX2.3-Studio: לא נבדק, מאותה סיבה.
- TAAFT, ‏Perchance, ‏Craiyon, ‏Raphael, ‏Dezgo, ‏FreeGen, ‏AnonRouter, ‏AGI Point, ‏AgeBridge, ‏VoiceStudio: לא נבדקו.
- השוואת מנועים (זמן, זיכרון, איכות) על שני התרחישים: לא נמדדה.
