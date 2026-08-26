"""Unit tests for skills/cii-best-practices/scripts/cii_criteria.py.

Covers the pure logic: OSPS field-name translation, the stdlib YAML subset
parser, proposal builders for both schemas, edit-URL assembly, and
`.bestpractices.json` emission. Network access is never required; the few
tests that need HTTP stub `fetch` via monkeypatch.
"""

import json

import pytest

# --------------------------------------------------------------------------- #
# Field-name translation (automation-proposals.md, "Baseline criterion names") #
# --------------------------------------------------------------------------- #

class TestOspsFieldName:
    def test_dotted_id_becomes_lowercase_underscores(self, cii):
        assert cii._osps_field_name("OSPS-AC-03.01") == "osps_ac_03_01"

    def test_multi_digit_sections(self, cii):
        assert cii._osps_field_name("OSPS-VM-10.02") == "osps_vm_10_02"

    def test_already_flat_id_unchanged(self, cii):
        assert cii._osps_field_name("osps_le_02_01") == "osps_le_02_01"


class TestHasHttpUrl:
    def test_https_detected(self, cii):
        assert cii._has_http_url("see https://example.com/evidence")

    def test_http_detected(self, cii):
        assert cii._has_http_url("see http://example.com/evidence")

    def test_plain_text_rejected(self, cii):
        assert not cii._has_http_url("SECURITY.md at the repo root")

    def test_ftp_not_counted(self, cii):
        assert not cii._has_http_url("ftp://example.com/file")


# --------------------------------------------------------------------------- #
# YAML subset parser                                                           #
# --------------------------------------------------------------------------- #

class TestStripComment:
    def test_trailing_comment_removed(self, cii):
        assert cii._strip_comment("key: value # note") == "key: value"

    def test_hash_inside_quotes_kept(self, cii):
        assert cii._strip_comment('key: "a # b"') == 'key: "a # b"'

    def test_hash_without_space_kept(self, cii):
        assert cii._strip_comment("key: val#ue") == "key: val#ue"


class TestParseScalar:
    @pytest.mark.parametrize("text,expected", [
        ("true", True), ("yes", True), ("on", True),
        ("false", False), ("no", False), ("off", False),
        ("null", None), ("~", None),
        ("42", 42), ("-7", -7),
        ("'quoted'", "quoted"), ('"dquoted"', "dquoted"),
        ("plain-text", "plain-text"),
    ])
    def test_scalars(self, cii, text, expected):
        assert cii._parse_scalar(text) == expected

    def test_single_quote_escape(self, cii):
        assert cii._parse_scalar("'it''s'") == "it's"


class TestSplitKeyValue:
    def test_simple_split(self, cii):
        assert cii._split_key_value("name: value") == ("name", " value")

    def test_colon_in_value_preserved(self, cii):
        assert cii._split_key_value("url: https://x.example") == \
            ("url", " https://x.example")

    def test_quoted_colon_skipped(self, cii):
        assert cii._split_key_value("'a: b': rest") == ("'a: b'", " rest")

    def test_no_colon_returns_none(self, cii):
        assert cii._split_key_value("just text") is None


class TestLoadSimpleYaml:
    def test_nested_mapping_and_sequence(self, cii):
        doc = cii.load_simple_yaml(
            "top:\n"
            "  tier0:\n"
            "    - name: static_analysis\n"
            "      category: MUST\n"
            "    - name: dynamic_analysis\n"
            "      category: SHOULD\n"
        )
        assert doc["top"]["tier0"][0]["name"] == "static_analysis"
        assert doc["top"]["tier0"][1]["category"] == "SHOULD"

    def test_omap_style_pairs(self, cii):
        doc = cii.load_simple_yaml(
            "root:\n"
            "  !!omap\n"
            "  - passing:\n"
            "      description_good:\n"
            "        category: MUST\n"
        )
        pairs = list(cii._iter_pairs(doc["root"]))
        assert pairs[0][0] == "passing"

    def test_block_scalar_folded(self, cii):
        doc = cii.load_simple_yaml("desc: >\n  line one\n  line two\n")
        assert doc["desc"] == "line one line two"

    def test_block_scalar_literal(self, cii):
        doc = cii.load_simple_yaml("desc: |\n  line one\n  line two\n")
        assert doc["desc"] == "line one\nline two"

    def test_comments_and_document_markers(self, cii):
        doc = cii.load_simple_yaml(
            "---\n# header comment\nkey: value  # trailing\n"
        )
        assert doc == {"key": "value"}

    def test_invalid_input_returns_none(self, cii):
        assert cii.load_simple_yaml("a bare scalar line without any colon\n") is None

    def test_empty_input_returns_none(self, cii):
        assert cii.load_simple_yaml("") is None


