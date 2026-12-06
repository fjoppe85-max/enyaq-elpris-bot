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
        "start_hour": best_start.strftime("%H:%M"),
        "avg_price": round(best_avg, 2),
        "is_actual": best_is_actual,
    }


def price_dot(price, min_p, max_p):
    """Giver grøn, gul eller rød prik ud fra dagens prisniveau."""
    if max_p == min_p:
        return "🟡"
    ratio = (price - min_p) / (max_p - min_p)
    if ratio <= 0.33:
        return "🟢"
    if ratio <= 0.66:
        return "🟡"
    return "🔴"


def build_day_embed(date_str, day_info):
    """Bygger et Discord-kort med alle 24 timer for én dag."""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    weekday = WEEKDAYS_DA[dt.weekday()]
    date_display = dt.strftime("%d-%m-%Y")
    tag = "✅ Kendt pris" if day_info["type"] == "actual" else "🔮 Prognose"

    hours = day_info["hours"]
    vals = list(hours.values())
    min_p, max_p = min(vals), max(vals)
    avg_p = sum(vals) / len(vals)

    rows = []
    for h in range(12):
        left = f"{h:02d}: {hours[h]:5.2f} {price_dot(hours[h], min_p, max_p)}" if h in hours else f"{h:02d}:   -    "
        h2 = h + 12
        right = f"{h2:02d}: {hours[h2]:5.2f} {price_dot(hours[h2], min_p, max_p)}" if h2 in hours else f"{h2:02d}:   -    "
        rows.append(f"{left}  |  {right}")

    description = (
        f"**Min:** {min_p:.2f} kr.  •  **Gns:** {avg_p:.2f} kr.  •  **Max:** {max_p:.2f} kr.\n"
        f"```\n" + "\n".join(rows) + "\n```"
    )

    return {
        "title": f"{weekday} | {date_display} ({tag})",
        "description": description,
        "color": 0x2ECC71 if day_info["type"] == "actual" else 0x5865F2,
    }


def main():
    headers = {"User-Agent": "EnyaqChargeBot/1.0"}
    resp = requests.get(URL, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    parsed_prices, days_by_date = parse_days(data)
    today = datetime.now(ZoneInfo("Europe/Copenhagen")).replace(tzinfo=None)

    # 1. Beregn billigste 3 nattetimer for de næste 5 nætter
    results = []
    for offset in range(5):
        d_str = (today + timedelta(days=offset)).strftime("%Y-%m-%d")
        res = get_cheapest_night_window(parsed_prices, d_str, hours_needed=3)
        if res:
            results.append(res)

    if not results:
        print("Ingen natteslots fundet.")
        return

    cheapest = min(results, key=lambda x: x["avg_price"])
    summary_lines = []
    for r in results:
        tag = "✅ Kendt pris" if r["is_actual"] else "🔮 Prognose"
        star = " ⭐ **BILLIGST**" if r["night_id"] == cheapest["night_id"] else ""
        summary_lines.append(
            f"• **{r['weekday']}** | {r['date_display']} | kl. {r['start_hour']} | "
            f"**{r['avg_price']:.2f} kr./kWh** ({tag}){star}"
        )

    if cheapest["night_id"] == results[0]["night_id"]:
        summary_lines.append("\n👉 **Anbefaling:** Sæt laderen i til i nat!")
    else:
        diff = results[0]["avg_price"] - cheapest["avg_price"]
        summary_lines.append(
            f"\n👉 **Anbefaling:** Vent! Du sparer ca. **{diff:.2f} kr./kWh** "
            f"ved at vente til {cheapest['weekday'].lower()} d. {cheapest['date_display']} kl. {cheapest['start_hour']}."
        )

    embeds = [
        {
            "title": "⚡ Enyaq Lade-prognose (billigste 3 timer om natten – næste 5 dage)",
            "description": "\n".join(summary_lines),
            "color": 0xF1C40F,
        }
    ]

    # 2. Tilføj time-for-time kort for de næste 5 dage
    for offset in range(5):
        d_str = (today + timedelta(days=offset)).strftime("%Y-%m-%d")
        if d_str in days_by_date:
            embeds.append(build_day_embed(d_str, days_by_date[d_str]))

    if WEBHOOK_URL:
        r = requests.post(WEBHOOK_URL, json={"embeds": embeds}, timeout=10)
        print(f"Sendt til Discord (HTTP {r.status_code})")
        r.raise_for_status()
    else:
        print("ADVARSEL: DISCORD_WEBHOOK_URL mangler.")


if __name__ == "__main__":
    main()
