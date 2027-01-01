# Duplikaty meczów — gdzie są zapisane (nie wgrane na razie do `public.matches`)

Decyzja (2027-01-01): duplikaty **nie są na razie wgrywane** do lean
tabeli `public.matches`. Główny import dokończono runem `53195693575`
(`mode=write`, wszystkie kraje, `include_duplicates` odznaczone):
**885 098 unikalnych meczów / 122 kraje**, raport bez błędów;
pominięte kopie duplikatów: 4325 rekordów (raport runu:
`duplicates_skipped` sumarycznie). Kopie duplikatów nie giną; są zapisane w:

1. **Tigris (bucket `mecze-archiwum`)** — nadal nienaruszone i tylko
   odczytywane przez loader do Supabase:
   - oryginały: `mecze/<kraj>.json`,
   - rekordy kanoniczne: `normalized/v1/<kraj>.json`, gdzie kopie tego
     samego `match_id` mają `duplicate=true`, `duplicate_index>=1`
     i `duplicate_group_size`.
2. **Raport loadera** w repo `adistgai/001`, branch
   `reports/loader-53174858682`, plik `reports/loader-report.txt`
   (linie `duplicates: groups=..., extra_records=...`) — tabela poniżej
   pochodzi wprost stąd.
3. **Supabase**: tabela `public.matches_duplicates_archive`
   (migracja `create_matches_duplicates_archive`) — gotowe miejsce
   docelowe na późniejsze wgranie duplikatów. Świadomie **bez**
   unikat `(country, match_id)`, z kolumnami meczu jak w `matches`
   plus `duplicate_index`, `duplicate_group_size` i `payload jsonb`
   (pełny rekord kanoniczny). Na razie pusta (0 wierszy) — wypełnienie
   to osobny, późniejszy krok po udanym imporcie `matches`.

## Kraje z duplikatami (dokładnie te 26, które padły z HTTP 500 przy `include_duplicates`)

`groups` = liczba `match_id` z więcej niż jedną kopią;
`extra_records` = liczba dodatkowych kopii ponad pierwszą
(liczone przez loader po wszystkich rekordach kanonicznych).

| Kraj | groups | extra_records |
|---|---:|---:|
| australia | 16 | 20 |
| belgium | 156 | 156 |
| chile | 11 | 11 |
| china | 1 | 1 |
| croatia | 4 | 4 |
| denmark | 16 | 16 |
| estonia | 14 | 14 |
| finland | 1848 | 1862 |
| france | 21 | 21 |
| germany | 31 | 31 |
| ireland | 6 | 6 |
| italy | 84 | 412 |
| latvia | 4 | 4 |
| lithuania | 5 | 5 |
| morocco | 4 | 4 |
| netherlands | 111 | 111 |
| northern-ireland | 2 | 2 |
| portugal | 12 | 12 |
| romania | 3 | 3 |
| saudi-arabia | 4 | 4 |
| scotland | 158 | 158 |
| spain | 101 | 1354 |
| sweden | 36 | 99 |
| switzerland | 1 | 1 |
| tunisia | 2 | 2 |
| ukraine | 12 | 12 |
| **Razem** | **2663** | **4325** |

Wszystkie pozostałe 96 krajów nie ma duplikatów i jest już w pełni
w `public.matches` (stan po runie #6/#7: 586 573 wiersze).
