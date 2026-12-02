#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Seed a MirrorDesk WorkspaceStore under the package studio-data/ with the
built-in teaching studio and two saved findings for this order:
  1. press-sheet at print_pitch_mm=1.0 (the adopted grid baseline);
  2. reflection-receipt on the independent return with the known exercise pose
     (static/survey.js presets: eye [9,-143,109], live sheet dx=2.5 dy=-3),
     pitch 1 and the order's per-channel tolerance 16.

Reproduce via the web app with MIRRORDESK_DATA=/workspace/gsb_231_2/studio-data
(or copy that directory to the studio volume).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/workspace")

from mirrordesk.demo import TRAINING_SOURCE, TRAINING_LABEL, survey_frames
from mirrordesk.store import WorkspaceStore
from mirrordesk.operations import compute

DATA = Path("/workspace/gsb_231_2/studio-data")
store = WorkspaceStore(str(DATA))

ws = store.create_demo(TRAINING_SOURCE, TRAINING_LABEL + " · GSB 231_2 1mm 订正单",
                       "GSB solo 231_2 deliverable workspace", survey_frames())
wid = ws["id"]
print("workspace", wid, ws["title"])

captures = store.list_captures(wid)
by_part = {c.measurement.specimen_part: c for c in captures}
target = by_part["design"]
ret = by_part["returned"]
print("target", target.id, target.measurement.name)
print("return", ret.id, ret.measurement.name)

# 1) Make the metric print sheet at the order's 1 mm pitch and save the finding.
handles, opts, report, arrays = compute(
    store, wid, "press-sheet", [target.id], {"print_pitch_mm": 1.0})
res1 = store.create_result(wid, "press-sheet", handles, opts, report, arrays)
print("saved press-sheet result", res1.id)
print("  stats:", json.dumps(report["statistics"], ensure_ascii=False))

# 2) Check the independent mirror photograph with the known station/paper pose.
receipt_params = {
    "print_pitch_mm": 1.0,
    "colour_tolerance": 16,
    "required_observed": 0.98,
    "maximum_changed": 0.09,
    "observation_camera": {"eye_mm": [9, -143, 109]},
    "live_sheet": {"dx_mm": 2.5, "dy_mm": -3.0},
}
handles2, opts2, report2, arrays2 = compute(
    store, wid, "reflection-receipt", [ret.id, target.id], receipt_params)
res2 = store.create_result(wid, "reflection-receipt", handles2, opts2, report2, arrays2)
print("saved reflection-receipt result", res2.id)
print("  receipt summary:", json.dumps(report2["statistics"], ensure_ascii=False))

meta = {"workspace_id": wid,
        "press_sheet_result_id": res1.id,
        "reflection_receipt_result_id": res2.id,
        "data_root": str(DATA),
        "note": "Open MirrorDesk with MIRRORDESK_DATA pointing at this directory; "
                "the saved press-sheet artifact is the uncorrected canonical 1mm sheet; "
                "the adopted corrected proof lives in ../proof/."}
(DATA / "GSB231_2_SEEDED.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
print("wrote", DATA / "GSB231_2_SEEDED.json")
