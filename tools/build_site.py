"""Build the static GitHub Pages site (docs/) for the logo motion kit.

Usage:  .venv/bin/python tools/build_site.py
Output: docs/index.html, docs/.nojekyll, docs/betboard-logo.svg, docs/betboard-lockup.svg
"""

from __future__ import annotations

import html
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
ASSETS = ROOT / "assets" / "betboard"
CATALOG = json.loads((ROOT / "presets" / "motion.json").read_text(encoding="utf-8"))

def _measured_palette() -> list[tuple[str, str]]:
    """Kolory wypełnień: zmierzone ze źródła (tak wygląda oryginał), z fallbackiem na paletę marki."""
    fallback = [("#9E131A", "ciemna czerwień"), ("#E10025", "czerwień"), ("#08080A", "czerń")]
    path = ASSETS / "betboard-logo-trace.json"
    if not path.exists():
        return fallback
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return fallback
    measured = meta.get("measured_colors") or {}
    names = {"dark-red": "ciemna czerwień", "red": "czerwień", "black": "czerń"}
    out = []
    for key, label in names.items():
        value = measured.get(key)
        nominal = {"dark-red": "#9E131A", "red": "#E10025", "black": "#08080A"}[key]
        out.append((value or nominal, label))
    return out


BRAND = {
    "name": "BETBOARD",
    "tagline": "LOVE SPORT · RESPECT MONEY",
    "palette": _measured_palette(),
}

GROUPS = [
    {
        "id": "mark",
        "title": "Znak + BETBOARD",
        "file": "betboard-logo.svg",
        "source": ASSETS / "betboard-logo.svg",
        "note": "kwadratowy znak 3D + wordmark · 5 warstw · 14 animacji",
    },
    {
        "id": "lockup",
        "title": "Lockup z hasłem",
        "file": "betboard-lockup.svg",
        "source": ASSETS / "betboard-lockup.svg",
        "note": "znak + LOVE SPORT RESPECT MONEY · 3 warstwy · 6 animacji",
    },
    {
        "id": "layers",
        "title": "Warstwy — nowa wersja",
        "file": "betboard-layers.svg",
        "source": ASSETS / "betboard-layers.svg",
        "note": "11 kawałków znaku + 8 liter (B E T B O A R D) · wygładzone krawędzie i narożniki",
    },
    {
        "id": "layers-v5",
        "title": "Warstwy — wersja 5 (proste krawędzie bez uszek)",
        "file": "betboard-layers-v5.svg",
        "source": ASSETS / "betboard-layers-v5.svg",
        "note": "ciemnoczerwone bloki boczne jako proste wielokąty · bez uskoków w narożnikach · styk z czarną bryłą domknięty (bez prześwitu)",
    },
    {
        "id": "layers-v4",
        "title": "Warstwy — wersja 4 (równe litery i kropki)",
        "file": "betboard-layers-v4.svg",
        "source": ASSETS / "betboard-layers-v4.svg",
        "note": "litery E i T jako zaokrąglone prostokąty, kropki jako koła · krawędzie dopasowane do PNG",
    },
    {
        "id": "layers-v3",
        "title": "Warstwy — wersja 3 (dopasowane krawędzie)",
        "file": "betboard-layers-v3.svg",
        "source": ASSETS / "betboard-layers-v3.svg",
        "note": "te same 19 warstw · proste krawędzie dopasowane subpikselowo do oryginału PNG",
    },
    {
        "id": "elements-v1",
        "title": "Warstwy — poprzednia wersja",
        "file": "betboard-elements.svg",
        "source": ASSETS / "betboard-elements.svg",
        "note": "poprzednia wersja zachowana do porównania · te same 19 warstw",
    },
]


def animation_svgs(group: dict) -> list[tuple[str, Path]]:
    """Animacje danej grupy w kolejności z katalogu presetów."""
    stem = Path(group["file"]).stem
    found = []
    for preset in CATALOG["presets"]:
        path = ASSETS / "animations" / f"{stem}-{preset}.svg"
        if path.exists():
            found.append((preset, path))
    return found

