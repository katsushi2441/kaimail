#!/usr/bin/env python3
"""Kurage AI Mail のメールを、AI（や人）がコマンドで読む・返信する・新しく送る・フォルダへ移す道具（標準ライブラリだけ）。

ボードの道具 kaimail_board.py と対で使う（読む → 下書きを人に見せる → 送る → ボードの列を変える → 振り分ける）。
送るコマンドは、--send を付けない限り送らない。付けないと、宛先・件名・本文の全文と「確認の合言葉」を出すだけ。
--send のときは、その合言葉（--confirm）が今の内容と合っているときだけ送る（人が見た下書きと違うものを送らないため）。

接続（環境変数。--env-file か KAIMAIL_ENV_FILE で、KEY=値 のファイルから読むこともできる）:
  受信箱:   KAIMAIL_IMAP_HOST / KAIMAIL_IMAP_USER / KAIMAIL_IMAP_PASS（KAIMAIL_IMAP_PORT 既定 993）
  送信:     KAIMAIL_SMTP_HOST（KAIMAIL_SMTP_PORT 既定 465・SSL）。差出人の表示名は KAIMAIL_FROM_NAME
  別の差出人で送るとき（--send-as 名前）:
            KAIMAIL_ACCOUNT_<名前>_USER / _PASS（_IMAP_HOST / _SMTP_HOST / _FROM_NAME は省略すると上と同じ）
フォルダは受信箱の下を「.」で区切って書く（例: 仕入先.例の商事）。受信箱そのものは INBOX。

  python3 kaimail_mail.py read --uid 1203 [--folder 仕入先.例の商事] [--save-dir 添付の保存先]
  python3 kaimail_mail.py search 例の商事 見積 [--folder 仕入先] [--body] [--limit 30]
  python3 kaimail_mail.py reply --uid 1203 --body 下書き.txt [--to a@example.jp] [--cc b@example.jp] [--subject ...] [--attach 見積書.pdf]
  python3 kaimail_mail.py reply --uid 1203 --body 下書き.txt --send --confirm <合言葉>
  python3 kaimail_mail.py new --to a@example.jp --subject 件名 --body 下書き.txt [--send --confirm <合言葉>]
  python3 kaimail_mail.py move --uid 1203 1207 --to 仕入先.例の商事 [--from INBOX]
MCP で AI につなぐときは、同じ中身の kaimail_mcp.py を使う。
"""
import argparse, email, email.policy, email.utils, hashlib, html, imaplib, os, re, smtplib, sys, time
from email import encoders
from email.header import Header
from email.headerregistry import HeaderRegistry, UnstructuredHeader
from email.message import EmailMessage
from email.mime.base import MIMEBase
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kaimail_board import mutf7  # noqa: E402

class _MsgIdListHeader(UnstructuredHeader):
    """In-Reply-To / References。Message-ID は ASCII なので、空白で折り返すだけにする。
    既定のままだと 78字を超える Message-ID（Outlook など）が =?utf-8?q?…?= に変換され、
    相手のメールソフトでやりとりがつながらない（2026-12-14 ルボウ様あての返信で発生）"""
    def fold(self, *, policy):
        cur, lines = f"{self.name}:", []
        for w in str(self).split():
            if len(cur) + 1 + len(w) > 78 and cur != f"{self.name}:":
                lines.append(cur); cur = " " + w
            else:
                cur += " " + w
        lines.append(cur)
        return policy.linesep.join(lines) + policy.linesep


_REG = HeaderRegistry()
_REG.map_to_type("in-reply-to", _MsgIdListHeader)
_REG.map_to_type("references", _MsgIdListHeader)
POLICY = email.policy.default.clone(refold_source="none", header_factory=_REG)
TYPES = {".pdf": ("application", "pdf"), ".xls": ("application", "vnd.ms-excel"),
         ".xlsx": ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet"), ".csv": ("text", "csv"),
         ".png": ("image", "png"), ".jpg": ("image", "jpeg"), ".jpeg": ("image", "jpeg"), ".txt": ("text", "plain"), ".zip": ("application", "zip")}


