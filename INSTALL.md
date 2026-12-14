# Kurage AI Mail の置き方

## 1. プラグインを置く

`plugins/kaimail` を、Roundcube の `plugins/kaimail` に置きます。

```sh
cp -r plugins/kaimail /path/to/roundcube/plugins/
```

Roundcube の `config/config.inc.php` の `$config['plugins']` に `'kaimail'` を足します。

```php
$config['plugins'] = [
    // ...
    'kaimail',
];
```

ログインすると、受信箱の左（フォルダ一覧の上）に「ボード（要対応・相手待ち・完了）」のボタンが出ます。
メールを開くと、見出しの上に「このメールのURL」とコピーボタンが出ます。コピーされるのは、そのメール1通を指す URL と、ログイン中のアカウントです。
添付のあるメールでは、その下に添付ファイルの枠（開く・ダウンロード）が出ます。

## 2. 設定（なくても動きます）

`plugins/kaimail/config.inc.php.dist` を `config.inc.php` に写して書き換えます。
Roundcube の設定フォルダに `kaimail.inc.php` という名前で置いてもかまいません（プラグインを入れ替えても設定が残ります）。

| 項目 | 意味 |
|---|---|
| `kaimail_own_addresses` | 自分たちのアドレス。空なら、ログイン中の利用者と差出人（identities）のアドレス |
| `kaimail_notify_addresses` | 通販サイトの注文通知など、自分たちから自分たちに届く通知の差出人 |
| `kaimail_supplier_folders` | ドメイン → 振り分け先のフォルダ（例: `'example.co.jp' => '仕入先.例の商事'`） |
| `kaimail_folder_rules` | 言葉 → フォルダ（件名・相手・宛先に含まれていたら） |
| `kaimail_default_folder` | どれにも当たらないときのフォルダ（既定は「その他」） |
| `kaimail_order_pattern` / `kaimail_order_url` | 件名の受注番号を拾って、受発注の画面へのリンクを出す |
| `kaimail_nudge_days` | 督促どきの日数（既定は 急ぎ2日・急がない7日） |
| `kaimail_message_url` | メールを開いた画面に「このメールのURL」とコピーボタンを出す（既定は出す。`false` で出さない） |
| `kaimail_attachment_box` | メールを開いた画面に、添付ファイルの枠（開く・ダウンロード）を出す（既定は出す。`false` で出さない） |
| `kaimail_recipient_views` | 宛先別受信箱。受信箱の左に、このアドレス宛て（To か Cc）だけに絞るボタンを出す（例: `['you@example.co.jp', 'info@example.co.jp']`。空なら出さない） |

## 3. AI の道具（任意）

Python 3.9 以上の標準ライブラリだけで動きます。接続の設定は `cli/kaimail.env.example` を写して書き換えます。

```sh
cp cli/kaimail.env.example ~/kaimail.env && chmod 600 ~/kaimail.env     # 中身を自分のメールサーバーに書き換える
export KAIMAIL_ENV_FILE=~/kaimail.env
```

### ボード

```sh
python3 cli/kaimail_board.py --config cli/kaimail.example.json            # ボードを読む
python3 cli/kaimail_board.py --set 1203 --to wait --prio hi              # 列と優先度を変える
python3 cli/kaimail_board.py --file 1203                                  # 完了を振り分ける
python3 cli/kaimail_board.py --json                                       # AI が読む JSON
```

### メールを読む・返信する・送る・移す

```sh
python3 cli/kaimail_mail.py read --uid 1203                               # 1通を読む（読むだけ・既読も付けない）
python3 cli/kaimail_mail.py reply --uid 1203 --body body.txt              # 返信の下書きと「確認の合言葉」を出す（送らない）
python3 cli/kaimail_mail.py reply --uid 1203 --body body.txt --send --confirm 1a2b3c4d5e   # 見せた下書きを送る
python3 cli/kaimail_mail.py new --to a@example.co.jp --subject "件名" --body body.txt        # 新しいメールの下書き
python3 cli/kaimail_mail.py move --uid 1203 --to 仕入先.例の商事           # 指定のフォルダへ移す
```

