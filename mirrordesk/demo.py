"""Synthetic native captures for the Ring Postcard demonstration."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from .calibration import BASE_MARKS
from .frame import from_upload


TRAINING_SOURCE = "mirrordesk-ring-postcard-v1"
TRAINING_LABEL = "Ring Postcard · Teaching setup"
SAMPLES = Path(__file__).with_name("samples")


def _png(image):
    raw = BytesIO()
    image.save(raw, "PNG")
    return raw.getvalue()


def _footprint():
    image = Image.new("RGB", (320, 270), (241, 235, 216))
    draw = ImageDraw.Draw(image)
    draw.line((25, 145, 294, 145), fill=(179, 172, 144), width=1)
    draw.line((160, 22, 160, 240), fill=(179, 172, 144), width=1)
    for x in range(30, 290, 20):
        draw.line((x, 145-4, x, 145+4), fill=(147, 123, 95))
    for y in range(25, 239, 20):
        draw.line((156, y, 164, y), fill=(147, 123, 95))
    draw.ellipse((100, 85, 220, 205), fill=(213, 215, 197), outline=(20, 62, 77), width=3)
    for x, y in BASE_MARKS:
        draw.ellipse((x-2, y-2, x+2, y+2), fill=(20, 62, 77))
    draw.text((20, 249), "TEACHING BASE GAUGE / 0.50 MM PER PIXEL", fill=(66, 81, 67))
    support = Image.new("L", image.size, 255)
    ImageDraw.Draw(support).rectangle((97, 138, 105, 154), fill=0)
    return _png(image), _png(support)


def survey_frames():
    clock = datetime(2026, 12, 2, 12, 15, tzinfo=timezone.utc)
    parts = [
        ("01 · Original postcard artwork", "target", "design", "01-target.png", None),
        ("02 · Table print and native ruler", "sheet", "overhead", "02-table-print.png", None),
        ("03 · Mirror base gauge", "gauge", "overhead", "mirror-base-gauge.png", "mirror-base-support.png"),
        ("04 · Nominal mirror photograph", "mirror", "nominal", "03-nominal-mirror-photo.png", None),
        ("05 · Independent shifted return", "return", "returned", "04-independent-return.png", "04-independent-return-support.png"),
    ]
    frames = []
    for index, (name, role, position, filename, mask_name) in enumerate(parts):
        if role == "gauge":
            raw, mask = _footprint()
        else:
            raw = (SAMPLES / filename).read_bytes()
            mask = (SAMPLES / mask_name).read_bytes() if mask_name else None
        metadata = {
            "name": name, "captured_at": (clock + timedelta(minutes=4*index)).isoformat(),
            "instrument": "Procedural classroom mirror bench", "orientation": "upright",
            "light_mode": "reflected" if role in ("mirror", "return") else "unrecorded",
            "specimen_kind": role, "specimen_part": position, "mm_per_pixel": .5,
            "notes": "Synthetic teaching image. A model-generated observation with retained source and support.",
        }
        frames.append(from_upload(raw, metadata, mask, source_name=filename, support_name=mask_name, synthetic=True))
    return frames
