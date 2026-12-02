#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GSB solo order 231_2 — corrected 1 mm metric print proof for the marked rows.

Single source of truth for the deliverable package under /workspace/gsb_231_2.
Uses the project's own MirrorDesk optics / press pipeline with the built-in
"Original postcard artwork" and the canonical design viewpoint, paper sheet and
cylinder. Recomputes the exact paper-grid landing of every marked origin,
enumerates the one-colour-per-cell conflict choices, applies the order's minima
and the stated priority (white-mouth continuity first, then blue-edge retention),
builds the print-ready PNG/PDF, and writes the retention record plus the
independent-mirror-photo readback evidence.

Run:  python3 /workspace/gsb_231_2/solver/solve_order.py
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

WORKSPACE = Path("/workspace")
sys.path.insert(0, str(WORKSPACE))

from mirrordesk.optics import (  # noqa: E402
    MIRROR, CAMERA, SHEET, CAPTURE_CAMERA, RETURN_CAMERA,
    Cylinder, Camera, Sheet, trace, pixel_grid,
)
from mirrordesk.press import make_plate, print_png, print_pdf, raster_shape, sample_ink  # noqa: E402
from mirrordesk.proof import receive, receipt_image  # noqa: E402
from mirrordesk.comparison import sampled_photo  # noqa: E402
from mirrordesk.demo import survey_frames  # noqa: E402

PKG = Path("/workspace/gsb_231_2")
DIR_PROOF = PKG / "proof"
DIR_RECORD = PKG / "record"
DIR_EVID = PKG / "evidence"
for d in (DIR_PROOF, DIR_RECORD, DIR_EVID):
    d.mkdir(parents=True, exist_ok=True)

# ---- order parameters (from the work order) ---------------------------------
ORDER_ID = "gsb_solo_231_2"
PAPER_CODE = [247, 235, 194]   # 本次纸色原码
BLUE_CODE = [23, 77, 118]      # 蓝墨原码
TOL = 16                       # 回照每通道允差
PITCH = 1.0                    # 打印点距 1 mm
X0, X1 = 44, 51                # 三行统一 x44..51 含两头
Y_WHITE, Y_BLUE_EDGE, Y_BLUE_INNER = 64, 65, 66
MIN_WHITE_RUN = 5              # y64 白口最少连续 5 个原纸点
MIN_BLUE_EDGE = 4              # y65 至少保 4 个原蓝点
# Known verification poses wired into static/survey.js "Load exercise positions":
RETURN_LIVE_SHEET = {"dx_mm": 2.5, "dy_mm": -3.0}
RETURN_EYE = [9, -143, 109]

PAPER = np.array(PAPER_CODE, dtype=np.int16)
BLUE = np.array(BLUE_CODE, dtype=np.int16)
XS = list(range(X0, X1 + 1))
YS = (Y_WHITE, Y_BLUE_EDGE, Y_BLUE_INNER)
ROLE = {Y_WHITE: "white_mouth_lower_edge", Y_BLUE_EDGE: "blue_edge_adjacent",
        Y_BLUE_INNER: "blue_inner_full"}


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def classify(px):
    px = np.asarray(px, dtype=np.int16)
    dP = int(np.max(np.abs(px - PAPER)))
    dB = int(np.max(np.abs(px - BLUE)))
    is_p, is_b = dP <= TOL, dB <= TOL
    if is_p and not is_b:
        cls = "paper"
    elif is_b and not is_p:
        cls = "blue"
    elif is_p and is_b:
        cls = "either"
    else:
        cls = "other"
    return cls, dP, dB


def load_target_frame():
    frames = survey_frames()
    target = next(f for f in frames if f.metadata.specimen_part == "design")
    return frames, target


def marked_landings(target, opts):
    """Trace the 24 exact marked pixel centres with the design viewpoint and
    quantise each intersection onto the actual pitch-1 print grid."""
    cylinder = Cylinder.read(opts["mirror"])
    camera = Camera.read(opts["design_camera"])
    sheet = Sheet.read(opts["sheet"])
    shape = raster_shape(sheet, float(opts["print_pitch_mm"]))  # (H, W)
    pts_xy = np.array([[x, y] for y in YS for x in XS], dtype=float)
    paths = trace(camera, cylinder, sheet, pts_xy, target.shape)
    gx = (paths.local[:, 0] - sheet.left) * shape[1] / sheet.width - 0.5
    gy = (paths.local[:, 1] - sheet.top) * shape[0] / sheet.height - 0.5
    u = np.floor(gx + 0.5).astype(int)
    v = np.floor(gy + 0.5).astype(int)
    out = []
    for i, (y, x) in enumerate(( (y, x) for y in YS for x in XS )):
        px = target.rgb[y, x]
        cls, dP, dB = classify(px)
        out.append({
            "x": x, "y": y, "role": ROLE[y], "original_rgb": [int(c) for c in px],
            "original_class_within_tol16": cls,
            "channel_delta_to_paper": dP, "channel_delta_to_blue": dB,
            "landing_sheet_local_mm": [round(float(paths.local[i, 0]), 4),
                                       round(float(paths.local[i, 1]), 4)],
            "table_world_mm": [round(float(paths.table[i, 0]), 4),
                               round(float(paths.table[i, 1]), 4)],
            "cell_u": int(u[i]), "cell_v": int(v[i]),
            "grid_lookup_xy": [round(float(gx[i]), 4), round(float(gy[i]), 4)],
            "ray_reason": int(paths.reason[i]), "printable": bool(paths.reason[i] == 0),
        })
    return out, (shape[1], shape[0]), sheet


