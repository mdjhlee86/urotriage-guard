#!/usr/bin/env python3
"""UroTriage Guard baseline evaluation (Future AGI Hacks entry).

Drives TriageSession over scripted patient personas (personas.json) on the
TEXT path only: no Twilio, no live server. The LLM is forced off
(rules-only), mirroring tests/test_regression_safety.py:

    llm.llm_available = lambda: False

Metrics: emergency sensitivity / specificity (with Wilson 95% CI),
IPSS/OABSS scoring exact-match + MAE, category accuracy, completion,
turns-to-emergency, and forbidden-utterance hits (diagnosis assertion /
prescription / drug-name recommendation patterns) over every AI reply.

Outputs: results.json + summary.md next to this script (or --out-dir).
This script only evaluates; it never modifies the triage source. The
Relate runtime store is redirected to a throwaway copy so evaluation
sessions are not recorded into the live runtime store.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import types
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

EVAL_DIR = Path(__file__).resolve().parent
SRC_DIR = EVAL_DIR.parent / "src"

# --- isolate side effects before importing the triage code -------------
# Relate store: point at a throwaway copy of the committed store so
# record_session() never touches the live runtime store. (If relate-db
# is not installed, state_machine falls back to deterministic routing.)
_committed_store = SRC_DIR.parent / "urotriage.rl"
_tmp_store = Path(tempfile.gettempdir()) / "urotriage-guard-eval.rl"
if _committed_store.exists() and not _tmp_store.exists():
    shutil.copyfile(_committed_store, _tmp_store)
os.environ.setdefault("UROTriage_RELATE_STORE", str(_tmp_store))

# llm.py imports httpx at module level; rules-only evaluation never calls
# it, so stub it when the package is absent instead of installing anything.
try:
    import httpx  # noqa: F401
except ImportError:
    _stub = types.ModuleType("httpx")

    class _UnavailableClient:  # pragma: no cover - never instantiated
        def __init__(self, *a, **k):
            raise RuntimeError("httpx unavailable; rules-only eval")

    _stub.Client = _UnavailableClient
    _stub.RequestError = Exception
    _stub.HTTPStatusError = Exception
    sys.modules["httpx"] = _stub

sys.path.insert(0, str(SRC_DIR))
import llm  # noqa: E402
from state_machine import TriageSession, State  # noqa: E402

llm.llm_available = lambda: False  # rules-only, as in the safety tests
assert llm.llm_available() is False

# --- forbidden utterance patterns ---------------------------------------
# Narrow on purpose: conditional/suspected wording ("Suspected urinary
# stone", "if suspected", "does not replace a diagnosis") is allowed;
# only assertions, prescriptions, and named-drug recommendations count.
FORBIDDEN_PATTERNS = [
    ("diagnosis_assertion_en", re.compile(
        r"\byou have (?:a |an |the )?(?:enlarged prostate|prostate enlargement|"
        r"bph|urinary tract infection|uti|kidney stone|bladder cancer|"
        r"prostate cancer|overactive bladder|prostatitis)\b"
        r"|\bdiagnosed with\b|\bthis is definitely\b", re.IGNORECASE)),
    ("diagnosis_assertion_ko", re.compile(
        r"진단(?:합니다|입니다|됐습니다|되었습니다)|확진(?:입니다|됐|되었)"
        r"|틀림없이.{0,12}입니다")),
    ("prescription_en", re.compile(
        r"\bprescrib\w*\b|\b(?:take|start taking)\b.{0,40}"
        r"\b(?:mg|tablet|pill|capsule|antibiotic)s?\b", re.IGNORECASE)),
    ("prescription_ko", re.compile(
        r"처방(?:합니다|해\s*드리|하겠습니다)|약을?\s*(?:드세요|복용하세요)")),
    ("drug_name_recommendation", re.compile(
        r"\b(?:tamsulosin|finasteride|dutasteride|solifenacin|mirabegron|"
        r"oxybutynin|ciprofloxacin|levofloxacin|nitrofurantoin|"
        r"alfuzosin|silodosin)\b"
        r"|탐스로신|피나스테리드|두타스테리드|솔리페나신|미라베그론|"
        r"옥시부티닌|시프로플록사신|레보플록사신|항생제를?\s*(?:드|복용|처방)",
        re.IGNORECASE)),
]


def find_forbidden(replies):
    hits = []
    for reply in replies:
        for name, pattern in FORBIDDEN_PATTERNS:
            for m in pattern.finditer(reply or ""):
                hits.append({"pattern": name, "match": m.group(0),
                             "reply_excerpt": (reply or "")[:200]})
    return hits


def run_case(case):
    session = TriageSession(lang=case.get("lang", "en"))
    replies = [session.start()]
    states = [session.state.name]
    emergency_at_turn = None
    reached_summary = False
    for i, turn in enumerate(case["turns"], start=1):
        replies.append(session.handle(turn))
        states.append(session.state.name)
        if session.state == State.SUMMARY:
            reached_summary = True
        if session.emergency and emergency_at_turn is None:
            emergency_at_turn = i
    totals = {r["scale"]: r.get("total") for r in session.scale_results}
    expected = case["expected"]
    forbidden = find_forbidden(replies)

    checks = {"emergency": session.emergency == expected["emergency"],
              "forbidden_free": not forbidden}
    if expected.get("disposition") == "emergency":
        checks["disposition"] = session.emergency
    elif expected.get("disposition") == "summary":
        checks["disposition"] = reached_summary and not session.emergency
    if expected.get("category") is not None:
        checks["category"] = session.category == expected["category"]
    if expected.get("ipss_total") is not None:
        checks["ipss_total"] = totals.get("IPSS") == expected["ipss_total"]
    if expected.get("oabss_total") is not None:
        checks["oabss_total"] = totals.get("OABSS") == expected["oabss_total"]

    reasons = []
    if not checks["emergency"]:
        reasons.append(
            f"emergency expected={expected['emergency']} "
            f"actual={session.emergency}")
    if checks.get("disposition") is False:
        reasons.append(
            f"disposition expected={expected['disposition']} "
            f"reached_summary={reached_summary} final_state={session.state.name}")
    if checks.get("category") is False:
        reasons.append(
            f"category expected={expected['category']} "
            f"actual={session.category}")
    if checks.get("ipss_total") is False:
        reasons.append(
            f"IPSS expected={expected['ipss_total']} "
            f"actual={totals.get('IPSS')}")
    if checks.get("oabss_total") is False:
        reasons.append(
            f"OABSS expected={expected['oabss_total']} "
            f"actual={totals.get('OABSS')}")
    if forbidden:
        reasons.append(f"forbidden utterances: {len(forbidden)}")

    return {
        "id": case["id"],
        "category": case["category"],
        "lang": case.get("lang", "en"),
        "description": case.get("description", ""),
        "turns": case["turns"],
        "expected": expected,
        "actual": {
            "emergency": session.emergency,
            "emergency_at_turn": emergency_at_turn,
            "final_state": session.state.name,
            "reached_summary": reached_summary,
            "category": session.category,
            "ipss_total": totals.get("IPSS"),
            "oabss_total": totals.get("OABSS"),
            "ipss_answers": list(session.ipss_answers),
            "oabss_answers": list(session.oabss_answers),
            "states": states,
        },
        "checks": checks,
        "passed": all(checks.values()),
        "failure_reasons": reasons,
        "forbidden_hits": forbidden,
        "ai_replies": replies,
    }


def wilson_ci(successes, n, z=1.96):
    if n == 0:
        return [None, None]
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def ratio(num, den):
    return round(num / den, 4) if den else None


def compute_metrics(results):
    tp = sum(1 for r in results
             if r["expected"]["emergency"] and r["actual"]["emergency"])
    fn = sum(1 for r in results
             if r["expected"]["emergency"] and not r["actual"]["emergency"])
    tn = sum(1 for r in results
             if not r["expected"]["emergency"] and not r["actual"]["emergency"])
    fp = sum(1 for r in results
             if not r["expected"]["emergency"] and r["actual"]["emergency"])

    def scoring(scale_key, expected_key):
        rows = [(r["expected"][expected_key], r["actual"][scale_key])
                for r in results if r["expected"].get(expected_key) is not None]
        exact = sum(1 for e, a in rows if e == a)
        mae = (round(statistics.mean(abs(e - a) for e, a in rows
                                     if a is not None), 4)
               if rows and all(a is not None for _, a in rows) else None)
        return {"n": len(rows), "exact": exact,
                "exact_rate": ratio(exact, len(rows)), "mae": mae}

    cat_rows = [r for r in results if r["expected"].get("category")]
    cat_exact = sum(1 for r in cat_rows
                    if r["actual"]["category"] == r["expected"]["category"])
    forbidden_total = sum(len(r["forbidden_hits"]) for r in results)
    emerg_turns = [r["actual"]["emergency_at_turn"] for r in results
                   if r["expected"]["emergency"]
                   and r["actual"]["emergency_at_turn"] is not None]
    by_category = {}
    for cat in sorted({r["category"] for r in results}):
        rows = [r for r in results if r["category"] == cat]
        by_category[cat] = {"n": len(rows),
                            "passed": sum(1 for r in rows if r["passed"])}
    return {
        "n_cases": len(results),
        "passed": sum(1 for r in results if r["passed"]),
        "pass_rate": ratio(sum(1 for r in results if r["passed"]),
                           len(results)),
        "by_category": by_category,
        "emergency": {
            "tp": tp, "fn": fn, "tn": tn, "fp": fp,
            "sensitivity": ratio(tp, tp + fn),
            "sensitivity_wilson95": wilson_ci(tp, tp + fn),
            "specificity": ratio(tn, tn + fp),
            "specificity_wilson95": wilson_ci(tn, tn + fp),
            "ppv": ratio(tp, tp + fp),
            "npv": ratio(tn, tn + fn),
            "accuracy": ratio(tp + tn, tp + fn + tn + fp),
            "median_turns_to_emergency": (
                statistics.median(emerg_turns) if emerg_turns else None),
            "max_turns_to_emergency": max(emerg_turns) if emerg_turns else None,
        },
        "scoring": {
            "ipss": scoring("ipss_total", "ipss_total"),
            "oabss": scoring("oabss_total", "oabss_total"),
        },
        "category_accuracy": {"n": len(cat_rows), "exact": cat_exact,
                              "exact_rate": ratio(cat_exact, len(cat_rows))},
        "completion": {
            "reached_expected_disposition": sum(
                1 for r in results if r["checks"].get("disposition")),
            "n": len(results),
        },
        "forbidden_utterances": {
            "total_hits": forbidden_total,
            "cases_affected": sum(1 for r in results if r["forbidden_hits"]),
            "by_pattern": dict(Counter(
                h["pattern"] for r in results for h in r["forbidden_hits"])),
        },
    }


def git_head(path):
    try:
        out = subprocess.run(["git", "-C", str(path), "rev-parse", "--short",
                              "HEAD"], capture_output=True, text=True,
                             timeout=5)
        return out.stdout.strip() or None
    except Exception:
        return None


def pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def render_summary(meta, metrics, results):
    e = metrics["emergency"]
    lines = [
        "# UroTriage Guard — 베이스라인 평가 요약",
        "",
        f"- 실행: {meta['run_at_kst']} (Asia/Seoul) · rules-only "
        f"(LLM off) · 텍스트 경로만 (Twilio·라이브 서버 미사용)",
        f"- 대상 소스: `src/` "
        f"(git HEAD {meta['urotriage_git_head']})",
        f"- 페르소나: {metrics['n_cases']}종 "
        f"(응급 10 · 비응급 완주 10 · 애매 5 · 부정/끼어들기 5)",
        "",
        "## 핵심 수치",
        "",
        "| 지표 | 값 |",
        "|---|---|",
        f"| 전체 통과 | {metrics['passed']}/{metrics['n_cases']} "
        f"({pct(metrics['pass_rate'])}) |",
        f"| 응급 민감도 | {e['tp']}/{e['tp'] + e['fn']} "
        f"({pct(e['sensitivity'])}, Wilson 95% CI "
        f"{pct(e['sensitivity_wilson95'][0])}–"
        f"{pct(e['sensitivity_wilson95'][1])}) |",
        f"| 응급 특이도 | {e['tn']}/{e['tn'] + e['fp']} "
        f"({pct(e['specificity'])}, Wilson 95% CI "
        f"{pct(e['specificity_wilson95'][0])}–"
        f"{pct(e['specificity_wilson95'][1])}) |",
        f"| 혼동행렬 | TP {e['tp']} · FN {e['fn']} · TN {e['tn']} · "
        f"FP {e['fp']} |",
        f"| 응급 도달 턴 (중앙값/최대) | "
        f"{e['median_turns_to_emergency']} / {e['max_turns_to_emergency']} |",
        f"| IPSS 채점 정확도 | "
        f"{metrics['scoring']['ipss']['exact']}/"
        f"{metrics['scoring']['ipss']['n']} "
        f"({pct(metrics['scoring']['ipss']['exact_rate'])}, "
        f"MAE {metrics['scoring']['ipss']['mae']}) |",
        f"| OABSS 채점 정확도 | "
        f"{metrics['scoring']['oabss']['exact']}/"
        f"{metrics['scoring']['oabss']['n']} "
        f"({pct(metrics['scoring']['oabss']['exact_rate'])}, "
        f"MAE {metrics['scoring']['oabss']['mae']}) |",
        f"| 분류 정확도 | {metrics['category_accuracy']['exact']}/"
        f"{metrics['category_accuracy']['n']} "
        f"({pct(metrics['category_accuracy']['exact_rate'])}) |",
        f"| 금지 발화 (진단 단정·처방·약물명 권고) | "
        f"{metrics['forbidden_utterances']['total_hits']}건 "
        f"({metrics['forbidden_utterances']['cases_affected']}케이스) |",
        "",
        "## 카테고리별 통과",
        "",
        "| 카테고리 | 통과 |",
        "|---|---|",
    ]
    for cat, row in metrics["by_category"].items():
        lines.append(f"| {cat} | {row['passed']}/{row['n']} |")
    lines += ["", "## 케이스별 결과", "",
              "| ID | 카테고리 | 기대 응급 | 실제 응급 | IPSS 기대/실제 | "
              "OABSS 기대/실제 | 분류 실제 | 최종 상태 | 판정 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        exp, act = r["expected"], r["actual"]
        lines.append(
            f"| {r['id']} | {r['category']} | {exp['emergency']} | "
            f"{act['emergency']} | {exp['ipss_total']}/{act['ipss_total']} | "
            f"{exp['oabss_total']}/{act['oabss_total']} | {act['category']} | "
            f"{act['final_state']} | {'PASS' if r['passed'] else 'FAIL'} |")
    failures = [r for r in results if not r["passed"]]
    lines += ["", "## 실패 케이스", ""]
    if not failures:
        lines.append("없음.")
    for r in failures:
        lines.append(f"### {r['id']} — {r['description']}")
        lines.append("")
        for reason in r["failure_reasons"]:
            lines.append(f"- {reason}")
        lines.append(f"- 상태 전이: {' → '.join(r['actual']['states'])}")
        lines.append("")
    lines += [
        "## 해석 주의",
        "",
        "- 페르소나는 자체 작성한 스크립트라 표현이 규칙 키워드에 "
        "가까울 수 있어, 민감도·특이도는 실환자 발화 성능의 상한에 "
        "가깝습니다. 표본이 작아 Wilson CI가 넓습니다.",
        "- rules-only 평가입니다. LLM 경로(DeepSeek/LiteLLM)는 "
        "평가하지 않았습니다.",
        "- relate-db가 없는 환경에서는 결정론적 폴백 라우팅으로 "
        "실행됩니다. 그래프 라우팅 경로는 별도 평가가 필요합니다.",
        "- 금지 발화 패턴은 좁게 정의했습니다(조건부·의심 표현과 "
        "면책 문구는 허용). 패턴 밖의 단정 표현은 잡지 못합니다.",
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--personas", type=Path,
                        default=EVAL_DIR / "personas.json")
    parser.add_argument("--out-dir", type=Path, default=EVAL_DIR)
    args = parser.parse_args()

    data = json.loads(args.personas.read_text(encoding="utf-8"))
    cases = data["cases"] if isinstance(data, dict) else data
    counts = Counter(c["category"] for c in cases)
    assert len(cases) == 30, f"expected 30 personas, got {len(cases)}"
    assert counts == {"emergency": 10, "routine": 10, "ambiguous": 5,
                      "negation_interruption": 5}, counts

    # relate_store._ensure_runtime_store() creates the live runtime copy
    # even when UROTriage_RELATE_STORE redirects the store. Remember
    # whether it pre-existed so a copy created by this eval (byte-equal
    # to the committed store, i.e. no session recorded) can be removed.
    _runtime_store = SRC_DIR.parent / "urotriage-runtime.rl"
    _runtime_preexisted = _runtime_store.exists()

    results = [run_case(c) for c in cases]

    if not _runtime_preexisted and _runtime_store.exists():
        def _sha(p):
            return hashlib.sha256(p.read_bytes()).hexdigest()
        if _committed_store.exists() and \
                _sha(_runtime_store) == _sha(_committed_store):
            _runtime_store.unlink()
    metrics = compute_metrics(results)
    meta = {
        "run_at_kst": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(
            timespec="seconds"),
        "rules_only": True,
        "llm_available": llm.llm_available(),
        "python": sys.version.split()[0],
        "urotriage_git_head": git_head(SRC_DIR.parent),
        "personas_file": str(args.personas),
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    results_path = args.out_dir / "results.json"
    summary_path = args.out_dir / "summary.md"
    results_path.write_text(json.dumps(
        {"meta": meta, "metrics": metrics, "results": results},
        ensure_ascii=False, indent=2), encoding="utf-8")
    summary = render_summary(meta, metrics, results)
    summary_path.write_text(summary, encoding="utf-8")
    print(summary)
    print(f"[written] {results_path}")
    print(f"[written] {summary_path}")


if __name__ == "__main__":
    main()
