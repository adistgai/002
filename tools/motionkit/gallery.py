"""Build a self-contained HTML gallery for generated logo animations."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

GALLERY_CSS = """
:root { color-scheme: dark; --bg:#0d1017; --card:#161b26; --line:#262e3d; --text:#eef2fa; --muted:#9aa6bd; --accent:#6ee7c8; }
* { box-sizing: border-box; }
body { margin:0; font-family: Inter, ui-sans-serif, system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--text); }
body.bg-light { --bg:#f4f6fb; --card:#ffffff; --line:#dce3ef; --text:#141a26; --muted:#5a6780; color-scheme: light; }
header { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:16px; padding:22px 32px; border-bottom:1px solid var(--line); }
h1 { font-size:20px; margin:0; letter-spacing:-0.02em; }
h1 span { color:var(--accent); }
p.sub { margin:4px 0 0; color:var(--muted); font-size:13px; }
.controls { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
button, select { background:var(--card); color:var(--text); border:1px solid var(--line); border-radius:9px; padding:8px 13px; font-size:13px; cursor:pointer; }
button:hover, select:hover { border-color:var(--accent); }
main { display:grid; grid-template-columns:repeat(auto-fill, minmax(320px, 1fr)); gap:20px; padding:28px 32px 48px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:16px; overflow:hidden; display:flex; flex-direction:column; }
.stage { height:240px; display:grid; place-items:center; padding:18px; position:relative; background:radial-gradient(circle at 50% 40%, rgba(110,231,200,.07), transparent 65%); }
.stage.checker { background-image: linear-gradient(45deg,#2a3140 25%,transparent 25%), linear-gradient(-45deg,#2a3140 25%,transparent 25%), linear-gradient(45deg,transparent 75%,#2a3140 75%), linear-gradient(-45deg,transparent 75%,#2a3140 75%); background-size:20px 20px; background-position:0 0,0 10px,10px -10px,-10px 0; background-color:#1d2330; }
body.bg-light .stage.checker { background-color:#e8edf6; background-image: linear-gradient(45deg,#d3dbe9 25%,transparent 25%), linear-gradient(-45deg,#d3dbe9 25%,transparent 25%), linear-gradient(45deg,transparent 75%,#d3dbe9 75%), linear-gradient(-45deg,transparent 75%,#d3dbe9 75%); }
.stage svg { max-width:100%; max-height:100%; width:auto; height:100%; }
.meta { padding:16px 18px 18px; border-top:1px solid var(--line); }
.meta h2 { margin:0 0 4px; font-size:15px; }
.tag { display:inline-block; font-size:11px; color:var(--accent); border:1px solid rgba(110,231,200,.35); background:rgba(110,231,200,.08); border-radius:99px; padding:2px 9px; margin-bottom:8px; }
.meta p { margin:0 0 12px; font-size:12px; line-height:1.5; color:var(--muted); }
.links { display:flex; flex-wrap:wrap; gap:6px; }
.links a { font-size:11px; text-decoration:none; color:var(--text); background:var(--bg); border:1px solid var(--line); border-radius:7px; padding:5px 9px; }
.links a:hover { border-color:var(--accent); color:var(--accent); }
body.paused svg * { animation-play-state: paused !important; }
footer { padding:0 32px 36px; color:var(--muted); font-size:12px; }
"""


def build_gallery(
    items: list[dict[str, Any]],
    out_path: Path,
    title: str = "Logo Motion Kit",
    default_bg: str = "dark",
) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    checker_cls = " checker" if default_bg == "checker" else ""
    cards: list[str] = []
    for item in items:
        svg_content = Path(item["svg_path"]).read_text(encoding="utf-8")
        # Strip XML declaration if present so inline SVG works cleanly
        if svg_content.startswith("<?xml"):
            svg_content = svg_content.split("?>", 1)[1].lstrip()
        label = html.escape(item.get("label", item["preset"]))
        preset = html.escape(item["preset"])
        desc = html.escape(item.get("description", ""))
        links = "".join(
            f'<a href="{html.escape(rel)}" download>{html.escape(ext.upper())}</a>'
            for ext, rel in item.get("files", {}).items()
        )
        cards.append(
            f'<article class="card"><div class="stage{checker_cls}">{svg_content}</div>'
            f'<div class="meta"><span class="tag">{preset}</span><h2>{label}</h2>'
            f'<p>{desc}</p><div class="links">'
            f'<button class="replay" type="button">↺ Odtwórz</button>{links}</div></div></article>'
        )

    light_cls = " bg-light" if default_bg == "light" else ""
    doc = f"""<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} — galeria</title><style>{GALLERY_CSS}</style></head>
<body class="{light_cls.strip()}">
<header>
  <div><h1>{html.escape(title)} <span>// motion gallery</span></h1>
  <p class="sub">Statyczne logo → animacje wektorowe. {len(cards)} wariantów wygenerowanych z jednego pliku źródłowego.</p></div>
  <div class="controls">
    <button id="toggle" type="button">⏸ Pauza</button>
    <select id="speed" aria-label="Prędkość"><option value="0.5">0.5×</option><option value="1" selected>1×</option><option value="2">2×</option></select>
    <select id="bg" aria-label="Tło"><option value="dark"{' selected' if default_bg == 'dark' else ''}>Tło ciemne</option><option value="light"{' selected' if default_bg == 'light' else ''}>Tło jasne</option><option value="checker"{' selected' if default_bg == 'checker' else ''}>Przezroczystość</option></select>
  </div>
</header>
<main>{''.join(cards)}</main>
<footer>Wygenerowano przez <code>motionkit</code> · animacje są czystym SVG (CSS keyframes), eksporty GIF/MP4/WebM gotowe do użycia.</footer>
<script>
const body = document.body;
document.getElementById('toggle').onclick = (e) => {{
  body.classList.toggle('paused');
  e.target.textContent = body.classList.contains('paused') ? '▶ Odtwórz' : '⏸ Pauza';
}};
document.getElementById('speed').onchange = (e) => {{
  const speed = parseFloat(e.target.value);
  document.querySelectorAll('svg[data-motion-duration]').forEach(svg => {{
    const base = parseFloat(svg.dataset.motionDuration);
    svg.querySelectorAll('*').forEach(el => {{
      const name = getComputedStyle(el).animationName;
      if (name && name !== 'none') el.style.animationDuration = (base / speed).toFixed(3) + 's';
    }});
  }});
}};
document.getElementById('bg').onchange = (e) => {{
  body.classList.toggle('bg-light', e.target.value === 'light');
  document.querySelectorAll('.stage').forEach(s => s.classList.toggle('checker', e.target.value === 'checker'));
}};
document.querySelectorAll('.replay').forEach(btn => {{
  btn.onclick = () => {{
    const stage = btn.closest('.card').querySelector('.stage');
    const svg = stage.querySelector('svg');
    if (svg) stage.replaceChild(svg.cloneNode(true), svg);
  }};
}});
</script></body></html>"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path