CSS = """
:root {
  --bg:#0b0e15; --panel:#141922; --panel-2:#1b2230; --line:#27303f;
  --text:#eef2fa; --muted:#98a5bb; --accent:#e10025; --accent-2:#ff4757;
  --radius:16px;
}
body.light {
  --bg:#f5f7fb; --panel:#ffffff; --panel-2:#eef2f8; --line:#dbe2ee;
  --text:#101722; --muted:#5a6779; --accent:#c00020;
}
* { box-sizing:border-box; }
html { scroll-behavior:smooth; }
body {
  margin:0; background:var(--bg); color:var(--text);
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  -webkit-font-smoothing:antialiased;
}
a { color:inherit; }
.wrap { width:min(1180px, 100% - 40px); margin-inline:auto; }
header.top {
  position:sticky; top:0; z-index:50; backdrop-filter:blur(14px);
  background:color-mix(in srgb, var(--bg) 82%, transparent);
  border-bottom:1px solid var(--line);
}
.top-in { display:flex; align-items:center; gap:16px; padding:14px 0; flex-wrap:wrap; }
.brand { display:flex; align-items:center; gap:10px; font-weight:800; letter-spacing:-0.02em; }
.brand .dot { width:10px; height:10px; border-radius:50%; background:var(--accent); box-shadow:0 0 0 4px color-mix(in srgb, var(--accent) 22%, transparent); }
.brand small { display:block; font-weight:500; font-size:11px; letter-spacing:0.14em; color:var(--muted); text-transform:uppercase; }
nav.top-nav { display:flex; gap:6px; margin-left:auto; flex-wrap:wrap; }
nav.top-nav a { text-decoration:none; font-size:13px; color:var(--muted); padding:8px 12px; border-radius:9px; border:1px solid transparent; }
nav.top-nav a:hover { color:var(--text); border-color:var(--line); background:var(--panel); }
button {
  font:inherit; font-size:13px; color:var(--text); background:var(--panel);
  border:1px solid var(--line); border-radius:10px; padding:8px 13px; cursor:pointer;
  transition:border-color .15s, color .15s, background .15s;
}
button:hover { border-color:var(--accent); }
button[aria-pressed="true"] { border-color:var(--accent); color:var(--accent); }
.hero { padding:56px 0 24px; display:grid; grid-template-columns:1.05fr .95fr; gap:40px; align-items:center; }
.hero h1 { font-size:clamp(34px, 5vw, 58px); line-height:1.02; letter-spacing:-0.035em; margin:0 0 16px; }
.hero h1 em { font-style:normal; color:var(--accent); }
.hero p.lead { color:var(--muted); font-size:16px; line-height:1.6; margin:0 0 22px; max-width:52ch; }
.tagline { font-size:12px; letter-spacing:0.22em; text-transform:uppercase; color:var(--muted); margin:0 0 14px; }
.tagline b { color:var(--text); font-weight:600; }
.chips { display:flex; gap:8px; flex-wrap:wrap; }
.chip { display:inline-flex; align-items:center; gap:7px; font-size:12px; padding:6px 11px; border-radius:99px; background:var(--panel); border:1px solid var(--line); color:var(--muted); }
.chip i { width:11px; height:11px; border-radius:3px; display:inline-block; }
.hero-stage {
  border-radius:22px; border:1px solid var(--line); padding:28px;
  background:
    radial-gradient(circle at 50% 35%, color-mix(in srgb, var(--accent) 12%, transparent), transparent 62%),
    var(--panel);
  display:grid; place-items:center; min-height:420px;
}
.hero-stage svg { width:auto; height:min(56vh, 420px); max-width:100%; }
.checker {
  background-image:
    linear-gradient(45deg, var(--panel-2) 25%, transparent 25%),
    linear-gradient(-45deg, var(--panel-2) 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, var(--panel-2) 75%),
    linear-gradient(-45deg, transparent 75%, var(--panel-2) 75%);
  background-size:22px 22px; background-position:0 0, 0 11px, 11px -11px, -11px 0;
  background-color:var(--panel);
}
.bar { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin:26px 0 8px; }
.bar .sep { width:1px; height:24px; background:var(--line); margin-inline:6px; }
section { padding:46px 0; border-top:1px solid var(--line); }
section h2 { font-size:13px; letter-spacing:0.18em; text-transform:uppercase; color:var(--muted); margin:0 0 6px; font-weight:600; }
section p.sub { margin:0 0 24px; font-size:15px; color:var(--muted); max-width:70ch; line-height:1.65; }
.tabs { display:flex; gap:6px; margin:18px 0 20px; flex-wrap:wrap; }
.grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(268px, 1fr)); gap:18px; }
.grid[hidden] { display:none; }
.card { background:var(--panel); border:1px solid var(--line); border-radius:var(--radius); overflow:hidden; display:flex; flex-direction:column; }
.stage { height:216px; display:grid; place-items:center; padding:16px; }
.stage svg { max-width:100%; max-height:100%; width:auto; height:100%; }
.card .meta { padding:13px 15px 15px; border-top:1px solid var(--line); }
.card h3 { margin:0 0 3px; font-size:14px; letter-spacing:-0.01em; }
.card code { font-size:11px; color:var(--accent); }
.card p { margin:6px 0 0; font-size:12px; line-height:1.5; color:var(--muted); }
.vectors { display:grid; grid-template-columns:repeat(auto-fill, minmax(300px, 1fr)); gap:18px; }
.vector { background:var(--panel); border:1px solid var(--line); border-radius:var(--radius); padding:20px; display:flex; flex-direction:column; gap:14px; }
.vector .preview { border-radius:12px; padding:18px; display:grid; place-items:center; background:#fff; min-height:260px; }
.vector .preview svg { max-height:240px; width:auto; max-width:100%; }
.vector h3 { margin:0; font-size:15px; }
.vector .facts { font-size:12px; color:var(--muted); line-height:1.6; }
.vector .row { display:flex; gap:8px; flex-wrap:wrap; margin-top:auto; }
.vector a.btn { text-decoration:none; font-size:12px; padding:8px 12px; border-radius:9px; border:1px solid var(--line); }
.vector a.btn:hover { border-color:var(--accent); color:var(--accent); }
pre {
  background:var(--panel-2); border:1px solid var(--line); border-radius:12px;
  padding:16px 18px; overflow:auto; font-size:12.5px; line-height:1.65; margin:0 0 18px;
}
pre code { color:var(--text); }
code.inline { background:var(--panel-2); border:1px solid var(--line); border-radius:6px; padding:1px 6px; font-size:12px; }
table { width:100%; border-collapse:collapse; font-size:13px; }
th, td { text-align:left; padding:10px 12px; border-bottom:1px solid var(--line); }
th { color:var(--muted); font-weight:600; font-size:11px; letter-spacing:0.12em; text-transform:uppercase; }
td code { color:var(--accent); font-size:12px; }
.two { display:grid; grid-template-columns:1fr 1fr; gap:32px; align-items:start; }
footer { padding:34px 0 54px; color:var(--muted); font-size:12px; border-top:1px solid var(--line); }
footer a { color:var(--text); }
body.paused svg * { animation-play-state:paused !important; }
@media (max-width: 860px) {
  .hero { grid-template-columns:1fr; padding-top:34px; }
  .hero-stage { min-height:320px; }
  .two { grid-template-columns:1fr; }
}
"""

