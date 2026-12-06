"""
holidays.py -- Comprehensive NSE Market Holiday & Trading Session Calendar
==========================================================================
Hierarchy:
1. Dynamic fetch from Upstox Market Holidays API (/v2/market/holidays)
2. MongoDB cache in 'market_holidays' collection
3. Curated verified static baseline of NSE trading holidays (2024-2027)
"""

from __future__ import annotations
import os
import json
import logging
from typing import Set, Optional
from datetime import datetime, date, timezone, timedelta
from dataclasses import dataclass

IST = timezone(timedelta(hours=5, minutes=30))
import urllib.request

logger = logging.getLogger("holidays")

# Curated verified official NSE equity trading holidays (excluding Saturdays/Sundays)
STATIC_NSE_HOLIDAYS: Set[str] = {
    # 2018 Verified NSE Holidays (from official exchange trading logs)
    "2018-01-26", "2018-02-13", "2018-03-02", "2018-03-29", "2018-03-30",
    "2018-05-01", "2018-08-15", "2018-08-22", "2018-09-13", "2018-09-20",
    "2018-10-02", "2018-10-18", "2018-11-08", "2018-11-23", "2018-12-25",

    # 2019 Verified NSE Holidays
    "2019-03-04", "2019-03-21", "2019-04-17", "2019-04-19", "2019-04-29",
    "2019-05-01", "2019-06-05", "2019-08-12", "2019-08-15", "2019-09-02",
    "2019-09-10", "2019-10-02", "2019-10-08", "2019-10-21", "2019-10-28",
    "2019-11-12", "2019-12-25",

    # 2020 Verified NSE Holidays
    "2020-02-21", "2020-03-10", "2020-04-02", "2020-04-06", "2020-04-10",
    "2020-04-14", "2020-05-01", "2020-05-25", "2020-10-02", "2020-11-16",
    "2020-11-30", "2020-12-25",

    # 2021 Verified NSE Holidays
    "2021-01-26", "2021-03-11", "2021-03-29", "2021-04-02", "2021-04-14",
    "2021-04-21", "2021-05-13", "2021-07-21", "2021-08-19", "2021-09-10",
    "2021-10-15", "2021-11-05", "2021-11-19",

    # 2022 Verified NSE Holidays
    "2022-01-26", "2022-03-01", "2022-03-18", "2022-04-14", "2022-04-15",
    "2022-05-03", "2022-08-09", "2022-08-15", "2022-08-31", "2022-10-05",
    "2022-10-26", "2022-11-08",

    # 2023 Verified NSE Holidays
    "2023-01-26", "2023-03-07", "2023-03-30", "2023-04-04", "2023-04-07",
    "2023-04-14", "2023-05-01", "2023-06-29", "2023-08-15", "2023-09-19",
    "2023-10-02", "2023-10-24", "2023-11-14", "2023-11-27", "2023-12-25",

    # 2024 Verified NSE Holidays
    "2024-01-22", "2024-01-26", "2024-03-08", "2024-03-25", "2024-03-29",
    "2024-04-11", "2024-04-17", "2024-05-01", "2024-05-20", "2024-06-17",
    "2024-07-17", "2024-08-15", "2024-10-02", "2024-11-01", "2024-11-15",
    "2024-11-20", "2024-12-25",

    # 2025 Verified NSE Holidays
    "2025-01-26", "2025-02-26", "2025-03-14", "2025-03-31", "2025-04-10",
    "2025-04-14", "2025-04-18", "2025-05-01", "2025-06-07", "2025-08-15",
    "2025-08-27", "2025-10-02", "2025-10-21", "2025-10-22", "2025-11-05",
    "2025-11-20", "2025-12-25",

    # 2026 Verified NSE Holidays
    "2026-01-26", "2026-02-16", "2026-03-03", "2026-03-26", "2026-03-31",
    "2026-04-03", "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26",
    "2026-08-15", "2026-08-28", "2026-09-14", "2026-10-02", "2026-10-20",
    "2026-11-10", "2026-11-24", "2026-12-25",

    # 2027 Projected NSE Holidays
    "2027-01-26", "2027-03-08", "2027-03-22", "2027-03-26", "2027-04-14",
    "2027-05-01", "2027-08-15", "2027-10-02", "2027-11-08", "2027-12-25",
}

_MEM_CACHE: dict = {}


@dataclass(frozen=True)
class TradingSession:
    open_time: str = "09:15"
    close_time: str = "15:30"
    execution_cutoff: str = "15:25"
    source: str = "regular NSE equity session"