# --------------------------------------------------------------------------- #
# Criteria tree walkers                                                        #
# --------------------------------------------------------------------------- #

class TestCollectOspsControls:
    def test_metadata_extracted(self, cii):
        out = {}
        cii.collect_osps_controls({
            "baseline-1": [{
                "Access Control": [{
                    "original_id": "OSPS-AC-01.01",
                    "category": "MUST",
                    "na_allowed": True,
                    "na_justification_required": False,
                    "met_url_required": True,
                }],
            }],
        }, out)
        ctrl = out["OSPS-AC-01.01"]
        assert ctrl == {
            "category": "MUST",
            "na_allowed": True,
            "na_justification_required": False,
            "met_url_required": True,
        }

    def test_nested_groups_walked(self, cii):
        out = {}
        cii.collect_osps_controls(
            {"a": [{"b": [{"c": [{"original_id": "OSPS-QA-01.01"}]}]}]}, out)
        assert "OSPS-QA-01.01" in out
        assert out["OSPS-QA-01.01"]["met_url_required"] is False


class TestCollectMetalNames:
    def test_leaf_criteria_collected(self, cii):
        names = []
        cii.collect_metal_names({
            "0": {"GROUP": {
                "static_analysis": {"category": "MUST"},
                "nested": {"deeper": {"dynamic_analysis":
                                      {"category": "SHOULD"}}},
            }},
        }, names)
        assert sorted(names) == ["dynamic_analysis", "static_analysis"]

    def test_groups_without_category_skipped(self, cii):
        names = []
        cii.collect_metal_names({"0": {"GROUP": {"sub": {}}}}, names)
        assert names == []


# --------------------------------------------------------------------------- #
# Proposal builders                                                            #
# --------------------------------------------------------------------------- #

SCOPED = {
    "OSPS-AC-01.01": {"status": "?", "justification": ""},
    "OSPS-AC-03.01": {"status": "Unmet", "justification": ""},
    "OSPS-BR-01.01": {"status": "Met", "justification": "already met"},
    "OSPS-GV-01.01": {"status": "N/A", "justification": "not applicable"},
}
CONTROLS = {
    "OSPS-AC-01.01": {"category": "MUST", "na_allowed": False,
                      "na_justification_required": False,
                      "met_url_required": False},
    "OSPS-AC-03.01": {"category": "MUST", "na_allowed": False,
                      "na_justification_required": False,
                      "met_url_required": True},
    "OSPS-BR-01.01": {"category": "SHOULD", "na_allowed": False,
                      "na_justification_required": False,
                      "met_url_required": False},
    "OSPS-GV-01.01": {"category": "MAY", "na_allowed": True,
                      "na_justification_required": True,
                      "met_url_required": False},
}


class TestBuildOspsProposals:
    def test_only_justified_criteria_prefilled(self, cii):
        just = {"OSPS-AC-01.01": "2FA enforced, see https://x.example/policy"}
        entries, stats = cii.build_osps_proposals(SCOPED, CONTROLS, set(),
                                                  set(), just)
        assert entries == [("osps_ac_01_01", "Met",
                            "2FA enforced, see https://x.example/policy")]
        assert stats["prefilled"] == ["OSPS-AC-01.01"]
        assert stats["skipped_no_justification"] == ["OSPS-AC-03.01"]

    def test_url_required_needs_http_url(self, cii):
        just = {"OSPS-AC-03.01": "branch protection on main"}
        entries, stats = cii.build_osps_proposals(SCOPED, CONTROLS, set(),
                                                  set(), just)
        assert entries == []
        assert stats["skipped_missing_url"] == ["OSPS-AC-03.01"]

    def test_exclude_removes_from_proposals(self, cii):
        just = {"OSPS-AC-01.01": "see https://x.example"}
        entries, _ = cii.build_osps_proposals(SCOPED, CONTROLS,
                                              {"OSPS-AC-01.01"}, set(), just)
        assert entries == []

    def test_na_respects_na_allowed(self, cii):
        entries, stats = cii.build_osps_proposals(
            SCOPED, CONTROLS, set(), {"OSPS-GV-01.01"}, {})
        assert ("osps_gv_01_01", "N/A", "not applicable") in entries
        assert stats["prefilled_na"] == ["OSPS-GV-01.01"]

    def test_na_blocked_when_not_allowed(self, cii):
        entries, stats = cii.build_osps_proposals(
            SCOPED, CONTROLS, set(), {"OSPS-AC-01.01"}, {})
        assert entries == []
        assert stats["skipped_na_not_allowed"] == ["OSPS-AC-01.01"]

    def test_met_criteria_never_touched(self, cii):
        _, stats = cii.build_osps_proposals(SCOPED, CONTROLS, set(), set(), {})
        assert stats["in_scope"] == len(SCOPED)
        assert stats["incomplete"] == 3  # all but the Met one
        assert all(f != "osps_br_01_01" for f, _, _ in
                   cii.build_osps_proposals(SCOPED, CONTROLS, set(), set(),
                                            {})[0])


