---
name: logo-motion
description: Zamienia statyczne logo (SVG) na gotową animację wektorową i eksporty SVG/GIF/MP4/WebM. Używaj, gdy użytkownik podaje logo lub prosi o animację znaku, intro, loader lub ruch marki.
---

# Logo → animacja

Główny skill motion-kitu. Wejście: **statyczne logo**. Wyjście: animowane SVG + formaty produkcyjne + galeria podglądu.

## Kontrakt wejściowy

| Wejście | Postępowanie |
|---|---|
| `.svg` wektorowe | Idealne. Pracujemy bezpośrednio. |
| `.ai`, `.eps`, `.pdf`, `.fig` | Poproś o eksport do SVG (z warstwami / bez tekstu konwertowanego na fonty) albo przekonwertuj dostępnym narzędziem. |
| `.png`, `.jpg` (raster) | Najpierw `motionkit trace` → [`skills/raster-to-vector`](../raster-to-vector/SKILL.md). Nie animujemy pikseli jako „wektora": sprawdź wynik na jasnym i ciemnym tle i potwierdź wierność z użytkownikiem. |
| SVG z `<text>` | Ostrzeż: czcionka może się nie osadzić. Zamień tekst na ścieżki (outline) przed animacją. |
| SVG z jedną spłaszczoną grupą | `motionkit inspect` wskaże 1 warstwę — poproś o rozdzielenie elementów lub zaproponuj preset nie wymagający warstw (`wipe-reveal`, `float-loop`). |

Zawsze zapytaj (jeśli nie wynika z przekazu): **styl ruchu** (spokojny / dynamiczny / techniczny), **format docelowy** (web, social, wideo) i **czy ma się zapętlać**.

## Nowe efekty zaawansowane (v2)

| Preset | Co robi | Kiedy |
|---|---|---|
| `focus-in` | rozmycie → ostrość (per warstwa) | marka premium, produkt, foto |
| `flip-build` | warstwy obracają się wokół osi Y | technologia, fintech, „modułowość” |
| `orbit-build` | warstwy nadlatują po łuku wokół środka logo | hero, wideo, mocny opener |
| `squash-drop` | spadek z ugięciem (squash & stretch) | energia, sport, młodzież |
| `shutter-reveal` | clip per warstwa, każda z innej strony | precyzja, UI, „systemowość” |
| `parallax-drift` | pętla z głębią | tła, długie sekcje |
| `glow-pulse` | pętla: poświata + skala | loader, status „live” |

Efekty rozmycia i clipu działają w obu światach: `filter: blur()` + CSS `clipPath` w przeglądarce
oraz `feGaussianBlur` + `clipPath` w klatkach rastrowych — dzięki temu GIF/MP4 wyglądają jak SVG.

## Workflow

1. **Umieść plik źródłowy** w `examples/` (lub `assets/`) z czytelną nazwą, np. `examples/klient-logo.svg`. Nie nadpisuj oryginału.
2. **Audyt i wykrywanie warstw**:
   ```bash
   motionkit inspect examples/klient-logo.svg --json examples/demo/audit.json
   ```
   Sprawdź liczbę warstw, `viewBox`, obrysy (stroke), ostrzeżenia. Jeśli `viewBox` jest dziwny lub logo jest przeskalowane — najpierw `motionkit optimize`.
3. **Wybierz preset** według charakteru marki (tabela niżej). Dla kluczowego klienta wygeneruj 2–3 warianty do wyboru.
4. **Wygeneruj animowane SVG**:
   ```bash
   motionkit animate examples/klient-logo.svg -p pop-in -o examples/build/klient-pop-in.svg
   ```
5. **Wygeneruj cały zestaw + galerię** (najszybsza droga do pokazania efektu):
   ```bash
   motionkit batch examples/klient-logo.svg -o examples/build/klient \
     --presets pop-in,draw-on,float-loop --formats svg,gif,mp4,webm --use-preset-duration
   ```
6. **Weryfikacja wizualna (obowiązkowa)** — obejrzyj klatki na początku (t≈0.1), w środku (t≈0.5) i na końcu (t≈0.95). Upewnij się, że:
   - logo nie jest przycięte przez `viewBox`,
   - w pętli stan z `t=0` i `t=1` jest identyczny,
   - w `draw-on` linie rysują się we właściwym kierunku,
   - tło/przezroczystość odpowiada miejscu osadzenia.
7. **Dostarcz**: `gallery.html` do podglądu + wybrane pliki SVG/GIF/MP4/WebM + krótka notatka, który preset i dlaczego.

## Dobór presetu

| Preset | Kiedy | Uwagi |
|---|---|---|
| `pop-in` | Uniwersalne intro, logo z kilkoma elementami | Wymaga ≥2 warstw dla efektu kaskady |
| `draw-on` | Logo z liniami, monogram, znak z obrysem | Ścieżki z `stroke` rysują się dzięki `pathLength="1"`; wypełnienia tylko się pojawiają |
| `wipe-reveal` | Prezentacja, slajd, nagłówek strony | Działa nawet na 1 warstwie (maska pozioma) |
| `spin-assemble` | Logo geometryczne, technologia, studio | Najlepiej 3–8 warstw |
| `slam-in` | Sport, gaming, energetyczne marki | Duży ruch — skróć czas do ~1.2s |
| `float-loop` | Tło hero, loader, status „live" | Bezszwowa pętla, delikatny ruch |
| `pulse-glow` | Ikona aplikacji, badge, Micro-interakcja | Bezszwowa pętla, subtelna |

## Parametry strojenia

- `--duration` — intro: `1.2–2.2s`, pętla: `3–5s`.
- `--fps` — `30` standard, `60` dla płynnego wideo; GIF zwykle `20–25` (mniejszy plik).
- `--stagger` — `0.08–0.18`; wyższy = wyraźniejsza kaskada warstw.
- `--amplitude` — `0.5` (subtelnie, korporacyjnie) … `1.5` (ekspresyjnie).
- `--background` — brak = przezroczystość; dla MP4 i tak wymagane jest tło (domyślnie białe), WebM zachowuje alpha.
- `--width` / `--height` — rozdzielczość eksportu rastrowego; SVG pozostaje skalowalny.

## Checklista jakości

- [ ] Oryginalny plik klienta nienaruszony.
- [ ] Brak `<script>`, zewnętrznych linków i nieużywanych zbędnych elementów (`motionkit optimize`).
- [ ] Animacja działa w przeglądarce (CSS keyframes) **i** w eksportach rastrowych (te same funkcje stanu).
- [ ] Nie ma przycięcia krawędzi ani niechcianego przeskoku na końcu pętli.
- [ ] Przezroczystość sprawdzona na tle jasnym i ciemnym (UWAGA: wbudowany ffmpeg nie koduje VP9 alpha — przezroczysty WebM wymaga systemowego ffmpeg; SVG i GIF zachowują alpha zawsze).
- [ ] Dla stron WWW: wariant z `@media (prefers-reduced-motion: reduce)` lub statyczny fallback SVG.

## Konwencja nazw

`{nazwa-logo}-{preset}.svg` · `{nazwa-logo}-{preset}.gif` · `{nazwa-logo}-{preset}.mp4` · `{nazwa-logo}-{preset}.webm` · `gallery.html`