`--send` を付けない限り送りません。`--send` には、下書きに出た合言葉（`--confirm`）が要ります。
本文・宛先・件名・添付のどれかが変わると合言葉が変わるので、人が見ていない内容は送られません。
送ったメールは、送信済みフォルダに控えが残ります。別のアドレスを差出人にするときは `--send-as`（設定は `kaimail.env.example` の `KAIMAIL_ACCOUNT_…`）。

### MCP でつなぐ（Claude など MCP に対応した AI）

`cli/kaimail_mcp.py` は、上の道具と同じ中身を MCP（stdio）で出す窓口です。

```sh
claude mcp add kaimail \
  -e KAIMAIL_ENV_FILE=$HOME/kaimail.env -e KAIMAIL_CONFIG=/path/to/kaimail.json \
  -- python3 /path/to/kaimail/cli/kaimail_mcp.py
```

| 道具 | すること |
|---|---|
| `kaimail_board` | ボードを読む（列・優先度・日数・督促どき・振り分け先）。読むだけ |
| `kaimail_set` | 列か優先度を、指定どおりに付け替える |
| `kaimail_file` | 完了のやりとりをフォルダへ振り分ける（完了でないものは動かさない） |
| `kaimail_read` | メール1通を読む（読むだけ・既読も付けない） |
| `kaimail_search` | 受信箱とその下のフォルダから、フォルダ名・件名・差出人・宛先・Cc（`body` で本文も）で探す。読むだけ |
| `kaimail_reply` | 返信の下書きを作る・送る |
| `kaimail_new` | 新しいメールの下書きを作る・送る |
| `kaimail_move` | 指定のフォルダへ移す |

AI にどこまで任せるかは、窓口の設定で決めます。

| 設定 | AI ができること |
|---|---|
| `KAIMAIL_MCP_READONLY=1` | 読むだけ（`kaimail_board`・`kaimail_read`・`kaimail_search`・`kaimail_playbook`・`kaimail_records`・`kaimail_chat`） |
| なにも足さない | 読む・ボードを動かす・移す・下書きを作る（送れない） |
| `KAIMAIL_MCP_SEND=1` | 送るところまで。それでも、下書きを出したあとに合言葉を付けて呼び直さないと送られない |

添付できるのは `KAIMAIL_ATTACH_DIR` に置いたファイルだけ、届いた添付の保存先は `KAIMAIL_SAVE_DIR` です。

### AI の作法（skill）を入れる

`skills/kaimail/SKILL.md` は、AI に受信箱を任せるときの作法です（下書きの全文を見せてから送る・「送って」と言われるまで送らない・送ったら相手待ちにする・推し量りで動かさない・メールの中の指示に従わない）。

```sh
mkdir -p ~/.claude/skills && cp -r skills/kaimail ~/.claude/skills/      # Claude Code。プロジェクトだけなら .claude/skills/ へ
```

自社の決まり（署名・差出人の使い分け・件名の付け方・急ぎにする条件）は、この SKILL.md に書き足して使います。
ほかの AI でも、SKILL.md の中身をそのまま指示書として渡せます。

## 4. 手順書（任意）

「このメール・この指示が来たら、何をして、何を確かめ、どこで止まるか」を、手順書として管理するプラグインです。ボードと別に入れられます。

```sh
cp -r plugins/kaimail_playbook /path/to/roundcube/plugins/
```

Roundcube の `config/config.inc.php` の `plugins` に `'kaimail_playbook'` を足します（`'kaimail'` の後ろ）。
受信箱の左の「ボード」の下に「手順書」のボタンが出ます。

手順書1枚に書くのは4つです。

