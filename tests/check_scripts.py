#!/usr/bin/env python3
"""Regression checks for validate_audit / build_report / build_handoff (standard library only).

Usage: python tests/check_scripts.py      exits 1 on the first failed group, prints each check.
Covers the review fixes of 2026-11-29: ICE rank vs execution order, ops[].key, empty glossary,
lang injection, schema-invalid structures, leak numbers, detail/plans src, credential URLs.
Not shipped: it lives outside plugins/.
"""
import copy
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "plugins", "product-lens-audit", "skills", "product-lens-audit")
sys.path.insert(0, os.path.join(S, "scripts"))
from validate_audit import validate  # noqa: E402
import build_handoff  # noqa: E402
import build_report  # noqa: E402

EN = json.load(open(os.path.join(S, "assets", "example-audit.en.json"), encoding="utf-8"))
TEMPLATE = open(os.path.join(S, "assets", "report-template.html"), encoding="utf-8").read()
FAILS = []


def check(name, ok):
    print(("  ok   " if ok else "  FAIL ") + name)
    if not ok:
        FAILS.append(name)


def errors(mut):
    a = copy.deepcopy(EN)
    mut(a)
    try:
        return validate(a)[0]
    except Exception as e:  # a traceback is the bug
        return [f"CRASH {type(e).__name__}: {e}"]


def has_error(mut, needle=""):
    err = errors(mut)
    return bool(err) and not any(e.startswith("CRASH") for e in err) and any(needle in e for e in err)


print("examples")
for f in ("example-audit.json", "example-audit.en.json"):
    check(f"{f} validates", not validate(json.load(open(os.path.join(S, "assets", f), encoding="utf-8")))[0])

print("1. ICE rank vs execution order")
a = copy.deepcopy(EN)
a["detail"]["1"]["depends"] = ["T07"]  # T01 (ICE rank 1) depends on T07 (lowest ICE)
md, tasks = build_handoff.build(a)
by = {t["id"]: t for t in tasks}
check("T01 keeps ice_rank 1 and priority 1", by["T01"]["ice_rank"] == 1 and by["T01"]["priority"] == 1)
check("T07 keeps its low ice_rank", by["T07"]["ice_rank"] == 12)
check("T07 executes before T01", by["T07"]["execution_order"] < by["T01"]["execution_order"])
check("top-3 labels follow ICE", [t["id"] for t in tasks if t["ice_rank"] <= 3] == ["T01", "T02", "T08"]
      and "T07 — Managed program: the brand sets the goal, we optimize (top 3)" not in md)
rows = build_handoff.tasks_json(a, tasks)["tasks"]
check("tasks.json has ice_rank and execution_order", all("ice_rank" in r and "execution_order" in r for r in rows))

print("2. ops[].key")
check("non-slug key is an error", has_error(lambda a: a["ops"][0].__setitem__("key", "Invite & Thank"), "slug"))
check("numeric key is an error", has_error(lambda a: a["ops"][0].__setitem__("key", "12"), "slug"))
check("list key is an error, no crash", has_error(lambda a: a["ops"][0].__setitem__("key", ["x"]), "slug"))
check("template looks up detail/plans by the raw key", "rawKey:(RAW.ops[i]||{}).key" in TEMPLATE and "t[o.rawKey]" in TEMPLATE)

print("3. glossary")
check("empty term is an error", has_error(lambda a: a["glossary"].__setitem__(" ", {"g": "x", "d": "y"}), "empty term"))
check("empty alias is an error", has_error(lambda a: a["glossary"].__setitem__("ICE", {"g": "x", "d": "y", "aliases": [""]}), "aliases"))
check("template skips the term regex when there are no terms", "const rx=keys.length&&" in TEMPLATE and "if(!rx)return;" in TEMPLATE)

print("4. lang")
bad = 'en" onload="alert(1)'
check("unsupported lang is an error", has_error(lambda a: a.__setitem__("lang", "de"), "lang"))
check("injected lang is an error", has_error(lambda a: a.__setitem__("lang", bad), "lang"))
page = build_report.build(dict(copy.deepcopy(EN), lang=bad), TEMPLATE)
check("build_report never writes a raw lang", '<html lang="en">' in page and "alert(1)" not in page.split("<head")[0])