def load_env_file(path=None):
    """KEY=値 のファイルを環境変数に読む（すでにある変数は変えない）"""
    path = path or os.environ.get("KAIMAIL_ENV_FILE")
    if not path:
        return
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def account(name=None):
    """接続先。name が無ければ受信箱のアカウント、あれば KAIMAIL_ACCOUNT_<name>_* のアカウント"""
    e = os.environ
    base = dict(user=e.get("KAIMAIL_IMAP_USER"), pw=e.get("KAIMAIL_IMAP_PASS"), imap=e.get("KAIMAIL_IMAP_HOST"),
                smtp=e.get("KAIMAIL_SMTP_HOST"), from_name=e.get("KAIMAIL_FROM_NAME", ""))
    if name:
        p = f"KAIMAIL_ACCOUNT_{name}_"
        if not e.get(p + "USER") or not e.get(p + "PASS"):
            raise ValueError(f"環境変数 {p}USER / {p}PASS がありません")
        base = dict(user=e[p + "USER"], pw=e[p + "PASS"], imap=e.get(p + "IMAP_HOST") or base["imap"],
                    smtp=e.get(p + "SMTP_HOST") or base["smtp"], from_name=e.get(p + "FROM_NAME", base["from_name"]))
    for k, var in (("user", "KAIMAIL_IMAP_USER"), ("pw", "KAIMAIL_IMAP_PASS"), ("imap", "KAIMAIL_IMAP_HOST")):
        if not base[k]:
            raise ValueError(f"環境変数 {var} がありません")
    return base


def imap_open(acc):
    M = imaplib.IMAP4_SSL(acc["imap"], int(os.environ.get("KAIMAIL_IMAP_PORT", "993")))
    M.login(acc["user"], acc["pw"])
    return M


def box_name(folder):
    if not folder or folder in ("INBOX", "受信箱"):
        return "INBOX"
    return "INBOX." + ".".join(mutf7(p) for p in folder.split("."))


def fetch(uid, folder=None, acc=None):
    """1通を読む（読むだけ。既読の印も付けない）"""
    if not re.fullmatch(r"\d+", str(uid)):
        raise ValueError("uid は数字です")
    M = imap_open(acc or account())
    try:
        if M.select(f'"{box_name(folder)}"', readonly=True)[0] != "OK":
            raise ValueError(f"フォルダがありません: {folder}")
        typ, data = M.uid("FETCH", str(uid), "(BODY.PEEK[])")
    finally:
        M.logout()
    if typ != "OK" or not data or data[0] is None:
        raise ValueError(f"uid {uid} が見つかりません（フォルダ: {folder or 'INBOX'}）")
    return email.message_from_bytes(data[0][1], policy=email.policy.default)


def body_text(msg):
    body = msg.get_body(preferencelist=("plain", "html"))
    if body is None:
        return ""
    t = body.get_content()
    if body.get_content_type() == "text/html":
        t = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", t)))
    return t.strip()


def read_text(uid, folder=None, save_dir=None):
    """1通の見出し・本文・添付の名前を文字で返す。save_dir があれば添付を保存する"""
    msg = fetch(uid, folder)
    out = [f"{h}: {msg[h]}" for h in ("Date", "From", "To", "Cc", "Reply-To", "Subject", "Message-ID") if msg[h]]
    out += ["", body_text(msg)]
    for part in msg.iter_attachments():
        fn = os.path.basename(part.get_filename() or "noname") or "noname"
        line = f"\n[添付] {fn} ({part.get_content_type()})"
        if save_dir:
            d = Path(save_dir); d.mkdir(parents=True, exist_ok=True)
            (d / fn).write_bytes(part.get_payload(decode=True) or b"")
            line += f" → {d / fn}"
        out.append(line)
    return "\n".join(out)


