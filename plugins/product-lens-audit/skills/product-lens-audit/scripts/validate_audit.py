#!/usr/bin/env python3
"""Check an audit.json before it becomes a report.

Usage: python validate_audit.py audit.json [--top3]

Errors (exit 1) break the report or the skill's rules; warnings (exit 0)
are worth a look. --top3 also prints the three opportunities that need full
plans (plans, alt, rtype, thr, pm), ranked the same way as the report.

Also exports helpers shared with build_report / build_handoff: ice, ranked,
top3, entry (detail/plans lookup by position or key), weeks_needed.
Standard library only.
"""
import datetime
import json
import math
import re
import sys

ICONS = {"cro", "toc", "kaizen", "jtbd", "disc", "serv", "loop", "plg", "plat", "model", "ocean", "rel", "priv"}
GROUPS = {"opt", "disc", "grow", "game", "prot"}
LANGS = {"uk", "en"}
STATUSES = {"ok", "demo", "no"}
TOKENS = re.compile(r"\{(health|qw|n|conf)\}")
TEXT_KEYS = ["headline", "lead", "lensesH", "journeyH", "matrixH", "opsH", "nextH", "planH", "dataH"]
SKILL = "product-lens-audit"
PREV_ST = {"fixed", "partial", "open", "new", "na", "decided"}
VIA = {"opened", "api", "export", "snippet", "snapshot", "lab"}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PERIOD = re.compile(r"^\d{4}-\d{2}-\d{2}\.\.\d{4}-\d{2}-\d{2}$")
SECRET = re.compile(r"[?&](key|api_key|apikey|token|access_token)=", re.I)
DEP = re.compile(r"^T\d{2,}$")
KEY = re.compile(r"^[a-z0-9][a-z0-9-]*$")
AB = re.compile(r"\bA/B\b|split test|спліт", re.I)
WEEKS_MAX = 8


def ice(o):
    try:
        return int(o.get("I", 0)) * int(o.get("C", 0)) * int(o.get("E", 0))
    except (TypeError, ValueError, AttributeError):
        return 0


def ranked(ops):
    """Opportunity ids (1-based positions) by ICE, ties in file order: the report's order."""
    return sorted(range(1, len(ops) + 1), key=lambda j: (-ice(ops[j - 1]), j))


def top3(a):
    ops = a.get("ops") or []
    return [(j, ice(ops[j - 1]), ops[j - 1].get("t", "")) for j in ranked(ops)[:3]]


def entry(table, oid, op):
    """detail / plans entry of an opportunity: keyed by its 1-based position or by its stable key."""
    table = table or {}
    hit = table.get(str(oid))
    if hit is None and isinstance(op, dict) and op.get("key"):
        hit = table.get(op["key"])
    return hit


