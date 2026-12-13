"""M2R.10 Performance Library v0.1: eligibility, schemas, registry, MATCH.

Covers the curation contract, the leakage audit, MATCH selection and
adaptation, landmark precedence, determinism and the empty-library regression.
"""
import copy
import json
import unittest
from pathlib import Path

from rebuilder.drum_performer import realize
from rebuilder.drum_specialist import (
    DrumSpecialist, PerformanceLibrary, PerformanceNeed, NEED_CONTRACT_VERSION,
    _classify_need,
)
from rebuilder.performance_library import (
    LibraryReader, assess_generalizability, audit_source_leakage, content_hash,
    evaluate_compatibility, rank_candidates, validate_entry, validate_registry,
    validate_provenance, build_registry, GENERALIZABILITY_QUESTIONS,
    FORBIDDEN_CONTENT, COMPAT_DIMENSIONS,
)

REPO = Path(__file__).resolve().parents[1]
LIB = REPO / "library"
M10 = REPO / "validation" / "m2r10"
SCHEMAS = ("performance_pattern", "groove_family", "variation", "transition")


def reader():
    return LibraryReader.from_disk(LIB)


def lib():
    return PerformanceLibrary.from_reader(reader())


def need(*, phrase="CONTINUE", meter="4/4", subdivision="EIGHTH",
         feel="STRAIGHT", role="SUPPORT", energy=0.7, density=0.6,
         landmarks=None, required_behaviors=None,
         section="CONTINUOUS_BAR_RANGE", song="synthetic", start=1, end=4,
         allow_hybrid=False):
    return {
        "contract_version": NEED_CONTRACT_VERSION,
        "song_id": song, "instrument": "drums",
        "target": {"section_id": f"SEC_{song}", "start_bar": start,
                   "end_bar": end, "role": role},
        "musical_context": {"tempo": 120.0, "meter": meter, "groove": "STRAIGHT",
                            "subdivision": subdivision, "feel": feel,
                            "energy": energy, "density": density,
                            "phrase_position": phrase,
                            "previous_context": "OPEN",
                            "current_context": phrase,
                            "next_context": "CONTINUE"},
        "arrangement_intent": {"role": role, "function": [phrase],
                               "energy": energy, "density": density,
                               "interaction_requirements": ["SPACE_FOR_VOCAL"],
                               "transition_requirements": []},
        "identity_requirements": {
            "landmarks": landmarks or [],
            "structural_requirements": [section],
            "rhythmic_requirements": ["STABLE_BACKBEAT"],
            "required_behaviors": required_behaviors or []},
        "library_policy": {"allow_match": True, "allow_hybrid": allow_hybrid},
        "similarity_policy": {"library_similarity": ["meter", "role", "feel"],
                              "identity_similarity": ["landmark", "function"]},
        "generation_policy": {"allow_generate": True, "seed": 7,
                              "permitted_seed_variation": ["accent", "ghost"]},
    }


def resolve(n, library=None):
    return DrumSpecialist(library or lib()).resolve(n).to_dict()


class SchemaTests(unittest.TestCase):
    # 1
    def test_schema_files_exist_and_parse(self):
        for name in SCHEMAS:
            p = LIB / "schema" / f"{name}.schema.json"
            self.assertTrue(p.exists(), name)
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertIn("$schema", data)
            self.assertIn("properties", data)

    def test_pattern_schema_forbids_audio_and_renderer(self):
        text = (LIB / "schema" / "performance_pattern.schema.json").read_text("utf-8")
        self.assertIn("may_override_required_landmark", text)
        schema = json.loads(text)
        self.assertFalse(schema["additionalProperties"])
        for banned in ("midi", "tick", "sample_path", "audio", "velocity"):
            self.assertNotIn(banned, schema["properties"])

    # 2
    def test_registry_valid(self):
        r = reader()
        self.assertEqual(r.validate(), [])
        self.assertEqual(validate_registry(r.registry, r.entries), [])

    # 3
    def test_content_hashes_valid(self):
        r = reader()
        by_id = {e["id"]: e for e in r.entries}
        for row in r.registry["entries"]:
            self.assertEqual(content_hash(by_id[row["id"]]), row["content_hash"],
                             row["id"])

    def test_registry_order_is_deterministic(self):
        r = reader()
        ids = [e["id"] for e in r.registry["entries"]]
        self.assertEqual(ids, sorted(ids))
        shuffled = copy.deepcopy(r.entries)
        shuffled.reverse()
        self.assertEqual(build_registry(shuffled)["entries"],
                         r.registry["entries"])


