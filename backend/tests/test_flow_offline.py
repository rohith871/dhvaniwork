"""Offline regression tests for the call flow. Run:  python backend/tests/test_flow_offline.py

Uses fake_db.FakeConn (in-memory) and stubs for psycopg/httpx/app.config, so it needs no Postgres, no Groq key
and no network. It checks the behaviour described in the project notes, but it is NOT a substitute for one
real-Postgres run before deploying.
"""
import sys, types, os
from datetime import date, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).parent))

# ---- stubs for packages that are not needed for logic tests
for name in ("psycopg", "httpx"):
    if name not in sys.modules:
        try:
            __import__(name)
        except Exception:
            m = types.ModuleType(name)
            m.Connection = object
            sys.modules[name] = m
if "app.config" not in sys.modules:
    try:
        import app.config  # noqa: F401  (the real one, when running inside the repo)
    except Exception:
        cfg = types.ModuleType("app.config")
        cfg.settings = types.SimpleNamespace(groq_api_key=None, groq_model="x", top_k_jobs=3,
                                             default_max_travel_radius_km=15, max_state_retries=2)
        sys.modules["app.config"] = cfg

from fake_db import FakeConn
from app.services import state_machine as sm
from app.services.state_machine import advance_session, _explicit_language, _parse_time, _parse_work_date

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {extra}")


def turn(conn, sid, phone, role, text):
    return advance_session(conn, session_id=sid, phone=phone, role=role, transcript=text, language_hint="en")


TOMORROW = (date.today() + timedelta(days=1)).isoformat()
TE = lambda s: any("\u0c00" <= c <= "\u0c7f" for c in s)
HI = lambda s: any("\u0900" <= c <= "\u097f" for c in s)
ML = lambda s: any("\u0d00" <= c <= "\u0d7f" for c in s)

# ======================================================================================
print("\n1. Language selection by voice (no buttons)")
for said, want in [("Telugu", "te"), ("telugu please", "te"), ("తెలుగు", "te"), ("Telagu please", "te"),
                   ("Malayalam", "ml"), ("മലയാളം", "ml"), ("Hindi", "hi"), ("हिंदी", "hi"), ("English", "en"),
                   ("हिन्दी बोलिए", "hi"), ("तेलुगु", "te"), ("ತೆಲುಗು", "te"),
                   ("హిందీ", "hi"), ("ഹിന്ദി", "hi"), ("మలయాళం", "ml"),   # name of one language written in ANOTHER script
                   ("నమస్కారం", "te"), ("नमस्ते", "hi")]:
    got = _explicit_language(said, use_script=True)
    check(f"'{said}' -> {want}", got == want, f"(got {got})")
check("'Hi' (hello) is not Hindi", _explicit_language("Hi", use_script=True) is None)
check("'Hello there' is not a language", _explicit_language("Hello there", use_script=True) is None)

c = FakeConn()
r = turn(c, "s1", "9876543210", "worker", "Telugu")
check("worker says Telugu -> moves to ASK_NAME", r["state"] == "ASK_NAME" and r["language"] == "te", r["state"])
check("next question is spoken in Telugu script", TE(r["reply_text"]), r["reply_text"])

c = FakeConn()
r = turn(c, "s2", "9876543210", "worker", "mmm hmm")
check("unclear first reply -> asks again, stays GREETING", r["state"] == "GREETING" and r["retry_count"] == 1)
r = turn(c, "s2", "9876543210", "worker", "Telagu please")
check("then 'Telagu please' -> Telugu", r["state"] == "ASK_NAME" and r["language"] == "te")

c = FakeConn()
turn(c, "s3", "9876543210", "worker", "uh")
r = turn(c, "s3", "9876543210", "worker", "hmm")
check("two misses -> English fallback", r["state"] == "ASK_NAME" and r["language"] == "en")

