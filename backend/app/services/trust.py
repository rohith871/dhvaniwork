"""Employer trust layer: complaints, hidden employers, trust cards."""
HIDE_AT = 2  # distinct workers complaining before an employer is hidden from search

OWNER_STATS_SQL = """
SELECT o.id AS owner_id, o.phone AS owner_phone,
  (SELECT COUNT(*) FROM applications a JOIN jobs j ON j.id = a.job_id
     WHERE j.owner_id = o.id AND a.status = 'completed') AS completed_jobs,
  (SELECT COUNT(DISTINCT c.worker_phone) FROM complaints c WHERE c.employer_phone = o.phone) AS complaints,
  (SELECT COUNT(*) FROM complaints c WHERE c.employer_phone = o.phone AND c.kind = 'fee_demanded') AS fee_reports
FROM users o WHERE o.role = 'owner'
"""


def owner_trust_map(conn) -> dict:
    with conn.cursor() as cur:
        cur.execute(OWNER_STATS_SQL)
        rows = cur.fetchall()
    out = {}
    for r in rows:
        done, bad = int(r["completed_jobs"]), int(r["complaints"])
        if bad == 0 and done >= 3:
            level, label = "trusted", "Trusted employer"
        elif bad == 0 and done >= 1:
            level, label = "phone_verified", "Phone verified, paid jobs on record"
        else:
            level, label = "new", "New, not verified"
        out[str(r["owner_id"])] = {
            "trust_level": level, "trust_label": label,
            "no_fee": int(r["fee_reports"]) == 0,
            "completed_jobs": done, "complaints": bad,
            "hidden": bad >= HIDE_AT,
        }
    return out
