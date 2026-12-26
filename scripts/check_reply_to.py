"""compose_reply が Reply-To を見るかの試験（IMAP には繋がず fetch を差し替える）"""
import sys as _s, os as _o; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "..", "cli"))
import sys, email, importlib.util, os
from email.message import EmailMessage
here = os.path.dirname(os.path.abspath(__file__))
src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..", "cli", "kaimail_mail.py")
spec = importlib.util.spec_from_file_location("km", src); km = importlib.util.module_from_spec(spec); spec.loader.exec_module(km)
def mk(reply_to=None):
    m = EmailMessage(); m["From"] = "form@example.co.jp"; m["To"] = "info@example.co.jp"; m["Subject"] = "お問い合わせ"
    m["Message-ID"] = "<a1@example.co.jp>"; m["Date"] = "Sun, 27 Dec 2026 10:00:00 +0900"
    if reply_to: m["Reply-To"] = reply_to
    m.set_content("質問です"); return m
km.account = lambda s=None: {"user": "op@example.jp", "from_name": "", "host": "x", "port": 465}
ok = True
for rt, want in [("taro@example.net", "taro@example.net"), (None, "form@example.co.jp")]:
    km.fetch = lambda uid, folder=None, rt=rt: mk(rt)
    msg, _ = km.compose_reply("1", "お返事です")
    got = str(msg["To"]); r = want in got; ok &= r
    print(("OK " if r else "NG ") + f"Reply-To={rt} → To={got}")
    msg2, _ = km.compose_reply("1", "x", to="hanako@example.org")
    r2 = "hanako@example.org" in str(msg2["To"]); ok &= r2; print(("OK " if r2 else "NG ") + "to 指定が優先")
sys.exit(0 if ok else 1)
