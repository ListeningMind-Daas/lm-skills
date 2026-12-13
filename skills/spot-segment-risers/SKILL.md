---
name: spot-segment-risers
description: |
  품목(예: 선크림) 아래 **세그먼트 후보**(톤업 · 차단 방식 · 피부 타입처럼 경쟁 구도를 바꾸는 한정어 묶음) 가운데
  지정한 **고객층**(성별 all/f/m × 연령대)이 유독 많이 찾고 검색이 늘고 있는 것을 보여 준다.
  시드 키워드에서 `trend_finder`(issue_list) 급부상 이슈와 `intent_finder` 연관 검색어로 후보를 모으고,
  사람이 정한 **세그먼트 사전**(`themes.json` · 품목과 한정어)으로 품목 · 세그먼트 후보를 가른 뒤,
  `keyword_info`(ads_metrics로 거른 뒤 `all`)의 48개월 검색량과 한국 `demography`(성별·연령 비율)로
  세그먼트 후보마다 **고객층 비중 배수**(고객층 비중 ÷ 같은 품목 평균) · 증감 · 합계 안 비중 변화를 낸다.
  한 장에는 품목 하나만 싣는다. 마케터·MD·콘텐츠 기획자가 이 고객층에게 품목의 어느 세그먼트를 먼저 다룰지 정할 때 쓴다.

  "20대 여성한테 요즘 뜨는 거 뭐야" · "30대 남성이 유독 찾는 선크림 세그먼트 찾아줘" ·
  "선크림·쿠션에서 20대 여성 비중이 유독 큰 검색어 보여줘" · "MZ 여성 타깃 다음 분기 아이템 후보 뽑아줘" ·
  "40대 이상에서 새로 등장한 검색어 있어?" · "이 카테고리에서 우리 타깃 연령대가 과하게 찾는 게 뭐야"
  같은 요청이면 반드시 이 스킬을 쓴다.

  사용자가 «세그먼트»라는 말을 쓰지 않아도, **특정 성별·연령 집단을 기준으로** 품목 안에서 무엇이 뜨는지·누가 유독 찾는지를
  묻는 요청이면 켠다. 성 · 연령은 **고객층**이고 세그먼트가 아니다 — 세그먼트는 품목 아래 한정어 묶음이다.
  경계: 고객층 구분 없이 «전체적으로 무엇이 뜨는가»(성장률·가속도·지속성·확산 등급)는 `spot-trends`,
  품목 아래 세그먼트 구조 자체를 찾는 일은 `discover-sub-markets`, 시장 규모·유니버스는 `map-your-market`,
  나라끼리 비교는 `compare-markets-across-countries`. 성·연령 비율은 **한국(gl=kr)만** 반환된다 —
  일본·미국 요청이면 고객층 없이 세그먼트 후보의 증감만 내고 그 사실을 적는다.
license: MIT
metadata:
  version: "0.7.0"
---

<!-- lm-skill: kind=task; connectors=trend_finder,intent_finder,keyword_info; flags=monthly,expand,report; traps=T1,T2,T3,T4,T5,T6,T7 -->

# Spot Segment Risers — 고객층이 유독 찾는 세그먼트 후보

> **두 축을 섞지 않는다.** ① **세그먼트 후보** = 품목 아래 경쟁 구도를 바꾸는 한정어 묶음(톤업 · 차단 방식 · 피부 타입 …) —
> 사람이 정한 세그먼트 사전(`themes.json`)으로 가른다. 사전에 걸리지 않은 브랜드 · 일반어는 **분류 밖** 묶음으로 합계에만 든다.
> ② **고객층** = 성별 × 연령. 고객층 수치는 **측정값이 아니라 파생값**이다. `demography`는 검색어별 **현재 시점 하나**의
> 성별 비율과 연령 비율(주변 분포)이라, 고객층 전년비는 전체 전년비와 같다. 고객층마다 달라지는 것은 **비중 배수**
> (어느 세그먼트 후보가 품목 평균보다 이 고객층 비중이 큰가)와 절대 증가량뿐이다. 둘 다 작은 기저에서 폭발하므로 게이트 없이는 순위를 내지 않는다.
>
> 성 · 연령 비율로만 검색어를 줄 세운 결과는 «고객층별 급상승 검색어»이지 세그먼트가 아니다(0.5.0 까지의 결함 · CHANGELOG 0.6.0).

## 데이터 계약

이 스킬은 `references/lm-data-contract.md`(정본 사본)를 따른다. 해당 함정과 처리 위치:

| 함정 | 처리 위치 | 상태 |
|---|---|---|
| T5 표기변형 canonical 정규화 | STEP 3 (후보 병합) · STEP 6 (같은 검색의 중복 · 표기변형 대표 · 묶음 하한~상한) | ✅ |
| T1 기준월·지연 3종 표기 | STEP 5.5 · 리포트 머리 | ✅ |
| T2 마지막 달 완결성 점검 | STEP 5.5 (`check_refmonth.py`) · STEP 6 (마지막 달 제외 기본 · `provisional`) | ✅ |
| T3 volume_trend 대신 전년 동기 비교 | STEP 6 (`yoy` = 최근 3개월 창 ÷ 전년 같은 창) | ✅ |
| T4 기저 볼륨 게이트 | STEP 7 (전체 게이트 · 고객층 게이트 · 과대 지수 볼륨 게이트 · 묶음 헤드라인 게이트) | ✅ |
| T6 결측 월 처리 | STEP 6 (`계산 불가` · 신규 판정만 과거 결측을 «등장 전»으로 읽음) · STEP 8 (묶음 모집단 고정) | ✅ |
| T7 절단(limit) 검사 — 절단이면 수렴 판정 보류 | STEP 1 · STEP 2 (`segment_candidates.py`가 issue_list · intent_finder 절단을 원장과 «수집 사실»에 남김) | ✅ |
| §1 `trend_finder` 규칙 — 빈 결과는 실측·0 과금 · 기간 넓혀 재조회 · 검색량 없음 · 요약은 `[추정]` · 구글 기반 · 범위 밖 이슈를 거른 건수로 판단 | 예산 · STEP 1 · STEP 3 (범위 점검 · 범위 미확인 보류) · 한계 | ✅ |

> 이 표는 선언이다. 실제 처리는 아래 STEP 본문에 있다.

## `spot-trends`와의 경계

| | `spot-trends` | `spot-segment-risers` (이 스킬) |
|---|---|---|
| 단위 | 검색어의 **전체** 추세 신호 | 품목 아래 **세그먼트 후보**(사전 한정어 묶음) × **고객층**(성별 × 연령) |
| 순위 기준 | 성장률·가속도·지속성·확산 백분위 등급 | 세그먼트 후보의 **고객층 비중 배수** · 절대 증가 · 합계 안 비중 변화 · 신규 등장 |
| 쓰는 필드 | `monthly_volume` | `monthly_volume` + `demography`(kr만) |
| 후보 | trend_finder 이슈 (+사용자 후보) | trend_finder 이슈 + intent_finder 연관 검색어 + 시드 |

후보 수집 · 넓힘 · 스크린 게이트는 `spot-trends`와 같은 방식이다(이슈 후보 → `ads_metrics` 스크린 `volume_avg × 3 ≥ 3,000` → `all`).
«고객층 구분 없이 무엇이 뜨나»가 질문이면 `spot-trends`로, «품목 아래 어떤 세그먼트가 있나»를 처음 찾는 일이면 `discover-sub-markets`로 보낸다.
이 스킬은 성장 등급을 매기지 않고, 세그먼트를 스스로 발견하지 않는다 — 세그먼트 사전은 사람이 쓰고(아래 STEP 0), 분류 밖 비중이 크면 사전을 보강하라는 질문을 낸다.

## 커넥터와 크레딧

| 커넥터 | 용도 | 크레딧 결정식 |
|---|---|---|
| `trend_finder` | 시드 주변 급부상 이슈로 후보 모으기(issue_list · 검색량 없음) | `50 × 결과가 있는 호출 + 2 × 반환 이슈` — 빈 결과 호출 0 · 호출 전 상한 `50 + 2 × limit` |
| `intent_finder` | 시드의 연관 검색어로 후보 확장(문자열만 반환) | `30 × 입력 + 2 × 반환` |
| `keyword_info` | 1단 `ads_metrics` 스크린 → 2단 `all`(48개월 · demography) | `1 × N + 10 × M` |

