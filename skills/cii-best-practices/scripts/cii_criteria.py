#!/usr/bin/env python3
"""List incomplete OpenSSF Best Practices criteria and propose answers.

Three proposal channels are supported, all documented upstream at
https://github.com/ossf/best-practices-badge/tree/main/docs :

1. Automation-proposal edit URLs (docs/automation-proposals.md) — generates a
   pre-filled edit URL you review and Save in a logged-in browser.
2. `.bestpractices.json` repo files (docs/bestpractices-json.md) — writes the
   proposed answers into your repository so bestpractices.dev's own automation
   picks them up on the next edit.
3. REST reads (docs/api.md) — `--summary` reports live badge status straight
   from https://www.bestpractices.dev/projects/<id>.json.

Usage:
    cii_criteria.py <project_id_or_url> [section]
                    [--schema {osps,metal}] [--exclude n1,n2,n3]
                    [--na n1,n2,n3] [--justifications PATH]
                    [--emit-json [PATH]] [--reanalyze]
                    [--summary] [--json]
                    [--no-open] [--open]

    project_id_or_url:
                bestpractices.dev numeric project id (e.g. 14227) OR the
                project's repository/home page URL (e.g.
                https://github.com/org/repo). A URL is resolved through the
                exact-match lookup GET /projects.json?url=<encoded> (api.md);
                exactly one match is required.
    section:    passing | silver | gold | baseline-1 | baseline-2 | baseline-3
                (default: passing for --schema metal; baseline-1 for --schema osps)
    --schema:   osps  (DEFAULT) -> OSPS Baseline schema (baseline_criteria.yml;
                            project JSON uses `OSPS-*` criterion ids)
                metal (legacy)  -> "Metal" schema (criteria.yml; short criterion
                           names like `static_analysis`). Keeps the old behavior.
    --exclude:  comma-separated criterion ids to SKIP from proposals
                (they stay at their current Unmet/?/N/A state).
    --na:       comma-separated criterion ids to mark as N/A
                (justification taken from the justifications JSON).
    --justifications PATH:
                Path to a cii_justifications.json file. Resolution order when
                omitted: ./cii_justifications.json -> alongside this script.
                Copy the bundled cii_justifications.example.json to your project
                root and fill it with TRUTHFUL justifications.
    --emit-json [PATH]:
                Also write a `.bestpractices.json` file (default path:
                ./.bestpractices.json) containing the proposed statuses and
                justifications. Commit it to your target repository;
                bestpractices.dev automation proposes those answers on the
                next edit ("Save (and continue)" re-triggers analysis).
                Only entries backed by a recorded justification are emitted —
                never TODO placeholders.
    --reanalyze: append reanalyze=1 to the edit URL so first-edit automation
                re-runs even if the level was saved before.
    --summary:  print the live badge status (levels, percentages, criterion
                status histogram) and exit; no proposals are generated.
    --json:     print a machine-readable JSON report to stdout instead of the
                human-readable one. Human-readable chatter always goes to
                stderr, so piping stdout captures only the edit URL / JSON.
    --no-open:  never open the generated URL in a browser (useful for CI/piping).
    --open:     force-open the URL even when stdout is not a TTY (e.g. piped).

When run interactively (stdout is a TTY) the script auto-opens the generated
edit URL in the default browser. Piping captures only the URL on stdout.

SCHEMA DIFFERENCES
------------------
* metal  — fetches criteria.yml, maps tiers via its nested structure, and
  pre-fills every Unmet/? criterion in the section as `Met` (placeholder
  justification when none is known). This is the legacy behavior.
* osps   — fetches baseline_criteria.yml, maps `original_id` -> tier, and only
  pre-fills a criterion as `Met` when a truthful justification exists in
  cii_justifications.json. Criteria without a justification are left at their
  current Unmet/? state so the URL never claims more than is documented.
  Criteria whose control sets met_url_required are pre-filled only when their
  justification contains an http(s) URL; otherwise they are skipped with a
  warning (bestpractices.dev would otherwise show "URL required, but no URL
  found" after saving). `overrides=*,osps_*` is always appended so pre-fills
  land even on fields that already hold values.

Python 3 standard library only — no third-party dependencies.
"""
import argparse
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from typing import NoReturn

BASE = "https://www.bestpractices.dev"

# api.md: keep requests at <= 1 request/second against bestpractices.dev.
RATE_LIMIT_SECONDS = 1.05
_last_request_ts = [0.0]

# Legacy "Metal" schema definitions.
METAL_CRITERIA_URL = ("https://raw.githubusercontent.com/ossf/best-practices-badge/"
                      "main/criteria/criteria.yml")

# OSPS Baseline schema definitions.
OSPS_CRITERIA_URL = ("https://raw.githubusercontent.com/ossf/best-practices-badge/"
                     "main/criteria/baseline_criteria.yml")

OSPS_TIERS = ("baseline-1", "baseline-2", "baseline-3")

# CLI section argument -> tier key inside the legacy criteria.yml.
METAL_SECTION_TO_TIER = {
    "passing": "0",
    "silver": "1",
    "gold": "2",
    "baseline-1": "baseline-1",
    "baseline-2": "baseline-2",
    "baseline-3": "baseline-3",
}

# Default section per schema (used only when no section argument is given).
SCHEMA_DEFAULT_SECTION = {
    "metal": "passing",
    "osps": "baseline-1",
}

# Criterion ids whose status is pre-fillable as "Met".
DOABLE_STATUSES = ("Unmet", "?")

JUSTIFICATIONS_BASENAME = "cii_justifications.json"
EXAMPLE_BASENAME = "cii_justifications.example.json"

# Default path for --emit-json (docs/bestpractices-json.md puts the file at
# the top level of the target repository).
BP_JSON_BASENAME = ".bestpractices.json"

