<?php

/**
 * Kurage AI Mail — 手順書（kaimail_playbook）
 *
 * AI への指示・決まり・確認事項を「手順書」として1枚ずつ管理する。1枚に書くのは4つ:
 *   1. どのメール、どの指示にあたるか（メールが無く、指示だけのときもある）
 *   2. やること と 確かめること（1行ずつ対にする）
 *   3. やったこと（1件ごとの記録。AI が手順ごとに 済み・まだ・対象外 と、何を見て確かめたかを付ける）
 *   4. 止まるところ（人の確認が要る手順）
 * 区分は 問合せ・注文・出荷・その他。
 *
 * データはメールサーバーの専用フォルダ（既定 kaimail-playbook・購読しない）に、1件を1通として置く。データベースは要らない。
 * 同じデータを AI の道具（cli/kaimail_playbook.py・MCP の kaimail_playbook / kaimail_check / kaimail_records）が読み書きする。
 * 手順書を直すと、前の版は印（kp_old）を付けて残る。手順書を書き換えられるのは、この画面（人）と、コマンドの import だけ。
 *
 * プラグイン kaimail（ボード）が入っていれば、ボードのカードに、その件の記録（済み・まだ）が出る。単独でも動く。
 */
class kaimail_playbook extends rcube_plugin
{
    public $task = 'mail';

    private const CATS = ['inquiry' => '問合せ', 'order' => '注文', 'ship' => '出荷', 'other' => 'その他'];
    private const STATES = ['todo' => 'まだ', 'done' => '済み', 'na' => '対象外'];
    private const OLD = 'KP_OLD';

    private $folder_name;

    #[\Override]
    public function init()
    {
        $this->load_config();
        $rcmail = rcmail::get_instance();
        $this->folder_name = (string) $rcmail->config->get('kaimail_playbook_folder', 'kaimail-playbook');
        $this->register_action('plugin.kaimail_playbook', [$this, 'page']);
        $this->register_action('plugin.kaimail_playbook_save', [$this, 'save']);
        $this->register_action('plugin.kaimail_playbook_retire', [$this, 'retire']);
        $this->register_action('plugin.kaimail_playbook_cards', [$this, 'cards']);
        if ($rcmail->task === 'mail' && empty($rcmail->action)) {
            $this->include_script('kaimail_playbook.js');
            $this->include_stylesheet('kaimail_playbook.css');
        }
    }

    // ---------------------------------------------------------------- 保存先（メールサーバーの専用フォルダ）

    private function folder(): string
    {
        $storage = rcmail::get_instance()->get_storage();
        $delim = $storage->get_hierarchy_delimiter() ?: '.';
        return 'INBOX' . $delim . rcube_charset::convert($this->folder_name, 'UTF-8', 'UTF7-IMAP');
    }

    private function conn(): rcube_imap_generic
    {
        $storage = rcmail::get_instance()->get_storage();
        $storage->check_connection();
        return $storage->conn;
    }

    /** フォルダの中の全部: [uid, kind, id, old]（uid の小さい順＝古い順） */
    private function rows(): array
    {
        $storage = rcmail::get_instance()->get_storage();
        $folder = $this->folder();
        if (!$storage->folder_exists($folder)) {
            return [];
        }
        $conn = $this->conn();
        $out = [];
        foreach ((array) $conn->fetchHeaders($folder, '1:*', false, false, []) as $hd) {
            $flags = array_change_key_case((array) $hd->flags, CASE_UPPER);
            if (!empty($flags['DELETED']) || !preg_match('/^kaimail (playbook|record) (\S+)$/', trim((string) $hd->subject), $m)) {
                continue;
            }
            $out[(int) $hd->uid] = [(int) $hd->uid, $m[1], $m[2], !empty($flags[self::OLD])];
        }
        ksort($out);
        return array_values($out);
    }

    private function get(int $uid): ?array
    {
        $raw = (string) $this->conn()->handlePartBody($this->folder(), $uid, true, 'TEXT');
        $doc = json_decode((string) base64_decode($raw), true);
        return is_array($doc) ? $doc : null;
    }