### 예산 (결정식 · 호출 전에 사용자에게 제시)

```
trend_finder  = 50 × 결과가 있는 호출 + 2 × 반환 이슈      # 빈 결과 호출 0 (계약 §1)
                호출 전 상한 = (50 + 2 × limit) × C          # C = 시드 수 × 조회 기간 수(14일, 비면 90일)
intent_finder = 30 × 시드 수 + 2 × 반환 검색어               # 상한 = 30 × 시드 수 + 2 × limit × 시드 수
keyword_info  = 1 × N (ads_metrics · 후보 전량) + 10 × M (all · 스크린 통과분, --max-all 로 상한)
합계 상한     = (50 + 2 × L_tf) × C + (30 + 2 × L_if) × 시드 수 + N + 10 × M
```

상한 예시(시드 2개 «선크림»·«쿠션» · issue_list limit 30 · 두 시드 모두 90일로 넓힘(C = 4) · intent_finder limit 100 ·
`--max-all 80`): trend_finder (50 + 2 × 30) × 4 = 440 · intent_finder (30 + 2 × 100) × 2 = 460 ·
N ≤ 시드 2 + 이슈 120 + 연관 200 = 322 · all 10 × 80 = 800 → **합계 상한 2,022**.
**2단 대상 수 M이 총액을 지배한다** — 후보를 그대로 `all`에 넣지 않는다(10배). 실소비는 응답 `cost_detail.total_cost` 합이
유일한 기준이고, `segment_candidates.py`가 원장(`ledger.json`)에 호출마다 남긴다. 고객층 지표가 필요한 kr 실행은
`demography`가 오는 `all`을 쓴다. 고객층이 없는 jp · us 실행은 `ads_info`로 받아도 된다(계약 §1 v1.3 — 단가는 첫 호출 `cost_detail`로 확인). `all` 단가 10은 계약 값이며 배포 환경마다 다를 수 있다 —
첫 `all` 호출의 `cost_detail`로 확인하고 견적을 다시 계산한다.

## 번들 자산

| 파일 | 하는 일 | 쓰는 곳 |
|---|---|---|
| `scripts/segment_candidates.py` | **수집**(issue_list · intent_finder 응답 → 후보 · 출처 CSV · 넓힘 · 절단 · 크레딧 대조) · **스크린**(ads_metrics → all 대상) · **원장**(호출마다 조건 · 반환 · cost_detail · 원본 파일) (이 스킬 고유) | STEP 1~5 |
| `scripts/segment_dict.py` | 세그먼트 사전 읽기 · 검색어 하나를 품목 · 세그먼트 후보(또는 분류 밖)로 가르기 (이 스킬 고유 — 스크린 · 계산이 import) | STEP 4 · 6 · 8 |
| `scripts/segment_risers.py` | demography 파서 · 고객층 비중 · 급등 · 신규 · 품목별 비중 배수 · 게이트 · 품목 × 세그먼트 후보 묶음 (이 스킬 고유) | STEP 6~8 |
| `scripts/build_report.py` | `brief`(품목 하나를 골라 사실 목록 · 합계와 다르게 움직이는 세그먼트 후보 · 작성 틀) → `review-task` · `review`(쓰지 않은 검토자의 판정 기록) → `assemble`(해석 검사 + `report.json`) (이 스킬 고유) | STEP 9 |
| `scripts/analysis_gate.py` | 해석 파일의 공통 검사 · 검토 과제와 기록(공유 — `build_report.py`가 import) | STEP 9 |
| `scripts/render_report.py` | 공통 렌더러 — 계약 위반이면 렌더하지 않는다 (공유) | STEP 9 |
| `scripts/check_refmonth.py` | 데이터 기준월 · 지연 · 마지막 달 완결성 (공유) | STEP 5.5 |
| `scripts/series_dedup.py` | 표기 정규화 · 같은 검색의 중복 판정 (공유 — 두 고유 스크립트가 import) | STEP 3 · 6 |
| `scripts/trend_yoy.py` | 개별 검색어 전년 동기 검증 (공유 · 교차확인) | STEP 8 |
| `scripts/build_universe.py` · `scripts/coverage_curve.py` | 공유 사본 — 이 스킬 절차에서는 쓰지 않는다(유니버스 · 수렴 판정은 `map-your-market`) | — |
| `scripts/selftest.py` · `scripts/selftest_render.py` | 공유 스크립트 계약 · 렌더러 회귀 검사 + `selftest_*.py` 실행 | 스킬 수정 후 |
| `scripts/selftest_segments.py` | 이 스킬 고유 회귀 검사(G1~G9 — 빈 결과 넓힘 · 절단 · 스크린 · 기저 폭발 · 신규 · 중복 · 결측 · 잠정 · jp 사양 · 파서 · 리포트(후보 계산 · 틀 거부 · 견본 일치 · 글 규칙 · 검토 지문) · 컬럼 대조 · 범위 점검(범위 미확인 인명 이슈 보류 · `--include` 승격 · 창 이후 이슈)) | 스킬 수정 후 |
| `assets/themes.json` | **세그먼트 사전 견본**(선크림 · 쿠션 kr) — 품목 · 세그먼트 한정어 · 분류 밖 이름. 품목마다 복사해 새로 쓴다 | STEP 0 · 4 · 6 |
| `assets/entity_rules.json` | 범위 점검의 불용어 · 꼬리말 규칙(연관어 토큰 공유 판정 · 후보 CSV `entity` 줄기) — 세그먼트 묶음에는 쓰지 않는다 | STEP 3 |
| `assets/fixtures/*.json` | 합성 응답(issue_list 빈 결과 · 절단 · intent_finder 절단 · ads_metrics · kr all(기저 폭발 · 신규 · demography 없음 · 결측 · 마지막 달 급락) · jp all)과 합성 세그먼트 사전(`themes.json` · `themes_jp.json`) — selftest 전용 | 스킬 수정 후 |
| `assets/fixtures/analysis.json` · `review.json` | 픽스처 해석(합성 픽스처에서 읽은 결론)과 그 해석에 대한 쓰지 않은 검토자의 판정 기록 | STEP 9 참고 |
| `assets/report.example.json` | 이 스킬 리포트 견본 — 실측 예시(조회일 2026-12-08~12-10 · 사전 보강 수집만 12-10 · 수집 «KR 선크림·쿠션» 중 품목 «선크림» 한 장 · 20대 여성 · 사전 `assets/themes.json`) | STEP 9 참고 |
| `assets/fixtures/report.expected.json` | 합성 픽스처를 STEP 1~9로 돌리고 픽스처 해석으로 조립한 기대 출력(자가검증 대조용) | STEP 9 참고 |
| `references/segment-dictionary.md` | 세그먼트 사전 형식 — 이 스킬이 더한 키(`items` · 테마 `items` · `not_segment` · `no_match`)와 패턴 맞추는 법 | STEP 0 |
| `assets/themes.template.json` · `references/themes-schema.md` | 공유 사본 — 사전 형식(이 스킬이 더한 `items` · 테마 `items` · `not_segment`는 `references/segment-dictionary.md`) | STEP 0 |

## 회사 분류 사전 (선택 · 0크레딧)

회사가 가진 분류 사전(엑셀 · CSV · JSON — 구분 · 이름 · 별칭 · 메모 네 칸)이 있으면 STEP 0 의 `themes.json`(세그먼트 사전)에 합친다.
같은 항목은 회사 사전을 따르고, 합친 사전의 `_출처` 에 항목마다 회사 · 스킬이 남는다. 형식은 `references/themes-schema.md` «회사 분류 사전».

```bash
python3 scripts/client_dict.py import company_dict.csv -o client_dict.json    # 오류(짧은 별칭 · 두 브랜드에 겹친 표기 · 모르는 구분)면 멈춘다
python3 scripts/client_dict.py apply client_dict.json --into themes.json -o themes.json
```

