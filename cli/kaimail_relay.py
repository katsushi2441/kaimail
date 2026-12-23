#!/usr/bin/env python3
"""Kurage AI Mail — 「AI に頼む」の中継（プラグイン kaimail_chat の画面と、このマシンの Claude Code をつなぐ常駐）。

画面（Roundcube の「AI に頼む」）から指示を受け、このマシンで Claude Code を動かし、返事・道具の呼び出し・確認の問いを画面へ返す。
Claude Code は Anthropic 公式の部品（Claude Agent SDK）で動かす。このマシンの Claude Code の設定（許可・MCP・skills）がそのまま効く。

  pip install claude-agent-sdk aiohttp        # Python 3.10 以上。Claude Code（claude コマンド）にログイン済みのマシンで
  export KAIMAIL_ENV_FILE=~/kaimail.env
  python3 kaimail_relay.py                    # 127.0.0.1:<KAIMAIL_CHAT_PORT> で待つ。外へは nginx などで TLS を付けて出す

設定（環境変数。KAIMAIL_ENV_FILE のファイルに書ける）:
  KAIMAIL_CHAT_SECRET   必須。プラグインの設定 kaimail_chat_secret と同じ、長いランダムな文字列。画面はこれで作った通行証を付けてくる
  KAIMAIL_CHAT_PORT     待ち受けの番号（既定 18323）。KAIMAIL_CHAT_HOST（既定 127.0.0.1）
  KAIMAIL_CHAT_ORIGIN   画面の置き場所（例 https://mail.example.co.jp。複数はカンマ区切り）。ここからの呼び出しだけをブラウザが通す
  KAIMAIL_CHAT_USERS    使ってよい Roundcube のログイン名（カンマ区切り）。省くと KAIMAIL_IMAP_USER だけ
  KAIMAIL_CHAT_CWD      Claude Code を動かすフォルダ（既定は、この中継を起動したフォルダ）
  KAIMAIL_CHAT_DIR      やりとりを置くフォルダ（既定 ~/.kaimail-chat）
  KAIMAIL_CHAT_MODE     確認のしかた（既定 default＝許可していない道具は画面で聞く）。acceptEdits など Claude Code の permission mode
  KAIMAIL_CHAT_MODEL    モデル（省くと Claude Code の設定のまま）
  KAIMAIL_CHAT_PROMPT   AI への追加の指示（省くと「画面はスマホでも読む。短く」）
  KAIMAIL_CHAT_TTS_URL  読み上げのサーバー（任意）。{"text": "…"} を POST すると音声（wav・mp3 など）が返るもの。
                        無ければ、画面は端末（ブラウザ）の声で読み上げる
  KAIMAIL_CHAT_VOICE_PROMPT  声で頼まれたときに AI へ添える指示（省くと「短い話し言葉で。表・コード・URL は声にしない」）
  KAIMAIL_CHAT_FOLDER   記録を残すメールサーバーのフォルダ（既定 kaimail-chat）。KAIMAIL_IMAP_* が無ければ、記録はこのマシンにだけ残る
  KAIMAIL_CHAT_KEEP     返事のあと、Claude Code を起動したまま待つ秒（既定 600）。続けて頼むと、起動の待ちが無い。0 で毎回起動し直す
  KAIMAIL_CHAT_KEEP_MAX 起動したまま待たせておくやりとりの数（既定 3）。超えたら、いちばん前に使ったものから閉じる

AI が動いている間に送られた指示は積んでおき、いまの返事が終わったら続けて動かす（5件まで。止めると取り消す）。
コマンド（Bash）の確認は、道具の単位では覚えず、「このコマンド」か「この書き出しのコマンド」（つなぎの記号が無いものだけ）で覚える。

やりとりは1件ごとに KAIMAIL_CHAT_DIR に置き、返事が1つ終わるたびにメールサーバーの専用フォルダへも写す（cli/kaimail_chat.py で読める）。
1件のやりとりは、1つの Claude Code のセッション（--resume で続きから）。
返事のあとも Claude Code をしばらく起動したままにし（KAIMAIL_CHAT_KEEP）、続きの指示は同じプロセスへ渡す。閉じたあとの指示は --resume で起動し直す。

通行証: base64url(JSON {"u": ログイン名, "e": 期限の秒}) + "." + HMAC-SHA256(secret, 前半) の16進。期限が切れたら画面が取り直す。
"""
import asyncio, base64, hashlib, hmac, json, os, re, secrets, sys, time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kaimail_mail as K  # noqa: E402
import kaimail_chat as C  # noqa: E402