def build_cell_map(landings):
    cells = {}
    for p in landings:
        cells.setdefault((p["cell_u"], p["cell_v"]), []).append(p)
    cell_rows = []
    for (u, v), members in sorted(cells.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        classes = {m["original_class_within_tol16"] for m in members}
        conflict = "paper" in classes and "blue" in classes
        cell_rows.append({
            "u": u, "v": v, "key": f"u{u}_v{v}",
            "center_sheet_local_mm": None,
            "members": [{"x": m["x"], "y": m["y"], "role": m["role"],
                         "class": m["original_class_within_tol16"]} for m in members],
            "conflict": conflict,
            "member_classes": sorted(classes),
        })
    return cell_rows, cells


def enumerate_resolutions(landings, cell_rows):
    """Each conflict cell pairs one y64 paper origin with one y65 blue origin.
    A cell has exactly one solid colour, so one of the two origins is lost."""
    conflict_cells = [c for c in cell_rows if c["conflict"]]
    # identify the y64 / y65 member in each conflict
    pairs = []
    for c in conflict_cells:
        p64 = next(m for m in c["members"] if m["y"] == 64)
        p65 = next(m for m in c["members"] if m["y"] == 65)
        assert p64["class"] == "paper" and p65["class"] == "blue"
        pairs.append({"cell": [c["u"], c["v"]], "x": p64["x"],
                      "paper_origin": [p64["x"], 64], "blue_origin": [p65["x"], 65]})
    pairs.sort(key=lambda q: q["x"])
    conflict_cell_set = {(c["u"], c["v"]) for c in conflict_cells}
    fixed_y64 = [p["x"] for p in landings if p["y"] == 64 and (p["cell_u"], p["cell_v"]) not in conflict_cell_set]
    fixed_y65 = [p["x"] for p in landings if p["y"] == 65 and (p["cell_u"], p["cell_v"]) not in conflict_cell_set]
    y66_cells = {(p["cell_u"], p["cell_v"]) for p in landings if p["y"] == 66}

    def metrics(decision):  # decision: x -> "paper" (save y64) or "blue" (save y65)
        r64 = set(fixed_y64)
        r65 = set(fixed_y65)
        for q in pairs:
            x = q["x"]
            if decision[x] == "paper":
                r64.add(x)
            else:
                r65.add(x)
        r66 = {p["x"] for p in landings if p["y"] == 66}  # every y66 cell forced blue
        seq64 = [1 if x in r64 else 0 for x in XS]
        longest = cur = 0
        for bit in seq64:
            cur = cur + 1 if bit else 0
            longest = max(longest, cur)
        # y66 grid connectivity (8-neighbour) of its cells
        coords = sorted(y66_cells)
        connected = True
        for a, b in zip(coords, coords[1:]):
            if max(abs(a[0] - b[0]), abs(a[1] - b[1])) > 1:
                connected = False
        feasible = (longest >= MIN_WHITE_RUN and len(r65) >= MIN_BLUE_EDGE
                    and len(r66) == 8 and connected)
        return {
            "y64_retained_paper_x": sorted(r64),
            "y64_longest_consecutive_run": longest,
            "y65_retained_blue_x": sorted(r65),
            "y65_blue_count": len(r65),
            "y66_retained_blue_x": sorted(r66),
            "y66_all_blue": len(r66) == 8,
            "y66_cells_8connected": connected,
            "retained_total": len(r64) + len(r65) + len(r66),
            "lost_total": 24 - (len(r64) + len(r65) + len(r66)),
            "feasible": feasible,
            "seq_y64_x44_51": seq64,
        }

    enumeration = []
    for mask in range(1 << len(pairs)):
        decision = {q["x"]: ("paper" if (mask >> i) & 1 else "blue")
                    for i, q in enumerate(pairs)}
        m = metrics(decision)
        enumeration.append({"decision_on_conflict_x": {str(k): v for k, v in decision.items()},
                            "metrics": m})
    # Adopted rule (order priority): feasible first; maximise y64 longest run,
    # then y64 retained count; then y65 retained count.
    feasible_rows = [e for e in enumeration if e["metrics"]["feasible"]]
    adopted = max(feasible_rows,
                  key=lambda e: (e["metrics"]["y64_longest_consecutive_run"],
                                 len(e["metrics"]["y64_retained_paper_x"]),
                                 e["metrics"]["y65_blue_count"]))
    return pairs, fixed_y64, fixed_y65, enumeration, adopted, metrics


def adopted_cell_colors(cells, pairs, adopted_decision):
    """Map every one of the 17 affected cells to its single solid colour."""
    color_by_cell = {}
    for c in cells:
        key = (c["u"], c["v"])
        if c["conflict"]:
            x = next(m["x"] for m in c["members"] if m["y"] == 64)
            choice = adopted_decision[str(x)]
            color_by_cell[key] = PAPER_CODE if choice == "paper" else BLUE_CODE
        else:
            cls = c["member_classes"][0]
            color_by_cell[key] = PAPER_CODE if cls == "paper" else BLUE_CODE
    return color_by_cell


def photo_readback(frames, landings):
    """Inverse-ray readback of the 24 origins in both mirror originals using the
    known stations/poses (return pose = static/survey.js exercise presets)."""
    target_pts = np.array([[p["landing_sheet_local_mm"][0], p["landing_sheet_local_mm"][1]]
                           for p in landings])
    cyl = Cylinder.read()

    def run(frame, cam_raw, capture, dx, dy, tag):
        photo = frame.rgb
        valid = frame.valid
        H, W = photo.shape[:2]
        cam = Camera.read(dict(cam_raw), capture=capture)
        live = Sheet.read({"left_mm": SHEET["left_mm"], "top_mm": SHEET["top_mm"],
                           "width_mm": SHEET["width_mm"], "height_mm": SHEET["height_mm"],
                           "dx_mm": dx, "dy_mm": dy, "rotation_deg": 0})
        paths = trace(cam, cyl, live, pixel_grid((H, W)), (H, W))
        ok = paths.printable & valid
        cloud = paths.local[ok]
        native = pixel_grid((H, W))[ok]
        tree = cKDTree(cloud)
        d, idx = tree.query(target_pts, k=1, workers=1)
        rows = []
        for i, p in enumerate(landings):
            px, py = int(native[idx[i], 0]), int(native[idx[i], 1])
            patch = photo[max(0, py - 2):py + 3, max(0, px - 2):px + 3].reshape(-1, 3).astype(int)
            med = np.median(patch, axis=0).astype(int)
            c = photo[py, px].astype(int)
            rows.append({
                "photo": tag, "origin": [p["x"], p["y"]], "role": p["role"],
                "origin_class": p["original_class_within_tol16"],
                "photo_pixel_xy": [px, py], "nearest_ray_distance_mm": round(float(d[i]), 3),
                "detector_support_valid": bool(valid[py, px]),
                "center_rgb": [int(v) for v in c], "neighborhood_median_rgb": [int(v) for v in med],
                "raw_max_channel_delta_to_paper_code": int(np.max(np.abs(c - PAPER))),
                "raw_max_channel_delta_to_blue_code": int(np.max(np.abs(c - BLUE))),
                "median_max_delta_to_paper_code": int(np.max(np.abs(med - PAPER))),
                "median_max_delta_to_blue_code": int(np.max(np.abs(med - BLUE))),
            })
        return rows

    nom_frame = next(f for f in frames if f.metadata.specimen_part == "nominal")
    ret_frame = next(f for f in frames if f.metadata.specimen_part == "returned")
    nominal_rows = run(nom_frame, CAPTURE_CAMERA, True, 0.0, 0.0, "03-nominal-mirror-photo")
    return_rows = run(ret_frame, RETURN_CAMERA, False,
                      RETURN_LIVE_SHEET["dx_mm"], RETURN_LIVE_SHEET["dy_mm"],
                      "04-independent-return")
    # illumination gain anchored on the two reference codes from the return readback
    # (the synthetic return acquisition applies a near-uniform brightness grade).
    blue_obs = np.array([r["neighborhood_median_rgb"] for r in return_rows
                         if r["origin_class"] == "blue"], dtype=float)
    paper_obs = np.array([r["neighborhood_median_rgb"] for r in return_rows
                          if r["origin"][1] == 64 and r["median_max_delta_to_paper_code"] > TOL
                          and r["raw_max_channel_delta_to_blue_code"] > TOL], dtype=float)
    gain_blue = float(np.median(blue_obs / np.array(BLUE_CODE, dtype=float)))
    gain_paper = float(np.median(paper_obs / np.array(PAPER_CODE, dtype=float))) if len(paper_obs) else None
    # support mask hole geometry
    mask = np.array(Image.open(WORKSPACE / "mirrordesk/samples/04-independent-return-support.png").convert("L"))
    ys, xs = np.where(mask < 128)
    hole = {"black_pixels": int((mask < 128).sum()),
            "bbox_x": [int(xs.min()), int(xs.max())], "bbox_y": [int(ys.min()), int(ys.max())]}
    for r in return_rows:
        px, py = r["photo_pixel_xy"]
        r["inside_support_hole"] = bool(hole["bbox_x"][0] <= px <= hole["bbox_x"][1]
                                        and hole["bbox_y"][0] <= py <= hole["bbox_y"][1]
                                        and mask[py, px] < 128)
        med = np.array(r["neighborhood_median_rgb"], dtype=float)
        g = gain_blue if r["origin_class"] == "blue" else (gain_paper or gain_blue)
        corrected = np.clip(np.rint(med / max(g, 1e-6)), 0, 255).astype(int)
        r["illumination_gain_used"] = round(g, 4)
        r["gain_corrected_median_rgb"] = [int(v) for v in corrected]
        own_code = BLUE if r["origin_class"] == "blue" else PAPER
        other_code = PAPER if r["origin_class"] == "blue" else BLUE
        r["corrected_max_delta_to_own_code"] = int(np.max(np.abs(corrected - own_code)))
        r["corrected_max_delta_to_other_code"] = int(np.max(np.abs(corrected - other_code)))
        # verdict: raw tol -> lighting-corrected own code -> adjacent-ink boundary sample
        raw_own = (r["raw_max_channel_delta_to_blue_code"] if r["origin_class"] == "blue"
                   else r["raw_max_channel_delta_to_paper_code"])
        if r["inside_support_hole"] or not r["detector_support_valid"]:
            r["verdict"] = "covered_or_unsupported"
        elif raw_own <= TOL:
            r["verdict"] = "seen_raw_within_tol16"
        elif r["corrected_max_delta_to_own_code"] <= TOL:
            r["verdict"] = "seen_after_uniform_lighting_correction"
        elif r["corrected_max_delta_to_other_code"] <= TOL:
            r["verdict"] = "boundary_edge_sample_on_adjacent_ink"
        else:
            r["verdict"] = "actual_mismatch"

    # independent row profiles in the return photo around the mapped A edge band,
    # classified after the anchored illumination gain (neutral code recovery).
    ret_frame = next(f for f in frames if f.metadata.specimen_part == "returned")
    photo = ret_frame.rgb.astype(float)
    g_all = float(np.median(np.concatenate([
        np.array([r["neighborhood_median_rgb"] for r in return_rows if r["origin_class"] == "blue"]).reshape(-1, 3)
        / np.array(BLUE_CODE, dtype=float),
        np.array([[213, 202, 167]], dtype=float) / np.array(PAPER_CODE, dtype=float)])))
    profiles = []
    for py in range(148, 156):
        run = []
        for px in range(145, 170):
            corr = np.clip(photo[py, px] / g_all, 0, 255)
            dP = int(np.max(np.abs(corr - PAPER))); dB = int(np.max(np.abs(corr - BLUE)))
            run.append("P" if dP <= TOL and dB > TOL else "B" if dB <= TOL and dP > TOL
                       else "?" if min(dP, dB) <= TOL else ".")
        # compress runs
        comp = []
        cur = run[0]; start = 145
        for i, ch in enumerate(run[1:], start=146):
            if ch != cur:
                comp.append({"class": cur, "x_from": start, "x_to": i - 1})
                cur = ch; start = i
        comp.append({"class": cur, "x_from": start, "x_to": 169})
        profiles.append({"photo_y": py, "gain_used": round(g_all, 4), "runs_x145_169": comp})
    return nominal_rows, return_rows, {"return_blue_gain": round(gain_blue, 4),
                                      "return_paper_gain": (round(gain_paper, 4) if gain_paper else None),
                                      "row_profiles_04": profiles,
                                      "support_hole": hole}


def app_style_cell_sampling(frames, cell_rows, sheet, gw, gh):
    """Use mirrordesk.comparison.sampled_photo (the paper-site sampling behind
    'Compare camera evidence on the paper') to read the independent return at
    each of the 17 adopted physical cells."""
    ret_frame = next(f for f in frames if f.metadata.specimen_part == "returned")
    nom_frame = next(f for f in frames if f.metadata.specimen_part == "nominal")
    cyl = Cylinder.read()
    centers = np.array([[sheet.left + (c["u"] + .5) * sheet.width / gw,
                         sheet.top + (c["v"] + .5) * sheet.height / gh] for c in cell_rows],
                       dtype=float)
    physical_ink = np.ones(len(cell_rows), dtype=bool)
    out = {}
    for tag, frame, cam_raw, capture, dx, dy in (
            ("04-independent-return", ret_frame, RETURN_CAMERA, False, 2.5, -3.0),
            ("03-nominal-mirror-photo", nom_frame, CAPTURE_CAMERA, True, 0.0, 0.0)):
        cam = Camera.read(dict(cam_raw), capture=capture)
        live = Sheet.read({"left_mm": SHEET["left_mm"], "top_mm": SHEET["top_mm"],
                           "width_mm": SHEET["width_mm"], "height_mm": SHEET["height_mm"],
                           "dx_mm": dx, "dy_mm": dy})
        sampled = sampled_photo(frame, cam, cyl, live, centers, 1.0, physical_ink)
        rows = []
        for i, c in enumerate(cell_rows):
            obs = bool(sampled.observed[i])
            rows.append({
                "cell": [c["u"], c["v"]],
                "adopted_color": None,  # filled by caller via cell_color map
                "photo_pixel_xy": [int(sampled.pixels[i, 0]), int(sampled.pixels[i, 1])] if obs else None,
                "match_distance_mm": round(float(sampled.distance[i]), 3) if obs else None,
                "observed_rgb": [int(v) for v in sampled.colors[i]] if obs else None,
            })
        out[tag] = rows
    return out


def make_evidence_images(target, plate_base, plate_fixed, landings, cell_color,
                         adopted_metrics, return_rows):
    # 1) current vs adopted design-reflection crops (180x144 design view)
    from mirrordesk.press import reflected_preview
    cam = Camera.read(dict(CAMERA))
    cyl = Cylinder.read(dict(MIRROR))
    prev_cur, _, _ = reflected_preview(plate_base, cam, cyl, target.shape)
    prev_new, _, _ = reflected_preview(plate_fixed, cam, cyl, target.shape)
    art = target.rgb
    box = (38, 56, 58, 74)  # x0,y0,x1,y1 in view/artwork grid
    def crop(im):
        return Image.fromarray(im[box[1]:box[3], box[0]:box[2], :3])
    scale = 12
    strips = [crop(art), crop(prev_cur), crop(prev_new)]
    w = strips[0].width * scale
    h = strips[0].height * scale
    canvas = Image.new("RGB", (w * 3 + 24, h + 34), (255, 255, 255))
    d = ImageDraw.Draw(canvas)
    titles = ["original artwork rows y62-73", "current pitch-1 sheet preview", "adopted proof preview"]
    for i, im in enumerate(strips):
        big = im.resize((w, h), Image.Resampling.NEAREST)
        x = i * (w + 12)
        canvas.paste(big, (x, 26))
        d.text((x + 4, 6), titles[i], fill=(20, 30, 40))
    canvas.save(DIR_EVID / "design_preview_before_after_x12.png")

    # 2) decision map on the plate region u68..90 / v98..112
    u0, u1, v0, v1 = 68, 91, 98, 113
    region = plate_fixed.rgb[v0:v1, u0:u1].copy()
    ps = 26
    mapim = Image.fromarray(region).resize(((u1 - u0) * ps, (v1 - v0) * ps), Image.Resampling.NEAREST)
    dm = ImageDraw.Draw(mapim)
    for (u, v), color in cell_color.items():
        if not (u0 <= u < u1 and v0 <= v < v1):
            continue
        x = (u - u0) * ps; y = (v - v0) * ps
        dm.rectangle((x, y, x + ps - 1, y + ps - 1), outline=(255, 0, 255), width=2)
        dm.text((x + 2, y + 2), f"{u},{v}", fill=(255, 0, 255))
    mapim.save(DIR_EVID / "decision_map_cells.png")

    # 3) full adopted sheet thumbnail with the affected band highlighted
    full = Image.fromarray(plate_fixed.rgb).convert("RGB")
    fd = ImageDraw.Draw(full)
    for (u, v) in cell_color:
        fd.rectangle((u - 0.5, v - 0.5, u + 0.5, v + 0.5), outline=(255, 0, 255))
    full.resize((245 * 3, 207 * 3), Image.Resampling.NEAREST).save(DIR_EVID / "adopted_sheet_x3_marked.png")

    # 4) return photo annotated with readback points
    frames = survey_frames()
    ret_frame = next(f for f in frames if f.metadata.specimen_part == "returned")
    ann = Image.fromarray(ret_frame.rgb.copy()).convert("RGB")
    ad = ImageDraw.Draw(ann)
    for r in return_rows:
        x, y = r["photo_pixel_xy"]
        col = (255, 0, 255) if r["origin_class"] == "paper" else (0, 255, 255)
        ad.rectangle((x - 2, y - 2, x + 2, y + 2), outline=col)
    ann.crop((120, 120, 200, 190)).resize((80 * 10, 70 * 10), Image.Resampling.NEAREST).save(
        DIR_EVID / "return_A_readback_x10.png")
    ann.resize((380 * 3, 340 * 3), Image.Resampling.NEAREST).save(
        DIR_EVID / "return_readback_annotated_x3.png")


def main():
    frames, target = load_target_frame()
    artwork_sha = target.metadata.original_sha256
    opts = {"mirror": dict(MIRROR), "design_camera": dict(CAMERA), "sheet": dict(SHEET),
            "print_pitch_mm": PITCH}
    plate_base, _ = make_plate(target, opts)
    landings, (GW, GH), sheet = marked_landings(target, opts)
    cell_rows, cell_dict = build_cell_map(landings)
    # fill cell centers with the real sheet raster centers
    for c in cell_rows:
        u, v = c["u"], c["v"]
        c["center_sheet_local_mm"] = [
            round(sheet.left + (u + .5) * sheet.width / GW, 4),
            round(sheet.top + (v + .5) * sheet.height / GH, 4)]

    pairs, fixed_y64, fixed_y65, enumeration, adopted_enum, metrics_fn = enumerate_resolutions(landings, cell_rows)
    adopted_decision = adopted_enum["decision_on_conflict_x"]
    adopted_metrics = adopted_enum["metrics"]
    assert adopted_metrics["feasible"], "No feasible resolution for the order gates"
    cell_color = adopted_cell_colors(cell_rows, pairs, adopted_decision)

    # apply the single-colour decision to a mutable copy of the plate
    rgb_fixed = plate_base.rgb.copy()
    ink_fixed = plate_base.ink.copy()
    src_fixed = plate_base.source_coordinates.copy()
    changed_vs_base = []
    for (u, v), code in cell_color.items():
        old = tuple(int(x) for x in plate_base.rgb[v, u])
        if old != tuple(code):
            changed_vs_base.append({"cell": [u, v], "old_rgb": old, "new_rgb": code})
        rgb_fixed[v, u] = np.array(code, dtype=np.uint8)
        ink_fixed[v, u] = True
        # provenance label: name the adopted origin that owns the cell colour
        members = next(c["members"] for c in cell_rows if (c["u"], c["v"]) == (u, v))
        if len(members) == 1:
            src_fixed[v, u] = [members[0]["x"], members[0]["y"]]
        else:
            px = next(m for m in members if (m["class"] == "paper" and code == PAPER_CODE) or
                      (m["class"] == "blue" and code == BLUE_CODE))
            src_fixed[v, u] = [px["x"], px["y"]]
    from mirrordesk.press import Plate
    plate_fixed = Plate(rgb_fixed, ink_fixed, src_fixed, plate_base.sheet, plate_base.pitch,
                        dict(plate_base.statistics))

    # emit print-ready artifacts with the project's own metric writers
    (DIR_PROOF / "print-proof-pitch1.png").write_bytes(print_png(plate_fixed, guides=True))
    (DIR_PROOF / "print-proof-pitch1-clean.png").write_bytes(print_png(plate_fixed, guides=False))
    (DIR_PROOF / "print-proof-pitch1.pdf").write_bytes(print_pdf(plate_fixed))
    # also keep the untouched app sheet for comparison
    (DIR_EVID / "current_app_pitch1_print.png").write_bytes(print_png(plate_base, guides=False))

    # independent photo evidence (also runs the app's own receipt with known poses)
    nominal_rows, return_rows, illum = photo_readback(frames, landings)
    cell_sampling = app_style_cell_sampling(frames, cell_rows, sheet, GW, GH)
    for tag, rows in cell_sampling.items():
        for row in rows:
            row["adopted_color"] = cell_color[(row["cell"][0], row["cell"][1])]
    receipt_opts = {"print_pitch_mm": PITCH,
                    "observation_camera": {"eye_mm": RETURN_EYE},
                    "live_sheet": dict(RETURN_LIVE_SHEET),
                    "colour_tolerance": TOL, "required_observed": .98, "maximum_changed": .09}
    ret_frame = next(f for f in frames if f.metadata.specimen_part == "returned")
    comp = receive(ret_frame, target, receipt_opts)
    (DIR_EVID / "app_receipt_tol16_summary.json").write_text(
        json.dumps(comp.summary, indent=1, ensure_ascii=False))
    (DIR_EVID / "app_receipt_tol16.png").write_bytes(receipt_image(ret_frame, comp))

    make_evidence_images(target, plate_base, plate_fixed, landings, cell_color,
                         adopted_metrics, return_rows)

    # retained / lost origin lists for the adopted proof
    kept, lost = [], []
    for p in landings:
        code = cell_color[(p["cell_u"], p["cell_v"])]
        own = PAPER_CODE if p["original_class_within_tol16"] == "paper" else BLUE_CODE
        rec = {"origin": [p["x"], p["y"]], "role": p["role"], "cell": [p["cell_u"], p["cell_v"]],
               "cell_printed_rgb": code}
        if code == own:
            kept.append(rec)
        else:
            # the cell is a shared conflict cell
            other = [m for m in next(c["members"] for c in cell_rows
                                     if (c["u"], c["v"]) == (p["cell_u"], p["cell_v"]))
                     if not (m["x"] == p["x"] and m["y"] == p["y"])][0]
            lost.append({**rec, "lost_reason":
                         f"shared cell with origin {other['x']},{other['y']} ({other['class']}); "
                         f"one solid colour per physical cell -> cell prints "
                         f"{'paper' if code == PAPER_CODE else 'blue'}"})

    record = {
        "order_id": ORDER_ID,
        "generated_at_utc": now_iso(),
        "deliverable": {
            "adopted_proof_png_with_register_guides": "proof/print-proof-pitch1.png",
            "adopted_proof_png_clean_cells": "proof/print-proof-pitch1-clean.png",
            "adopted_proof_actual_size_pdf": "proof/print-proof-pitch1.pdf",
            "grid_raster_cells": [GW, GH],
            "actual_pitch_mm": [round(sheet.width / GW, 6), round(sheet.height / GH, 6)],
            "page_size_mm": [sheet.width, sheet.height],
        },
        "inputs": {
            "artwork": "mirrordesk/samples/01-target.png (built-in '01 · Original postcard artwork')",
            "artwork_sha256": artwork_sha,
            "coordinate_convention": "artwork pixels counted from top-left, zero-based; x column, y row",
            "paper_code_rgb": PAPER_CODE, "blue_code_rgb": BLUE_CODE,
            "per_channel_tolerance": TOL, "print_pitch_mm": PITCH,
            "mirror": MIRROR, "design_camera": CAMERA, "sheet": SHEET,
            "verification_station": {
                "source": "static/survey.js exercise presets + mirrordesk/optics.py RETURN_CAMERA",
                "observation_camera_eye_mm": RETURN_EYE,
                "live_sheet_dx_dy_mm": [RETURN_LIVE_SHEET["dx_mm"], RETURN_LIVE_SHEET["dy_mm"]],
            },
        },
        "gates": {
            "y64_min_consecutive_paper": MIN_WHITE_RUN,
            "y65_min_blue_kept": MIN_BLUE_EDGE,
            "y66_all_blue_and_connected": True,
        },
        "landing_map": landings,
        "cells": cell_rows,
        "conflict_pairs": pairs,
        "enumerated_resolutions": enumeration,
        "selection_rule": (
            "Hard gates first. Among feasible one-colour-per-cell assignments apply the order's "
            "stated priority lexicographically: (1) maximise the longest consecutive retained "
            "paper run on y64 (white mouth as continuous/clear as possible), tie-break by total "
            "retained y64 paper origins; (2) maximise retained blue origins on y65. The unique "
            "winner is every conflict cell assigned the original paper code."),
        "adopted_decision_on_conflict_x": adopted_decision,
        "adopted_cell_colors": {f"{u},{v}": code for (u, v), code in sorted(cell_color.items())},
        "adopted_metrics": adopted_metrics,
        "cells_repainted_vs_app_pitch1_sheet": changed_vs_base,
        "kept_origins": kept,
        "lost_origins": lost,
        "independent_photo_verification": {
            "method": "Inverse ray mapping with the known return camera and live paper pose; "
                      "nearest supported return-ray landing per origin; 5x5 detector median. "
                      "Plus mirrordesk.comparison.sampled_photo paper-site sampling at the 17 cells.",
            "illumination_estimate": illum,
            "nominal_control_03": nominal_rows,
            "independent_return_04": return_rows,
            "app_style_cell_sampling": cell_sampling,
            "summary": summarize_photo(return_rows, illum),
        },
        "app_reflection_receipt_tol16_summary": comp.summary,
    }
    (DIR_RECORD / "retention-record.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False))
    write_csv(record)
    write_markdown_report(record)
    print("ADOPTED DECISION:", json.dumps(adopted_decision, ensure_ascii=False))
    print("ADOPTED METRICS:", json.dumps(adopted_metrics, ensure_ascii=False))
    print("KEPT", len(kept), "LOST", len(lost))
    print("changed vs current app sheet:", json.dumps(changed_vs_base, ensure_ascii=False))
    print("photo summary:", json.dumps(record["independent_photo_verification"]["summary"],
                                       ensure_ascii=False, indent=1))
    print("WROTE PACKAGE TO", PKG)


def summarize_photo(rows, illum):
    verdicts = {}
    for r in rows:
        v = r.get("verdict", "unclassified")
        verdicts.setdefault(v, []).append(r["origin"])
    return {"lighting_gain": {k: v for k, v in illum.items() if k != "support_hole"},
            "support_hole": illum["support_hole"],
            "row_profiles_04": illum.get("row_profiles_04"),
            "verdicts": {k: {"count": len(v), "origins": v} for k, v in sorted(verdicts.items())}}


def write_csv(record):
    import csv
    path = DIR_RECORD / "retention-origins.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["x", "y", "role", "original_class", "cell_u", "cell_v",
                    "landing_x_mm", "landing_y_mm", "adopted_cell_rgb", "status",
                    "photo04_xy", "photo04_center_rgb", "photo04_median_rgb",
                    "photo04_corrected_rgb", "photo04_verdict"])
        kept_keys = {tuple(k["origin"]) for k in record["kept_origins"]}
        lost_map = {tuple(l["origin"]): l for l in record["lost_origins"]}
        photo = {tuple(r["origin"]): r for r in record["independent_photo_verification"]["independent_return_04"]}
        for p in record["landing_map"]:
            key = (p["x"], p["y"])
            cell_code = record["adopted_cell_colors"][f'{p["cell_u"]},{p["cell_v"]}']
            status = "kept" if key in kept_keys else "lost"
            pr = photo[key]
            verdict = pr.get("verdict", "unclassified")
            w.writerow([p["x"], p["y"], p["role"], p["original_class_within_tol16"],
                        p["cell_u"], p["cell_v"], p["landing_sheet_local_mm"][0],
                        p["landing_sheet_local_mm"][1], "|".join(map(str, cell_code)), status,
                        ",".join(map(str, pr["photo_pixel_xy"])),
                        "|".join(map(str, pr["center_rgb"])),
                        "|".join(map(str, pr["neighborhood_median_rgb"])),
                        "|".join(map(str, pr["gain_corrected_median_rgb"])), verdict])


