from datetime import date, timedelta
import json
import logging
import re
from typing import Any
import psycopg
from app.config import settings
from app.services.matcher import search_top_k_jobs
from app.services.voice import call_groq_extract_and_reply

logger = logging.getLogger(__name__)

WORKER_STATES = [
    "GREETING",
    "ASK_NAME",
    "ASK_SKILL",
    "ASK_STATE",
    "ASK_DISTRICT",
    "ASK_AREA",
    "ASK_DATE",
    "ASK_TIME",
    "ASK_WAGE",
    "SEARCH_TOP_K",
    "SELECT_JOB",
    "CONFIRM_APPLY",
    "APPLIED_END",
]

OWNER_STATES = [
    "GREETING",
    "ASK_WORK_TYPE",
    "ASK_SEATS_TOTAL",
    "ASK_STATE",
    "ASK_DISTRICT",
    "ASK_AREA",
    "ASK_DATE",
    "ASK_TIME",
    "ASK_WAGE",
    "ASK_FOOD",
    "ASK_TRANSPORT",
    "CONFIRM_JOB",
    "POSTED_END",
]

PROMPTS: dict[str, dict[str, str]] = {
    "GREETING": {
        "en": "Welcome to DhvaniWork. Which language do you prefer: Hindi, Telugu, Malayalam, or English?",
        "hi": "DhvaniWork mein aapka swagat hai. Aap kaunsi bhasha chahte hain: Hindi, Telugu, Malayalam, ya English?",
        "te": "DhvaniWork ku swagatham. Mee language cheppandi: Hindi, Telugu, Malayalam, leda English?",
        "ml": "DhvaniWork-ilekku swagatham. Ethu bhasha aanu vendathu: Hindi, Telugu, Malayalam, athava English?",
    },
    "ASK_NAME": {
        "en": "What is your name?",
        "hi": "Aapka naam kya hai?",
        "te": "Mee peru emiti?",
        "ml": "Ningalude peru enthanu?",
    },
    "ASK_SKILL": {
        "en": "What type of work can you do, such as construction, loading, painting, or helper?",
        "hi": "Aap kya kaam kar sakte hain, jaise construction, loading, painting, ya helper?",
        "te": "Meeru em pani cheyagalaru: construction, loading, painting, leda helper?",
        "ml": "Ningalkku enthu joli cheyyan kazhiyum: construction, loading, painting, allengil helper?",
    },
    "ASK_STATE": {
        "en": "Which state are you looking for local work in?",
        "hi": "Aap kis rajya mein aas-paas kaam chahte hain?",
        "te": "Meeru ye state lo local pani vethukuntunnaru?",
        "ml": "Ningal ethu samsthanathilanu local joli nokkunnathu?",
    },
    "ASK_DISTRICT": {
        "en": "Which district are you in?",
        "hi": "Aapka jila kaunsa hai?",
        "te": "Mee district edi?",
        "ml": "Ningalude jilla ethanu?",
    },
    "ASK_AREA": {
        "en": "Which local area or town do you prefer to stay near?",
        "hi": "Aap kis local area ya jagah ke paas kaam chahte hain?",
        "te": "Meeru ye local area daggarlo pani cheyalani anukuntunnaru?",
        "ml": "Ningal ethu local pradeshathinte aduthu joli cheyyan agrahikkunnathu?",
    },
    "ASK_DATE": {
        "en": "Which day do you want work: today, tomorrow, or a date like 2026-11-30?",
        "hi": "Aapko kab kaam chahiye: aaj, kal, ya koi date?",
        "te": "Meeeku eppudu pani kavali: eeroju, repu, leda date cheppandi?",
        "ml": "Ningalkku eppozhanu joli vendathu: innu, nale, allengil date parayuka?",
    },
    "ASK_TIME": {
        "en": "What start time works for you, such as 08:00 AM?",
        "hi": "Aap kitne baje se kaam shuru kar sakte hain?",
        "te": "Meeru entha time ki pani modalupettgalaru?",
        "ml": "Ethra manikku joli thudangan kazhiyum?",
    },
    "ASK_WAGE": {
        "en": "What minimum daily wage do you expect in rupees?",
        "hi": "Aapko kam se kam kitni daily mazdoori chahiye?",
        "te": "Meeku roju ki kanisam entha wage kavali?",
        "ml": "Divasathinu kurachanjathu ethra kuli venam?",
    },
    "ASK_WORK_TYPE": {
        "en": "What type of work do you need done?",
        "hi": "Aapko kis prakar ka kaam karwana hai?",
        "te": "Meeku elaanti pani cheyinchali?",
        "ml": "Ningalkku enthu tharam joliyanu vendathu?",
    },
    "ASK_SEATS_TOTAL": {
        "en": "How many workers or seats do you need?",
        "hi": "Aapko kitne workers ya seats chahiye?",
        "te": "Meeku enthamandi workers leda seats kavali?",
        "ml": "Ningalkku ethra workers athava seats vendathu?",
    },
    "ASK_FOOD": {
        "en": "Is food provided? Say yes or no.",
        "hi": "Kya khana milta hai? Haan ya naa bolein.",
        "te": "Bhojanam untunda? Yes leda no cheppandi.",
        "ml": "Bhakshanam undo? Undu allengil illa ennuparayuka.",
    },
    "ASK_TRANSPORT": {
        "en": "Is transport provided? Say yes or no.",
        "hi": "Kya aane-jaane ki suvidha hai? Haan ya naa bolein.",
        "te": "Transport untunda? Yes leda no cheppandi.",
        "ml": "Yathra soukaryam undo? Undu allengil illa ennuparayuka.",
    },
}


