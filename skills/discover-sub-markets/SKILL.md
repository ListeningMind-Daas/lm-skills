---
name: discover-sub-markets
description: |
  시드 품목 1개의 연관 검색어(`intent_finder`)를 한정어로 나눠 **하위 시장(유형)** 을 찾고,
  유형별 논브랜드 검색량 · 시드 낱말 포함 비중 · 12개월 증감으로 **«시드 낱말로는 잘 안 보이지만
  규모가 있는» 숨은 하위 시장**을 가려낸다. 하위 시장은 품목 안에서 소비자가 서로 견주는 대체 제품 단위다
  (선크림 → 선스틱 · 선쿠션 · 무기자차). 시드에 대한 질문 · 행위(«선크림 바르는 법»)는 하위 시장이 아니라
  관심 주제로 따로 적는다. 커넥터는 `intent_finder` + `keyword_info`.

  "숨은 시장 찾아줘" · "이 카테고리 안에 어떤 하위 시장이 있어?" · "선크림 유형별로 나눠서 보여줘" ·
  "니치 세그먼트 발굴해줘" · "우리가 안 보고 있는 수요 덩어리 있나" · "hidden sub-market 찾아줘"
  같은 요청이면 반드시 이 스킬을 쓴다.

  사용자가 "유형"이나 "하위 시장"이라는 말을 쓰지 않아도, **한 품목 안의 수요를 제품 유형으로 나누고
  그중 아직 덜 드러난 유형을 찾으려는 요청**이면 켠다.

  경계: 품목 전체 키워드 목록(유니버스)을 만드는 일은 `map-your-market`, 무엇이 커지고 있는지(변화율)
  판정은 `spot-trends`로 간다. 이 스킬은 품목 하나를 유형으로 나누고 유형을 판정한다.
license: MIT
metadata:
  version: "2.3.0"
---

<!-- lm-skill: kind=task; connectors=intent_finder,keyword_info; flags=monthly,expand,share; traps=T1,T2,T3,T4,T5,T6,T7,T8 -->

# Discover Sub-Markets — 숨은 하위 시장 발견

> **핵심 원칙**: 하위 시장은 **품목 안의 대체 제품 단위(유형)** 다. 함께 검색되는 묶음이 곧 하위 시장은 아니다
> — 화제 검색어 하나(«선크림 바르지마라»)의 이웃 목록도 묶음이 된다. 이 스킬은 품목 지식 없이 판정한다:
> 검색어 꼬리를 언어 규칙으로 가르고, 사람들이 **서로 견주는 낱말**에서 유형 후보를 찾고, 후보 낱말을 정해진
> 정의로 분류한 뒤, 유형마다 규모와 추세를 잰다.

## 이 스킬이 하지 않는 것

- **유형 사전을 미리 받지 않는다.** 품목 분류표 · 업권 사전이 없다고 가정한다. 유형은 이번 데이터에서 나온다.
- **숫자 하나로 유형을 가르지 않는다.** 품목 3개(kr 2 · us 1) 저장본 대조에서 유형과 속성을 가르는 수치 기준이
  없었다(비교 검색에 한 번도 안 나오는 유형도, 자주 나오는 용도 낱말도 있었다). 유형인지는 STEP 4 분류가 정의로 정하고,
  수치는 근거 칸으로만 쓴다.
- **공동검색 군집(`cluster_finder`)을 하위 시장으로 쓰지 않는다.** 이전 판(1.x)은 군집을 하위 시장 후보로 봤고,
  화제 검색어 한 개의 인접 목록이 «시드 코어»의 대표로 올라간 결함이 있었다(CHANGELOG v2.0.0).

## 데이터 계약

이 스킬은 `references/lm-data-contract.md`(정본 사본)를 따른다. 계약은 확장할 수 있지만
뒤집을 수 없다. 이 스킬에 해당하는 함정과 처리 위치:

| 함정 | 처리 위치 | 상태 |
|---|---|---|
| T5 표기변형 canonical 정규화 · 하한/상한 병기 | STEP 3 · STEP 5 (`*_lo` · `*_hi` · `verdict_flip` · `rank_flip`) | ✅ |
| T1 기준월 · 지연 3종 표기 | STEP 1 (시드 `all`) · STEP 5 (`--seed-all`, 없으면 종료 코드 3) | ✅ |
| T2 마지막 달 완결성 점검 | STEP 6 | ✅ |
| T3 volume_trend 대신 monthly_volume 직접 계산(12개월 증감 · 보조 3개월 비교) | STEP 6 · STEP 7 | ✅ |
| T4 기저 볼륨 게이트 | STEP 5 (`--size-gate`) · STEP 7 (`--yoy-gate`) | ✅ |
| T6 결측 월 처리 | STEP 6 · STEP 7 (`yoy_12m_missing_n` · `yoy_uncomputable_n`) | ✅ |
| T7 절단(limit) 검사 — 절단이면 판정 보류 | STEP 3 · STEP 5 (연관 검색어 반환 수 = limit 이면 `⚠️ 절단`) | ✅ |
| T8 논브랜드 분리 산출 | STEP 4 · STEP 5 (`nonbrand_*` · 브랜드 시드 경고) | ✅ |