조립 뒤 · 렌더 전에 `python3 scripts/client_dict.py stamp report.json --client client_dict.json --applied themes.json` 를 돌린다. `stamp` 는 리포트 데이터 범위에 «분류 사전» 줄(어느 회사 사전 · 회사 항목 수 · 스킬 기본 항목 수)을 적는다. 회사 사전 파일과 합친 사전은 실행 폴더에 두고 공개 저장소에 올리지 않는다.

## 지표와 계산식 · 차트 기준

리포트의 숫자마다 API 응답 값을 그대로 옮긴 것(원값)인지, 집계 · 파생 · 판정으로 가공한 것인지와 산술식을 `references/metrics.json` 에 적었다(형식 `references/metrics-schema.md`).
렌더러가 부록에 «지표와 계산식» 표를 싣고, 어느 지표에도 맞지 않는 숫자가 있으면 렌더하지 않는다. 계산을 고치면 이 파일을 같이 고친다.

```bash
python3 scripts/metrics_check.py table references/metrics.json
```

차트의 고정 기준(메타 7종 · 절대 변화량 · 예측 점선 · 원수치 · 결측 표시)은 끌 수 없다. 회사가 정하는 것은 색 · 글꼴(`assets/report-style.css`)과
맥락 파일 `report.charts`(강조할 이름 · % 소수 자리 · 달 표기)뿐이다. 정본 `references/report-contract.md` §4 · §4-1.

## 사전 확인

```
1. 분석 시장(gl)이 단일 값으로 확정되었는가? — 세그먼트는 gl=kr 에서만 계산된다.
   jp·us 요청이면 «세그먼트 없이 전체 순위만 나간다»를 먼저 알린다(demography 미반환은 공백이 아니라 데이터 사양).
2. 고객층이 정해졌는가? — 성별 all/f/m × 연령 all · a13(10대) · a20s(20대 = a20+a25) · a20 · a25 · a30 · a40 · a50(50대 이상).
   «MZ»·«2030»처럼 범위가 모호하면 어떤 버킷인지 확인한다(데이터의 연령 버킷은 a0 · a13 · a20 · a25 · a30 · a40 · a50 뿐 — 60대 이상 따로 없음).
   성별과 연령을 둘 다 고르면 비중은 두 비율의 곱(독립 가정)이라 [추정]이다 — 이 사실을 알린다.
3. 시드(카테고리)가 정해졌는가? — issue_list 의 keyword 는 단일 문자열이다. 시드마다 호출한다.
   띄어쓴 시드는 단어 하나만 맞아도 이슈를 가져온다(계약 §1) — 붙여 쓴 형태도 부를지 정한다.
4. 카테고리 경계 — 동음이의 · 다른 업권이 섞일 단어인가? 섞이면 STEP 3 `--exclude` 정규식을 사용자와 정한다.
   사용자에게 물을 수 없어도 진행한다 — STEP 3 범위 점검이 trend_finder 단독 후보를 자동으로 가른다(`--exclude`가 비어도 된다).
   시드 말고 범위를 넓힐 카테고리어(예: 선케어 → «선스틱»)가 있으면 `--scope-terms`로 준다.
5. 예산 — 위 결정식으로 상한을 보여 주고 `--max-all`(M 상한)을 정한다.
6. 세그먼트 사전이 있는가? — 품목과 그 아래 한정어 묶음(STEP 0). 없으면 초안을 써서 사람에게 확인받는다. 사전 없이 돌리지 않는다.
```

## 실행 순서

### STEP 0 · 요청 해석

요청에서 gl · 고객층(성별 · 연령) · 시드(품목) · 범위 밖 단어를 뽑는다. 사용자가 후보 목록을 주면 STEP 3 `--user-candidates`로 합친다.

**세그먼트 사전** `themes.json` ⚠️ 생략 금지 — `assets/themes.json`을 복사해 품목마다 고친다(형식 `references/segment-dictionary.md`).

- `items` — 한 수집에 품목이 둘 이상이면(«선크림» · «쿠션») 품목 이름과 정규식. 위에서부터 먼저 걸린 품목 하나. 품목이 하나면 비워도 된다.
- `themes` — 품목 아래 **경쟁 구도를 바꾸는 한정어** 묶음(제형 · 기능 · 대상 · 피부 타입 · 성분 …). 위에서부터 먼저 걸린 묶음 하나가 그 검색어의 세그먼트 후보다.
  특정 품목에만 쓰는 묶음은 `items`로 제한한다. 사용법 · 구매처 · 추천처럼 경쟁 구도를 바꾸지 않는 말은 `not_segment: true`로 두어 분류 밖으로 보낸다.
- 어디에도 걸리지 않은 검색어(브랜드 · 제품명 · 품목 이름만)는 `no_match` 이름의 **분류 밖** 묶음이다 — 합계에는 들고 순위 · 문장의 주어로는 쓰지 않는다.
- 한정어 판정이 애매하면 분석 계층 규칙(«한 단계 아래가 주인공» · 한정어가 경쟁 구도를 바꾸는가)을 따른다. 사전은 에이전트가 초안을 쓰고 사람이 확인한다.
`trend_finder`가 없는 환경이면 intent_finder 와 시드만으로 진행하고(STEP 3은 `--intent`만 줘도 돈다) «이슈 후보 없음 — 환경에 커넥터 없음»을 적는다.

### STEP 1 · 이슈 후보 (trend_finder)

```python
trend_finder_issue_list(keyword=seed, gl="kr", period_days=14, limit=30, sort="score", order="desc")
# 시드마다 한 번 · limit 은 항상 지정(기본 1,000이면 호출당 상한 2,050) · 응답을 raw/tf_<seed>_14d.json 으로 저장
```

- **빈 결과는 실측이다**(«그 기간 매칭 없음» · 과금 0). STEP 3 수집이 범위 안 이슈 0건인 시드를 찾아 exit 3으로 멈추면
  `period_days=90`으로 **한 번** 더 조회해 같은 수집 명령에 파일을 더한다. 90일도 0이면 «이슈 없음»으로 결론 낸다 — 이슈를 지어내지 않는다.
- `total` > 반환 수이고 반환이 `limit`에 닿으면 **limit 절단**(T7)이다 — 후보가 전부가 아니라는 뜻이고, 원장 `truncated: true`와
  «수집 사실»에 남는다. 이 스킬은 수렴(«다 모았다»)을 선언하지 않는다.
- 응답 `summary`는 AI 생성 요약이다 — `issue_summary_ai`로 옮기고 `[추정]`으로만 인용한다.
- 이슈는 **검색량이 아니다**. 순위는 STEP 6 이후 `keyword_info` 검색량으로만 매긴다. 인덱스는 구글 기반이라 «국내 이슈 전체»로 단정하지 않는다.

### STEP 2 · 연관 확장 (intent_finder)

```python
intent_finder(keywords=[seed], gl="kr", limit=100)   # 30 × 1 + 2 × 반환 · 응답을 raw/if_<seed>.json 으로 저장
```

intent_finder 는 **문자열만** 준다 — 지표는 STEP 4~5의 keyword_info 가 붙인다. 반환 수 = `limit`이면 절단(T7)으로 기록한다.

### STEP 3 · 후보 수집과 범위 점검 (0크레딧)

```bash
python3 scripts/segment_candidates.py collect --tf raw/tf_선크림_14d.json raw/tf_선크림_90d.json raw/tf_쿠션_14d.json \
    --intent raw/if_선크림.json raw/if_쿠션.json -o candidates.json --sources-out candidate_sources.csv \
    --ledger ledger.json --rules '{"썬":"선"}' [--exclude '광고 모델|모델 누구'] [--entity-rules assets/entity_rules.json] \
    [--scope-terms '선스틱'] [--include '<사람이 확인한 범위 미확인 후보 정규식>']
```