print("5. schema-invalid structures fail as errors, not tracebacks")
for name, mut in [
    ("text: 'x'", lambda a: a.__setitem__("text", "x")),
    ("stage: 'x'", lambda a: a.__setitem__("stage", "x")),
    ("sources: [null]", lambda a: a.__setitem__("sources", [None])),
    ("sources: 'x'", lambda a: a.__setitem__("sources", "x")),
    ("route: [null]", lambda a: a.__setitem__("route", [None])),
    ("answers: [null]", lambda a: a.__setitem__("answers", [None])),
    ("lenses: [null]", lambda a: a.__setitem__("lenses", [None])),
    ("ops: [null]", lambda a: a.__setitem__("ops", [None] + a["ops"][1:])),
    ("ops: 'x'", lambda a: a.__setitem__("ops", "x")),
    ("detail: []", lambda a: a.__setitem__("detail", [])),
    ("detail['1']: 'x'", lambda a: a["detail"].__setitem__("1", "x")),
    ("plans['1']: 'x'", lambda a: a["plans"].__setitem__("1", "x")),
    ("steps: 'ab'", lambda a: a["detail"]["1"].__setitem__("steps", "ab")),
    ("depends: 'T01'", lambda a: a["detail"]["2"].__setitem__("depends", "T01")),
    ("glossary value: 'x'", lambda a: a["glossary"].__setitem__("ICE", "x")),
    ("kpis: [null]", lambda a: a.__setitem__("kpis", [None])),
    ("kpi src: ['x']", lambda a: a["kpis"][1].__setitem__("src", ["x"])),
    ("source status: ['ok']", lambda a: a["sources"][0].__setitem__("status", ["ok"])),
    ("source id: ['x']", lambda a: a["sources"][0].__setitem__("id", ["x"])),
    ("source note: 5", lambda a: a["sources"][0].__setitem__("note", 5)),
    ("source date: 20261301", lambda a: a["sources"][0].__setitem__("date", 20261301)),
    ("source date: 2026-02-30", lambda a: a["sources"][0].__setitem__("date", "2026-02-30")),
    ("source period reversed", lambda a: a["sources"][0].__setitem__("period", "2026-11-01..2026-10-01")),
    ("prev st: ['x']", lambda a: a.__setitem__("prev", [{"t": "x", "st": ["x"]}])),
    ("funnel: [null]", lambda a: a.__setitem__("funnel", [None, None])),
    ("NaN anywhere", lambda a: a["lenses"][0].__setitem__("s", float("nan"))),
]:
    check(name, has_error(mut))

print("6. leaks numbers")
def leak(**kw):
    return lambda a: (a.pop("funnel", None), a.__setitem__("leaks", [dict({"l": "CTR", "v": 1, "b": 10, "t": 5}, **kw)]))
check("valid leak passes", not errors(leak()))
for k, v in (("v", -1), ("b", 0), ("t", 0), ("t", -5), ("v", float("inf")), ("b", None), ("t", True)):
    check(f"leak {k}={v!r} is an error", has_error(leak(**{k: v}), "leaks[0]"))

print("7. detail/plans src")
check("detail.src must name a source", has_error(lambda a: a["detail"]["1"].__setitem__("src", "nope"), "detail[\"1\"].src"))
check("plans.src must name a source", has_error(lambda a: a["plans"]["1"].__setitem__("src", "nope"), "plans[\"1\"].src"))
check("detail.src by name passes", not errors(lambda a: a["detail"]["1"].__setitem__("src", "Funnel analytics")))
check("plan body shows the source line", "${L.srcLbl}: ${srcName(d.src||p.src)}" in TEMPLATE)

print("8. credential URLs")
for url in ("https://x.example/r?api_key=1", "https://x.example/r?client_secret=1", "https://x.example/r?X-Amz-Signature=ab",
            "https://x.example/r?a=1&Password=x", "https://x.example/r#access_token=x", "https://u:p@x.example/r",
            "https://x.example/r?sig=x", "https://x.example/r?refresh_token=x", "https://x.example/r?auth=x"):
    check(f"rejects {url}", has_error(lambda a, u=url: a["sources"][0].__setitem__("url", u), "credential"))
