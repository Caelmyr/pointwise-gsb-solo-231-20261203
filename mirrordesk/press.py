"""Project supported artwork onto a flat sheet and deliver a metric print."""

from dataclasses import dataclass
from io import BytesIO
from math import ceil
from zlib import compress

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from .optics import Camera, Cylinder, Sheet, pixel_grid, trace
from .values import InputError, value_range


MAX_OUTPUT_PIXELS = 1_900_000
MAX_OUTPUT_EDGE = 1900
MAX_SAMPLES = 420_000


@dataclass(frozen=True)
class Plate:
    rgb: np.ndarray
    ink: np.ndarray
    source_coordinates: np.ndarray
    sheet: Sheet
    pitch: float
    statistics: dict

    @property
    def shape(self):
        return self.ink.shape


def raster_shape(sheet, pitch):
    width, height = ceil(sheet.width / pitch), ceil(sheet.height / pitch)
    if width > MAX_OUTPUT_EDGE or height > MAX_OUTPUT_EDGE or width * height > MAX_OUTPUT_PIXELS:
        raise InputError("Choose a coarser print pitch or a smaller sheet. The output exceeds 1.9 million pixels or 1900 pixels per side.")
    return height, width


def sample_frame(frame, coordinates):
    """Read nearest original pixel centers using the separate source support."""
    x, y = np.moveaxis(coordinates, -1, 0)
    shape = frame.shape
    finite = np.isfinite(x) & np.isfinite(y)
    xi = np.floor(np.where(finite, x, 0) + .5).astype(np.int64)
    yi = np.floor(np.where(finite, y, 0) + .5).astype(np.int64)
    inside = finite & (xi >= 0) & (yi >= 0) & (xi < shape[1]) & (yi < shape[0])
    xi, yi = xi.clip(0, shape[1] - 1), yi.clip(0, shape[0] - 1)
    return frame.rgb[yi, xi], inside & frame.valid[yi, xi], np.stack((xi, yi), axis=-1)


def read_layout(options):
    return (Cylinder.read(options.get("mirror")), Camera.read(options.get("design_camera")),
            Sheet.read(options.get("sheet")), value_range(options.get("print_pitch_mm", .5), "Requested print pitch", .12, 2.0))


def dense_source_grid(source_shape, paper_shape):
    h, w = source_shape
    combined = min(max(h / w, .25), 4)
    width = max(w * 2, 2 * paper_shape[1], 186)
    height = max(h * 2, round(width * combined))
    if width * height > MAX_SAMPLES:
        ratio = (MAX_SAMPLES / (width * height)) ** .5
        width, height = max(12, int(width * ratio)), max(12, int(height * ratio))
    x, y = np.meshgrid((np.arange(width) + .5) * w / width - .5,
                       (np.arange(height) + .5) * h / height - .5)
    return np.stack((x, y), axis=-1)


def _project_supported(plane, source, image, valid, sheet, shape):
    query = sheet.raster(shape)
    flat = query.reshape(-1, 2)
    cloud = plane[valid]
    if len(cloud) < 4:
        raise InputError("No supported part of this artwork can reach the printable sheet.")
    # The radius permits subpixel coverage of the plate raster. It is capped at one plate cell
    # so a gap larger than the plate sampling scale never becomes artificial paper evidence.
    tree = cKDTree(cloud)
    distance, index = tree.query(flat, k=1, workers=1)
    pixel_dx, pixel_dy = sheet.width / shape[1], sheet.height / shape[0]
    radius = .82 * max(pixel_dx, pixel_dy)
    nearest = np.zeros((len(flat), 2), dtype=np.int32)
    colors = np.zeros((len(flat), 3), dtype=np.uint8)
    valid_paper = (distance <= radius) & np.isfinite(distance)
    nearest[valid_paper] = source[valid][index[valid_paper]]
    colors[valid_paper] = image[valid][index[valid_paper]]
    return colors.reshape((*shape, 3)), valid_paper.reshape(shape), nearest.reshape((*shape, 2))


def make_plate(frame, options):
    cylinder, camera, sheet, pitch = read_layout(options)
    shape = raster_shape(sheet, pitch)
    original_pixels = pixel_grid(frame.shape)
    visible = trace(camera, cylinder, sheet, original_pixels, frame.shape)
    expected = visible.printable & frame.valid
    dense = dense_source_grid(frame.shape, shape)
    spectra, supported, indices = sample_frame(frame, dense)
    traced = trace(camera, cylinder, sheet, dense, frame.shape)
    rgb, ink, sources = _project_supported(traced.local, indices, spectra, supported & traced.printable, sheet, shape)
    table_raw = sheet.world(sheet.raster(shape))
    base = ((table_raw - cylinder.center) ** 2).sum(-1) < cylinder.radius ** 2
    ink &= ~base
    sources[~ink] = -1
    rgb[~ink] = 0
    n = int(frame.valid.sum())
    native_contributors = len(np.unique(sources[ink, 1] * frame.shape[1] + sources[ink, 0])) if ink.any() else 0
    stats = {
        "source_supported_pixels": n, "source_rays_reach_sheet": int(expected.sum()),
        "source_pixels_contribute_to_raster": int(native_contributors), "printed_raster_pixels": int(ink.sum()),
        "sheet_width_mm": sheet.width, "sheet_height_mm": sheet.height,
        "raster_width": shape[1], "raster_height": shape[0],
        "actual_pitch_x_mm": round(sheet.width / shape[1], 6),
        "actual_pitch_y_mm": round(sheet.height / shape[0], 6),
        "source_ray_fraction": round(int(expected.sum()) / max(1, n), 6),
        "ink_area_mm2": round(sheet.width * sheet.height * ink.mean(), 4),
    }
    return Plate(rgb, ink, sources, sheet, pitch, stats), visible


