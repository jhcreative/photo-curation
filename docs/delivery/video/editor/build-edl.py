#!/usr/bin/env python3
"""build-edl.py: the editor clip's EDL from take-2 (Henry, 2026-12-05). The judgement lives here; render.mjs is mechanism.

    python3 -I build-edl.py > edl.json

In and out points are the take's video clock (events.json minus 200 ms, measured on the boundary frames decoded from zero:
the editor first paints at video 9.30 s for its event at 9.50 s, the sheet at 37.82 s for 38.03 s). Out points keep
~100 ms from a paint, because a seek into this VFR webm lands up to two frames early (checked on the render). Every clip is a whole number of beats of the track
(Suspension, 480 ms), so every cut lands on the grid; the end card enters on k117 (56.495 s), as in the series.
"""
import hashlib, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TAKE = HERE / "out/take-2"
BEAT = 480
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
ev = {e["type"]: e for e in json.loads((TAKE / "events.json").read_text())["events"]}

# the tile on the sheet, in source px (2x capture): its centre, for the push-ins
tb = ev["sheet.aim"]["box"]
cx, cy = (tb["x"] + tb["width"] / 2) * 2, (tb["y"] + tb["height"] / 2) * 2
SW, SH = 3840, 1760
def view_at(z):  # a framing at zoom z centred on the tile, kept inside the source
    w = SW / z; h = w * 880 / 1920
    return {"x": round(min(max(cx - w / 2, 0), SW - w)), "y": round(min(max(cy - h / 2, 0), SH - h)), "w": round(w)}
WIDE = {"x": 0, "y": 0, "w": SW}

clips = [  # (id, label, kind, beats, in, out, view keys, why)
 ("v01", "Before and After", "payoff", 6, None, None, None,
  "Payoff first: the machine's proposed crop (proposals.json C087) beside John's hand crop, the real cover files, on black."),
 ("v02", "Contact Sheet", "clip", 14, 2480, 9200,
  [dict(t=0, **WIDE), dict(t=4800, **WIDE), dict(t=5520, easeMs=720, **view_at(1.5))],
  "Every cover on one sheet: two still beats, the brisk scroll to the piece (machine crop, ring cut at the left edge), "
  "the push-in as the ring aims at it, its real hover, the click; out 100 ms before the editor paints (9.30)."),
 ("v03", "Crop Editor", "clip", 21, 10880, 20960, [dict(t=0, **WIDE)],
  "The editor on the whole original (two still beats), the top-left corner dragged in, then the bottom-right: "
  "John's box, 1070 x 1098 px, one beat to read it."),
 ("v04", "Crop Editor", "clip", 22, 21590, 32150, [dict(t=0, **WIDE)],
  "Brightness to 15, then two curve points pulled under the diagonal; the preview on black changes with each."),
 ("v05", "Crop Editor", "clip", 11, 32420, 37700, [dict(t=0, **WIDE)],
  "Save ('saved 1070 x 1098'), a beat to read it, then back to all covers; out 120 ms before the sheet paints (37.82)."),
 ("v06", "Contact Sheet", "clip", 11, 39010, 44290,
  [dict(t=0, **WIDE), dict(t=3880, **WIDE), dict(t=4360, easeMs=480, **view_at(2.0))],
  "The sheet again (118 edited), the same scroll, then a push-in to 2x on the piece: the new crop, marked edited, held."),
 ("v07", "Saved Cover", "cover", 4, None, None, None,
  "The saved cover, whole, on black (the file the editor wrote: byte-identical to John's own cover of 2026-11-23)."),
 ("v08", "", "end-card", 6, None, None, None,
  "The JHC end card, hard in on k117 (a strong downbeat), the bands aside; the music fades over its last 4 beats."),
]

events, at = [], 0
for cid, label, kind, beats, i, o, view, why in clips:
    dur = beats * BEAT
    if kind == "clip":
        assert o - i == dur, (cid, o - i, dur)
        e = dict(id=cid, track="v1", type="clip", src="take", at=at, dur=dur, label=label, view=view, why=why)
        e["in"], e["out"] = i, o
    else:
        params = {"payoff": dict(before="before", after="after", beforeCap="Machine crop", afterCap="By hand"),
                  "cover": dict(src="after"),
                  "end-card": dict(kicker="Content Curation", tagline="Curated by hand.",
                                   url="johnhiemstra.com/services/content-curation")}[kind]
        e = dict(id=cid, track="v1", type="component", component=kind, at=at, dur=dur, params=params, label=label, why=why)
    events.append(e)
    events.append(dict(id="l" + cid[1:], track="label", at=at, dur=dur, text=label))
    at += dur