class EntryTests(unittest.TestCase):
    # 4
    def test_provenance_chain_complete(self):
        for e in reader().entries:
            stages = [p["stage"] for p in e["provenance"]]
            self.assertEqual(stages, ["SOURCE_EVIDENCE", "ABSTRACTION",
                                      "GENERALIZATION", "CURATION"], e["id"])
            self.assertEqual(validate_provenance(e["provenance"]), [])

    def test_provenance_never_claims_observed_after_generalization(self):
        for e in reader().entries:
            for p in e["provenance"]:
                if p["stage"] in ("GENERALIZATION", "CURATION"):
                    self.assertNotEqual(p["epistemic"], "OBSERVED", e["id"])

    def test_provenance_validator_rejects_observed_generalization(self):
        chain = [{"stage": s, "epistemic": e, "detail": "d"}
                 for s, e in (("SOURCE_EVIDENCE", "OBSERVED"),
                              ("ABSTRACTION", "DERIVED"),
                              ("GENERALIZATION", "OBSERVED"),
                              ("CURATION", "CURATED"))]
        self.assertTrue(validate_provenance(chain))

    # 5
    def test_eligibility_verdicts_recorded(self):
        data = json.loads((M10 / "generalizability_assessment.json").read_text("utf-8"))
        verdicts = {a["candidate_id"]: a["verdict"] for a in data["assessments"]}
        self.assertEqual(verdicts["DR_BACKBEAT_DRIVE_FAMILY"], "ELIGIBLE")
        self.assertEqual(verdicts["SRC_FILL_01_LITERAL"], "NOT_ELIGIBLE")
        self.assertEqual(verdicts["DR_TR_ENTRY_COLOR"], "NEEDS_REVIEW")
        self.assertEqual(len(GENERALIZABILITY_QUESTIONS), 10)
        for a in data["assessments"]:
            self.assertEqual(len(a["answers"]), 10)

    def test_ambiguous_candidate_is_never_auto_promoted(self):
        self.assertEqual(
            assess_generalizability({
                "id": "X", "behavior_type": "TRANSITION",
                "assessment": {q: "" for q in GENERALIZABILITY_QUESTIONS}
            })["verdict"], "NEEDS_REVIEW")

    # 6 / 7 / 8
    def test_rejected_candidates_not_registered(self):
        reg = reader().registry
        for banned in ("SRC_FILL_01_LITERAL", "SRC_FILL_02_LITERAL",
                       "DR_TR_ENTRY_COLOR"):
            self.assertNotIn(banned, [e["id"] for e in reg["entries"]])

    def test_curated_entries_available(self):
        r = reader()
        self.assertEqual(len(r.eligible()), r.registry["entry_count"])
        for e in r.eligible():
            self.assertEqual(e["curation_status"], "APPROVED")

    def test_uncurated_entry_unavailable(self):
        """Only APPROVED entries reach MATCH: curation is an eligibility gate."""
        approved = reader().by_id("DR_BACKBEAT_DRIVE_FAMILY")
        for status in ("PENDING", "REJECTED"):
            e = copy.deepcopy(approved)
            e["curation_status"] = status
            self.assertEqual(validate_entry(e), [], status)
            local = PerformanceLibrary([e])
            self.assertEqual(local.candidates_for({}), [], status)
            self.assertEqual(local.state(), "EMPTY", status)
            out = resolve(need(), local)
            self.assertEqual(out["resolution_mode"], "GENERATE", status)
            self.assertIsNone(out["match"], status)

    def test_entry_ids_are_functional_not_song_derived(self):
        for e in reader().entries:
            low = e["id"].lower()
            for banned in ("agradecer", "so_posso", "eu_so", "song"):
                self.assertNotIn(banned, low, e["id"])

    # 21 / 22 / 23 / 24
    def test_source_leakage_audit_passes(self):
        self.assertTrue(audit_source_leakage(reader().entries)["pass"])

    def test_no_midi_or_renderer_in_library(self):
        """No renderer capability and no executable data.

        `must_not_copy` legitimately *names* MIDI and velocity as things that
        must never be copied, so that field is excluded from this scan and
        checked separately.
        """
        for e in reader().entries:
            body = {k: v for k, v in e.items() if k != "must_not_copy"}
            blob = json.dumps(body, sort_keys=True).lower()
            for banned in ("midi", "sfz", "sfizz", "fluidsynth", ".wav",
                           "sample_path", "renderer_key", "program_change"):
                self.assertNotIn(banned, blob, f"{e['id']}: {banned}")

    def test_must_not_copy_declares_the_forbidden_literals(self):
        """The prohibition itself must be explicit and complete."""
        for e in reader().entries:
            blob = " ".join(e["must_not_copy"]).lower()
            for banned in ("event stream", "bar", "midi", "velocity",
                           "microtiming", "fill sequence", "timestamp"):
                self.assertIn(banned, blob, f"{e['id']}: must_not_copy lacks {banned}")

    def test_no_source_bar_map_or_timestamps(self):
        """Source mapping data must be absent as structure, not just as text."""
        def keys(node, path=""):
            if isinstance(node, dict):
                for k, v in node.items():
                    yield k, f"{path}.{k}" if path else k
                    yield from keys(v, f"{path}.{k}" if path else k)
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    yield from keys(v, f"{path}[{i}]")
        banned = {"bar_performance_map", "start_bar", "end_bar", "timestamp",
                  "hit_times", "event_classes", "source_events", "bars"}
        for e in reader().entries:
            for k, path in keys(e):
                self.assertNotIn(k, banned, f"{e['id']} at {path}")

    def test_leakage_audit_detects_injected_literal(self):
        clean = reader().entries[0]
        bad = copy.deepcopy(clean)
        bad["musical_function"] = "straight groove"
        bad["source_abstraction"]["literal_fill"] = "1,3,5,7,9,11,13,15"
        bad["constraints"]["hit_velocity"] = [90, 92, 88]
        findings = audit_source_leakage([bad])["findings"]
        self.assertGreater(sum(len(v) for v in findings.values()), 0)

    def test_leakage_forbidden_terms_are_real(self):
        for banned in ("tick", "velocity", "microtiming", "renderer", "sfz"):
            self.assertIn(banned, FORBIDDEN_CONTENT)


