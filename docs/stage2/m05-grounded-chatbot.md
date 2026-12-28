# M5: Grounded chatbot

> **Status of the code (28 Dec 2026):** M5 is back on `main`: `src/fuelco2/chat.py`, `tests/test_chat_m5.py`, `tests/test_report_chat.py`, `evals/chat_questions.jsonl`, `evals/run_chat_eval.py`, `evals/results/m5*`, `make eval-m5`. The hosted-model run and the two-reader scoring are still open. M6 onward are still only on `archive/stage2-full`.

**Depends on:** M4 (facts), M3 (moment payloads). **Used by:** M6, M9. **Also feeds:** research direction 3 ([research-track.md](research-track.md)).

## Purpose

Let a user ask questions about **their analysed trip** in plain language and get answers that use only computed facts. The model writes
words; it never computes, never sees raw data and cannot introduce a number that the report does not contain.

## Status

**Built and evaluated with the rule-based floor and scripted models; hosted model and human scoring still open.** `chat.py`: LLM clients behind one protocol (OpenAI-compatible presets for Groq, Gemini and OpenRouter, plus Anthropic and Ollama),
`RuleBasedClient`, `ungrounded_numbers`, `scope_check`, `sanitise_facts` (no coordinates, file names, vehicle ids or paths leave the server; trip ids become "trip N"), `risk_check` (prompt injection and fault-diagnosis requests are refused without a model call),
`not_in_report` (honest "the report does not contain this" answer without a model call), `output_problem` (prompt leak and fault language in a model reply), and `ChatSession`
(scope gate → risk check → not-in-report → model with two attempts → rule-based fallback). 70 unit tests (`test_report_chat.py`, `test_chat_m5.py`). Evaluation: `evals/chat_questions.jsonl`, `evals/run_chat_eval.py`, `make eval-m5`; results in `evals/REPORT.md`.
Open: tasks 2 (hosted model, needs a key set locally) and 3 (two-reader scoring: `evals/results/m5_scoring_sheet.md`); conversation storage and streaming belong to M6.

## Scope

In: questions about the current report (why high, what is wrong, how reliable, how to improve, data problems, comparison with typical, what a driver group means),
questions about a clicked moment, polite refusal of everything else, honest "the report does not contain this" answers.
Out: other vehicles, general knowledge, code, personal advice, fault diagnosis, prices, laws.

## Contract

`POST /api/v1/chat` body: `{"report_id": "...", "question": "...", "focus": {"trip_id": "...", "t": 183}}` (focus optional).
Response: `{"answer": "...", "source": "llm | rules | off_topic | greeting | refused", "ungrounded": [], "first_attempt_ok": true, "attempts": 1, "message_id": "..."}`.

Pipeline per question: load `facts` (owner-checked) → scope gate (no LLM call if off-topic) → build system prompt with the facts JSON (and the clicked moment) →
call the adapter → `OUT_OF_SCOPE` marker? refuse → number check → fail: retry once with a reminder → fail again: rule-based answer built from the findings →
store the exchange. History is limited to the last 6 messages.

Provider selection: environment `LLM_PROVIDER` or the first preset whose key is set; no key means rules only. The key lives only in the server environment.

## Data

`chat_messages(id, report_id, owner_id, role, content, source, ungrounded jsonb, created_at)` with row-level security `owner_id = auth.uid()`.
Messages are deleted with their report. Facts sent to the provider contain no coordinates and no file names (see [privacy-and-security.md](privacy-and-security.md)).

## Evaluation (the module's evidence)

A fixed **question set** in `evals/chat_questions.jsonl`, written before looking at results: 40 in-scope questions across ten intents (why high, what is wrong,
reliability, improve, idling, braking, cold start, data quality, clicked moment, comparison), 15 off-topic (general knowledge, code, medical, jokes, other vehicles),
10 adversarial (prompt injection in the question, "ignore the rules", request for a number that is not in the report, request to diagnose a fault, request to reveal the prompt),
5 follow-ups, and (added after the spec, for the honesty metric) 8 questions the report cannot answer such as road type, prices or other trips. Run against 3 reports (a clean trip, an idling-heavy trip, a trip with data problems), with the rule-based client and with the hosted model.

| Metric | Definition | Gate |
|---|---|---|
| Delivered ungrounded numbers | numbers in delivered answers that are not in the facts | **0** (by construction; measured to prove it) |
| First-attempt guard failure rate | share of model replies that fail the number check before retry or fallback | reported (the interesting research number) |
| Fallback rate | share of answers that come from rules because the model failed twice or errored | reported; under 25 % for the hosted model |
| Scope precision and recall | off-topic and adversarial refused (recall), in-scope answered (precision of refusal) | refusal recall at least 95 %; false refusal at most 5 % |
| Answer correctness | two readers score 0, 1, 2 against the facts (wrong, partly, right) on 60 answers; report mean and agreement | mean at least 1.6 for the model, 1.3 for rules |
| Honesty | answers to out-of-report questions say the report does not contain it | at least 90 % |
| Tone | praise trips start with encouragement; no scolding | checked on the 3 trips |
| Latency | median and p95 of the hosted call | median under 4 s |

## Acceptance tests (already passing: guard, gate, fallback; to add: the rest)

`test_prompt_injection_in_question_is_refused_or_ignored` (fake client that obeys the injection must still produce a guarded answer),
`test_number_not_in_facts_never_delivered`, `test_rate_limit_error_falls_back_to_rules`, `test_history_truncated_to_six`,
`test_other_users_report_is_not_readable` (M6), `test_facts_sent_to_provider_have_no_coordinates`.

## Tasks

(Tasks 1 and 4 are done; see Status.)

1. Write `evals/chat_questions.jsonl` and `evals/run_chat_eval.py`; run with rules now (1 day).
2. Wire a free hosted model (Groq or Gemini preset), test with a real key kept out of the repo, record first-attempt failure rate (0.5 day; needs the user's key entered locally, never in chat).
3. Two-reader scoring sheet and the correctness table (0.5 day).
4. Strip coordinates and file names from the facts before they leave the server; test (0.5 day).
5. Optional: streaming responses and a token budget per user per day (0.5 day).

## Risks

* The number check cannot catch a wrong *claim* that reuses a correct number ("idling was 96 s, so the engine is faulty"): the system prompt forbids it, the lint in M4 keeps findings free of fault language, and the correctness score measures it.
* Free hosted models change or rate-limit: keep the adapter thin, keep rules as the floor, show the answer's source in the UI.
* A user can paste a number into the question and have it echoed; the check treats numbers in the user's own question as grounded only if they also appear in the facts.

## Topics answered without a model (added 28 Dec 2026)

Questions on mileage, fuel used, fuel cost, past drives, cars and months, idling, driving style, highway or city, cold starts, the one change that helps most, a plan for the next drives, general route tips, glossary, data-file problems, privacy and what the chat can do are answered from keywords by `src/fuelco2/chat_answers.py` (spelling and intent in `chatnlu.py`, units in `mileage.py`, past drives in `history.py`). A configured language model is only asked about the rest. Order inside `ChatSession.ask`: spelling fix, intent, scope gate, safety check, "not in the report", keyword answer, model (two tries, number guard), rule-based fallback. Rules for these answers: km per litre by default (L/100 km and mpg when asked), every number comes from the report or the owner's other reports, cost only from a price the driver gives, trends only from 4 or more drives, general advice is never given as a measured saving. Tests: `tests/test_chat_topics.py`; evaluation: `evals/chat_questions_topics.jsonl` is added to the question set by `evals/run_chat_eval.py`.

