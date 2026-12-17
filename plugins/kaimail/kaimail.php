<?php

/**
 * Kurage AI Mail — Roundcube に「ボード」を足すプラグイン。メールで動く看板方式のタスク管理（株式会社エクスブリッジ）
 *
 * 2026-12-04 ユーザー指示「看板方式のタスク管理を、roundcubeの機能として、メール駆動のタスク管理機能として実装する」
 * 「アクション必要なメール、こちらが相手のアクションを待ってるメール。タスク終わらせて、受信箱振り分けていいと判断させる機能」
 *
 * 受信箱のメールを「やりとり」（Message-ID / In-Reply-To / References でつながるかたまり）にまとめ、
 * 1件を1枚のカードにして「要対応」「相手待ち」「完了」の3列に並べる。
 * 列は人が決める（ボードで動かす・AI に指示して kmail/scripts/board.py で変える）。自動では決めない。
 * 列は IMAP の印（キーワード）kb_todo / kb_wait / kb_done で、やりとりの全部のメールに付ける。
 * 印の無いやりとりは、自分たち以外から届いたメールがあれば「要対応」、こちらから送っただけなら「相手待ち」に出る（2026-12-07）。
 * 印は最後に相手から届いたメールで見るので、相手から新しく届くと要対応に戻る。
 * メールを開いた画面には、その1通を指す URL とコピーボタンを出す（AI に「このメール」と渡すため。設定 kaimail_message_url で消せる・2026-12-07）。
 * 完了のカードは「振り分ける」で受信箱からフォルダへ移す（行き先は設定 config.inc.php の決まり。項目は config.inc.php.dist）。
 * 受信箱の左には「宛先別受信箱」（設定 kaimail_recipient_views のアドレス宛てだけに絞るボタン）、メールを開いた画面には添付ファイルを
 * 「開く」「ダウンロード」のボタンで出す枠（設定 kaimail_attachment_box）も出す（自社の Roundcube で使っていた部品を製品に入れた・2026-12-07）。
 *
 * 優先度（2026-12-04 ユーザー指示「「急ぎ／通常／急がない」の3段階、督促の目安は、日数は急ぎ2日と急がない7日で」）:
 * IMAP の印 kb_hi（急ぎ）/ kb_low（急がない）。印が無ければ通常。これも人（と AI への指示）が付ける。自動では決めない。
 * やりとりのどれか1通に付いていればそのやりとりの優先度（相手から新しく届いても優先度は残る）。
 * 列の中は 急ぎ → 通常 → 急がない（たたむ）の順。相手待ちの列では、最後のメールから 急ぎ2日・急がない7日で「督促どき」を出す
 * （通常は従来どおり3日で日数が赤くなる）。表示だけで、列や印は変えない。
 */
class kaimail extends rcube_plugin
{
    public $task = 'mail';

    private const STATE_FLAGS = ['kb_todo', 'kb_wait', 'kb_done'];
    private const PRIO_FLAGS = ['hi' => 'kb_hi', 'low' => 'kb_low'];
    private const PRIO_RANK = ['hi' => 0, 'normal' => 1, 'low' => 2];
    private const PRIO_NAME = ['hi' => '急ぎ', 'normal' => '通常', 'low' => '急がない'];

    /** 設定（config.inc.php。項目と意味は config.inc.php.dist）。売り物にするため環境に依存するものはすべてここ（2026-12-04） */
    private array $cfg = [];