def _unmutf7(s):
    """IMAP の modified UTF-7 のフォルダ名を戻す"""
    import base64
    return re.sub(r"&([^-]*)-", lambda m: "&" if not m.group(1) else
                  base64.b64decode(m.group(1).replace(",", "/") + "=" * (-len(m.group(1)) % 4)).decode("utf-16-be"), s)


def _hdr(v):
    from email.header import decode_header, make_header
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return v or ""


def search(words, folder=None, body=False, limit=30):
    """受信箱のアカウントの、受信箱とその下のフォルダから、言葉を含むメールを探す（読むだけ・既読も付けない）。
    ほかのアカウント（送信だけに使う send_as の差出人など）は見ない。送った控えは、受信箱へ写してあればここで見つかる。
    既定はフォルダ名・件名・差出人・宛先・Cc から探す（見出しを手元で読んで照らす。名前の表示もアドレスも当たる）。
    body=True で本文も探す（サーバーで探すので遅い）。言葉が複数なら全部を含むもの。大文字・小文字は区別しない。
    返すのは新しい順に「日付・フォルダ・uid・差出人・宛先・件名」。フォルダはそのまま kaimail_read の folder に渡せる。
    ゴミ箱・迷惑メールと、kaimail が自分で使うフォルダ（kaimail-*）は、folder で名指ししたときだけ探す。"""
    words = [str(w).strip() for w in (words or []) if str(w).strip()]
    if not words:
        raise ValueError("探す言葉がありません")
    limit = max(1, min(int(limit or 30), 200))
    low = [w.casefold() for w in words]
    M = imap_open(account())
    try:
        boxes = []
        for x in M.list()[1]:
            line = x.decode()
            raw = line.rsplit(' "." ', 1)[-1].strip().strip('"')
            if raw != "INBOX" and not raw.startswith("INBOX."):
                continue
            name = "INBOX" if raw == "INBOX" else _unmutf7(raw[len("INBOX."):])
            if folder and name != folder and not name.startswith(folder + "."):
                continue
            # ゴミ箱は10万通を超えて1回1分かかるので、名指ししたときだけ
            if folder != name and (re.search(r"\\(Trash|Junk)\b", line) or name.split(".")[0].lower() in ("trash", "junk", "spam")
                                   or name.startswith("kaimail-")):
                continue
            boxes.append((raw, name))
        if not boxes:
            raise ValueError(f"フォルダがありません: {folder}")
        hits = []
        for raw, name in boxes:
            sel = M.select(f'"{raw}"', readonly=True)
            if sel[0] != "OK" or sel[1][0] in (b"0", None):
                continue
            server = None
            if body:  # 本文はサーバーで探す（言葉ごと）。見出しとフォルダ名は下で手元で照らす
                server = []
                for w in words:
                    M.literal = w.encode()
                    typ, d = M.uid("SEARCH", "CHARSET", "UTF-8", "TEXT")
                    server.append(set((d[0] or b"").split()) if typ == "OK" else set())
            typ, d = M.uid("FETCH", "1:*", "(UID BODY.PEEK[HEADER.FIELDS (DATE FROM TO CC SUBJECT)])")
            if typ != "OK":
                continue
            for part in d:
                if not isinstance(part, tuple):
                    continue
                m = re.search(rb"UID (\d+)", part[0])
                if not m:
                    continue
                uid = m.group(1)
                h = email.message_from_bytes(part[1])
                frm, to, cc, subj = (_hdr(h.get(k)) for k in ("From", "To", "Cc", "Subject"))
                hay = " ".join((name, frm, to, cc, subj)).casefold()
                if not all(w in hay or (server and uid in server[i]) for i, w in enumerate(low)):
                    continue
                try:
                    ts = email.utils.parsedate_to_datetime(h.get("Date")).timestamp()
                    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
                except Exception:
                    ts, when = 0, (h.get("Date") or "")
                hits.append((ts, when, name, uid.decode(), frm, to, subj))
    finally:
        M.logout()
    hits.sort(reverse=True)
    how = "フォルダ名・件名・差出人・宛先・Cc" + ("・本文" if body else "")
    if not hits:
        return f"見つかりませんでした: {' '.join(words)}（{how}で探した）"
    out = [f"{len(hits)} 通（新しい順・{how}で探した）" + (f"。先頭の {limit} 通だけ出す" if len(hits) > limit else "")]
    for _, when, name, uid, frm, to, subj in hits[:limit]:
        out.append(f"{when}  フォルダ={name}  uid={uid}\n  差出人: {frm}\n  宛先: {to}\n  件名: {subj}")
    return "\n".join(out)