def press_marks(plate):
    sheet = plate.sheet
    width, height = plate.shape[1], plate.shape[0]
    x_scale, y_scale = width / sheet.width, height / sheet.height
    margin = max(3, ceil(4 * min(x_scale, y_scale)))
    if 2 * margin + 12 >= min(plate.shape):
        return []
    candidates = [(margin, margin), (width - margin - 1, margin), (margin, height - margin - 1),
                   (width - margin - 1, height - margin - 1)]
    result = []
    for index, (x, y) in enumerate(candidates, 1):
        horizon = max(3, ceil(2 * max(x_scale, y_scale)))
        zone = np.s_[y-horizon:y+horizon+1, x-horizon:x+horizon+1]
        if y < horizon or x < horizon or y+horizon >= height or x+horizon >= width or np.any(plate.ink[zone]):
            continue
        result.append({"id": f"P{index}", "u_px": x, "v_px": y, "half_size_px": horizon,
                       "sheet_x_mm": round(sheet.left + (x+.5)/x_scale, 4),
                       "sheet_y_mm": round(sheet.top + (y+.5)/y_scale, 4)})
    return result


def _print_artwork(plate, *, guides):
    raster = plate.rgb.copy()
    raster[~plate.ink] = 255
    image = Image.fromarray(raster)
    if guides:
        paint = ImageDraw.Draw(image)
        for mark in press_marks(plate):
            x, y, reach = mark["u_px"], mark["v_px"], mark["half_size_px"]
            paint.line((x - reach, y, x + reach, y), fill=(29, 49, 56))
            paint.line((x, y - reach, x, y + reach), fill=(29, 49, 56))
    return image


def print_png(plate, *, guides=True):
    target = BytesIO()
    dpi = (25.4 * plate.shape[1] / plate.sheet.width, 25.4 * plate.shape[0] / plate.sheet.height)
    _print_artwork(plate, guides=guides).save(target, format="PNG", dpi=dpi, compress_level=6)
    return target.getvalue()


def _pdf_image(rgb, page_width, page_height):
    """Create a true-size PDF with one lossless sRGB image and a verified page extent."""
    width, height = rgb.size
    size = f"{page_width:.6f} {page_height:.6f}"
    stream = compress(rgb.tobytes(), 5)
    instructions = f"q {page_width:.6f} 0 0 {page_height:.6f} 0 0 cm /Artwork Do Q\n".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {size}] /Resources << /XObject "
         f"<< /Artwork 4 0 R >> >> /Contents 5 0 R >>").encode("ascii"),
        (f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} /ColorSpace /DeviceRGB "
         f"/BitsPerComponent 8 /Filter /FlateDecode /Length {len(stream)} >>\nstream\n").encode("ascii")
        + stream + b"\nendstream",
        f"<< /Length {len(instructions)} >>\nstream\n".encode("ascii") + instructions + b"endstream",
    ]
    document = BytesIO()
    document.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, item in enumerate(objects, 1):
        offsets.append(document.tell())
        document.write(f"{index} 0 obj\n".encode("ascii") + item + b"\nendobj\n")
    xref = document.tell()
    document.write(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        document.write(f"{offset:010d} 00000 n \n".encode("ascii"))
    document.write(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return document.getvalue()


def print_pdf(plate):
    return _pdf_image(_print_artwork(plate, guides=True), plate.sheet.width * 72 / 25.4, plate.sheet.height * 72 / 25.4)


def sample_ink(plate, paper_points):
    coordinates = plate.sheet.lookup(paper_points, plate.shape)
    x, y = np.moveaxis(coordinates, -1, 0)
    xi, yi = np.floor(x + .5).astype(np.int64), np.floor(y + .5).astype(np.int64)
    in_range = (xi >= 0) & (yi >= 0) & (xi < plate.shape[1]) & (yi < plate.shape[0])
    xi, yi = xi.clip(0, plate.shape[1]-1), yi.clip(0, plate.shape[0]-1)
    return plate.rgb[yi, xi], in_range & plate.ink[yi, xi]


def reflected_preview(plate, camera, cylinder, shape):
    paths = trace(camera, cylinder, plate.sheet, pixel_grid(shape), shape)
    color, ink = sample_ink(plate, paths.local)
    usable = paths.printable & ink
    result = np.zeros((*shape, 4), dtype=np.uint8)
    result[usable, :3] = color[usable]
    result[..., 3] = usable.astype(np.uint8) * 255
    return result, paths, usable
