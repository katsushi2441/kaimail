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
  if (window.rcmail) {
    rcmail.add_onload(initKaimail); rcmail.add_onload(initKaimailRecipientViews);
    rcmail.add_onload(initKaimailMessageUrl); rcmail.add_onload(initKaimailAttachments);
  }
})();
