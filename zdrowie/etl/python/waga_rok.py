#!/usr/bin/env python3
"""
Pobiera z tabeli ha_vita_pressure pola Date i waga dla roku 2026
i zapisuje wynik do pliku /var/www/html/flask/zdrowie/etl/csv/waga_rok.csv
(format: Data,waga).
"""
import os
import csv
import sys
from pathlib import Path
from datetime import date

try:
    import pymysql
except ImportError:
    print("Brak biblioteki pymysql. Zainstaluj: pip install pymysql")
    sys.exit(1)

try:
    from dotenv import load_dotenv
except ImportError:
    print("Brak biblioteki python-dotenv. Zainstaluj: pip install python-dotenv")
    sys.exit(1)

# --- Ładowanie .env (szuka w kilku typowych lokalizacjach) ---
script_dir = Path(__file__).resolve().parent
candidates = [
    script_dir / ".env",
    script_dir.parent / ".env",
    script_dir.parent.parent / ".env",
    script_dir.parent.parent.parent / ".env",
    Path("/var/www/html/flask/zdrowie/.env"),
    Path("/var/www/html/flask/.env"),
]

env_path = next((p for p in candidates if p.exists()), None)
if env_path:
    load_dotenv(env_path)
    print(f"Załadowano .env z: {env_path}")
else:
    load_dotenv()
    print("UWAGA: nie znaleziono .env w typowych lokalizacjach, próbuję domyślnie")

# --- Konfiguracja DB ---
DB_HOST = os.getenv("DB_HOST")
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")

missing = [k for k, v in (
    ("DB_HOST", DB_HOST), ("DB_USER", DB_USER),
    ("DB_PASS", DB_PASS), ("DB_NAME", DB_NAME),
) if not v]
if missing:
    print(f"Brak zmiennych środowiskowych w .env: {', '.join(missing)}")
    sys.exit(1)

# --- Plik wyjściowy (folder csv/) ---
output_dir = Path("/var/www/html/flask/zdrowie/etl/csv")
output_dir.mkdir(parents=True, exist_ok=True)
output_file = output_dir / "waga_rok.csv"

# --- Zapytanie ---
SQL = """
    SELECT DATE(`Date`) AS Data, `waga`
    FROM `ha_vita_pressure`
    WHERE YEAR(`Date`) = 2026
    ORDER BY `Date` ASC
"""

# --- Pobranie danych ---
conn = pymysql.connect(
    host=DB_HOST,
    user=DB_USER,
    password=DB_PASS,
    database=DB_NAME,
    charset="utf8mb4",
)

try:
    with conn.cursor() as cur:
        cur.execute(SQL)
        rows = cur.fetchall()
finally:
    conn.close()

# --- Zapis CSV ---
with open(output_file, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["Data", "waga"])
    for data_val, waga_val in rows:
        if isinstance(data_val, date):
            data_val = data_val.isoformat()
        writer.writerow([data_val, waga_val])

print(f"Zapisano {len(rows)} wierszy do: {output_file}")
