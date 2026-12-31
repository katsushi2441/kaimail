// 受信箱の左（フォルダ一覧の上）に「ボード」ボタンを出す
(function () {
  function initKaimail() {
    if (!window.rcmail || rcmail.task !== 'mail') return;
    var list = $('#mailboxlist');
    if (!list.length || $('#kaimail-board-link').length) return;
    var a = $('<a id="kaimail-board-link" class="kaimail-board-link" href="./?_task=mail&_action=plugin.kaimail">ボード（要対応・相手待ち・完了）</a>');
    list.before(a);
    kaimailMobileNav().prepend('<a class="kaimail-mobile-link kaimail-mobile-board" href="./?_task=mail&_action=plugin.kaimail">ボード</a>');
  }
  // スマホ幅ではフォルダ一覧（左のメニュー）がたたまれて上のボタンが見えないので、メールの一覧の上にも入口を出す。
  // 表示するかどうかは CSS が決める（elastic が html に付ける layout-phone / layout-small のときだけ）
  function kaimailMobileNav() {
    var nav = $('#kaimail-mobile-nav');
    if (nav.length) return nav;
    nav = $('<div id="kaimail-mobile-nav" class="kaimail-mobile-nav"></div>');
    var target = $('#messagelist-content');
    if (target.length) target.before(nav); else nav = $();
    return nav;
  }
  window.kaimailMobileNav = kaimailMobileNav;
  // メールを開いたとき、そのメール1通を指す URL とコピーボタンを見出しの上に出す。
  // コピーされるのは「URL ＋（アカウント: …）」。AI に貼ると、どの受信箱のどのメールかがそのまま伝わる
  function initKaimailMessageUrl() {
    if (!window.rcmail || rcmail.task !== 'mail' || !rcmail.env.kaimail_message_url) return;
    if (rcmail.env.action !== 'show' && rcmail.env.action !== 'preview') return;
    if (!rcmail.env.uid || !rcmail.env.mailbox || $('#kaimail-message-url').length) return;
    var top = window.location;
    try { if (window.top && window.top.location && window.top.location.host) top = window.top.location; } catch (e) {}
    var url = top.protocol + '//' + top.host + top.pathname
      + '?_task=mail&_mbox=' + encodeURIComponent(rcmail.env.mailbox)
      + '&_uid=' + encodeURIComponent(rcmail.env.uid) + '&_action=show';
    var user = rcmail.env.kaimail_user || '';
    var copyText = user ? url + '\n（アカウント: ' + user + '）' : url;
    var bar = $('<div id="kaimail-message-url" class="kaimail-message-url"></div>');
    bar.append('<span class="kaimail-message-url-label">このメールのURL</span>');
    var input = $('<input type="text" readonly class="kaimail-message-url-input" aria-label="このメールのURL">').val(url);
    input.on('focus click', function () { this.select(); });
    var btn = $('<button type="button" class="kaimail-message-url-copy">コピー</button>');
    btn.on('click', function () {
      var done = function () { btn.text('コピーしました'); setTimeout(function () { btn.text('コピー'); }, 2000); };
      var old = function () { input[0].select(); document.execCommand('copy'); done(); };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(copyText).then(done, old);
      else old();
    });
    bar.append(input).append(btn);
    if (user) bar.append($('<span class="kaimail-message-url-user"></span>').text(user));
    var header = $('#message-header');
    if (header.length) header.before(bar); else $('body').prepend(bar);
  }
  // 受信箱の左に「宛先別受信箱」を出す。設定 kaimail_recipient_views のアドレス宛て（To か Cc）のメールだけに絞る。
  // 1つの受信箱に複数のアドレス宛てのメールが集まる使い方のため
  function initKaimailRecipientViews() {
    var views = window.rcmail && rcmail.env.kaimail_recipient_views;
    if (!views || !views.length || rcmail.task !== 'mail') return;
    var list = $('#mailboxlist');
    if (!list.length || $('#kaimail-recipient-views').length) return;
    var box = $('<div id="kaimail-recipient-views" class="kaimail-recipient-views"></div>');
    box.append('<div class="kaimail-recipient-title">宛先別受信箱</div>');
    var setSearch = function (q) { if (rcmail.gui_objects && rcmail.gui_objects.qsearchbox) $(rcmail.gui_objects.qsearchbox).val(q); };
    views.forEach(function (view) {
      var item = $('<button type="button" class="kaimail-recipient-view"></button>').text(view.label);
      item.on('click', function () {
        $('.kaimail-recipient-view').removeClass('selected');
        item.addClass('selected');
        rcmail.env.mailbox = 'INBOX';
        setSearch(view.query);
        rcmail.command('search', view.query);
      });
      box.append(item);
    });
    var reset = $('<button type="button" class="kaimail-recipient-reset">通常の受信箱</button>');
    reset.on('click', function () {
      $('.kaimail-recipient-view').removeClass('selected');
      setSearch('');
      rcmail.command('reset-search');
      rcmail.command('list', 'INBOX');
    });
    box.append(reset);
    list.before(box);
  }
  // メールを開いた画面で、添付ファイルを目立つ枠に出す。元の小さな一覧から名前・大きさ・リンクを読み、「開く」「ダウンロード」のボタンにする
  function initKaimailAttachments() {
    if (!window.rcmail || rcmail.task !== 'mail' || !rcmail.env.kaimail_attachment_box) return;
    if (rcmail.env.action !== 'show' && rcmail.env.action !== 'preview') return;
    if ($('#kaimail-attachments').length) return;
    var items = $('#attachment-list li, .attachmentslist li');
    if (!items.length) return;
    var box = $('<div id="kaimail-attachments" class="kaimail-attachments"></div>');
    box.append($('<div class="kaimail-att-title"></div>').text('添付ファイル（' + items.length + '件）'));
    items.each(function () {
      var a = $(this).find('a.filename, a').first();
      var href = a.attr('href') || '';
      if (!href) return;
      var name = $.trim($(this).find('.attachment-name, .name').first().text()) || $.trim(a.text());
      var size = $.trim($(this).find('.attachment-size, .filesize').first().text());
      var row = $('<div class="kaimail-att-row"></div>');
      row.append($('<span class="kaimail-att-name"></span>').text(name));
      if (size) row.append($('<span class="kaimail-att-size"></span>').text(size));
      row.append($('<a class="kaimail-att-btn" target="_blank" rel="noopener">開く</a>').attr('href', href));
      row.append($('<a class="kaimail-att-btn kaimail-att-dl">ダウンロード</a>')
        .attr('href', href.replace(/&_frame=1/, '') + (href.indexOf('_download=1') < 0 ? '&_download=1' : '')));
      box.append(row);
    });
    var bar = $('#kaimail-message-url');   // 「このメールのURL」があればその下、無ければ見出しの上
    if (bar.length) bar.after(box);
    else if ($('#message-header').length) $('#message-header').before(box);
    else $('body').prepend(box);
  }
  // メールを開いた画面に、そのやりとりの列を変えるボタン（要対応・相手待ち・完了）と「振り分ける」を出す（2026-12-17）。
  // 「このメールを AI に頼む」の右に並べる。受信箱のメールだけ（ほかのフォルダのメールはボードに無いので出さない）。
  // 列はボードと同じく、やりとりの全部のメールに付け直す。「振り分ける」は完了のときだけ押せ、ボードと同じ振り分け先へ移す
  function initKaimailThreadButtons() {
    if (!window.rcmail || rcmail.task !== 'mail' || !rcmail.env.kaimail_thread_buttons) return;
    if (rcmail.env.action !== 'show' && rcmail.env.action !== 'preview') return;
    if (!rcmail.env.uid || rcmail.env.mailbox !== 'INBOX' || $('#kaimail-thread-buttons').length) return;
    var NAMES = {todo: '要対応', wait: '相手待ち', done: '完了'};
    var box = $('<span id="kaimail-thread-buttons" class="kaimail-thread-buttons"></span>');
    var btns = {};
    ['todo', 'wait', 'done'].forEach(function (k) {
      btns[k] = $('<button type="button" class="kaimail-tb kaimail-tb-' + k + '"></button>').text(NAMES[k])
        .on('click', function () { post({_op: 'set', _to: k}).then(show); });
      box.append(btns[k]);
    });
    var file = $('<button type="button" class="kaimail-tb kaimail-tb-file">振り分ける</button>');
    var msg = $('<span class="kaimail-tb-msg"></span>');
    box.append(file).append(msg);
    var cur = null;
    function post(data) {
      var body = new URLSearchParams();
      body.append('_token', rcmail.env.request_token);
      body.append('_uid', rcmail.env.uid);
      Object.keys(data).forEach(function (k) { body.append(k, data[k]); });
      box.find('button').prop('disabled', true);
      return fetch('./?_task=mail&_action=plugin.kaimail_msg', {method: 'POST', body: body, credentials: 'same-origin'})
        .then(function (r) { return r.json(); })
        .catch(function () { return {ok: false, error: 'network'}; });
    }
    function show(r) {
      box.find('button').prop('disabled', false);
      if (!r || !r.ok) {
        if (r && r.error === 'not in inbox') { box.remove(); return; }
        msg.text(r && r.error === 'not done' ? '完了にしてから振り分けます' : '変えられませんでした');
        return;
      }
      cur = r;
      Object.keys(btns).forEach(function (k) { btns[k].toggleClass('kaimail-tb-on', r.state === k).attr('aria-pressed', r.state === k ? 'true' : 'false'); });
      file.prop('disabled', r.state !== 'done').attr('title', r.state === 'done' ? '「' + r.folder + '」へ移します' : '完了にすると振り分けられます');
      msg.text(r.state === 'done' ? '→ ' + r.folder : '');
    }
    file.on('click', function () {
      post({_op: 'file'}).then(function (r) {
        if (!r || !r.ok) { show(r); return; }
        box.find('button').prop('disabled', true);
        msg.text('「' + r.folder + '」へ振り分けました（' + r.count + '通）');
        // 一覧を開き直す（プレビューなら親の画面の一覧、単独で開いていれば受信箱へ戻る）
        setTimeout(function () {
          try {
            if (rcmail.env.action === 'preview' && window.parent && window.parent.rcmail) {
              window.parent.rcmail.command('list', window.parent.rcmail.env.mailbox);
              return;
            }
          } catch (e) {}
          window.location.href = './?_task=mail&_mbox=INBOX';
        }, 1200);
      });
    });
    function place() {
      var ask = $('#kaimail-chat-ask');
      if (ask.length) { ask.after(box); return true; }
      return false;
    }
    if (!place()) {
      // 「AI に頼む」のボタンは別のプラグインが少しあとに出すので、少し待ってその右に置く。無ければ URL の枠の中へ
      var n = 0, tm = setInterval(function () {
        if (place() || ++n > 10) {
          clearInterval(tm);
          if (!box.parent().length) {
            var bar = $('#kaimail-message-url');
            if (bar.length) bar.append(box);
            else if ($('#message-header').length) $('#message-header').before(box);
            else $('body').prepend(box);
          }
        }
      }, 150);
    }
    post({_op: 'info'}).then(show);
  }
  // 背景とほとんど同じ色で読めない文字を、読める色にする（暗い画面のスマホで書いたメールは、文字色が白のまま届くことがある）。
  // 変えるのはこの画面の表示だけ。濃い背景に白い文字のように読める組み合わせと、背景に画像があるところは変えない
  function initKaimailReadableText() {
    if (!window.rcmail || rcmail.task !== 'mail') return;
    var root = document.getElementById('messagebody');
    if (!root || !window.getComputedStyle) return;
    var rgba = function (v) {
      var m = /^rgba?\(([^)]+)\)$/.exec(v || '');
      if (!m) return null;
      var a = m[1].split(/[\s,\/]+/).filter(Boolean).map(parseFloat);
      return a.length < 3 || a.some(isNaN) ? null : [a[0], a[1], a[2], a.length > 3 ? a[3] : 1];
    };
    var over = function (top, under) {
      return [0, 1, 2].map(function (i) { return top[i] * top[3] + under[i] * (1 - top[3]); }).concat(1);
    };
    var lum = function (c) {
      var f = [0, 1, 2].map(function (i) { var x = c[i] / 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
      return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2];
    };
    // 文字の後ろに実際に見えている背景の色。画像や読めない書き方の色があれば null（判定しない）
    var backdrop = function (el) {
      var layers = [], c;
      for (; el; el = el.parentElement) {
        var st = getComputedStyle(el);
        if (st.backgroundImage && st.backgroundImage !== 'none') return null;
        c = rgba(st.backgroundColor);
        if (!c) return null;
        if (c[3] > 0) layers.push(c);
        if (c[3] >= 1) break;
      }
      var base = [255, 255, 255, 1];
      while (layers.length) base = over(layers.pop(), base);
      return base;
    };
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null), seen = [], fix = [], keep = [], n;
    while ((n = walker.nextNode())) {
      var el = n.parentElement;
      if (!el || !/\S/.test(n.nodeValue) || seen.indexOf(el) >= 0 || /^(STYLE|SCRIPT)$/.test(el.tagName)) continue;
      seen.push(el);
      var now = getComputedStyle(el).color, fg = rgba(now), bg = fg && backdrop(el);
      if (!bg) { keep.push([el, now]); continue; }
      var a = lum(over(fg, bg)), b = lum(bg);
      if ((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) < 1.5) fix.push([el, b > 0.18 ? '#000' : '#fff']);
      else keep.push([el, now]);
    }
    // 判定が終わってからまとめて変える（途中で変えると、色を受け継ぐ中の文字の判定がずれる）
    fix.forEach(function (x) { x[0].style.setProperty('color', x[1], 'important'); });
    // 変えた文字の中にあって、もとの色で読めていた文字（濃い背景の上の白など）は、もとの色に戻す
    keep.forEach(function (x) { if (getComputedStyle(x[0]).color !== x[1]) x[0].style.setProperty('color', x[1], 'important'); });
  }
  if (window.rcmail) {
    rcmail.add_onload(initKaimail); rcmail.add_onload(initKaimailRecipientViews);
    rcmail.add_onload(initKaimailMessageUrl); rcmail.add_onload(initKaimailAttachments);
    rcmail.add_onload(initKaimailThreadButtons); rcmail.add_onload(initKaimailReadableText);
  }
})();
