---
name: cii-best-practices
description: Earn OpenSSF Best Practices badges (legacy passing tier + OSPS Baseline) for any project. Analyzes criteria gaps on bestpractices.dev, generates pre-filled edit URLs for self-reported criteria, and closes Scorecard CIIBestPracticesID code-scanning alerts. Use when the user mentions CII badge, OpenSSF, bestpractices.dev, OSPS Baseline, or CIIBestPracticesID.
---

# CII / OpenSSF Best Practices Badge Helper

Helps any project earn OpenSSF Best Practices badges: fetch current criteria status from bestpractices.dev, surface gaps, generate pre-filled edit URLs for truthful self-reporting, and close the Scorecard `CIIBestPracticesID` alert.

## Workflow

1. **Fetch status.** Get `https://www.bestpractices.dev/projects/<id>.json` (public, no auth; `<id>` comes from the project's badge URL). Read:
   - `badge_level` — current badge (`passing`, `silver`, `gold`, or `in_progress`)
   - `badge_percentage_0` — legacy **passing** tier percentage
   - `badge_percentage_baseline_1` — OSPS Baseline tier-1 percentage
   - per-criterion `<key>_status` values (`Met`/`Unmet`/`?`/`N/A`) and `<key>_justification`
2. **Identify gaps.** A criterion counts as "enough" only when its status is `Met` or `N/A` AND — if it's a url-required criterion — its justification contains an http(s) URL. The UI shows "URL required, but no URL found" only on those url-required Met-without-URL criteria; trust that signal. Everything else is gap to close.
3. **Prepare justifications.** Create a per-project `cii_justifications.json` from this skill's bundled `cii_justifications.example.json`. Every justification MUST be TRUTHFUL and cite real files/URLs that exist in the target repo — verify each citation (file present, workflow exists, page live) before citing it.
4. **Generate edit URLs.** Run `scripts/cii_criteria.py <id> <section>` (`--schema osps` default targets baseline tiers; `--schema metal` targets passing/silver/gold). It pre-fills ONLY doable criteria that have a recorded justification (OSPS) and emits one edit URL. The user saves them in a logged-in browser: open URL → review every pre-filled field → adjust anything not genuinely satisfied → click **Save**. Proposals are advisory; nothing is written server-side without a human Save.
5. **Rescan & confirm.** After saving, trigger a Scorecard rescan: `gh workflow run scorecard.yml` in the target repo (then watch with `gh run watch`), and/or re-fetch the project JSON to see percentages recompute. Confirm the `CIIBestPracticesID` code-scanning alert flips to fixed.

## GOTCHAS

These were all discovered the hard way on real badge attempts — they are the core value of this skill:

- **Edit-URL params use BARE underscore form-field names**: `osps_ac_03_01_status=Met` — NOT dotted JSON keys (`OSPS-AC-03.01_status`) and NOT Rails brackets (`project[...]`). Wrong format = silently ignored save.
- **Section paths differ**: legacy/metal criteria → `/projects/<id>/passing/edit`; OSPS Baseline → `/projects/<id>/baseline-N/edit`. Sending legacy params to the baseline section (or vice versa) silently does nothing.
- **Keep generated URLs under ~4000 chars** — only include BLOCKING criteria, or you get 414 URI Too Long. Use `--exclude` to batch smaller.
- **`overrides=%2A%2Cosps_%2A` (`*,osps_*`) must be appended** — without it, pre-filled values only land in blank/`?` fields and skip existing entries.
- **Scorecard (v5 / action v2.4.4) recognizes ONLY legacy passing/silver/gold badges.** OSPS baseline-1 at 100% does NOT close `CIIBestPracticesID` by itself — get legacy passing to 100% too.
- **If a save is rejected as stale (`lock_version`)**, reload the edit page fresh and resubmit.
- **bestpractices.dev may take moments to recompute percentages after a save**; re-check the JSON before assuming failure.
- **The endpoint is Rails REST, not `/api/v1/...`** — use the `.json` suffix (`https://www.bestpractices.dev/projects/<id>.json`), never an `Accept:` header (it breaks CDN caching). GET is public; rate limit ≤ 1 req/sec.

## Script

```
python3 scripts/cii_criteria.py <project_id> [section]
    [--schema osps|metal] [--exclude id1,id2] [--na id1,id2]
    [--justifications PATH] [--no-open] [--open]
```

- Justifications resolution: `--justifications PATH` → `./cii_justifications.json` (cwd) → alongside the script. Missing file exits with instructions pointing at `cii_justifications.example.json`.
- Python 3 standard library only (urllib/json/argparse/webbrowser) — no pip installs needed.
- Auto-opens the generated URL in a browser when stdout is a TTY; `--no-open` suppresses, `--open` forces.
