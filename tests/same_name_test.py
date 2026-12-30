# -*- coding: utf-8 -*-
"""מחשבים ששמם ב-Windows זהה (PC_User) מקבלים שם נפרד וקבוע; שם רגיל לא משתנה. רץ ב-Windows וב-Linux."""
import os, sys, tempfile
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import icad_core as core
fails = []
def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else extra}", flush=True)
    if not ok: fails.append(name)

a, b = tempfile.mkdtemp(), tempfile.mkdtemp()
N = core.unique_computer_name
for n in ("comp235", "COMP102", "PC_User2"): ck(f"{n} is unchanged", N(n, a) == n)
real = core._smbios_uuid()
print("smbios uuid found:", bool(real), "| machine guid found:", bool(core._machine_guid()), "|", N("PC_User", a))
if os.name == "nt": ck("Windows gives a hardware or registry id", bool(real or core._machine_guid()))
ck("same computer, same name", N("PC_User", a) == N("PC_User", a) and N("PC_User", a).startswith("PC_User-"))

core._machine_guid = lambda: "cloned-guid"                      # דיסק משוכפל: המזהה של Windows זהה, החומרה שונה
core._smbios_uuid = lambda: "11" * 16; x = N("PC_User", a); x2 = N("PC_User", b)
core._smbios_uuid = lambda: "22" * 16; y = N("PC_User", a)
ck("cloned disks on two computers differ", x != y, (x, y)); ck("a reinstall keeps the name", x == x2, (x, x2))
core._smbios_uuid = lambda: ""
f, f2, g = N("PC_User", a), N("PC_User", a), N("PC_User", b)
ck("no hardware id: kept in a file", f == f2 and f != g, (f, f2, g))

def table(u): return bytes([0, 6, 0, 0, 0, 0]) + b"BIOS\0\0" + bytes([1, 27, 1, 0, 1, 2, 3, 4]) + u + bytes(3) + b"Maker\0\0" + bytes([127, 4, 0, 0, 0, 0])
u = bytes(range(16))
ck("uuid is read from the firmware table", core.parse_smbios_uuid(table(u)) == u.hex())
for bad in (bytes(16), b"\xff" * 16): ck("an unfilled uuid is ignored", core.parse_smbios_uuid(table(bad)) == "")
ck("a broken table is ignored", core.parse_smbios_uuid(b"\1\x1b") == "" and core.parse_smbios_uuid(b"") == "")
print("failed:", fails); sys.exit(bool(fails))