def _detect_language(text: str, current_lang: str) -> str:
    low = text.strip().lower()
    if "telugu" in low or "te" == low:
        return "te"
    if "malayalam" in low or "ml" == low:
        return "ml"
    if "hindi" in low or "hi" == low:
        return "hi"
    if "english" in low or "en" == low:
        return "en"
    return current_lang or "en"


def _parse_positive_int(text: str) -> int | None:
    match = re.search(r"\b(\d{1,6})\b", text.replace(",", ""))
    if not match:
        return None
    val = int(match.group(1))
    return val if val > 0 else None


def _parse_yes_no(text: str) -> bool | None:
    low = text.strip().lower()
    yes_tokens = {"yes", "y", "haan", "ha", "avunu", "undhi", "undu", "athe", "ok", "okay", "sure", "1"}
    no_tokens = {"no", "n", "naa", "nahi", "kaadhu", "ledu", "illa", "0"}
    if low in yes_tokens or any(tok in low.split() for tok in yes_tokens):
        return True
    if low in no_tokens or any(tok in low.split() for tok in no_tokens):
        return False
    return None


def _parse_work_date(text: str) -> str | None:
    low = text.strip().lower()
    today = date.today()
    if "today" in low or "aaj" in low or "eeroju" in low or "innu" in low:
        return today.isoformat()
    if "tomorrow" in low or "kal" in low or "repu" in low or "nale" in low:
        return (today + timedelta(days=1)).isoformat()
    match = re.search(r"\b(202\d-\d{2}-\d{2})\b", low)
    if match:
        return match.group(1)
    return None