JS = """
const body = document.body;

// restart animacji CSS: podmiana węzłów SVG na świeże kopie
document.querySelectorAll('[data-restart]').forEach(btn => btn.addEventListener('click', () => {
  body.classList.remove('paused');
  document.querySelectorAll('[data-pause]').forEach(b => {
    b.setAttribute('aria-pressed', 'false');
    b.textContent = 'Pauza';
  });
  document.querySelectorAll('svg[data-anim]').forEach(el => {
    const fresh = el.cloneNode(true);
    el.parentNode.replaceChild(fresh, el);
  });
}));

document.querySelectorAll('[data-pause]').forEach(btn => btn.addEventListener('click', () => {
  const paused = body.classList.toggle('paused');
  btn.setAttribute('aria-pressed', String(paused));
  btn.textContent = paused ? 'Wznów' : 'Pauza';
}));

const setBg = (mode) => {
  body.classList.toggle('light', mode !== 'dark');
  document.querySelectorAll('.sky').forEach(el => el.classList.toggle('checker', mode === 'checker'));
};
document.querySelectorAll('[data-bg]').forEach(btn => btn.addEventListener('click', () => {
  document.querySelectorAll('[data-bg]').forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
  setBg(btn.dataset.bg);
}));

document.querySelectorAll('[data-tab]').forEach(btn => btn.addEventListener('click', () => {
  document.querySelectorAll('[data-tab]').forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
  document.querySelectorAll('[data-group]').forEach(el => {
    el.hidden = el.dataset.group !== btn.dataset.tab;
  });
}));
"""


TOTAL_ANIM = sum(len(animation_svgs(group)) for group in GROUPS)
PRESET_COUNT = len(CATALOG["presets"])


