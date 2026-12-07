// Kurage AI Mail — 「AI に頼む」の画面。中継（kaimail_relay）へ直接つなぎ、指示を送り、出来事（返事・道具・確認の問い）を順に受けて出す。
(function () {
  var CFG = JSON.parse(document.getElementById('kc-cfg').textContent);
  var $ = function (id) { return document.getElementById(id); };
  var log = $('kc-log'), text = $('kc-text'), sendBtn = $('kc-send'), stopBtn = $('kc-stop'), form = $('kc-form');
  var cur = CFG.id || '', after = 0, state = '', busy = false, gen = 0, mail = CFG.mail, tools = {}, perms = {};
  var PAGE = location.origin + location.pathname;

  // ---------------------------------------------------------------- 中継とのやりとり
  function refreshToken() {
    return fetch('./?_task=mail&_action=plugin.kaimail_chat_token', {credentials: 'same-origin', cache: 'no-store'})
      .then(function (r) { return r.json(); })
      .then(function (d) { if (!d || !d.ok) throw new Error('login'); CFG.token = d.token; CFG.exp = d.exp; })
      .catch(function () { throw new Error('login'); });   // Roundcube のログインが切れると、ログイン画面（HTML）が返る
  }
  function call(path, data, retried) {
    var fresh = (CFG.exp - Date.now() / 1000 < 120) ? refreshToken() : Promise.resolve();
    return fresh.then(function () {
      return fetch(CFG.relay + path, {
        method: data ? 'POST' : 'GET', cache: 'no-store',
        headers: Object.assign({Authorization: 'Bearer ' + CFG.token}, data ? {'Content-Type': 'application/json'} : {}),
        body: data ? JSON.stringify(data) : undefined
      });
    }).then(function (r) {
      if (r.status === 401 && !retried) return refreshToken().then(function () { return call(path, data, true); });
      return r.json().then(function (d) {
        if (!r.ok) { var e = new Error(d.error || ('中継の返事が ' + r.status)); e.status = r.status; throw e; }
        return d;
      });
    });
  }
  function explain(e) {
    if (e.message === 'login') return 'ログインが切れました。受信箱を開いてログインし直してください。';
    if (e.status) return e.message;
    return '中継につながりません（AI を動かすマシンが止まっているか、通信が切れています）。';
  }

  // ---------------------------------------------------------------- 表示
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]; }); }
  function inline(s) {
    s = esc(s);
    s = s.replace(/`([^`\n]+)`/g, function (m, c) { return '<code>' + c + '</code>'; });
    s = s.replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>');
    s = s.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    s = s.replace(/\[([^\]\n]+)\]\((?!https?:)[^\s)]+\)/g, '$1');   // ファイルへのリンク（この画面からは開けない）は、名前だけ出す
    s = s.replace(/(^|[\s（(、。])(https?:\/\/[^\s<）)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
    return s;
  }
  function md(src) {
    var out = [], lines = String(src).replace(/\r/g, '').split('\n'), i = 0, para = [];
    function flush() { if (para.length) { out.push('<p>' + para.map(inline).join('<br>') + '</p>'); para = []; } }
    while (i < lines.length) {
      var l = lines[i], m;
      if (/^```/.test(l)) {
        flush(); var code = []; i++;
        while (i < lines.length && !/^```/.test(lines[i])) code.push(lines[i++]);
        i++; out.push('<pre><code>' + esc(code.join('\n')) + '</code></pre>'); continue;
      }
      if (/^\s*\|.*\|\s*$/.test(l) && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
        flush(); var rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(lines[i++]);
        var cells = function (r) { return r.trim().replace(/^\||\|$/g, '').split('|').map(function (c) { return c.trim(); }); };
        out.push('<table><tr>' + cells(rows[0]).map(function (c) { return '<th>' + inline(c) + '</th>'; }).join('') + '</tr>' +
          rows.slice(2).map(function (r) { return '<tr>' + cells(r).map(function (c) { return '<td>' + inline(c) + '</td>'; }).join('') + '</tr>'; }).join('') + '</table>');
        continue;
      }
      if ((m = /^#{1,6}\s+(.*)$/.exec(l))) { flush(); out.push('<h3>' + inline(m[1]) + '</h3>'); i++; continue; }
      if (/^\s*([-*]|\d+[.)])\s+/.test(l)) {
        flush(); var ord = /^\s*\d/.test(l), items = [];
        while (i < lines.length && /^\s*([-*]|\d+[.)])\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*]|\d+[.)])\s+/, ''));
        out.push((ord ? '<ol>' : '<ul>') + items.map(function (t) { return '<li>' + inline(t) + '</li>'; }).join('') + (ord ? '</ol>' : '</ul>'));
        continue;
      }
      if (!l.trim()) { flush(); i++; continue; }
      para.push(l); i++;
    }
    flush();
    return out.join('');
  }
  function el(tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; }
  function nearBottom() { return log.scrollHeight - log.scrollTop - log.clientHeight < 140; }
  function put(node) {
    var stick = nearBottom(), w = log.querySelector('.kc-queued, .kc-working');   // 順番待ちと「動いています」は、いつも一番下
    if (w) log.insertBefore(node, w); else log.appendChild(node);
    if (stick) log.scrollTop = log.scrollHeight;
  }
  function toolLabel(name) { return name.replace(/^mcp__([^_]+(?:_[^_]+)*?)__/, '$1 の '); }
  function show(e) {
    if (e.kind === 'user') {
      var u = el('div', 'kc-msg kc-user');
      if (e.mail && (e.mail.subject || e.mail.url)) u.appendChild(el('span', 'kc-chip', 'メール: ' + esc(e.mail.subject || e.mail.url)));
      u.appendChild(document.createTextNode(e.text)); put(u);
    } else if (e.kind === 'text') {
      put(el('div', 'kc-msg kc-ai', md(e.text)));
    } else if (e.kind === 'tool') {
      var d = el('details', 'kc-tool');
      d.appendChild(el('summary', '', '道具: ' + esc(toolLabel(e.name)) + (e.sub ? '（下請け）' : '')));
      d.appendChild(el('pre', '', esc(e.input)));
      tools[e.tid] = d; put(d);
    } else if (e.kind === 'tool_result') {
      var t = tools[e.tid];
      if (t) { t.appendChild(el('pre', '', esc(e.text || '（結果なし）'))); if (e.error) { t.classList.add('kc-fail'); t.querySelector('summary').textContent += '（失敗）'; } }
    } else if (e.kind === 'permission') {
      var p = el('div', 'kc-perm');
      p.appendChild(el('b', '', 'この道具を使ってよいですか: ' + esc(toolLabel(e.name))));
      p.appendChild(el('pre', '', esc(e.input)));
      // コマンド（Bash）は道具の単位では覚えない。「このコマンド」か「この書き出しのコマンド」で覚える
      var btns = el('div', 'kc-perm-btns',
        '<button type="button" data-a="yes">はい</button>' +
        '<button type="button" data-a="always">' + (e.bash ? 'はい（このコマンドは今後聞かない）' : 'はい（この道具は今後聞かない）') + '</button>' +
        (e.bash && e.prefix ? '<button type="button" data-a="prefix">はい（「' + esc(e.prefix) + '」で始まるコマンドは今後聞かない）</button>' : '') +
        '<button type="button" data-a="no">いいえ</button>');
      btns.addEventListener('click', function (ev) {
        var a = ev.target.getAttribute && ev.target.getAttribute('data-a');
        if (!a) return;
        btns.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
        call('/api/permission', {id: cur, pid: e.pid, answer: a}).catch(function (err) {
          btns.querySelectorAll('button').forEach(function (b) { b.disabled = false; });
          put(el('p', 'kc-error', esc(explain(err))));
        });
      });
      p.appendChild(btns); perms[e.pid] = p; put(p);
      if (e.answer) answered(e.pid, e.answer);
    } else if (e.kind === 'error') {
      put(el('p', 'kc-error', esc(e.text)));
    } else if (e.kind === 'note') {
      put(el('div', 'kc-note', esc(e.text)));
    }
  }
  function answered(pid, answer) {
    var p = perms[pid];
    if (!p || p.classList.contains('kc-answered')) return;
    p.classList.add('kc-answered');
    p.querySelector('b').textContent = p.querySelector('b').textContent.replace('この道具を使ってよいですか', '確認') + ' → ' + answer;
  }
  function setBusy(b) {
    busy = b;
    stopBtn.hidden = !b;
    var w = log.querySelector('.kc-working');
    if (b && !w) { var stick = nearBottom(); log.appendChild(el('div', 'kc-working', 'AI が動いています…')); if (stick) log.scrollTop = log.scrollHeight; }
    if (!b && w) w.remove();
  }
  function showQueue(q) {   // AI が動いている間に送った指示（まだ AI に渡していない）
    log.querySelectorAll('.kc-queued').forEach(function (n) { n.remove(); });
    var stick = nearBottom(), w = log.querySelector('.kc-working');
    (q || []).forEach(function (t, i) {
      var n = el('div', 'kc-queued'); n.appendChild(el('small', '', '順番待ち ' + (i + 1) + '（いまの返事のあとに送ります）')); n.appendChild(document.createTextNode(t));
      if (w) log.insertBefore(n, w); else log.appendChild(n);
    });
    if (stick) log.scrollTop = log.scrollHeight;
  }
  function hint() {
    log.innerHTML = '';
    var h = el('div', 'kc-hint', '<b>AI に頼む</b>メールの確認、返信の下書き、ボードの整理などを、ここから頼めます。' +
      (mail ? '' : '<div class="kc-ex"><button type="button">要対応のメールを一覧にして</button><button type="button">督促どきの件を教えて</button><button type="button">手順書の一覧を見せて</button></div>'));
    h.addEventListener('click', function (ev) { if (ev.target.tagName === 'BUTTON') { text.value = ev.target.textContent; grow(); text.focus(); } });
    log.appendChild(h);
  }
  function showMail() {
    var box = $('kc-mail');
    if (!mail || cur) { box.hidden = true; return; }
    box.hidden = false;
    box.innerHTML = 'このメールについて頼む: <b>' + esc(mail.subject || ('uid ' + mail.uid)) + '</b><button type="button">外す</button>';
    box.querySelector('button').onclick = function () { mail = null; showMail(); };
  }

  // ---------------------------------------------------------------- 一覧
  function when(t) {
    var d = new Date(t * 1000), n = new Date(), p = function (x) { return (x < 10 ? '0' : '') + x; };
    return (d.toDateString() === n.toDateString() ? '' : (d.getMonth() + 1) + '/' + d.getDate() + ' ') + p(d.getHours()) + ':' + p(d.getMinutes());
  }
  function loadThreads() {
    return call('/api/threads').then(function (d) {
      var box = $('kc-threads');
      if (!d.threads.length) { box.innerHTML = '<p class="kc-empty">まだありません</p>'; return; }
      box.innerHTML = '';
      d.threads.forEach(function (t) {
        var a = el('a', 'kc-thread' + (t.id === cur ? ' kc-on' : ''));
        a.href = './?_task=mail&_action=plugin.kaimail_chat&_id=' + t.id;
        a.innerHTML = (t.busy ? '<span class="kc-busy-dot"></span>' : '') + esc(t.title || '（題なし）') + '<small>' + when(t.updated) + '</small>';
        box.appendChild(a);
      });
    }).catch(function (e) { $('kc-threads').innerHTML = '<p class="kc-empty">' + esc(explain(e)) + '</p>'; });
  }

  // ---------------------------------------------------------------- 出来事を受け続ける
  function poll(g) {
    if (g !== gen || !cur) return;
    call('/api/events?id=' + cur + '&after=' + after + '&wait=20&state=' + state).then(function (d) {
      if (g !== gen) return;
      state = d.state;
      if (after === 0) { log.innerHTML = ''; $('kc-title').hidden = false; $('kc-title-text').textContent = d.title || ''; document.title = (d.title || 'AI に頼む') + ' - Kurage AI Mail'; }
      d.events.forEach(function (e) { show(e); after = e.seq; });
      Object.keys(d.answers || {}).forEach(function (pid) { answered(pid, d.answers[pid]); });
      if (busy && !d.busy) loadThreads();
      showQueue(d.queue);
      setBusy(d.busy);
      poll(g);
    }).catch(function (e) {
      if (g !== gen) return;
      if (e.status === 404) { put(el('p', 'kc-error', 'このやりとりは見つかりません（別の人のものか、消されています）。')); return; }
      if (!log.querySelector('.kc-lost')) put(el('p', 'kc-error kc-lost', esc(explain(e)) + ' つながり次第、続きを出します。'));
      if (e.message === 'login') return;
      setTimeout(function () { var l = log.querySelector('.kc-lost'); if (l) l.remove(); poll(g); }, 4000);
    });
  }
  function open(id) {
    gen++; cur = id; after = 0; state = ''; tools = {}; perms = {};
    showMail();
    if (!id) { $('kc-title').hidden = true; hint(); setBusy(false); return; }
    log.innerHTML = '<div class="kc-note">読み込んでいます…</div>';
    poll(gen);
  }

  // ---------------------------------------------------------------- 送る・止める
  function grow() { text.style.height = 'auto'; text.style.height = Math.min(text.scrollHeight + 2, window.innerHeight * 0.4) + 'px'; }
  function submit() {
    var t = text.value.trim();
    if (!t || sendBtn.disabled) return;
    sendBtn.disabled = true;
    var m = (!cur && mail) ? {uid: mail.uid, mbox: mail.mbox, subject: mail.subject,
      url: PAGE + '?_task=mail&_mbox=' + encodeURIComponent(mail.mbox) + '&_uid=' + encodeURIComponent(mail.uid) + '&_action=show'} : null;
    call('/api/send', {id: cur || null, text: t, mail: m}).then(function (d) {
      text.value = ''; grow(); sendBtn.disabled = false;
      if (!cur) {
        history.replaceState(null, '', PAGE + '?_task=mail&_action=plugin.kaimail_chat&_id=' + d.id);
        open(d.id); loadThreads();
      }
      setBusy(true); log.scrollTop = log.scrollHeight;
    }).catch(function (e) { sendBtn.disabled = false; put(el('p', 'kc-error', esc(explain(e)))); });
  }
  form.addEventListener('submit', function (ev) { ev.preventDefault(); submit(); });
  stopBtn.addEventListener('click', function () {
    call('/api/stop', {id: cur}).catch(function (e) { put(el('p', 'kc-error', esc(explain(e)))); });
  });
  text.addEventListener('input', grow);
  text.addEventListener('keydown', function (ev) {
    if (ev.key !== 'Enter' || ev.shiftKey || ev.isComposing || ev.keyCode === 229) return;   // 日本語の変換を確定する Enter では送らない
    if (!$('kc-enter').checked) return;
    ev.preventDefault(); submit();
  });
  try {
    $('kc-enter').checked = localStorage.getItem('kaimail-chat-enter') !== '0';
    $('kc-enter').addEventListener('change', function () { localStorage.setItem('kaimail-chat-enter', this.checked ? '1' : '0'); });
  } catch (e) { /* 保存できないブラウザでは、毎回「Enter で送る」 */ }
  $('kc-list-btn').addEventListener('click', function () { document.body.classList.toggle('kc-show-list'); });
  $('kc-copy').addEventListener('click', function () {
    var btn = this, s = PAGE + '?_task=mail&_action=plugin.kaimail_chat&_id=' + cur + '\n（アカウント: ' + CFG.user + '）';
    var done = function () { btn.textContent = 'コピーしました'; setTimeout(function () { btn.textContent = 'このやりとりの URL をコピー'; }, 2000); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(s).then(done, function () { prompt('コピーしてください', s); });
    else prompt('コピーしてください', s);
  });
  document.addEventListener('visibilitychange', function () {   // スマホで裏から戻ったら、待ちを作り直して続きを取る
    if (!document.hidden && cur) { gen++; poll(gen); }
  });

  if (!CFG.ready) return;
  open(cur);
  loadThreads();
  if (!cur && mail) text.focus();
})();
