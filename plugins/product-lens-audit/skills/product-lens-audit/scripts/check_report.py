#!/usr/bin/env python3
"""Render-check a product-lens-audit report in a headless browser.

Usage:
    python check_report.py report.html [--out ./report-check] [--browser /path/to/chrome]

Opens the page as desktop (1280px), tablet (820px, touch) and phone (390px, touch),
runs the checks from SKILL.md step 5, saves screenshots and prints a summary.
Exit code 0 = all checks passed, 1 = something failed, 2 = could not run.

Needs: pip install playwright && playwright install chromium
(or pass --browser with the path to an installed Chrome/Chromium).
"""
import argparse
import asyncio
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

VIEWS = [
    ("desktop", dict(viewport={"width": 1280, "height": 900})),
    ("tablet", dict(viewport={"width": 820, "height": 1100}, is_mobile=True, has_touch=True)),
    ("phone", dict(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)),
]

# Returns a dict of simple facts about the rendered page.
PROBE = """(vw) => {
  const VW = vw || innerWidth;  // configured width: mobile emulation widens innerWidth to fit wide content
  const q = s => document.querySelector(s);
  const svgKids = s => { const e = q(s + ' svg'); return e ? e.childElementCount : 0; };
  const cells = [...document.querySelectorAll('#tbody td, #ptbody td')];
  const selOf = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + [...e.classList].slice(0, 2).map(c => '.' + c).join('');
  const path = e => { const p = []; for (let x = e; x && x !== document.body && p.length < 4; x = x.parentElement) p.unshift(selOf(x)); return p.join(' > '); };
  // Widest element past the right edge, outside any scroll/clip container of its own
  // (body uses overflow-x:clip, so cut-off content does not always make the page scroll).
  const inOwnScroller = e => { for (let x = e.parentElement; x && x !== document.body; x = x.parentElement) { if (getComputedStyle(x).overflowX !== 'visible') return true; } return false; };
  let widest = null;
  for (const e of document.body.querySelectorAll('*')) {
    const r = e.getBoundingClientRect();
    if (!r.width || r.right <= VW + 1 || e.closest('#tip, svg > *') || getComputedStyle(e).position === 'fixed' || inOwnScroller(e)) continue;
    if (!widest || r.right > widest.right || (r.right === widest.right && r.width < widest.width))
      widest = { sel: path(e), width: Math.round(r.width), right: Math.round(r.right) };
  }
  return {
    widest,
    scrollWidth: document.documentElement.scrollWidth,
    width: VW,
    radar: svgKids('#radar'),
    matrix: svgKids('#mx'),
    funnelRows: document.querySelectorAll('#funnel .step').length,
    since: !!q('#since'),
    sinceRows: document.querySelectorAll('#ptbody tr').length,
    kpis: [...document.querySelectorAll('#kpis .num')].filter(n => n.textContent.trim()).length,
    rows: document.querySelectorAll('#tbody tr').length,
    badCells: cells.filter(td => !(td.children.length === 1 && td.firstElementChild.classList.contains('cv'))).length,
    tableTerms: document.querySelectorAll('#tbody .t').length,
    terms: document.querySelectorAll('.t').length,
    overflows: [...document.querySelectorAll('.step .lab, .step .lab small, .kpi small, .kpi .num, .stop p, .stop h3, .card h3, .launch small, .launch li, .src > span, .extra li')].filter(e => e.offsetParent && e.scrollWidth > e.clientWidth + 2).length,
    overlaps: [...document.querySelectorAll('#funnel .track, .kpi, .stop, .launch')].reduce((n, box) => {
      const kids = [...box.querySelectorAll('span, small, b, .note, .ndl')].filter(e => e.offsetParent && e.textContent.trim());
      for (let i = 0; i < kids.length; i++) for (let j = i + 1; j < kids.length; j++) {
        if (kids[i].contains(kids[j]) || kids[j].contains(kids[i])) continue;
        const a = kids[i].getBoundingClientRect(), b = kids[j].getBoundingClientRect();
        if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) n++;
      }
      return n;
    }, 0),
  };
}"""

TIP_VISIBLE = "() => getComputedStyle(document.getElementById('tip') || document.body).display !== 'none' && !!document.getElementById('tip')"


def script_check(html: str) -> str | None:
    """Return an error string if the last <script> does not parse (needs node)."""
    node = shutil.which("node")
    if not node or "<script>" not in html:
        return None
    src = html[html.rindex("<script>") + 8: html.rindex("</script>")]
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(src)
    r = subprocess.run([node, "--check", f.name], capture_output=True, text=True)
    return None if r.returncode == 0 else r.stderr.strip().splitlines()[-1]