> 이 표는 선언이다. 실제 처리는 아래 STEP 본문에 있다.

## 커넥터와 크레딧

| 커넥터 | 용도 | 크레딧 결정식 |
|---|---|---|
| `keyword_info` (`all`) | STEP 1 시드 1개 — 존재 확인 + **데이터 기준월** | `10 × 1` |
| `intent_finder` | STEP 2 시드의 연관 검색어(검색량 순 · `limit`이 반환 수 상한) | `30 + 2 × 반환 키워드` (반환 0건이면 0) |
| `keyword_info` (`ads_metrics`) | STEP 2 연관 검색어 전량의 검색량 | `1 × 요청 키워드` (한 호출 1,000개까지) |
| `intent_finder` + `ads_metrics` | STEP 5 유형 확장 — 고른 유형만, 사용자 동의 후. «숨은 하위 시장» 판정은 확장한 유형에서만 나온다 | 유형당 `30 + 2 × 반환 + 1 × 반환` |
| `keyword_info` (`all`) | STEP 6 유형 대표 검색어만 — `monthly_volume`으로 12개월 증감 | `10 × 키워드` |

`intent_finder`는 키워드 문자열만 돌려준다 — 검색량은 `keyword_info`로 다시 받는다. `keyword_info`는 **요청한 키워드 수로
과금**한다. 응답에서 빠진 키워드도 과금되고, 요청하지 않은 표기변형이 함께 와도 과금되지 않는다. 빠진 키워드는
«검색량 0»이 아니라 **미반환**이다 — `qualifiers`가 `[데이터 공백] 지표 미반환` 목록으로 출력한다.
단가는 배포 환경마다 다를 수 있다(계약 §1) — 고객에게 안내하기 전에 그 환경에서 확인한다.

### 예산 (결정식)

```
L  = 시드 intent_finder limit          (반환 수 상한 — 반환이 적으면 그만큼만 든다)
K  = 확장 조회할 유형 수                (STEP 5 가 권할 때만 · 사용자 동의 후)
Lt = 유형 확장 limit                    (기본 100)
S  = 2단 조회 대상 수                   (STEP 5 가 고른다)

총액 ≤ 10 + (30 + 2 × L) + 1 × L + K × (30 + 3 × Lt) + 10 × S
```

```bash
python3 scripts/submarkets.py budget --pool-limit 1000 --cap 6000
# 10 + 2,030 + 1,000 = 3,040 + 10 × S · 상한 안 S ≤ 296   (넘으면 종료 코드 1)
```

- `limit`은 비용과 범위를 함께 정한다. 작으면 검색량 상위만 받아 작은 유형 · 시드 낱말 없는 유형이 빠진다(T7).
  반환 수가 limit과 같으면 `qualifiers`가 `⚠️ 절단`을 띄운다.
- 계산 예시 [가정]: L = 1,000 반환 · 확장 2개(Lt 100) · S = 12면 `10 + 2,030 + 1,000 + 2 × 330 + 120 = 3,820`.
- 리포트의 «이번 분석 소진»은 각 응답 `cost_detail.total_cost`의 합으로 적는다. 결정식과 다르면
  응답값을 따르고 차이를 적는다.

## 번들 자산

| 파일 | 하는 일 | 쓰는 곳 |
|---|---|---|
| `scripts/submarkets.py` | **이 스킬 고유** — `budget` 예산 / `qualifiers` 검색어 갈래 · 후보 낱말 · 분류 과제 / `check-labels` 분류 검사 / `types` 유형 판정 · 속성 · 구성 · 2단 대상 / `merge-all` 시드 all + 2단 all 병합 | 사전 확인 · STEP 3 · 4 · 5 · 6 · 7 |
| `assets/tails.json` | **꼬리 규칙** — 언어(kr · us · jp)마다 관심 주제 · 구매 단계 · 비교 · 기능어 · 조사. 품목 낱말을 넣지 않는다 | STEP 3 |
| `scripts/check_refmonth.py` | 데이터 기준월 · 지연 · 마지막 달 완결성 (공유) | STEP 1 · STEP 6 |
| `scripts/trend_yoy.py` | 전년 동기 비교 · 결측 월 안전 (공유) | STEP 6 |
| `scripts/series_dedup.py` | 같은 검색의 중복 · canonical 규칙 (공유 — `submarkets.py`가 불러 쓴다) | STEP 3 · 5 |
| `scripts/build_universe.py` | 키워드별 지표 결합 (공유 사본 — 이 판의 기본 흐름에서는 쓰지 않는다) | — |
| `scripts/selftest.py` | 공유 스크립트 계약 검증 (공유 사본) | 스킬 수정 후 |
| `scripts/selftest_submarkets.py` | `selftest.py`를 먼저 돌리고 이 문서의 예시 명령 전체를 합성 픽스처로 실행 | 스킬 수정 후 |
| `assets/themes.template.json` | 변형치환 규칙(`rules.변형치환`)을 쓸 때의 템플릿 (공유) | STEP 3 (선택) |
| `references/lm-data-contract.md` | 데이터 계약 정본 사본 | 전 구간 |
| `references/consulting-voice.md` | 리포트 문체 · 어휘 정본 사본(공유) | STEP 8 |

