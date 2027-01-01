# Logo Motion Kit

Repozytorium na **multimedia**: grafikę wektorową i animacje logo. Główny przepływ: **podajesz statyczne logo → dostajesz animacje SVG/GIF/MP4/WebM + galerię podglądu**.

Zawiera trzy rzeczy:

1. **Skille** (`skills/`) — gotowe instrukcje workflow dla agenta/człowieka: raster → wektor, audyt wektora, animacja logo, eksport, system ruchu marki.
2. **Silnik i dodatki** (`tools/motionkit/`, `presets/`, `svgo.config.js`) — działające narzędzie CLI + biblioteka Python, które realnie robi wektoryzację, animacje i eksporty.
3. **Realizacje** (`assets/`) — gotowe, wyprowadzone wektory i animacje (np. BETBOARD).

## Szybki start

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
npm install                       # SVGO do optymalizacji wektora
.venv/bin/pip install -e .        # dodaje komendę `motionkit`
```

Sprawdź na przykładowym logo:

```bash
motionkit presets
motionkit inspect examples/sample-logo.svg
motionkit batch examples/sample-logo.svg -o examples/demo --formats svg,gif,mp4,webm --use-preset-duration
```

Otwórz `examples/demo/gallery.html` — wszystkie animacje obok siebie, z pauzą, zmianą prędkości i tła.

## Jak przekazać logo do animacji

0. Masz tylko JPG/PNG? Zacznij od wektoryzacji — zobacz [Raster → wektor](#raster--wektor).
1. Wrzuć plik do `examples/` (najlepiej `.svg` z rozdzielonymi warstwami, bez `<text>`).
2. Wypełnij krótki [brief](templates/motion-brief.md) albo po prostu napisz, jaki efekt Cię interesuje.
3. Agent ładuje [`skills/logo-motion/SKILL.md`](skills/logo-motion/SKILL.md), robi audyt, dobiera preset, generuje warianty i eksporty.

Przykład polecenia: *„Mam logo w `examples/moje-logo.svg` — zrób spokojne wejście i płynną pętlę do hero, wyślij SVG i WebM na przezroczystym tle"*.

## Presety ruchu

| Preset | Efekt | Typ | Kiedy użyć |
|---|---|---|---|
| `pop-in` | Wejście z podskokiem | wejście | Warstwy wchodzą po kolei z lekkim overshootem i wzniesieniem. Uniwersalny intro do logo. |
| `draw-on` | Rysowanie ścieżek | wejście | Linie rysują się od początku do końca, a wypełnienia delikatnie się pojawiają. Idealny do logo z obrysem. |
| `wipe-reveal` | Odsłonięcie poziome | wejście | Logo odsłania się z lewej strony maską z delikatnym przesunięciem warstw. |
| `spin-assemble` | Złożenie z obrotem | wejście | Elementy wlatują z obrotem i składają się w całość. Dobre dla logo geometrycznych. |
| `slam-in` | Wejście z boków | wejście | Szybkie, sprężyste złożenie warstw z przeciwnych kierunków. Dynamyczny opener. |
| `float-loop` | Pływanie w pętli | pętla | Płynne, bezszwowe unoszenie się i mikro-obrót. Do tła, loaderów i sekcji hero. |
| `pulse-glow` | Oddychanie w pętli | pętla | Miękki rytmiczny puls skali i krycia, przesunięty fazowo między warstwami. |
| `focus-in` | Z ostrością | wejście | Wyłanianie się z rozmycia i osiadanie w ostrości — efekt „obiektywu”. Używa rozmycia (`feGaussianBlur` w rastrze, `filter: blur()` w CSS). |
| `flip-build` | Obrót warstw (flip) | wejście | Warstwy obracają się wokół własnej osi Y i wchodzą na miejsce. |
| `orbit-build` | Orbita i złożenie | wejście | Warstwy nadlatują po łuku wokół **środka logo** (`origin: "logo"`), nie własnego bboxa. |
| `squash-drop` | Upadek z odbiciem | wejście | Spadek z góry, ugięcie przy kontakcie (squash & stretch) i powrót do formy. |
| `shutter-reveal` | Migawka warstw | wejście | Każda warstwa ma **własny clip** (`clip_mode: "per-layer"`) i odsłania się z innej strony. |
| `parallax-drift` | Dryf parallax | pętla | Warstwy dryfują z różną prędkością — efekt głębi. |
| `glow-pulse` | Puls poświaty | pętla | Rytmiczne rozmycie + skala, jak oddychająca poświata. |
| `focus-in` | Z ostrością | wejście | Logo wyłania się z rozmycia i delikatnie osiada w ostrości |
| `flip-build` | Obrót warstw (flip) | wejście | Każda warstwa obraca się wokół własnej osi i wchodzi na miejsce z lekkim przeskokiem. Dynamiczny, techniczny efekt. |
| `orbit-build` | Orbita i złożenie | wejście | Warstwy nadlatują po łuku wokół środka logo i składają się w całość. Efektowny opener do hero i wideo. |
| `squash-drop` | Upadek z odbiciem | wejście | Warstwy spadają z góry, uginają się przy kontakcie i sprężyście wracają do formy. Mocny, „fizyczny” akcent. |
| `shutter-reveal` | Migawka warstw | wejście | Każda warstwa odsłania się z innej strony jak migawka, z lekkim parallaxem. Precyzyjny, „modalny” efekt. |
| `parallax-drift` | Dryf parallax | pętla | Pętla: warstwy dryfują z różną prędkością, dając wrażenie głębi. Do tła, hero i długich sekcji. |
| `glow-pulse` | Puls poświaty | pętla | Pętla: rozmycie i skala pulsują rytmicznie, jak oddychająca poświata. Do loaderów i statusów „live”. |

Konfiguracja i domyślne parametry: [`presets/motion.json`](presets/motion.json).

## Komendy CLI

```bash
motionkit inspect  LOGO.svg [--json raport.json]          # audyt: warstwy, bboxy, ostrzeżenia
motionkit optimize LOGO.svg [-o OUT.svg]                  # SVGO
motionkit animate  LOGO.svg -p PRESET -o OUT.svg          # animowane SVG (CSS keyframes)
motionkit render   LOGO.svg -p PRESET -o OUT.{gif,mp4,webm,png}
motionkit batch    LOGO.svg -o KATALOG [--presets ...] [--formats ...]
motionkit trace    LOGO.jpg -o LOGO.svg [--palette ...]     # raster → czysty, warstwowy wektor
```

## Raster → wektor

`motionkit trace` zamienia dostarczony JPG/PNG (np. logo wyciągnięte z PDF-a albo od klienta)
na **przezroczysty, warstwowy SVG** — z krawędziami wektorowymi i jedną grupą `<g id="color-…">` na kolor marki.
Te grupy są od razu warstwami, które rozumie `inspect`, `animate` i `batch`, więc wektoryzacja płynnie przechodzi w animację.

```bash
motionkit trace assets/betboard/F2QIJzjb.jpg -o assets/betboard/betboard-logo.svg \
  --palette "dark-red=#9E131A,red=#E10025,black=#08080A" --json assets/betboard/betboard-trace.json