c = FakeConn()
r = turn(c, "s4", "9123456780", "owner", "Malayalam")
check("EMPLOYER picks language the same way", r["state"] == "ASK_WORK_TYPE" and r["language"] == "ml" and ML(r["reply_text"]), r["reply_text"])

c = FakeConn()
turn(c, "s5", "9876543210", "worker", "Telugu")
r = turn(c, "s5", "9876543210", "worker", "Ramesh")
check("a Telugu-chosen call keeps Telugu for later questions", r["language"] == "te" and TE(r["reply_text"]))
r = turn(c, "s5", "9876543210", "worker", "Hindi please")
check("caller can still switch mid-call by naming a language", r["language"] == "hi" and r["state"] == "ASK_SKILL" and HI(r["reply_text"]), r["reply_text"])

# ======================================================================================
print("\n2. Agent only moves on when the question was answered")
c = FakeConn()
turn(c, "v1", "9876543210", "worker", "English")
r = turn(c, "v1", "9876543210", "worker", "Thank you.")
check("Whisper noise is not accepted as a name", r["state"] == "ASK_NAME" and r["reply_text"].startswith("Sorry"), r["reply_text"])
turn(c, "v1", "9876543210", "worker", "Ramesh")
turn(c, "v1", "9876543210", "worker", "mason")
r = turn(c, "v1", "9876543210", "worker", "banana")
check("unknown state -> asked once more", r["state"] == "ASK_STATE")
r = turn(c, "v1", "9876543210", "worker", "banana")
check("...then accepted on the second try (no dead end)", r["state"] == "ASK_DISTRICT")
turn(c, "v1", "9876543210", "worker", "Thiruvananthapuram")
turn(c, "v1", "9876543210", "worker", "Kazhakootam")
r = turn(c, "v1", "9876543210", "worker", "blah blah")
check("garbage date -> stays on ASK_DATE (old code defaulted to today)", r["state"] == "ASK_DATE")
r = turn(c, "v1", "9876543210", "worker", "tomorrow")
check("'tomorrow' -> ASK_TIME with the right date", r["state"] == "ASK_TIME" and r["slots"]["work_date"] == TOMORROW)
r = turn(c, "v1", "9876543210", "worker", "banana")
check("garbage time -> stays on ASK_TIME (old code defaulted to 08:00)", r["state"] == "ASK_TIME")
r = turn(c, "v1", "9876543210", "worker", "8 am")
check("'8 am' -> ASK_WAGE", r["state"] == "ASK_WAGE" and r["slots"]["start_time"] == "08:00")
r = turn(c, "v1", "9876543210", "worker", "no idea")
check("no wage heard -> stays on ASK_WAGE", r["state"] == "ASK_WAGE")

for t, want in [("8 am", "08:00"), ("5 pm", "17:00"), ("evening", "17:00"), ("morning", "08:00"), ("8:30", "08:30"),
                ("eight", "08:00"), ("ఎనిమిది గంటలకు", "08:00"), ("सुबह 7", "07:00"), ("blah", None), ("", None)]:
    check(f"time '{t}' -> {want}", _parse_time(t) == want, f"(got {_parse_time(t)})")
for t, want in [("today", date.today().isoformat()), ("kal", TOMORROW), ("రేపు", TOMORROW),
                ("day after tomorrow", (date.today() + timedelta(days=2)).isoformat()), ("yesterday?", None), ("hello", None),
                ("2020-01-01", None)]:
    check(f"date '{t}' -> {want}", _parse_work_date(t) == want, f"(got {_parse_work_date(t)})")

# ======================================================================================
print("\n3. Employer posts, worker books, employer gets an SMS")
c = FakeConn()
OWN, W1, W2 = "9123456780", "9876543210", "9000000001"
for t in ["Telugu", "masonry construction", "two", "Kerala", "Thiruvananthapuram", "Kazhakootam", "tomorrow", "8 am", "800", "yes", "no"]:
    r = turn(c, "o1", OWN, "owner", t)
