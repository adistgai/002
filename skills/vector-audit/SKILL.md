---
name: vector-audit
description: Sprawdza i przygotowuje grafikę wektorową (SVG) przed animacją — warstwy, viewBox, tekst na ścieżki, obrysy, filtry, bezpieczeństwo i optymalizacja SVGO.
---

# Audyt i przygotowanie wektora

Używaj przed `logo-motion`, gdy dostajesz „dziwne" SVG albo chcesz ocenić, czy plik nadaje się do animacji.

## Inspekcja

```bash
motionkit inspect assets/logo.svg --json assets/build/audit.json
```

Raport zawiera: `viewBox`, statystyki (warstwy, ścieżki, teksty, obrazy, filtry), dokładne bboxy i środki każdej warstwy (mierzone przez render alpha) oraz listę ostrzeżeń.

## Typowe problemy i decyzje

| Objaw | Co zrobić |
|---|---|
| Brak `viewBox` | Silnik generuje go z `width`/`height`; lepiej ustawić jawnie `viewBox="0 0 W H"` w źródle. |
| 1 warstwa zamiast kilku | Poproś o rozdzielenie grup albo użyj presetu niezależnego od liczby warstw (`wipe-reveal`, `float-loop`). |
| `<text>` | Zamień na ścieżki w edytorze (outline / create outlines). Inaczej odbiorca bez czcionki zobaczy inny kształt. |
| Zewnętrzne `<image href="https://…">` | Usuwane przez silnik ze względów bezpieczeństwa; osadź obraz jako `data:` albo przerysuj wektorowo. |
| `<filter>` / `feGaussianBlur` | Działa w SVG i WebM, ale spowalnia render GIF/MP4; rozważ uproszczenie lub rasteryzację efektu poświęty. |
| `<script>`, atrybuty `on*` | Zawsze usuwane — animacje tworzymy wyłącznie deklaratywnie. |
| Ogromna liczba węzłów (>300 ścieżek) | `motionkit optimize`, ewentualnie uproszczenie ścieżek w edytorze. |
| Stroke z `stroke-dasharray` | `draw-on` nie nadpisuje istniejącego przerywanego obrysu (zostaje fade) — poinformuj użytkownika. |

## Optymalizacja

```bash
motionkit optimize assets/logo.svg -o assets/logo.opt.svg
```

Używa lokalnego `svgo` z `svgo.config.js` (`removeViewBox: false`, `removeDimensions: true`, `cleanupIds`, `sortAttrs`, multipass). Gdy `node_modules` nie jest zainstalowane, wykonuje bezpieczną normalizację XML.

## Zasady czystego wektora do animacji

1. Każdy niezależny element ruchu jako osobny element/groupa najwyższego poziomu.
2. `transform` w grupach jest zachowywany — silnik owija warstwę dodatkowym `<g>`, więc nie nadpisuje oryginalnych transformacji.
3. Unikaj `id` kolizji z `mk-layer-*`, `mk-wipe-*`, `mk-kf-*` (silnik nadaje własne ID warstwom).
4. Gradienty i maski trzymaj w `<defs>` — są kopiowane do izolowanego renderu każdej warstwy przy pomiarze bboxa.
5. Zostaw `preserveAspectRatio="xMidYMid meet"`, chyba że projekt wymaga innego kadrowania.