async def check_view(browser, url, name, ctx_args, out):
    fails, notes = [], []
    ctx = await browser.new_context(**ctx_args)
    page = await ctx.new_page()
    page.set_default_timeout(10000)
    errors = []
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" else None)
    await page.goto(url)
    await page.wait_for_timeout(1500)
    p = await page.evaluate(PROBE, ctx_args["viewport"]["width"])

    w = p.get("widest")
    where = f"; widest: {w['sel']} ({w['width']}px wide, right edge at {w['right']}px)" if w else ""
    if p["scrollWidth"] > p["width"] + 1:
        fails.append(f"sideways scroll: page is {p['scrollWidth']}px wide in a {p['width']}px viewport{where}")
    elif w:
        fails.append(f"content is cut off at the right edge of a {p['width']}px viewport{where}")
    for key, label in [("radar", "radar chart"), ("matrix", "impact-effort matrix")]:
        if not p[key]:
            fails.append(f"{label} is empty")
    if not p["funnelRows"]:
        fails.append("funnel / leaks block is empty")
    if not p["kpis"]:
        fails.append("KPI row has no numbers")
    if not p["rows"]:
        fails.append("opportunities table is empty")
    if p["badCells"]:
        fails.append(f"{p['badCells']} table cells are not wrapped in one .cv (breaks the phone layout)")
    if p["since"] and not p["sinceRows"]:
        fails.append("'Since the last audit' section is shown but its table is empty")
    if p["overflows"]:
        fails.append(f"{p['overflows']} labels overflow their box (text runs into the next column)")
    if p["overlaps"]:
        fails.append(f"{p['overlaps']} overlapping text labels in the funnel, KPIs or journey")
    if not p["terms"]:
        notes.append("no tooltip terms found (.t)")

    await page.screenshot(path=str(out / f"{name}-top.png"))

    # Tooltip: hover on desktop, tap (and second tap closes) on touch.
    term = await page.query_selector("#ops .t") or await page.query_selector(".t")
    if term:
        await term.scroll_into_view_if_needed()
        await page.wait_for_timeout(200)
        try:
            if name == "desktop":
                await term.hover(timeout=5000)
            else:
                await term.tap(timeout=5000)
            reached = True
        except Exception as e:  # something covers the term: report it, do not crash
            reached = False
            fails.append(f"tooltip term cannot be reached by {'hover' if name == 'desktop' else 'tap'}: {str(e).splitlines()[0]}")
        await page.wait_for_timeout(250)
        if not reached:
            pass
        elif not await page.evaluate(TIP_VISIBLE):
            fails.append("tooltip does not open on " + ("hover" if name == "desktop" else "tap"))
        else:
            await page.screenshot(path=str(out / f"{name}-tooltip.png"))
            if name != "desktop":
                await term.tap(timeout=5000)
                await page.wait_for_timeout(250)
                if await page.evaluate(TIP_VISIBLE):
                    fails.append("tooltip does not close on a second tap")

    # Filters: each chip re-renders the table; cells and tooltips must survive.
    try:
        chips = await page.query_selector_all("#ops .chip[data-f]")
        for chip in chips:
            f = await chip.get_attribute("data-f")
            await chip.click()
            await page.wait_for_timeout(200)
            p2 = await page.evaluate(PROBE, ctx_args["viewport"]["width"])
            if p2["rows"] == 0 and f == "all":
                fails.append("filter 'all' leaves the table empty")
            if p2["badCells"]:
                fails.append(f"after filter '{f}' table cells lose their .cv wrapper")
            if p["tableTerms"] and p2["rows"] and p2["tableTerms"] == 0 and f == "all":
                fails.append("tooltips disappear from the table after filtering")
        if chips:
            await chips[0].click()
            await page.wait_for_timeout(200)

    except Exception as e:  # a covered or moving chip: report it, do not crash
        fails.append(f"filter chips cannot be clicked: {str(e).splitlines()[0]}")

    for sel, label in [("#ops", "table"), ("#plan", "plan")]:
        if await page.query_selector(sel):
            await page.evaluate(f"document.querySelector('{sel}').scrollIntoView()")
            await page.wait_for_timeout(200)
            await page.screenshot(path=str(out / f"{name}-{label}.png"))

    if name == "phone":
        await page.emulate_media(color_scheme="dark")
        await page.evaluate("scrollTo(0,0)")
        await page.wait_for_timeout(300)
        await page.screenshot(path=str(out / "phone-dark.png"))

    fails += errors
    await ctx.close()
    return {"view": name, "ok": not fails, "fails": fails, "notes": notes, "facts": p}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("--out", default="report-check")
    ap.add_argument("--browser", help="path to Chrome/Chromium if Playwright's own is not installed")
    a = ap.parse_args()

    path = pathlib.Path(a.report).resolve()
    if not path.exists():
        print(f"not found: {path}")
        return 2
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    results = []
    err = script_check(path.read_text(encoding="utf-8"))
    if err:
        results.append({"view": "script", "ok": False, "fails": [f"script does not parse: {err}"]})

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("playwright is not installed: pip install playwright && playwright install chromium")
        return 2

    async with async_playwright() as pw:
        launch = {"args": ["--no-sandbox"]}
        exe = a.browser or next((shutil.which(b) for b in ("google-chrome", "chromium", "chromium-browser") if shutil.which(b)), None)
        try:
            browser = await pw.chromium.launch(**launch)
        except Exception:
            if not exe:
                print("no browser: run `playwright install chromium` or pass --browser")
                return 2
            browser = await pw.chromium.launch(executable_path=exe, **launch)
        for name, ctx_args in VIEWS:
            results.append(await check_view(browser, path.as_uri(), name, ctx_args, out))
        await browser.close()

    ok = all(r["ok"] for r in results)
    for r in results:
        status = "PASS" if r["ok"] else "FAIL"
        print(f"[{status}] {r['view']}")
        for f in r.get("fails", []):
            print(f"   - {f}")
        for n in r.get("notes", []):
            print(f"   note: {n}")
    print(f"screenshots: {out.resolve()}")
    (out / "result.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
