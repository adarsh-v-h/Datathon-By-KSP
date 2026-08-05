"""
Crime pattern and trend analytics — pure SQL aggregation, pre-computed & cached.
Stores compiled analytics summary in Catalyst Cache (key: analytics_dashboard_data).

get_modus_operandi_clusters() is the key "wider thinking" primitive: it
surfaces repeated crime-type + station patterns an officer working a single
case wouldn't see just by looking at their own case file.
"""
import sys
import orjson
from db.connection import execute_query

_analytics_cache: dict = {}


def _log(msg: str) -> None:
    print(f"[trend_analytics] {msg}", file=sys.stderr, flush=True)


async def restore_analytics_from_catalyst_cache() -> bool:
    """Attempt to restore _analytics_cache from Catalyst Cache segment."""
    global _analytics_cache
    if _analytics_cache:
        return True
    try:
        from db.cache_client import get_value
        raw_val = await get_value("analytics_dashboard_data")
        if raw_val:
            parsed = orjson.loads(raw_val)
            if isinstance(parsed, dict):
                _analytics_cache = parsed
                _log("Restored trend analytics cache from Catalyst Cache segment.")
                return True
    except Exception as e:
        _log(f"[FALLBACK] Trend Analytics: Could not restore from Catalyst Cache ({e}). Live SQL aggregations will execute on demand.")
    return False



async def refresh_analytics_cache() -> None:
    """
    Executes all heavy SQL analytics aggregations and stores the compiled
    results in memory and Catalyst Cache (key: analytics_dashboard_data).
    Triggered periodically via Catalyst Cron / POST /internal/analytics_build.
    """
    _log("Starting trend analytics cache refresh…")
    try:
        monthly = await get_trend_by_month(12)
        crime_type = await get_trend_by_crime_type()
        stations = await get_trend_by_location(10)
        status_bd = await get_status_breakdown()
        mo_clust = await get_modus_operandi_clusters(2)
        seasonal = await get_seasonal_pattern()

        compiled = {
            "monthly": monthly,
            "crime_type": crime_type,
            "stations": stations,
            "status_breakdown": status_bd,
            "mo_clusters": mo_clust,
            "seasonal": seasonal,
        }

        global _analytics_cache
        _analytics_cache = compiled

        from db.cache_client import put_value
        payload_str = orjson.dumps(compiled).decode("utf-8")
        await put_value("analytics_dashboard_data", payload_str, expiry_in_hours=12)
        _log("Persisted trend analytics cache to Catalyst Cache segment (key: analytics_dashboard_data).")
    except Exception as e:
        _log(f"Failed to refresh trend analytics cache: {e}")

    _log("Trend analytics cache refresh complete.")


async def get_trend_by_month(months_back: int = 12) -> list[dict]:
    """Crime count per month for the last `months_back` months."""
    if "monthly" in _analytics_cache and months_back == 12:
        return _analytics_cache["monthly"]
    return await execute_query(
        """SELECT DATE_FORMAT(CrimeRegisteredDate, '%%Y-%%m') AS month, COUNT(*) AS count
           FROM CaseMaster
           WHERE CrimeRegisteredDate >= DATE_SUB(CURDATE(), INTERVAL %s MONTH)
           GROUP BY month
           ORDER BY month ASC""",
        (months_back,)
    )


async def get_trend_by_crime_type() -> list[dict]:
    """Total count per crime sub-head (the actual crime type), all time."""
    if "crime_type" in _analytics_cache:
        return _analytics_cache["crime_type"]
    return await execute_query(
        """SELECT csh.CrimeHeadName AS crime_type, COUNT(*) AS count
           FROM CaseMaster cm
           JOIN CrimeSubHead csh ON csh.CrimeSubHeadID = cm.CrimeMinorHeadID
           GROUP BY csh.CrimeHeadName
           ORDER BY count DESC"""
    )


async def get_trend_by_location(limit: int = 10) -> list[dict]:
    """Crime count per police station."""
    if "stations" in _analytics_cache and limit == 10:
        return _analytics_cache["stations"]
    return await execute_query(
        """SELECT u.UnitID AS unit_id, u.UnitName AS station, COUNT(*) AS count
           FROM CaseMaster cm
           JOIN Unit u ON u.UnitID = cm.PoliceStationID
           GROUP BY u.UnitID, u.UnitName
           ORDER BY count DESC
           LIMIT %s""",
        (limit,)
    )


async def get_crime_type_by_location(station_unit_id: int) -> list[dict]:
    """Breakdown of crime types within a single police station — for drill-down."""
    return await execute_query(
        """SELECT csh.CrimeHeadName AS crime_type, COUNT(*) AS count
           FROM CaseMaster cm
           JOIN CrimeSubHead csh ON csh.CrimeSubHeadID = cm.CrimeMinorHeadID
           WHERE cm.PoliceStationID = %s
           GROUP BY csh.CrimeHeadName
           ORDER BY count DESC""",
        (station_unit_id,)
    )


async def get_status_breakdown() -> list[dict]:
    """Count of cases by investigation status."""
    if "status_breakdown" in _analytics_cache:
        return _analytics_cache["status_breakdown"]
    return await execute_query(
        """SELECT csm.CaseStatusName AS status, COUNT(*) AS count
           FROM CaseMaster cm
           JOIN CaseStatusMaster csm ON csm.CaseStatusID = cm.CaseStatusID
           GROUP BY csm.CaseStatusName
           ORDER BY count DESC"""
    )


async def get_modus_operandi_clusters(min_occurrences: int = 2) -> list[dict]:
    if "mo_clusters" in _analytics_cache and min_occurrences == 2:
        return _analytics_cache["mo_clusters"]
    return await execute_query(
        """SELECT csh.CrimeHeadName AS crime_type, u.UnitName AS station, COUNT(*) AS count
           FROM CaseMaster cm
           JOIN CrimeSubHead csh ON csh.CrimeSubHeadID = cm.CrimeMinorHeadID
           JOIN Unit u ON u.UnitID = cm.PoliceStationID
           GROUP BY csh.CrimeHeadName, u.UnitName
           HAVING count >= %s
           ORDER BY count DESC""",
        (min_occurrences,)
    )


async def get_seasonal_pattern() -> list[dict]:
    """Crime count grouped by month-of-year, irrespective of which year."""
    if "seasonal" in _analytics_cache:
        return _analytics_cache["seasonal"]
    return await execute_query(
        """SELECT MONTH(CrimeRegisteredDate) AS month_num,
                  MONTHNAME(CrimeRegisteredDate) AS month_name,
                  COUNT(*) AS count
           FROM CaseMaster
           GROUP BY month_num, month_name
           ORDER BY month_num ASC"""
    )
