"""M2R.12 Bass Specialist v0.1.

Covers the shared-envelope reuse, bass-specific harmonic reasoning, the
confidence ladder, drum relationship semantics, rest/entry/exit behaviour,
bass-run identity, determinism, and the absence of any executable content.
"""
import copy
import json
import unittest
from pathlib import Path

from rebuilder.bass_specialist import (
    BassSpecialist, BassLibrary, BassPerformanceNeed, validate_need,
    SPECIALIST_VERSION, GATES, CRITICAL_GATES, BASS_ROLES, PHRASE_POSITIONS,
    REQUIRED_LANDMARK_KINDS, REGISTER_INTENTS, ARTICULATION_INTENTS,
    DRUM_RELATIONSHIPS, ANCHOR_STRATEGIES, TARGET_STRATEGIES,
    CONNECTION_STRATEGIES, APPROACH_POLICIES, PASSING_POLICIES,
)
from rebuilder.performance_library import LibraryReader
from rebuilder.specialist_core import (
    PerformanceNeed as CoreNeed, PerformanceIntent as CoreIntent, StateMachine,
    validate_common_need, ORIGINS, EPISTEMIC,
)
from rebuilder.drum_specialist import DrumSpecialist, PerformanceLibrary as DrumLib

REPO = Path(__file__).resolve().parents[1]
LIB = REPO / "library"
M12 = REPO / "validation" / "m2r12"

DRUMS = {"kick_anchor": "BEAT_1", "kick_density": "MEDIUM",
         "backbeat": "BEATS_2_4", "subdivision": "EIGHTH",
         "groove_feel": "STRAIGHT", "transition_state": "CONTINUOUS"}


def need(**over):
    n = {
        "contract_version": "PERF-NEED-0.1", "song_id": "synthetic-bass",
        "instrument": "bass",
        "target": {"section_id": "SEC_B", "start_bar": 1, "end_bar": 4,
                   "role": "SUPPORT"},
        "musical_context": {
            "tempo": 120.0, "meter": "4/4", "groove": "STRAIGHT",
            "subdivision": "EIGHTH", "feel": "STRAIGHT", "energy": 0.6,
            "density": 0.5, "phrase_position": "CONTINUE",
            "previous_context": "OPEN", "current_context": "CONTINUE",
            "next_context": "CONTINUE", "key": "D",
            "current_chord": "D", "previous_chord": "G", "next_chord": "D",
            "chord_function": "TONIC", "harmonic_rhythm": "1 chord per bar",
            "harmony_confidence": "HIGH"},
        "arrangement_intent": {"role": "SUPPORT", "function": ["CONTINUE"],
                               "energy": 0.6, "density": 0.7,
                               "interaction_requirements": ["LOCK_WITH_KICK"],
                               "transition_requirements": []},
        "identity_requirements": {"landmarks": [],
                                  "structural_requirements": ["CONTINUOUS_BAR_RANGE"],
                                  "rhythmic_requirements": ["STABLE_BACKBEAT"],
                                  "required_behaviors": []},
        "library_policy": {"allow_match": True, "allow_hybrid": True},
        "similarity_policy": {"library_similarity": ["meter", "role"],
                              "identity_similarity": ["landmark", "function"]},
        "generation_policy": {"allow_generate": True, "seed": 7,
                              "permitted_seed_variation": ["register",
                                                           "articulation"]},
    }
    # Musical-context shorthand: any musical_context key may also be passed at
    # the top level, which is how the cases read.
    CTX_KEYS = ("tempo", "meter", "groove", "subdivision", "feel", "energy",
            "density", "phrase", "previous_context",
            "current_context", "next_context", "key", "current_chord",
            "previous_chord", "next_chord", "chord_function",
            "harmonic_rhythm", "harmony_confidence", "drum_context")
    ctx_extra = {}
    for k in list(over):
        if k in CTX_KEYS:
            ctx_extra[k] = over.pop(k)
    if "phrase" in ctx_extra:
        ctx_extra["phrase_position"] = ctx_extra.pop("phrase")
    # `role` is a target field, not a context field.
    if "role" in over:
        n["target"]["role"] = over.pop("role")
        n["arrangement_intent"]["role"] = n["target"]["role"]
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(n.get(k), dict):
            n[k].update(v)
        else:
            n[k] = v
    n["musical_context"].update(ctx_extra)
    return n


def resolve(n, library=None):
    return BassSpecialist(library or BassLibrary()).resolve(n).to_dict()