def weeks_needed(exp):
    """Weeks an A/B test needs: two proportions, 5 % two-sided, 80 % power, 50/50 split.

    exp = {base: baseline conversion %, lift: relative lift to detect %, traffic: visitors
    entering the test per week (both arms)}. None when a value is missing or not positive.
    """
    try:
        p1 = float(exp["base"]) / 100
        p2 = p1 * (1 + float(exp["lift"]) / 100)
        traffic = float(exp["traffic"])
    except (TypeError, KeyError, ValueError):
        return None
    if not (0 < p1 < 1 and 0 < p2 < 1 and traffic > 0 and p1 != p2):
        return None
    za, zb, pb = 1.959964, 0.841621, (p1 + p2) / 2
    n = (za * math.sqrt(2 * pb * (1 - pb)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (p2 - p1) ** 2
    return math.ceil(2 * math.ceil(n) / traffic)


def as_date(v):
    try:
        return datetime.date.fromisoformat(v) if DATE.match(str(v)) else None
    except (TypeError, ValueError):
        return None


def validate(a):
    err, warn = [], []
    E, W = err.append, warn.append

    if not isinstance(a, dict):
        return ["the file is not a JSON object"], []

    lang = a.get("lang")
    if lang not in LANGS:
        W(f"lang '{lang}' has no interface dictionary; labels fall back to English (add an entry to UI in the template)")

    text = a.get("text") or {}
    for k in TEXT_KEYS:
        if not str(text.get(k, "")).strip():
            E(f"text.{k} is missing: every section needs a heading that states its point")
    if "<" in json.dumps(text, ensure_ascii=False):
        W("text contains '<': HTML is shown as plain text; use [[...]] to highlight words in the headline")

    # lenses
    lenses = a.get("lenses") or []
    if len(lenses) != 13:
        W(f"{len(lenses)} lenses instead of 13")
    for i, l in enumerate(lenses):
        p = f"lenses[{i}]"
        if l.get("i") not in ICONS:
            E(f"{p}.i '{l.get('i')}' is not an icon id ({', '.join(sorted(ICONS))})")
        if l.get("g") not in GROUPS:
            E(f"{p}.g '{l.get('g')}' is not a group ({', '.join(sorted(GROUPS))})")
        s = l.get("s")
        if not isinstance(s, (int, float)) or not 0 <= s <= 100:
            E(f"{p}.s must be a number 0-100")
        if not l.get("k"):
            E(f"{p}.k (short name) is missing")

    sources = a.get("sources") or []
    src_names = {s.get("name") for s in sources} | {s.get("id") for s in sources if s.get("id")}

    # header picture
    funnel, leaks = a.get("funnel"), a.get("leaks")
    if funnel and leaks:
        E("use either funnel or leaks, not both")
    if funnel:
        if len(funnel) < 2:
            E("funnel needs a base step and at least one more")
        hot = 0
        for i, f in enumerate(funnel):
            n = f.get("n")
            if n is not None and (not isinstance(n, (int, float)) or n < 0):
                E(f"funnel[{i}].n must be a number or null (no data)")
            hot += bool(f.get("hot"))
        if hot > 1:
            W("more than one funnel step is marked as the constraint (hot)")
        if all(f.get("n") is None for f in funnel) and not any(s.get("status") == "no" for s in a.get("sources", [])):
            W("funnel has no numbers but no source is marked 'no': say which data is missing")
    if leaks:
        for i, f in enumerate(leaks):
            for k in ("l", "t"):
                if f.get(k) in (None, ""):
                    E(f"leaks[{i}].{k} is missing")
            if f.get("v") is not None and not f.get("b"):
                E(f"leaks[{i}] has v but no base b")
            if f.get("src") and f["src"] not in src_names:
                E(f"leaks[{i}].src '{f['src']}' is not a source name or id")
    if not funnel and not leaks:
        W("no funnel or leaks: the header has no picture")

    st = a.get("stage")
    if st is not None and (not isinstance(st.get("cur"), int) or not 0 <= st["cur"] <= 4):
        E("stage.cur must be 0-4 (Empathy, Stickiness, Virality, Revenue, Scale)")

    for i, r in enumerate(a.get("route") or []):
        if r.get("st") not in ("ok", "warn", "bad"):
            E(f"route[{i}].st must be ok, warn or bad")

    # opportunities
    ops = a.get("ops") or []
    detail, plans = a.get("detail") or {}, a.get("plans") or {}
    if not ops:
        E("ops is empty")
    keys = [o.get("key") for o in ops if isinstance(o, dict) and o.get("key")]
    if len(keys) != len(set(keys)):
        E("ops[].key must be unique: it identifies an opportunity between runs")
    for k in keys:
        if not KEY.match(str(k)) or str(k).isdigit():
            W(f"ops key '{k}' should be a lowercase slug like 'invite-on-thank-you' (not a number)")
    seen_pts = {}
    for i, o in enumerate(ops):
        p, oid = f"ops[{i}] (#{i + 1})", i + 1
        for k in ("I", "C", "E"):
            v = o.get(k)
            if not isinstance(v, int) or not 1 <= v <= 10:
                E(f"{p}.{k} must be a whole number 1-10")
        if o.get("x") not in ("opt", "ex"):
            E(f"{p}.x must be opt or ex")
        if o.get("ev") not in ("obs", "hyp"):
            E(f"{p}.ev must be obs (observed) or hyp (hypothesis)")
        if o.get("l") not in ICONS:
            E(f"{p}.l '{o.get('l')}' is not an icon id")
        if not o.get("t") or not o.get("ln"):
            E(f"{p} needs t (title) and ln (lens label)")
        if isinstance(o.get("I"), int) and isinstance(o.get("E"), int):
            seen_pts.setdefault((o["E"], o["I"]), []).append(oid)
        d = entry(detail, oid, o)
        if not d:
            E(f"{p} has no detail[\"{oid}\"]: every opportunity needs its evidence and steps")
            continue
        if str(oid) in detail and o.get("key") in detail:
            E(f"detail has both \"{oid}\" and \"{o['key']}\" for one opportunity: keep one")
        if not str(d.get("why", "")).strip():
            E(f"detail[\"{oid}\"].why is empty: every finding must point to evidence")
        if len(d.get("steps") or []) < 2:
            E(f"detail[\"{oid}\"].steps needs at least 2 concrete steps")
        for k in ("metric", "effort", "risk"):
            if not str(d.get(k, "")).strip():
                E(f"detail[\"{oid}\"].{k} is missing")
        for dep in d.get("depends") or []:
            if isinstance(dep, int) and not isinstance(dep, bool):
                W(f"detail[\"{oid}\"].depends item {dep} is a number: write it as \"T{dep:02d}\" (build_handoff converts it for now)")
                dep = f"T{dep:02d}"
            if not isinstance(dep, str):
                E(f"detail[\"{oid}\"].depends item {dep!r} must be a task id string like \"T04\"")
            elif not DEP.match(dep) or not 1 <= int(dep[1:]) <= len(ops):
                E(f"detail[\"{oid}\"].depends '{dep}' is not a task id (T01-T{len(ops):02d})")
            elif int(dep[1:]) == oid:
                E(f"detail[\"{oid}\"].depends names the task itself")
        if o.get("ev") == "hyp" and isinstance(o.get("C"), int) and o["C"] > 7:
            W(f"{p} is a hypothesis with confidence {o['C']}: confidence above 7 needs evidence")
    for pt, ids in seen_pts.items():
        if len(ids) >= 4:
            W(f"opportunities {ids} share one matrix point (effort {11 - pt[0]}, impact {pt[1]}); the dots are spread, but check the scores")
    valid_keys = {str(j) for j in range(1, len(ops) + 1)} | set(keys)
    for name, table in (("detail", detail), ("plans", plans)):
        for k in table:
            if k not in valid_keys:
                E(f"{name}[\"{k}\"] does not match any opportunity (use its position 1-{len(ops)} or its key)")

    order = ranked(ops)
    if len(order) > 3 and ice(ops[order[2] - 1]) == ice(ops[order[3] - 1]):
        W(f"ICE tie across rank 3: #{order[2]} and #{order[3]} both have ICE {ice(ops[order[2] - 1])}; "
          "list order decides which one gets a full plan, so check the scores")
    for oid in order[:3]:
        op = ops[oid - 1]
        pl = entry(plans, oid, op)
        if not pl or not all(str(pl.get(k, "")).strip() for k in ("h", "m", "t")):
            E(f"top-3 opportunity #{oid} needs plans[\"{oid}\"] with h (hypothesis), m (metric), t (cheapest test)")
        d = entry(detail, oid, op) or {}
        for k in ("alt", "rtype", "thr", "pm"):
            if not d.get(k):
                E(f"top-3 opportunity #{oid} needs detail.{k} (alternatives, risk type, threshold, pre-mortem)")
        if not pl:
            continue
        exp = pl.get("exp")
        if exp is not None:
            if not isinstance(exp, dict):
                E(f"plans[\"{oid}\"].exp must be an object {{base, lift, traffic}} or null")
                continue
            for k in ("base", "lift", "traffic"):
                v = exp.get(k)
                if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0):
                    E(f"plans[\"{oid}\"].exp.{k} must be a positive number or null (no data)")
            if exp.get("src") and exp["src"] not in src_names:
                E(f"plans[\"{oid}\"].exp.src '{exp['src']}' is not a source name or id")
            if all(isinstance(exp.get(k), (int, float)) for k in ("base", "lift", "traffic")) and not exp.get("src"):
                E(f"plans[\"{oid}\"].exp has numbers but no src: name the source of the baseline and traffic")
            w = weeks_needed(exp)
            if w is not None and w > WEEKS_MAX:
                W(f"top-3 opportunity #{oid}: the A/B test needs about {w} weeks at this traffic (> {WEEKS_MAX}); "
                  "choose another test type (before/after with a holdout, 5-user test, fake door) and say so in plans.t")
        elif AB.search(str(pl.get("t", ""))):
            W(f"top-3 opportunity #{oid} plans an A/B test but has no plans.exp {{base, lift, traffic}}: "
              "add it (or null values for no data) so the report shows whether the test can finish")

    # sources and numbers
    if not sources:
        E("sources is empty: list what was used and what was missing")
    audited = as_date(a.get("audited"))
    if a.get("audited") and not audited:
        E(f"audited '{a.get('audited')}' must be a date YYYY-MM-DD")
    for i, s in enumerate(sources):
        if s.get("status") not in STATUSES:
            E(f"sources[{i}].status must be ok, demo or no")
        if s.get("via") is not None and s.get("via") not in VIA:
            E(f"sources[{i}].via '{s.get('via')}' must be one of {', '.join(sorted(VIA))}")
        if s.get("date") is not None:
            d = as_date(s["date"])
            if not d:
                E(f"sources[{i}].date '{s['date']}' must be YYYY-MM-DD")
            elif audited and (audited - d).days > 14:
                W(f"sources[{i}] '{s.get('name')}' was read on {s['date']}, more than 14 days before the audit date: re-check it or say why")
        if s.get("period") is not None and not PERIOD.match(str(s["period"])):
            E(f"sources[{i}].period '{s['period']}' must be YYYY-MM-DD..YYYY-MM-DD")
        if s.get("url") and SECRET.search(str(s["url"])):
            E(f"sources[{i}].url carries a credential-like parameter (key=, token=…): remove it, keys never go into the report")
        if len(str(s.get("note", ""))) > 80:
            W(f"sources[{i}].note is {len(s['note'])} characters: keep it short (about 3 words) and put the period in `period`")
    ids = [s.get("id") for s in sources if s.get("id")]
    if len(ids) != len(set(ids)):
        E("sources have duplicate ids")
    for i, k in enumerate(a.get("kpis") or []):
        v = str(k.get("v", ""))
        if not TOKENS.search(v) and re.search(r"\d", v):
            if not k.get("src"):
                E(f"kpis[{i}] '{k.get('v')}' has a number but no src: name the source it came from")
            elif k["src"] not in src_names:
                E(f"kpis[{i}].src '{k['src']}' is not in sources (by name or id)")
            elif next((s for s in sources if k["src"] in (s.get("name"), s.get("id"))), {}).get("status") == "no":
                E(f"kpis[{i}] cites '{k['src']}', which is marked as not available")

    for i, q in enumerate(a.get("answers") or []):
        if not q.get("q") or not q.get("a"):
            E(f"answers[{i}] needs q and a (for a skipped question, a = the assumption taken)")

    gl = a.get("glossary") or {}
    for k, v in gl.items():
        if not v.get("g") or not v.get("d"):
            E(f"glossary['{k}'] needs g (short gloss) and d (definition)")
        al = v.get("aliases")
        if al is not None and (not isinstance(al, list) or not all(isinstance(x, str) and x for x in al)):
            E(f"glossary['{k}'].aliases must be a list of words")
    if not gl:
        W("glossary is empty: terms will have no tooltips")

    # core v2: optional blocks shared by the audit family
    sk = a.get("skill")
    if sk is not None and not isinstance(sk, str):
        E(f"skill must be a string (the plugin name, \"{SKILL}\")")
    elif sk and sk != SKILL:
        W(f"skill is '{sk}': this file belongs to another skill, so this validator may not fit it")
    if a.get("next_audit") is not None and not as_date(a["next_audit"]):
        E(f"next_audit '{a['next_audit']}' must be a date YYYY-MM-DD")
    la = a.get("launch")
    if la is not None:
        if not isinstance(la, dict) or not la.get("candidate"):
            E("launch needs candidate (the host being launched); baseline, ready and blockers are optional")
        else:
            if la.get("ready") is not None and not isinstance(la.get("ready"), bool):
                E("launch.ready must be true or false")
            bl = la.get("blockers") or []
            if not isinstance(bl, list) or not all(isinstance(x, str) and x.strip() for x in bl):
                E("launch.blockers must be a list of strings")
            elif la.get("ready") is True and bl:
                E("launch.ready is true but launch.blockers is not empty: set ready to false or clear the blockers")
            elif la.get("ready") is False and not bl:
                W("launch.ready is false but no blockers are listed: name them in launch.blockers")
    for i, pr in enumerate(a.get("prev") or []):
        if not isinstance(pr, dict) or not pr.get("t"):
            E(f"prev[{i}].t (the earlier finding) is missing")
            continue
        if pr.get("st") not in PREV_ST:
            E(f"prev[{i}].st must be one of {', '.join(sorted(PREV_ST))}")
    dids = []
    for i, dd in enumerate(a.get("decisions") or []):
        if not isinstance(dd, dict) or not dd.get("id") or not dd.get("what"):
            E(f"decisions[{i}] needs id and what")
        else:
            dids.append(str(dd["id"]))
    if dids:
        if len(dids) != len(set(dids)):
            E("decisions have duplicate ids")
        rx = re.compile(r"(?<![\w-])(" + "|".join(re.escape(x) for x in dids) + r")(?![\w-])")
        for i, o in enumerate(ops):
            blob = json.dumps([o, entry(detail, i + 1, o) or {}], ensure_ascii=False)
            m = rx.search(blob)
            if m:
                W(f"opportunity #{i + 1} mentions decision {m.group(1)}: the owner already decided it; do not re-propose it")
    for i, at in enumerate(a.get("attachments") or []):
        if not isinstance(at, dict) or not at.get("name"):
            E(f"attachments[{i}].name is missing")
        elif at.get("rows") is not None and (not isinstance(at["rows"], int) or isinstance(at["rows"], bool) or at["rows"] < 0):
            E(f"attachments[{i}].rows must be a whole number or null")
    return err, warn


def main():
    args = [x for x in sys.argv[1:] if x != "--top3"]
    if len(args) != 1 or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if args[:1] in (["-h"], ["--help"]) else 2
    with open(args[0], encoding="utf-8") as f:
        try:
            a = json.load(f)
        except json.JSONDecodeError as e:
            print(f"[ERROR] not valid JSON: {e}")
            return 1
    err, warn = validate(a)
    for e in err:
        print("[ERROR]", e)
    for w in warn:
        print("[WARN] ", w)
    if "--top3" in sys.argv and isinstance(a, dict) and isinstance(a.get("ops"), list):
        print("Top 3 (need plans, alt, rtype, thr, pm): " + "; ".join(f"#{j} ICE {v} {t}" for j, v, t in top3(a)))
    print("OK" if not err else f"{len(err)} error(s)")
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