- 후보 = **시드 자체**(맨 앞 · `--no-seed`로 뺀다) + 범위 안 이슈 키워드 + 연관 검색어 + 사용자 후보.
  `series_dedup.canon`(+`--rules` 치환)으로 표기변형을 한 후보로 합친다 `[추정]`(T5) — 같은 canonical 이면 시드 표기가 이름이 된다.
- `--exclude` 정규식에 걸린 후보는 keyword_info 로 보내지 않지만 `candidate_sources.csv`의 `excluded`에 남는다(조용히 사라지지 않는다).
  넓힘 판정은 **범위 안 이슈 수**(범위 밖 제외 · 아래 범위 점검에서 확인 또는 승격)로 한다.
- **범위 점검 ⚠️ 생략 금지(0크레딧 · 스크린 전)** — trend_finder 이슈는 시드의 단어 하나로 매칭돼 인명 · 사건 검색어가 섞인다(계약 §1).
  **trend_finder 에서만 온 후보**는 결정적 규칙 `[가정]`으로 가른다:
  ① 후보(또는 같은 canonical 로 합쳐진 이슈 표기)가 시드 · `--scope-terms` 카테고리어를 포함하면 «확인 — 시드·카테고리어 포함»,
  ② intent_finder 연관어 이웃과 토큰(2자 이상 · `entity_rules` 불용어 제외)을 하나라도 공유하면 «확인 — 연관어 토큰 공유»,
  ③ 둘 다 아니면 **«범위 미확인»**. 시드 · intent_finder · 사용자 출처 후보는 «확인 — 출처»다. 결과는 `candidate_sources.csv`의 `scope`와
  원장 `scope`(규칙 · 기준어 · 확인 수 · `held` · `include` · `promoted`)에 남는다.
- 범위 미확인 후보는 **지우지 않는다** — keyword_info 로 재고 표에는 남지만, STEP 6~9에서 **순위 · 과대 지수 기준 풀 · 대상 헤드라인 ·
  D1 · A1 주어에서 빠진다**. 사람이 범위 안이라고 확인한 것만 `--include '<정규식>'`으로 승격한다(collect 에서, 또는 재수집 없이
  STEP 6 `segment_risers.py --include`로) — 승격은 원장 · summary · 리포트 «범위»에 기록된다. 에이전트는 이슈 요약만 보고 스스로 승격하지 않는다.
- 크레딧 줄: trend_finder 결정식(`50 × 결과 있는 호출 + 2 × 반환`)과 `cost_detail` 합을 대조하고, 다르면 «환경 단가 확인»을 띄운다.
- `ledger.json`(호출 원장)에 호출마다 `step · tool · params · returned · cost(cost_detail) · raw · status · truncated`가 쌓인다 —
  리포트의 호출 순서 · 호출 로그 · 비용 보고서는 여기서만 만든다(손으로 적지 않는다).

### STEP 4 · 스크린 (keyword_info ads_metrics · 1 × N)

```python
keyword_info(keywords=candidates, gl="kr", data_type="ads_metrics")    # 1 × N
```
```bash
python3 scripts/segment_candidates.py screen raw/ads_metrics.json --candidates candidates.json \
    --gate 3000 --window 3 --max-all 80 -o all_candidates.json --ledger ledger.json --rules '{"썬":"선"}' --themes themes.json
```

스크린은 `volume_avg × 3 ≥ 3,000` `[가정]`(`volume_avg` = 최신 3개월 평균 · 계약 §2)이다 — `spot-trends`와 같은 1차 거름이지 판정이 아니다.
같은 canonical 응답 행은 `volume_avg`가 가장 큰 표기 하나로, 지표가 모두 같은 행(`series_dedup.dedup_map`)은 «같은 검색 병합»으로 한 번만 보낸다.
`--max-all`을 넘으면 **세그먼트 사전에 걸린 후보를 먼저**(검색량이 큰 브랜드 · 일반어 검색어가 한정어 검색어의 자리를 먹지 않게) 넣고, 그 안에서 `volume_avg` 큰 순으로 자르되
**범위 미확인 후보를 맨 뒤로** 미루고(원장 `scope.held` · `seg_first`) 뺀 수를 적는다. `--themes`가 없으면 경고한다. 탈락 · 미반환은 원장 `screen.rows`에 남는다(미반환 = `[데이터 공백]`).
`cost_detail`이 후보 수와 다르면 경고한다(요청 목록이 `candidates.json`과 달랐거나 환경 단가가 다르다).

### STEP 5 · 시계열 · 성·연령 (keyword_info all · 10 × M)

```python
keyword_info(keywords=all_candidates, gl="kr", data_type="all")         # 10 × M — 스크린 통과분만
```
```bash
python3 scripts/segment_candidates.py ledger raw/kw_all.json --ledger ledger.json --step "월별 수집" \
    --purpose "48개월 검색량 · 성 · 연령"
```

1,000개를 넘으면 나눠 부르고 계약 §1 «응답 병합» 규칙대로 한 파일로 합친다. 과금은 요청 키워드 수다 — 응답에서 빠진 키워드도 과금되고,
요청하지 않은 표기변형은 무과금으로 함께 온다(STEP 6이 처리).

### STEP 5.5 · 데이터 기준월 확인 ⚠️ 생략 금지

```bash
python3 scripts/check_refmonth.py raw/kw_all.json --queried-at 2026-10-15 > check_refmonth.txt
```

리포트 머리에 **`데이터 기준월 / 조회일 / 지연`**을 적는다(T1). 기준월은 응답 `monthly_volume`의 `month` 최댓값에서 읽는다 —
조회일을 데이터 시점으로 쓰지 않는다. 같은 명령이 **마지막 달 완결성**(T2)을 점검한다 — 의심 건수를 리포트 «수집 사실»에 적는다.
«다음 분기 기회»를 말할 때 지연만큼 늦게 본다는 사실을 빼지 않는다.

### STEP 6 · 품목 · 세그먼트 후보 · 고객층 계산

```bash
python3 scripts/segment_risers.py raw/kw_all.json --themes themes.json --gl kr --gender f --age a20s --category "KR 선크림·쿠션" \
    --sources candidate_sources.csv --rules '{"썬":"선"}' --requested all_candidates.json -d out/
```

검색어마다 세그먼트 사전으로 `item`(품목 · 어디에도 안 걸리면 «품목 미상») · `group`(세그먼트 후보 또는 분류 밖 이름) · `group_kind`(«세그먼트 후보» · «분류 밖») ·
`facets`(걸린 묶음 전부)를 붙인다. 비중 배수의 평균(기준 풀)과 순위는 **품목마다 따로** 낸다 — 선크림과 쿠션을 한 풀에 섞지 않는다.

| 지표 | 계산 | 라벨 |
|---|---|---|
| 고객층 비중 `audience_share` | 성별 비율 × 연령 비율(한 축만 고르면 그 비율) | 한 축 `[실제 데이터]` · 곱 `[추정]`(독립 가정) |
| 전년비 `yoy` | 최근 3개월 창 합 ÷ 전년 같은 3개월 창 합 − 1 — **`volume_trend`는 쓰지 않는다**(T3 · 부호 불일치 38~75%) | `[실제 데이터]` |
| 고객층 검색량 | 창 합 × 현재 비중 — 과거 창에도 현재 비중을 씌운다(그래서 고객층 전년비 = 전체 전년비) | `[추정]` |
| 고객층 절대 증가 `audience_abs_change` | (최근 창 − 전년 창) × 비중 — **급등 순위 기준** | `[추정]` |
| 비중 배수 `over_index` | 비중 ÷ 같은 품목 기준 비중(그 품목의 대표 검색어 · 최근 창 볼륨 가중 평균) — 시장 평균이 아니라 **이번에 모은 그 품목** 평균 | `[추정]` |
| 신규 `is_newcomer` | 처음 0보다 큰 달이 최근 창 끝에서 12개월 안 · 그 전 달은 결측 또는 0 · 최근 창은 결측 없음 | `[실제 데이터]` 판정 · 고객층 규모는 `[추정]` |

