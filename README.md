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
