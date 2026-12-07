#!/usr/bin/env python3
"""Kurage AI Mail — 「AI に頼む」のやりとりの記録を読む道具（プラグイン kaimail_chat・中継 kaimail_relay.py と同じデータ・標準ライブラリだけ）。

「AI に頼む」の画面でのやりとりは、1件ごとにメールサーバーの専用フォルダ（既定 kaimail-chat・購読しないのでフォルダ一覧には出ない）に、
1件を1通として残る。データベースは要らない。1件ごとに URL が付く（…?_task=mail&_action=plugin.kaimail_chat&_id=<番号>）。
その URL か番号を渡すと、別の AI のセッション（パソコンの Claude Code など）が、やりとりを読んで続きを引き取れる。

  export KAIMAIL_ENV_FILE=~/kaimail.env
  python3 kaimail_chat.py list                 # やりとりの一覧（新しい順）
  python3 kaimail_chat.py show <番号か URL>    # 1件を読む（--json で元のデータ）
  python3 kaimail_chat.py delete <番号か URL>  # メールサーバーの記録を消す
"""
import argparse, base64, email, email.header, email.utils, imaplib, json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kaimail_mail as K  # noqa: E402


def folder():
    return K.box_name(os.environ.get("KAIMAIL_CHAT_FOLDER", "kaimail-chat"))


def open_box(create=False):
    M = K.imap_open(K.account())
    box = folder()
    if M.select(f'"{box}"')[0] != "OK":
        if not create:
            M.logout()
            return None, box
        if M.create(f'"{box}"')[0] != "OK" or M.select(f'"{box}"')[0] != "OK":
            M.logout()
            raise ValueError(f"やりとりを置くフォルダを作れません: {box}")
    return M, box


