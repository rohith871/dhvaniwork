from datetime import date, timedelta
import json
import logging
import re
from typing import Any
import psycopg
from app.config import settings
from app.services.matcher import search_top_k_jobs
from app.services.voice import call_groq_extract_and_reply, to_native
from app.services.textnorm import clean_slot, known_state, same_state, state_conflict, strip_particles, has_indic
from app.services.native_prompts import NATIVE, NATIVE_OWNER, EN_END, EN_RETRY_END, EN_LANG_REASK, msg, sms
from app.services.trust import HIDE_AT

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


LANGS = ("en", "hi", "te", "ml")
END_STATES = ("APPLIED_END", "POSTED_END", "COMPLAINT_END")

# How each language name can come back from speech-to-text. Whisper often writes a short
# one-word answer in the WRONG script (e.g. "Hindi" as Telugu letters, "Telugu" as Kannada),
# so every spelling is listed explicitly and these always win over script guessing.
_LANG_WORDS = {
    "te": ("telugu", "telgu", "telagu", "telegu", "tellugu", "teluga",
           "తెలుగు", "తెలుగూ", "తెలుగ", "తెలగు",
           "तेलुगु", "तेलुगू", "तेलगु", "तेलगू", "तेलुगू",
           "തെലുങ്ക്", "തെലുഗു", "തെലുങ്ക", "തെലുഗ്",
           "ತೆಲುಗು", "தெலுங்கு", "తెలుగులో"),
    "ml": ("malayalam", "malayalm", "malayali", "malyalam", "malayalm", "mallu",
           "മലയാളം", "മലയാള", "മലയാളത്തിൽ",
           "मलयालम", "मलयालम्", "మలయాళం", "మలయాళ", "ಮಲಯಾಳಂ", "மலையாளம்"),
    "hi": ("hindi", "hindhi", "hindee",
           "हिंदी", "हिन्दी", "హిందీ", "ഹിന്ദി", "ಹಿಂದಿ", "இந்தி"),
    "en": ("english", "inglish", "angrezi", "angrejhi",
           "अंग्रेज़ी", "अंग्रेजी", "इंग्लिश", "ఇంగ్లీష్", "ఇంగ్లీషు", "ఆంగ్లం",
           "ഇംഗ്ലീഷ്", "ಇಂಗ್ಲಿಷ್", "ஆங்கிலம்"),
}

# Script -> language, used only when the caller answered in their own language without naming it.
_SCRIPT_RANGES = (
    (0x0900, 0x097F, "hi"),   # Devanagari
    (0x0C00, 0x0C7F, "te"),   # Telugu
    (0x0D00, 0x0D7F, "ml"),   # Malayalam
    (0x0C80, 0x0CFF, "te"),   # Kannada letters: Whisper's usual mistake for Telugu speech
)


def _explicit_language(text: str, use_script: bool = False) -> str | None:
    """Language the caller named (or, with use_script, answered in). None if unclear."""
    low = text.strip().lower()
    if not low:
        return None
    # If the caller names several languages ("Hindi or Telugu"), the one said first wins.
    best: tuple[int, str] | None = None
    for code, words in _LANG_WORDS.items():
        for w in words:
            pos = low.find(w)
            if pos != -1 and (best is None or pos < best[0]):
                best = (pos, code)
    if best:
        return best[1]
    if low.strip(" .,!?") in ("te", "ml", "en"):   # "hi" is deliberately not here: it means "hello"
        return low.strip(" .,!?")
    from difflib import get_close_matches  # Whisper mishears: "telagu", "malayalam.", "hindhi"
    for tok in re.findall(r"[a-z]+", low):
        if len(tok) < 4:
            continue
        for code, words in _LANG_WORDS.items():
            if get_close_matches(tok, [w for w in words if w.isascii()], n=1, cutoff=0.78):
                return code
    if use_script:  # caller answered in their own language/script
        for ch in low:
            o = ord(ch)
            for lo, hi_, code in _SCRIPT_RANGES:
                if lo <= o <= hi_:
                    return code
    return None


_LANG_FILLER = {"please", "in", "speak", "language", "change", "switch", "to", "me", "with", "only", "use", "talk",
                "the", "i", "want", "can", "you", "let", "us", "continue", "bhasha", "bhasa", "bhasha", "भाषा", "దయచేసి"}


def _language_request(text: str) -> str | None:
    """Mid-call: caller says just a language name ('Hindi', 'Telugu please') to switch.
    A longer sentence that merely contains a language word is NOT a switch request."""
    code = _explicit_language(text)
    if not code:
        return None
    toks = [t.strip(" .,!?;:।\"'").lower() for t in text.split()]
    content = [t for t in toks if t and t not in _LANG_FILLER]
    return code if len(content) <= 2 else None


def _detect_language(text: str, current_lang: str) -> str:
    return _explicit_language(text) or current_lang or "en"


# ---------------------------------------------------------------------------
# Answer validation: the agent only moves to the next question after a usable answer.
# ---------------------------------------------------------------------------
_NOISE = {
    "thank you", "thanks", "thank you very much", "thanks for watching", "thank you for watching", "you", "bye",
    "bye bye", "okay", "ok", "uh", "um", "hmm", "mm", "huh", "so", "yeah", "yes", "no", "hello", "hi",
    "धन्यवाद", "ధన్యవాదాలు", "നന്ദി",
}


