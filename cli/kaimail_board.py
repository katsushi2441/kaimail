#!/usr/bin/env python3
"""Kurage AI Mail のボードを、AI（や人）がコマンドで読む・列と優先度を変える・振り分ける道具。

ボードの画面（Roundcube プラグイン kaimail）と同じ IMAP の印を読み書きするので、どちらで変えても同じになる。
  列: kb_todo（要対応）/ kb_wait（相手待ち）/ kb_done（完了）。印が無ければ、相手から届いたメールがあるやりとりは要対応、
      こちらから送っただけなら相手待ち。印は最後に相手から届いたメールで見るので、相手から新しく届くと要対応に戻る。
  優先度: kb_hi（急ぎ）/ kb_low（急がない）。無ければ通常。やりとりのどれか1通に付いていればそのやりとりの優先度。
この道具は判定をしない。列も優先度も、指示されたとおりに付けるだけ。

接続は環境変数 KAIMAIL_IMAP_HOST / KAIMAIL_IMAP_USER / KAIMAIL_IMAP_PASS（ポートは KAIMAIL_IMAP_PORT・既定 993）。
振り分けの決まりは --config の JSON（項目はプラグインの config.inc.php と同じ意味。見本は cli/kaimail.example.json）。

  python3 kaimail_board.py                               # ボードを文字で出す
  python3 kaimail_board.py --set 1203 --to wait          # uid を含むやりとりの列を変える（todo/wait/done/none）
  python3 kaimail_board.py --set 1203 1207 --prio low    # 優先度を変える（hi/normal/low）
  python3 kaimail_board.py --file 1203                   # 完了のやりとりを受信箱からフォルダへ振り分ける
  python3 kaimail_board.py --json                        # ボードを JSON で出す（AI が読む用）
MCP で AI につなぐときは、同じ中身の kaimail_mcp.py を使う。
"""
import argparse, datetime as dt, email, email.header, email.utils, imaplib, json, os, re, sys
from collections import defaultdict

STATES = {"kb_todo": "todo", "kb_wait": "wait", "kb_done": "done"}
NAMES = {"none": "未設定", "todo": "要対応", "wait": "相手待ち", "done": "完了"}
PRIO = {"hi": "急ぎ", "normal": "通常", "low": "急がない"}
RANK = {"hi": 0, "normal": 1, "low": 2}


def dh(v):
    out = []
    for b, cs in email.header.decode_header(v or ""):
        out.append(b.decode(cs or "utf-8", "replace") if isinstance(b, bytes) else b)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def addrs(*vals):
    """見出しからアドレスだけを取り出す。名前を戻す前に読む（戻した名前に [ ] や ( ) , があると、getaddresses が全員を捨てる）"""
    out = []
    for v in vals:
        if not v:
            continue
        v = str(v)
        got = [a for _, a in email.utils.getaddresses([v]) if "@" in a]
        out += got or re.findall(r"[^\s<>,;:\"'()\[\]]+@[^\s<>,;:\"'()\[\]]+", dh(v))
    return [a.lower() for a in out]


def ids(v):
    return re.findall(r"<([^<>\s]+)>", v or "")


def mutf7(s):
    """フォルダ名を IMAP の modified UTF-7 にする"""
    out, buf = [], []

    def flush():
        if buf:
            import base64
            b = base64.b64encode("".join(buf).encode("utf-16-be")).decode().rstrip("=").replace("/", ",")
            out.append("&" + b + "-"); buf.clear()
    for ch in s:
        if 0x20 <= ord(ch) <= 0x7e:
            flush(); out.append("&-" if ch == "&" else ch)
        else:
            buf.append(ch)
    flush()
    return "".join(out)


def connect_or_raise():
    try:
        h, u, p = (os.environ[k] for k in ("KAIMAIL_IMAP_HOST", "KAIMAIL_IMAP_USER", "KAIMAIL_IMAP_PASS"))
    except KeyError as e:
        raise ValueError(f"環境変数 {e.args[0]} がありません")
    M = imaplib.IMAP4_SSL(h, int(os.environ.get("KAIMAIL_IMAP_PORT", "993")))
    M.login(u, p)
    return M, u.lower()


def connect():
    try:
        return connect_or_raise()
    except ValueError as e:
        sys.exit(str(e))


