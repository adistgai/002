---
name: raster-to-vector
description: Zamiana dostarczonego rastra (JPG/PNG/PDF-export) w czysty, przezroczysty, warstwowy wektor SVG gotowy do animacji w motion-kicie.
---

# Raster → wektor

Cel: klient daje logo jako bitmapę (zrzut z PDF-a, JPG z maila, PNG z internetu), a my mamy oddać
**wektor**: ostre krawędzie, prawdziwe otwory w literach, przezroczyste tło, kolory marki jako osobne grupy.

## Zanim wektoryzujesz — sprawdź, czy to w ogóle sensowne

| Sygnał w źródle | Decyzja |
|---|---|
| Zna / symbol / krótki napis, krawędzie lite | wektoryzacja automatyczna, jakość bardzo dobra |
| Lockup ze znakiem + hasło drukowane | wektoryzacja automatyczna, ale hasło traktuj jako osobny blok |
| Drobne litery w ramkach / „listy korzyści” / tekst 10 px | **nie wektoryzuj** — litery się lepią; odtwórz tekst z fontu albo poproś o PDF/AI |
| Zdjęcie, gradient, cień rozmyty | wektoryzacja nie ma sensu — to ma zostać rastrem |

Nie obiecuj wektora z pliku, w którym tekst ma 8 px wysokości. Powiedz to wprost i zaproponuj odtworzenie.

## Workflow

1. **Weź największe źródło.** Wybieraj plik z największą rozdzielczością i najmniejszą kompresją JPEG.
2. **Ustal paletę marki** z samego obrazu (histogram / kwantyzacja), a nie z nazw kolorów w briefie.
   Typowo 2–4 kolory + tło. Zapisz je jako `nazwa=#HEX`.
3. **Wektoryzuj**:

   ```bash
   motionkit trace ZRODLO.jpg -o assets/MARKA/logo.svg \
     --palette "dark-red=#9E131A,red=#E10025,black=#08080A" \
     --json assets/MARKA/trace.json
   ```

4. **Obejrzyj wynik na dwóch tłach** — jasnym i ciemnym (przezroczystość wychodzi tylko na ciemnym):

   ```bash
   .venv/bin/python -c "from pathlib import Path; from motionkit.svg_utils import render_png; \
   s=Path('assets/MARKA/logo.svg').read_text(); \
   Path('assets/MARKA/light.png').write_bytes(render_png(s,600,600,background='#ffffff')); \
   Path('assets/MARKA/dark.png').write_bytes(render_png(s,600,600,background='#101418'))"
   ```

5. **Rozdziel znak i napis** — jeśli logo ma pod znakiem wordmark, dodaj `--split`:
   powstaje osobna warstwa na każdą część, więc w animacji napis może wejść po znaku.

   ```bash
   motionkit trace ZRODLO.jpg -o assets/MARKA/logo.svg --split --palette "..."
   ```

6. **Dostrój parametrami**, patrząc na konkretny objaw:

   | Objaw | Parametr |
   |---|---|
   | szum, „mrówki”, postrzępione krawędzie | `--denoise 5` |
   | białe plamki i kurz wokół kształtów | `--speckle 8`–`12` |
   | zniknęły cienkie litery (E, T, O) | `--speckle 2`–`4` |
   | krzywe kanciaste, za mało detalu | `--precision 2` |
   | logo przyklejone do krawędzi, obcięte | `--pad 0.08` |
   | litery „falują”, proste krawędzie są drżące | `--refine 0.8` (domyślnie 0.6; więcej = czyściej, mniej wiernie) |
   | po `--refine` znikają drobne detale (kropki, cienkie linie) | `--refine 0.4 --micro 0.3` |
   | jasne 1-px kontury wokół liter widoczne **w animacji** | `--bg-tolerance 40` (niżej) |
   | cienkie frędzle koloru wzdłuż konturu (np. ciemna czerwień na styku czerni i czerwieni) | `--defringe 5` (domyślnie) |

7. **Zaudytuj i animuj** — wektor jest warstwowy (`<g id="color-…">`), więc wchodzi w motion-kit bez zmian:

   ```bash
   motionkit inspect assets/MARKA/logo.svg
   motionkit batch   assets/MARKA/logo.svg -o assets/MARKA/animations \
     --formats svg,gif,mp4,webm --use-preset-duration --gallery-bg light
   ```

## Dwie pułapki JPEG-a (i jak je rozpoznać)

- **Szczeliny 1 px między kształtami.** Piksele przejściowe są bliżej bieli niż któregokolwiek koloru marki,
  więc wypadają do tła. Widać to dopiero przy animacji warstw jako jasne kontury. Lekarstwo: `--bg-tolerance 40`.
- **Frędzle koloru na styku dwóch kolorów.** Piksele „pomiędzy” (np. czarno-czerwone) trafiają do trzeciego
  koloru palety i zostają jako cienka obwódka. Lekarstwo: `--defringe 5` (otwarcie morfologiczne masek).

## Zasady jakości (acceptance)

- Tło **przezroczyste** — brak `fill="#FFFFFF"` na pełnym kadrze.
- Otwory (kropki w O, prześwity w B, kontr-kształty) są **dziurami w ścieżce** (`fill-rule="evenodd"`), nie białymi plamami.
- Liczba węzłów w `<path>` rozsądna: dziesiątki, nie tysiące. Tysiące = szum, wróć do `--denoise`.
- Każdy kolor marki = osobna grupa `id="color-…"` + `data-color` (na tym opiera się animacja warstw).
- `viewBox` przycięty do treści z małym marginesem, proporcje oryginału zachowane.
- Wynik renderuje się identycznie w `resvg`, przeglądarce i Figmie (brak `<text>`, brak filtrów, brak zewnętrznych `href`).

## Czego nie robić

- Nie wektoryzuj całego banera marketingowego z drobnym tekstem „przy okazji”.
- Nie zostawiaj automatycznego `color`-trace z VTracera jako finalnego pliku (daje szare plamy z kompresji JPEG).
- Nie skaluj rastra w górę przed trace'em „dla dokładności” — to tylko rozmywa krawędzie.
- Nie oddawaj wektora bez podglądu na jasnym i ciemnym tle.