motionkit inspect assets/betboard/betboard-logo.svg
motionkit batch   assets/betboard/betboard-logo.svg -o assets/betboard/animations \
  --formats svg,gif,mp4,webm --use-preset-duration --gallery-bg light
```

Jak to działa (i dlaczego daje czysto):

1. **Denoise** — filtr medianowy usuwa szum i „mrówki” JPEG-a wokół liter.
2. **Kwantyzacja do palety** — każdy piksel przypisany do najbliższego koloru z `--palette` albo do tła, które wypada.
3. **Osobna maska binarna na kolor** — VTracer w trybie `bw` wektoryzuje kontur jednego koloru,
   dzięki czemu otwory (kropki w O, prześwity w B) są prawdziwymi otworami (`fill-rule="evenodd"`), a nie białymi łatami.
4. **Oczyszczenie geometrii (`--refine`)** — to etap, który decyduje o tym, czy wektor wygląda „tanio”:
   ścieżki są spłaszczane, upraszczane (RDP) i odtwarzane od nowa — proste z drgających
   mikro-krzywych stają się jednym odcinkiem, łuki dostają kilka gładkich segmentów,
   a ostre narożniki zostają ostre (detekcja kąta). Bez tego pikselowy szum JPEG-a
   przenosi się 1:1 na kontur i litery „falują”.
5. **Crop viewBox** — marginesy wyznacza kanał alpha po wyrenderowaniu, więc dostajesz logo bez zbędnego oddechu.

Opcje dopasowania jakości:

| Opcja | Domyślnie | Za co odpowiada |
|---|---|---|
| `--denoise N` | `3` | filtr medianowy; większy = czyściej, ale mniej detalu |
| `--speckle N` | `6` | usuwa drobne plamki; za duży zjada cienkie litery (E, T, O) |
| `--bg-tolerance N` | `48` | jak blisko bieli musi być piksel, by został uznany za tło |
| `--defringe N` | `5` | otwarcie masek — usuwa 1–2 px frędzle koloru na styku kształtów (artefakt JPEG) |
| `--refine N` | `0.6` | **jakość geometrii**: spłaszcza, upraszcza i odtwarza ścieżki — proste stają się proste, łuki gładkie, narożniki ostre |
| `--micro N` | `0.45` | skleja drgające mikro-segmenty w jeden odcinek (druga warstwa czyszczenia) |
| `--split` | off | rozdziela znak i napis (największa pozioma przerwa) na osobne warstwy do animacji |
| `--precision`, `--pad`, `--no-crop` | `1`, `0.05`, off | dokładność ścieżek i przycinanie `viewBox` |

Dwie poprawki jakości są nieoczywiste i warto je znać:

- **`--bg-tolerance`** — bez tego piksele przejściowe JPEG (np. między czernią a czerwienią) wpadały do „tła”
  i między sąsiednimi kształtami zostawały 1-pikselowe szczeliny. Przy statycznym podglądzie niewidoczne,
  przy animacji warstw wychodzą jako jasne kontury.
- **`--defringe`** — na styku dwóch kolorów JPEG tworzy piksele „pomiędzy”, które kwantyzacja przypisuje do
  trzeciego koloru marki (np. ciemnej czerwieni), dając cienkie frędzle wzdłuż konturu. Otwarcie morfologiczne je usuwa.

Wynik referencyjny: [`assets/betboard/betboard-logo.svg`](assets/betboard/betboard-logo.svg) (znak + napis)
oraz [`assets/betboard/betboard-lockup.svg`](assets/betboard/betboard-lockup.svg) (lockup z hasłem).

`batch` przyjmuje też `--gallery-bg dark|light|checker` — domyślne tło podglądu (dla jasnych logo ustaw `light`).

Wspólne opcje ruchu: `--duration`, `--fps`, `--stagger`, `--amplitude`, `--easing`, `--loop` / `--no-loop`, `--width`, `--height`, `--background`.

## Architektura (dlaczego eksporty się zgadzają)

`presets.py` definiuje deterministyczną funkcję `frame_state(preset, warstwa, t, parametry)`. Na jej podstawie:

- `refit.py` odtwarza geometrię trace'u: **proste jako odcinki, łuki jako krzywe, narożniki ostre**.
- `animate.py` generuje **CSS keyframes** w SVG (dla przeglądarki),
- `render.py` generuje **dokładne klatki** `t = i / (duration·fps)` → `resvg-py` (PNG) → Pillow (GIF) / `imageio-ffmpeg` (MP4 H.264, WebM VP9 z alpha).

Bboxy warstw są mierzone przez izolowany render alpha, więc obrót i skalowanie działają wokół rzeczywistego środka każdego elementu, nawet przy `transform` w źródle.

## Strona (GitHub Pages)

`docs/` to statyczna strona-prezentacja (BETBOARD: wektory + 8 animacji, przełączanie presetów,
tła i pauza). Generuje ją skrypt, więc nie edytuj HTML-a ręcznie:

```bash
.venv/bin/python tools/build_site.py     # -> docs/index.html + skopiowane wektory SVG
python3 -m http.server 8084 --directory docs
```

Publikacja: w **[Settings → Pages](https://github.com/adistgai/002/settings/pages)** ustaw *Source: GitHub Actions* — workflow
[`.github/workflows/pages.yml`](.github/workflows/pages.yml) wdroży `docs/` przy każdym pushu.
Adres: `https://adistgai.github.io/002/`. Alternatywnie *Deploy from a branch* → gałąź
`arena/af9ac68b-002`, folder `/docs` (wtedy workflow nie jest potrzebny).

