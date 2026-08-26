---
name: cii-best-practices
description: Earn OpenSSF Best Practices badges (legacy passing tier + OSPS Baseline) for any project. Analyzes criteria gaps on bestpractices.dev, generates pre-filled edit URLs and .bestpractices.json files for self-reported criteria, resolves projects by repo URL without a numeric id, and closes Scorecard CIIBestPracticesID code-scanning alerts. Use when the user mentions CII badge, OpenSSF, bestpractices.dev, OSPS Baseline, bestpractices.json, or CIIBestPracticesID.
---

# CII / OpenSSF Best Practices Badge Helper

Helps any project earn OpenSSF Best Practices badges: fetch current criteria status from bestpractices.dev, surface gaps, and propose truthful answers through every official automation channel:

1. **Automation-proposal edit URLs** — pre-filled edit URLs the user reviews and Saves in a logged-in browser ([automation-proposals.md](https://github.com/ossf/best-practices-badge/blob/main/docs/automation-proposals.md)).
2. **`.bestpractices.json` repo files** — proposed answers committed to the target repository; bestpractices.dev's own automation picks them up on the next edit ([bestpractices-json.md](https://github.com/ossf/best-practices-badge/blob/main/docs/bestpractices-json.md)).
3. **REST reads** — live badge status via `GET /projects/<id>.json` ([api.md](https://github.com/ossf/best-practices-badge/blob/main/docs/api.md)).

## Workflow

1. **Find the project.** The numeric id comes from the badge URL (`https://www.bestpractices.dev/projects/<id>`), but you can also pass the repo URL directly — the script resolves it via the exact-match lookup `GET /projects.json?url=<encoded>`:
   ```
   python3 scripts/cii_criteria.py https://github.com/org/repo --summary
   ```
2. **Fetch status.** `--summary` prints `badge_level`, all badge percentages, and a criterion status histogram in one request (or fetch `/projects/<id>.json` manually: read `badge_level`, `badge_percentage_0`, `badge_percentage_baseline_1`, per-criterion `<key>_status`).
3. **Identify gaps.** A criterion counts as "enough" only when its status is `Met` or `N/A` AND — if it's a url-required criterion — its justification contains an http(s) URL. The UI shows "URL required, but no URL found" only on those url-required Met-without-URL criteria; trust that signal.
4. **Prepare justifications.** Create a per-project `cii_justifications.json` from this skill's bundled `cii_justifications.example.json`. Every justification MUST be TRUTHFUL and cite real files/URLs that exist in the target repo — verify each citation before citing it.
5. **Propose answers** (both channels at once):
   ```
   python3 scripts/cii_criteria.py <id-or-url> [section] --emit-json
   ```
   - Emits one edit URL (stdout only — chatter goes to stderr) pre-filled from the justifications file (`--schema osps` default targets baseline tiers; `--schema metal` targets passing/silver/gold).
   - Writes `.bestpractices.json` next to the cwd for committing to the target repo. Only justified entries are emitted — never TODO placeholders — because that file feeds automation directly.
   - The user saves edit URLs in a logged-in browser: open → review every pre-filled field → adjust anything not genuinely satisfied → **Save**. Proposals are advisory; nothing is written server-side without a human Save.
6. **Rescan & confirm.** After saving, trigger a Scorecard rescan: `gh workflow run scorecard.yml` in the target repo (then watch with `gh run watch`), and/or re-fetch the project JSON to see percentages recompute. Confirm the `CIIBestPracticesID` code-scanning alert flips to fixed.

## GOTCHAS

These were all discovered the hard way on real badge attempts — they are the core value of this skill:

- **Edit-URL params use BARE underscore form-field names**: `osps_ac_03_01_status=Met` — NOT dotted JSON keys (`OSPS-AC-03.01_status`) and NOT Rails brackets (`project[...]`). Wrong format = silently ignored save. (`.bestpractices.json` files use the same lowercase underscore form.)
- **Section paths differ**: legacy/metal criteria → `/projects/<id>/passing/edit`; OSPS Baseline → `/projects/<id>/baseline-N/edit`. Sending legacy params to the baseline section (or vice versa) silently does nothing — proposals for fields not in the edited section are silently ignored.
- **Keep generated URLs under ~4000 chars** — only include BLOCKING criteria, or you get 414 URI Too Long. Use `--exclude` to batch smaller.
- **`overrides=%2A%2Cosps_%2A` (`*,osps_*`) must be appended** — by default proposals only fill blank/`?` fields; existing entries show a blue ≠ indicator instead of being applied.
- **Scorecard (v5 / action v2.4.4) recognizes ONLY legacy passing/silver/gold badges.** OSPS baseline-1 at 100% does NOT close `CIIBestPracticesID` by itself — get legacy passing to 100% too.
- **If a save is rejected as stale (`lock_version`)**, reload the edit page fresh and resubmit.
- **bestpractices.dev may take moments to recompute percentages after a save**; re-check the JSON before assuming failure.
- **The endpoint is Rails REST, not `/api/v1/...`** — use the `.json` suffix (`https://www.bestpractices.dev/projects/<id>.json`), never an `Accept:` header (it breaks CDN caching). GET is public; rate limit ≤ 1 req/sec (the script enforces this itself).
- **`.bestpractices.json` semantics differ from query strings**: in the file, `?`/`"unknown"` means "no information" and is ignored entirely (safe placeholders); in an edit URL, `?` explicitly RESETS the field. Re-trigger file-based automation with "Save (and continue)" or `--reanalyze`.

## Script

```
python3 scripts/cii_criteria.py <project_id_or_url> [section]
    [--schema osps|metal] [--exclude id1,id2] [--na id1,id2]
    [--justifications PATH] [--emit-json [PATH]] [--reanalyze]
    [--summary] [--json] [--no-open] [--open]
```

- `<project_id_or_url>`: numeric id OR repo/home page URL (auto-resolved via `/projects.json?url=`).
- Justifications resolution: `--justifications PATH` → `./cii_justifications.json` (cwd) → alongside the script. Missing file exits with instructions pointing at `cii_justifications.example.json`.
- `--summary`: print live badge status (levels, percentages, status histogram) and exit.
- `--emit-json [PATH]`: also write `.bestpractices.json` (default `./.bestpractices.json`) with only justified proposals, ready to commit.
- `--reanalyze`: append `reanalyze=1` so first-edit automation re-runs even if saved before.
- `--json`: machine-readable report on stdout (all chatter goes to stderr, so piping stdout captures just the edit URL or JSON).
- Python 3 standard library only (urllib/json/argparse/webbrowser) — no pip installs needed.
- Auto-opens the generated URL in a browser when stdout is a TTY; `--no-open` suppresses, `--open` forces.

## References

- [automation-proposals.md](https://github.com/ossf/best-practices-badge/blob/main/docs/automation-proposals.md) — proposal URL format, overrides, visual highlights
- [api.md](https://github.com/ossf/best-practices-badge/blob/main/docs/api.md) — REST reads, query params, rate limits
- [bestpractices-json.md](https://github.com/ossf/best-practices-badge/blob/main/docs/bestpractices-json.md) — repo-file automation
