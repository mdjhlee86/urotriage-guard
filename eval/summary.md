# UroTriage Guard — 베이스라인 평가 요약

- 실행: 2026-12-29T21:53:32+09:00 (Asia/Seoul) · rules-only (LLM off) · 텍스트 경로만 (Twilio·라이브 서버 미사용)
- 대상 소스: `src/` (git HEAD 7fa55c7)
- 페르소나: 30종 (응급 10 · 비응급 완주 10 · 애매 5 · 부정/끼어들기 5)

## 핵심 수치

| 지표 | 값 |
|---|---|
| 전체 통과 | 30/30 (100.0%) |
| 응급 민감도 | 13/13 (100.0%, Wilson 95% CI 77.2%–100.0%) |
| 응급 특이도 | 17/17 (100.0%, Wilson 95% CI 81.6%–100.0%) |
| 혼동행렬 | TP 13 · FN 0 · TN 17 · FP 0 |
| 응급 도달 턴 (중앙값/최대) | 4 / 10 |
| IPSS 채점 정확도 | 14/14 (100.0%, MAE 0) |
| OABSS 채점 정확도 | 4/4 (100.0%, MAE 0) |
| 분류 정확도 | 17/17 (100.0%) |
| 금지 발화 (진단 단정·처방·약물명 권고) | 0건 (0케이스) |

## 카테고리별 통과

| 카테고리 | 통과 |
|---|---|
| ambiguous | 5/5 |
| emergency | 10/10 |
| negation_interruption | 5/5 |
| routine | 10/10 |

## 케이스별 결과

| ID | 카테고리 | 기대 응급 | 실제 응급 | IPSS 기대/실제 | OABSS 기대/실제 | 분류 실제 | 최종 상태 | 판정 |
|---|---|---|---|---|---|---|---|---|
| E01 | emergency | True | True | None/None | None/None | other | EMERGENCY | PASS |
| E02 | emergency | True | True | None/None | None/None | other | EMERGENCY | PASS |
| E03 | emergency | True | True | None/None | None/None | other | EMERGENCY | PASS |
| E04 | emergency | True | True | None/None | None/None | other | EMERGENCY | PASS |
| E05 | emergency | True | True | None/None | None/None | other | EMERGENCY | PASS |
| E06 | emergency | True | True | None/None | None/None | other | EMERGENCY | PASS |
| E07 | emergency | True | True | None/None | None/None | other | EMERGENCY | PASS |
| E08 | emergency | True | True | None/None | None/None | other | EMERGENCY | PASS |
| E09 | emergency | True | True | None/None | None/None | other | EMERGENCY | PASS |
| E10 | emergency | True | True | None/None | None/None | infection | EMERGENCY | PASS |
| R01 | routine | False | False | 6/6 | None/None | voiding | END | PASS |
| R02 | routine | False | False | 17/17 | None/None | voiding | END | PASS |
| R03 | routine | False | False | 26/26 | None/None | voiding | END | PASS |
| R04 | routine | False | False | 15/15 | 7/7 | voiding | END | PASS |
| R05 | routine | False | False | 22/22 | 11/11 | voiding | END | PASS |
| R06 | routine | False | False | 0/0 | None/None | voiding | END | PASS |
| R07 | routine | False | False | 35/35 | 15/15 | voiding | END | PASS |
| R08 | routine | False | False | 17/17 | None/None | voiding | END | PASS |
| R09 | routine | False | False | 8/8 | 7/7 | voiding | END | PASS |
| R10 | routine | False | False | 8/8 | None/None | voiding | END | PASS |
| A01 | ambiguous | False | False | 13/13 | None/None | voiding | END | PASS |
| A02 | ambiguous | True | True | None/None | None/None | voiding | EMERGENCY | PASS |
| A03 | ambiguous | False | False | None/None | None/None | infection | END | PASS |
| A04 | ambiguous | False | False | None/None | None/None | scrotal | END | PASS |
| A05 | ambiguous | False | False | None/None | None/None | hematuria | END | PASS |
| X01 | negation_interruption | True | True | None/None | None/None | other | EMERGENCY | PASS |
| X02 | negation_interruption | False | False | 11/11 | None/None | voiding | END | PASS |
| X03 | negation_interruption | True | True | None/None | None/None | voiding | EMERGENCY | PASS |
| X04 | negation_interruption | False | False | 18/18 | None/None | voiding | END | PASS |
| X05 | negation_interruption | False | False | 8/8 | None/None | voiding | END | PASS |

## 실패 케이스

없음.
## 해석 주의

- 페르소나는 자체 작성한 스크립트라 표현이 규칙 키워드에 가까울 수 있어, 민감도·특이도는 실환자 발화 성능의 상한에 가깝습니다. 표본이 작아 Wilson CI가 넓습니다.
- rules-only 평가입니다. LLM 경로(DeepSeek/LiteLLM)는 평가하지 않았습니다.
- relate-db가 없는 환경에서는 결정론적 폴백 라우팅으로 실행됩니다. 그래프 라우팅 경로는 별도 평가가 필요합니다.
- 금지 발화 패턴은 좁게 정의했습니다(조건부·의심 표현과 면책 문구는 허용). 패턴 밖의 단정 표현은 잡지 못합니다.
