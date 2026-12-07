#!/usr/bin/env python3
"""Kurage AI Mail — 手順書（プラグイン kaimail_playbook と同じデータを、AI や人がコマンドで読み書きする道具・標準ライブラリだけ）。

手順書は「AI への指示・決まり・確認事項」を1枚ずつにまとめたもの。1枚に次の4つを書く。
  1. どのメール、どの指示にあたるか（メールが無く、指示だけのときもある）
  2. やること と 確かめること（1行ずつ対にする）
  3. やったこと（1件ごとの記録。手順ごとに 済み・まだ・対象外 と、何を見て確かめたか）
  4. 止まるところ（人の確認が要る手順）
区分は 問合せ（inquiry）・注文（order）・出荷（ship）・その他（other）。

データはメールサーバーの専用フォルダ（既定 kaimail-playbook・購読しないのでフォルダ一覧には出ない）に、1件を1通として置く。
データベースは要らず、同じ受信箱に入る人と AI が同じものを見る。手順書を直すと、前の版は印（kp_old）を付けて残る。

この道具は、どの手順書に当たるかを判定しない。AI が一覧（1. の欄）を読んで選び、人に「この手順書で進めます」と示してから進める。
手順書そのものを書き換えられるのは、画面（Roundcube の「手順書」）と、このコマンドの import だけ（MCP には書き換えの道具を出さない）。

  export KAIMAIL_ENV_FILE=~/kaimail.env
  python3 kaimail_playbook.py list                                   # 手順書の一覧（区分・名前・どのメール／指示にあたるか）
  python3 kaimail_playbook.py show ship-notice                       # 1枚を読む
  python3 kaimail_playbook.py import playbooks.example/ship-notice.json [...]   # 手順書を入れる・直す（人が決めた内容を入れる）
  python3 kaimail_playbook.py export ship-notice > x.json
  python3 kaimail_playbook.py retire ship-notice                     # 使わなくする（版は残る）
  python3 kaimail_playbook.py check --playbook ship-notice --uid 1203 --step 1 --state done --note "受注番号と数量が一致"
  python3 kaimail_playbook.py check --playbook price-change --title "TB-9 の値下げ" --step 1 --state done   # メールが無い指示。返ってきた記録の番号を次から --record に
  python3 kaimail_playbook.py records [--all] [--json]               # やったことの記録（既定は「まだ」が残っているものだけ）
"""
import argparse, base64, email, email.header, email.utils, imaplib, json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kaimail_mail as K  # noqa: E402

CATS = {"inquiry": "問合せ", "order": "注文", "ship": "出荷", "other": "その他"}
STATES = {"todo": "まだ", "done": "済み", "na": "対象外"}
OLD = "kp_old"


def folder():
    return K.box_name(os.environ.get("KAIMAIL_PLAYBOOK_FOLDER", "kaimail-playbook"))


def open_box(create=False):
    M = K.imap_open(K.account())
    box = folder()
    if M.select(f'"{box}"')[0] != "OK":
        if not create:
            M.logout()
            return None, box
        if M.create(f'"{box}"')[0] != "OK" or M.select(f'"{box}"')[0] != "OK":
            M.logout()
            raise ValueError(f"手順書を置くフォルダを作れません: {box}")
    return M, box


def _subject(raw):
    return str(email.header.make_header(email.header.decode_header(raw or ""))).strip()