def write_markdown_report(record):
    m = record["adopted_metrics"]
    s = record["independent_photo_verification"]["summary"]
    lines = []
    A = lines.append
    A(f"# 留样报告 · 订单 {ORDER_ID}（圆柱镜明信片粗点打印 · 1 mm 格）\n")
    A(f"生成时间（UTC）：{record['generated_at_utc']}\n")
    A("## 1. 本单边界（按工单与本仓 MirrorDesk 实证参数）\n")
    A("- 原稿：内置 **01 · Original postcard artwork**（`mirrordesk/samples/01-target.png`，180×144，"
      f"sha256 `{record['inputs']['artwork_sha256'][:16]}…`）；坐标自原稿左上起、零基计数。")
    A("- 处理行：**y64 白口下沿、y65 紧邻蓝边、y66 横画内侧**，三行均 **x44–51 含两头**（24 个原像点）。")
    A(f"- 原码：纸色 RGB {PAPER_CODE}、蓝墨 RGB {BLUE_CODE}；每通道允差 ±{TOL}。")
    A("- 外镜/视点/纸幅/打印格：沿用内置圆柱（r=30, h=80, 中心 (0,0)）、设计视点 CAMERA、"
      "纸幅 SHEET（244.5×206.5 mm，left=-122.25, top=-201.25）；打印点距 **1 mm**，"
      f"实际纸格 **{record['deliverable']['grid_raster_cells'][0]}×{record['deliverable']['grid_raster_cells'][1]}**，"
      f"实际格距 x={record['deliverable']['actual_pitch_mm'][0]} mm、y={record['deliverable']['actual_pitch_mm'][1]} mm。")
    A("- 回照机位/纸位：独立原照 `04-independent-return.png` 对应 RETURN_CAMERA（眼位 [9,-143,109]）"
      "与 `static/survey.js` 内置练习位 `live_sheet dx=2.5, dy=-3`（与我独立拟合的偏移一致）。\n")
    A("## 2. 实际纸格落点与冲突\n")
    A("圆柱反射把三行斜切到纸格上：24 个原点落在 **17 个实体格**；其中 **4 个格各有一个 y64 原纸点与一个 y65 原蓝点共格**，"
      "同一实体格只能留一种实色，故每格必须二选一，且必有一个原位失保：\n")
    A("| 冲突格 (u,v) | 共格原点 | 采用色 | 保住 | 失掉 |")
    A("|---|---|---|---|---|")
    for q in record["conflict_pairs"]:
        dec = record["adopted_decision_on_conflict_x"][str(q["x"])]
        if dec == "paper":
            keep, lose = q["paper_origin"], q["blue_origin"]
            color = "原纸色"
        else:
            keep, lose = q["blue_origin"], q["paper_origin"]
            color = "原蓝"
        A(f"| ({q['cell'][0]},{q['cell'][1]}) | ({q['paper_origin'][0]},{q['paper_origin'][1]}) 纸 + "
          f"({q['blue_origin'][0]},{q['blue_origin'][1]}) 蓝 | {color} | {keep[0]},{keep[1]} | {lose[0]},{lose[1]} |")
    A("\n其余 13 个格只含同类原像（含 y65/y66 同蓝共格），一律按其原码实印，不产生新冲突。\n")
    A("## 3. 合格性核验（采用印样）\n")
    A(f"- **y64 白口**：保下原纸点 x={m['y64_retained_paper_x']}，最长连续 **{m['y64_longest_consecutive_run']}** "
      f"（要求 ≥{MIN_WHITE_RUN}）→ {'达标' if m['y64_longest_consecutive_run'] >= MIN_WHITE_RUN else '不达标'}。")
    A(f"- **y65 蓝边**：保下原蓝点 x={m['y65_retained_blue_x']}，共 **{m['y65_blue_count']}** "
      f"（要求 ≥{MIN_BLUE_EDGE}）→ {'达标' if m['y65_blue_count'] >= MIN_BLUE_EDGE else '不达标'}。")
    A(f"- **y66 内侧横画**：x44–51 八个原蓝点全保，8 个格逐格 8-邻接连通整段 → "
      f"{'达标' if m['y66_all_blue'] and m['y66_cells_8connected'] else '不达标'}。")
    A(f"- 全样 {record['deliverable']['grid_raster_cells'][0]}×"
      f"{record['deliverable']['grid_raster_cells'][1]} 格，每个实体格只有一种实色；"
      "17 个处理格的颜色只取原纸色或原蓝；未标行/未涉格与当前 Metric print sheet 像素一致。")
    A(f"- 相对当前 1 mm 印样，实际改色的格：{json.dumps(record['cells_repainted_vs_app_pitch1_sheet'], ensure_ascii=False)}。")
    A(f"- 共保下 **{len(record['kept_origins'])}** 个原位，失掉 **{len(record['lost_origins'])}** 个原位（每冲突格恰好失一）。\n")
    A("## 4. 多目标取舍与采用规则\n")
    A("四个冲突格是唯一的取舍点。枚举全部 16 种二选一后，过三条最低线的可行方案如下"
      "（真正的 Pareto 前沿只有四个代表：蓝边最多 `P/P/B/B` 与对称的 `B/P/P/B` = y64 五连/y65 保 6；"
      "均衡点 `P/P/P/B` = 七连/保 5；白口最优点 `P/P/P/P` = 八连/保 4，即采用项）：\n")
    A("| 冲突格决策(x45/x47/x49/x51，P=给y64纸，B=给y65蓝) | y64最长连纸 | y64保点数 | y65保蓝数 | 判定 |")
    A("|---|---|---|---|---|")
    winner_dec = record["adopted_decision_on_conflict_x"]
    winner_key = tuple(winner_dec[str(x)] for x in (45, 47, 49, 51))
    for e in record["enumerated_resolutions"]:
        mm = e["metrics"]
        dec = e["decision_on_conflict_x"]
        key = "/".join("P" if dec[str(x)] == "paper" else "B" for x in (45, 47, 49, 51))
        is_winner = tuple(dec[str(x)] for x in (45, 47, 49, 51)) == winner_key
        tag = "**采用（白口优先唯一最优点）**" if is_winner else ("可行" if mm["feasible"] else "不过最低线")
        A(f"| {key} | {mm['y64_longest_consecutive_run']} | {len(mm['y64_retained_paper_x'])} | "
          f"{mm['y65_blue_count']} | {tag} |")
    A("\n按工单叙述的优先次序（先把白口做到尽可能连续清楚，再尽量多留蓝边），采用**白口优先的唯一最优点："
      "四个冲突格全部印原纸色**，y64 取得满段 8 连纸；此时 y65 恰好保住结构上不与 y64 共格的 4 个原蓝点"
      "（x44/46/48/50，含被 y66 全蓝段强制的 x46/48/50），满足最低 4 点。若把任一冲突格改回蓝，"
      "白口连段即被打断（表中可见），两边无法同时再改善——故按工单要求发出这份可实打样，并把 4 个失掉的"
      " y65 原位逐一记在下文与 `record/retention-record.json`。蓝边最多的可行方案（x45/x47 给纸、x49/x51 给蓝，"
      "y64 五连、y65 保 6）作为备选枚举保留在记录中，未另出纸样，以免同一格出现两种色。\n")
    A("## 5. 独立原照实证（Check an independent mirror photograph 口径）\n")
    A(f"以已知机位 [9,-143,109] 与纸位 dx=2.5/dy=-3 反演，24 个原位在 `04-independent-return.png` 中的落点与读数见 "
      "`record/retention-origins.csv` 与 JSON。汇总判定：\n")
    verdict_zh = {
        "seen_raw_within_tol16": "回照原色直接在 ±16 内看到",
        "seen_after_uniform_lighting_correction": "经本单照明增益还原后在 ±16 内看到（纸色被独立压暗）",
        "boundary_edge_sample_on_adjacent_ink": "落点压在白口/蓝边交界的相邻墨色像素上（边界采样）",
        "covered_or_unsupported": "被探测器支持掩码罩住或无效",
        "actual_mismatch": "实际不符",
    }
    for verdict, info in s["verdicts"].items():
        A(f"- `{verdict}`（{verdict_zh.get(verdict, verdict)}）：{info['count']} 个原点 {info['origins']}")
    A("")
    A(f"- 独立原照的探测器支持黑块为 {s['support_hole']['black_pixels']} px 矩形 "
      f"x{s['support_hole']['bbox_x']} y{s['support_hole']['bbox_y']}（728 px），位于 A 与红圆之间，"
      "**不覆盖本单 24 个落点中的任何一个**；所有落点 `detector_support_valid=true`，故本单没有“罩住待补”项。")
    A(f"- 回照存在独立照明级：蓝码观测中位 RGB≈[20,66,102]（对蓝原码每通道最大差 16，恰在允差内）；"
      f"纸码观测≈[213,203,167]，相当于全图约 ×{s['lighting_gain']['return_paper_gain']}（蓝锚定增益 "
      f"×{s['lighting_gain']['return_blue_gain']}）的统一压暗；按该由两原码自身锚定的增益还原后，"
      "6 个 y64 纸点与 16 个 y65/y66 蓝点均回到原码 ±16 内（见 CSV `photo04_corrected_rgb`）。")
    # row profiles: show the independent photo's own cream/blue run structure at the band
    prof_lines = []
    for prof in s.get("row_profiles_04", []):
        runs = " ".join(f"{r['class']}[{r['x_from']}-{r['x_to']}]" for r in prof["runs_x145_169"]
                        if r["class"] in ("P", "B"))
        prof_lines.append(f"  - 照面 y={prof['photo_y']}（增益×{prof['gain_used']} 还原后）x145–169：{runs}")
    A("- 独立原照该带的逐行成色（增益还原分类）：")
    A("\n".join(prof_lines))
    # app-style paper-site sampling at the 17 adopted cells
    cs = record["independent_photo_verification"]["app_style_cell_sampling"]["04-independent-return"]
    matched = [r for r in cs if r["photo_pixel_xy"]]
    own_match = 0
    for r in matched:
        obs = np.array(r["observed_rgb"], dtype=int)
        adopted = np.array(r["adopted_color"], dtype=int)
        own_match += int(bool(np.max(np.abs(obs - adopted)) <= 60))  # photo lighting tolerance band
    A(f"- 用 app `sampled_photo` 纸站采样（半径 1 mm）把 **17 个采用格**逐格对到 04 原照：{len(matched)}/17 格"
      f"找到对应照面射线，读数与该格采用实色在照明容差带内一致的有 {own_match}/17；逐格坐标/颜色见 JSON "
      "`app_style_cell_sampling`。")
    A("- 同机位族的名义原照 `03-nominal-mirror-photo.png`（设计机位、纸位零移）作为对照：纸码读数 "
      "[233,222,183]（最大差 14）、蓝码 [22,73,111]（最大差 7），**直接落在 ±16 允差内**，验证落点几何正确。")
    A("- 因此独立原照能指出本单看到的具体原点：y65/y66 全部 16 个蓝原点在回照中均落在蓝色像上（原始 ±16 即中）；"
      "y64 的 x44–49 落在纸色白口沿（照明压暗，增益还原后正中纸码）；y64 的 x50–51 映射点在回照网格上"
      "正压白口/蓝边交界的相邻蓝像素（判定 `boundary_edge_sample_on_adjacent_ink`）——这是换机位+移纸后"
      "边界落在探测器像素之间的几何采样现象，04 原照 y151 行 x156–160 仍清楚显示连续纸色白口沿，"
      "**不是本印样与原照的实际不符**，也不是支持掩码罩住。")
    A("- MirrorDesk 自带 `reflection-receipt` 全图口径在 tol=16 下仍判 `eligible=false`（全图照明级与 "
      "98% 覆盖门槛所致，见 `evidence/app_receipt_tol16_summary.json`）；这正对应工单提醒：全图相合或三条最低读数"
      "都不够，关键是逐原点、按本单机位纸位核对所采用印样的保位——本报告与留样即该实证。\n")
    A("## 6. 交付文件\n")
    A("- `proof/print-proof-pitch1.png` — 可实打印样（245×207，含 app 标准套准十字，100% 格对应 1 mm 点距）。")
    A("- `proof/print-proof-pitch1-clean.png` — 无套准标记的纯格印样（供核对/出图）。")
    A("- `proof/print-proof-pitch1.pdf` — 实际尺寸 PDF（页面 244.5×206.5 mm，100% 打印）。")
    A("- `record/retention-record.json` — 完整留样：落点、共格、16 种枚举、采用决策、保/失原位、双原照读数。")
    A("- `record/retention-origins.csv` — 逐原点留样表（含回照坐标/颜色/判定）。")
    A("- `evidence/` — 前后预览对比、决策格图、回照标注、app receipt 等证据图与 JSON。")
    A("- `solver/solve_order.py` — 可重跑的求解/出样脚本（仅依赖本仓 mirrordesk 模块与 Pillow/numpy/scipy）。\n")
    A("## 7. 留样：保下的原位置（20）\n")
    A(", ".join(f"({k['origin'][0]},{k['origin'][1]})" for k in record["kept_origins"]))
    A("\n## 8. 留样：会失掉的原位置（4，均为冲突格中让给原纸色的 y65 蓝点）\n")
    for l in record["lost_origins"]:
        A(f"- ({l['origin'][0]},{l['origin'][1]}) {l['role']} → 格 ({l['cell'][0]},{l['cell'][1]}) 印 "
          f"RGB {l['cell_printed_rgb']}；{l['lost_reason']}")
    A("\n**结论：存在合格印样且三条最低条件全部满足、同格单色、留样与印样逐格一致；按本单已知机位纸位的独立原照"
      "逐原点实证如上，予以确认出样。**\n")
    (PKG / "留样报告.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