class SharedArchitectureTests(unittest.TestCase):
    def test_reuses_core_envelope(self):
        self.assertTrue(issubclass(BassPerformanceNeed, CoreNeed))
        self.assertTrue(issubclass(BassPerformanceNeed, CoreNeed))
        from rebuilder.bass_specialist import PerformanceIntent
        self.assertTrue(issubclass(PerformanceIntent, CoreIntent))

    def test_reuses_shared_state_machine(self):
        from rebuilder.specialist_core import STATES
        sm = StateMachine()
        sm.to("VALIDATING_NEED")
        self.assertEqual(sm.trail, ["RECEIVED", "VALIDATING_NEED"])
        self.assertIn("SEARCHING_LIBRARY", STATES)

    def test_reuses_shared_library_container(self):
        from rebuilder.specialist_core import SpecialistLibrary
        self.assertTrue(issubclass(BassLibrary, SpecialistLibrary))

    def test_drum_module_is_not_modified_by_bass(self):
        """Bass reuses the core, not the drum Specialist's behaviour."""
        src = (REPO / "rebuilder" / "bass_specialist.py").read_text(encoding="utf-8")
        code = src.split('"""', 2)[2]
        self.assertIn("specialist_core", src)
        self.assertNotIn("drum_specialist", src)
        self.assertNotIn("drum_performer", src)
        # Drum vocabulary appears only as semantic relationship labels, never as
        # drum musical knowledge the bass would be copying.
        for token in ("HAT_CLOSED", "SNARE", "CYMBAL", "kick_behavior",
                      "ghost_behavior", "hat_behavior", "snare_behavior",
                      "drum_fill", "fill_behavior"):
            self.assertNotIn(token, code, token)

    # 1
    def test_valid_bass_need(self):
        self.assertEqual(validate_need(need()), [])
        BassPerformanceNeed(need())

    # 2
    def test_malformed_need(self):
        for bad in ({}, {"nope": 1}, dict(need(), contract_version="WRONG"),
                    {k: v for k, v in need().items() if k != "target"}):
            self.assertTrue(validate_need(bad))
            with self.assertRaises(Exception):
                BassPerformanceNeed(bad)

    def test_malformed_need_yields_unresolved(self):
        out = resolve({"nope": 1})
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertIsNone(out["musical_solution"])
        self.assertFalse(any(out["gates"].values()))

    # 3
    def test_instrument_must_be_bass(self):
        n = need()
        n["instrument"] = "drums"
        issues = validate_need(n)
        self.assertTrue(any("instrument must be 'bass'" in i for i in issues))
        out = resolve(n)
        self.assertEqual(out["status"], "UNRESOLVED")

    def test_drum_landmark_rejected_for_bass(self):
        n = need(identity_requirements={
            "landmarks": [{"type": "drum_fill", "bar": 1, "beat": 1,
                           "importance": "REQUIRED"}],
            "structural_requirements": ["X"], "rhythmic_requirements": ["Y"],
            "required_behaviors": []})
        self.assertTrue(validate_need(n))


class LibraryModeTests(unittest.TestCase):
    # 4
    def test_empty_bass_library_yields_generate(self):
        out = resolve(need())
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertEqual(out["library_state"], "EMPTY")
        self.assertEqual(out["library_candidates"], 0)
        self.assertIsNone(out["match"])
        self.assertIsNone(out["hybrid"])
        self.assertEqual(out["status"], "READY")

    # 5
    def test_no_drum_library_cross_use(self):
        reader = LibraryReader.from_disk(LIB)
        self.assertTrue(reader.entries)
        self.assertTrue(all(e["instrument"] == "drums" for e in reader.entries))
        # Even if a drum library is injected, the bass Specialist pins entries.
        drum_lib = BassLibrary(entries=reader.entries,
                               instrument="drums")
        out = resolve(need(), drum_lib)
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertEqual(out["library_candidates"], 0)

    def test_bass_entry_count_is_zero(self):
        reader = LibraryReader.from_disk(LIB)
        self.assertEqual(sum(1 for e in reader.entries
                             if e["instrument"] == "bass"), 0)

    def test_match_and_hybrid_structurally_unavailable(self):
        out = resolve(need())
        self.assertNotEqual(out["resolution_mode"], "MATCH")
        self.assertNotEqual(out["resolution_mode"], "HYBRID")