def _is_noise(text: str) -> bool:
    """True for empty text, punctuation/digits only, or typical Whisper hallucinations on silence."""
    t = " ".join(re.sub(r"[^\w\s]", " ", str(text or "").lower()).split())
    if not t or t in _NOISE:
        return True
    return sum(1 for c in t if c.isalpha()) < 2


def _text_slot(name: str, nlu, text: str, retries: int) -> str | None:
    """Validated value for a free-text question, or None (= ask the same question again)."""
    if _is_noise(text):
        return None
    v = _slot_value(nlu(), text)
    if _is_noise(v):
        return None
    if name == "ASK_STATE" and retries < 1 and not (known_state(v) or known_state(text)):
        return None  # not a recognisable Indian state: ask once more, then accept what we heard
    return v


def _is_complaint_trigger(text: str) -> bool:
    """Worker pressed 0 (keypad) or said 'complaint'."""
    t = text.strip().lower()
    if re.fullmatch(r"(?:dtmf[\s:_-]*|press[\s]*|dial[\s]*|key[\s]*)?0", t):
        return True
    words = t.split()
    return len(words) <= 4 and any(w in t for w in ("complaint", "complain", "shikayat", "शिकायत", "ఫిర్యాదు", "പരാതി"))


def _slot_value(groq_data: dict | None, text: str) -> str:
    v = (groq_data or {}).get("extracted_value")
    if isinstance(v, str) and 1 <= len(v.strip()) <= 60 and len(v.split()) <= 5:
        return clean_slot(v)
    return strip_particles(clean_slot(text))


_MORNING = {"morning", "subah", "subha", "savere", "सुबह", "सवेरे", "ఉదయం", "udayam", "രാവിലെ", "raavile"}
_AFTERNOON = {"afternoon", "noon", "dopahar", "दोपहर", "మధ్యాహ్నం", "madhyahnam", "ഉച്ച", "ഉച്ചയ്ക്ക്"}
_EVENING = {"evening", "night", "shaam", "sham", "शाम", "रात", "సాయంత్రం", "sayantram", "రాత్రి", "വൈകുന്നേരം", "രാത്രി"}


def _tokens(text: str) -> list[str]:
    return [t.strip(" .,!?;:।\"'") for t in str(text or "").lower().split() if t.strip(" .,!?;:।\"'")]


def _parse_time(text: str) -> str | None:
    """HH:MM (24h) or None when no start time can be heard. Never guesses a default."""
    low = str(text or "").strip().lower().replace(".", "")
    toks = set(_tokens(low))
    period = None
    if toks & _MORNING:
        period = "am"
    elif toks & (_AFTERNOON | _EVENING):
        period = "pm"
    m = re.search(r"\b(\d{1,2})(?:[:\s](\d{2}))?\s*(am|pm)?\b", low)
    if m:
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3) or period
    else:
        h, mi, ap = None, 0, period
        for t in _tokens(low):                       # "eight", "ఎనిమిది", "आठ"
            n = _NUM.get(t)
            if n and 1 <= n <= 12:
                h = n
                break
    if h is None:
        if period == "am":
            return "08:00"
        if period == "pm":
            return "17:00" if toks & _EVENING else "14:00"
        return None
    if ap == "pm" and h < 12:
        h += 12
    elif ap == "am" and h == 12:
        h = 0
    elif ap is None and 1 <= h <= 6:                  # nobody starts a labour shift at 3 in the night
        h += 12
    if 0 <= h <= 23 and 0 <= mi <= 59:
        return f"{h:02d}:{mi:02d}"
    return None


_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "ek": 1, "do": 2, "teen": 3, "char": 4, "panch": 5, "paanch": 5, "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
        "okati": 1, "rendu": 2, "moodu": 3, "naalugu": 4, "aidu": 5, "aaru": 6, "edu": 7, "enimidi": 8, "tommidi": 9, "padi": 10,
        "onnu": 1, "randu": 2, "moonnu": 3, "naalu": 4, "anchu": 5, "aaru ": 6, "ezhu": 7, "ettu": 8, "ombathu": 9, "pathu": 10,
        "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
        "ఒకటి": 1, "ఒక్కరు": 1, "ఇద్దరు": 2, "ముగ్గురు": 3, "నలుగురు": 4, "ఐదుగురు": 5, "ఆరుగురు": 6, "ఏడుగురు": 7, "ఎనిమిదిమంది": 8, "పదిమంది": 10, "ముగ్గురూ": 3, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5, "ఆరు": 6, "ఏడు": 7, "ఎనిమిది": 8, "తొమ్మిది": 9, "పది": 10,
        "ഒന്ന്": 1, "രണ്ട്": 2, "മൂന്ന്": 3, "നാല്": 4, "അഞ്ച്": 5, "ആറ്": 6, "ഏഴ്": 7, "എട്ട്": 8, "ഒമ്പത്": 9, "പത്ത്": 10}
