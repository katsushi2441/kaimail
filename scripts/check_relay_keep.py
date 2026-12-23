#!/usr/bin/env python3
"""中継（cli/kaimail_relay.py）が Claude Code を起動したまま持つことを、本物の Claude Code で確かめる。

  <claude-agent-sdk と aiohttp が入った python> scripts/check_relay_keep.py

空いている番号で中継を立て、同じやりとりに3回頼む（1回目=起動あり・2回目=起動したまま・閉じたあとの3回目=--resume で起動し直し）。
それぞれの秒数と、Claude Code のプロセスが同じかどうか、3回目が1回目の話を覚えているかを出す。記録は一時フォルダに置き、メールサーバーへは写さない。
"""
import base64, hashlib, hmac, json, os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SECRET = "check-" + os.urandom(16).hex()
KEEP = 20


def free_port():
    for p in list(range(18300, 18500)):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    sys.exit("空きポートが無い")


def call(port, path, body=None):
    b = base64.urlsafe_b64encode(json.dumps({"u": "check", "e": time.time() + 600}).encode()).decode().rstrip("=")
    tok = b + "." + hmac.new(SECRET.encode(), b.encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def children(pid):
    out = subprocess.run(["pgrep", "-P", str(pid), "-a"], capture_output=True, text=True).stdout
    return sorted(int(l.split()[0]) for l in out.splitlines() if "claude" in l)


def ask(port, tid, text, relay_pid):
    t0 = time.time()
    r = call(port, "/api/send", {"text": text, **({"id": tid} if tid else {})})
    tid = r["id"]
    pids = []
    while True:
        e = call(port, f"/api/events?id={tid}&after=0")
        pids = children(relay_pid) or pids
        if not e["busy"] and any(x["kind"] in ("text", "error") and x["seq"] > 0 for x in e["events"][-1:]):
            break
        time.sleep(0.2)
    last = e["events"][-1]
    return tid, time.time() - t0, pids, f"{last['kind']}: {last.get('text', '')[:80]}"


def main():
    port, tmp = free_port(), tempfile.mkdtemp(prefix="kaimail_relay_check_")
    env = {k: v for k, v in os.environ.items() if not k.startswith("KAIMAIL_")}
    env.update(KAIMAIL_CHAT_SECRET=SECRET, KAIMAIL_CHAT_PORT=str(port), KAIMAIL_CHAT_USERS="check", KAIMAIL_CHAT_DIR=tmp,
               KAIMAIL_CHAT_KEEP=str(KEEP), KAIMAIL_CHAT_CWD=os.environ.get("KAIMAIL_CHAT_CWD", str(HERE)))
    srv = subprocess.Popen([sys.executable, str(HERE / "cli/kaimail_relay.py")], env=env, cwd=env["KAIMAIL_CHAT_CWD"])
    try:
        for _ in range(50):
            try:
                call(port, "/api/threads"); break
            except Exception:
                time.sleep(0.2)
        tid, s1, p1, a1 = ask(port, None, "合言葉は「くらげ七号」です。「はい」とだけ答えてください。", srv.pid)
        print(f"1回目（起動あり）        {s1:5.1f}秒  プロセス {p1}  {a1}")
        _, s2, p2, a2 = ask(port, tid, "もう一度「はい」とだけ答えてください。", srv.pid)
        print(f"2回目（起動したまま）    {s2:5.1f}秒  プロセス {p2}  {a2}")
        print(f"   同じプロセス: {p1 == p2 and bool(p1)}")
        time.sleep(KEEP + 4)
        print(f"{KEEP} 秒待ったあとのプロセス: {children(srv.pid)}（空なら閉じている）")
        _, s3, p3, a3 = ask(port, tid, "さっきの合言葉だけを答えてください。", srv.pid)
        print(f"3回目（起動し直し）      {s3:5.1f}秒  プロセス {p3}  {a3}")
        print(f"   話を覚えている: {'くらげ七号' in a3}")
    finally:
        srv.terminate(); srv.wait(10)


if __name__ == "__main__":
    main()
