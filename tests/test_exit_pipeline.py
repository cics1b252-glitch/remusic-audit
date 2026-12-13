"""M2R.9.1 downstream regressions.

Covers the parts of the exit contract that only appear once the pipeline runs:
the Performer accepting a valid EXIT intent, the two TRANSLATED renderer
mappings actually rendering, the transport offset staying uniform, and the
canonical repository path guard.
"""
import json
import subprocess
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from rebuilder.drum_specialist import (
    DrumSpecialist, PerformanceLibrary, NEED_CONTRACT_VERSION,
)
from rebuilder.drum_performer import realize, VOICES
from rebuilder.irgc_binding import (
    bind, mapping_table, resolve_voice, transport_offset, VOICE_MAP, PPQ,
    BindingUnresolved,
)
from rebuilder.midi_drums import write_smf

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parents[1]
M9 = REPO / "validation" / "m2r9"
M91 = REPO / "validation" / "m2r9_1"
SFIZZ = Path(r"D:\Instrumental-Rebuilder-Env\tools\sfizz\bin\Release\sfizz_render.exe")
SFZ = (Path(r"D:\Instrumental-Rebuilder-Env\instruments\AVL\RedZeppelin")
       / "RED_ZEPPELIN_2023_repack" / "Red_Zeppelin_2023_repack.sfz")
# The workspace UNC where this project was developed. It is ENVIRONMENT
# SPECIFIC, not a repository requirement: a clone may legitimately live
# anywhere. It is kept only for the one test that asserts the local workspace
# still resolves, and no repository-portability check may depend on it.
DEV_WORKSPACE_UNC = (r"\\DESKTOP-8243JCK\Users\Kelly Cordeiro\Documents"
                     r"\Projetos\Aplicativos\Instrumental-Rebuilder")

# Markers that identify a directory as the Instrumental Rebuilder repository.
# Portability is proven by these, not by a fixed location.
REPO_MARKERS = (
    "rebuilder/__init__.py",
    "rebuilder/bass_performer.py",
    "rebuilder/drum_performer.py",
    "rebuilder/irgc_binding.py",
    "rebuilder/pitched_renderer_adapter.py",
    "analysis/timed_chord_events.json",
    "music_blueprint.json",
    "validation/m2r15/m2r15_report.json",
    "validation/m2r16/m2r16_report.json",
    "library/registry.json",
    "requirements.txt",
    "docs/EAB_IRGC_V0_1.md",
)


def exit_need(**over):
    need = {
        "contract_version": NEED_CONTRACT_VERSION,
        "song_id": "m2r9.1-e2e",
        "instrument": "drums",
        "target": {"section_id": "EXIT_BAR", "start_bar": 8, "end_bar": 8,
                   "role": "SUPPORT"},
        "musical_context": {"tempo": 120.0, "meter": "4/4", "groove": "STRAIGHT",
                            "subdivision": "EIGHTH", "feel": "STRAIGHT",
                            "energy": 0.7, "density": 0.55,
                            "phrase_position": "EXIT",
                            "previous_context": "RESOLVE",
                            "current_context": "EXIT", "next_context": "END"},
        "arrangement_intent": {"role": "SUPPORT", "function": ["EXIT"],
                               "energy": 0.7, "density": 0.7,
                               "interaction_requirements": ["SPACE_FOR_VOCAL"],
                               "transition_requirements": ["SECTION_TRANSITION"]},
        "identity_requirements": {"landmarks": [],
                                  "structural_requirements": ["CONTINUOUS_BAR_RANGE"],
                                  "rhythmic_requirements": ["STABLE_BACKBEAT"],
                                  "required_behaviors": ["EXIT"]},
        "library_policy": {"allow_match": True, "allow_hybrid": True},
        "similarity_policy": {"library_similarity": ["meter", "role"],
                              "identity_similarity": ["landmark", "function"]},
        "generation_policy": {"allow_generate": True, "seed": 7,
                              "permitted_seed_variation": ["accent", "ghost"]},
    }
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(need.get(k), dict):
            need[k].update(v)
        else:
            need[k] = v
    return need


def perf_events(events, segment=None):
    return {"contract_version": "PERF-EVENTS-0.1", "status": "READY",
            "events": events, "event_count": len(events),
            "landmark_trace": [], "validation": {"issues": [], "gates": {}}}


