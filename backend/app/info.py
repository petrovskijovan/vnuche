"""Public information from the internet: weather and news headlines.

Privacy: these calls send only a city name or a news topic to outside services. They never carry
health data, the senior's name or anything else from the database. Results are cached for a few
minutes so repeated questions are instant and outside services are not hammered.

- Weather: Open-Meteo (https://open-meteo.com), free, no key.
- News: RSS feeds of Macedonian outlets (MIA, Makfax, Meta.mk), merged and de-duplicated;
  topic questions fall back to Telma's search feed.
"""

import html
import re
import time
import xml.etree.ElementTree as ET
from datetime import date

import httpx

TIMEOUT = 6.0
CACHE_SECONDS = 600
DEFAULT_CITY = "Скопје"
UA = "Vnuche/0.1 (voice assistant for seniors)"

_cache: dict[tuple, tuple[float, object]] = {}
_http = httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True)

# WMO weather codes -> plain Macedonian.
_WEATHER = {
    0: "ведро", 1: "претежно ведро", 2: "делумно облачно", 3: "облачно",
    45: "магла", 48: "магла со мраз",
    51: "слабо росење", 53: "росење", 55: "силно росење", 56: "ледено росење", 57: "ледено росење",
    61: "слаб дожд", 63: "дожд", 65: "силен дожд", 66: "леден дожд", 67: "леден дожд",
    71: "слаб снег", 73: "снег", 75: "силен снег", 77: "снежни зрна",
    80: "слаби порои", 81: "порои", 82: "силни порои",
    85: "снежни врнежи", 86: "силни снежни врнежи",
    95: "грмотевици", 96: "грмотевици со град", 99: "силни грмотевици со град",
}
_MK_DAYS = ["понеделник", "вторник", "среда", "четврток", "петок", "сабота", "недела"]


def _cached(key: tuple, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = fn()
    _cache[key] = (time.time(), value)
    return value


def _geocode(city: str) -> dict | None:
    r = _http.get("https://geocoding-api.open-meteo.com/v1/search",
                  params={"name": city, "count": 5, "language": "mk", "format": "json"})
    r.raise_for_status()
    results = r.json().get("results") or []
    # Prefer places in North Macedonia: seniors ask about their own town.
    results.sort(key=lambda x: x.get("country_code") != "MK")
    return results[0] if results else None


def weather(city: str | None, day: str | None) -> dict:
    """Forecast for `city` (default: the senior's town). `day`: today, tomorrow or week."""
    city = (city or "").strip() or DEFAULT_CITY
    day = day if day in ("today", "tomorrow", "week") else "today"
    try:
        return _cached(("weather", city.lower(), day, date.today()), lambda: _weather(city, day))
    except Exception as e:
        return {"error": "weather_unavailable", "detail": type(e).__name__}


def _weather(city: str, day: str) -> dict:
    place = _geocode(city)
    if not place:
        return {"error": "city_not_found", "city": city}
    r = _http.get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
        "current": "temperature_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": 7,
    })
    r.raise_for_status()
    d = r.json()
    daily = d["daily"]

    def day_entry(i: int) -> dict:
        dt = date.fromisoformat(daily["time"][i])
        return {
            "date": dt.isoformat(), "weekday": _MK_DAYS[dt.weekday()],
            "description": _WEATHER.get(daily["weather_code"][i], "променливо"),
            "max_c": round(daily["temperature_2m_max"][i]), "min_c": round(daily["temperature_2m_min"][i]),
            "rain_chance_percent": daily["precipitation_probability_max"][i],
        }

    out: dict = {"city": place.get("name", city), "unit": "°C"}
    if day == "today":
        cur = d["current"]
        out["now"] = {"temperature_c": round(cur["temperature_2m"]),
                      "description": _WEATHER.get(cur["weather_code"], "променливо"),
                      "wind_kmh": round(cur["wind_speed_10m"])}
        out["today"] = day_entry(0)
    elif day == "tomorrow":
        out["tomorrow"] = day_entry(1)
    else:
        out["days"] = [day_entry(i) for i in range(len(daily["time"]))]
    return out


def news(topic: str | None) -> dict:
    """Latest Macedonian headlines, optionally about `topic`."""
    topic = (topic or "").strip()
    try:
        return _cached(("news", topic.lower(), int(time.time() // CACHE_SECONDS)), lambda: _news(topic))
    except Exception as e:
        return {"error": "news_unavailable", "detail": type(e).__name__}


NEWS_FEEDS = {  # Macedonian sources; MIA (the national news agency) first
    "МИА": "https://mia.mk/feed",
    "Макфакс": "https://www.makfax.com.mk/feed/",
    "Мета": "https://meta.mk/feed/",
}


# Topic search: Telma's WordPress search feed (the other outlets do not expose one).
SEARCH_FEED = ("Телма", "https://telma.com.mk/")


def _feed(source: str, url: str, params: dict | None = None) -> list[dict]:
    try:
        r = _http.get(url, params=params)
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except Exception:
        return []  # one broken feed must not hide the others
    out = []
    for it in root.iter("item"):
        title = re.sub(r"\s+", " ", html.unescape(it.findtext("title") or "")).strip()
        if title:
            cats = " ".join((c.text or "") for c in it.findall("category")).lower()
            out.append({"title": title, "source": source, "_match": f"{title.lower()} {cats}"})
    return out


def _stems(topic: str) -> list[str]:
    # Crude Macedonian stemming: match on the first 5 letters of each word ("пензии" ~ "пензионери").
    return [w[:5] for w in re.findall(r"\w+", topic.lower()) if len(w) >= 3]


def _news(topic: str) -> dict:
    stems = _stems(topic)
    seen, items = set(), []
    feeds = [_feed(src, url) for src, url in NEWS_FEEDS.items()]
    # Interleave the sources so one outlet does not dominate.
    for row in zip(*[f + [None] * (max(map(len, feeds), default=0) - len(f)) for f in feeds]):
        for item in row:
            if not item:
                continue
            key = item["title"].lower()[:60]
            if key in seen:
                continue
            if stems and not any(st in item["_match"] for st in stems):
                continue
            seen.add(key)
            items.append({"title": item["title"], "source": item["source"]})
    if topic and len(items) < 3:
        src, url = SEARCH_FEED
        for item in _feed(src, url, {"s": topic, "feed": "rss2"}):
            key = item["title"].lower()[:60]
            if key not in seen:
                seen.add(key)
                items.append({"title": item["title"], "source": item["source"]})
    if not items:
        return {"error": "no_news", "topic": topic or None}
    return {"topic": topic or None, "date": date.today().isoformat(), "headlines": items[:6]}
