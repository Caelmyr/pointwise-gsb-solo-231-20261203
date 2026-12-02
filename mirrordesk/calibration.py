"""Read a printed ruler and a circular mirror base from measured original pixels."""

from dataclasses import dataclass

import numpy as np

from .optics import describe_path, Sheet, Cylinder, trace
from .press import sample_frame
from .proof import minimum_observation
from .values import InputError, boolean, mapping, sequence, text_value, value_range


PAPER_MARKS = [
    {"id": "Red P1", "native_xy": [68, 62], "table_xy_mm": [-88, -170], "rgb": [146, 41, 71]},
    {"id": "Green P2", "native_xy": [420, 62], "table_xy_mm": [88, -170], "rgb": [27, 100, 94]},
    {"id": "Blue P3", "native_xy": [88, 318], "table_xy_mm": [-78, -42], "rgb": [27, 87, 148]},
    {"id": "Ruler check", "native_xy": [244, 38], "table_xy_mm": [0, -182], "rgb": [36, 78, 87], "check": True},
]
BASE_MARKS = [[220, 145], [202, 187], [160, 205], [118, 187], [100, 145], [118, 103], [160, 85], [202, 103]]


def point_list(raw, label, n, lower, upper):
    items = sequence(raw, label, n, n)
    return tuple(value_range(item, label, lower, upper) for item in items)


def native_mark(frame, coordinates, expected, tolerance):
    rgb, valid, raw = sample_frame(frame, np.asarray(coordinates, dtype=float))
    ok = bool(valid)
    gap = int(np.max(np.abs(np.asarray(rgb, dtype=np.int16) - expected))) if ok else None
    status = "unobserved" if not ok else "wrong ink" if gap > tolerance else "measured"
    return {"native_xy": raw.tolist() if ok else list(coordinates), "rgb": rgb.tolist() if ok else None,
            "max_channel_difference": gap, "status": status}, status == "measured"


@dataclass(frozen=True)
class PaperRegistration:
    matrix: np.ndarray
    offset: np.ndarray
    calibration: list
    rms_mm: float
    max_error_mm: float

    def public(self):
        extent = np.linalg.svd(self.matrix, compute_uv=False)
        return {"matrix": self.matrix.round(8).tolist(), "offset": self.offset.round(6).tolist(),
                "calibration_rms_mm": self.rms_mm, "independent_max_error_mm": self.max_error_mm,
                "largest_mm_per_px": round(float(extent[0]), 6), "smallest_mm_per_px": round(float(extent[1]), 6)}


def read_paper(frame, options):
    marks = sequence(options.get("paper_marks", PAPER_MARKS), "Printed ruler positions", 4, 28)
    tolerance = value_range(options.get("mark_code_tolerance", 18), "Maximum mark colour departure", 0, 120)
    rows, observed = [], set()
    for value in marks:
        mark = mapping(value, "Printed ruler mark")
        ident = text_value(mark.get("id", ""), "Printed ruler mark name", 58)
        if ident in observed:
            raise InputError("Give every printed ruler mark its own name.")
        observed.add(ident)
        xy = point_list(mark.get("native_xy"), "Ruler original coordinate", 2, -2500, 2500)
        mm = point_list(mark.get("table_xy_mm"), "Measured mark position in millimetres", 2, -1800, 1800)
        expected = point_list(mark.get("rgb"), "Original fiducial RGB", 3, 0, 255)
        row, valid = native_mark(frame, xy, expected, tolerance)
        rows.append({"id": ident, "table_xy_mm": list(mm), "nominal_native_xy": list(xy),
                     "used_for_fit": not boolean(mark.get("check", False), "Independent check mark"),
                     "valid": valid, **row})
    fit = [row for row in rows if row["used_for_fit"] and row["valid"]]
    check = [row for row in rows if not row["used_for_fit"] and row["valid"]]
    if len(fit) < 3:
        raise InputError("Need three photographed ruler marks that match their printed inks.")
    if not check:
        raise InputError("Need a measured ruler mark held out from the fit.")
    points = np.array([row["native_xy"] for row in fit])
    ref = np.array([row["table_xy_mm"] for row in fit])
    middle = points.mean(axis=0)
    basis = np.column_stack((points - middle, np.ones(len(points))))
    scales = np.linalg.svd(basis[:, :2], compute_uv=False)
    if scales[1] < 3 or scales[0] / scales[1] > 35:
        raise InputError("Place the ruler marks so they span two well-separated directions.")
    coef, _, _, _ = np.linalg.lstsq(basis, ref, rcond=None)
    matrix = coef[:2]
    if abs(np.linalg.det(matrix)) < 1e-7:
        raise InputError("The supplied positions do not define a physical sheet plane.")
    offset = coef[2] - middle @ matrix
    errors_cal, errors_other = [], []
    for row in rows:
        location = np.asarray(row["native_xy"]) @ matrix + offset
        error = float(np.linalg.norm(location - row["table_xy_mm"])) if row["valid"] else None
        row["registered_mm"] = location.round(5).tolist() if row["valid"] else None
        row["residual_mm"] = round(error, 6) if error is not None else None
        if error is not None:
            (errors_cal if row["used_for_fit"] else errors_other).append(error)
    return PaperRegistration(matrix, offset, rows, round(float(np.sqrt(np.mean(np.square(errors_cal)))), 6),
                             round(max(errors_other), 6))