- **마지막 달은 기본으로 뺀다**(T2): 창 끝 = 기준월 − 1. 다른 모드(마지막 달 포함)의 전년비를 `yoy_other_mode`에 남기고,
  두 모드에서 급등 기준(전년비 30%)을 넘나들면 `provisional` = «잠정»을 단다. `--include-last-month`로 뒤집으면 리포트에 «마지막 달 포함(잠정)»이 적힌다.
- **결측 월**(T6): 비교 창에 `nv_code` 결측(= `total` 키 없음)이 하나라도 있으면 «계산 불가(비교 창 결측 월)» — 0으로 합산하지 않는다.
  예외는 신규 판정뿐이다: 첫 활성 달 **이전**의 결측은 «아직 검색되지 않던 때»로 읽고, 그 검색어는 전년비 없이 신규 탭으로 간다.
  첫 활성 달이 최근 창 **안**이면 창에 결측이 남아 계산 불가 — 다음 기준월에 다시 본다.
- **표기변형 · 같은 검색**(T5): 완전히 같은 행은 먼저 합치고(`collapse_identical`), 시계열이 같은 행은 `dup_of`로 «같은 검색의 중복»,
  같은 canonical 의 나머지 행은 `variant_of`(최근 창 볼륨이 큰 대표 한 행만 순위)로 뺀다. 행은 보존한다.
- **demography 모양** `[가정]`: 키트 계약에는 필드 모양이 적혀 있지 않다. 스크립트는 평평한 `f_gender_ratio` · `m_gender_ratio` ·
  `a0/a13/a20/a25/a30/a40/a50_ratio`(퍼센트)를 읽고, 합이 1 근처면 0~1 비율로, `gender`/`age` 중첩형이면 펼친다.
  어느 것도 아니면 `demography_status` = «형식 확인 필요»로 순위에서 빼고 알린다 — 값을 지어내지 않는다.
  kr 인데 demography 가 없으면 «미반환 [데이터 공백]», jp·us 는 «사양상 없음(gl=…)»이다.
- gl ≠ kr 이면 고객층을 적용하지 않는다: 비중 1.0(«전체(고객층 없음)»)으로 급등 · 신규 · 세그먼트 후보 증감만 내고, 비중 배수는 비우며,
  `segment_summary.notes`에 «요청한 고객층 대신 전체 검색량 순위만 냅니다»가 들어가고, 리포트 경계 문장도 전체 검색량만 관측했다고 적는다.

### STEP 7 · 게이트와 순위 (T4)

고객층 지표는 작은 기저에서 폭발한다 — 기저 20건이 50,000건이 되면 `+249,900%`, 월 몇 건짜리 검색어의 여성 비율 100%는 과대 지수 3.8배가 된다.
그래서 **세 순위 모두 게이트를 넘은 행만** 매긴다 `[가정]`:

| 탭 | 순위에 드는 조건 | 순위 기준 |
|---|---|---|
| 급등 | 전체 전년 창 ≥ `--gate` 3,000 · **고객층** 전년 창 ≥ `--seg-gate` 1,000 · 전년비 ≥ `--min-growth` 30% | 고객층 절대 증가 |
| 신규 | 신규 판정 · 고객층 최근 창 ≥ 1,000 | 고객층 최근 창 |
| 과대 지수 | 지수 ≥ `--min-index` 1.2 · 전체 최근 창 ≥ 3,000 · 고객층 최근 창 ≥ 1,000 · 그 품목의 기준 풀 ≥ `--min-pool` 5개 | 지수(같으면 최근 창) |

- 게이트에 걸린 행은 지우지 않는다 — `gate_status`(«게이트 미달(전년 창 60 < 3,000)» · «고객층 기저 미달» 등)와 함께 CSV에 남고,
  전년비가 급등 기준을 넘는 것은 `exploded_out`(전체 기저 미달) · `seg_small_out`(고객층 기저 미달), 과대 지수가 큰데 작은 것은
  `small_overindex_out`으로 summary 에 모여 리포트 «반대 근거»와 «순위에서 뺀 급등» 표로 간다.
- 급등 1위가 절대 증가 기준과 전년비 기준에서 다르면 둘 다 적는다(`top_surge_by_yoy` · 렌더링 계약 §3-8).
- 품목의 기준 풀이 5개 미만이면 그 품목에는 비중 배수를 내지 않는다(기준 비중이 한두 검색어로 정해진다) — summary `notes`에 품목 이름과 함께 남는다.
- **범위 미확인 행**(STEP 3)은 게이트 판정 · 전년비 · 과대 지수 값은 계산하되 세 순위와 기준 풀에서 뺀다. `tabs`에 «범위 미확인 — 순위 보류(기준 충족: …)»가
  찍히고 summary `scope_held`(`would_tabs` = 넘었을 탭)로 모여 리포트 «범위 미확인으로 순위에서 보류한 후보» 표와 반대 근거로 간다.
  후보 CSV 에 없는 응답 행이 보류 후보의 표기를 품으면(예: «{인명} 나이») 보류를 물려받는다.

### STEP 8 · 품목 × 세그먼트 후보 묶음과 교차확인

묶음은 **세그먼트 사전**으로 정한다(결정적 · LLM 묶음 없음): 같은 품목에서 같은 `group`에 든 대표 검색어가 한 묶음이다
(`segment_groups_{category}.csv` · 한 줄 = 품목 × 묶음). 분류 밖 묶음(`group_kind` = «분류 밖»)은 합계에만 들고 `rank_group`이 비며 `note`에 그 사실이 적힌다.

- 묶음 규모는 대표 검색어만 더하고 **하한 ~ 상한**을 병기한다 `[추정]`(T5 ②): 하한 = 표기변형 그룹 최댓값의 합 · 상한 = 같은 검색을 뺀 그룹 합.
- 묶음 증가는 **전년 창을 계산할 수 있는 검색어만**으로 낸다(T6 모집단 고정) — 뺀 수를 `note`에 적는다. 범위 미확인 검색어는 묶음에서 빼고 `note`에 센다.
- **고객층 최근 · 전년 하한이 1,000 미만인 묶음은 `headline_ok` = «아니오»** — «가장 크게 늘어난 세그먼트 후보» 같은 순위 문장의 주어로 쓰지 않고
  표에만 둔다(계약 T4 «묶음·그룹 순위도 같다»). 신규 검색어만 든 묶음은 증가 순위 없이 최근 규모만 본다. 순위는 품목 안에서 매긴다.
- `python3 scripts/trend_yoy.py raw/kw_all.json -o trend_check.csv --ref-month <window_end>`로 상위 몇 건의 전년비를 다시 계산해
  `yoy`와 맞는지 본다(`--ref-month`를 summary 의 `window.end`로 줘야 창이 같다).
- 이슈 근거(`candidate_sources.csv`의 `issue_*`)는 원인 **가설**이다 — 인과로 단정하지 않는다. `issue_timing`이
  «창 이후 이슈(첫 인덱스 > 창 끝) — 원인 근거 아님»이면 그 창의 증감 원인으로 쓰지 않는다(시점 역전 · summary `issue_after_window`).

### STEP 9 · 리포트 — 후보 → 해석 → 검토 → 조립

```bash
R=out/segment_summary_KR_선크림·쿠션.json
python3 scripts/build_report.py brief       $R --ledger ledger.json --queried-at 2026-10-15 --item 선크림
#   → out/brief.md · facts.json · candidates.json · analysis.template.json
python3 scripts/build_report.py review-task $R --ledger ledger.json --queried-at 2026-10-15 --item 선크림 --analysis analysis.json
python3 scripts/build_report.py review      $R --analysis analysis.json --verdict PASS --by "<검토자>"
python3 scripts/build_report.py assemble    $R --ledger ledger.json --queried-at 2026-10-15 --item 선크림 --analysis analysis.json -o report.json [--require-review]
python3 scripts/render_report.py report.json -o report.html     # 계약 위반이면 렌더하지 않는다
```

