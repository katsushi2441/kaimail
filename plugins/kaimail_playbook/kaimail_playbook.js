// 受信箱の左（フォルダ一覧の上）に「手順書」ボタンを出す。ボード（kaimail）のボタンがあれば、その下に並べる
(function () {
  function init() {
    if (!window.rcmail || rcmail.task !== 'mail') return;
    var list = $('#mailboxlist');
    if (!list.length || $('#kaimail-playbook-link').length) return;
    var a = $('<a id="kaimail-playbook-link" class="kaimail-playbook-link" href="./?_task=mail&_action=plugin.kaimail_playbook">手順書（AI への指示と確認事項）</a>');
    var board = $('#kaimail-board-link');
    if (board.length) board.after(a); else list.before(a);
    // スマホ幅の入口（メールの一覧の上）。ボードのプラグインが作る枠があればそこへ、無ければ自分で作る
    var nav = window.kaimailMobileNav ? window.kaimailMobileNav() : $('#kaimail-mobile-nav');
    if (!nav.length && $('#messagelist-content').length) {
      nav = $('<div id="kaimail-mobile-nav" class="kaimail-mobile-nav"></div>');
      $('#messagelist-content').before(nav);
    }
    if (nav.length && !nav.find('.kaimail-mobile-playbook').length)
      nav.append('<a class="kaimail-mobile-link kaimail-mobile-playbook" href="./?_task=mail&_action=plugin.kaimail_playbook">手順書</a>');
  }
  if (window.rcmail) rcmail.addEventListener('init', function () { setTimeout(init, 0); });
  $(function () { setTimeout(init, 300); });
})();
