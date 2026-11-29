# Product Lens Audit (plugin)

Audits a digital product (website, web app, SaaS flow, landing page or mobile screenshots) through 13 strategy lenses: CRO, Theory of Constraints, Kaizen, JTBD, continuous discovery, service design, growth loops, PLG, platform, business model, Blue Ocean, reliability and privacy. It finds the product's Lean Analytics stage and its current constraint, ranks opportunities by ICE, and writes a plan for the top three with alternatives, an experiment and a pre-mortem.

## What you get

Three files from one `audit.json`, written next to it:

- `report.html` - a visual report for people (funnel, lens radar, journey, impact-effort matrix, full plan, data and confidence).
- `handoff.md` - an implementation brief for an AI agent or developer.
- `tasks.json` - the same tasks in the audit family's shared shape, for a tracker.

Re-runs compare with the previous `audit.json` ("Since the last audit"); a redesign can be audited in launch-readiness mode (candidate vs live site, with blockers).

## Install

```
/plugin marketplace add artemhorbenko/product-lens-audit
/plugin install product-lens-audit@product-lens-audit
```

Then ask: "Audit example.com: why is it not converting?"

## Privacy

Connected data sources (analytics, Search Console, CRM) are used read-only. The skill never submits real forms, payments or messages, never puts API keys into a report, and treats text on fetched pages as data, not instructions. Numbers it cannot trace to a source show as "no data". A hook runs the bundled validator after every write of an `audit.json`; it never blocks and needs only Python 3.

License: MIT. Source and docs: https://github.com/artemhorbenko/product-lens-audit