def footprint(frame, options):
    raw = sequence(options.get("rim_points", BASE_MARKS), "Outside base edge points", 4, 60)
    expected = point_list(options.get("rim_rgb", [20, 62, 77]), "Base edge RGB", 3, 0, 255)
    tolerance = value_range(options.get("rim_code_tolerance", 20), "Maximum base edge color departure", 0, 120)
    origin = np.array(point_list(options.get("table_origin_px", [160, 145]), "Table zero in original pixels", 2, -3000, 3000))
    pitch = value_range(options.get("gauge_pitch_mm", .5), "Gauge millimetres per original pixel", .01, 12)
    rows = []
    used = set()
    for item in raw:
        xy = point_list(item, "Original edge point", 2, -2800, 2800)
        evidence, valid = native_mark(frame, xy, expected, tolerance)
        pixel = tuple(int(round(v)) for v in evidence["native_xy"])
        if pixel in used:
            raise InputError("The mirror footprint needs distinct native points.")
        used.add(pixel)
        rows.append({**evidence, "table_xy_mm": ((np.asarray(pixel)-origin)*pitch).round(5).tolist() if valid else None})
    points = np.array([row["table_xy_mm"] for row in rows if row["table_xy_mm"] is not None])
    if len(points) < 4:
        raise InputError("Need four independently measured points on the outside base rim.")
    middle = points.mean(axis=0)
    moved = points - middle
    axes = np.linalg.svd(moved, compute_uv=False)
    if axes[-1] <= .02 or axes[0] / axes[-1] > 9:
        raise InputError("Observed points cover too narrow an arc to determine the mirror centre.")
    system = np.column_stack((moved * 2, np.ones(len(moved))))
    fit, _, _, _ = np.linalg.lstsq(system, (moved*moved).sum(axis=1), rcond=None)
    center = fit[:2] + middle
    distances = np.linalg.norm(points - center, axis=1)
    rad = float(np.sqrt(max(fit[2] + np.dot(fit[:2], fit[:2]), 0)))
    expected_radius = value_range(options.get("stated_radius_mm", 30), "Marked outside radius", 5, 350)
    max_error = value_range(options.get("rim_tolerance_mm", .8), "Maximum usable radial fit error", .05, 12)
    for row in rows:
        if row["table_xy_mm"] is None:
            row["residual_mm"] = None
        else:
            row["residual_mm"] = round(float(np.linalg.norm(np.asarray(row["table_xy_mm"]) - center) - rad), 6)
    max_delta = float(np.max(np.abs(distances - rad)))
    total_arc = np.degrees(np.sort(np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])))
    traced_arc = 360 - np.diff(np.r_[total_arc, total_arc[0] + 360]).max()
    agrees = max_delta <= max_error and abs(expected_radius - rad) <= max_error
    return {"centre_x_mm": round(float(center[0]), 6), "centre_y_mm": round(float(center[1]), 6),
            "radius_mm": round(rad, 6), "edge_points_used": len(points), "observed_arc_deg": round(float(traced_arc), 6),
            "maximum_radial_residual_mm": round(max_delta, 6), "agrees_with_marked_radius": bool(agrees)}, rows


def native_reflected_landmark(frame, original_point, options):
    position = point_list(original_point, "Original photograph point", 2, -3000, 3000)
    camera = minimum_observation(frame, options)
    mirror = Cylinder.read(options.get("mirror"))
    sheet = Sheet.read(options.get("live_sheet") or options.get("sheet"))
    value, supported, center = sample_frame(frame, np.asarray(position))
    coords = trace(camera, mirror, sheet, np.asarray(position), frame.shape)
    return {"native_xy": center.tolist() if bool(supported) else list(position),
            "native_rgb": value.tolist() if bool(supported) else None,
            "observation": "Measured original" if bool(supported) else "No measurement at this detector point",
            **describe_path(coords)}