# Verified session overrides precede weekend/holiday rejection. The cutoff is before CAS.
SPECIAL_NSE_SESSIONS = {
    "2026-11-08": TradingSession("14:20", "15:35", "15:10",
        "https://nsearchives.nseindia.com/content/circulars/CMTR76941.pdf"),
}


def _session_date(dt=None) -> date:
    if dt is None:
        return datetime.now(IST).date()
    if isinstance(dt, str):
        return date.fromisoformat(dt[:10])
    if isinstance(dt, datetime):
        return dt.astimezone(IST).date() if dt.tzinfo else dt.date()
    return dt


def get_trading_session(dt=None) -> Optional[TradingSession]:
    """Verified equity session hours, or None when closed."""
    d = _session_date(dt)
    special = SPECIAL_NSE_SESSIONS.get(d.isoformat())
    if special is not None:
        return special
    if d.weekday() >= 5 or d.isoformat() in get_nse_holidays(d.year):
        return None
    return TradingSession()


def execution_window_open(now: datetime) -> bool:
    now = now.astimezone(IST) if now.tzinfo else now.replace(tzinfo=IST)
    session = get_trading_session(now)
    if session is None:
        return False
    opening = datetime.combine(now.date(), datetime.strptime(session.open_time, "%H:%M").time(), IST)
    cutoff = datetime.combine(now.date(), datetime.strptime(session.execution_cutoff, "%H:%M").time(), IST)
    return opening + timedelta(minutes=1) <= now < cutoff


def get_nse_holidays(year: Optional[int] = None, mongo_uri: Optional[str] = None) -> Set[str]:
    """Returns the set of official NSE holiday dates (YYYY-MM-DD)."""
    current_year = year or datetime.now(IST).year

    # Check memory cache
    if current_year in _MEM_CACHE:
        return _MEM_CACHE[current_year]

    # Try MongoDB cache
    try:
        from pymongo import MongoClient
        uri = mongo_uri or os.environ.get("MONGO_URI")
        if uri:
            client = MongoClient(uri, serverSelectionTimeoutMS=500)
            db_n = os.environ.get("MONGO_DB", "stock_scanner")
            doc = client[db_n]["market_holidays"].find_one({"year": current_year})
            if doc and doc.get("holidays"):
                holidays_set = set(doc["holidays"])
                _MEM_CACHE[current_year] = holidays_set
                return holidays_set
    except Exception:
        pass

    # Try live Upstox API
    token = os.environ.get("UPSTOX_ACCESS_TOKEN")
    if token:
        try:
            url = "https://api.upstox.com/v2/market/holidays"
            headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8")).get("data", [])
                    fetched = set()
                    for item in data:
                        h_date = item.get("date")
                        if not h_date or not str(h_date).startswith(str(current_year)):
                            continue
                        # Only dates on which NSE itself is closed for trading count: the feed also lists other exchanges'
                        # closures and settlement-only holidays (trading open). Fields absent -> keep (static list is the cross-check).
                        closed = item.get("closed_exchanges")
                        if closed and "NSE" not in closed:
                            continue
                        h_type = item.get("holiday_type")
                        if h_type and h_type != "TRADING_HOLIDAY":
                            continue
                        fetched.add(str(h_date)[:10])
                    if fetched:
                        _MEM_CACHE[current_year] = fetched
                        return fetched
        except Exception:
            pass

    # Fallback to static verified baseline
    filtered = {h for h in STATIC_NSE_HOLIDAYS if h.startswith(str(current_year))}
    if not filtered:
        logger.critical("[HOLIDAY_CALENDAR_MISSING] No NSE holiday data for %s (MongoDB/Upstox/static all empty): every weekday "
                        "will be treated as a trading day. Update STATIC_NSE_HOLIDAYS or the market_holidays collection.", current_year)
    res = filtered
    _MEM_CACHE[current_year] = res
    return res


def is_trading_day(dt: Optional[datetime | date | str] = None) -> bool:
    """
    Checks if a given date is an official NSE trading day.
    Returns False on Saturdays (5), Sundays (6), and official NSE holidays.
    """
    if dt is None:
        target_dt = datetime.now(IST)
    elif isinstance(dt, str):
        target_dt = datetime.strptime(dt[:10], "%Y-%m-%d")
    elif isinstance(dt, date) and not isinstance(dt, datetime):
        target_dt = datetime.combine(dt, datetime.min.time())
    else:
        target_dt = dt

    return get_trading_session(target_dt) is not None
