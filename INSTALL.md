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

## 3. AI の道具（任意）

```sh
export KAIMAIL_IMAP_HOST=imap.example.co.jp KAIMAIL_IMAP_USER=you@example.co.jp KAIMAIL_IMAP_PASS='...'
python3 cli/kaimail_board.py --config cli/kaimail.example.json            # ボードを読む
python3 cli/kaimail_board.py --set 1203 --to wait --prio hi              # 列と優先度を変える
python3 cli/kaimail_board.py --file 1203                                  # 完了を振り分ける
python3 cli/kaimail_board.py --json                                       # AI が読む JSON
```

AI（Claude Code など）には、たとえば次のように決まりを渡します。

> メールに返信したら、その場で `kaimail_board.py --set <uid> --to wait` で相手待ちにする。
> 受注番号のある件は `--prio hi`、価格表やカタログのお願いは `--prio low`。
> 列や優先度を推し量りでまとめて変えない。

### MCP でつなぐ（Claude など MCP に対応した AI）

`cli/kaimail_mcp.py` は、上の道具と同じ中身を MCP（stdio）で出す窓口です。Python の標準ライブラリだけで動きます。

```sh
claude mcp add kaimail \
  -e KAIMAIL_IMAP_HOST=imap.example.co.jp -e KAIMAIL_IMAP_USER=you@example.co.jp -e KAIMAIL_IMAP_PASS='...' \
  -e KAIMAIL_CONFIG=/path/to/kaimail.json \
  -- python3 /path/to/kaimail/cli/kaimail_mcp.py
```

| 道具 | すること |
|---|---|
| `kaimail_board` | ボードを読む（列・優先度・日数・督促どき・振り分け先）。読むだけ |
| `kaimail_set` | 列か優先度を、指定どおりに付け替える |
| `kaimail_file` | 完了のやりとりをフォルダへ振り分ける（完了でないものは動かさない） |

読むだけにしたいときは `-e KAIMAIL_MCP_READONLY=1` を足すと、`kaimail_board` だけになります。

## 4. 確かめる

ボードを開いて、カードの［急ぎ］［相手待ちへ］などを押し、受信箱を開き直しても同じ状態になっていれば動いています。
状態はメールのキーワードなので、ほかのメールソフトでメールを移しても、受信箱に残っている限り消えません。
