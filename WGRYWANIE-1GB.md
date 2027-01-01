# Wgranie 1 GB do Supabase (bez przesyłania przez czat)

Status: w projekcie Supabase `001` (`rrcyiegvacmmvzzkzeex`) utworzony jest
prywatny bucket **Storage** o nazwie `pliki`. To jest cel dla Twoich plików
(~1 GB). Pliki **nie** przechodzą przez czat — lecą bezpośrednio
z Twojego komputera / z Tigris wprost do Supabase.

> Jeśli te 1 GB to jeden wielki plik CSV z danymi do tabeli bazy danych
> (a nie pliki jak zdjęcia/PDF-y), daj znać — dla tabeli droga jest inna.

---

## Dwa osobne tory: pliki JSON i baza danych

Masz dane rozdzielone — **JSON osobno, baza danych osobno**. To są dwie
różne rzeczy i wgrywa się je inaczej:

### Tor 1: pliki JSON → Storage (jako pliki)

Pliki `.json` trafiają do bucketa `pliki`, do folderu `json/`, dokładnie
takie, jakie są (jeden plik = jeden plik w Supabase). Np. z dysku,
tylko pliki JSON:

```powershell
rclone copy "C:\moje-pliki" supabase:pliki/json --include "*.json" --progress --transfers 4
```

Z Tigris analogicznie, ze źródłem `tigris:NAZWA-BUCKETA-TIGRIS`.

> Uwaga: tak wgrane JSON-y są tylko plikami w Storage. Jeśli chcesz je
> przeszukiwać zapytaniami SQL jak tabelę, potrzebny jest Tor 2
> (tabela z kolumną `jsonb`) — daj znać, jeśli o to chodzi.

### Tor 2: baza danych → tabele w Postgres (Supabase = Postgres)

Pliku bazy (np. `.db`, `.sql`, zrzut/dump) **nie wrzuca się do Storage
jako działającej bazy**. Żeby działała w Supabase, trzeba ją zaimportować
jako tabele. Sposób zależy od rodzaju bazy:

- **SQLite (`.db`)** — każdą tabelę eksportujemy (CSV/SQL) i importujemy
  do Postgresa skryptem uruchomionym lokalnie na Twoim komputerze
  (skrypt ogarnie 1 GB; przez czat tego nie zrobimy).
- **Postgres / dump `.sql`** — przywracamy dump lokalnie przez `psql`
  bezpośrednio do Supabase (connection string z Supabase:
  **Settings → Database**). Klucza/hasła nie wysyłaj na czat.
- **MySQL / MongoDB / inne** — eksport do CSV/JSON, potem import jak wyżej.
- Sama kopia zapasowa pliku bazy (bez uruchamiania) → wtedy zwykły upload
  pliku do Storage, np. `supabase:pliki/database/`.

### Wymaganie: wydajna baza + skomplikowane zapytania

To jest założenie przyjęte do projektu (nie kopia plików, tylko działająca
baza). Została już utworzona migracja
`create_raw_records_performance_base` z tabelą:

**`public.raw_records`** — jeden wiersz = jeden rekord:
`id`, `source_type` (`json`/`database`), `source_name`, `source_table`,
`source_file`, `external_id`, `payload` (`jsonb`), `imported_at`.

Indeksy (6, włącznie z kluczem głównym):

- PK na `id`,
- **GIN `jsonb_path_ops` na `payload`** — szybkie filtrowanie po zawartości
  JSON operatorem `@>` (złożone warunki na zagnieżdżonych polach),
- B-tree na `(source_type, source_name, source_table)` — szybki wybór
  zbioru danych / tabeli źródłowej,
- B-tree na `source_file` i na `imported_at DESC`,
- unikalny indeks na `external_id` (gdy obecne) — deduplikacja importu,
  bezpieczne ponowne wgrywanie bez dubli.

RLS jest włączone (domyślnie brak dostępu dla `anon`/`authenticated`;
dostęp tylko kluczem serwisowym do czasu określenia polityk aplikacji).

