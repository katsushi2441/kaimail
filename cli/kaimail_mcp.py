#!/usr/bin/env python3
"""Kurage AI Mail — MCP サーバー（stdio・標準ライブラリだけ）。

Claude などの MCP に対応した AI から、ボードを読む・列と優先度を変える・完了したやりとりを振り分ける。
中身は kaimail_board.py と同じ（同じ IMAP の印を読み書きするので、ボードの画面と結果が揃う）。
この窓口は判定をしない。列も優先度も、AI が人の指示を受けて指定したとおりに付けるだけ。

接続は環境変数 KAIMAIL_IMAP_HOST / KAIMAIL_IMAP_USER / KAIMAIL_IMAP_PASS（KAIMAIL_IMAP_PORT 既定 993）。
振り分けの決まりは環境変数 KAIMAIL_CONFIG に JSON のパス（見本は cli/kaimail.example.json）。
読むだけにしたいときは KAIMAIL_MCP_READONLY=1（kaimail_board だけを出す）。

Claude Code に登録する例:
  claude mcp add kaimail -e KAIMAIL_IMAP_HOST=imap.example.jp -e KAIMAIL_IMAP_USER=you@example.jp \\
      -e KAIMAIL_IMAP_PASS=... -e KAIMAIL_CONFIG=/path/kaimail.json -- python3 /path/kaimail/cli/kaimail_mcp.py
"""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kaimail_board as B  # noqa: E402

VERSION = "1.0.0"
READONLY = os.environ.get("KAIMAIL_MCP_READONLY") == "1"
UIDS = {"type": "array", "items": {"type": "string"}, "minItems": 1,
        "description": "やりとりに含まれるメールの uid（kaimail_board の結果の uid）。1つ指定すれば、返信でつながったやりとり全体が対象"}

TOOLS = [
    {"name": "kaimail_board",
     "description": "受信箱のボードを読む。やりとりごとに 列（none=未設定/todo=要対応/wait=相手待ち/done=完了）・優先度（hi=急ぎ/normal=通常/low=急がない）・"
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
if READONLY:
    TOOLS = TOOLS[:1]


def call(name, args):
    if name not in {t["name"] for t in TOOLS}:
        raise ValueError(f"この窓口に {name} はありません")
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
                                        "まず kaimail_board で今の状態を読んでください。列や優先度は、利用者に頼まれたときだけ変え、推し量りで変えないでください。"})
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