**이 문서나 스크립트를 고쳤다면 `python3 scripts/selftest_submarkets.py`를 돌린다.**

## 사전 확인

```
1. 분석 시장(gl)이 단일 값인가?        → kr / us / jp 중 하나. 다국가 동시 분석 금지. --lang 에 같은 값을 준다.
2. 시드가 품목 대표어 1개인가?           → 선크림 · 청소기 · tv. 브랜드명을 시드로 쓰면 결과가 그 브랜드의 제품 라인 지도가
                                           된다 — types 가 «⚠️ 브랜드 시드 의심»을 띄우면 대체 시드를 묻는다.
                                           시드가 이미 유형(선스틱)이면 유형이 거의 안 나온다 — 한 단계 위 품목을 제안한다.
3. 시드의 다른 표기를 정했는가?          → 썬크림 · 자외선 차단제 · television 처럼 같은 품목의 다른 이름은 --alias 로 준다.
4. 영어 시드는 소문자인가?              → API 호출 전 변환.
5. 조회일을 적었는가?                   → STEP 6 에서 기준월과의 지연을 계산한다.
6. 예산 상한을 사용자에게 알렸는가?     → submarkets.py budget --pool-limit … [--cap 상한]. 동의 전에는 호출하지 않는다.
```

## 실행 순서

### STEP 1 · 시드 존재 확인 + 데이터 기준월 (`keyword_info` · `all`)

```python
keyword_info(keywords=["선크림"], gl="kr", data_type="all")   # 10 × 1
```

응답을 `seed_all.json`으로 저장하고 기준월을 읽는다:

```bash
python3 scripts/check_refmonth.py seed_all.json --queried-at 2026-12-11
```

- `volume_total`이 비어 있으면 `intent_finder`를 부르기 전에 시드를 바꾼다(상위 표현으로).
- **기준월은 여기서 확보한다.** 2단 조회 대상이 0개(S = 0)여도 리포트 헤더의 `데이터 기준월 / 조회일 / 지연`이
  비지 않게 하기 위해서다. 기준월은 응답의 `monthly_volume` 최신 월에서 읽고 고정값으로 쓰지 않는다.
- 응답에 요청하지 않은 표기변형이 함께 올 수 있다(`선크림` 요청 → `선크림` · `썬크림`). 그 표기를 `--alias`에 더한다.

### STEP 2 · 연관 검색어 + 검색량 (`intent_finder` → `keyword_info` · `ads_metrics`)

```python
intent_finder(keywords=["선크림"], gl="kr", limit=1000, volume_threshold=10,
              sort="volume_avg", order="desc")                          # 30 + 2 × 반환 → pool.json
keyword_info(keywords=pool, gl="kr", data_type="ads_metrics")            # 1 × 반환 (1,000개씩) → metrics.json
```

- 시드는 하나만 넣는다 — 여러 시드를 한 호출에 넣으면 결과가 어느 시드에서 왔는지 섞인다.
- `keyword_info`를 나눠 불렀으면 응답 파일을 모두 `--metrics`에 준다(여러 개를 받는다).
- 응답에는 세 가지 어긋남이 있을 수 있다(계약 §1): 요청 키워드 일부가 **빠지고**(미반환 — 과금은 됨),
  **다른 표기로** 오고, **요청하지 않은 변형**이 함께 온다(과금 안 됨).

### STEP 3 · 검색어 갈래와 후보 낱말 (`qualifiers` · 0크레딧)

```bash
python3 scripts/submarkets.py qualifiers --pool pool.json --metrics metrics.json \
    --seed 선크림 --alias 썬크림 --alias "자외선 차단제" --lang kr \
    -o qualifiers.csv --task classify_task.json
```

검색어마다 시드 낱말을 지운 나머지를 `assets/tails.json`의 그 언어 규칙으로 가른다(kr · jp 연관 검색어에 섞인
영어 검색어는 us 규칙도 함께 적용한다):

| 갈래 | 뜻 | 하위 시장인가 |
|---|---|---|
| 시드 | 시드와 그 표기만 | 맥락 |
| 관심 주제 | 시드가 행위 · 질문 · 정보원의 대상(바르는 법 · 효과 · 고장 · 디시) | 아니다 — 따로 적는다 |
| 구매 단계 | 고르기 · 가격 · 판매처(추천 · 최저가 · 올리브영) | 아니다 — 같은 시장의 구매 단계 |
| 비교 | 견주는 검색(차이 · vs · 대신) | 함께 나온 낱말이 **유형 후보의 근거** |
| 한정어 | 시드 앞뒤에 낱말이 붙음(톤업 선크림 · 로봇청소기) | 낱말을 STEP 4 에서 분류 |
| 시드 낱말 없음 | 시드 낱말이 없는 연관 검색어(선스틱 추천) — 시드 조회에서는 나오지 않고 유형 확장 응답에서 나온다 | 낱말을 STEP 4 에서 분류 |

