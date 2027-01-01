#!/usr/bin/env python3
"""Import plikow JSON z meczami (format betexplorer: {"matches": [...]})
do Supabase Postgres: tabele teams / players / matches /
match_odds_by_book / match_goals (+ opcjonalnie raw_records).

Uruchomienie lokalnie, na Twoim komputerze (dane nie ida przez czat):

    pip install "psycopg[binary]"
    set DATABASE_URL=postgresql://...   (Windows PS: $env:DATABASE_URL="...")
    python import/import_matches.py C:\\twoje_pliki\\*.json
    python import/import_matches.py C:\\twoje_pliki\\*.json --dry-run   # bez bazy

Connection string: Supabase -> projekt 001 -> Settings -> Database
(Connection string / URI, najlepiej pooler). NIE wysylaj go na czat.

Import jest idempotentny (upsert po source+source_match_id): ponowne
uruchomienie nie tworzy duplikatow. Pliki moga miec ksztalt:
  {"matches": [ {...}, ... ]}   |   [ {...}, ... ]   |   pojedynczy mecz
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

MINUTE_RE = re.compile(r"^\s*(\d+)\s*(?:\+(\d+)\s*)?$")


def parse_minute(raw):
    if raw is None:
        return None, None
    m = MINUTE_RE.match(str(raw))
    if not m:
        return None, None
    return int(m.group(1)), (int(m.group(2)) if m.group(2) else None)


def load_matches(path: Path):
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and isinstance(data.get("matches"), list):
        return data["matches"], data
    if isinstance(data, list):
        return data, {"matches": data}
    if isinstance(data, dict):
        return [data], {"matches": [data]}
    raise ValueError(f"{path}: nieoczekiwany format JSON (oczekiwano obiektu z 'matches' albo listy)")


def analyse(matches, file_name):
    """Raport walidacji — tylko informacyjny, nic nie odrzuca po cichu."""
    report = Counter()
    seen = Counter()
    for r in matches:
        mid = r.get("source_match_id")
        seen[mid] += 1
        if r.get("ft_home") is None:
            report["brak wyniku FT"] += 1
        if None not in (r.get("ht_home"), r.get("ft_home")) and r["ht_home"] > r["ft_home"]:
            report["HT > FT (gospodarze)"] += 1
        if None not in (r.get("ht_away"), r.get("ft_away")) and r["ht_away"] > r["ft_away"]:
            report["HT > FT (goscie)"] += 1
        if r.get("ft_home") is not None:
            goals = r.get("goals") or []
            gh = sum(1 for g in goals if g.get("team") == "home")
            ga = sum(1 for g in goals if g.get("team") == "away")
            if gh != r["ft_home"] or ga != r["ft_away"]:
                report["liczba goli != wynik FT (lista goli niekompletna)"] += 1
        if r.get("odds_home") is None:
            report["brak kursow odds_*"] += 1
    dupes = {k: v for k, v in seen.items() if k and v > 1}
    if dupes:
        report["zduplikowane source_match_id w pliku"] = len(dupes)
    teams = set()
    for r in matches:
        teams.add(r.get("home_team"))
        teams.add(r.get("away_team"))
    odd_rows = sum(len(r.get("be_odds_by_book") or []) for r in matches)
    goal_rows = sum(len(r.get("goals") or []) for r in matches)
    dates = [r["match_date"] for r in matches if r.get("match_date")]
    print(f"[{file_name}] meczow={len(matches)} druzyn={len(teams)} "
          f"kursow_po_bukmacherze={odd_rows} goli={goal_rows} "
          f"zakres_dat={min(dates) if dates else '-'}..{max(dates) if dates else '-'}")
    for k, v in sorted(report.items()):
        print(f"    ! {k}: {v}")
    return report


MATCH_SQL = """
INSERT INTO public.matches (
  source, source_match_id, country, league, stage, match_date, kickoff_time,
  home_team_id, away_team_id, ht_home, ht_away, ft_home, ft_away,
  odds_home, odds_draw, odds_away, odds_books,
  be_odds_home, be_odds_draw, be_odds_away, be_odds_books,
  op_odds_home, op_odds_draw, op_odds_away, op_odds_books,
  match_url, raw_record_id)
