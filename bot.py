import os
import requests
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

AREA = "DK1"  # DK1 (Vestdanmark) eller DK2 (Østdanmark)
EXTRA_TARIFF = 0.07  # Evt. tillæg/nattarif i kr./kWh for at matche din app (sæt til 0.0 for ren API-pris)
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")
URL = f"https://elpriser.org/api/forecast?area={AREA}&mode=inkl_alt"

WEEKDAYS_DA = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"]


def parse_days(data):
    """Returnerer både en flad liste til natte-beregning og et opslag pr. dato."""
    parsed = []
    days_by_date = {}
    for day in data.get("days", []):
        date_str = day.get("date")
        day_type = day.get("type", "forecast")
        if not date_str:
            continue
        base_dt = datetime.strptime(date_str, "%Y-%m-%d")
        hour_map = {}
        for item in day.get("prices", []):
            hour = item.get("hour")
            price = item.get("price")
            if hour is not None and price is not None:
                h = int(hour)
                p = float(price) + EXTRA_TARIFF
                dt = base_dt.replace(hour=h)
                parsed.append((dt, p, day_type))
                hour_map[h] = p
        if hour_map:
            days_by_date[date_str] = {"type": day_type, "hours": hour_map}
    return parsed, days_by_date


def get_cheapest_night_window(parsed_prices, target_date_str, hours_needed=3):
    """Finder de billigste sammenhængende timer mellem kl. 22:00 og 06:00."""
    target_dt = datetime.strptime(target_date_str, "%Y-%m-%d")
    start_window = target_dt.replace(hour=22)
    end_window = (target_dt + timedelta(days=1)).replace(hour=6)

    night_prices = [p for p in parsed_prices if start_window <= p[0]
