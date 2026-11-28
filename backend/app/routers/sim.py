from fastapi import APIRouter
from app.db import get_db_connection
from app.models.schemas import SimTurnRequest
from app.services.state_machine import advance_session

router = APIRouter(prefix="/sim", tags=["simulator"])


def _log_sms(conn, phone: str, role: str, message: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO sms_logs (recipient_phone, role, message)
            VALUES (%s, %s, %s)
            """,
            (phone, role, message),
        )


@router.post("/turn")
def sim_turn(payload: SimTurnRequest):
    with get_db_connection() as conn:
        result = advance_session(
            conn,
            session_id=payload.session_id,
            phone=payload.phone,
            role=payload.role,
            transcript=payload.transcript,
            language_hint=payload.language_hint,
        )
        event = result.get("event")
        if event and event.get("type") == "job_posted":
            _log_sms(
                conn,
                payload.phone,
                "owner",
                f"DhvaniWork: Job '{event['work_type']}' posted in {event['state']} with {event['seats_total']} seats.",
            )
        elif event and event.get("type") == "application_created":
            _log_sms(
                conn,
                payload.phone,
                "worker",
                "DhvaniWork: Application received. We are contacting the job owner for confirmation.",
            )
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT u.phone AS owner_phone, j.work_type, j.area
                    FROM jobs j
                    JOIN users u ON u.id = j.owner_id
                    WHERE j.id = %s::uuid
                    """,
                    (event["job_id"],),
                )
                owner_info = cur.fetchone()
            if owner_info:
                _log_sms(
                    conn,
                    owner_info["owner_phone"],
                    "owner",
                    f"DhvaniWork Callback: A worker applied for '{owner_info['work_type']}' in {owner_info['area']}.",
                )
        return result