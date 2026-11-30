"""Text normalisation + fuzzy matching so spoken/typed values compare reliably."""
import re
import unicodedata
from difflib import SequenceMatcher

FILLER = {
    "in", "at", "near", "the", "my", "i", "am", "live", "from", "is", "it", "its", "to", "of",
    "name", "state", "district", "area", "town", "city", "work", "job", "please", "sir", "madam",
}

# canonical -> aliases (Latin + Devanagari + Telugu + Malayalam)
ALIASES = {
    "kerala": ["keralam", "केरल", "కేరళ", "కేరళం", "കേരളം", "കേരള"],
    "tamil nadu": ["tamilnadu", "तमिलनाडु", "తమిళనాడు", "തമിഴ്നാട്"],
    "karnataka": ["कर्नाटक", "కర్ణాటక", "കർണാടക"],
    "andhra pradesh": ["andhra", "आंध्र प्रदेश", "ఆంధ్రప్రదేశ్", "ആന്ധ്രാപ്രദേശ്"],
    "telangana": ["तेलंगाना", "తెలంగాణ", "തെലങ്കാന"],
    "maharashtra": ["महाराष्ट्र", "మహారాష్ట్ర", "മഹാരാഷ്ട്ര"],
    "west bengal": ["bengal", "पश्चिम बंगाल", "పశ్చిమ బెంగాల్", "പശ്ചിമ ബംഗാൾ"],
    "delhi": ["new delhi", "दिल्ली", "ఢిల్లీ", "ഡൽഹി"],
    "uttar pradesh": ["उत्तर प्रदेश", "ఉత్తర ప్రదేశ్", "ഉത്തർപ്രദേശ്"],
    "bihar": ["बिहार", "బీహార్", "ബിഹാർ", "ബീഹാർ"],
    "odisha": ["orissa", "ओडिशा", "ఒడిశా", "ഒഡീഷ"],
    "gujarat": ["गुजरात", "గుజరాత్", "ഗുജറാത്ത്"],
    "rajasthan": ["राजस्थान", "రాజస్థాన్", "രാജസ്ഥാൻ"],
    "thiruvananthapuram": ["trivandrum", "thiruvanathapuram", "tvm", "तिरुवनंतपुरम", "తిరువనంతపురం", "തിരുവനന്തപുരം"],
    "ernakulam": ["एर्नाकुलम", "ఎర్నాకుళం", "എറണാകുളം"],
    "kochi": ["cochin", "कोच्चि", "కొచ్చి", "കൊച്ചി"],
    "aluva": ["alwaye", "आलुवा", "ఆలువా", "ആലുവ"],
    "kazhakootam": ["kazhakkoottam", "kazhakuttam", "kazhakoottam", "കഴക്കൂട്ടം"],
    "kozhikode": ["calicut", "कोझिकोड", "కోజికోడ్", "കോഴിക്കോട്"],
    "hyderabad": ["हैदराबाद", "హైదరాబాద్", "ഹൈദരാബാദ്"],
    "bengaluru": ["bangalore", "बेंगलुरु", "బెంగళూరు", "ബെംഗളൂരു"],
    "chennai": ["madras", "चेन्नई", "చెన్నై", "ചെന്നൈ"],
    "mumbai": ["bombay", "मुंबई", "ముంబై", "മുംബൈ"],
}
_ALIAS_LOOKUP = {}
for _canon, _alts in ALIASES.items():
    _ALIAS_LOOKUP[_canon] = _canon
    for _a in _alts:
        _ALIAS_LOOKUP[_a.lower()] = _canon

