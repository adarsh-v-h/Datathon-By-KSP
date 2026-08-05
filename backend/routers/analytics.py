"""
Analytics endpoints — crime trend/pattern data for the officer dashboard.
Pure SQL aggregation under the hood (see pipeline/trend_analytics.py); no LLM
call is on the critical path for correctness.
"""
from fastapi import APIRouter, Depends, Query

from auth.simple_auth import get_current_officer
from pipeline.trend_analytics import (
    get_trend_by_month,
    get_trend_by_crime_type,
    get_trend_by_location,
    get_crime_type_by_location,
    get_status_breakdown,
    get_modus_operandi_clusters,
    get_seasonal_pattern,
)
from pipeline.sociological_analytics import (
    get_accused_age_distribution,
    get_crime_by_gender,
    get_victim_demographics,
    get_crime_by_occupation,
    get_demographic_risk_profile,
)

router = APIRouter()


# CONTRACT
# takes:  months_back (int) — number of months to look back (1-60), officer (dict) — authenticated officer from token
# returns: (dict) — {"trend": list[dict]} with monthly crime counts
# raises:  HTTPException — when authentication fails (401)
@router.get("/api/analytics/trends/monthly")
async def trends_monthly(months_back: int = Query(12, ge=1, le=60), officer: dict = Depends(get_current_officer)):
    return {"trend": await get_trend_by_month(months_back)}


# CONTRACT
# takes:  officer (dict) — authenticated officer from token
# returns: (dict) — {"trend": list[dict]} with crime type counts
# raises:  HTTPException — when authentication fails (401)
@router.get("/api/analytics/trends/crime-type")
async def trends_crime_type(officer: dict = Depends(get_current_officer)):
    return {"trend": await get_trend_by_crime_type()}


# CONTRACT
# takes:  limit (int) — maximum number of stations to return (1-50), officer (dict) — authenticated officer from token
# returns: (dict) — {"trend": list[dict]} with station case counts
# raises:  HTTPException — when authentication fails (401)
@router.get("/api/analytics/trends/stations")
async def trends_stations(limit: int = Query(10, ge=1, le=50), officer: dict = Depends(get_current_officer)):
    return {"trend": await get_trend_by_location(limit)}


# CONTRACT
# takes:  unit_id (int) — police station UnitID to drill into, officer (dict) — authenticated officer from token
# returns: (dict) — {"unit_id": int, "breakdown": list[dict]} with crime types for that station
# raises:  HTTPException — when authentication fails (401)
@router.get("/api/analytics/trends/station/{unit_id}/breakdown")
async def station_breakdown(unit_id: int, officer: dict = Depends(get_current_officer)):
    data = await get_crime_type_by_location(unit_id)
    return {"unit_id": unit_id, "breakdown": data}


# CONTRACT
# takes:  officer (dict) — authenticated officer from token
# returns: (dict) — {"breakdown": list[dict]} with case status counts
# raises:  HTTPException — when authentication fails (401)
@router.get("/api/analytics/status-breakdown")
async def status_breakdown(officer: dict = Depends(get_current_officer)):
    return {"breakdown": await get_status_breakdown()}


# CONTRACT
# takes:  min_occurrences (int) — minimum cluster size threshold (1-100), officer (dict) — authenticated officer from token
# returns: (dict) — {"clusters": list[dict]} with repeated crime-type/station patterns
# raises:  HTTPException — when authentication fails (401)
@router.get("/api/analytics/mo-clusters")
async def mo_clusters(min_occurrences: int = Query(2, ge=1, le=100), officer: dict = Depends(get_current_officer)):
    return {"clusters": await get_modus_operandi_clusters(min_occurrences)}


# CONTRACT
# takes:  officer (dict) — authenticated officer from token
# returns: (dict) — {"pattern": list[dict]} with monthly seasonal crime counts
# raises:  HTTPException — when authentication fails (401)
@router.get("/api/analytics/seasonal")
async def seasonal_pattern(officer: dict = Depends(get_current_officer)):
    return {"pattern": await get_seasonal_pattern()}


# ─── Sociological / Demographic Endpoints ────────────────────────────────────


@router.get("/api/analytics/demographics/accused-age")
async def demographics_accused_age(officer: dict = Depends(get_current_officer)):
    """Accused persons bucketed by age group."""
    return {"data": await get_accused_age_distribution()}


@router.get("/api/analytics/demographics/crime-by-gender")
async def demographics_crime_by_gender(officer: dict = Depends(get_current_officer)):
    """Crime type breakdown by accused gender."""
    return {"data": await get_crime_by_gender()}


@router.get("/api/analytics/demographics/victim-profile")
async def demographics_victim_profile(officer: dict = Depends(get_current_officer)):
    """Victim age/gender breakdown per crime type."""
    return {"data": await get_victim_demographics()}


@router.get("/api/analytics/demographics/crime-by-occupation")
async def demographics_crime_by_occupation(
    limit: int = Query(10, ge=1, le=50),
    officer: dict = Depends(get_current_officer),
):
    """Top occupations in complainant data."""
    return {"data": await get_crime_by_occupation(limit)}


@router.get("/api/analytics/demographics/risk-profile")
async def demographics_risk_profile(officer: dict = Depends(get_current_officer)):
    """Cross-tabulation: crime type × age group × gender for accused."""
    return {"data": await get_demographic_risk_profile()}


# ─── Crime Forecasting / Early Warning Endpoints ─────────────────────────────

from pipeline.crime_forecasting import (
    get_hotspot_alerts,
    get_repeat_crime_alerts,
    get_gang_activity_alerts,
    get_forecasting_summary,
)


@router.get("/api/analytics/forecasting/summary")
async def forecasting_summary(officer: dict = Depends(get_current_officer)):
    """Combined early warning dashboard."""
    return await get_forecasting_summary()


@router.get("/api/analytics/forecasting/hotspots")
async def forecasting_hotspots(
    threshold: float = Query(50.0, ge=10, le=500),
    officer: dict = Depends(get_current_officer),
):
    return {"alerts": await get_hotspot_alerts(threshold)}


@router.get("/api/analytics/forecasting/repeat-crimes")
async def forecasting_repeat_crimes(
    days: int = Query(90, ge=7, le=365),
    min_count: int = Query(3, ge=2, le=50),
    officer: dict = Depends(get_current_officer),
):
    return {"alerts": await get_repeat_crime_alerts(min_count, days)}


@router.get("/api/analytics/forecasting/gang-activity")
async def forecasting_gang_activity(officer: dict = Depends(get_current_officer)):
    return {"alerts": await get_gang_activity_alerts()}


@router.api_route("/internal/analytics/cache", methods=["PURGE"])
async def purge_analytics_cache():
    """
    Explicitly invalidate/flush pre-computed Catalyst Cache segments (PURGE method).
    """
    from db.cache_client import delete_value
    await delete_value("analytics_dashboard_data")
    await delete_value("intelligence_ticker_data")
    return {"status": "success", "message": "Pre-computed analytics cache segments purged successfully."}

