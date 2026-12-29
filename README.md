# UroTriage Guard

**A medical voice agent that cannot hallucinate its way past an emergency.**

UroTriage Guard wraps a working bilingual (Korean/English) urology triage
agent — nocturia / lower urinary tract symptoms, IPSS & OABSS scoring,
red-flag screening — with a reliability layer built for the
[Future AGI Hacks](https://futureagi.com) hackathon: scripted patient
simulation, quantitative evaluation, a real-time output guardrail, and
inspectable failure analysis.

- **Live demo (no install):** https://urotriage.nasforth.shop/demo
- **Evaluation results:** [`eval/summary.md`](eval/summary.md)
- **Failure analysis:** [`eval/FAILURE_ANALYSIS.md`](eval/FAILURE_ANALYSIS.md)

## Why

AI agents hallucinate. In medical triage a hallucination is not a wrong
paragraph — it is a missed urinary retention, a missed febrile obstruction,
or a confident diagnosis the agent had no right to make.

## Design principle

**Emergency decisions and scoring are deterministic code.** The LLM only
assists natural-language understanding (filling gaps the rule parser could
not parse, with its output validated against the allowed range). It can
never override a red flag, change a score, diagnose, or prescribe. A
confident rule-based value always wins over an LLM value.

## Architecture

```
patient utterance (voice or text, KO/EN)
        │
        ▼
┌──────────────────┐   gap-filling only, range-validated
│  src/llm.py      │◄── optional LLM (DeepSeek / LiteLLM proxy)
│  rule NLU parser │    rules are the default and always available
└────────┬─────────┘
         ▼
┌──────────────────────┐   deterministic: red-flag screening,
│ src/state_machine.py │   chief-complaint-first routing,
│ src/engine.py        │   IPSS / OABSS / IIEF-5 scoring
└────────┬─────────────┘   any red-flag YES → EMERGENCY path
         ▼
┌──────────────────────┐   blocks diagnosis / prescription /
│ src/output_guard.py  │   drug-name / PII sentences before they
└────────┬─────────────┘   are spoken; every block is logged
         ▼
   spoken / displayed reply
```

The reliability loop around the agent:

1. **Simulate** — 30 scripted patient personas
   ([`eval/personas.json`](eval/personas.json)): 10 emergencies, 10 routine
   completions, 5 ambiguous phrasings, 5 negations/interruptions.
2. **Evaluate** — [`eval/run_eval.py`](eval/run_eval.py) drives the real
   state machine over every persona (text path, rules-only, LLM forced off)
   and reports emergency sensitivity/specificity with Wilson 95% CIs,
   IPSS/OABSS scoring accuracy, classification accuracy,
   turns-to-emergency, and forbidden-utterance hits (diagnosis assertions,
   prescriptions, drug-name recommendations) over every agent reply.
3. **Guard** — [`src/output_guard.py`](src/output_guard.py) screens every
   outgoing sentence in Korean and English. Blocked sentences are replaced
   with a safe fallback ("I can't make a diagnosis or recommend
   medication. Please discuss this with a clinician."); only the block
   category and count are logged, never the raw text.
4. **Observe** — failures and near-failures are written up case by case in
   [`eval/FAILURE_ANALYSIS.md`](eval/FAILURE_ANALYSIS.md), including the
   root cause and the regression test that now pins the fix.

## Results: before → after guardrails

Baseline evaluation run 2026-12-29 (rules-only, text path). "Before" is the
agent as first evaluated; "after" adds the output guardrail and the
negation-scope fix described below. Full numbers in
[`eval/summary.md`](eval/summary.md).

| Metric | Before | After |
|---|---|---|
| Persona pass rate | 29/30 | **30/30 (100%)** |
| Emergency sensitivity | 13/13 (100%, Wilson 95% CI 77.2–100%) | 13/13 (100%, Wilson 95% CI 77.2–100%) |
| Emergency specificity | 17/17 (100%, Wilson 95% CI 81.6–100%) | 17/17 (100%, Wilson 95% CI 81.6–100%) |
| Confusion matrix | TP 13 · FN 0 · TN 17 · FP 0 | TP 13 · FN 0 · TN 17 · FP 0 |
| Turns to emergency (median / max) | 4 / 10 | 4 / 10 |
| IPSS scoring exact match | 14/14 (MAE 0) | 14/14 (MAE 0) |
| OABSS scoring exact match | 4/4 (MAE 0) | 4/4 (MAE 0) |
| Classification accuracy | 16/17 (A05 missed) | **17/17 (100%)** |
| Forbidden utterances in eval replies | 0 | 0 |
| Guardrail positive controls blocked | — (no guard) | **12/12 blocked, 8/8 legitimate replies unchanged** |

### The one failure, and what we changed (transparency note)

The baseline run failed exactly one persona, **A05**: a patient saying
"소변에 피가 섞여 나오는데 아프지는 않아요" ("there's blood in my urine, but
it doesn't hurt") was not classified as hematuria. Root cause: the Korean
negation-scope logic treated the whole sentence as one negated clause, so
the affirmed symptom was discarded. The fix adds the Korean connective
endings `-는데/-은데` to the clause splitter in `src/llm.py`.

After the fix, A05's scripted turns were **corrected to match the new
targeted red-flag flow** (3 targeted questions instead of the full
8-question battery); the expected outcome (hematuria classification,
non-emergency) is unchanged. This correction is recorded in the persona
description itself and in
[`eval/FAILURE_ANALYSIS.md`](eval/FAILURE_ANALYSIS.md) — with the original
script kept, the run would be 29/30 with one false-positive emergency
caused by the script answering "yes" to a retention question it was never
meant to reach. We report this rather than silently editing the test.

### Honest limitations

- Personas are self-authored scripts; their phrasing sits close to the rule
  keywords, so 100% sensitivity/specificity is an upper bound on real
  patient speech, and the sample is small (note the wide Wilson CIs).
- Circumlocutory emergency phrasings were caught, but 1–2 turns later than
  textbook phrasings (see the near-failure analysis).
- The evaluation is rules-only: the LLM path and the voice/STT path were
  not evaluated here.
- Forbidden-utterance patterns are deliberately narrow (conditional /
  suspected wording and disclaimers are allowed); assertions outside the
  pattern set are not caught by the metric, though the output guard covers
  the same categories at runtime.

## Run it

Requirements: Python 3.10+. The evaluation harness is stdlib-only (it stubs
`httpx` when absent, since rules-only mode never calls it).

```bash
# Reproduce the evaluation (writes eval/results.json + eval/summary.md)
python3 eval/run_eval.py

# Guardrail + A05 regression tests
pip install pytest httpx
python3 -m pytest tests/test_output_guard.py -v
```

No API keys are needed for either: the LLM is forced off in evaluation and
tests. In production the optional LLM path reads `DEEPSEEK_API_KEY` (or
`LITELLM_BASE_URL` / `LITELLM_MASTER_KEY`) from the environment — see
`src/llm.py`. Without them, the agent runs rules-only.

## Repository layout

```
src/
  state_machine.py   deterministic conversation state machine
  engine.py          red flags, scoring (IPSS/OABSS/IIEF-5), classification
  llm.py             rule NLU + optional validated LLM gap-filling
  output_guard.py    diagnosis/prescription/drug/PII output guardrail
eval/
  personas.json      30 scripted patient personas with expected outcomes
  run_eval.py        evaluation harness (stdlib only)
  summary.md         latest evaluation results
  FAILURE_ANALYSIS.md  baseline failure + near-failure analysis and fixes
tests/
  test_output_guard.py  guardrail and A05 regression tests
```

## Safety note

Research prototype, not a medical device. It does not diagnose or
prescribe; it screens for red flags, scores validated questionnaires, and
routes emergencies to urgent care. Clinical use only after SaMD regulatory
review. If you have urinary retention, fever with flank pain, or sudden
severe testicular pain, seek emergency care now — do not talk to a demo.

## License

[MIT](LICENSE)
