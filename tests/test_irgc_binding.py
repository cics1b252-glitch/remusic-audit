import json
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from rebuilder.irgc_binding import (
    bind, mapping_table, resolve_voice, validate_events, ms_to_ticks,
    transport_offset, VOICE_MAP, ADAPTER_VERSION, BindingUnresolved, DEFAULT_SFIZZ,
)
from rebuilder.drum_performer import VOICES

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parents[1]
M8 = REPO / "validation" / "m2r8"
M9 = REPO / "validation" / "m2r9"
GUARDS = {
    "validation/m2r3b/drums_abstracted.mid":
        "B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7",
    "analysis/drum_groove_abstraction.json":
        "1DE206E36BE45E401C1849F3B4B444A6B89BA36F7F7E1156471E7D25741349B7",
    "analysis/enriched_arrangement_blueprint.json":
        "EB36F4038A2E7202FD35881DF27698B21C0FD19502E31C44C498918A20CD6C5F",
    "validation/m2r4c/avl_black_pearl.wav":
        "CB5B58199397AE0A61BF0610229A0D37493479073C979E803F2454FB056D67B6",
    "validation/m2r5/drums_naturalized.mid":
        "886FCAF7D725E87ED3E5D8A426F3706B7610C792046852936F214FE507235995",
    "validation/m2r6/blind_key.json":
        "9328F36E83AA09145C54AAF01B723E2EEB79FF1075C95497644167C34E6A920E",
    "validation/m2r6/black_pearl_A.wav":
        "B4D04BED37A5B688011B52AF43CC1D7D0A01A8A61B66D3DCFAA52BF7E4225BEB",
    "validation/m2r6/red_zeppelin_B.wav":
        "141B246EA03C074D6B7A0E430CF6499B8FC7204C24D4AA4C329BB91790D6507A",
    "rebuilder/renderer_mapping.py":
        "CCC68296B65A383ED37CEAE9163269A20093A63A98EF82C5229F757CBBCC7825",
    # Updated by M2R.11 (HYBRID). The M2R.10 hash was
    # DCF8E4B8E019846CAA124DA27637AC7B265431EFB4971C83B901E5957C906647; M2R.11
    # added the HYBRID path, partial-compatibility classification and the
    # HybridResolutionPlan. tests/test_hybrid.py pins MATCH/GENERATE across it.
    "rebuilder/drum_specialist.py":
        "BFDD83E67091720B16678BB2ED4EF85EEC19E78213E2CA44567AED66B54A08A7",
    "rebuilder/drum_performer.py":
        "FA4945AC551EA3B8DB215AAF6425635ABC4D2A3282E5DF538E16584B852B204E",
}


def payload(case):
    name = "case_e_result.json" if case == "case_e" else f"{case}_events.json"
    return json.loads((M8 / name).read_text(encoding="utf-8"))


def bound(case, bars):
    return bind(payload(case), song_id=f"t-{case}",
                segment={"start_bar": bars[0], "end_bar": bars[1]},
                musical_context={"tempo": 120.0, "meter": "4/4"},
                arrangement={"role": "SUPPORT"}, tempo_bpm=120.0,
                output_gain_db=4.69)


