# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Project resolution by repository/home page URL: pass a URL instead of a numeric id and it is resolved through the official exact-match lookup `GET /projects.json?url=<encoded>` ([api.md](https://github.com/ossf/best-practices-badge/blob/main/docs/api.md)).
- `--emit-json [PATH]`: generate a `.bestpractices.json` file for repo-file automation ([bestpractices-json.md](https://github.com/ossf/best-practices-badge/blob/main/docs/bestpractices-json.md)); only justified entries are emitted, never TODO placeholders.
- `--summary`: live badge status report (badge level, tiered percentage, per-tier percentages, criterion status histogram) in a single request.
- `--json`: machine-readable JSON report on stdout; human-readable chatter moved to stderr so piping captures exactly the artifact.
- `--reanalyze`: append `reanalyze=1` so first-edit automation re-runs even if the level was saved before.
- Client-side enforcement of the documented ≤ 1 req/s rate limit against bestpractices.dev.
- Test suite (69 tests), ruff lint configuration, shellcheck-clean installer, GitHub Actions CI, OpenSSF Scorecard workflow, issue/PR templates, Dependabot.

### Fixed

- Literal YAML block scalars (`|`) are now joined with newlines instead of being concatenated without a separator.

## [1.0.0] - 2026-08-26

### Added

- Initial release of the `cii-best-practices` agent skill.
- Gap analysis for both badge schemas (legacy metal + OSPS Baseline) scoped per tier from upstream criteria definitions.
- Automation-proposal edit-URL generation with bare underscore form names and `overrides=*,osps_*`.
- Truthful-by-default gating: OSPS proposals require recorded justifications; url-required criteria require an http(s) evidence link.
- Stdlib-only implementation (no pip installs); auto-open on TTY with `--no-open`/`--open` overrides.
- Manual installer (`install.sh`) plus preferred `npx skills add masdevid/cii-best-practices` flow.

[Unreleased]: https://github.com/masdevid/cii-best-practices/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/masdevid/cii-best-practices/releases/tag/v1.0.0
