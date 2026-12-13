# -*- coding: utf-8 -*-
"""publish.py <root_dir> – יוצר תיקיית release חתומה להעלאה לאחסון (או לשיתוף ברשת):
     manifest.json (חתום)  +  StudentAgent_<ver>.exe  +  TeacherApp_<ver>.exe  [+ licenses.json]"""
import datetime, glob, json, os, shutil, sys
import icad_core as core

HERE = os.path.dirname(os.path.abspath(__file__))
root = sys.argv[1]
cfg = json.load(open(os.path.join(HERE, "build_config.json"), encoding="utf-8"))
ver = str(cfg["version"])
keys = core.load_or_create_keys(os.environ.get("ICAD_KEYS_FILE") or core.keys_default_path())
seed = bytes.fromhex(keys["seed"])

rel = os.path.join(root, "05_Update_Release")
os.makedirs(rel, exist_ok=True)
files = {}
for role, src, base_name in (("student", os.path.join(root, "03_Student_Install", "StudentAgent.exe"), "StudentAgent"),
                             ("teacher", os.path.join(root, "01_Teacher_Station", "TeacherApp.exe"), "TeacherApp"),
                             ("admin", os.path.join(root, "02_Admin_Station", "AdminPanel.exe"), "AdminPanel")):
    if not os.path.exists(src):
        print("[PUBLISH] missing", src); sys.exit(1)
    name = "%s_%s.exe" % (base_name, ver)
    dst = os.path.join(rel, name)
    shutil.copy2(src, dst)
    files[role] = {"file": name, "sha256": core.file_sha256(dst), "size": os.path.getsize(dst)}

manifest = {"v": 1, "version": ver, "files": files, "issued": datetime.datetime.now().isoformat(timespec="seconds")}
open(os.path.join(rel, "manifest.json"), "w", encoding="utf-8").write(json.dumps(core.sign_blob(seed, manifest), ensure_ascii=False))

# רישיונות שהונפקו עד כה (אם האדמין על אותו מחשב) – כך שמורים שאין להם ענן עדיין יקבלו אותם
lic_added = 0
for dbp in glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "iCademiaAdmin", "schools_db_v27_4.json")):
    try:
        db = json.load(open(dbp, encoding="utf-8"))
        toks = {k: v["token"] for k, v in db.items() if isinstance(v, dict) and v.get("token")}
        if toks:
            open(os.path.join(rel, "licenses.json"), "w", encoding="utf-8").write(json.dumps({"v": 1, "licenses": toks}, ensure_ascii=False, indent=1))
            lic_added = len(toks)
    except Exception:
        pass
print("[PUBLISH] version %s -> %s  (licenses.json: %d)" % (ver, rel, lic_added))
for r, f in files.items():
    print("   %-8s %s  %.1f MB  sha256 %s..." % (r, f["file"], f["size"] / 1048576.0, f["sha256"][:12]))

# ---- פרסום אוטומטי ל-GitHub (ענף release) – כך המורים מקבלים את העדכון בלי שום פעולה ידנית
gh = core.load_github_cfg()
repo = str(cfg.get("github_repo") or gh.get("repo") or "").strip()
if repo:
    ok, msg = core.github_push_release(repo, rel, gh.get("token", ""))
    if ok:
        print("[GITHUB] published -> %s  (teachers will pick it up automatically within ~30 min)" % core.github_raw_url(repo))
    else:
        print("[GITHUB] !!! publish FAILED: %s" % msg)
        print("[GITHUB] Fix: open the Admin app -> 'GitHub' button, or put the release folder online manually.")
        sys.exit(2)
else:
    print("[GITHUB] no repo configured - upload the 05_Update_Release folder manually to your update host")
