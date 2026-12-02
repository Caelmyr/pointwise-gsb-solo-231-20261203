"""Normal workbench operations exposing physical print decisions and camera readback."""

import numpy as np

from .calibration import footprint, native_reflected_landmark, read_paper
from .colour import luminance_from_frame
from .comparison import first_native_planes, shared_paper, shared_plot
from .optics import Camera, Cylinder, REASONS, Sheet, describe_path, pixel_grid, trace
from .press import make_plate, press_marks, print_pdf, print_png, reflected_preview
from .proof import minimum_observation, placed_sheet, receive, receipt_image, rgba_png
from .values import InputError, sequence, value_range


CORE = {
    "paper-register": ["Register the printed ruler", "Setup", 1, "none", "selection", "mm"],
    "mirror-footprint": ["Measure mirror base footprint", "Setup", 1, "none", "selection", "mm"],
    "ray-walk": ["Trace mirror rays from artwork", "Design", 1, "line", "path", "mm"],
    "layout-coverage": ["Check printable artwork coverage", "Design", 1, "none", "gaps", "artwork px"],
    "press-sheet": ["Make the metric print sheet", "Design", 1, "none", "selection", "mm"],
    "mirror-proof": ["Preview the reflected artwork", "Design", 1, "none", "selection", "view px"],
    "print-provenance": ["Read paper sites back to the artwork", "Design", 1, "none", "selection", "sheet mm"],
    "native-reflection": ["Locate a measured reflection on paper", "Camera proof", 1, "point", "selection", "mm"],
    "reflection-receipt": ["Check an independent mirror photograph", "Camera proof", 2, "none", "unusual", "channel code"],
    "reflection-review": ["Compare camera evidence on the paper", "Camera proof", 3, "none", "unusual", "source px"],
}

ARTIFACTS = {
    "press-sheet": ("print.png", "print.pdf"),
    "mirror-proof": ("reflection.png",),
    "reflection-receipt": ("receipt.png",),
    "reflection-review": ("paper-comparison.png",),
}


def _source_planes(frame, selection=None, *, missed=None):
    light, support = luminance_from_frame(frame)
    planes = {"main": np.where(support, light, np.nan), "support": support}
    if selection is not None:
        planes["selection"] = selection & support
    if missed is not None:
        planes["gaps"] = missed
    return planes


def _marks(frame, rows, label):
    result = np.zeros(frame.shape, dtype=bool)
    for row in rows:
        point = row.get(label)
        if point is None or row.get("status") in {"unobserved", "wrong ink", "missing"}:
            continue
        x, y = (int(round(v)) for v in point)
        if 0 <= x < frame.shape[1] and 0 <= y < frame.shape[0]:
            result[max(0, y-2):y+3, max(0, x-2):x+3] = True
    return result


def _report(operation, stats, message, **properties):
    return {"title": CORE[operation][0], "statistics": stats, "legend": message, **properties}


def ruler(frame, options):
    checked = read_paper(frame, options)
    details = checked.public()
    residual = value_range(options.get("check_tolerance_mm", .7), "Allowed independent ruler error", .01, 30)
    return _report("paper-register", {"fit_marks": sum(r["used_for_fit"] and r["valid"] for r in checked.calibration),
                                       "held_out_marks": sum(not r["used_for_fit"] and r["valid"] for r in checked.calibration),
                                       "held_out_error_mm": checked.max_error_mm, "passes": checked.max_error_mm <= residual},
                   "The checked mark was photographed and was not used to fit the ruler.",
                   ruler_marks=checked.calibration, guidance=details,
                   decision={"usable": checked.max_error_mm <= residual, "reason": "Independent ruler mark fits the physical scale." if checked.max_error_mm <= residual else "The independent ruler mark exceeds the stated scale tolerance."}), _source_planes(frame, _marks(frame, checked.calibration, "native_xy"))


def base(frame, options):
    statistics, readings = footprint(frame, options)
    return _report("mirror-footprint", statistics, "The circle is fitted to the original visible outside base marks alone.",
                   base_edge=readings, decision={"usable": statistics["agrees_with_marked_radius"],
                                                "reason": "Observed base agrees with the marked radius." if statistics["agrees_with_marked_radius"] else "The observed base does not agree with the marked radius."}), _source_planes(frame, _marks(frame, readings, "native_xy"))


