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
        "weekday": WEEKDAYS_DA[best_start.weekday()],
        "date_display": best_start.strftime("%d-%m-%Y"),
        "start_hour": best_start.strftime("%H:%M"),
        "avg_price": round(best_avg, 2),
        "is_actual": best_is_actual,
    }


def main():
    headers = {"User-Agent": "EnyaqChargeBot/1.0"}
    resp = requests.get(URL, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    parsed_prices = parse_days(data)

    # Brug dansk tid, så datoerne altid passer
    today = datetime.now(ZoneInfo("Europe/Copenhagen")).replace(tzinfo=None)
    results = []
    for offset in range(5):  # De næste 5 nætter
        d_str = (today + timedelta(days=offset)).strftime("%Y-%m-%d")
        res = get_cheapest_night_window(parsed_prices, d_str, hours_needed=3)
        if res:
            results.append(res)

    if not results:
        print("Ingen natteslots fundet.")
        return

    cheapest = min(results, key=lambda x: x["avg_price"])

    lines = ["⚡ **Enyaq Lade-prognose (billigste 3 timer om natten – næste 5 dage)**\n"]
    for r in results:
        tag = "✅ Kendt pris" if r["is_actual"] else "🔮 Prognose"
        star = " ⭐ **BILLIGST**" if r["night_id"] == cheapest["night_id"] else ""
        lines.append(
            f"• **{r['weekday']}** | {r['date_display']} | kl. {r['start_hour']} | "
            f"**{r['avg_price']:.2f} kr./kWh** ({tag}){star}"
        )

    if cheapest["night_id"] == results[0]["night_id"]:
        lines.append("\n👉 **Anbefaling:** Sæt laderen i til i nat!")
    else:
        diff = results[0]["avg_price"] - cheapest["avg_price"]
        lines.append(
            f"\n👉 **Anbefaling:** Vent! Du sparer ca. **{diff:.2f} kr./kWh** "
            f"ved at vente til {cheapest['weekday'].lower()} d. {cheapest['date_display']} kl. {cheapest['start_hour']}."
        )

    message = "\n".join(lines)

    if WEBHOOK_URL:
        r = requests.post(WEBHOOK_URL, json={"content": message}, timeout=10)
        print(f"Sendt til Discord (HTTP {r.status_code})")
        r.raise_for_status()
    else:
        print("ADVARSEL: DISCORD_WEBHOOK_URL mangler. Besked:\n" + message)


if __name__ == "__main__":
    main()