0. **품목 하나** — 결과에 품목이 둘 이상이면 `--item`으로 하나를 고른다(없으면 품목 목록을 보이고 멈춘다). 다른 품목은 «데이터 범위»에 «이 한 장에서 뺌»으로 적힌다. 품목마다 한 장씩 만든다.
1. **brief** — 스크립트가 사실 목록과 «합계와 다르게 움직이는 세그먼트 후보»(K 번호)를 계산해 낸다. 분류 밖 묶음은 후보가 되지 않는다. 답 · 메시지 · 할 일 문장은 쓰지 않는다.
2. **해석** — 에이전트가 `brief.md`만 읽고 `analysis.json`에 답 · 받침 · 메시지 · 의미 · 할 일을 쓴다(모양은 `analysis.template.json` · 견본은 `assets/fixtures/analysis.json`).
   숫자는 `{{사실 ID}}`로만 쓴다. 본문 문장은 합쇼체, 할 일 칸은 명사형이다.
   컨설팅 문체(`references/consulting-voice.md`)를 조립이 검사한다: `thesis.text`(결론 한 문장 60자 이하 · 단서는 `tag` · 근거는 `points` 셋까지) ·
   `exec_summary`(현황 · 우선 실행 과제 · 핵심 리스크 각 셋까지 · 개조식 명사형) · 메시지 `head` 45자 · `points` 셋 · 70자 · `so_what` 80자(단서는 `note`) ·
   과제 이름 30자(«대상 + 조치 + 파일럿») · 확대 · 중단 조건 · 후속 검증 질문은 «?»로 끝나는 32자 이하 한 질문(핵심어 `**굵게**` · 방법은 `how` · 연계 스킬은 `skill` · `pass`) ·
   어휘(3개월 · 파일럿 · 따라서 · 미반영 …). 조립은 `meta.slide_title`(없으면 짧은 핵심 판단) · `meta.focus`(첫 메시지의 세그먼트 후보)를 채운다.
3. **검토** — `review-task`가 낸 `out/review_task.md`의 경로만 **문장을 쓰지 않은 검토자**(하위 에이전트 · 사람)에게 준다(쓴 쪽의 설명을 주지 않는다).
   판정을 `review`로 기록한다 — 기록은 해석 파일 지문에 묶여, 해석을 고치면 다시 받아야 한다. REVISE 면 고치고 새 검토자에게 다시 받는다.
   **세 번째 REVISE 에서 멈추고**(종료 코드 3) 사람에게 넘긴다. 스스로 PASS 를 적지 않는다.
4. **assemble** — 공통 검사(`analysis_gate.check_common`)와 이 스킬 고유 검사를 통과해야 `report.json`을 낸다. 걸리면 종료 코드 1과 고칠 목록을 낸다.
   검토 PASS 가 없으면 첫 화면 경계 문장에 초안 표시가 붙는다. `--require-review`를 주면 PASS 없이는 조립하지 않는다.

`provenance.calls`는 `ledger.json`에서 옮긴다. 원장에 `keyword_info all` 호출(데이터 마지막 달 있음)이 없으면 멈춘다. 칸과 화면 말은 아래 «리포트» 절.

## 산출물

아래 목록은 스크립트의 실제 출력이다(`selftest_segments.py`가 대조한다). 스크립트를 고치면 함께 고친다.
`{category}`는 `--category`의 공백 · `/`를 `_`로 바꾼 값이다.

```
candidates.json        (segment_candidates.py collect) — keyword_info 에 보낼 후보 문자열 배열(시드 맨 앞 · 범위 밖 제외)
all_candidates.json    (segment_candidates.py screen)  — all 요청 목록이자 --requested 입력
ledger.json            (segment_candidates.py)         — calls[id, step, at, tool, params, purpose, returned, cost, raw,
                         data_through, status, truncated, …] · notes · need_widen · exclude ·
                         scope{rule, terms, neighbourhood_tokens, confirmed, held, include, promoted} · screen{gate, window, summary, sent, capped, rows}

candidate_sources.csv
  keyword, canonical, entity, sources, seeds, issue_score_max, issue_index_date_first,
  issue_index_date_last, issue_summary_ai, issue_sources, scope, excluded

segment_keywords_{category}.csv
  keyword, canonical, dup_of, variant_of, item, group, group_kind, facets, sources, scope, issue_timing, demography_status,
  gender_share, age_share, audience_share, share_basis,
  volume_window, volume_prev_year_window, missing_in_window, yoy, yoy_other_mode, provisional,
  audience_volume_window, audience_volume_prev_year, audience_abs_change, over_index,
  first_active_month, is_newcomer, gate_status, tabs,
  rank_surge, rank_newcomer, rank_overindex, data_ref_month, window_end

segment_groups_{category}.csv
  item, group, group_kind, n_keywords, keywords, audience_volume_lo, audience_volume_hi, audience_prev_year_lo,
  audience_abs_change_lo, yoy_lo, over_index_wavg, has_newcomer, headline_ok, rank_group, note

segment_summary_{category}.json
  category, gl, audience, data_ref_month, window, include_last_month, gates, themes, baseline_share, pool_size,
  counts, tabs, top_surge_by_yoy, groups_ranked, groups_small, exploded_out, seg_small_out,
  small_overindex_out, small_newcomer_out, no_demography, scope_held, scope_promoted, include,
  issue_after_window, not_returned, notes, files

out/brief.md · facts.json · candidates.json · analysis.template.json · review_task.md · review.json   (build_report.py brief · review-task · review)
report.json · report.html · report.calls.csv · report.cost.json · report.xlsx   (build_report.py assemble → render_report.py)
```

컬럼 뜻 — `item` 품목 · `group` 세그먼트 후보 또는 분류 밖 이름 · `group_kind` «세그먼트 후보» · «분류 밖» · `facets` 걸린 묶음 전부 ·
`share_basis` 비중 근거(«성별 × 연령 곱(독립 가정) [추정]» · «성별 비율 [실제 데이터]» · «전체(고객층 없음)») ·
`volume_window` · `volume_prev_year_window` 최근 3개월 창 · 전년 같은 창의 **전체** 검색량 합 · `missing_in_window` 두 창의 결측 월 수 ·
`yoy_other_mode` 다른 마지막 달 처리 모드의 전년비 · `gate_status` «판정» · «게이트 미달(…)» · «고객층 기저 미달(…)» · «계산 불가(…)» ·
«신규(…)» · «같은 검색의 중복» · «표기변형 — 대표 X» · «고객층 계산 불가 — demography …» · `tabs` 든 탭(급등 · 신규 · 과대 지수) ·
`window_end` 계산 창 끝 달(기본 기준월 − 1) · `scope` 범위 점검 결과(«확인 — …» · «범위 미확인 — …» · «승격(--include …)») ·
`issue_timing` 이슈 첫 인덱스와 계산 창의 선후(«창 이후 이슈 — 원인 근거 아님» · «창 안/이전 이슈 — 원인 가설로만 [추정]»).
후보 CSV — `entity` 범위 점검용 줄기(불용어를 뗀 표기 · 세그먼트 아님) · `issue_index_date_first` 합쳐진 이슈 중 가장 이른 인덱스 날짜 · `scope` 위와 같다.
summary — `audience` 고객층 · `themes` 사전 파일 · 품목 · 세그먼트 후보 수 · `baseline_share` · `pool_size` 품목별 · `groups_ranked` · `groups_small` 품목 × 묶음.
묶음 CSV — `audience_volume_lo/hi` 고객층 최근 창 하한/상한 ·
`audience_prev_year_lo` · `audience_abs_change_lo` · `yoy_lo` 전년 비교 가능한 검색어만의 하한 기준 · `over_index_wavg` 최근 창 볼륨 가중 과대 지수 ·
`headline_ok` 순위 문장의 주어로 써도 되는가(T4) · `rank_group` 품목 안 하한 절대 증가 순위(분류 밖은 비움).

## 4-Label

