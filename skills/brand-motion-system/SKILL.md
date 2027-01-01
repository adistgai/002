---
name: brand-motion-system
description: Ustala spójny język ruchu marki (czasy, krzywe, amplituda, kaskada) i pilnuje jednego stylu animacji we wszystkich materiałach multimediów.
---

# System ruchu marki

Gdy tworzymy więcej niż jedną animację dla tej samej marki (logo, baner, ikony, intro wideo), ruch musi być **powtarzalny**. Ten skill definiuje „motion tokens" i zapisuje je w `presets/brand-motion.json`.

## Motion tokens

| Token | Wartość bazowa | Znaczenie |
|---|---|---|
| `duration.intro` | `1.8 s` | Wejście logo |
| `duration.loop` | `4.0 s` | Pętla w tle |
| `easing.enter` | `ease_out_cubic` / `ease_out_back` | Wejście z lekkim wyhamowaniem |
| `easing.wipe` | `ease_in_out_cubic` | Odsłanianie maską |
| `stagger` | `0.12–0.16` | Kolejność warstw |
| `amplitude.corporate` | `0.5` | Spokojna, premium |
| `amplitude.default` | `1.0` | Zrównoważona |
| `amplitude.energetic` | `1.4` | Dynamiczna |
| `fps` | `30` | Standard; `60` tylko dla dużego wideo |

## Mapowanie charakteru marki

| Charakter | Preset bazowy | Amplituda | Czas | Krzywa |
|---|---|---|---|---|
| Premium / finansowy / medyczny | `wipe-reveal`, `pop-in` | `0.4–0.6` | `1.8–2.2 s` | `ease_out_cubic` |
| Tech / SaaS / studio | `spin-assemble`, `draw-on` | `0.8–1.0` | `1.8–2.4 s` | `ease_in_out_cubic` |
| Sport / gaming / events | `slam-in` | `1.2–1.5` | `1.2–1.6 s` | `ease_out_back` |
| Tło / aplikacja / live | `float-loop`, `pulse-glow` | `0.6–1.0` | `3–5 s` | sinusoidalna (pętla) |

## Procedura

1. Zapisz wybór w `presets/brand-motion.json`:
   ```json
   {
     "brand": "Nazwa marki",
     "character": "tech",
     "tokens": {"duration_intro": 2.0, "duration_loop": 4.0, "stagger": 0.14, "amplitude": 0.9, "fps": 30},
     "presets": {"intro": "spin-assemble", "loop": "float-loop", "reveal": "wipe-reveal"},
     "colors": {"primary": "#6EE7C8", "background": "#0D1017"}
   }
   ```
2. Przy każdym kolejnym materiale używaj **tych samych** wartości (`--duration`, `--stagger`, `--amplitude`, `--fps`) oraz kolorów tła.
3. Nie mieszaj krzywych: jedna marka = jeden zestaw krzywych wprowadzających.
4. W galerii wynikowej zamieszczaj krótką notatkę o tokenach, żeby kolejna osoba/agent nie zmieniła stylu.

## Do / Don't

- ✅ Jeden wspólny rytm kaskady we wszystkich elementach.
- ✅ Pętla bez szwu (brak „skoku" w klatce ostatniej).
- ✅ Spójny margines bezpieczeństwa (≥10% `viewBox`) na overshoot skali/obrotu.
- ❌ Kilka różnych ease'ów w jednym intro bez wyraźnego powodu.
- ❌ Rozciąganie logo (zawsze `sx == sy`, chyba że to celowy squash & stretch w `slam-in`).
- ❌ Animowanie tekstu jako `<text>` bez zamiany na ścieżki.
