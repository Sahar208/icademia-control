# -*- coding: utf-8 -*-
import ctypes, json, os, socket, subprocess, sys, tempfile, time, base64, io
from ctypes import wintypes as wt
sys.stdout.reconfigure(encoding="utf-8")
SRC=os.path.abspath(sys.argv[1]); sys.path.insert(0,SRC)
import icad_exam as X
U=ctypes.WinDLL("user32"); U.WindowFromPoint.argtypes=[wt.POINT]; U.WindowFromPoint.restype=wt.HWND; U.GetForegroundWindow.restype=wt.HWND
U.GetAncestor.argtypes=[wt.HWND,wt.UINT]; U.GetAncestor.restype=wt.HWND
U.SetProcessDPIAware()
env=dict(os.environ,PUBLIC=tempfile.mkdtemp())
def info(h):
    if not h: return None
    c=ctypes.create_unicode_buffer(100); U.GetClassNameW(wt.HWND(h),c,100); p=wt.DWORD(); U.GetWindowThreadProcessId(wt.HWND(h),ctypes.byref(p)); return c.value, "AGENT" if p.value==a.pid else p.value
def at(x,y): return info(U.GetAncestor(U.WindowFromPoint(wt.POINT(x,y)),2))
W,H=U.GetSystemMetrics(0),U.GetSystemMetrics(1)
def cloaked():
    out=[]
    def cb(h,l):
        i=info(h)
        r=wt.RECT(); U.GetWindowRect(wt.HWND(h),ctypes.byref(r))
        if i and i[1]=="AGENT" and r.right-r.left>=W:
            v=ctypes.c_int(); ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(h),14,ctypes.byref(v),4); out.append(v.value)
        return True
    U.EnumWindows(X.WNDENUMPROC(cb),0); return out
def rep(name):
    print("ROUTE",os.path.basename(SRC),name,"| fg",info(U.GetForegroundWindow()),"| center",at(W//2,H//2),"| start btn",at(20,H-10),"| tray",at(W-30,H-10),"| overlay cloaked",cloaked(),"| taskbar visible",bool(U.IsWindowVisible(U.FindWindowW("Shell_TrayWnd",None))),flush=True)
def shot(n):
    from PIL import ImageGrab
    b=io.BytesIO(); ImageGrab.grab().convert("RGB").resize((W*2//3,H*2//3)).save(b,"JPEG",quality=40); print("SHOT",os.path.basename(SRC)+"-"+n,base64.b64encode(b.getvalue()).decode(),flush=True)
def keys(*v):
    for k in v: U.keybd_event(k,0,1 if k in(0x5B,0x25,0x27) else 0,0); time.sleep(.03)
    for k in reversed(v): U.keybd_event(k,0,3 if k in(0x5B,0x25,0x27) else 2,0); time.sleep(.03)
def click(x,y,b=(2,4)): U.SetCursorPos(x,y); time.sleep(.1); U.mouse_event(b[0],0,0,0,0); time.sleep(.05); U.mouse_event(b[1],0,0,0,0)
def cmd(c):
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.sendto(json.dumps({"command":c,"cmd_id":c+str(time.time()),"ts":time.time()}).encode(),("127.0.0.1",44556))
print("win",sys.getwindowsversion(),W,H)
subprocess.Popen(["notepad"]); time.sleep(3)
a=subprocess.Popen([sys.executable,os.path.join(SRC,"student_agent.py")],env=env); time.sleep(8)
try:
    rep("unlocked"); cmd("LOCK"); time.sleep(3); rep("locked"); shot("locked")
    def watch(name,fn):
        fn()
        for t in (.3,.7,1.5,3): time.sleep(t); rep(f"{name} +{t}"); shot(f"{name}-{t}") if t in(.7,3) else None
    watch("click-taskbar",lambda:click(W-200,H-5))
    watch("taskview(gesture up)",lambda:keys(0x5B,0x09))
    click(20,H-10); time.sleep(1); rep("taskview then click start"); shot("tv-start"); keys(0x1B); keys(0x1B); time.sleep(1)
    watch("new desktop",lambda:keys(0x5B,0x11,0x44))
    click(20,H-10); time.sleep(1); rep("new desktop click start"); shot("nd-start"); keys(0x1B)
    watch("desktop left",lambda:keys(0x5B,0x11,0x25))
    watch("start menu",lambda:keys(0x5B))
    watch("winx",lambda:keys(0x5B,0x58))
    watch("alttab",lambda:keys(0x12,0x09))
    cmd("UNLOCK"); time.sleep(3); rep("after unlock"); shot("after")
finally: a.kill()
