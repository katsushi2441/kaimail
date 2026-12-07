// 受信箱の左（フォルダ一覧の上）に「ボード」ボタンを出す
(function () {
  function initKaimail() {
    if (!window.rcmail || rcmail.task !== 'mail') return;
    var list = $('#mailboxlist');
    if (!list.length || $('#kaimail-board-link').length) return;
    var a = $('<a id="kaimail-board-link" class="kaimail-board-link" href="./?_task=mail&_action=plugin.kaimail">ボード（要対応・相手待ち・完了）</a>');
    list.before(a);
  }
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
  if (window.rcmail) { rcmail.add_onload(initKaimail); rcmail.add_onload(initKaimailMessageUrl); }
})();
