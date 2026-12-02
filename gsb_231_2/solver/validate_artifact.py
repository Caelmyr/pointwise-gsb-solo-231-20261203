#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent, artifact-only acceptance check for GSB order 231_2.

Re-reads the delivered proof PNG/PDF and the retention record from this package
and re-derives every order gate with the project's own optics/grid code.
Exits non-zero if any gate or consistency check fails.

Run:  python3 /workspace/gsb_231_2/solver/validate_artifact.py
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

PKG = Path(__file__).resolve().parents[1]
WORKSPACE = Path("/workspace")
sys.path.insert(0, str(WORKSPACE))

from mirrordesk.optics import MIRROR, CAMERA, SHEET, Cylinder, Camera, Sheet, trace  # noqa: E402
from mirrordesk.press import raster_shape  # noqa: E402
from mirrordesk.demo import survey_frames  # noqa: E402

PAPER = np.array([247, 235, 194], dtype=np.int16)
BLUE = np.array([23, 77, 118], dtype=np.int16)
TOL = 16
XS = list(range(44, 52))


def landing_cells():
    frames = survey_frames()
    target = next(f for f in frames if f.metadata.specimen_part == "design")
    cylinder = Cylinder.read(MIRROR)
    camera = Camera.read(CAMERA)
    sheet = Sheet.read(SHEET)
    shape = raster_shape(sheet, 1.0)
    rows = [(y, x) for y in (64, 65, 66) for x in XS]
    pts = np.array([[x, y] for y, x in rows], dtype=float)
    paths = trace(camera, cylinder, sheet, pts, target.shape)
    gx = (paths.local[:, 0] - sheet.left) * shape[1] / sheet.width - 0.5
    gy = (paths.local[:, 1] - sheet.top) * shape[0] / sheet.height - 0.5
    u = np.floor(gx + 0.5).astype(int)
    v = np.floor(gy + 0.5).astype(int)
    return rows, u, v, shape


def tag(px):
    px = np.array(px, dtype=np.int16)
    dP = int(np.max(np.abs(px - PAPER)))
    dB = int(np.max(np.abs(px - BLUE)))
    if dP <= TOL and dB > TOL:
        return "P"
    if dB <= TOL and dP > TOL:
        return "B"
    if dP <= TOL and dB <= TOL:
        return "PB"
    return "?"


def longest_run(xs):
    best = cur = 0
    for x in XS:
        cur = cur + 1 if x in xs else 0
        best = max(best, cur)
    return best


def main():
    record = json.loads((PKG / "record/retention-record.json").read_text(encoding="utf-8"))
    clean = np.array(Image.open(PKG / "proof/print-proof-pitch1-clean.png").convert("RGB"))
    guided = np.array(Image.open(PKG / "proof/print-proof-pitch1.png").convert("RGB"))
    assert clean.shape == (207, 245, 3), clean.shape
    assert guided.shape == (207, 245, 3), guided.shape

    rows, u, v, shape = landing_cells()
    assert shape == (207, 245), shape

    # record cell colours must match the delivered clean PNG exactly
    for key, code in record["adopted_cell_colors"].items():
        cu, cv = map(int, key.split(","))
        assert tuple(int(x) for x in clean[cv, cu]) == tuple(code), key
        assert tuple(int(x) for x in guided[cv, cu]) == tuple(code), f"guided {key}"

    by_row = {64: {}, 65: {}, 66: {}}
    for i, (y, x) in enumerate(rows):
        by_row[y][x] = tag(clean[v[i], u[i]])

    p64 = [x for x in XS if by_row[64][x] == "P"]
    b65 = [x for x in XS if by_row[65][x] == "B"]
    b66 = [x for x in XS if by_row[66][x] == "B"]
    l64 = longest_run(p64)

    print("y64 PNG classes:", {x: by_row[64][x] for x in XS}, "paper run", l64)
    print("y65 PNG classes:", {x: by_row[65][x] for x in XS}, "blue count", len(b65))
    print("y66 PNG classes:", {x: by_row[66][x] for x in XS})

    assert l64 >= 5, "y64 minimum consecutive paper failed"
    assert len(b65) >= 4, "y65 minimum blue failed"
    assert b66 == XS, "y66 full blue segment failed"

    # one solid colour per physical cell across the 24 origins
    seen = {}
    for i, (y, x) in enumerate(rows):
        key = (int(u[i]), int(v[i]))
        seen.setdefault(key, set()).add(tuple(int(c) for c in clean[v[i], u[i]]))
    assert all(len(c) == 1 for c in seen.values()), "a cell carries two colours"

    # record kept/lost must agree with the PNG-derived own-class retention
    kept = {(k["origin"][0], k["origin"][1]) for k in record["kept_origins"]}
    lost = {(l["origin"][0], l["origin"][1]) for l in record["lost_origins"]}
    assert len(kept) == 20 and len(lost) == 4 and not (kept & lost)
    for i, (y, x) in enumerate(rows):
        own = "P" if y == 64 else "B"
        assert (tag(clean[v[i], u[i]]) == own) == ((x, y) in kept), (x, y)

    # PDF metric page
    pdf = (PKG / "proof/print-proof-pitch1.pdf").read_bytes()
    assert pdf.startswith(b"%PDF-1.4") and b"%%EOF" in pdf[-1024:]
    mb = re.search(rb"/MediaBox \[([^\]]+)\]", pdf).group(1)
    nums = [float(z) for z in mb.split()]
    assert abs(nums[2] - 244.5 * 72 / 25.4) < 0.01
    assert abs(nums[3] - 206.5 * 72 / 25.4) < 0.01
    iw = re.search(rb"/Width (\d+).*?/Height (\d+)", pdf, re.S).groups()
    assert (int(iw[0]), int(iw[1])) == (245, 207)

    print("PASS: all order gates, record<->PNG consistency, one-colour-per-cell, metric PDF")
    print(f"  y64 longest paper run = {l64} (>=5); y65 blue kept = {len(b65)} (>=4); y66 blue = {len(b66)}/8")
    print(f"  kept {len(kept)} origins, lost {len(lost)} origins: {sorted(lost)}")


if __name__ == "__main__":
    main()