VALUES (%(source)s, %(source_match_id)s, %(country)s, %(league)s, %(stage)s,
  %(match_date)s, %(kickoff_time)s, %(home_team_id)s, %(away_team_id)s,
  %(ht_home)s, %(ht_away)s, %(ft_home)s, %(ft_away)s,
  %(odds_home)s, %(odds_draw)s, %(odds_away)s, %(odds_books)s,
  %(be_odds_home)s, %(be_odds_draw)s, %(be_odds_away)s, %(be_odds_books)s,
  %(op_odds_home)s, %(op_odds_draw)s, %(op_odds_away)s, %(op_odds_books)s,
  %(match_url)s, %(raw_record_id)s)
ON CONFLICT (source, source_match_id) DO UPDATE SET
  country=EXCLUDED.country, league=EXCLUDED.league, stage=EXCLUDED.stage,
  match_date=EXCLUDED.match_date, kickoff_time=EXCLUDED.kickoff_time,
  home_team_id=EXCLUDED.home_team_id, away_team_id=EXCLUDED.away_team_id,
  ht_home=EXCLUDED.ht_home, ht_away=EXCLUDED.ht_away,
  ft_home=EXCLUDED.ft_home, ft_away=EXCLUDED.ft_away,
  odds_home=EXCLUDED.odds_home, odds_draw=EXCLUDED.odds_draw,
  odds_away=EXCLUDED.odds_away, odds_books=EXCLUDED.odds_books,
  be_odds_home=EXCLUDED.be_odds_home, be_odds_draw=EXCLUDED.be_odds_draw,
  be_odds_away=EXCLUDED.be_odds_away, be_odds_books=EXCLUDED.be_odds_books,
  op_odds_home=EXCLUDED.op_odds_home, op_odds_draw=EXCLUDED.op_odds_draw,
  op_odds_away=EXCLUDED.op_odds_away, op_odds_books=EXCLUDED.op_odds_books,
  match_url=EXCLUDED.match_url,
  raw_record_id=COALESCE(EXCLUDED.raw_record_id, public.matches.raw_record_id)