def attach(msg, path):
    """添付を、どのメールソフトでもファイル名が化けない形で付ける（name= と filename= の両方に RFC 2047 の1行で書く）"""
    fp = Path(path)
    if not fp.is_file():
        raise ValueError(f"添付するファイルがありません: {path}")
    main, sub = TYPES.get(fp.suffix.lower(), ("application", "octet-stream"))
    if not msg.is_multipart():
        msg.make_mixed()
    p = MIMEBase(main, sub)
    p.set_payload(fp.read_bytes())
    encoders.encode_base64(p)
    name = fp.name if fp.name.isascii() else Header(fp.name, "utf-8").encode(maxlinelen=10000)
    p.set_param("name", name)
    p.add_header("Content-Disposition", "attachment", filename=name)
    msg.attach(p)


def _base(acc, subject, to, cc, body, files):
    for a in list(to) + list(cc):
        if "@" not in a or re.search(r"[\r\n]", a):
            raise ValueError(f"宛先の形が正しくありません: {a}")
    if not to:
        raise ValueError("宛先がありません")
    if not body.strip():
        raise ValueError("本文が空です")
    msg = EmailMessage(policy=POLICY)
    msg["Subject"] = re.sub(r"[\r\n]+", " ", subject)
    msg["From"] = email.utils.formataddr((acc["from_name"], acc["user"])) if acc["from_name"] else acc["user"]
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid(domain=acc["user"].split("@")[1])
    msg.set_content(body.rstrip() + "\n")
    for f in files:
        attach(msg, f)
    return msg


def compose_new(to, subject, body, cc=(), send_as=None, files=()):
    acc = account(send_as)
    return _base(acc, subject, list(to), list(cc), body, files), acc


# 引用に入れない行: 通販の通知メールの末尾にある当社の管理画面の URL（「管理画面で返信: https://…/admin.php?a=inquiry&id=…」）。
# お客様への返信で引用すると、管理画面の場所を相手に見せてしまう（2026-12-16 氣工社 加藤様あてで送ってしまい叱責）
QUOTE_DROP = re.compile(r"管理画面|admin\.php|/admin/|/wp-admin|_task=|kcrmagent", re.I)


def compose_reply(uid, body, folder=None, to=None, cc=(), subject=None, send_as=None, files=(), quote=None):
    """返信を組み立てる。to を指定しなければ元の差出人（Reply-To があればそちら）あてで、元の Cc も引き継ぐ（自分は除く）。
    quote は元の本文を引用するか。指定しなければ、元の差出人に返すときだけ引用する（宛先を変えたときは引用しない）"""
    orig = fetch(uid, folder)
    acc = account(send_as)
    osubj = str(orig["subject"] or "").strip()
    cc_all = [] if to else [email.utils.formataddr((n, a)) if n else a for n, a in email.utils.getaddresses([str(orig.get("cc", ""))])
                            if a and a.lower() != acc["user"].lower()]
    for x in cc:
        if x.lower() not in {c.lower() for c in cc_all}:
            cc_all.append(x)
    text = body.rstrip() + "\n"
    if (quote if quote is not None else not to):
        ob = orig.get_body(preferencelist=("plain",))
        if ob is not None:
            lines = [l for l in ob.get_content().rstrip().splitlines() if not QUOTE_DROP.search(l)]
            text += f"\n\n{orig['date']}, {orig['from']} wrote:\n" + "\n".join("> " + l for l in lines) + "\n"
    # 元のメールに Reply-To があれば、そちらへ返す（問い合わせフォームの通知などは From がフォームの仕組みで、Reply-To が問い合わせの主）
    reply_to = str(orig.get("reply-to") or "").strip()
    msg = _base(acc, subject or (osubj if osubj.lower().startswith("re:") else "Re: " + osubj), [to] if to else [reply_to or str(orig["from"])], cc_all, text, files)
    # Message-ID が折り返して届く（「Message-ID:  <…>」で改行と空白が前に付く）ことがある。そのまま入れると
    # In-Reply-To が =?utf-8?q?…?= に変換され、相手のメールソフトでやりとりがつながらない（2026-12-14 ルボウ様あて）
    mids = re.findall(r"<[^<>\s]+>", str(orig["message-id"] or ""))
    if mids:
        mid = mids[0]
        refs = re.findall(r"<[^<>\s]+>", str(orig.get("references", "")))
        msg["In-Reply-To"] = mid
        msg["References"] = " ".join([r for r in refs if r != mid] + [mid])
    return msg, acc