def _prompt_for_state(state: str, lang: str, slots: dict[str, Any]) -> str:
    if state == "SELECT_JOB":
        jobs = slots.get("matched_jobs", [])
        if not jobs:
            return {
                "en": "No matching jobs found right now.",
                "hi": "Is samay koi mel khane wala kaam nahi mila.",
                "te": "Prasthuthaniki saripoye panulu emi levu.",
                "ml": "Ippol matching jolikal onnum labhyamalla.",
            }.get(lang, "No matching jobs found right now.")

        lines = ["Top local jobs available:"]
        for idx, job in enumerate(jobs, start=1):
            open_s = job.get("open_seats", job.get("seats_total", 1) - job.get("seats_filled", 0))
            lines.append(
                f"Option {idx}: {job['work_type']} in {job['area']}, {job['district']} "
                f"({open_s} of {job['seats_total']} seats open), "
                f"Rs {job['wage_per_day']}/day at {job['start_time']}."
            )
        lines.append("Say option number 1, 2, or 3.")
        return " ".join(lines)

    if state == "CONFIRM_APPLY":
        selected = slots.get("selected_job") or {}
        return {
            "en": (
                f"Confirm applying for {selected.get('work_type')} in {selected.get('area')} "
                f"at Rs {selected.get('wage_per_day')}/day? Say yes or no."
            ),
            "hi": (
                f"Kya aap {selected.get('area')} mein {selected.get('work_type')} kaam ke liye "
                f"Rs {selected.get('wage_per_day')}/day par apply karna chahte hain? Haan ya naa bolein."
            ),
            "te": (
                f"{selected.get('area')} lo {selected.get('work_type')} pani kosam "
                f"Rs {selected.get('wage_per_day')}/day ki confirm chesthara? Yes leda no cheppandi."
            ),
            "ml": (
                f"{selected.get('area')}-il {selected.get('work_type')} jolikkayi "
                f"Rs {selected.get('wage_per_day')}/day-il apekshikkano? Undu allengil illa ennu parayuka."
            ),
        }.get(lang, f"Confirm applying for {selected.get('work_type')}? Say yes or no.")

    if state == "CONFIRM_JOB":
        return (
            f"Confirm job: {slots.get('work_type')}, {slots.get('seats_total')} seats, "
            f"in {slots.get('area')}, {slots.get('district')}, {slots.get('state')}, "
            f"on {slots.get('work_date')} at {slots.get('start_time')}, "
            f"wage Rs {slots.get('wage_per_day')}/day, "
            f"food={'yes' if slots.get('food_provided') else 'no'}, "
            f"transport={'yes' if slots.get('transport_provided') else 'no'}. Say yes or no."
        )

    state_map = PROMPTS.get(state, {})
    return state_map.get(lang) or state_map.get("en") or f"Please provide input for {state}."


