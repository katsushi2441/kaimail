// ボード（プラグイン kaimail の画面）のカードに「AI に頼む」を足す。押すと、そのやりとりの最後のメールの URL が付いた状態で、頼む画面が開く
(function () {
  document.querySelectorAll('.kb-card').forEach(function (card) {
    var subj = card.querySelector('a.kb-subj'), acts = card.querySelector('.kb-actions');
    if (!subj || !acts || card.querySelector('.kc-card-ask')) return;
    var q = new URLSearchParams((subj.getAttribute('href') || '').split('?')[1] || '');
    if (!q.get('_uid')) return;
    var a = document.createElement('a');
    a.className = 'kc-card-ask';
    a.href = './?_task=mail&_action=plugin.kaimail_chat&_mbox=' + encodeURIComponent(q.get('_mbox') || 'INBOX') + '&_uid=' + encodeURIComponent(q.get('_uid'));
    a.textContent = 'AI に頼む';
    acts.appendChild(a);
  });
})();
