// 受信箱の左（フォルダ一覧の上）に「ボード」ボタンを出す
(function () {
  function initKaimail() {
    if (!window.rcmail || rcmail.task !== 'mail') return;
    var list = $('#mailboxlist');
    if (!list.length || $('#kaimail-board-link').length) return;
    var a = $('<a id="kaimail-board-link" class="kaimail-board-link" href="./?_task=mail&_action=plugin.kaimail">ボード（要対応・相手待ち・完了）</a>');
    list.before(a);
  }
  if (window.rcmail) rcmail.add_onload(initKaimail);
})();
