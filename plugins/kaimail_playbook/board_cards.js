// ボード（プラグイン kaimail の画面）のカードに、手順書に沿ってやったことの記録を出す。
// 記録は、そのやりとりのメール（か返信の元）に結びついたもの。「まだ」が残っていれば、どの行かがカードで分かる
(function () {
  var NAMES = {todo: 'まだ', done: '済み', na: '対象外'};
  fetch('./?_task=mail&_action=plugin.kaimail_playbook_cards', {credentials: 'same-origin'})
    .then(function (r) { return r.json(); })
    .then(function (d) {
      if (!d || !d.ok) return;
      document.querySelectorAll('.kb-card').forEach(function (card) {
        var seen = {}, recs = [];
        (card.dataset.uids || '').split(',').forEach(function (u) {
          (d.cards[u] || []).forEach(function (r) { if (!seen[r.id]) { seen[r.id] = 1; recs.push(r); } });
        });
        recs.forEach(function (r) {
          var box = document.createElement('details');
          box.className = 'kp-card-rec' + (r.left ? ' kp-card-open' : '');
          var sum = document.createElement('summary');
          sum.textContent = '手順書: ' + r.title + '（' + (r.left ? 'まだ ' + r.left + ' 行' : '全部済み') + '）';
          box.appendChild(sum);
          var ol = document.createElement('ol');
          r.steps.forEach(function (s) {
            var li = document.createElement('li');
            li.className = 'kp-st-' + s.state;
            li.textContent = '[' + NAMES[s.state] + '] ' + (s.stop ? '★ ' : '') + s['do'];
            if (s.note) li.title = s.note;
            ol.appendChild(li);
          });
          box.appendChild(ol);
          var a = document.createElement('a');
          a.href = './?_task=mail&_action=plugin.kaimail_playbook&_id=' + encodeURIComponent(r.playbook);
          a.className = 'kp-card-link'; a.textContent = '手順書を開く';
          box.appendChild(a);
          var at = card.querySelector('.kb-note') || card.querySelector('.kb-actions');
          if (at) card.insertBefore(box, at); else card.appendChild(box);
        });
      });
    }).catch(function () {});
})();
