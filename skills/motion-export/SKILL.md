---
name: motion-export
description: Eksportuje animacje wektorowe do formatów produkcyjnych (SVG, GIF, MP4, WebM, sekwencja PNG, sprite sheet) z doborem parametrów pod kanał publikacji.
---

# Eksport animacji

Silnik generuje **jedno źródło prawdy**: funkcję stanu `frame_state(preset, warstwa, t, parametry)`. Z niej powstają zarówno CSS keyframes w SVG, jak i kolejne klatki rastrowe (resvg → PNG → ffmpeg/Pillow). Dzięki temu podgląd w przeglądarce i wideo są zgodne.

## Macierz formatów

| Format | Przezroczystość | Zastosowanie | Uwagi |
|---|---|---|---|
| `.svg` (CSS keyframes) | ✅ | Strony WWW, UI, dokumentacja | Najmniejszy plik, ostre w każdej rozdzielczości; dodaj `prefers-reduced-motion` |
| `.webm` (VP9 `yuva420p`) | ✅* | Web, hero, tła, overlay | *Tylko gdy ffmpeg obsługuje VP9 alpha; wbudowany `imageio-ffmpeg` jej nie ma i spłaszcza na białe (z ostrzeżeniem) |
| `.mp4` (H.264 `yuv420p`) | ❌ | Social media, PowerPoint, YouTube, iMessage | Alpha jest spłaszczana na białe; wymagane parzyste wymiary |
| `.gif` | ✅ (indeks 1-bit) | Slack, e-mail, stare CMS-y | Paleta 255 kolorów + jeden indeks przezroczystości; 20–25 fps |
| sekwencja `.png` | ✅ | After Effects, Premiere, compositing | `--sequence` |
| sprite sheet `.png` | ✅ | UI / flipbook / CSS sprite | `export_sprite()` |

## Komendy

```bash
# Pojedynczy format
motionkit render examples/sample-logo.svg -p pop-in -o out/logo.mp4 --width 1080 --fps 60
motionkit render examples/sample-logo.svg -p float-loop -o out/logo.webm --background none
motionkit render examples/sample-logo.svg -p draw-on -o out/logo.gif --width 480 --fps 24
motionkit render examples/sample-logo.svg -p pop-in -o out/frames --sequence --width 512

# Wszystkie presety + wszystkie formaty + galeria
motionkit batch examples/sample-logo.svg -o out --formats svg,gif,mp4,webm --use-preset-duration
```

## Rekomendowane parametry wg kanału

| Kanał | Wymiary | FPS | Czas | Format |
|---|---|---|---|---|
| Hero strony (transparentne) | 800–1200 px | 30 | pętla 3–5 s | SVG lub WebM |
| Instagram / LinkedIn feed | 1080×1080 | 30 | 1.5–2.5 s | MP4 (tło marki) |
| Stories / Reels | 1080×1920 | 30 | 2–3 s | MP4 |
| Prezentacja / Slide | 1920×1080 | 30 | 2 s | MP4 lub animowane SVG |
| UI / ikona / loader | 64–256 px | 30 | pętla 2–4 s | SVG (najlepszy) |
| E-mail / Slack | ≤ 480 px | 20–24 | 1.5–2 s | GIF |

## Zasady

- **Intro (nie-zapętlone)**: ostatnia klatka trzyma finalną pozycję logo (GIF: +0.5 s hold).
- **Pętla**: `t=0` i `t=1` muszą być identyczne (`float-loop`, `pulse-glow` spełniają to z definicji).
- **MP4 bez alpha**: zawsze ustal tło (`--background "#0F172A"`), jeśli logo ma być na ciemnym tle; inaczej wyjdzie biała ramka.
- **Gwarantowana przezroczystość**: animowane SVG, GIF (1-bit alpha) lub sekwencja PNG. WebM z alpha wymaga systemowego ffmpeg z włączonym VP9 `yuva420p` (`supports_vp9_alpha()` sprawdza to automatycznie).
- **Rozmiar pliku**: jeśli GIF > 2 MB → zmniejsz `--width` lub `--fps`, albo przejdź na WebM/MP4.
- **Dostępność**: na stronie dodaj wariant statyczny lub `@media (prefers-reduced-motion: reduce) { .mk-layer-* { animation: none !important; } }`.