def draft_text(msg):
    """人に見せる下書き（差出人・宛先・件名・添付・本文の全文）"""
    names = [p.get_filename() for p in msg.iter_attachments()]
    body = msg.get_body(preferencelist=("plain",))
    head = [f"From: {msg['From']}", f"To: {msg['To']}", f"Cc: {msg.get('Cc') or '（なし）'}", f"Subject: {msg['Subject']}",
            f"添付: {', '.join(str(email.header.make_header(email.header.decode_header(n))) for n in names) if names else '（なし）'}"]
    return "\n".join(head) + "\n-----\n" + (body.get_content() if body is not None else "")


def confirm_token(msg):
    """下書きの合言葉。宛先・件名・本文・添付のどれかが変われば変わる（日付と Message-ID では変わらない）"""
    h = hashlib.sha256()
    for k in ("From", "To", "Cc", "Subject", "In-Reply-To"):
        h.update((k + ":" + str(msg.get(k) or "") + "\n").encode())
    body = msg.get_body(preferencelist=("plain",))
    h.update((body.get_content() if body is not None else "").encode())
    for p in msg.iter_attachments():
        h.update(hashlib.sha256(p.get_payload(decode=True) or b"").digest()); h.update(str(p.get_filename()).encode())
    return h.hexdigest()[:10]


