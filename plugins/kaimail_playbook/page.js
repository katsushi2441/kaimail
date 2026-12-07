// 手順書の画面: 直す・足すの入力と保存、使わなくする
(function () {
  var base = './?_task=mail&_action=';
  function post(action, data, token) {
    var body = new URLSearchParams(data); body.append('_token', token);
    return fetch(base + action, {method: 'POST', body: body, credentials: 'same-origin', headers: {'Content-Type': 'application/x-www-form-urlencoded'}})
      .then(function (r) { return r.json().catch(function () { return {ok: false, error: 'HTTP ' + r.status}; }); });
  }
  var retire = document.querySelector('.kp-retire');
  if (retire) retire.addEventListener('click', function () {
    var doc = retire.closest('.kp-doc');
    if (!confirm('この手順書を使わなくしますか？（版と、やったことの記録は残ります）')) return;
    post('plugin.kaimail_playbook_retire', {_id: doc.dataset.id}, retire.dataset.token).then(function (r) {
      if (r.ok) location.href = base + 'plugin.kaimail_playbook'; else alert('できませんでした: ' + (r.error || ''));
    });
  });
  var form = document.getElementById('kp-form');
  if (!form) return;
  var box = document.getElementById('kp-steps');
  function row(s) {
    s = s || {};
    var d = document.createElement('div'); d.className = 'kp-step';
    d.innerHTML = '<span class="kp-n"></span>'
      + '<label>やること<textarea class="kp-f-do" rows="2" maxlength="300"></textarea></label>'
      + '<label>確かめること<textarea class="kp-f-check" rows="2" maxlength="300"></textarea></label>'
      + '<label class="kp-f-small">当たるとき（空なら毎回）<input class="kp-f-when" maxlength="100" placeholder="カード払いの注文"></label>'
      + '<label class="kp-f-stop"><input type="checkbox" class="kp-f-stopbox"> ここで止まる（人の確認が要る）</label>'
      + '<span class="kp-step-btns"><button type="button" class="kp-btn kp-up" title="上へ">↑</button><button type="button" class="kp-btn kp-down" title="下へ">↓</button><button type="button" class="kp-btn kp-del">消す</button></span>';
    d.querySelector('.kp-f-do').value = s['do'] || '';
    d.querySelector('.kp-f-check').value = s.check || '';
    d.querySelector('.kp-f-when').value = s.when || '';
    d.querySelector('.kp-f-stopbox').checked = !!s.stop;
    d.querySelector('.kp-del').addEventListener('click', function () { d.remove(); number(); });
    d.querySelector('.kp-up').addEventListener('click', function () { if (d.previousElementSibling) box.insertBefore(d, d.previousElementSibling); number(); });
    d.querySelector('.kp-down').addEventListener('click', function () { if (d.nextElementSibling) box.insertBefore(d.nextElementSibling, d); number(); });
    box.appendChild(d);
  }
  function number() { box.querySelectorAll('.kp-step').forEach(function (d, i) { d.querySelector('.kp-n').textContent = (i + 1) + '.'; }); }
  var steps = []; try { steps = JSON.parse(box.dataset.steps || '[]'); } catch (e) {}
  (steps.length ? steps : [{}, {}, {}]).forEach(row); number();
  document.getElementById('kp-add').addEventListener('click', function () { row(); number(); });
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var v = function (n) { return form.elements[n].value; };
    var doc = {id: v('id').trim(), title: v('title').trim(), category: v('category'),
      match: {mail: v('mail'), say: v('say'), not: v('not'), ask: v('ask')}, stops: v('stops'), steps: []};
    box.querySelectorAll('.kp-step').forEach(function (d) {
      doc.steps.push({'do': d.querySelector('.kp-f-do').value, check: d.querySelector('.kp-f-check').value,
        when: d.querySelector('.kp-f-when').value, stop: d.querySelector('.kp-f-stopbox').checked});
    });
    var msg = document.getElementById('kp-msg'); msg.textContent = '保存しています…';
    post('plugin.kaimail_playbook_save', {_doc: JSON.stringify(doc), _new: form.dataset['new']}, form.dataset.token).then(function (r) {
      if (r.ok) location.href = base + 'plugin.kaimail_playbook&_id=' + encodeURIComponent(r.id);
      else msg.textContent = '保存できませんでした: ' + (r.error || '');
    });
  });
})();
