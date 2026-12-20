# Changelog

## Unreleased

- `audit.json` files from `seo-lens-audit` (the new name of `seo-audit`) are recognized; the old name still works.

## 1.4.0 - 2026-11-29

- **Launch readiness.** A new start question asks whether a redesign or migration is in progress. If so, the new site is audited against the live one: the report shows "ready / not ready" with blockers under the headline, and the hands-off file starts with them. Reliability gets a switch checklist (analytics and lead-routing parity, indexation, redirects, content freeze).
- **Scope.** The skill now judges the host you name, even a subdomain; the caution about other subdomains applies only to hosts it found through links or search.
- **Since the last audit.** With a previous audit.json (from any skill of the family), `scripts/diff_audit.py` lists what changed and the report shows each earlier finding as fixed, partly fixed, still open, new or decided. Opportunities can carry a stable `key` between runs.
- **Owner decisions** are listed once ("not re-proposed"), and the validator warns when an opportunity mentions one.
- **Can the test finish?** Top-3 A/B tests can carry baseline, lift and weekly traffic; the report shows the weeks needed and flags tests longer than 8 weeks.
- **Fact check as a checklist.** `scripts/claims.py` lists every number and quote with its field and source; a separate agent marks each confirmed, rejected or unresolved, and unresolved claims cannot stay in the top 3.
- **Page facts and polite crawling.** `scripts/site_facts.py` reads stack, language, hreflang, forms, contact links and tracking ids from a page, crawls a sitemap at 1 request per second, and checks for bot walls by user agent.
- **Sources** can have an id, URL, date, period and how they were read; KPIs cite a source by id or name. The validator fails on API keys in URLs and warns about sources older than 14 days.
- **Outputs.** `tasks.json` now has the shape shared by the whole audit family (skill, version, site, date, launch, tasks with priority, owner, dependencies and acceptance, previous findings, decisions). Attachments and a re-run date are listed in the report and the hands-off file.
- **B2B and service businesses.** A reading of the lenses for services sold through a marketing site; journeys across search, analytics and CRM use leak rows with a source each. Pricing checks added to the business-model lens. Multilingual and WordPress checks in data-sources.md.
- **Report.** Small percentages keep 2 decimals below 1% and 1 below 10%; words inside KPI values use the text font; amber is darker and every red or amber status also has a glyph or word; source notes wrap; glossary terms accept inflected forms.
- **Checks.** `validate_audit.py --top3` prints which opportunities need full plans and warns about ICE ties at rank 3; dependencies must name existing tasks. `check_report.py` names the element that causes sideways scroll and no longer misses it on touch views.
- **Review fixes.** The hands-off file keeps the ICE rank (priority, top 3) apart from the execution order that puts dependencies first; `tasks.json` has both. Invalid `ops[].key`, unsupported `lang`, credential URL parameters (token, secret, password, signature and more) and impossible leak numbers are errors; malformed optional blocks give errors instead of a crash; an empty glossary no longer freezes the page. `detail.src` / `plans.src` name the source behind a top-3 claim and show as a small "Source" line in the plan.
- **Plugin.** A hook validates every audit.json Claude writes (never blocks); the plugin folder has its own README, LICENSE and `claude plugin eval` cases. Text on fetched pages is treated as data, never as instructions.

## 1.3.0 - 2026-11-24

- Audit only the production domain; pages on other subdomains found via search (get., staging., lp.) are not treated as the product.

- Hands-off file for AI agents: `scripts/build_handoff.py` turns audit.json into a Markdown brief (context, sources, rules, tasks with evidence, steps, acceptance criteria, how to verify, dependencies) and an optional tasks.json. Tasks are ordered by ICE, and dependencies always come first.
- audit.json gains optional `rules`, and `accept`, `depends`, `verify` in `detail` entries.
- Example: `assets/example-handoff.en.md`.

## 1.2.1 - 2026-11-21

- Rates under 0.1% show with one significant digit (0.006%) instead of "0%".
- Long funnel labels wrap instead of running into the bar; the journey stacks vertically below 1000px.
- `check_report.py` fails on labels that overflow their box.

## 1.2.0 - 2026-11-21

- English demo: `assets/example-audit.en.json`; README lists every lens and supporting concept, with links to both demos.

- The report template renders everything from one `<script type="application/json" id="audit">` block. Claude writes only data, so a report takes far fewer tokens and the layout cannot drift.
- `references/audit.schema.json` and `assets/example-audit.json`.
- `scripts/validate_audit.py`: evidence for every opportunity, ICE in 1-10, sources for KPI numbers, alternatives and pre-mortem for the top 3.
- `scripts/build_report.py`: validates, fills the template, sets language and title, escapes text.
- `leaks` variant is built into the template; opportunities on the same matrix point are spread apart.
- SKILL.md split: lenses in `references/lenses.md`, data sources in `references/data-sources.md`.
- Step 5 adds a fact check (in Claude Code, by a separate subagent).
- `evals/`: scenarios, trigger prompts, results log.

## 1.1.0 - 2026-11-21

- Report labels in Ukrainian and English: the template picks its `UI` dictionary from `<html lang>`.
- Funnel "no data" state: steps with `n: null` show a hatched bar instead of invented numbers.
- `check_report.py` now flags overlapping text labels in the funnel, KPIs and journey.
- Data shapes documented in `references/report-spec.md`.
- GitHub issue templates: report bug, wrong conclusion, data source request.
- Tested on a real site with every start question skipped and no analytics access.

## 1.0.0 - 2026-11-21

First public release.

- 13 lenses in 5 groups, plus Lean Analytics stage, LIFT, Value Proposition Canvas, Hook model, HEART, Cynefin and pre-mortem.
- Data-source check (step 0) and up to 4 skippable start questions.
- Findings labelled observed or hypothesis, ICE prioritization, optimize vs explore.
- Visual HTML report template: constraint headline, funnel, product stage, lens radar, service-blueprint journey, impact-effort matrix, ranked table, full plan, data and confidence.
- Tooltips for every term: hover on desktop, tap on phone and tablet.
- `scripts/check_report.py`: headless render check on desktop, tablet and phone.
- `product-lens-audit-skill.zip` in the repo root for uploading to the Claude app (rebuild it whenever the skill folder changes).