class DeterminismTests(unittest.TestCase):
    # 6
    def test_same_seed_identical(self):
        a = json.dumps(resolve(need()), sort_keys=True)
        b = json.dumps(resolve(need()), sort_keys=True)
        self.assertEqual(a, b)

    # 7
    def test_different_seed_only_moves_open_properties(self):
        s7 = resolve(need())
        s13 = resolve(need(generation_policy={"seed": 13}))
        for other in (resolve(need(generation_policy={"seed": 13})),):
            self.assertEqual(json.dumps(s13, sort_keys=True),
                             json.dumps(other, sort_keys=True))
        sol7 = s7["musical_solution"]
        sol13 = s13["musical_solution"]
        # Seed-may-move: register intent and articulation.
        self.assertTrue(
            sol7["harmonic_behavior"]["register_intent"]
            != sol13["harmonic_behavior"]["register_intent"]
            or sol7["articulation_intent"] != sol13["articulation_intent"])
        # Seed-must-not-move.
        self.assertEqual(sol7["bass_function"], sol13["bass_function"])
        self.assertEqual(sol7["role"], sol13["role"])
        self.assertEqual(sol7["harmonic_targets"], sol13["harmonic_targets"])
        self.assertEqual(s7["landmark_compliance"], s13["landmark_compliance"])

    def test_seed_cannot_move_landmark_or_target(self):
        base = need(phrase="PRE_TRANSITION", role="TRANSITION",
                    musical_context={"previous_chord": "A", "current_chord": "D",
                                     "next_chord": "G"},
                    identity_requirements={
                        "landmarks": [{"type": "run", "bar": 3, "beat": 3,
                                       "importance": "REQUIRED"}],
                        "structural_requirements": ["X"],
                        "rhythmic_requirements": ["Y"],
                        "required_behaviors": []})
        outs = [resolve({**base, "generation_policy": {"seed": s}})
                for s in (1, 7, 13, 99)]
        targets = {json.dumps(o["musical_solution"]["harmonic_targets"],
                              sort_keys=True) for o in outs}
        self.assertEqual(len(targets), 1)
        comps = {json.dumps(o["landmark_compliance"], sort_keys=True) for o in outs}
        self.assertEqual(len(comps), 1)


class HarmonicTests(unittest.TestCase):
    # 8
    def test_harmonic_context_preserved(self):
        out = resolve(need())
        self.assertEqual(out["instrument"], "bass")
        sol = out["musical_solution"]
        self.assertIn("harmonic_behavior", sol)
        self.assertEqual(sol["harmonic_behavior"]["anchor_strategy"],
                         "ANCHOR_ROOT")

    # 9
    def test_uncertainty_preserved(self):
        out = resolve(need(musical_context={
            "harmony_confidence": "UNCERTAIN", "previous_chord": "UNCERTAIN",
            "next_chord": "UNCERTAIN"}))
        self.assertEqual(out["musical_solution"]["confidence_band"], "LOW")
        epist = {p["epistemic"] for p in out["provenance"]}
        self.assertIn("UNCERTAIN", epist)

    # 10
    def test_root_support(self):
        out = resolve(need(musical_context={"current_chord": "D",
                                            "next_chord": "D"}))
        hb = out["musical_solution"]["harmonic_behavior"]
        self.assertEqual(hb["anchor_strategy"], "ANCHOR_ROOT")
        self.assertEqual(hb["connection_strategy"], "REPEAT_ROOT_RHYTHMIC")
        self.assertEqual(hb["approach_policy"], "NO_APPROACH")

    # 11
    def test_groove_support(self):
        out = resolve(need(target={"section_id": "S", "start_bar": 1,
                                   "end_bar": 4, "role": "GROOVE_SUPPORT"},
                           musical_context={"density": 0.7}))
        self.assertEqual(out["musical_solution"]["bass_function"],
                         "GROOVE_SUPPORT")

    # 12
    def test_chord_connection(self):
        out = resolve(need(musical_context={"previous_chord": "G",
                                            "current_chord": "Bm",
                                            "next_chord": "C"},
                           phrase="RESOLVE"))
        hb = out["musical_solution"]["harmonic_behavior"]
        self.assertIn(hb["connection_strategy"], CONNECTION_STRATEGIES)
        self.assertNotEqual(hb["connection_strategy"], "REPEAT_ROOT_RHYTHMIC")

    # 13
    def test_next_target_explicit(self):
        out = resolve(need(musical_context={"current_chord": "Bm",
                                            "next_chord": "C"},
                           phrase="RESOLVE"))
        targets = out["musical_solution"]["harmonic_targets"]
        self.assertTrue(any(t["role"] == "TARGET" and t["chord"] == "C"
                            for t in targets))
        self.assertEqual(out["musical_solution"]["harmonic_behavior"]
                         ["target_strategy"], "TARGET_NEXT_ROOT")

    def test_chord_change_declares_from_motion_target(self):
        out = resolve(need(musical_context={"previous_chord": "G",
                                            "current_chord": "Bm",
                                            "next_chord": "C"},
                           phrase="RESOLVE"))
        roles = [t["role"] for t in out["musical_solution"]["harmonic_targets"]]
        self.assertEqual(roles, ["FROM", "MOTION", "TARGET"])

    # 14
    def test_approach_policy_semantic(self):
        out = resolve(need(musical_context={"previous_chord": "A",
                                            "current_chord": "D",
                                            "next_chord": "G"},
                           phrase="PRE_TRANSITION", role="TRANSITION"))
        hb = out["musical_solution"]["harmonic_behavior"]
        self.assertIn(hb["approach_policy"], APPROACH_POLICIES)
        self.assertEqual(hb["approach_policy"], "CHROMATIC_APPROACH")

    # 15
    def test_passing_note_policy_semantic(self):
        out = resolve(need(musical_context={"previous_chord": "G",
                                            "current_chord": "Bm",
                                            "next_chord": "C"},
                           phrase="RESOLVE"))
        hb = out["musical_solution"]["harmonic_behavior"]
        self.assertIn(hb["passing_note_policy"], PASSING_POLICIES)

    # 16
    def test_harmonic_rhythm_policy(self):
        out = resolve(need())
        hb = out["musical_solution"]["harmonic_behavior"]
        self.assertTrue(hb["harmonic_rhythm_policy"])
        self.assertIn(hb["harmonic_rhythm_policy"],
                      ("SUSTAIN_ACROSS_CHANGE", "CHANGE_ON_BEAT",
                       "EARLY_CHANGE_BEFORE_DOWNBEAT", "REPEAT_ACROSS_CHANGE"))

    def test_high_confidence_unlocks_more_options(self):
        low = resolve(need(musical_context={"harmony_confidence": "LOW",
                                            "previous_chord": "UNCERTAIN",
                                            "next_chord": "UNCERTAIN"}))
        high = resolve(need(musical_context={"harmony_confidence": "HIGH",
                                             "previous_chord": "G",
                                             "current_chord": "Bm",
                                             "next_chord": "C"},
                            phrase="RESOLVE"))
        self.assertEqual(low["musical_solution"]["harmonic_behavior"]
                         ["connection_strategy"], "REPEAT_ROOT_RHYTHMIC")
        self.assertNotEqual(high["musical_solution"]["harmonic_behavior"]
                            ["connection_strategy"], "REPEAT_ROOT_RHYTHMIC")


