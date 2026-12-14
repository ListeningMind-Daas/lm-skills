# lm-skills 스킬 스키마 — 태스크 스킬 한 벌의 모양

이 문서는 키트의 태스크 스킬이 **어떤 파일 · 어떤 칸**으로 이루어지는지 한 곳에 모은 것이다.
규칙의 정본은 각 검사 수단(감사기 · selftest · 렌더러 · 사본 검사)이고, 이 문서는 그 위치를 가리킨다.
칸마다 «강제»(검사가 막는다)와 «관례»(지금 스킬들이 그렇게 쓰지만 검사가 없다)를 구분한다.

## 1. 패키지 구성

| 경로 | 언제 필요한가 | 강제 수단 |
|---|---|---|
| `SKILL.md` | 항상 | `audit_skill.py` — frontmatter · 선언 블록 · 미작성 칸 · 크레딧 결정식 · 4-Label |
| `CHANGELOG.md` | 항상 — 결함 · 고친 방법 · 재발 검사. 실측 수치는 적지 않는다 | 관례(모든 스킬에 있음) |
| `references/lm-data-contract.md` | 항상 — 데이터 계약 정본 사본 | 감사 P1(없음 · 해시 불일치) · `shared/verify_shared.py` |
| `references/report-contract.md` | `flags=report` | 감사 P1 · `verify_shared.py` |
| `references/themes-schema.md` · `context-schema.md` | 분류 사전 · `flags=context` | `verify_shared.py` |
| `references/<스킬 고유>.md` | 스킬이 필요할 때(온보딩 · 해석 안내 등) | 없음 |
| `scripts/render_report.py` · `selftest_render.py` | `flags=report` | 감사 P0(렌더러 없음) · `verify_shared.py` |
| `scripts/check_refmonth.py` · `trend_yoy.py` | `flags=monthly` | `new_skill.py`가 배치 · `verify_shared.py` |
| `scripts/coverage_curve.py` | `flags=expand` | 같음 |
| `scripts/series_dedup.py` · `build_universe.py` · `selftest.py` | 항상 | 같음 · 감사 P1(selftest 없음) |
| `scripts/<스킬 고유>.py` | 수집 · 집계 · 조립 | 스킬 selftest |
| `assets/fixtures/` | 합성 응답 — 모의 실행 · selftest 용. 실제 조회 결과를 넣지 않는다 | 스킬 selftest |
| `assets/report.example.json` | `flags=report` — 이 스킬 결과 모양의 견본 | 감사 P1(없음 · 공유 견본 그대로) |
| `assets/report.sample.json` | `flags=report` — 공유 견본 사본 | `verify_shared.py` |
| `assets/context.json` · `validation-table.json` · `themes.json` | `flags=context` | 감사 P0(없음 · 미작성) |
| `evals/evals.json` | 항상 — 2케이스 이상, 함정을 밟는 카테고리 | 감사 P1(미작성 칸) · P2(없음) |
| `README.md` | 선택 | 관례 없음(한 스킬에만 있음) |

키트에 두지 않는 것: API 키 · 서버 주소 · 회사 이름과 브랜드(→ 작업 공간 `work/<스킬>/`) · 실데이터 실행 결과 ·
외부 자원(CDN 글꼴 · 차트 라이브러리) · 스킬마다 다른 렌더러 · 스킬 폴더 밖을 찾는 경로 탐색.

## 2. SKILL.md 머리(frontmatter)

| 키 | 값 | 강제 |
|---|---|---|
| `name` | 영문 소문자와 하이픈 · 폴더 이름과 같음 | 감사 P0 |
| `description` | 한국어. 잡 정의 → 커넥터 → 결과물 → 트리거 발화 인용 3개 이상 → «이 말을 안 써도 켠다» → 경계(어느 스킬로 보내나) | 감사 P0(없음) · P1(짧음 · 발화 없음) |
| `license` | `MIT` | 감사 P2 |
| `metadata.version` | 판 번호 정본. 바꾸면 `CHANGELOG.md`도 | 관례 |

이 밖의 키(`allowed-tools` · `author` · `locale` · `service_type` · `category` · `tags` 등)는 두지 않는다.

## 3. 의무 선언 블록

> **커넥터 목록의 정본은 이 문서가 아니다.** 운영 명세가 바뀌면 `api-lock.json`(plug-into-your-ai-agents) → 데이터 계약 §1 표 순서로 반영되고,
> 이 문서는 계약 표를 가리킨다.

frontmatter 바로 아래 한 줄. 감사기는 문서 문구가 아니라 이 선언으로 의무를 정한다.

```
<!-- lm-skill: kind=task; connectors=<커넥터,…>; flags=<flag,…>; traps=<T#,…> -->
```

| 칸 | 값 | 따라오는 의무 |
|---|---|---|
| `kind` | `task`(분석 스킬) · `meta`(스킬을 만드는 스킬) | — |
| `connectors` | 커넥터 **계열** 이름 — 데이터 계약 §1 «커넥터와 크레딧» 표 이름의 첫 마디(`keyword_info`는 `keyword_info/monthly_volume`을, `serp`는 `serp/live`를 포함). 목록을 여기에 옮겨 적지 않는다 | «커넥터와 크레딧» 표에 커넥터마다 결정식 |
| `flags` | `monthly` | T1 · T2 · T3 · T4 · T6 처리 + 공유 스크립트 2종 |
| | `expand` | T7(절단) 처리 |
| | `share` | T8(논브랜드 분리) 처리 |
| | `report` | 렌더링 계약 · 공통 렌더러 · 견본 |
| | `context` | 맥락 파일 셋 · STEP 0 맥락 읽기 |
| `traps` | 위 flags 에서 나온 함정 + T5(항상) | 본문에 «어느 STEP에서 어떻게» |