Po poznaniu struktury Twoich danych drugim krokiem będzie „promocja"
najczęściej filtrowanych/sortowanych/łączonych pól JSON do zwykłych
kolumn z indeksami B-tree (Postgres zapyta wtedy najszybciej), oraz
normalizacja tabel tam, gdzie są relacje. Przy ~1 GB jedna tabela +
indeksy wystarczą; partycjonowanie ocenimy, gdy będzie rosnąć.
Po imporcie wykonujemy `ANALYZE`, a zapytania sprawdzamy
`EXPLAIN ANALYZE`.

Przykładowe złożone zapytanie na tej tabeli (Postgres):

```sql
SELECT payload->>'nazwa' AS nazwa, count(*)
FROM public.raw_records
WHERE payload @> '{"kategoria":"elektronika"}'
GROUP BY 1
ORDER BY 2 DESC;
```

### Zaimportowana próbka: `cyprus.json`

Plik `data/sample/cyprus.json` (5,2 MB, liga cypryjska, `betexplorer`)
został w całości zaimportowany do Supabase. Struktura bazy:

- `public.teams` — słownik drużyn (30)
- `public.players` — słownik strzelców (1499)
- `public.matches` — mecze ze znormalizowanymi kolumnami i kursami
  (`odds_*` = `be_odds_*` w tym pliku; `op_odds_*` puste, books=0)
- `public.match_odds_by_book` — kursy osobno dla każdego bukmachera
  (4 bukmacherów: Interwetten, Betano.de, bet-at-home.de, Neobet)
- `public.match_goals` — gole z rozbitą minutą (`90+2` → 90 + extra 2);
  lista goli bywa niekompletna (zwłaszcza przed 2013 r.), więc wynik
  zawsze pochodzi z `ft_home/ft_away`
- `public.raw_records` — oryginał każdego meczu w `jsonb` (z GIN)
- `public.imported_files` — cały plik źródłowy (audyt importu)
- Widoki: `v_team_matches` (perspektywa drużyny: forma/tabela) i
  `v_match_best_odds` (prawdziwe maksimum kursów u bukmacherów —
  uwaga: `be_odds_*` w pliku jest równe maksimum tylko w większości
  przypadków; różnice: dom 888, remis 888, wyjazd 891 na 4157 meczów)

Weryfikacja importu (zgodna z plikiem źródłowym):

| tabela | wiersze |
|---|---|
| matches | 4410 (4366 z wynikiem, 253 bez kursów) |
| teams / players | 30 / 1499 |
| match_odds_by_book | 6293 (4157 meczów) |
| match_goals | 8315 (3014 meczów) |
| raw_records | 4410 |

Zakres dat: 2007-09-01 … 2026-12-21. Przeanalizowana próbka dowodzi
złożonych zapytań, np. tabela ligi 2025/26 liczona jednym zapytaniem
GROUP BY na `v_team_matches` (1. Omonia 87 pkt, 2. AEK Larnaca 69 pkt).

**Pozostałe pliki JSON (~1 GB łącznie)** wgrywasz lokalnie skryptem
`import/import_matches.py` (patrz: Metoda 2 / rclone nie jest potrzebny
dla JSON-ów do bazy — skrypt łączy się wprost z Postgresem):

```powershell
pip install "psycopg[binary]"
$env:DATABASE_URL="postgresql://...z Supabase Settings -> Database..."
python import/import_matches.py "C:\twoje_pliki\*.json" --dry-run   # najpierw podglad
python import/import_matches.py "C:\twoje_pliki\*.json"              # import (idempotentny)
```

Opcje: `--limit N` (test pierwszych N meczów), `--raw` (zapis do
`raw_records`), `--store-file` (zapis całego pliku do `imported_files`).
Klucza/connection stringa nie wysyłaj na czat.

### Sonda repo `001` (Tigris) + ważny konflikt schematów

Z logu GitHub Actions `adistgai/001` (run 53166680386, workflow
*Tigris inventory and schema probe*):

- Dane źródłowe są w **Tigris**: `mecze/<kraj>.json` (122 kraje wg
  `_provenance.json`), a nie w repozytorium Git. Repozytorium `001` ma
  gotowy pipeline: `loader` (mecze → `normalized/v1`) i `supabase.yml`
  (`src/supabase_load.py`, upsert przez PostgREST) — workflow
  *Supabase load* **nie był jeszcze nigdy uruchomiony** (0 runów).