check("owner reaches CONFIRM_JOB", r["state"] == "CONFIRM_JOB", r["state"])
r = turn(c, "o1", OWN, "owner", "yes")
check("job posted", r["state"] == "POSTED_END" and r["event"]["type"] == "job_posted")
check("owner told (Telugu) to expect SMS per applicant... confirmation spoken in Telugu", TE(r["reply_text"]))

def worker_books(sid, phone, name):
    for t in ["Hindi", name, "mason", "Kerala", "Thiruvananthapuram", "Kazhakootam", "tomorrow", "8 am", "500", "1", "yes"]:
        r = turn(c, sid, phone, "worker", t)
    return r

n_before = len(c.t["sms_logs"])
r = worker_books("w1", W1, "Ramesh")
check("worker seat booked", r["event"] and r["event"]["type"] == "seat_booked", str(r["state"]) + r["reply_text"])
check("booked confirmation is in Hindi and mentions the 0 complaint key", HI(r["reply_text"]) and "0" in r["reply_text"])
owner_sms = [x for x in c.t["sms_logs"] if x["recipient_phone"] == OWN and x["role"] == "owner"]
applied = [x for x in owner_sms if "Ramesh" in x["message"]]
check("EMPLOYER got an SMS that a worker applied", len(applied) == 1, str(owner_sms))
check("employer SMS is in the employer's language (Telugu) and carries worker phone", TE(applied[0]["message"]) and W1 in applied[0]["message"], applied[0]["message"])
check("worker got their own SMS", any(x["recipient_phone"] == W1 for x in c.t["sms_logs"]))
job = next(iter(c.t["jobs"].values()))
check("seats_filled = 1/2", job["seats_filled"] == 1 and job["status"] == "open")

r = worker_books("w1b", W1, "Ramesh")
job = next(iter(c.t["jobs"].values()))
check("same worker calling again does NOT take a second seat", job["seats_filled"] == 1, str(job["seats_filled"]))
check("...and the employer is not spammed twice", len([x for x in c.t["sms_logs"] if x["recipient_phone"] == OWN and "Ramesh" in x["message"]]) == 1)

r = worker_books("w2", W2, "Suresh")
job = next(iter(c.t["jobs"].values()))
check("second worker fills the job -> matched", job["seats_filled"] == 2 and job["status"] == "matched")
check("employer told all seats are filled", any(("2" in x["message"] and x["recipient_phone"] == OWN and "Suresh" not in x["message"] and TE(x["message"])) for x in c.t["sms_logs"][n_before:]))

# ======================================================================================
print("\n4. Complaint: worker dials 0")
r = turn(c, "c1", W1, "worker", "0")
check("0 registers a complaint and ends the call", r["state"] == "COMPLAINT_END" and r["status"] == "completed" and r["event"]["type"] == "complaint_filed", str(r))
check("complaint row stored against the employer", len(c.t["complaints"]) == 1 and c.t["complaints"][0]["employer_phone"] == OWN)
check("confirmation is spoken in the worker's language (Hindi)", HI(r["reply_text"]), r["reply_text"])
r = turn(c, "c2", W1, "worker", "0")
check("second 0 for the same job is not duplicated", r["event"]["type"] == "complaint_duplicate" and len(c.t["complaints"]) == 1)
r = turn(c, "c3", "9555555555", "worker", "0")
check("0 from a number with no booked job -> polite message, nothing filed", r["event"]["type"] == "complaint_none" and len(c.t["complaints"]) == 1)
r = turn(c, "c4", W2, "worker", "press 0")
check("a second worker complaining hides the employer (2 distinct workers)", r["event"]["employer_hidden"] is True)
r = turn(c, "ow0", OWN, "owner", "0")
check("0 from an EMPLOYER is not a complaint", r["state"] != "COMPLAINT_END")
c2 = FakeConn()
r = turn(c2, "m1", W1, "worker", "Telugu")
r = turn(c2, "m1", W1, "worker", "0")
check("0 works even mid-call, before any booking", r["state"] == "COMPLAINT_END")

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
