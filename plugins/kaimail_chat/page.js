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
        i++; out.push('<div class="kc-code"><button type="button" class="kc-code-copy">コピー</button><pre><code>' + esc(code.join('\n')) + '</code></pre></div>'); continue;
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
      if (e.mail && e.mail.uid) mailView(e.mail);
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
    box.querySelector('button').onclick = function () { mail = null; showMail(); mailHide(); };
  }

  // ---------------------------------------------------------------- 画面上部のメール（件名・差出人・本文。本文は表示・非表示を切り替えられる）
  var mvKey = '';
  function mvOpen() { try { return localStorage.getItem('kaimail-chat-mailbody') !== '0'; } catch (e) { return true; } }
  function mvApply(open) {
    $('kc-mv-main').hidden = !open;
    var b = $('kc-mv-toggle'); b.textContent = open ? '本文を隠す' : '本文を表示'; b.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  var mvMid = '';
  function mailHide() { $('kc-mv').hidden = true; mvKey = ''; mvMid = ''; }
  function mailView(m) {
    if (!m || !m.uid) return;
    var mbox = m.mbox || 'INBOX', key = mbox + ':' + m.uid;
    if (key === mvKey) return;
    mvKey = key;
    var q = '&_mbox=' + encodeURIComponent(mbox) + '&_uid=' + encodeURIComponent(m.uid);
    // 処理が済んで別のフォルダへ移したメールも探せるように、Message-ID と件名も渡す
    var qs = q + (m.mid ? '&_mid=' + encodeURIComponent(m.mid) : '') + (m.subject ? '&_subj=' + encodeURIComponent(m.subject) : '');
    $('kc-mv').hidden = false;
    $('kc-mv-subj').textContent = m.subject || ('uid ' + m.uid);
    $('kc-mv-open').href = './?_task=mail' + q + '&_action=show';
    $('kc-mv-meta').textContent = '';
    $('kc-mv-body').textContent = '読み込んでいます…';
    mvApply(mvOpen());
    fetch('./?_task=mail&_action=plugin.kaimail_chat_mail' + qs, {credentials: 'same-origin', cache: 'no-store'})
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (key !== mvKey) return;
        if (!d.ok) { $('kc-mv-body').textContent = d.error || 'メールを読めませんでした'; return; }
        $('kc-mv-subj').textContent = d.subject || ('uid ' + d.uid);
        mvMid = d.mid || '';
        $('kc-mv-open').href = './?_task=mail&_mbox=' + encodeURIComponent(d.mbox) + '&_uid=' + encodeURIComponent(d.uid) + '&_action=show';
        var meta = $('kc-mv-meta'); meta.innerHTML = '';
        [['差出人', d.from], ['宛先', d.to], ['Cc', d.cc], ['日付', d.date], ['添付', (d.attachments || []).join('、')]].forEach(function (r) {
          if (!r[1]) return;
          var row = el('div'); row.appendChild(el('span', 'kc-mv-k', esc(r[0]))); row.appendChild(document.createTextNode(r[1])); meta.appendChild(row);
        });
        $('kc-mv-body').textContent = (d.body || '（本文なし）') + (d.cut ? '\n\n……（長いので途中まで。全文は「開く」から）' : '');
      })
      .catch(function () { if (key === mvKey) $('kc-mv-body').textContent = 'メールを読めませんでした'; });
  }
  $('kc-mv-toggle').addEventListener('click', function () {
    var open = $('kc-mv-main').hidden;
    try { localStorage.setItem('kaimail-chat-mailbody', open ? '1' : '0'); } catch (e) { /* 保存なし */ }
    mvApply(open);
  });

  // ---------------------------------------------------------------- 一覧
  function when(t) {
    var d = new Date(t * 1000), n = new Date(), p = function (x) { return (x < 10 ? '0' : '') + x; };
    return (d.toDateString() === n.toDateString() ? '' : (d.getMonth() + 1) + '/' + d.getDate() + ' ') + p(d.getHours()) + ':' + p(d.getMinutes());
  }
  function loadThreads() {
    return call('/api/threads').then(function (d) {
      var box = $('kc-threads');
      V.server(d.tts);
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
      if (after === 0 && d.mail && d.mail.uid) mailView(d.mail);
      if (after === 0) { log.innerHTML = ''; $('kc-title').hidden = false; $('kc-title-text').textContent = d.title || ''; document.title = (d.title || 'AI に頼む') + ' - Kurage AI Mail'; }
      d.events.forEach(function (e) { show(e); after = e.seq; V.onEvent(e); });
      Object.keys(d.answers || {}).forEach(function (pid) { answered(pid, d.answers[pid]); });
      if (busy && !d.busy) loadThreads();
      showQueue(d.queue);
      setBusy(d.busy);
      V.tick();
      poll(g);
    }).catch(function (e) {
      if (g !== gen) return;
      if (e.status === 404) { put(el('p', 'kc-error', 'このやりとりは見つかりません（別の人のものか、消されています）。')); return; }
      if (!log.querySelector('.kc-lost')) put(el('p', 'kc-error kc-lost', esc(explain(e)) + ' つながり次第、続きを出します。'));
      if (e.message === 'login') return;
      setTimeout(function () { var l = log.querySelector('.kc-lost'); if (l) l.remove(); poll(g); }, 4000);
    });
  }
  function open(id, keepVoice) {
    gen++; cur = id; after = 0; state = ''; tools = {}; perms = {};
    if (!keepVoice) V.reset();   // 新しく頼んだ直後は、声での会話を続ける
    showMail();
    if (!id) { $('kc-title').hidden = true; hint(); setBusy(false); return; }
    log.innerHTML = '<div class="kc-note">読み込んでいます…</div>';
    poll(gen);
  }


  // ---------------------------------------------------------------- 声で話す
  // 聞き取りはブラウザの音声認識。読み上げは、端末の声（すぐ出る）か、中継に設定した読み上げのサーバーの声（文ごとに作るので少し待つ）。
  // 流れ: 「声で話す」→ 聞く → 言い終わると送る → 返事を読み上げる → また聞く。もう一度押すと止まる。
  // AI が道具の確認を求めたら、声で聞き、「はい」「いいえ」を聞き取って答える（「今後聞かない」は画面のボタンだけ）
  var V = (function () {
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    var mic = $('kc-mic'), sel = $('kc-speak'), status = $('kc-voice-status');
    var on = false, rec = null, listening = false, speaking = false, queue = [], misses = 0, asked = {}, audio = null, hasServer = false;
    var self = {from: null, sending: false};
    var SILENT = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=';
    function say(msg, cls) { status.hidden = !msg; status.textContent = msg || ''; status.className = 'kc-voice-status' + (cls ? ' ' + cls : ''); }
    self.mode = function () { return sel.value; };
    self.server = function (has) {
      if (has && !hasServer) {
        hasServer = true;
        var o = document.createElement('option'); o.value = 'server'; o.textContent = 'サーバーの声'; sel.appendChild(o);
        try { if (localStorage.getItem('kaimail-chat-speak') === 'server') sel.value = 'server'; } catch (e) { /* 保存なし */ }
      }
    };
    // 読み上げる文にする: コード・表・URL・記号を落とし、長すぎる返事は途中まで
    function plain(src) {
      var t = String(src).replace(/```[\s\S]*?```/g, '（コードは画面を見てください）')
        .split('\n').filter(function (l) { return !/^\s*\|.*\|\s*$/.test(l); }).join('\n')
        .replace(/\[([^\]\n]+)\]\([^)\s]+\)/g, '$1').replace(/https?:\/\/\S+/g, 'リンク')
        .replace(/[`*_#>]/g, '').replace(/^\s*[-・]\s+/gm, '').replace(/\n{2,}/g, '\n').trim();
      if (t.length > 500) t = t.slice(0, 500).replace(/[^。！？\n]*$/, '') + '。続きは画面を見てください。';
      return t;
    }
    function sentences(t) {   // 文ごとに区切り、短い文はまとめる（サーバーの声は1つ作るのに数秒かかる）
      var parts = (t.match(/[^。！？!?\n]+[。！？!?\n]?/g) || []).map(function (x) { return x.trim(); }).filter(Boolean), out = [], buf = '';
      parts.forEach(function (x) { if ((buf + x).length > 70 && buf) { out.push(buf); buf = x; } else buf += x; });
      if (buf) out.push(buf);
      return out;
    }
    function speakDevice(t, done) {
      if (!window.speechSynthesis) return done();
      var u = new SpeechSynthesisUtterance(t); u.lang = 'ja-JP'; u.rate = 1.05;
      var v = speechSynthesis.getVoices().filter(function (x) { return /^ja/i.test(x.lang); })[0];
      if (v) u.voice = v;
      var fin = false, end = function () { if (!fin) { fin = true; done(); } };
      u.onend = end; u.onerror = end;
      setTimeout(end, 4000 + t.length * 350);   // 終わりの知らせが来ないブラウザがある
      speechSynthesis.speak(u);
    }
    function fetchAudio(t) {
      return fetch(CFG.relay + '/api/tts', {method: 'POST', headers: {Authorization: 'Bearer ' + CFG.token, 'Content-Type': 'application/json'}, body: JSON.stringify({text: t})})
        .then(function (r) { if (!r.ok) throw new Error('tts'); return r.blob(); }).then(function (b) { return URL.createObjectURL(b); });
    }
    function speakServer(list, done) {   // 次の文を先に作りながら、順に鳴らす。失敗した文は端末の声で読む
      var i = 0, next = fetchAudio(list[0]);
      (function step() {
        if (i >= list.length || !speaking) return done();
        var t = list[i], cur = next; i++;
        next = i < list.length ? fetchAudio(list[i]) : null;
        if (next) next.catch(function () {});
        cur.then(function (url) {
          if (!speaking) return done();
          var fin = false, end = function () { if (!fin) { fin = true; URL.revokeObjectURL(url); step(); } };
          audio.onended = end; audio.onerror = end; audio.src = url;
          var p = audio.play(); if (p && p.catch) p.catch(end);
        }, function () { speakDevice(t, step); });
      })();
    }
    function pump() {
      if (speaking || !queue.length) return;
      if (self.mode() === 'off') { queue = []; return; }
      speaking = true; stopListen(); say('話しています…');
      var t = queue.shift(), done = function () { speaking = false; if (queue.length) pump(); else { say(''); self.tick(); } };
      if (self.mode() === 'server' && hasServer) speakServer(sentences(t), done); else speakDevice(t, done);
    }
    function speak(t) { t = plain(t); if (t) { queue.push(t); pump(); } }
    function quiet() { queue = []; speaking = false; try { if (window.speechSynthesis) speechSynthesis.cancel(); } catch (e) { /* なし */ } if (audio) { try { audio.pause(); } catch (e) { /* なし */ } } }
    function pendingPerm() {
      var ids = Object.keys(perms).filter(function (pid) { return !perms[pid].classList.contains('kc-answered'); });
      return ids.length ? ids[ids.length - 1] : null;
    }
    function stopListen() { if (rec && listening) { listening = false; try { rec.abort(); } catch (e) { /* なし */ } } }
    function heard(t) {
      var pid = pendingPerm();
      if (pid) {   // 道具の確認への答え
        var yes = /^(はい|うん|ええ|オーケー|おーけー|ok|お願い|いいよ|どうぞ|大丈夫)/i.test(t), no = /(いいえ|いえ|だめ|ダメ|やめ|ノー|使わない|止めて)/.test(t);
        if (yes === no) { speak('はい、か、いいえ、で答えてください。'); return; }
        call('/api/permission', {id: cur, pid: pid, answer: yes ? 'yes' : 'no'}).catch(function (e) { put(el('p', 'kc-error', esc(explain(e)))); });
        return;
      }
      text.value = t; grow(); self.sending = true; submit();
    }
    function listen() {
      if (!on || listening || speaking || !SR) return;
      rec = new SR(); rec.lang = 'ja-JP'; rec.interimResults = true; rec.continuous = false;
      var got = '', denied = false;
      rec.onresult = function (ev) {
        var s = ''; for (var i = 0; i < ev.results.length; i++) s += ev.results[i][0].transcript;
        got = s; if (!pendingPerm()) { text.value = s; grow(); }
      };
      rec.onerror = function (ev) { if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') denied = true; };
      rec.onend = function () {
        var was = listening; listening = false;
        if (denied) { off(); put(el('p', 'kc-error', 'マイクを使えません。ブラウザの設定で、このページにマイクを許可してください。')); return; }
        if (!on || !was) return;
        got = got.trim();
        if (got) { misses = 0; say('AI が考えています…'); heard(got); return; }
        if (++misses >= 3) { off(); put(el('div', 'kc-note', '声が聞き取れなかったので、聞くのを止めました。')); return; }
        self.tick();
      };
      try { rec.start(); listening = true; say(pendingPerm() ? '聞いています…（はい・いいえ）' : '聞いています…', 'kc-listen'); } catch (e) { listening = false; }
    }
    function off() { on = false; stopListen(); quiet(); say(''); mic.classList.remove('kc-on'); mic.setAttribute('aria-pressed', 'false'); mic.textContent = '声で話す'; }
    // 聞いてよいときだけ聞く: 話している間と、AI が動いている間（確認の問いを除く）は聞かない
    self.tick = function () {
      if (!on || speaking || listening) return;
      if (busy && !pendingPerm()) { say('AI が考えています…'); return; }
      listen();
    };
    self.onEvent = function (e) {   // 届いた出来事のうち、読み上げの起点より後のものを声にする
      if (self.from === null || e.seq <= self.from || self.mode() === 'off') return;
      if (e.kind === 'text') speak(e.text);
      else if (e.kind === 'error') speak('途中で止まりました。画面を見てください。');
      else if (e.kind === 'permission' && !e.answer && on && !asked[e.pid]) {
        asked[e.pid] = 1;
        speak('確認です。' + toolLabel(e.name) + ' を使ってよいですか。はい、か、いいえ、で答えてください。');
      }
    };
    self.reset = function () { self.from = null; asked = {}; if (on) off(); else quiet(); };
    self.init = function () {
      try { var m = localStorage.getItem('kaimail-chat-speak'); if (m === 'off' || m === 'device') sel.value = m; } catch (e) { /* 保存なし */ }
      sel.addEventListener('change', function () { try { localStorage.setItem('kaimail-chat-speak', sel.value); } catch (e) { /* 保存なし */ } if (sel.value === 'off') quiet(); });
      if (!SR) return;   // 音声認識の無いブラウザでは、ボタンを出さない（読み上げだけ使える）
      mic.hidden = false;
      mic.addEventListener('click', function () {
        if (on) { off(); return; }
        on = true; misses = 0; mic.classList.add('kc-on'); mic.setAttribute('aria-pressed', 'true'); mic.textContent = '止める（声）';
        if (sel.value === 'off') { sel.value = 'device'; }   // 声で話すときは、返事も読み上げる
        // スマホのブラウザは、押した操作の中で一度鳴らしておかないと、あとの読み上げが鳴らない
        if (!audio) audio = new Audio();
        try { audio.src = SILENT; var p = audio.play(); if (p && p.catch) p.catch(function () {}); } catch (e) { /* なし */ }
        try { if (window.speechSynthesis) speechSynthesis.speak(new SpeechSynthesisUtterance('')); } catch (e) { /* なし */ }
        self.tick();
      });
    };
    return self;
  })();

  // ---------------------------------------------------------------- 送る・止める
  function grow() { text.style.height = 'auto'; text.style.height = Math.min(text.scrollHeight + 2, window.innerHeight * 0.4) + 'px'; }
  function submit() {
    var byVoice = V.sending; V.sending = false;
    var t = text.value.trim();
    if (!t || sendBtn.disabled) return;
    sendBtn.disabled = true;
    var m = (!cur && mail) ? {uid: mail.uid, mbox: mail.mbox, subject: mail.subject, mid: mvMid,
      url: PAGE + '?_task=mail&_mbox=' + encodeURIComponent(mail.mbox) + '&_uid=' + encodeURIComponent(mail.uid) + '&_action=show'} : null;
    if (V.mode() !== 'off' && V.from === null) V.from = after;   // ここから後に届く返事を読み上げる
    call('/api/send', {id: cur || null, text: t, mail: m, voice: byVoice}).then(function (d) {
      text.value = ''; grow(); sendBtn.disabled = false;
      if (!cur) {
        history.replaceState(null, '', PAGE + '?_task=mail&_action=plugin.kaimail_chat&_id=' + d.id);
        open(d.id, true); loadThreads();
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
  // 返事の中のコードブロック（返信案・コマンドなど）を、ボタン1つでコピーする。中身だけを写す（「コピー」の字は入れない）
  function copyText(s, done) {
    var fallback = function () {
      var ta = document.createElement('textarea'); ta.value = s; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.top = '-1000px';
      document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, s.length);
      var ok = false; try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove(); if (ok) done(); else prompt('コピーしてください', s);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(s).then(done, fallback); else fallback();
  }
  log.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('.kc-code-copy');
    if (!b) return;
    var code = b.parentNode.querySelector('code');
    copyText(code ? code.textContent : '', function () {
      b.textContent = 'コピーしました'; b.classList.add('kc-done');
      setTimeout(function () { b.textContent = 'コピー'; b.classList.remove('kc-done'); }, 2000);
    });
  });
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

  if (!cur && mail) mailView(mail);
  if (!CFG.ready) return;
  V.init();
  open(cur);
  loadThreads();
  if (!cur && mail) text.focus();
})();