class DrumRelationshipTests(unittest.TestCase):
    # 17
    def test_drum_relationship_semantic(self):
        out = resolve(need(musical_context={"drum_context": DRUMS}))
        self.assertIn(out["musical_solution"]["drum_relationship"],
                      DRUM_RELATIONSHIPS)

    # 18
    def test_kick_lock_semantic_not_copied(self):
        out = resolve(need(musical_context={
            "drum_context": dict(DRUMS, kick_density="HIGH")}))
        self.assertEqual(out["musical_solution"]["drum_relationship"],
                         "LOCK_WITH_KICK")
        # The relationship is a function, not a copied hit list.
        sol = json.dumps(out["musical_solution"]).lower()
        for banned in ("midi", "tick", "velocity"):
            self.assertNotIn(banned, sol)

    def test_no_drum_context_means_independent(self):
        out = resolve(need())
        self.assertEqual(out["musical_solution"]["drum_relationship"],
                         "INDEPENDENT_SUPPORT")

    # 19
    def test_density_budget_respected(self):
        out = resolve(need(musical_context={"density": 0.95},
                           arrangement_intent={"role": "BUILD",
                                               "function": ["BUILD"],
                                               "energy": 0.9, "density": 0.4,
                                               "interaction_requirements": [],
                                               "transition_requirements": []},
                           phrase="BUILD", role="BUILD"))
        budget = out["constraints"]["density_budget"]
        self.assertLessEqual(out["musical_solution"]["attack_density"], budget)
        self.assertTrue(out["gates"]["DENSITY_WITHIN_BUDGET"])

    # 20
    def test_register_intent_semantic(self):
        out = resolve(need())
        reg = out["musical_solution"]["harmonic_behavior"]["register_intent"]
        self.assertIn(reg, REGISTER_INTENTS)
        sol = json.dumps(out["musical_solution"])
        for banned in ("midi", "note_number", "hz"):
            self.assertNotIn(banned, sol.lower())

    # 21
    def test_articulation_intent_semantic(self):
        out = resolve(need())
        art = out["musical_solution"]["articulation_intent"]
        self.assertIn(art, ARTICULATION_INTENTS)
        self.assertNotIn(art, ("SUSTAINED_PEDAL", "KEYSWITCH"))