class TestBuildMetalProposals:
    METAL_SCOPED = {
        "static_analysis": {"status": "?", "justification": ""},
        "dynamic_analysis": {"status": "Unmet", "justification": ""},
        "maintained": {"status": "Met", "justification": "active"},
    }

    def test_all_doable_prefilled_with_todo_fallback(self, cii):
        entries, stats = cii.build_metal_proposals(
            self.METAL_SCOPED, set(), set(), {})
        assert ("static_analysis", "Met", "TODO: justify") in entries
        assert ("dynamic_analysis", "Met", "TODO: justify") in entries
        assert stats["prefilled"] == ["dynamic_analysis", "static_analysis"]

    def test_recorded_justification_used(self, cii):
        entries, _ = cii.build_metal_proposals(
            self.METAL_SCOPED, set(), set(),
            {"static_analysis": "CodeQL runs in CI"})
        static_entry = next(e for e in entries if e[0] == "static_analysis")
        assert static_entry[2] == "CodeQL runs in CI"

    def test_na_entry_emitted_for_scoped_ids(self, cii):
        entries, stats = cii.build_metal_proposals(
            self.METAL_SCOPED, set(), {"static_analysis"}, {})
        assert ("static_analysis", "N/A", "TODO: justify N/A") in entries
        assert stats["prefilled"] == ["dynamic_analysis"]


# --------------------------------------------------------------------------- #
# URL + .bestpractices.json assembly                                           #
# --------------------------------------------------------------------------- #

class TestBuildEditUrl:
    def test_basic_shape(self, cii):
        url = cii.build_edit_url("14227", "baseline-1",
                                 [("osps_ac_01_01_status", "Met")])
        assert url.startswith(
            "https://www.bestpractices.dev/projects/14227/baseline-1/edit?")
        assert "osps_ac_01_01_status=Met" in url

    def test_reanalyze_appended(self, cii):
        url = cii.build_edit_url("42", "passing", [], reanalyze=True)
        assert url.endswith("reanalyze=1")

    def test_values_url_encoded(self, cii):
        url = cii.build_edit_url(
            "42", "passing",
            [("contribution_justification", "CONTRIBUTING.md explains process")])
        assert "CONTRIBUTING.md+explains+process" in url


class TestEntriesToUrlParams:
    def test_overrides_always_appended(self, cii):
        params = cii.entries_to_url_params("osps", [])
        assert params == [("overrides", "*,osps_*")]

    def test_status_and_justification_pairs(self, cii):
        params = cii.entries_to_url_params(
            "metal", [("floss_license", "Met", "MIT in LICENSE")])
        assert params[:2] == [("floss_license_status", "Met"),
                              ("floss_license_justification", "MIT in LICENSE")]


class TestEntriesToBestPracticesJson:
    def test_todo_placeholders_dropped(self, cii):
        data = cii.entries_to_bestpractices_json([
            ("osps_ac_01_01", "Met", "real evidence https://x.example"),
            ("osps_ac_03_01", "Met", "TODO: justify"),
        ])
        assert data["osps_ac_01_01_status"] == "Met"
        assert "osps_ac_03_01_status" not in data

    def test_readme_metadata_present(self, cii):
        data = cii.entries_to_bestpractices_json([])
        assert "_readme" in data

    def test_field_names_use_underscore_form(self, cii):
        data = cii.entries_to_bestpractices_json(
            [("osps_le_02_01", "N/A", "no patents")])
        assert data["osps_le_02_01_status"] == "N/A"
        assert data["osps_le_02_01_justification"] == "no patents"


