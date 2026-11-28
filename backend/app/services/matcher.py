import math
from typing import Any
import psycopg
from app.config import settings


def _haversine_km(
    lat1: float | None,
    lng1: float | None,
    lat2: float | None,
    lng2: float | None,
) -> float | None:
    if None in (lat1, lng1, lat2, lng2):
        return None
    r_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d_lat = math.radians(lat2 - lat1)
    d_lng = math.radians(lng2 - lng1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(d_lng / 2) ** 2
    )
    return 2 * r_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _norm(val: str | None) -> str:
    return (val or "").strip().lower()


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
    k = top_k or settings.top_k_jobs
    radius_limit = max_radius_km or settings.default_max_travel_radius_km
    worker_state = _norm(state)
    worker_district = _norm(district)
    worker_area = _norm(area)
    worker_skill = _norm(skill)

    sql = """
        SELECT
            j.id,
            j.owner_id,
            j.work_type,
            j.seats_total,
            j.seats_filled,
            (j.seats_total - j.seats_filled) AS open_seats,
            j.area,
            j.district,
            j.state,
            j.location_text,
            j.lat,
            j.lng,
            j.work_date,
            j.start_time,
            j.wage_per_day,
            j.food_provided,
            j.transport_provided,
            j.status
        FROM jobs j
        WHERE j.status = 'open'
          AND (j.seats_total - j.seats_filled) > 0
          AND (%s OR LOWER(j.state) = %s)
          AND (%s::date IS NULL OR j.work_date = %s::date)
    """

    with conn.cursor() as cur:
        cur.execute(
            sql,
            (
                allow_cross_state,
                worker_state,
                work_date,
                work_date,
            ),
        )
        rows = cur.fetchall()

    ranked: list[dict[str, Any]] = []
    for row in rows:
        job_state = _norm(row["state"])
        job_district = _norm(row["district"])
        job_area = _norm(row["area"])
        job_type = _norm(row["work_type"])
        wage = int(row["wage_per_day"])

        dist_km = _haversine_km(
            lat,
            lng,
            float(row["lat"]) if row["lat"] is not None else None,
            float(row["lng"]) if row["lng"] is not None else None,
        )

        # If coordinates exist on both sides and caller requested local radius, enforce radius
        if dist_km is not None and dist_km > radius_limit and job_area != worker_area:
            continue

        score = 0.0
        same_state = job_state == worker_state
        same_district = same_state and bool(worker_district) and (job_district == worker_district)
        same_area = same_state and bool(worker_area) and (job_area == worker_area)

        if same_state:
            score += 20.0
        else:
            score -= 100.0

        if same_district:
            score += 30.0

        if same_area:
            score += 50.0

        if worker_skill and (worker_skill in job_type or job_type in worker_skill):
            score += 25.0

        if min_wage is not None:
            if wage >= min_wage:
                score += 10.0
            else:
                score -= 15.0

        if dist_km is not None:
            score -= min(dist_km * 1.5, 25.0)

        item = dict(row)
        item["work_date"] = str(row["work_date"])
        item["start_time"] = str(row["start_time"])
        item["distance_km"] = round(dist_km, 1) if dist_km is not None else None
        item["match_score"] = round(score, 2)
        item["same_area"] = same_area
        item["same_district"] = same_district
        ranked.append(item)

    ranked.sort(
        key=lambda x: (
            x["match_score"],
            1 if x["same_area"] else 0,
            x["open_seats"],
            x["wage_per_day"],
        ),
        reverse=True,
    )

    top_matches = ranked[:k]
    return {
        "count": len(top_matches),
        "total_eligible": len(ranked),
        "boundary_state": state,
        "allow_cross_state": allow_cross_state,
        "jobs": top_matches,
    }