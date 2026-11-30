"""Tiny in-memory stand-in for the Postgres tables the call flow touches.

It answers exactly the queries state_machine.py / matcher.py / trust.py issue, so the whole call flow can be
exercised offline. It is NOT a replacement for testing on real Postgres before you deploy.
"""
import json
import re
import uuid
from datetime import datetime, date, time


def _n(sql):
    return " ".join(sql.split())


class FakeCursor:
    def __init__(self, db):
        self.db = db
        self._rows = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def executemany(self, sql, seq):
        for p in seq:
            self.execute(sql, p)

    def execute(self, sql, params=()):
        q, d, p = _n(sql), self.db, tuple(params or ())
        self._rows = []
        T = d.t

        if q.startswith("SELECT * FROM call_sessions WHERE session_id"):
            r = T["call_sessions"].get(p[0])
            self._rows = [dict(r)] if r else []
        elif q.startswith("SELECT * FROM users WHERE phone"):
            r = T["users"].get(p[0])
            self._rows = [dict(r)] if r else []
        elif q.startswith("INSERT INTO call_sessions"):
            sid, phone, role, flow, lang, slots = p
            r = dict(session_id=sid, phone=phone, role=role, flow_type=flow, state="GREETING", language=lang,
                     retry_count=0, slots_json=json.loads(slots), status="active")
            T["call_sessions"][sid] = r
            self._rows = [dict(r)]
        elif q.startswith("UPDATE call_sessions SET state = 'COMPLAINT_END'"):
            lang, slots, sid = p
            r = T["call_sessions"][sid]
            r.update(state="COMPLAINT_END", language=lang, retry_count=0, slots_json=json.loads(slots), status="completed")
        elif q.startswith("UPDATE call_sessions"):
            state, lang, retries, slots, status, sid = p
            T["call_sessions"][sid].update(state=state, language=lang, retry_count=retries,
                                           slots_json=json.loads(slots), status=status)
        elif q.startswith("INSERT INTO users"):
            phone, role, name, lang, skill, area, district, st = p
            u = T["users"].get(phone)
            if u:
                u.update(name=name or u["name"], language=lang or u["language"], skill_primary=skill or u["skill_primary"],
                         area=area or u["area"], district=district or u["district"], state=st or u["state"])
            else:
                u = dict(id=str(uuid.uuid4()), phone=phone, role=role, name=name, language=lang, skill_primary=skill,
                         area=area, district=district, state=st)
                T["users"][phone] = u
            self._rows = [{"id": u["id"]}]
        elif q.startswith("SELECT j.id, j.owner_id, j.work_type"):  # matcher
            self._rows = [dict(j, open_seats=j["seats_total"] - j["seats_filled"]) for j in T["jobs"].values()
                          if j["status"] == "open" and j["seats_total"] - j["seats_filled"] > 0]
        elif q.startswith("SELECT o.id AS owner_id, o.phone AS owner_phone"):  # trust
            out = []
            for u in T["users"].values():
                if u["role"] != "owner":
                    continue
                done = sum(1 for a in T["applications"].values() if a["status"] == "completed"
                           and T["jobs"][a["job_id"]]["owner_id"] == u["id"])
                cs = [c for c in T["complaints"] if c["employer_phone"] == u["phone"]]
                out.append(dict(owner_id=u["id"], owner_phone=u["phone"], completed_jobs=done,
                                complaints=len({c["worker_phone"] for c in cs}),
                                fee_reports=sum(1 for c in cs if c["kind"] == "fee_demanded")))
            self._rows = out
        elif q.startswith("SELECT j.id, j.seats_total, j.seats_filled, j.status, j.state"):  # job lock + owner
            j = T["jobs"].get(p[0])
            if j:
                o = next(u for u in T["users"].values() if u["id"] == j["owner_id"])
                self._rows = [dict(j, owner_phone=o["phone"], owner_lang=o["language"])]
        elif q.startswith("SELECT status FROM applications WHERE job_id"):
            a = T["applications"].get((p[0], p[1]))
            self._rows = [{"status": a["status"]}] if a else []
        elif q.startswith("UPDATE jobs SET seats_filled"):
            T["jobs"][p[2]].update(seats_filled=p[0], status=p[1])
        elif q.startswith("INSERT INTO applications"):
            job_id, worker_id = p
            a = T["applications"].get((job_id, worker_id))
            if a:
                a.update(status="hired", hired_at=datetime.now())
            else:
                a = dict(id=str(uuid.uuid4()), job_id=job_id, worker_id=worker_id, status="hired",
                         hired_at=datetime.now(), applied_at=datetime.now())
                T["applications"][(job_id, worker_id)] = a
            self._rows = [dict(a)]
        elif q.startswith("INSERT INTO work_history"):
            pass
        elif q.startswith("INSERT INTO sms_logs"):
            if "'worker'" in q:
                phone, text = p; role = "worker"
            elif "'owner'" in q:
                phone, text = p; role = "owner"
            else:
                phone, role, text = p
            T["sms_logs"].append(dict(recipient_phone=phone, role=role, message=text))
        elif q.startswith("INSERT INTO jobs"):
            owner_id, wt, seats, area, dist, st, loc, wdate, stime, wage, food, trans = p
            j = dict(id=str(uuid.uuid4()), owner_id=owner_id, work_type=wt, seats_total=seats, seats_filled=0, area=area,
                     district=dist, state=st, location_text=loc, lat=None, lng=None, work_date=wdate, start_time=stime,
                     wage_per_day=wage, food_provided=food, transport_provided=trans, status="open")
            T["jobs"][j["id"]] = j
            self._rows = [dict(j)]
        elif q.startswith("SELECT a.id AS application_id, j.work_type, j.area, o.phone AS employer_phone"):
            phone = p[0]
            best = None
            for a in T["applications"].values():
                w = next(u for u in T["users"].values() if u["id"] == a["worker_id"])
                if w["phone"] == phone and a["status"] in ("hired", "completed"):
                    if best is None or a["hired_at"] > best[0]["hired_at"]:
                        best = (a, w)
            if best:
                a, w = best
                j = T["jobs"][a["job_id"]]
                o = next(u for u in T["users"].values() if u["id"] == j["owner_id"])
                self._rows = [dict(application_id=a["id"], work_type=j["work_type"], area=j["area"],
                                   employer_phone=o["phone"], worker_phone=w["phone"])]
        elif q.startswith("INSERT INTO complaints"):
            app_id, emp, wrk, wt = p
            if any(c["application_id"] == app_id and c["kind"] == "not_paid" for c in T["complaints"]):
                self._rows = []
            else:
                T["complaints"].append(dict(application_id=app_id, employer_phone=emp, worker_phone=wrk,
                                            kind="not_paid", work_type=wt))
                self._rows = [{"id": str(uuid.uuid4())}]
        elif q.startswith("SELECT COUNT(DISTINCT worker_phone) AS n FROM complaints"):
            self._rows = [{"n": len({c["worker_phone"] for c in T["complaints"] if c["employer_phone"] == p[0]})}]
        else:
            raise AssertionError(f"FakeDB: unhandled SQL: {q[:160]}")


class FakeConn:
    def __init__(self):
        self.t = dict(call_sessions={}, users={}, jobs={}, applications={}, sms_logs=[], complaints=[])

    def cursor(self):
        return FakeCursor(self)
