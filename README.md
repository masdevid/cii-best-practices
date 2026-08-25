# cii-best-practices

Agent skill + scripts to earn **OpenSSF Best Practices badges** (legacy passing tier + OSPS Baseline) for any project — analyze criteria gaps on bestpractices.dev, generate pre-filled edit URLs for truthful self-reporting, and close the Scorecard `CIIBestPracticesID` code-scanning alert.

## Install

Preferred (uses the [skills CLI](https://github.com/vercel-labs/skills)):

```bash
npx skills add masdevid/cii-best-practices
```

Variants:

```bash
npx skills add masdevid/cii-best-practices -a claude-code -a opencode  # specific agents
npx skills add masdevid/cii-best-practices -g                          # global (~/.config)
npx skills add masdevid/cii-best-practices --skill cii-best-practices  # explicit skill pick
```

Manual fallback:

```bash
git clone https://github.com/masdevid/cii-best-practices.git
cd cii-best-practices && ./install.sh                 # into ./.opencode and ./.claude
./install.sh --global                                 # into ~/.config/opencode + ~/.claude
./install.sh --target claude /path/to/project         # only Claude, specific project
```

## What & Why

GitHub's OpenSSF Scorecard raises a **`CIIBestPracticesID`** alert until your project is registered on [bestpractices.dev](https://www.bestpractices.dev) with the CII Best Practices badge at the **passing tier (100%)**. Meanwhile, the newer **OSPS Baseline** badge (`baseline-1`) is a separate track with its own criteria.

The two tracks are easy to confuse, and that confusion is expensive:

- **Legacy "metal" track**: `passing` → `silver` → `gold`. Criteria use short names (`static_analysis`, `report_archive`, ...). Scorecard's CII check reads **only this track**.
- **OSPS Baseline track**: `baseline-1` → `baseline-2` → `baseline-3`. Criteria use dotted ids (`OSPS-AC-03.01`, ...).

**You need BOTH legacy passing AND OSPS baseline-1 at 100%**: baseline-1 alone does *not* close the Scorecard alert (see gotchas).

This skill closes the loop: fetch the project's live criteria JSON → find gaps that are actually closable → draft truthful justifications in `cii_justifications.json` → generate pre-filled edit URLs you review and save in a logged-in browser → rescan Scorecard and confirm `CIIBestPracticesID` flips to fixed.

## Quickstart

1. Find your numeric project id from the badge URL: `https://www.bestpractices.dev/projects/<id>`.
2. Fetch `https://www.bestpractices.dev/projects/<id>.json` — read `badge_level`, `badge_percentage_0`, `badge_percentage_baseline_1`, and per-criterion `<key>_status`.
3. Identify gaps: a criterion counts only when status is Met/N/A **and** url-required criteria have an http(s) URL in their justification.
4. Copy `skills/cii-best-practices/scripts/cii_justifications.example.json` → `cii_justifications.json` in your repo; fill every entry with TRUTHFUL text citing real files/URLs.
5. Generate edit URLs: `python3 skills/cii-best-practices/scripts/cii_criteria.py <id> <section>`; open each URL in a logged-in browser, review, **Save**.
6. Rescan: `gh workflow run scorecard.yml`, watch the run, confirm the `CIIBestPracticesID` alert goes fixed.

The script needs only Python 3 standard library — no pip installs.

## Gotchas

| Gotcha | Detail |
|---|---|
| Param naming | Edit-URL params use BARE underscore form names: `osps_ac_03_01_status=Met`. Dotted keys (`OSPS-AC-03.01_status`) or Rails brackets (`project[...]`) are silently ignored. |
| Section paths | Legacy criteria edit at `/projects/<id>/passing/edit`; OSPS Baseline edits at `/projects/<id>/baseline-N/edit`. Cross-track params do nothing. |
| URL length | Keep URLs under ~4000 chars — include only blocking criteria per batch or the server returns 414 URI Too Long. Use `--exclude` to split batches. |
| Overrides | Append `overrides=%2A%2Cosps_%2A` (`*,osps_*`) or prefills only land on blank fields. |
| Scorecard scope | Scorecard v5 (action v2.4.4) sees ONLY legacy passing/silver/gold badges. OSPS baseline-1 at 100% does not close `CIIBestPracticesID` by itself. |
| Stale saves | A save rejected via `lock_version` means the page aged out — reload fresh and resubmit. |
| Recompute lag | Percentages may lag a few moments after saving; re-check the `.json` before assuming failure. |

## Repo layout

```
cii-best-practices/
├── README.md                                  # this file
├── LICENSE                                    # MIT
├── install.sh                                 # manual installer fallback
└── skills/
    └── cii-best-practices/
        ├── SKILL.md                           # agent-facing skill definition
        └── scripts/
            ├── cii_criteria.py                # gap lister + edit-URL generator (stdlib-only)
            └── cii_justifications.example.json# template → copy as cii_justifications.json
```

## Origin

Battle-tested while earning both the **legacy passing** badge and **OSPS Baseline level 1** (100%) on [masdevid/mt5-quant](https://github.com/masdevid/mt5-quant) — every gotcha above came from that campaign.

## License

MIT — see [LICENSE](LICENSE).
