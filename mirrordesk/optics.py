"""Coordinates, camera geometry and specular reflection from one convex cylinder."""

from dataclasses import dataclass
from math import cos, radians, sin

import numpy as np

from .values import InputError, mapping, sequence, value_range


MIRROR = {"radius_mm": 30, "height_mm": 80, "center_x_mm": 0, "center_y_mm": 0}
CAMERA = {
    "eye_mm": [0, -145, 106], "aim_mm": [0, -28, 40], "focal_mm": 134.3317,
    "image_width_mm": 29, "image_height_mm": 26,
}
CAPTURE_CAMERA = {**CAMERA, "image_width_mm": 68, "image_height_mm": 60}
RETURN_CAMERA = {**CAPTURE_CAMERA, "eye_mm": [9, -143, 109]}
SHEET = {"left_mm": -122.25, "top_mm": -201.25, "width_mm": 244.5,
         "height_mm": 206.5, "dx_mm": 0, "dy_mm": 0, "rotation_deg": 0}

HIT = 0
NO_MIRROR = 1
OUTSIDE_HEIGHT = 2
NO_PAPER = 3
OFF_SHEET = 4
UNDER_FIXTURE = 5

REASONS = {
    HIT: "Mirror ray reaches printable paper", NO_MIRROR: "Ray misses the outer mirror",
    OUTSIDE_HEIGHT: "Ray misses the active mirror height", NO_PAPER: "Reflected ray does not reach the table",
    OFF_SHEET: "Printing would fall outside the sheet", UNDER_FIXTURE: "Paper is under the mirror base",
}


def _components(raw, size, label, lower, upper):
    return tuple(value_range(value, label, lower, upper) for value in sequence(raw, label, size, size))


def _unit(vector):
    return vector / np.linalg.norm(vector, axis=-1, keepdims=True)


@dataclass(frozen=True)
class Cylinder:
    radius: float
    height: float
    center: tuple[float, float]

    @classmethod
    def read(cls, raw=None):
        values = MIRROR | mapping(raw if raw is not None else {}, "Mirror cylinder")
        return cls(value_range(values["radius_mm"], "Outside mirror radius", 5, 350),
                   value_range(values["height_mm"], "Active mirror height", 10, 450),
                   (value_range(values["center_x_mm"], "Mirror centre X", -800, 800),
                    value_range(values["center_y_mm"], "Mirror centre Y", -800, 800)))

    def public(self):
        return {"radius_mm": self.radius, "height_mm": self.height,
                "center_x_mm": self.center[0], "center_y_mm": self.center[1]}


@dataclass(frozen=True)
class Sheet:
    left: float
    top: float
    width: float
    height: float
    dx: float
    dy: float
    rotation: float

    @classmethod
    def read(cls, raw=None):
        values = SHEET | mapping(raw if raw is not None else {}, "Print sheet")
        return cls(value_range(values["left_mm"], "Paper left edge", -1000, 1000),
                   value_range(values["top_mm"], "Paper top edge", -1000, 1000),
                   value_range(values["width_mm"], "Paper width", 30, 650),
                   value_range(values["height_mm"], "Paper height", 30, 650),
                   value_range(values["dx_mm"], "Paper horizontal shift", -450, 450),
                   value_range(values["dy_mm"], "Paper vertical shift", -450, 450),
                   value_range(values["rotation_deg"], "Paper rotation", -80, 80))

    def public(self):
        return {"left_mm": self.left, "top_mm": self.top, "width_mm": self.width, "height_mm": self.height,
                "dx_mm": self.dx, "dy_mm": self.dy, "rotation_deg": self.rotation}

    def _rotation(self):
        a = radians(self.rotation)
        return np.array([[cos(a), -sin(a)], [sin(a), cos(a)]])

    def world(self, xy):
        return np.asarray(xy) @ self._rotation().T + (self.dx, self.dy)

    def local(self, xy):
        return (np.asarray(xy) - (self.dx, self.dy)) @ self._rotation()

    def contains(self, local):
        x, y = np.moveaxis(local, -1, 0)
        return ((x >= self.left) & (x < self.left + self.width) &
                (y >= self.top) & (y < self.top + self.height))

    def raster(self, shape):
        rows, cols = np.indices(shape)
        x = self.left + (cols + .5) * self.width / shape[1]
        y = self.top + (rows + .5) * self.height / shape[0]
        return np.stack((x, y), axis=-1)

    def lookup(self, local, shape):
        x = (local[..., 0] - self.left) * shape[1] / self.width - .5
        y = (local[..., 1] - self.top) * shape[0] / self.height - .5
        return np.stack((x, y), axis=-1)


