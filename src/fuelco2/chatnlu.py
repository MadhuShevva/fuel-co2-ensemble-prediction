"""Understanding a driver's message without a language model: spelling, intent, follow-ups, a price in the text.

`normalise` repairs spelling in context ("milage", "efficeny", "hard breaking"); `detect` names what the person wants
(one of INTENTS) and pulls out what they said (which car, which month, a fuel price); `follow_up` says when a short message
("and last month?", "what about the other car?") continues the previous question.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

# Words this app talks about. A misspelt word is repaired only when it is close to one of these.
VOCAB = [
    "mileage", "average", "efficiency", "efficient", "consumption", "fuel", "petrol", "diesel", "litre", "litres", "kilometre", "kilometres",
    "idling", "acceleration", "accelerate", "braking", "highway", "motorway", "city", "traffic", "reliable", "reliability", "accuracy",
    "compare", "comparison", "improve", "improvement", "reduce", "recommend", "recommendation", "suggestion", "alternative", "alternatives",
    "problem", "problems", "emission", "emissions", "carbon", "engine", "gear", "speed", "trip", "trips", "drive", "driving", "driver",
    "month", "months", "week", "worse", "better", "best", "worst", "cost", "price", "money", "spend", "spent", "savings", "total", "overall",
    "privacy", "delete", "cold", "start", "warm", "uphill", "route", "timing", "explain", "mean", "means", "meaning", "missing", "unit", "units",
    "vehicle", "vehicles", "last", "previous", "latest", "recent", "trend", "plan", "habit", "habits", "cheaper", "expensive",
]
_VOCAB_SET = set(VOCAB)
_KEEP = {"what", "when", "where", "which", "while", "about", "above", "after", "again", "also", "does", "from", "have", "here", "into", "just",
         "like", "make", "more", "most", "much", "must", "next", "only", "over", "same", "some", "such", "than", "that", "them", "then", "they",
         "this", "very", "were", "will", "with", "your", "tell", "give", "show", "help", "need", "want", "know", "good", "high", "low", "long",
         "time", "year", "years", "days", "today", "yesterday", "both", "each", "every", "other", "others", "should", "could", "would", "being",
         "kilo", "metre", "miles", "mile", "gallon", "gallons", "hours", "hour", "minute", "minutes", "second", "seconds", "per", "can", "cars",
         "wasting", "waste", "wasted", "sudden", "harsh", "heavy", "smooth", "slow", "fast", "hard", "easy", "left", "right", "stops", "stop",
         "going", "doing", "using", "used", "getting", "gets", "give", "gave", "done", "went", "come", "came", "take", "took", "keep", "kept"}
TYPOS = {
    "milage": "mileage", "mielage": "mileage", "mileadge": "mileage", "milege": "mileage", "mileges": "mileage", "mliage": "mileage", "mileag": "mileage",
    "avg": "average", "avrg": "average", "averge": "average", "avarage": "average", "averege": "average",
    "efficeny": "efficiency", "effciency": "efficiency", "efficency": "efficiency", "mpg": "mpg", "kmpl": "kmpl", "kmpl.": "kmpl",
    "consumtion": "consumption", "consuption": "consumption", "idleing": "idling", "idel": "idle", "idlling": "idling",
    "acelerate": "accelerate", "acceleraton": "acceleration", "accelaration": "acceleration", "excelleration": "acceleration",
    "brakeing": "braking", "brakin": "braking", "highwy": "highway", "hiway": "highway", "higway": "highway",
    "recomend": "recommend", "reccomend": "recommend", "reccomendation": "recommendation", "reccomendations": "recommendations", "recomendation": "recommendation",
    "reduse": "reduce", "improoves": "improves", "improvment": "improvement", "petrole": "petrol", "deisel": "diesel", "diesal": "diesel",
    "litter": "litre", "liter": "litre", "liters": "litres", "kilometer": "kilometre", "kilometers": "kilometres", "kms": "km",
    "emmision": "emission", "emision": "emission", "emmisions": "emissions", "problm": "problem", "probelm": "problem", "probem": "problem",
    "wrost": "worst", "beter": "better", "wors": "worse", "cheeper": "cheaper", "compair": "compare", "comapre": "compare", "compairing": "comparing",
    "relible": "reliable", "reliabel": "reliable", "acuracy": "accuracy", "accurcy": "accuracy", "privicy": "privacy", "pivacy": "privacy",
    "gud": "good", "pls": "please", "plz": "please", "wht": "what", "hw": "how", "wat": "what", "wen": "when", "u": "you", "ur": "your",
}
_HARD_BREAKING = re.compile(r"\b(hard|sudden|harsh|heavy|sharp)\s+breaking\b", re.I)
_TOKEN = re.compile(r"[A-Za-z][A-Za-z']*")


def normalise(q: str) -> str:
    """The question with spelling repaired, only where the repair is near-certain. Numbers, units and symbols are left alone."""
    q = _HARD_BREAKING.sub(lambda m: m.group(1) + " braking", q)

    def fix(m: re.Match) -> str:
        w, lw = m.group(0), m.group(0).lower()
        if lw in TYPOS:
            return TYPOS[lw]
        if len(lw) < 5 or lw in _VOCAB_SET or lw in _KEEP:
            return w
        near = difflib.get_close_matches(lw, VOCAB, n=1, cutoff=0.84)
        return near[0] if near else w
    return _TOKEN.sub(fix, q)


# --- intents -------------------------------------------------------------------------------------------------------

INTENTS = [
    "help", "privacy", "glossary", "cost", "mileage_trend", "compare_cars", "compare_months", "drives_list", "vs_usual", "mileage",
    "fuel_used", "moment", "plan", "route_timing", "best_change", "speed_roads", "cold_start", "idling", "aggressive", "data_problems",
    "reliability", "peers", "advice", "why", "problems",
]


_UNIT_ONLY = re.compile(r"^\W*(?:(?:in|show|give|use|make it|and)\s+)*(?:me\s+)?(?:in\s+)?(?:the\s+)?(?:mpg|km\s?/\s?l|kmpl|l\s?/\s?100\s?km|litres?\s+per\s+100\s?km|liters?\s+per\s+100\s?km|miles\s+per\s+gallon|km\s+per\s+l(?:itre|iter)?)(?:\s+please)?\W*$", re.I)
MILEAGE_FAMILY = ("mileage", "mileage_trend", "compare_cars", "compare_months", "vs_usual", "drives_list")


@dataclass
class Intent:
    name: str | None = None
    price: float | None = None
    currency: str = ""
    unit: str | None = None            # km_per_l | l_per_100km | mpg_us | mpg_uk
    month: int | None = None           # months ago the person means (0 = this month)
    minute: float | None = None        # a moment in the trip, in minutes
    vague: bool = False
    extras: dict = field(default_factory=dict)


_PRICE = re.compile(r"(?P<cur>₹|rs\.?|inr|\$|usd|€|eur|£|gbp)?\s*(?P<n>\d{1,4}(?:\.\d{1,2})?)\s*(?:rs\.?|rupees|inr|dollars|usd|euros|eur|pounds|gbp)?\s*(?:/|per|a|each|for (?:a|one|1))\s*(?:l\b|litre|liter)", re.I)
_PRICE2 = re.compile(r"(?:petrol|diesel|fuel|gas)\s*(?:price|cost|costs|is|at|=|:)?\s*(?:is|at|=|:)?\s*(?P<cur>₹|rs\.?|inr|\$|usd|€|eur|£|gbp)?\s*(?P<n>\d{1,4}(?:\.\d{1,2})?)\b", re.I)
_CUR = {"₹": "₹", "rs": "₹", "rs.": "₹", "inr": "₹", "$": "$", "usd": "$", "€": "€", "eur": "€", "£": "£", "gbp": "£"}


def find_price(text: str) -> tuple[float, str] | None:
    """A fuel price per litre written in the text ("petrol is 105 per litre", "₹ 98/l"), or None. Never guessed."""
    for rx in (_PRICE, _PRICE2):
        m = rx.search(text)
        if m:
            n = float(m.group("n"))
            if 0 < n < 1000:
                return n, _CUR.get((m.group("cur") or "").lower(), "")
    return None


_MONTH_WORDS = {"this month": 0, "current month": 0, "last month": 1, "previous month": 1, "past month": 1, "month before": 2, "two months ago": 2, "2 months ago": 2,
                "three months ago": 3, "3 months ago": 3}
_MONTH_RX = re.compile("|".join(sorted(map(re.escape, _MONTH_WORDS), key=len, reverse=True)), re.I)
_MINUTE = re.compile(r"(?:minute|min)\s*(\d{1,3}(?:\.\d)?)\b|\b(\d{1,3}(?:\.\d)?)\s*(?:minutes?|mins?)\s*(?:in|into|after|mark)?|(?:at|around|near|about)\s+(\d{1,3}(?::\d{2})?)\s*(?:min|minutes)?\s*(?:in|into)\b", re.I)

_RX = {
    "help": r"what can you (do|help|answer)|what (do|can) i ask|what (should|can) i ask|how (do|does) (this|you) work|help me (use|understand) (this|the app)|^\s*help\s*[?.!]*\s*$|capabilit|topics",
    "privacy": r"privacy|my data\b(?!\s*(file|files|problem|problems|issue|issues|quality|look|ok\b))|delete (my|the) (data|account|file|log)|who (can )?(see|sees|reads)|data (safe|secure|stored|kept|shared)|(do|does) (you|it|the app) (store|keep|share|send|sell)|personal (info|data)|stored (data|files)|how long .*(keep|store)",
    "glossary": r"what (does|do|is|are)\b.*\b(mean|means|stand for)\b|\bmeaning of\b|what.?s (a |an |the )?(shap|lime|idling|cold start|g/km|km/l|co2|l/100|mpg|feature|model|r2|typical|similar vehicles?)\b|explain (the )?(term|word|shap|lime|idling)|define\b|in (simple|plain) (words|terms|english)|\bjargon|don.?t understand (the |this )?(word|term)",
    "cost": r"cost|price|money|spend|spent|paid|pay\b|expens|cheap|rupee|₹|\brs\b|bill|budget|how much (did|does|would|will) .*(fuel|petrol|diesel|trip|drive)|how much (am i|are we) (spending|paying)",
    "mileage_trend": r"(mileage|efficiency|economy|consumption).*(trend|improv|better|worse|worsen|drop|declin|chang|over time|getting (better|worse)|progress)|(trend|improving|getting (better|worse)|progress).*(mileage|efficiency|economy|consumption)|am i (improving|getting better|getting worse|saving more)|over time",
    "compare_cars": r"(compare|difference|versus|\bvs\.?\b|which (car|vehicle)|more efficient|less efficient|better).*(car|cars|vehicle|vehicles)|(car|cars|vehicle|vehicles).*(compare|versus|\bvs\.?\b|more efficient|less efficient|better|worse)|my cars|other car|both cars|each car",
    "compare_months": r"(this|last|previous|past) month|month (to|over|vs\.?|versus|against)|monthly|by month|per month|each month|compared? .*month|month.*compar",
    "drives_list": r"(trip|drive|journey)s?[ -]*(by|wise|to)[ -]*(trip|drive)|each (trip|drive|journey)|all (my )?(trips|drives|journeys)|(best|worst|top|bottom|highest|lowest|longest|shortest) (trip|drive|journey)|trip.?by.?trip|list (my )?(trips|drives)|every (trip|drive)",
    "vs_usual": r"(than|against|compared (to|with)) (usual|normal|my average|average|my other|other trips|previous|earlier|last time|before)|(usual|normal|typical for me)|worse than (usual|normal|before|last)|better than (usual|normal|before|last)|why (is|was) (this|it) (worse|better|lower|higher)",
    "mileage": r"mil+e?age|fuel consumption|consumption|\bmpg\b|\bkmpl\b|km ?/ ?l\b|km per l|kilomet\w+ per l|fuel economy|fuel efficiency|(l|litres?|liters?) ?(/|per) ?100|how (far|many (km|kilomet\w+|miles)).*(l|litre|liter|gallon)|(km|miles) per (l|litre|liter|gallon)|efficiency",
    "fuel_used": r"how much (fuel|petrol|diesel|gas|co2|carbon)|(fuel|petrol|diesel|co2|carbon) (used|burn|burnt|burned|consumed|released|emitted|produced)|litres? (used|burn)|how many litres|(burn|burnt|burned|consumed|used|released|emitted)\b.*(fuel|petrol|diesel|co2)|in (plain|simple) (words|terms)|equivalent|like driving|footprint|emission",
    "moment": r"minute|\bmin\b|second \d|at \d+:\d+|around \d+|selected (second|moment|point)|this (moment|point|spot)",
    "plan": r"\bplan\b|next (3|three|few) (trips|drives)|next trips?|step by step|action plan|what should i do (next|first)|week plan|roadmap|goals?\b|habits?\b",
    "route_timing": r"route|timing|time of day|what time|when (should|to) (i )?(drive|leave|travel|go)|rush hour|peak hour|off.?peak|traffic|congest|avoid|best time|morning|evening|short trips?|combine trips",
    "best_change": r"best (thing|change|way)|one (thing|change)|biggest (change|win|saving)|most (effective|important|useful)|top (tip|change|priority)|where (do|should) i (start|begin)|priority",
    "speed_roads": r"highway|motorway|expressway|freeway|city|urban|town|stop.?and.?go|speed|fast|slow|how fast|too fast|ac\b|air.?con|uphill|hill|slope|terrain",
    "cold_start": r"cold|warm.?up|warming|start(ing)? (the )?(engine|car)|first (few )?minutes|morning start",
    "idling": r"idle|idling|standing|waiting|engine (on|running)|red light|signal|stopped",
    "aggressive": r"hard|aggress|brak|accelerat|smooth|harsh|sudden|jerk|rash|rapid|throttle|gear|rpm|revs",
    "data_problems": r"log file|my file|the file|upload|missing (data|values|readings)|wrong (units|data)|units?\b|sensor|sampl|quality of (the )?data|bad data|corrupt|empty (column|reading)|rows|why (is|are) (the )?(numbers|results|values) (wrong|odd|strange|weird)|data (problem|issue|warning|error)",
    "reliability": r"reliab|accura|trust|confiden|how good (is|are)|how sure|correct|precise|believe|dependable|error margin|how right",
    "peers": r"compar\w*|typical|similar (cars|vehicles)|other (cars|vehicles|drivers|people)|peers?|average (car|vehicle)|benchmark|normal for (a|this) (car|vehicle)|rank",
    "advice": r"recommend|suggest|alternativ|eco[- ]?driv|how (can|do|should|could) i|what (should|can|could) i|improv|reduc|save|lower|tips?|advice|fix|better|cut\b|drive (better|more|less)|do differently|next time",
    "why": r"\bwhy\b|what.?s (going on|happening|wrong)|what happened|explain|reason|cause|because|how come",
    "problems": r"problem|issue|wrong|bad|concern|main|stand out|worth|summary|summari[sz]e|overview|overall|tell me about|how (was|did)|how.?s my (trip|drive)|report|result|findings?",
}
_RXC = {k: re.compile(v, re.I) for k, v in _RX.items()}
_UNIT = [("l_per_100km", re.compile(r"l ?/ ?100|per 100|litres? per 100|liters? per 100|l100", re.I)),
         ("mpg_uk", re.compile(r"imperial|uk (gallon|mpg)|mpg ?\(?uk", re.I)),
         ("mpg_us", re.compile(r"\bmpg\b|miles per gallon", re.I)),
         ("km_per_l", re.compile(r"km ?/ ?l|kmpl|km per l|kilomet\w+ per l", re.I))]

_FOLLOW = re.compile(r"^(and|also|what about|how about|same (for|with)|then|ok(ay)?,? (and|what about)|what of|now|so)\b|^(the )?(last|previous|latest|other|first|best|worst|older|newer|that)\b|^(why|how)\??$|^(and )?(for|in|on|of) (the |my )?(last|previous|other|this|that|first)|^(more|go on|continue|tell me more|explain( more)?|elaborate|details?)\b", re.I)
_PRONOUN_ONLY = re.compile(r"^\W*(why|how|what|and|so|ok|okay|yes|yeah|yep|sure|no|nope|hmm+)\W*$", re.I)


def follow_up(q: str) -> bool:
    """True when a short message only makes sense as a continuation of the previous question."""
    q = q.strip()
    return len(q.split()) <= 7 and bool(_FOLLOW.search(q) or _PRONOUN_ONLY.match(q))


def detect(question: str, last_intent: Intent | None = None) -> Intent:
    """What the person wants. `question` should already be passed through `normalise`."""
    q = question.strip()
    it = Intent()
    if (p := find_price(q)):
        it.price, it.currency = p
    for name, rx in _UNIT:
        if rx.search(q):
            it.unit = name
            break
    if (m := _MONTH_RX.search(q)):
        it.month = _MONTH_WORDS[m.group(0).lower()]
    if (m := _MINUTE.search(q)):
        raw = next(g for g in m.groups() if g)
        it.minute = float(raw.split(":")[0]) + (float(raw.split(":")[1]) / 60 if ":" in raw else 0)
    order = INTENTS
    # a message that is only a price or a unit ("105 per litre", "in mpg") continues the previous question
    only_price = it.price is not None and len(q.split()) <= 6
    only_unit = it.unit is not None and bool(_UNIT_ONLY.match(q))
    if only_price or only_unit:
        last = last_intent.name if last_intent else None
        if only_price:
            it.name = last if last in ("cost", "idling") else "cost"
        else:
            it.name = last if last in MILEAGE_FAMILY else "mileage"
        return it
    for name in order:
        if _RXC[name].search(q):
            it.name = name
            break
    if it.name == "moment" and it.minute is None and not re.search(r"selected|this (moment|point|spot)", q, re.I):
        it.name = None                                     # "minutes" alone is not a moment
    if it.name == "mileage" and it.unit is None and re.search(r"consum", q, re.I):
        it.unit = "l_per_100km"                             # "fuel consumption" is usually asked as litres per 100 km
    if it.name in ("mileage", "cost", "fuel_used") and it.month is not None:
        it.name = "compare_months" if it.name != "cost" else "cost"
    if it.name is None and last_intent and last_intent.name and follow_up(q):
        it.name = last_intent.name                         # "and last month?" keeps the topic
        it.extras["follow_up"] = True
    if it.name is None and len(q.split()) <= 3 and re.search(r"\bhelp\b|\bwhat\b|\bhow\b", q, re.I):
        it.vague = True
    return it