def load(M, cfg, user):
    own = set(a.lower() for a in cfg.get("own_addresses") or [user]) | set(a.lower() for a in cfg.get("notify_addresses", []))
    notify_box = set(a.lower() for a in cfg.get("notify_addresses", []))
    M.select('"INBOX"', readonly=True)
    _, d = M.uid("SEARCH", None, "ALL")
    uids = d[0].split()
    msgs = []
    for i in range(0, len(uids), 200):
        chunk = b",".join(uids[i:i + 200])
        _, data = M.uid("FETCH", chunk, "(UID FLAGS INTERNALDATE BODY.PEEK[HEADER.FIELDS (FROM TO CC REPLY-TO SUBJECT DATE MESSAGE-ID IN-REPLY-TO REFERENCES)])")
        for part in data:
            if not isinstance(part, tuple):
                continue
            meta = part[0].decode()
            uid = re.search(r"UID (\d+)", meta).group(1)
            flags = {f.lower() for f in re.search(r"FLAGS \(([^)]*)\)", meta).group(1).split()}
            m = email.message_from_bytes(part[1])
            try:
                t = email.utils.parsedate_to_datetime(m["Date"]).astimezone()
            except Exception:
                t = dt.datetime.now().astimezone()
            fr = (addrs(m["From"]) or [""])[0]
            to = addrs(m["To"], m["Cc"])
            notify = fr in notify_box and (not to or set(to) <= own)
            ours = fr in own and not notify
            cp = [x for x in (addrs(m["Reply-To"]) if notify else []) + ([fr] if not ours else to) if x not in own]
            msgs.append(dict(uid=uid, mid=(ids(m["Message-ID"]) or [f"uid:{uid}"])[0], refs=ids(m["In-Reply-To"]) + ids(m["References"]),
                             ours=ours, cp=cp, to=to, fr=dh(m["From"]), subj=dh(m["Subject"]) or "(件名なし)", t=t, flags=flags))
    par = {}

    def f(x):
        par.setdefault(x, x)
        while par[x] != x:
            par[x] = par[par[x]]; x = par[x]
        return x
    for x in msgs:
        f(x["mid"])
        for r in x["refs"]:
            par[f(x["mid"])] = f(r)
    groups = defaultdict(list)
    for x in msgs:
        groups[f(x["mid"])].append(x)
    threads = []
    for xs in groups.values():
        xs.sort(key=lambda x: x["t"])
        inc = [x for x in xs if not x["ours"]]
        ref = inc[-1] if inc else xs[-1]
        state = next((v for k, v in STATES.items() if k in ref["flags"]), "todo" if inc else "wait")
        prio = "hi" if any("kb_hi" in x["flags"] for x in xs) else "low" if any("kb_low" in x["flags"] for x in xs) else "normal"
        threads.append(dict(xs=xs, ref=ref, state=state, prio=prio, uids=[x["uid"] for x in xs], last=xs[-1]))
    return threads


def folder_for(th, cfg):
    sup = {k.lower(): v for k, v in (cfg.get("supplier_folders") or {}).items()}
    cps = [c for x in th["xs"] for c in x["cp"]]
    for c in cps:
        d = c.split("@")[-1]
        if d in sup:
            return sup[d]
    text = " ".join(x["subj"] + " " + " ".join(x["cp"] + x["to"]) for x in th["xs"]).lower()
    for folder, words in (cfg.get("folder_rules") or {}).items():
        if any(w and w.lower() in text for w in words):
            return folder
    addr = {k.lower(): v for k, v in (cfg.get("address_folders") or {}).items()}
    for c in cps:
        if c.lower() in addr:
            return addr[c.lower()]
    return cfg.get("default_folder", "その他")


def find(threads, uid):
    for th in threads:
        if uid in th["uids"]:
            return th
    raise ValueError(f"受信箱に uid {uid} がありません")


def load_cfg(path):
    return json.load(open(path, encoding="utf-8")) if path else {}


def board_rows(threads, cfg):
    """ボードを行の一覧にする（列→優先度→日数の順）"""
    nudge = {"hi": 2, "low": 7, **(cfg.get("nudge_days") or {})}
    stale = int(cfg.get("stale_days", 3))
    now = dt.datetime.now().astimezone()
    rows = []
    for th in threads:
        d = (now - th["last"]["t"]).days
        rows.append(dict(state=th["state"], prio=th["prio"], uid=th["ref"]["uid"], days=d, who=th["ref"]["fr"], subject=th["ref"]["subj"],
                         count=len(th["uids"]), folder=folder_for(th, cfg),
                         nudge=th["state"] == "wait" and th["prio"] in nudge and d >= nudge[th["prio"]],
                         stale=th["state"] != "done" and th["prio"] == "normal" and d >= stale))
    rows.sort(key=lambda r: (list(NAMES).index(r["state"]), RANK[r["prio"]], -r["days"]))
    return rows