def send(msg, acc, confirm):
    """送って、送信済みフォルダに控えを入れる。confirm が下書きの合言葉と違えば送らない"""
    if confirm != confirm_token(msg):
        raise ValueError("確認の合言葉が、いまの下書きと合いません。下書きを出し直して、人に見せてから送ってください")
    if not acc["smtp"]:
        raise ValueError("環境変数 KAIMAIL_SMTP_HOST がありません")
    with smtplib.SMTP_SSL(acc["smtp"], int(os.environ.get("KAIMAIL_SMTP_PORT", "465")), timeout=60) as s:
        s.login(acc["user"], acc["pw"])
        refused = s.send_message(msg)
    out = [f"送りました: {msg['To']}" + (f"（届かなかった宛先: {refused}）" if refused else "")]
    try:
        M = imap_open(acc)
        names = [b.decode().split(' "/" ')[-1].split(' "." ')[-1].strip('"') for b in M.list()[1]]
        sent = next((n for n in names if n.lower() in ("sent", "inbox.sent", "sent items", "sent messages")), None) \
            or next((n for n in names if "sent" in n.lower()), None)
        if sent is None:
            sent = "Sent"; M.create(sent)
        r = M.append(f'"{sent}"', r"(\Seen)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
        out.append(f"送信済みフォルダ（{sent}）に控え: {r[0]}")
        M.logout()
    except Exception as ex:  # 送信は済んでいるので、控えの失敗は知らせるだけ
        out.append(f"送信は済みましたが、送信済みフォルダに控えを入れられませんでした: {ex}")
    return "\n".join(out)


def move(uids, to, src=None):
    """メールを、指示されたフォルダへ移す（判定はしない）。行き先のフォルダが無ければ移さない"""
    if not uids or not all(re.fullmatch(r"\d+", str(u)) for u in uids):
        raise ValueError("uid は数字です")
    M = imap_open(account())
    try:
        box = box_name(to)
        have = {x.decode().rsplit(' "." ', 1)[-1].strip('"') for x in M.list()[1]}
        if box not in have:
            raise ValueError(f"フォルダがありません: {to}")
        if M.select(f'"{box_name(src)}"')[0] != "OK":
            raise ValueError(f"フォルダがありません: {src}")
        ss = ",".join(str(u) for u in uids)
        r = M.uid("COPY", ss, f'"{box}"')
        if r[0] != "OK":
            raise ValueError(f"移せませんでした: {r}")
        M.uid("STORE", ss, "+FLAGS.SILENT", r"(\Deleted)"); M.uid("EXPUNGE", ss)
    finally:
        M.logout()
    return f"移しました: {list(map(str, uids))} → {to}"


def _finish(msg, acc, a):
    tok = confirm_token(msg)
    if not a.send:
        print(draft_text(msg)); print(f"-----\n（まだ送っていません。この内容で送るときは --send --confirm {tok} を付ける）")
        return
    print(send(msg, acc, a.confirm or ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env-file", help="KEY=値 のファイル（接続の設定）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read", help="1通を読む（読むだけ）")
    r.add_argument("--uid", required=True); r.add_argument("--folder"); r.add_argument("--save-dir")
    s = sub.add_parser("search", help="受信箱とその下のフォルダから探す（読むだけ）")
    s.add_argument("words", nargs="+"); s.add_argument("--folder"); s.add_argument("--body", action="store_true", help="本文も探す")
    s.add_argument("--limit", type=int, default=30)
    for name, hlp in (("reply", "返信の下書きを出す（--send で送る）"), ("new", "新しいメールの下書きを出す（--send で送る）")):
        p = sub.add_parser(name, help=hlp)
        if name == "reply":
            p.add_argument("--uid", required=True); p.add_argument("--folder"); p.add_argument("--to")
            p.add_argument("--subject"); p.add_argument("--quote", dest="quote", action="store_true", default=None)
            p.add_argument("--no-quote", dest="quote", action="store_false")
        else:
            p.add_argument("--to", action="append", required=True); p.add_argument("--subject", required=True)
        p.add_argument("--body", required=True, help="本文のファイル（UTF-8）")
        p.add_argument("--cc", action="append", default=[]); p.add_argument("--send-as"); p.add_argument("--attach", action="append", default=[])
        p.add_argument("--send", action="store_true", help="送る（付けなければ下書きを出すだけ）"); p.add_argument("--confirm", help="下書きに出た確認の合言葉")
    m = sub.add_parser("move", help="フォルダへ移す")
    m.add_argument("--uid", nargs="+", required=True); m.add_argument("--to", required=True); m.add_argument("--from", dest="src")
    a = ap.parse_args()
    try:
        load_env_file(a.env_file)
        if a.cmd == "read":
            print(read_text(a.uid, a.folder, a.save_dir))
        elif a.cmd == "search":
            print(search(a.words, a.folder, a.body, a.limit))
        elif a.cmd == "move":
            print(move(a.uid, a.to, a.src))
        else:
            body = Path(a.body).read_text(encoding="utf-8")
            if a.cmd == "reply":
                msg, acc = compose_reply(a.uid, body, a.folder, a.to, a.cc, a.subject, a.send_as, a.attach, a.quote)
            else:
                msg, acc = compose_new(a.to, a.subject, body, a.cc, a.send_as, a.attach)
            _finish(msg, acc, a)
    except (ValueError, OSError, imaplib.IMAP4.error, smtplib.SMTPException) as e:
        sys.exit(f"失敗しました: {e}")


if __name__ == "__main__":
    main()
