import os
import json
import requests
from datetime import datetime, timedelta

AREA = "DK1"  # DK1 (Vestdanmark) eller DK2 (Østdanmark)
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")
URL = f"https://elpriser.org/api/forecast?area={AREA}&mode=inkl_alt"

TIME_KEYS = ("time_start", "start", "timestamp", "time", "datetime", "date", "hour", "ts")
PRICE_KEYS = ("total", "total_dkk", "price_dkk", "price", "dkk", "value", "kr", "spot")


def extract_items(data):
    """Finder listen med timepriser i JSON-svaret."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("hours", "prices", "forecast", "data", "items", "series", "points"):
            val = data.get(key)
            if isinstance(val, list) and val:
                return val
        # Fallback: find første liste af dicts i objektet
        for val in data.values():
            if isinstance(val, list) and val and isinstance(val[0], dict):
                return val
    return []


def parse_item(item):
    """Udtrækker (datetime, pris, type) fra et enkelt time-objekt."""
    ts_val = next((item.get(k) for k in TIME_KEYS if item.get(k) is not None), None)
    price_val = next((item.get(k) for k in PRICE_KEYS if item.get(k) is not None), None)

    if ts_val is None or price_val is None:
        return None

    # Håndter både ISO-strenge og Unix-timestamps
    if isinstance(ts_val, (int, float)):
        dt = datetime.fromtimestamp(ts_val / 1000 if ts_val > 1e12 else ts_val)
    else:
        dt = datetime.fromisoformat(str(ts_val).replace("Z", "+00:00")).replace(tzinfo=None)

    item_type = item.get("type") or item.get("source") or ("actual" if item.get("is_actual") else "forecast")
    return dt, float(price_val), str(item_type)


def get_cheapest_night_window(parsed_prices, target_date_str, hours_needed=3):
    target_dt = datetime.strptime(target_date_str, "%Y-%m-%d")
    start_window = target_dt.replace(hour=22)
    end_window = (target_dt + timedelta(days=1)).replace(hour=6)

    night_prices = [p for p in parsed_prices if start_window <= p[0] < end_window]
    night_prices.sort(key=lambda x: x[0])

    if len(night_prices) < hours_needed:
        return None

    best_avg = float("inf")
    best_start = None
    best_type = "forecast"

    for i in range(len(night_prices) - hours_needed + 1):
        window = night_prices[i : i + hours_needed]
        avg_price = sum(x[1] for x in window) / hours_needed
        if avg_price < best_avg:
            best_avg = avg_price
            best_start = window[0][0]
            best_type = window[0][2]

    return {
        "date": target_date_str,
        "start_hour": best_start.strftime("%H:%M"),
        "avg_price": round(best_avg, 2),
        "is_actual": best_type.lower() in ("actual", "spot", "official", "true"),
    }


def main():
    headers = {"User-Agent": "EnyaqChargeBot/1.0"}
    resp = requests.get(URL, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    raw_items = extract_items(data)
    parsed_prices = [p for item in raw_items if isinstance(item, dict) and (p := parse_item(item))]

    today = datetime.now()
    results = []
    for offset in range(3):
        d_str = (today + timedelta(days=offset)).strftime("%Y-%m-%d")
        res = get_cheapest_night_window(parsed_prices, d_str, hours_needed=3)
        if res:
            results.append(res)

    if not results:
        print("Kunne stadig ikke finde natteslots.")
        print("Antal rå elementer fundet:", len(raw_items))
        print("Antal parsede priser:", len(parsed_prices))
        print("Start af JSON-svar:", json.dumps(data, ensure_ascii=False)[:600])
        return

    cheapest = min(results, key=lambda x: x["avg_price"])

    lines = ["⚡ **Enyaq Lade-prognose (billigste 3 timer om natten)**\n"]
    for i, r in enumerate(results):
        day_label = ["I nat", "I morgen nat", "Overmorgen nat"][i]
        tag = "✅ Kendt pris" if r["is_actual"] else "🔮 Prognose"
        star = " ⭐ **BILLIGST**" if r["date"] == cheapest["date"] else ""
        lines.append(f"• **{day_label}** ({r['date']} kl. {r['start_hour']}): **{r['avg_price']:.2f} kr./kWh** ({tag}){star}")

    if cheapest["date"] == results[0]["date"]:
        lines.append("\n👉 **Anbefaling:** Sæt laderen i til i nat!")
    else:
        diff = results[0]["avg_price"] - cheapest["avg_price"]
        lines.append(f"\n👉 **Anbefaling:** Vent! Du sparer ca. **{diff:.2f} kr./kWh** ved at vente til {cheapest['date']}.")

    message = "\n".join(lines)

    if WEBHOOK_URL:
        r = requests.post(WEBHOOK_URL, json={"content": message}, timeout=10)
        print(f"Sendt til Discord (HTTP {r.status_code})")
        r.raise_for_status()
    else:
        print("ADVARSEL: DISCORD_WEBHOOK_URL mangler. Besked:\n" + message)


if __name__ == "__main__":
    main()