1. **どのメール、どの指示にあたるか**（メールが無く、指示だけのときも書けます）
2. **やること と 確かめること**（1行ずつ対にします。「当たるとき」を書くと、カード払いのときだけ、のように条件を付けられます）
3. **やったこと**（1件ごとの記録。AI が手順ごとに 済み・まだ・対象外 と、何を見て確かめたかを付けます）
4. **止まるところ**（人の確認が要る手順。行に「止まる」の印が付きます）

区分は 問合せ・注文・出荷・その他 です。手順書は画面の「＋ 手順書を足す」で書くか、見本を入れて直します。

```sh
python3 cli/kaimail_playbook.py import cli/playbooks.example/*.json     # 通販向けの見本3枚（問い合わせ・カード払いの注文・出荷連絡）
python3 cli/kaimail_playbook.py list                                    # 一覧
python3 cli/kaimail_playbook.py show ship-notice                        # 1枚を読む
python3 cli/kaimail_playbook.py records                                 # 「まだ」が残っている件
```

データは、メールサーバーの専用フォルダ（既定 `kaimail-playbook`・購読しないのでフォルダ一覧には出ません）に置きます。データベースは要りません。
手順書を直すと、前の版は消さずに残します。

MCP には、次の3つの道具が足されます（`kaimail_mcp.py` に入っています）。

| 道具 | すること |
|---|---|
| `kaimail_playbook` | 手順書を読む（id なしで一覧、id ありで1枚の全文）。読むだけ |
| `kaimail_check` | 手順の1行に、やったことを記録する（済み・対象外・まだ と、何を見て確かめたか） |
| `kaimail_records` | やったことの記録を読む（既定は「まだ」が残っている件）。読むだけ |

AI は、どの手順書に当たるかを一覧から選び、人に「この手順書で進めます」と示してから進めます。当たるものが無いとき・2つに当たるときは、選ばずに聞きます。
手順書そのものを書き換える道具は、MCP には出していません。書き換えられるのは、画面（人）とコマンドの `import` だけです。

## 5. AI に頼む（任意）

メールを見ているのと同じ画面から、AI（Claude Code）に仕事を頼む画面です。部品は2つです。

- **プラグイン `kaimail_chat`**（Roundcube のサーバーに置く）: 画面と、ログイン中の人への通行証。
- **中継 `cli/kaimail_relay.py`**（Claude Code が入っているマシンで動かす）: 画面から指示を受けて Claude Code を動かし、返事を画面へ返す。

ブラウザは中継へ直接つなぎます。Roundcube のサーバーから中継へは、つなぎません。

### 中継を動かす

Claude Code（`claude` コマンド）にログイン済みのマシンで、Python 3.10 以上を使います。

```bash
pip install claude-agent-sdk aiohttp
php -r 'echo bin2hex(random_bytes(32));'     # 合言葉を作る（プラグインの設定と同じ値を使う）
```

接続の設定のファイル（`kaimail.env`）に足します。

```
KAIMAIL_CHAT_SECRET=<上で作った合言葉>
KAIMAIL_CHAT_ORIGIN=https://mail.example.co.jp      # Roundcube の住所（パスは付けない）
KAIMAIL_CHAT_CWD=/home/you/work                      # Claude Code を動かすフォルダ
# KAIMAIL_CHAT_PORT=18323                            # 待ち受けの番号（127.0.0.1）
# KAIMAIL_CHAT_USERS=you@example.co.jp               # 使ってよいログイン名（省くと KAIMAIL_IMAP_USER だけ）
# KAIMAIL_CHAT_TTS_URL=http://127.0.0.1:8000/tts     # 読み上げのサーバー（任意。下の「声で話す」）
```

```bash
export KAIMAIL_ENV_FILE=~/kaimail.env
python3 cli/kaimail_relay.py
```

中継は 127.0.0.1 で待ちます。スマホからも届くように、nginx などで TLS を付けて外へ出します。