def synth_event(voice, bar=1, pos=0, vel=90, micro=0.0):
    return {"instrument": "drums", "voice": voice, "bar": bar, "beat": pos // 4 + 1,
            "subdivision_position": pos, "duration_beats": 0.25, "velocity": vel,
            "microtiming_ms": micro, "articulation": "STANDARD",
            "limb": {"KICK": "LEFT_FOOT", "HAT_CLOSED": "RIGHT_FOOT",
                     "HAT_OPEN": "RIGHT_FOOT", "TOM_HIGH": "RIGHT_HAND",
                     "SNARE": "LEFT_HAND"}.get(voice, "LEFT_HAND"),
            "source_intent": "synthetic renderer-mapping coverage",
            "landmark": None, "provenance": [
                {"stage": "MUSICAL_DECISION", "origin": "SPECIALIST_INFERENCE",
                 "epistemic": "INFERRED", "detail": "synthetic coverage case"}]}


class PerformerAcceptsExit(unittest.TestCase):
    # 15
    def test_performer_accepts_valid_exit_intent(self):
        intent = DrumSpecialist(PerformanceLibrary()).resolve(exit_need()).to_dict()
        self.assertEqual(intent["status"], "READY")
        intent["musical_solution"]["_bar_range"] = [8, 8]
        res = realize(intent, seed=7)
        self.assertEqual(res["contract_version"], "PERF-EVENTS-0.1")
        self.assertIn(res["status"], ("READY", "PARTIAL"))
        self.assertGreater(res["event_count"], 0)
        self.assertTrue(all(e["bar"] == 8 for e in res["events"]))

    def test_performer_has_no_exit_special_case(self):
        """The Performer must not branch on the EXIT phrase position.

        `exit_` / `EXPLICIT_EXIT` are pre-existing M2R.8 articulation handling
        for the instrument_exit landmark and are unrelated to the phrase
        position; what must not exist is a branch on the phrase itself.
        """
        src = (REPO / "rebuilder" / "drum_performer.py").read_text(encoding="utf-8")
        self.assertNotIn('== "EXIT"', src)
        self.assertNotIn("phrase_position", src)
        self.assertNotIn("PHRASE_POSITIONS", src)
        # The only exit handling reads transition_behavior, never the phrase.
        self.assertEqual(src.count("transition_behavior"), 2)

    def test_exit_lands_in_segment_and_gates_pass(self):
        intent = DrumSpecialist(PerformanceLibrary()).resolve(exit_need()).to_dict()
        intent["musical_solution"]["_bar_range"] = [8, 8]
        res = realize(intent, seed=7)
        self.assertTrue(res["validation"]["gates"]["EVENTS_WITHIN_SEGMENT"])
        self.assertTrue(res["validation"]["gates"]["PHYSICAL_FEASIBILITY_VALID"])