- Sonda pierwszych 10000 rekordów: **Poland 23517, England 70308,
  USA 14248** meczów w plikach; schemat rekordów identyczny jak Cypr
  (te same pola/typy, `op_odds_*` wszędzie null), więc tabele i skrypt
  z tego repozytorium pasują do wszystkich krajów bez zmian.
  Uwaga: w części rekordów brakuje klucza `be_odds_by_book`
  (np. PL 1016/10000) — skrypt to obsługuje (`get(...) or []`).

> ⚠️ **Konflikt schematów w tym samym projekcie Supabase `001`:**
> `sql/supabase_schema.sql` w repo `001` zakłada LEAN tabelę
> `public.matches(country slug, match_id 'źródło:id', date, league,
> home/away TEXT, ft NOT NULL, odds_*, updated_at)`, upsert po
> `(country, match_id)`, RLS z publicznym odczytem dla `anon`
> (pod stronę GitHub Pages), pełne archiwum zostaje w Tigris.
> W tym projekcie istnieje natomiast ANALITYCZNA tabela `matches`
> z tego repozytorium (FK do `teams`, osobne `match_odds_by_book`
> i `match_goals`, `raw_records` z GIN, brak dostępu `anon`).
> **Nie uruchamiaj `supabase.yml` (write) z repo `001` na tym
> projekcie, dopóki nie wybierzesz jednego schematu docelowego** —
> upsert się wysypie na nieistniejących kolumnach.

Szacunek rozmiaru pełnego archiwum w schemacie analitycznym
(na podstawie zaimportowanego Cypru: matches 2,55 MB + gole 1,88 MB
+ kursy 0,89 MB na 4410 meczów ≈ 1,27 KB/mecz z indeksami;
`raw_records` dokłada ≈ 2,44 KB/mecz):

- ~915 tys. meczów bez `raw_records` ≈ **1,2 GB** bazy,
- z `raw_records` ≈ **3,4 GB**,
- darmowy limit 500 MB (wg komentarza w `sql/supabase_schema.sql`
  z repo `001`) pozwala na ~350–400 tys. meczów w schemacie
  analitycznym bez `raw_records` — pełny zestaw wymaga płatnego planu
  albo schematu LEAN z repo `001`.

### Najłatwiejsza droga wgrania (wybrana): gotowy pipeline repo `001`

Decyzja: na razie najłatwiej, czyli istniejącym workflow z repo `001`
(bez nowego kodu). Przygotowanie po stronie Supabase wykonane
(migracja `prepare_lean_matches_for_repo001_loader`):

- dotychczasowa tabela analityczna → **`matches_analytical`**
  (Cypr: 4410 meczów, nic nie usunięto; tabele towarzyszące
  `match_odds_by_book`, `match_goals`, `teams`, `players`,
  `raw_records` zostały),
- utworzona nowa **`public.matches`** dokładnie wg
  `sql/supabase_schema.sql` z repo `001` (pusta, gotowa na upsert po
  `(country, match_id)`, RLS + polityka publicznego odczytu).

Kroki po stronie użytkownika (repo `adistgai/001`, GitHub Actions):

