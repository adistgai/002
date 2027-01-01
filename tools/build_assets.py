"""Regeneracja realizacji BETBOARD: wektory → animacje → galeria → strona.

Uruchomienie (z katalogu repo):

    .venv/bin/python tools/build_assets.py            # wektory + animacje + galeria + docs
    .venv/bin/python tools/build_assets.py --site      # tylko strona
    .venv/bin/python tools/build_assets.py --vectors   # tylko wektory
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from motionkit import MotionParams, animated_svg, export_video, load_catalog, load_spec
from motionkit.gallery import build_gallery
from motionkit.trace import trace_raster
from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets" / "betboard"
OUT = ASSETS / "animations"

PALETTE = "dark-red=#9E131A,red=#E10025,black=#08080A"
LOCKUP_PALETTE = "dark-red=#A32227,red=#E10025,black=#08080A"

VECTORS = [
    {
        "source": ASSETS / "F2QIJzjb.jpg",
        "out": ASSETS / "betboard-logo.svg",
        "palette": PALETTE,
        "split": True,
    },
    {
        "source": ASSETS / "qcc78i-Z.jpg",
        "out": ASSETS / "betboard-lockup.svg",
        "palette": LOCKUP_PALETTE,
        "speckle": 12,
        "split": False,
    },
]

JOBS = [
    {
        "file": ASSETS / "betboard-logo.svg",
        "label": "Znak + BETBOARD",
        "presets": None,  # wszystkie z katalogu
    },
    {
        "file": ASSETS / "betboard-lockup.svg",
        "label": "Lockup z hasłem",
        "presets": ["slam-in", "pop-in", "focus-in", "orbit-build", "wipe-reveal", "parallax-drift"],
    },
]


def build_vectors() -> None:
    for spec in VECTORS:
        svg, meta = trace_raster(
            spec["source"],
            palette=[tuple(entry.split("=", 1)) for entry in spec["palette"].split(",")],
            split=spec.get("split", False),
            speckle=spec.get("speckle", 6),
        )
        spec["out"].write_text(svg, encoding="utf-8")
        (spec["out"].with_name(spec["out"].stem + "-trace.json")).write_text(
            json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"✓ wektor {spec['out'].name}: warstwy={meta['layers']} ścieżki={meta['total_paths']} "
              f"segmenty={meta.get('segments')}")


def build_animations(only_svg: bool = False, formats: tuple[str, ...] = ("gif", "mp4", "webm")) -> list[dict]:
    catalog = load_catalog()
    OUT.mkdir(parents=True, exist_ok=True)
    items: list[dict] = []
    for job in JOBS:
        spec = load_spec(job["file"])
        presets = job["presets"] or list(catalog["presets"])
        for preset in presets:
            meta = catalog["presets"][preset]
            params = MotionParams.from_options(preset, duration=meta["duration"], background=None)
            stem = f"{spec.name}-{preset}"
            svg_path = OUT / f"{stem}.svg"
            text = animated_svg(spec, params)
            etree.fromstring(text.encode())
            svg_path.write_text(text, encoding="utf-8")
            files = {"SVG": svg_path.name}
            if not only_svg:
                for fmt in formats:
                    target = OUT / f"{stem}.{fmt}"
                    export_video(spec, params, target)
                    files[fmt.upper()] = target.name
            items.append({
                "preset": preset,
                "label": f"{job['label']} · {meta['label']}",
                "description": meta["description"],
                "category": meta.get("category", "intro"),
                "svg_path": str(svg_path.relative_to(ROOT)),
                "files": files,
            })
            print(f"✓ {stem}", flush=True)
    return items


def build_page(items: list[dict] | None = None) -> None:
    if items is None:
        report = OUT / "report.json"
        items = json.loads(report.read_text(encoding="utf-8"))["items"] if report.exists() else []
    if items:
        build_gallery(items, OUT / "gallery.html", title="BETBOARD — animacje logo", default_bg="light")
        (OUT / "report.json").write_text(
            json.dumps({"background": "transparent", "items": items}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    from build_site import build  # noqa: PLC0415  (skrypt obok, nie pakiet)

    print("✓ strona:", build())


def main() -> None:
    parser = argparse.ArgumentParser(description="Regeneracja assetów BETBOARD i strony")
    parser.add_argument("--vectors", action="store_true", help="tylko wektory")
    parser.add_argument("--site", action="store_true", help="tylko galeria i strona")
    parser.add_argument("--svg-only", action="store_true", help="animacje tylko do SVG (bez wideo)")
    parser.add_argument("--formats", default="gif,mp4,webm")
    args = parser.parse_args()

    started = time.time()
    items = None
    if args.site:
        build_page()
    else:
        if not args.svg_only and not args.vectors:
            pass
        if args.vectors:
            build_vectors()
        else:
            if not args.svg_only:
                build_vectors()
            items = build_animations(only_svg=args.svg_only, formats=tuple(args.formats.split(",")))
            build_page(items)
    print(f"gotowe w {time.time() - started:.1f}s")


if __name__ == "__main__":
    main()
