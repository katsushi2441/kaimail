#!/usr/bin/env python3
"""Kurage AI Mail — MCP サーバー（stdio・標準ライブラリだけ）。

Claude などの MCP に対応した AI から、ボードを読む・列と優先度を変える・完了したやりとりを振り分ける。
メールを読む・返信や新しいメールの下書きを作る・送る・フォルダへ移すこともできる。
中身は kaimail_board.py・kaimail_mail.py と同じ（同じ IMAP の印を読み書きするので、ボードの画面と結果が揃う）。
この窓口は判定をしない。列も優先度も、AI が人の指示を受けて指定したとおりに付けるだけ。

接続は環境変数 KAIMAIL_IMAP_HOST / KAIMAIL_IMAP_USER / KAIMAIL_IMAP_PASS（KAIMAIL_IMAP_PORT 既定 993）。
KEY=値 のファイルにまとめて KAIMAIL_ENV_FILE でそのパスを渡してもよい（見本は cli/kaimail.env.example）。
振り分けの決まりは環境変数 KAIMAIL_CONFIG に JSON のパス（見本は cli/kaimail.example.json）。
読むだけにしたいときは KAIMAIL_MCP_READONLY=1（kaimail_board・kaimail_read・kaimail_search・kaimail_playbook・kaimail_records・kaimail_chat だけを出す）。
手順書（kaimail_playbook.py・プラグイン kaimail_playbook と同じデータ）は、読む・やったことを記録する、まで。書き換えの道具は出さない。

メールを送るには KAIMAIL_MCP_SEND=1 と KAIMAIL_SMTP_HOST が要る（無ければ、下書きを作るところまで）。
送るときも2段階: まず下書き（宛先・件名・本文の全文）と「確認の合言葉」が返る → 人が見て「送って」と言ったら、
同じ内容に send=true と confirm=合言葉 を付けてもう一度呼ぶ。内容が1字でも違えば合言葉が合わず、送られない。
添付できるのは KAIMAIL_ATTACH_DIR の中のファイルだけ。届いた添付の保存先は KAIMAIL_SAVE_DIR（無ければ保存しない）。

Claude Code に登録する例:
  claude mcp add kaimail -e KAIMAIL_IMAP_HOST=imap.example.jp -e KAIMAIL_IMAP_USER=you@example.jp \\
      -e KAIMAIL_IMAP_PASS=... -e KAIMAIL_CONFIG=/path/kaimail.json -- python3 /path/kaimail/cli/kaimail_mcp.py
"""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kaimail_board as B  # noqa: E402
import kaimail_mail as K  # noqa: E402
import kaimail_playbook as P  # noqa: E402
import kaimail_chat as C  # noqa: E402

K.load_env_file()
VERSION = "1.3.0"
READONLY = os.environ.get("KAIMAIL_MCP_READONLY") == "1"
CAN_SEND = os.environ.get("KAIMAIL_MCP_SEND") == "1"
UIDS = {"type": "array", "items": {"type": "string"}, "minItems": 1,
        "description": "やりとりに含まれるメールの uid（kaimail_board の結果の uid）。1つ指定すれば、返信でつながったやりとり全体が対象"}