1. **Sekrety** (Settings → Secrets and variables → Actions) — upewnij
   się, że istnieją i wskazują TEN projekt:
   - `SUPABASE_URL` = `https://rrcyiegvacmmvzzkzeex.supabase.co`
   - `SUPABASE_SERVICE_KEY` = klucz *secret/service_role* z Supabase
     (projekt `001` → Settings → API). Wklejaj tylko w UI GitHuba,
     nigdy na czat. (Krok „Config check” w workflow wypisze tylko
     `set/MISSING`, bez wartości.)
   - ⚠️ Run #1 (53188718328, 2027-01-01) zakończył się błędem wyłącznie
     z tego powodu: `SUPABASE_URL: MISSING`, `SUPABASE_SERVICE_KEY:
     MISSING` → „FAIL — brak konfiguracji Supabase” (kod 2). Tigris
     i testy (85) przeszły OK. Po dodaniu sekretów uruchom workflow
     ponownie od kroku 3.
   - ⚠️ Run #2 (53189353561, dry_run, wszystkie kraje) pokazał
     `SUPABASE_URL: set` / `SUPABASE_SERVICE_KEY: set` ✔, policzył
     dane (~74 s), ale wywrócił się na zapisie raportu:
     `FileNotFoundError: 'reports/supabase-load.json'` — w repo `001`
     nie ma folderu `reports/`, a `src/supabase_load.py` (~linia 456)
     robi `Path(args.report_out).write_text(...)` bez `mkdir`.
     Poprawka w repo `001` (jedna z dwóch):
     1. właściwa — w `src/supabase_load.py` przed zapisem dodać:
        `Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)`;
     2. najszybsza — utworzyć pusty plik `reports/.gitkeep` na gałęzi
        `main` repo `001` (folder zacznie istnieć w checkout workflow).
     Po poprawce: krok 3 (dry_run) i krok 4 (`mode=write`).
   - ✅ Run #3 (53191117685) po poprawce `mkdir`: **sukces** (dry_run,
     wszystkie 122 kraje, `include_duplicates=true`). Raport
     `reports/supabase-53191117685`: `ok=True`, host
     `rrcyiegvacmmvzzkzeex.supabase.co` (właściwy projekt), bez błędów;
     do zapisania byłoby **888 674 wierszy** (z 915 549 rekordów;
     pominięte nierozegrane/nieważne). Dla próbki: poland 22632,
     england 67006, usa 13375, cyprus 4366. Następny krok: ten sam
     formularz z `mode=write` (najpierw te 4 kraje), potem reszta.
   - ⚠️ Run #4 (53191480325, pierwszy `write`): każdy kraj odrzucił
     pierwszy batch — `Supabase HTTP 401: Invalid API key`
     („Double check your Supabase `anon` or `service_role` API key”),
     `upserted=0`, baza pozostała pusta. Host właściwy. Czyli klucz
     w `SUPABASE_SERVICE_KEY` nie jest akceptowany przez PostgREST
     jako `Authorization: Bearer` — loader wymaga klasycznego JWT
     `service_role` (zaczyna się od `eyJ...`), a nie nowego klucza
     `sb_publishable_...`/`sb_secret_...`. Poprawka: podmienić sekret
     na legacy `service_role` z Supabase (Settings → API → Legacy API
     keys) i ponowić `mode=write` (z wypełnionym `countries`).
   - 🔎 Doprecyzowanie przyczyny 401: nowe klucze `sb_secret_...`
     **nie są JWT** i wolno je wysyłać tylko w nagłówku `apikey`.
     Loader w repo `001` (`src/supabase_load.py`, `_build_request`)
     wysyłał klucz **też** jako `Authorization: Bearer ...`, a platforma
     próbuje go wtedy parsować jako JWT i odrzuca (`Invalid API key`)
     — dokładnie objaw z runu #4. Poprawka w kodzie repo `001`:
     usunąć linię `Authorization: Bearer` z nagłówków upsertu
     (zostaje samo `apikey`) i zmienić analogiczny assert w
     `tests/test_supabase_load.py` na
     `assert "authorization" not in headers`. Klucz w sekrecie ma być
     `sb_secret_...` (nie `sb_publishable_...`) z **Settings → API Keys**
     (nie Integrations → Data API).
   - ⚠️ Run #5 (53192593947, `write`, po poprawce nagłówków): błąd
     zmienił się na `HTTP 403`, kod `42501`, „permission denied for
     table matches” (`GRANT SELECT, INSERT, UPDATE TO service_role`),
     `upserted=0`, baza nadal pusta. Poprawka kodowa i klucz działają
     — brakowało tylko grantów na lean tabeli (utworzonej migracją
     SQL, bez automatycznych grantów z dashboardu; `service_role`
     miał jedynie REFERENCES/TRIGGER/TRUNCATE, a `anon` nie miał
     nawet SELECT przy istniejącej polityce „public read matches”).
     Naprawione migracją `grant_matches_privileges_to_service_role`
     (SELECT/INSERT/UPDATE dla `service_role`, SELECT dla
     `anon`/`authenticated`, USAGE/SELECT na sekwencji
     `matches_id_seq1`) i zweryfikowane w `role_table_grants`. Uwaga:
     run #5 — tak jak #4 — próbował **wszystkie** kraje (pole
     `countries` puste); następny run ma mieć
     `countries=poland,england,usa,cyprus` + `mode=write`.
   - ⚠️ Run #6 (53193015856, `write`, wszystkie kraje — pole
     `countries` znów puste, ale to przyspieszyło sprawę): **96 krajów
     wgranych w pełni, 26 z błędem `HTTP 500` po 3 próbach**; raport
     `upserted=513573`, a w bazie jest **586 573
     wierszy / 109 krajów** (różnica 73 000 = częściowo wgrane paczki
     po 1000 z krajów, które padły w połowie, np. Spain 42 000).
     Potwierdzone liczby: poland 22632, england 67006, usa 13375,
     cyprus 4366 — dokładnie jak w dry-run #3. Tabela `matches` ma
     157 MB (cała baza 186 MB), więc limit 500 MB nie jest przyczyną.
     Przyczyna 500: zaznaczone `include_duplicates` — loader (`src/
     loader.py`) zachowuje kopie tego samego `match_id` oznaczone
     `duplicate=true`, a gdy dwie kopie trafią do tej samej paczki
     1000, Postgres odrzuca upsert („ON CONFLICT DO UPDATE cannot
     affect row a second time”) i PostgREST zwraca 500. Kraje, które
     padły: australia, belgium, chile, china, croatia, denmark,
     estonia, finland, france, germany, ireland, italy, latvia,
     lithuania, morocco, netherlands, northern-ireland, portugal,
     romania, saudi-arabia, scotland, spain, sweden, switzerland,
     tunisia, ukraine. Poprawka **bez edycji kodu**: ponowić tylko te
     26 krajów z **odznaczonym** `include_duplicates` (pierwsza kopia
     każdego `match_id` zostaje, duplikaty są pomijane — tabela lean
     i tak ma unikat `(country, match_id)`); upsert dociągnie brakujące
     wiersze i nadpisze częściowe. Docelowo w bazie będzie < 888 674,
     bo kopie duplikatów się nie liczą jako osobne mecze.
   - ⚠️ Run #7 (53194249771): identyczny wynik jak #6 (te same 96
     krajów, 513573 upserted, te same 26 porażek 500, baza bez zmian
     586 573) — raport pokazuje `include_duplicates=True`, czyli
     pole duplikatów nadal było zaznaczone (prawdopodobnie użyto
     „Re-run jobs”, który zawsze powtarza parametry poprzedniego
     runu). Kolejny start musi być świeżym „Run workflow” z listy
     workflow (nie Re-run) i **odznaczonym** `include_duplicates`.
   - Decyzja użytkownika: duplikaty mają zostać wgrane
     (`include_duplicates` **zaznaczone**). Poprawka w kodzie repo
     `001`: w `SupabaseRestClient.upsert` (`src/supabase_load.py`)
     przed pętlą prób scalić paczkę po `(country, match_id)`
     (ostatnia kopia wygrywa) — jedna instrukcja upsertu nie może
     trafić dwa razy w ten sam wiersz („cannot affect row a second
     time”, źródło 500). Tabela lean i tak ma unikat
     `(country, match_id)`, więc kopie scalają się do jednego wiersza
     meczu; osobne wiersze na każdą kopię wymagałyby osobnej tabeli
     bez tego unikatu. Po poprawce: świeży „Run workflow”,
     `mode=write`, `countries` puste, `include_duplicates` zaznaczone.
   - Zmiana decyzji użytkownika (zastępuje powyższe): duplikaty
     **na razie bez wgrywania**, ale zapisane gdzie indziej —
     poprawka dedupe w loaderze **nie została wgrana** (sprawdzone).
     Zapisano: (1) kopie nadal są w Tigris `normalized/v1/<kraj>.json`
     jako `duplicate=true` (loader do Supabase tylko czyta),
     (2) lista i liczby dla 26 krajów w `DUPLIKATY.md` tego repo
     (pochodzą z raportu loadera `reports/loader-53174858682`:
     razem 2663 grupy, 4325 dodatkowych kopii — dokładnie te kraje,
     które padły z 500), (3) utworzono tabelę archiwalną
     `public.matches_duplicates_archive` (migracja
     `create_matches_duplicates_archive`, bez unikatu, z `payload
     jsonb`; obecnie 0 wierszy) jako docelowe miejsce późniejszego
     importu kopii. Następny run: świeży „Run workflow”,
     `mode=write`, `countries` puste/wszystkie,
     `include_duplicates` **odznaczone**.
   - ✅ Run #8 (53195693575, `write`, wszystkie kraje,
     `include_duplicates=False`): **sukces** w 8m48s — raport
     `ok=True`, `failures=[]`, totals: 122 kraje, 885098 wierszy,
     upserted 885098 (o 3576 mniej niż 888674 z dry-run #3 liczonego
     z duplikatami; suma `duplicates_skipped`=4325, w tym kopie
     nierozegranych). Zweryfikowane w Supabase: `public.matches`
     = 885098 wierszy, 122 kraje, daty 1999-02-02..2026-12-31;
     spot-checki zgodne z raportem (poland 22632, england 67006,
     usa 13375, cyprus 4366, spain 81810, france 22950,
     germany 27185, italy 40968, australia 16957, finland 7808).
     Rozmiar: tabela `matches` 296 MB, cała baza 325 MB
     (limit free 500 MB — przy kolejnych importach uważać).
     Główny import lean zakończony; duplikaty pozostają w Tigris
     i archiwum (patrz `DUPLIKATY.md`).