**후보 낱말 = 세 경로의 합집합** [가정]:
- 비교 꼬리에 `--cmp-min`(기본 1)회 이상 함께 나온 낱말 — 시드 낱말 없이 검색되는 유형(선스틱 · neo qled)은 여기서만 잡힌다.
- 한정어 검색량 상위 `--top`(기본 40)개 — 시드와 붙은 복합어 유형(로봇청소기 · 스팀청소기)은 비교 검색에 거의 안 나와도 여기서 잡힌다.
- 시드 낱말 없는 검색어(유형 확장 응답)의 낱말 중 검색량 상위 `--top-free`(기본 40)개 — 확장으로 들어온 «ahc 선스틱» 같은
  검색어의 브랜드도 분류해야 그 유형의 논브랜드 검색량이 맞는다. 확장 전에는 시드 낱말 없는 검색어가 없어 이 경로가 비어 있다.
- 후보가 `--max-candidates`(기본 200)를 넘으면 비교 최소 횟수를 자동으로 올리고 `⚠️`로 알린다(영어 대형 연관 검색어에서 관찰).
  올렸다면 리포트 헤더에 적는다 — 비교에 적게 나온 유형을 놓칠 수 있다.

출력: 갈래별 검색어 수 · 검색량 하한~상한 · 지표 미반환 목록 · 절단 경고 · `qualifiers.csv`(후보 낱말 근거표) ·
`classify_task.json`(분류 과제 — 정의 · 후보 · 예시 검색어 · 출력 형식).

### STEP 4 · 후보 낱말 분류 (`labels.json`)

`classify_task.json`을 읽고 후보 낱말마다 라벨 하나를 정해 `labels.json`을 쓴다. **품목 지식이 아니라 과제의 정의로**
판정한다. 가능하면 이 과제를 데이터를 처음 보는 하위 에이전트에 맡기고(과제 파일 하나만 넘긴다), 판정 결과를 그대로 쓴다.

| 라벨 | 정의 | 다음 단계에서 |
|---|---|---|
| 유형 | 품목 안의 대체 제품 단위 — 서로 또는 시드 대신 살 수 있는 형태 · 방식 · 구조. `type_name` 필수 — 같은 유형의 다른 표기(스틱 · 선스틱 · 썬스틱)는 같은 이름으로 묶는다 | 하위 시장 |
| 속성 | 같은 유형을 좁혀 보는 조건. `attr_kind`: 대상 · 고민 · 기능 · 성분 · 용도 · 크기 · 가격 · 원산지 · 기타 | 속성 수요 표 |
| 연관 제품 | 시드의 한 종류가 아니라 함께 쓰거나 대신 쓰는 다른 품목 · 부속품(TV 거치대 · 청소기 필터) | 구성 표 |
| 브랜드 · 채널 · 인물 · 서비스 | 제조사 · 제품 라인 · 판매처 · 광고 인물 · 앱 · 콘텐츠 | 논브랜드 집계에서 뺀다 (T8) |
| 주제 | 꼬리 규칙이 놓친 행위 · 질문 낱말 | 구성 표 |
| 시드 표기 | 시드의 다른 이름 · 다른 언어 표기(sunscreen) | 시드처럼 다룬다 |
| 불명 | 근거로 정할 수 없음 — 이유를 적는다 | 구성 표 |

```bash
python3 scripts/submarkets.py check-labels --task classify_task.json --labels labels.json
```

후보를 하나라도 빠뜨렸거나, 정해진 라벨 밖이거나, `type_name` · `attr_kind` · `reason`이 비면 종료 코드 2로 멈춘다.
유형이 하나도 없으면 시드가 이미 유형 수준인지 묻는다. 후보가 아닌 낱말이라도 예시에서 브랜드 · 채널을 보면 행을
더해도 된다 — 논브랜드 집계가 정확해진다.

### STEP 5 · 유형 판정 (`types` · 0크레딧)

```bash
python3 scripts/submarkets.py types --pool pool.json --metrics metrics.json \
    --labels labels.json --task classify_task.json \
    --seed 선크림 --alias 썬크림 --alias "자외선 차단제" --lang kr --seed-all seed_all.json \
    -o submarkets.csv --keywords-out submarket_keywords.csv \
    --attributes-out attributes.csv --mix-out mix.csv --pick-out stage2_keywords.json
```

검색어는 낱말 중 하나라도 그 유형의 표기면 그 유형에 들어간다(갈래와 무관 — «선스틱 바르는 법»도 선스틱 수요다).
한 검색어가 두 유형에 함께 걸리면 양쪽에 센다 — 유형 검색량은 더해서 쓰지 않는다(`overlap_n`).