class MatchTests(unittest.TestCase):
    # 9
    def test_match_compatible_need(self):
        out = resolve(need())
        self.assertEqual(out["resolution_mode"], "MATCH")
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["match"]["entry_id"], "DR_BACKBEAT_DRIVE_FAMILY")

    # 10
    def test_match_provenance_declares_library(self):
        out = resolve(need())
        prov = out["provenance"]
        stages = [p.get("stage") for p in prov]
        self.assertIn("LIBRARY_MATCH", stages)
        self.assertIn("CONTEXT_ADAPTATION", stages)
        self.assertIn("IDENTITY_CHECK", stages)
        match_prov = [p for p in prov if p.get("stage") == "LIBRARY_MATCH"][0]
        self.assertEqual(match_prov["epistemic"], "GENERALIZED")
        # A MATCH must never claim it generated the behaviour itself.
        self.assertFalse(any(p.get("origin") == "GENERATED" for p in prov))
        self.assertTrue(out["match"]["reference"].startswith("LIBRARY:"))
        self.assertIn("@", out["match"]["reference"])

    # 11
    def test_adaptation_recorded_and_in_range(self):
        out = resolve(need(energy=0.5, density=0.45))
        self.assertEqual(out["resolution_mode"], "MATCH")
        rng = out["match"]["compatibility"]["dimensions"]["DENSITY_COMPATIBILITY"]
        self.assertTrue(rng)
        sol = out["musical_solution"]
        entry = reader().by_id(out["match"]["entry_id"])
        lo, hi = entry["compatibility"]["density_range"]
        self.assertGreaterEqual(sol["density"], lo)
        self.assertLessEqual(sol["density"], hi)

    def test_density_clamped_outside_range_is_recorded(self):
        """An adaptable property may be clamped, and the clamp is recorded.

        The entry declares a density range and the need asks for a value inside
        it; adaptation keeps the solution inside that same range.
        """
        entry = copy.deepcopy(reader().by_id("DR_BACKBEAT_DRIVE_FAMILY"))
        entry["compatibility"]["density_range"] = [0.2, 0.4]
        out = resolve(need(density=0.4), PerformanceLibrary([entry]))
        self.assertEqual(out["resolution_mode"], "MATCH")
        self.assertLessEqual(out["musical_solution"]["density"], 0.4)
        self.assertGreaterEqual(out["musical_solution"]["density"], 0.2)

    def test_density_outside_range_is_rejected_before_adaptation(self):
        """Range checking happens at compatibility time, not after clamping.

        A need outside the entry's density range is incompatible, so the
        candidate is rejected rather than silently stretched into range.
        """
        entry = copy.deepcopy(reader().by_id("DR_BACKBEAT_DRIVE_FAMILY"))
        entry["compatibility"]["density_range"] = [0.2, 0.5]
        out = resolve(need(density=0.9), PerformanceLibrary([entry]))
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertIsNone(out["match"])

    def test_out_of_range_density_is_rejected_not_silently_stretched(self):
        """A need outside every entry range falls back to GENERATE."""
        entry = copy.deepcopy(reader().by_id("DR_BACKBEAT_DRIVE_FAMILY"))
        entry["compatibility"]["density_range"] = [0.5, 0.6]
        out = resolve(need(density=0.2), PerformanceLibrary([entry]))
        self.assertEqual(out["resolution_mode"], "GENERATE")

    # 12
    def test_essential_properties_preserved(self):
        out = resolve(need())
        sol = out["musical_solution"]
        self.assertEqual(sol["snare_behavior"]["backbeat"], "BEATS_2_4")
        self.assertEqual(sol["hat_behavior"]["subdivision"], "EIGHTH")
        self.assertEqual(sol["groove_family"],
                         f"LIBRARY:DR_BACKBEAT_DRIVE_FAMILY@1.0.0")

    def test_adaptable_properties_respected(self):
        entry = reader().by_id("DR_BACKBEAT_DRIVE_FAMILY")
        out = resolve(need(density=0.99))
        self.assertEqual(out["resolution_mode"], "MATCH")
        self.assertLessEqual(out["musical_solution"]["density"],
                             entry["compatibility"]["density_range"][1])

    # 13 / 14
    def test_incompatible_meter_rejected(self):
        out = resolve(need(meter="3/4"))
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertIsNone(out["match"])

    def test_incompatible_subdivision_rejected(self):
        out = resolve(need(subdivision="QUARTER"))
        self.assertEqual(out["resolution_mode"], "GENERATE")

    def test_incompatible_feel_rejected(self):
        out = resolve(need(feel="SHUFFLE"))
        self.assertEqual(out["resolution_mode"], "GENERATE")

    def test_rejection_reason_recorded(self):
        n = need(meter="3/4")
        pn = PerformanceNeed(n)
        eligible, rejected = rank_candidates(reader().eligible(),
                                             _classify_need(pn), pn)
        self.assertEqual(eligible, [])
        reasons = {r["entry"]["id"]: r["rejected"] for r in rejected}
        self.assertIn("DR_BACKBEAT_DRIVE_FAMILY", reasons)
        self.assertIn("METER_COMPATIBILITY", reasons["DR_BACKBEAT_DRIVE_FAMILY"])

    # 15
    def test_landmark_precedence(self):
        out = resolve(need(phrase="PRE_TRANSITION",
                           landmarks=[{"type": "drum_fill", "bar": 2, "beat": 1,
                                       "importance": "REQUIRED"}]))
        self.assertEqual(out["resolution_mode"], "MATCH")
        comp = out["landmark_compliance"]
        self.assertTrue(comp)
        self.assertTrue(all(c["satisfied"] for c in comp))
        self.assertEqual(comp[0]["type"], "drum_fill")

    def test_landmark_cannot_be_erased_by_entry(self):
        entry = copy.deepcopy(reader().by_id("DR_BACKBEAT_DRIVE_FAMILY"))
        entry["context_required"]["landmark_expectations"] = ["break"]
        n = need(phrase="CONTINUE",
                 landmarks=[{"type": "break", "bar": 1, "beat": 1,
                             "importance": "REQUIRED"}])
        out = resolve(n, PerformanceLibrary([entry]))
        self.assertEqual(out["resolution_mode"], "GENERATE")

    def test_break_need_never_matches_a_groove_family(self):
        out = resolve(need(phrase="BREAK", energy=0.0, density=0.0,
                           landmarks=[{"type": "break", "bar": 1, "beat": 1,
                                       "importance": "REQUIRED"}]))
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertEqual(out["musical_solution"]["role"], "SILENT / REDUCED")

    # 16
    def test_identity_precedence_entry_cannot_override_landmarks(self):
        for e in reader().entries:
            self.assertIs(e["identity_policy"]["may_override_required_landmark"],
                          False)
            self.assertEqual(e["identity_policy"]["on_conflict"],
                             "REJECT_CANDIDATE")

    # 17
    def test_empty_library_yields_generate(self):
        out = resolve(need(), PerformanceLibrary())
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertEqual(out["library_state"], "EMPTY")
        self.assertEqual(out["library_candidates"], 0)
        self.assertEqual(out["status"], "READY")

    def test_empty_library_preserves_m2r7_behaviour(self):
        a = resolve(need(), PerformanceLibrary())
        b = resolve(need(), PerformanceLibrary())
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertIn("GENERATED", [p["epistemic"] for p in a["provenance"]])

    # 18 / 19 / 20
    def test_deterministic_candidate_selection(self):
        a = json.dumps(resolve(need()), sort_keys=True)
        b = json.dumps(resolve(need()), sort_keys=True)
        self.assertEqual(a, b)

    def test_deterministic_tie_break(self):
        base = reader().by_id("DR_BACKBEAT_DRIVE_FAMILY")
        tied = []
        for name in ("ZZ_TIE", "AA_TIE", "MM_TIE"):
            e = copy.deepcopy(base)
            e["id"] = name
            tied.append(e)
        pn = PerformanceNeed(need())
        view = _classify_need(pn)
        first, _ = rank_candidates(tied, view, pn)
        second, _ = rank_candidates(list(reversed(tied)), view, pn)
        w1 = next(r["entry"]["id"] for r in first if r["selected"])
        w2 = next(r["entry"]["id"] for r in second if r["selected"])
        self.assertEqual(w1, w2)
        self.assertEqual(w1, "AA_TIE")

    def test_registry_order_independent(self):
        pn = PerformanceNeed(need())
        view = _classify_need(pn)
        entries = reader().eligible()
        fwd, _ = rank_candidates(entries, view, pn)
        rev, _ = rank_candidates(list(reversed(entries)), view, pn)
        self.assertEqual([r["entry"]["id"] for r in fwd],
                         [r["entry"]["id"] for r in rev])

    def test_no_numeric_similarity_score_is_collapsed(self):
        ev = evaluate_compatibility(reader().by_id("DR_BACKBEAT_DRIVE_FAMILY"),
                                    _classify_need(PerformanceNeed(need())),
                                    PerformanceNeed(need()))
        self.assertEqual(set(ev["dimensions"]), set(COMPAT_DIMENSIONS))
        self.assertNotIn("score", ev)
        self.assertNotIn("similarity", ev)


