# Contributing to cii-best-practices

Thanks for helping improve this skill! This document covers setup, conventions, and the PR process.

## Development setup

```bash
git clone https://github.com/masdevid/cii-best-practices.git
cd cii-best-practices
python3 -m pip install pytest        # only test-time dependency
python3 -m pytest                    # run the suite (no network required)
```

Optional but recommended:

```bash
python3 -m pip install ruff          # linter
ruff check .
shellcheck install.sh                # if you touch the installer
```

## Project layout

| Path | Purpose |
|---|---|
| `skills/cii-best-practices/SKILL.md` | Agent-facing skill definition — keep it accurate when behavior changes |
| `skills/cii-best-practices/scripts/cii_criteria.py` | The whole toolkit; stdlib-only by design |
| `tests/` | pytest suite; imports the script via `importlib` |
| `install.sh` | Manual installer fallback for environments without the skills CLI |

## Ground rules

1. **Stdlib only.** The script must keep running with zero pip installs (`urllib`, `json`, `argparse`, `webbrowser`). No third-party runtime dependencies.
2. **Truthful-by-default.** Never generate proposals that over-claim: OSPS entries require a recorded justification; url-required criteria require an http(s) URL in it; `.bestpractices.json` output drops TODO placeholders.
3. **Respect the API.** Keep the ≤ 1 req/s rate limit against bestpractices.dev, use `.json` URL suffixes (never `Accept:` headers), and follow [api.md](https://github.com/ossf/best-practices-badge/blob/main/docs/api.md) / [automation-proposals.md](https://github.com/ossf/best-practices-badge/blob/main/docs/automation-proposals.md).
4. **Test pure logic.** New behavior belongs in pure, unit-testable functions (see `build_*_proposals`, `entries_to_*`). Add tests for every bug fix.
5. **Update docs together.** Behavior changes update `SKILL.md`, this README's tables, and `CHANGELOG.md` in the same PR.

## Commits & PRs

- Conventional Commits style: `feat:`, `fix:`, `docs:`, `test:`, `chore:` (matches existing history).
- Keep PRs focused; include before/after CLI output for user-visible changes.
- CI must pass: ruff, shellcheck, pytest across Python 3.9–3.13, and an install smoke test.

## Reporting issues

Use the issue templates. For bugs, include the exact command, full stderr/stdout, and your Python version.