class TranslatedMappingRender(unittest.TestCase):
    # 16 / 17
    def test_translated_mappings_are_declared(self):
        table = {r["requested_voice"]: r for r in mapping_table()}
        self.assertEqual(table["HAT_OPEN"]["mapping_class"], "TRANSLATED")
        self.assertEqual(table["TOM_HIGH"]["mapping_class"], "TRANSLATED")
        self.assertNotEqual(table["HAT_OPEN"]["resolved_target"],
                            table["TOM_HIGH"]["resolved_target"])
        for voice in ("HAT_OPEN", "TOM_HIGH"):
            self.assertTrue(table[voice]["reason"])
            self.assertEqual(len(VOICE_MAP[voice]), 3)

    def test_translated_mapping_renders_audio(self):
        """Technical coverage only: TRANSLATED keys must be renderable."""
        self.assertTrue(SFIZZ.exists() and SFZ.exists())
        M91.mkdir(parents=True, exist_ok=True)
        out = M91 / "translated_mapping_render.wav"
        events = [synth_event("HAT_OPEN", 1, 0, 100),
                  synth_event("HAT_OPEN", 1, 4, 70),
                  synth_event("TOM_HIGH", 1, 8, 95),
                  synth_event("TOM_HIGH", 1, 12, 88)]
        bound = bind(perf_events(events), song_id="m2r9.1-translated",
                     segment={"start_bar": 1, "end_bar": 1},
                     musical_context={"tempo": 120.0, "meter": "4/4"},
                     arrangement={"role": "SUPPORT"},
                     tempo_bpm=120.0, output_gain_db=0.0)
        req = bound["request"]
        req["performance"]["tempo_bpm"] = 120.0
        off = transport_offset(bound["renderer_events"])
        mid = out.with_suffix(".mid")
        mid.write_bytes(write_smf(
            [(e["tick"] + off, e["renderer_key"], e["velocity"], e["duration_ticks"])
             for e in bound["renderer_events"]], 120.0, []))
        proc = subprocess.run(
            [str(SFIZZ), "--sfz", str(SFZ), "--midi", str(mid),
             "--wav", str(out), "-s", "44100"],
            capture_output=True, text=True, timeout=900)
        mid.unlink(missing_ok=True)
        self.assertEqual(proc.returncode, 0, proc.stderr[:300])
        self.assertTrue(out.exists())
        y, sr = sf.read(out, dtype="float32", always_2d=True)
        self.assertEqual(sr, 44100)
        self.assertEqual(y.shape[1], 2)
        self.assertTrue(np.isfinite(y).all())
        self.assertGreater(float(np.max(np.abs(y))), 0.0,
                           "TRANSLATED voices must produce audible audio")

    def test_translated_and_direct_voices_coexist(self):
        direct = resolve_voice("HAT_CLOSED")[0]
        translated = resolve_voice("HAT_OPEN")[0]
        self.assertNotEqual(direct, translated)
        b = bind(perf_events([synth_event("HAT_CLOSED"), synth_event("HAT_OPEN")]),
                 song_id="m2r9.1-mixed", segment={"start_bar": 1, "end_bar": 1},
                 musical_context={"tempo": 120.0, "meter": "4/4"},
                 arrangement={"role": "SUPPORT"}, tempo_bpm=120.0,
                 output_gain_db=0.0)
        classes = [e["mapping_class"] for e in b["renderer_events"]]
        self.assertEqual(sorted(classes), ["DIRECT", "TRANSLATED"])
        self.assertTrue(b["audit"]["count_matches"])