| 라벨 | 이 스킬에서의 적용 |
|---|---|
| `[실제 데이터]` | `monthly_volume` 원값과 한 검색어 안의 직접 계산(창 합 · 전년비 · 첫 활성 월 · 신규 판정) · 한 축만 고른 고객층의 `demography` 비율 원값 · issue_list 가 돌려준 이슈 키워드 · 점수 · 인덱스 날짜 · 출처 URL · 빈 결과(«그 기간 매칭 없음») · 원장의 반환 수와 `cost_detail` |
| `[추정]` | 고객층 검색량 · 고객층 절대 증가(현재 비중을 과거 창에 씌운 파생) · 성별 × 연령 곱(독립 가정) · 비중 배수(이번에 모은 같은 품목 기준) · 세그먼트 후보 묶음(사람이 정한 사전 · 판정 전) · 묶음 하한~상한 · 같은 검색의 중복 판정 · canonical 병합 · 이슈 요약(`issue_summary_ai`) · 이슈를 원인 가설로 쓰는 서술 |
| `[가정]` | 범위 점검 규칙(시드·카테고리어 포함 또는 연관어 토큰 공유 — trend_finder 단독 후보) · 스크린(`volume_avg × 3 ≥ 3,000`) · 세그먼트 사전(품목 · 한정어 · 분류 밖) · 전체 게이트 3,000 · 고객층 게이트 1,000 · 급등 최소 전년비 30% · 과대 지수 최소 1.2 · 기준 풀 최소 5개 · 신규 창 12개월 · 마지막 달 제외 · 넓힘 기간(14 → 90일) · issue_list limit 30 · demography 필드 모양(평평한 `*_ratio` 키 · 퍼센트) · 고객층 비중이 과거에도 같았다는 전제 |
| `[데이터 공백]` | kr 인데 demography 미반환 · 요청했지만 응답에 없는 검색어 · 스크린 미반환 · 비교 창 결측 월로 계산 불가한 칸 · 게이트 미달로 순위를 매기지 않은 행. jp·us 의 demography 없음은 공백이 아니라 **데이터 사양**으로 적는다 |

## 한계

- **성·연령 비율은 한국(gl=kr)만**, 그리고 **현재 시점 하나의 주변 분포**다. 월별 고객층 추이 · 성별 × 연령 교차 칸은 관측되지 않는다 —
  고객층 전년비는 전체 전년비와 같고, 비중이 실제로 바뀐 고객층 이동(예: 30대 → 20대로 확산)은 이 데이터로 잡지 못한다.
  그래서 이 스킬이 고객층에 대해 말할 수 있는 것은 «어느 세그먼트 후보의 고객층 비중이 품목 평균보다 큰가»다.
- `demography`는 모델링된 비율이다(검색 로그 · 패널 추정의 산물로 보이며 산출 방식은 응답에 없다 `[가정]`). 표본이 작은 검색어일수록 흔들린다 — 그래서 볼륨 게이트를 건다.
- demography 필드 모양이 키트 계약에 문서화돼 있지 않다 — 파서는 방어적으로 읽고 모르는 모양은 순위에서 뺀다. 실제 응답으로 한 번 확인해야 한다.
- 비중 배수의 기준은 **이번에 모은 같은 품목 검색어**다. 후보가 시드 주변으로 편향되면 기준도 편향된다 — 시장 전체 대비로 말하지 않는다.
- **월 그레인 · 기준월은 응답에서 읽는다**(관측 지연 1개월) · 마지막 달 제외로 한 달 더 늦게 본다. 주간 조기경보로 쓰지 않는다.
- 검색은 구매가 아니라 **관심 신호**다. 검색량 단위는 건이며 사람 수가 아니다. 고객층 판단은 내부 판매 · 회원 데이터로 검증한다.
- 이슈는 검색량이 아니다 · 구글 기반 인덱스라 네이버 비중이 큰 한국에서 «국내 이슈 전체»로 단정하지 않는다 · issue_list · intent_finder 절단이면 후보가 전부가 아니다.
- 세그먼트 후보는 사람이 정한 사전의 한정어 묶음이며 판정 전이다 — 경쟁 구도가 실제로 다른지는 판정하지 않는다. 사전에 없는 한정어는 분류 밖으로 남으니,
  분류 밖 비중이 50% 이상이면 리포트가 위험 문장과 «사전을 더 나누면 순서가 바뀌는가» 질문을 낸다(사전 보강 → 그래도 안 되면 키워드 묶음 발굴 조회를 견적과 함께 제안).
- 상세 조회 상한(`--max-all`) 안에 사전에 걸린 후보를 먼저 넣지만, 연관 검색어 수집이 절단(T7)이면 한정어 검색어가 애초에 후보에 없을 수 있다.
- 범위 점검은 문자열 규칙이라 **보수적**이다 — 시드 글자를 품지 않은 범위 안 이슈(예: 브랜드명 단독 · «세면백»)도 «범위 미확인»으로 보류된다.
  보류 표를 사람이 보고 `--include`/`--scope-terms`로 올린다. 반대로 시드 글자를 품은 범위 밖 이슈(예: «{인명} 가방 라방»)는 통과하니 `--exclude`로 뺀다.

## 리포트

이 스킬의 HTML 리포트는 `references/report-contract.md`(렌더링 계약 정본 사본)를 따르고, `scripts/render_report.py`(공통 렌더러)로만 만든다.
레이아웃은 **컨설팅 한 장**(`meta.layout: "consulting"` · 렌더링 계약 §8-1)이다 — 읽는 사람은 «이 고객층 기획에서 무엇을 먼저 다룰까»를 정하는 마케터 · MD · 콘텐츠 기획자다.

**층 — 한 단계 아래가 주인공이다.** 입력은 품목 하나(`--item`)와 고객층 조건이고, 한 장의 주인공은 그 아래 **세그먼트 후보**(세그먼트 사전 묶음 · `segment_groups` CSV)다
(`meta.unit: "품목"` · `meta.exhibit_level: "세그먼트 후보"`). 합계(품목에서 작년과 견줄 수 있는 묶음의 합 · 분류 밖 포함)는 숫자 칩으로만 둔다.
화면 말: 성 · 연령은 **고객층**, 사전 묶음은 판정 전이므로 **세그먼트 후보**로 쓴다. «세그먼트»만 따로 쓰지 않는다.
분류 밖 묶음(브랜드 · 일반어)은 답 · 메시지 제목 · 할 일의 주어로 쓰지 않는다.

**누가 무엇을 쓰나.** 스크립트는 사실 · 후보 · 그림 · 표 · 공통 위험과 다음 질문을 만들고, 답 · 메시지 · 의미 · 할 일은 해석 단계가 `analysis.json`에 쓰며,
쓰지 않은 검토자가 판정한다(STEP 9). 빌더의 틀 문장으로 대신하지 않는다.

**합계와 다르게 움직이는 세그먼트 후보** `[가정]`(기준값은 `build_report.py` 상수 · 리포트 부록에 적힌다):

| 종류 | 기준 | 근거 강도 |
|---|---|---|
| 합계보다 빠르게 는다 | 증감률 − 합계 증감률 ≥ 10%p · 늘어남 | 묶음의 검색어가 2개 미만이거나 잠정 묶음이면 낮음 |
| 합계와 반대로 움직인다 | 방향 반대 · 묶음과 합계의 증감률 크기 모두 ≥ 3%(합계가 제자리면 «반대»라 하지 않는다) · «빠르게 는다»에 이미 든 묶음은 빼고 | 위와 같다 |
| 합계 안 비중이 달라진다 | 비중 변화 ≥ 2%p | 잠정 묶음이면 낮음 |
| 고객층 비중이 기준 이상으로 크다 | 비중 배수 ≥ `--min-index` 1.2 · 고객층 최근 창 ≥ 1,000 (kr만) | 중간 |
| 새로 나타났다 | 작년 창 값 없음 · 최근 등장 | 낮음 |

배수 말: 비중 배수가 1배를 넘으면 «평균보다 크다»(사실 그대로), `--min-index` 이상일 때만 «기준을 넘는다»이고 그때만 후보가 된다. 1배를 넘고 기준 미만인 묶음은 «평균보다 크지만 기준 미만»으로 쓴다. 독립 검토 기준에도 같은 규칙이 들어 있다.
잠정 묶음 = 마지막 달 처리에 따라 급등 기준을 넘나드는 검색어가 묶음 최근 창 고객층 검색량의 50% 이상인 묶음 `[가정]`(검색어가 많은 묶음에서 작은 검색어 하나가 묶음 전체를 잠정으로 만들지 않게).
작년 값이 작아 순위에서 뺀 묶음 · 분류 밖 묶음 · 범위 미확인 보류 후보는 후보가 되지 않는다. 기준을 넘은 후보가 하나도 없으면 견줄 수 있는 묶음을 «합계와 같이 움직인다»로 낸다.