def _rows(M):
    """フォルダの中の全部: [(uid, kind, id, old)]。件名は「kaimail <kind> <id>」"""
    typ, d = M.uid("FETCH", "1:*", "(FLAGS BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
    out = []
    for item in d or []:
        if not isinstance(item, tuple):
            continue
        head = item[0].decode("ascii", "replace")
        m = re.search(r"UID (\d+)", head)
        subj = _subject(email.message_from_bytes(item[1]).get("Subject"))
        ms = re.fullmatch(r"kaimail (playbook|record) (\S+)", subj)
        if m and ms:
            out.append((int(m.group(1)), ms.group(1), ms.group(2), OLD in head.lower(), r"\deleted" in head.lower()))
    return [(u, k, i, old) for u, k, i, old, dele in sorted(out) if not dele]


def _get(M, uid):
    typ, d = M.uid("FETCH", str(uid), "(BODY.PEEK[TEXT])")
    for item in d or []:
        if isinstance(item, tuple):
            return json.loads(base64.b64decode(item[1]).decode("utf-8"))
    raise ValueError("読めません")


def _put(M, box, kind, doc):
    body = base64.encodebytes(json.dumps(doc, ensure_ascii=False).encode("utf-8")).decode("ascii")
    raw = (f"From: kaimail <kaimail@localhost>\r\nSubject: kaimail {kind} {doc['id']}\r\nDate: {email.utils.formatdate(localtime=True)}\r\n"
           f"Message-ID: {email.utils.make_msgid(domain='kaimail.local')}\r\nMIME-Version: 1.0\r\n"
           "Content-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n" + body.replace("\n", "\r\n")).encode("ascii")
    r = M.append(f'"{box}"', r"(\Seen)", imaplib.Time2Internaldate(time.time()), raw)
    if r[0] != "OK":
        raise ValueError(f"保存できませんでした: {r}")


def _drop(M, uids):
    if uids:
        ss = ",".join(map(str, uids))
        M.uid("STORE", ss, "+FLAGS.SILENT", r"(\Deleted)"); M.uid("EXPUNGE", ss)


def clean_playbook(d):
    """入ってきた手順書を、決まった形に整える（足りないもの・形の違うものは ValueError）"""
    if not isinstance(d, dict):
        raise ValueError("手順書は { … } の形です")
    pid = str(d.get("id") or "").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,39}", pid):
        raise ValueError("id は英小文字・数字・-・_ で2〜40字です")
    title = str(d.get("title") or "").strip()
    if not title or len(title) > 60:
        raise ValueError("title（手順書の名前）は1〜60字です")
    cat = d.get("category") if d.get("category") in CATS else "other"
    lines = lambda v: [str(x).strip()[:300] for x in (v if isinstance(v, list) else str(v or "").split("\n")) if str(x).strip()][:20]
    steps = []
    for i, s in enumerate(d.get("steps") or [], 1):
        if not isinstance(s, dict) or not str(s.get("do") or "").strip():
            continue
        steps.append({"n": len(steps) + 1, "do": str(s["do"]).strip()[:300], "check": str(s.get("check") or "").strip()[:300],
                      "when": str(s.get("when") or "").strip()[:100], "stop": bool(s.get("stop"))})
    if not steps or len(steps) > 30:
        raise ValueError("steps（やること）は1〜30行です")
    m = d.get("match") if isinstance(d.get("match"), dict) else {}
    return {"id": pid, "title": title, "category": cat,
            "match": {"mail": lines(m.get("mail")), "say": lines(m.get("say")), "not": lines(m.get("not")), "ask": lines(m.get("ask"))},
            "steps": steps, "stops": lines(d.get("stops")), "updated": time.strftime("%Y-%m-%d %H:%M"), "by": str(d.get("by") or "")[:60]}


def playbooks(M=None):
    """いまの手順書（古い版・使わなくしたものは除く）: {id: doc}"""
    own = M is None
    if own:
        M, _ = open_box()
        if M is None:
            return {}
    try:
        cur = {}
        for uid, kind, pid, old in _rows(M):
            if kind == "playbook" and not old:
                cur[pid] = uid   # 同じ id が複数あれば新しいほう
        return {pid: _get(M, uid) for pid, uid in cur.items()}
    finally:
        if own:
            M.logout()


def save_playbook(doc, by=""):
    doc = clean_playbook(doc)
    doc["by"] = by or doc["by"]
    M, box = open_box(create=True)
    try:
        prev = [u for u, k, i, old in _rows(M) if k == "playbook" and i == doc["id"] and not old]
        _put(M, box, "playbook", doc)
        if prev:
            M.uid("STORE", ",".join(map(str, prev)), "+FLAGS.SILENT", f"({OLD})")
    finally:
        M.logout()
    return doc


def retire_playbook(pid):
    M, box = open_box()
    if M is None:
        raise ValueError("手順書がありません")
    try:
        prev = [u for u, k, i, old in _rows(M) if k == "playbook" and i == pid and not old]
        if not prev:
            raise ValueError(f"手順書がありません: {pid}")
        M.uid("STORE", ",".join(map(str, prev)), "+FLAGS.SILENT", f"({OLD})")
    finally:
        M.logout()


