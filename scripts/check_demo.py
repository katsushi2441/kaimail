#!/usr/bin/env python3
"""デモ（demo/index.html か公開URL）をブラウザで開き、操作とスマホ幅の崩れを確かめる。
  python3 scripts/check_demo.py [URL]   （省略時は手元の demo/index.html）
"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parents[1]
url = sys.argv[1] if len(sys.argv) > 1 else (HERE / "demo" / "index.html").as_uri()
out = HERE / "outputs" / "demo_check"; out.mkdir(parents=True, exist_ok=True)
ok = True
with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h, name in ((1366, 900, "pc"), (390, 844, "sp")):
        pg = b.new_page(viewport={"width": w, "height": h})
        errs, track = [], []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("request", lambda r: track.append(r.url) if "simpletrack.php" in r.url else None)
        pg.goto(url); pg.wait_for_timeout(1200)
        pg.evaluate("localStorage.clear()"); pg.reload(); pg.wait_for_timeout(800)
        # 手順書の画面: 3つの区分に1枚ずつ・はじめは出荷連絡の8行・押すと切り替わる
        items, steps = pg.locator("#kp-cats .kp-item").count(), pg.locator("#kp-doc .kp-steps li").count()
        pg.locator(".kp-item[data-id='order-card']").click(); title = pg.locator("#kp-doc h3").inner_text()
        pg.locator(".kp-item[data-id='ship-notice']").click()
        print(name, "手順書", items, "枚・行", steps, "切り替え", title, "見出しのリンク", pg.locator(".kb-playbook").count())
        ok &= items == 3 and steps == 8 and title == "カード払いの注文" and pg.locator(".kb-playbook").count() == 1
        cnt = {s: pg.locator(f".kb-col[data-state={s}] .kb-card").count() for s in ("todo", "wait", "done")}
        nudge = pg.locator(".kb-nudge").count()
        sw = pg.evaluate("document.documentElement.scrollWidth")
        print(name, "列", cnt, "督促どき", nudge, "横幅", sw, "/", w, "計測", len(track), "エラー", errs)
        ok &= not errs and sw <= w and len(track) >= 1 and sum(cnt.values()) == 9
        pg.screenshot(path=str(out / f"{name}.png"), full_page=(name == "pc"))
        if name == "pc":
            pg.locator(".kb-card[data-uid='1043'] .kb-setprio[data-prio=hi]").click()
            hi = pg.locator(".kb-card[data-uid='1043']").get_attribute("class")
            pg.locator(".ask", has_text="みなと製作所").click()
            st = pg.locator(".kb-card[data-uid='1042']").evaluate("c => c.closest('.kb-col').dataset.state")
            # 手順書: 「出荷連絡して」→ 手順書を引いて下書きで止まる → 「送って」→ 残りは振り分けだけ → 振り分けで全部済み
            pg.locator(".ask", has_text="出荷連絡して").click()
            r1 = pg.locator(".kb-card[data-uid='1044'] .kp-card-rec").inner_text()
            open1, draft = pg.locator("#kp-open .kp-rec").count(), pg.locator("#log .draft").count()
            st1 = pg.locator(".kb-card[data-uid='1044']").evaluate("c => c.closest('.kb-col').dataset.state")
            pg.locator(".ask", has_text="送って").click()
            r2 = pg.locator(".kb-card[data-uid='1044'] .kp-card-rec").inner_text()
            st2 = pg.locator(".kb-card[data-uid='1044']").evaluate("c => c.closest('.kb-col').dataset.state")
            pg.locator(".ask", has_text="振り分けて").click()
            open3 = pg.locator("#kp-open .kp-rec").count(); r3 = pg.locator("#kp-doc .kp-rec summary").inner_text()
            print("手順書:", r1, "/ 進行中", open1, "下書き", draft, "列", st1, "→", r2, "列", st2, "→ 進行中", open3, r3)
            ok &= "まだ 5 行" in r1 and open1 == 1 and draft == 1 and st1 == "todo" and "まだ 1 行" in r2 and st2 == "done" and open3 == 0 and "全部済み" in r3
            left = pg.locator(".kb-col[data-state=done] .kb-card").count()
            log = pg.locator("#log pre").count()
            copy = pg.locator("#copy").get_attribute("data-copy"); x = pg.locator("#xshare").get_attribute("href")
            print("急ぎ", "kb-p-hi" in hi, "AI→相手待ち", st, "振り分け後の完了", left, "AIの記録", log)
            print("コピー文", copy[:40], "… X", "text=" in x and "url=" in x)
            ok &= "kb-p-hi" in hi and st == "wait" and left == 0 and log == 4
            pg.screenshot(path=str(out / "pc_after.png"), full_page=True)
        # メールを開くと、その1通の URL とコピーボタンが出る（URL は uid を指し、横にはみ出さない）
        first = pg.locator(".kb-card").first; uid = first.get_attribute("data-uid")
        first.locator(".kb-subj").click(); pg.wait_for_timeout(300)
        murl = pg.locator("#m-url").input_value(); pg.locator("#m-copy").click(); pg.wait_for_timeout(200)
        btn = pg.locator("#m-copy").inner_text(); sw2 = pg.evaluate("document.documentElement.scrollWidth")
        box = pg.locator(".murl").bounding_box()
        print(name, "メールのURL", murl, "ボタン", btn, "枠の右端", round(box["x"] + box["width"]), "/", w)
        ok &= f"_uid={uid}&_action=show" in murl and btn == "コピーしました" and sw2 <= w and box["x"] + box["width"] <= w
        pg.screenshot(path=str(out / f"{name}_mail.png"))
    b.close()
print("結果:", "OK" if ok else "NG")
