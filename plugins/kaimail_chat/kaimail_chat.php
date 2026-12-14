<?php

/**
 * Kurage AI Mail — AI に頼む（kaimail_chat）
 *
 * メールを見ているのと同じ画面から、AI（Claude Code）に仕事を頼み、返事・道具の呼び出し・確認の問いを同じ画面で受ける。
 * スマホでも使える。メールを開いた画面やボードのカードから開くと、そのメールの URL が付いた状態で頼める。
 *
 * AI は、このサーバーでは動かない。Claude Code が入っているマシンで中継（cli/kaimail_relay.py）を動かし、
 * 画面（ブラウザ）は中継へ直接つなぐ。このプラグインは、ログイン中の人に短い期限の通行証を出す（中継と共有する合言葉で署名）。
 * 合言葉そのものは画面に出さない。
 *
 * 声でも話せる（聞き取りはブラウザの音声認識。読み上げは端末の声か、中継に設定した読み上げのサーバー）。
 *
 * やりとりは1件ごとに URL が付き（…&_action=plugin.kaimail_chat&_id=<番号>）、メールサーバーの専用フォルダ（既定 kaimail-chat）にも
 * 1件1通で残る。別の AI のセッションは、その URL を道具（cli/kaimail_chat.py・MCP の kaimail_chat）に渡して読める。
 *
 * プラグイン kaimail（ボード）・kaimail_playbook（手順書）が入っていれば、行き来のリンクが出る。単独でも動く。
 */
class kaimail_chat extends rcube_plugin
{
    public $task = 'mail';

    #[\Override]
    public function init()
    {
        $this->load_config();
        $rcmail = rcmail::get_instance();
        $this->register_action('plugin.kaimail_chat', [$this, 'page']);
        $this->register_action('plugin.kaimail_chat_token', [$this, 'token_action']);
        $this->register_action('plugin.kaimail_chat_mail', [$this, 'mail_action']);
        if ($rcmail->task === 'mail' && in_array((string) $rcmail->action, ['', 'show', 'preview'], true)) {
            $this->include_script('kaimail_chat.js');
            $this->include_stylesheet('kaimail_chat.css');
        }
    }

    private function relay(): string
    {
        return rtrim((string) rcmail::get_instance()->config->get('kaimail_chat_relay_url', ''), '/');
    }

    private function secret(): string
    {
        return (string) rcmail::get_instance()->config->get('kaimail_chat_secret', '');
    }

    /** 通行証: base64url(JSON {"u": ログイン名, "e": 期限}) . "." . HMAC-SHA256 の16進。中継（kaimail_relay.py）が同じ合言葉で確かめる */
    private function token(): array
    {
        $rcmail = rcmail::get_instance();
        $minutes = max(5, (int) $rcmail->config->get('kaimail_chat_token_minutes', 60));
        $exp = time() + $minutes * 60;
        $body = rtrim(strtr(base64_encode(json_encode(['u' => (string) $rcmail->get_user_name(), 'e' => $exp])), '+/', '-_'), '=');
        return ['token' => $body . '.' . hash_hmac('sha256', $body, $this->secret()), 'exp' => $exp];
    }

    public function token_action()
    {
        header('Content-Type: application/json; charset=UTF-8');
        header('Cache-Control: no-store');
        if ($this->relay() === '' || strlen($this->secret()) < 24) {
            echo json_encode(['ok' => false, 'error' => '中継の設定がありません']);
            exit;
        }
        echo json_encode(['ok' => true] + $this->token());
        exit;
    }

