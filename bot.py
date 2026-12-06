import os
import requests
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

AREA = "DK1"  # DK1 (Vestdanmark) eller DK2 (Østdanmark)
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")
URL = f"https://elpriser.org/api/forecast?area={AREA}&mode=inkl_alt"

WEEKDAYS_DA = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"]


def parse_days(data):
    """Flader 'days'-strukturen ud til en liste af (datetime, pris, type)."""
    parsed = []
    for day in data.get("days", []):
        date_str = day.get("date")
        day_type = day.get("type", "forecast")
        if not date_str:
            continue
        base_dt = datetime.strptime(date_str, "%Y-%m-%d")
        for item in day.get("prices", []):
            hour = item.get("hour")
            price = item.get("price")
            if hour is not None and price is not None:
                dt = base_dt.replace(hour=int(hour))
                parsed.append((dt, float(price), day_type))
    return parsed


def get_cheapest_night_window(parsed_prices, target_date_str, hours_needed=3):
    """Finder de billigste sammenhængende timer mellem kl. 22:00 og 06:00."""
    target_dt = datetime.strptime(target_date_str, "%Y-%m-%d")
    start_window = target_dt.replace(hour=22)
    end_window = (target_dt + timedelta(days=1)).replace(hour=6)

    night_prices = [p for p in parsed_prices if start_window <= p[0] < end_window]
    night_prices.sort(key=lambda x: x[0])

    if len(night_prices) < hours_needed:
        return None

    best_avg = float("inf")
    best_start = None
    best_is_actual = False

    for i in range(len(night_prices) - hours_needed + 1):
        window = night_prices[i : i + hours_needed]
        avg_price = sum(x[1] for x in window) / hours_needed
        if avg_price < best_avg:
            best_avg = avg_price
            best_start = window[0][0]
            best_is_actual = all(x[2] == "actual" for x in window)

    return {
        "night_id": target_date_str,
        "weekday": WEEKDAYS_DA[target_dt.weekday()],
        "date_display": target_dt.strftime("%d-%m-%Y"),
        "start_hour": best_start.strftime("%H:%