# bestpractices.dev rejects overly long edit URLs with 414 URI Too Long.
MAX_URL_LENGTH = 3800

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def log(message=""):
    """Human-readable progress chatter. Always stderr so stdout stays clean."""
    print(message, file=sys.stderr)


def _build_ssl_contexts():
    """Build TLS contexts to try in order, all stdlib-only.

    The default context honors SSL_CERT_FILE/SSL_CERT_DIR. python.org macOS
    builds often ship with zero loaded CAs, so fall back to the system bundle
    when present (macOS: /etc/ssl/cert.pem; Debian/Ubuntu and RHEL paths too).
    """
    contexts = [ssl.create_default_context()]
    for cafile in ("/etc/ssl/cert.pem",
                   "/etc/ssl/certs/ca-certificates.crt",
                   "/etc/pki/tls/cert.pem"):
        if os.path.isfile(cafile):
            contexts.append(ssl.create_default_context(cafile=cafile))
    return contexts


_SSL_CONTEXTS = _build_ssl_contexts()


def _is_cert_verify_error(error):
    reason = getattr(error, "reason", error)
    return isinstance(reason, ssl.SSLError) \
        and "CERTIFICATE_VERIFY_FAILED" in str(reason)


def fetch(url):
    """GET `url` as text, honoring the <=1 req/s bestpractices.dev rate limit."""
    if url.startswith(BASE):
        elapsed = time.monotonic() - _last_request_ts[0]
        if elapsed < RATE_LIMIT_SECONDS:
            time.sleep(RATE_LIMIT_SECONDS - elapsed)
        _last_request_ts[0] = time.monotonic()

    last_cert_error = None
    for context in _SSL_CONTEXTS:
        req = urllib.request.Request(url, headers={"User-Agent": "cii-skill"})
        try:
            with urllib.request.urlopen(req, timeout=20, context=context) as r:
                return r.read().decode()
        except urllib.error.URLError as e:
            if not _is_cert_verify_error(e):
                raise
            last_cert_error = e
    raise RuntimeError(
        f"TLS certificate verification failed ({last_cert_error}). "
        f"Point SSL_CERT_FILE at a CA bundle and retry — e.g. on macOS "
        f"python.org builds run 'Install Certificates.command' or "
        f"export SSL_CERT_FILE=/etc/ssl/cert.pem."
    ) from last_cert_error


def open_url(url):
    """Open `url` in the default browser.

    Never raises: on failure it prints the URL so the caller can still use it.
    """
    try:
        if not webbrowser.open(url):
            raise RuntimeError("no browser could be launched")
    except Exception as e:
        log(f"\nCould not auto-open the browser ({e}).\n"
            f"Open this URL manually:\n{url}")


def fail(message: str) -> NoReturn:
    print(f"error: {message}", file=sys.stderr)
    sys.exit(1)


# --------------------------------------------------------------------------- #
# Project resolution (api.md)                                                  #
# --------------------------------------------------------------------------- #

def resolve_project_id(token: str) -> str:
    """Return the numeric project id for `token`.

    A digit string passes through unchanged. Anything else is treated as the
    project's repository or home page URL and resolved through the
    exact-match search GET /projects.json?url=<encoded> (see docs/api.md,
    "Query (Search)"). Zero matches exits with registration guidance; more
    than one match lists them and exits.
    """
    if token.isdigit():
        return token

    query = urllib.parse.urlencode({"url": token})
    try:
        matches = json.loads(fetch(f"{BASE}/projects.json?{query}"))
    except urllib.error.HTTPError as e:
        fail(f"project lookup failed: HTTP {e.code} {e.reason}")
        raise  # unreachable; keeps linters aware fail() exits
    except (urllib.error.URLError, RuntimeError, json.JSONDecodeError) as e:
        fail(f"could not resolve '{token}' via {BASE}: {e}")

    if not isinstance(matches, list):
        fail(f"unexpected lookup response for '{token}'")
    if len(matches) == 0:
        fail(
            f"no bestpractices.dev project matches url '{token}'.\n"
            f"Register the project first (https://www.bestpractices.dev/projects/new)\n"
            f"or pass the numeric id directly: cii_criteria.py <id> ..."
        )
    if len(matches) > 1:
        listing = "\n".join(
            f"  - id={m.get('id')} name={m.get('name', '?')!r}" for m in matches
        )
        fail(f"multiple projects match url '{token}'; pass a numeric id:\n{listing}")
    return str(matches[0]["id"])


# --------------------------------------------------------------------------- #
# Justifications file resolution                                               #
# --------------------------------------------------------------------------- #

