# -*- coding: utf-8 -*-
"""בדיקת האייקון של TeacherApp.exe הבנוי, על Windows אמיתי: בקובץ, בחלון הפתוח ובקיצור הדרך בשולחן העבודה."""
import base64, ctypes, glob, io, os, subprocess, sys, time
from ctypes import wintypes
from PIL import Image, ImageGrab
sys.stdout.reconfigure(encoding="utf-8")
exe = os.path.abspath(sys.argv[1]); fails = []
u, g, sh = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.shell32
u.SendMessageW.restype = u.GetClassLongPtrW.restype = ctypes.c_void_p
u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
u.GetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
u.GetDC.restype = g.CreateCompatibleDC.restype = g.CreateCompatibleBitmap.restype = g.SelectObject.restype = ctypes.c_void_p
u.GetDC.argtypes = [wintypes.HWND]; g.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
g.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
g.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]; g.GetPixel.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
g.GetPixel.restype = wintypes.DWORD
u.DrawIconEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
sh.ExtractIconExW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p), wintypes.UINT]

def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else extra}", flush=True)
    if not ok: fails.append(name)
def shot(name, im):
    if os.environ.get("SHOTS_IN_LOG"):
        b = io.BytesIO(); im.save(b, "PNG"); print("SHOT", name, base64.b64encode(b.getvalue()).decode(), flush=True)
def picture(hicon, s=32):
    dc = u.GetDC(None); m = g.CreateCompatibleDC(dc); g.SelectObject(m, g.CreateCompatibleBitmap(dc, s, s))
    u.DrawIconEx(m, 0, 0, hicon, s, s, 0, None, 3)
    im = Image.new("RGB", (s, s))
    for y in range(s):
        for x in range(s):
            c = g.GetPixel(m, x, y); im.putpixel((x, y), (c & 255, c >> 8 & 255, c >> 16 & 255))
    return im
def is_logo(im):
    """טבעת בצבעי הלוגו למעלה ולמטה, ועיגול לבן בפנים."""
    w = im.width; top, bottom = im.getpixel((w // 2, 1)), im.getpixel((w // 2, w - 2)); inner = im.getpixel((w // 2, w // 4))
    return all(p[2] > p[0] + 80 for p in (top, bottom)) and min(inner) > 225

big = ctypes.c_void_p(); sh.ExtractIconExW(exe, 0, ctypes.byref(big), None, 1)
im = picture(big); shot("exe_icon", im); ck("exe icon is the logo", is_logo(im))

subprocess.Popen([exe])
hwnd, end = None, time.time() + 90
def find(h, _):
    global hwnd
    t = ctypes.create_unicode_buffer(200); u.GetWindowTextW(h, t, 200)
    if u.IsWindowVisible(h) and t.value.startswith("iCademiA Control v"): hwnd = h
    return True
cb = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(find)
while not hwnd and time.time() < end: u.EnumWindows(cb, 0); time.sleep(1)
ck("the built app opens", hwnd)
if hwnd:
    time.sleep(8)
    for name, kind, cls in (("title bar", 0, -34), ("taskbar", 1, -14)):
        h = u.SendMessageW(hwnd, 0x7F, kind, 0) or u.GetClassLongPtrW(hwnd, cls)
        im = picture(h, 32 if kind else 16); shot("window_" + name.replace(" ", "_"), im); ck(f"{name} icon is the logo", is_logo(im))
    shot("open", ImageGrab.grab())
    u.ShowWindow(hwnd, 6); time.sleep(2); shot("desktop", ImageGrab.grab())
    links = [p for d in (os.path.expanduser("~/Desktop"), r"C:\Users\Public\Desktop") for p in glob.glob(os.path.join(d, "iCademiA*.lnk"))]
    ck("desktop shortcut was created", links)
subprocess.run(["taskkill", "/f", "/im", "TeacherApp.exe"], capture_output=True)
print("failed:", fails); sys.exit(1 if fails else 0)
