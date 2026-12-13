"""Renderer mapping adapters: canonical GM drums -> kit-specific notes.

The mapping is renderer property, never music property. Timing, velocity,
duration and musical role are preserved exactly; only the MIDI note number
may change to select the equivalent articulation. The canonical MIDI file
is never modified; mapped bytes exist only as temporary render inputs
outside the repository.
"""
from __future__ import annotations

# Maps GM note -> (kit note, action, justification). Same layout both kits.
AVL_DRUM_MAP = {
    36: (36, "DIRECT", "kick"),
    38: (38, "DIRECT", "snare"),
    42: (42, "DIRECT", "closed hat"),
    45: (45, "DIRECT", "low/rack tom"),
    47: (47, "DIRECT", "rack tom edge = tom articulation"),
    48: (41, "MAP", "our hi-mid tom; AVL 48 is hat swish, so floor tom keeps tom family + distinct voice"),
    49: (49, "DIRECT", "crash"),
}


class RendererMappingAdapter:
    """GM_DRUMS -> one SFZ kit. Read-only vs the canonical performance."""

    def __init__(self, source_contract="GM_DRUMS", target="AVL_BLACK_PEARL",
                 mapping=None, version="0.1"):
        self.source_contract = source_contract
        self.target = target
        self.mapping = dict(mapping if mapping is not None else AVL_DRUM_MAP)
        self.version = version

    def map_note(self, gm: int):
        """Return (kit_note, action) or raise on unsupported notes."""
        if gm not in self.mapping:
            raise ValueError(f"unsupported note {gm} for {self.target}: "
                             f"no equivalent articulation (not silently dropped)")
        dst, action, _ = self.mapping[gm]
        return dst, action

    def map_notes(self, notes: list) -> list:
        """New note list with kit notes; every other field byte-identical."""
        out = []
        for n in notes:
            dst, action = self.map_note(n["gm"])
            m = dict(n)
            m["gm_render"] = dst
            m["mapping_action"] = action
            out.append(m)
        return out

    def mapping_table(self, present=()) -> list:
        rows = []
        for gm in sorted(set(self.mapping) | set(present)):
            if gm in self.mapping:
                dst, action, note = self.mapping[gm]
                rows.append({"our_note": gm, "our_role": _gm_role(gm),
                             "kit_note": dst, "kit_role": note,
                             "action": action})
            else:
                rows.append({"our_note": gm, "our_role": _gm_role(gm),
                             "kit_note": None, "kit_role": None,
                             "action": "UNSUPPORTED"})
        return rows


def _gm_role(gm: int) -> str:
    return {36: "kick", 38: "snare", 42: "closed hat", 45: "tom",
            47: "tom", 48: "tom", 49: "crash", 50: "tom"}.get(gm, "unknown")


def read_smf_notes(path) -> list:
    """Minimal SMF reader: note-on events as (tick, note, velocity)."""
    raw = open(path, "rb").read()
    assert raw[:4] == b"MThd"
    hlen = int.from_bytes(raw[4:8], "big")
    ntracks = int.from_bytes(raw[10:12], "big")
    pos = 8 + hlen
    notes = []
    for _ in range(ntracks):
        assert raw[pos:pos + 4] == b"MTrk"
        tlen = int.from_bytes(raw[pos + 4:pos + 8], "big")
        end = pos + 8 + tlen
        p = pos + 8
        tick, status = 0, 0
        while p < end:
            v, p = _varlen(raw, p)
            tick += v
            b = raw[p]
            if b < 0x80:
                op = status
            else:
                op, p = b, p + 1
                status = op if op < 0xF0 else 0
            kind = op & 0xF0
            if kind in (0x80, 0x90):
                note, vel = raw[p], raw[p + 1]
                p += 2
                if kind == 0x90 and vel:
                    notes.append((tick, note, vel))
            elif kind in (0xA0, 0xB0, 0xE0):
                p += 2
            elif kind in (0xC0, 0xD0):
                p += 1
            elif op == 0xFF:
                p += 1
                ln, p = _varlen(raw, p)
                p += ln
            elif op in (0xF0, 0xF7):
                ln, p = _varlen(raw, p)
                p += ln
        pos = end
    return notes


def _varlen(raw: bytes, p: int):
    value = 0
    while True:
        b = raw[p]
        p += 1
        value = (value << 7) | (b & 0x7F)
        if not b & 0x80:
            return value, p
