"""Qt-free layout loader and tracer (WC-OVC-001 spec S3).

load_layout(path_or_dict) maps a native 2.0 layout's items[] -- each component pose
(x_mm, y_mm, angle_deg) plus its local interfaces[] -- to world-frame engine elements;
trace(layout) runs Optiverse's own polymorphic tracer and returns an object with .paths.

Angle convention follows optiverse.core.models.SourceParams (#109): world is Y-up and
angle_deg is measured CLOCKWISE from +x, so local->world uses R(-angle).
Imports nothing from PyQt6.
"""
from __future__ import annotations

import dataclasses
import json
import math
import pathlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from optiverse.core.models import SourceParams
from optiverse.raytracing.elements.beam_block import BeamBlockElement
from optiverse.raytracing.elements.lens import LensElement
from optiverse.raytracing.elements.mirror import MirrorElement
from optiverse.raytracing.engine import trace_rays_polymorphic

_SOURCE_FIELDS = {f.name for f in dataclasses.fields(SourceParams)}


@dataclass
class Layout:
    version: str
    sources: list[SourceParams]
    elements: list[Any]
    element_ids: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)


@dataclass
class TraceResult:
    paths: list


def _to_world(cx: float, cy: float, angle_deg: float, x: float, y: float) -> np.ndarray:
    a = math.radians(-angle_deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([cx + c * x - s * y, cy + s * x + c * y], dtype=float)


def _element(iface: dict, p1: np.ndarray, p2: np.ndarray):
    kind = iface.get("element_type")
    if kind == "lens":
        return LensElement(p1, p2, float(iface["efl_mm"]))
    if kind == "mirror":
        return MirrorElement(p1, p2, float(iface.get("reflectivity", 1.0)))
    if kind == "beam_block":
        return BeamBlockElement(p1, p2)
    raise ValueError(f"headless loader: unsupported element_type {kind!r}")


def load_layout(src) -> Layout:
    d = src if isinstance(src, dict) else json.loads(pathlib.Path(src).read_text())
    if str(d.get("version")) != "2.0":
        raise ValueError(f"expected layout version 2.0, got {d.get('version')!r}")
    sources, elements, ids = [], [], []
    for item in d.get("items", []):
        t = item.get("_type")
        if t == "source":
            sources.append(SourceParams(**{k: v for k, v in item.items() if k in _SOURCE_FIELDS}))
        elif t == "component":
            cx, cy, ang = float(item["x_mm"]), float(item["y_mm"]), float(item.get("angle_deg", 0.0))
            for iface in item.get("interfaces", []):
                p1 = _to_world(cx, cy, ang, iface["x1_mm"], iface["y1_mm"])
                p2 = _to_world(cx, cy, ang, iface["x2_mm"], iface["y2_mm"])
                elements.append(_element(iface, p1, p2))
                ids.append(item.get("item_uuid", ""))
        else:
            raise ValueError(f"unknown item _type {t!r}")
    if not sources:
        raise ValueError("layout has no source")
    return Layout("2.0", sources, elements, ids, d.get("template", {}))


def trace(layout: Layout) -> TraceResult:
    return TraceResult(trace_rays_polymorphic(layout.elements, layout.sources, parallel=False))
