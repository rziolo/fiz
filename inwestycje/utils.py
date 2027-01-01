import os
import csv
import mysql.connector
from datetime import datetime, date, timedelta

# --- Konfiguracja Ścieżek ---
BASE_PATH = "/var/www/html/flask/inwestycje/"
CSV_PATH = os.path.join(BASE_PATH, "etl/csv/")
BASH_PATH = os.path.join(BASE_PATH, "etl/bash/")

SCRIPTS = {
    'etl_import': os.path.join(BASH_PATH, "run_import_nc_zagr_stooq.sh"),
    'etl_load': os.path.join(BASH_PATH, "run_laduj.sh"),
    'gpw_check': os.path.join(BASH_PATH, "run_gpw_archiwum.sh"),
    'etl_gpw': os.path.join(BASH_PATH, "run_import_gpw.sh")
}

def get_db_connection():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST'),
        user=os.getenv('DB_USER'),
        password=os.getenv('DB_PASS'),
        database=os.getenv('DB_NAME')
    )

def _easter_sunday(year: int) -> date:
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)

def is_polish_holiday(d: date) -> bool:
    fixed = {
        (1, 1),   # Nowy Rok
        (1, 6),   # Trzech Króli
        (5, 1),   # Święto Pracy
        (5, 3),   # Święto Konstytucji 3 Maja
        (8, 15),  # Wniebowzięcie NMP
        (11, 1),  # Wszystkich Świętych
        (11, 11), # Święto Niepodległości
        (12, 24), # Wigilia
        (12, 25), # Boże Narodzenie (pierwszy dzień)
        (12, 26), # Boże Narodzenie (drugi dzień)
    }
    if (d.month, d.day) in fixed:
        return True
    easter = _easter_sunday(d.year)
    movable = {
        easter,                      # Wielkanoc
        easter + timedelta(days=1),  # Poniedziałek Wielkanocny
        easter + timedelta(days=49), # Zielone Świątki
        easter + timedelta(days=60), # Boże Ciało
    }
    return d in movable

def read_csv_row(filepath, row_idx):
    try:
        if not os.path.exists(filepath):
            return None
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = list(csv.reader(f))
            if len(reader) > row_idx:
                return reader[row_idx]
    except Exception as e:
        print(f"Błąd odczytu {filepath}: {e}")
    return None

