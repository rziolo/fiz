#!/usr/bin/env python3
"""
Czyta waga_rok.csv (Data,waga), grupuje pomiary według tygodnia ISO 8601
i zapisuje średnie tygodniowe do
/var/www/html/flask/zdrowie/etl/csv/waga_tydzien.csv

Format wyjścia: Rok,Tydzien,Poniedziałek,Niedziela,Waga_srednia
Kolejność:      Tydzien DESC (najpierw najnowsze tygodnie)
"""
import csv
import sys
from pathlib import Path
from datetime import date, datetime, timedelta
from collections import defaultdict

# --- Ścieżki ---
BASE_DIR = Path("/var/www/html/flask/zdrowie/etl")

# Wejście: najpierw python/, potem csv/ (fallback)
INPUT_CANDIDATES = [
    BASE_DIR / "python" / "waga_rok.csv",
    BASE_DIR / "csv" / "waga_rok.csv",
]
INPUT_FILE = next((p for p in INPUT_CANDIDATES if p.exists()), None)
if INPUT_FILE is None:
    print("BŁĄD: nie znaleziono pliku wejściowego waga_rok.csv w:")
    for p in INPUT_CANDIDATES:
        print(f"  - {p}")
    sys.exit(1)

# Wyjście: zawsze do folderu csv/
OUTPUT_DIR = BASE_DIR / "csv"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_FILE = OUTPUT_DIR / "waga_tydzien.csv"

# --- Wczytanie danych i grupowanie po (rok ISO, tydzień ISO) ---
weekly = defaultdict(list)   # (iso_year, iso_week) -> [waga, waga, ...]

with open(INPUT_FILE, "r", encoding="utf-8", newline="") as f:
    reader = csv.DictReader(f)
    # normalizacja nazw kolumn (usuwa ewentualne spacje/BOM)
    reader.fieldnames = [h.strip().lstrip("\ufeff") for h in (reader.fieldnames or [])]

    for row in reader:
        data_str = (row.get("Data") or "").strip()
        waga_str = (row.get("waga") or "").strip()
        if not data_str or not waga_str:
            continue
        try:
            d = datetime.strptime(data_str, "%Y-%m-%d").date()
            waga = float(waga_str)
        except ValueError:
            continue

        iso_year, iso_week, _ = d.isocalendar()
        weekly[(iso_year, iso_week)].append(waga)

# --- Budowa wierszy wyjściowych ---
def monday_of_iso_week(iso_year: int, iso_week: int) -> date:
    """Zwraca poniedziałek danego tygodnia ISO 8601."""
    jan4 = date(iso_year, 1, 4)
    week1_monday = jan4 - timedelta(days=jan4.isocalendar()[2] - 1)
    return week1_monday + timedelta(weeks=iso_week - 1)

rows = []
for (iso_year, iso_week), values in weekly.items():
    avg = sum(values) / len(values)
    monday = monday_of_iso_week(iso_year, iso_week)
    sunday = monday + timedelta(days=6)
    rows.append({
        "Rok": iso_year,
        "Tydzien": iso_week,
        "Poniedziałek": monday.isoformat(),
        "Niedziela": sunday.isoformat(),
        "Waga_srednia": f"{avg:.1f}",
    })

# --- Sortowanie: Tydzien ASC (od tygodnia 1 do ostatniego) ---
rows.sort(key=lambda r: (r["Rok"], r["Tydzien"]))

# --- Zapis ---
with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=["Rok", "Tydzien", "Poniedziałek", "Niedziela", "Waga_srednia"],
    )
    writer.writeheader()
    for r in rows:
        writer.writerow(r)

print(f"Zapisano {len(rows)} tygodni do: {OUTPUT_FILE}")
