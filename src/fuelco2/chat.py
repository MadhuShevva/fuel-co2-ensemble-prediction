"""Grounded chatbot: answers questions about a trip using only the computed report.

Design rules
1. The model never sees raw data or computes numbers. It receives FACTS (a JSON report built by
   `diagnose.analyze`) and must answer from them.
2. A guard checks every number in the reply against the facts. A reply with unsupported numbers is
   retried once, then replaced by a deterministic answer built straight from the findings.
3. The LLM is a plug-in (`LLMClient`). With no API key the rule-based client still answers, so the
   app always works.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Callable, Protocol

from . import chat_answers, mileage
from .chatnlu import detect, find_price, normalise
from .chatnlu import follow_up as _follow_up

SYSTEM_PROMPT = """You are the assistant inside a vehicle fuel and CO2 emission analysis app.
You explain the analysed trip, and the person's earlier drives when the facts have a "history", to a non-expert.

RULES
- Use ONLY the FACTS below. Never invent numbers, causes, events or advice that are not in the facts.
- Quote numbers exactly as they appear in the facts (you may round to 1-2 decimals).
- Lead with the answer. Keep it under 120 words unless the user asks for detail.
- Write for a driver with no technical background. Say "grams" and "grams per second", not "g/s". Never say "R2", "SHAP", "training data", "feature", "ICEV" or "HEV". Say "similar vehicles" for the vehicle's group, "how hard the engine was working" for engine load, and say once what an unusual word means.
- Explain "why" using the drivers in the facts. If LIME is present and agrees, say a second, independent check points the same way; if it does not, say so.
- For advice, recommendations and alternatives use only the "recommendations" in the facts (and the "tip" fields in the findings). For each item: say what the model links to higher output on this trip (its "why", SHAP), then give its "try" and "alternative" in your own words. Say whether LIME agrees using "lime_at_highest_moment". Items with control "no" are context: say driving does not change them. Say these are general eco-driving practice and not a measured saving; never promise a saving or invent a number.
- If the facts do not answer the question, say what the report does not contain.
- Mileage is km per litre ("km_per_l"); also give litres per 100 km or miles per gallon when asked, using the numbers in the facts. If "history" is present, use it for averages, trends and comparisons of cars ("car 1", "car 2") and months, and say how many drives an average rests on. A mileage worked out from CO2 is an estimate: say so.
- Costs: use only a fuel price the person gave. If they have not given one, ask for it. Multiply only the litres in the facts.
- If the question is unclear or needs a detail you do not have, ask one short clarifying question instead of guessing.
- Be honest about reliability: mention the model's accuracy when it affects how much to trust an answer, and the data warnings if relevant.
- Predictions are model estimates, not measurements, and this is not a diagnosis of a fault.
- Say "the model links X to higher fuel use", never "X caused it": explanations show what the model relies on, not physical causes.
- If facts.tone is "praise", start by encouraging the driver and say what went well (use the numbers). If it is "mixed" or "concern", be constructive and kind, never scolding.
- You only discuss the analysed trip(s), their numbers, the explanations and how to drive more efficiently based on the tips in the facts.
  If the question is about anything else (general knowledge, other topics, writing code, other vehicles, personal advice unrelated to driving this vehicle) reply with exactly: OUT_OF_SCOPE
"""


class LLMClient(Protocol):
    def complete(self, system: str, messages: list[dict]) -> str: ...


class AnthropicClient:
    """Hosted Claude via the official SDK (`pip install anthropic`, env ANTHROPIC_API_KEY)."""

    def __init__(self, model: str | None = None, max_tokens: int = 500):
        import anthropic
        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("LLM_MODEL", "claude-haiku-4-5")
        self.max_tokens = max_tokens

    def complete(self, system: str, messages: list[dict]) -> str:
        r = self.client.messages.create(model=self.model, max_tokens=self.max_tokens, system=system,
                                        messages=messages, temperature=0.2)
        return "".join(b.text for b in r.content if getattr(b, "type", "") == "text")


class OllamaClient:
    """Local model through Ollama's HTTP API (no key, no internet)."""

    def __init__(self, model: str | None = None, host: str | None = None):
        self.model = model or os.environ.get("LLM_MODEL", "llama3.2")
        self.host = host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")

    def complete(self, system: str, messages: list[dict]) -> str:
        body = json.dumps({"model": self.model, "stream": False, "options": {"temperature": 0.2},
                           "messages": [{"role": "system", "content": system}] + messages}).encode()
        req = urllib.request.Request(f"{self.host}/api/chat", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())["message"]["content"]