class BindingTests(unittest.TestCase):
    # 1
    def test_valid_perf_events(self):
        self.assertEqual(validate_events(payload("case_a")), [])

    def bound_from(self, bad):
        return bind(bad, song_id="x", segment={"start_bar": 1, "end_bar": 2},
                    musical_context={}, arrangement={}, tempo_bpm=120.0,
                    output_gain_db=4.69)

    # 2
    def test_malformed_events(self):
        for bad in ({"nope": 1},
                    dict(payload("case_a"), contract_version="WRONG"),
                    dict(payload("case_a"), event_count=999)):
            self.assertTrue(validate_events(bad))
            with self.assertRaises(BindingUnresolved):
                self.bound_from(bad)

    # 3 / 4
    def test_irgc_binding_and_request_validity(self):
        b = bound("case_a", (1, 4))
        req = b["request"]
        self.assertEqual(req["contract_version"], "IRGC-0.1")
        self.assertEqual(req["instrument"], "drums")
        self.assertEqual(req["performance"]["source_contract"], "PERF-EVENTS-0.1")
        self.assertEqual(req["performance"]["adapter_version"], ADAPTER_VERSION)
        self.assertEqual(req["generation"]["humanization"], "NONE_IN_ADAPTER")

    # 5 / 6 / 7
    def test_mapping_direct_and_translated(self):
        table = {r["requested_voice"]: r for r in mapping_table()}
        for voice in ("KICK", "SNARE", "HAT_CLOSED", "CRASH", "RIDE",
                      "TOM_LOW", "TOM_MID"):
            self.assertEqual(table[voice]["mapping_class"], "DIRECT", voice)
        self.assertEqual(table["HAT_OPEN"]["mapping_class"], "TRANSLATED")
        self.assertEqual(table["TOM_HIGH"]["mapping_class"], "TRANSLATED")
        self.assertTrue(table["TOM_HIGH"]["reason"])

    # 8
    def test_unsupported_voice_unresolved(self):
        with self.assertRaises(BindingUnresolved):
            resolve_voice("SITAR")
        rows = {r["requested_voice"]: r for r in mapping_table(["SITAR"])}
        self.assertEqual(rows["SITAR"]["mapping_class"], "UNSUPPORTED")
        self.assertIsNone(rows["SITAR"]["resolved_target"])

    # 9
    def test_no_silent_event_drop(self):
        for case, bars in (("case_a", (1, 4)), ("case_b", (9, 10)),
                           ("case_c", (13, 13)), ("case_d", (1, 1)),
                           ("case_e", (20, 20))):
            b = bound(case, bars)
            self.assertTrue(b["audit"]["count_matches"], case)
            self.assertEqual(b["audit"]["performance_event_count"],
                             b["audit"]["renderer_event_count"], case)

    # 10 / 11
    def test_velocity_preserved_and_order(self):
        b = bound("case_d", (1, 1))
        self.assertTrue(b["audit"]["velocity_preserved"])
        self.assertTrue(b["audit"]["velocity_order_preserved"])
        src = [e["velocity"] for e in payload("case_d")["events"]]
        dst = [e["velocity"] for e in b["renderer_events"]]
        self.assertEqual(src, dst)

    # 12 / 13
    def test_timing_and_microtiming_preserved(self):
        b = bound("case_d", (1, 1))
        self.assertTrue(b["audit"]["timing_preserved"])
        self.assertTrue(b["audit"]["microtiming_preserved"])
        for r, e in zip(b["renderer_events"], payload("case_d")["events"]):
            base = ((e["bar"] - 1) * 16 + e["subdivision_position"]) * 120
            self.assertEqual(r["tick"],
                             base + ms_to_ticks(e["microtiming_ms"], 120.0))
        self.assertEqual(ms_to_ticks(0.0, 120.0), 0)
        self.assertEqual(ms_to_ticks(1000.0, 120.0), 480 * 2)

    # 14
    def test_segment_boundaries(self):
        b = bound("case_d", (1, 1))
        self.assertTrue(b["audit"]["segments_respected"])
        self.assertTrue(all(1 <= e["bar"] <= 1 for e in b["renderer_events"]))

    # 15
    def test_landmark_traceability(self):
        b = bound("case_b", (9, 10))
        trace = b["audit"]["landmark_trace"]
        self.assertTrue(trace)
        self.assertTrue(all(t["realized"] for t in trace))
        fills = [e for e in b["renderer_events"] if e["landmark"] == "drum_fill"]
        self.assertTrue(fills)
        self.assertTrue(all(e["renderer_key"] in (38, 45, 47, 48, 50)
                            for e in fills))

    # 16
    def test_provenance_chain(self):
        b = bound("case_b", (9, 10))
        for e in b["renderer_events"]:
            stages = {p["stage"] for p in e["provenance"]}
            self.assertIn("RENDERER_MAPPING", stages)
            mapping = [p for p in e["provenance"] if p["stage"] == "RENDERER_MAPPING"][0]
            self.assertEqual(mapping["epistemic"], "DERIVED")
            self.assertFalse(any(p["epistemic"] == "OBSERVED"
                                 for p in e["provenance"]))

    # 17
    def test_deterministic_binding(self):
        a = bound("case_d", (1, 1))
        b = bound("case_d", (1, 1))
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    # 18
    def test_renderer_command_deterministic(self):
        rep = json.loads((M9 / "m2r9_report.json").read_text(encoding="utf-8"))
        b = json.loads((M9 / "case_d_binding.json").read_text(encoding="utf-8"))
        res = b["generation_result"]["render"]
        self.assertIn("--sfz", res["command"])
        self.assertIn("--midi", res["command"])
        self.assertIn("--wav", res["command"])
        self.assertEqual(res["transport_midi_bytes"] > 0, True)

    # 19 / 20 / 21 / 22 / 23 / 24
    def test_case_renders(self):
        rep = json.loads((M9 / "m2r9_report.json").read_text(encoding="utf-8"))
        cases = rep["cases"]
        for case in ("case_a", "case_b", "case_c", "case_d", "case_e"):
            self.assertTrue(cases[case]["audio_created"], case)
            self.assertTrue(cases[case]["count_matches"], case)
            ext.require_external(
                f"validation/m2r9/{Path(cases[case]['audio_path']).name}")
            p = M9 / Path(cases[case]["audio_path"]).name
            y, sr = sf.read(p, dtype="float32", always_2d=True)
            self.assertEqual(sr, 44100)
            self.assertEqual(y.shape[1], 2)
            self.assertTrue(np.isfinite(y).all())
        self.assertEqual(cases["case_c"]["input_event_count"], 0)
        self.assertEqual(cases["case_c"]["silence_materialization"],
                         "SILENCE_MATERIALIZATION")
        y, _ = sf.read(M9 / "case_c_silence.wav", dtype="float32", always_2d=True)
        self.assertEqual(float(np.max(np.abs(y))), 0.0)
        self.assertTrue(cases["case_b"]["landmark_trace"])
        self.assertTrue(all(t["realized"] for t in cases["case_b"]["landmark_trace"]))

    # 25 / 26 / 27
    def test_no_humanization_no_quantization_no_musical_decision(self):
        b = bound("case_d", (1, 1))
        self.assertFalse(b["audit"]["new_humanization"])
        self.assertFalse(b["audit"]["quantization"])
        self.assertFalse(b["audit"]["adapter_musical_decision"])
        src = payload("case_d")["events"]
        for r, e in zip(b["renderer_events"], src):
            self.assertEqual(r["microtiming_ms"], e["microtiming_ms"])
            base = ((e["bar"] - 1) * 16 + e["subdivision_position"]) * 120
            # The only offset allowed is the exact unit conversion of the
            # performer's own microtiming: no swing, jitter or quantization.
            self.assertEqual(r["tick"] - base,
                             ms_to_ticks(e["microtiming_ms"], 120.0),
                             f'{e["voice"]}@{e["bar"]}.{e["subdivision_position"]}')

    # 28 / 29
    def test_renderer_keys_confined_to_adapter(self):
        # Upstream modules may name renderer words only inside their own
        # negative guard tuples; they must carry no renderer capability.
        for name, guard in (("drum_performer.py", "RENDERER_WORDS"),
                            ("drum_specialist.py", "FORBIDDEN_IN_NEED")):
            text = (REPO / "rebuilder" / name).read_text(encoding="utf-8")
            self.assertIn(guard, text)
            body = text.split(guard, 1)[0] + text.split(guard, 1)[1]
            self.assertNotIn("renderer_key", body, name)
            for flag in ("--sfz", "--midi", "--wav", "subprocess",
                         "DEFAULT_SFIZZ", ".sfz"):
                self.assertNotIn(flag, body, f"{name}: {flag}")
        # The performer's own renderer-independence gate still holds.
        p = payload("case_d")
        self.assertTrue(p["validation"]["gates"]["RENDERER_INDEPENDENCE_VALID"])
        b = bound("case_a", (1, 4))
        self.assertTrue(all("renderer_key" in e for e in b["renderer_events"]))
        self.assertTrue(all(isinstance(e["renderer_key"], int)
                            for e in b["renderer_events"]))

    def test_transport_offset_is_uniform(self):
        b = bound("case_a", (1, 4))
        off = transport_offset(b["renderer_events"])
        shifted = [e["tick"] + off for e in b["renderer_events"]]
        self.assertGreaterEqual(min(shifted), 0)
        gaps = [b - a for a, b in zip(shifted, shifted[1:])]
        orig = [e["tick"] for e in b["renderer_events"]]
        self.assertEqual(gaps, [b - a for a, b in zip(orig, orig[1:])])

    # 30
    def test_end_to_end_synthetic(self):
        ext.require_external("validation/m2r9/end_to_end_render.wav")
        rep = json.loads((M9 / "m2r9_report.json").read_text(encoding="utf-8"))
        e2e = rep["end_to_end"]
        self.assertEqual(e2e["status"], "ok")
        self.assertEqual(e2e["bars"], 8)
        self.assertGreater(e2e["performance_event_count"], 0)
        self.assertTrue(e2e["count_matches"])
        self.assertTrue(e2e["audio_created"])
        for name in ("end_to_end_performance_need.json",
                     "end_to_end_performance_intent.json",
                     "end_to_end_events.json", "end_to_end_binding.json",
                     "end_to_end_render.wav"):
            self.assertTrue((M9 / name).exists(), name)
        phrases = [t["phrase"] for t in e2e["trace"]]
        self.assertEqual(phrases, ["OPEN", "BUILD", "PRE_TRANSITION", "TRANSITION",
                                  "BREAK", "ENTRY", "RESOLVE", "EXIT"])
        needs = json.loads((M9 / "end_to_end_performance_need.json").read_text("utf-8"))
        self.assertEqual(len(needs), 8)
        self.assertEqual({n["song_id"] for n in needs}, {"synthetic-e2e"})
        # The chain must hold for every context the Specialist could resolve,
        # and must stay silent where the Specialist refused to decide.
        self.assertEqual(e2e["performance_intent_count"], 7)
        self.assertEqual(len(e2e["unresolved_contexts"]), 1)
        unresolved = e2e["unresolved_contexts"][0]
        self.assertEqual(unresolved["phrase_position"], "EXIT")
        self.assertEqual(unresolved["events"], 0)
        self.assertEqual(unresolved["owner"], "DRUM_SPECIALIST (M2R.7)")

    def test_exit_defect_reported_not_silently_hidden(self):
        rep = json.loads((M9 / "m2r9_report.json").read_text(encoding="utf-8"))
        finding = rep["end_to_end"]["exit_finding"]
        self.assertEqual(finding["status"], "PRE_EXISTING_DEFECT_IN_M2R7")
        self.assertEqual(finding["owner"], "DRUM_SPECIALIST (M2R.7)")
        self.assertGreaterEqual(len(finding["reproduced_with_seeds"]), 2)
        # The adapter must not be the thing that changed.
        src = (REPO / "rebuilder" / "irgc_binding.py").read_text(encoding="utf-8")
        self.assertNotIn("instrument_exit", src)

    # 31 / 32
    def test_no_template_reads(self):
        src = (REPO / "rebuilder" / "irgc_binding.py").read_text(encoding="utf-8")
        for banned in ("m2r3b", "m2r5", "drums_abstracted", "drums_naturalized"):
            self.assertNotIn(banned, src)

    # 33
    def test_historical_guards_intact(self):
        import hashlib
        ext.verify_guard_table(
            GUARDS,
            lambda p: hashlib.sha256(p.read_bytes()).hexdigest().upper())

    def test_mapping_covers_all_performer_voices(self):
        for voice in VOICES:
            row = {r["requested_voice"]: r for r in mapping_table([voice])}[voice]
            self.assertIn(row["mapping_class"], ("DIRECT", "TRANSLATED", "UNSUPPORTED"))

    def test_validation_renderer_flagged_not_promoted(self):
        rep = json.loads((M9 / "m2r9_report.json").read_text(encoding="utf-8"))
        self.assertTrue(rep["validation_renderer_only"])
        self.assertFalse(rep["kit_promoted"])
        self.assertIn("Red Zeppelin", rep["validation_renderer"])


if __name__ == "__main__":
    unittest.main()