def board_text(rows):
    out = []
    for st in ("todo", "wait", "done"):   # 未設定の列は無い（印が無ければ要対応か相手待ちに出る）
        items = [r for r in rows if r["state"] == st]
        out.append(f"■ {NAMES[st]}（{len(items)}件）")
        for r in items:
            mark = "  ★督促どき" if r["nudge"] else ""
            out.append(f"  [{PRIO[r['prio']]}] uid {r['uid']}  {r['days']}日  {r['who'][:36]}  {r['subject'][:60]}  [{r['count']}通]{mark}")
    return "\n".join(out)


def set_marks(M, threads, uids, to=None, prio=None):
    """uid を含むやりとりの列・優先度を、指示どおりに付け替える。結果の文を返す"""
    if not to and not prio:
        raise ValueError("--to（todo/wait/done/none）か --prio（hi/normal/low）が要ります")
    if to and to not in NAMES:
        raise ValueError(f"列は {list(NAMES)} のどれか")
    if prio and prio not in PRIO:
        raise ValueError(f"優先度は {list(PRIO)} のどれか")
    M.select('"INBOX"')
    out = []
    for u in uids:
        th = find(threads, str(u)); us = ",".join(th["uids"])
        if to:
            M.uid("STORE", us, "-FLAGS.SILENT", "(kb_todo kb_wait kb_done)")
            if to != "none":
                M.uid("STORE", us, "+FLAGS.SILENT", f"(kb_{to})")
            out.append(f"{NAMES[th['state']]} → {NAMES[to]}: {th['ref']['subj'][:60]}（{len(th['uids'])}通）")
        if prio:
            M.uid("STORE", us, "-FLAGS.SILENT", "(kb_hi kb_low)")
            if prio != "normal":
                M.uid("STORE", us, "+FLAGS.SILENT", f"(kb_{prio})")
            out.append(f"優先度 {PRIO[th['prio']]} → {PRIO[prio]}: {th['ref']['subj'][:60]}")
    return out


def file_done(M, threads, uids, cfg):
    """完了のやりとりを受信箱からフォルダへ移す。完了でないものは動かさない。結果の文を返す"""
    M.select('"INBOX"')
    _, bx = M.list(); have = {x.decode().rsplit(' "." ', 1)[-1].strip('"') for x in bx}
    out = []
    for u in uids:
        th = find(threads, str(u))
        if th["state"] != "done":
            out.append(f"完了ではないので振り分けない（{NAMES[th['state']]}）: {th['ref']['subj'][:60]}"); continue
        folder = folder_for(th, cfg)
        box = "INBOX." + ".".join(mutf7(p) for p in folder.split("."))
        if box not in have:
            M.create(f'"{box}"'); M.subscribe(f'"{box}"'); have.add(box)
        us = ",".join(th["uids"])
        if M.uid("COPY", us, f'"{box}"')[0] != "OK":
            out.append("移せませんでした: " + th["ref"]["subj"][:60]); continue
        M.uid("STORE", us, "+FLAGS.SILENT", r"(\Deleted)"); M.uid("EXPUNGE", us)
        out.append(f"振り分けた → {folder}: {th['ref']['subj'][:60]}（{len(th['uids'])}通）")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", help="振り分けの決まりの JSON")
    ap.add_argument("--set", nargs="+", metavar="UID")
    ap.add_argument("--to", choices=list(NAMES))
    ap.add_argument("--prio", choices=list(PRIO))
    ap.add_argument("--file", nargs="+", metavar="UID")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    M, user = connect()
    threads = load(M, cfg, user)
    try:
        if a.set:
            print("\n".join(set_marks(M, threads, a.set, a.to, a.prio)))
        elif a.file:
            print("\n".join(file_done(M, threads, a.file, cfg)))
        else:
            rows = board_rows(threads, cfg)
            print(json.dumps(rows, ensure_ascii=False, indent=1) if a.json else board_text(rows))
    except ValueError as e:
        sys.exit(str(e))
    finally:
        M.logout()


if __name__ == "__main__":
    main()