| 순서 | 판정 | 조건 [가정] |
|---|---|---|
| 1 | 지표 부족 | 지표 없는 검색어가 그 유형의 절반 이상 |
| 2 | 규모 미달 | 논브랜드 검색량 하한 < `--size-gate`(기본 10,000 · 12개월 합) |
| 3 | **숨은 하위 시장** | 통과 + 유형 검색량 하한(브랜드 포함) 가운데 시드 낱말이 든 검색어의 비중(`seed_word_share_lo`) < `--hidden-share`(기본 0.5) — 수요 대부분이 시드 낱말 없이 검색되어, 시드 낱말로 보는 리포트에서는 잘 드러나지 않는다 |
| 4 | 하위 시장 | 통과 |

- **표기변형 (T5) — 하한과 상한을 둘 다 낸다**: 같은 검색의 중복(시계열 · 지표 일치)은 한 번만 세고, 나머지
  canonical 그룹은 하한(그룹 최댓값) · 상한(그룹 합)을 낸다 [추정 — 규칙 기반 집계]. 판정 · 순위는 하한 기준이고,
  상한으로 바꾸면 달라지는 유형은 `verdict_flip` · `rank_flip`이 «예»다 — 리포트에 그대로 적는다.
- **논브랜드 분리 (T8)**: 브랜드 · 채널 · 인물 · 서비스 라벨 낱말이 든 검색어는 `nonbrand_*`에서 뺀다.
  검색어의 절반 이상이 그런 검색어면 `⚠️ 브랜드 시드 의심`을 띄운다.
- **확장 조회 권고**: 그 유형의 검색어 중 시드 낱말이 없는 것(`seedless_n`)이 `--expand-min`(기본 20)개보다 적으면
  `expand_advice` = «예»와 유형당 금액을 낸다. `intent_finder`는 넣은 키워드를 포함하는 검색어를 돌려준다(커넥터 설명 ·
  실측에서도 시드 조회 반환 전부가 시드 낱말을 포함했다). 그래서 유형 이름만으로 찾는 수요(«선스틱 추천»)는 시드 조회에
  들어오지 않는다 — 확장 전에는 그 유형의 검색량과 시드 낱말 포함 비중이 작게 · 높게 잡히고
  «숨은 하위 시장» 판정이 나오지 않는다. 사용자가 동의하면 유형 이름으로 `intent_finder`(limit 100) +
  `ads_metrics`를 부르고, 그 응답을 `--pool` · `--metrics`에 더해 STEP 3 부터 다시 돌린다(0크레딧 — 분류는 바뀐 후보만).
  확장하지 않은 유형의 검색량은 연관 검색어 안의 값이라 작게 나온다 — 리포트에 «확장 전 값»으로 적는다.
- **2단 대상**: 하위 시장 · 숨은 하위 시장마다 대표 검색어(`head_keyword`)와 논브랜드 상위 검색어로 `--pick`(기본 3)개를
  `stage2_keywords.json`에 담는다. 최신 3개월 합(`volume_avg × 3`)이 `--yoy-gate` 미만이면 고르지 않는다 [가정] —
  하락 신호가 목적이면 `--yoy-gate`를 낮춘다. 출력 끝줄에 `10 × S` 크레딧이 찍힌다.
- **기준월 (T1)**: `--seed-all`(STEP 1 응답)이나 `--trend`가 없으면 산출물은 쓰되 `⚠️ 데이터 기준월 없음`과
  함께 종료 코드 3을 낸다. 이 상태로 리포트를 쓰지 않는다.

**종료 코드를 잃지 않는다.** `types`는 0(정상) · 2(입력 거부 · 분류 누락) · 3(기준월 없음), `qualifiers` · `check-labels`는
0 · 2, `budget --cap`은 1(상한 초과)을 낸다. 출력을 `| tee`로 저장하면 셸이 **tee의 종료 코드(0)**를 돌려줘 3 · 2가 사라진다.
파이프를 쓰려면 먼저 `set -o pipefail`을 켜고, 아니면 리다이렉트 후 바로 확인한다:

```bash
set -o pipefail; python3 scripts/submarkets.py types … | tee types_step5.txt; echo "exit=$?"
```

### STEP 6 · 2단 조회 + 데이터 기준월 확인 ⚠️ 생략 금지

```python
keyword_info(keywords=stage2_keywords, gl="kr", data_type="all")   # 10 × S  (S = 0이면 호출하지 않는다)
```

`all`은 `monthly_volume`을 준다. 시계열만 필요하면 `ads_info`로 받아도 된다(계약 §1 v1.3) — 단가가 환경마다 달라
첫 호출 `cost_detail`로 확인하고, 결정식의 `all` 단가 10 자리에 확인한 값을 쓴다(확인 전 상한 10).
응답을 `all.json`으로 저장하고:

```bash
python3 scripts/check_refmonth.py all.json --queried-at 2026-12-11
python3 scripts/submarkets.py merge-all seed_all.json all.json -o all_plus_seed.json
python3 scripts/trend_yoy.py all_plus_seed.json -o trend.csv --gate 3000
```

