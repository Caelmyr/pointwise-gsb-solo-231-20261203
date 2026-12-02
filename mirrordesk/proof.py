"""Source-linked appearance proofs for a planned and a photographed mirror setup."""

from dataclasses import dataclass
from io import BytesIO

import numpy as np
from PIL import Image

from .optics import Camera, Cylinder, RETURN_CAMERA, Sheet, pixel_grid, trace
from .press import make_plate, sample_ink
from .values import InputError, mapping, value_range


@dataclass(frozen=True)
class Comparison:
    difference: np.ndarray
    expected_art: np.ndarray
    measured: np.ndarray
    changed: np.ndarray
    summary: dict
    rows: list

    @property
    def support_mask(self):
        return self.expected_art & ~self.measured


def minimum_observation(frame, options):
    raw = options.get("observation_camera") or options.get("capture_camera")
    if raw is None and frame.metadata.specimen_part == "returned" and frame.metadata.synthetic:
        raw = RETURN_CAMERA
    return Camera.read(raw, capture=True)


def placed_sheet(base, placement):
    return Sheet.read(base.public() | mapping(placement or {}, "Observed paper placement"))


def receive(photo, artwork, options):
    if photo.metadata.original_sha256 == artwork.metadata.original_sha256:
        raise InputError("Supply a separate reflected camera original and target artwork.")
    cylinder = Cylinder.read(options.get("mirror"))
    camera = minimum_observation(photo, options)
    plate, _ = make_plate(artwork, options)
    live = placed_sheet(plate.sheet, options.get("live_sheet"))
    paths = trace(camera, cylinder, live, pixel_grid(photo.shape), photo.shape)
    expected, ink = sample_ink(plate, paths.local)
    expected_art = paths.printable & ink
    measured = expected_art & photo.valid
    discrepancy = np.max(np.abs(photo.rgb.astype(np.int16) - expected.astype(np.int16)), axis=-1)
    cutoff = value_range(options.get("colour_tolerance", 28), "Maximum original channel difference", 0, 200)
    min_support = value_range(options.get("required_observed", .98), "Minimum observed fraction of reflected artwork", .01, 1)
    max_change = value_range(options.get("maximum_changed", .09), "Maximum disagreeing fraction of measured reflection", 0, 1)
    changed = measured & (discrepancy > cutoff)
    support = int(measured.sum())
    model = int(expected_art.sum())
    median = float(np.median(discrepancy[measured])) if support else None
    p90 = float(np.quantile(discrepancy[measured], .90)) if support else None
    coverage = support / model if model else 0.
    change = float(changed.sum()/support) if support else 0.
    eligible = model > 0 and coverage >= min_support and change <= max_change
    if model == 0:
        outcome = "No printable artwork is expected in this camera view"
    elif coverage < min_support:
        outcome = "Independent reflection has missing measured pixels"
    elif change > max_change:
        outcome = "Measured reflection differs from the print proof"
    else:
        outcome = "Measured reflection matches within the stated limits"
    summary = {"predicted_reflection_pixels": model, "paired_original_pixels": support,
               "unobserved_reflection_pixels": model - support, "disagreeing_original_pixels": int(changed.sum()),
               "measured_fraction": round(coverage, 6), "disagreeing_fraction": round(change, 6),
               "median_channel_delta": round(median, 5) if median is not None else None,
               "p90_channel_delta": round(p90, 5) if p90 is not None else None,
               "required_observed": min_support, "maximum_changed": max_change, "colour_tolerance": cutoff,
               "outcome": outcome, "eligible": eligible}
    rows = tile_rows(photo, expected_art, measured, changed, options)
    return Comparison(np.where(measured, discrepancy.astype(float), np.nan), expected_art, measured,
                      changed, summary, rows)


def tile_rows(photo, expected, accepted, changed, options):
    length = int(value_range(options.get("review_cell_px", 48), "Original inspection patch width", 16, 200))
    rows = []
    for v in range(0, photo.shape[0], length):
        for u in range(0, photo.shape[1], length):
            hit = np.s_[v:v+length, u:u+length]
            planned = int(expected[hit].sum())
            if not planned:
                continue
            support = int(accepted[hit].sum())
            drift = int(changed[hit].sum())
            rows.append({"original_x": u, "original_y": v, "width_px": min(length, photo.shape[1]-u),
                         "height_px": min(length, photo.shape[0]-v), "expected_pixels": planned,
                         "native_pixels": support, "missing_pixels": planned-support, "changed_pixels": drift})
    return rows


def receipt_image(photo, comparison):
    image = photo.rgb.astype(float)
    red = np.array([238, 91, 65.])
    image[comparison.changed] = .52 * image[comparison.changed] + .48 * red
    row, col = np.indices(photo.shape)
    lost = comparison.support_mask
    image[lost] = (67, 72, 85)
    hatch = lost & (((row+col) % 9) < 3)
    image[hatch] = (200, 178, 106)
    image[~photo.valid & ~lost] = (60, 65, 76)
    return rgba_png(np.clip(np.rint(image), 0, 255).astype(np.uint8))


def rgba_png(values):
    target = BytesIO()
    Image.fromarray(values).save(target, "PNG", compress_level=6)
    return target.getvalue()