class TransportOffsetRegression(unittest.TestCase):
    # 18 / 19
    def test_transport_offset_preserves_relative_timing(self):
        events = [synth_event("KICK", 1, 0, 90, micro=-9.0),
                  synth_event("SNARE", 1, 4, 96, micro=2.0),
                  synth_event("HAT_CLOSED", 1, 8, 64, micro=-6.5)]
        b = bind(perf_events(events), song_id="m2r9.1-offset",
                 segment={"start_bar": 1, "end_bar": 1},
                 musical_context={"tempo": 120.0, "meter": "4/4"},
                 arrangement={"role": "SUPPORT"}, tempo_bpm=120.0,
                 output_gain_db=0.0)
        ticks = [e["tick"] for e in b["renderer_events"]]
        self.assertTrue(any(t < 0 for t in ticks),
                        "case must exercise negative microtiming")
        off = transport_offset(b["renderer_events"])
        self.assertEqual(off, -min(ticks))
        pre = [ticks[i + 1] - ticks[i] for i in range(len(ticks) - 1)]
        post = [(ticks[i + 1] + off) - (ticks[i] + off) for i in range(len(ticks) - 1)]
        self.assertEqual(pre, post)
        self.assertTrue(min(t + off for t in ticks) >= 0)

    def test_no_per_event_clamp(self):
        """Every event keeps its own signed microtiming: no clamping to zero."""
        events = [synth_event("KICK", 1, 0, 90, micro=-9.0),
                  synth_event("SNARE", 1, 0, 96, micro=-12.0),
                  synth_event("HAT_CLOSED", 1, 2, 64, micro=-1.5)]
        b = bind(perf_events(events), song_id="m2r9.1-clamp",
                 segment={"start_bar": 1, "end_bar": 1},
                 musical_context={"tempo": 120.0, "meter": "4/4"},
                 arrangement={"role": "SUPPORT"}, tempo_bpm=120.0,
                 output_gain_db=0.0)
        for r, e in zip(b["renderer_events"], events):
            base = ((e["bar"] - 1) * 16 + e["subdivision_position"]) * (PPQ // 4)
            expected = base + round(e["microtiming_ms"] / 1000.0 * 120.0 / 60.0 * PPQ)
            self.assertEqual(r["tick"], expected, e["voice"])
        self.assertTrue(all(r["tick"] < base for r, base in zip(
            b["renderer_events"],
            [((e["bar"] - 1) * 16 + e["subdivision_position"]) * (PPQ // 4)
             for e in events])), "all three are early; none may be clamped")

    def test_adapter_source_has_no_zero_clamp(self):
        src = (REPO / "rebuilder" / "irgc_binding.py").read_text(encoding="utf-8")
        self.assertNotIn("max(0, tick", src)
        self.assertNotIn("tick = max(0", src)

    def test_transport_offset_zero_when_no_negative_event(self):
        events = [synth_event("KICK", 1, 0, 90, micro=0.0),
                  synth_event("SNARE", 1, 4, 96, micro=1.0)]
        b = bind(perf_events(events), song_id="m2r9.1-offset0",
                 segment={"start_bar": 1, "end_bar": 1},
                 musical_context={"tempo": 120.0, "meter": "4/4"},
                 arrangement={"role": "SUPPORT"}, tempo_bpm=120.0,
                 output_gain_db=0.0)
        self.assertEqual(transport_offset(b["renderer_events"]), 0)


class EndToEndArtifacts(unittest.TestCase):
    def test_artifacts_exist(self):
        for name in ("end_to_end_performance_need.json",
                     "end_to_end_performance_intent.json",
                     "end_to_end_events.json", "end_to_end_binding.json",
                     "m2r9_1_report.json"):
            self.assertTrue((M91 / name).exists(), name)
        # The two renders are generated artifacts, deliberately not distributed.
        # They are gated separately so the versioned metadata above is still
        # checked in a clone where the audio is absent.
        for name in ("end_to_end_render.wav", "translated_mapping_render.wav"):
            ext.require_external(f"validation/m2r9_1/{name}")

    def test_exit_traversed_full_pipeline(self):
        rep = json.loads((M91 / "m2r9_1_report.json").read_text(encoding="utf-8"))
        cmp_ = rep["exit_comparison"]
        self.assertEqual(cmp_["M2R9_ORIGINAL_EXIT_STATUS"], "UNRESOLVED")
        self.assertEqual(cmp_["M2R9_1_EXIT_STATUS"], "READY")
        self.assertTrue(cmp_["M2R9_1_EXIT_TRAVERSED_PIPELINE"])
        self.assertTrue(cmp_["M2R9_1_EXIT_INSTRUMENT_FEASIBLE"])
        self.assertGreater(cmp_["M2R9_1_EXIT_EVENTS"], 0)

    def test_end_to_end_counts_conserved(self):
        rep = json.loads((M91 / "m2r9_1_report.json").read_text(encoding="utf-8"))
        e2e = rep["end_to_end"]
        self.assertEqual(e2e["status"], "ok")
        self.assertEqual(e2e["performance_event_count"],
                         e2e["renderer_event_count"])
        self.assertTrue(e2e["count_matches"])
        self.assertEqual(e2e["performance_intent_count"],
                         e2e["performance_need_count"])
        src = json.loads((M91 / "end_to_end_events.json").read_text("utf-8"))
        self.assertEqual(len(src["events"]), e2e["performance_event_count"])

    def test_break_still_silent_and_exit_is_not_break(self):
        rep = json.loads((M91 / "m2r9_1_report.json").read_text(encoding="utf-8"))
        by_phrase = {t["phrase"]: t for t in rep["end_to_end"]["trace"]}
        self.assertEqual(by_phrase["BREAK"]["events"], 0)
        self.assertEqual(by_phrase["BREAK"]["role"], "SILENT / REDUCED")
        self.assertEqual(by_phrase["EXIT"]["role"], "SUPPORT")
        self.assertGreater(by_phrase["EXIT"]["events"], 0)
        self.assertEqual(by_phrase["EXIT"]["ghost_behavior"], "NONE")

    def test_render_audio_is_valid(self):
        ext.require_external("validation/m2r9_1/end_to_end_render.wav")
        y, sr = sf.read(M91 / "end_to_end_render.wav", dtype="float32", always_2d=True)
        self.assertEqual(sr, 44100)
        self.assertEqual(y.shape[1], 2)
        self.assertTrue(np.isfinite(y).all())
        self.assertGreater(float(np.max(np.abs(y))), 0.0)

    def test_original_m2r9_artifacts_untouched(self):
        ext.require_external("validation/m2r9/case_a_render.wav")
        rep = json.loads((M9 / "m2r9_report.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["end_to_end"]["performance_intent_count"], 7)
        self.assertEqual(rep["end_to_end"]["performance_event_count"], 53)
        self.assertEqual(len(rep["end_to_end"]["unresolved_contexts"]), 1)
        self.assertEqual(rep["end_to_end"]["exit_finding"]["status"],
                         "PRE_EXISTING_DEFECT_IN_M2R7")


class CanonicalRepoGuard(unittest.TestCase):
    """The repository must resolve to itself, wherever it is checked out.

    The previous version of this class asserted that REPO is literally the
    development UNC. That made a clean clone fail on any other machine for a
    reason that has nothing to do with the repository's correctness: it is a
    property of where it was cloned, not of what it contains. The guards below
    keep the legitimate intent, that operations resolve against the real
    checkout of this project and cannot silently point at another workspace,
    and express it with markers instead of a location.
    """

    # 20
    def test_development_workspace_constant_is_unambiguous(self):
        # Still checked, because the constant stays in the file, but it is no
        # longer a requirement on any checkout: this asserts the recorded path
        # is well formed and not the truncated form that once silently pointed
        # at a non-existent directory.
        self.assertTrue(DEV_WORKSPACE_UNC.startswith("\\\\DESKTOP-8243JCK\\"))
        self.assertIn(r"\Users\Kelly Cordeiro\Documents\Projetos\Aplicativos",
                      DEV_WORKSPACE_UNC)
        self.assertTrue(DEV_WORKSPACE_UNC.endswith("Instrumental-Rebuilder"))
        self.assertNotIn(r"\Projetos\Instrumental-Rebuilder", DEV_WORKSPACE_UNC)
        self.assertFalse(
            Path(r"\\DESKTOP-8243JCK\Users\Kelly Cordeiro\Documents\Projetos"
                 r"\Instrumental-Rebuilder").exists(),
            "truncated UNC must not resolve")

    def test_repository_resolves_to_a_real_instrumental_rebuilder(self):
        self.assertTrue(REPO.is_dir())
        # Identified by content, not by location.
        for marker in REPO_MARKERS:
            self.assertTrue((REPO / marker).exists(),
                            f"repository marker missing: {marker}")

    def test_repository_paths_used_here_belong_to_this_repository(self):
        # The point the old equality assertion was trying to make: nothing
        # resolves into a neighbouring project. Every path this module uses is
        # checked against the resolved root instead of against a literal.
        for p in (REPO / "rebuilder" / "__init__.py", REPO / "validation" / "m2r9",
                  REPO / "analysis" / "timed_chord_events.json",
                  REPO / "music_blueprint.json"):
            self.assertTrue(p.exists(), str(p))
            self.assertTrue(str(p.resolve()).startswith(str(REPO.resolve())),
                            f"{p} escapes the resolved repository root")

    def test_repository_root_is_derived_from_this_file_not_a_constant(self):
        # The root must come from the location of this test file, so moving or
        # cloning the repository cannot leave it pointing somewhere else. The
        # directory name is deliberately not asserted: a clone may be called
        # anything, and its name is not a property of the project.
        self.assertEqual(REPO, Path(__file__).resolve().parents[1])
        self.assertTrue((REPO / ".gitattributes").exists())
        self.assertTrue((REPO / "tests" / "external_assets.py").exists())

    def test_every_translated_voice_still_supported(self):
        for voice in VOICES:
            target, cls, reason = resolve_voice(voice)
            self.assertIsInstance(target, int)
            self.assertIn(cls, ("DIRECT", "TRANSLATED"))
            self.assertTrue(reason)
        with self.assertRaises(BindingUnresolved):
            resolve_voice("SITAR")


if __name__ == "__main__":
    unittest.main()