    #[\Override]
    public function init()
    {
        $this->load_config();
        $c = rcmail::get_instance()->config;
        $this->cfg = [
            'own' => array_map('strtolower', (array) $c->get('kaimail_own_addresses', [])),
            'notify' => array_map('strtolower', (array) $c->get('kaimail_notify_addresses', [])),
            'suppliers' => array_change_key_case((array) $c->get('kaimail_supplier_folders', []), CASE_LOWER),
            'rules' => (array) $c->get('kaimail_folder_rules', []),
            'addresses' => array_change_key_case((array) $c->get('kaimail_address_folders', []), CASE_LOWER),
            'default_folder' => (string) $c->get('kaimail_default_folder', 'その他'),
            'order_pattern' => (string) $c->get('kaimail_order_pattern', ''),
            'order_url' => (string) $c->get('kaimail_order_url', ''),
            'order_label' => (string) $c->get('kaimail_order_label', '案件'),
            'nudge' => (array) $c->get('kaimail_nudge_days', ['hi' => 2, 'low' => 7]) + ['hi' => 2, 'low' => 7],
            'stale' => (int) $c->get('kaimail_stale_days', 3),
            'message_url' => (bool) $c->get('kaimail_message_url', true),
            'attachment_box' => (bool) $c->get('kaimail_attachment_box', true),
            'recipient_views' => $this->recipient_views((array) $c->get('kaimail_recipient_views', [])),
        ];
        // ブラウザを閉じてもログインを残す（設定 kaimail_remember_login・2026-12-17）。ログインの確認が済んだあとに必ず呼ばれる ready で、
        // ログインの2つのクッキー（セッションと確認用）を「閉じると消える」ものから session_lifetime の分だけ残るものに出し直す。
        // 使うたびに期限が延びるので、session_lifetime の間まったく使わなかったときだけ切れる。ログアウトすれば消える
        if ((bool) $c->get('kaimail_remember_login', false)) {
            $this->add_hook('ready', [$this, 'remember_login']);
        }
        $this->register_action('plugin.kaimail', [$this, 'page']);
        $this->register_action('plugin.kaimail_set', [$this, 'set_state']);
        $this->register_action('plugin.kaimail_file', [$this, 'file_threads']);
        $this->register_action('plugin.kaimail_note', [$this, 'save_note']);
        $this->register_action('plugin.kaimail_prio', [$this, 'set_prio']);
        $this->register_action('plugin.kaimail_msg', [$this, 'message_thread']);

        $rcmail = rcmail::get_instance();
        $showing = in_array((string) $rcmail->action, ['show', 'preview'], true);
        if ($rcmail->task === 'mail' && (empty($rcmail->action) || $showing)) {
            $this->include_script('kaimail.js');
            $this->include_stylesheet('kaimail.css');
            if ($showing && $this->cfg['message_url']) {
                // メールを開いた画面に、その1通を指す URL とコピーボタンを出す（AI に渡すときにどの受信箱かも分かるよう、アカウントも付ける）
                $rcmail->output->set_env('kaimail_message_url', true);
                $rcmail->output->set_env('kaimail_user', (string) $rcmail->get_user_name());
            }
            if ($showing) {
                // メールを開いた画面に、そのやりとりの列（要対応・相手待ち・完了）を変えるボタンと「振り分ける」を出す（受信箱のメールだけ・2026-12-17）
                $rcmail->output->set_env('kaimail_thread_buttons', true);
            }
            if ($showing && $this->cfg['attachment_box']) {
                $rcmail->output->set_env('kaimail_attachment_box', true);
            }
            if (!$showing && $this->cfg['recipient_views']) {
                $rcmail->output->set_env('kaimail_recipient_views', $this->cfg['recipient_views']);
            }
        }
    }

    /**
     * 宛先別受信箱の設定を、画面に渡す形（表示名と検索の式）にする。
     * 設定は「アドレス」だけ、または ['address' => アドレス, 'label' => 表示名]。メールアドレスの形でないものは捨てる。
     */
    private function recipient_views(array $conf): array
    {
        $out = [];
        foreach ($conf as $v) {
            $addr = strtolower(trim((string) (is_array($v) ? ($v['address'] ?? '') : $v)));
            if (!preg_match('/^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$/', $addr)) {
                continue;
            }
            $label = trim((string) (is_array($v) ? ($v['label'] ?? '') : ''));
            $out[] = ['label' => $label !== '' ? $label : $addr . ' 宛', 'query' => 'to:' . $addr . ' OR cc:' . $addr];
        }
        return $out;
    }

    // ---------------------------------------------------------------- 画面