class TestWriteBestPracticesJson:
    def test_writes_valid_json_with_trailing_newline(self, cii, tmp_path):
        target = tmp_path / ".bestpractices.json"
        cii.write_bestpractices_json(str(target), {"_readme": "hi",
                                                   "a_status": "Met"})
        raw = target.read_text(encoding="utf-8")
        assert raw.endswith("\n")
        assert json.loads(raw) == {"_readme": "hi", "a_status": "Met"}

    def test_creates_missing_parent_dirs(self, cii, tmp_path):
        target = tmp_path / "deep" / "nested" / ".bestpractices.json"
        cii.write_bestpractices_json(str(target), {"a_status": "Met"})
        assert target.exists()

    def test_unwritable_path_exits(self, cii, tmp_path):
        with pytest.raises(SystemExit):
            cii.write_bestpractices_json(str(tmp_path / "no-such-dir" / ".." /
                                             "nope" / "f.json"), {})


# --------------------------------------------------------------------------- #
# Justifications loading                                                       #
# --------------------------------------------------------------------------- #

class TestLoadJustifications:
    def test_reads_and_strips_entries(self, cii, tmp_path):
        path = tmp_path / "cii_justifications.json"
        path.write_text(json.dumps({"OSPS-AC-01.01": "  evidence  ",
                                    "_readme": "meta"}),
                        encoding="utf-8")
        just, resolved = cii.load_justifications(str(path))
        assert just == {"OSPS-AC-01.01": "evidence"}
        assert resolved == str(path)

    def test_blank_values_skipped(self, cii, tmp_path):
        path = tmp_path / "j.json"
        path.write_text(json.dumps({"a": "", "b": None}), encoding="utf-8")
        just, _ = cii.load_justifications(str(path))
        assert just == {}

    def test_invalid_json_exits(self, cii, tmp_path):
        path = tmp_path / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(SystemExit):
            cii.load_justifications(str(path))

    def test_missing_explicit_file_exits(self, cii, tmp_path):
        with pytest.raises(SystemExit):
            cii.load_justifications(str(tmp_path / "missing.json"))


# --------------------------------------------------------------------------- #
# Project resolution (api.md exact-match URL lookup)                           #
# --------------------------------------------------------------------------- #

class TestResolveProjectId:
    def test_numeric_passthrough(self, cii):
        assert cii.resolve_project_id("14227") == "14227"

    def test_url_resolved_via_lookup(self, cii, monkeypatch):
        captured = {}

        def fake_fetch(url):
            captured["url"] = url
            return json.dumps([{"id": 14227, "name": "mt5-quant"}])

        monkeypatch.setattr(cii, "fetch", fake_fetch)
        assert cii.resolve_project_id("https://github.com/masdevid/mt5-quant") \
            == "14227"
        assert "projects.json?url=" in captured["url"]
        assert "github.com%2Fmasdevid%2Fmt5-quant" in captured["url"]

    def test_zero_matches_exits_with_hint(self, cii, monkeypatch, capsys):
        monkeypatch.setattr(cii, "fetch", lambda url: json.dumps([]))
        with pytest.raises(SystemExit):
            cii.resolve_project_id("https://github.com/org/unregistered")
        assert "no bestpractices.dev project matches" in capsys.readouterr().err

    def test_multiple_matches_exit_listing(self, cii, monkeypatch, capsys):
        monkeypatch.setattr(
            cii, "fetch",
            lambda url: json.dumps([{"id": 1, "name": "a"},
                                    {"id": 2, "name": "b"}]))
        with pytest.raises(SystemExit):
            cii.resolve_project_id("https://example.com/shared")
        assert "multiple projects match" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# Misc helpers                                                                 #
# --------------------------------------------------------------------------- #

class TestWarnIfUrlTooLong:
    def test_warning_over_threshold(self, cii, capsys):
        cii._warn_if_url_too_long("https://x.example/" + "a" * 4000)
        assert "414 URI Too Long" in capsys.readouterr().err

    def test_silent_under_threshold(self, cii, capsys):
        cii._warn_if_url_too_long("https://x.example/short")
        assert capsys.readouterr().err == ""