## 4. SKILL.md 본문 절

| 절 | 들어가는 것 | 강제 |
|---|---|---|
| 핵심 원칙 · 답하는 질문 표(`Q1`…) | 질문 · 완료 기준 | 관례 |
| `## 데이터 계약` | 함정 표(함정 · 처리 위치 · 상태) | 감사 P0/P1(함정별) |
| `## 커넥터와 크레딧` | 커넥터 · 용도 · 결정식 표 + 총액 식 + 계산 예 | 감사 P0(곱하기가 붙은 항 없음) · P1(범위 표기) |
| `## 번들 자산` | 파일 · 하는 일 · 쓰는 곳 | 관례 |
| `## 사전 확인` | 착수 전 확인 목록(국가 · 설정 · 크레딧 상한 · 범위 밖 요청) | 관례 |
| `## 실행 순서` | `### STEP n` — 명령 블록 + 그 단계의 규칙 | 스킬 selftest(문서 예시 명령을 실제로 돌린다) |
| `## 산출물` | 파일별 컬럼 · 키 목록 = 스크립트 실제 출력 | 감사 P1 · 스킬 selftest 대조 |
| `## 4-Label` | `[실제 데이터]` · `[추정]` · `[가정]` · `[데이터 공백]` — 이 스킬에서의 적용 | 감사 P0(적용 4/4 아님) |
| `## 한계` | 데이터가 답하지 못하는 것 | 관례 |
| `## 리포트` | 레이아웃 · 첫 화면 · 섹션별로 넣을 것 | 감사 P1/P2 |
| `## 우리 맥락` | `flags=context`일 때 STEP 0 | 감사 P1 |

본문 말투는 '~다'체 한국어. 변경 이력은 본문이 아니라 `CHANGELOG.md`에 쓴다.

## 5. 실행 폴더 (관례)

수집 계층은 스킬마다 고유 스크립트(`collect.py` 등)라 아래 모양은 검사로 강제되지 않는다.
지금 호출 원장을 쓰는 스킬(`read-search-context` · `find-journey-leaks` 등)의 모양이고,
새 스킬은 이 모양을 따른다.

```
work/<스킬>/<YYYYMMDD-HHMMSS>-<시드>/
  request.json        요청 원문 · 입력 · 상한 · 공급원 · 조회일 · 견적
  raw/                커넥터 원본 응답(가공하지 않는다 · 요청 헤더 · 키를 쓰지 않는다)
  calls.jsonl         호출 원장 — 호출 한 번에 한 줄
  out/                집계 결과(csv · json) · brief.md · facts.json
  analysis.json       에이전트가 쓰는 유일한 파일(해석)
  report.json         조립 결과 → report.html · report.calls.csv · report.cost.json · report.xlsx
```

| 파일 | 칸 (read-search-context 기준) |
|---|---|
| `request.json` | `request`(요청 원문) · 입력 칸(`seed` · `gl` · `lang` · `limit` …) · `budget` · `time_point` · `source`(api · mcp) · `queried_at` · `estimate` |
| `calls.jsonl` | `id` · `at` · `step` · `tool` · `params` · `purpose` · `returned` · `cost`(응답 `cost_detail.total_cost`) · `raw`(원본 경로) · `status` · `source` |

- 공급원이 `mcp`여도 원장은 같은 모양이다 — 커넥터 원본을 `ingest`로 넣고 건수를 대조하며, 비용이 응답에 없으면 사람이 준 값을 적는다(0으로 채우지 않는다).
- 원본 재사용은 같은 실행 폴더의 `raw/`에서 한다. 세션 캐시 · 숨은 전역 캐시를 두지 않는다.

## 6. 해석 파일 `analysis.json` (스킬마다 다름 · 공통 규칙은 강제)

칸 이름은 스킬이 정하고 `out/analysis.template.json`으로 내보낸다. 공통 규칙은 스킬의 `assemble` 단계가 검사한다.

- 숫자는 사실 ID(`{{F3}}` 등)로만 쓴다. 단위는 사실 ID에 붙어 나온다.
- 근거는 근거 번호(`E2-AI` · `E2-1`)와 경로 번호(`P1`)로 가리킨다.
- 결론 한 문장 · 반대 근거 · 실행 카드(제목 · 검색어 · 담당 · 가설 · 결과물 · 확대/수정/중단 조건 · 순서 이유)를 둔다.
- 받은 데이터에 없는 검색어 · 근거 번호가 있으면 조립하지 않는다(경고가 아니라 멈춤).
- 해석 · 가설은 `(해석)` · `(가설)`로 표시하고 인과를 단정하지 않는다. 권고에 시기 표현을 쓰지 않는다.

## 7. 리포트 입력 `report.json` (강제)

입력 형식의 정본은 `python3 scripts/render_report.py --schema`, 규칙의 정본은 `references/report-contract.md`다.
맨 위 칸: `meta`(`layout` 포함) · `kpis` · `boundary`(필수) · `lede_html`(필수) · `scope`(7칸) · `facts`(`F#` → 값 · 단위 · 라벨 · 출처 · 계산) ·
`provenance`(`calls` · 견적 — 호출 원장에서 만든다 · 응답의 `used_credits`는 API 키 단위 월간 누적이라 싣지 않는다) · `sections`(블록: paragraph · table · chart · finding · action · message · implication · risks · next · tasks · support · details).
렌더러는 계약 위반(사실 목록을 거치지 않은 숫자 · 메타 없는 차트 · 호출 기록 누락 등)이면 렌더하지 않는다.
차트는 렌더러가 그리는 inline SVG 뿐이다.