class LandmarkAndRestTests(unittest.TestCase):
    def _need_with(self, landmarks, **kw):
        return need(identity_requirements={
            "landmarks": landmarks, "structural_requirements": ["X"],
            "rhythmic_requirements": ["Y"], "required_behaviors": []}, **kw)

    # 22
    def test_break_silence(self):
        out = resolve(self._need_with(
            [{"type": "break", "bar": 2, "beat": 1, "importance": "REQUIRED"}],
            phrase="BREAK", musical_context={"energy": 0.0, "density": 0.0}))
        sol = out["musical_solution"]
        self.assertEqual(sol["role"], "SILENT / REDUCED")
        self.assertEqual(sol["bass_function"], "BREAK")
        self.assertEqual(sol["attack_density"], 0.0)
        self.assertEqual(sol["harmonic_behavior"]["anchor_strategy"],
                         "NO_ANCHOR")
        self.assertTrue(out["gates"]["INSTRUMENT_FEASIBLE"])
        self.assertTrue(all(c["satisfied"] for c in out["landmark_compliance"]))

    # 23
    def test_stop_silence(self):
        out = resolve(self._need_with(
            [{"type": "stop", "bar": 1, "beat": 1, "importance": "REQUIRED"}]))
        self.assertEqual(out["musical_solution"]["role"], "SILENT / REDUCED")
        self.assertTrue(all(c["satisfied"] for c in out["landmark_compliance"]))

    def test_silence_is_not_infeasible(self):
        """The M2R.9.1 lesson: optional detail never decides feasibility."""
        out = resolve(self._need_with(
            [{"type": "break", "bar": 2, "beat": 1, "importance": "REQUIRED"}],
            phrase="BREAK", musical_context={"energy": 0.0, "density": 0.0}))
        self.assertTrue(out["gates"]["INSTRUMENT_FEASIBLE"])
        self.assertEqual(out["status"], "READY")

    # 24
    def test_entry(self):
        out = resolve(self._need_with(
            [{"type": "entry", "bar": 1, "beat": 1, "importance": "REQUIRED"}],
            phrase="OPEN", musical_context={"previous_chord": "G",
                                            "current_chord": "D",
                                            "next_chord": "D",
                                            "drum_context": dict(DRUMS,
                                                                 transition_state="ENTRY")}))
        sol = out["musical_solution"]
        self.assertEqual(sol["bass_function"], "ENTRY")
        self.assertEqual(sol["harmonic_behavior"]["anchor_strategy"],
                         "ANCHOR_CHORD_TONE")
        self.assertEqual(sol["drum_relationship"], "LOCK_WITH_KICK")
        self.assertTrue(all(c["satisfied"] for c in out["landmark_compliance"]))

    # 25
    def test_exit_does_not_require_ornament(self):
        out = resolve(self._need_with(
            [{"type": "exit", "bar": 4, "beat": 1, "importance": "REQUIRED"}],
            phrase="EXIT"))
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["musical_solution"]["bass_function"], "EXIT")
        self.assertTrue(all(c["satisfied"] for c in out["landmark_compliance"]))

    # 26
    def test_pre_transition(self):
        out = resolve(need(phrase="PRE_TRANSITION", role="TRANSITION",
                           musical_context={"previous_chord": "A",
                                            "current_chord": "D",
                                            "next_chord": "G",
                                            "drum_context": dict(
                                                DRUMS,
                                                transition_state="PRE_TRANSITION")}))
        sol = out["musical_solution"]
        self.assertEqual(sol["bass_function"], "TRANSITION")
        self.assertEqual(sol["harmonic_behavior"]["harmonic_rhythm_policy"],
                         "SUSTAIN_ACROSS_CHANGE")
        self.assertEqual(sol["drum_relationship"], "PARTIAL_LOCK")

    def test_no_drum_fill_disguised_as_bass(self):
        out = resolve(need(phrase="PRE_TRANSITION", role="TRANSITION"))
        sol = json.dumps(out["musical_solution"]).lower()
        for banned in ("drum_fill", "snare", "hat", "cymbal", "tom"):
            self.assertNotIn(banned, sol, banned)

    # 27
    def test_landmark_preservation(self):
        out = resolve(self._need_with(
            [{"type": "transition", "bar": 3, "beat": 1,
              "importance": "REQUIRED"}],
            phrase="PRE_TRANSITION", role="TRANSITION"))
        comp = out["landmark_compliance"]
        self.assertEqual(len(comp), 1)
        self.assertTrue(comp[0]["satisfied"])
        self.assertTrue(out["gates"]["LANDMARKS_PRESERVED"])

    # 28
    def test_identity_preservation(self):
        out = resolve(need(
            phrase="PRE_TRANSITION", role="TRANSITION",
            musical_context={"previous_chord": "A", "current_chord": "D",
                             "next_chord": "G"},
            identity_requirements={
                "landmarks": [{"type": "run", "bar": 3, "beat": 3,
                               "importance": "REQUIRED"}],
                "structural_requirements": ["X"],
                "rhythmic_requirements": ["Y"],
                "required_behaviors": [{"function": "TRANSITION",
                                        "direction": "ASCENDING",
                                        "target": "NEXT_CHORD",
                                        "structural_position": "PRE_TRANSITION",
                                        "importance": "REQUIRED"}]}))
        self.assertEqual(out["status"], "READY")
        self.assertTrue(out["gates"]["IDENTITY_CONSTRAINTS_SATISFIED"])

    # 29
    def test_bass_run_direction_preserved(self):
        out = resolve(need(
            phrase="PRE_TRANSITION", role="TRANSITION",
            musical_context={"previous_chord": "A", "current_chord": "D",
                             "next_chord": "G"},
            identity_requirements={
                "landmarks": [{"type": "run", "bar": 3, "beat": 3,
                               "importance": "REQUIRED"}],
                "structural_requirements": ["X"],
                "rhythmic_requirements": ["Y"],
                "required_behaviors": [{"function": "TRANSITION",
                                        "direction": "ASCENDING",
                                        "importance": "REQUIRED"}]}))
        sol = out["musical_solution"]
        self.assertNotEqual(sol["harmonic_behavior"]["connection_strategy"],
                            "REPEAT_ROOT_RHYTHMIC")
        self.assertTrue(all(c["satisfied"] for c in out["landmark_compliance"]))

    # 30
    def test_bass_run_target_preserved_without_literal_sequence(self):
        out = resolve(need(
            phrase="PRE_TRANSITION", role="TRANSITION",
            musical_context={"previous_chord": "A", "current_chord": "D",
                             "next_chord": "G"},
            identity_requirements={
                "landmarks": [{"type": "run", "bar": 3, "beat": 3,
                               "importance": "REQUIRED"}],
                "structural_requirements": ["X"],
                "rhythmic_requirements": ["Y"],
                "required_behaviors": [{"function": "TRANSITION",
                                        "direction": "ASCENDING",
                                        "target": "NEXT_CHORD",
                                        "importance": "REQUIRED"}]}))
        targets = out["musical_solution"]["harmonic_targets"]
        self.assertTrue(any(t["role"] == "TARGET" and t["chord"] == "G"
                            for t in targets))
        # Function and direction preserved; no literal note sequence.
        blob = json.dumps(out["musical_solution"]).lower()
        for banned in ("ascending_note", "pitch_sequence", "note_number",
                       "midi", "[0,", "hz"):
            self.assertNotIn(banned, blob, banned)

    def test_ascending_run_rejected_when_nothing_moves(self):
        out = resolve(need(
            musical_context={"current_chord": "D", "next_chord": "D"},
            identity_requirements={
                "landmarks": [], "structural_requirements": ["X"],
                "rhythmic_requirements": ["Y"],
                "required_behaviors": [{"function": "TRANSITION",
                                        "direction": "ASCENDING",
                                        "importance": "REQUIRED"}]}))
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertFalse(out["gates"]["IDENTITY_CONSTRAINTS_SATISFIED"])

    # 31
    def test_contradictory_need_unresolved(self):
        out = resolve(need(
            musical_context={"density": 0.95},
            identity_requirements={
                "landmarks": [{"type": "break", "bar": 2, "beat": 1,
                               "importance": "REQUIRED"}],
                "structural_requirements": ["X"],
                "rhythmic_requirements": ["Y"],
                "required_behaviors": [{"function": "GROOVE_SUPPORT",
                                        "structural_position": "CONTINUE",
                                        "importance": "REQUIRED"}]}))
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertIsNone(out["musical_solution"])
        self.assertIn("IDENTITY_CONSTRAINTS_SATISFIED",
                      out["unresolved_reason"])
        self.assertFalse(out["gates"]["IDENTITY_CONSTRAINTS_SATISFIED"])


