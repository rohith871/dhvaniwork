import math
from typing import Any
import psycopg
from app.config import settings
import logging
from app.services.textnorm import place_match, same_state, skill_match, state_conflict
from app.services.trust import owner_trust_map

logger = logging.getLogger(__name__)


def _haversine_km(lat1, lng1, lat2, lng2):
    if None in (lat1, lng1, lat2, lng2):
        return None
    r_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d_lat, d_lng = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(d_lng / 2) ** 2
    return 2 * r_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def search_top_k_jobs(
    conn: psycopg.Connection,
    *,
    state: str,
    district: str | None = None,
    area: str | None = None,
    skill: str | None = None,
    work_date: str | None = None,
    min_wage: int | None = None,
    max_radius_km: int | None = None,
    lat: float | None = None,
    lng: float | None = None,
    allow_cross_state: bool = False,
    top_k: int | None = None,
) -> dict[str, Any]:
    """State is the only hard filter (compared fuzzily, across scripts); the rest only ranks."""
    k = top_k or settings.top_k_jobs
    radius_limit = max_radius_km or settings.default_max_travel_radius_km

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.id, j.owner_id, j.work_type, j.seats_total, j.seats_filled,
                   (j.seats_total - j.seats_filled) AS open_seats,
                   j.area, j.district, j.state, j.location_text, j.lat, j.lng,
                   j.work_date, j.start_time, j.wage_per_day, j.food_provided,
                   j.transport_provided, j.status
            FROM jobs j
            WHERE j.status = 'open' AND (j.seats_total - j.seats_filled) > 0
            """
        )
        rows = cur.fetchall()
    trust = owner_trust_map(conn)

    ranked: list[dict[str, Any]] = []
    for row in rows:
        t = trust.get(str(row["owner_id"]), {})
        if t.get("hidden"):
            logger.warning("job %s hidden: employer has complaints", row["id"])
            continue
        same_st = same_state(row["state"], state)
        if not allow_cross_state and state_conflict(row["state"], state):
            logger.warning("job %s blocked: state %r vs worker %r", row["id"], row["state"], state)
            continue
        wage = int(row["wage_per_day"])
        dist_km = _haversine_km(lat, lng,
                                float(row["lat"]) if row["lat"] is not None else None,
                                float(row["lng"]) if row["lng"] is not None else None)
        same_district = same_st and bool(district) and place_match(row["district"], district)
        same_area = same_st and bool(area) and place_match(row["area"], area)
        if dist_km is not None and dist_km > radius_limit and not same_area:
            continue

        score = 20.0 if same_st else -100.0
        score += 30.0 if same_district else 0.0
        score += 50.0 if same_area else 0.0
        if skill and skill_match(skill, row["work_type"]):
            score += 25.0
        if work_date and str(row["work_date"]) == str(work_date):
            score += 10.0
        if min_wage is not None:
            score += 10.0 if wage >= min_wage else -15.0
        if dist_km is not None:
            score -= min(dist_km * 1.5, 25.0)

        item = dict(row)
        item.update(
            work_date=str(row["work_date"]), start_time=str(row["start_time"]),
            distance_km=round(dist_km, 1) if dist_km is not None else None,
            match_score=round(score, 2), same_area=same_area, same_district=same_district,
            trust_level=t.get("trust_level", "new"), trust_label=t.get("trust_label", "New, not verified"),
            no_fee=t.get("no_fee", True), completed_jobs=t.get("completed_jobs", 0),
            complaints=t.get("complaints", 0),
        )
        ranked.append(item)

    logger.warning("search state=%r district=%r area=%r skill=%r -> %d of %d open jobs eligible",
                state, district, area, skill, len(ranked), len(rows))
    ranked.sort(key=lambda x: (x["match_score"], x["same_area"], x["open_seats"], x["wage_per_day"]), reverse=True)
    top = ranked[:k]
    return {"count": len(top), "total_eligible": len(ranked), "boundary_state": state,
            "allow_cross_state": allow_cross_state, "jobs": top}