from aiohttp import ClientSession, ClientTimeout, web  # noqa: E402
from claude_agent_sdk import (  # noqa: E402
    AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, PermissionResultAllow, PermissionResultDeny,
    ResultMessage, SystemMessage, TextBlock, ToolResultBlock, ToolUseBlock, UserMessage)

DEFAULT_PROMPT = ("あなたは Kurage AI Mail の「AI に頼む」の画面で利用者と話しています。画面はスマホでも読まれます。"
                  "返事は短く、横に広い表は使わないでください。利用者への問いかけは、ふつうの文で書いてください。"
                  "この画面からファイルは開けないので、ファイルはリンクにせず、パスをそのまま書いてください。")
VOICE_PROMPT = ("［いまは音声で会話しています。この返事は読み上げられます。読み上げても分かる短い話し言葉で、3文くらいまでで答えてください。"
                "表・コード・URL・記号の並びは使わず、長い一覧は件数と大事な点だけを言って、詳しくは画面に出すかを聞いてください］")
MAX_TTS_TEXT = 400        # 1回の読み上げに渡せる長さ（画面が文ごとに区切って頼む）
MAX_TOOL_TEXT = 1500      # 画面と記録に残す、道具の入力・結果の長さ
MAX_WAIT = 25             # 新しい出来事を待つ秒（画面はこれを繰り返す）
MAX_QUEUE = 5             # AI が動いている間に積める指示の数
SHELL_OPS = re.compile(r"[;&|`<>\n]|\$\(")   # コマンドをつなぐ・埋め込む記号。これが入るコマンドは「書き出しで許可」の対象にしない


def cfg(name, default=""):
    return os.environ.get("KAIMAIL_CHAT_" + name, default)


def check_token(token, secret):
    """通行証を確かめて、ログイン名を返す（だめなら None）"""
    try:
        body, sig = (token or "").split(".", 1)
        want = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(want, sig):
            return None
        d = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return d["u"] if d.get("e", 0) > time.time() and isinstance(d.get("u"), str) else None
    except Exception:
        return None


def short(v, n=MAX_TOOL_TEXT):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + f"…（あと {len(s) - n} 字）"


def bash_prefix(cmd):
    """「この書き出しのコマンドは今後聞かない」に使う書き出し（先頭の2語）。つなぎの記号が入るコマンドには出さない"""
    parts = cmd.split()
    return "" if SHELL_OPS.search(cmd) or len(parts) < 2 else " ".join(parts[:2])


def result_text(content):
    if isinstance(content, str):
        return content
    return "\n".join(x.get("text", "") if isinstance(x, dict) and x.get("type") == "text" else f"［{x.get('type', '?')}］" if isinstance(x, dict) else str(x)
                     for x in content or [])


