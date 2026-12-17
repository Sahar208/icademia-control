# iCademiA Control – בנייה ופרסום אוטומטיים

כל שינוי בתיקיית `src/` (מכל מחשב, או ישירות באתר GitHub) מפעיל בנייה ב-Windows,
חתימה על העדכון ופרסום לענף `release`. מורים ותלמידים מושכים משם את העדכון בעצמם.

## הגדרה חד-פעמית
1. צור מאגר **ציבורי** ב-GitHub והעלה אליו את כל התוכן של התיקייה הזו (ענף `main`).
2. Settings → Actions → General → Workflow permissions → **Read and write permissions**.
3. Settings → Secrets and variables → Actions → New repository secret:
   שם `ICAD_SEED`, ערך = השדה `seed` מהקובץ `keys.json` שלך (64 תווים).
   (הקובץ ב-`%ProgramData%\iCademiaKeys\keys.json`. זה אותו מפתח שהאפליקציות הקיימות סומכות עליו.)
4. Actions → build-and-release → **Run workflow**. בסיום:
   * הענף `release` מכיל את `manifest.json` החתום.
   * ב-Artifacts: `iCademia_USB_package` – ההתקנה הראשונה (מורים/תלמידים/אדמין).
5. כתובת העדכון: `https://raw.githubusercontent.com/Sahar208/icademia-control/release`

## עדכון בפעם הבאה
משנים קובץ ב-`src/` → Commit → תוך ~10 דקות יש גרסה חדשה והמחשבים מתעדכנים לבד.

## אזהרת אנטי-וירוס (Defender) על קובץ ה-exe

קובץ שנבנה מ-Python עם PyInstaller, בלי חתימה דיגיטלית, כמעט תמיד מסומן כחשוד ע"י
Defender ואנטי-וירוסים אחרים. זה לא קשור לתוכן הקוד – זה דפוס זיהוי אוטומטי לפי "קובץ
לא מוכר, לא חתום, שמתקין את עצמו ונרשם להפעלה אוטומטית". הבנייה האוטומטית כבר כוללת
שני צעדים שמקטינים את זה:
* ביטול דחיסת UPX (`--noupx`) – דחיסה כזו מגבירה חשד.
* פרטי גרסה אמיתיים בתוך ה-exe (שם חברה, שם מוצר, תיאור) במקום קובץ "אנונימי".

### הפתרון המלא: חתימה דיגיטלית (מומלץ)
1. רוכשים תעודת **Code Signing Certificate** (לדוגמה SSL.com, Sectigo, DigiCert – OV בערך
   70-250$ לשנה).
2. ממירים את קובץ ה-`.pfx` ל-Base64: `certutil -encode cert.pfx cert_b64.txt` (Windows) או
   `base64 -w0 cert.pfx` (Linux/Mac).
3. ב-Settings → Secrets מוסיפים שני סודות: `SIGN_PFX_BASE64` (התוכן מהקובץ) ו-
   `SIGN_PFX_PASSWORD` (סיסמת ה-pfx).
4. זהו – הבנייה הבאה תחתום אוטומטית על שלושת ה-exe. בלי הסודות האלה, הבנייה ממשיכה כרגיל
   בלי חתימה (אין שבירה).

### פתרון מהיר וחינמי בינתיים: דיווח False Positive
מעלים את ה-exe בכתובת https://www.microsoft.com/en-us/wdsi/filesubmission ומסמנים
"I believe this file is clean". בדרך כלל נענה תוך יום-יומיים, ואז ה-Defender מפסיק
להתריע על הקובץ הספציפי הזה (לגרסה הבאה צריך לדווח שוב, עד שתהיה חתימה דיגיטלית קבועה).

### מה שלא עושים
לא מנסים "לעקוף" או "להסתיר" זיהוי אנטי-וירוס (למשל packers מיוחדים, הסוואת קוד) – אלה
טכניקות שמשמשות גם תוכנה זדונית, ומערכות האבטחה מזהות אותן כחשודות עוד יותר. הדרך
הנכונה היחידה להסרת האזהרה היא חתימה דיגיטלית ומוניטין, כמו בכל תוכנה מסחרית.

## אדמין רשת (ניהול רישיונות מכל מקום, גם ממק)
`docs/admin/` הוא ממשק ניהול בדפדפן, שמתפרסם ב-GitHub Pages:
`https://sahar208.github.io/icademia-control/admin/`

* כניסה עם טוקן GitHub וסיסמת ניהול. אין צורך ב-`keys.json` על המחשב.
* הנפקה, עדכון, השהיה, חידוש וביטול מפעילים את ה-workflow `issue-licenses` (`.github/workflows/licenses.yml`).
  הוא חותם עם הסוד `ICAD_SEED`, מסרב לחתום אם הסוד לא תואם למפתח שמובנה באפליקציות,
  כותב ל-`licenses.json` ול-`license_codes.json` בענף `release` ומשדר למורים ב-ntfy.
  הדפדפן בודק כל רישיון שחזר מול המפתח של האפליקציות לפני שהוא נשמר בתיק.
* תיק לכל בית ספר: פרטי קשר, רישיון נוכחי, מחשבים שנראו, היסטוריה והערות.
  התיקים נשמרים מוצפנים בסיסמת הניהול (PBKDF2 + AES-256-GCM) בענף `admin-data`.
  בלי הסיסמה אי אפשר לקרוא אותם, ואין דרך לשחזר אותה. הרישיונות עצמם לא תלויים בה.
* הטוקן: Fine-grained, רק על המאגר הזה, עם Contents: Read and write ו-Actions: Read and write.
* בנייה של גרסה חדשה שומרת את `licenses.json` ו-`license_codes.json`, ואם הונפק רישיון באמצע היא מתחילה מחדש כדי לא לדרוס אותו.