@dataclass(frozen=True)
class Camera:
    eye: tuple[float, float, float]
    aim: tuple[float, float, float]
    focal: float
    width: float
    height: float

    @classmethod
    def read(cls, raw=None, *, capture=False):
        defaults = CAPTURE_CAMERA if capture else CAMERA
        values = defaults | mapping(raw if raw is not None else {}, "Camera placement")
        eye = _components(values["eye_mm"], 3, "Camera eye in table millimetres", -1600, 1600)
        aim = _components(values["aim_mm"], 3, "Camera target in table millimetres", -1600, 1600)
        if eye[2] <= 2:
            raise InputError("The camera must be above the print table.")
        if np.linalg.norm(np.asarray(aim[:2]) - eye[:2]) < .1:
            raise InputError("Aim toward the mirror from a lateral camera position.")
        return cls(eye, aim, value_range(values["focal_mm"], "Image plane distance", 12, 1500),
                   value_range(values["image_width_mm"], "Image-plane width", 2, 700),
                   value_range(values["image_height_mm"], "Image-plane height", 2, 700))

    def public(self):
        return {"eye_mm": list(self.eye), "aim_mm": list(self.aim), "focal_mm": self.focal,
                "image_width_mm": self.width, "image_height_mm": self.height}

    def basis(self):
        forward = _unit(np.asarray(self.aim) - self.eye)
        right = _unit(np.cross(forward, [0, 0, 1]))
        up = np.cross(right, forward)
        return forward, right, up

    def directions(self, coordinates, shape):
        forward, right, up = self.basis()
        x = ((coordinates[..., 0] + .5) / shape[1] - .5) * self.width
        y = (.5 - (coordinates[..., 1] + .5) / shape[0]) * self.height
        return _unit(self.focal * forward + x[..., None] * right + y[..., None] * up)

@dataclass(frozen=True)
class Paths:
    surface: np.ndarray
    normal: np.ndarray
    reflected: np.ndarray
    table: np.ndarray
    local: np.ndarray
    mirror_visible: np.ndarray
    reaches_table: np.ndarray
    reason: np.ndarray

    @property
    def printable(self):
        return self.reason == HIT


def pixel_grid(shape):
    rows, cols = np.indices(shape, dtype=float)
    return np.stack((cols, rows), axis=-1)


def trace(camera, cylinder, sheet, pixels, shape):
    eye = np.array(camera.eye, dtype=float)
    from_center = eye[:2] - cylinder.center
    if from_center @ from_center <= cylinder.radius ** 2:
        raise InputError("The camera must be outside the convex mirror.")
    rays = camera.directions(np.asarray(pixels, dtype=float), shape)
    a = (rays[..., :2] ** 2).sum(-1)
    b = rays[..., :2] @ from_center
    c = from_center @ from_center - cylinder.radius ** 2
    discriminant = b * b - a * c
    distance = (-b - np.sqrt(np.maximum(discriminant, 0))) / np.maximum(a, 1e-12)
    has_root = (a > 1e-10) & (discriminant > 1e-10) & (distance > 1e-8)
    surface = eye + rays * distance[..., None]
    horizontal = (surface[..., :2] - cylinder.center) / cylinder.radius
    normal = np.concatenate((horizontal, np.zeros_like(a)[..., None]), axis=-1)
    mapped = rays - 2 * (rays * normal).sum(-1)[..., None] * normal
    bounded = has_root & (surface[..., 2] >= 0) & (surface[..., 2] <= cylinder.height)
    down = mapped[..., 2] < -1e-8
    hops = -surface[..., 2] / np.where(down, mapped[..., 2], -1.)
    reached = bounded & down & (hops > 1e-8)
    table = (surface + mapped * hops[..., None])[..., :2]
    local = sheet.local(table)
    under = ((table - cylinder.center) ** 2).sum(-1) < cylinder.radius ** 2 - 1e-7
    reason = np.select(
        [~has_root, ~bounded, ~reached, ~sheet.contains(local), under],
        [NO_MIRROR, OUTSIDE_HEIGHT, NO_PAPER, OFF_SHEET, UNDER_FIXTURE], default=HIT,
    ).astype(np.uint8)
    return Paths(surface, normal, mapped, table, local, bounded, reached, reason)


def describe_path(paths, index=()):
    reason = int(paths.reason[index])
    def rounded_vector(value):
        return np.round(value[index], 4).tolist()
    return {"status": REASONS[reason], "printable": reason == HIT,
            "mirror_xyz_mm": rounded_vector(paths.surface) if paths.mirror_visible[index] else None,
            "normal_xyz": rounded_vector(paths.normal) if paths.mirror_visible[index] else None,
            "outgoing": rounded_vector(paths.reflected) if paths.mirror_visible[index] else None,
            "table_xy_mm": rounded_vector(paths.table) if paths.reaches_table[index] else None,
            "sheet_xy_mm": rounded_vector(paths.local) if paths.reaches_table[index] else None}
