"""BETBOARD — animacje pojedynczych elementów (kawałki znaku + litery napisu).

Źródło: ``assets/betboard/BetboardLogoWektor.svg``. Plik jest SVG, ale zawiera wyłącznie
osadzony raster (PNG w <image>), więc najpierw zamieniamy go na warstwowy wektor
(``motionkit trace`` z paletą marki), a potem:

* każdy kawałek znaku dostaje nazwę ``mark-<kolor>-<n>`` (od góry do dołu),
* litery napisu są grupowane w ``letter-<X>`` (B, E, T, B, O, A, R, D — od lewej),
  bo np. „E” składa się z trzech pasów, a „T” z dwóch kawałków,
* presety ruchu działają na tych grupach: kolejność w pliku = kolejność wjazdu.

Uruchomienie (z katalogu repo):

    .venv/bin/python tools/build_betboard_layers.py            # wektor + animacje + galeria
    .venv/bin/python tools/build_betboard_layers.py --vectors  # tylko wektor elementów
    .venv/bin/python tools/build_betboard_layers.py --svg-only # animacje tylko SVG
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import tempfile
import time
from pathlib import Path

from lxml import etree
from PIL import Image

from motionkit import MotionParams, animated_svg, export_video, load_catalog, load_spec
from motionkit.gallery import build_gallery
from motionkit.svg_utils import SVG_NS, q, xml_to_string
from motionkit.trace import trace_raster

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets" / "betboard"
SOURCE = ASSETS / "BetboardLogoWektor.svg"
ELEMENTS_SVG = ASSETS / "betboard-layers.svg"
ELEMENTS_MAP = ASSETS / "betboard-layers.json"
OUT = ASSETS / "animations"
GALLERY = OUT / "layers-gallery.html"
REPORT = OUT / "layers-report.json"

PALETTE = "dark-red=#9E131A,red=#E10025,black=#08080A"
WORD = "BETBOARD"  # kolejność liter napisu od lewej
WORD_TOP_RATIO = 0.82  # elementy poniżej tej części wysokości viewBox to napis
PRESETS = [
    "slide-in-left", "slide-in-right", "slide-in-top", "slide-in-bottom",
    "slam-in", "pop-in", "wipe-reveal", "spin-assemble", "focus-in",
    "flip-build", "orbit-build", "squash-drop", "shutter-reveal",
]
VIDEO_WIDTH = 480
# dobrane na podstawie porównania z oryginałem (średni błąd 0,544/255; domyślne 0,846)
TRACE_SMOOTH = 1.2
TRACE_TOL = 0.03
TRACE_CORNER = 20.0  # niższy próg: więcej narożników zostaje ostrych
TRACE_STRAIGHT = 0.3




# Czyszczenie geometrii: krótkie segmenty kubiczne (cięciwa < CLEAN_TAU) na narożnikach
# tworzą wypustki („uszka”). Zamieniamy je na proste odcinki.
CLEAN_TAU = 1.5
CLEAN_FLAT = 0.1  # krzywe z punktami kontrolnymi w tej odległości od cięciwy -> odcinki
import re, math
def _parse(d):
    toks=re.findall(r'[MCLZ]|-?\d+\.?\d*',d)
    subs=[]; cur=None; start=None; i=0
    for t in [x for x in toks]:
        pass
    i=0
    while i<len(toks):
        t=toks[i]
        if t=='M':
            start=(float(toks[i+1]),float(toks[i+2])); cur=start; subs.append({'start':start,'segs':[]}); i+=3
        elif t=='L':
            end=(float(toks[i+1]),float(toks[i+2])); subs[-1]['segs'].append(('L',end)); cur=end; i+=3
        elif t=='C':
            v=[float(x) for x in toks[i+1:i+7]]
            subs[-1]['segs'].append(('C',(v[0],v[1]),(v[2],v[3]),(v[4],v[5]))); cur=(v[4],v[5]); i+=7
        elif t=='Z':
            subs[-1]['closed']=True; i+=1
        else: i+=1
    return subs
def _cur_start(sub):
    return sub['start']
def clean_d(d, tau=1.5):
    subs=_parse(d); out=[]
    for sub in subs:
        cur=sub['start']; segs=[]
        for s in sub['segs']:
            end=s[-1]
            if s[0]=='C' and math.dist(cur,end)<tau:
                segs.append(('L',end))
            else:
                segs.append(s)
            cur=end
        # drop zero-length lines
        clean=[]; p=sub['start']
        for s in segs:
            if s[0]=='L' and math.dist(p,s[1])<1e-3: continue
            clean.append(s); p=s[-1]
        f=lambda v: ('%.2f'%v).rstrip('0').rstrip('.')
        parts=[f"M{f(sub['start'][0])} {f(sub['start'][1])}"]
        for s in clean:
            if s[0]=='L': parts.append(f"L{f(s[1][0])} {f(s[1][1])}")
            else: parts.append("C"+" ".join(f"{f(x)} {f(y)}" for x,y in s[1:]))
        if sub.get('closed'): parts.append('Z')
        out.append(''.join(parts))
    return ''.join(out)


import math
def _dist_line(p,a,b):
    (x0,y0),(x1,y1)=a,b
    dx,dy=x1-x0,y1-y0; L=math.hypot(dx,dy)
    if L<1e-9: return math.dist(p,a)
    return abs(dy*p[0]-dx*p[1]+x1*y0-y1*x0)/L
def flatten_d(d, eps=0.15, tau=1.5):
    subs=_parse(d); out=[]
    f=lambda v: ('%.2f'%v).rstrip('0').rstrip('.')
    for sub in subs:
        cur=sub['start']; segs=[]
        for s in sub['segs']:
            end=s[-1]
            if s[0]=='C':
                c1,c2=s[1],s[2]
                flat = max(_dist_line(c1,cur,end),_dist_line(c2,cur,end))<eps
                if flat or math.dist(cur,end)<tau:
                    segs.append(('L',end))
                else: segs.append(s)
            else: segs.append(s)
            cur=end
        parts=[f"M{f(sub['start'][0])} {f(sub['start'][1])}"]
        p=sub['start']
        for s in segs:
            if s[0]=='L':
                if math.dist(p,s[1])<1e-3: continue
                parts.append(f"L{f(s[1][0])} {f(s[1][1])}")
            else: parts.append("C"+" ".join(f"{f(x)} {f(y)}" for x,y in s[1:]))
            p=s[-1]
        if sub.get('closed'): parts.append('Z')
        out.append(''.join(parts))
    return ''.join(out)


def extract_embedded_png(svg_path: Path, dest: Path) -> Path:
    """Wyciąga osadzony raster z SVG i składa go na białym tle (trace działa na RGB)."""
    text = svg_path.read_text(encoding="utf-8")
    m = re.search(r"base64,([A-Za-z0-9+/=]+)", text)
    if not m:
        raise ValueError(f"{svg_path.name}: brak osadzonego rastra (base64)")
    src = dest.with_suffix(".src.png")
    src.write_bytes(base64.b64decode(m.group(1)))
    img = Image.open(src).convert("RGBA")
    flat = Image.new("RGBA", img.size, (255, 255, 255, 255))
    flat.alpha_composite(img)
    flat.convert("RGB").save(dest)
    return dest


def _flat_paths_svg(traced_svg: str) -> tuple[etree._Element, list[dict]]:
    """Spłaszcza grupy kolorów do listy ścieżek (każda z kolorem swojej warstwy)."""
    src = etree.fromstring(traced_svg.encode("utf-8"))
    vb = src.get("viewBox")
    root = etree.Element(q("svg"), nsmap={None: SVG_NS})
    root.set("viewBox", vb)
    root.set("width", src.get("width"))
    root.set("height", src.get("height"))
    paths: list[dict] = []
    for group in src:
        if not isinstance(group.tag, str):
            continue
        color = group.get("data-color", "")
        colour_name = re.sub(r"-\d+$", "", group.get("id", "").replace("color-", ""))
        for p in group:
            if not isinstance(p.tag, str) or etree.QName(p).localname != "path":
                continue
            node = etree.SubElement(root, q("path"))
            node.set("d", p.get("d"))
            node.set("fill", group.get("fill"))
            node.set("fill-rule", "evenodd")
            paths.append({"node": node, "color": color, "colour_name": colour_name})
    return root, paths


def _measure(root: etree._Element, paths: list[dict], tmp: Path) -> list[dict]:
    """Zmierz bboxy każdej ścieżki renderem (ta sama metoda co silnik animacji)."""
    probe = tmp / "probe.svg"
    probe.write_text(xml_to_string(root), encoding="utf-8")
    spec = load_spec(probe)
    if len(spec.layers) != len(paths):
        raise RuntimeError("Liczba zmierzonych warstw nie zgadza się z liczbą ścieżek")
    for item, layer in zip(paths, spec.layers):
        x, y, w, h = layer.bbox
        item["bbox"] = (x, y, w, h)
    return paths


def _group_word(word_items: list[dict]) -> list[list[dict]]:
    """Łączy kawałki napisu, których zakresy X się nakładają (np. pasy E, kreska i belka T)."""
    items = sorted(word_items, key=lambda i: i["bbox"][0])
    groups: list[list[dict]] = []
    cur_end = None
    for item in items:
        x0, _, w, _ = item["bbox"]
        if groups and cur_end is not None and x0 < cur_end:
            groups[-1].append(item)
            cur_end = max(cur_end, x0 + w)
        else:
            groups.append([item])
            cur_end = x0 + w
    return groups


def _name_mark(items: list[dict]) -> list[tuple[str, list[dict]]]:
    """Kawałki znaku: każdy kawałek osobno, od góry do dołu, z numerem per kolor."""
    counters: dict[str, int] = {}
    out = []
    for item in sorted(items, key=lambda i: i["bbox"][1] + i["bbox"][3] / 2):
        key = item["colour_name"] or "mark"
        counters[key] = counters.get(key, 0) + 1
        out.append((f"mark-{key}-{counters[key]}", [item]))
    return out


def build_element_groups(traced_svg: str, tmp: Path) -> tuple[etree._Element, list[dict]]:
    root, paths = _flat_paths_svg(traced_svg)
    paths = _measure(root, paths, tmp)
    vb_h = float(root.get("viewBox").split()[3])
    split_y = WORD_TOP_RATIO * vb_h

    mark = [p for p in paths if p["bbox"][1] + p["bbox"][3] / 2 < split_y]
    word = [p for p in paths if p["bbox"][1] + p["bbox"][3] / 2 >= split_y]

    letters = _group_word(word)
    if len(letters) != len(WORD):
        raise RuntimeError(f"Napis: znaleziono {len(letters)} liter zamiast {len(WORD)}")
    groups = _name_mark(mark)
    for ch, items in zip(WORD, letters):
        groups.append((f"letter-{ch}", items))
    # kolejność w pliku = kolejność wjazdu: najpierw znak (od góry), potem litery od lewej
    return root, groups


def write_elements(groups: list[tuple[str, list[dict]]], root_template: etree._Element, out_svg: Path, out_map: Path) -> dict:
    root = etree.Element(q("svg"), nsmap={None: SVG_NS})
    for k in ("viewBox", "width", "height"):
        root.set(k, root_template.get(k))
    root.set("data-source", SOURCE.name)

    meta_items = []
    for index, (name, items) in enumerate(groups):
        if len(items) == 1:
            node = items[0]["node"]
            node.set("data-name", name)
            node.set("id", name)
            root.append(node)
        else:
            g = etree.SubElement(root, q("g"))
            g.set("id", name)
            g.set("data-name", name)
            for item in items:
                g.append(item["node"])
        xs = [i["bbox"] for i in items]
        x0 = min(b[0] for b in xs)
        y0 = min(b[1] for b in xs)
        x1 = max(b[0] + b[2] for b in xs)
        y1 = max(b[1] + b[3] for b in xs)
        meta_items.append({
            "index": index,
            "name": name,
            "pieces": len(items),
            "colors": sorted({i["color"] for i in items}),
            "bbox": [round(x0, 2), round(y0, 2), round(x1 - x0, 2), round(y1 - y0, 2)],
        })

    out_svg.parent.mkdir(parents=True, exist_ok=True)
    out_svg.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n' + xml_to_string(root) + "\n",
        encoding="utf-8",
    )
    meta = {"source": SOURCE.name, "palette": PALETTE, "elements": meta_items}
    out_map.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta


def build_vectors() -> dict:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        png = extract_embedded_png(SOURCE, tmp / "source.png")
        palette = [tuple(entry.split("=", 1)) for entry in PALETTE.split(",")]
        traced, _ = trace_raster(png, palette=palette, split=True, speckle=6, iso_smooth=TRACE_SMOOTH, iso_tol=TRACE_TOL,
                                  iso_corner=TRACE_CORNER, iso_straight=TRACE_STRAIGHT)
        root, groups = build_element_groups(traced, tmp)
        meta = write_elements(groups, root, ELEMENTS_SVG, ELEMENTS_MAP)
        cleaned = ELEMENTS_SVG.read_text(encoding="utf-8")
        for m_ in re.finditer(r' d="([^"]+)"', cleaned):
            pass
        cleaned = re.sub(r' d="([^"]+)"', lambda m_: f' d="{flatten_d(m_.group(1), CLEAN_FLAT, CLEAN_TAU)}"', cleaned)
        ELEMENTS_SVG.write_text(cleaned, encoding="utf-8")
    print(f"✓ elementy {ELEMENTS_SVG.name}: {len(meta['elements'])} grup")
    for item in meta["elements"]:
        print(f"   [{item['index']:02d}] {item['name']:14s} kawałki={item['pieces']} bbox={item['bbox']}")
    return meta


def build_animations(svg_only: bool = False, formats: tuple[str, ...] = ("gif", "mp4", "webm")) -> list[dict]:
    catalog = load_catalog()
    OUT.mkdir(parents=True, exist_ok=True)
    spec = load_spec(ELEMENTS_SVG)
    items: list[dict] = []
    for preset in PRESETS:
        meta = catalog["presets"][preset]
        params = MotionParams.from_options(preset, duration=meta["duration"], background=None)
        stem = f"betboard-layers-{preset}"
        svg_path = OUT / f"{stem}.svg"
        text = animated_svg(spec, params)
        etree.fromstring(text.encode("utf-8"))
        svg_path.write_text(text, encoding="utf-8")
        files = {"SVG": svg_path.name}
        if not svg_only:
            vparams = MotionParams.from_options(preset, duration=meta["duration"], background=None, width=VIDEO_WIDTH)
            for fmt in formats:
                target = OUT / f"{stem}.{fmt}"
                export_video(spec, vparams, target)
                files[fmt.upper()] = target.name
        items.append({
            "preset": preset,
            "label": f"Elementy BETBOARD · {meta['label']}",
            "description": meta["description"],
            "category": meta.get("category", "intro"),
            "svg_path": str(svg_path.relative_to(ROOT)),
            "files": files,
        })
        print(f"✓ {stem}", flush=True)
    return items


def main() -> None:
    parser = argparse.ArgumentParser(description="Animacje elementów BETBOARD")
    parser.add_argument("--vectors", action="store_true", help="tylko wektor elementów")
    parser.add_argument("--svg-only", action="store_true", help="animacje tylko do SVG (bez wideo)")
    parser.add_argument("--formats", default="gif,mp4,webm")
    args = parser.parse_args()

    started = time.time()
    build_vectors()
    if not args.vectors:
        items = build_animations(svg_only=args.svg_only, formats=tuple(args.formats.split(",")))
        build_gallery(items, GALLERY, title="BETBOARD — elementy i litery", default_bg="light")
        REPORT.write_text(json.dumps({"background": "transparent", "items": items}, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"✓ galeria: {GALLERY.relative_to(ROOT)}")
    print(f"gotowe w {time.time() - started:.1f}s")


if __name__ == "__main__":
    main()
