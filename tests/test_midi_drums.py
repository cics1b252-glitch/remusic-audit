import copy
import json
import unittest
from pathlib import Path
from rebuilder.midi_drums import (
    MidiDrumGeneratorAdapter, GM, PPQ, HUMANIZATION_MS,
    grid_tick, tempo_meta_us, write_smf,
)
from rebuilder.arrangement import IRGC_VERSION

REPO = Path(__file__).resolve().parents[1]
M2R3 = REPO / "validation" / "m2r3"


def load(name, folder="analysis"):
    return json.loads((REPO / folder / name).read_text(encoding="utf-8"))


def make_adapter():
    eab = load("enriched_arrangement_blueprint.json")
    drum_perf = load("drum_performance.json")
    return MidiDrumGeneratorAdapter(eab, drum_perf), eab, drum_perf


def make_request(seed=42):
    return {"contract_version": IRGC_VERSION,
            "song_id": "instrumental-rebuilder-excerpt-145-190",
            "instrument": "drums", "segment": {"start_bar": 1, "end_bar": 22},
            "musical_context": {}, "arrangement": {}, "performance": {},
            "generation": {"variation": 0.2, "humanization": "new",
                           "similarity_target": "arrangement", "seed": seed}}


class MidiDrumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter, cls.eab, cls.drum_perf = make_adapter()
        cls.result = cls.adapter.generate(make_request())
        cls.notes = cls.result["performance"]["notes"]

    def test_deterministic_with_seed(self):
        again = self.adapter.generate(make_request())["performance"]["notes"]
        self.assertEqual(self.notes, again)
        other = self.adapter.generate(make_request(seed=99))["performance"]["notes"]
        skeleton = lambda ns: sorted((n["bar"], n["pos16"], n["gm"]) for n in ns)
        self.assertEqual(skeleton(self.notes), skeleton(other))
        self.assertNotEqual([(n["offset_ms"], n["velocity"]) for n in self.notes],
                            [(n["offset_ms"], n["velocity"]) for n in other])

    def test_gm_mapping(self):
        self.assertEqual((GM["kick"], GM["snare"], GM["closed_hat"], GM["crash"]), (36, 38, 42, 49))
        gm_values = {n["gm"] for n in self.notes}
        self.assertTrue(gm_values <= {36, 38, 42, 45, 47, 48, 50, 49})

    def test_tempo(self):
        self.assertAlmostEqual(self.adapter.bpm, 116.06597, places=5)
        self.assertEqual(tempo_meta_us(116.06597), 516947)
        smf = (M2R3 / "drums_candidate.mid").read_bytes()
        self.assertIn(structured_tempo_bytes(), smf)

    def test_meter_and_bars(self):
        self.assertEqual(grid_tick(2, 0) - grid_tick(1, 0), 16 * (PPQ // 4))
        bars = {n["bar"] for n in self.notes}
        self.assertTrue({b for b in range(1, 23) if b not in (4, 17)} <= bars)

    def test_pattern_mapping(self):
        bar_map = {int(b): pid for b, pid in self.drum_perf["bar_pattern_map"].items()}
        pats = {p["id"]: p for p in self.drum_perf["patterns"]}
        for bar in range(1, 23):
            pid = bar_map[bar]
            for comp, gm_key in (("kick", "kick"), ("snare", "snare")):
                for pos in pats[pid].get(comp, []):
                    if bar == 20 and comp == "snare" and pos not in (0, 4, 12):
                        continue  # tom realization, checked separately
                    self.assertTrue(any(n["bar"] == bar and n["pos16"] == pos
                                        and n["component"] in (comp, "tom")
                                        for n in self.notes),
                                    f"bar {bar} {comp}@{pos} missing")

    def test_rests(self):
        for bar in (4, 17):
            self.assertEqual([n for n in self.notes if n["bar"] == bar], [])
        b22 = [n for n in self.notes if n["bar"] == 22]
        self.assertTrue(b22)
        self.assertTrue(all("variant" in n["source"] for n in b22))

    def test_fills(self):
        comp = self.result["compliance"]
        self.assertIn(comp["fills_preserved"], ("2/2",))
        toms = [n for n in self.notes if n["bar"] == 20 and n["gm"] in (45, 47, 48, 50)]
        self.assertGreater(len(toms), 0)

    def test_landmarks(self):
        comp = self.result["compliance"]["landmarks"]
        self.assertEqual(len(comp), 7)
        self.assertTrue(all(comp.values()))
        crashes = {(n["bar"], n["pos16"]) for n in self.notes if n["gm"] == 49}
        self.assertTrue({(3, 0), (8, 0), (21, 0)} <= crashes)

    def test_velocity(self):
        for n in self.notes:
            self.assertGreaterEqual(n["velocity"], 1)
            self.assertLessEqual(n["velocity"], 127)
        backbeat = [n["velocity"] for n in self.notes
                    if n["component"] == "snare" and n["pos16"] in (4, 12)]
        self.assertGreater(sum(backbeat) / len(backbeat), 60)

    def test_humanization_bounded_and_new(self):
        self.assertTrue(all(abs(n["offset_ms"]) <= HUMANIZATION_MS + 1e-9 for n in self.notes))
        recorded = {(e["bar"], e["pos16"]): e["deviation_ms"]
                    for e in self.drum_perf["detected_events"]}
        pairs = [(n["offset_ms"], recorded[(n["bar"], n["pos16"])]) for n in self.notes
                 if (n["bar"], n["pos16"]) in recorded and n["source"] == "pattern"]
        self.assertGreater(len(pairs), 50)
        self.assertFalse(all(a == b for a, b in pairs),
                         "offsets appear copied from the recording")

    def test_events_json(self):
        doc = json.loads((M2R3 / "drums_candidate.events.json").read_text(encoding="utf-8"))
        self.assertIn("request", doc)
        self.assertIn("notes", doc)
        self.assertIn("compliance", doc)
        self.assertEqual(len(doc["notes"]), len(self.notes))
        self.assertEqual(doc["request"]["generation"]["seed"], 42)

    def test_irgc_compliance(self):
        self.assertEqual(self.adapter.validate_request(make_request()), [])
        self.assertEqual(self.adapter.validate_result(self.result), [])
        bad = make_request()
        bad["instrument"] = "bass"
        self.assertTrue(self.adapter.validate_request(bad))

    def test_eab_preservation(self):
        before = copy.deepcopy(self.adapter.eab)
        self.adapter.generate(make_request())
        self.assertEqual(self.adapter.eab, before)
        on_disk = load("enriched_arrangement_blueprint.json")
        self.assertEqual(len(on_disk["harmony"]), 22)
        self.assertEqual(on_disk["readiness"]["generation_ready"], False)


def structured_tempo_bytes():
    import struct
    return struct.pack(">I", tempo_meta_us(116.06597))[1:]


if __name__ == "__main__":
    unittest.main()