    private function put(string $kind, array $doc): bool
    {
        $storage = rcmail::get_instance()->get_storage();
        $folder = $this->folder();
        if (!$storage->folder_exists($folder) && !$storage->create_folder($folder, false)) {
            return false;
        }
        $body = chunk_split(base64_encode(json_encode($doc, JSON_UNESCAPED_UNICODE)), 76, "\r\n");
        $raw = "From: kaimail <kaimail@localhost>\r\nSubject: kaimail {$kind} {$doc['id']}\r\nDate: " . date('r') . "\r\n"
            . 'Message-ID: <' . bin2hex(random_bytes(12)) . "@kaimail.local>\r\nMIME-Version: 1.0\r\n"
            . "Content-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n" . $body;
        return (bool) $this->conn()->append($folder, $raw, ['SEEN']);
    }

    /** いまの手順書（古い版・使わなくしたものは除く）: id => doc */
    private function playbooks(?array $rows = null): array
    {
        $cur = [];
        foreach ($rows ?? $this->rows() as [$uid, $kind, $id, $old]) {
            if ($kind === 'playbook' && !$old) {
                $cur[$id] = $uid;
            }
        }
        $out = [];
        foreach ($cur as $id => $uid) {
            if ($doc = $this->get($uid)) {
                $out[$id] = $doc;
            }
        }
        return $out;
    }

    private function records(?array $rows = null): array
    {
        $cur = [];
        foreach ($rows ?? $this->rows() as [$uid, $kind, $id]) {
            if ($kind === 'record') {
                $cur[$id] = $uid;
            }
        }
        $out = [];
        foreach ($cur as $uid) {
            if ($doc = $this->get($uid)) {
                $out[] = $doc;
            }
        }
        usort($out, static fn ($a, $b) => strcmp((string) ($b['updated'] ?? ''), (string) ($a['updated'] ?? '')));
        return $out;
    }

    private static function left(array $rec): int
    {
        return count(array_filter((array) ($rec['steps'] ?? []), static fn ($s) => ($s['state'] ?? 'todo') === 'todo'));
    }

    /** 入ってきた手順書を、決まった形に整える。形が違えば文字列（理由）を返す */
    private function clean(array $d)
    {
        $id = trim((string) ($d['id'] ?? ''));
        if (!preg_match('/^[a-z0-9][a-z0-9_-]{1,39}$/', $id)) {
            return 'id は英小文字・数字・-・_ で2〜40字です';
        }
        $title = trim((string) ($d['title'] ?? ''));
        if ($title === '' || mb_strlen($title) > 60) {
            return '手順書の名前は1〜60字です';
        }
        $lines = static function ($v): array {
            $v = is_array($v) ? $v : preg_split('/\r?\n/', (string) $v);
            $v = array_values(array_filter(array_map(static fn ($x) => mb_substr(trim((string) $x), 0, 300), $v), 'strlen'));
            return array_slice($v, 0, 20);
        };
        $steps = [];
        foreach ((array) ($d['steps'] ?? []) as $s) {
            $do = trim((string) ($s['do'] ?? ''));
            if ($do === '') {
                continue;
            }
            $steps[] = ['n' => count($steps) + 1, 'do' => mb_substr($do, 0, 300), 'check' => mb_substr(trim((string) ($s['check'] ?? '')), 0, 300),
                'when' => mb_substr(trim((string) ($s['when'] ?? '')), 0, 100), 'stop' => !empty($s['stop'])];
        }
        if (!$steps || count($steps) > 30) {
            return 'やることは1〜30行です';
        }
        $m = (array) ($d['match'] ?? []);
        return ['id' => $id, 'title' => $title, 'category' => isset(self::CATS[$d['category'] ?? '']) ? $d['category'] : 'other',
            'match' => ['mail' => $lines($m['mail'] ?? []), 'say' => $lines($m['say'] ?? []), 'not' => $lines($m['not'] ?? []), 'ask' => $lines($m['ask'] ?? [])],
            'steps' => $steps, 'stops' => $lines($d['stops'] ?? []), 'updated' => date('Y-m-d H:i'),
            'by' => (string) rcmail::get_instance()->get_user_name()];
    }

    // ---------------------------------------------------------------- 操作

