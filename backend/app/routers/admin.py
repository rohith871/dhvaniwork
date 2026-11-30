from fastapi import APIRouter
from app.db import get_db_connection
from app.services.trust import HIDE_AT

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/stats")
def get_admin_stats():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM users) AS total_users,
                    (SELECT COUNT(*) FROM jobs) AS total_jobs,
                    (SELECT COUNT(*) FROM jobs WHERE status = 'open') AS open_jobs,
                    (SELECT COUNT(*) FROM applications) AS total_applications,
                    (SELECT COUNT(*) FROM applications WHERE status = 'hired') AS hired_matches,
                    (SELECT COUNT(*) FROM payments WHERE status = 'confirmed') AS confirmed_payments,
                    (SELECT COUNT(*) FROM disputes WHERE status = 'open') AS open_disputes,
                    (SELECT COUNT(*) FROM complaints) AS total_complaints,
                    (SELECT COUNT(*) FROM (SELECT employer_phone FROM complaints
                        GROUP BY employer_phone HAVING COUNT(DISTINCT worker_phone) >= 2) h) AS hidden_employers
                """
            )
            counts = cur.fetchone()

            cur.execute(
                """
                SELECT id, work_type, seats_total, seats_filled,
                       (seats_total - seats_filled) AS open_seats,
                       area, district, state, work_date, wage_per_day, status
                FROM jobs
                ORDER BY created_at DESC
                LIMIT 20
                """
            )
            jobs = cur.fetchall()

            cur.execute(
                """
                SELECT a.id, a.status, a.applied_at, a.hired_at,
                       j.work_type, j.area, j.state,
                       w.name AS worker_name, w.phone AS worker_phone
                FROM applications a
                JOIN jobs j ON j.id = a.job_id
                JOIN users w ON w.id = a.worker_id
                ORDER BY a.applied_at DESC
                LIMIT 20
                """
            )
            applications = cur.fetchall()

            cur.execute(
                """
                SELECT d.id, d.reason, d.status, d.created_at, p.amount
                FROM disputes d
                JOIN payments p ON p.id = d.payment_id
                ORDER BY d.created_at DESC
                LIMIT 20
                """
            )
            disputes = cur.fetchall()

            cur.execute(
                """
                SELECT id, recipient_phone, role, message, created_at
                FROM sms_logs
                ORDER BY created_at DESC
                LIMIT 25
                """
            )
            sms_logs = cur.fetchall()

            cur.execute(
                """
                SELECT id, employer_phone, worker_phone, kind, work_type, created_at
                FROM complaints ORDER BY created_at DESC LIMIT 20
                """
            )
            complaints = cur.fetchall()

            cur.execute(
                """
                SELECT wh.worker_id, u.name, u.phone, wh.total_jobs, wh.total_earnings, wh.last_work_date
                FROM work_history wh
                JOIN users u ON u.id = wh.worker_id
                ORDER BY wh.total_earnings DESC
                LIMIT 20
                """
            )
            work_history = cur.fetchall()

    return {
        "counts": counts,
        "jobs": [{**r, "id": str(r["id"]), "work_date": str(r["work_date"])} for r in jobs],
        "applications": [
            {
                **r,
                "id": str(r["id"]),
                "applied_at": str(r["applied_at"]),
                "hired_at": str(r["hired_at"]) if r["hired_at"] else None,
            }
            for r in applications
        ],
        "disputes": [
            {**r, "id": str(r["id"]), "created_at": str(r["created_at"])} for r in disputes
        ],
        "complaints": [{**r, "id": str(r["id"]), "created_at": str(r["created_at"])} for r in complaints],
        "sms_logs": [
            {**r, "id": str(r["id"]), "created_at": str(r["created_at"])} for r in sms_logs
        ],
        "work_history": [
            {
                **r,
                "worker_id": str(r["worker_id"]),
                "last_work_date": str(r["last_work_date"]) if r["last_work_date"] else None,
            }
            for r in work_history
        ],
    }