_ML_ROUND = {"നൂറ": 100, "ഇരുനൂറ": 200, "മുന്നൂറ": 300, "നാനൂറ": 400, "അഞ്ഞൂറ": 500, "അറുനൂറ": 600, "എഴുനൂറ": 700,
             "എണ്ണൂറ": 800, "തൊള്ളായിരം": 900, "ആയിരം": 1000}
_HUNDRED = {"hundred", "hundreds", "sau", "vanda", "vandalu", "noorru", "nooru", "सौ", "వంద", "వందలు", "നൂറ്", "നൂറു"}
_THOUSAND = {"thousand", "hazaar", "hazar", "veyyi", "veyi", "aayiram", "हज़ार", "हजार", "వెయ్యి", "వేయి", "ആയിരം"}


def _parse_positive_int(text: str) -> int | None:
    match = re.search(r"\b(\d{1,6})\b", text.replace(",", ""))
    if match:
        val = int(match.group(1))
        return val if val > 0 else None
    total = cur = 0
    seen = False
    for tok in [t.strip(" .,!?;:।") for t in text.lower().split()]:
        stem = tok.rstrip("\u0d4d\u0d41")  # Malayalam fused hundreds: എണ്ണൂറ് / എണ്ണൂറ്
        if stem in _ML_ROUND:
            total += _ML_ROUND[stem]; seen = True
            continue
        pre = next((tok[: -len(h)] for h in _HUNDRED if tok.endswith(h) and tok[: -len(h)] in _NUM), None)
        if pre:  # fused "ఎనిమిదివందలు"
            cur += _NUM[pre] * 100; seen = True
            continue
        if tok in _NUM:
            cur += _NUM[tok]; seen = True
        elif tok in _HUNDRED:
            cur = (cur or 1) * 100; seen = True
        elif tok in _THOUSAND:
            total += (cur or 1) * 1000; cur = 0; seen = True
    return (total + cur) or None if seen else None


