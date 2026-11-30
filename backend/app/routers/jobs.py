from fastapi import APIRouter, HTTPException, Query
from app.db import get_db_connection
from app.models.schemas import AttendanceRequest, ComplaintRequest, HireDecisionRequest, PaymentConfirmRequest
from app.services.matcher import search_top_k_jobs

router = APIRouter(tags=["jobs-and-workflow"])


@router.get("/jobs/top-k")
def get_top_k_jobs(
    state: str = Query(..., min_length=2),
    district: str | None = None,
    area: str | None = None,
    skill: str | None = None,
    work_date: str | None = None,
    min_wage: int | None = None,
    max_radius_km: int | None = None,
    allow_cross_state: bool = False,
    top_k: int | None = None,
):
    with get_db_connection() as conn:
        return search_top_k_jobs(
            conn,
            state=state,
            district=district,
            area=area,
            skill=skill,
            work_date=work_date,
            min_wage=min_wage,
            max_radius_km=max_radius_km,
            allow_cross_state=allow_cross_state,
            top_k=top_k,
        )


@router.post("/applications/{application_id}/hire")
def decide_hire(application_id: str, payload: HireDecisionRequest):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT a.id, a.job_id, a.worker_id, a.status,
                       j.seats_total, j.seats_filled, j.work_type, j.area, j.state,
                       w.phone AS worker_phone, o.phone AS owner_phone
                FROM applications a
                JOIN jobs j ON j.id = a.job_id
                JOIN users w ON w.id = a.worker_id
                JOIN users o ON o.id = j.owner_id
                WHERE a.id = %s::uuid
                FOR UPDATE OF j, a
                """,
                (application_id,),
            )
            app_row = cur.fetchone()
            if not app_row:
                raise HTTPException(status_code=404, detail="Application not found")

            if not payload.hire:
                cur.execute(
                    """
                    UPDATE applications
                    SET status = 'rejected',
                        callback_attempts = callback_attempts + 1,
                        last_callback_at = now()
                    WHERE id = %s::uuid
                    """,
                    (application_id,),
                )
                cur.execute(
                    """
                    INSERT INTO sms_logs (recipient_phone, role, message)
                    VALUES (%s, 'worker', %s)
                    """,
                    (
                        app_row["worker_phone"],
                        f"DhvaniWork: Owner declined for {app_row['work_type']} in {app_row['area']}. Try next local option.",
                    ),
                )
                return {"application_id": application_id, "status": "rejected"}

            if app_row["seats_filled"] >= app_row["seats_total"]:
                cur.execute(
                    """
                    UPDATE applications
                    SET status = 'rejected',
                        callback_attempts = callback_attempts + 1,
                        last_callback_at = now()
                    WHERE id = %s::uuid
                    """,
                    (application_id,),
                )
                return {
                    "application_id": application_id,
                    "status": "rejected",
                    "reason": "All seats for this job are already filled",
                }

            new_filled = int(app_row["seats_filled"]) + 1
            new_job_status = "matched" if new_filled >= int(app_row["seats_total"]) else "open"

            cur.execute(
                """
                UPDATE jobs
                SET seats_filled = %s,
                    status = %s
                WHERE id = %s::uuid
                """,
                (new_filled, new_job_status, app_row["job_id"]),
            )
            cur.execute(
                """
                UPDATE applications
                SET status = 'hired',
                    hired_at = now(),
                    callback_attempts = callback_attempts + 1,
                    last_callback_at = now()
                WHERE id = %s::uuid
                """,
                (application_id,),
            )
            msg = (
                f"DhvaniWork Hired: {app_row['work_type']} in {app_row['area']}, {app_row['state']} "
                f"({new_filled}/{app_row['seats_total']} seats filled)."
            )
            cur.executemany(
                "INSERT INTO sms_logs (recipient_phone, role, message) VALUES (%s, %s, %s)",
                [
                    (app_row["worker_phone"], "worker", msg),
                    (app_row["owner_phone"], "owner", msg),
                ],
            )
            return {
                "application_id": application_id,
                "status": "hired",
                "job_id": str(app_row["job_id"]),
                "seats_filled": new_filled,
                "seats_total": app_row["seats_total"],
                "job_status": new_job_status,
            }


@router.post("/attendance")
def mark_attendance(payload: AttendanceRequest):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, status FROM applications WHERE id = %s::uuid",
                (payload.application_id,),
            )
            app_row = cur.fetchone()
            if not app_row:
                raise HTTPException(status_code=404, detail="Application not found")
            if app_row["status"] not in ("hired", "completed"):
                raise HTTPException(status_code=400, detail="Attendance requires a hired application")

            cur.execute(
                """
                INSERT INTO attendance (application_id, check_in_method)
                VALUES (%s::uuid, %s)
                ON CONFLICT (application_id) DO UPDATE
                    SET check_in_time = now(),
                        check_in_method = EXCLUDED.check_in_method
                RETURNING id, application_id, check_in_time, check_in_method
                """,
                (payload.application_id, payload.check_in_method),
            )
            att = cur.fetchone()
            return {
                "attendance_id": str(att["id"]),
                "application_id": str(att["application_id"]),
                "check_in_time": str(att["check_in_time"]),
                "check_in_method": att["check_in_method"],
            }


@router.post("/payments/confirm")
def confirm_payment(payload: PaymentConfirmRequest):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT a.id AS app_id, a.worker_id, a.job_id, a.status AS app_status,
                       j.wage_per_day, j.work_date,
                       p.id AS payment_id, p.amount, p.status AS pay_status,
                       p.confirmed_by_worker, p.confirmed_by_owner
                FROM applications a
                JOIN jobs j ON j.id = a.job_id
                LEFT JOIN payments p ON p.application_id = a.id
                WHERE a.id = %s::uuid
                FOR UPDATE OF a, j
                """,
                (payload.application_id,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Application not found")

            amount = payload.amount or int(row["wage_per_day"])

            if not row["payment_id"]:
                cur.execute(
                    """
                    INSERT INTO payments (application_id, amount, status, upi_txn_id)
                    VALUES (%s::uuid, %s, 'pending', %s)
                    RETURNING id, amount, status, confirmed_by_worker, confirmed_by_owner
                    """,
                    (payload.application_id, amount, payload.upi_txn_id),
                )
                pay = cur.fetchone()
                payment_id = str(pay["id"])
                w_conf = bool(pay["confirmed_by_worker"])
                o_conf = bool(pay["confirmed_by_owner"])
                pay_status = pay["status"]
            else:
                payment_id = str(row["payment_id"])
                w_conf = bool(row["confirmed_by_worker"])
                o_conf = bool(row["confirmed_by_owner"])
                pay_status = row["pay_status"]

            if not payload.confirmed:
                cur.execute(
                    """
                    UPDATE payments
                    SET status = 'disputed',
                        upi_txn_id = COALESCE(%s, upi_txn_id)
                    WHERE id = %s::uuid
                    """,
                    (payload.upi_txn_id, payment_id),
                )
                cur.execute(
                    """
                    INSERT INTO disputes (payment_id, raised_by_role, reason, status)
                    VALUES (%s::uuid, %s, %s, 'open')
                    RETURNING id
                    """,
                    (
                        payment_id,
                        payload.actor_role,
                        payload.dispute_reason or "Payment amount or settlement disagreed",
                    ),
                )
                disp = cur.fetchone()
                return {
                    "payment_id": payment_id,
                    "status": "disputed",
                    "dispute_id": str(disp["id"]),
                }

            if payload.actor_role == "worker":
                w_conf = True
            else:
                o_conf = True

            if w_conf and o_conf and pay_status != "confirmed":
                cur.execute(
                    """
                    UPDATE payments
                    SET confirmed_by_worker = true,
                        confirmed_by_owner = true,
                        status = 'confirmed',
                        confirmed_at = now(),
                        upi_txn_id = COALESCE(%s, upi_txn_id)
                    WHERE id = %s::uuid
                    """,
                    (payload.upi_txn_id, payment_id),
                )
                cur.execute(
                    """
                    UPDATE applications
                    SET status = 'completed'
                    WHERE id = %s::uuid
                    """,
                    (payload.application_id,),
                )
                cur.execute(
                    """
                    INSERT INTO work_history (worker_id, total_jobs, total_earnings, last_work_date)
                    VALUES (%s::uuid, 1, %s, %s::date)
                    ON CONFLICT (worker_id) DO UPDATE
                        SET total_jobs = work_history.total_jobs + 1,
                            total_earnings = work_history.total_earnings + EXCLUDED.total_earnings,
                            last_work_date = GREATEST(work_history.last_work_date, EXCLUDED.last_work_date)
                    """,
                    (row["worker_id"], amount, row["work_date"]),
                )
                pay_status = "confirmed"
            else:
                cur.execute(
                    """
                    UPDATE payments
                    SET confirmed_by_worker = %s,
                        confirmed_by_owner = %s,
                        upi_txn_id = COALESCE(%s, upi_txn_id)
                    WHERE id = %s::uuid
                    """,
                    (w_conf, o_conf, payload.upi_txn_id, payment_id),
                )
                pay_status = "pending"

            return {
                "payment_id": payment_id,
                "status": pay_status,
                "confirmed_by_worker": w_conf,
                "confirmed_by_owner": o_conf,
                "amount": amount,
            }


@router.post("/complaints")
def file_complaint(payload: ComplaintRequest):
    from app.services.trust import HIDE_AT
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT j.work_type, o.phone AS employer_phone, w.phone AS worker_phone
                FROM applications a
                JOIN jobs j ON j.id = a.job_id
                JOIN users o ON o.id = j.owner_id
                JOIN users w ON w.id = a.worker_id
                WHERE a.id = %s::uuid
                """,
                (payload.application_id,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Application not found")
            cur.execute(
                """
                INSERT INTO complaints (application_id, employer_phone, worker_phone, kind, work_type)
                VALUES (%s::uuid, %s, %s, %s, %s)
                ON CONFLICT (application_id, kind) DO NOTHING
                RETURNING id
                """,
                (payload.application_id, row["employer_phone"], row["worker_phone"], payload.kind, row["work_type"]),
            )
            filed = cur.fetchone() is not None
            cur.execute(
                "SELECT COUNT(DISTINCT worker_phone) AS n FROM complaints WHERE employer_phone = %s",
                (row["employer_phone"],),
            )
            hidden = int(cur.fetchone()["n"]) >= HIDE_AT
            return {"filed": filed, "hidden": hidden}