def _rows(M):
    """フォルダの中の全部: [(uid, id)]。件名は「kaimail chat <id>」"""
    typ, d = M.uid("FETCH", "1:*", "(FLAGS BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
    out = []
    for item in d or []:
        if not isinstance(item, tuple):
            continue
        head = item[0].decode("ascii", "replace")
        m = re.search(r"UID (\d+)", head)
        subj = str(email.header.make_header(email.header.decode_header(email.message_from_bytes(item[1]).get("Subject") or ""))).strip()
        ms = re.fullmatch(r"kaimail chat (\S+)", subj)
        if m and ms and r"\deleted" not in head.lower():
            out.append((int(m.group(1)), ms.group(1)))
    return sorted(out)


def _get(M, uid):
    typ, d = M.uid("FETCH", str(uid), "(BODY.PEEK[TEXT])")
    for item in d or []:
        if isinstance(item, tuple):
            return json.loads(base64.b64decode(item[1]).decode("utf-8"))
    raise ValueError("読めません")


def save_thread(doc):
    """1件を保存する（同じ番号の前の版は消す）。中継が、返事が1つ終わるたびに呼ぶ"""
    M, box = open_box(create=True)
    try:
        old = [u for u, i in _rows(M) if i == doc["id"]]
        body = base64.encodebytes(json.dumps(doc, ensure_ascii=False).encode("utf-8")).decode("ascii")
        raw = (f"From: kaimail <kaimail@localhost>\r\nSubject: kaimail chat {doc['id']}\r\nDate: {email.utils.formatdate(localtime=True)}\r\n"
               f"Message-ID: {email.utils.make_msgid(domain='kaimail.local')}\r\nMIME-Version: 1.0\r\n"
               "Content-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n" + body.replace("\n", "\r\n")).encode("ascii")
        r = M.append(f'"{box}"', r"(\Seen)", imaplib.Time2Internaldate(time.time()), raw)
        if r[0] != "OK":
            raise ValueError(f"保存できませんでした: {r}")
        if old:
            ss = ",".join(map(str, old))
            M.uid("STORE", ss, "+FLAGS.SILENT", r"(\Deleted)"); M.uid("EXPUNGE", ss)
    finally:
        M.logout()


def threads():
    M, box = open_box()
    if M is None:
        return []
    try:
        return sorted((_get(M, u) for u, i in _rows(M)), key=lambda d: d.get("updated", 0), reverse=True)
    finally:
        M.logout()


def delete_thread(ref):
    """メールサーバーの記録を消す（中継のマシンに残る分は、中継のフォルダの <番号>.json を消す）"""
    tid = thread_id(ref)
    M, box = open_box()
    if M is None:
        return 0
    try:
        uids = [u for u, i in _rows(M) if i == tid]
        if uids:
            ss = ",".join(map(str, uids))
            M.uid("STORE", ss, "+FLAGS.SILENT", r"(\Deleted)"); M.uid("EXPUNGE", ss)
        return len(uids)
    finally:
        M.logout()


def thread_id(ref):
    """番号そのもの、または画面の URL（…&_id=<番号>）から番号を取り出す"""
    m = re.search(r"[?&]_id=([0-9a-f]{6,32})", ref or "")
    tid = m.group(1) if m else (ref or "").strip()
    if not re.fullmatch(r"[0-9a-f]{6,32}", tid):
        raise ValueError("やりとりの番号か、画面の URL（…&_id=<番号>）を渡してください")
    return tid


def get_thread(ref):
    tid = thread_id(ref)
    M, box = open_box()
    if M is None:
        raise ValueError("やりとりの記録がまだありません")
    try:
        for u, i in reversed(_rows(M)):
            if i == tid:
                return _get(M, u)
    finally:
        M.logout()
    raise ValueError(f"この番号のやりとりはありません: {tid}")


def _when(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else ""


def list_text(ts):
    if not ts:
        return "やりとりはまだありません"
    return "\n".join(f"{d['id']}  {_when(d.get('updated'))}  {d.get('title') or '（題なし）'}" for d in ts)


def thread_text(d):
    """AI や人が読むための文。道具の呼び出しは1行、結果は短く"""
    out = [f"# {d.get('title') or '（題なし）'}", f"番号: {d['id']}　始めた人: {d.get('user', '')}　最後: {_when(d.get('updated'))}"]
    if d.get("session_id"):
        out.append(f"Claude Code のセッション: {d['session_id']}（フォルダ {d.get('cwd', '')}）")
    out.append("")
    for e in d.get("events", []):
        k, when = e.get("kind"), time.strftime("%H:%M", time.localtime(e.get("t", 0)))
        if k == "user":
            mail = f"\n  （メール: {e['mail'].get('url', '')}）" if e.get("mail") else ""
            out.append(f"[{when}] 利用者: {e.get('text', '')}{mail}\n")
        elif k == "text":
            out.append(f"[{when}] AI: {e.get('text', '')}\n")
        elif k == "tool":
            out.append(f"[{when}]   道具 {e.get('name', '')} {e.get('input', '')}")
        elif k == "tool_result":
            out.append(f"[{when}]   結果{'（失敗）' if e.get('error') else ''} {e.get('text', '')}\n")
        elif k == "permission":
            out.append(f"[{when}]   確認: {e.get('name', '')} → {e.get('answer') or '答え待ち'}")
        elif k in ("error", "note"):
            out.append(f"[{when}] （{e.get('text', '')}）\n")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="「AI に頼む」のやりとりの記録を読む")
    ap.add_argument("--env-file", help="KEY=値 のファイル（接続の設定）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    s = sub.add_parser("show"); s.add_argument("ref"); s.add_argument("--json", action="store_true")
    s = sub.add_parser("delete"); s.add_argument("ref")
    a = ap.parse_args()
    K.load_env_file(a.env_file)
    try:
        if a.cmd == "list":
            print(list_text(threads()))
        elif a.cmd == "delete":
            print(f"消した: {delete_thread(a.ref)} 通")
        else:
            d = get_thread(a.ref)
            print(json.dumps(d, ensure_ascii=False, indent=1) if a.json else thread_text(d))
    except ValueError as e:
        sys.exit(f"失敗しました: {e}")


if __name__ == "__main__":
    main()
