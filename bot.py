import os
import requests
from datetime import datetime, timedelta

# Konfiguration
AREA = "DK1"  # DK1 (Vestdanmark) eller DK2 (Østdanmark)
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")
URL = f"https://elpriser.org/api/forecast?area={AREA}&mode=inkl_alt"

def get_cheapest_night_window(prices, target_date_str, hours_needed=3):
    """Finder den billigste sammenhængende periode på 'hours_needed' timer om natten (22:00 - 06:00)."""
    # Filtrer timer mellem kl. 22 på target_date og kl. 06 næste morgen
    target_dt = datetime.strptime(target_date_str, "%Y-%m-%d")
    start_window = target_dt.replace(hour=22)
    end_window = (target_dt + timedelta(days=1)).replace(hour=6)

    night_prices = []
    for p in prices:
        # Tilpas nøglerne hvis API'ets JSON-struktur bruger fx 'time_start' eller 'hour'
        ts_str = p.get("time_start") or p.get("timestamp") or p.get("date")
        if not ts_str:
            continue
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).replace(tzinfo=None)
        if start_window <= dt < end_window:
            price = p.get("total") or p.get("price") or p.get("dkk")
            night_prices.append((dt, price, p.get("type", "forecast")))

    if len(night_prices) < hours_needed:
        return None

    # Find billigste sammenhængende vindue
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
        "is_actual": best_type == "actual"
    }

def main():
    # VIGTIGT: elpriser.org blokerer standard Python-urllib, så sæt en User-Agent
    headers = {"User-Agent": "EnyaqChargeBot/1.0"}
    resp = requests.get(URL, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    # Hent listen af priser (afhængigt af om API'et returnerer en liste eller et dict med 'hours'/'prices')
    prices = data if isinstance(data, list) else data.get("hours", data.get("prices", []))

    today = datetime.now()
    results = []
    for offset in range(3):  # I nat, i morgen nat, overmorgen nat
        d_str = (today + timedelta(days=offset)).strftime("%Y-%m-%d")
        res = get_cheapest_night_window(prices, d_str, hours_needed=3)
        if res:
            results.append(res)

    if not results:
        print("Kunne ikke finde natteslots.")
        return

    # Find den billigste nat ud af de 3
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
        requests.post(WEBHOOK_URL, json={"content": message}, timeout=10)
    else:
        print(message)

if __name__ == "__main__":
    main()