def _sites(frame, options):
    if frame.shape[0] < 3 or frame.shape[1] < 3:
        raise InputError("Open a readable artwork.")
    raw = options.get("points") or [[frame.shape[1]*.26, frame.shape[0]*.37],
                                    [frame.shape[1]*.73, frame.shape[0]*.66]]
    positions = []
    for point in sequence(raw, "Points on the artwork", 2, 40):
        x, y = sequence(point, "Artwork coordinate", 2, 2)
        positions.append((value_range(x, "Artwork X", 0, frame.shape[1]-1),
                          value_range(y, "Artwork Y", 0, frame.shape[0]-1)))
    return np.asarray(positions)


def rays(frame, options):
    positions = _sites(frame, options)
    cylinder = Cylinder.read(options.get("mirror"))
    camera = Camera.read(options.get("design_camera"))
    sheet = Sheet.read(options.get("sheet"))
    trace_result = trace(camera, cylinder, sheet, positions, frame.shape)
    rows = []
    for index, (x, y) in enumerate(positions):
        u, v = int(round(x)), int(round(y))
        row = {"native_xy": [u, v], "source_measured": bool(frame.valid[v, u]), **describe_path(trace_result, index)}
        if not row["source_measured"]:
            row["printable"] = False
            row["status"] = "Artwork source pixel is unavailable"
        rows.append(row)
    selections = _marks(frame, rows, "native_xy")
    planes = _source_planes(frame)
    planes["path"] = selections & frame.valid
    return _report("ray-walk", {"artwork_stations": len(rows), "printable_stations": sum(row["printable"] for row in rows)},
                   "Each sourced mark shows the actual reflected model ray and its intersection with the paper.", rays=rows), planes


def coverage(frame, options):
    cylinder = Cylinder.read(options.get("mirror"))
    camera = Camera.read(options.get("design_camera"))
    sheet = Sheet.read(options.get("sheet"))
    result = trace(camera, cylinder, sheet, pixel_grid(frame.shape), frame.shape)
    rows = [{"classification": REASONS[reason], "original_pixels": int(((result.reason == reason) & frame.valid).sum())}
            for reason in REASONS]
    rows.append({"classification": "Artwork original unavailable", "original_pixels": int((~frame.valid).sum())})
    visible = result.printable & frame.valid
    return _report("layout-coverage", {"printable_original_pixels": int(visible.sum()), "blocked_original_pixels": int((frame.valid & ~visible).sum()),
                                       "source_unavailable": int((~frame.valid).sum())},
                   "Loss outside the mirror height or print sheet is separate from an unavailable artwork pixel.", coverage=rows), \
        _source_planes(frame, visible, missed=(~visible))


def print_operation(frame, options):
    plate, paths = make_plate(frame, options)
    return _report("press-sheet", plate.statistics, "Download the metric PDF and print at actual size. Blank regions lie outside the calculated image footprint.",
                   register_marks=press_marks(plate), artifacts=list(ARTIFACTS["press-sheet"])), \
        _source_planes(frame, paths.printable, missed=frame.valid & ~paths.printable)


def _resolution(frame, options):
    w = int(value_range(options.get("preview_width", frame.shape[1]), "Reflected preview width", 20, 800))
    h = int(value_range(options.get("preview_height", frame.shape[0]), "Reflected preview height", 20, 800))
    return h, w


def preview_view(frame, options):
    plate, paths = make_plate(frame, options)
    camera = Camera.read(options.get("view_camera") or options.get("design_camera"))
    image, visible, usable = reflected_preview(plate, camera, Cylinder.read(options.get("mirror")), _resolution(frame, options))
    statistics = {"expected_view_pixels": int(usable.sum()), "preview_width": image.shape[1], "preview_height": image.shape[0],
                  "outside_mirror_view_pixels": int((~visible.mirror_visible).sum())}
    return _report("mirror-proof", statistics, "This image predicts a view from the entered station. It is not a camera original.",
                   artifacts=list(ARTIFACTS["mirror-proof"])), _source_planes(frame, paths.printable)


def provenance(frame, options):
    plate, _ = make_plate(frame, options)
    paper = plate.sheet
    built_in = [[-51, -123], [54, -123], [0, -80], [0, 0]]
    rows = []
    for point in sequence(options.get("paper_points_mm", built_in), "Paper positions", 1, 40):
        x, y = sequence(point, "Paper point in millimetres", 2, 2)
        x = value_range(x, "Paper X", -1300, 1300)
        y = value_range(y, "Paper Y", -1300, 1300)
        location = paper.lookup(np.array([x, y]), plate.shape)
        u, v = (int(np.floor(q + .5)) for q in location)
        assigned = (0 <= u < plate.shape[1] and 0 <= v < plate.shape[0] and bool(plate.ink[v, u]))
        rows.append({"paper_xy_mm": [x, y], "sheet_pixel_xy": [u, v] if assigned else None,
                     "native_xy": plate.source_coordinates[v, u].tolist() if assigned else None,
                     "native_rgb": plate.rgb[v, u].tolist() if assigned else None,
                     "status": "measured" if assigned else "No allocated artwork at this paper site"})
    return _report("print-provenance", {"queried_paper_points": len(rows), "with_original_artwork": sum(row["native_xy"] is not None for row in rows)},
                   "The identified print pixel names the original artwork location used in the print.", coordinates=rows), \
        _source_planes(frame, _marks(frame, rows, "native_xy"))


