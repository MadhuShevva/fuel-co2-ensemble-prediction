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
from typing import Protocol

SYSTEM_PROMPT = """You are the assistant inside a vehicle fuel and CO2 emission analysis app.
You explain one analysed trip to a non-expert.

RULES
- Use ONLY the FACTS below. Never invent numbers, causes, events or advice that are not in the facts.
- Quote numbers exactly as they appear in the facts (you may round to 1-2 decimals).
- Lead with the answer. Keep it under 120 words unless the user asks for detail. Plain language, no jargon.
- Explain "why" using the drivers (SHAP effects). If LIME is present and agrees, say the two methods agree; if it does not, say so.
- For advice use only the "tip" fields in the findings.
- If the facts do not answer the question, say what the report does not contain.
- Be honest about reliability: mention the model's accuracy when it affects how much to trust an answer, and the data warnings if relevant.
- Predictions are model estimates, not measurements, and this is not a diagnosis of a fault.
- Say "the model links X to higher fuel use", never "X caused it": explanations show what the model relies on, not physical causes.
- If facts.tone is "praise", start by encouraging the driver and say what went well (use the numbers). If it is "mixed" or "concern", be constructive and kind, never scolding.
- You only discuss the analysed trip(s), their numbers, the explanations and how to drive more efficiently based on the tips in the facts.
  If the question is about anything else (general knowledge, other topics, writing code, other vehicles, personal advice) reply with exactly: OUT_OF_SCOPE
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
    r"fuel|co2|carbon|emission|mileage|mpg|km/?l|g/km|consum|efficien|trip|drive|driving|driver|idl|brak|accelerat|"
    r"rpm|revs|gear|speed|engine|throttle|sensor|obd|shap|lime|vehicle|\bcar\b|journey|reliab|accura|spike|peak|"
    r"cold start|model|predict|forecast|estimat|upload|finding|report|measured", re.I)
# Generic words ("why", "best", "change") are in scope only when the question points at the analysed trip.
_WEAK = re.compile(
    r"why|how much|high|low|worst|best|improv|reduc|save|tip|advice|good|bad|wrong|problem|issue|fix|change|"
    r"explain|compare|average|typical|score|result|data|file|load|minute|second|drop|moment", re.I)
_DEICTIC = re.compile(r"\b(this|that|these|those|it|here)\b", re.I)
_GREETING = re.compile(r"^\s*(hi|hello|hey|thanks|thank you|ok|okay|cool|great|bye)\b[\s!.?]*$", re.I)


def scope_check(question: str, has_history: bool = False) -> str:
    """'ok' | 'greeting' | 'off_topic' (cheap deterministic gate before the LLM is called)."""
    q = question.strip()
    if _GREETING.match(q):
        return "greeting"
    if _STRONG.search(q):
        return "ok"
    if _WEAK.search(q) and (has_history or _DEICTIC.search(q)):
        return "ok"
    if has_history and len(q.split()) <= 5:      # short follow-ups such as "and the other one?"
        return "ok"
    return "off_topic"


# --- deterministic fallback ------------------------------------------------------------------

def _fmt_findings(facts, n=3, min_sev=("high", "medium")):
    return [f for f in facts["findings"] if f["severity"] in min_sev][:n]


def rule_based_answer(question: str, facts: dict) -> str:
    q = question.lower()
    s, rel = facts["summary"], facts["reliability"]
    finds = {f["id"]: f for f in facts["findings"]}
    ev = facts.get("peak_events") or []

    def lines(fs):
        return "\n".join(f"- {f['title']}. {f['detail']}" for f in fs)

    if re.search(r"reliab|accura|trust|confiden|how good|sure", q):
        extra = ""
        mv = finds.get("model_vs_measured")
        if mv:
            extra = f" On this trip: {mv['detail']}"
        return f"{rel['plain']}{extra}"
    if re.search(r"idle|idling|stopped|standing", q) and "idling" in finds:
        f = finds["idling"]
        return f"{f['title']}. {f['detail']} {f.get('tip', '')}".strip()
    if re.search(r"hard|aggress|brak|accelerat|smooth", q) and "aggressive_driving" in finds:
        f = finds["aggressive_driving"]
        return f"{f['title']}. {f['detail']} {f.get('tip', '')}".strip()
    if re.search(r"cold|warm", q) and "cold_start" in finds:
        f = finds["cold_start"]
        return f"{f['title']}. {f['detail']} {f.get('tip', '')}".strip()
    if re.search(r"data|missing|sensor|quality|upload|sampl", q):
        d = [f for f in facts["findings"] if f["id"].startswith("data_")]
        return lines(d) if d else "No data-quality problems were found in the uploaded file."
    foc = facts.get("focus")
    if foc and re.search(r"this|here|selected|moment|point|second|why", q):
        ds = "; ".join(f"{d['meaning']} ({d['direction']} it by {abs(d['effect']):.2f} g/s)" for d in foc["drivers"][:3])
        txt = (f"At {foc['time']} the predicted {s['target']} was {foc['predicted']:.2f} g/s versus a typical {foc['typical_prediction']:.2f} g/s. "
               f"Main drivers: {ds}.")
        if foc.get("agreement"):
            a = foc["agreement"]
            txt += f" LIME agrees on {a['n_shared']} of its {a['n_lime']} top factors."
        return txt
    if re.search(r"why|spike|peak|high(est)?|worst|moment|when", q) and ev:
        e = ev[0]
        ds = "; ".join(f"{d['meaning']} ({d['direction']} it by {abs(d['effect']):.2f} g/s)" for d in e["drivers"][:3])
        txt = (f"The biggest peak was at {e['time']} (about {e['start_elapsed_s']:.0f} s into the trip) and lasted {e['duration_s']} s, "
               f"reaching {e['peak']:.2f} g/s. Main drivers: {ds}.")
        hm = facts.get("highest_moment")
        if hm and hm.get("agreement"):
            a = hm["agreement"]
            txt += f" A second method (LIME) agrees on {a['n_shared']} of its {a['n_lime']} top factors."
        return txt
    if re.search(r"reduce|improve|save|lower|tip|advice|fix|better|what (should|can) i", q):
        tips = [f["tip"] for f in facts["findings"] if f.get("tip") and f["severity"] != "info"]
        return ("Based on this trip:\n" + "\n".join(f"- {t}" for t in tips[:4])) if tips else "Nothing in this trip stands out as worth changing."
    # default: the headline plus the top findings (encouragement first when the trip was efficient)
    top = _fmt_findings(facts) or facts["findings"][:2]
    cheer = ("Nice work: this was an efficient drive. " if facts.get("tone") == "praise" else "")
    return (cheer + f"{facts['headline']}\nThis trip: {s['total_g']:.0f} g over {s['distance_km']} km"
            + (f" ({s['per_km']:.0f} g/km)" if s.get("per_km") else "") + ".\n" + lines(top))


class RuleBasedClient:
    """No LLM: answers by matching the question to findings. Used as the fallback."""

    def __init__(self, facts: dict):
        self.facts = facts

    def complete(self, system: str, messages: list[dict]) -> str:
        return rule_based_answer(messages[-1]["content"], self.facts)


# --- session ---------------------------------------------------------------------------------

class ChatSession:
    def __init__(self, facts: dict, client: LLMClient | None = None, max_history: int = 6):
        self.facts = facts
        self.client = client
        self.history: list[dict] = []
        self.max_history = max_history

    def _system(self, focus: dict | None) -> str:
        parts = [SYSTEM_PROMPT, "FACTS (JSON):\n" + json.dumps(self.facts, separators=(",", ":"))]
        if focus:
            parts.append("THE USER IS LOOKING AT THIS MOMENT (JSON):\n" + json.dumps(focus, separators=(",", ":")))
        return "\n\n".join(parts)

    def ask(self, question: str, focus: dict | None = None) -> dict:
        """Returns {"answer", "source": llm|rules, "ungrounded": [...]}."""
        grounded_facts = {**self.facts, **({"focus": focus} if focus else {})}
        gate = scope_check(question, has_history=bool(self.history))
        if gate != "ok":
            reply = GREETING_REPLY if gate == "greeting" else OUT_OF_SCOPE_REPLY
            self.history += [{"role": "user", "content": question}, {"role": "assistant", "content": reply}]
            return {"answer": reply, "source": gate, "ungrounded": []}
        messages = self.history[-self.max_history:] + [{"role": "user", "content": question}]
        source, bad, reply = "rules", [], ""
        if self.client is not None:
            system = self._system(focus)
            for attempt in range(2):
                try:
                    reply = self.client.complete(system, messages).strip()
                except Exception:
                    reply = ""
                    break
                if reply.strip().strip(".").upper() == "OUT_OF_SCOPE":
                    reply = OUT_OF_SCOPE_REPLY
                    self.history += [{"role": "user", "content": question}, {"role": "assistant", "content": reply}]
                    return {"answer": reply, "source": "off_topic", "ungrounded": []}
                bad = ungrounded_numbers(reply, grounded_facts)
                if reply and not bad:
                    source = "llm"
                    break
                system += "\n\nYour previous answer used numbers that are not in the FACTS. Use only numbers from the FACTS."
        if source != "llm":
            reply = rule_based_answer(question, grounded_facts)
        self.history += [{"role": "user", "content": question}, {"role": "assistant", "content": reply}]
        return {"answer": reply, "source": source, "ungrounded": bad if source != "llm" else []}