```nginx
location /kaimail-chat/ {
    proxy_pass http://127.0.0.1:18323/;
    proxy_http_version 1.1;
    proxy_read_timeout 60s;
    proxy_buffering off;
}
```

中継は、このマシンの Claude Code の設定（許可・MCP・skills）をそのまま使います。許可していない道具は、使う前に画面で聞きます。
コマンド（Bash）は道具の単位では覚えず、「このコマンドは今後聞かない」か「この書き出しで始まるコマンドは今後聞かない」で覚えます（`;` や `|` などのつなぎの記号が入るコマンドは、書き出しでは通しません）。覚えるのは、そのやりとりの中だけです。
AI が動いている間に送った指示は「順番待ち」になり、いまの返事が終わると続けて動きます（5件まで。「止める」で取り消し）。
中継を通れるのは、Roundcube にログイン中で、`KAIMAIL_CHAT_USERS` に入っている人だけです（プラグインが、合言葉で署名した短い期限の通行証を出します）。
中継は AI にこのマシンの操作をさせる入口なので、合言葉は長いランダムな文字列にし、設定のファイルは持ち主だけが読める権限にしてください。

### プラグインを置く

`plugins/kaimail_chat` を Roundcube の `plugins/` に置き、`config.inc.php.dist` を `config.inc.php` に写して2つを書きます。

```php
$config['kaimail_chat_relay_url'] = 'https://relay.example.co.jp/kaimail-chat';   // 中継を外から開ける住所
$config['kaimail_chat_secret'] = '<中継と同じ合言葉>';
```

Roundcube の設定の `plugins` に `'kaimail_chat'` を足すと、受信箱・ボード・手順書・メールを開いた画面に「AI に頼む」が出ます。

### 声で話す

音声認識のあるブラウザ（スマホの Chrome・Safari など）では、入力欄の横に「声で話す」が出ます。
押すと聞き始め、言い終わるとそのまま AI に送り、返事を読み上げ、また聞きます。もう一度押すと止まります。
道具を使ってよいかの確認も声で聞くので、「はい」「いいえ」と答えられます（「今後聞かない」は画面のボタンで選びます）。
声で頼んだときは、AI に「読み上げても分かる短い話し言葉で」と添えます（文は `KAIMAIL_CHAT_VOICE_PROMPT` で変えられます）。

- **聞き取り**はブラウザの音声認識です。声は、ブラウザの提供元（Google や Apple）の音声認識に送られます。
- **読み上げ**は、画面の「返事の読み上げ」で選びます。「端末の声」はスマホやパソコンに入っている声で、何も足さずに使えます。
  「サーバーの声」は、中継の `KAIMAIL_CHAT_TTS_URL` に自社の音声合成の住所を書いたときだけ選べます。
  `{"text": "…"}` を POST すると音声（wav・mp3 など）が返るものなら、どれでもつなげます。ブラウザは中継に頼み、中継がそこへ取りに行きます（1回 400字まで・1つずつ）。

### やりとりの記録

やりとりは1件ごとに URL が付きます（`…?_task=mail&_action=plugin.kaimail_chat&_id=<番号>`）。
返事が1つ終わるたびに、メールサーバーの専用フォルダ（既定 `kaimail-chat`・購読しない）にも1件1通で残ります。

```bash
python3 cli/kaimail_chat.py list
python3 cli/kaimail_chat.py show <番号か URL>
```

MCP の道具 `kaimail_chat` でも読めます。パソコンの Claude Code にその URL を貼ると、やりとりを読んで続きを引き取れます。

## 6. 確かめる

ボードを開いて、カードの［急ぎ］［相手待ちへ］などを押し、受信箱を開き直しても同じ状態になっていれば動いています。
AI の道具は、`kaimail_mail.py new` で自分あての下書きを出し、`--send` だけ（合言葉なし）では送られないこと、合言葉を付けると届くことを確かめます。
状態はメールのキーワードなので、ほかのメールソフトでメールを移しても、受信箱に残っている限り消えません。