def get_stats():
    stats = {}
    now_date = datetime.now().date()
    stats['today'] = now_date.strftime('%Y-%m-%d')
    stats['is_pl_holiday'] = is_polish_holiday(now_date)
    stats.setdefault('stop_loss_wartosc', 0)
    stats.setdefault('stop_loss_spolek', 0)

    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        # 1. Ostatnia data sesji w bazie
        cursor.execute("SELECT MAX(data) as d FROM dane")
        last_date = cursor.fetchone()['d']
        stats['data_dane'] = str(last_date) if last_date else "Brak"

        # 2. Ilość spółek (aktywne)
        cursor.execute("SELECT COUNT(DISTINCT ticker_nm) as c FROM obroty WHERE sprzedaz_data IS NULL")
        stats['ticker_ilosc'] = cursor.fetchone()['c']

        # 3. WARTOŚĆ (Aktualna wycena portfela)
        query_wartosc = """
            SELECT SUM(latest_prices.close * o.zakup_ilosc) as wycena
            FROM obroty o
            JOIN (
                SELECT d.ticker, d.close
                FROM dane d
                WHERE d.id_dane IN (SELECT MAX(id_dane) FROM dane GROUP BY ticker)
            ) as latest_prices ON o.ticker_nm = latest_prices.ticker
            WHERE o.sprzedaz_data IS NULL
        """
        cursor.execute(query_wartosc)
        stats['dane_dzienne_wartosc'] = cursor.fetchone()['wycena'] or 0

        # 4. WKŁAD
        cursor.execute("SELECT SUM(COALESCE(sprzedaz_cena, 0) - zakup_cena) as wklad FROM obroty")
        stats['dane_dzienne_wklad'] = cursor.fetchone()['wklad'] or 0

        # 5. WYNIK BIEŻĄCEGO MIESIĄCA
        cursor.execute("""
            SELECT SUM(sprzedaz_cena - zakup_cena) as zysk_m
            FROM obroty
            WHERE sprzedaz_data IS NOT NULL
              AND YEAR(sprzedaz_data) = YEAR(CURRENT_DATE())
              AND MONTH(sprzedaz_data) = MONTH(CURRENT_DATE())
        """)
        res_m = cursor.fetchone()
        stats['wynik_ten_miesiac'] = res_m['zysk_m'] or 0

        # 5b. WYNIK BIEŻĄCEGO ROKU (ticker_nm != 'dywidenda')
        cursor.execute("""
            SELECT SUM(sprzedaz_cena - zakup_cena) as zysk_r
            FROM obroty
            WHERE sprzedaz_data IS NOT NULL
              AND YEAR(sprzedaz_data) = YEAR(CURRENT_DATE())
              AND ticker_nm != 'dywidenda'
        """)
        res_r = cursor.fetchone()
        stats['wynik_ten_rok'] = res_r['zysk_r'] or 0

        # 5c. DYWIDENDY BIEŻĄCEGO ROKU (ticker_nm == 'dywidenda')
        cursor.execute("""
            SELECT SUM(sprzedaz_cena - zakup_cena) as dyw_r
            FROM obroty
            WHERE sprzedaz_data IS NOT NULL
              AND YEAR(sprzedaz_data) = YEAR(CURRENT_DATE())
              AND ticker_nm = 'dywidenda'
        """)
        res_dyw = cursor.fetchone()
        stats['wynik_dywidendy_rok'] = res_dyw['dyw_r'] or 0

        # 5d. STOP LOSS (aktywne pozycje)
        cursor.execute("""
            SELECT
                COALESCE(SUM(CASE WHEN stop_loss IS NOT NULL THEN zakup_ilosc * stop_loss ELSE 0 END), 0) as sl_wartosc,
                COUNT(CASE WHEN stop_loss IS NOT NULL THEN 1 END) as sl_spolek
            FROM obroty
            WHERE sprzedaz_data IS NULL
        """)
        res_sl = cursor.fetchone()
        stats['stop_loss_wartosc'] = res_sl['sl_wartosc'] or 0
        stats['stop_loss_spolek'] = res_sl['sl_spolek'] or 0

        # 6. Ostatnia data w dane_dzienne
        cursor.execute("SELECT MAX(data) as d FROM dane_dzienne")
        res_dd = cursor.fetchone()
        stats['data_dane_dzienne'] = str(res_dd['d']) if res_dd['d'] else "Brak"

        # 7. Wyliczanie HL i NL (250 sesji wstecz)
        cursor.execute("SELECT DISTINCT data FROM dane ORDER BY data DESC LIMIT 1 OFFSET 250")
        offset_row = cursor.fetchone()

        if offset_row and last_date:
            past_date = offset_row['data']
            query_hlnl = """
                SELECT
                    SUM(CASE WHEN d_now.close > d_past.close THEN 1 ELSE 0 END) as hl,
                    SUM(CASE WHEN d_now.close < d_past.close THEN 1 ELSE 0 END) as nl
                FROM (
                    SELECT ticker, close FROM dane
                    WHERE data = %s AND id_dane IN (SELECT MAX(id_dane) FROM dane WHERE data = %s GROUP BY ticker)
                ) d_now
                JOIN (
                    SELECT ticker, close FROM dane
                    WHERE data = %s AND id_dane IN (SELECT MAX(id_dane) FROM dane WHERE data = %s GROUP BY ticker)
                ) d_past ON d_now.ticker = d_past.ticker
            """
            cursor.execute(query_hlnl, (last_date, last_date, past_date, past_date))
            res_hlnl = cursor.fetchone()
            stats['hl'] = res_hlnl['hl'] or 0
            stats['nl'] = res_hlnl['nl'] or 0
        else:
            stats['hl'], stats['nl'] = 0, 0

        db.close()
    except Exception as e:
        print(f"Błąd bazy danych: {e}")
        stats.update({'hl': 0, 'nl': 0, 'data_dane_dzienne': 'Błąd'})

    # --- Dane z plików CSV ---
    row_stooq = read_csv_row(os.path.join(CSV_PATH, 'import_stooq.csv'), 1)
    def get_val(row, idx, default=0):
        return row[idx] if row and len(row) > idx else default

    if row_stooq:
        stats['csv_stat_data'] = get_val(row_stooq, 0, "Brak")
        stats['csv_stat_h_ilosc'] = get_val(row_stooq, 1, 0)
        stats['csv_stat_h_vol'] = get_val(row_stooq, 2, 0)
        stats['csv_stat_l_ilosc'] = get_val(row_stooq, 3, 0)
        stats['csv_stat_l_vol'] = get_val(row_stooq, 4, 0)
        stats['csv_stat_turnover'] = get_val(row_stooq, 5, 0)

    row_gpw = read_csv_row(os.path.join(CSV_PATH, 'import_gpw.csv'), 1)
    stats['data_import_gpw'] = row_gpw[0] if row_gpw else "Brak"
    row_nc = read_csv_row(os.path.join(CSV_PATH, 'import_gpw_nc.csv'), 0)
    stats['csv_nc_data'] = row_nc[0] if row_nc else "Brak"
    row_zagr = read_csv_row(os.path.join(CSV_PATH, 'import_zagr.csv'), 0)
    stats['csv_zagr_data'] = row_zagr[0] if row_zagr else "Brak"

    try:
        with open(os.path.join(CSV_PATH, 'gpw_nowe.csv'), 'r') as f:
            stats['gpw_nowe'] = f.read().strip() or 'brak'
        path_arch = os.path.join(CSV_PATH, 'gpw_archiwum.csv')
        if os.path.exists(path_arch):
            with open(path_arch, 'r') as f:
                content = f.read().strip().lower()
                stats['gpw_archiwum_status'] = "OK" if content == "ok" else "BRAK"
                stats['gpw_archiwum_ok'] = (content == "ok")
    except:
        stats['gpw_nowe'] = 'brak'

    return stats
