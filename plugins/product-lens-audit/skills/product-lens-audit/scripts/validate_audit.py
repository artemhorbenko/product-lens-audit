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
import urllib.parse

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
# query / fragment parameter names that carry credentials (compared lowercased); see credential_param
SECRET_PARAMS = {
    "key", "api_key", "apikey", "api-key", "token", "access_token", "refresh_token", "id_token", "auth_token",
    "client_secret", "secret", "password", "passwd", "pass", "pwd", "sig", "signature", "auth", "authorization",
    "sessionid", "session_id", "jwt", "bearer", "private_key", "access_key", "secret_key", "credential", "credentials",
    "x-amz-signature", "x-amz-credential", "x-amz-security-token", "x-goog-signature", "x-goog-credential",
}
SECRET_SUFFIXES = ("_token", "-token", "_secret", "-secret", "_api_key", "-api-key", "_password", "_signature")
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
    ops = [o if isinstance(o, dict) else {} for o in a.get("ops") or []]
    return [(j, ice(ops[j - 1]), ops[j - 1].get("t", "")) for j in ranked(ops)[:3]]


def dep_cycle(a):
    """First dependency cycle among tasks as a list of task ids ["T01", "T03", "T01"], or None.

    Edges come from detail[...].depends (task ids "T04" or bare numbers); malformed items
    are ignored here (the validator reports them separately)."""
    ops = a.get("ops") if isinstance(a, dict) else None
    detail = a.get("detail") if isinstance(a, dict) else None
    if not isinstance(ops, list) or not isinstance(detail, dict):
        return None
    graph = {}
    for i, o in enumerate(ops, 1):
        d = entry(detail, i, o)
        deps = d.get("depends") if isinstance(d, dict) else None
        out = []
        for dep in deps if isinstance(deps, list) else []:
            if isinstance(dep, int) and not isinstance(dep, bool):
                dep = f"T{dep:02d}"
            if isinstance(dep, str) and DEP.match(dep) and 1 <= int(dep[1:]) <= len(ops) and int(dep[1:]) != i:
                out.append(f"T{int(dep[1:]):02d}")
        graph[f"T{i:02d}"] = out
    state = {}

    def visit(n, path):
        state[n] = 1
        for m in graph.get(n, []):
            if state.get(m) == 1:
                return path[path.index(m):] + [m] if m in path else [n, m]
            if not state.get(m):
                hit = visit(m, path + [m])
                if hit:
                    return hit
        state[n] = 2
        return None

    for n in graph:
        if not state.get(n):
            hit = visit(n, [n])
            if hit:
                return hit
    return None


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
        return datetime.date.fromisoformat(v) if isinstance(v, str) and DATE.match(v) else None
    except (TypeError, ValueError):
        return None


def as_period(v):
    """(start, end) dates of 'YYYY-MM-DD..YYYY-MM-DD', or None when malformed, not a real date or reversed."""
    if not isinstance(v, str) or not PERIOD.match(v):
        return None
    a, b = (as_date(x) for x in v.split(".."))
    return (a, b) if a and b and a <= b else None