RETURNING id, source_match_id
"""


def import_file(cur, path: Path, *, limit, with_raw, store_file):
    matches, whole = load_matches(path)
    if limit:
        matches = matches[:limit]
    analyse(matches, path.name)

    team_names = sorted({t for r in matches for t in (r.get("home_team"), r.get("away_team")) if t})
    player_names = sorted({g.get("player") for r in matches for g in (r.get("goals") or []) if g.get("player")})

    cur.executemany(
        "INSERT INTO public.teams(name) VALUES (%s) ON CONFLICT (name) DO NOTHING",
        [(n,) for n in team_names])
    cur.executemany(
        "INSERT INTO public.players(name) VALUES (%s) ON CONFLICT (name) DO NOTHING",
        [(n,) for n in player_names])
    team_id = {row[1]: row[0] for row in
               cur.execute("SELECT id, name FROM public.teams WHERE name = ANY(%s)", (team_names,)).fetchall()}
    player_id = {row[1]: row[0] for row in
                 cur.execute("SELECT id, name FROM public.players WHERE name = ANY(%s)", (player_names,)).fetchall()}

    raw_ids = {}
    if with_raw:
        cur.executemany(
            """INSERT INTO public.raw_records
                 (source_type, source_name, source_file, external_id, payload)
               VALUES ('json', %s, %s, %s, %s::jsonb)
               ON CONFLICT DO NOTHING RETURNING id""",
            [(str(matches[0].get("source", "betexplorer")) if matches else "betexplorer",
              path.name, r.get("source_match_id"), json.dumps(r)) for r in matches])
        # Mapowanie external_id -> id (istniejace wiersze tez znajdujemy ponizej).
        rows = cur.execute(
            "SELECT external_id, id FROM public.raw_records WHERE source_file=%s AND external_id = ANY(%s)",
            (path.name, [r.get("source_match_id") for r in matches])).fetchall()
        raw_ids = {r[0]: r[1] for r in rows}

    match_id = {}
    for r in matches:
        params = dict(r)
        params["kickoff_time"] = r.get("kickoff_time") or None
        params["home_team_id"] = team_id[r["home_team"]]
        params["away_team_id"] = team_id[r["away_team"]]
        params["odds_books"] = r.get("odds_books", 0)
        params["be_odds_books"] = r.get("be_odds_books", 0)
        params["op_odds_books"] = r.get("op_odds_books", 0)
        params["raw_record_id"] = raw_ids.get(r.get("source_match_id"))
        for k in ("odds_home", "odds_draw", "odds_away", "be_odds_home", "be_odds_draw",
                  "be_odds_away", "op_odds_home", "op_odds_draw", "op_odds_away",
                  "ht_home", "ht_away", "ft_home", "ft_away", "stage", "match_url"):
            params.setdefault(k, None)
        row = cur.execute(MATCH_SQL, params).fetchone()
        match_id[row[1]] = row[0]

    odds_rows, goal_rows = [], []
    for r in matches:
        mid = match_id[r["source_match_id"]]
        for o in (r.get("be_odds_by_book") or []):
            odds_rows.append((mid, o.get("book"), o.get("home"), o.get("draw"), o.get("away")))
        for i, g in enumerate(r.get("goals") or []):
            minute, extra = parse_minute(g.get("minute"))
            goal_rows.append((mid, i, player_id.get(g.get("player")), g.get("player"),
                              str(g.get("minute")) if g.get("minute") is not None else None,
                              minute, extra, g.get("team"),
                              bool(g.get("penalty")), bool(g.get("own_goal"))))
    if odds_rows:
        cur.executemany(
            """INSERT INTO public.match_odds_by_book(match_id, book, home, draw, away)
               VALUES (%s,%s,%s,%s,%s)
               ON CONFLICT (match_id, book) DO UPDATE SET
                 home=EXCLUDED.home, draw=EXCLUDED.draw, away=EXCLUDED.away""",
            odds_rows)
    # Gole: przepisujemy w calosci przy kazdym imporcie tego meczu.
    if match_id:
        cur.execute("DELETE FROM public.match_goals WHERE match_id = ANY(%s)", (list(match_id.values()),))
    if goal_rows:
        cur.executemany(
            """INSERT INTO public.match_goals
                 (match_id, ordinal, player_id, player_name, minute_raw, minute,
                  minute_extra, team, penalty, own_goal)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            goal_rows)
    if store_file:
        cur.execute(
            "INSERT INTO public.imported_files(file_name, payload, declared_count) VALUES (%s,%s::jsonb,%s)",
            (path.name, json.dumps(whole), whole.get("count") if isinstance(whole, dict) else len(matches)))
    print(f"[{path.name}] DONE mecze={len(match_id)} kursy={len(odds_rows)} gole={len(goal_rows)}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("patterns", nargs="+", help="Pliki/foldery/glob JSON, np. 'pliki/*.json'")
    ap.add_argument("--dry-run", action="store_true", help="Tylko analiza plikow, bez zapisu do bazy")
    ap.add_argument("--limit", type=int, default=0, help="Importuj tylko pierwsze N meczow z kazdego pliku (test)")
    ap.add_argument("--raw", action="store_true", help="Dodatkowo zapisuj kazdy rekord do public.raw_records")
    ap.add_argument("--store-file", action="store_true", help="Dodatkowo zapisz caly plik do public.imported_files")
    args = ap.parse_args(argv)

    files = []
    for pat in args.patterns:
        hits = sorted(glob.glob(pat)) or ([pat] if Path(pat).is_file() else [])
        files += [Path(h) for h in hits if Path(h).suffix.lower() == ".json"]
    if not files:
        print("Nie znaleziono zadnych plikow .json dla podanych sciezek.", file=sys.stderr)
        return 2

    if args.dry_run:
        for p in files:
            matches, _ = load_matches(p)
            analyse(matches[: args.limit or None], p.name)
        print("DRY-RUN: nic nie zapisano.")
        return 0

    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("Brak DATABASE_URL. Ustaw connection string z Supabase (Settings -> Database).", file=sys.stderr)
        return 2
    try:
        import psycopg
    except ImportError:
        print("Brak biblioteki psycopg:  pip install \"psycopg[binary]\"", file=sys.stderr)
        return 2

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            for p in files:
                try:
                    import_file(cur, p, limit=args.limit, with_raw=args.raw, store_file=args.store_file)
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
            cur.execute("ANALYZE public.matches; ANALYZE public.match_odds_by_book; ANALYZE public.match_goals;")
            conn.commit()
    print("OK — import zakonczony, wykonano ANALYZE.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
