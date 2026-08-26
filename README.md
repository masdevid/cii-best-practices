# cii-best-practices

[![CI](https://github.com/masdevid/cii-best-practices/actions/workflows/ci.yml/badge.svg)](https://github.com/masdevid/cii-best-practices/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/masdevid/cii-best-practices/badge)](https://scorecard.dev/viewer/?uri=github.com/masdevid/cii-best-practices)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue?logo=python&logoColor=white)](https://www.python.org)
[![Tests](https://img.shields.io/badge/tests-pytest-6A9F58?logo=pytest&logoColor=white)](tests/)
[![Lint](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Agent Skill](https://img.shields.io/badge/agent_skill-Claude_Code_%7C_opencode-7C3AED)](#install)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

**Agent skill + stdlib-only toolkit to earn [OpenSSF Best Practices badges](https://www.bestpractices.dev)** — the legacy *passing* tier and the newer *OSPS Baseline* — for any project. It analyzes criteria gaps on bestpractices.dev, proposes truthful answers through every official automation channel, and closes the Scorecard `CIIBestPracticesID` code-scanning alert.

## Table of contents

- [Why](#why)
- [Install](#install)
- [Quickstart](#quickstart)
- [Capabilities](#capabilities)
- [CLI reference](#cli-reference)
- [Gotchas](#gotchas)
- [Repository layout](#repository-layout)
- [Dogfooding](#dogfooding)
- [Origin](#origin)
- [Contributing & security](#contributing--security)
- [License](#license)

## Why

GitHub's OpenSSF Scorecard raises a **`CIIBestPracticesID`** alert until your project is registered on [bestpractices.dev](https://www.bestpractices.dev) with the CII Best Practices badge at the **passing tier (100%)**. Meanwhile, the newer **OSPS Baseline** badge (`baseline-1`) is a separate track with its own criteria.

The two tracks are easy to confuse, and that confusion is expensive:

| Track | Tiers | Criterion ids | Recognized by Scorecard v5 |
|---|---|---|---|
| Legacy "metal" | `passing` → `silver` → `gold` | short names (`static_analysis`, ...) | ✅ yes (this is all it reads) |
| OSPS Baseline | `baseline-1` → `baseline-2` → `baseline-3` | dotted ids (`OSPS-AC-03.01`, ...) | ❌ no |

**You need BOTH legacy passing AND OSPS baseline-1 at 100%**: baseline-1 alone does *not* close the Scorecard alert (see [Gotchas](#gotchas)).

This tool closes the loop: fetch the project's live criteria JSON → find gaps that are actually closable → draft truthful justifications in `cii_justifications.json` → propose answers via pre-filled edit URLs **and/or** a committed `.bestpractices.json` file → rescan Scorecard and confirm `CIIBestPracticesID` flips to fixed.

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

No Python dependencies — the scripts use only the standard library (Python 3.9+).

## Quickstart

```bash
# 1. Check live badge status — numeric id from the badge URL, or just pass the repo URL
python3 skills/cii-best-practices/scripts/cii_criteria.py https://github.com/org/repo --summary

# 2. Prepare truthful justifications
cp skills/cii-best-practices/scripts/cii_justifications.example.json ./cii_justifications.json
$EDITOR cii_justifications.json   # cite real files/URLs that exist in YOUR repo

# 3. Generate proposals: a pre-filled edit URL + a .bestpractices.json to commit
python3 skills/cii-best-practices/scripts/cii_criteria.py <id-or-url> baseline-1 --emit-json

# 4. Open each edit URL in a logged-in browser, review every field, Save.
#    Commit .bestpractices.json to your repo root as well.

# 5. Rescan Scorecard and confirm CIIBestPracticesID flips to fixed
gh workflow run scorecard.yml && gh run watch
```

## Capabilities

Built directly on the official automation docs ([api.md](https://github.com/ossf/best-practices-badge/blob/main/docs/api.md), [automation-proposals.md](https://github.com/ossf/best-practices-badge/blob/main/docs/automation-proposals.md), [bestpractices-json.md](https://github.com/ossf/best-practices-badge/blob/main/docs/bestpractices-json.md)):

- **Gap analysis for both schemas** — scopes criteria per tier by fetching the upstream `criteria.yml` / `baseline_criteria.yml` definitions; knows which criteria allow N/A and which require an evidence URL when marked Met.
- **Automation-proposal edit URLs** — pre-fills status + justification fields using the bare underscore form names (`osps_ac_03_01_status=Met`) with `overrides=*,osps_*` so proposals land even on previously answered fields; optional `reanalyze=1`.
- **`.bestpractices.json` generation** (`--emit-json`) — writes repo-file proposals in the lowercase underscore form upstream automation consumes; only entries backed by recorded justifications are emitted, never placeholders.
- **Project resolution by URL** — no numeric id handy? Pass the repository or home page URL; it is resolved through the exact-match lookup `GET /projects.json?url=<encoded>`.
- **Live status reports** (`--summary`) — badge level, tiered percentage, per-tier percentages, and a criterion status histogram in a single request.
- **Machine-readable output** (`--json`) — full report on stdout; human chatter always goes to stderr, so piping captures exactly the artifact you want.
- **Truthful-by-default gating** — OSPS proposals are emitted only when a justification exists locally; url-required criteria additionally require an http(s) link inside the justification.
- **Polite client** — enforces the documented ≤ 1 request/second rate limit against bestpractices.dev.

## CLI reference

```
python3 skills/cii-best-practices/scripts/cii_criteria.py <project_id_or_url> [section]
    [--schema osps|metal] [--exclude id1,id2] [--na id1,id2]
    [--justifications PATH] [--emit-json [PATH]] [--reanalyze]
    [--summary] [--json] [--no-open] [--open]
```

| Argument | Meaning |
|---|---|
| `<project_id_or_url>` | Numeric bestpractices.dev id, or repo/home page URL (auto-resolved) |
| `[section]` | `passing` \| `silver` \| `gold` \| `baseline-1..3` (default: `baseline-1` for osps, `passing` for metal) |
| `--schema` | `osps` (default) = OSPS Baseline; `metal` = legacy passing/silver/gold |
| `--exclude` | Comma-separated criterion ids to skip in this batch (URL-length control) |
| `--na` | Comma-separated ids to propose as N/A (validated against `na_allowed`) |
| `--justifications PATH` | Where your filled-in `cii_justifications.json` lives |
| `--emit-json [PATH]` | Also write `.bestpractices.json` (default `./.bestpractices.json`) |
| `--reanalyze` | Append `reanalyze=1` so first-edit automation re-runs |
| `--summary` | Print live badge status only; no proposals |
| `--json` | Machine-readable JSON report on stdout |
| `--no-open` / `--open` | Suppress / force browser auto-open (default: auto-open only on a TTY) |

Justification file resolution order: `--justifications PATH` → `./cii_justifications.json` → alongside the script. Missing file exits with instructions pointing at [`cii_justifications.example.json`](skills/cii-best-practices/scripts/cii_justifications.example.json).

## Gotchas

Hard-won on real badge campaigns — also embedded in the skill itself:

| Gotcha | Detail |
|---|---|
| Param naming | Edit-URL params use BARE underscore form names: `osps_ac_03_01_status=Met`. Dotted keys (`OSPS-AC-03.01_status`) or Rails brackets (`project[...]`) are silently ignored. `.bestpractices.json` uses the same underscore form. |
| Section paths | Legacy criteria edit at `/projects/<id>/passing/edit`; OSPS Baseline at `/projects/<id>/baseline-N/edit`. Cross-track params do nothing. |
| URL length | Keep URLs under ~4000 chars — include only blocking criteria per batch or the server returns 414 URI Too Long. Use `--exclude` to split batches. |
| Overrides | Append `overrides=%2A%2Cosps_%2A` (`*,osps_*`) or prefills only land on blank fields (existing values get a blue ≠ indicator instead). |
| Scorecard scope | Scorecard v5 (action v2.4.4) sees ONLY legacy passing/silver/gold badges. OSPS baseline-1 at 100% does not close `CIIBestPracticesID` by itself. |
| Stale saves | A save rejected via `lock_version` means the page aged out — reload fresh and resubmit. |
| Recompute lag | Percentages may lag a few moments after saving; re-check the `.json` before assuming failure. |
| Format selection | Use the `.json` URL suffix, never an `Accept:` header — the header breaks CDN caching and no longer works. |
| File vs query `?` | In `.bestpractices.json`, `?`/`"unknown"` means "no info" and is ignored (safe placeholder); in an edit URL, `?` explicitly resets the field. Re-trigger file automation with "Save (and continue)" or `--reanalyze`. |

## Repository layout

```
cii-best-practices/
├── README.md                                  # this file
├── LICENSE                                    # MIT
├── install.sh                                 # manual installer fallback
├── pyproject.toml                             # ruff + pytest configuration
├── skills/
│   └── cii-best-practices/
│       ├── SKILL.md                           # agent-facing skill definition
│       └── scripts/
│           ├── cii_criteria.py                # gap analyzer + proposal generator (stdlib-only)
│           └── cii_justifications.example.json# template → copy as cii_justifications.json
├── tests/
│   ├── conftest.py                            # loads the script as a module
│   └── test_cii_criteria.py                   # unit tests (69+, no network needed)
└── .github/
    ├── workflows/                             # ci.yml, scorecard.yml
    ├── ISSUE_TEMPLATE/                        # bug + feature forms
    ├── PULL_REQUEST_TEMPLATE.md
    └── dependabot.yml
```

## Dogfooding

This repository practices what it ships: it runs the [OpenSSF Scorecard](https://github.com/ossf/scorecard-action) weekly (see [`.github/workflows/scorecard.yml`](.github/workflows/scorecard.yml)) and is itself working toward its own Best Practices badges. Once registered, its badge will appear here:

```markdown
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/<ID>/badge)](https://www.bestpractices.dev/projects/<ID>)
```

To earn yours, install this skill and follow [Quickstart](#quickstart).

## Origin

Battle-tested while earning both the **legacy passing** badge and **OSPS Baseline level 1** (100%) on [masdevid/mt5-quant](https://github.com/masdevid/mt5-quant) — every gotcha above came from that campaign.

## Contributing & security

- Contributions welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for setup, testing, and PR guidelines.
- Security concerns — see [SECURITY.md](SECURITY.md); please use GitHub's private vulnerability reporting.
- Changes are tracked in [CHANGELOG.md](CHANGELOG.md).

## License

MIT — see [LICENSE](LICENSE).