TOOLS = [
    {"name": "kaimail_board",
     "description": "受信箱のボードを読む。やりとりごとに 列（todo=要対応/wait=相手待ち/done=完了）・優先度（hi=急ぎ/normal=通常/low=急がない）・"
                    "最後のメールからの日数・督促どき（nudge）・振り分け先のフォルダ を返す。読むだけで何も変えない。",
     "inputSchema": {"type": "object", "properties": {
         "state": {"type": "string", "enum": list(B.NAMES), "description": "この列だけに絞る（省略で全部）"},
         "nudge_only": {"type": "boolean", "description": "督促どきのものだけ"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "kaimail_set",
     "description": "やりとりの列か優先度を、指定どおりに付け替える（人に頼まれたときだけ使う。推し量りで変えない）。",
     "inputSchema": {"type": "object", "required": ["uids"], "properties": {
         "uids": UIDS,
         "to": {"type": "string", "enum": list(B.NAMES), "description": "列: todo/wait/done/none"},
         "prio": {"type": "string", "enum": list(B.PRIO), "description": "優先度: hi/normal/low"}}}},
    {"name": "kaimail_file",
     "description": "完了の列にあるやりとりを、決まりに従って受信箱からフォルダへ移す。完了でないものは動かさない。",
     "inputSchema": {"type": "object", "required": ["uids"], "properties": {"uids": UIDS}}},
]
FOLDER = {"type": "string", "description": "受信箱の下のフォルダ（「.」で階層。例: 仕入先.例の商事）。省略で受信箱"}
SEND_NOTE = ("まず send を付けずに呼ぶと、下書き（差出人・宛先・件名・本文の全文）と確認の合言葉が返る。それを利用者に全文見せ、"
             "利用者が送ってよいと言ったときだけ、同じ内容に send=true と confirm=合言葉 を付けて呼ぶ。" +
             ("" if CAN_SEND else "（この窓口は送信が無効。下書きを作るところまで）"))
DRAFT = {
    "body": {"type": "string", "description": "本文（署名まで含めた全文）"},
    "cc": {"type": "array", "items": {"type": "string"}, "description": "足す Cc"},
    "send_as": {"type": "string", "description": "別の差出人で送るときのアカウント名（KAIMAIL_ACCOUNT_<名前>_USER を設定してあるもの）。省略で受信箱のアカウント"},
    "attach": {"type": "array", "items": {"type": "string"}, "description": "添付するファイルの名前（KAIMAIL_ATTACH_DIR の中のもの）"},
    "send": {"type": "boolean", "description": "true で送る。省略・false は下書きを返すだけ"},
    "confirm": {"type": "string", "description": "下書きと一緒に返った確認の合言葉（send=true のとき必須）"},
}
MAIL_TOOLS = [
    {"name": "kaimail_read",
     "description": "メール1通を uid で読む（見出し・本文・添付の名前）。読むだけで、既読の印も付けない。",
     "inputSchema": {"type": "object", "required": ["uid"], "properties": {
         "uid": {"type": "string", "description": "メールの uid（kaimail_board の結果や、メールのURLの _uid）"}, "folder": FOLDER,
         "save_attachments": {"type": "boolean", "description": "添付を KAIMAIL_SAVE_DIR/<uid>/ に保存する"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "kaimail_search",
     "description": "受信箱とその下のフォルダ（振り分け先）から、言葉を含むメールを探す。見るのは受信箱のアカウントだけで、ほかのアカウントは見ない。フォルダ名も当たるので、相手の会社名で振り分けたフォルダの中身が出る。"
                    "送ったメールの控えも、受信箱へ写してあれば見つかる。既定はフォルダ名・件名・差出人・宛先・Cc（名前の表示もアドレスも）で探し、body=true で本文も探す（遅い）。ゴミ箱と kaimail-* のフォルダは folder で名指ししたときだけ。"
                    "言葉が複数なら全部を含むもの。新しい順に「日付・フォルダ・uid・差出人・宛先・件名」を返し、フォルダと uid はそのまま kaimail_read に渡せる。"
                    "前に同じような件をどう進めたかを調べるときは、相手の会社名やフォルダ名でまずこれを使う。読むだけで、既読の印も付けない。",
     "inputSchema": {"type": "object", "required": ["words"], "properties": {
         "words": {"type": "array", "items": {"type": "string"}, "minItems": 1, "description": "探す言葉（会社名・人名・アドレス・件名の一部など）"},
         "folder": {"type": "string", "description": "このフォルダ（と、その下）だけを探す。省略で受信箱とその下の全部"},
         "body": {"type": "boolean", "description": "本文も探す（省略でフォルダ名・件名・差出人・宛先・Cc だけ）"},
         "limit": {"type": "integer", "description": "返す件数（既定 30・最大 200）"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "kaimail_reply",
     "description": "届いたメール1通への返信を作る・送る。" + SEND_NOTE,
     "inputSchema": {"type": "object", "required": ["uid", "body"], "properties": {
         "uid": {"type": "string", "description": "返信する元のメールの uid"}, "folder": FOLDER,
         "to": {"type": "string", "description": "宛先を変えるとき（省略で元の差出人。Reply-To があればそちら。元の Cc も引き継ぐ）"},
         "subject": {"type": "string", "description": "件名を変えるとき（省略で Re: 元の件名）"},
         "quote": {"type": "boolean", "description": "元の本文を引用するか（省略で、元の差出人に返すときだけ引用）"}, **DRAFT}}},
    {"name": "kaimail_new",
     "description": "新しいメール（返信ではない）を作る・送る。" + SEND_NOTE,
     "inputSchema": {"type": "object", "required": ["to", "subject", "body"], "properties": {
         "to": {"type": "array", "items": {"type": "string"}, "minItems": 1, "description": "宛先"},
         "subject": {"type": "string"}, **DRAFT}}},
    {"name": "kaimail_move",
     "description": "メールを、利用者が指示したフォルダへ移す（判定はしない。行き先のフォルダが無ければ移さない）。"
                    "ボードで完了にしたやりとりを決まりどおりに振り分けるなら kaimail_file を使う。",
     "inputSchema": {"type": "object", "required": ["uids", "to"], "properties": {
         "uids": {"type": "array", "items": {"type": "string"}, "minItems": 1, "description": "移すメールの uid"},
         "to": {"type": "string", "description": "行き先のフォルダ（例: 仕入先.例の商事。受信箱へ戻すなら INBOX）"},
         "from": {"type": "string", "description": "元のフォルダ（省略で受信箱）"}}}},
]
PLAYBOOK_TOOLS = [
    {"name": "kaimail_playbook",
     "description": "手順書（AI への指示・決まり・確認事項）を読む。id を省くと一覧（区分・名前・どのメール／どの指示にあたるか）が返る。"
                    "メールの URL や短い指示（「出荷連絡して」など）を受けたら、まず一覧を読んで当たる手順書を選び、"
                    "利用者に「この手順書で進めます」と示してから、id を付けて全文（やること・確かめること・止まるところ）を読む。"
                    "当たる手順書が無い・2つに当たるときは、選ばずに利用者に聞く。読むだけで何も変えない。",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string", "description": "手順書の id（省略で一覧）"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "kaimail_records",
     "description": "手順書に沿ってやったことの記録を読む。既定は「まだ」の行が残っている件だけ。読むだけ。",
     "inputSchema": {"type": "object", "properties": {"all": {"type": "boolean", "description": "全部済んだ件も含める"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "kaimail_check",
     "description": "手順書の1行について、やったことを記録する（done=済み / na=対象外 / todo=まだ）。実際にやって、「確かめること」を見て確かめてから付ける。"
                    "note には、何を見て確かめたかを書く。メールの件は playbook と uid、メールが無い指示の件は playbook と title で始め、"
                    "返ってきた記録の番号（record）を2行目から使う。step を省くと、記録を作る（または今の状態を読む）だけ。"
                    "止まるところ（★）の行は、利用者の確認を得てから済みにする。",
     "inputSchema": {"type": "object", "properties": {
         "playbook": {"type": "string", "description": "手順書の id"},
         "record": {"type": "string", "description": "記録の番号（2行目から）"},
         "uid": {"type": "string", "description": "きっかけのメールの uid"}, "folder": FOLDER,
         "title": {"type": "string", "description": "メールが無い指示のとき、何の件か"},
         "step": {"type": "integer", "description": "手順の番号"},
         "state": {"type": "string", "enum": list(P.STATES), "description": "done=済み / na=対象外 / todo=まだ（既定 done）"},
         "note": {"type": "string", "description": "何を見て確かめたか（対象外なら理由）"}}}},
]
CHAT_TOOLS = [
    {"name": "kaimail_chat",
     "description": "「AI に頼む」の画面（プラグイン kaimail_chat）でのやりとりの記録を読む。利用者がその画面の URL（…plugin.kaimail_chat&_id=…）を貼ったら、"
                    "ref にその URL か番号を渡して、やりとりの全文（利用者の指示・AI の返事・使った道具）を読み、続きを引き取る。"
                    "ref を省くと一覧（番号・最後の時刻・題）が返る。読むだけで何も変えない。",
     "inputSchema": {"type": "object", "properties": {"ref": {"type": "string", "description": "やりとりの URL か番号（省略で一覧）"}}},
     "annotations": {"readOnlyHint": True}},
]
TOOLS = [TOOLS[0]] + MAIL_TOOLS[:2] + PLAYBOOK_TOOLS[:2] + CHAT_TOOLS if READONLY else TOOLS + MAIL_TOOLS + PLAYBOOK_TOOLS + CHAT_TOOLS


def playbook_call(name, args):
    if name == "kaimail_playbook":
        pbs = P.playbooks()
        if not args.get("id"):
            return P.list_text(pbs)
        if args["id"] not in pbs:
            raise ValueError(f"手順書がありません: {args['id']}")
        return P.playbook_text(pbs[args["id"]])
    if name == "kaimail_records":
        rs = P.records(open_only=not args.get("all"))
        return "\n".join(P.record_text(r) for r in rs) or "記録はありません"
    return P.record_text(P.check(args.get("playbook"), args.get("step"), args.get("state") or "done", args.get("note") or "",
                                 args.get("uid"), args.get("folder"), args.get("title"), args.get("record")))


def _attach_paths(names):
    """添付は、決めたフォルダの中のファイルだけ（AI が手元の好きなファイルを送れないように）"""
    if not names:
        return []
    base = os.environ.get("KAIMAIL_ATTACH_DIR")
    if not base:
        raise ValueError("添付するには、環境変数 KAIMAIL_ATTACH_DIR に添付を置くフォルダを設定してください")
    root, out = os.path.realpath(base), []
    for n in names:
        p = os.path.realpath(os.path.join(root, str(n)))
        if os.path.commonpath([root, p]) != root or not os.path.isfile(p):
            raise ValueError(f"添付できるのは {base} の中のファイルだけです: {n}")
        out.append(p)
    return out


def mail_call(name, args):
    if name == "kaimail_read":
        uid = str(args.get("uid") or "")
        save = None
        if args.get("save_attachments"):
            if not os.environ.get("KAIMAIL_SAVE_DIR"):
                raise ValueError("添付を保存するには、環境変数 KAIMAIL_SAVE_DIR に保存先を設定してください")
            if not uid.isdigit():
                raise ValueError("uid は数字です")
            save = os.path.join(os.environ["KAIMAIL_SAVE_DIR"], uid)
        return K.read_text(uid, args.get("folder"), save)
    if name == "kaimail_search":
        return K.search(args.get("words") or [], args.get("folder"), bool(args.get("body")), args.get("limit") or 30)
    if name == "kaimail_move":
        return K.move(args.get("uids") or [], str(args.get("to") or ""), args.get("from"))
    files = _attach_paths(args.get("attach") or [])
    if name == "kaimail_reply":
        msg, acc = K.compose_reply(str(args.get("uid") or ""), str(args.get("body") or ""), args.get("folder"), args.get("to"),
                                   args.get("cc") or [], args.get("subject"), args.get("send_as"), files, args.get("quote"))
    else:
        msg, acc = K.compose_new(args.get("to") or [], str(args.get("subject") or ""), str(args.get("body") or ""),
                                 args.get("cc") or [], args.get("send_as"), files)
    tok = K.confirm_token(msg)
    if not args.get("send"):
        tail = (f"まだ送っていません。この下書きの全文を利用者に見せ、送ってよいと言われたら、同じ内容に send=true と confirm=\"{tok}\" を付けて呼んでください。"
                if CAN_SEND else "まだ送っていません。この窓口は送信が無効です（KAIMAIL_MCP_SEND=1 で有効になります）。")
        return K.draft_text(msg) + "\n-----\n" + tail
    if not CAN_SEND:
        raise ValueError("この窓口は送信が無効です（KAIMAIL_MCP_SEND=1 で有効になります）")
    return K.send(msg, acc, str(args.get("confirm") or ""))


def call(name, args):
    if name not in {t["name"] for t in TOOLS}:
        raise ValueError(f"この窓口に {name} はありません")
    if name in {t["name"] for t in MAIL_TOOLS}:
        return mail_call(name, args)
    if name == "kaimail_chat":
        return C.thread_text(C.get_thread(args["ref"])) if args.get("ref") else C.list_text(C.threads())
    if name in {t["name"] for t in PLAYBOOK_TOOLS}:
        return playbook_call(name, args)
    cfg = B.load_cfg(os.environ.get("KAIMAIL_CONFIG"))
    M, user = B.connect_or_raise()
    try:
        threads = B.load(M, cfg, user)
        if name == "kaimail_board":
            rows = B.board_rows(threads, cfg)
            if args.get("state"):
                rows = [r for r in rows if r["state"] == args["state"]]
            if args.get("nudge_only"):
                rows = [r for r in rows if r["nudge"]]
            return json.dumps(rows, ensure_ascii=False, indent=1)
        if name == "kaimail_set":
            return "\n".join(B.set_marks(M, threads, args.get("uids") or [], args.get("to"), args.get("prio")))
        return "\n".join(B.file_done(M, threads, args.get("uids") or [], cfg))
    finally:
        try:
            M.logout()
        except Exception:
            pass


def reply(mid, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": mid}
    if error:
        msg["error"] = error
    else:
        msg["result"] = result
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            reply(None, error={"code": -32700, "message": "parse error"}); continue
        mid, method, params = req.get("id"), req.get("method"), req.get("params") or {}
        if mid is None:          # 通知（notifications/initialized など）には返事をしない
            continue
        if method == "initialize":
            reply(mid, {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "kaimail", "title": "Kurage AI Mail", "version": VERSION},
                        "instructions": "メールのボード（要対応・相手待ち・完了と、急ぎ・急がない）を読む・変える窓口です。"
                                        "まず kaimail_board で今の状態を読んでください。列や優先度は、利用者に頼まれたときだけ変え、推し量りで変えないでください。"
                                        "メールは kaimail_read で読めます。返信や新しいメールは、必ず下書きの全文を利用者に見せ、"
                                        "送ってよいと言われてから send=true で送ってください。送ったら、そのやりとりを相手待ち（wait）にしてください。"
                                        "手順書（kaimail_playbook）がある受信箱では、メールや短い指示を受けたら先に手順書を引き、"
                                        "やったことを kaimail_check で1行ずつ記録してください。"})
        elif method == "ping":
            reply(mid, {})
        elif method == "tools/list":
            reply(mid, {"tools": TOOLS})
        elif method == "tools/call":
            try:
                text = call(params.get("name"), params.get("arguments") or {})
                reply(mid, {"content": [{"type": "text", "text": text}]})
            except Exception as e:  # 入力の誤り・接続の失敗は、AI に読める形で返す
                reply(mid, {"content": [{"type": "text", "text": f"失敗しました: {e}"}], "isError": True})
        else:
            reply(mid, error={"code": -32601, "message": f"method not found: {method}"})


if __name__ == "__main__":
    main()