def is_num(v):
    """A real, finite JSON number (not a bool, not NaN or Infinity)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def is_in(v, allowed):
    """Membership that never raises: lists and objects are simply not allowed values."""
    return isinstance(v, str) and v in allowed


def credential_param(url):
    """Name of the first credential-like part of a URL (query, fragment or user:password@), else None."""
    try:
        u = urllib.parse.urlsplit(str(url))
        if u.password is not None or (u.username and "@" in u.netloc):
            return "user:password@"
    except ValueError:
        return None
    for part in (u.query, u.fragment):
        for name, _ in urllib.parse.parse_qsl(part, keep_blank_values=True):
            n = name.strip().lower()
            if n in SECRET_PARAMS or n.endswith(SECRET_SUFFIXES):
                return name
    return None


def str_list(v, allow_empty=True):
    return isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v) and (allow_empty or bool(v))


def validate(a):
    err, warn = [], []
    E, W = err.append, warn.append

    if not isinstance(a, dict):
        return ["the file is not a JSON object"], []
    try:
        json.dumps(a, allow_nan=False)
    except ValueError:
        E("the file contains NaN or Infinity: use a number or null (no data); the page cannot parse them")

    def obj(name):
        v = a.get(name)
        if v is None:
            return {}
        if not isinstance(v, dict):
            E(f"{name} must be an object, not {type(v).__name__}")
            return {}
        return v

    def items(name):
        """(index, item) of a list field; non-object items are errors, never tracebacks."""
        v = a.get(name)
        if v is None:
            return []
        if not isinstance(v, list):
            E(f"{name} must be a list, not {type(v).__name__}")
            return []
        out = []
        for i, x in enumerate(v):
            if isinstance(x, dict):
                out.append((i, x))
            else:
                E(f"{name}[{i}] must be an object, not {type(x).__name__ if x is not None else 'null'}")
        return out

    lang = a.get("lang")
    if not is_in(lang, LANGS):
        E(f"lang {lang!r} must be one of {', '.join(sorted(LANGS))} (the template has no labels for other languages)")

    text = obj("text")
    for k in TEXT_KEYS:
        if not str(text.get(k, "")).strip():
            E(f"text.{k} is missing: every section needs a heading that states its point")
    if "<" in json.dumps(text, ensure_ascii=False):
        W("text contains '<': HTML is shown as plain text; use [[...]] to highlight words in the headline")

    title = a.get("title")
    if title is not None and not isinstance(title, str):
        E(f"title must be a string, not {type(title).__name__}")
    rules = a.get("rules")
    if rules is not None and not str_list(rules, allow_empty=True):
        E("rules must be a list of non-empty strings (they are added to the default rules in the hands-off)")

    # lenses
    if not isinstance(a.get("lenses"), list) or not a["lenses"]:
        E("lenses is missing or empty: the report needs the 13 lens scores")
    lens_items = items("lenses")
    if isinstance(a.get("lenses"), list) and len(a["lenses"]) != 13:
        W(f"{len(a['lenses'])} lenses instead of 13")
    for i, l in lens_items:
        p = f"lenses[{i}]"
        if not is_in(l.get("i"), ICONS):
            E(f"{p}.i '{l.get('i')}' is not an icon id ({', '.join(sorted(ICONS))})")
        if not is_in(l.get("g"), GROUPS):
            E(f"{p}.g '{l.get('g')}' is not a group ({', '.join(sorted(GROUPS))})")
        s = l.get("s")
        if not is_num(s) or not 0 <= s <= 100:
            E(f"{p}.s must be a number 0-100")
        if not l.get("k"):
            E(f"{p}.k (short name) is missing")

    src_items = items("sources")
    sources = [s for _, s in src_items]
    src_names = {s.get(k) for s in sources for k in ("name", "id") if isinstance(s.get(k), str) and s.get(k)}

    def src_ref(path, v):
        """A src field must name a source by name or id."""
        if v in (None, ""):
            return
        if not isinstance(v, str) or v not in src_names:
            E(f"{path} {v!r} is not a source name or id")

    # header picture
    funnel, leaks = items("funnel"), items("leaks")
    if funnel and leaks:
        E("use either funnel or leaks, not both")
    if funnel:
        if len(a["funnel"]) < 2:
            E("funnel needs a base step and at least one more")
        hot = 0
        for i, f in funnel:
            n = f.get("n")
            if n is not None and (not is_num(n) or n < 0):
                E(f"funnel[{i}].n must be a number 0 or more, or null (no data)")
            hot += bool(f.get("hot"))
        if hot > 1:
            W("more than one funnel step is marked as the constraint (hot)")
        if all(f.get("n") is None for _, f in funnel) and not any(s.get("status") == "no" for s in sources):
            W("funnel has no numbers but no source is marked 'no': say which data is missing")
    for i, f in leaks:
        if f.get("l") in (None, ""):
            E(f"leaks[{i}].l is missing")
        t, v, b = f.get("t"), f.get("v"), f.get("b")
        if not is_num(t) or t <= 0:
            E(f"leaks[{i}].t (target, %) must be a number above 0")
        if v is not None and (not is_num(v) or v < 0):
            E(f"leaks[{i}].v must be a number 0 or more, or null (no data)")
        if b is not None and (not is_num(b) or b <= 0):
            E(f"leaks[{i}].b (base) must be a number above 0, or null (no data)")
        if v is not None and b is None:
            E(f"leaks[{i}] has v but no base b")
        src_ref(f"leaks[{i}].src", f.get("src"))
    if not funnel and not leaks:
        W("no funnel or leaks: the header has no picture")

    st = a.get("stage")
    if st is not None:
        cur = st.get("cur") if isinstance(st, dict) else None
        if not isinstance(cur, int) or isinstance(cur, bool) or not 0 <= cur <= 4:
            E("stage must be an object whose cur is 0-4 (Empathy, Stickiness, Virality, Revenue, Scale)")

    for i, r in items("route"):
        if not is_in(r.get("st"), ("ok", "warn", "bad")):
            E(f"route[{i}].st must be ok, warn or bad")

    # opportunities
    raw_ops = a.get("ops")
    if raw_ops is not None and not isinstance(raw_ops, list):
        E(f"ops must be a list, not {type(raw_ops).__name__}")
        raw_ops = []
    ops = raw_ops or []
    detail, plans = obj("detail"), obj("plans")
    if not ops:
        E("ops is empty")
    keys = []
    for i, o in enumerate(ops):
        if not isinstance(o, dict) or o.get("key") is None:
            continue
        k = o["key"]
        if not isinstance(k, str) or not KEY.match(k) or k.isdigit():
            E(f"ops[{i}].key {k!r} must be a lowercase slug like 'invite-on-thank-you' (a-z, 0-9, '-'; not a number)")
        else:
            keys.append(k)
    if len(keys) != len(set(keys)):
        E("ops[].key must be unique: it identifies an opportunity between runs")
    seen_pts = {}
    for i, o in enumerate(ops):
        p, oid = f"ops[{i}] (#{i + 1})", i + 1
        if not isinstance(o, dict):
            E(f"{p} must be an object")
            continue
        for k in ("I", "C", "E"):
            v = o.get(k)
            if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 10:
                E(f"{p}.{k} must be a whole number 1-10")
        if not is_in(o.get("x"), ("opt", "ex")):
            E(f"{p}.x must be opt or ex")
        if not is_in(o.get("ev"), ("obs", "hyp")):
            E(f"{p}.ev must be obs (observed) or hyp (hypothesis)")
        if not is_in(o.get("l"), ICONS):
            E(f"{p}.l '{o.get('l')}' is not an icon id")
        if not o.get("t") or not o.get("ln"):
            E(f"{p} needs t (title) and ln (lens label)")
        if isinstance(o.get("I"), int) and isinstance(o.get("E"), int):
            seen_pts.setdefault((o["E"], o["I"]), []).append(oid)
        d = entry(detail, oid, o)
        if not d:
            E(f"{p} has no detail[\"{oid}\"]: every opportunity needs its evidence and steps")
            continue
        if not isinstance(d, dict):
            E(f"detail[\"{oid}\"] must be an object")
            continue
        if str(oid) in detail and is_in(o.get("key"), detail):
            E(f"detail has both \"{oid}\" and \"{o['key']}\" for one opportunity: keep one")
        if not str(d.get("why", "")).strip():
            E(f"detail[\"{oid}\"].why is empty: every finding must point to evidence")
        if not str_list(d.get("steps")) or len(d["steps"]) < 2:
            E(f"detail[\"{oid}\"].steps needs at least 2 concrete steps (a list of strings)")
        for k in ("metric", "effort", "risk"):
            if not str(d.get(k, "")).strip():
                E(f"detail[\"{oid}\"].{k} is missing")
        for k in ("alt", "copy", "accept"):
            if d.get(k) is not None and not str_list(d[k]):
                E(f"detail[\"{oid}\"].{k} must be a list of strings")
        src_ref(f"detail[\"{oid}\"].src", d.get("src"))
        deps = d.get("depends")
        if deps is not None and not isinstance(deps, list):
            E(f"detail[\"{oid}\"].depends must be a list of task ids like [\"T04\"]")
            deps = []
        for dep in deps or []:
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

    cyc = dep_cycle(a)
    if cyc:
        E("detail depends has a cycle: " + " -> ".join(cyc) + " (no task can start; drop one dependency)")

    order = ranked(ops)
    if len(order) > 3 and ice(ops[order[2] - 1]) == ice(ops[order[3] - 1]):
        W(f"ICE tie across rank 3: #{order[2]} and #{order[3]} both have ICE {ice(ops[order[2] - 1])}; "
          "list order decides which one gets a full plan, so check the scores")
    for oid in order[:3]:
        op = ops[oid - 1]
        if not isinstance(op, dict):
            continue
        pl = entry(plans, oid, op)
        pl = pl if isinstance(pl, dict) else None  # non-objects are reported below
        if not pl or not all(str(pl.get(k, "")).strip() for k in ("h", "m", "t")):
            E(f"top-3 opportunity #{oid} needs plans[\"{oid}\"] with h (hypothesis), m (metric), t (cheapest test)")
        d = entry(detail, oid, op)
        d = d if isinstance(d, dict) else {}
        for k in ("alt", "rtype", "thr", "pm"):
            if not d.get(k):
                E(f"top-3 opportunity #{oid} needs detail.{k} (alternatives, risk type, threshold, pre-mortem)")
        miss = [n for n, t in (("detail", d), ("plans", pl)) if t is not None and not t.get("src")]
        if miss:
            W(f"top-3 opportunity #{oid} has no src in {' and '.join(miss)}: name the source id or name "
              "so the fact check (claims.py) can trace its claims")
        if not pl:
            continue
        exp = pl.get("exp")
        if exp is not None:
            if not isinstance(exp, dict):
                E(f"plans[\"{oid}\"].exp must be an object {{base, lift, traffic}} or null")
                continue
            for k in ("base", "lift", "traffic"):
                v = exp.get(k)
                if v is not None and (not is_num(v) or v <= 0):
                    E(f"plans[\"{oid}\"].exp.{k} must be a positive number or null (no data)")
            src_ref(f"plans[\"{oid}\"].exp.src", exp.get("src"))
            if all(is_num(exp.get(k)) for k in ("base", "lift", "traffic")) and not exp.get("src"):
                E(f"plans[\"{oid}\"].exp has numbers but no src: name the source of the baseline and traffic")
            w = weeks_needed(exp)
            if w is not None and w > WEEKS_MAX:
                W(f"top-3 opportunity #{oid}: the A/B test needs about {w} weeks at this traffic (> {WEEKS_MAX}); "
                  "choose another test type (before/after with a holdout, 5-user test, fake door) and say so in plans.t")
        elif AB.search(str(pl.get("t", ""))):
            W(f"top-3 opportunity #{oid} plans an A/B test but has no plans.exp {{base, lift, traffic}}: "
              "add it (or null values for no data) so the report shows whether the test can finish")
    for k, pl in plans.items():
        if not isinstance(pl, dict):
            E(f"plans[\"{k}\"] must be an object {{h, m, t, src?, exp?}}")
        else:
            src_ref(f"plans[\"{k}\"].src", pl.get("src"))

    # sources and numbers
    if not sources:
        E("sources is empty: list what was used and what was missing")
    audited = as_date(a.get("audited"))
    if a.get("audited") and not audited:
        E(f"audited '{a.get('audited')}' must be a date YYYY-MM-DD")
    for i, s in src_items:
        if not (isinstance(s.get("name"), str) and s["name"].strip()):
            E(f"sources[{i}].name must be a non-empty string")
        for k in ("url", "period", "date", "via"):
            if s.get(k) is not None and not isinstance(s[k], str):
                E(f"sources[{i}].{k} must be a string")
        if not is_in(s.get("status"), STATUSES):
            E(f"sources[{i}].status must be ok, demo or no")
        if s.get("via") is not None and not is_in(s.get("via"), VIA):
            E(f"sources[{i}].via '{s.get('via')}' must be one of {', '.join(sorted(VIA))}")
        if s.get("date") is not None:
            d = as_date(s["date"])
            if not d:
                E(f"sources[{i}].date '{s['date']}' must be a real date YYYY-MM-DD")
            elif audited and (audited - d).days > 14:
                W(f"sources[{i}] '{s.get('name')}' was read on {s['date']}, more than 14 days before the audit date: re-check it or say why")
        if s.get("period") is not None and not as_period(s["period"]):
            E(f"sources[{i}].period '{s['period']}' must be YYYY-MM-DD..YYYY-MM-DD (real dates, start first)")
        if s.get("url"):
            bad = credential_param(s["url"])
            if bad:
                E(f"sources[{i}].url carries a credential ({bad}): remove it, keys and tokens never go into the report")
        note = s.get("note")
        if note is not None and not isinstance(note, str):
            E(f"sources[{i}].note must be a string")
        elif note and len(note) > 80:
            W(f"sources[{i}].note is {len(note)} characters: keep it short (about 3 words) and put the period in `period`")
    ids = [s.get("id") for s in sources if s.get("id") is not None]
    if not all(isinstance(x, str) and x for x in ids):
        E("sources[].id must be a non-empty string")
    elif len(ids) != len(set(ids)):
        E("sources have duplicate ids")
    for i, k in items("kpis"):
        v = str(k.get("v", ""))
        if not TOKENS.search(v) and re.search(r"\d", v):
            src = k.get("src")
            if not src:
                E(f"kpis[{i}] '{k.get('v')}' has a number but no src: name the source it came from")
            elif not is_in(src, src_names):
                E(f"kpis[{i}].src {src!r} is not in sources (by name or id)")
            elif next((s for s in sources if src in (s.get("name"), s.get("id"))), {}).get("status") == "no":
                E(f"kpis[{i}] cites '{src}', which is marked as not available")

    for i, q in items("answers"):
        if not q.get("q") or not q.get("a"):
            E(f"answers[{i}] needs q and a (for a skipped question, a = the assumption taken)")

    gl = obj("glossary")
    for k, v in gl.items():
        if not k.strip():
            E("glossary has an empty term: every key must be a word or phrase")
        if not isinstance(v, dict):
            E(f"glossary['{k}'] must be an object {{g, d, aliases?}}")
            continue
        if not v.get("g") or not v.get("d"):
            E(f"glossary['{k}'] needs g (short gloss) and d (definition)")
        al = v.get("aliases")
        if al is not None and not str_list(al):
            E(f"glossary['{k}'].aliases must be a list of non-empty words")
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
            if not str_list(bl):
                E("launch.blockers must be a list of strings")
            elif la.get("ready") is True and bl:
                E("launch.ready is true but launch.blockers is not empty: set ready to false or clear the blockers")
            elif la.get("ready") is False and not bl:
                W("launch.ready is false but no blockers are listed: name them in launch.blockers")
    raw_prev = a.get("prev")
    for i, pr in enumerate(raw_prev if isinstance(raw_prev, list) else []):
        if not isinstance(pr, dict) or not pr.get("t"):
            E(f"prev[{i}].t (the earlier finding) is missing")
            continue
        if not is_in(pr.get("st"), PREV_ST):
            E(f"prev[{i}].st must be one of {', '.join(sorted(PREV_ST))}")
    if raw_prev is not None and not isinstance(raw_prev, list):
        E("prev must be a list")
    dids = []
    raw_dec = a.get("decisions")
    if raw_dec is not None and not isinstance(raw_dec, list):
        E("decisions must be a list")
        raw_dec = []
    for i, dd in enumerate(raw_dec or []):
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
    raw_at = a.get("attachments")
    if raw_at is not None and not isinstance(raw_at, list):
        E("attachments must be a list")
        raw_at = []
    for i, at in enumerate(raw_at or []):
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
    if "--top3" in sys.argv and err:
        print("Top 3 not printed: fix the errors first")
    elif "--top3" in sys.argv and isinstance(a, dict) and isinstance(a.get("ops"), list):
        print("Top 3 (need plans, alt, rtype, thr, pm): " + "; ".join(f"#{j} ICE {v} {t}" for j, v, t in top3(a)))
    print("OK" if not err else f"{len(err)} error(s)")
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