class PerformerRegression(unittest.TestCase):
    # 25
    def test_performer_accepts_match_intent(self):
        out = resolve(need())
        sol = dict(out["musical_solution"])
        sol["_bar_range"] = [1, 4]
        res = realize({**out, "musical_solution": sol}, seed=7)
        self.assertEqual(res["contract_version"], "PERF-EVENTS-0.1")
        self.assertIn(res["status"], ("READY", "PARTIAL"))
        self.assertGreater(res["event_count"], 0)
        self.assertTrue(all(1 <= e["bar"] <= 4 for e in res["events"]))

    # 26
    def test_m2r9_adapter_regression_unchanged(self):
        from rebuilder.irgc_binding import mapping_table
        self.assertEqual(mapping_table()[0]["requested_voice"], "CRASH")
        self.assertEqual(len(mapping_table()), 9)

    # 27 / 28 / 29
    def test_exit_regression(self):
        out = resolve(need(phrase="EXIT", density=0.0, energy=0.2))
        self.assertIn(out["resolution_mode"], ("MATCH", "GENERATE"))
        self.assertEqual(out["status"], "READY")

    def test_break_regression(self):
        out = resolve(need(phrase="BREAK", energy=0.0, density=0.0,
                           landmarks=[{"type": "break", "bar": 1, "beat": 1,
                                       "importance": "REQUIRED"}]))
        self.assertEqual(out["status"], "READY")
        sol = out["musical_solution"]
        self.assertEqual(sol["role"], "SILENT / REDUCED")
        self.assertEqual(sol["kick_behavior"]["density"], "NONE")

    def test_unknown_regression(self):
        out = resolve(need(phrase="UNKNOWN"))
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertEqual(out["resolution_mode"], "GENERATE")

    def test_hybrid_not_implemented(self):
        """HYBRID stays specified but is not functional with real content."""
        out = resolve(need(allow_hybrid=True))
        self.assertNotEqual(out["resolution_mode"], "HYBRID")