def records(M=None, open_only=False):
    own = M is None
    if own:
        M, _ = open_box()
        if M is None:
            return []
    try:
        cur = {}
        for uid, kind, rid, old in _rows(M):
            if kind == "record":
                cur[rid] = uid
        out = [_get(M, uid) for uid in cur.values()]
    finally:
        if own:
            M.logout()
    out.sort(key=lambda r: r.get("updated", ""), reverse=True)
    return [r for r in out if not open_only or left(r)]


def left(rec):
    """まだ済んでいない手順の数"""
    return sum(1 for s in rec["steps"] if s["state"] == "todo")


def _mail_ids(uid, mbox):
    """記録をカードに結びつけるための Message-ID（そのメールと、返信でつながる元のメール）"""
    msg = K.fetch(uid, mbox)
    ids = re.findall(r"<[^<>\s]+>", " ".join(str(msg.get(h) or "") for h in ("Message-ID", "References", "In-Reply-To")))
    subj = str(msg.get("Subject") or "")
    return list(dict.fromkeys(ids))[:30], subj


def check(playbook=None, step=None, state="done", note="", uid=None, mbox=None, title=None, record=None):
    """やったことを1行付ける。記録が無ければ作る。返すのは記録（dict）"""
    if state not in STATES:
        raise ValueError("state は done（済み）・na（対象外）・todo（まだ）のどれかです")
    M, box = open_box(create=True)
    try:
        rows = _rows(M)
        recs = {}
        for u, k, i, old in rows:
            if k == "record":
                recs[i] = u
        rec = old_uid = None
        mids, subj = ([], "")
        if record:
            if record not in recs:
                raise ValueError(f"記録がありません: {record}")
            old_uid = recs[record]; rec = _get(M, old_uid)
        else:
            if not playbook:
                raise ValueError("playbook（手順書の id）か record（記録の番号）が要ります")
            if uid:
                mids, subj = _mail_ids(uid, mbox)
                for rid, u in recs.items():
                    r = _get(M, u)
                    if r["playbook"] == playbook and set(r.get("mids") or []) & set(mids):
                        rec, old_uid = r, u
                        break
            if rec is None:
                cur = {i: u for u, k, i, old in rows if k == "playbook" and not old}
                if playbook not in cur:
                    raise ValueError(f"手順書がありません: {playbook}")
                pb = _get(M, cur[playbook])
                if not uid and not (title or "").strip():
                    raise ValueError("メールが無い指示のときは title（何の件か）が要ります")
                rid = time.strftime("r%Y%m%d-%H%M%S")
                rec = {"id": rid, "playbook": pb["id"], "playbook_title": pb["title"], "category": pb["category"],
                       "title": (title or subj or "").strip()[:120], "uid": str(uid or ""), "mbox": mbox or ("INBOX" if uid else ""), "mids": mids,
                       "steps": [dict(s, state="todo", note="", at="") for s in pb["steps"]], "created": time.strftime("%Y-%m-%d %H:%M")}
        if step is not None:
            hit = [s for s in rec["steps"] if str(s["n"]) == str(step)]
            if not hit:
                raise ValueError(f"手順 {step} はありません（1〜{len(rec['steps'])}）")
            hit[0].update(state=state, note=str(note or "").strip()[:300], at=time.strftime("%Y-%m-%d %H:%M") if state != "todo" else "")
        rec["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _put(M, box, "record", rec)
        _drop(M, [old_uid] if old_uid else [])
    finally:
        M.logout()
    return rec


def playbook_text(pb):
    m = pb["match"]
    out = [f"■ 手順書: {pb['title']}（id {pb['id']}・{CATS[pb['category']]}）", "1. どのメール、どの指示にあたるか"]
    for label, key in (("メール", "mail"), ("指示", "say"), ("当たらないもの", "not"), ("聞くとき", "ask")):
        out += [f"   {label}: {x}" for x in m[key]]
    out.append("2. やること → 確かめること（★は止まるところ）")
    for s in pb["steps"]:
        out.append(f"   {s['n']}. {'★ ' if s['stop'] else ''}{s['do']}{'（' + s['when'] + '）' if s['when'] else ''}\n      → {s['check'] or '（確かめることの指定なし）'}")
    out.append("4. 止まるところ")
    out += [f"   - {x}" for x in pb["stops"]] or ["   （なし）"]
    return "\n".join(out)


def record_text(rec):
    out = [f"■ 記録 {rec['id']}: {rec['title']}（手順書: {rec['playbook_title']}・{'まだ ' + str(left(rec)) + ' 行' if left(rec) else '全部済み'}"
           + (f"・uid {rec['uid']}" if rec.get("uid") else "・メールなし") + "）"]
    for s in rec["steps"]:
        out.append(f"   {s['n']}. [{STATES[s['state']]}] {'★ ' if s['stop'] else ''}{s['do']}{'（' + s['when'] + '）' if s.get('when') else ''}" + (f" — {s['note']}" if s["note"] else "") + (f"（{s['at']}）" if s["at"] else ""))
    return "\n".join(out)


def list_text(pbs):
    if not pbs:
        return "手順書はまだありません（画面の「手順書」か、kaimail_playbook.py import で入れます）"
    out = []
    for cat, name in CATS.items():
        got = [p for p in pbs.values() if p["category"] == cat]
        if got:
            out.append(f"【{name}】")
        for p in sorted(got, key=lambda p: p["id"]):
            out.append(f"- {p['id']}: {p['title']}（{len(p['steps'])}行）")
            out += [f"    メール: {x}" for x in p["match"]["mail"]] + [f"    指示: {x}" for x in p["match"]["say"]] + [f"    当たらない: {x}" for x in p["match"]["not"]]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Kurage AI Mail の手順書（AI への指示・決まり・確認事項）を読む・入れる・やったことを記録する")
    ap.add_argument("--env-file", help="KEY=値 のファイル（接続の設定）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list", help="手順書の一覧"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("show", help="1枚を読む"); p.add_argument("id"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("import", help="手順書（JSON）を入れる・直す"); p.add_argument("files", nargs="+"); p.add_argument("--by", default="")
    p = sub.add_parser("export", help="1枚を JSON で出す"); p.add_argument("id")
    p = sub.add_parser("retire", help="使わなくする（版は残る）"); p.add_argument("id")
    p = sub.add_parser("check", help="やったことを1行付ける")
    p.add_argument("--playbook"); p.add_argument("--record"); p.add_argument("--uid"); p.add_argument("--folder"); p.add_argument("--title")
    p.add_argument("--step"); p.add_argument("--state", default="done", choices=list(STATES)); p.add_argument("--note", default="")
    p = sub.add_parser("records", help="やったことの記録"); p.add_argument("--all", action="store_true"); p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    K.load_env_file(a.env_file)
    try:
        if a.cmd == "list":
            pbs = playbooks()
            print(json.dumps(list(pbs.values()), ensure_ascii=False, indent=1) if a.json else list_text(pbs))
        elif a.cmd in ("show", "export"):
            pbs = playbooks()
            if a.id not in pbs:
                raise ValueError(f"手順書がありません: {a.id}")
            print(json.dumps(pbs[a.id], ensure_ascii=False, indent=1) if a.cmd == "export" or a.json else playbook_text(pbs[a.id]))
        elif a.cmd == "import":
            for f in a.files:
                d = save_playbook(json.load(open(f, encoding="utf-8")), a.by)
                print(f"入れました: {d['id']}（{d['title']}・{len(d['steps'])}行）")
        elif a.cmd == "retire":
            retire_playbook(a.id); print(f"使わなくしました: {a.id}")
        elif a.cmd == "check":
            print(record_text(check(a.playbook, a.step, a.state, a.note, a.uid, a.folder, a.title, a.record)))
        elif a.cmd == "records":
            rs = records(open_only=not a.all)
            print(json.dumps(rs, ensure_ascii=False, indent=1) if a.json else ("\n".join(record_text(r) for r in rs) or "記録はありません"))
    except Exception as e:
        sys.exit(f"失敗しました: {e}")


if __name__ == "__main__":
    main()
