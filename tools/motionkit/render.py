"""Rasterize animated SVG frames and encode GIF / MP4 / WebM / PNG / sprite sheet."""

from __future__ import annotations

import io
import subprocess
from copy import deepcopy
import sys
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Iterator

from PIL import Image
import imageio_ffmpeg

from .animate import frame_svg
from .presets import MotionParams
from .svg_utils import Spec, render_png


def output_size(spec: Spec, params: MotionParams, even: bool = False) -> tuple[int, int]:
    w = params.width or round(spec.vb_w)
    h = params.height or round(spec.vb_h * (w / spec.vb_w))
    w, h = max(2, int(w)), max(2, int(h))
    if even:
        w += w % 2
        h += h % 2
    return w, h


def frame_count(params: MotionParams) -> int:
    return max(2, round(params.duration * params.fps))


def iter_frame_images(spec: Spec, params: MotionParams, size: tuple[int, int] | None = None) -> Iterator[Image.Image]:
    size = size or output_size(spec, params)
    count = frame_count(params)
    for i in range(count):
        t = i / count
        svg = frame_svg(spec, params, t)
        png = render_png(svg, size[0], size[1], background=params.background)
        yield Image.open(io.BytesIO(png)).convert("RGBA")


def _composite(im: Image.Image, background: str | None) -> Image.Image:
    if background:
        bg = Image.new("RGBA", im.size, background)
        bg.alpha_composite(im)
        return bg.convert("RGB")
    return im


def _ffmpeg_command(out: Path, size: tuple[int, int], fps: int, pix_fmt: str, codec: str, extra: list[str]) -> list[str]:
    return [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "rgba" if pix_fmt == "yuva420p" else "rgb24",
        "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-",
        "-c:v", codec, "-pix_fmt", pix_fmt,
        *extra,
        str(out),
    ]


@lru_cache(maxsize=1)
def supports_vp9_alpha() -> bool:
    """Check whether the bundled ffmpeg can actually encode VP9 with alpha."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ff, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgba",
        "-s", "16x16", "-r", "30", "-i", "-",
        "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0",
    ]
    with tempfile.NamedTemporaryFile(suffix=".webm") as tmp:
        proc = subprocess.run(cmd + [tmp.name], input=bytes(16 * 16 * 4), capture_output=True)
        if proc.returncode != 0:
            return False
        info = subprocess.run([ff, "-hide_banner", "-i", tmp.name], capture_output=True, text=True).stderr
        return "yuva420p" in info


def export_video(spec: Spec, params: MotionParams, out: Path) -> Path:
    params = deepcopy(params)  # format-specific fallbacks must not leak to other exports
    suffix = out.suffix.lower()
    out.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".gif":
        export_gif(spec, params, out)
        return out
    if suffix == ".png":
        export_sprite(spec, params, out)
        return out
    if suffix not in (".mp4", ".webm"):
        raise ValueError(f"Nieobsługiwany format eksportu: {suffix}")

    transparent = params.background is None
    if suffix == ".mp4" and transparent:
        # H.264 yuv420p has no alpha channel; flatten on white.
        params.background = "#ffffff"
        print("Uwaga: MP4 nie obsługuje przezroczystości — spłaszczono na białe tło.", file=sys.stderr)
    elif suffix == ".webm" and transparent and not supports_vp9_alpha():
        params.background = "#ffffff"
        transparent = False
        print(
            "Uwaga: ten build ffmpeg nie koduje VP9 z kanałem alpha — WebM zapisano na białym tle. "
            "Przezroczystość zachowują SVG, GIF oraz sekwencja PNG.",
            file=sys.stderr,
        )
    size = output_size(spec, params, even=True)
    if suffix == ".mp4":
        cmd = _ffmpeg_command(
            out, size, params.fps, "yuv420p", "libx264",
            ["-crf", "18", "-preset", "medium", "-movflags", "+faststart"],
        )
        input_pix_fmt = "RGB"
    else:
        pix_fmt = "yuva420p" if transparent else "yuv420p"
        cmd = _ffmpeg_command(
            out, size, params.fps, pix_fmt, "libvpx-vp9",
            ["-b:v", "0", "-crf", "32", "-auto-alt-ref", "0", "-row-mt", "1"],
        )
        input_pix_fmt = "RGBA" if transparent else "RGB"

    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        assert proc.stdin is not None
        try:
            for im in iter_frame_images(spec, params, size):
                data = _composite(im, params.background) if input_pix_fmt == "RGB" else im
                proc.stdin.write(data.tobytes())
        finally:
            proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        code = proc.wait()
    if code != 0:
        raise RuntimeError(f"ffmpeg zakończył się błędem ({code}): {stderr.strip()}")
    return out


def _gif_frame(im: Image.Image, background: str | None) -> Image.Image:
    if background:
        return _composite(im, background).quantize(colors=256, method=Image.Quantize.MEDIANCUT)
    # Reserve palette index 0 for transparency, quantize opaque RGB into 1..255.
    mask = im.getchannel("A").point(lambda a: 255 if a < 128 else 0)
    q = im.convert("RGB").quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    indexed = Image.frombytes("P", im.size, bytes(v + 1 for v in q.tobytes()))
    palette = list(q.getpalette() or [])
    palette = (palette + [0] * (255 * 3 - len(palette)))[: 255 * 3]
    indexed.putpalette(bytes([0, 0, 0] + palette))
    indexed.paste(Image.new("P", im.size, 0), (0, 0), mask)
    indexed.info["transparency"] = 0
    return indexed


def export_gif(spec: Spec, params: MotionParams, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    size = output_size(spec, params, even=True)
    frame_ms = max(20, round(1000 / params.fps))
    frames: list[Image.Image] = []
    durations: list[int] = []
    for im in iter_frame_images(spec, params, size):
        frames.append(_gif_frame(im, params.background))
        durations.append(frame_ms)
    if not params.loop and frames:
        durations[-1] += 500  # hold final logo state

    save_kwargs: dict = {
        "save_all": True,
        "append_images": frames[1:],
        "duration": durations,
        "loop": 0 if params.loop else 1,
        "optimize": False,
        "disposal": 2,
    }
    if params.background is None:
        save_kwargs["transparency"] = 0
    frames[0].save(out, format="GIF", **save_kwargs)
    return out


def export_png_sequence(spec: Spec, params: MotionParams, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    size = output_size(spec, params)
    paths: list[Path] = []
    for i, im in enumerate(iter_frame_images(spec, params, size)):
        path = out_dir / f"frame_{i:04d}.png"
        im.save(path)
        paths.append(path)
    return paths


def export_sprite(spec: Spec, params: MotionParams, out: Path, columns: int | None = None) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    size = output_size(spec, params)
    frames = list(iter_frame_images(spec, params, size))
    cols = columns or len(frames)
    rows = (len(frames) + cols - 1) // cols
    sheet = Image.new("RGBA", (size[0] * cols, size[1] * rows), (0, 0, 0, 0))
    for i, im in enumerate(frames):
        sheet.alpha_composite(im, ((i % cols) * size[0], (i // cols) * size[1]))
    sheet.save(out)
    return out