- **병합 (`merge-all`)**: `trend_yoy.py`는 입력 파일 하나만 받는다. STEP 1 시드 응답과 2단 응답을 **키워드당 한 행**으로
  합친다. 같은 키워드가 두 파일에 다 있으면 먼저 준 파일의 행을 남기고 `monthly_volume`이 다르면 경고한다.
  파일마다 기준월이 다르면 경고한다. S = 0이면 `merge-all seed_all.json`만으로 시드 추세를 볼 수 있다.
- **기준월 (T1)**: 리포트 헤더에 `데이터 기준월 / 조회일 / 지연` 세 값을 적는다. `ads_metrics`의 `volume_total`
  (12개월 합)도 조회일이 아니라 이 기준월에서 끝난다.
- **마지막 달 (T2)**: `check_refmonth.py`가 최신 월의 미완결 의심 건수를 낸다. 유형 추세는 12개월 합이라 마지막 달은
  한 달 비중이다. 의심 건수가 많으면 리포트에 적고, 3개월 보조 지표(`yoy_ex_last_month` · 마지막 달 제외)와 견준다.
- **`volume_trend` 금지 (T3)**: 추세는 `monthly_volume`에서 직접 계산한 값으로만 판단한다.
- **결측 월 (T6)**: `nv_code: 1`인 달은 `total` 키 자체가 없다. 비교 창에 결측이 있는 키워드는 0으로 합산하지 않고
  «계산 불가»로 남긴다.

### STEP 7 · 추세를 붙여 최종 판정

```bash
python3 scripts/submarkets.py types --pool pool.json --metrics metrics.json \
    --labels labels.json --task classify_task.json \
    --seed 선크림 --alias 썬크림 --alias "자외선 차단제" --lang kr --seed-all seed_all.json \
    --trend trend.csv --series all_plus_seed.json -o submarkets.csv --keywords-out submarket_keywords.csv \
    --attributes-out attributes.csv --mix-out mix.csv \
    --report-out submarket_report.md --queried-at 2026-12-11 --classified-by "하위 에이전트" --credits 3820
```

`--trend` 나 `--series`가 있으면 2단 대상을 **다시 고르지 않는다** — `stage2_keywords.json`을 덮어쓰지 않고 크레딧도 다시 안내하지 않는다.

- **유형 추세(기본) `yoy_12m`** = 그 유형의 2단 조회 검색어(같은 검색의 중복은 대표 표기 하나) 월별 검색량을 더해,
  **최근 12개월 합(기준월까지) ÷ 그 전 12개월 합 − 1**. 두 창 어디든 결측 달이 있는 검색어는 빼고 `yoy_12m_missing_n`에 센다.
  전 12개월 합이 `--yoy-gate × 4`(기본 12,000) 미만이면 계산하지 않는다(기저 0 폭발 차단). 합은 `yoy_12m_cur` · `yoy_12m_prev`,
  더한 검색어 수는 `yoy_12m_n`. 원천은 `--series`(STEP 6 의 `all_plus_seed.json`)다.
- **왜 12개월인가**: 3개월 창은 계절 품목에서 비수기 창이 되고, 검색어 1~3개의 증감 중앙값은 대표 검색어와 반대 방향이 될 수 있다.
  12개월 합은 계절을 한 바퀴 다 담고, 큰 검색어가 큰 비중을 갖는다.
- **보조 `yoy_ex_last_median`** = 전년 동기 3개월 검색량이 `--yoy-gate`(기본 3,000) 이상이고 결측이 없는 검색어들의
  `yoy_ex_last_month`(마지막 달 제외 3개월) 중앙값. 최근 3개월의 방향을 볼 때만 쓰고 유형 추세로 적지 않는다.
- `trend_status`가 유형 추세의 상태를 한 단어로 적는다 — `판정` · `게이트 미달` · `계산 불가` · `추세 미조회`
  (`--series` 없이 `--trend`만 주면 3개월 보조 지표의 상태: `게이트 미달·계산 불가` 포함). 검색어 1~2개로 낸 추세는 «방향 참고»로만 쓴다.

### STEP 8 · 리포트

STEP 7 명령에 `--report-out`을 주면 `types`가 리포트 md를 쓴다(헤더 · 표 · 뒤집힘 · 걸러진 유형 · 라벨 · **결론과 실행 과제**).
숫자는 이 스크립트의 산출값만 쓴다. `--queried-at`(지연 계산) · `--classified-by`(분류 주체) · `--credits`(응답 비용 합)를 비우면 헤더에 «미기재»로 남는다.

유형 이름은 STEP 4 의 `type_name`이고 `[추정]`으로 표시한다. 근거 표기(`tokens`) · 대표 검색어(`head_keyword`) ·
상위 검색어(`top_keywords`)를 이름 옆에 함께 적는다 — 이름만 남기면 검증할 수 없다.

리포트에 반드시 들어가는 것:

- 헤더: 시드와 다른 표기 · gl · `데이터 기준월 / 조회일 / 지연`(빈칸 금지) · 연관 검색어 limit과 절단 여부 ·
  후보 기준(비교 최소 횟수 · 검색량 상위 수 · 자동으로 올렸는지) · 게이트 값 4종 · 분류를 누가 했는지(하위 에이전트 · 본 에이전트)