class NoExecutableContentTests(unittest.TestCase):
    def _all_solutions(self):
        for n in (need(), need(phrase="PRE_TRANSITION", role="TRANSITION"),
                  need(phrase="BREAK", musical_context={"energy": 0.0,
                                                       "density": 0.0}),
                  need(phrase="BREAK", musical_context={"energy": 0.0,
                                                        "density": 0.0,
                                                        "identity_requirements": {
                                                            "landmarks": [{"type": "break",
                                                                           "bar": 1,
                                                                           "beat": 1,
                                                                           "importance": "REQUIRED"}],
                                                            "structural_requirements": ["X"],
                                                            "rhythmic_requirements": ["Y"],
                                                            "required_behaviors": []}})):
            sol = resolve(n).get("musical_solution")
            if sol:
                yield json.dumps(sol).lower()

    # 32
    def test_no_concrete_midi_notes(self):
        for blob in self._all_solutions():
            for banned in ("midi", "note_number", "pitch_number", "midi_note"):
                self.assertNotIn(banned, blob)

    # 33
    def test_no_ticks(self):
        for blob in self._all_solutions():
            for banned in ("tick", "timestamp", "ms_offset", "start_time"):
                self.assertNotIn(banned, blob)

    # 34
    def test_no_renderer_dependency(self):
        """No renderer capability. Prose may mention the word 'renderer'."""
        src = (REPO / "rebuilder" / "bass_specialist.py").read_text(encoding="utf-8")
        code = src.split('"""', 2)[2]  # drop module docstring
        for banned in ("sfizz", "fluidsynth", "subprocess", "sample_path",
                       ".wav", "render_to"):
            self.assertNotIn(banned, code.lower(), banned)

    # 35
    def test_no_sfz_sample_dependency(self):
        """SFZ appears only inside the rejection vocabulary, never as capability."""
        src = (REPO / "rebuilder" / "bass_specialist.py").read_text(encoding="utf-8")
        self.assertNotIn("keyswitch", src.lower())
        # The only occurrence is the guard that rejects such data in a need.
        for line in src.splitlines():
            if "sfz" in line.lower():
                self.assertIn("banned", line, line)

    # 36
    def test_no_original_bass_template_read(self):
        src = (REPO / "rebuilder" / "bass_specialist.py").read_text(encoding="utf-8")
        code = src.split('"""', 2)[2]
        for banned in ("reference_crops", "bass_145-190", "drum_groove",
                       "drum_performance", "analysis/", "read_text", "open("):
            self.assertNotIn(banned, code, banned)

    # 37
    def test_provenance_origins_and_no_false_observed(self):
        out = resolve(need())
        for p in out["provenance"]:
            self.assertIn(p["origin"], ORIGINS)
            self.assertIn(p["epistemic"], EPISTEMIC)
        # Anything the Specialist decided is never OBSERVED.
        for p in out["provenance"]:
            if p["origin"] in ("SPECIALIST_INFERENCE", "GENERATED",
                               "ARRANGER_REQUIREMENT"):
                self.assertNotEqual(p["epistemic"], "OBSERVED")

    # 38
    def test_gates_executable(self):
        out = resolve(need())
        self.assertEqual(set(out["gates"]), set(GATES))
        for name in GATES:
            self.assertIsInstance(out["gates"][name], bool, name)
        self.assertTrue(all(out["gates"].values()))
        # Critical gates are a subset of the full gate set, never a separate set.
        self.assertTrue(set(CRITICAL_GATES) < set(GATES))
        # Bass contributes two gates the drum contract never had.
        for name in ("HARMONIC_TARGETS_VALID", "DRUM_RELATIONSHIP_VALID"):
            self.assertIn(name, GATES)

    def test_gates_are_derived_not_hardcoded(self):
        broken = need()
        broken["musical_context"]["phrase_position"] = "NOT_A_POSITION"
        out = resolve(broken)
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertFalse(out["gates"]["CONTRACT_VALID"])