SKILLS = {
    "construction": ["construction", "mason", "masonry", "mistri", "mistry", "building", "civil", "cement", "concrete", "brick",
                     "राजमिस्त्री", "निर्माण", "मिस्त्री", "తాపీ", "నిర్మాణ", "మేస్త్రీ", "മേസ്തിരി", "നിർമ്മാണ", "നിര്‍മ്മാണ"],
    "loading": ["load", "loader", "loading", "unloading", "hamali", "porter", "coolie", "लोडिंग", "हम्माली", "లోడింగ్", "హమాలీ", "ലോഡിംഗ്", "ചുമട്"],
    "painting": ["paint", "painter", "painting", "putty", "पेंट", "रंग", "పెయింట్", "పెయింటింగ్", "പെയിന്റ്", "പെയിന്റിംഗ്"],
    "helper": ["helper", "labour", "labor", "labourer", "laborer", "assistant", "unskilled", "general", "मजदूर", "हेल्पर", "కూలీ", "హెల్పర్", "സഹായി", "ഹെൽപ്പർ"],
    "plumbing": ["plumber", "plumbing", "pipe", "प्लंबर", "ప్లంబర్", "പ്ലംബർ"],
    "electrical": ["electrician", "electrical", "wiring", "इलेक्ट्रीशियन", "ఎలక్ట్రీషియన్", "ഇലക്ട്രീഷ്യൻ"],
    "carpentry": ["carpenter", "carpentry", "wood", "बढ़ई", "వడ్రంగి", "ആശാരി"],
    "cleaning": ["clean", "cleaner", "cleaning", "sweeper", "सफाई", "శుభ్రం", "ശുചീകരണം"],
    "driving": ["driver", "driving", "ड्राइवर", "డ్రైవర్", "ഡ്രൈവർ"],
}


def norm(text) -> str:
    """lowercase, strip punctuation/filler, collapse spaces (keeps native scripts)."""
    s = unicodedata.normalize("NFKC", str(text or "")).lower()
    s = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in s)  # keeps combining marks
    words = [w for w in s.split() if w not in FILLER]
    return " ".join(words)


def canon(text) -> str:
    n = norm(text)
    if n in _ALIAS_LOOKUP:
        return _ALIAS_LOOKUP[n]
    for alias, c in _ALIAS_LOOKUP.items():  # alias appearing inside a longer phrase
        if len(alias) >= 4 and alias in n:
            return c
    return n


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


try:
    from indic_transliteration import sanscript
    _SCHEMES = ((0x0900, 0x097F, sanscript.DEVANAGARI), (0x0C00, 0x0C7F, sanscript.TELUGU), (0x0D00, 0x0D7F, sanscript.MALAYALAM))
except Exception:  # library missing -> Latin-only matching
    sanscript = None
    _SCHEMES = ()


def has_indic(text: str) -> bool:
    return any(lo <= ord(c) <= hi for c in str(text or "") for lo, hi, _ in _SCHEMES)


def latinize(text) -> str:
    """Rough phonetic Latin form of Devanagari/Telugu/Malayalam text (identity for Latin)."""
    s = str(text or "")
    if not sanscript or not has_indic(s):
        return s.lower()
    out = []
    for run in re.findall(r"[\u0900-\u097F\u0C00-\u0C7F\u0D00-\u0D7F]+|[^\u0900-\u097F\u0C00-\u0C7F\u0D00-\u0D7F]+", s):
        scheme = next((sc for lo, hi, sc in _SCHEMES if lo <= ord(run[0]) <= hi), None)
        out.append(sanscript.transliterate(run, scheme, sanscript.ITRANS) if scheme else run)
    t = "".join(out).lower()
    t = re.sub(r"(.)\1+", r"\1", t)  # aa->a, tt->t ...
    return t


def _key(text) -> str:
    return re.sub(r"[^a-z0-9]", "", latinize(canon(text)))


def place_match(a, b) -> bool:
    ca, cb = canon(a), canon(b)
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    ka, kb = _key(a), _key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    if min(len(ka), len(kb)) >= 5 and (ka in kb or kb in ka):
        return True
    both_latin = not (has_indic(ca) or has_indic(cb))
    return _ratio(ka, kb) >= (0.82 if both_latin else 0.72)


STATES = ["andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat", "haryana",
          "himachal pradesh", "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra", "manipur",
          "meghalaya", "mizoram", "nagaland", "odisha", "punjab", "rajasthan", "sikkim", "tamil nadu", "telangana",
          "tripura", "uttar pradesh", "uttarakhand", "west bengal", "delhi", "jammu and kashmir", "ladakh",
          "puducherry", "chandigarh"]


def known_state(text) -> str | None:
    """Canonical Indian state for a spoken/typed value, or None if we can't tell."""
    c = canon(text)
    if c in STATES:
        return c
    n = norm(text)
    for st in sorted(STATES, key=len, reverse=True):
        if st in n:
            return st
    k = _key(text)
    if len(k) < 4:
        return None
    scored = sorted(((_ratio(k, _key(st)), st) for st in STATES), reverse=True)
    best, second = scored[0], scored[1]
    thr = 0.8 if not has_indic(str(text)) else 0.72
    return best[1] if best[0] >= thr and best[0] - second[0] >= 0.05 else None


