"""Compare two measured mirror photographs on the physical printed sheet."""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .optics import Cylinder, Sheet, pixel_grid, trace
from .press import make_plate
from .proof import minimum_observation, placed_sheet, rgba_png
from .values import InputError, value_range


@dataclass(frozen=True)
class SampledPaper:
    observed: np.ndarray
    pixels: np.ndarray
    colors: np.ndarray
    distance: np.ndarray


@dataclass(frozen=True)
class SharedPaper:
    first: SampledPaper
    repeat: SampledPaper
    comparable: np.ndarray
    first_only: np.ndarray
    repeat_only: np.ndarray
    delta: np.ndarray
    limit: float
    sheet: Sheet

    @property
    def changed(self):
        return self.comparable & (np.max(np.abs(self.delta), axis=-1) > self.limit)

    def rows(self, pitch):
        points = self.sheet.raster(self.comparable.shape)
        rows = []
        for v in range(0, len(points), pitch):
            for u in range(0, points.shape[1], pitch):
                a, b = self.first.observed[v, u], self.repeat.observed[v, u]
                if not (a or b):
                    continue
                direct = {
                    "paper_xy_mm": points[v, u].round(4).tolist(),
                    "first_original_xy": self.first.pixels[v, u].tolist() if a else None,
                    "repeat_original_xy": self.repeat.pixels[v, u].tolist() if b else None,
                    "first_distance_mm": round(float(self.first.distance[v, u]), 5) if a else None,
                    "repeat_distance_mm": round(float(self.repeat.distance[v, u]), 5) if b else None,
                    "first_rgb": self.first.colors[v, u].tolist() if a else None,
                    "repeat_rgb": self.repeat.colors[v, u].tolist() if b else None,
                    "repeat_minus_first_rgb": self.delta[v, u].tolist() if a and b else None,
                    "state": "paired original points" if a and b else "first only" if a else "repeat only",
                }
                rows.append(direct)
        return rows

    def statistics(self):
        return {"paper_sites_in_both": int(self.comparable.sum()), "paper_sites_in_first_only": int(self.first_only.sum()),
                "paper_sites_in_repeat_only": int(self.repeat_only.sum()), "changed_paired_sites": int(self.changed.sum()),
                "difference_limit": self.limit, "paper_grid_columns": self.comparable.shape[1],
                "paper_grid_rows": self.comparable.shape[0]}


def sampled_photo(photo, camera, mirror, placed_sheet, query, radius, physical_ink):
    native = pixel_grid(photo.shape)
    paths = trace(camera, mirror, placed_sheet, native, photo.shape)
    original = paths.printable & photo.valid
    shape = query.shape[:-1]
    observed = np.zeros(shape, dtype=bool)
    pixels = np.full((*shape, 2), -1, dtype=np.int32)
    codes = np.zeros((*shape, 3), dtype=np.uint8)
    distance = np.full(shape, np.inf)
    if not np.any(original) or not np.any(physical_ink):
        return SampledPaper(observed, pixels, codes, distance)
    distances, indices = cKDTree(paths.local[original]).query(query[physical_ink], workers=1)
    mask = np.isfinite(distances) & (distances <= radius)
    observed[physical_ink] = mask
    distance[physical_ink] = distances
    pixels[observed] = native[original][indices[mask]]
    codes[observed] = photo.rgb[original][indices[mask]]
    return SampledPaper(observed, pixels, codes, distance)


def shared_paper(first, repeat, artwork, options):
    originals = [frame.metadata.original_sha256 for frame in (first, repeat, artwork)]
    if len(set(originals)) != len(originals):
        raise InputError("This comparison needs two independent camera files and the separate artwork.")
    plate, _ = make_plate(artwork, options)
    points = plate.sheet.raster(plate.shape)
    cylinder = Cylinder.read(options.get("mirror"))
    cap1 = minimum_observation(first, options | {"observation_camera": options.get("reference_camera")})
    cap2 = minimum_observation(repeat, options)
    sheet1 = placed_sheet(plate.sheet, options.get("reference_sheet"))
    sheet2 = placed_sheet(plate.sheet, options.get("live_sheet"))
    radius = value_range(options.get("pair_sample_radius_mm", .72), "Maximum original ray distance from paper site", .05, 10)
    limit = value_range(options.get("colour_tolerance", 28), "Reportable channel-code departure", 0, 200)
    a = sampled_photo(first, cap1, cylinder, sheet1, points, radius, plate.ink)
    b = sampled_photo(repeat, cap2, cylinder, sheet2, points, radius, plate.ink)
    delta = b.colors.astype(np.int16) - a.colors
    return SharedPaper(a, b, a.observed & b.observed, a.observed & ~b.observed, b.observed & ~a.observed,
                       delta, limit, plate.sheet)


def first_native_planes(comparison, shape):
    measured_count = np.zeros(shape, dtype=np.uint32)
    channel_max = np.zeros(shape, dtype=np.uint8)
    xy = comparison.first.pixels[comparison.comparable]
    region = (xy[:, 1], xy[:, 0])
    np.add.at(measured_count, region, 1)
    np.maximum.at(channel_max, region, np.max(np.abs(comparison.delta[comparison.comparable]), axis=-1).astype(np.uint8))
    support = measured_count > 0
    only = comparison.first.pixels[comparison.first_only]
    gaps = np.zeros(shape, dtype=bool)
    gaps[only[:, 1], only[:, 0]] = True
    return {"main": np.where(support, channel_max, np.nan), "support": support,
            "unusual": support & (channel_max > comparison.limit), "gaps": gaps & ~support}


def shared_plot(comparison):
    image = np.full((*comparison.comparable.shape, 3), [246, 243, 231], dtype=np.uint8)
    image[comparison.first_only] = (79, 135, 167)
    image[comparison.repeat_only] = (211, 168, 62)
    image[comparison.comparable] = (77, 146, 119)
    image[comparison.changed] = (187, 79, 66)
    return rgba_png(image)