def inline_svg(path: Path) -> str:
    svg = path.read_text(encoding="utf-8")
    if svg.startswith("<?xml"):
        svg = svg.split("?>", 1)[1].lstrip()
    return svg.replace("<svg ", '<svg data-anim="1" ', 1)


def card(svg: str, title: str, preset: str, description: str, sky: bool) -> str:
    stage_class = "stage sky checker" if sky else "stage sky"
    return f"""      <article class="card">
        <div class="{stage_class}">{svg}</div>
        <div class="meta">
          <h3>{html.escape(title)}</h3>
          <code>{html.escape(preset)}</code>
          <p>{html.escape(description)}</p>
        </div>
      </article>"""


def build() -> Path:
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    for group in GROUPS:
        shutil.copy2(group["source"], DOCS / group["file"])

    first = GROUPS[0]
    hero_preset = "orbit-build"
    hero_path = ASSETS / "animations" / f"{Path(first['file']).stem}-{hero_preset}.svg"
    if not hero_path.exists():
        hero_path = ASSETS / "animations" / f"{Path(first['file']).stem}-slam-in.svg"
    hero_svg = inline_svg(hero_path)

    tabs = "".join(
        f'<button data-tab="{g["id"]}" aria-pressed="{"true" if i == 0 else "false"}">{html.escape(g["title"])}</button>'
        for i, g in enumerate(GROUPS)
    )

    cards: list[str] = []
    for group in GROUPS:
        pieces = []
        for preset, path in animation_svgs(group):
            meta = CATALOG["presets"][preset]
            badge = "pętla" if meta.get("loop") else "wejście"
            pieces.append(card(inline_svg(path), meta["label"], f"{preset} · {badge}", meta["description"], sky=True))
        hidden = "" if group["id"] == first["id"] else " hidden"
        cards.append(
            f'    <div class="grid" data-group="{group["id"]}"{hidden}>\n'
            + "\n".join(pieces)
            + "\n    </div>"
        )

    vectors = ""
    for group in GROUPS:
        vectors += f"""      <article class="vector">
        <div class="preview">{inline_svg(DOCS / group["file"]).replace('data-anim="1" ', '')}</div>
        <div>
          <h3>{html.escape(group["title"])}</h3>
          <div class="facts">{html.escape(group["note"])}<br>wektor · przezroczyste tło · kolory zmierzone ze źródła</div>
        </div>
        <div class="row"><a class="btn" href="{group["file"]}" download>Pobierz SVG</a>
        <a class="btn" href="{group["file"]}" target="_blank" rel="noopener">Otwórz w nowej karcie</a></div>
      </article>"""

    swatches = "".join(
        f'<span class="chip"><i style="background:{hexv}"></i>{hexv} · {html.escape(name)}</span>'
        for hexv, name in BRAND["palette"]
    )

    preset_rows = "".join(
        f"<tr><td><code>{html.escape(key)}</code></td><td>{html.escape(meta['label'])}</td>"
        f"<td>{'pętla' if meta.get('loop') else 'wejście'}</td><td>{html.escape(meta['description'])}</td></tr>"
        for key, meta in CATALOG["presets"].items()
    )

    doc = f"""<!doctype html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{BRAND['name']} — logo w wektorze i ruchu</title>
<meta name="description" content="BETBOARD: logo przeniesione z JPG do czystego, warstwowego SVG i animowane w motion-kicie (SVG, GIF, MP4, WebM).">
<style>{CSS}</style>
</head>
<body class="light">
<header class="top">
  <div class="wrap top-in">
    <div class="brand"><span class="dot"></span><div>{BRAND['name']}<small>logo motion kit</small></div></div>
    <nav class="top-nav">
      <a href="#animacje">Animacje</a>
      <a href="#wektory">Wektory</a>
      <a href="#jak">Jak powstało</a>
      <a href="#presety">Presety</a>
    </nav>
  </div>
</header>

<main>
  <div class="wrap">
    <section class="hero" style="border:0">
      <div>
        <p class="tagline"><b>{BRAND['name']}</b> · {html.escape(BRAND['tagline'])}</p>
        <h1>Raster poszedł<br>w <em>wektor</em>.<br>I w ruch.</h1>
        <p class="lead">Trzy dostarczone JPG-i stały się dwoma czystymi plikami SVG: ostre krawędzie,
        prawdziwe otwory w literach, przezroczyste tło i kolory marki rozdzielone na warstwy.
        Te warstwy napędzają {TOTAL_ANIM} gotowych animacji — bez rysowania niczego od nowa.</p>
        <div class="chips">
          <span class="chip">2 wektory</span>
          <span class="chip">{TOTAL_ANIM} animacji</span>
          <span class="chip">SVG · GIF · MP4 · WebM</span>
          {swatches}
        </div>
      </div>
      <div class="hero-stage sky">{hero_svg}</div>
    </section>

    <div class="bar">
      <button data-restart>Odtwórz od nowa</button>
      <button data-pause aria-pressed="false">Pauza</button>
      <span class="sep"></span>
      <button data-bg="dark" aria-pressed="false">Tło ciemne</button>
      <button data-bg="light" aria-pressed="true">Tło jasne</button>
      <button data-bg="checker" aria-pressed="false">Przezroczystość</button>
    </div>
  </div>

  <div class="wrap">
    <section id="animacje">
      <h2>Animacje</h2>
      <p class="sub">Każda karta to jeden preset motion-kita nałożony na wektor. Animacje to czyste CSS
      w SVG — działają w przeglądarce, w Figmie i po eksporcie do GIF/MP4/WebM.</p>
      <div class="tabs">{tabs}</div>
{chr(10).join(cards)}
    </section>

    <section id="wektory">
      <h2>Wektory źródłowe</h2>
      <p class="sub">To są pliki, z których wszystko powstaje. Pobierz i wrzuć do Figmy, Illustratora
      albo na stronę — skalują się bez utraty jakości.</p>
      <div class="vectors">
{vectors}
      </div>
    </section>

    <section id="jak">
      <h2>Jak powstało</h2>
      <p class="sub">Jedna komenda zamienia JPG w warstwowy wektor: pokrycie pikseli modelowane jako
      mieszanka <em>dwóch</em> kolorów, poziomica na 0,5 liczona między pikselami (dokładność ~0,1 px),
      dopasowanie Bézierów z detekcją i przestawianiem narożników w przecięcie krawędzi, na końcu
      kolory zmierzone ze źródła. Grupy kolorów są od razu warstwami, które rozumie silnik animacji.</p>
      <div class="two">
        <div>
<pre><code>motionkit trace F2QIJzjb.jpg \\
  -o assets/betboard/betboard-logo.svg \\
  --split \\
  --palette "dark-red=#9E131A,red=#E10025,black=#08080A"

motionkit inspect assets/betboard/betboard-logo.svg
# Warstwy: 5 | ścieżki: 23 | z obrysem: 0 | teksty: 0
# zgodność z oryginałem: IoU tuszu 0,985 · MAE 1,52/255</code></pre>
          <p class="sub" style="margin-bottom:0">Wynik: <code class="inline">5 warstw</code> —
          trzy kolory znaku i dwa kolory wordmarku, rozdzielone flagą <code class="inline">--split</code>,
          żeby napis mógł wejść po znaku.</p>
        </div>
        <div>
<pre><code>motionkit batch assets/betboard/betboard-logo.svg \\
  -o assets/betboard/animations \\
  --formats svg,gif,mp4,webm \\
  --use-preset-duration --gallery-bg light</code></pre>
          <p class="sub" style="margin-bottom:0">{TOTAL_ANIM} animacji × cztery formaty. SVG i GIF trzymają
          przezroczystość (GIF 1-bit), MP4 nie ma kanału alpha, a ten build ffmpeg nie koduje VP9
          z alpha — więc wideo idzie na białym tle.</p>
        </div>
      </div>
    </section>

    <section id="presety">
      <h2>Presety</h2>
      <p class="sub">Katalog ruchu jest wspólny dla wszystkich logo w repozytorium — wystarczy podmienić
      plik SVG, reszta zostaje.</p>
      <table>
        <thead><tr><th>Preset</th><th>Efekt</th><th>Typ</th><th>Opis</th></tr></thead>
        <tbody>{preset_rows}</tbody>
      </table>
    </section>
  </div>
</main>

<footer>
  <div class="wrap">
    {BRAND['name']} · wektory i animacje wygenerowane w <a href="https://github.com/adistgai/002">logo-motion-kit</a>.
    Kolory (zmierzone ze źródła): {' · '.join(hexv for hexv, _ in BRAND['palette'])}.
  </div>
</footer>
<script>{JS}</script>
</body>
</html>
"""
    out = DOCS / "index.html"
    out.write_text(doc, encoding="utf-8")
    return out


if __name__ == "__main__":
    path = build()
    print(f"Strona: {path}  ({path.stat().st_size / 1024:.0f} KB)")
