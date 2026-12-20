# Status

Living state of the work. Update at the end of every session. Public repo: no real site names, client data or private links here.

**Version:** 1.4.0 (2026-11-29, pushed 2026-11-30). Release-prep changes from 2026-12-20 are on `main` without a version bump.

## Done recently

- Versioning (maintainer decision 2026-12-21): no version bump until the marketplace release, which will be 1.0.0. No one else has installed the plugins yet.
- Release prep, part 2 (2026-12-20): shared core knows the new name `seo-lens-audit`. GitHub description and topics set. Version, tag and release: maintainer.
- Release prep (2026-12-20, local): plugin evals 3 of 3, trigger evals 14 of 16; grader and prompt fixes only, the skill itself did not change. Details in `evals/results.md`.
- Review round 2 (local): dependency cycles are a validator error with the path, and build_handoff refuses them even with --force; `--top3` prints nothing when the file has errors (no crash on a non-object op); build_report embeds every `<` as `\u003c` (a `<!--` no longer blanks the page).
- Review round 3 (Codex, local): SKILL.md never submits even when asked; title/rules/lenses validated; custom `rules` add to the default rules; shared core: site_facts refuses a redirect or sitemap entry from a public site into a local/private address; claims.py --check takes audit.json and fails when the top-3 header was edited; diff_audit gives a clean error on a non-object item; the hook validates a file whose unknown "skill" matches no schema (with a warning) instead of staying silent; NaN/Infinity rejected; source fields type-checked; credential URLs caught in userinfo and percent-encoded names.
- Review fixes (Codex, 2026-11-29): handoff `ice_rank` vs `execution_order`; key/lang/leaks/credential-URL errors; type guards in the validator; empty-glossary hang; `detail.src`/`plans.src`; `tests/check_scripts.py`; patches for the siblings in `_research/core/TEMPLATE-FIXES.md`.
- Core v2 (reference implementation for the family, spec `_research/SPEC-core-v2.md` C1-C21):
  - shared core copied unchanged: `site_facts.py`, `diff_audit.py`, `claims.py`, `hooks/` (validate-on-write); shared environment block in data-sources.md;
  - schema/validator: `skill`, `site`, `audited`, `next_audit`, `launch`, `prev`, `decisions`, `attachments`, source `id/url/date/period/via`, `ops[].key` (detail/plans keyed by position or key), `leaks[].src`, `plans.exp`, glossary `aliases`, `detail.owner`; `--top3`, rank-3 tie, strict `depends`, credential URLs, stale sources;
  - template: launch strip, "Since the last audit", decisions, attachments, dates, A/B feasibility, pct format, KPI words, amber #9a5f00 + glyphs (tokens match ui-review: `--amber`, `--amberF`);
  - handoff: launch first, prev/decisions/attachments, tasks.json in the shared shape;
  - check_report: widest element on sideways scroll, configured viewport (touch views used to hide overflow), no crash on blocked taps.
- Product-lens items: experiment feasibility (weeks from baseline, lift, traffic), leaks with `src` for cross-system B2B funnels, stable keys, launch checklist under Reliability, services/B2B reading, pricing checks.
- Plugin README, LICENSE, 3 `claude plugin eval` cases; `claude plugin validate --strict` passes on plugin and repo root.
- en example shows every new field (fictional); uk example stays on the old schema as the backward-compatibility test.

## In progress

- Nothing open in this repo. Commits are local; the maintainer pushes.

## Next

1. Maintainer: push; tags v1.0.0-v1.4.0 and a GitHub Release; re-upload the ZIP to claude.ai so the stale synced copy (`anthropic-skills:product-lens-audit`, 1.0-era) is replaced (research PL-1).
2. Run the `claude plugin eval` cases once (`claude plugin eval plugins/product-lens-audit`) to confirm the grader files parse and to get a baseline; then trigger evals incl. near-miss prompts vs competitor-teardown / ux-review. Done 2026-12-20, see `evals/results.md`.
3. Core follow-ups (fix in `_research/core`, then copy to all six): `diff_audit.py` suggests prev ids `O01` while tasks are `T01` (prefer `key`); `claims.py` finds top-3 detail only by numeric keys, not by `ops[].key`; audit-date field differs (ui-review `date`, ux-review and this repo `audited`).
4. Plugin icon (validator warning ICON_MISSING): square PNG at `.claude-plugin/icon.png`.
5. Research items not done: product-type presets (PL-4), growth-loop evidence fields (PL-5), lens tensions block (PL-6), `noQuestions` flag for runs with all questions skipped, lint for hand-typed numbers in KPI labels, banned-word lint (C8), parallel lens subagents (deep mode).
6. Earlier: test in Claude Code desktop and the Claude app; e-commerce, mobile app and marketplace runs; product + competitor mode; reviews and Tranco in data-sources.md.

## Open questions

- Which real site becomes the public case study (owner consent needed)?
- Move the shared report core into its own repo? `_research/core` now holds the shared scripts; the template, validator base and handoff builder are still per-repo copies.

## Links

- Public demos: EN https://claude.ai/artifact/FyKs3ePt4fFF1xNWq3QDah · UA https://claude.ai/artifact/NF3ziLaGy95NQbqDwN6AAJ
- Roadmap and ideas: kept in the maintainer's private plan doc.
