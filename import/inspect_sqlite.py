#!/usr/bin/env python3
"""Sprawdzenie struktury bazy SQLite bez wysylania danych.

Uruchom lokalnie (Python jest potrzebny tylko ten wbudowany w wiekszosc
systemow; sqlite3 jest w standardowej bibliotece Pythona):

    python import/inspect_sqlite.py C:\\sciezka\\twoja_baza.db

Wypisuje: liste tabel, kolumny z typami i PK, klucze obce oraz liczbe
wierszy w kazdej tabeli. Opcja --sample N dokleja po N przykladowych
wierszy z kazdej tabeli (przydatne, ale sprawdz najpierw, czy wiersze
nie zawieraja sekretow — wynik wklejasz do czatu).

Jesli plik nie jest baza SQLite, skrypt powie to wprost — wtedy baza
jest prawdopodobnie dumpem .sql albo innym silnikiem (MySQL/Mongo),
a najlepsza droga to eksport tabel do CSV.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("db_path", help="Plik bazy SQLite (.db/.sqlite/.sqlite3)")
    ap.add_argument("--sample", type=int, default=0,
                    help="Liczba przykladowych wierszy na tabele (domyslnie 0 = tylko struktura)")
    args = ap.parse_args(argv)

    path = Path(args.db_path)
    if not path.is_file():
        print(f"Nie ma pliku: {path}", file=sys.stderr)
        return 2

    header = path.read_bytes()[:16]
    if header != b"SQLite format 3\x00":
        print(f"To NIE jest plik SQLite (naglowek: {header!r}).")
        print("Jesli to dump .sql — droga importu jest inna (bezposredni restore). "
              "Jesli to baza innego silnika (MySQL/Mongo) — najlepszy jest eksport tabel do CSV.")
        return 2

    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        if not tables:
            print("Baza SQLite jest pusta (brak tabel).")
            return 0
        print(f"Baza: {path.name}   tabel: {len(tables)}")
        for t in tables:
            cols = con.execute(f'PRAGMA table_info("{t}")').fetchall()
            fks = con.execute(f'PRAGMA foreign_key_list("{t}")').fetchall()
            n = con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
            col_desc = ", ".join(
                f"{c[1]} {c[2] or ''}{' PK' if c[5] else ''}" for c in cols)
            print(f"\n## {t} — {n} wierszy")
            print(f"   kolumny: {col_desc}")
            if fks:
                print("   FK: " + "; ".join(f"{fk[3]} -> {fk[2]}({fk[4]})" for fk in fks))
            if args.sample > 0:
                for row in con.execute(f'SELECT * FROM "{t}" LIMIT {int(args.sample)}'):
                    print(f"   przyklad: {row}")
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
