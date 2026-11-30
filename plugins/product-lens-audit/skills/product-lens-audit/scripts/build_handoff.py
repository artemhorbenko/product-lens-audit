#!/usr/bin/env python3
"""Turn an audit.json into a hands-off file for an AI agent or a developer.

Usage: python build_handoff.py audit.json handoff.md [--json tasks.json]

The report page is for people; this file is for whoever implements the plan.
Plain Markdown, no design: context, sources, constraints, then one task per
opportunity in priority order with evidence, steps, acceptance criteria and a
way to verify. In launch-readiness mode the verdict and blockers come first.
Optional tasks.json carries the same tasks in the audit family's shared shape:
{skill, version, site, audited, launch?, tasks: [{id, title, priority, ice_rank,
execution_order, ice, type, owner, depends_on, steps, accept, verify, evidence,
status?, ...}], previous?, decisions?, attachments?, next_audit?}. `priority` and
`ice_rank` are the ICE order (the report's top 3 are ice_rank 1-3); the list and
`execution_order` follow ICE but put every task after the ones it depends on.
Standard library only.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from validate_audit import validate, entry, weeks_needed, ice, dep_cycle  # noqa: E402

SKILL, VERSION = "product-lens-audit", "1.4.0"
PREV_ORDER = ["fixed", "partial", "open", "new", "decided", "na"]


def plural_uk(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def fmt_pct(v):
    """1 significant digit below 0.01 %, 2 decimals below 1 %, 1 decimal below 10 %, else whole."""
    v = float(v)
    if v == 0:
        return "0%"
    if abs(v) < 0.01:
        return f"{v:.1g}%"
    if abs(v) < 1:
        return f"{v:.2f}%"
    if abs(v) < 10:
        return f"{v:.1f}".rstrip("0").rstrip(".") + "%"
    return f"{round(v)}%"


def dep_id(d):
    """Task ids are strings like T04; a bare number is coerced (validate_audit warns)."""
    if isinstance(d, int) and not isinstance(d, bool):
        return f"T{d:02d}"
    return str(d)


def num(v, sep=","):
    v = int(v) if float(v).is_integer() else v
    return f"{v:,}".replace(",", sep)


def cell(v):
    return str(v or "").replace("|", "\\|").replace("\n", " ")

TOKENS = re.compile(r"\{(health|qw|n|conf)\}")
L = {
    "en": dict(title="Hands-off", intro="Implementation brief generated from the audit. Work top to bottom: tasks are ordered by ICE, and a task always comes after the ones it depends on. Treat \"hypothesis\" tasks as experiments: test before building fully.",
               context="Context", finding="Main finding", stage="Product stage", answers="Owner answers and assumptions", skipped="skipped",
               sources="Data sources", missing="Missing, so lower confidence", rules="Rules for the implementer", tasks="Tasks",
               order="Suggested order", type_o="optimize", type_x="explore", ev_o="observed", ev_h="hypothesis",
               lens="Lens", ice="ICE", ice_rank="ICE rank", ice_col="ICE (rank)", source="source", type="Type", evidence="Evidence", why="Evidence", steps="Steps", accept="Acceptance criteria",
               verify="How to verify", metric="Metric", effort="Effort", risk="Risk / guardrail", alt="Alternatives rejected",
               pm="Pre-mortem", hypo="Hypothesis", copy="Copy variants", top="top 3", dep="Depends on", task="Task", conf="Confidence", glossary="Glossary",
               stages=["Empathy", "Stickiness", "Virality", "Revenue", "Scale"],
               launch="Launch readiness", candidate="Candidate", baseline="Baseline (live today)", verdict="Verdict", ready="ready to launch", not_ready="not ready to launch", pending="no verdict yet", blockers="Blockers",
               prev="Since the last audit", prev_cols="| ID | Earlier finding | Status | Note | Source |", prev_st=dict(fixed="fixed", partial="partly fixed", open="still open", new="new", na="no longer applies", decided="decided"),
               decisions="Decided — do not re-propose", dec_cols="| ID | Decision | Known cost | Source |", attach="Attachments", rows=lambda n: "row" if n == 1 else "rows",
               next_audit="Re-run on", audited="Audited", site="Site", key="Key", owner="Owner", status="Status",
               feas="Test feasibility", feas_txt=lambda w, e: f"about {w} {'week' if w == 1 else 'weeks'} (baseline {fmt_pct(e['base'])}, lift +{num(e['lift'])}%, {num(e['traffic'])} visitors/week)",
               feas_long="too long for an A/B test: use another test type", no_data="no data",
               n_blockers=lambda n: f"{n} blocker" + ("" if n == 1 else "s"),
               default_rules=["Do not invent numbers. If a metric cannot be measured yet, add the tracking first.",
                              "Do not submit real forms, payments or messages while testing.",
                              "Do not change URLs that already rank without a 301 redirect.",
                              "Keep each change small and measurable; record before/after values.",
                              "When a task is a hypothesis, run the cheapest test first and stop if the threshold is not met."]),
    "uk": dict(title="Hands-off", intro="Бриф на впровадження, згенерований з аудиту. Ідіть згори донизу: задачі впорядковано за ICE, і кожна стоїть після тих, від яких залежить. Задачі з позначкою «гіпотеза» — це експерименти: спершу перевірка, потім повна реалізація.",
               context="Контекст", finding="Головна знахідка", stage="Етап продукту", answers="Відповіді власника й припущення", skipped="пропущено",
               sources="Джерела даних", missing="Бракує, тому впевненість нижча", rules="Правила для виконавця", tasks="Задачі",
               order="Рекомендований порядок", type_o="оптимізація", type_x="дослідження", ev_o="спостережено", ev_h="гіпотеза",
               lens="Лінза", ice="ICE", ice_rank="ранг ICE", ice_col="ICE (ранг)", source="джерело", type="Тип", evidence="Доказ", why="Доказ", steps="Кроки", accept="Критерії приймання",
               verify="Як перевірити", metric="Метрика", effort="Зусилля", risk="Ризик / запобіжник", alt="Відкинуті альтернативи",
               pm="Pre-mortem", hypo="Гіпотеза", copy="Варіанти тексту", top="топ-3", dep="Залежить від", task="Задача", conf="Впевненість", glossary="Глосарій",
               stages=["Емпатія", "Утримання", "Вірусність", "Дохід", "Масштаб"],
               launch="Готовність до запуску", candidate="Кандидат", baseline="База (живий сайт)", verdict="Вердикт", ready="готово до запуску", not_ready="не готово до запуску", pending="вердикту ще немає", blockers="Блокери",
               prev="Від минулого аудиту", prev_cols="| ID | Попередня знахідка | Статус | Примітка | Джерело |", prev_st=dict(fixed="виправлено", partial="частково", open="досі відкрито", new="нове", na="більше не стосується", decided="рішення власника"),
               decisions="Вирішено — не пропонувати знову", dec_cols="| ID | Рішення | Відома ціна | Джерело |", attach="Додатки", rows=lambda n: plural_uk(n, "рядок", "рядки", "рядків"),
               next_audit="Повторити", audited="Дата аудиту", site="Сайт", key="Ключ", owner="Відповідальний", status="Статус",
               feas="Чи встигне тест", feas_txt=lambda w, e: f"приблизно {w} {plural_uk(w, 'тиждень', 'тижні', 'тижнів')} (база {fmt_pct(e['base']).replace('.', ',')}, приріст +{num(e['lift'])}%, {num(e['traffic'], ' ')} відвідувачів/тиждень)",
               feas_long="задовго для A/B: оберіть інший тип тесту", no_data="немає даних",
               n_blockers=lambda n: f"{n} " + plural_uk(n, "блокер", "блокери", "блокерів"),
               default_rules=["Не вигадувати цифр. Якщо метрику ще не можна виміряти, спершу додати вимірювання.",
                              "Не відправляти справжні форми, платежі чи повідомлення під час тестів.",
                              "Не змінювати URL, що вже мають позиції, без 301-редиректу.",
                              "Робити зміни малими й вимірюваними; записувати значення до й після.",
                              "Якщо задача — гіпотеза, спершу найдешевший тест; зупинитися, якщо поріг не досягнуто."]),
}


def clean(s, ctx):
    s = TOKENS.sub(lambda m: str(ctx.get(m.group(1), m.group(0))), str(s))
    return s.replace("[[", "**").replace("]]", "**")



def merged_rules(a, defaults):
    """The default rules always stay (they carry the never-submit and never-invent rules); the audit's
    own `rules` are added after them, never instead of them."""
    custom = a.get("rules") if isinstance(a, dict) else None
    custom = [r for r in custom if isinstance(r, str) and r.strip()] if isinstance(custom, list) else []
    return list(dict.fromkeys(list(defaults) + custom))


def build(a):
    lang = (a.get("lang") or "en")[:2]
    t = L.get(lang, L["en"])
    ops = a.get("ops") or []
    detail, plans = a.get("detail") or {}, a.get("plans") or {}
    lenses = a.get("lenses") or []
    sources = a.get("sources") or []
    names = {s.get(k): s.get("name") for s in sources for k in ("id", "name") if isinstance(s.get(k), str)}
    src_label = lambda k: names.get(k) or k  # noqa: E731
    health = round(sum(l.get("s", 0) for l in lenses) / len(lenses)) if lenses else 0
    conf = round(sum({"ok": 1, "demo": .6}.get(s.get("status"), 0) for s in sources) / len(sources) * 100) if sources else 0
    qw = sum(1 for o in ops if o.get("I", 0) >= 6 and 11 - o.get("E", 0) <= 5)
    ctx = dict(health=health, qw=qw, n=len(ops), conf=conf)
    text = a.get("text") or {}

    status = {str(r.get("id")): r.get("st") for r in a.get("prev") or [] if r.get("id")}
    tasks = []
    for i, o in enumerate(ops, 1):
        d = entry(detail, i, o) or {}
        p = entry(plans, i, o) or {}
        accept = list(d.get("accept") or [])
        if not accept:
            if d.get("thr"):
                accept.append(d["thr"])
            if d.get("metric"):
                accept.append(f"{t['metric']}: {d['metric']}")
        tasks.append(dict(
            id=f"T{i:02d}", n=i, key=o.get("key") or "", title=o.get("t"), lens=o.get("ln"), lens_id=o.get("l"),
            type="explore" if o.get("x") == "ex" else "optimize",
            evidence_type="hypothesis" if o.get("ev") == "hyp" else "observed",
            impact=o.get("I"), confidence=o.get("C"), ease=o.get("E"),
            ice=ice(o),
            evidence=d.get("why", ""), steps=d.get("steps") or [], acceptance=accept,
            verify=p.get("t") or (d.get("verify") or ""), hypothesis=p.get("h", ""),
            metric=d.get("metric", ""), effort=d.get("effort", ""), risk=d.get("risk", ""),
            alternatives=d.get("alt") or [], risk_type=d.get("rtype", ""), pre_mortem=d.get("pm", ""),
            copy=d.get("copy") or [], depends_on=[dep_id(x) for x in d.get("depends") or []],
            owner=d.get("owner") or "", source=d.get("src") or p.get("src") or "", experiment=p.get("exp"), weeks=weeks_needed(p["exp"]) if p.get("exp") else None,
        ))
        st = status.get(o.get("key") or "") or status.get(f"T{i:02d}")
        if st:
            tasks[-1]["status"] = st
    tasks.sort(key=lambda x: (-x["ice"], x["n"]))
    for rank, tk in enumerate(tasks, 1):
        tk["ice_rank"] = tk["priority"] = rank  # the report's order; top 3 = ice_rank 1-3
    # execution order: ICE order, but a task never comes before what it depends on
    by_id, done, ordered = {tk["id"]: tk for tk in tasks}, set(), []
    def place(tk, seen=()):
        if tk["id"] in done or tk["id"] in seen:
            return
        for dep in tk["depends_on"]:
            if dep in by_id:
                place(by_id[dep], seen + (tk["id"],))
        done.add(tk["id"])
        ordered.append(tk)
    for tk in tasks:
        place(tk)
    tasks = ordered
    for pos, tk in enumerate(tasks, 1):
        tk["execution_order"] = pos

    out = []
    w = out.append
    w(f"# {t['title']}: {a.get('title', '')}".rstrip(": "))
    w("")
    w(t["intro"])
    w("")
    la = a.get("launch")
    if la and la.get("candidate"):
        bl = la.get("blockers") or []
        verdict = t["ready"] if la.get("ready") is True else t["not_ready"] if la.get("ready") is False else t["pending"]
        w(f"## {t['launch']}")
        w("")
        w(f"- **{t['candidate']}:** {la['candidate']}")
        if la.get("baseline"):
            w(f"- **{t['baseline']}:** {la['baseline']}")
        w(f"- **{t['verdict']}:** {verdict}" + (f" ({t['n_blockers'](len(bl))})" if bl else ""))
        if bl:
            w("")
            w(f"**{t['blockers']}:**")
            w("")
            for j, b in enumerate(bl, 1):
                w(f"{j}. {b}")
        w("")
    w(f"## {t['context']}")
    w("")
    if a.get("site"):
        w(f"- **{t['site']}:** {a['site']}")
    if a.get("audited"):
        w(f"- **{t['audited']}:** {a['audited']}" + (f" · **{t['next_audit']}:** {a['next_audit']}" if a.get("next_audit") else ""))
    elif a.get("next_audit"):
        w(f"- **{t['next_audit']}:** {a['next_audit']}")
    if text.get("headline"):
        w(f"- **{t['finding']}:** {clean(text['headline'], ctx).replace('**', '')}")
    if text.get("lead"):
        w(f"- {clean(text['lead'], ctx)}")
    st = a.get("stage")
    if st:
        w(f"- **{t['stage']}:** {t['stages'][st.get('cur', 0)]}. {st.get('note', '')}")
    w(f"- **{t['conf']}:** {conf}%")
    w("")
    if a.get("answers"):
        w(f"### {t['answers']}")
        w("")
        for q in a["answers"]:
            mark = f" ({t['skipped']})" if q.get("skipped") else ""
            w(f"- {q.get('q')}{mark}: {q.get('a')}")
        w("")
    if sources:
        w(f"### {t['sources']}")
        w("")
        for s in sources:
            meta = " · ".join(str(s[k]) for k in ("period", "via", "date") if s.get(k))
            name = f"{s.get('name')}" + (f" (`{s['id']}`)" if s.get("id") else "")
            w(f"- [{s.get('status')}] {name}" + (f" — {s['note']}" if s.get("note") else "") + (f" · {meta}" if meta else "") + (f" · {s['url']}" if s.get("url") else ""))
        miss = [s.get("name") for s in sources if s.get("status") == "no"]
        if miss:
            w("")
            w(f"{t['missing']}: {', '.join(miss)}.")
        w("")
    prev = a.get("prev") or []
    if prev:
        w(f"## {t['prev']}")
        w("")
        w(t["prev_cols"])
        w("|---|---|---|---|---|")
        for r in sorted(prev, key=lambda r: PREV_ORDER.index(r.get("st")) if r.get("st") in PREV_ORDER else 99):
            w(f"| {cell(r.get('id')) or '—'} | {cell(r.get('t'))} | {t['prev_st'].get(r.get('st'), cell(r.get('st')))} | {cell(r.get('note'))} | {cell(r.get('src'))} |")
        w("")
    dec = a.get("decisions") or []
    if dec:
        w(f"## {t['decisions']}")
        w("")
        w(t["dec_cols"])
        w("|---|---|---|---|")
        for d in dec:
            w(f"| {cell(d.get('id'))} | {cell(d.get('what'))} | {cell(d.get('cost')) or '—'} | {cell(d.get('src')) or '—'} |")
        w("")
    att = a.get("attachments") or []
    if att:
        w(f"## {t['attach']}")
        w("")
        for x in att:
            rows = f" ({x['rows']:,} {t['rows'](x['rows'])})" if isinstance(x.get("rows"), int) else ""
            path = f" `{x['path']}`" if x.get("path") and x["path"] != x.get("name") else ""
            w(f"- **{x.get('name')}**{path}{rows}" + (f" — {x['note']}" if x.get("note") else ""))
        w("")
    w(f"## {t['rules']}")
    w("")
    for r in merged_rules(a, t["default_rules"]):
        w(f"- {r}")
    w("")
    w(f"## {t['order']}")
    w("")
    has_st = any(tk.get("status") for tk in tasks)
    w(f"| # | ID | {t['task']} | {t['ice_col']} | {t['type']} | {t['evidence']} |" + (f" {t['status']} |" if has_st else ""))
    w("|---|---|---|---|---|---|" + ("---|" if has_st else ""))
    for tk in tasks:
        top = f" ({t['top']})" if tk["ice_rank"] <= 3 else ""
        st = f" {t['prev_st'].get(tk.get('status'), '—') if tk.get('status') else '—'} |" if has_st else ""
        w(f"| {tk['execution_order']} | {tk['id']} | {cell(tk['title'])}{top} | {tk['ice']} ({tk['ice_rank']}) | {t['type_x'] if tk['type'] == 'explore' else t['type_o']} | {t['ev_h'] if tk['evidence_type'] == 'hypothesis' else t['ev_o']} |{st}")
    w("")
    w(f"## {t['tasks']}")
    for tk in tasks:
        w("")
        w(f"### {tk['execution_order']}. {tk['id']} — {tk['title']}" + (f" ({t['top']})" if tk["ice_rank"] <= 3 else ""))
        w("")
        w(f"- {t['lens']}: {tk['lens']} · {t['ice']} {tk['ice']} = {tk['impact']}×{tk['confidence']}×{tk['ease']} ({t['ice_rank']} {tk['ice_rank']}) · {t['type']}: {t['type_x'] if tk['type'] == 'explore' else t['type_o']} · {t['ev_h'] if tk['evidence_type'] == 'hypothesis' else t['ev_o']}")
        if tk["key"]:
            w(f"- {t['key']}: `{tk['key']}`" + (f" · {t['status']}: {t['prev_st'].get(tk['status'], tk['status'])}" if tk.get("status") else ""))
        if tk["owner"]:
            w(f"- {t['owner']}: {tk['owner']}")
        if tk["effort"]:
            w(f"- {t['effort']}: {tk['effort']}")
        if tk["depends_on"]:
            w(f"- {t['dep']}: {', '.join(tk['depends_on'])}")
        w("")
        if tk["evidence"]:
            w(f"**{t['why']}.** {tk['evidence']}" + (f" ({t['source']}: {src_label(tk['source'])})" if tk["source"] else ""))
            w("")
        if tk["hypothesis"]:
            w(f"**{t['hypo']}.** {tk['hypothesis']}")
            w("")
        if tk["steps"]:
            w(f"**{t['steps']}:**")
            w("")
            for j, s in enumerate(tk["steps"], 1):
                w(f"{j}. {s}")
            w("")
        if tk["acceptance"]:
            w(f"**{t['accept']}:**")
            w("")
            for c in tk["acceptance"]:
                w(f"- [ ] {c}")
            w("")
        if tk["verify"]:
            w(f"**{t['verify']}:** {tk['verify']}")
            w("")
        if tk["experiment"] is not None:
            wk = tk["weeks"]
            txt = t["no_data"] if wk is None else t["feas_txt"](wk, tk["experiment"]) + (f" — {t['feas_long']}" if wk > 8 else "")
            w(f"**{t['feas']}:** {txt}")
            w("")
        if tk["risk"]:
            w(f"**{t['risk']}:** {tk['risk']}")
            w("")
        if tk["alternatives"]:
            w(f"**{t['alt']}:**")
            w("")
            for x in tk["alternatives"]:
                w(f"- {x}")
            w("")
        if tk["pre_mortem"]:
            w(f"**{t['pm']}:** {tk['pre_mortem']}")
            w("")
        if tk["copy"]:
            w(f"**{t['copy']}:**")
            w("")
            for x in tk["copy"]:
                w(f"- {x}")
            w("")
    gl = a.get("glossary") or {}
    if gl:
        w(f"## {t['glossary']}")
        w("")
        for k, v in gl.items():
            w(f"- **{k}** ({v.get('g')}): {v.get('d')}")
        w("")
    return "\n".join(out).rstrip() + "\n", tasks


def tasks_json(audit, tasks):
    """The audit family's shared tasks.json shape, plus this skill's own fields on each task."""
    lang = (audit.get("lang") or "en")[:2]
    out = {"skill": SKILL, "version": VERSION, "site": audit.get("site") or "", "audited": audit.get("audited") or "",
           "title": audit.get("title"), "lang": audit.get("lang")}
    if audit.get("launch"):
        out["launch"] = audit["launch"]
    out["rules"] = merged_rules(audit, L.get(lang, L["en"])["default_rules"])
    rows = []
    for tk in tasks:
        row = {k: tk[k] for k in ("id", "key", "title", "priority", "ice_rank", "execution_order", "ice", "type", "owner", "depends_on", "steps") if k in tk}
        row.update(accept=tk["acceptance"], verify=tk["verify"], evidence=tk["evidence"])
        if tk.get("status"):
            row["status"] = tk["status"]
        row.update({k: v for k, v in tk.items() if k not in row and k not in ("acceptance", "n")})
        rows.append(row)
    out["tasks"] = rows
    for src, dst in (("prev", "previous"), ("decisions", "decisions"), ("attachments", "attachments"), ("next_audit", "next_audit")):
        if audit.get(src):
            out[dst] = audit[src]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audit")
    ap.add_argument("out")
    ap.add_argument("--json", help="also write tasks as JSON for a tracker")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    try:
        with open(a.audit, encoding="utf-8") as f:
            audit = json.load(f)
    except (OSError, ValueError) as e:
        print(f"[ERROR] cannot read {a.audit}: {e}")
        return 1
    err, _ = validate(audit)
    if err and (not a.force or not isinstance(audit, dict)):
        for e in err:
            print("[ERROR]", e)
        print("Not built. Fix audit.json or pass --force.")
        return 1
    cyc = dep_cycle(audit)
    if cyc:  # even with --force: there is no execution order to write
        print("[ERROR] dependency cycle " + " -> ".join(cyc) + ": not built (--force cannot order a cycle)")
        return 1
    try:
        md, tasks = build(audit)
    except (AttributeError, KeyError, TypeError, ValueError, IndexError) as e:
        print(f"[ERROR] --force could not build from invalid data ({type(e).__name__}: {e}); fix the errors above")
        return 1
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(md)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(tasks_json(audit, tasks), f, ensure_ascii=False, indent=1)
    print(f"Written {a.out} ({len(tasks)} tasks)" + (f" and {a.json}" if a.json else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