    public function page()
    {
        $rcmail = rcmail::get_instance();
        $error = null;
        $cols = ['todo' => [], 'wait' => [], 'done' => []];
        try {
            foreach ($this->threads() as $t) {
                $cols[$t['state']][] = $t;
            }
        } catch (Throwable $e) {
            $error = $e->getMessage();
        }
        foreach ($cols as $k => $list) {
            // 急ぎ → 通常 → 急がない。同じ優先度の中は古い（止まっている）順
            usort($list, static fn ($a, $b) => [self::PRIO_RANK[$a['prio']], $a['last_ts']] <=> [self::PRIO_RANK[$b['prio']], $b['last_ts']]);
            $cols[$k] = $list;
        }
        $prefs = $rcmail->user->get_prefs();
        $notes = (array) ($prefs['kaimail_notes'] ?? $prefs['kurage_board_notes'] ?? []); // kurage_board（前の名前）のメモも読む
        $token = $rcmail->get_request_token();
        header('Content-Type: text/html; charset=UTF-8');
        header('X-Robots-Tag: noindex, nofollow');
        echo $this->render($cols, $notes, $token, $error);
        exit;
    }

    private function render(array $cols, array $notes, string $token, ?string $error): string
    {
        $h = static fn ($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $titles = [
            'todo' => ['要対応', 'こちらが動く番。相手から新しく届いたメールはまずここ'],
            'wait' => ['相手待ち', 'こちらが返した・送って返事を待っている'],
            'done' => ['完了', 'やることが済んだ。振り分けると受信箱から消える'],
        ];
        $now = time();
        // 手順書のプラグイン（kaimail_playbook）が入っていれば、カードに「やったこと」の記録を出す
        $playbook = in_array('kaimail_playbook', (array) rcmail::get_instance()->config->get('plugins'), true);
        // 「AI に頼む」のプラグイン（kaimail_chat）が入っていれば、見出しとカードに入口を出す
        $chat = in_array('kaimail_chat', (array) rcmail::get_instance()->config->get('plugins'), true);
        $out = '<!DOCTYPE html><html lang="ja"><head><meta charset="UTF-8">'
            . '<meta name="viewport" content="width=device-width,initial-scale=1">'
            . '<meta name="robots" content="noindex,nofollow">'
            . '<title>ボード - Kurage AI Mail</title>'
            . '<link rel="stylesheet" href="plugins/kaimail/board_page.css?v=4">'
            . ($playbook ? '<link rel="stylesheet" href="plugins/kaimail_playbook/board_cards.css?v=1">' : '')
            . ($chat ? '<link rel="stylesheet" href="plugins/kaimail_chat/board_cards.css?v=1">' : '')
            . '</head><body>'
            . '<header class="kb-head"><a class="kb-back" href="./?_task=mail&amp;_mbox=INBOX">← 受信箱</a>'
            . '<h1><a href="./?_task=mail&amp;_action=plugin.kaimail">ボード</a></h1>'
            . '<span class="kb-sub">受信箱のやりとり ' . array_sum(array_map('count', $cols)) . ' 件</span>'
            . ($playbook ? '<a class="kb-playbook" href="./?_task=mail&amp;_action=plugin.kaimail_playbook">手順書</a>' : '')
            . ($chat ? '<a class="kb-chat" href="./?_task=mail&amp;_action=plugin.kaimail_chat">AI に頼む</a>' : '')
            . '<a class="kb-reload" href="./?_task=mail&amp;_action=plugin.kaimail">更新</a></header>';
        if ($error) {
            $out .= '<p class="kb-error">受信箱を読めませんでした: ' . $h($error) . '</p>';
        }
        $out .= '<main class="kb-board">';
        foreach ($titles as $state => [$title, $desc]) {
            $out .= '<section class="kb-col" data-state="' . $state . '">'
                . '<div class="kb-col-head"><h2>' . $title . ' <span class="kb-count">' . count($cols[$state]) . '</span></h2>'
                . '<p>' . $h($desc) . '</p>';
            if ($state === 'done' && $cols['done']) {
                $out .= '<button type="button" class="kb-file-all">完了をまとめて振り分ける</button>';
            }
            $out .= '</div><div class="kb-cards">';
            $low = array_values(array_filter($cols[$state], static fn ($t) => $t['prio'] === 'low'));
            foreach ($cols[$state] as $t) {
                if ($t['prio'] !== 'low') {
                    $out .= $this->card($t, $state, $notes, $now);
                }
            }
            $out .= '</div>';
            if ($low) {
                $out .= '<details class="kb-lowbox"><summary>急がない ' . count($low) . ' 件</summary><div class="kb-cards">';
                foreach ($low as $t) {
                    $out .= $this->card($t, $state, $notes, $now);
                }
                $out .= '</div></details>';
            }
            $out .= '</section>';
        }
        $out .= '</main>'
            . '<script>window.KB_TOKEN=' . json_encode($token) . ';</script>'
            . '<script src="plugins/kaimail/board_page.js?v=2"></script>'
            . ($playbook ? '<script src="plugins/kaimail_playbook/board_cards.js?v=1"></script>' : '')
            . ($chat ? '<script src="plugins/kaimail_chat/board_cards.js?v=1"></script>' : '')
            . '</body></html>';
        return $out;
    }

    private function card(array $t, string $state, array $notes, int $now): string
    {
        $h = static fn ($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $days = (int) floor(($now - $t['last_ts']) / 86400);
        $prio = $t['prio'];
        $nd = $this->cfg['nudge'];
        $nudge = $state === 'wait' && isset($nd[$prio]) && $days >= (int) $nd[$prio];
        $old = $state !== 'done' && $prio === 'normal' && $days >= $this->cfg['stale'];
        $classes = 'kb-card kb-p-' . $prio . ($old || $nudge ? ' kb-old' : '');
        $note = $notes[$t['root']] ?? '';
        $out = '<article class="' . $classes . '" draggable="true" data-root="' . $h($t['root']) . '" data-uids="' . $h(implode(',', $t['uids'])) . '">'
            . '<div class="kb-card-top"><span class="kb-who">' . ($prio !== 'normal' ? '<span class="kb-prio kb-prio-' . $prio . '">' . self::PRIO_NAME[$prio] . '</span> ' : '') . $h($t['who']) . '</span>'
            . '<span class="kb-days" title="最後のメール ' . $h(date('Y-m-d H:i', $t['last_ts'])) . '">' . ($days > 0 ? $days . '日' : '今日') . '</span></div>'
            . ($nudge ? '<div class="kb-nudge">督促どき（' . self::PRIO_NAME[$prio] . '・' . (int) ($nd[$prio] ?? 0) . '日を過ぎた）</div>' : '')
            . '<a class="kb-subj" href="./?_task=mail&amp;_mbox=INBOX&amp;_uid=' . (int) $t['open_uid'] . '&amp;_action=show" target="_blank" rel="noopener">' . $h($t['subject']) . '</a>'
            . '<div class="kb-meta">' . (int) $t['count'] . '通・最後は' . ($t['last_ours'] ? 'こちらから' : '相手から') . '</div>';
        foreach ($t['orders'] as $no) {
            $label = $h($this->cfg['order_label'] . ' ' . $no);
            $out .= $this->cfg['order_url'] !== ''
                ? '<a class="kb-order" href="' . $h(str_replace('{no}', rawurlencode($no), $this->cfg['order_url'])) . '" target="_blank" rel="noopener">' . $label . '</a> '
                : '<span class="kb-order">' . $label . '</span> ';
        }
        $out .= '<textarea class="kb-note" rows="1" placeholder="次にやること（メモ）">' . $h($note) . '</textarea>'
            . '<div class="kb-actions">';
        foreach (['todo' => '要対応へ', 'wait' => '相手待ちへ', 'done' => '完了へ'] as $to => $label) {
            if ($to !== $state) {
                $out .= '<button type="button" class="kb-move" data-to="' . $to . '">' . $label . '</button>';
            }
        }
        if ($state === 'done') {
            $out .= '<button type="button" class="kb-file" title="受信箱から ' . $h($t['folder']) . ' へ移す">振り分ける → ' . $h($t['folder']) . '</button>';
        }
        $out .= '</div><div class="kb-prios">';
        foreach (self::PRIO_NAME as $p => $label) {
            $out .= '<button type="button" class="kb-setprio' . ($p === $prio ? ' kb-on' : '') . '" data-prio="' . $p . '">' . $label . '</button>';
        }
        return $out . '</div></article>';
    }

    // ---------------------------------------------------------------- 操作（POST・_token 必須）

    public function set_prio()
    {
        $this->guard();
        $to = rcube_utils::get_input_string('_to', rcube_utils::INPUT_POST);
        $uids = $this->input_uids();
        if (!isset(self::PRIO_RANK[$to]) || !$uids) {
            $this->json(['ok' => false, 'error' => 'bad request'], 400);
        }
        $conn = $this->conn();
        $set = implode(',', $uids);
        foreach (self::PRIO_FLAGS as $f) {
            $conn->unflag('INBOX', $set, $f);
        }
        if (isset(self::PRIO_FLAGS[$to])) {
            $conn->flag('INBOX', $set, self::PRIO_FLAGS[$to]);
        }
        $this->json(['ok' => true]);
    }

    public function set_state()
    {
        $this->guard();
        $to = rcube_utils::get_input_string('_to', rcube_utils::INPUT_POST);
        $uids = $this->input_uids();
        if (!in_array($to, ['todo', 'wait', 'done', 'none'], true) || !$uids) {
            $this->json(['ok' => false, 'error' => 'bad request'], 400);
        }
        $conn = $this->conn();
        $set = implode(',', $uids);
        foreach (self::STATE_FLAGS as $f) {
            $conn->unflag('INBOX', $set, $f);
        }
        if ($to !== 'none') {
            $conn->flag('INBOX', $set, 'kb_' . $to);
        }
        $this->json(['ok' => true]);
    }

    public function file_threads()
    {
        $this->guard();
        $groups = (array) json_decode((string) rcube_utils::get_input_value('_groups', rcube_utils::INPUT_POST, true), true);
        $rcmail = rcmail::get_instance();
        $storage = $rcmail->get_storage();
        $delim = $storage->get_hierarchy_delimiter() ?: '.';
        $byUid = [];
        foreach ($this->threads() as $t) {
            foreach ($t['uids'] as $u) {
                $byUid[$u] = $t;
            }
        }
        $moved = [];
        foreach ($groups as $g) {
            $uids = array_values(array_filter(array_map('intval', explode(',', (string) $g))));
            if (!$uids || !isset($byUid[$uids[0]])) {
                continue;
            }
            $t = $byUid[$uids[0]];
            if ($t['state'] !== 'done') { // 完了の列にあるものだけ動かす
                continue;
            }
            $folder = 'INBOX' . $delim . implode($delim, array_map(
                static fn ($p) => rcube_charset::convert($p, 'UTF-8', 'UTF7-IMAP'),
                explode('.', $t['folder'])
            ));
            if (!$storage->folder_exists($folder)) {
                $storage->create_folder($folder, true);
            }
            if ($storage->move_message($t['uids'], $folder, 'INBOX')) {
                $moved[] = ['subject' => $t['subject'], 'folder' => $t['folder'], 'count' => count($t['uids'])];
            }
        }
        $this->json(['ok' => true, 'moved' => $moved]);
    }

    /**
     * メールを開いた画面のボタン用（2026-12-17 ユーザー「AIに頼むボタンの右側に、完了とか相手待ちとかのステータスを変えるボタンと振分けボタン」）。
     * _uid の1通が入っているやりとりを探し、_op=info でいまの列と振り分け先を返す。_op=set（_to=todo|wait|done）は
     * ボードと同じくやりとりの全部のメールに印を付け直す。_op=file は完了のやりとりだけを、ボードと同じ振り分け先へ移す。
     */
    public function message_thread()
    {
        $this->guard();
        $uid = (int) rcube_utils::get_input_string('_uid', rcube_utils::INPUT_POST);
        $op = (string) rcube_utils::get_input_string('_op', rcube_utils::INPUT_POST);
        $find = function () use ($uid) {
            foreach ($this->threads() as $t) {
                if (in_array($uid, $t['uids'], true)) {
                    return $t;
                }
            }
            return null;
        };
        $t = $uid > 0 ? $find() : null;
        if (!$t) {
            $this->json(['ok' => false, 'error' => 'not in inbox'], 404);
        }
        if ($op === 'set') {
            $to = rcube_utils::get_input_string('_to', rcube_utils::INPUT_POST);
            if (!in_array($to, ['todo', 'wait', 'done'], true)) {
                $this->json(['ok' => false, 'error' => 'bad request'], 400);
            }
            $conn = $this->conn();
            $set = implode(',', $t['uids']);
            foreach (self::STATE_FLAGS as $f) {
                $conn->unflag('INBOX', $set, $f);
            }
            $conn->flag('INBOX', $set, 'kb_' . $to);
            $t = $find() ?: $t;
        } elseif ($op === 'file') {
            if ($t['state'] !== 'done') { // ボードと同じく、完了のやりとりだけを動かす
                $this->json(['ok' => false, 'error' => 'not done', 'state' => $t['state']], 409);
            }
            $storage = rcmail::get_instance()->get_storage();
            $delim = $storage->get_hierarchy_delimiter() ?: '.';
            $folder = 'INBOX' . $delim . implode($delim, array_map(
                static fn ($p) => rcube_charset::convert($p, 'UTF-8', 'UTF7-IMAP'),
                explode('.', $t['folder'])
            ));
            if (!$storage->folder_exists($folder)) {
                $storage->create_folder($folder, true);
            }
            if (!$storage->move_message($t['uids'], $folder, 'INBOX')) {
                $this->json(['ok' => false, 'error' => 'move failed'], 500);
            }
            $this->json(['ok' => true, 'moved' => true, 'folder' => $t['folder'], 'count' => count($t['uids'])]);
        } elseif ($op !== 'info') {
            $this->json(['ok' => false, 'error' => 'bad request'], 400);
        }
        $this->json(['ok' => true, 'state' => $t['state'], 'folder' => $t['folder'], 'count' => count($t['uids'])]);
    }

    public function save_note()
    {
        $this->guard();
        $root = (string) rcube_utils::get_input_value('_root', rcube_utils::INPUT_POST, true);
        $note = trim((string) rcube_utils::get_input_value('_note', rcube_utils::INPUT_POST, true));
        if ($root === '' || mb_strlen($note) > 500) {
            $this->json(['ok' => false, 'error' => 'bad request'], 400);
        }
        $rcmail = rcmail::get_instance();
        $prefs = $rcmail->user->get_prefs();
        $notes = (array) ($prefs['kaimail_notes'] ?? $prefs['kurage_board_notes'] ?? []); // kurage_board（前の名前）のメモも読む
        if ($note === '') {
            unset($notes[$root]);
        } else {
            $notes[$root] = $note;
        }
        // 受信箱に無くなったやりとりのメモは捨てる（200件を超えたら古いものから）
        if (count($notes) > 200) {
            $notes = array_slice($notes, -200, null, true);
        }
        $rcmail->user->save_prefs(['kaimail_notes' => $notes]);
        $this->json(['ok' => true]);
    }

    private function guard(): void
    {
        $rcmail = rcmail::get_instance();
        if (empty($_SESSION['user_id']) || $_SERVER['REQUEST_METHOD'] !== 'POST' || !$rcmail->check_request(rcube_utils::INPUT_POST)) {
            $this->json(['ok' => false, 'error' => 'forbidden'], 403);
        }
    }

    private function input_uids(): array
    {
        $raw = (string) rcube_utils::get_input_string('_uids', rcube_utils::INPUT_POST);
        return array_values(array_filter(array_map('intval', explode(',', $raw))));
    }

    private function json(array $data, int $code = 200): void
    {
        http_response_code($code);
        header('Content-Type: application/json; charset=UTF-8');
        echo json_encode($data, JSON_UNESCAPED_UNICODE);
        exit;
    }

    private function conn(): rcube_imap_generic
    {
        $storage = rcmail::get_instance()->get_storage();
        $storage->check_connection();
        return $storage->conn;
    }

    // ---------------------------------------------------------------- やりとりの組み立て

    private static function ids(?string $v): array
    {
        if (!$v) {
            return [];
        }
        if (preg_match_all('/<([^<>\s]+)>/', $v, $m)) {
            return $m[1];
        }
        return array_filter(preg_split('/\s+/', trim($v)));
    }

    private static function addrs(?string $v, ?string $charset = null): array
    {
        if (!$v) {
            return [];
        }
        $out = [];
        foreach (rcube_mime::decode_address_list($v, null, true, $charset) as $a) {
            if (!empty($a['mailto'])) {
                $out[] = ['mail' => strtolower($a['mailto']), 'name' => $a['name'] ?? ''];
            }
        }
        return $out;
    }

    /** 自分たちのアドレス。設定が無ければ、ログイン中の利用者のアドレスと差出人（identities） */
    private function own(): array
    {
        static $own = null;
        if ($own === null) {
            $own = $this->cfg['own'];
            $user = rcmail::get_instance()->user;
            if (!$own && $user) {
                foreach ((array) $user->list_emails() as $i) {
                    $own[] = strtolower($i['email']);
                }
                if (str_contains((string) $user->get_username(), '@')) {
                    $own[] = strtolower($user->get_username());
                }
            }
            $own = array_values(array_unique(array_merge($own, $this->cfg['notify'])));
        }
        return $own;
    }

    private function threads(): array
    {
        $own = $this->own();
        $notifyBox = $this->cfg['notify'];
        $conn = $this->conn();
        $headers = $conn->fetchHeaders('INBOX', '1:*', false, false, ['MESSAGE-ID', 'REFERENCES', 'IN-REPLY-TO', 'REPLY-TO', 'CC']);
        if ($headers === false) {
            throw new RuntimeException($conn->error ?: 'fetch failed');
        }
        $par = [];
        $find = static function ($x) use (&$par) {
            if (!isset($par[$x])) {
                $par[$x] = $x;
            }
            while ($par[$x] !== $x) {
                $par[$x] = $par[$par[$x]];
                $x = $par[$x];
            }
            return $x;
        };
        $msgs = [];
        foreach ((array) $headers as $hd) {
            $cs = $hd->charset ?: null;
            $from = self::addrs($hd->from, $cs);
            $to = array_merge(self::addrs($hd->to, $cs), self::addrs($hd->cc ?? '', $cs));
            $fr = $from[0]['mail'] ?? '';
            $toMails = array_column($to, 'mail');
            $notify = in_array($fr, $notifyBox, true) && (!$toMails || !array_diff($toMails, $own));
            $ours = in_array($fr, $own, true) && !$notify;
            $cp = [];
            if ($notify) {
                $cp = self::addrs($hd->replyto ?? '', $cs);
            }
            $cp = array_merge($cp, $ours ? $to : $from);
            $cp = array_values(array_filter($cp, static fn ($a) => !in_array($a['mail'], $own, true)));
            $mid = self::ids($hd->messageID)[0] ?? ('uid:' . $hd->uid);
            $refs = array_merge(self::ids($hd->in_reply_to ? '<' . $hd->in_reply_to . '>' : ''), self::ids($hd->references ?? ''));
            $find($mid);
            foreach ($refs as $r) {
                $par[$find($mid)] = $find($r);
            }
            $flags = array_change_key_case((array) $hd->flags, CASE_LOWER);
            $msgs[] = [
                'uid' => (int) $hd->uid, 'mid' => $mid, 'ours' => $ours, 'cp' => $cp, 'to' => $toMails,
                'subject' => rcube_mime::decode_header((string) $hd->subject, $cs),
                'ts' => (int) ($hd->timestamp ?: rcube_utils::strtotime($hd->internaldate ?? '')),
                'flags' => $flags,
            ];
        }
        $groups = [];
        foreach ($msgs as $m) {
            $groups[$find($m['mid'])][] = $m;
        }
        $threads = [];
        foreach ($groups as $root => $xs) {
            usort($xs, static fn ($a, $b) => $a['ts'] <=> $b['ts']);
            $last = end($xs);
            $incoming = array_values(array_filter($xs, static fn ($x) => !$x['ours']));
            $lastIn = $incoming ? end($incoming) : null;
            // 列は人が決める（ボードで動かす・AI に指示して変える）。自動では決めない（2026-12-04「自動判定とかしようとしないでよ」）
            // 印は最後に相手から届いたメールで見る。相手から新しいメールが来たら、そのメールには印が無いので「要対応」に戻る
            $ref = $lastIn ?: $last;
            // 列の印が無いとき: 自分たち以外から届いたメールがあれば要対応（2026-12-04「受信箱に俺以外から届いたメールはまず要対応にしようよ」）。
            // こちらから送っただけのやりとりは相手待ち（2026-12-07「こっちから送ったメールは、ボードでは、相手待ちにすべき」）
            $state = $lastIn ? 'todo' : 'wait';
            foreach (['kb_done' => 'done', 'kb_todo' => 'todo', 'kb_wait' => 'wait'] as $f => $s) {
                if (!empty($ref['flags'][$f])) {
                    $state = $s;
                    break;
                }
            }
            $prio = 'normal';
            foreach ($xs as $x) {
                if (!empty($x['flags']['kb_hi'])) {
                    $prio = 'hi';
                    break;
                }
                if (!empty($x['flags']['kb_low'])) {
                    $prio = 'low';
                }
            }
            $cps = [];
            foreach ($xs as $x) {
                foreach ($x['cp'] as $a) {
                    $cps[$a['mail']] = $a['name'] ?: $a['mail'];
                }
            }
            $subject = ($lastIn ?: $last)['subject'] ?: '(件名なし)';
            $orders = [];
            foreach ($xs as $x) {
                if ($this->cfg['order_pattern'] !== '' && @preg_match_all($this->cfg['order_pattern'], $x['subject'], $mm)) {
                    $orders = array_merge($orders, $mm[1] ?? $mm[0]);
                }
            }
            $threads[] = [
                'root' => $root,
                'uids' => array_column($xs, 'uid'),
                'open_uid' => ($lastIn ?: $last)['uid'],
                'state' => $state,
                'prio' => $prio,
                'count' => count($xs),
                'last_ts' => $last['ts'],
                'last_ours' => $last['ours'],
                'who' => $cps ? implode('、', array_slice(array_values($cps), 0, 2)) : '(相手不明)',
                'subject' => $subject,
                'orders' => array_values(array_unique($orders)),
                'folder' => $this->folder_for($cps, $xs),
            ];
        }
        return $threads;
    }

    /** 振り分け先（設定の kaimail_supplier_folders → kaimail_folder_rules → kaimail_address_folders（相手のアドレス）→ kaimail_default_folder の順） */
    private function folder_for(array $cps, array $xs): string
    {
        foreach (array_keys($cps) as $mail) {
            $dom = substr(strrchr($mail, '@') ?: '', 1);
            if (isset($this->cfg['suppliers'][$dom])) {
                return $this->cfg['suppliers'][$dom];
            }
        }
        $to = [];
        foreach ($xs as $x) {
            $to = array_merge($to, $x['to']);
        }
        $text = mb_strtolower(implode(' ', array_column($xs, 'subject')) . ' ' . implode(' ', array_keys($cps)) . ' ' . implode(' ', $to));
        foreach ($this->cfg['rules'] as $folder => $words) {
            foreach ((array) $words as $w) {
                if ($w !== '' && str_contains($text, mb_strtolower($w))) {
                    return (string) $folder;
                }
            }
        }
        foreach (array_keys($cps) as $mail) {
            $f = $this->cfg['addresses'][strtolower($mail)] ?? '';
            if ($f !== '') {
                return (string) $f;
            }
        }
        return $this->cfg['default_folder'];
    }

    /**
     * ログインのクッキーを、ブラウザを閉じても残るものに出し直す（設定 kaimail_remember_login）。
     * Roundcube はセッションのクッキーと確認用のクッキー（roundcube_sessauth）を期限なし＝閉じると消える形で出す。
     * サーバー側のセッションは session_lifetime（分）まで生きているので、クッキーにも同じ期限を付ける。
     */
    public function remember_login($args)
    {
        $rcmail = rcmail::get_instance();
        if (empty($_SESSION['user_id']) || session_id() === '') {
            return $args;
        }
        $exp = time() + max(1, (int) $rcmail->config->get('session_lifetime', 10)) * 60;
        rcube_utils::setcookie(session_name(), session_id(), $exp);
        $auth = (string) ($rcmail->config->get('session_auth_name') ?: 'roundcube_sessauth');
        if (!empty($_COOKIE[$auth])) {   // check_auth が時間の区切りで新しくしたときは $_COOKIE も新しい値になっている
            rcube_utils::setcookie($auth, (string) $_COOKIE[$auth], $exp);
        }
        return $args;
    }
}