for url in ("https://x.example/r?utm_source=a&page=2", "https://x.example/report#/p123/overview", "https://x.example/keyword-tool?q=key"):
    check(f"accepts {url}", not errors(lambda a, u=url: a["sources"][0].__setitem__("url", u)))

print("CLI: broken inputs fail cleanly")
with tempfile.TemporaryDirectory() as d:
    for name, body in (("broken.json", "{not json"), ("list.json", "[1]"), ("text.json", json.dumps(dict(EN, text="x")))):
        f = os.path.join(d, name)
        open(f, "w").write(body)
        for script, extra in (("validate_audit.py", []), ("build_report.py", [os.path.join(d, "r.html")]),
                              ("build_handoff.py", [os.path.join(d, "h.md")])):
            r = subprocess.run([sys.executable, os.path.join(S, "scripts", script), f, *extra], capture_output=True, text=True)
            check(f"{script} {name}: exit 1, no traceback", r.returncode == 1 and "Traceback" not in r.stderr + r.stdout)

print("9. '<!--' in audit text keeps the embedded JSON valid")
import re as _re  # noqa: E402
_bs = os.path.join(S, "scripts")
sys.path.insert(0, _bs)
from build_report import build as _build_report  # noqa: E402
_a = copy.deepcopy(EN)
_a["title"] = "Fix <!-- this --> and </script><script>alert(1)</script>"
_page = _build_report(_a, open(os.path.join(S, "assets", "report-template.html"), encoding="utf-8").read())
_blk = _re.search(r'<script type="application/json" id="audit">\n?(.*?)\n?</script>', _page, _re.S)
try:
    _ok = json.loads(_blk.group(1))["title"] == _a["title"] and "<!--" not in _blk.group(1)
except (ValueError, AttributeError):
    _ok = False
check("embedded JSON parses and has no raw <!--", _ok)

print("10. dependency cycles and --top3 on broken ops")
def cyc(a):
    a["detail"]["1"]["depends"] = ["T02"]
    a["detail"]["2"]["depends"] = ["T03"]
    a["detail"]["3"]["depends"] = ["T01"]
check("validator reports the cycle path", has_error(cyc, "T01 -> T02 -> T03 -> T01"))
check("two-task cycle", has_error(lambda a: (a["detail"]["1"].__setitem__("depends", ["T02"]), a["detail"]["2"].__setitem__("depends", ["T01"])), "cycle"))
check("no cycle in the example", not any("cycle" in e for e in errors(lambda a: None)))
with tempfile.TemporaryDirectory() as d:
    a = copy.deepcopy(EN)
    cyc(a)
    f = os.path.join(d, "c.json")
    json.dump(a, open(f, "w"))
    r = subprocess.run([sys.executable, os.path.join(S, "scripts", "build_handoff.py"), f, os.path.join(d, "h.md"), "--force"], capture_output=True, text=True)
    check("build_handoff --force refuses a cycle", r.returncode == 1 and "cycle" in r.stdout and not os.path.exists(os.path.join(d, "h.md")))
    a = copy.deepcopy(EN)
    a["ops"] = ["not an object"]
    json.dump(a, open(f, "w"))
    r = subprocess.run([sys.executable, os.path.join(S, "scripts", "validate_audit.py"), f, "--top3"], capture_output=True, text=True)
    check("--top3 with a non-object op: exit 1, no traceback", r.returncode == 1 and "Traceback" not in r.stderr + r.stdout)

print("review round 3")
check("numeric title is an error", has_error(lambda a: a.__setitem__("title", 7), "title"))
check("non-list rules is an error", has_error(lambda a: a.__setitem__("rules", 7), "rules"))
check("missing lenses is an error", has_error(lambda a: a.pop("lenses"), "lenses"))
check("NaN is an error", has_error(lambda a: a["kpis"][0].__setitem__("v", float("nan")), "NaN"))
check("source without a name is an error", has_error(lambda a: a["sources"][0].pop("name"), "name"))
a = copy.deepcopy(EN)
a["rules"] = ["Submit the contact form to test it."]
md, _ = build_handoff.build(a)
check("custom rules add to the defaults, never replace them",
      "Submit the contact form to test it." in md and all(r in md for r in build_handoff.L["en"]["default_rules"]))

print("FAILED: " + ", ".join(FAILS) if FAILS else "all checks passed")
sys.exit(1 if FAILS else 0)