class DrumBaselineRegressionTests(unittest.TestCase):
    def test_drum_pipeline_intact(self):
        """The frozen drum pipeline still resolves after adding bass."""
        reader = LibraryReader.from_disk(LIB)
        out = DrumSpecialist(DrumLib.from_reader(reader)).resolve({
            "contract_version": "PERF-NEED-0.1", "song_id": "drum-check",
            "instrument": "drums",
            "target": {"section_id": "S", "start_bar": 1, "end_bar": 4,
                       "role": "SUPPORT"},
            "musical_context": {"tempo": 120.0, "meter": "4/4",
                                "groove": "STRAIGHT", "subdivision": "EIGHTH",
                                "feel": "STRAIGHT", "energy": 0.7,
                                "density": 0.6, "phrase_position": "CONTINUE",
                                "previous_context": "OPEN",
                                "current_context": "CONTINUE",
                                "next_context": "CONTINUE"},
            "arrangement_intent": {"role": "SUPPORT", "function": ["CONTINUE"],
                                   "energy": 0.7, "density": 0.7,
                                   "interaction_requirements": [],
                                   "transition_requirements": []},
            "identity_requirements": {
                "landmarks": [],
                "structural_requirements": ["CONTINUOUS_BAR_RANGE"],
                "rhythmic_requirements": ["STABLE_BACKBEAT"],
                "required_behaviors": []},
            "library_policy": {"allow_match": True, "allow_hybrid": True},
            "similarity_policy": {"library_similarity": ["meter", "role"],
                                  "identity_similarity": ["landmark"]},
            "generation_policy": {"allow_generate": True, "seed": 7,
                                  "permitted_seed_variation": ["density"]},
        }).to_dict()
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["resolution_mode"], "MATCH")

    def test_drum_hybrid_still_available(self):
        """The M2R.11 HYBRID path is untouched by the bass work."""
        reader = LibraryReader.from_disk(LIB)
        out = DrumSpecialist(DrumLib.from_reader(reader)).resolve({
            "contract_version": "PERF-NEED-0.1", "song_id": "drum-hybrid",
            "instrument": "drums",
            "target": {"section_id": "S", "start_bar": 1, "end_bar": 4,
                       "role": "SUPPORT"},
            "musical_context": {"tempo": 120.0, "meter": "4/4",
                                "groove": "STRAIGHT", "subdivision": "EIGHTH",
                                "feel": "STRAIGHT", "energy": 0.75,
                                "density": 0.7,
                                "phrase_position": "PRE_TRANSITION",
                                "previous_context": "OPEN",
                                "current_context": "PRE_TRANSITION",
                                "next_context": "CONTINUE"},
            "arrangement_intent": {"role": "SUPPORT",
                                   "function": ["PRE_TRANSITION"],
                                   "energy": 0.75, "density": 0.7,
                                   "interaction_requirements": [],
                                   "transition_requirements": []},
            "identity_requirements": {
                "landmarks": [], "structural_requirements": ["CHORUS_LIFT"],
                "rhythmic_requirements": ["STABLE_BACKBEAT"],
                "required_behaviors": []},
            "library_policy": {"allow_match": True, "allow_hybrid": True},
            "similarity_policy": {"library_similarity": ["meter", "role"],
                                  "identity_similarity": ["landmark"]},
            "generation_policy": {"allow_generate": True, "seed": 7,
                                  "permitted_seed_variation": ["density"]},
        }).to_dict()
        self.assertEqual(out["resolution_mode"], "HYBRID")
        self.assertTrue(out["hybrid"]["material_contribution_pass"])

    def test_bass_specialist_does_not_import_drum_modules(self):
        src = (REPO / "rebuilder" / "bass_specialist.py").read_text(encoding="utf-8")
        self.assertNotIn("drum_performer", src)
        self.assertNotIn("irgc_binding", src)