def _upsert_user(conn: psycopg.Connection, phone: str, role: str, lang: str, slots: dict[str, Any]) -> str:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (phone, role, name, language, skill_primary, area, district, state)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (phone) DO UPDATE SET
                name = COALESCE(EXCLUDED.name, users.name),
                language = COALESCE(EXCLUDED.language, users.language),
                skill_primary = COALESCE(EXCLUDED.skill_primary, users.skill_primary),
                area = COALESCE(EXCLUDED.area, users.area),
                district = COALESCE(EXCLUDED.district, users.district),
                state = COALESCE(EXCLUDED.state, users.state)
            RETURNING id
            """,
            (
                phone,
                role,
                slots.get("name"),
                lang,
                slots.get("skill"),
                slots.get("area"),
                slots.get("district"),
                slots.get("state"),
            ),
        )
        row = cur.fetchone()
        return str(row["id"])


def advance_session(
    conn: psycopg.Connection,
    *,
    session_id: str,
    phone: str,
    role: str,
    transcript: str,
    language_hint: str | None = None,
) -> dict[str, Any]:
    flow_type = "worker_job" if role == "worker" else "owner_job"

    with conn.cursor() as cur:
        cur.execute("SELECT * FROM call_sessions WHERE session_id = %s", (session_id,))
        sess = cur.fetchone()

        if not sess:
            cur.execute("SELECT * FROM users WHERE phone = %s", (phone,))
            existing_user = cur.fetchone()
            init_slots: dict[str, Any] = {}
            init_lang = language_hint or "en"
            if existing_user:
                init_lang = existing_user["language"] or init_lang
                for col in ("name", "skill_primary", "area", "district", "state"):
                    if existing_user.get(col):
                        key = "skill" if col == "skill_primary" else col
                        init_slots[key] = existing_user[col]

            cur.execute(
                """
                INSERT INTO call_sessions (session_id, phone, role, flow_type, state, language, retry_count, slots_json, status)
                VALUES (%s, %s, %s, %s, 'GREETING', %s, 0, %s::jsonb, 'active')
                RETURNING *
                """,
                (session_id, phone, role, flow_type, init_lang, json.dumps(init_slots, default=str)),
            )
            sess = cur.fetchone()

    state: str = sess["state"]
    lang: str = _detect_language(transcript, language_hint or sess["language"] or "en")
    retries: int = int(sess["retry_count"] or 0)
    slots: dict[str, Any] = dict(sess["slots_json"] or {})
    clean_text = transcript.strip()
    valid_step = False
    event_created: dict[str, Any] | None = None
    custom_reply: str | None = None

    # Call Groq NLU if configured (gracefully falls back if unavailable)
    groq_data = call_groq_extract_and_reply(
        role=role,
        state=state,
        language=lang,
        transcript=clean_text,
        slots=slots,
    )
    if groq_data and groq_data.get("detected_language"):
        lang = groq_data["detected_language"]

    if state == "GREETING":
        slots["language"] = lang
        state = "ASK_NAME" if role == "worker" else "ASK_WORK_TYPE"
        valid_step = True

    elif role == "worker":
        if state == "ASK_NAME" and len(clean_text) >= 2:
            slots["name"] = clean_text
            state = "ASK_SKILL"
            valid_step = True
        elif state == "ASK_SKILL" and len(clean_text) >= 2:
            slots["skill"] = clean_text
            state = "ASK_STATE"
            valid_step = True
        elif state == "ASK_STATE" and len(clean_text) >= 2:
            slots["state"] = clean_text
            state = "ASK_DISTRICT"
            valid_step = True
        elif state == "ASK_DISTRICT" and len(clean_text) >= 2:
            slots["district"] = clean_text
            state = "ASK_AREA"
            valid_step = True
        elif state == "ASK_AREA" and len(clean_text) >= 2:
            slots["area"] = clean_text
            state = "ASK_DATE"
            valid_step = True
        elif state == "ASK_DATE":
            parsed_date = _parse_work_date(clean_text)
            if parsed_date:
                slots["work_date"] = parsed_date
                state = "ASK_TIME"
                valid_step = True
        elif state == "ASK_TIME" and len(clean_text) >= 2:
            slots["start_time"] = clean_text
            state = "ASK_WAGE"
            valid_step = True
        elif state == "ASK_WAGE":
            wage = _parse_positive_int(clean_text)
            if wage is not None:
                slots["min_wage"] = wage
                search_res = search_top_k_jobs(
                    conn,
                    state=slots.get("state", ""),
                    district=slots.get("district"),
                    area=slots.get("area"),
                    skill=slots.get("skill"),
                    work_date=slots.get("work_date"),
                    min_wage=wage,
                    allow_cross_state=bool(slots.get("allow_cross_state", False)),
                )
                slots["matched_jobs"] = search_res["jobs"]
                if search_res["jobs"]:
                    state = "SELECT_JOB"
                else:
                    # Fallback: search within same state ignoring date/area filter
                    fallback_res = search_top_k_jobs(
                        conn,
                        state=slots.get("state", ""),
                        district=slots.get("district"),
                        skill=slots.get("skill"),
                        min_wage=wage,
                        allow_cross_state=bool(slots.get("allow_cross_state", False)),
                    )
                    slots["matched_jobs"] = fallback_res["jobs"]
                    state = "SELECT_JOB" if fallback_res["jobs"] else "APPLIED_END"
                valid_step = True
        elif state == "SELECT_JOB":
            choice = _parse_positive_int(clean_text)
            jobs = slots.get("matched_jobs", [])
            if choice is not None and 1 <= choice <= len(jobs):
                slots["selected_job"] = jobs[choice - 1]
                state = "CONFIRM_APPLY"
                valid_step = True
        elif state == "CONFIRM_APPLY":
            ans = _parse_yes_no(clean_text)
            if ans is True:
                selected_job = slots.get("selected_job") or {}
                job_id = selected_job.get("id")

                # Check real database seats and boundary guard before applying
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id, seats_total, seats_filled, status, state, area
                        FROM jobs
                        WHERE id = %s::uuid
                        FOR UPDATE
                        """,
                        (job_id,),
                    )
                    job_db = cur.fetchone()

                worker_st = (slots.get("state") or "").strip().lower()
                job_st = (job_db.get("state") if job_db else "").strip().lower()
                cross_state_blocked = (
                    worker_st
                    and job_st
                    and worker_st != job_st
                    and not slots.get("allow_cross_state", False)
                )

                if cross_state_blocked:
                    state = "APPLIED_END"
                    custom_reply = {
                        "en": f"Local Boundary Guard Active: This job is in {job_db['state']}, but you searched from {slots.get('state')}. Cross-state application blocked to protect local jobs.",
                        "hi": f"Rajya seema suraksha: Yeh kaam {job_db['state']} mein hai. Aapka rajya {slots.get('state')} hai. Doosre rajya ke aavedan pratibandhit hain.",
                        "te": f"Boundary Guard: Ee pani {job_db['state']} lo undi, meeru {slots.get('state')} lo unnaru. Cross-state application nishedham.",
                        "ml": f"Boundary Guard: Ee joli {job_db['state']} aanu. Ningalude state {slots.get('state')} aanu. Vere samsthanathe aavedanam anuvadikkilla.",
                    }.get(lang, "Cross-state booking blocked.")
                    valid_step = True
                elif not job_db or job_db["seats_filled"] >= job_db["seats_total"] or job_db["status"] != "open":
                    # ZERO OPEN SEATS REMAINING: Do NOT book!
                    rem = [j for j in slots.get("matched_jobs", []) if str(j.get("id")) != str(job_id)]
                    slots["matched_jobs"] = rem
                    state = "SELECT_JOB" if rem else "APPLIED_END"
                    if rem:
                        slots.pop("selected_job", None)
                    custom_reply = {
                        "en": f"Sorry, all {job_db['seats_total'] if job_db else ''} seats for this job are already full. Please select from remaining options.",
                        "hi": "Kshama karein, is kaam ke sabhi seats bhar chuke hain. Kripya doosra vikalp chunein.",
                        "te": "Kshaminchandi, ee pani lo unna anni seats nindipoyayi. Dayachesi migilina options chudandi.",
                        "ml": "Kshamikkanam, ee joliyude ella seatukalum niranju kazhinju. Baakki ulla jolikalil ninnu thiranjedukkoo.",
                    }.get(lang, "All seats for this job are already filled.")
                    valid_step = True
                else:
                    worker_id = _upsert_user(conn, phone, "worker", lang, slots)
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO applications (job_id, worker_id, status)
                            VALUES (%s::uuid, %s::uuid, 'interested')
                            ON CONFLICT (job_id, worker_id) DO UPDATE SET status = 'interested'
                            RETURNING id, job_id, worker_id, status
                            """,
                            (selected_job["id"], worker_id),
                        )
                        app_row = cur.fetchone()
                    event_created = {
                        "type": "application_created",
                        "application_id": str(app_row["id"]),
                        "job_id": str(app_row["job_id"]),
                        "worker_id": str(app_row["worker_id"]),
                    }
                    state = "APPLIED_END"
                    valid_step = True
            elif ans is False:
                state = "APPLIED_END"
                valid_step = True

    elif role == "owner":
        if state == "ASK_WORK_TYPE" and len(clean_text) >= 2:
            slots["work_type"] = clean_text
            state = "ASK_SEATS_TOTAL"
            valid_step = True
        elif state == "ASK_SEATS_TOTAL":
            seats = _parse_positive_int(clean_text)
            if seats is not None:
                slots["seats_total"] = seats
                state = "ASK_STATE"
                valid_step = True
        elif state == "ASK_STATE" and len(clean_text) >= 2:
            slots["state"] = clean_text
            state = "ASK_DISTRICT"
            valid_step = True
        elif state == "ASK_DISTRICT" and len(clean_text) >= 2:
            slots["district"] = clean_text
            state = "ASK_AREA"
            valid_step = True
        elif state == "ASK_AREA" and len(clean_text) >= 2:
            slots["area"] = clean_text
            state = "ASK_DATE"
            valid_step = True
        elif state == "ASK_DATE":
            parsed_date = _parse_work_date(clean_text)
            if parsed_date:
                slots["work_date"] = parsed_date
                state = "ASK_TIME"
                valid_step = True
        elif state == "ASK_TIME" and len(clean_text) >= 2:
            slots["start_time"] = clean_text
            state = "ASK_WAGE"
            valid_step = True
        elif state == "ASK_WAGE":
            wage = _parse_positive_int(clean_text)
            if wage is not None:
                slots["wage_per_day"] = wage
                state = "ASK_FOOD"
                valid_step = True
        elif state == "ASK_FOOD":
            ans = _parse_yes_no(clean_text)
            if ans is not None:
                slots["food_provided"] = ans
                state = "ASK_TRANSPORT"
                valid_step = True
        elif state == "ASK_TRANSPORT":
            ans = _parse_yes_no(clean_text)
            if ans is not None:
                slots["transport_provided"] = ans
                state = "CONFIRM_JOB"
                valid_step = True
        elif state == "CONFIRM_JOB":
            ans = _parse_yes_no(clean_text)
            if ans is True:
                owner_id = _upsert_user(conn, phone, "owner", lang, slots)
                loc_text = f"{slots.get('area')}, {slots.get('district')}, {slots.get('state')}"
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO jobs (
                            owner_id, work_type, seats_total, seats_filled,
                            area, district, state, location_text,
                            work_date, start_time, wage_per_day,
                            food_provided, transport_provided, status
                        )
                        VALUES (%s::uuid, %s, %s, 0, %s, %s, %s, %s, %s::date, %s::time, %s, %s, %s, 'open')
                        RETURNING id, work_type, seats_total, seats_filled, area, district, state, wage_per_day
                        """,
                        (
                            owner_id,
                            slots["work_type"],
                            slots["seats_total"],
                            slots["area"],
                            slots["district"],
                            slots["state"],
                            loc_text,
                            slots["work_date"],
                            slots["start_time"],
                            slots["wage_per_day"],
                            bool(slots.get("food_provided", False)),
                            bool(slots.get("transport_provided", False)),
                        ),
                    )
                    job_row = cur.fetchone()
                event_created = {
                    "type": "job_posted",
                    "job_id": str(job_row["id"]),
                    "work_type": job_row["work_type"],
                    "seats_total": job_row["seats_total"],
                    "state": job_row["state"],
                }
                state = "POSTED_END"
                valid_step = True
            elif ans is False:
                state = "ASK_WORK_TYPE"
                valid_step = True

    if valid_step:
        retries = 0
    else:
        retries += 1
        if retries > settings.max_state_retries:
            state = "APPLIED_END" if role == "worker" else "POSTED_END"

    session_status = "completed" if state in ("APPLIED_END", "POSTED_END") else "active"

    if custom_reply:
        reply_text = custom_reply
    elif state == "APPLIED_END" and not event_created:
        reply_text = {
            "en": "No matching local jobs found right now. Try tomorrow or a nearby district.",
            "hi": "Is samay aas-paas koi kaam nahi mila. Kripya kal ya kisi paas ke jile mein prayas karein.",
            "te": "Prasthuthaniki local panulu emi levu. Repu prayatninchandi leda pakkana district chudandi.",
            "ml": "Ippol matching local jolikal onnum labhyamalla. Nale allengil aduthulla jillayil nokkuka.",
        }.get(lang, "No matching local jobs found right now. Try tomorrow or a nearby district.")
    elif state == "POSTED_END" and event_created:
        reply_text = {
            "en": f"Job posted in {slots.get('area')}, {slots.get('state')} with {slots.get('seats_total')} open seats.",
            "hi": f"{slots.get('area')}, {slots.get('state')} mein {slots.get('seats_total')} seats ke saath kaam darj ho gaya.",
            "te": f"{slots.get('area')}, {slots.get('state')} lo {slots.get('seats_total')} seats tho pani post cheyabadindi.",
            "ml": f"{slots.get('area')}, {slots.get('state')}-il {slots.get('seats_total')} open seatukalode joli post cheythu.",
        }.get(lang, f"Job posted in {slots.get('area')}, {slots.get('state')} with {slots.get('seats_total')} open seats.")
    elif state == "APPLIED_END" and event_created:
        reply_text = {
            "en": "Application submitted. We are notifying the owner now via SMS and callback.",
            "hi": "Aapka aavedan jama ho gaya hai. Hum maalik ko SMS aur callback se suchit kar rahe hain.",
            "te": "Application submit ayindi. Memu owner ki SMS mariyu callback dwara theliya chestunnamu.",
            "ml": "Apeksha samarpichu. Njangal owner-ne SMS moolavum callback moolavum ariyikkunnu.",
        }.get(lang, "Application submitted. We are notifying the owner now.")
    elif groq_data and groq_data.get("natural_reply"):
        reply_text = groq_data["natural_reply"]
    else:
        reply_text = _prompt_for_state(state, lang, slots)

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE call_sessions
            SET state = %s,
                language = %s,
                retry_count = %s,
                slots_json = %s::jsonb,
                status = %s,
                updated_at = now()
            WHERE session_id = %s
            """,
            (state, lang, retries, json.dumps(slots, default=str), session_status, session_id),
        )

    return {
        "session_id": session_id,
        "phone": phone,
        "role": role,
        "state": state,
        "language": lang,
        "retry_count": retries,
        "status": session_status,
        "reply_text": reply_text,
        "slots": slots,
        "event": event_created,
    }