- 브랜드 시드 의심이 떴다면 첫 문단에 그 사실과 대체 시드 제안
- **하위 시장 표**: 유형 이름[추정] · 근거 표기 · 판정(숨은 하위 시장 · 하위 시장) · 논브랜드 검색량 «하한 X ~ 상한 Y»[추정] ·
  시드 낱말 포함 비중 · 비교 등장 수 · 12개월 증감(`yoy_12m` · 더한 검색어 수 `yoy_12m_n` · 없으면 `trend_status`) · 확장 여부
- 속성 수요 표(`attributes.csv`): 대상 · 고민 · 기능 등 — 하위 시장과 섞지 않는다
- 구성 표(`mix.csv`): 유형 있음 · 속성만 · 브랜드 등 · 관심 주제 · 구매 단계 · 미분류의 검색어 수와 검색량 —
  관심 주제의 상위 검색어(예: 바르는 법)는 여기에 적고 하위 시장이라고 부르지 않는다
- 지표 미반환 키워드 수 `[데이터 공백]`
- 판정 · 순위 뒤집힘: `verdict_flip` · `rank_flip`이 «예»인 유형 (없으면 «없음»)
- 규모 미달 · 지표 부족 유형 요약
- 이번 분석 소진 크레딧(`cost_detail` 합)과 결정식 대조
- **결론과 실행 과제**(마지막 단계 · 2026-12-13): 주목할 변화(자사가 없으므로 숨은 하위 시장 중 12개월 증감이 가장 큰 유형 ·
  없으면 논브랜드 검색량이 가장 큰 유형) → 전략적 핵심 판단(한 문장 60자 이하) → 경영진 요약(현황 · 우선 실행 과제 · 핵심 리스크,
  칸마다 셋까지 · 개조식 명사형) → 실행 과제 표(ID · 과제 이름 30자 이하 «… 파일럿» · 적용 대상 · 측정 지표 · 확대 조건 · 중단 조건) →
  후속 검증 과제(32자 이하 «?» 질문 · 핵심어 굵게 · 검증 방법 · 판단 기준 · 연계 스킬과 인계 항목 · 비용).
  연계 스킬은 하위 시장 안 떠오르는 고객층이면 `spot-segment-risers`, 하위 시장 안 브랜드 점유면 `track-search-share`다.

**리포트 세 문서**: `scripts/to_report.py <실행 폴더> -o report.json` → `scripts/render_report.py report.json -o report.html`. 분석 리포트 · 전략 브리프 · 부록을 저장본만으로(0크레딧) 그린다. 숫자는 사실 목록에서만 오고(지표 정의는 `references/metrics.json`), 핵심 판단 · 실행 과제 · 후속 검증 질문은 `submarkets.py`의 답 단계와 같은 규칙으로 고른다. 예시는 `assets/report.example.json`(선크림 kr 실측 · 2.0 방식 분석).

## 산출물

아래 컬럼 목록은 `submarkets.py`의 실제 출력이다. 스크립트를 고치면 이 목록도 함께 고친다
(`selftest_submarkets.py`가 양방향으로 대조한다).

```
submarkets_{seed}.csv
  type_name, submarket_type, tokens, n_keywords, seed_word_share_lo,
  volume_lo, volume_hi, nonbrand_volume_lo, nonbrand_volume_hi, nonbrand_share_lo,
  share_of_types_lo, cmp_n, overlap_n, head_keyword, head_volume, top_keywords,
  missing_metrics, dup_rows, seedless_n, expand_advice,
  submarket_type_hi, verdict_flip, rank_in_type_lo, rank_in_type_hi, rank_flip,
  trend_status, yoy_12m, yoy_12m_cur, yoy_12m_prev, yoy_12m_n, yoy_12m_missing_n,
  yoy_ex_last_median, yoy_n, yoy_gated_n, yoy_uncomputable_n,
  last_month_flag_n, data_ref_month

submarket_keywords_{seed}.csv
  keyword, kind, types, attributes, brandish, volume_total, volume_avg,
  canonical, dup_of, is_group_rep

attributes_{seed}.csv
  token, attr_kind, n_keywords, volume_lo, volume_hi, nonbrand_volume_lo,
  cmp_n, top_keywords

mix_{seed}.csv
  group, n_keywords, volume_lo, volume_hi, top_keywords

qualifiers_{seed}.csv
  token, source, cmp_n, cmp_volume_lo, qual_n, qual_volume_lo, qual_volume_hi,
  own_n, own_volume_lo, own_volume_hi, head_keyword, head_volume, examples

classify_task.json · labels.json   분류 과제와 판정 결과 (리포트의 근거로 동봉)
stage2_keywords.json               2단 조회 대상 키워드 배열 (STEP 5만 쓴다 · STEP 7은 건드리지 않는다)
submarket_report_{seed}.md        types --report-out 이 쓴다
  헤더 · 하위 시장 표 · 속성 수요 표 · 구성 표 · 뒤집힘 · 걸러진 유형 · 라벨 규약 ·
  결론과 실행 과제(주목할 변화 · 핵심 판단 · 경영진 요약 · 실행 과제 · 후속 검증 과제)
```