class Thread:
    """1件のやりとり。出来事（events）を順番に持ち、画面は「この番号より後」を取りに来る"""

    def __init__(self, relay, doc):
        self.relay, self.doc = relay, doc
        self.cond = asyncio.Condition()
        self.task = None          # いま動いている返事
        self.client = None        # 起動したままの Claude Code（持ち主は keeper。ほかのタスクからは interrupt だけ）
        self.keeper = None        # Claude Code を起動したまま持つタスク（SDK は、つないだタスクの中でしか使えない）
        self.jobs = None          # keeper へ渡す指示: (文, 結果を返す Future)。None は「閉じる」
        self.used = 0             # 最後に使った時刻（数が多いとき、古いものから閉じる）
        self.waiting = {}         # 確認の問い: pid → Future
        self.queue = []           # AI が動いている間に積まれた指示: [{"text", "prompt"}]

    @property
    def busy(self):
        return self.task is not None and not self.task.done()

    def path(self):
        return self.relay.dir / f"{self.doc['id']}.json"

    def store(self):
        tmp = self.path().with_suffix(".tmp")
        tmp.write_text(json.dumps(self.doc, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path())

    async def add(self, kind, **kw):
        ev = {"seq": len(self.doc["events"]) + 1, "t": int(time.time()), "kind": kind, **kw}
        self.doc["events"].append(ev)
        self.doc["updated"] = ev["t"]
        self.store()
        async with self.cond:
            self.cond.notify_all()
        return ev

    async def changed(self):
        self.store()
        async with self.cond:
            self.cond.notify_all()

    def summary(self):
        d = self.doc
        return {"id": d["id"], "title": d.get("title", ""), "updated": d.get("updated", 0), "busy": self.busy, "mail": d.get("mail")}

    # ------------------------------------------------------------ Claude Code を1回動かす

    async def ask(self, tool, tool_input, ctx):
        """許可していない道具を使う前に、画面で聞く"""
        if tool == "AskUserQuestion":
            return PermissionResultDeny(message="この画面では選択肢の道具は使えません。聞きたいことは、ふつうの文で書いてください。")
        d = self.doc
        cmd = str(tool_input.get("command") or "") if tool == "Bash" else ""
        if tool == "Bash":
            # コマンドは道具の単位では覚えない。同じコマンドか、利用者が許した書き出しで始まる（つなぎの記号が無い）コマンドだけ通す
            if cmd in d.setdefault("allowed_bash", []) or (not SHELL_OPS.search(cmd) and any(
                    cmd == p or cmd.startswith(p + " ") for p in d.setdefault("allowed_prefix", []))):
                return PermissionResultAllow(updated_input=tool_input)
        elif tool in d.setdefault("allowed", []):
            return PermissionResultAllow(updated_input=tool_input)
        prefix = bash_prefix(cmd) if tool == "Bash" else ""
        pid = secrets.token_hex(6)
        fut = asyncio.get_running_loop().create_future()
        self.waiting[pid] = fut
        ev = await self.add("permission", pid=pid, name=tool, input=cmd or short(tool_input), answer="",
                            **({"bash": True, "prefix": prefix} if tool == "Bash" else {}))
        try:
            ans = await fut
        finally:
            self.waiting.pop(pid, None)
        if ans == "prefix" and not prefix:
            ans = "yes"
        ev["answer"] = {"yes": "はい", "no": "いいえ",
                        "always": "はい（このコマンドは今後聞かない）" if tool == "Bash" else "はい（この道具は今後聞かない）",
                        "prefix": f"はい（「{prefix}」で始まるコマンドは今後聞かない）"}.get(ans, "止めた")
        if ans == "always":
            (d["allowed_bash"] if tool == "Bash" else d["allowed"]).append(cmd if tool == "Bash" else tool)
        elif ans == "prefix":
            d["allowed_prefix"].append(prefix)
        await self.changed()
        if ans in ("yes", "always", "prefix"):
            return PermissionResultAllow(updated_input=tool_input)
        return PermissionResultDeny(message="利用者が、この道具を使わないように答えました。進め方を利用者に聞いてください。", interrupt=(ans != "no"))

    async def work(self, prompt):
        """指示を1つ動かし、その間に積まれた指示があれば、続けて順に動かす"""
        while True:
            await self.run(prompt)
            if not self.queue:
                return
            q = self.queue.pop(0)
            await self.add("user", text=q["text"])
            prompt = q["prompt"]

    def options(self):
        return ClaudeAgentOptions(
            cwd=self.relay.cwd, resume=self.doc.get("session_id") or None, permission_mode=cfg("MODE", "default"),
            setting_sources=["user", "project", "local"], can_use_tool=self.ask,
            system_prompt={"type": "preset", "preset": "claude_code", "append": cfg("PROMPT") or DEFAULT_PROMPT},
            model=cfg("MODEL") or None)

    async def keep(self, jobs):
        """Claude Code を起動したまま持ち、渡された指示を順に動かす。KEEP 秒 指示が無ければ閉じる。
        つなぐ・動かす・閉じるを、このタスクの中だけで行う（SDK の決まり）"""
        client, hold = None, self.relay.keep
        try:
            while True:
                try:
                    job = await asyncio.wait_for(jobs.get(), hold if client else 5)
                except asyncio.TimeoutError:
                    job = None
                if job is None:      # 待ち時間が過ぎた・閉じるよう言われた
                    if self.jobs is jobs and jobs.empty():
                        self.keeper = self.jobs = None   # この行までに await は無いので、指示の取りこぼしは起きない
                        return
                    continue
                text, fut = job
                for attempt in (1, 2):
                    reused, got = client is not None, False
                    try:
                        if client is None:
                            client = ClaudeSDKClient(self.options())
                            await client.connect()
                        self.client = client
                        await client.query(text)
                        async for msg in client.receive_response():
                            got = True
                            await self.on_message(msg)
                        break
                    except Exception as e:
                        client = await self.drop(client)
                        if reused and not got and attempt == 1:
                            continue   # 待たせている間に落ちていた。起動し直して、同じ指示をもう一度渡す
                        if not fut.done():
                            fut.set_exception(e)
                        break
                if not fut.done():
                    fut.set_result(None)
                self.used = time.time()
                if hold <= 0:        # 起動したままにしない設定
                    client = await self.drop(client)
                if client is None and self.jobs is jobs and jobs.empty():   # 持っているものが無いなら、このタスクも終える
                    self.keeper = self.jobs = None
                    return
        finally:
            if self.jobs is jobs:
                self.keeper = self.jobs = None
            await self.drop(client)

    async def drop(self, client):
        if self.client is client:
            self.client = None
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                pass
        return None

    def close(self):
        """起動したままの Claude Code を閉じるよう頼む（動いている最中なら、その返事のあとで閉じる）"""
        if self.jobs is not None:
            self.jobs.put_nowait(None)

    async def run(self, text):
        r = self.relay
        fut = asyncio.get_running_loop().create_future()
        try:
            if self.keeper is None or self.keeper.done():
                r.trim(self)
                self.jobs = asyncio.Queue()
                self.keeper = asyncio.create_task(self.keep(self.jobs))
            self.used = time.time()
            self.jobs.put_nowait((text, fut))
            await fut
        except asyncio.CancelledError:
            if self.keeper is not None:   # 止められた。起動したままの Claude Code ごと閉じる（次の指示は --resume で起動し直す）
                self.keeper.cancel()
                self.keeper = self.jobs = None
            await self.add("note", text="止めました")
            raise
        except Exception as e:  # Claude Code が起動できない・途中で落ちた
            await self.add("error", text=f"AI を動かせませんでした: {type(e).__name__}: {e}"[:600])
        finally:
            for w in self.waiting.values():
                if not w.done():
                    w.set_result("stop")
            await self.changed()
            asyncio.get_running_loop().run_in_executor(None, r.mirror, json.loads(json.dumps(self.doc)))

    async def on_message(self, msg):
        if isinstance(msg, SystemMessage):
            if msg.subtype == "init" and msg.data.get("session_id"):
                self.doc["session_id"] = msg.data["session_id"]
        elif isinstance(msg, AssistantMessage):
            sub = bool(msg.parent_tool_use_id)   # 下請けの AI の中のやりとりは、道具の呼び出しだけ薄く出す
            for b in msg.content:
                if isinstance(b, TextBlock) and b.text.strip() and not sub:
                    await self.add("text", text=b.text)
                elif isinstance(b, ToolUseBlock):
                    await self.add("tool", tid=b.id, name=b.name, input=short(b.input, 600), sub=sub)
        elif isinstance(msg, UserMessage) and isinstance(msg.content, list):
            for b in msg.content:
                if isinstance(b, ToolResultBlock):
                    await self.add("tool_result", tid=b.tool_use_id, error=bool(b.is_error), text=short(result_text(b.content)))
        elif isinstance(msg, ResultMessage):
            if msg.session_id:
                self.doc["session_id"] = msg.session_id
            if msg.is_error:
                await self.add("error", text=f"途中で止まりました（{msg.subtype}）" + (f": {short(msg.result, 400)}" if msg.result else ""))


class Relay:
    def __init__(self):
        self.secret = cfg("SECRET")
        if len(self.secret) < 24:
            sys.exit("KAIMAIL_CHAT_SECRET が無いか、短すぎます（24字以上のランダムな文字列を、プラグインの設定と同じ値で）")
        self.dir = Path(cfg("DIR") or Path.home() / ".kaimail-chat")
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)
        self.cwd = cfg("CWD") or os.getcwd()
        users = cfg("USERS") or os.environ.get("KAIMAIL_IMAP_USER", "")
        self.users = {u.strip().lower() for u in users.split(",") if u.strip()}
        if not self.users:
            sys.exit("KAIMAIL_CHAT_USERS（使ってよいログイン名）か KAIMAIL_IMAP_USER を設定してください")
        self.origins = {o.strip().rstrip("/") for o in cfg("ORIGIN").split(",") if o.strip()}
        self.has_imap = bool(os.environ.get("KAIMAIL_IMAP_HOST") and os.environ.get("KAIMAIL_IMAP_USER"))
        self.tts_url = cfg("TTS_URL")
        self.tts_lock = asyncio.Lock()   # 読み上げは1つずつ（GPU を取り合わない）
        self.keep = float(cfg("KEEP", "600") or 0)        # 返事のあと、Claude Code を起動したまま待つ秒
        self.keep_max = max(1, int(cfg("KEEP_MAX", "3") or 3))
        self.threads = {}
        for p in sorted(self.dir.glob("*.json")):
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                continue
            # 中継が止まったときに答え待ちだった問いは、もう答えられない
            for e in doc.get("events", []):
                if e.get("kind") == "permission" and not e.get("answer"):
                    e["answer"] = "止めた"
            self.threads[doc["id"]] = Thread(self, doc)

    def trim(self, newcomer):
        """起動したまま待たせているやりとりが多いとき、動いていないものを、前に使った順に閉じる"""
        idle = sorted((t for t in self.threads.values() if t is not newcomer and t.keeper is not None and not t.busy), key=lambda t: t.used)
        alive = sum(1 for t in self.threads.values() if t is not newcomer and t.keeper is not None)
        for t in idle[:max(0, alive - (self.keep_max - 1))]:
            t.close()

    def mirror(self, doc):
        """メールサーバーの専用フォルダへ写す（失敗しても、やりとりはこのマシンに残っている）"""
        if not self.has_imap:
            return
        try:
            C.save_thread(doc)
        except Exception as e:
            print(f"記録をメールサーバーへ写せませんでした: {e}", file=sys.stderr, flush=True)

    # ------------------------------------------------------------ 画面からの呼び出し

    def cors(self, resp, req=None):
        origin = req.headers.get("Origin", "").rstrip("/") if req is not None else ""
        if origin and origin in self.origins:
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            resp.headers["Access-Control-Max-Age"] = "600"
            resp.headers["Vary"] = "Origin"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def out(self, data, status=200):
        return web.json_response(data, status=status, dumps=lambda d: json.dumps(d, ensure_ascii=False))

    def user(self, req):
        m = re.fullmatch(r"Bearer (\S+)", req.headers.get("Authorization", ""))
        u = check_token(m.group(1), self.secret) if m else None
        return u if u and u.lower() in self.users else None

    def mine(self, req, tid):
        th = self.threads.get(tid or "")
        return th if th and th.doc.get("user", "").lower() == req["user"].lower() else None

    @web.middleware
    async def gate(self, req, handler):
        return self.cors(await self.answer(req, handler), req)

    async def answer(self, req, handler):
        if req.method == "OPTIONS":
            return web.Response(status=204)
        if req.path == "/api/health":
            return self.out({"ok": True})
        u = self.user(req)
        if not u:
            return self.out({"error": "通行証がありません・期限切れです"}, 401)
        req["user"] = u
        try:
            return await handler(req)
        except web.HTTPException:
            raise
        except (ValueError, KeyError, TypeError) as e:
            return self.out({"error": f"入力が正しくありません: {e}"}, 400)

    async def list_threads(self, req):
        mine = [t.summary() for t in self.threads.values() if t.doc.get("user", "").lower() == req["user"].lower()]
        return self.out({"threads": sorted(mine, key=lambda s: s["updated"], reverse=True), "tts": bool(self.tts_url)})

    async def tts(self, req):
        """文を音声にして返す（読み上げのサーバーへ渡すだけ）。画面が、返事を文ごとに区切って頼む"""
        text = str((await req.json()).get("text") or "").strip()
        if not self.tts_url:
            return self.out({"error": "読み上げのサーバーが設定されていません"}, 404)
        if not text or len(text) > MAX_TTS_TEXT:
            return self.out({"error": f"読み上げる文は1字以上 {MAX_TTS_TEXT} 字まで"}, 400)
        try:
            async with self.tts_lock, ClientSession(timeout=ClientTimeout(total=90)) as http:
                async with http.post(self.tts_url, json={"text": text}) as r:
                    body = await r.read()
                    if r.status != 200 or not body:
                        return self.out({"error": f"読み上げのサーバーの返事が {r.status}"}, 502)
                    return web.Response(body=body, content_type=r.content_type or "audio/wav")
        except Exception as e:
            return self.out({"error": f"読み上げのサーバーにつながりません: {type(e).__name__}"}, 502)

    async def send(self, req):
        d = await req.json()
        text = str(d.get("text") or "").strip()
        if not text:
            return self.out({"error": "指示が空です"}, 400)
        spoken = (cfg("VOICE_PROMPT") or VOICE_PROMPT) + "\n" if d.get("voice") else ""   # 声で頼まれたときだけ、AI への指示の前に添える（記録と画面には出さない）
        if len(text) > 20000:
            return self.out({"error": "指示が長すぎます（2万字まで）"}, 400)
        mail = d.get("mail") if isinstance(d.get("mail"), dict) else None
        if mail:
            mail = {k: str(mail.get(k) or "")[:500] for k in ("url", "subject", "uid", "mbox", "mid")}
        if d.get("id"):
            th = self.mine(req, d["id"])
            if not th:
                return self.out({"error": "このやりとりはありません"}, 404)
            if th.busy:   # 動いている間に届いた指示は積んでおき、いまの返事が終わったら続けて動かす
                if len(th.queue) >= MAX_QUEUE:
                    return self.out({"error": f"順番待ちは {MAX_QUEUE} 件までです。返事が終わるのを待つか、止めてから送ってください"}, 409)
                th.queue.append({"text": text, "prompt": spoken + text})
                await th.changed()
                return self.out({"id": th.doc["id"], "queued": len(th.queue)})
        else:
            tid = secrets.token_hex(6)
            doc = {"id": tid, "title": re.sub(r"\s+", " ", text)[:40], "user": req["user"], "created": int(time.time()),
                   "updated": int(time.time()), "cwd": self.cwd, "session_id": "", "allowed": [], "mail": mail, "events": []}
            th = self.threads[tid] = Thread(self, doc)
        await th.add("user", text=text, **({"mail": mail} if mail else {}))
        # メールの画面から頼まれたときは、そのメールの URL を先頭に付けて AI に渡す（利用者が URL を貼ったのと同じ形）
        prompt = spoken + text
        if mail and mail.get("url"):
            prompt = f"{mail['url']}\n（アカウント: {req['user']}" + (f"・件名: {mail['subject']}" if mail.get("subject") else "") + f"）\n{spoken}{text}"
        th.task = asyncio.create_task(th.work(prompt))
        th.task.add_done_callback(lambda _t, th=th: asyncio.ensure_future(th.changed()))   # 終わったことを、待っている画面に知らせる
        return self.out({"id": th.doc["id"]})

    async def events(self, req):
        th = self.mine(req, req.query.get("id"))
        if not th:
            return self.out({"error": "このやりとりはありません"}, 404)
        after = int(req.query.get("after") or 0)
        wait = min(float(req.query.get("wait") or 0), MAX_WAIT)
        state = lambda: (len(th.doc["events"]), th.busy, len(th.queue), json.dumps([e.get("answer") for e in th.doc["events"] if e["kind"] == "permission"]))
        seen = req.query.get("state", "")
        if wait > 0:
            def moved():
                return len(th.doc["events"]) > after or (seen and seen != hashlib.sha1(repr(state()).encode()).hexdigest()[:12])
            try:
                async with th.cond:
                    await asyncio.wait_for(th.cond.wait_for(moved), wait)
            except asyncio.TimeoutError:
                pass
        d = th.doc
        return self.out({"id": d["id"], "title": d.get("title", ""), "busy": th.busy, "mail": d.get("mail"),
                         "state": hashlib.sha1(repr(state()).encode()).hexdigest()[:12],
                         "events": [e for e in d["events"] if e["seq"] > after],
                         "queue": [q["text"] for q in th.queue],      # 順番待ちの指示（まだ AI に渡していない）
                         # 答えが付いた確認の問い（前に渡した出来事の書き換え分）
                         "answers": {e["pid"]: e["answer"] for e in d["events"] if e["kind"] == "permission" and e["seq"] <= after and e.get("answer")}})

    async def permission(self, req):
        d = await req.json()
        th = self.mine(req, d.get("id"))
        fut = th.waiting.get(d.get("pid")) if th else None
        if not fut or fut.done():
            return self.out({"error": "この問いは、もう答えを待っていません"}, 409)
        if d.get("answer") not in ("yes", "always", "prefix", "no"):
            return self.out({"error": "answer は yes・always・prefix・no のどれか"}, 400)
        fut.set_result(d["answer"])
        return self.out({"ok": True})

    async def stop(self, req):
        d = await req.json()
        th = self.mine(req, d.get("id"))
        if not th:
            return self.out({"error": "このやりとりはありません"}, 404)
        if th.busy:
            n, th.queue = len(th.queue), []
            if n:
                await th.add("note", text=f"順番待ちの {n} 件も取り消しました")
            for fut in th.waiting.values():
                if not fut.done():
                    fut.set_result("stop")
            try:
                if th.client:
                    await th.client.interrupt()
            except Exception:
                th.task.cancel()
        return self.out({"ok": True})

    def app(self):
        app = web.Application(middlewares=[self.gate], client_max_size=1024 * 1024)
        app.router.add_get("/api/health", self.list_threads)
        app.router.add_get("/api/threads", self.list_threads)
        app.router.add_post("/api/send", self.send)
        app.router.add_get("/api/events", self.events)
        app.router.add_post("/api/permission", self.permission)
        app.router.add_post("/api/stop", self.stop)
        app.router.add_post("/api/tts", self.tts)
        app.router.add_route("OPTIONS", "/api/{name}", self.list_threads)
        return app


def main():
    K.load_env_file(sys.argv[sys.argv.index("--env-file") + 1] if "--env-file" in sys.argv else None)
    relay = Relay()
    host, port = cfg("HOST", "127.0.0.1"), int(cfg("PORT", "18323"))
    print(f"kaimail の中継: http://{host}:{port}/  フォルダ {relay.cwd}  使える人 {sorted(relay.users)}  記録 {'メールサーバーにも写す' if relay.has_imap else 'このマシンだけ'}"
          f"  起動したまま待つ {relay.keep:g} 秒（{relay.keep_max} 件まで）", flush=True)
    web.run_app(relay.app(), host=host, port=port, print=None)


if __name__ == "__main__":
    main()
