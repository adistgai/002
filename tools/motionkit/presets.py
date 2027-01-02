"""Motion preset catalog, easing functions and deterministic frame evaluation."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable

CATALOG_PATH = Path(__file__).resolve().parents[2] / "presets" / "motion.json"

# wjazd z kierunku: (kierunek dx, kierunek dy) — element startuje poza sobą i wjeżdża na miejsce
SLIDE_PRESETS: dict[str, tuple[float, float]] = {
    "slide-in-left": (-1.0, 0.0),
    "slide-in-right": (1.0, 0.0),
    "slide-in-top": (0.0, -1.0),
    "slide-in-bottom": (0.0, 1.0),
}


def load_catalog() -> dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


EASINGS: dict[str, Callable[[float], float]] = {
    "linear": lambda t: t,
    "ease_in_cubic": lambda t: t ** 3,
    "ease_out_cubic": lambda t: 1 - (1 - t) ** 3,
    "ease_in_out_cubic": lambda t: 4 * t ** 3 if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2,
    "ease_out_quint": lambda t: 1 - (1 - t) ** 5,
    "ease_out_back": lambda t: 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2,
    "ease_out_elastic": lambda t: (
        0.0 if t == 0 else 1.0 if t == 1
        else 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * (2 * math.pi) / 3) + 1
    ),
}


@dataclass
class FrameState:
    dx: float = 0.0
    dy: float = 0.0
    sx: float = 1.0
    sy: float = 1.0
    rot: float = 0.0
    opacity: float = 1.0
    dash: float = 1.0  # visible stroke fraction (0..1)
    clip: float = 1.0  # global wipe fraction (0..1)
    blur: float = 0.0  # rozmycie w px (0 = ostro)
    skew: float = 0.0  # pochylenie w stopniach (skewX)

    def rounded(self) -> dict[str, float]:
        return {k: round(v, 4) for k, v in asdict(self).items()}


@dataclass
class MotionParams:
    preset: str
    duration: float
    fps: int
    stagger: float
    amplitude: float
    easing: str
    loop: bool
    background: str | None = None
    width: int | None = None
    height: int | None = None
    origin: str = "self"  # "self" = środek własnego bbox, "logo" = środek całego logo
    clip_mode: str = "none"  # "none" | "global" | "per-layer"
    clip_axis: int = 0  # 0-3 krawędzie, 4-5 od środka (poziomo/pionowo)
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_options(cls, preset: str, **kwargs: Any) -> "MotionParams":
        catalog = load_catalog()
        if preset not in catalog["presets"]:
            raise ValueError(f"Nieznany preset '{preset}'. Dostępne: {', '.join(catalog['presets'])}")
        meta = catalog["presets"][preset]
        defaults = catalog["defaults"]
        merged = {**defaults, **meta.get("params", {}), **kwargs}
        extras = {k: v for k, v in kwargs.items() if k not in defaults and k not in ("loop", "width", "height")}
        return cls(
            origin=str(merged.get("origin", "self")),
            clip_mode=str(merged.get("clip_mode", "none")),
            clip_axis=int(merged.get("clip_axis", 0)),
            preset=preset,
            duration=float(merged["duration"]),
            fps=int(merged["fps"]),
            stagger=float(merged["stagger"]),
            amplitude=float(merged["amplitude"]),
            easing=str(merged["easing"]),
            loop=bool(kwargs.get("loop", meta["loop"])),
            background=kwargs.get("background", defaults["background"]),
            width=kwargs.get("width"),
            height=kwargs.get("height"),
            extra=extras,
        )


def _stagger_progress(t: float, index: int, count: int, stagger: float, easing: str) -> float:
    if count <= 1:
        p = t
    else:
        window = clamp(stagger * (count - 1), 0.0, 0.7)
        delay = (index / (count - 1)) * window
        span = 1.0 - window
        p = clamp((t - delay) / span)
    return EASINGS.get(easing, EASINGS["ease_out_cubic"])(p)


def frame_state(preset: str, index: int, count: int, t: float, params: MotionParams) -> FrameState:
    """Evaluate exact layer state at normalized time t in [0, 1]."""
    t = clamp(t)
    a = params.amplitude
    s = FrameState()

    if preset == "pop-in":
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        e = EASINGS["ease_out_cubic"](p)
        s.opacity = e
        s.sx = s.sy = 0.62 + 0.38 * EASINGS["ease_out_back"](p)
        s.dy = 24 * a * (1 - e)
        s.rot = -3 * a * (1 - e)

    elif preset == "draw-on":
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        s.dash = EASINGS["ease_in_out_cubic"](p)
        s.opacity = clamp(EASINGS["ease_out_cubic"](p * 1.6))
        s.dy = 6 * a * (1 - s.opacity)

    elif preset == "wipe-reveal":
        s.clip = EASINGS["ease_in_out_cubic"](t)
        e = EASINGS["ease_out_cubic"](clamp(t * 1.25))
        direction = 1 if index % 2 == 0 else -1
        s.dx = -14 * a * direction * (1 - e)
        s.dy = 8 * a * (1 - e)

    elif preset == "spin-assemble":
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        back = EASINGS["ease_out_back"](p)
        direction = 1 if index % 2 == 0 else -1
        angle = (100 + 32 * index) * a * direction
        s.rot = angle * (1 - back)
        s.sx = s.sy = 0.25 + 0.75 * back
        s.opacity = EASINGS["ease_out_cubic"](clamp(p * 2.2))
        s.dy = 14 * a * (1 - EASINGS["ease_out_cubic"](p))

    elif preset == "slam-in":
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        back = EASINGS["ease_out_back"](p)
        direction = -1 if index % 2 == 0 else 1
        s.dx = direction * 130 * a * (1 - back)
        s.opacity = EASINGS["ease_out_cubic"](clamp(p * 3))
        wobble = 0.10 * a * math.sin(math.pi * p) * (1 - p)
        s.sx = 1 + wobble
        s.sy = 1 - wobble

    elif preset == "float-loop":
        phase = index * 0.65
        s.dy = -10 * a * math.sin(2 * math.pi * t + phase)
        s.rot = 1.8 * a * math.sin(2 * math.pi * t + phase + math.pi / 3)
        pulse = 1 + 0.014 * a * math.sin(4 * math.pi * t + phase)
        s.sx = s.sy = pulse

    elif preset == "pulse-glow":
        phase = index * 0.55
        breath = (1 - math.cos(2 * math.pi * t + phase)) / 2
        s.sx = s.sy = 1 + 0.055 * a * breath
        s.opacity = 0.8 + 0.2 * breath

    elif preset == "focus-in":
        # z rozmycia w ostrość — jak obiektyw łapiący ostrość
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        e = EASINGS["ease_out_quint"](p)
        s.opacity = clamp(EASINGS["ease_out_cubic"](p * 1.8))
        s.blur = 18 * a * (1 - e) ** 1.4
        s.sx = s.sy = 1 + 0.09 * a * (1 - e)

    elif preset == "flip-build":
        # warstwy obracają się wokół własnej osi Y i „wpadają” na miejsce
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        back = EASINGS["ease_out_back"](p)
        angle = 90 * a * (1 - back)
        s.sx = max(0.02, abs(math.cos(math.radians(angle))))
        s.sy = 1 + 0.06 * a * math.sin(math.pi * clamp(p))
        s.rot = (4 if index % 2 == 0 else -4) * a * (1 - back)
        s.opacity = clamp(p * 2.4)

    elif preset == "orbit-build":
        # warstwy nadlatują po łuku wokół środka logo i dopiero potem „stają”
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        back = EASINGS["ease_out_back"](p)
        direction = 1 if index % 2 == 0 else -1
        s.rot = direction * (18 + 7 * index) * a * (1 - back)
        s.sx = s.sy = 0.35 + 0.65 * back
        s.opacity = clamp(EASINGS["ease_out_cubic"](p * 2.0))

    elif preset == "squash-drop":
        # spadek z góry, krótkie ugięcie przy kontakcie i sprężysty powrót
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        if p < 0.66:
            fall = p / 0.66
            eased = fall * fall  # przyspieszenie grawitacyjne
            s.dy = -210 * a * (1 - eased)
            s.sy = 1 + 0.10 * a * eased  # rozciągnięcie w locie
            s.sx = 1 - 0.06 * a * eased
        else:
            land = (p - 0.66) / 0.34
            impact = math.sin(math.pi * land) * (1 - land) ** 0.6
            s.dy = -8 * a * impact
            s.sy = 1 + 0.26 * a * impact
            s.sx = 1 - 0.16 * a * impact
        s.opacity = clamp(p * 4.0)

    elif preset == "shutter-reveal":
        # każda warstwa odsłania się z innej strony, z lekkim parallaxem
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        s.clip = EASINGS["ease_in_out_cubic"](p)
        e = EASINGS["ease_out_cubic"](p)
        # odsłona idzie od środka na boki; kolejne warstwy mają lekki parallax
        shift = 18 * a * (1 - e) * (1 if index % 2 == 0 else -1)
        s.dx = shift * 0.6
        s.dy = shift * 0.4
        s.opacity = clamp(p * 4.0)

    elif preset == "parallax-drift":
        # pętla: warstwy dryfują z różną prędkością (efekt głębi)
        depth = 0.45 + 0.55 * ((index % 3) / 2)
        phase = index * 0.9
        s.dx = 9 * a * depth * math.sin(2 * math.pi * t + phase)
        s.dy = -14 * a * depth * math.cos(2 * math.pi * t + phase * 0.8)
        s.rot = 1.1 * a * depth * math.sin(2 * math.pi * t + phase / 2)
        s.sx = s.sy = 1 + 0.008 * a * math.sin(4 * math.pi * t + phase)

    elif preset == "glow-pulse":
        # pętla: pulsujące rozmycie — „oddychająca” poświata
        phase = index * 0.45
        breath = (1 - math.cos(2 * math.pi * t + phase)) / 2
        s.blur = 7 * a * breath
        s.sx = s.sy = 1 + 0.03 * a * breath
        s.opacity = 0.82 + 0.18 * (1 - breath)

    elif preset in SLIDE_PRESETS:
        # wjazd elementu z jednego kierunku; dystans w jednostkach viewBox (extra["distance"])
        p = _stagger_progress(t, index, count, params.stagger, "linear")
        back = EASINGS["ease_out_back"](p)
        dist = float(params.extra.get("distance", 120)) * a * (1 - back)
        dx, dy = SLIDE_PRESETS[preset]
        s.dx = dx * dist
        s.dy = dy * dist
        s.opacity = clamp(EASINGS["ease_out_cubic"](p * 2.6))

    else:
        raise ValueError(f"Nieznany preset: {preset}")

    return s