    /**
     * 頼む画面の上に出すメール（件名・差出人・宛先・日付・本文）。GET _uid・_mbox。読むだけで、既読の印も付けない（本文は BODY.PEEK で取る）。
     * 本文はテキストで返す（HTML だけのメールは文字に直す）。長いものは途中で切る
     */
    public function mail_action()
    {
        header('Content-Type: application/json; charset=UTF-8');
        header('Cache-Control: no-store');
        $uid = (string) rcube_utils::get_input_value('_uid', rcube_utils::INPUT_GET);
        $mbox = (string) rcube_utils::get_input_value('_mbox', rcube_utils::INPUT_GET);
        if (!preg_match('/^\d+$/', $uid)) {
            echo json_encode(['ok' => false, 'error' => 'メールの番号がありません']);
            exit;
        }
        $mbox = $mbox !== '' ? $mbox : 'INBOX';
        $mid = trim((string) rcube_utils::get_input_value('_mid', rcube_utils::INPUT_GET, true));   // true: <…> をタグとして消さない
        $mid = preg_match('/^<[^<>\s"]{3,250}>$/', $mid) ? $mid : '';
        $subj = trim((string) rcube_utils::get_input_value('_subj', rcube_utils::INPUT_GET));
        $open = static function ($u, $f) {
            try {
                $m = new rcube_message($u, $f);
                return empty($m->headers) ? null : $m;
            } catch (Throwable $e) {
                return null;
            }
        };
        $msg = $open($uid, $mbox);
        if ($msg && $mid !== '' && (string) ($msg->headers->messageID ?? '') !== $mid) {
            $msg = null;   // 同じ番号に別のメールが入っている
        }
        if (!$msg && ($mid !== '' || $subj !== '')) {
            // 処理が済んで別のフォルダへ移したメール: Message-ID（無ければ件名が同じもの）で全部のフォルダを探す
            $found = $this->find_moved($mid, $subj);
            if ($found) {
                [$uid, $mbox] = $found;
                $msg = $open($uid, $mbox);
            }
        }
        if (!$msg) {
            echo json_encode(['ok' => false, 'error' => 'このメールが見つかりません（消した・別のアカウントのメールなど）']);
            exit;
        }
        $limit = max(2000, (int) rcmail::get_instance()->config->get('kaimail_chat_mail_chars', 20000));
        $body = (string) $msg->first_text_part();
        $body = str_replace(["\r\n", "\r"], "\n", $body);
        $cut = mb_strlen($body) > $limit;
        $dec = static fn ($v) => trim(rcube_mime::decode_header((string) $v, $msg->headers->charset ?? null));
        echo json_encode([
            'ok' => true,
            'uid' => $uid,
            'mbox' => $mbox,
            'mid' => (string) ($msg->headers->messageID ?? ''),
            'subject' => (string) $msg->subject,
            'from' => $dec($msg->headers->from ?? ''),
            'to' => $dec($msg->headers->to ?? ''),
            'cc' => $dec($msg->headers->cc ?? ''),
            'date' => (string) ($msg->headers->date ?? ''),
            'body' => $cut ? mb_substr($body, 0, $limit) : $body,
            'cut' => $cut,
            'attachments' => array_values(array_filter(array_map(static fn ($p) => (string) ($p->filename ?? ''), (array) $msg->attachments))),
        ], JSON_UNESCAPED_UNICODE);
        exit;
    }

    /** Message-ID か件名で、購読している全部のフォルダからメールを探す。いちばん新しいものの [uid, フォルダ] */
    private function find_moved(string $mid, string $subj): ?array
    {
        $storage = rcmail::get_instance()->get_storage();
        $folders = (array) $storage->list_folders_subscribed('', '*', 'mail');
        if (!$folders) {
            return null;
        }
        $crit = $mid !== '' ? 'HEADER MESSAGE-ID ' . rcube_imap_generic::escape($mid) : 'CHARSET UTF-8 HEADER SUBJECT ' . rcube_imap_generic::escape($subj);
        $best = null;
        // 1本の接続のままフォルダを順に探す（Roundcube の複数フォルダ検索はフォルダごとに接続を張り、サーバーが詰まる）
        foreach ($folders as $f) {
            if ($f === 'INBOX' || preg_match('/(^|\.)(Trash|Junk|Spam|ゴミ箱|迷惑メール)$/u', $f)) {
                continue;   // 受信箱は番号で見た。ゴミ箱は探さない
            }
            try {
                $uids = (array) $storage->search_once($f, $crit)->get();
            } catch (Throwable $e) {
                continue;
            }
            foreach (array_slice($uids, -20) as $u) {
                $hd = $storage->get_message_headers($u, $f);
                if (!$hd) {
                    continue;
                }
                // 件名で探したときは、件名がまったく同じものだけ（部分一致で別のメールを拾わない）
                if ($mid === '' && trim(rcube_mime::decode_header((string) $hd->subject, $hd->charset ?? null)) !== $subj) {
                    continue;
                }
                $t = (int) ($hd->timestamp ?? 0);
                if (!$best || $t > $best[2]) {
                    $best = [(string) $u, $f, $t];
                }
            }
            if ($best && $mid !== '') {
                break;   // Message-ID は1通に決まる
            }
        }
        return $best ? [$best[0], $best[1]] : null;
    }

