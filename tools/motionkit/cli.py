"""Command line interface for the Logo Motion Kit."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from lxml import etree

from .animate import animated_svg
from .gallery import build_gallery
from .presets import MotionParams, load_catalog
from .render import export_png_sequence, export_video
from .svg_utils import audit_report, load_spec
from .trace import trace_raster

ROOT = Path(__file__).resolve().parents[2]


def _motion_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-p", "--preset", default="pop-in", help="Nazwa presetu ruchu (domyślnie: pop-in)")
    parser.add_argument("--duration", type=float, help="Czas trwania w sekundach")
    parser.add_argument("--fps", type=int, help="Liczba klatek na sekundę (eksport rastrowy)")
    parser.add_argument("--stagger", type=float, help="Opóźnienie między warstwami (0..1)")
    parser.add_argument("--amplitude", type=float, help="Skala ruchu (domyślnie 1.0)")
    parser.add_argument("--easing", help="Krzywa: ease_out_cubic, ease_out_back, ease_in_out_cubic, linear…")
    parser.add_argument("--loop", action="store_true", default=None, help="Wymuś pętlę")
    parser.add_argument("--no-loop", dest="loop", action="store_false", help="Wyłącz pętlę")
    parser.add_argument("--width", type=int, help="Szerokość wyjściowa w px")
    parser.add_argument("--height", type=int, help="Wysokość wyjściowa w px")
    parser.add_argument("--background", help="Kolor tła, np. '#ffffff' lub 'none' (przezroczyste)")


def _options(args: argparse.Namespace) -> dict[str, Any]:
    opts = {
        k: getattr(args, k)
        for k in ("duration", "fps", "stagger", "amplitude", "easing", "loop", "width", "height", "background")
        if getattr(args, k) is not None
    }
    if opts.get("background") == "none":
        opts["background"] = None
    return opts


def cmd_presets(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    print("Dostępne presety ruchu:\n")
    for name, meta in catalog["presets"].items():
        loop = "pętla" if meta["loop"] else "intro"
        print(f"  {name:16s} [{loop:5s}] {meta['label']} — {meta['description']}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    spec = load_spec(args.svg, measure=not args.no_measure)
    report = audit_report(spec)
    if args.json:
        json_path = Path(args.json)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"SVG: {report['file']}  viewBox={report['viewBox']}")
    print(f"Warstwy: {report['stats']['layers']} | ścieżki: {report['stats']['paths']} | "
          f"z obrysem: {report['stats']['stroked_layers']} | teksty: {report['stats']['texts']}")
    for layer in report["layers"]:
        print(f"  [{layer['index']:02d}] {layer['tag']:8s} {layer['id']} "
              f"bbox={layer['bbox']} center={layer['center']} stroke={layer['stroked']}")
    if report["warnings"]:
        print("\nUwagi:")
        for w in report["warnings"]:
            print(f"  ! {w}")
    if args.json:
        print(f"\nRaport JSON: {args.json}")
    return 0


def cmd_animate(args: argparse.Namespace) -> int:
    spec = load_spec(args.svg)
    params = MotionParams.from_options(args.preset, **_options(args))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(animated_svg(spec, params), encoding="utf-8")
    print(f"Animowane SVG ({args.preset}, {params.duration}s): {out}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    spec = load_spec(args.svg)
    params = MotionParams.from_options(args.preset, **_options(args))
    out = Path(args.out)
    if out.suffix.lower() == ".png" and args.sequence:
        paths = export_png_sequence(spec, params, out)
        print(f"Klatki PNG: {len(paths)} w {out}")
        return 0
    export_video(spec, params, out)
    print(f"Wyeksportowano ({args.preset}, {params.duration}s @ {params.fps}fps): {out}")
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    spec = load_spec(args.svg)
    catalog = load_catalog()
    names = [p.strip() for p in args.presets.split(",") if p.strip()]
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    opts = _options(args)
    items: list[dict[str, Any]] = []

    for name in names:
        if name not in catalog["presets"]:
            raise ValueError(f"Nieznany preset '{name}'")
        meta = catalog["presets"][name]
        preset_opts = dict(opts)
        if "duration" not in preset_opts and args.use_preset_duration:
            preset_opts["duration"] = meta["duration"]
        params = MotionParams.from_options(name, **preset_opts)
        svg_path = out_dir / f"{spec.name}-{name}.svg"
        svg_path.write_text(animated_svg(spec, params), encoding="utf-8")
        files = {"SVG": svg_path.name}
        for fmt in formats:
            if fmt == "svg":
                continue
            if fmt == "png":
                seq = out_dir / f"{spec.name}-{name}-frames"
                export_png_sequence(spec, params, seq)
            else:
                target = out_dir / f"{spec.name}-{name}.{fmt}"
                export_video(spec, params, target)
                files[fmt.upper()] = target.name
        items.append({
            "preset": name,
            "label": meta["label"],
            "description": meta["description"],
            "svg_path": str(svg_path),
            "files": files,
        })
        print(f"  ✓ {name}")

    gallery_path = build_gallery(items, out_dir / "gallery.html", title=spec.name, default_bg=args.gallery_bg)
    report = {"source": args.svg, "viewBox": list(spec.viewbox), "audit": audit_report(spec), "items": items}
    (out_dir / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nGaleria: {gallery_path}\nRaport: {out_dir / 'report.json'}")
    return 0


def cmd_optimize(args: argparse.Namespace) -> int:
    src = Path(args.svg)
    out = Path(args.out) if args.out else src
    svgo = ROOT / "node_modules" / ".bin" / "svgo"
    if svgo.exists():
        cmd = [str(svgo), str(src), "-o", str(out), "--config", str(ROOT / "svgo.config.js")]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(result.stderr, file=sys.stderr)
            return result.returncode
        before, after = src.stat().st_size, out.stat().st_size
        print(f"SVGO: {before} B → {after} B ({out})")
        return 0
    # Fallback: simple XML cleanup (comments / blank text) via load_spec
    spec = load_spec(src)
    out.write_text(etree.tostring(spec.root, encoding="unicode"), encoding="utf-8")
    print(f"Podstawowa normalizacja XML (zainstaluj svgo dla pełnej optymalizacji): {out}")
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    palette = []
    if args.palette:
        for entry in args.palette.split(","):
            name, hexval = entry.split("=", 1)
            palette.append((name.strip(), hexval.strip()))
    svg, meta = trace_raster(
        args.image,
        palette=palette or None,
        background=args.background,
        denoise=args.denoise,
        speckle=args.speckle,
        precision=args.precision,
        crop=not args.no_crop,
        pad=args.pad,
        split=args.split,
        bg_tolerance=args.bg_tolerance,
        defringe=args.defringe,
        refine=args.refine,
        micro=args.micro,
        engine=args.engine,
        iso_tol=args.iso_tol,
        iso_corner=args.iso_corner,
        iso_smooth=args.iso_smooth,
        iso_min_area=args.iso_min_area,
        iso_scale=args.iso_scale,
        iso_exact_colors=not args.iso_brand_colors,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    print(f"Wektor: {out}  warstwy={meta['layers']}  ścieżki={meta['total_paths']}")
    if args.json:
        jp = Path(args.json)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="motionkit", description="Narzędzia do animacji logo i grafiki wektorowej")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("presets", help="Wypisz presety ruchu")
    p.set_defaults(func=cmd_presets)

    p = sub.add_parser("inspect", help="Audyt pliku SVG i wykrywanie warstw")
    p.add_argument("svg")
    p.add_argument("--json", help="Zapisz raport do pliku JSON")
    p.add_argument("--no-measure", action="store_true", help="Pomiń pomiar bboxów przez render")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("animate", help="Wygeneruj animowane SVG (CSS keyframes)")
    p.add_argument("svg")
    p.add_argument("-o", "--out", required=True)
    _motion_args(p)
    p.set_defaults(func=cmd_animate)

    p = sub.add_parser("render", help="Eksportuj animację do GIF / MP4 / WebM / PNG")
    p.add_argument("svg")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--sequence", action="store_true", help="Przy .png zapisz sekwencję klatek do katalogu")
    _motion_args(p)
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("batch", help="Wygeneruj wszystkie presety + galerię HTML")
    p.add_argument("svg")
    p.add_argument("-o", "--out", required=True, help="Katalog wyjściowy")
    p.add_argument("--presets", default="pop-in,draw-on,wipe-reveal,spin-assemble,slam-in,float-loop,pulse-glow")
    p.add_argument("--formats", default="svg,gif,mp4,webm", help="Formaty eksportu: svg,gif,mp4,webm,png")
    p.add_argument("--use-preset-duration", action="store_true", help="Użyj domyślnego czasu każdego presetu")
    p.add_argument("--gallery-bg", choices=["dark", "light", "checker"], default="dark", help="Domyślne tło galerii")
    _motion_args(p)
    p.set_defaults(func=cmd_batch)

    p = sub.add_parser("trace", help="Przenieś raster (JPG/PNG) na czysty, warstwowy wektor SVG")
    p.add_argument("image")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--palette", help="Kolory marki: 'dark-red=#9E131A,red=#E10025,black=#08080A'")
    p.add_argument("--background", default="#FFFFFF", help="Kolor tła do usunięcia (domyślnie #FFFFFF)")
    p.add_argument("--engine", choices=["iso", "vtracer"], default="iso",
                   help="iso = pokrycie+poziomica+Bézery (jakość), vtracer = klasyczny tor siatkowy (szybko)")
    p.add_argument("--iso-tol", type=float, default=0.25,
                   help="Tolerancja dopasowania krzywych w torze iso (px)")
    p.add_argument("--iso-corner", type=float, default=50.0,
                   help="Kąt (stopnie), od którego tor iso uznaje narożnik")
    p.add_argument("--iso-smooth", type=float, default=0.5,
                   help="Wygładzenie pola pokrycia (px) w torze iso")
    p.add_argument("--iso-min-area", type=float, default=40.0,
                   help="Minimalne pole kształtu (px²) w torze iso — odsiewa plamki")
    p.add_argument("--iso-scale", type=float, default=1.0,
                   help="Trace w ułamku rozdzielczości źródła (0.5 dla JPG powiększonych 2×)")
    p.add_argument("--iso-brand-colors", action="store_true",
                   help="Wypełnij nominalną paletą zamiast kolorów zmierzonych ze źródła")
    p.add_argument("--denoise", type=int, default=3, help="Rozmiar filtra medianowego (1 = wyłączony)")
    p.add_argument("--speckle", type=int, default=6, help="Usuwanie drobnych plam")
    p.add_argument("--precision", type=int, default=1, help="Dokładność współrzędnych ścieżek")
    p.add_argument("--pad", type=float, default=0.05, help="Margines przy przycinaniu viewBox (ułamek)")
    p.add_argument("--no-crop", action="store_true", help="Nie przycinaj pustych marginesów")
    p.add_argument("--bg-tolerance", type=int, default=48,
                   help="Jak blisko tła musi być piksel, by został uznany za tło (mniej = więcej kształtu)")
    p.add_argument("--defringe", type=int, default=5,
                   help="Otwarcie masek (px) — usuwa frędzle koloru na styku kształtów; 0 wyłącza")
    p.add_argument("--refine", type=float, default=0.6,
                   help="Tolerancja oczyszczania geometrii (px): proste prostują się, łuki wygładzają; 0 wyłącza")
    p.add_argument("--micro", type=float, default=0.45,
                   help="Tolerancja sklejania mikro-segmentów (px); 0 wyłącza")
    p.add_argument("--split", action="store_true",
                   help="Rozdziel znak i napis (największa pozioma przerwa) na osobne warstwy")
    p.add_argument("--json", help="Zapisz metadane trace'ingu do JSON")
    p.set_defaults(func=cmd_trace)

    p = sub.add_parser("optimize", help="Zoptymalizuj SVG przez svgo")
    p.add_argument("svg")
    p.add_argument("-o", "--out")
    p.set_defaults(func=cmd_optimize)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"Błąd: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
