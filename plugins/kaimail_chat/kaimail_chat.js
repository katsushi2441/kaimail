// 受信箱の左（フォルダ一覧の上）と、スマホ幅のメール一覧の上に「AI に頼む」を出す。
// メールを開いた画面には「このメールを AI に頼む」を出す（そのメールの URL が付いた状態で、頼む画面が開く）
(function () {
  var PAGE = './?_task=mail&_action=plugin.kaimail_chat';
  function initList() {
    if (!window.rcmail || rcmail.task !== 'mail') return;
    var list = $('#mailboxlist');
    if (!list.length || $('#kaimail-chat-link').length) return;
    var a = $('<a id="kaimail-chat-link" class="kaimail-chat-link"></a>').attr('href', PAGE).text('AI に頼む');
    var above = $('#kaimail-playbook-link');
    if (!above.length) above = $('#kaimail-board-link');
    if (above.length) above.after(a); else list.before(a);
    // スマホ幅の入口（メールの一覧の上）。ボード・手順書のプラグインが作る枠があればそこへ、無ければ自分で作る
    var nav = $('#kaimail-mobile-nav');
    if (!nav.length && $('#messagelist-content').length) {
      nav = $('<div id="kaimail-mobile-nav" class="kaimail-mobile-nav"></div>');
      $('#messagelist-content').before(nav);
    }
    if (nav.length && !nav.find('.kaimail-mobile-chat').length)
      nav.append($('<a class="kaimail-mobile-link kaimail-mobile-chat"></a>').attr('href', PAGE).text('AI に頼む'));
  }
  function initMessage() {
    if (!window.rcmail || rcmail.task !== 'mail') return;
    if (rcmail.env.action !== 'show' && rcmail.env.action !== 'preview') return;
    if (!rcmail.env.uid || !rcmail.env.mailbox || $('#kaimail-chat-ask').length) return;
    var a = $('<a id="kaimail-chat-ask" class="kaimail-chat-ask" target="_top"></a>')
      .attr('href', PAGE + '&_mbox=' + encodeURIComponent(rcmail.env.mailbox) + '&_uid=' + encodeURIComponent(rcmail.env.uid))
      .text('このメールを AI に頼む');
    var bar = $('#kaimail-message-url');   // 「このメールのURL」の枠があれば、その中に並べる
    if (bar.length) bar.append(a);
    else if ($('#message-header').length) $('#message-header').before(a);
    else $('body').prepend(a);
  }
  function init() { initList(); initMessage(); }
  if (window.rcmail) rcmail.addEventListener('init', function () { setTimeout(init, 0); });
  $(function () { setTimeout(init, 400); });
})();
