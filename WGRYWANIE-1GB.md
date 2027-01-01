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

Minimalne informacje, które wystarczą do przygotowania dokładnego planu
(bez wysyłania całych plików):

1. Baza: jaki to plik/rodzaj? (rozszerzenie nazwy, np. `.db`, `.sql`)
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