| 한 장의 칸 | 누가 · 무엇을 |
|---|---|
| 답 `lede_html` · 받침 `support` | 해석 — 결론 한 문장 + `먼저 할 일 A1 · …`(조립이 붙인다) · 숫자 칩과 겹치지 않는 세그먼트 후보 사실 2~3줄 |
| 숫자 칩 `kpis` | 스크립트 — 합계(견줄 수 있는 후보의 최근 창 합 · 증감 · 증감률). 맥락이다 |
| 핵심 그림 | 스크립트 — ① kr이면 세그먼트 후보별 고객층 비중 배수 × 절대 증감 점그림(점 면적 = 최근 창 검색량 · 이 스킬이 답하는 질문이라 먼저) ② 세그먼트 후보별 전년비 막대(절대 증감 병기 · 새 후보는 결측 · 맨 아래 품목 합계). 분류 밖 묶음은 그림에 넣지 않는다 |
| 메시지 2~4 | 해석 — `about`에 후보 번호(K…). 후보가 둘 이상이면 메시지 둘 이상이 후보를 가리킨다. 근거 강도는 조립이 후보에서 붙인다. 낮은 후보가 하나라도 들면 (가설) |
| 의미 `implication` · 권고 `tasks` | 해석 — «…을 권합니다» · 보지 않은 것 / 할 일 1~3(대상은 순위에 든 세그먼트 후보 이름 또는 «품목») · 기준값(대상의 작년 · 최근 값)은 조립이 붙인다 |
| 위험 `risks` · 다음 `next` | 스크립트 공통분(검색 ≠ 판매 · 고객층 값은 현재 비율을 작년에도 씌운 추정 · 판정 전 묶음 · 분류 밖 비중이 큼 · 검색어가 적은 묶음 · 작년 값이 작은 묶음 · 잠정 · 범위 보류 · 창 이후 이슈) + 해석이 더한 것 |

**이 스킬 고유 검사**(공통 검사 뒤): «세그먼트»를 «후보» 없이 쓴 문장 · 범위 미확인 보류 이름을 쓴 문장 · 작년 값이 작아 뺀 후보나 분류 밖 묶음을 답 · 제목 · 할 일의 주어로 쓴 문장 ·
검색을 판매 · 점유 · 사람 수로 쓴 문장 · 인용한 증감의 부호와 방향어가 어긋난 문장 · 성·연령이 없는 나라(jp · us)에서 고객층을 말하는 문장을 막는다.
근거 강도가 낮은 후보가 하나라도 든 메시지의 `so_what`을 (가설)로 쓰는지는 공통 검사가 본다(조립은 메시지 아래에 `about` 후보 가운데 가장 낮은 근거 강도를 붙인다).
답 · 제목 · 할 일 제목에는 사실 ID 밖의 숫자를 쓸 수 없으므로, 고객층 이름에 숫자가 들면(«20대 여성») 그 자리에서는 «이 고객층»으로 쓴다.
할 일에는 실행 시기를 쓰지 않는다(순서로만).

첫 화면 경계 문장(`boundary`): «{전년 창} 대비 {최근 창} 검색량과 현재 시점 성·연령 비율을 관측했습니다. 고객층별 월 추이, {기준월} 이후, 구매는 관측하지 못했습니다.»
— jp·us 는 «전체 검색량만 관측했습니다. … 고객층 순위는 내지 않았습니다.» 검토 PASS 가 없으면 끝에 초안 표시가 붙는다.

| 받침 섹션(`kind` · 접힘) | 넣는 것 |
|---|---|
| `trend` | 검색어별 급등 표 → 작년 값이 작아 뺀 급등 표 → 범위 미확인 보류 표 → 새로 나타난 검색어 표 |
| `structure` | 세그먼트 후보(분류 밖 묶음 포함 · 상태 칸에 표시)별 규모 · 증감 · 합계 안 비중 · 비중 배수 표 → 합계와 다르게 움직이는 후보 목록(번호 · 종류 · 근거 강도) → 고객층 비중이 큰 검색어 표(kr) |
| `appendix` | 기준값 [가정] · 후보 기준 [가정] · 계산 정의 · **독립 검토 기록** · 수집 기록(접힘) · 검색어 전체 판정(접힘) + 렌더러의 사실 목록 · 호출 순서 · 호출 로그 · 비용 보고서 |

스크립트가 붙이는 글은 화면 말로만 나간다: 위험 문장은 이름을 다섯 개까지만 적고 나머지는 개수 사실(`N_FEW` · `N_SMALL` · `N_PROV` · `N_NEW`)로 돌리며, 다음 질문은 후보마다 되풀이하지 않고 종류(잠정 · 새로 나타남)마다 하나만 낸다.
«데이터 범위»와 수집 기록은 원장의 기록을 다시 세어 풀어 쓴다(옵션 이름 · 필드 이름 · 범위 밖 정규식 원문을 화면에 내지 않는다). 검색어 전체 판정 표의 상태 말도 화면 말로 옮긴다.
비중 배수가 소수 둘째 자리에서 기준값(`--min-index`)과 같은 숫자로 보이면(기준과 꼭 같은 값 포함) 사실과 표에 셋째 자리까지 적는다(예: 1.202배 · 1.200배). 합계 안 비중의 변화가 소수 첫째 자리에서 기준값과 같은 숫자로 보이면 둘째 자리까지 적는다(예: +2.02%p).

`assets/report.example.json`은 실측 예시(조회일 2026-12-08~12-10)이고, `assets/fixtures/`는 자가검증용 합성 자료다.
실측 예시는 분석 키워드 «선크림» «쿠션»을 기본 인자(이슈 14일 · 연관 검색어 100 · 월 검색량 최소 기준 3,000 · 상세 조회 상한 80)로 돌린 뒤, 상한 때문에 빠졌던 세그먼트 사전 한정어 검색어를 한 번 더 상세 조회해(«사전 보강 수집») 견본 사전 `assets/themes.json`으로 묶은 결과다. 한 장에는 품목 «선크림»만 실었다. 범위 밖 낱말(`--exclude`)과 표기 규칙(`--rules`)은 이 품목에 맞게 따로 준 것이라 키트의 예시 값과 다르다(쓴 범위는 리포트의 데이터 범위와 수집 기록에 적힌다).
`assets/fixtures/report.expected.json`은 합성 픽스처를 STEP 3~8로 돌린 뒤 `assets/fixtures/analysis.json`(픽스처 해석)과 `assets/fixtures/review.json`(그 해석의 검토 기록)으로 조립한 기대 출력이다.
기대 출력 부제 앞의 «합성 픽스처 예시(assets/fixtures) · 실제 시장 값 아님»은 `assemble --subtitle-note`로 붙인 표시다.
렌더하면 `report.html` 옆에 호출 로그(`report.calls.csv`)와 비용 보고서(`report.cost.json`), 근거 자료 엑셀(`report.xlsx` · 사실 목록 · 지표와 계산식 · 표와 그림 데이터 · 호출 로그 · 비용)이 함께 나온다.

`report.json`의 `facts`(사실 목록)는 **스크립트의 저장 계산 결과**에서 만든다 — 문구의 숫자는 `{{ID}}`로만 쓴다.
`provenance.calls`(호출 순서 · 조건 · 반환 수 · 비용 · 원본 파일)는 **수집 스크립트의 원장**에서 만든다 — 손으로 적지 않는다.

호출 원장을 남기는 단계: STEP 3(`collect` — trend_finder · intent_finder 응답과 `cost_detail`) · STEP 4(`screen` — ads_metrics) ·
STEP 5(`ledger` — keyword_info all)에서 `ledger.json`에 쓰고, STEP 9 `build_report.py assemble`이 그대로 `provenance.calls`로 옮긴다.