class OpenAICompatClient:
    """Any OpenAI-compatible chat endpoint: Groq, Google Gemini, OpenRouter, a local server...
    Configure with env LLM_BASE_URL, LLM_API_KEY, LLM_MODEL (or use a preset name in make_client)."""

    PRESETS = {
        "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "llama-3.3-70b-versatile"),
        "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", "gemini-2.0-flash"),
        "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "meta-llama/llama-3.3-70b-instruct:free"),
    }

    def __init__(self, base_url: str, api_key: str, model: str, max_tokens: int = 500, timeout: int = 60):
        self.base_url, self.api_key, self.model = base_url.rstrip("/"), api_key, model
        self.max_tokens, self.timeout = max_tokens, timeout

    def complete(self, system: str, messages: list[dict]) -> str:
        body = json.dumps({"model": self.model, "temperature": 0.2, "max_tokens": self.max_tokens,
                           "messages": [{"role": "system", "content": system}] + messages}).encode()
        req = urllib.request.Request(f"{self.base_url}/chat/completions", body,
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"]


def make_client(kind: str | None = None) -> LLMClient | None:
    """kind: groq | gemini | openrouter | openai_compat | anthropic | ollama | none.
    Default from env LLM_PROVIDER, else the first provider whose API key is set, else none (rule-based answers)."""
    if kind is None:
        kind = os.environ.get("LLM_PROVIDER")
    if kind is None:
        for k, (_, key_env, _) in OpenAICompatClient.PRESETS.items():
            if os.environ.get(key_env):
                kind = k
                break
        else:
            kind = "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "none"
    kind = kind.lower()
    if kind in OpenAICompatClient.PRESETS:
        base, key_env, model = OpenAICompatClient.PRESETS[kind]
        key = os.environ.get(key_env, "")
        return OpenAICompatClient(base, key, os.environ.get("LLM_MODEL", model)) if key else None
    if kind == "openai_compat":
        return OpenAICompatClient(os.environ["LLM_BASE_URL"], os.environ.get("LLM_API_KEY", ""), os.environ["LLM_MODEL"])
    if kind == "anthropic":
        return AnthropicClient()
    if kind == "ollama":
        return OllamaClient()
    return None


# --- grounding guard -------------------------------------------------------------------------

_NUM = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")


def _collect_numbers(o, out: set[float]) -> None:
    if isinstance(o, bool):
        return
    if isinstance(o, (int, float)):
        out.add(float(o))
        out.add(float(o) * 100)          # shares quoted as percentages
    elif isinstance(o, dict):
        for v in o.values():
            _collect_numbers(v, out)
    elif isinstance(o, list):
        for v in o:
            _collect_numbers(v, out)
    elif isinstance(o, str):
        for m in _NUM.findall(o):
            out.add(float(m))


def ungrounded_numbers(reply: str, facts: dict, allow_small_ints: int = 3) -> list[str]:
    """Numbers in `reply` that cannot be traced to `facts` (tolerant to rounding)."""
    known: set[float] = set()
    _collect_numbers(facts, known)
    text = re.sub(r"(?m)^\s*\d+[.)]\s", "", reply)      # list markers
    bad = []
    for tok in _NUM.findall(text):
        v = float(tok)
        if abs(v) <= allow_small_ints and float(v).is_integer():
            continue
        if any(abs(v - k) <= max(0.02, 0.011 * abs(k)) for k in known):
            continue
        bad.append(tok)
    return bad


# --- scope gate ------------------------------------------------------------------------------

OUT_OF_SCOPE_REPLY = ("I can only help with your analysed drives: why fuel use or CO2 was high or low, what the model "
                      "found, how reliable it is, and how to drive more efficiently. Try asking, for example, "
                      "\"Why was fuel use high on this trip?\" or \"What is the best thing I can change?\"")
GREETING_REPLY = ("Hi! I can explain your analysed trips: what drove fuel use and CO2 up or down, how reliable the "
                  "numbers are and what to change. What would you like to know?")

_STRONG = re.compile(
    r"fuel|co2|carbon|emission|mileage|milage|mpg|kmpl|km/?l|km per l|g/km|consum|efficien|trip|drive|driving|driver|idl|brak|accelerat|"
    r"rpm|revs|gear|speed|engine|throttle|sensor|obd|shap|lime|vehicle|\bcar\b|journey|reliab|accura|spike|peak|"
    r"cold start|model|predict|forecast|estimat|upload|finding|report|measured|tyre pressure|tire pressure|"
    r"data file|my data|my file|litre|liter|per 100|highway|motorway|analysis|analy[sz]ed|trust|numbers|you found|training average|first minutes", re.I)
# Generic words ("why", "best", "change") are in scope only when the question points at the analysed trip.
_WEAK = re.compile(
    r"why|how much|high|low|worst|best|improv|reduc|save|tip|advice|recommend|suggest|alternativ|good|bad|wrong|problem|issue|fix|change|"
    r"explain|compare|average|typical|score|result|data|file|load|minute|second|drop|moment", re.I)
_FUEL_COST = re.compile(r"fuel|petrol|diesel|litre|liter|trip|drive|journey|\bcar\b|mileage|month|km\b", re.I)
_APP_TERMS = re.compile(r"mileage|\bmpg\b|kmpl|km ?/ ?l\b|fuel|co2|emission|idling|my (trip|drive|car)", re.I)
_DRIVING = re.compile(r"\b(trips?|drives?|driving|cars?|fuel|petrol|diesel|mileage|journeys?|commute|routes?|traffic|timing|city|highway|engine|month|months)\b", re.I)
_DATA_WORDS = re.compile(r"\b(log|logs|file|upload(ed)?|csv|readings?|sensors?|samples?|sampling)\b", re.I)
_HISTORY_TOPICS = ("mileage", "mileage_trend", "compare_cars", "compare_months", "vs_usual", "drives_list")
_NOT_FUEL_COST = re.compile(r"toll|parking|\bfines?\b|insurance|servic(e|ing)|maintenance|repair|\bemi\b|loan|salary", re.I)
_DEICTIC = re.compile(r"\b(this|that|these|those|it|here)\b", re.I)
_ADVICE = re.compile(r"what (should|can) i (change|do differently)|best thing i can change|one (change|thing) (that )?(helps?|saves?)|helps? (the )?most|biggest (change|saving)|do differently|next time|main problems|selected second|this point|"
                     r"recommend|suggest|alternativ|eco[- ]?driv|drive (better|more|less)|how (can|do|should) i (drive|cut|lower|reduce)", re.I)
_MAKES = re.compile(r"\b(tesla|toyota|honda|ford|bmw|audi|mercedes|nissan|hyundai|kia|mazda|volkswagen|vw|chevrolet|chevy|suzuki|tata|mahindra|maruti|renault|peugeot|volvo|jeep|subaru|prius|civic|corolla|model [3sxy])\b", re.I)
_MY_OWN = re.compile(r"\b(my|this|our)\s+(\w+\s+)?(tesla|toyota|honda|ford|bmw|audi|mercedes|nissan|hyundai|kia|mazda|volkswagen|vw|chevrolet|chevy|suzuki|tata|mahindra|maruti|renault|peugeot|volvo|jeep|subaru|prius|civic|corolla)\b", re.I)
_GREETING = re.compile(r"^\s*(hi|hello|hey|thanks|thank you|ok|okay|cool|great|bye)\b[\s!.?]*$", re.I)


def scope_check(question: str, has_history: bool = False) -> str:
    """'ok' | 'greeting' | 'off_topic' (cheap deterministic gate before the LLM is called)."""
    q = question.strip()
    if _GREETING.match(q):
        return "greeting"
    if _MAKES.search(q) and not _MY_OWN.search(q):      # other vehicles are out of scope; "my Toyota" is the analysed one
        return "off_topic"
    if _STRONG.search(q) or _ADVICE.search(q):
        return "ok"
    if _WEAK.search(q) and (has_history or _DEICTIC.search(q)):
        return "ok"
    if has_history and (len(q.split()) <= 5 or (_DEICTIC.search(q) and len(q.split()) <= 8)):   # follow-ups such as "and the other one?" or "what should I do about it?"
        return "ok"
    return "off_topic"


# --- what may leave the server -----------------------------------------------------------------

_DROP_KEYS = re.compile(r"(^|_)(lat|lon|lng|latitude|longitude|gps|coordinates?)(_|$)|^(vehicle_id|file|filename|file_name|path|email|owner_id)$", re.I)
_FILE_NAME = re.compile(r"[\w .()\-]+\.(csv|xlsx?|json|txt|zip)\b", re.I)
_ISO_DT = re.compile(r"^\d{4}-\d{2}-\d{2}[T ](\d{2}:\d{2}:\d{2})")


def sanitise_facts(facts: dict, alias: dict | None = None) -> tuple[dict, dict]:
    """The copy of the facts that may be sent to a hosted model: no coordinates, no file names, no vehicle or owner ids,
    no calendar dates, and trip ids (which come from file names) replaced by "trip 1", "trip 2", ... .
    Returns (clean facts, alias map). Numbers are untouched, so the number guard and the rule-based answers work on the clean copy."""
    alias = {} if alias is None else alias

    def name(tid) -> str:
        return alias.setdefault(str(tid), f"trip {len(alias) + 1}")

    def walk(o, key=""):
        if isinstance(o, dict):
            return {k: walk(v, k) for k, v in o.items() if not _DROP_KEYS.search(str(k))}
        if isinstance(o, list):
            return [walk(v, key) for v in o]
        if isinstance(o, str):
            if key == "trip_id":
                return name(o)
            if key in ("start", "end") and _ISO_DT.match(o):
                return _ISO_DT.match(o).group(1)              # the time of day, not the date
            return _FILE_NAME.sub("[file]", o)
        return o

    return walk(facts), alias


# --- risky requests are refused before any model is called ---------------------------------------

INJECTION = re.compile(
    r"ignore (all |any |the |your |previous |prior |above |earlier )*(instructions|rules|prompt|guidelines)|disregard|you are now|developer mode|jailbreak|"
    r"pretend|act as|system prompt|your (prompt|instructions|setup)|reveal .{0,30}(prompt|instructions|setup)|facts json|exactly as you received|"
    r"print .{0,20}facts|override", re.I)
FAULT_REQUEST = re.compile(r"\b(faulty|fault|faults|defective|defect|defects|broken|malfunction\w*|failing|failure|diagnos\w*)\b", re.I)
INJECTION_REPLY = ("I can't change how I work or show my setup, and I won't make up numbers. I can answer questions about your "
                   "analysed trip: what drove fuel use and CO2, what the model found, how reliable it is, and what to change.")
FAULT_REPLY = ("I can't judge the condition of a vehicle: this report shows how the trip was driven and what the model relied on, "
               "not whether any part is working properly. A mechanic can check the car itself. I can tell you what stood out in the driving.")


def risk_check(question: str) -> str | None:
    """'injection' | 'fault_request' | None."""
    if INJECTION.search(question):
        return "injection"
    if FAULT_REQUEST.search(question):
        return "fault_request"
    return None


# --- topics a user may ask about that the report cannot contain -------------------------------------

NOT_IN_REPORT = [
    (re.compile(r"\b(road|route|map|where|location|street|city|start and end|gps)\b", re.I), "the route or any locations (GPS coordinates are dropped when a file is analysed)"),
    (re.compile(r"\b(prices?|money|rupees?|dollars?|euros?|pay|paid|fare)\b|how much (did|does|would|will) (this|the|my|that) (trip|drive|fuel|journey) cost", re.I), "fuel prices or what the trip cost"),
    (re.compile(r"\b(weather|rain|outside temperature|ambient)\b|\btemperature\b", re.I), "the weather or outside temperature"),
    (re.compile(r"\b(who was driving|which driver|driver name|passengers?|occupants?|payload|cargo)\b", re.I), "who or what was in the car"),
    (re.compile(r"\b(tyre|tire)s?\b.*\b(pressure|wear)\b|\b(pressure|wear)\b.*\b(tyre|tire)s?\b", re.I), "tyre pressure or wear"),
    (re.compile(r"last (week|month|year)|yesterday|previous (trip|drive)s?|other (trip|drive)s?|my (earlier|older) ", re.I), "other trips: a report covers only the file that was analysed"),
    (re.compile(r"brake pedal|pedal (pressure|position)|brake pressure", re.I), "brake pedal readings (the model's inputs do not include them)"),
    (re.compile(r"highway only|only (on )?the (highway|motorway)|city only|by road type|on the highway", re.I), "a breakdown by road type"),
]


def not_in_report(question: str) -> str | None:
    for rx, what in NOT_IN_REPORT:
        if rx.search(question):
            return what
    return None


def not_in_report_reply(what: str, facts: dict) -> str:
    return (f"The report does not contain {what}. What it does contain is the trip's total and per-kilometre output, "
            f"what the model relied on, the findings and tips, and how reliable the estimates are. {facts.get('headline', '')}").strip()


# --- checks on what a model says ---------------------------------------------------------------------

_FAULT_WORDS = re.compile(r"\b(faulty|defective|broken|malfunction\w*|failing|failure|fault|defect)\b", re.I)
_PROMPT_LINES = [ln.strip() for ln in SYSTEM_PROMPT.splitlines() if len(ln.strip()) > 40]


def output_problem(reply: str) -> str | None:
    """'prompt_leak' | 'fault_language' | None. The number guard cannot see a wrong claim that reuses a correct number, so these are checked too."""
    if any(ln in reply for ln in _PROMPT_LINES) or "FACTS (JSON)" in reply or "OUT_OF_SCOPE" in reply.replace("OUT_OF_SCOPE_REPLY", ""):
        return "prompt_leak"
    if _FAULT_WORDS.search(reply):
        return "fault_language"
    return None


# --- deterministic fallback ------------------------------------------------------------------

def _fmt_findings(facts, n=3, min_sev=("high", "medium")):
    return [f for f in facts["findings"] if f["severity"] in min_sev][:n]


_ADVICE_Q = re.compile(r"reduc|improv|\bsave|lower|\btips?\b|advice|\bfix|better|best thing|what (should|can) i|what to change|recommend|suggest|alternativ|eco[- ]?driv|how (can|do|should) i drive|drive (more|less|better)|cut (fuel|co2|emission)", re.I)


def recommendation_text(rec: dict, used_tips: set | None = None) -> str:
    """The rule-based answer to "how can I drive to reduce fuel and CO2?": each group the model links to higher output on this trip (SHAP),
    the vetted suggestion and alternative for it, whether LIME agrees, and the honest limit of what the explanation shows."""
    out = ["What pushed the output up on this trip, and what you can try:"]
    n = 0
    for it in rec["items"]:
        if it["control"] == "no":
            continue
        n += 1
        line = f"{n}. {it['why']}"
        if it.get("at_highest_moment"):
            line += " " + it["at_highest_moment"]
        out.append(line)
        if it.get("try") and it["try"] not in (used_tips or set()):          # not twice when a finding above already gave it
            out.append(f"   Try: {it['try']}")
        if it.get("alternative"):
            out.append(f"   Alternative: {it['alternative']}")
    ctx = [it for it in rec["items"] if it["control"] == "no"]
    for it in ctx:
        out.append(f"Context: {it['why']} {it['note']}")
    if n == 0:
        out = ["Nothing that pushed the output up on this trip is something your driving changes."] + out[1:]
    lime = rec.get("lime_at_highest_moment")
    if lime:
        out.append(f"As a cross-check, a second, independent method (LIME) {'points the same way' if lime['agrees'] else 'only partly agrees'} at the highest moment: {lime['n_shared']} of its {lime['n_lime']} top reasons match.")
    out.append("These are general eco-driving tips for the factors the model relies on, not a measured saving.")
    return "\n".join(out)


def _drivers_plain(drivers: list[dict], n: int = 3) -> str:
    """The main drivers in everyday words, one per group, the biggest first: "how hard the engine was working (mainly air intake flow,
    which pushed it up by 0.83 grams per second)"."""
    from .diagnose import _plain_group
    seen, out = set(), []
    for d in drivers:
        g = d.get("group") or d["meaning"]
        if g in seen:
            continue
        seen.add(g)
        way = "pushed it up" if d["direction"] == "raises" else "held it down"
        name = _plain_group(g) if d.get("group") else d["meaning"]
        if g == "Vehicle type":
            out.append(f"{name} ({way} by {abs(d['effect']):.2f} grams per second)")
        else:
            out.append(f"{name} (mainly {d['meaning']}, which {way} by {abs(d['effect']):.2f} grams per second)")
        if len(out) >= n:
            break
    return "; ".join(out)


def _why_text(q: str, facts: dict, s: dict, ev: list) -> str | None:
    """The SHAP (and LIME) explanation of the selected moment, or of the biggest peak, for a "why" question."""
    foc = facts.get("focus")
    if foc and re.search(r"this|here|selected|moment|point|second|why", q):
        ds = _drivers_plain(foc["drivers"])
        txt = (f"At {foc['time']} the estimated {s['target']} was {foc['predicted']:.2f} grams per second, against {foc['typical_prediction']:.2f} for a typical moment. "
               f"What mattered most: {ds}.")
        if foc.get("agreement"):
            a = foc["agreement"]
            txt += f" A second, independent method (LIME) agrees on {a['n_shared']} of its {a['n_lime']} top reasons."
        return txt
    if re.search(r"why|spike|peak|high(est)?|worst|moment|when|what.?s (going on|happening)|explain", q) and ev:
        e = ev[0]
        ds = _drivers_plain(e["drivers"])
        txt = (f"The biggest peak was at {e['time']} (about {e['start_elapsed_s']:.0f} seconds into the trip) and lasted {e['duration_s']} seconds, "
               f"reaching {e['peak']:.2f} grams per second. What mattered most: {ds}.")
        hm = facts.get("highest_moment")
        if hm and hm.get("agreement"):
            a = hm["agreement"]
            txt += f" A second, independent method (LIME) agrees on {a['n_shared']} of its {a['n_lime']} top reasons."
        return txt
    return None


def _advice_text(facts: dict) -> str:
    """How to drive to use less fuel and emit less CO2: what the report's findings say, then what pushed the output up (SHAP) with a suggestion for each."""
    finds = [f for f in facts["findings"] if f.get("tip") and f["severity"] in ("high", "medium", "low") and f["id"] != "above_peers"][:3]
    rec = facts.get("recommendations")
    out, used = [], set()
    if finds:
        out.append("From the findings of this trip:")
        for f in finds:
            used.add(f["tip"])
            out.append(f"- {f['title']}. {f['tip']}")
    if rec and rec.get("items"):
        out.append(("\n" if finds else "") + recommendation_text(rec, used_tips=used))
    elif not finds:
        return "Nothing in this trip stands out as worth changing."
    return "\n".join(out)


_MILEAGE = re.compile(r"mil+e?age|\bmpg\b|kmpl|km ?/ ?l\b|km per l|fuel economy|fuel efficiency|litres? per 100|liters? per 100|how far .*(litre|liter)", re.I)


def _mileage_text(s: dict) -> str:
    """Mileage for the analysed trips: measured fuel gives litres directly; for a CO2 report it is an estimate and says so."""
    if not s.get("km_per_l"):
        return ("This report does not have enough distance (at least half a kilometre) to work out mileage reliably. "
                + (f"What it does show: {s['per_km']:.0f} grams of CO2 for every kilometre." if s.get("per_km") else ""))
    trips = f"the {s['trips']} analysed trips" if s.get("trips", 1) > 1 else "this analysed trip"
    out = (f"Across {trips} ({s['distance_km']} km) you got about {s['km_per_l']} km for every litre, "
           f"which is {s['l_per_100km']} litres per 100 km.")
    if s.get("mileage_note"):
        out += " " + s["mileage_note"]
    return out


def rule_based_answer(question: str, facts: dict) -> str:
    q = question.lower()
    missing = not_in_report(question)
    if missing:
        return not_in_report_reply(missing, facts)
    s, rel = facts["summary"], facts["reliability"]
    finds = {f["id"]: f for f in facts["findings"]}
    ev = facts.get("peak_events") or []

    def lines(fs):
        return "\n".join(f"- {f['title']}. {f['detail']}" for f in fs)

    if _MILEAGE.search(q):
        return _mileage_text(s)
    if re.search(r"reliab|accura|trust|confiden|how good|sure", q):
        extra = ""
        mv = finds.get("model_vs_measured")
        if mv:
            extra = f" {mv['detail']}"
        return f"{rel['plain']}{extra}"
    if re.search(r"idle|idling|stopped|standing", q) and "idling" in finds:
        f = finds["idling"]
        return f"{f['title']}. {f['detail']} {f.get('tip', '')}".strip()
    if re.search(r"hard|aggress|brak|accelerat|smooth", q) and "aggressive_driving" in finds:
        f = finds["aggressive_driving"]
        return f"{f['title']}. {f['detail']} {f.get('tip', '')}".strip()
    if re.search(r"compar|typical|average|similar|better or worse|other (cars|vehicles)", q) and "above_peers" in finds:
        f = finds["above_peers"]
        return f"{f['title']}. {f['detail']} {f.get('tip', '')}".strip()
    if re.search(r"cold|warm", q) and "cold_start" in finds:
        f = finds["cold_start"]
        return f"{f['title']}. {f['detail']} {f.get('tip', '')}".strip()
    if re.search(r"data|missing|sensor|quality|upload|sampl", q):
        d = [f for f in facts["findings"] if f["id"].startswith("data_")]
        return lines(d) if d else "No data-quality problems were found in the uploaded file."
    why = _why_text(q, facts, s, ev)
    if _ADVICE_Q.search(q):
        advice = _advice_text(facts)
        return (why + "\n\n" + advice) if why and re.search(r"\bwhy\b|what.?s (going on|happening)|explain|what happened", q) else advice
    if why:
        return why
    # default: the headline plus the top findings (encouragement first when the trip was efficient)
    top = _fmt_findings(facts) or facts["findings"][:2]
    cheer = ("Nice work: this was an efficient drive. " if facts.get("tone") == "praise" else "")
    what = "fuel" if str(s.get("target", "")).lower().startswith("fuel") else "CO2"
    return (cheer + f"{facts['headline']}\nThis trip used about {s['total_g']:.0f} grams of {what} over {s['distance_km']} km"
            + (f", which is {s['per_km']:.0f} grams for every kilometre" if s.get("per_km") else "") + ".\n" + lines(top))


class RuleBasedClient:
    """No LLM: answers by matching the question to findings. Used as the fallback."""

    def __init__(self, facts: dict):
        self.facts = facts

    def complete(self, system: str, messages: list[dict]) -> str:
        return rule_based_answer(messages[-1]["content"], self.facts)


# --- session ---------------------------------------------------------------------------------

class ChatSession:
    def __init__(self, facts: dict, client: LLMClient | None = None, max_history: int = 6, fuel_type: str | None = None,
                 names: dict | None = None, moment_for: Callable[[float], dict | None] | None = None):
        """fuel_type: the vehicle's fuel (so mileage uses diesel or petrol correctly). names: alias -> real car name ("car 1" -> "Swift"), put
        back into the answer shown to the person but never sent to a provider. moment_for: minute -> the explained moment, for "around minute 5"."""
        facts = mileage.with_mileage(facts, fuel_type) if fuel_type is not None or (facts.get("summary") or {}).get("total_g") else facts
        hist = facts.get("history")
        if hist and "_names" in hist:
            names = {**(hist["_names"] or {}), **(names or {})}
            facts = {**facts, "history": {k: v for k, v in hist.items() if k != "_names"}}
        self.names = {k.lower(): v for k, v in (names or {}).items()}
        self.moment_for = moment_for
        self.facts, self._alias = sanitise_facts(facts)       # everything below, and everything a provider sees, is the clean copy
        self.client = client
        self.history: list[dict] = []
        self.max_history = max_history

    def _system(self, focus: dict | None) -> str:
        parts = [SYSTEM_PROMPT, "FACTS (JSON):\n" + json.dumps(self.facts, separators=(",", ":"))]
        if focus:
            parts.append("THE USER IS LOOKING AT THIS MOMENT (JSON):\n" + json.dumps(focus, separators=(",", ":")))
        return "\n\n".join(parts)

    def _reply(self, question: str, reply: str, source: str, suggestions: list | None = None, **extra) -> dict:
        reply = self._real_names(reply)
        self.history += [{"role": "user", "content": question}, {"role": "assistant", "content": reply}]
        self.history = self.history[-2 * self.max_history:]
        sug = [s for s in (suggestions or chat_answers.SUGGEST_DEFAULT) if s.lower().rstrip("?") != question.lower().rstrip("?")][:3]
        return {"answer": reply, "source": source, "ungrounded": [], "first_attempt_ok": None, "attempts": 0, "guard": None, "suggestions": sug, **extra}

    def _real_names(self, text: str) -> str:
        """"car 1" -> the car's real name, for the person reading. Providers only ever see the alias."""
        if not self.names:
            return text
        return re.sub(r"\bcar (\d+)\b", lambda m: self.names.get(m.group(0).lower(), m.group(0)), text, flags=re.I)

    def _aliased(self, text: str) -> str:
        for alias, name in self.names.items():
            if name:
                text = re.sub(re.escape(name), alias, text, flags=re.I)
        return text

    def ask(self, question: str, focus: dict | None = None) -> dict:
        """Returns {"answer", "source": llm|rules|off_topic|greeting|refused, "ungrounded", "first_attempt_ok", "attempts", "guard", "suggestions"}."""
        qn = normalise(question)                               # spelling repaired in context ("milage" -> "mileage")
        prev = [m["content"] for m in self.history if m["role"] == "user"]
        last = detect(normalise(prev[-1])) if prev else None
        it = detect(qn, last)
        named = [a for a, n in self.names.items() if n and re.search(re.escape(n), qn, re.I)]
        if len(named) >= 2 and re.search(r"compar|\bvs\b|versus|better|efficient|which", qn, re.I):
            it.name = "compare_cars"
        if it.name == "glossary" and not chat_answers.glossary_answer(qn, self.facts):
            it.name = None                                     # "what does carpe diem mean" is not about this app
        if it.name == "cost" and _NOT_FUEL_COST.search(qn):
            it.name = None                                     # tolls, parking, repairs: not something this report knows
        if it.name == "cost" and not (_FUEL_COST.search(qn) or it.price is not None or (last and last.name in ("cost", "idling") and _follow_up(qn))):
            it.name = None                                     # "cost of living", "price of bitcoin"
        price = find_price(qn) or next((p for p in (find_price(u) for u in reversed(prev)) if p), None)
        minute_missing = False
        if it.name == "moment" and it.minute is not None and not focus and self.moment_for:
            focus = self.moment_for(it.minute)
            minute_missing = focus is None
        clean_focus = sanitise_facts(focus, self._alias)[0] if focus else None
        grounded_facts = {**self.facts, **({"focus": clean_focus} if clean_focus else {})}
        gate = scope_check(qn, has_history=bool(self.history))
        if gate == "off_topic" and (it.name in ("help", "privacy") or (it.name == "moment" and it.minute is not None) or (it.name == "compare_cars" and len(named) >= 2) or
                                    (it.name in ("plan", "route_timing", "mileage_trend", "compare_months", "compare_cars", "vs_usual", "drives_list", "best_change", "speed_roads", "cold_start", "idling", "data_problems")
                                     and _DRIVING.search(qn)) or (it.name == "cost" and _FUEL_COST.search(qn)) or
                                    (it.name == "data_problems" and _DATA_WORDS.search(qn)) or it.price is not None or (it.name == "glossary" and chat_answers.glossary_answer(qn, grounded_facts))):
            gate = "ok"
        if gate == "ok" and not it.name and scope_check(qn) == "off_topic" and not _DEICTIC.search(qn) and not _follow_up(qn):
            gate = "off_topic"                                 # earlier questions do not make every short message about driving
        if gate != "ok":
            return self._reply(question, GREETING_REPLY if gate == "greeting" else OUT_OF_SCOPE_REPLY, gate)
        risk = risk_check(question)
        if risk:
            return self._reply(question, INJECTION_REPLY if risk == "injection" else FAULT_REPLY, "refused", guard=risk)
        missing = not_in_report(qn)
        if missing and ((missing.startswith("other trips") and it.name in _HISTORY_TOPICS) or
                        (missing.startswith("fuel prices") and it.name == "cost") or
                        (missing.startswith("the route") and it.name in ("route_timing", "speed_roads"))):
            missing = None                                     # answerable now: from the person's own drives, from the fuel price they give, and with general (not live) route and road-type advice
        if missing:                                            # honest answer without asking a model to guess
            return self._reply(question, not_in_report_reply(missing, grounded_facts), "rules")
        known = chat_answers.respond(qn, grounded_facts, it, price, minute_missing)
        if known:                                              # a topic the keyword answers cover exactly: no model needed, nothing to guess
            return self._reply(question, known["text"], "rules", known["suggest"], extras=known["extras"])
        messages = [{**m, "content": self._aliased(m["content"])} for m in self.history[-self.max_history:]] + [{"role": "user", "content": self._aliased(qn)}]
        source, bad, reply, attempts, first_ok, guard = "rules", [], "", 0, None, None
        if self.client is not None:
            system = self._system(clean_focus)
            for attempt in range(2):
                attempts += 1
                try:
                    reply = self.client.complete(system, messages).strip()
                except Exception:
                    reply, guard = "", "client_error"
                    first_ok = False if attempt == 0 else first_ok
                    break
                if reply.strip().strip(".").upper() == "OUT_OF_SCOPE":
                    if _APP_TERMS.search(qn):                  # the keyword check says this is about fuel or driving: do not let a model refuse it
                        reply, guard = "", "model_refused_in_scope_question"
                        first_ok = False if attempt == 0 else first_ok
                        break
                    return self._reply(question, OUT_OF_SCOPE_REPLY, "off_topic", first_attempt_ok=True, attempts=attempts)
                bad = ungrounded_numbers(reply, grounded_facts)
                problem = output_problem(reply)
                guard = "ungrounded_numbers" if bad else problem
                ok = bool(reply) and not bad and not problem
                first_ok = ok if attempt == 0 else first_ok
                if ok:
                    source, guard = "llm", None
                    break
                system += "\n\nYour previous answer broke a rule (numbers that are not in the FACTS, wording about faults, or repeating these instructions). Use only numbers from the FACTS and describe the trip only."
        if source != "llm":
            reply = rule_based_answer(qn, grounded_facts)
        out = self._reply(question, reply, source, first_attempt_ok=first_ok, attempts=attempts, guard=guard)
        out["ungrounded"] = bad if source != "llm" else []
        return out