def resolve_justifications_path(explicit_path: str) -> str:
    """Return the justifications file path, or exit with a clear error.

    Resolution order: explicit --justifications flag, then ./cii_justifications.json
    (current working directory), then a sibling of this script.
    """
    if explicit_path:
        path = os.path.abspath(explicit_path)
        if not os.path.isfile(path):
            fail(f"justifications file not found: {path}")
        return path

    candidates = [
        os.path.join(os.getcwd(), JUSTIFICATIONS_BASENAME),
        os.path.join(SCRIPT_DIR, JUSTIFICATIONS_BASENAME),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate

    example_hint = os.path.join(SCRIPT_DIR, EXAMPLE_BASENAME)
    looked_in = "\n".join(f"  - {c}" for c in candidates)
    fail(
        f"no {JUSTIFICATIONS_BASENAME} found.\n"
        f"Looked in:\n{looked_in}\n\n"
        f"Copy the bundled template into your project root and fill it with\n"
        f"TRUTHFUL justifications (cite real files and URLs that exist):\n"
        f"  cp {example_hint} ./cii_justifications.json\n"
        f"or pass an explicit path with --justifications PATH."
    )


def load_justifications(explicit_path):
    """Load {criterion_id: justification} from the resolved JSON file.

    Fails loud on unreadable/invalid files. Ignores metadata keys such as
    "_readme" and non-string values so callers receive clean parsed data.
    """
    path = resolve_justifications_path(explicit_path)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        fail(f"{path} is not valid JSON: {e}")
    except OSError as e:
        fail(f"could not read {path}: {e}")

    justifications = {}
    for key, value in data.items():
        if key.startswith("_"):
            continue  # metadata keys like _readme
        if isinstance(value, str) and value.strip():
            justifications[key] = value.strip()
    return justifications, path


# --------------------------------------------------------------------------- #
# Minimal YAML subset parser (stdlib-only replacement for PyYAML)              #
#                                                                             #
# Handles exactly the constructs used by criteria.yml and                      #
# baseline_criteria.yml: nested block mappings, block sequences (- items),     #
# omap-style "- key:" entries, quoted/plain scalars, plain multi-line folding, #
# folded/literal block scalars (> and |), tags (!!omap), comments, and         #
# document markers. Anything else raises; callers fall back gracefully.        #
# --------------------------------------------------------------------------- #

class YamlSubsetError(Exception):
    pass


def _strip_comment(line):
    """Remove a trailing comment, honoring quotes ('#' must be unquoted and
    preceded by start-of-line or whitespace to count as a comment)."""
    in_single = in_double = False
    for i, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if i == 0 or line[i - 1] in (" ", "\t"):
                return line[:i].rstrip()
    return line.rstrip()


def _parse_scalar(text):
    """Parse a scalar token into str/bool/int/None. Quoted values stay strings."""
    text = text.strip()
    if text == "":
        return None
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        body = text[1:-1]
        return (body.replace('\\"', '"').replace("\\\\", "\\")
                    .replace("\\n", "\n").replace("\\t", "\t"))
    lowered = text.lower()
    if lowered in ("true", "yes", "on"):
        return True
    if lowered in ("false", "no", "off"):
        return False
    if lowered in ("null", "~"):
        return None
    try:
        return int(text)
    except ValueError:
        return text


def _split_key_value(content):
    """Split 'key: rest' at the first colon outside quotes followed by space/EOL.

    Returns (key, rest) or None if the line is not a mapping entry.
    """
    in_single = in_double = False
    for i, ch in enumerate(content):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            at_end = i + 1 == len(content)
            if at_end or content[i + 1] in (" ", "\t"):
                return content[:i], content[i + 1:]
    return None


def _strip_tags(value):
    """Drop leading YAML tags such as !!omap / !Thing from an inline value."""
    tokens = value.split()
    while tokens and tokens[0].startswith("!"):
        tokens.pop(0)
    return " ".join(tokens)


def _is_block_scalar_indicator(value):
    return re.fullmatch(r"[>|][+-]?[0-9]*", value.strip() or "x") is not None


def _read_logical_lines(text):
    lines = []
    for raw in text.splitlines():
        stripped_full = _strip_comment(raw.expandtabs(2))
        if not stripped_full.strip():
            continue
        content = stripped_full.lstrip(" ")
        indent = len(stripped_full) - len(content)
        if content.startswith("%") or content == "---":
            continue
        if content.startswith("--- "):
            content = content[4:].lstrip()
        if content == "...":
            continue
        if not content:
            continue
        if content.startswith("!") and not _strip_tags(content):
            continue  # bare document-level tag such as !!omap
        lines.append((indent, content))
    return lines


def _parse_block(lines, i, min_indent):
    """Parse a block node starting at lines[i]; returns (value, next_index).

    Dispatches on the first line: sequence ("- ") vs mapping ("key: ...").
    """
    if i >= len(lines):
        return None, i
    indent, content = lines[i]
    if indent < min_indent:
        return None, i

    is_seq = content == "-" or content.startswith("- ")
    if is_seq:
        return _parse_sequence(lines, i, indent)

    # Mapping: consume consecutive lines at exactly this indent.
    result = {}
    while i < len(lines) and lines[i][0] == indent:
        cur_indent, cur_content = lines[i]
        if cur_content == "-" or cur_content.startswith("- "):
            break  # sequence value continues at same indent (handled by caller)
        split = _split_key_value(cur_content)
        if split is None:
            raise YamlSubsetError(f"expected 'key: value' line: {cur_content!r}")
        key, rest = split
        key = _parse_scalar(key)
        rest = _strip_tags(rest)
        i += 1

        if rest == "":
            # Nested block, same-indent sequence value, or empty value.
            if i < len(lines):
                nxt_indent, nxt_content = lines[i]
                if nxt_indent > cur_indent:
                    value, i = _parse_block(lines, i, cur_indent + 1)
                    result[key] = value
                    continue
                if (nxt_indent == cur_indent
                        and (nxt_content == "-" or nxt_content.startswith("- "))):
                    value, i = _parse_sequence(lines, i, nxt_indent)
                    result[key] = value
                    continue
            result[key] = None
            continue

        if _is_block_scalar_indicator(rest):
            # Folded (>) or literal (|) block scalar: consume deeper lines.
            folded_lines = []
            while i < len(lines) and lines[i][0] > cur_indent:
                folded_lines.append(lines[i][1])
                i += 1
            joiner = "\n" if rest.startswith("|") else " "
            result[key] = joiner.join(folded_lines).strip()
            continue

        # Plain inline scalar; consume plain multi-line folding continuation.
        folded = [rest]
        while i < len(lines) and lines[i][0] > cur_indent:
            nxt_indent, nxt_content = lines[i]
            if nxt_content == "-" or nxt_content.startswith("- "):
                break
            split_next = _split_key_value(nxt_content)
            if split_next is not None and not nxt_content.startswith(("'", '"')):
                break  # looks like a mapping key: stop folding
            folded.append(nxt_content)
            i += 1
        result[key] = _parse_scalar(" ".join(folded))
    return result, i


def _parse_sequence(lines, i, indent):
    """Parse '- item' entries all at `indent`; returns (list, next_index)."""
    result = []
    while i < len(lines) and lines[i][0] == indent:
        _, content = lines[i]
        if not (content == "-" or content.startswith("- ")):
            break
        if content == "-":
            # Bare dash: value is the following deeper block.
            lines.pop(i)
            value, i = _parse_block(lines, i, indent + 1)
            result.append(value)
            continue
        rest = content[2:]
        # Rewrite "- rest" as a virtual line one level deeper, then re-parse.
        lines[i] = (indent + 2, rest)
        value, i = _parse_block(lines, i, indent + 1)
        if value is None:
            value = rest
        result.append(value)
    return result, i


def load_simple_yaml(text):
    """Parse the supported YAML subset; returns Python structures or None."""
    try:
        lines = _read_logical_lines(text)
        if not lines:
            return None
        value, next_i = _parse_block(lines, 0, 0)
        if next_i != len(lines):
            raise YamlSubsetError(
                f"unconsumed input near line {next_i + 1}: {lines[next_i][1]!r}")
        return value
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Shared tree walkers                                                          #
# --------------------------------------------------------------------------- #

def _iter_pairs(node):
    """Yield (key, value) pairs from a dict OR an omap-style list of pairs."""
    if isinstance(node, dict):
        yield from node.items()
    elif isinstance(node, list):
        for item in node:
            if (isinstance(item, (list, tuple)) and len(item) == 2
                    and not isinstance(item[1], (str, int, bool))):
                yield item[0], item[1]
            elif isinstance(item, dict) and len(item) == 1:
                key, val = next(iter(item.items()))
                yield key, val


def collect_metal_names(node, out):
    """Recursively walk the criteria.yml nested structure collecting names.

    A leaf criterion is any mapping entry whose value dict carries a
    'category' attribute; everything else is a group/tier container.
    """
    if isinstance(node, dict):
        for key, val in node.items():
            if isinstance(val, dict) and "category" in val:
                out.append(key)
            else:
                collect_metal_names(val, out)
    elif isinstance(node, list):
        for key, val in _iter_pairs(node):
            if isinstance(val, dict) and "category" in val:
                out.append(key)
            else:
                collect_metal_names(val, out)


def fetch_metal_section_map():
    """Return {section_arg: set(criterion_names)} for every known Metal tier.

    Returns None if criteria.yml could not be fetched/parsed (caller falls
    back to all-criteria behavior).
    """
    try:
        raw = fetch(METAL_CRITERIA_URL)
    except Exception as e:
        log(f"WARNING: could not fetch criteria definitions ({e}); "
            f"falling back to all-criteria behavior.")
        return None
    doc = load_simple_yaml(raw)
    if doc is None:
        log("WARNING: could not parse criteria definitions; "
            "falling back to all-criteria behavior.")
        return None

    tier_names = {}
    for tier_key, sections in _iter_pairs(doc):
        names = []
        collect_metal_names(sections, names)
        tier_names[str(tier_key)] = set(names)

    section_map = {}
    for section_arg, tier_key in METAL_SECTION_TO_TIER.items():
        section_map[section_arg] = tier_names.get(tier_key, set())
    return section_map


def collect_osps_controls(node, out):
    """Recursively collect every control definition under a node.

    A control is any dict containing an `original_id` key. We map that id to
    its metadata so callers can scope by tier and validate N/A eligibility and
    url-required Met entries.
    """
    if isinstance(node, dict):
        if "original_id" in node:
            out[node["original_id"]] = {
                "category": node.get("category"),
                "na_allowed": bool(node.get("na_allowed")),
                "na_justification_required": bool(
                    node.get("na_justification_required")),
                "met_url_required": bool(node.get("met_url_required")),
            }
        else:
            for v in node.values():
                collect_osps_controls(v, out)
    elif isinstance(node, list):
        for v in node:
            collect_osps_controls(v, out)


def fetch_osps_tier_map():
    """Return {tier: {original_id: control_meta}} from baseline_criteria.yml.

    Returns {} if the file could not be fetched/parsed (caller falls back to
    all-criteria behavior).
    """
    try:
        raw = fetch(OSPS_CRITERIA_URL)
    except Exception as e:
        log(f"WARNING: could not fetch OSPS criteria definitions ({e}); "
            f"falling back to all-criteria behavior.")
        return {}
    doc = load_simple_yaml(raw)
    if not isinstance(doc, dict):
        log("WARNING: could not parse OSPS criteria definitions; "
            "falling back to all-criteria behavior.")
        return {}

    tier_map = {}
    for tier in OSPS_TIERS:
        controls = {}
        if tier in doc:
            collect_osps_controls(doc[tier], controls)
        tier_map[tier] = controls
    return tier_map


def _osps_field_name(original_id):
    """Translate a JSON criterion key into the edit-form field name.

    The project JSON API uses dotted names WITH the `OSPS-` prefix
    (e.g. `OSPS-AC-03.01`), but bestpractices.dev form field names expect
    lowercase underscore names retaining the `osps` prefix
    (e.g. `osps_ac_03_01`) — see docs/automation-proposals.md, "Baseline
    (OSPS) Criterion Names". The controller silently ignores unrecognized
    params, so we must translate dashes and dots to underscores.
    """
    return original_id.lower().replace("-", "_").replace(".", "_")


def load_project_criteria(project_id):
    """Fetch the project JSON and return {criterion_id: {status, justification}}."""
    data = json.loads(fetch(f"{BASE}/projects/{project_id}.json"))
    criteria = {}
    for k, v in data.items():
        if k.endswith("_status") and isinstance(v, str):
            name = k[: -len("_status")]
            criteria[name] = {
                "status": v,
                "justification": data.get(name + "_justification", "") or "",
            }
    return data, criteria


def _warn_if_url_too_long(edit_url):
    if len(edit_url) > MAX_URL_LENGTH:
        log(f"\nWARNING: generated URL is {len(edit_url)} chars; "
            f"bestpractices.dev rejects URLs over ~4000 chars with "
            f"HTTP 414 URI Too Long.\n"
            f"Narrow the batch with --exclude (or handle N/A items "
            f"separately) and generate smaller per-section URLs.")


def _has_http_url(text):
    return "http://" in text or "https://" in text


# --------------------------------------------------------------------------- #
# Pure proposal builders (unit-testable; no network, no printing)              #
# --------------------------------------------------------------------------- #

def build_edit_url(project_id, section, params, reanalyze=False):
    """Assemble the automation-proposal edit URL (automation-proposals.md)."""
    all_params = list(params)
    if reanalyze:
        all_params.append(("reanalyze", "1"))
    return (f"{BASE}/projects/{project_id}/{section}/edit?"
            f"{urllib.parse.urlencode(all_params)}")


def build_metal_proposals(scoped, exclude, na_set, justifications):
    """Build Metal-schema proposal entries.

    Returns (entries, stats) where entries is a list of
    (field_name, status, justification) tuples and stats summarizes what was
    proposed/skipped. Legacy behavior: every Unmet/? criterion becomes Met,
    with a TODO placeholder justification when none is recorded.
    """
    incomplete = {n: c for n, c in scoped.items() if c["status"] != "Met"}
    doable = {n: c for n, c in incomplete.items() if c["status"] in DOABLE_STATUSES}
    na = {n: c for n, c in incomplete.items() if c["status"] == "N/A"}

    entries = []
    prefilled = []
    for n in sorted(doable):
        if n in exclude or n in na_set:
            continue
        entries.append((n, "Met", justifications.get(n, "TODO: justify")))
        prefilled.append(n)
    na_entries = []
    for n in sorted(na_set):
        if n in exclude or n not in scoped:
            continue
        justification = justifications.get(n, "TODO: justify N/A")
        entries.append((n, "N/A", justification))
        na_entries.append(n)
    stats = {
        "in_scope": len(scoped),
        "incomplete": len(incomplete),
        "doable": len(doable),
        "existing_na": len(na),
        "prefilled": prefilled,
        "prefilled_na": na_entries,
        "skipped_no_justification": [],
        "skipped_missing_url": [],
    }
    return entries, stats


def build_osps_proposals(scoped, controls, exclude, na_set, justifications):
    """Build OSPS Baseline proposal entries.

    Pre-fills Met ONLY for doable criteria that have a truthful justification
    recorded locally; criteria without one are left at their current state so
    nothing over-claims. Url-required controls additionally need an http(s)
    URL inside the justification, or bestpractices.dev would show
    "URL required, but no URL found" after saving.
    """
    incomplete = {n: c for n, c in scoped.items() if c["status"] != "Met"}
    doable = {n: c for n, c in incomplete.items() if c["status"] in DOABLE_STATUSES}
    na = {n: c for n, c in incomplete.items() if c["status"] == "N/A"}

    entries = []
    prefilled = []
    skipped_no_justification = []
    skipped_missing_url = []
    for n in sorted(doable):
        if n in exclude or n in na_set:
            continue
        justification = justifications.get(n)
        if not justification:
            skipped_no_justification.append(n)
            continue
        ctrl = controls.get(n) if controls else None
        if ctrl is not None and ctrl["met_url_required"] \
                and not _has_http_url(justification):
            skipped_missing_url.append(n)
            continue
        entries.append((_osps_field_name(n), "Met", justification))
        prefilled.append(n)

    na_entries = []
    na_skipped_not_allowed = []
    for n in sorted(na_set):
        if n in exclude or n not in scoped:
            continue
        ctrl = controls.get(n) if controls else None
        if ctrl is not None and not ctrl["na_allowed"]:
            na_skipped_not_allowed.append(n)
            continue
        justification = justifications.get(
            n, scoped.get(n, {}).get("justification") or "TODO: justify N/A")
        entries.append((_osps_field_name(n), "N/A", justification))
        na_entries.append(n)

    stats = {
        "in_scope": len(scoped),
        "incomplete": len(incomplete),
        "doable": len(doable),
        "existing_na": len(na),
        "prefilled": prefilled,
        "prefilled_na": na_entries,
        "skipped_no_justification": skipped_no_justification,
        "skipped_missing_url": skipped_missing_url,
        "skipped_na_not_allowed": na_skipped_not_allowed,
    }
    return entries, stats


def entries_to_url_params(schema, entries):
    """Convert proposal entries into edit-URL query parameters.

    Appends `overrides=*,osps_*` so pre-fills land even on fields that
    already hold values (automation-proposals.md, "The overrides parameter").
    """
    params = []
    for field, status, justification in entries:
        params.append((f"{field}_status", status))
        params.append((f"{field}_justification", justification))
    params.append(("overrides", "*,osps_*"))
    return params


def entries_to_bestpractices_json(entries):
    """Convert proposal entries into `.bestpractices.json` contents.

    Per docs/bestpractices-json.md the file lives at the target repository's
    top level and uses the lowercase underscore field names. Entries without
    a real justification (TODO placeholders) are dropped: unlike the edit
    URL — which a human reviews before Save — this file feeds automation
    directly, so it must never over-claim. Statuses "?"/"unknown" are ignored
    by upstream automation, which makes placeholders safe; we simply omit
    them instead.
    """
    data = {
        "_readme": (
            "Proposed OpenSSF Best Practices answers generated by the "
            "cii-best-practices skill. Field names use the lowercase "
            "underscore form (e.g. osps_ac_03_01_status). Every entry cites "
            "real files/URLs — review before committing. Unknown/'?' values "
            "are ignored by bestpractices.dev automation."
        )
    }
    for field, status, justification in sorted(entries):
        if justification.startswith("TODO"):
            continue
        data[f"{field}_status"] = status
        data[f"{field}_justification"] = justification
    return data


def write_bestpractices_json(path: str, data: dict) -> None:
    """Write `.bestpractices.json` atomically enough for a CLI tool."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp_path = f"{path}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp_path, path)
    except OSError as e:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        fail(f"could not write {path}: {e}")


# --------------------------------------------------------------------------- #
# Shared run helpers                                                           #
# --------------------------------------------------------------------------- #

def _print_header(project_id, data, schema, scope_note, stats):
    pct_keys = [
        ("passing%", "badge_percentage_0"),
        ("silver%", "badge_percentage_1"),
        ("gold%", "badge_percentage_2"),
        ("baseline-1%", "badge_percentage_baseline_1"),
        ("baseline-2%", "badge_percentage_baseline_2"),
        ("baseline-3%", "badge_percentage_baseline_3"),
    ]
    pcts = " ".join(
        f"{label}={data.get(key)}"
        for label, key in pct_keys if data.get(key) is not None
    )
    log(f"Project {project_id}: badge_level={data.get('badge_level')} ({pcts})")
    log(f"Schema: {schema} | Scope: {scope_note} | "
        f"criteria in scope: {stats['in_scope']} | "
        f"Incomplete: {stats['incomplete']} "
        f"(Unmet/? : {stats['doable']} | N/A: {stats['existing_na']})")


def _print_doable(doable, justifications, justified_only):
    log("Incomplete (Unmet/?"
        + (" — only those with a justification are pre-filled as Met):"
           if justified_only else " — candidate to mark Met):"))
    for n, c in sorted(doable.items()):
        have = ("J" if n in justifications else " ") if justified_only else " "
        suffix = f"  [{have}]" if justified_only else ""
        log(f"  - {n}:{suffix} {c['status']}  | current note: "
            f"{c['justification'][:70]}")


def _print_na(na):
    log("\nN/A (review separately — usually leave as N/A):")
    for n, c in sorted(na.items()):
        log(f"  - {n}: N/A | note: {c['justification'][:70]}")


def _print_result(project_id, section, exclude, na_set, entries, stats,
                  edit_url, schema, json_mode=False):
    log(f"\n=== Edit URL ({section}"
        + (f", excluding {sorted(exclude)}" if exclude else "")
        + (f", N/A {sorted(na_set)}" if na_set else "")
        + ") ===")
    # The edit URL itself is the product: stdout only, so piping captures it.
    # In --json mode it ships inside the report instead, keeping stdout pure.
    if not json_mode:
        print(edit_url)
    log(f"\nPre-filled Met ({len(stats['prefilled'])}): {sorted(stats['prefilled'])}")
    if stats.get("prefilled_na"):
        log(f"Pre-filled N/A ({len(stats['prefilled_na'])}): "
            f"{sorted(stats['prefilled_na'])}")
    if stats.get("skipped_no_justification"):
        log(f"No justification recorded — left at current state "
            f"({len(stats['skipped_no_justification'])}): "
            f"{sorted(stats['skipped_no_justification'])}")
    if stats.get("skipped_missing_url"):
        log(f"Justification lacks required http(s) URL — left at current "
            f"state ({len(stats['skipped_missing_url'])}): "
            f"{sorted(stats['skipped_missing_url'])}")
    if stats.get("skipped_na_not_allowed"):
        log(f"N/A not allowed for these criteria — skipped: "
            f"{sorted(stats['skipped_na_not_allowed'])}")
    log(f"URL param count for _status/_justification pairs: {len(entries)}")
    if schema == "metal":
        log("WARNING: pre-fills Unmet/? criteria as 'Met' (and --na as 'N/A') "
            "using justifications from the justifications file.")
    else:
        log("WARNING: pre-fills only criteria with a recorded justification "
            "as 'Met' (and --na as 'N/A').")
    log("Review EVERY field before Save; only mark Met what you genuinely satisfy.")
    _warn_if_url_too_long(edit_url)


# --------------------------------------------------------------------------- #
# Metal (legacy) schema                                                        #
# --------------------------------------------------------------------------- #

def run_metal(project_id, section, exclude, na_set, justifications,
              justifications_path, reanalyze=False, emit_json_path=None,
              json_mode=False):
    data, criteria = load_project_criteria(project_id)

    section_map = fetch_metal_section_map()
    target_names = section_map.get(section) if section_map else None
    if target_names is not None and not target_names:
        log(f"WARNING: no criteria found for section '{section}' in "
            f"criteria.yml; falling back to all-criteria behavior.")
        target_names = None  # fall back: no section restriction

    scoped = ({n: c for n, c in criteria.items() if n in target_names}
              if target_names is not None else criteria)

    entries, stats = build_metal_proposals(scoped, exclude, na_set,
                                           justifications)
    doable = {n: c for n, c in scoped.items()
              if c["status"] in DOABLE_STATUSES}
    na = {n: c for n, c in scoped.items()
          if c["status"] == "N/A"}

    scope_note = (f"section '{section}'" if target_names is not None
                  else "ALL sections (fallback)")
    log(f"Justifications: {justifications_path}")
    _print_header(project_id, data, "metal", scope_note, stats)
    log()
    _print_doable(doable, justifications, justified_only=False)
    _print_na(na)

    params = entries_to_url_params("metal", entries)
    edit_url = build_edit_url(project_id, section, params, reanalyze=reanalyze)
    _print_result(project_id, section, exclude, na_set, entries, stats,
                  edit_url, "metal", json_mode=json_mode)

    summary = _make_summary(data, "metal", section, stats, edit_url, exclude)
    if emit_json_path:
        bp_data = entries_to_bestpractices_json(entries)
        write_bestpractices_json(emit_json_path, bp_data)
        summary["bestpractices_json_path"] = emit_json_path
        log(f"\nWrote {emit_json_path} "
            f"({sum(1 for k in bp_data if k.endswith('_status'))} proposed "
            f"statuses). Commit it to the target repository root; see "
            f"https://github.com/ossf/best-practices-badge/blob/main/docs/bestpractices-json.md")
    return summary


# --------------------------------------------------------------------------- #
# OSPS Baseline schema                                                         #
# --------------------------------------------------------------------------- #

def run_osps(project_id, section, exclude, na_set, justifications,
             justifications_path, reanalyze=False, emit_json_path=None,
             json_mode=False):
    data, criteria = load_project_criteria(project_id)

    tier_map = fetch_osps_tier_map()
    controls = tier_map.get(section)
    if controls is None:
        log(f"WARNING: section '{section}' is not an OSPS Baseline tier; "
            f"falling back to all-criteria behavior.")
        target_ids = None
    elif not controls:
        log(f"WARNING: no OSPS criteria found for tier '{section}'; "
            f"falling back to all-criteria behavior.")
        target_ids = None
    else:
        target_ids = set(controls.keys())

    scoped = ({n: c for n, c in criteria.items() if n in target_ids}
              if target_ids is not None else criteria)

    entries, stats = build_osps_proposals(scoped, controls, exclude, na_set,
                                          justifications)
    doable = {n: c for n, c in scoped.items()
              if c["status"] in DOABLE_STATUSES}
    na = {n: c for n, c in scoped.items()
          if c["status"] == "N/A"}

    for n in stats["skipped_missing_url"]:
        log(f"WARNING: {n} requires a URL when Met, but its justification "
            f"contains no http(s) URL; skipping it. Add a real link to "
            f"the justification and re-run.")

    scope_note = (f"tier '{section}'" if target_ids is not None
                  else "ALL criteria (fallback)")
    log(f"Justifications: {justifications_path}")
    _print_header(project_id, data, "osps", scope_note, stats)
    log()
    _print_doable(doable, justifications, justified_only=True)
    _print_na(na)

    params = entries_to_url_params("osps", entries)
    edit_url = build_edit_url(project_id, section, params, reanalyze=reanalyze)
    _print_result(project_id, section, exclude, na_set, entries, stats,
                  edit_url, "osps", json_mode=json_mode)

    summary = _make_summary(data, "osps", section, stats, edit_url, exclude)
    if emit_json_path:
        bp_data = entries_to_bestpractices_json(entries)
        write_bestpractices_json(emit_json_path, bp_data)
        summary["bestpractices_json_path"] = emit_json_path
        log(f"\nWrote {emit_json_path} "
            f"({sum(1 for k in bp_data if k.endswith('_status'))} proposed "
            f"statuses). Commit it to the target repository root; see "
            f"https://github.com/ossf/best-practices-badge/blob/main/docs/bestpractices-json.md")
    return summary


def _make_summary(data, schema, section, stats, edit_url, exclude):
    """Build the machine-readable report dict shared by --json output."""
    percentages = {
        "passing": data.get("badge_percentage_0"),
        "silver": data.get("badge_percentage_1"),
        "gold": data.get("badge_percentage_2"),
        "baseline_1": data.get("badge_percentage_baseline_1"),
        "baseline_2": data.get("badge_percentage_baseline_2"),
        "baseline_3": data.get("badge_percentage_baseline_3"),
    }
    return {
        "project_id": data.get("id"),
        "name": data.get("name"),
        "badge_level": data.get("badge_level"),
        "tiered_percentage": data.get("tiered_percentage"),
        "percentages": {k: v for k, v in percentages.items() if v is not None},
        "schema": schema,
        "section": section,
        "criteria_in_scope": stats["in_scope"],
        "incomplete": stats["incomplete"],
        "doable": stats["doable"],
        "existing_na": stats["existing_na"],
        "prefilled_met": sorted(stats["prefilled"]),
        "prefilled_na": sorted(stats.get("prefilled_na", [])),
        "skipped_no_justification": sorted(stats.get("skipped_no_justification", [])),
        "skipped_missing_url": sorted(stats.get("skipped_missing_url", [])),
        "excluded": sorted(exclude),
        "edit_url": edit_url,
        "edit_url_length": len(edit_url) if edit_url else 0,
    }


# --------------------------------------------------------------------------- #
# Summary mode (--summary; docs/api.md REST read)                              #
# --------------------------------------------------------------------------- #

def run_summary(project_id):
    """Report live badge status; single request, no proposals generated."""
    data, criteria = load_project_criteria(project_id)
    counts = {}
    for c in criteria.values():
        counts[c["status"]] = counts.get(c["status"], 0) + 1

    summary = _make_summary(data, "none", None, {
        "in_scope": len(criteria), "incomplete": sum(
            1 for c in criteria.values() if c["status"] != "Met"),
        "doable": sum(1 for c in criteria.values()
                      if c["status"] in DOABLE_STATUSES),
        "existing_na": counts.get("N/A", 0),
        "prefilled": [], "prefilled_na": [],
        "skipped_no_justification": [], "skipped_missing_url": [],
    }, None, set())
    summary["status_counts"] = dict(sorted(counts.items()))
    summary["repo_url"] = data.get("repo_url")
    summary["homepage_url"] = data.get("homepage_url")

    log(f"Project {project_id}: {data.get('name', '?')}")
    if data.get("description"):
        log(f"  {data['description']}")
    if data.get("repo_url"):
        log(f"  repo: {data['repo_url']}")
    log(f"  badge_level: {data.get('badge_level')} "
        f"(tiered_percentage={data.get('tiered_percentage')})")
    pcts = summary["percentages"]
    if pcts:
        log("  percentages: " + " ".join(f"{k}={v}" for k, v in pcts.items()))
    log("  criterion status counts: "
        + ", ".join(f"{k}={v}" for k, v in summary["status_counts"].items()))
    return summary


# --------------------------------------------------------------------------- #
# Entry point                                                                  #
# --------------------------------------------------------------------------- #

def main():
    parser = argparse.ArgumentParser(
        prog="cii_criteria.py",
        description="List incomplete OpenSSF Best Practices (CII) criteria for "
                    "a bestpractices.dev project and propose answers via "
                    "pre-filled edit URLs and/or a .bestpractices.json file. "
                    "Defaults to the OSPS Baseline schema.",
        epilog="examples:\n"
               "  %(prog)s 14227 baseline-1\n"
               "      OSPS Baseline tier 1 gaps for project 14227.\n"
               "  %(prog)s https://github.com/masdevid/mt5-quant\n"
               "      Resolve the project id from its repo URL, then propose\n"
               "      baseline-1 answers.\n"
               "  %(prog)s 42 passing --schema metal --no-open\n"
               "      Legacy passing-tier gaps; never opens a browser.\n"
               "  %(prog)s 14227 baseline-1 --emit-json\n"
               "      Also write ./.bestpractices.json for the target repo.\n"
               "  %(prog)s 14227 --summary --json\n"
               "      Machine-readable live badge status.\n",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project_id",
                        help="bestpractices.dev numeric project id (from the "
                             "badge URL .../projects/<id>) OR the project's "
                             "repository/home page URL (resolved via the "
                             "/projects.json?url= exact-match lookup)")
    parser.add_argument("section", nargs="?", default=None,
                        choices=list(METAL_SECTION_TO_TIER.keys()),
                        help="target badge section (default: baseline-1 for "
                             "--schema osps, passing for --schema metal)")
    parser.add_argument("--schema", default="osps", choices=["osps", "metal"],
                        help="Criteria schema: 'osps' (DEFAULT, OSPS Baseline) "
                             "or 'metal' (legacy).")
    parser.add_argument("--exclude", default="",
                        help="Comma-separated criterion ids to skip in the URL.")
    parser.add_argument("--na", default="",
                        help="Comma-separated criterion ids to mark as N/A "
                             "(justification taken from the justifications file).")
    parser.add_argument("--justifications", default=None, metavar="PATH",
                        help="Path to cii_justifications.json (default: "
                             "./cii_justifications.json, then alongside this "
                             "script; copy the bundled .example.json to start).")
    parser.add_argument("--emit-json", nargs="?", const=BP_JSON_BASENAME,
                        default=None, metavar="PATH",
                        help=f"Also write a {BP_JSON_BASENAME} file with the "
                             f"proposed answers (default path: "
                             f"./{BP_JSON_BASENAME}) to commit to the target "
                             f"repository.")
    parser.add_argument("--reanalyze", action="store_true",
                        help="Append reanalyze=1 to the edit URL so first-edit "
                             "automation re-runs even if the level was saved "
                             "before.")
    parser.add_argument("--summary", action="store_true",
                        help="Print live badge status and exit (no proposals).")
    parser.add_argument("--json", action="store_true",
                        help="Print a machine-readable JSON report to stdout.")
    parser.add_argument("--no-open", action="store_true",
                        help="Never open the generated URL in a browser "
                             "(useful for CI/piping).")
    parser.add_argument("--open", action="store_true",
                        help="Force-open the URL even when stdout is not a TTY.")
    args = parser.parse_args()

    project_id = resolve_project_id(args.project_id)

    if args.summary:
        summary = run_summary(project_id)
        if args.json:
            print(json.dumps(summary, indent=2, ensure_ascii=False))
        return

    # Resolve the section: explicit arg wins; otherwise use the schema default.
    section = args.section or SCHEMA_DEFAULT_SECTION[args.schema]
    exclude = {x.strip() for x in args.exclude.split(",") if x.strip()}
    na_set = {x.strip() for x in args.na.split(",") if x.strip()}

    justifications, justifications_path = load_justifications(args.justifications)

    try:
        if args.schema == "metal":
            summary = run_metal(project_id, section, exclude, na_set,
                                justifications, justifications_path,
                                reanalyze=args.reanalyze,
                                emit_json_path=args.emit_json,
                                json_mode=args.json)
        else:
            summary = run_osps(project_id, section, exclude, na_set,
                               justifications, justifications_path,
                               reanalyze=args.reanalyze,
                               emit_json_path=args.emit_json,
                               json_mode=args.json)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            fail(f"bestpractices.dev returned 404 — is project id "
                 f"'{project_id}' correct? Check the badge URL.")
        fail(f"bestpractices.dev request failed: HTTP {e.code} {e.reason}")
    except (urllib.error.URLError, RuntimeError) as e:
        reason = getattr(e, "reason", e)
        fail(f"could not reach bestpractices.dev: {reason}")

    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))

    # Auto-open the URL in a browser. Default: only when run interactively
    # (stdout is a TTY) and --no-open was not given. --open forces it even when
    # piped; --no-open always disables it.
    if args.open or (sys.stdout.isatty() and not args.no_open):
        open_url(summary["edit_url"])


if __name__ == "__main__":
    main()