2. **Loader normalization — już zrobiony** ✅ Run 53174858682
   (2027-01-01 17:40 UTC, raport `reports/loader-53174858682`):
   wszystkie **122 kraje** zapisane do `normalized/v1` w Tigris
   (`written=True`), łącznie **915 549 rekordów, 0 odrzuconych**
   (m.in. poland 23517, england 70308, usa 14248, cyprus 4410).
   Tego kroku **nie trzeba powtarzać**.
3. **Supabase load** (`supabase.yml`): najpierw `mode=dry_run`,
   `countries=poland,england,usa,cyprus` — sprawdź podliczenia
   i że sekrety są `set`.
4. **Supabase load**: `mode=write`, te same kraje — prawdziwy upsert
   do `public.matches`. Raport trafia na branch `reports/supabase-*`.
   Po zakończeniu w Supabase mają się pojawić wiersze w `matches`
   (tylko mecze rozegrane; `ft_home/ft_away NOT NULL` w schemacie LEAN).

Dopiero po udanym kroku 4 warto rozważać schemat analityczny
(`matches_analytical`) dla pełnego archiwum — osobną decyzją
(o rozmiarze bazy patrz wyżej).

Minimalne informacje, które wystarczą do przygotowania dokładnego planu
(bez wysyłania całych plików):