L = at
music_out = 59375  # the series region's end: the end card on k117 (56.495 s) + 6 beats
edl = {
 "edlVersion": "0.1.0-series", "id": "content-curation-editor.16x9.v1", "author": "Henry", "date": "2026-12-05",
 "status": "v1 for John: the hand crop and tone editor, for 'Curated by hand' on johnhiemstra.com/services/content-curation and the photo-curation repo.",
 "story": {"idea": "A machine framed a white ring on white and cut its left side off. A person opens it in the editor, "
           "drags the crop to the whole ring, lifts the brightness, pulls two curve points, saves; the sheet marks it edited. "
           "The take re-makes John's own edit of 2026-11-23 (box, brightness, curve), and the file it writes is "
           "byte-identical to the real cover.",
           "honesty": "Shot on a scratch copy of the HRH repo (review.py on 127.0.0.1:8779); the copy's cover was set to the "
           "machine's proposal and its hand edit removed before the take. Heather's real repo is untouched (checksums in RECORD.md)."},
 "source": {"videos": {"take": {"path": "out/take-2/take.webm", "sha256": sha(TAKE / "take.webm"), "size": [SW, SH], "fps": 25,
            "viewport": [1920, 880], "scale": 2, "events": {"path": "out/take-2/events.json", "sha256": sha(TAKE / "events.json")}}}},
 "assets": {"before": {"path": "assets/before-machine-crop.jpg", "sha256": sha(HERE / "assets/before-machine-crop.jpg")},
            "after": {"path": "assets/after-by-hand.jpg", "sha256": sha(HERE / "assets/after-by-hand.jpg")}},
 "output": {"aspect": "16:9", "size": [1920, 1080], "fps": 30, "platforms": ["youtube", "johnhiemstra.com"]},
 "frame": {"skin": "frame/ (JHC series frame: top band mark + name | series, bottom band location | info)",
           "series": "Content Curation", "info": "Heather Reilly Metalsmith", "sub": "Jewelry covers",
           "cursor": "drawn in the take (take.mjs), shown on aims, clicks and drags only"},
 "music": {"mode": "A (licensed track in the master)", "track": "Suspension", "artists": ["Anna Dager", "Hanna Ekström"],
           "source": "Epidemic Sound", "licence": "Epidemic Sound subscription (John Hiemstra), signed up 2026-10-02",
           "credit": "Music: \"Suspension\" by Anna Dager & Hanna Ekström (Epidemic Sound)",
           "path": "~/Downloads/ES_Suspension - Anna Dager.mp3",
           "sha256": "35a7a0a1495f0188311163baa8e6da16209fda523dadfdd00fab20c248d3d5c8",
           "grid": {"periodMs": 480, "firstBeatMs": 335, "method": "125.00 BPM, the series fit (tailor 03-shop.16x9.v2.json)"},
           "region": {"inMs": music_out - L, "outMs": music_out, "note": "in on k28; the end card on k117 (56.495 s) as in DEMO-10"},
           "fadeInMs": 15, "fadeOut": {"startMs": L - 4 * BEAT, "durMs": 4 * BEAT},
           "loudness": {"I": -14, "TP": -2.5, "LRA": 11, "note": "the DEMO-10 setting (M13)"}},
 "timing": {"authority": "music", "note": "every clip a whole number of beats; footage 1x; scrolls whole"},
 "durationMs": L,
 "cut": [
  "the warm-up before 2.48 (every thumb fetched once, back to the top)",
  "the editor's still arrival 9.30-10.88 (nothing moves: identical frames)",
  "the still look after the crop 20.96-21.59",
  "the still after the second curve point 32.15-32.42",
  "the sheet's arrival and its still 37.70-39.01 (thumbs painting, then nothing moves)",
  "the last hold 44.29-46.3"],
 "events": events,
}
print(json.dumps(edl, indent=1, ensure_ascii=False))
