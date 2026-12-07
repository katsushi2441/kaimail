#!/usr/bin/env python3
"""デモ（demo/index.html）に手順書の画面を足した1回きりの書き換え（2026-12-07）。もう一度走らせても二重には足さない。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
F = HERE / "demo" / "index.html"
s = F.read_text(encoding="utf-8")
if 'id="playbook"' in s:
    raise SystemExit("もう入っている")


def rep(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:60])
    s = s.replace(old, new)


# 手順書は製品の見本（cli/playbooks.example）をそのまま載せる
PB = [json.loads((HERE / "cli" / "playbooks.example" / f"{n}.json").read_text(encoding="utf-8")) for n in ("inquiry-customer", "order-card", "ship-notice")]

CSS = r"""
.kb-playbook{border:1px solid #1f6feb;color:#1f6feb;background:#fff;border-radius:8px;padding:4px 12px;text-decoration:none;font-size:14px}
.kp-card-rec{display:block;width:100%;margin-top:6px;padding:3px 8px;border:1px solid #f0c36d;border-radius:6px;background:#fffaf0;color:#8a5a00;font:inherit;font-size:12px;font-weight:700;text-align:left;cursor:pointer}
.kp-card-rec.kp-all{border-color:#bfe3cc;background:#f6fbf8;color:#1e7d43}
.pb-lead{margin:0 0 12px;max-width:860px;color:#33405a}
.kp-sec,.kp-cat,.kp-doc{background:#fff;border:1px solid #dde3ea;border-radius:10px;padding:12px 16px;margin-bottom:14px;min-width:0}
.kp-sec h3,.kp-cat h3{margin:0 0 4px;font-size:16px}
.kp-lead{margin:0 0 8px;color:#5b6575;font-size:13px}.kp-empty{margin:4px 0;color:#8a94a3;font-size:13px}
.kp-count{display:inline-block;min-width:24px;padding:0 7px;border-radius:12px;background:#eef1f5;font-size:13px;text-align:center;font-weight:400}
.kp-cats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;align-items:start;margin-bottom:14px}
.kp-cat{margin-bottom:0}
.kp-cat[data-cat=inquiry]{border-top:4px solid #1f6feb}.kp-cat[data-cat=order]{border-top:4px solid #e0a000}.kp-cat[data-cat=ship]{border-top:4px solid #27ae60}
.kp-item{display:block;width:100%;margin-top:8px;padding:8px 10px;border:1px solid #d6dce4;border-radius:8px;background:#fff;color:#1d2433;font:inherit;text-align:left;cursor:pointer}
.kp-item:hover{border-color:#1f6feb;background:#f6f9ff}
.kp-item.kp-on{border-color:#1f6feb;box-shadow:0 0 0 2px #cfe0fb}
.kp-item b{display:block}.kp-meta{display:block;color:#6b7585;font-size:12px;font-weight:400}.kp-say{display:block;margin-top:2px;color:#4a5568;font-size:12px}
.kp-doc-head{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;margin-bottom:6px}
.kp-doc-head h3{margin:0;font-size:19px}.kp-doc-head .kp-meta{display:inline}
.kp-tag{padding:1px 10px;border-radius:12px;font-size:12px;font-weight:700;color:#fff;background:#9aa5b4}
.kp-tag-inquiry{background:#1f6feb}.kp-tag-order{background:#c98f00}.kp-tag-ship{background:#1e9950}
.kp-doc h4{margin:16px 0 6px;padding-left:8px;border-left:4px solid #1f6feb;font-size:15px}
.kp-match{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 16px}
.kp-match>div{min-width:0}
.kp-match h5{margin:0;font-size:12px;color:#6b7585}.kp-doc ul{margin:2px 0 4px;padding-left:1.3em}
.kp-steps{margin:0;padding:0;list-style:none;counter-reset:kp}
.kp-steps li{counter-increment:kp;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:4px 14px;padding:8px 10px 8px 38px;border:1px solid #e3e8ee;border-radius:8px;margin-bottom:6px;position:relative}
.kp-steps li::before{content:counter(kp);position:absolute;left:10px;top:8px;width:20px;height:20px;border-radius:50%;background:#eef1f5;text-align:center;font-size:12px;line-height:20px;font-weight:700}
.kp-steps li.kp-stop{border-color:#f0b4ad;background:#fff7f6}
.kp-do{font-weight:600}.kp-check{color:#35506b}.kp-check::before{content:"確かめる: ";color:#6b7585;font-size:12px}
.kp-stopmark{display:inline-block;margin-right:6px;padding:0 7px;border-radius:10px;background:#e74c3c;color:#fff;font-size:11px;font-weight:700;vertical-align:1px}
.kp-when{display:inline-block;margin-left:6px;padding:0 7px;border-radius:10px;background:#eef1f5;color:#4a5568;font-size:11px;font-weight:400}
.kp-rec{border:1px solid #d6e6dc;border-radius:8px;margin-top:6px;background:#f6fbf8}
.kp-rec.kp-rec-open{border-color:#f0c36d;background:#fffaf0}
.kp-rec summary{padding:6px 10px;cursor:pointer}.kp-rec summary .kp-meta{display:inline;margin-left:8px}
.kp-rsteps{margin:0;padding:0 10px 8px;list-style:none}
.kp-rsteps li{display:grid;grid-template-columns:56px minmax(0,1fr);gap:8px;padding:3px 0;border-top:1px dashed #e3e8ee;font-size:13px}
.kp-state{display:inline-block;height:20px;border-radius:10px;text-align:center;font-size:11px;line-height:20px;font-weight:700;background:#eef1f5;color:#4a5568}
.kp-st-done .kp-state{background:#dff3e6;color:#1e7d43}.kp-st-todo .kp-state{background:#ffe3b3;color:#8a5a00}.kp-st-na .kp-rdo{color:#8a94a3}
.kp-note{display:block;color:#35506b;font-size:12px}
.log .draft{margin:4px 0 0;padding:6px 8px;border:1px solid #b9d7f5;border-radius:6px;background:#eef6ff;white-space:pre-wrap;word-break:break-all;font-size:12px;line-height:1.6}
.log .draft b{display:block;color:#1d4f80}
"""
rep("@media (max-width:1100px){.app{", CSS.strip("\n") + "\n@media (max-width:1100px){.app{")
rep("@media (max-width:900px){.kb-board{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.steps,.feat{grid-template-columns:minmax(0,1fr)}}",
    "@media (max-width:900px){.kb-board{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.steps,.feat,.kp-cats{grid-template-columns:minmax(0,1fr)}}\n"
    "@media (max-width:760px){.kp-match,.kp-steps li{grid-template-columns:minmax(0,1fr)}}")

# 見出しの横に「手順書」（実物のボードと同じ場所）
rep('  <button type="button" id="reset">はじめの状態に戻す</button>',
    '  <a class="kb-playbook" href="#playbook">手順書</a>\n  <button type="button" id="reset" style="margin-left:0">はじめの状態に戻す</button>')
rep(".demo-head button{margin-left:auto;", ".demo-head .kb-playbook{margin-left:auto}\n.demo-head button{")

HTML = """
<section class="sec" id="playbook">
  <h2>手順書（AI への指示と確認事項）</h2>
  <p class="pb-lead">「出荷連絡して」のような短い指示や、メールの URL を渡すだけで、AI が何をして、何を確かめ、どこで止まるか。それを書いておくのが手順書です。AI は一覧から当たる手順書を選んで「この手順書で進めます」と示し、1行ずつ、やったことと確かめたことを記録します。上の「AI に頼む」で「出荷連絡して」を押すと、記録がここに付きます。</p>
  <div id="kp-open"></div>
  <div class="kp-cats" id="kp-cats"></div>
  <div id="kp-doc"></div>
</section>
"""
rep('</div>\n\n<div class="modal" id="modal">', '</div>\n' + HTML + '\n<div class="modal" id="modal">')

# できること・質問・構造化データ・説明文
rep("    <div><b>宛先別受信箱</b>",
    "    <div><b>手順書で AI の仕事をそろえる</b>問合せ・注文・出荷のメールごとに、やること・確かめること・止まるところを手順書に書いておけます。AI は手順書を引いて進め、どこまでやったかが看板のカードに出ます。</div>\n    <div><b>宛先別受信箱</b>")
Q = "手順書は何に使いますか？"
A = "AI に毎回同じ説明をしなくて済むようにするものです。「出荷連絡して」のような短い指示や、メールの URL だけで、やること・確かめること・止まるところが決まります。AI は当たる手順書を選んで示してから進め、1行ずつ記録を付けるので、どこまで済んだかを人があとから確かめられます。手順書を書き換えられるのは人だけです。"
rep('  <details><summary>複数の人で同じ受信箱を見られますか？</summary>',
    f'  <details><summary>{Q}</summary><p>{A}</p></details>\n  <details><summary>複数の人で同じ受信箱を見られますか？</summary>')
rep('{"@type":"Question","name":"複数の人で同じ受信箱を見られますか？"',
    json.dumps({"@type": "Question", "name": Q, "acceptedAnswer": {"@type": "Answer", "text": A}}, ensure_ascii=False, separators=(",", ":"))
    + ',\n{"@type":"Question","name":"複数の人で同じ受信箱を見られますか？"')

# 動き
rep("  var data, log = [];", "  var PKEY = 'kaimail-demo-pb-v1';\n  var CATS = {inquiry: '問合せ', order: '注文', ship: '出荷'};\n  var STATES = {todo: 'まだ', done: '済み', na: '対象外'};\n"
    "  // 手順書（製品に付く見本の3枚と同じもの）\n  var PB = " + json.dumps(PB, ensure_ascii=False, separators=(",", ":")) + ";\n"
    "  var data, log = [], recs = [], cur = 'ship-notice';\n"
    r"""  function loadRecs() { try { recs = JSON.parse(localStorage.getItem(PKEY)) || []; } catch (e) { recs = []; } }
  function saveRecs() { try { localStorage.setItem(PKEY, JSON.stringify(recs)); } catch (e) {} }
  function pbById(id) { for (var i = 0; i < PB.length; i++) if (PB[i].id === id) return PB[i]; return null; }
  function recOf(uid) { for (var i = 0; i < recs.length; i++) if (recs[i].uid === uid) return recs[i]; return null; }
  function left(r) { return r.steps.filter(function (x) { return x.state === 'todo'; }).length; }
  function check(r, n, state, note) { r.steps[n - 1].state = state; r.steps[n - 1].note = note || ''; saveRecs(); }
  function recHtml(r, open) {
    var p = pbById(r.playbook), n = left(r);
    return '<details class="kp-rec' + (n ? ' kp-rec-open' : '') + '"' + (open ? ' open' : '') + '><summary><b>' + esc(r.title) + '</b><span class="kp-meta">' + esc(p.title) + '・' + (n ? 'まだ ' + n + ' 行' : '全部済み') + '</span></summary><ol class="kp-rsteps">'
      + p.steps.map(function (x, i) { var st = r.steps[i]; return '<li class="kp-st-' + st.state + '"><span class="kp-state">' + STATES[st.state] + '</span><span class="kp-rdo">' + (x.stop ? '<span class="kp-stopmark">止まる</span>' : '') + esc(x.do) + (st.note ? '<span class="kp-note">' + esc(st.note) + '</span>' : '') + '</span></li>'; }).join('')
      + '</ol></details>';
  }
  function ul(a) { return a.length ? '<ul>' + a.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>' : '<p class="kp-empty">なし</p>'; }
  function renderPb() {
    var open = recs.filter(function (r) { return left(r); });
    document.getElementById('kp-open').innerHTML = '<div class="kp-sec"><h3>進行中の件 <span class="kp-count">' + open.length + '</span></h3><p class="kp-lead">手順書に沿って進めていて、「まだ」の行が残っている件です。</p>'
      + (open.length ? open.map(function (r) { return recHtml(r, true); }).join('') : '<p class="kp-empty">「まだ」が残っている件はありません。</p>') + '</div>';
    document.getElementById('kp-cats').innerHTML = Object.keys(CATS).map(function (c) {
      var l = PB.filter(function (p) { return p.category === c; });
      return '<div class="kp-cat" data-cat="' + c + '"><h3>' + CATS[c] + ' <span class="kp-count">' + l.length + '</span></h3>' + l.map(function (p) {
        return '<button type="button" class="kp-item' + (p.id === cur ? ' kp-on' : '') + '" data-id="' + p.id + '"><b>' + esc(p.title) + '</b><span class="kp-meta">' + p.steps.length + ' 行・止まるところ ' + p.stops.length + '</span><span class="kp-say">指示: ' + esc(p.match.say.join('／')) + '</span></button>'; }).join('') + '</div>';
    }).join('');
    var p = pbById(cur), mine = recs.filter(function (r) { return r.playbook === cur; });
    document.getElementById('kp-doc').innerHTML = '<article class="kp-doc"><div class="kp-doc-head"><span class="kp-tag kp-tag-' + p.category + '">' + CATS[p.category] + '</span><h3>' + esc(p.title) + '</h3><span class="kp-meta">id ' + esc(p.id) + '</span></div>'
      + '<h4>1. どのメール、どの指示にあたるか</h4><div class="kp-match"><div><h5>メール</h5>' + ul(p.match.mail) + '</div><div><h5>指示</h5>' + ul(p.match.say) + '</div><div><h5>当たらないもの</h5>' + ul(p.match.not) + '</div><div><h5>聞くとき</h5>' + ul(p.match.ask) + '</div></div>'
      + '<h4>2. やること、確かめること</h4><ol class="kp-steps">' + p.steps.map(function (x) { return '<li' + (x.stop ? ' class="kp-stop"' : '') + '><span class="kp-do">' + (x.stop ? '<span class="kp-stopmark">止まる</span>' : '') + esc(x.do) + (x.when ? '<span class="kp-when">' + esc(x.when) + '</span>' : '') + '</span><span class="kp-check">' + esc(x.check) + '</span></li>'; }).join('') + '</ol>'
      + '<h4>3. やったこと <span class="kp-count">' + mine.length + '</span></h4>' + (mine.length ? mine.map(function (r) { return recHtml(r, true); }).join('') : '<p class="kp-empty">この手順書で進めた件は、まだありません。</p>')
      + '<h4>4. 止まるところ</h4>' + ul(p.stops)
      + '<p class="kp-lead" style="margin-top:12px">実物では、この画面で手順書を足したり直したりできます。直す前の版も残ります。</p></article>';
    document.querySelectorAll('.kp-item').forEach(function (b) { b.addEventListener('click', function () { cur = b.dataset.id; renderPb(); }); });
  }
  function showPb(id) { cur = id; renderPb(); document.getElementById('playbook').scrollIntoView({behavior: 'smooth'}); }
""")

# カードに記録を出す
rep("      + (t.order ? '<span class=\"kb-order\">案件 ' + esc(t.order) + '</span>' : '')",
    "      + (t.order ? '<span class=\"kb-order\">案件 ' + esc(t.order) + '</span>' : '')\n"
    "      + (rec ? '<button type=\"button\" class=\"kp-card-rec' + (left(rec) ? '' : ' kp-all') + '\">手順書: ' + esc(pbById(rec.playbook).title) + '（' + (left(rec) ? 'まだ ' + left(rec) + ' 行' : '全部済み') + '）</button>' : '')")
rep("    var old = t.state !== 'done' && t.prio === 'normal' && t.days >= STALE;",
    "    var old = t.state !== 'done' && t.prio === 'normal' && t.days >= STALE, rec = recOf(t.uid);")
rep("      el.querySelector('.kb-subj').addEventListener('click', function () { openMail(t); });",
    "      el.querySelector('.kb-subj').addEventListener('click', function () { openMail(t); });\n"
    "      var pr = el.querySelector('.kp-card-rec'); if (pr) pr.addEventListener('click', function () { showPb(recOf(t.uid).playbook); });")
rep("    renderAsks();\n  }", "    renderAsks(); renderPb();\n  }")

# AI に頼む: 出荷の連絡は、手順書を引いて進める2段にする
i = s.index("    {q: 'うみの電機から出荷の連絡が来た。投光器の件は完了にして'")
j = s.index("    {q: '完了したものを振り分けて'")
NEW = r"""    {q: '（出荷のお知らせのメールの URL を貼って）出荷連絡して', ok: function () { var t = byUid(1044); return t && t.state !== 'done' && !recOf(1044); },
     run: function () {
       var p = pbById('ship-notice'), r = {id: 'r20261207-101500', playbook: p.id, title: '受注 1031 LED投光器 50W ×10（うみの電機の出荷のお知らせ）', uid: 1044, steps: p.steps.map(function () { return {state: 'todo', note: ''}; })};
       recs.push(r);
       check(r, 1, 'done', '受注 1031・LED投光器 50W ×10。仕入先のメールと受注の記録が同じ');
       check(r, 2, 'done', '受注の画面に「発注済」');
       check(r, 3, 'na', 'カード払いの注文');
       r.steps[3].note = '下書きを見せた。「送って」を待っている'; saveRecs(); cur = p.id;
       return {cmd: ['kaimail_playbook {}', 'kaimail_playbook {"id":"ship-notice"}', 'kaimail_read {"uid":"1044"}',
           'kaimail_check {"playbook":"ship-notice","uid":"1044","step":1,"note":"受注 1031・品名・数量が同じ"}',
           'kaimail_check {"record":"' + r.id + '","step":2,"note":"受注の画面に「発注済」"}',
           'kaimail_check {"record":"' + r.id + '","step":3,"state":"na","note":"カード払いの注文"}',
           'kaimail_new {"to":["yamamoto@hamakaze-densetsu.example"],"subject":"' + DRAFT.subj + '","body":"…"}', '  → 下書きと合言葉 ' + DRAFT.confirm + '（まだ送っていない）'].join('\n'),
         a: '「仕入先からの出荷連絡」の手順書で進めます。3行目まで確かめました。4行目は止まるところです。下書きの全文を見て、よければ「送って」と言ってください。', draft: DRAFT, uids: [1044]}; }},
    {q: '下書きを見た。送って', ok: function () { var r = recOf(1044); return r && r.steps[4].state === 'todo'; },
     run: function () {
       var r = recOf(1044);
       check(r, 4, 'done', '宛先はお客様。出荷日・運送会社・送り状番号が仕入先のメールと同じ。「送って」を受けた');
       check(r, 5, 'done', '送信の記録に本文がある。控えが受信箱に届いた');
       check(r, 6, 'done', '受注の画面に「出荷連絡済」');
       check(r, 7, 'done', '決済の状態が確定に変わった');
       [1044, 1031].forEach(function (u) { var t = byUid(u); if (t) t.state = 'done'; });
       return {cmd: ['kaimail_new {…見せた下書きと同じ内容…,"send":true,"confirm":"' + DRAFT.confirm + '"}', '  → 送った',
           'kaimail_check {"record":"' + r.id + '","step":4}', 'kaimail_check {"record":"' + r.id + '","step":5,"note":"控えが受信箱に届いた"}',
           '（受発注の窓口）受注 1031 に発送の印', 'kaimail_check {"record":"' + r.id + '","step":6,"note":"受注の画面に「出荷連絡済」"}',
           '（決済の窓口）売上を確定', 'kaimail_check {"record":"' + r.id + '","step":7,"note":"決済の状態が確定"}',
           'kaimail_set {"uids":["1044","1031"],"to":"done"}'].join('\n'),
         a: 'お客様へ出荷のお知らせを送り、受注に発送の印を付け、売上を確定しました。看板は完了にしました。手順書の残りは8行目（この件のメールの振り分け）だけです。', uids: [1044, 1031]}; }},
"""
s = s[:i] + NEW + s[j:]
rep("  var ASKS = [", "  var DRAFT = {to: 'はまかぜ電設 山本様 <yamamoto@hamakaze-densetsu.example>', subj: '【出荷のお知らせ】LED投光器 50W ×10（受注 1031）', confirm: '3f9a1c07b2',\n"
    "    body: 'はまかぜ電設 山本様\\n\\nくらげ商事です。ご注文の LED投光器 50W 10台を、本日出荷いたしました。\\n運送会社: くらげ運輸\\n送り状番号: 1234-5678-9012\\n\\n到着まで今しばらくお待ちください。\\n\\nくらげ商事'};\n  var ASKS = [")
# 振り分けたら、手順書の最後の行（振り分け）も済みにする
rep("       l.forEach(function (t) { data.splice(data.indexOf(t), 1); });\n       return {cmd: 'kaimail_file ' + JSON.stringify({uids: l.map(function (t) { return String(t.uid); })}),",
    "       var r = recOf(1044), fin = r && r.steps[7].state === 'todo' && r.steps[4].state === 'done' && l.some(function (t) { return t.uid === 1044; });\n"
    "       l.forEach(function (t) { data.splice(data.indexOf(t), 1); });\n"
    "       if (fin) check(r, 8, 'done', '受信箱に、この件のメールが残っていない');\n"
    "       return {cmd: 'kaimail_file ' + JSON.stringify({uids: l.map(function (t) { return String(t.uid); })}) + (fin ? '\\nkaimail_check {\"record\":\"' + r.id + '\",\"step\":8,\"note\":\"受信箱に残っていない\"}' : ''),")
rep("受信箱には動きのあるものだけが残っています。', uids: []}; }}", "受信箱には動きのあるものだけが残っています。' + (fin ? '出荷連絡の手順書は、全部済みになりました。' : ''), uids: []}; }}")
rep("'</pre><p class=\"a\">' + esc(r.a) + '</p>');",
    "'</pre><p class=\"a\">' + esc(r.a) + '</p>' + (r.draft ? '<div class=\"draft\"><b>下書き（まだ送っていない）</b>宛先: ' + esc(r.draft.to) + '\\n件名: ' + esc(r.draft.subj) + '\\n\\n' + esc(r.draft.body) + '</div>' : ''));")
rep("try { localStorage.removeItem(KEY); } catch (e) {} log = [];", "try { localStorage.removeItem(KEY); localStorage.removeItem(PKEY); } catch (e) {} log = []; recs = []; cur = 'ship-notice';")
rep("  load(); render();\n})();", "  load(); loadRecs(); render();\n})();")
F.write_text(s, encoding="utf-8")
print("書いた", len(s))