1. Baza: jaki to plik/rodzaj? (rozszerzenie nazwy, np. `.db`, `.sql`)
   **Który format jest najlepszy?** Docelowo i tak wszystko ląduje
   w Postgresie Supabase (najlepszy do złożonych zapytań: JOIN-y, CTE,
   funkcje okienne, indeksy, JSONB+GIN) — więc format źródłowy nie musi
   być Postgresem. Kolejność wygody importu:
   1. **dump Postgres `.sql`** — najprostszy, bezpośredni restore;
   2. **CSV per tabela** — uniwersalny dla każdego silnika (SQLite/MySQL/…);
   3. **SQLite `.db`** — w pełni wystarczający, importujemy skryptem
      konwertującym typy na Postgresa.
   Nie zmieniaj silnika swojej bazy tylko po to, żeby ją przenieść.
   Sprawdzenie bazy lokalnie (bez wysyłania danych):
   `python import/inspect_sqlite.py TwojaBaza.db` — wynik (lista tabel,
   kolumny, liczby wierszy) wklej do czatu.
2. JSON: dużo małych plików czy jeden duży?
3. ~~Baza ma działać w Supabase jako tabele do zapytań, czy być tylko
   schowaną kopią?~~ — **ustalone: ma działać wydajnie i obsługiwać
   złożone zapytania.**
