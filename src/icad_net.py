# -*- coding: utf-8 -*-
"""לאיזו רשת מחשב שייך: הכלל היחיד שקובע אם תלמיד ומורה נמצאים באותו בית ספר.
בלי tkinter, כדי שאפשר יהיה לבדוק לבד."""

def is_phone_net(ip):
    """172.20.10.x הוא הטווח הקבוע של נקודה חמה באייפון."""
    return str(ip or "").startswith("172.20.10.")

def net_family(ip):
    """לאיזו רשת גדולה הכתובת שייכת. בבית ספר יש כמה טווחים קרובים (10.57.132 וגם 10.57.136), ולכן 10.x ו-172.x לפי שני החלקים הראשונים."""
    p = str(ip or "").split(".")
    if len(p) != 4 or not all(x.isdigit() for x in p) or p[0] == "127" or p[:2] == ["169", "254"]: return ""
    return ".".join(p[:2] if p[0] in ("10", "172") else p[:3])

HOME_10 = ("10.0", "10.1", "10.10", "10.100")      # טווחי 10 שנתבים ביתיים בארץ נותנים

def org_family(ip):
    """כמו net_family, אבל רק לטווח שמזהה ארגון (למשל 10.57). ‎192.168 ודומיו נמצאים בכל בית, ולכן לא מזהים כלום."""
    f = net_family(ip)
    return f if f.startswith("10.") and f not in HOME_10 else ""

def same_place(ip1, net1, ip2, net2):
    """האם שני מחשבים באותו בית ספר: יוצאים לאינטרנט מאותו מקום (מזהה מהממסר), או באותו טווח של הארגון."""
    if is_phone_net(ip1) or is_phone_net(ip2): return False
    return bool(net1 and net1 == net2) or bool(org_family(ip1) and org_family(ip1) == org_family(ip2))

# מותר גם כשהתלמיד לא בבית הספר: רק דברים שמשחררים את המחשב, ורישום לכיתה. כל השאר הוא שליטה, והיא רק בבית הספר
ANYWHERE = ("UNLOCK", "EXIT_EXAM", "STOP_TEACHER_BROADCAST", "CLEAR_HELP", "DISMISS_PAIRING", "ASSIGN_CLASS", "UNASSIGN_CLASS", "CLEAR_CLASSES",
            "SET_NAME", "PING_STUDENT", "OTA_UPDATE", "LICENSE_MARK", "LICENSE_UNMARK")
