#!/usr/bin/env python3
"""メールの表示で、背景と同じ色の文字だけが読める色に変わるかを確かめる（kaimail.js の initKaimailReadableText）。
サーバーは起こさない。 /usr/bin/python3 scripts/check_readable_text.py"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

JS = (Path(__file__).resolve().parents[1] / "plugins/kaimail/kaimail.js").read_text(encoding="utf-8")
B, W = "rgb(0, 0, 0)", "rgb(255, 255, 255)"
CASES = [  # id, HTML, 期待する文字色
    ("white", '<div id="white" style="color:#fff!important">白地に白</div>', B),
    ("inherit", '<div style="color:rgb(255,255,255)!important"><p id="inherit">白を受け継ぐ</p></div>', B),
    ("pale", '<p id="pale" style="color:#e8e8e8">白地にごく薄い灰色</p>', B),
    ("alpha", '<p id="alpha" style="color:rgba(0,0,0,.05)">ほぼ透明</p>', B),
    ("inner", '<div style="color:#fff">白<span id="inner" style="color:#00f">中の青</span></div>', "rgb(0, 0, 255)"),
    ("nest", '<div style="color:#fff">白<span id="nest" style="background:#222">濃い背景で白を受け継ぐ</span></div>', W),
    ("button", '<a id="button" style="background:#1f6feb;color:#fff">青いボタン</a>', W),
    ("dark", '<table bgcolor="#222222"><tr><td id="dark" style="color:#fff">濃い背景</td></tr></table>', W),
    ("image", '<div style="background-image:linear-gradient(#000,#000)"><p id="image" style="color:#fff">画像の上</p></div>', W),
    ("gray", '<p id="gray" style="color:#888">ふつうの灰色</p>', "rgb(136, 136, 136)"),
    ("darkhide", '<div style="background:#000"><p id="darkhide" style="color:#000">黒地に黒</p></div>', W),
    ("normal", '<p id="normal">ふつうの文字</p>', B),
]
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.set_content('<body style="background:#fff;color:#000"><div id="messagebody">' + "".join(c[1] for c in CASES) + "</div></body>")
    pg.evaluate("""() => { window.q = []; window.rcmail = {task: 'mail', env: {action: 'show'}, add_onload: f => q.push(f)};
        const e = {length: 0}; window.$ = () => e; }""")
    pg.add_script_tag(content=JS)
    pg.evaluate("() => q.filter(f => f.name === 'initKaimailReadableText').forEach(f => f())")
    bad = 0
    for i, _, want in CASES:
        got = pg.evaluate("i => getComputedStyle(document.getElementById(i)).color", i)
        bad += got != want
        print("OK" if got == want else "NG", i, got)
    b.close()
sys.exit(1 if bad else 0)