class ArtifactTests(unittest.TestCase):
    def test_artifacts_exist(self):
        for key in "abcdefgh":
            self.assertTrue((M12 / f"case_{key}_intent.json").exists(), key)
            self.assertTrue((M12 / f"case_{key}_result.json").exists(), key)
        self.assertTrue((M12 / "m2r12_report.json").exists())

    def test_report_statuses(self):
        rep = json.loads((M12 / "m2r12_report.json").read_text(encoding="utf-8"))
        cases = rep["cases"]
        self.assertEqual(set(cases), set("ABCDEFGH"))
        for key in "ABCDEFG":
            self.assertEqual(cases[key]["status"], "READY", key)
            self.assertEqual(cases[key]["mode"], "GENERATE", key)
        self.assertEqual(cases["H"]["status"], "UNRESOLVED")
        self.assertEqual(cases["H"]["mode"], "GENERATE")

    def test_report_determinism(self):
        rep = json.loads((M12 / "m2r12_report.json").read_text(encoding="utf-8"))
        self.assertTrue(rep["determinism"]["same_seed_identical"])
        self.assertTrue(rep["determinism"]["different_seed_reproducible"])
        d = rep["determinism"]["different_seed_changes_only_openable"]
        for key in ("bass_function_stable", "targets_stable",
                    "landmarks_stable", "role_stable"):
            self.assertTrue(d[key], key)


if __name__ == "__main__":
    unittest.main()