4. Opcjonalnie: początek **jednego** małego pliku JSON (ok. 20 pierwszych
   linii, bez żadnych haseł/kluczy) — żebym widział jego strukturę.

---

## Metoda 1: przez przeglądarkę (bez instalacji, pliki z dysku)

1. Wejdź na https://supabase.com i zaloguj się.
2. Otwórz projekt **001**.
3. Po lewej stronie kliknij **Storage**.
4. Kliknij bucket **`pliki`**.
5. Kliknij **Upload** i przeciągnij/wybierz pliki ze swojego dysku.

Przy 1 GB i wielu plikach przeglądarka bywa niestabilna — jeśli upload
się zrywa, użyj Metody 2.

## Metoda 2: rclone — zalecane przy 1 GB (działa też dla Tigris)

Wszystkie klucze wpisujesz **tylko na swoim komputerze**, w programie
rclone. Nie wysyłaj ich do czatu.

### Krok 1: zainstaluj rclone

Windows (PowerShell):

```powershell
winget install Rclone.Rclone
```

Po instalacji zamknij i otwórz terminal ponownie. Sprawdź:

```powershell
rclone version
```

Mac/Linux: instrukcja instalacji na https://rclone.org/install/

### Krok 2: dodaj połączenie do Tigris (tylko jeśli pliki są na Tigris)

```powershell
rclone config
```

- `n` — nowy remote
- nazwa: `tigris`
- typ: `s3`
- provider: `Other`
- access key / secret key / endpoint: skopiuj z konsoli Tigris
  (sekcja poświadczeń S3 Twojego bucketa)
- region: zostaw puste / domyślne, jeśli Tigris nie wymaga inaczej
- `y` — zapisz

### Krok 3: dodaj połączenie do Supabase

```powershell
rclone config
```

- `n` — nowy remote
- nazwa: `supabase`
- typ: `s3`
- provider: `Other`
- Klucze S3 weź z Supabase: projekt **001** → **Settings** →
  **Storage** → **S3 Credentials** → utwórz/zobacz klucze.
- Endpoint Supabase:

```text
https://rrcyiegvacmmvzzkzeex.storage.supabase.co/storage/v1/s3
```

- Region: `eu-west-1`
- `y` — zapisz

### Krok 4: test na jednym małym pliku

Pliki lokalne (Windows) — zamień ścieżkę na swoją:

```powershell
rclone copy "C:\moje-pliki\test.txt" supabase:pliki --progress
```

Z Tigris — zamień `NAZWA-BUCKETA-TIGRIS` na nazwę swojego bucketa:

```powershell
rclone copy "tigris:NAZWA-BUCKETA-TIGRIS/test.txt" supabase:pliki --progress
```

Potem odśwież w Supabase: **Storage → pliki**. Testowy plik ma się pojawić.

### Krok 5: wgraj wszystko (1 GB)

Z całego folderu na dysku:

```powershell
rclone copy "C:\moje-pliki" supabase:pliki --progress --transfers 4 --checkers 8
```

Z całego bucketa Tigris:

```powershell
rclone copy "tigris:NAZWA-BUCKETA-TIGRIS" supabase:pliki --progress --transfers 4 --checkers 8
```

Uwagi:
- `rclone copy` **nie kasuje** plików źródłowych ani nic po stronie
  docelowej — jest bezpieczny także przy ponownym uruchomieniu
  (pominięte pliki już wgrane zostaną pominięte).
- Nie używaj `rclone sync` przy pierwszym wgrywaniu.
- Jeśli transfer się przerwie: uruchom tę samą komendę jeszcze raz.

### Krok 6: daj znać „gotowe"

Napisz do mnie `gotowe`, a sprawdzę w Supabase, ile plików i ile GB
faktycznie trafiło do bucketa `pliki`.