    public function save()
    {
        $this->guard();
        $doc = json_decode((string) rcube_utils::get_input_value('_doc', rcube_utils::INPUT_POST, true), true);
        $isNew = rcube_utils::get_input_value('_new', rcube_utils::INPUT_POST) === '1';
        $doc = is_array($doc) ? $this->clean($doc) : '形が違います';
        if (!is_array($doc)) {
            $this->json(['ok' => false, 'error' => $doc], 400);
        }
        try {
            $rows = $this->rows();
            $prev = [];
            foreach ($rows as [$uid, $kind, $id, $old]) {
                if ($kind === 'playbook' && $id === $doc['id'] && !$old) {
                    $prev[] = $uid;
                }
            }
            if ($isNew && $prev) {
                $this->json(['ok' => false, 'error' => 'その id の手順書はもうあります'], 400);
            }
            if (!$this->put('playbook', $doc)) {
                $this->json(['ok' => false, 'error' => '保存できませんでした'], 500);
            }
            if ($prev) {
                $this->conn()->flag($this->folder(), $prev, self::OLD);   // 前の版は消さずに印を付けて残す
            }
        } catch (Throwable $e) {
            $this->json(['ok' => false, 'error' => $e->getMessage()], 500);
        }
        $this->json(['ok' => true, 'id' => $doc['id']]);
    }

    public function retire()
    {
        $this->guard();
        $id = (string) rcube_utils::get_input_value('_id', rcube_utils::INPUT_POST);
        $prev = [];
        foreach ($this->rows() as [$uid, $kind, $rid, $old]) {
            if ($kind === 'playbook' && $rid === $id && !$old) {
                $prev[] = $uid;
            }
        }
        if (!$prev) {
            $this->json(['ok' => false, 'error' => '手順書がありません'], 404);
        }
        $this->conn()->flag($this->folder(), $prev, self::OLD);
        $this->json(['ok' => true]);
    }

    /** ボードのカードに出す記録: 受信箱の uid => [記録…]（記録の Message-ID が、そのメールか返信の元に当たるもの） */
    public function cards()
    {
        if (empty($_SESSION['user_id'])) {
            $this->json(['ok' => false, 'error' => 'forbidden'], 403);
        }
        $out = [];
        try {
            $recs = array_values(array_filter($this->records(), static fn ($r) => !empty($r['mids'])));
            if ($recs) {
                $byMid = [];
                foreach ($recs as $i => $r) {
                    foreach ((array) $r['mids'] as $mid) {
                        $byMid[$mid][] = $i;
                    }
                }
                foreach ((array) $this->conn()->fetchHeaders('INBOX', '1:*', false, false, ['MESSAGE-ID', 'REFERENCES', 'IN-REPLY-TO']) as $hd) {
                    preg_match_all('/<[^<>\s]+>/', $hd->messageID . ' ' . $hd->references . ' ' . $hd->in_reply_to, $m);
                    $hit = [];
                    foreach (array_unique($m[0]) as $mid) {
                        foreach ($byMid[$mid] ?? [] as $i) {
                            $hit[$i] = true;
                        }
                    }
                    foreach (array_keys($hit) as $i) {
                        $r = $recs[$i];
                        $out[(int) $hd->uid][] = ['id' => $r['id'], 'playbook' => $r['playbook'], 'title' => $r['playbook_title'], 'left' => self::left($r),
                            'steps' => array_map(static fn ($s) => ['n' => $s['n'], 'do' => $s['do'], 'state' => $s['state'], 'stop' => !empty($s['stop']), 'note' => $s['note'] ?? ''], $r['steps'])];
                    }
                }
            }
        } catch (Throwable $e) {
            $this->json(['ok' => false, 'error' => $e->getMessage()], 500);
        }
        $this->json(['ok' => true, 'cards' => $out]);
    }

    private function guard(): void
    {
        $rcmail = rcmail::get_instance();
        if (empty($_SESSION['user_id']) || $_SERVER['REQUEST_METHOD'] !== 'POST' || !$rcmail->check_request(rcube_utils::INPUT_POST)) {
            $this->json(['ok' => false, 'error' => 'forbidden'], 403);
        }
    }

    private function json(array $data, int $code = 200): void
    {
        http_response_code($code);
        header('Content-Type: application/json; charset=UTF-8');
        echo json_encode($data, JSON_UNESCAPED_UNICODE);
        exit;
    }

    // ---------------------------------------------------------------- 画面

