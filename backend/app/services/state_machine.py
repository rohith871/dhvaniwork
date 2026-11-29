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

OWNER_PROMPTS: dict[str, dict[str, str]] = {
    "ASK_WAGE": {
        "en": "What daily wage in rupees are you offering per worker?",
        "hi": "Aap prati mazdoor kitni daily mazdoori offer kar rahe hain?",
        "te": "Prathi worker ki roju ki entha daily wage offer chesthunnaru?",
        "ml": "Oru thozhilalikku divasavum ethra roopa kooli nalkum?",
    },
    "ASK_WORK_TYPE": {
        "en": "What type of work do you need done, such as masonry construction, loading, or painting?",
        "hi": "Aapko kis prakar ka kaam karwana hai, jaise masonry construction, loading, ya painting?",
        "te": "Meeku elaanti pani cheyinchali, udaharana ki masonry construction, loading, leda painting?",
        "ml": "Ningalkku enthu tharam joliyanu vendathu, udhaharanathinu masonry construction, loading, allengil painting?",
    },
    "ASK_SEATS_TOTAL": {
        "en": "How many worker seats do you want to hire for this job?",
        "hi": "Aapko is kaam ke liye kitne mazdoor ya seats chahiye?",
        "te": "Ee pani kosam meeku enthamandi workers leda seats kavali?",
        "ml": "Ee jolikkayi ethra worker seats vendathu?",
    },
    "ASK_STATE": {
        "en": "Which state is the job site located in?",
        "hi": "Kaam kis rajya mein hai?",
        "te": "Pani ye state lo undi?",
        "ml": "Joli ethu samsthanathilanu?",
    },
    "ASK_DISTRICT": {
        "en": "Which district is the job site located in?",
        "hi": "Kaam kis jile mein sthit hai?",
        "te": "Pani jarige district emiti?",
        "ml": "Joli nadakkunna jilla ethanu?",
    },
    "ASK_AREA": {
        "en": "Which local area or town is the work site at?",
        "hi": "Kaam ka local area ya sthan kya hai?",
        "te": "Pani jarige local area leda sthalam emiti?",
        "ml": "Joli nadakkunna local sthalam ethanu?",
    },
    "ASK_DATE": {
        "en": "Which date is the work scheduled for: today, tomorrow, or a specific date?",
        "hi": "Kaam kis tareekh ke liye hai: aaj, kal, ya koi date?",
        "te": "Pani eppatiki schedule cheyabadindi: eeroju, repu, leda date?",
        "ml": "Joli ethu divasathekkulla aanu: innu, nale, allengil date?",
    },
    "ASK_TIME": {
        "en": "What start time should workers report, such as 08:00 AM?",
        "hi": "Mazdooron ko kitne baje report karna hai, jaise 08:00 AM?",
        "te": "Workers entha time ki report cheyali, udaharana ki 08:00 AM?",
        "ml": "Thozhilalikal ethra manikku report cheyyanam, udhaharanathinu 08:00 AM?",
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


def _parse_option_number(text: str) -> int | None:
    """Parse option number 1, 2, or 3 from digits, spoken numbers, and regional words."""
    low = text.strip().lower()

    # Check for direct single digit
    m = re.search(r"\b([1-9])\b", low)
    if m:
        return int(m.group(1))

    opt1_tokens = {
        "one", "first", "1st", "ek", "pahla", "pehla", "pahli", "pehli",
        "okati", "modati", "modatidi", "onnu", "onnamathethu", "aadyathethu", "onnamath"
    }
    opt2_tokens = {
        "two", "second", "2nd", "do", "doosra", "dusra", "doosri", "dusri",
        "rendu", "rendava", "rendavadi", "randu", "randamathethu", "randamath"
    }
    opt3_tokens = {
        "three", "third", "3rd", "teen", "teesra", "teesri",
        "moodu", "moodava", "moodavadi", "moonnu", "moonnamathethu", "moonnamath"
    }

    words = re.findall(r"\w+", low)
    for w in words:
        if w in opt1_tokens:
            return 1
        if w in opt2_tokens:
            return 2
        if w in opt3_tokens:
            return 3

    for tok in opt1_tokens:
        if tok in low:
            return 1
    for tok in opt2_tokens:
        if tok in low:
            return 2
    for tok in opt3_tokens:
        if tok in low:
            return 3

    return None


def _parse_yes_no(text: str) -> bool | None:
    low = text.strip().lower()
    yes_tokens = {
        "yes", "y", "haan", "ha", "avunu", "undhi", "undu", "athe",
        "ok", "okay", "sure", "1", "book", "confirm", "apply"
    }
    no_tokens = {
        "no", "n", "naa", "nahi", "kaadhu", "ledu", "illa", "0", "cancel", "decline"
    }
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


def _prompt_for_state(state: str, lang: str, slots: dict[str, Any], role: str = "worker") -> str:
    if state == "SELECT_JOB":
        jobs = slots.get("matched_jobs", [])
        if not jobs:
            return {
                "en": "No matching local jobs found right now.",
                "hi": "Is samay aas-paas koi mel khane wala kaam nahi mila.",
                "te": "Prasthuthaniki saripoye local panulu emi levu.",
                "ml": "Ippol matching local jolikal onnum labhyamalla.",
            }.get(lang, "No matching local jobs found right now.")

        lines = ["Top local jobs available:"]
        for idx, job in enumerate(jobs, start=1):
            open_s = job.get("open_seats", int(job.get("seats_total", 1)) - int(job.get("seats_filled", 0)))
            lines.append(
                f"Option {idx}: {job['work_type']} in {job['area']}, {job['district']} "
                f"({open_s} of {job['seats_total']} seats open), "
                f"Rs {job['wage_per_day']}/day at {job.get('start_time', '08:00 AM')}."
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
        return {
            "en": (
                f"Confirm posting job: {slots.get('work_type')}, {slots.get('seats_total')} seats, "
                f"in {slots.get('area')}, {slots.get('district')}, {slots.get('state')}, "
                f"on {slots.get('work_date')} at {slots.get('start_time')}, "
                f"wage Rs {slots.get('wage_per_day')}/day, "
                f"food={'yes' if slots.get('food_provided') else 'no'}, "
                f"transport={'yes' if slots.get('transport_provided') else 'no'}. Say yes or no."
            ),
            "hi": (
                f"Kaam darj karein: {slots.get('work_type')}, {slots.get('seats_total')} seats, "
                f"{slots.get('area')}, {slots.get('district')}, {slots.get('state')} mein, "
                f"{slots.get('work_date')} ko {slots.get('start_time')} baje, "
                f"mazdoori Rs {slots.get('wage_per_day')}/day, "
                f"khana={'haan' if slots.get('food_provided') else 'nahi'}, "
                f"transport={'haan' if slots.get('transport_provided') else 'nahi'}. Haan ya naa bolein."
            ),
            "te": (
                f"Pani post cheyadaniki confirm chesthara: {slots.get('work_type')}, {slots.get('seats_total')} seats, "
                f"{slots.get('area')}, {slots.get('district')}, {slots.get('state')} lo, "
                f"{slots.get('work_date')} na {slots.get('start_time')} ki, "
                f"wage Rs {slots.get('wage_per_day')}/day, "
                f"food={'yes' if slots.get('food_provided') else 'no'}, "
                f"transport={'yes' if slots.get('transport_provided') else 'no'}. Yes leda no cheppandi."
            ),
            "ml": (
                f"Joli post cheyyan confirm cheyyuka: {slots.get('work_type')}, {slots.get('seats_total')} seats, "
                f"{slots.get('area')}, {slots.get('district')}, {slots.get('state')}-il, "
                f"{slots.get('work_date')}-il {slots.get('start_time')}-nu, "
                f"kooli Rs {slots.get('wage_per_day')}/day, "
                f"bhakshanam={'undu' if slots.get('food_provided') else 'illa'}, "
                f"yathra={'undu' if slots.get('transport_provided') else 'illa'}. Undu allengil illa ennuparayuka."
            ),
        }.get(lang, "Confirm posting job? Say yes or no.")

    if role == "owner" and state in OWNER_PROMPTS:
        owner_map = OWNER_PROMPTS[state]
        return owner_map.get(lang) or owner_map.get("en") or f"Please provide input for {state}."

    state_map = PROMPTS.get(state, {})
    return state_map.get(lang) or state_map.get("en") or f"Please provide input for {state}."


def _upsert_user(conn: psycopg.Connection, phone: str, role: str, lang: str, slots: dict[str, Any]) -> str:
    fallback_name = (
        slots.get("name")
        or (f"Owner {phone[-4:]}" if role == "owner" else f"Worker {phone[-4:]}")
    )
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
                fallback_name,
                lang,
                slots.get("skill") or slots.get("work_type"),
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
    retries: int = int(sess["retry_count"] or 0)
    slots: dict[str, Any] = dict(sess["slots_json"] or {})
    clean_text = transcript.strip()
    valid_step = False
    event_created: dict[str, Any] | None = None
    custom_reply: str | None = None

    # Language resolution:
    if state == "GREETING":
        lang = _detect_language(clean_text, language_hint or sess["language"] or "en")
    else:
        detected = _detect_language(clean_text, "")
        lang = detected if detected else (sess["language"] or language_hint or "en")

    # Optional Groq NLU assistance (gracefully bypassed on error)
    groq_data = call_groq_extract_and_reply(
        role=role,
        state=state,
        language=lang,
        transcript=clean_text,
        slots=slots,
    )
    if groq_data and groq_data.get("detected_language") and state == "GREETING":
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
            parsed_date = _parse_work_date(clean_text) or date.today().isoformat()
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
            choice = _parse_option_number(clean_text)
            if choice is None and groq_data and groq_data.get("extracted_value"):
                choice = _parse_option_number(str(groq_data["extracted_value"]))

            jobs = slots.get("matched_jobs", [])
            if choice is not None and 1 <= choice <= len(jobs):
                slots["selected_job"] = jobs[choice - 1]
                slots["selected_job_id"] = str(jobs[choice - 1]["id"])
                state = "CONFIRM_APPLY"
                valid_step = True
        elif state == "CONFIRM_APPLY":
            ans = _parse_yes_no(clean_text)
            if ans is None and groq_data and groq_data.get("extracted_value") is not None:
                ans = _parse_yes_no(str(groq_data["extracted_value"]))

            if ans is True:
                selected_job = slots.get("selected_job") or {}
                job_id = selected_job.get("id") or slots.get("selected_job_id")

                # Lock the job row in DB
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id, seats_total, seats_filled, status, state, district, area, work_type, wage_per_day, work_date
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
                        "en": f"Local Boundary Guard Active: This job is in {job_db['state']}, but you searched from {slots.get('state')}. Cross-state booking blocked to protect local labor pools.",
                        "hi": f"Rajya seema suraksha: Yeh kaam {job_db['state']} mein hai. Aapka rajya {slots.get('state')} hai. Doosre rajya ke aavedan pratibandhit hain.",
                        "te": f"Boundary Guard Active: Ee pani {job_db['state']} lo undi, meeru {slots.get('state')} lo unnaru. Cross-state booking nishedham.",
                        "ml": f"Boundary Guard Active: Ee joli {job_db['state']} aanu. Ningalude state {slots.get('state')} aanu. Vere samsthanathe aavedanam anuvadikkilla.",
                    }.get(lang, "Cross-state booking blocked.")
                    valid_step = True
                elif not job_db or job_db["seats_filled"] >= job_db["seats_total"] or job_db["status"] != "open":
                    # ZERO OPEN SEATS REMAINING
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
                    # REAL DATABASE SEAT BOOKING TRANSACTION
                    worker_id = _upsert_user(conn, phone, "worker", lang, slots)
                    new_filled = int(job_db["seats_filled"]) + 1
                    new_job_status = "matched" if new_filled >= int(job_db["seats_total"]) else "open"
                    open_seats_remaining = int(job_db["seats_total"]) - new_filled

                    with conn.cursor() as cur:
                        # 1. Increment seats_filled and update job status
                        cur.execute(
                            """
                            UPDATE jobs
                            SET seats_filled = %s,
                                status = %s
                            WHERE id = %s::uuid
                            """,
                            (new_filled, new_job_status, job_id),
                        )

                        # 2. Upsert application with status = 'hired' (and hired_at = now())
                        cur.execute(
                            """
                            INSERT INTO applications (job_id, worker_id, status, hired_at)
                            VALUES (%s::uuid, %s::uuid, 'hired', now())
                            ON CONFLICT (job_id, worker_id) DO UPDATE SET
                                status = 'hired',
                                hired_at = now()
                            RETURNING id, job_id, worker_id, status
                            """,
                            (job_id, worker_id),
                        )
                        app_row = cur.fetchone()

                        # 3. Insert or update work_history for worker
                        cur.execute(
                            """
                            INSERT INTO work_history (worker_id, total_jobs, total_earnings, avg_rating, last_work_date)
                            VALUES (%s::uuid, 1, 0, 5.0, %s::date)
                            ON CONFLICT (worker_id) DO UPDATE SET
                                last_work_date = EXCLUDED.last_work_date
                            """,
                            (worker_id, job_db["work_date"]),
                        )

                        # 4. Insert SMS confirmation log
                        cur.execute(
                            """
                            INSERT INTO sms_logs (recipient_phone, role, message)
                            VALUES (%s, 'worker', %s)
                            """,
                            (
                                phone,
                                f"DhvaniWork: Seat booked for {job_db['work_type']} at {job_db['area']} (₹{job_db['wage_per_day']}/day). Seats remaining: {open_seats_remaining}.",
                            ),
                        )

                    event_created = {
                        "type": "seat_booked",
                        "application_id": str(app_row["id"]),
                        "job_id": str(job_id),
                        "worker_id": str(worker_id),
                        "seats_filled": new_filled,
                        "seats_total": job_db["seats_total"],
                        "open_seats_remaining": open_seats_remaining,
                        "status": "hired",
                    }
                    slots["application_id"] = str(app_row["id"])
                    slots["job_id"] = str(job_id)
                    slots["worker_id"] = str(worker_id)
                    slots["booking_status"] = "hired"
                    state = "APPLIED_END"
                    valid_step = True

                    custom_reply = {
                        "en": (
                            f"Seat booked successfully for {job_db['work_type']} in {job_db['area']}, {job_db['state']} "
                            f"on {job_db['work_date']} at Rs {job_db['wage_per_day']}/day. "
                            f"Remaining open seats: {open_seats_remaining}. Your seat is confirmed! "
                            f"Would you like to book another shift or end the call?"
                        ),
                        "hi": (
                            f"{job_db['area']}, {job_db['state']} mein {job_db['work_type']} ke liye "
                            f"Rs {job_db['wage_per_day']}/day par aapki seat safaltapoorvak book ho gayi hai. "
                            f"Bachi hui open seats: {open_seats_remaining}. Aapka kaam confirm hai! "
                            f"Kya aap koi doosra kaam dekhna chahte hain ya call samapt karein?"
                        ),
                        "te": (
                            f"{job_db['area']}, {job_db['state']} lo {job_db['work_type']} pani kosam "
                            f"Rs {job_db['wage_per_day']}/day tho mee seat vijayavanthamga book ayindi! "
                            f"Migilina open seats: {open_seats_remaining}. Mee seat confirm cheyabadindi. "
                            f"Meeru inko shift book chesukovalani anukuntunnara leda call end chesthara?"
                        ),
                        "ml": (
                            f"{job_db['area']}, {job_db['state']}-il {job_db['work_type']} jolikkayi "
                            f"Rs {job_db['wage_per_day']}/day-il ningalude seat vijayamayi book cheythu! "
                            f"Baakki ulla open seats: {open_seats_remaining}. Ningalude seat confirm aayi. "
                            f"Matthoru shift nokkano athava call avasanippikkanno?"
                        ),
                    }.get(
                        lang,
                        f"Seat booked successfully for {job_db['work_type']} in {job_db['area']} at Rs {job_db['wage_per_day']}/day. Remaining seats: {open_seats_remaining}.",
                    )

            elif ans is False:
                state = "SELECT_JOB"
                valid_step = True
                custom_reply = {
                    "en": "Booking cancelled. Please choose another option from the list or say option 1, 2, or 3.",
                    "hi": "Booking radd kar di gayi hai. Kripya soochi mein se doosra vikalp chunein.",
                    "te": "Booking cancel cheyabadindi. Dayachesi list nundi inko option chunchukondi.",
                    "ml": "Booking cancel cheythu. Mattoru option thiranjedukkoo.",
                }.get(lang, "Booking cancelled. Please choose another option.")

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
            parsed_date = _parse_work_date(clean_text) or date.today().isoformat()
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
            if ans is None and groq_data and groq_data.get("extracted_value") is not None:
                ans = _parse_yes_no(str(groq_data["extracted_value"]))

            if ans is True:
                # REAL DATABASE JOB CREATION TRANSACTION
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
                            int(slots["seats_total"]),
                            slots["area"],
                            slots["district"],
                            slots["state"],
                            loc_text,
                            slots["work_date"],
                            slots["start_time"],
                            int(slots["wage_per_day"]),
                            bool(slots.get("food_provided", False)),
                            bool(slots.get("transport_provided", False)),
                        ),
                    )
                    job_row = cur.fetchone()

                    # Insert SMS confirmation log for owner
                    cur.execute(
                        """
                        INSERT INTO sms_logs (recipient_phone, role, message)
                        VALUES (%s, 'owner', %s)
                        """,
                        (
                            phone,
                            f"DhvaniWork: Job '{job_row['work_type']}' posted in {job_row['area']}, {job_row['state']} with {job_row['seats_total']} open seats at ₹{job_row['wage_per_day']}/day.",
                        ),
                    )

                event_created = {
                    "type": "job_posted",
                    "job_id": str(job_row["id"]),
                    "work_type": job_row["work_type"],
                    "seats_total": job_row["seats_total"],
                    "state": job_row["state"],
                }
                slots["job_id"] = str(job_row["id"])
                slots["owner_id"] = str(owner_id)
                state = "POSTED_END"
                valid_step = True

                custom_reply = {
                    "en": (
                        f"Job posted successfully for {job_row['work_type']} in {slots.get('area')}, {slots.get('state')} "
                        f"with {job_row['seats_total']} open seats at Rs {slots.get('wage_per_day')}/day. "
                        f"Nearby workers are being notified immediately via voice and SMS!"
                    ),
                    "hi": (
                        f"{slots.get('area')}, {slots.get('state')} mein {job_row['work_type']} ke liye "
                        f"Rs {slots.get('wage_per_day')}/day par {job_row['seats_total']} seats ke saath kaam post ho gaya. "
                        f"Aas-paas ke shramikon ko suchit kiya ja raha hai!"
                    ),
                    "te": (
                        f"{slots.get('area')}, {slots.get('state')} lo {job_row['work_type']} kosam "
                        f"Rs {slots.get('wage_per_day')}/day tho {job_row['seats_total']} seats tho pani post cheyabadindi. "
                        f"Mee area lo unna workers ki ventane theliya chestunnamu!"
                    ),
                    "ml": (
                        f"{slots.get('area')}, {slots.get('state')}-il {job_row['work_type']} jolikkayi "
                        f"Rs {slots.get('wage_per_day')}/day-il {job_row['seats_total']} seats-ode joli post cheythu. "
                        f"Thozhilalikal udan thanne ariyikkappedum!"
                    ),
                }.get(
                    lang,
                    f"Job posted successfully in {slots.get('area')}, {slots.get('state')} with {job_row['seats_total']} open seats.",
                )
            elif ans is False:
                state = "ASK_WORK_TYPE"
                valid_step = True
                custom_reply = {
                    "en": "Job posting cancelled. Let's start over. What type of work do you need done?",
                    "hi": "Kaam darj karna radd kar diya gaya hai. Kripya shuru se batayein: aapko kis kaam ke liye mazdoor chahiye?",
                    "te": "Job posting cancel cheyabadindi. Marala modalupedadam: meeku elaanti pani kavali?",
                    "ml": "Job posting cancel cheythu. Veendum thudangam: ethu tharam joliyanu vendathu?",
                }.get(lang, "Job posting cancelled. What type of work do you need done?")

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
            "en": "Application submitted and seat booked successfully. Notification dispatched via SMS.",
            "hi": "Aapki seat book ho gayi hai. SMS suchna bhej di gayi hai.",
            "te": "Seat book ayindi. SMS dwara information pampabadindi.",
            "ml": "Seat book aayi. SMS ariyippu ayachu.",
        }.get(lang, "Application submitted and seat booked successfully.")
    elif groq_data and groq_data.get("natural_reply"):
        reply_text = groq_data["natural_reply"]
    else:
        reply_text = _prompt_for_state(state, lang, slots, role)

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