`share_of_types_lo`는 유형 논브랜드 하한의 합에 대한 비중이다. 두 유형에 함께 걸린 검색어가 있으면 합이 100%를
넘는 셈이 되므로 «유형 간 비교용»으로만 쓴다. 파일명의 `{seed}`는 사용자가 저장할 때 붙인다.

## 리포트 문체

리포트 글은 `references/consulting-voice.md`(컨설팅 리포트 문체 · 어휘 정본 사본)를 따른다. `types --report-out`이 쓰는 문장도 같은 규칙을 따르고,
`selftest_submarkets.py`가 리포트 글에 금지 어휘가 없는지 검사한다.

- 본문 문장(요약 · 해석 · 시사점 · 권고 · 한계)은 합쇼체(~습니다 · ~입니다)로 끝낸다. 한 리포트 안에서 '~다'체와 섞지 않는다.
- 표 칸 · 차트 라벨 · 각주 · 경영진 요약은 명사형으로 짧게 쓴다(예: «전년 동기 3개월 대비 -12.0%»).
- 한 메시지는 완결된 한 문장이다. 메시지가 둘이면 불릿으로 나눈다. 결론을 먼저 쓰고 근거를 뒤에 둔다.
- 해석 · 가설은 문장 끝에 (해석) · (가설)을 붙이고 인과를 단정하지 않는다. 유형 이름은 분석가 해석이다.
- 기간은 숫자로 쓴다(12개월 · 3개월). 변화는 현재형으로 쓰고 비교 기준을 적는다(예: «그 전 12개월 대비 +8.0%로 늘고 있습니다»).
- 권고는 업무 용어로 쓴다: 파일럿 · 측정 지표 (KPI) · 확대 조건 (Scale) · 중단 조건 (Stop) · 따라서 · 자사. 시기 표현을 넣지 않고 순서로 쓴다.
- 줄표 · 수사 · 은유 · 조회 도구 이름을 본문에 쓰지 않는다. 검색량 단위는 «건»이다. «세그먼트»는 판정을 통과한 층에만 쓰고 성 · 연령은 «고객층»이다.
- 검색어 · 검색 결과 화면 인용은 원문 그대로 «»에 둔다.

## 4-Label

| 라벨 | 이 스킬에서의 적용 |
|---|---|
| `[실제 데이터]` | 연관 검색어 목록 · `volume_total` · `monthly_volume`, 그리고 그로부터의 직접 집계(검색어 수 · 비교 등장 수 · 12개월 증감 · 전년 동기 비교) |
| `[추정]` | 꼬리 규칙 갈래 · STEP 4 분류(유형 · 속성 · 브랜드 판정과 유형 이름) · 표기변형 그룹을 거친 검색량 `*_lo` / `*_hi`와 같은 검색의 중복 판정(규칙 기반 집계 — 하한~상한 범위로만 인용) |
| `[가정]` | 게이트(`size-gate` · `hidden-share` · `expand-min` · `yoy-gate`) · 후보 기준(`cmp-min` · `top` · `top-free` · `max-candidates`) · 판정 · 순위를 하한 기준으로 두는 규칙 · limit 선택 · 2단 대상 사전 게이트(`volume_avg × 3`) |
| `[데이터 공백]` | 연관 검색어 반환 0건 · 지표 미반환 키워드(`missing_metrics`) · 결측 창으로 계산 불가한 추세 · 2단 조회를 하지 않은 유형의 추세 · 확장 조회를 하지 않은 유형의 검색량 |

## 한계

- **월 그레인 · 기준월은 응답에서 읽는다.** 유형 규모와 추세는 기준월 시점의 모습이다.
- **유형 판정은 분류(STEP 4)에 기댄다.** 숫자는 근거 칸일 뿐 판정하지 않는다. 판정 기준을 품목 3개(kr 2 · us 1) 저장본으로
  맞췄고, jp 꼬리 규칙은 저장본으로 시험하지 않았다. 분류가 의심스러우면 `labels.json`을 고쳐 STEP 5 부터 다시 돌린다(0크레딧).
- **연관 검색어는 검색량 순 상위만 온다.** limit 밖의 작은 유형, 시드 낱말 없이 검색되는 유형은 빠지거나 작게 잡힌다 —
  절단 경고와 확장 권고를 그대로 적는다.
- 검색은 관심 신호이며 점유 · 규모는 «검색량 기준 근사»다. 검색량 단위는 건이지 사람 수가 아니다.
- 과거 시점의 유형 구성 비교는 이 스킬 범위 밖이다 — 성장은 STEP 7 의 12개월 증감으로 본다.
- `demography`는 이 스킬의 산출물이 아니다. `all` 응답에 들어와도 일부 국가에서만 반환된다
  (계약 §2) — 미반환은 공백이 아니라 사양으로 적고, 성 · 연령 세분화를 이 스킬로 약속하지 않는다.
- 판정 게이트 값은 품목마다 보정이 필요하다. 리포트에 쓴 값을 그대로 적는다.