def same_state(a, b) -> bool:
    return place_match(a, b)


def state_conflict(a, b) -> bool:
    """True only when BOTH are recognised states and they differ (unknown never blocks)."""
    ka, kb = known_state(a), known_state(b)
    return bool(ka and kb and ka != kb)


PARTICLES = {
    # Telugu
    "ninu", "nenu", "naa", "naaku", "meeru", "lo", "loo", "ki", "ku", "ni", "pani", "chestanu", "chesthanu", "chestunnanu",
    "chesthunnanu", "unnanu", "vuntanu", "untanu", "peru", "na", "mee", "ayyindi", "cheyali", "kavali", "kaavali",
    "నేను", "నా", "నాకు", "పేరు", "లో", "పని", "చేస్తాను", "చేస్తున్నాను", "ఉన్నాను", "ఉంటాను", "మీ", "కావాలి", "చేయాలి",
    # Hindi
    "main", "mai", "mein", "me", "mera", "meri", "naam", "hai", "hoon", "hu", "rehta", "rahta", "rehti", "rahti", "kaam",
    "karta", "karti", "karunga", "karungi", "se", "ka", "ke", "chahiye",
    "मैं", "में", "मेरा", "मेरी", "नाम", "है", "हूँ", "हूं", "रहता", "रहती", "काम", "करता", "करती", "करूंगा", "करूँगा", "से", "का", "के", "चाहिए",
    # Malayalam
    "njan", "ente", "il", "ilu", "aanu", "anu", "joli", "cheyyum", "cheyyunnu", "cheyyam", "undu", "venam",
    "ഞാൻ", "എന്റെ", "പേര്", "ജോലി", "ചെയ്യും", "ചെയ്യുന്നു", "ആണ്", "വേണം",
}


def strip_particles(text) -> str:
    """'ninu gopalapatnam lo pani chestanu' -> 'gopalapatnam'. Leaves text alone if nothing would remain."""
    toks = [t for t in re.split(r"\s+", str(text or "").strip()) if t]
    if len(toks) < 2:
        return str(text or "").strip()
    out = []
    for t in toks:
        bare = t.strip(" .,!?;:।").lower()
        if bare in PARTICLES:
            continue
        if bare.endswith("లో") and len(bare) > 3:        # Telugu locative glued to the noun
            t = t[: len(t.rstrip(" .,!?;:।")) - 2]
        elif bare.endswith("ത്തിൽ"):                      # Malayalam locative
            t = t.rstrip(" .,!?;:।")[:-5] + "ം"
        elif bare.endswith("ിൽ") and len(bare) > 3:
            t = t.rstrip(" .,!?;:।")[:-2]
        out.append(t)
    return " ".join(out).strip() or str(text).strip()


def skill_categories(text) -> set:
    n = norm(text)
    toks = set(n.split())
    found = set()
    for cat, words in SKILLS.items():
        for w in words:
            wl = w.lower()
            if wl in toks or (len(wl) >= 4 and wl in n):
                found.add(cat)
                break
    return found


def skill_match(a, b) -> bool:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    if skill_categories(na) & skill_categories(nb):
        return True
    return _ratio(na, nb) >= 0.75


_LEAD = re.compile(
    r"^(?:in|at|near|from|my name is|my name|i am called|i am|i'm|it is|it's|i live in|i work in|i want|i can do|i do|"
    r"we need|i need|need|looking for|name is|call me)\s+", re.I)
_TAIL = re.compile(r"\s+(?:please|sir|madam|only|ok|okay|thanks|thank you)$", re.I)


def clean_slot(text) -> str:
    """Make a raw transcript safe to store as a slot value."""
    s = unicodedata.normalize("NFKC", str(text or "")).strip()
    s = s.strip(" \t\r\n.,!?;:।|\"'")
    for _ in range(3):
        s2 = _LEAD.sub("", s).strip(" .,!?;:।")
        s2 = _TAIL.sub("", s2).strip(" .,!?;:।")
        if s2 == s:
            break
        s = s2
    return s[:100]
