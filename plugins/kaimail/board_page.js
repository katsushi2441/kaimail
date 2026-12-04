(function () {
  var base = './?_task=mail&_action=';
  function post(action, data) {
    var body = new URLSearchParams(data);
    body.append('_token', window.KB_TOKEN);
    return fetch(base + action, {method: 'POST', body: body, credentials: 'same-origin',
      headers: {'Content-Type': 'application/x-www-form-urlencoded'}})
      .then(function (r) { return r.json().catch(function () { return {ok: false, error: 'HTTP ' + r.status}; }); });
  }
  function toast(msg) {
    var t = document.createElement('div'); t.className = 'kb-toast'; t.textContent = msg;
    document.body.appendChild(t); setTimeout(function () { t.remove(); }, 2500);
  }
  function move(card, to) {
    card.classList.add('kb-busy');
    post('plugin.kaimail_set', {_uids: card.dataset.uids, _to: to}).then(function (r) {
      if (r.ok) location.reload(); else { card.classList.remove('kb-busy'); toast('動かせませんでした: ' + (r.error || '')); }
    });
  }
  function file(cards) {
    if (!cards.length) return;
    var msg = cards.length === 1 ? 'このやりとりを受信箱から振り分けますか？' : '完了の ' + cards.length + ' 件を受信箱から振り分けますか？';
    if (!confirm(msg)) return;
    cards.forEach(function (c) { c.classList.add('kb-busy'); });
    post('plugin.kaimail_file', {_groups: JSON.stringify(cards.map(function (c) { return c.dataset.uids; }))}).then(function (r) {
      if (r.ok) { toast((r.moved || []).length + ' 件を振り分けました'); setTimeout(function () { location.reload(); }, 800); }
      else { cards.forEach(function (c) { c.classList.remove('kb-busy'); }); toast('振り分けられませんでした: ' + (r.error || '')); }
    });
  }
  document.querySelectorAll('.kb-card').forEach(function (card) {
    card.addEventListener('dragstart', function (e) { e.dataTransfer.setData('text/plain', card.dataset.uids); card.classList.add('kb-dragging'); });
    card.querySelectorAll('.kb-move').forEach(function (b) { b.addEventListener('click', function () { move(card, b.dataset.to); }); });
    card.querySelectorAll('.kb-setprio').forEach(function (b) {
      b.addEventListener('click', function () {
        if (b.classList.contains('kb-on')) return;
        card.classList.add('kb-busy');
        post('plugin.kaimail_prio', {_uids: card.dataset.uids, _to: b.dataset.prio}).then(function (r) {
          if (r.ok) location.reload(); else { card.classList.remove('kb-busy'); toast('優先度を変えられませんでした: ' + (r.error || '')); }
        });
      });
    });
    var f = card.querySelector('.kb-file'); if (f) f.addEventListener('click', function () { file([card]); });
    var note = card.querySelector('.kb-note'), last = note.value, timer;
    function save() {
      if (note.value === last) return;
      var v = note.value;
      post('plugin.kaimail_note', {_root: card.dataset.root, _note: v}).then(function (r) {
        if (r.ok) { last = v; note.classList.add('kb-saved'); setTimeout(function () { note.classList.remove('kb-saved'); }, 1200); }
        else toast('メモを保存できませんでした');
      });
    }
    note.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(save, 1000); });
    note.addEventListener('blur', save);
  });
  document.querySelectorAll('.kb-col').forEach(function (col) {
    col.addEventListener('dragover', function (e) { e.preventDefault(); col.classList.add('kb-over'); });
    col.addEventListener('dragleave', function () { col.classList.remove('kb-over'); });
    col.addEventListener('drop', function (e) {
      e.preventDefault(); col.classList.remove('kb-over');
      var uids = e.dataTransfer.getData('text/plain');
      var card = document.querySelector('.kb-card[data-uids="' + uids + '"]');
      if (card && card.closest('.kb-col') !== col) move(card, col.dataset.state);
    });
  });
  var all = document.querySelector('.kb-file-all');
  if (all) all.addEventListener('click', function () { file(Array.prototype.slice.call(document.querySelectorAll('.kb-col[data-state=done] .kb-card'))); });
})();