    public function page()
    {
        $rcmail = rcmail::get_instance();
        $error = null;
        $pbs = $recs = [];
        try {
            $rows = $this->rows();
            $pbs = $this->playbooks($rows);
            $recs = $this->records($rows);
        } catch (Throwable $e) {
            $error = $e->getMessage();
        }
        $id = (string) rcube_utils::get_input_value('_id', rcube_utils::INPUT_GET);
        $mode = (string) rcube_utils::get_input_value('_mode', rcube_utils::INPUT_GET);
        header('Content-Type: text/html; charset=UTF-8');
        header('X-Robots-Tag: noindex, nofollow');
        $h = static fn ($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $self = './?_task=mail&amp;_action=plugin.kaimail_playbook';
        $hasBoard = in_array('kaimail', (array) $rcmail->config->get('plugins'), true);
        $out = '<!DOCTYPE html><html lang="ja"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            . '<meta name="robots" content="noindex,nofollow"><title>手順書 - Kurage AI Mail</title>'
            . '<link rel="stylesheet" href="plugins/kaimail_playbook/page.css?v=1"></head><body>'
            . '<header class="kp-head"><a class="kp-back" href="./?_task=mail&amp;_mbox=INBOX">← 受信箱</a>'
            . ($hasBoard ? '<a class="kp-back" href="./?_task=mail&amp;_action=plugin.kaimail">ボード</a>' : '')
            . (in_array('kaimail_chat', (array) $rcmail->config->get('plugins'), true) ? '<a class="kp-back" href="./?_task=mail&amp;_action=plugin.kaimail_chat">AI に頼む</a>' : '')
            . '<h1><a href="' . $self . '">手順書</a></h1><span class="kp-sub">AI への指示・決まり・確認事項</span>'
            . '<a class="kp-new" href="' . $self . '&amp;_mode=new">＋ 手順書を足す</a></header><main class="kp-main">';
        if ($error) {
            $out .= '<p class="kp-error">手順書を読めませんでした: ' . $h($error) . '</p>';
        }
        if ($mode === 'new' || ($mode === 'edit' && isset($pbs[$id]))) {
            $out .= $this->form($mode === 'edit' ? $pbs[$id] : null, $rcmail->get_request_token());
        } elseif ($id !== '' && isset($pbs[$id])) {
            $out .= $this->detail($pbs[$id], array_values(array_filter($recs, static fn ($r) => ($r['playbook'] ?? '') === $id)), $rcmail->get_request_token());
        } else {
            $out .= $this->index($pbs, $recs);
        }
        echo $out . '</main></body></html>';
        exit;
    }

    private function index(array $pbs, array $recs): string
    {
        $h = static fn ($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $self = './?_task=mail&amp;_action=plugin.kaimail_playbook';
        $open = array_values(array_filter($recs, static fn ($r) => self::left($r) > 0));
        $out = '<section class="kp-sec" id="kp-open"><h2>進行中の件 <span class="kp-count">' . count($open) . '</span></h2>'
            . '<p class="kp-lead">手順書に沿って進めていて、「まだ」の行が残っている件です。</p>';
        $out .= $open ? implode('', array_map(fn ($r) => $this->record($r), $open)) : '<p class="kp-empty">「まだ」が残っている件はありません。</p>';
        $out .= '</section><div class="kp-cats">';
        foreach (self::CATS as $cat => $name) {
            $list = array_filter($pbs, static fn ($p) => ($p['category'] ?? 'other') === $cat);
            if (!$list && $cat === 'other') {
                continue;
            }
            uasort($list, static fn ($a, $b) => strcmp($a['id'], $b['id']));
            $out .= '<section class="kp-cat" data-cat="' . $cat . '"><h2>' . $name . ' <span class="kp-count">' . count($list) . '</span></h2>';
            foreach ($list as $p) {
                $n = count(array_filter($recs, static fn ($r) => ($r['playbook'] ?? '') === $p['id'] && self::left($r) > 0));
                $out .= '<a class="kp-item" href="' . $self . '&amp;_id=' . $h($p['id']) . '"><b>' . $h($p['title']) . '</b>'
                    . '<span class="kp-meta">やること ' . count($p['steps']) . ' 行' . ($n ? '・進行中 ' . $n . ' 件' : '') . '</span>'
                    . '<span class="kp-say">' . $h(implode('／', array_slice(array_merge($p['match']['mail'], $p['match']['say']), 0, 3))) . '</span></a>';
            }
            if (!$list) {
                $out .= '<p class="kp-empty">まだありません。</p>';
            }
            $out .= '</section>';
        }
        $done = array_slice(array_values(array_filter($recs, static fn ($r) => self::left($r) === 0)), 0, 20);
        $out .= '</div><section class="kp-sec"><h2>済んだ件（新しい順・20件まで）</h2>'
            . ($done ? implode('', array_map(fn ($r) => $this->record($r, true), $done)) : '<p class="kp-empty">まだありません。</p>') . '</section>';
        return $out;
    }

    private function detail(array $p, array $recs, string $token): string
    {
        $h = static fn ($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $self = './?_task=mail&amp;_action=plugin.kaimail_playbook';
        $ul = static fn (array $xs) => $xs ? '<ul>' . implode('', array_map(static fn ($x) => '<li>' . $h($x) . '</li>', $xs)) . '</ul>' : '<p class="kp-empty">（なし）</p>';
        $out = '<article class="kp-doc" data-id="' . $h($p['id']) . '"><div class="kp-doc-head"><span class="kp-tag kp-tag-' . $h($p['category']) . '">' . self::CATS[$p['category']] . '</span>'
            . '<h2>' . $h($p['title']) . '</h2><span class="kp-meta">id ' . $h($p['id']) . '・' . $h($p['updated'] ?? '') . ' ' . $h($p['by'] ?? '') . '</span>'
            . '<a class="kp-btn" href="' . $self . '&amp;_id=' . $h($p['id']) . '&amp;_mode=edit">直す</a>'
            . '<button type="button" class="kp-btn kp-retire" data-token="' . $h($token) . '">使わなくする</button></div>';
        $out .= '<section><h3>1. どのメール、どの指示にあたるか</h3><div class="kp-match">'
            . '<div><h4>メール</h4>' . $ul($p['match']['mail']) . '</div><div><h4>指示</h4>' . $ul($p['match']['say']) . '</div>'
            . '<div><h4>当たらないもの</h4>' . $ul($p['match']['not']) . '</div><div><h4>聞くとき</h4>' . $ul($p['match']['ask']) . '</div></div></section>';
        $out .= '<section><h3>2. やること、確かめること</h3><ol class="kp-steps">';
        foreach ($p['steps'] as $s) {
            $out .= '<li class="' . ($s['stop'] ? 'kp-stop' : '') . '"><div class="kp-do">' . ($s['stop'] ? '<span class="kp-stopmark">止まる</span>' : '') . $h($s['do'])
                . ($s['when'] !== '' ? '<span class="kp-when">' . $h($s['when']) . '</span>' : '') . '</div>'
                . '<div class="kp-check">' . ($s['check'] !== '' ? $h($s['check']) : '（確かめることの指定なし）') . '</div></li>';
        }
        $out .= '</ol></section><section><h3>3. やったこと <span class="kp-count">' . count($recs) . '</span></h3>'
            . ($recs ? implode('', array_map(fn ($r) => $this->record($r, self::left($r) === 0), array_slice($recs, 0, 30))) : '<p class="kp-empty">この手順書で進めた件は、まだありません。</p>') . '</section>'
            . '<section><h3>4. 止まるところ</h3>' . $ul($p['stops']) . '</section></article>'
            . '<script src="plugins/kaimail_playbook/page.js?v=1"></script>';
        return $out;
    }

    private function record(array $r, bool $closed = false): string
    {
        $h = static fn ($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $left = self::left($r);
        $link = !empty($r['uid']) ? ' <a class="kp-mail" href="./?_task=mail&amp;_mbox=' . $h(rawurlencode((string) ($r['mbox'] ?: 'INBOX'))) . '&amp;_uid=' . (int) $r['uid'] . '&amp;_action=show" target="_blank" rel="noopener">メール</a>' : ' <span class="kp-nomail">メールなし</span>';
        $out = '<details class="kp-rec' . ($left ? ' kp-rec-open' : '') . '"' . ($closed ? '' : ' open') . '><summary><b>' . $h($r['title'] ?: '（名前なし）') . '</b>'
            . '<span class="kp-meta">' . $h($r['playbook_title'] ?? '') . '・' . ($left ? 'まだ ' . $left . ' 行' : '全部済み') . '・' . $h(substr((string) ($r['updated'] ?? ''), 0, 16)) . '</span>' . $link . '</summary><ol class="kp-rsteps">';
        foreach ((array) $r['steps'] as $s) {
            $st = $s['state'] ?? 'todo';
            $out .= '<li class="kp-st-' . $h($st) . '"><span class="kp-state">' . self::STATES[$st] . '</span><span class="kp-rdo">' . (!empty($s['stop']) ? '<span class="kp-stopmark">止まる</span>' : '') . $h($s['do'])
                . (($s['note'] ?? '') !== '' ? '<span class="kp-note">' . $h($s['note']) . '</span>' : '') . '</span><span class="kp-at">' . $h(substr((string) ($s['at'] ?? ''), 5)) . '</span></li>';
        }
        return $out . '</ol></details>';
    }

    private function form(?array $p, string $token): string
    {
        $h = static fn ($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $p = $p ?? ['id' => '', 'title' => '', 'category' => 'inquiry', 'match' => ['mail' => [], 'say' => [], 'not' => [], 'ask' => []], 'steps' => [], 'stops' => []];
        $ta = static fn ($name, $v, $ph) => '<textarea name="' . $name . '" rows="3" placeholder="' . $h($ph) . '">' . $h(implode("\n", $v)) . '</textarea>';
        $isNew = $p['id'] === '';
        $out = '<form class="kp-form" id="kp-form" data-token="' . $h($token) . '" data-new="' . ($isNew ? '1' : '0') . '"><h2>' . ($isNew ? '手順書を足す' : '手順書を直す') . '</h2>'
            . '<div class="kp-row"><label>名前<input name="title" maxlength="60" required value="' . $h($p['title']) . '" placeholder="仕入先からの出荷連絡"></label>'
            . '<label>区分<select name="category">';
        foreach (self::CATS as $k => $v) {
            $out .= '<option value="' . $k . '"' . ($p['category'] === $k ? ' selected' : '') . '>' . $v . '</option>';
        }
        $out .= '</select></label><label>id（英小文字・数字・-）<input name="id" pattern="[a-z0-9][a-z0-9_-]{1,39}" required value="' . $h($p['id']) . '"' . ($isNew ? '' : ' readonly') . ' placeholder="ship-notice"></label></div>'
            . '<h3>1. どのメール、どの指示にあたるか <small>1行に1つ</small></h3><div class="kp-match">'
            . '<label>メール' . $ta('mail', $p['match']['mail'], '当社の注文への仕入先の返信で、出荷日か送り状番号が書いてあるもの') . '</label>'
            . '<label>指示' . $ta('say', $p['match']['say'], "出荷連絡して\n出荷済にして") . '</label>'
            . '<label>当たらないもの' . $ta('not', $p['match']['not'], '出荷日も送り状番号も無い返事') . '</label>'
            . '<label>聞くとき' . $ta('ask', $p['match']['ask'], 'どの注文か決められないとき') . '</label></div>'
            . '<h3>2. やること、確かめること</h3><div id="kp-steps" data-steps="' . $h(json_encode($p['steps'], JSON_UNESCAPED_UNICODE)) . '"></div>'
            . '<button type="button" class="kp-btn" id="kp-add">＋ 行を足す</button>'
            . '<h3>4. 止まるところ <small>1行に1つ</small></h3><label>' . $ta('stops', $p['stops'], '下書きの全文を見せたあと、「送って」と言われるまで送らない') . '</label>'
            . '<p class="kp-lead">「3. やったこと」は、AI が手順に沿って進めたときに1件ずつ記録します。直しても、前の版は残ります。</p>'
            . '<div class="kp-actions"><button type="submit" class="kp-btn kp-primary">保存する</button> <a class="kp-btn" href="./?_task=mail&amp;_action=plugin.kaimail_playbook' . ($isNew ? '' : '&amp;_id=' . $h($p['id'])) . '">やめる</a>'
            . '<span id="kp-msg" class="kp-msg"></span></div></form><script src="plugins/kaimail_playbook/page.js?v=1"></script>';
        return $out;
    }
}