def _parse_option_number(text: str) -> int | None:
    """Parse option number 1, 2, or 3 from digits, spoken numbers, and regional words."""
    low = text.strip().lower()

    # Check for direct single digit
    m = re.search(r"\b([1-9])\b", low)
    if m:
        return int(m.group(1))

    opt1_tokens = {
        "one", "first", "1st", "ek", "pahla", "pehla", "pahli", "pehli",
        "okati", "modati", "modatidi", "onnu", "onnamathethu", "aadyathethu", "onnamath", "एक", "ఒకటి", "ഒന്ന്"
    }
    opt2_tokens = {
        "two", "second", "2nd", "do", "doosra", "dusra", "doosri", "dusri",
        "rendu", "rendava", "rendavadi", "randu", "randamathethu", "randamath", "दो", "రెండు", "രണ്ട്"
    }
    opt3_tokens = {
        "three", "third", "3rd", "teen", "teesra", "teesri",
        "moodu", "moodava", "moodavadi", "moonnu", "moonnamathethu", "moonnamath", "तीन", "మూడు", "മൂന്ന്"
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


_YES = {"yes", "y", "haan", "ha", "han", "avunu", "undhi", "undu", "athe", "ok", "okay", "sure", "1", "book",
        "confirm", "apply", "हाँ", "हां", "जी", "ठीक", "అవును", "ఉంది", "సరే", "അതെ", "ഉണ്ട്", "ശരി"}
_NO = {"no", "n", "naa", "nahi", "nahin", "kaadhu", "ledu", "illa", "0", "cancel", "decline",
       "नहीं", "नही", "ना", "కాదు", "లేదు", "ఇల్లు", "ഇല്ല", "അല്ല"}


def _parse_yes_no(text: str) -> bool | None:
    low = re.sub(r"[.,!?।]", " ", text.strip().lower())
    words = low.split()
    if any(w in _NO for w in words):
        return False
    if any(w in _YES for w in words):
        return True
    return None


_TODAY = {"today", "aaj", "eeroju", "innu", "आज", "ఈరోజు", "ఇవాళ", "ഇന്ന്"}
_TOMORROW = {"tomorrow", "kal", "repu", "nale", "कल", "రేపు", "നാളെ"}
_DAY_AFTER = {"parson", "parsoon", "ellundi", "mattannal", "परसों", "ఎల్లుండి", "മറ്റന്നാൾ"}
_MONTHS = {"january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4, "may": 5,
           "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
           "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12}


def _mk_date(y: int, m: int, d: int) -> str | None:
    try:
        dt = date(y, m, d)
    except ValueError:
        return None
    return dt.isoformat() if dt >= date.today() else None   # a past date is not a booking


def _parse_work_date(text: str) -> str | None:
    """ISO date or None when no usable date was said. Never defaults to today."""
    low = str(text or "").strip().lower()
    if not low:
        return None
    words = set(_tokens(low)) | set(re.findall(r"[a-z]+", low))
    today = date.today()
    if "day after tomorrow" in low or words & _DAY_AFTER:
        return (today + timedelta(days=2)).isoformat()
    if words & _TODAY:
        return today.isoformat()
    if words & _TOMORROW:
        return (today + timedelta(days=1)).isoformat()
    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", low)
    if m:
        return _mk_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"\b(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2,4}))?\b", low)
    if m:
        y = int(m.group(3)) if m.group(3) else today.year
        y += 2000 if y < 100 else 0
        return _mk_date(y, int(m.group(2)), int(m.group(1)))
    mon = next((_MONTHS[w] for w in re.findall(r"[a-z]+", low) if w in _MONTHS), None)
    if mon:
        nums = [int(n) for n in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", low)]
        if nums:
            return _mk_date(today.year, mon, nums[0])
    return None


def _parse_wage(text: str) -> int | None:
    v = _parse_positive_int(str(text or ""))
    return v if v is not None and 50 <= v <= 100000 else None


def _parse_seats(text: str) -> int | None:
    v = _parse_positive_int(str(text or ""))
    return v if v is not None and 1 <= v <= 1000 else None


def _select_job_text(lang: str, jobs: list[dict]) -> str:
    """The numbered list of jobs the agent reads out, in the caller's language."""
    if lang not in ("hi", "te", "ml"):
        lines = ["Top local jobs available:"]
        for idx, job in enumerate(jobs, start=1):
            open_s = job.get("open_seats", int(job.get("seats_total", 1)) - int(job.get("seats_filled", 0)))
            lines.append(
                f"Option {idx}: {job['work_type']} in {job['area']}, {job['district']} "
                f"({open_s} of {job['seats_total']} seats open), "
                f"Rs {job['wage_per_day']}/day at {str(job.get('start_time', '08:00'))[:5]}."
            )
        lines.append("Say option number 1, 2, or 3.")
        return " ".join(lines)
    head = {"hi": "ये काम उपलब्ध हैं। ", "te": "ఈ పనులు అందుబాటులో ఉన్నాయి. ", "ml": "ഈ ജോലികൾ ലഭ്യമാണ്. "}[lang]
    tail = {"hi": " विकल्प नंबर 1, 2 या 3 बोलें।", "te": " ఎంపిక నంబర్ 1, 2 లేదా 3 చెప్పండి.", "ml": " ഓപ്ഷൻ നമ്പർ 1, 2 അല്ലെങ്കിൽ 3 പറയുക."}[lang]
    parts = []
    for i, j in enumerate(jobs, 1):
        o = j.get("open_seats", int(j.get("seats_total", 1)) - int(j.get("seats_filled", 0)))
        parts.append({"hi": f"विकल्प {i}: {j['area']} में {j['work_type']}, {o} सीट खाली, {j['wage_per_day']} रुपये प्रतिदिन।",
                      "te": f"ఎంపిక {i}: {j['area']} లో {j['work_type']}, {o} ఖాళీలు, రోజుకు {j['wage_per_day']} రూపాయలు.",
                      "ml": f"ഓപ്ഷൻ {i}: {j['area']}-ൽ {j['work_type']}, {o} ഒഴിവുകൾ, ദിവസം {j['wage_per_day']} രൂപ."}[lang])
    return head + " ".join(parts) + tail


def _native_dynamic(lang, state, slots, event, had_custom, role):
    """Fixed native-script sentences for the key confirmations (no dependency on Groq)."""
    if lang not in ("hi", "te", "ml"):
        return None
    jobs = slots.get("matched_jobs") or []
    sj = slots.get("selected_job") or (jobs[0] if jobs else {})
    et = (event or {}).get("type")
    area, wt = sj.get("area"), sj.get("work_type")
    wage = sj.get("wage_per_day")
    yn = {"hi": ("हाँ", "नहीं"), "te": ("ఉంది", "లేదు"), "ml": ("ഉണ്ട്", "ഇല്ല")}[lang]
    food = yn[0] if slots.get("food_provided") else yn[1]
    trans = yn[0] if slots.get("transport_provided") else yn[1]
    if et == "seat_booked":
        rem = event.get("open_seats_remaining")
        return {"hi": f"आपकी सीट बुक हो गई है: {area} में {wt}, {sj.get('work_date')}, {wage} रुपये प्रतिदिन। बचे हुए खाली स्थान: {rem}। {msg('COMPLAINT_HINT', lang)} धन्यवाद।",
                "te": f"మీ సీటు బుక్ అయింది: {area} లో {wt}, {sj.get('work_date')}, రోజుకు {wage} రూపాయలు. మిగిలిన ఖాళీలు {rem}. {msg('COMPLAINT_HINT', lang)} ధన్యవాదాలు.",
                "ml": f"നിങ്ങളുടെ സീറ്റ് ബുക്ക് ചെയ്തു: {area}-ൽ {wt}, {sj.get('work_date')}, ദിവസം {wage} രൂപ. ബാക്കി ഒഴിവുകൾ {rem}. {msg('COMPLAINT_HINT', lang)} നന്ദി."}[lang]
    if et == "job_posted":
        a, st, n, w = slots.get("area"), slots.get("state"), event.get("seats_total"), event.get("work_type")
        return {"hi": f"{a}, {st} में {w} का काम {n} सीटों के साथ पोस्ट हो गया। पास के मजदूरों को सूचना भेजी जा रही है। धन्यवाद।",
                "te": f"{a}, {st} లో {w} పని {n} ఖాళీలతో పోస్ట్ అయింది. దగ్గర్లోని కూలీలకు సమాచారం పంపుతున్నాం. ధన్యవాదాలు.",
                "ml": f"{a}, {st}-ൽ {w} ജോലി {n} ഒഴിവുകളോടെ പോസ്റ്റ് ചെയ്തു. അടുത്തുള്ള തൊഴിലാളികളെ അറിയിക്കുന്നു. നന്ദി."}[lang]
    if had_custom:
        return None
    if state == "SELECT_JOB" and jobs:
        return _select_job_text(lang, jobs)
    if state == "CONFIRM_APPLY" and sj:
        return {"hi": f"क्या आप {area} में {wt} के काम के लिए, {wage} रुपये प्रतिदिन पर आवेदन करना चाहते हैं? हाँ या नहीं बोलें।",
                "te": f"{area} లో {wt} పనికి, రోజుకు {wage} రూపాయలకు దరఖాస్తు చేయాలా? అవును లేదా కాదు అని చెప్పండి.",
                "ml": f"{area}-ൽ {wt} ജോലിക്ക്, ദിവസം {wage} രൂപയ്ക്ക് അപേക്ഷിക്കട്ടെ? അതെ അല്ലെങ്കിൽ ഇല്ല എന്ന് പറയുക."}[lang]
    if state == "CONFIRM_JOB":
        g = lambda k: slots.get(k)
        return {"hi": f"काम दर्ज करें: {g('work_type')}, {g('seats_total')} मजदूर, {g('area')}, {g('district')}, {g('state')}, {g('work_date')} को {g('start_time')} बजे, {g('wage_per_day')} रुपये प्रतिदिन, खाना {food}, आने-जाने की सुविधा {trans}। हाँ या नहीं बोलें।",
                "te": f"ఈ పనిని పోస్ట్ చేయాలా: {g('work_type')}, {g('seats_total')} కూలీలు, {g('area')}, {g('district')}, {g('state')}, {g('work_date')} న {g('start_time')} కు, రోజుకు {g('wage_per_day')} రూపాయలు, భోజనం {food}, రవాణా {trans}. అవును లేదా కాదు అని చెప్పండి.",
                "ml": f"ഈ ജോലി പോസ്റ്റ് ചെയ്യട്ടെ: {g('work_type')}, {g('seats_total')} തൊഴിലാളികൾ, {g('area')}, {g('district')}, {g('state')}, {g('work_date')} ന് {g('start_time')} ന്, ദിവസം {g('wage_per_day')} രൂപ, ഭക്ഷണം {food}, യാത്രാസൗകര്യം {trans}. അതെ അല്ലെങ്കിൽ ഇല്ല എന്ന് പറയുക."}[lang]
    if state == "APPLIED_END" and role == "worker" and not event:
        return msg("NO_JOBS", lang)
    return None



def _prompt_for_state(state: str, lang: str, slots: dict[str, Any], role: str = "worker") -> str:
    if state in ("APPLIED_END", "POSTED_END"):
        return NATIVE.get(lang, {}).get("END", EN_END)
    if state == "SELECT_JOB":
        jobs = slots.get("matched_jobs", [])
        if not jobs:
            return msg("NO_JOBS", lang)

        return _select_job_text(lang, jobs)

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

    if role == "owner" and state in NATIVE_OWNER.get(lang, {}):
        return NATIVE_OWNER[lang][state]
    if state in NATIVE.get(lang, {}):
        return NATIVE[lang][state]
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


def _register_complaint(conn, *, session_id, phone, sess, slots, language_hint):
    """Worker pressed 0: register a complaint against the employer of their latest booked job."""
    lang = sess["language"] if sess["language"] in LANGS else (language_hint or "en")
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT a.id AS application_id, j.work_type, j.area,
                   o.phone AS employer_phone, w.phone AS worker_phone
            FROM applications a
            JOIN jobs j ON j.id = a.job_id
            JOIN users o ON o.id = j.owner_id
            JOIN users w ON w.id = a.worker_id
            WHERE w.phone = %s AND a.status IN ('hired', 'completed')
            ORDER BY COALESCE(a.hired_at, a.applied_at) DESC
            LIMIT 1
            """,
            (phone,),
        )
        row = cur.fetchone()
        event: dict[str, Any]
        if not row:
            text = msg("COMPLAINT_NONE", lang)
            event = {"type": "complaint_none"}
        else:
            cur.execute(
                """
                INSERT INTO complaints (application_id, employer_phone, worker_phone, kind, work_type)
                VALUES (%s::uuid, %s, %s, 'not_paid', %s)
                ON CONFLICT (application_id, kind) DO NOTHING
                RETURNING id
                """,
                (row["application_id"], row["employer_phone"], row["worker_phone"], row["work_type"]),
            )
            filed = cur.fetchone() is not None
            cur.execute(
                "SELECT COUNT(DISTINCT worker_phone) AS n FROM complaints WHERE employer_phone = %s",
                (row["employer_phone"],),
            )
            hidden = int(cur.fetchone()["n"]) >= HIDE_AT
            text = msg("COMPLAINT_OK" if filed else "COMPLAINT_DUP", lang, work_type=row["work_type"], area=row["area"])
            if filed:
                cur.execute(
                    "INSERT INTO sms_logs (recipient_phone, role, message) VALUES (%s, 'worker', %s)",
                    (phone, sms("WORKER_COMPLAINT", lang, work_type=row["work_type"], area=row["area"])),
                )
            event = {"type": "complaint_filed" if filed else "complaint_duplicate",
                     "application_id": str(row["application_id"]), "kind": "not_paid", "employer_hidden": hidden}
        slots["complaint"] = event
        cur.execute(
            """
            UPDATE call_sessions
            SET state = 'COMPLAINT_END', language = %s, retry_count = 0,
                slots_json = %s::jsonb, status = 'completed', updated_at = now()
            WHERE session_id = %s
            """,
            (lang, json.dumps(slots, default=str), session_id),
        )
    if lang in ("hi", "te", "ml"):
        text = to_native(text, lang)
    return {
        "session_id": session_id, "phone": phone, "role": "worker", "state": "COMPLAINT_END",
        "language": lang, "retry_count": 0, "status": "completed",
        "reply_text": text, "slots": slots, "event": event,
    }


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

    if sess["state"] in END_STATES:  # old finished session: start over
        keep = {k: v for k, v in dict(sess["slots_json"] or {}).items()
                if k in ("name", "skill", "state", "district", "area", "language")}
        sess = dict(sess)
        sess.update(state="GREETING", retry_count=0, slots_json=keep)

    state: str = sess["state"]
    retries: int = int(sess["retry_count"] or 0)
    slots: dict[str, Any] = dict(sess["slots_json"] or {})
    clean_text = transcript.strip()
    valid_step = False
    event_created: dict[str, Any] | None = None
    custom_reply: str | None = None

    # A worker who dials 0 (or says "complaint") at ANY point gets a complaint registered.
    if role == "worker" and _is_complaint_trigger(clean_text):
        return _register_complaint(conn, session_id=session_id, phone=phone, sess=sess,
                                   slots=slots, language_hint=language_hint)

    # Groq is only asked when the plain rules cannot decide (keeps every turn fast on a phone line).
    _nlu_box: dict[str, Any] = {}

    def nlu() -> dict | None:
        if "v" not in _nlu_box:
            _nlu_box["v"] = call_groq_extract_and_reply(
                role=role, state=state, language=lang or language_hint or "en",
                transcript=clean_text, slots=slots,
            )
        return _nlu_box["v"]

    def nlu_value() -> str:
        return str((nlu() or {}).get("extracted_value") or "")

    # ---- Language resolution -------------------------------------------------------------
    # GREETING: the caller says (or just speaks) their language. Afterwards the language only
    # changes if they explicitly ask for another one ("Hindi please").
    language_switched = False
    lang: str | None
    if state == "GREETING":
        lang = _explicit_language(clean_text, use_script=True)
    else:
        lang = sess["language"] or language_hint or "en"
        asked = _language_request(clean_text)
        if asked and asked != lang:
            lang, language_switched = asked, True
            slots["language"] = lang

    if state == "GREETING" and not lang:
        guess = (nlu() or {}).get("detected_language") if not _is_noise(clean_text) else None
        if guess in ("hi", "te", "ml"):
            lang = guess
        elif retries >= 1:  # already asked twice: carry on in English
            lang = "en"

    if language_switched:
        valid_step = True  # just re-ask the current question in the new language

    elif state == "GREETING" and not lang:  # language not caught: ask again (UI repeats the 4-language prompt)
        lang = "en"
        custom_reply = EN_LANG_REASK
        valid_step = False

    elif state == "GREETING":
        slots["language"] = lang
        state = "ASK_NAME" if role == "worker" else "ASK_WORK_TYPE"
        valid_step = True

    elif role == "worker":
        if state == "ASK_NAME":
            v = _text_slot(state, nlu, clean_text, retries)
            if v:
                slots["name"] = v
                state = "ASK_SKILL"
                valid_step = True
        elif state == "ASK_SKILL":
            v = _text_slot(state, nlu, clean_text, retries)
            if v:
                slots["skill"] = v
                state = "ASK_STATE"
                valid_step = True
        elif state == "ASK_STATE":
            v = _text_slot(state, nlu, clean_text, retries)
            if v:
                slots["state"] = v
                state = "ASK_DISTRICT"
                valid_step = True
        elif state == "ASK_DISTRICT":
            v = _text_slot(state, nlu, clean_text, retries)
            if v:
                slots["district"] = v
                state = "ASK_AREA"
                valid_step = True
        elif state == "ASK_AREA":
            v = _text_slot(state, nlu, clean_text, retries)
            if v:
                slots["area"] = v
                state = "ASK_DATE"
                valid_step = True
        elif state == "ASK_DATE":
            d = _parse_work_date(clean_text) or (None if _is_noise(clean_text) else _parse_work_date(nlu_value()))
            if d:
                slots["work_date"] = d
                state = "ASK_TIME"
                valid_step = True
        elif state == "ASK_TIME":
            t = _parse_time(clean_text) or (None if _is_noise(clean_text) else _parse_time(nlu_value()))
            if t:
                slots["start_time"] = t
                state = "ASK_WAGE"
                valid_step = True
        elif state == "ASK_WAGE":
            wage = _parse_wage(clean_text) or _parse_wage(nlu_value())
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
            if choice is None and not _is_noise(clean_text):
                choice = _parse_option_number(nlu_value())

            jobs = slots.get("matched_jobs", [])
            if choice is not None and 1 <= choice <= len(jobs):
                slots["selected_job"] = jobs[choice - 1]
                slots["selected_job_id"] = str(jobs[choice - 1]["id"])
                state = "CONFIRM_APPLY"
                valid_step = True
        elif state == "CONFIRM_APPLY":
            ans = _parse_yes_no(clean_text)
            if ans is None and not _is_noise(clean_text):
                ans = _parse_yes_no(nlu_value())

            if ans is True:
                selected_job = slots.get("selected_job") or {}
                job_id = selected_job.get("id") or slots.get("selected_job_id")

                # Lock the job row in DB (and read the employer, who must be told about the booking)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT j.id, j.seats_total, j.seats_filled, j.status, j.state, j.district, j.area,
                               j.work_type, j.wage_per_day, j.work_date,
                               o.phone AS owner_phone, o.language AS owner_lang
                        FROM jobs j
                        JOIN users o ON o.id = j.owner_id
                        WHERE j.id = %s::uuid
                        FOR UPDATE OF j
                        """,
                        (job_id,),
                    )
                    job_db = cur.fetchone()

                worker_st = (slots.get("state") or "").strip().lower()
                job_st = (job_db.get("state") if job_db else "").strip().lower()
                cross_state_blocked = (
                    worker_st
                    and job_st
                    and state_conflict(worker_st, job_st)
                    and not slots.get("allow_cross_state", False)
                )

                if cross_state_blocked:
                    state = "APPLIED_END"
                    custom_reply = msg("CROSS_STATE", lang)
                    valid_step = True
                elif not job_db or job_db["seats_filled"] >= job_db["seats_total"] or job_db["status"] != "open":
                    # ZERO OPEN SEATS REMAINING
                    rem = [j for j in slots.get("matched_jobs", []) if str(j.get("id")) != str(job_id)]
                    slots["matched_jobs"] = rem
                    if rem:
                        slots.pop("selected_job", None)
                        state = "SELECT_JOB"
                        custom_reply = msg("SEATS_FULL", lang) + " " + _select_job_text(lang, rem)
                    else:
                        state = "APPLIED_END"
                        custom_reply = msg("SEATS_FULL_END", lang)
                    valid_step = True
                else:
                    worker_id = _upsert_user(conn, phone, "worker", lang, slots)
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT status FROM applications WHERE job_id = %s::uuid AND worker_id = %s::uuid",
                            (job_id, worker_id),
                        )
                        prior = cur.fetchone()

                    if prior and prior["status"] in ("hired", "completed"):
                        # same worker calling again for a job they already hold: never use a second seat
                        state = "APPLIED_END"
                        valid_step = True
                        custom_reply = msg("ALREADY_BOOKED", lang, work_type=job_db["work_type"], area=job_db["area"])
                    else:
                        # REAL DATABASE SEAT BOOKING TRANSACTION
                        new_filled = int(job_db["seats_filled"]) + 1
                        total_seats = int(job_db["seats_total"])
                        new_job_status = "matched" if new_filled >= total_seats else "open"
                        open_seats_remaining = total_seats - new_filled
                        worker_name = slots.get("name") or phone
                        owner_lang = job_db["owner_lang"] if job_db["owner_lang"] in LANGS else "en"
                        fmt = dict(work_type=job_db["work_type"], area=job_db["area"],
                                   work_date=str(job_db["work_date"]), wage=job_db["wage_per_day"])

                        with conn.cursor() as cur:
                            # 1. Increment seats_filled and update job status
                            cur.execute(
                                "UPDATE jobs SET seats_filled = %s, status = %s WHERE id = %s::uuid",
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

                            # 4. SMS to the worker (their language) ...
                            cur.execute(
                                "INSERT INTO sms_logs (recipient_phone, role, message) VALUES (%s, 'worker', %s)",
                                (phone, sms("WORKER_BOOKED", lang, left=open_seats_remaining, **fmt)),
                            )
                            # ... and to the EMPLOYER (their language): a worker has applied and booked
                            cur.execute(
                                "INSERT INTO sms_logs (recipient_phone, role, message) VALUES (%s, 'owner', %s)",
                                (job_db["owner_phone"],
                                 sms("OWNER_APPLIED", owner_lang, worker=worker_name, worker_phone=phone,
                                     filled=new_filled, total=total_seats, **fmt)),
                            )
                            if new_filled >= total_seats:
                                cur.execute(
                                    "INSERT INTO sms_logs (recipient_phone, role, message) VALUES (%s, 'owner', %s)",
                                    (job_db["owner_phone"], sms("OWNER_FULL", owner_lang, total=total_seats, **fmt)),
                                )

                        event_created = {
                            "type": "seat_booked",
                            "application_id": str(app_row["id"]),
                            "job_id": str(job_id),
                            "worker_id": str(worker_id),
                            "seats_filled": new_filled,
                            "seats_total": total_seats,
                            "open_seats_remaining": open_seats_remaining,
                            "status": "hired",
                            "employer_notified": True,
                        }
                        slots["application_id"] = str(app_row["id"])
                        slots["job_id"] = str(job_id)
                        slots["worker_id"] = str(worker_id)
                        slots["booking_status"] = "hired"
                        state = "APPLIED_END"
                        valid_step = True

                        custom_reply = (
                            f"Seat booked for {job_db['work_type']} in {job_db['area']}, {job_db['state']} "
                            f"on {job_db['work_date']} at Rs {job_db['wage_per_day']}/day. "
                            f"Remaining open seats: {open_seats_remaining}. The employer has been informed. "
                            f"{msg('COMPLAINT_HINT', 'en')} Thank you."
                        )

            elif ans is False:
                state = "SELECT_JOB"
                valid_step = True
                custom_reply = msg("BOOKING_CANCELLED", lang) + " " + _select_job_text(lang, slots.get("matched_jobs", []))

    elif role == "owner":
        if state == "ASK_WORK_TYPE":
            v = _text_slot(state, nlu, clean_text, retries)
            if v:
                slots["work_type"] = v
                state = "ASK_SEATS_TOTAL"
                valid_step = True
        elif state == "ASK_SEATS_TOTAL":
            seats = _parse_seats(clean_text) or _parse_seats(nlu_value())
            if seats is not None:
                slots["seats_total"] = seats
                state = "ASK_STATE"
                valid_step = True
        elif state == "ASK_STATE":
            v = _text_slot(state, nlu, clean_text, retries)
            if v:
                slots["state"] = v
                state = "ASK_DISTRICT"
                valid_step = True
        elif state == "ASK_DISTRICT":
            v = _text_slot(state, nlu, clean_text, retries)
            if v:
                slots["district"] = v
                state = "ASK_AREA"
                valid_step = True
        elif state == "ASK_AREA":
            v = _text_slot(state, nlu, clean_text, retries)
            if v:
                slots["area"] = v
                state = "ASK_DATE"
                valid_step = True
        elif state == "ASK_DATE":
            d = _parse_work_date(clean_text) or (None if _is_noise(clean_text) else _parse_work_date(nlu_value()))
            if d:
                slots["work_date"] = d
                state = "ASK_TIME"
                valid_step = True
        elif state == "ASK_TIME":
            t = _parse_time(clean_text) or (None if _is_noise(clean_text) else _parse_time(nlu_value()))
            if t:
                slots["start_time"] = t
                state = "ASK_WAGE"
                valid_step = True
        elif state == "ASK_WAGE":
            wage = _parse_wage(clean_text) or _parse_wage(nlu_value())
            if wage is not None:
                slots["wage_per_day"] = wage
                state = "ASK_FOOD"
                valid_step = True
        elif state == "ASK_FOOD":
            ans = _parse_yes_no(clean_text)
            if ans is None and not _is_noise(clean_text):
                ans = _parse_yes_no(nlu_value())
            if ans is not None:
                slots["food_provided"] = ans
                state = "ASK_TRANSPORT"
                valid_step = True
        elif state == "ASK_TRANSPORT":
            ans = _parse_yes_no(clean_text)
            if ans is None and not _is_noise(clean_text):
                ans = _parse_yes_no(nlu_value())
            if ans is not None:
                slots["transport_provided"] = ans
                state = "CONFIRM_JOB"
                valid_step = True
        elif state == "CONFIRM_JOB":
            ans = _parse_yes_no(clean_text)
            if ans is None and not _is_noise(clean_text):
                ans = _parse_yes_no(nlu_value())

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
                            f"DhvaniWork: Job '{job_row['work_type']}' posted in {job_row['area']}, {job_row['state']} with {job_row['seats_total']} open seats at ₹{job_row['wage_per_day']}/day. You will get an SMS each time a worker applies.",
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

                custom_reply = (
                    f"Job posted successfully for {job_row['work_type']} in {slots.get('area')}, {slots.get('state')} "
                    f"with {job_row['seats_total']} open seats at Rs {slots.get('wage_per_day')}/day. "
                    f"Nearby workers are being notified. You will get an SMS when a worker applies."
                )
            elif ans is False:
                state = "ASK_WORK_TYPE"
                valid_step = True
                custom_reply = msg("JOB_CANCELLED", lang)

    if valid_step:
        retries = 0
    else:
        retries += 1
        if retries > settings.max_state_retries:
            state = "APPLIED_END" if role == "worker" else "POSTED_END"
            custom_reply = NATIVE.get(lang, {}).get("RETRY_END", EN_RETRY_END)

    session_status = "completed" if state in END_STATES else "active"

    if custom_reply:
        reply_text = custom_reply
    elif state == "APPLIED_END" and not event_created:
        reply_text = msg("NO_JOBS", lang)
    else:
        reply_text = _prompt_for_state(state, lang, slots, role)

    native_reply = _native_dynamic(lang, state, slots, event_created, bool(custom_reply), role)
    if native_reply:
        reply_text = native_reply

    # The caller did not answer the question: say so (in their language) and ask the SAME question again.
    if not valid_step and not custom_reply and state not in END_STATES and state != "GREETING":
        reply_text = msg("REASK", lang) + reply_text

    if lang in ("hi", "te", "ml"):
        reply_text = to_native(reply_text, lang)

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
