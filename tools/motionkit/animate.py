"""Generate browser-ready animated SVG and deterministic per-frame SVG."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from lxml import etree

from .presets import MotionParams, clamp, frame_state, load_catalog
from .svg_utils import (
    NSMAP,
    SVG_NS,
    PATH_LENGTH_TAGS,
    Spec,
    q,
    xml_to_string,
)


def _output_root(spec: Spec, params: MotionParams) -> etree._Element:
    root = deepcopy(spec.root)
    if root.nsmap.get(None) != SVG_NS:
        root.set("xmlns", SVG_NS)
    w = params.width or round(spec.vb_w)
    h = params.height or round(spec.vb_h * (w / spec.vb_w))
    root.set("width", str(w))
    root.set("height", str(h))
    return root


def _wrap_layers(root: etree._Element, spec: Spec, clip_id: str | None = None) -> tuple[etree._Element, list[etree._Element]]:
    """Wrap each top-level layer in a dedicated <g>, optionally inside a wipe clip group."""
    if clip_id:
        holder = etree.Element(q("g"), {"clip-path": f"url(#{clip_id})"})
        insert_at = list(spec.root).index(spec.layers[0].element)
        root.insert(insert_at, holder)
    else:
        holder = root

    wrappers: list[etree._Element] = []
    for layer in spec.layers:
        element = root.find(f".//*[@id='{layer.id}']")
        if element is None:
            raise ValueError(f"Nie znaleziono warstwy {layer.id} w kopii SVG")
        parent = element.getparent()
        idx = list(parent).index(element)
        wrapper = etree.Element(q("g"), {"class": f"mk-layer-{layer.index}", "data-mk-id": layer.id})
        parent.remove(element)
        wrapper.append(element)
        parent.insert(idx, wrapper)
        wrappers.append(wrapper)
    return holder, wrappers


def _add_wipe_defs(root: etree._Element, spec: Spec, clip_id: str, axis: int = 0) -> etree._Element:
    defs = root.find(q("defs"))
    if defs is None:
        defs = etree.Element(q("defs"))
        root.insert(0, defs)
    clip = etree.SubElement(defs, q("clipPath"), {"id": clip_id})
    box = (spec.vb_x, spec.vb_y, spec.vb_w, spec.vb_h)
    rect = etree.SubElement(clip, q("rect"), {"class": "mk-wipe-rect"})
    rect.attrib.update(_clip_rect_attrs(axis, 1.0, box))
    return rect


def _compact_keyframes(frames: list[tuple[float, str]]) -> list[tuple[float, str]]:
    """Usuń klatki, których wartość nie zmienia się w sąsiedztwie (animacja linear, więc bezpiecznie)."""
    if len(frames) <= 3:
        return frames
    out = [frames[0]]
    for i in range(1, len(frames) - 1):
        prev_decl, decl, next_decl = frames[i - 1][1], frames[i][1], frames[i + 1][1]
        if decl == prev_decl == next_decl:
            continue
        out.append(frames[i])
    out.append(frames[-1])
    return out


def _uses_blur(params: MotionParams) -> bool:
    return params.preset in ("focus-in", "glow-pulse")


def _defs(root: etree._Element) -> etree._Element:
    defs = root.find(q("defs"))
    if defs is None:
        defs = etree.Element(q("defs"))
        root.insert(0, defs)
    return defs


def _add_blur_filters(root: etree._Element, count: int) -> list[etree._Element]:
    """Jeden filtr rozmycia na warstwę — stdDeviation ustawiamy co klatkę."""
    defs = _defs(root)
    blurs: list[etree._Element] = []
    for i in range(count):
        filt = etree.SubElement(
            defs,
            q("filter"),
            {
                "id": f"mk-blur-{i}",
                "x": "-40%", "y": "-40%", "width": "180%", "height": "180%",
                "color-interpolation-filters": "sRGB",
            },
        )
        blurs.append(etree.SubElement(filt, q("feGaussianBlur"), {"stdDeviation": "0"}))
    return blurs


def _clip_rect_attrs(axis: int, fraction: float, box: tuple[float, float, float, float]) -> dict[str, str]:
    """Prostokąt odsłony dla jednej warstwy (oś 0-3: z lewej/prawej/góry/dołu)."""
    f = clamp(fraction)
    x, y, w, h = box
    pad = max(w, h) * 0.02
    x, y, w, h = x - pad, y - pad, w + 2 * pad, h + 2 * pad
    if axis == 0:
        return {"x": f"{x:.3f}", "y": f"{y:.3f}", "width": f"{max(0.0, w * f):.3f}", "height": f"{h:.3f}"}
    if axis == 1:
        return {
            "x": f"{x + w - w * f:.3f}", "y": f"{y:.3f}",
            "width": f"{max(0.0, w * f):.3f}", "height": f"{h:.3f}",
        }
    if axis == 2:
        return {"x": f"{x:.3f}", "y": f"{y:.3f}", "width": f"{w:.3f}", "height": f"{max(0.0, h * f):.3f}"}
    if axis == 4:  # od środka na boki
        return {
            "x": f"{x + w * (1 - f) / 2:.3f}", "y": f"{y:.3f}",
            "width": f"{max(0.0, w * f):.3f}", "height": f"{h:.3f}",
        }
    if axis == 5:  # od środka w pionie
        return {
            "x": f"{x:.3f}", "y": f"{y + h * (1 - f) / 2:.3f}",
            "width": f"{w:.3f}", "height": f"{max(0.0, h * f):.3f}",
        }
    return {
        "x": f"{x:.3f}", "y": f"{y + h - h * f:.3f}",
        "width": f"{w:.3f}", "height": f"{max(0.0, h * f):.3f}",
    }


def _add_layer_clips(root: etree._Element, spec: Spec, count: int) -> list[etree._Element]:
    defs = _defs(root)
    rects: list[etree._Element] = []
    for i in range(count):
        clip = etree.SubElement(defs, q("clipPath"), {"id": f"mk-clip-{i}"})
        rect = etree.SubElement(clip, q("rect"), {"class": f"mk-clip-rect-{i}"})
        rect.attrib.update(_clip_rect_attrs(4 if i % 3 else 5, 0.0, spec.layers[i].bbox))
        rects.append(rect)
    return rects


def _prepare_draw_shapes(spec: Spec) -> None:
    """Normalize path lengths so stroke-dasharray: 1 reveals any shape correctly."""
    for layer in spec.layers:
        for shape in layer.stroke_shapes:
            if local := etree.QName(shape).localname:
                if local in PATH_LENGTH_TAGS and "stroke-dasharray" not in shape.attrib:
                    shape.set("pathLength", "1")


def _state_css(state: Any, include_dash: bool) -> str:
    tr = (
        f"translate({state.dx:.3f}px, {state.dy:.3f}px) "
        f"rotate({state.rot:.3f}deg) "
        f"scale({state.sx:.4f}, {state.sy:.4f})"
    )
    if getattr(state, "skew", 0.0):
        tr += f" skewX({state.skew:.3f}deg)"
    parts = [f"transform: {tr}", f"opacity: {clamp(state.opacity):.4f}"]
    blur = getattr(state, "blur", 0.0)
    parts.append(f"filter: blur({blur:.2f}px)" if blur > 0.01 else "filter: none")
    if include_dash:
        parts.append(f"stroke-dashoffset: {1 - clamp(state.dash):.4f}")
    return "; ".join(parts)


def _state_attr(state: Any, cx: float, cy: float, include_dash: bool) -> dict[str, str]:
    skew = getattr(state, "skew", 0.0)
    tr = (
        f"translate({cx + state.dx:.3f} {cy + state.dy:.3f}) "
        f"rotate({state.rot:.3f}) "
        + (f"skewX({skew:.3f}) " if skew else "")
        + f"scale({state.sx:.4f} {state.sy:.4f}) "
        f"translate({-cx:.3f} {-cy:.3f})"
    )
    attrs = {"transform": tr, "opacity": f"{clamp(state.opacity):.4f}"}
    if include_dash:
        attrs["stroke-dasharray"] = "1"
        attrs["stroke-dashoffset"] = f"{1 - clamp(state.dash):.4f}"
    return attrs


def animated_svg(spec: Spec, params: MotionParams) -> str:
    """Build a self-contained SVG with CSS keyframe animation."""
    _prepare_draw_shapes(spec)
    root = _output_root(spec, params)
    clip_id = "mk-wipe-clip" if params.clip_mode == "global" else None
    wipe_rect = _add_wipe_defs(root, spec, clip_id, params.clip_axis) if clip_id else None
    holder, wrappers = _wrap_layers(root, spec, clip_id)
    layer_clips: list[etree._Element] = []
    if params.clip_mode == "per-layer":
        layer_clips = _add_layer_clips(root, spec, len(wrappers))
        for i, wrapper in enumerate(wrappers):
            parent = wrapper.getparent()
            clip_group = etree.Element(q("g"), {"clip-path": f"url(#mk-clip-{i})"})
            idx = list(parent).index(wrapper)
            parent.remove(wrapper)
            clip_group.append(wrapper)
            parent.insert(idx, clip_group)
    blurs = _add_blur_filters(root, len(wrappers)) if _uses_blur(params) else []

    steps = min(120, max(24, round(params.duration * params.fps)))
    include_dash = params.preset == "draw-on"
    iteration = "infinite" if params.loop else "1"
    fill_mode = "none" if params.loop else "both"

    css_lines: list[str] = []
    for i, wrapper in enumerate(wrappers):
        kf_name = f"mk-kf-{i}"
        frames: list[tuple[float, str]] = []
        for step in range(steps + 1):
            t = step / steps
            state = frame_state(params.preset, i, len(wrappers), t, params)
            frames.append((t, _state_css(state, include_dash)))
        keyframes = [f"  {t * 100:.2f}% {{ {decl} }}" for t, decl in _compact_keyframes(frames)]
        css_lines.append(f"@keyframes {kf_name} {{\n" + "\n".join(keyframes) + "\n}")
        dash_rule = "stroke-dasharray: 1;" if include_dash else ""
        if params.origin == "logo":
            origin_rule = (
                "transform-box: view-box; "
                f"transform-origin: {spec.vb_x + spec.vb_w / 2:.3f}px {spec.vb_y + spec.vb_h / 2:.3f}px;"
            )
        else:
            origin_rule = "transform-box: fill-box; transform-origin: center;"
        css_lines.append(
            f".mk-layer-{i} {{ {origin_rule} "
            f"{dash_rule} animation: {kf_name} {params.duration:.3f}s linear 0s {fill_mode} {iteration}; }}"
        )

    for i, rect in enumerate(layer_clips):
        axis = 4 if i % 3 else 5
        frames = []
        for step in range(steps + 1):
            t = step / steps
            state = frame_state(params.preset, i, len(wrappers), t, params)
            attrs = _clip_rect_attrs(4 if i % 3 else 5, state.clip, spec.layers[i].bbox)
            frames.append((t, "; ".join(f"{k}: {v}px" for k, v in attrs.items())))
        keyframes = [f"  {t * 100:.2f}% {{ {decl} }}" for t, decl in _compact_keyframes(frames)]
        css_lines.append(f"@keyframes mk-clip-{i} {{\n" + "\n".join(keyframes) + "\n}")
        css_lines.append(
            f".mk-clip-rect-{i} {{ animation: mk-clip-{i} {params.duration:.3f}s linear 0s {fill_mode} {iteration}; }}"
        )

    if wipe_rect is not None:
        frames = []
        box = (spec.vb_x, spec.vb_y, spec.vb_w, spec.vb_h)
        for step in range(steps + 1):
            t = step / steps
            state = frame_state(params.preset, 0, len(wrappers), t, params)
            attrs = _clip_rect_attrs(params.clip_axis, state.clip, box)
            frames.append((t, "; ".join(f"{k}: {v}px" for k, v in attrs.items())))
        keyframes = [f"  {t * 100:.2f}% {{ {decl} }}" for t, decl in _compact_keyframes(frames)]
        css_lines.append("@keyframes mk-wipe {\n" + "\n".join(keyframes) + "\n}")
        css_lines.append(
            f".mk-wipe-rect {{ animation: mk-wipe {params.duration:.3f}s linear 0s {fill_mode} {iteration}; }}"
        )

    style = root.find(q("style"))
    if style is None:
        style = etree.Element(q("style"))
        root.insert(0, style)
    style.text = "\n".join(css_lines)
    root.set("data-motion-preset", params.preset)
    root.set("data-motion-duration", f"{params.duration:.3f}")
    root.set("data-motion-loop", "true" if params.loop else "false")
    return xml_to_string(root)


def frame_svg(spec: Spec, params: MotionParams, t: float) -> str:
    """Build a static SVG at exact normalized time t (for raster export)."""
    _prepare_draw_shapes(spec)
    root = _output_root(spec, params)
    clip_id = "mk-wipe-clip" if params.clip_mode == "global" else None
    wipe_rect = _add_wipe_defs(root, spec, clip_id, params.clip_axis) if clip_id else None
    _, wrappers = _wrap_layers(root, spec, clip_id)
    layer_clips: list[etree._Element] = []
    if params.clip_mode == "per-layer":
        layer_clips = _add_layer_clips(root, spec, len(wrappers))
        for i, wrapper in enumerate(wrappers):
            parent = wrapper.getparent()
            clip_group = etree.Element(q("g"), {"clip-path": f"url(#mk-clip-{i})"})
            idx = list(parent).index(wrapper)
            parent.remove(wrapper)
            clip_group.append(wrapper)
            parent.insert(idx, clip_group)
    blurs = _add_blur_filters(root, len(wrappers)) if _uses_blur(params) else []

    include_dash = params.preset == "draw-on"
    logo_cx = spec.vb_x + spec.vb_w / 2
    logo_cy = spec.vb_y + spec.vb_h / 2
    states = []
    for i, wrapper in enumerate(wrappers):
        state = frame_state(params.preset, i, len(wrappers), t, params)
        states.append(state)
        cx, cy = (logo_cx, logo_cy) if params.origin == "logo" else spec.layers[i].center
        for k, v in _state_attr(state, cx, cy, include_dash).items():
            wrapper.set(k, v)
        if blurs and getattr(state, "blur", 0.0) > 0.01:
            blurs[i].set("stdDeviation", f"{state.blur:.3f}")
            wrapper.set("filter", f"url(#mk-blur-{i})")

    for i, rect in enumerate(layer_clips):
        rect.attrib.update(_clip_rect_attrs(4 if i % 3 else 5, states[i].clip, spec.layers[i].bbox))

    if wipe_rect is not None:
        box = (spec.vb_x, spec.vb_y, spec.vb_w, spec.vb_h)
        wipe_rect.attrib.update(_clip_rect_attrs(params.clip_axis, states[0].clip, box))

    return xml_to_string(root)


def preset_info() -> dict[str, Any]:
    return load_catalog()