def observed_ray(frame, options):
    selected = options.get("points") or [[frame.shape[1]/2, frame.shape[0]/2]]
    rows = [native_reflected_landmark(frame, point, options) for point in sequence(selected, "Native reflection points", 1, 32)]
    valid = sum(bool(row["native_rgb"] is not None and row["printable"]) for row in rows)
    display = [{**row, "status": "measured" if row["native_rgb"] is not None else "missing"} for row in rows]
    return _report("native-reflection", {"requested_positions": len(rows), "supported_paper_positions": valid},
                   "The reported RGB comes from the camera original. The paper position is a geometric back-trace.",
                   rays=rows), _source_planes(frame, _marks(frame, display, "native_xy"))


def check(photo, artwork, options):
    evidence = receive(photo, artwork, options)
    return _report("reflection-receipt", evidence.summary, "Missing support is independent of disagreement with modeled ink.",
                   inspection_tiles=evidence.rows, artifacts=list(ARTIFACTS["reflection-receipt"]),
                   decision={"usable": evidence.summary["eligible"], "reason": evidence.summary["outcome"]}), \
        {"main": evidence.difference, "support": evidence.measured, "unusual": evidence.changed, "gaps": evidence.support_mask}


def review(first, repeat, artwork, options):
    comparison = shared_paper(first, repeat, artwork, options)
    stride = int(value_range(options.get("report_stride", 24), "Paper report stride", 8, 200))
    return _report("reflection-review", comparison.statistics(),
                   "Green: both originals. Red: measured disagreement. Blue: first only. Gold: repeat only.",
                   paper_sites=comparison.rows(stride), artifacts=list(ARTIFACTS["reflection-review"])), \
        first_native_planes(comparison, first.shape)


HANDLERS = {"paper-register": ruler, "mirror-footprint": base, "ray-walk": rays, "layout-coverage": coverage,
            "press-sheet": print_operation, "mirror-proof": preview_view, "print-provenance": provenance,
            "native-reflection": observed_ray, "reflection-receipt": check, "reflection-review": review}


def retained_options(operation, frames, options):
    if operation not in CORE or operation in {"paper-register", "mirror-footprint"}:
        return options
    settings = dict(options)
    settings["mirror"] = Cylinder.read(options.get("mirror")).public()
    settings["sheet"] = Sheet.read(options.get("sheet")).public()
    if operation != "native-reflection":
        settings["design_camera"] = Camera.read(options.get("design_camera")).public()
    if operation in {"native-reflection", "reflection-receipt", "reflection-review"}:
        observed = frames[1] if operation == "reflection-review" else frames[0]
        settings["observation_camera"] = minimum_observation(observed, options).public()
        settings["live_sheet"] = placed_sheet(Sheet.read(settings["sheet"]), options.get("live_sheet")).public()
    if operation == "reflection-review":
        first = {"observation_camera": options.get("reference_camera")}
        settings["reference_camera"] = minimum_observation(frames[0], first).public()
        settings["reference_sheet"] = placed_sheet(Sheet.read(settings["sheet"]), options.get("reference_sheet")).public()
    if operation == "mirror-proof":
        settings["view_camera"] = Camera.read(options.get("view_camera") or settings["design_camera"]).public()
    return settings


def artifact(operation, name, frames, options):
    if name not in ARTIFACTS.get(operation, ()):
        raise InputError("This open operation does not produce that artifact.")
    if name == "paper-comparison.png":
        return shared_plot(shared_paper(*frames, options)), "image/png"
    if name == "receipt.png":
        photo, artwork = frames[-2:]
        result = receive(photo, artwork, options)
        return receipt_image(photo, result), "image/png"
    plate, _ = make_plate(frames[0], options)
    if name == "print.pdf":
        return print_pdf(plate), "application/pdf"
    if name == "print.png":
        return print_png(plate), "image/png"
    camera = Camera.read(options.get("view_camera") or options.get("design_camera"))
    cylinder = Cylinder.read(options.get("mirror"))
    reflected, _, _ = reflected_preview(plate, camera, cylinder, _resolution(frames[0], options))
    return rgba_png(reflected), "image/png"