## Struktura

```
skills/                  instrukcje workflow (5 skilli: raster-to-vector, vector-audit, logo-motion, motion-export, brand-motion-system)
tools/motionkit/         silnik: svg_utils, presets, animate, render, gallery, trace, refit, cli
tools/build_assets.py    regeneracja: wektory → animacje → galeria → strona
tools/build_site.py      generator strony docs/
presets/motion.json      katalog presetów i domyślne parametry
templates/               brief do przekazania logo
examples/                przykładowe logo + wygenerowane animacje i galeria
assets/betboard/         realizacja: wektory BETBOARD (logo, lockup) + 8 animacji + galeria
docs/                     strona na GitHub Pages (generowana: tools/build_site.py)
requirements.txt         zależności Python
package.json, svgo.config.js   zależności Node / optymalizacja SVG
tests/                   testy silnika i CLI (python -m unittest discover -s tests)
```

## Ograniczenia środowiska

Wbudowany w `imageio-ffmpeg` encoder VP9 nie obsługuje kanału alpha — przezroczystość zachowują **animowane SVG, GIF (1-bit) i sekwencje PNG**, a WebM/MP4 są spłaszczane na tło (domyślnie białe) z ostrzeżeniem. Systemowy ffmpeg z VP9 `yuva420p` włącza przezroczysty WebM automatycznie.