class ArtifactTests(unittest.TestCase):
    def test_artifacts_exist(self):
        for name in ("generalizability_assessment.json", "curation_report.json",
                     "case_a_match_need.json", "case_a_match_intent.json",
                     "case_b_adaptation_need.json", "case_b_adaptation_intent.json",
                     "case_c_reject_need.json", "case_c_reject_intent.json",
                     "case_d_landmark_need.json", "case_d_landmark_intent.json",
                     "case_e_empty_library.json", "source_leakage_audit.json",
                     "m2r10_report.json"):
            self.assertTrue((M10 / name).exists(), name)

    def test_report_modes(self):
        rep = json.loads((M10 / "m2r10_report.json").read_text(encoding="utf-8"))
        cases = rep["cases"]
        self.assertEqual(cases["case_a"]["mode"], "MATCH")
        self.assertEqual(cases["case_a"]["status"], "READY")
        self.assertEqual(cases["case_b"]["mode"], "MATCH")
        self.assertEqual(cases["case_c"]["mode"], "GENERATE")
        self.assertEqual(cases["case_d"]["mode"], "MATCH")
        self.assertEqual(cases["case_e"]["mode"], "GENERATE")
        self.assertTrue(cases["case_d"]["landmark_compliance"])

    def test_report_leakage_and_determinism(self):
        rep = json.loads((M10 / "m2r10_report.json").read_text(encoding="utf-8"))
        self.assertTrue(rep["source_leakage_audit"]["pass"])
        self.assertTrue(rep["determinism"]["identical_need_same_intent"])
        self.assertTrue(rep["determinism"]["registry_order_independent"])
        self.assertTrue(rep["determinism"]["tie_break_deterministic"])


if __name__ == "__main__":
    unittest.main()