    public function page()
    {
        $rcmail = rcmail::get_instance();
        $h = static fn ($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $plugins = (array) $rcmail->config->get('plugins');
        $ready = $this->relay() !== '' && strlen($this->secret()) >= 24;
        $id = (string) rcube_utils::get_input_value('_id', rcube_utils::INPUT_GET);
        $uid = (string) rcube_utils::get_input_value('_uid', rcube_utils::INPUT_GET);
        $mbox = (string) rcube_utils::get_input_value('_mbox', rcube_utils::INPUT_GET);
        // メールの画面・ボードのカードから開いたとき: そのメールの件名を出し、URL を付けて頼めるようにする
        $mail = null;
        if ($id === '' && preg_match('/^\d+$/', $uid)) {
            $mbox = $mbox !== '' ? $mbox : 'INBOX';
            $subject = '';
            try {
                $hd = $rcmail->get_storage()->get_message_headers($uid, $mbox);
                $subject = $hd ? rcube_mime::decode_header((string) $hd->subject, $hd->charset ?? null) : '';
            } catch (Throwable $e) {
                $subject = '';
            }
            $mail = ['uid' => $uid, 'mbox' => $mbox, 'subject' => $subject];
        }
        $cfg = [
            'ready' => $ready,
            'relay' => $this->relay(),
            'user' => (string) $rcmail->get_user_name(),
            'id' => preg_match('/^[0-9a-f]{6,32}$/', $id) ? $id : '',
            'mail' => $mail,
        ] + ($ready ? $this->token() : ['token' => '', 'exp' => 0]);
        header('Content-Type: text/html; charset=UTF-8');
        header('X-Robots-Tag: noindex, nofollow');
        header('Cache-Control: no-store');
        $self = './?_task=mail&amp;_action=plugin.kaimail_chat';
        echo '<!DOCTYPE html><html lang="ja"><head><meta charset="UTF-8">'
            . '<meta name="viewport" content="width=device-width,initial-scale=1,interactive-widget=resizes-content">'
            . '<meta name="robots" content="noindex,nofollow"><title>AI に頼む - Kurage AI Mail</title>'
            . '<link rel="stylesheet" href="plugins/kaimail_chat/page.css?v=6"></head><body>'
            . '<header class="kc-head"><a class="kc-back" href="./?_task=mail&amp;_mbox=INBOX">← 受信箱</a>'
            . (in_array('kaimail', $plugins, true) ? '<a class="kc-back" href="./?_task=mail&amp;_action=plugin.kaimail">ボード</a>' : '')
            . (in_array('kaimail_playbook', $plugins, true) ? '<a class="kc-back" href="./?_task=mail&amp;_action=plugin.kaimail_playbook">手順書</a>' : '')
            . '<h1><a href="' . $self . '">AI に頼む</a></h1>'
            . '<button type="button" class="kc-list-btn" id="kc-list-btn">一覧</button>'
            . '<a class="kc-new" href="' . $self . '">＋ 新しく頼む</a></header>'
            . '<div class="kc-wrap">'
            . '<aside class="kc-list" id="kc-list"><h2>これまでのやりとり</h2><div id="kc-threads"><p class="kc-empty">読み込んでいます…</p></div></aside>'
            . '<main class="kc-chat">'
            . '<div class="kc-title" id="kc-title" hidden><span id="kc-title-text"></span><button type="button" id="kc-copy" class="kc-copy">このやりとりの URL をコピー</button></div>'
            . '<section class="kc-mv" id="kc-mv" hidden><div class="kc-mv-head"><span class="kc-mv-label">メール</span><b id="kc-mv-subj"></b>'
            . '<a id="kc-mv-open" class="kc-mv-open" href="#">開く</a>'
            . '<button type="button" id="kc-mv-toggle" class="kc-mv-toggle" aria-expanded="true" aria-controls="kc-mv-main">本文を隠す</button></div>'
            . '<div id="kc-mv-main"><div class="kc-mv-meta" id="kc-mv-meta"></div><pre class="kc-mv-body" id="kc-mv-body"></pre></div></section>'
            . '<div class="kc-log" id="kc-log" aria-live="polite">'
            . ($ready ? '' : '<p class="kc-error">中継の設定がまだありません。プラグインの設定（kaimail_chat_relay_url と kaimail_chat_secret）を入れてください。</p>')
            . '</div>'
            . '<form class="kc-input" id="kc-form" autocomplete="off">'
            . '<div class="kc-mail" id="kc-mail" hidden></div>'
            . '<div class="kc-voice-status" id="kc-voice-status" hidden></div>'
            . '<div class="kc-row"><button type="button" id="kc-mic" class="kc-mic" hidden aria-pressed="false" title="声で話す">声で話す</button><textarea id="kc-text" rows="1" placeholder="AI に頼むことを書く" aria-label="AI に頼むこと"' . ($ready ? '' : ' disabled') . '></textarea>'
            . '<button type="button" id="kc-stop" class="kc-send kc-stop" hidden>止める</button>'
            . '<button type="submit" id="kc-send" class="kc-send"' . ($ready ? '' : ' disabled') . '>送る</button></div>'
            . '<div class="kc-opts"><label class="kc-opt"><input type="checkbox" id="kc-enter" checked> Enter で送る（改行は Shift+Enter）</label>'
            . '<label class="kc-opt kc-opt-voice">返事の読み上げ <select id="kc-speak"><option value="off">しない</option><option value="device">端末の声</option></select></label></div>'
            . '</form></main></div>'
            . '<script id="kc-cfg" type="application/json">' . json_encode($cfg, JSON_UNESCAPED_UNICODE | JSON_HEX_TAG | JSON_HEX_AMP) . '</script>'
            . '<script src="plugins/kaimail_chat/page.js?v=6"></script></body></html>';
        exit;
    }
}
