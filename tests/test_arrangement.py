import copy
import json
import unittest
from pathlib import Path
from rebuilder.arrangement import (
    EAB_VERSION, IRGC_VERSION, UNKNOWN, UNSPECIFIED,
    validate_eab, compute_readiness,
    validate_generation_request, validate_generation_result,
    GeneratorAdapter, DrumGeneratorAdapter, BassGeneratorAdapter,
    GuitarGeneratorAdapter, PianoGeneratorAdapter,
)

REPO = Path(__file__).resolve().parents[1]


def load_eab():
    return json.loads((REPO / "analysis" / "enriched_arrangement_blueprint.json").read_text(encoding="utf-8"))


def sample_request():
    return {"contract_version": IRGC_VERSION, "song_id": "s",
            "instrument": "drums", "segment": {"start_bar": 1, "end_bar": 2},
            "musical_context": {}, "arrangement": {}, "performance": {},
            "generation": {"variation": 0.3, "humanization": 0.5,
                           "similarity_target": "arrangement", "seed": 7}}


def sample_result():
    return {"contract_version": IRGC_VERSION, "status": "ok",
            "instrument": "drums",
            "audio": {"kind": "events", "uri": "x.json"},
            "performance": {}, "generator": {"name": "future", "version": "0"},
            "compliance": {"tempo": True, "meter": True, "harmony": True,
                           "structure": True, "groove": True, "landmarks": True}}


class ArrangementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eab = load_eab()

    def test_version(self):
        self.assertEqual(self.eab["blueprint_version"], EAB_VERSION)

    def test_eab_valid(self):
        self.assertEqual(validate_eab(self.eab), [])

    def test_bad_version_rejected(self):
        bad = copy.deepcopy(self.eab)
        bad["blueprint_version"] = "EAB-9.9"
        self.assertTrue(validate_eab(bad))

    def test_harmonic_timeline_bars_beats(self):
        bars = [ev["bar"] for ev in self.eab["harmony"]]
        self.assertEqual(bars, list(range(1, 23)))
        for ev in self.eab["harmony"]:
            self.assertGreaterEqual(ev["beat"], 1)
            self.assertGreater(ev["duration_beats"], 0)
            self.assertLessEqual(ev["duration_beats"], 4.0)

    def test_harmonic_coverage_seconds(self):
        total = sum(ev["end_sec"] - ev["start_sec"] for ev in self.eab["harmony"])
        self.assertAlmostEqual(total, 45.0, places=3)
        self.assertEqual(self.eab["harmony"][0]["start_sec"], 145.0)
        self.assertEqual(self.eab["harmony"][-1]["end_sec"], 190.0)

    def test_provenance_and_evidence(self):
        for ev in self.eab["harmony"]:
            self.assertIn(ev["evidence"], ("OBSERVED", "INFERRED", "UNCERTAIN"))
            self.assertTrue(ev["provenance"])
            self.assertIn("M1.2", ev["provenance"])

    def test_sections_no_invalid_overlap(self):
        secs = self.eab["structure"]
        self.assertGreater(len(secs), 0)
        for a, b in zip(secs, secs[1:]):
            self.assertGreater(b["start_bar"], a["end_bar"])
        bad = copy.deepcopy(self.eab)
        bad["structure"][1]["start_bar"] = bad["structure"][0]["start_bar"]
        self.assertTrue(validate_eab(bad))

    def test_structure_honest_unknown(self):
        self.assertTrue(all(s["type"] == "unknown" for s in self.eab["structure"]))

    def test_groove_measured_in_drums_stage(self):
        groove = self.eab["groove"]
        self.assertEqual(groove["feel"], "straight")
        self.assertGreaterEqual(groove["confidence"], 0.5)
        self.assertIn("drum", groove["provenance"])

    def test_only_drums_filled_others_unknown(self):
        for inst, perf in self.eab["instruments"].items():
            self.assertIn(inst, ("drums", "bass", "guitar", "piano"))
            musical = [v for k, v in perf.items()
                       if k not in ("confidence", "provenance")]
            if inst == "drums":
                self.assertTrue(any(v not in (UNKNOWN, UNSPECIFIED) for v in musical),
                                "drums contract still empty after M2R.2")
            else:
                self.assertTrue(all(v in (UNKNOWN, UNSPECIFIED) for v in musical),
                                f"{inst} invents parameters")
                self.assertTrue(perf["provenance"])

    def test_landmarks_drum_only_and_ready(self):
        self.assertGreater(len(self.eab["landmarks"]), 0)
        self.assertTrue(all(lm["instrument"] == "drums"
                            for lm in self.eab["landmarks"]))
        self.assertTrue(self.eab["readiness"]["landmarks_ready"])

    def test_generation_request_contract(self):
        self.assertEqual(validate_generation_request(sample_request()), [])
        bad = sample_request()
        del bad["generation"]
        self.assertTrue(validate_generation_request(bad))
        bad2 = sample_request()
        bad2["instrument"] = "violin"
        self.assertTrue(validate_generation_request(bad2))

    def test_generation_result_contract(self):
        self.assertEqual(validate_generation_result(sample_result()), [])
        bad = sample_result()
        bad["audio"] = {"kind": "mp3"}
        self.assertTrue(validate_generation_result(bad))

    def test_adapters_abstract(self):
        for cls_ in (GeneratorAdapter, DrumGeneratorAdapter,
                     BassGeneratorAdapter, GuitarGeneratorAdapter,
                     PianoGeneratorAdapter):
            with self.assertRaises(TypeError):
                cls_()
        self.assertEqual(DrumGeneratorAdapter.instrument, "drums")
        self.assertEqual(PianoGeneratorAdapter.instrument, "piano")

        class Concrete(DrumGeneratorAdapter):
            def validate_request(self, request):
                return validate_generation_request(request)

            def generate(self, request):
                raise NotImplementedError("no real generator in M2R.1")

            def validate_result(self, result):
                return validate_generation_result(result)

        adapter = Concrete()
        self.assertEqual(adapter.validate_request(sample_request()), [])
        with self.assertRaises(NotImplementedError):
            adapter.generate(sample_request())

    def test_readiness_per_domain(self):
        ready = self.eab["readiness"]
        self.assertTrue(ready["harmony_ready"])
        self.assertTrue(ready["groove_ready"])
        self.assertTrue(ready["drums_ready"])
        self.assertTrue(ready["landmarks_ready"])
        for domain in ("structure_ready", "bass_ready", "guitar_ready",
                       "piano_ready", "generation_ready"):
            self.assertFalse(ready[domain], domain)
        self.assertEqual(ready, compute_readiness(self.eab))

    def test_generation_not_implied_by_harmony(self):
        only_harmony = copy.deepcopy(self.eab)
        self.assertFalse(compute_readiness(only_harmony)["generation_ready"])
        full = copy.deepcopy(self.eab)
        full["structure"][0]["type"] = "verse"
        full["groove"]["feel"] = "straight"
        for perf in full["instruments"].values():
            for k in perf:
                if k not in ("confidence", "provenance"):
                    perf[k] = "measured"
            perf["confidence"] = 0.8
        full["landmarks"] = [{"type": "drum_fill", "bar": 5, "beat": 1,
                              "instrument": "drums", "function": "transition",
                              "importance": "high", "confidence": 0.8,
                              "provenance": "synthetic",
                              "must_resemble_reference": True}]
        self.assertTrue(compute_readiness(full)["generation_ready"])

    def test_m1_2_migration_fidelity(self):
        m1_2 = json.loads((REPO / "analysis" / "timed_chord_events.json").read_text(encoding="utf-8"))
        self.assertEqual(len(self.eab["harmony"]), len(m1_2["events"]))
        for new, old in zip(self.eab["harmony"], m1_2["events"]):
            self.assertEqual(new["chord"], old["chord"])
            self.assertEqual(new["evidence"], old["evidence_type"])
            self.assertEqual(new["confidence"], old["confidence"])
            self.assertEqual(new["alternatives"], [old["alternative"]])
            self.assertEqual((new["start_sec"], new["end_sec"]),
                             (old["start_sec"], old["end_sec"]))

    def test_m1_1_m1_2_evidence_intact(self):
        bp = json.loads((REPO / "music_blueprint.json").read_text(encoding="utf-8"))
        self.assertEqual(len(bp["measured"]["chord_observations"]), 45)
        self.assertEqual(len(bp["timed_chord_events"]), 22)
        self.assertEqual(bp["supplied_hypothesis"]["proposed_bpm"], 116.06597)


if __name__ == "__main__":
    unittest.main()
