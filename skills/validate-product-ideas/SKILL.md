---
name: validate-product-ideas
description: |
  제품·서비스 가설 한 문장과 가설 키워드를 입력받아, 그 가설이 기대는 검색 수요가
  층(문제·목표·해결책·제품 탐색)별로 존재하는지, 전년 같은 달보다 커지는지, 이미 브랜드에
  잠겨 있는지를 판정한 «수요 신호 카드»를 낸다. 커넥터는 `keyword_info` + `intent_finder`.

  "이 아이디어 검색 수요 있어?" · "출시 전에 수요 검증해줘" · "이 가설 시장이 있을까?" ·
  "신제품 컨셉 검색 데이터로 확인해줘" · "PMF 사전 점검" · "만들기 전에 수요부터 보고 싶어"
  같은 요청이면 반드시 이 스킬을 쓴다.

  사용자가 "검증"이라는 말을 쓰지 않아도, **아직 없는 제품·기능·포지셔닝 한 개를 두고
  그 수요가 검색에 보이는지 묻는 요청**이면 켠다.

  경계: 카테고리 전체 키워드 지도가 필요하면 `map-your-market`, 이미 있는 후보군에서
  뜨는 키워드를 찾으려면 `spot-trends`. 이 스킬의 답은 **수요 신호**다 — 출시 여부 판정도,
  판매량 예측도, PMF 점수도 내지 않는다.
license: MIT
metadata:
  version: "1.5.0"
---

<!-- lm-skill: kind=task; connectors=keyword_info,intent_finder; flags=monthly,expand,share; traps=T1,T2,T3,T4,T5,T6,T7,T8 -->

# Validate Product Ideas — 만들기 전에 수요 신호 확인

> **핵심 원칙**: 검색은 가설을 **반증할 수는 있어도 증명하지는 못한다.** 문제·목표 층에 수요가
> 보이는데 해결책 층이 비어 있으면 기회일 수도, 아무도 그 해결책을 원하지 않는 것일 수도 있다.
> 이 스킬은 어느 층에 무엇이 보이는지를 **라벨을 붙여** 보여주고, 판단은 사람이 한다.

## 데이터 계약

이 스킬은 `references/lm-data-contract.md`(정본 사본)를 따른다. 해당 함정과 처리 위치:

| 함정 | 처리 위치 | 상태 |
|---|---|---|
| T5 표기변형 canonical 정규화 | STEP 4 (층 사전 `rules.변형치환`) · STEP 6 (그룹 하한·상한 병기 · 순위 뒤집힘 표시) | ✅ |
| T1 기준월·지연 3종 표기 | STEP 5.5 · 카드 헤더 | ✅ |
| T2 마지막 달 완결성 점검 | STEP 5.5 · STEP 6 기본값(제외) | ✅ |
| T3 volume_trend 대신 전년 동기 비교 | STEP 5.5 · STEP 6 | ✅ |
| T4 기저 볼륨 게이트 | STEP 5 (2단 대상 선정) · STEP 6 (`--gate` — 판정 창과 같은 창) | ✅ |
| T6 결측 월 처리 | STEP 6 (계산 불가 집계) | ✅ |
| T7 절단(limit) 검사 — 절단이면 수렴 판정 보류 | STEP 3 (호출별 기록) · STEP 6 (하한 표시) | ✅ |
| T8 논브랜드 분리 산출 | STEP 4 (브랜드 사전) · STEP 6 (논브랜드 비중·브랜드 집중도) | ✅ |

> 이 표는 선언이다. 실제 처리는 아래 STEP 본문에 있다.

## 커넥터와 크레딧

| 커넥터 | 용도 | 크레딧 결정식 |
|---|---|---|
| `keyword_info` `ads_metrics` | 가설 키워드 존재 확인(1단) · 확장 유니버스 볼륨 | `1 × 키워드` |
| `keyword_info` `all` | 게이트 통과분의 `monthly_volume` (전년 대비 계산) | `10 × 키워드` |
| `intent_finder` (엔드포인트 `intent_finder/keyword_list`) | 살아 있는 가설 키워드 1개당 1회 확장 — `sort="volume_avg"`, `order="desc"` | 호출당 `30 + 2 × 반환` |

인구통계(`demography`)는 쓰지 않는다 — gl=kr 외에는 반환되지 않고, 가설 검증의 판정에 필요하지도 않다.
`cluster_finder`·`path_finder`도 쓰지 않는다. 여정·군집이 필요하면 다른 스킬로 넘긴다.

**예산식** (H = 가설 키워드 수, S = 살아 있는 시드 수, R = 확장 반환 합, N = 확장으로 새로 들어온 키워드 수, M = 2단 대상 수):

```
총액 = H × 1  +  (30 × S + 2 × R)  +  N × 1  +  M × 10
       1단 존재 확인   확장(시드당 1회)      유니버스 볼륨   2단 시계열
       STEP 2         STEP 3               STEP 3 끝      STEP 5
R ≤ S × limit ,  N ≤ R
```

| 예시 | H | S | limit | R(상한) | N(상한) | M | 총액(상한) |
|---|---:|---:|---:|---:|---:|---:|---|
| 소형 가설 | 12 | 6 | 50 | 300 | 300 | 30 | 12 + 780 + 300 + 300 = **1,392** |
| 중형 가설 | 20 | 10 | 80 | 800 | 800 | 60 | 20 + 1,900 + 800 + 600 = **3,320** |

- 표의 총액은 **식에 상한값을 넣은 계산**이다 `[추정]`. 실제 R·N은 반환 수에 따라 줄어든다.
- **2단 대상 수 M이 `all` 비용을 지배한다.** 유니버스 전량에 `all`을 걸면 N × 10이 된다 —
  게이트 없이 2단을 돌리지 않는다.
- 호출 1건의 실제 비용은 응답 `cost_detail.total_cost`다. 카드의 «이번 분석 소진»은 그 합이다.

## 번들 자산

| 파일 | 하는 일 | 쓰는 곳 |
|---|---|---|
| `scripts/check_refmonth.py` | 데이터 기준월·지연·마지막 달 완결성 (공유 사본) | STEP 5.5 |
| `scripts/trend_yoy.py` | 키워드별 전년 동기 비교 · 결측 월 · 마지막 달 의심 (공유 사본) | STEP 5.5 |
| `scripts/build_universe.py` | 1단 지표 + 층 배정 + canonical 그룹키 + 브랜드 (공유 사본) | STEP 5.5 |
| `scripts/coverage_curve.py` | 확장 호출별 신규 기여·절단 판정 (공유 사본) | STEP 3 |
| `scripts/prepare_stages.py` | **죽은 시드 판정(`seeds`) · 유니버스 요청 목록(`universe`) · 1단 지표 병합(`merge`) · 확장 반환 검토 시트(`review`) · 2단 대상 선정(`stage2`)** (이 스킬 고유, 0크레딧) | STEP 2 · 3 · 3.5 · 5 |
| `scripts/idea_signals.py` | **층별 수요 신호 집계 + 카드 작성** (이 스킬 고유) | STEP 6 |
| `scripts/selftest.py` | 공유 스크립트 계약 검증 (공유 사본) | 스킬 수정 후 |
| `scripts/selftest_ideas.py` | 위 selftest + 이 문서의 STEP 3~6 예시 명령 전체 검증 | 스킬 수정 후 |
| `assets/layers.example.json` | 층 사전 예시 (한국 · 저당 아이스크림 가설) | STEP 4 |
| `assets/themes.template.json` | 분류 사전 템플릿 (공유 사본) — 스키마 참고용 | STEP 4 |

## 사전 확인

```
1. 가설이 한 문장인가? — "누가 · 어떤 문제를 · 무엇으로 푼다". 두 가설이 섞이면 둘로 나눠 따로 돌린다
2. 분석 시장(gl)이 단일 값인가? — 시장마다 검색어가 다르므로 섞지 않는다
3. 가설 키워드가 층마다 최소 2개씩 있는가? (문제 · 목표 · 해결책 · 제품 탐색)
   없으면 STEP 1에서 스킬이 만든다. 해결책 층만 있으면 «수요가 있는가»가 아니라
   «이 이름으로 검색하는가»만 보게 된다
4. 가설 제품 이름이 신조어인가? — 신조어는 검색이 없는 것이 정상이다. 유사 해결책·문제 키워드를
   프록시로 쓰고, 그 사실을 카드에 적는다
5. B2B·고관여 전문재인가? — 검색 의존도가 낮아 공백이 곧 «수요 없음»이 아니다. 카드에 명시한다
```

## 실행 순서

### STEP 0 · 가설 고정

가설 문장을 그대로 카드 첫 줄에 적는다. 이후 층 사전·시드가 이 문장에서 나와야 한다 —
실행 중 가설을 바꾸면 처음부터 다시 돈다.

### STEP 1 · 가설 → 층별 시드

가설을 네 층으로 쪼개 층마다 2~5개 시드를 만든다. **결과를 결정하는 입력이므로 기록한다.**

| 층 | 묻는 것 | 예 (gl=kr · «당류를 줄인 아이스크림») |
|---|---|---|
| 문제 | 불편 자체를 검색하는가 | 혈당 스파이크 간식 · 당뇨 아이스크림 |
| 목표 | 원하는 결과를 검색하는가 | 다이어트 아이스크림 · 저칼로리 아이스크림 |
| 해결책 | 해결책 범주를 이름으로 부르는가 | 저당 아이스크림 · 제로슈거 아이스크림 · 알룰로스 아이스크림 |
| 제품 탐색 | 고르는 단계에 와 있는가 | 저당 아이스크림 추천 · 제로 아이스크림 칼로리 |

브랜드 층은 시드로 만들지 않는다 — STEP 4에서 수집 결과로 채운다(T8).

### STEP 2 · 1단 존재 확인 (`keyword_info` · `ads_metrics`)

```python
keyword_info(keywords=hypothesis_keywords, gl="kr", data_type="ads_metrics")   # 1 × H
```

```bash
python3 scripts/prepare_stages.py seeds --seeds seeds_by_layer.json \
    --metrics stage1_seeds.json --layers layers.json -o seed_check.json
```

- 행이 안 오면 **미반환**, 행은 왔는데 `volume_total`이 0·없음이면 **0건** — 둘 다 **죽은 시드**
  `[데이터 공백]`으로 기록하고 확장에서 뺀다. 죽은 시드를 `intent_finder`에 넣으면 호출당 30크레딧이 버려진다.
- 과금은 **요청한 키워드 수**다 — 죽은 시드도 1단에서 1크레딧씩 과금됐다.
- 응답 키워드는 요청 문자열과 다를 수 있다(`제로슈가 아이스크림` → `제로 슈가 아이스크림`). 대조는 **canonical**
  (층 사전 `변형치환` 적용 · 띄어쓰기 제거)로 한다 — 문자열 그대로 대조하면 살아 있는 시드를 죽었다고 판정한다.
- `seed_check.json`의 죽은 시드 목록은 STEP 6 카드에 그대로 실린다.
- **층 전체가 죽었으면** 그 층은 카드에 «검색 신호 없음 `[데이터 공백]`»으로 남긴다.
  «시장 없음»으로 쓰지 않는다 — 신조어·표현 차이·B2B일 수 있다. 프록시 키워드를 하나 더 시도한다.

### STEP 3 · 확장 (`intent_finder`) + 절단 기록

살아 있는 시드마다 **1회씩** 호출한다(호출별로 절단을 판정하기 위해서다).

```python
# 엔드포인트 intent_finder/keyword_list
intent_finder(keywords=[seed], gl="kr", volume_threshold=50, limit=50, sort="volume_avg", order="desc")
# 호출당 크레딧 = 30 + 2 × len(반환)  → 응답을 if_<시드>.json 으로 저장
```

- `sort="volume_avg"`·`order="desc"`를 **명시한다** — limit으로 자를 때 볼륨 큰 쪽이 남아야 절단 판정(«limit에 붙으면 하한»)이
  성립한다. 정렬을 빼면 서버 기본 정렬에 따라 어떤 키워드가 잘리는지 달라진다.
- 반환은 **키워드 문자열뿐**이다. 볼륨은 바로 아래 «유니버스 볼륨»에서 붙인다 — 붙이지 않으면 층 집계도 절단 판정도 안 나온다.

**유니버스 볼륨 (`keyword_info` · `ads_metrics`, 1 × N) — 확장 직후, 절단 판정·검토 전에 한다.**
`coverage_curve.py`(아래)·STEP 3.5 `review`·STEP 5 `build_universe.py`가 모두 `metrics_stage1.json`을 읽는다.
`metrics_stage1.json` = **1단 시드 응답(`stage1_seeds.json`) + 유니버스 응답(`stage1_universe.json`)을 합친 것**이다.

```bash
python3 scripts/prepare_stages.py universe --seed-metrics stage1_seeds.json --layers layers.json \
    --expansion if_저당아이스크림.json --expansion if_다이어트아이스크림.json -o universe_request.json
```

```python
keyword_info(keywords=universe_request, gl="kr", data_type="ads_metrics")   # 1 × N → stage1_universe.json
```

```bash
python3 scripts/prepare_stages.py merge stage1_seeds.json stage1_universe.json -o metrics_stage1.json
```

`universe`는 확장 반환 중 시드 응답에 이미 있는 키워드(canonical 대조)를 빼서 같은 키워드에 1크레딧을 두 번 내지 않는다.
층 사전(`layers.json`)은 이 시점에 `rules.변형치환`만 있어도 된다 — 층·브랜드는 STEP 4에서 채운다.

- 호출마다 `요청 limit`과 `반환 수`를 기록한다. 절단 판정은 아래 명령이 한다:

```bash
python3 scripts/coverage_curve.py --metrics metrics_stage1.json \
    --rules '{"슈가":"슈거"}' --themes layers.json \
    --round "S1=seeds.json" --round "R1-a=if_저당아이스크림.json@50" \
    --round "R1-b=if_다이어트아이스크림.json@50"
```

- 라벨의 첫 `-` 앞이 같은 연속 라운드(`R1-a`·`R1-b`)는 **한 판정 라운드로 묶여** 판정된다 — 묶음 기여율은
  호출 순서와 무관하다. 라벨을 시드마다 다르게(`무기자차`·`톤업`) 주면 마지막 호출 한 건으로 판정되어
  순서에 따라 «도달»과 «한 라운드 더»가 갈린다(선크림 예시 실행에서 확인). 스크립트는 시드 출처로 이를 감지하면 «보류»를 낸다.
- 반환 수가 limit에 **붙은 호출**은 수렴이 아니라 잘린 것이다. 이때 해당 층 볼륨은 **하한**이며,
  «이 층의 수요는 이만큼»이라고 쓰지 않는다. limit을 올려 재확장할지 예산과 함께 사용자에게 묻는다.
- 확장은 기본 1라운드다. 목표·문제 층의 논브랜드 기여가 임계 위로 남으면 그 층만 한 라운드 더 돈다.
- **프록시 시드도 확장한다.** 확장하지 않은 프록시는 반환으로 검토할 수 없어 카드에 «미검토 프록시»로 남는다.

### STEP 3.5 · 확장 반환 검토 — 동음이의·무관 검색 거르기 (0크레딧, 2단 전) ⚠️ 생략 금지

프록시·짧은 제품명은 다른 뜻의 검색을 끌어온다. 실데이터 평가(러닝 페이스 웨어러블 가설)에서
«페이스메이트»는 커피 제품명이었고 «러닝 밴드»는 헤어밴드·암밴드 검색이었다 — 둘이 해결책 층 하한 볼륨의 대부분과
방향 판정 그룹 다수를 차지해 층 방향을 좌우했다. 그래서 2단 전에 반환을 사람이 본다.

```bash
python3 scripts/prepare_stages.py review --layers layers.json \
    --expansion "if_저당아이스크림.json@50" --expansion "if_다이어트아이스크림.json@50" \
    --metrics metrics_stage1.json -o proxy_review.csv
```

- 시트는 시드별 반환 키워드·볼륨·층·상태(제외/검토 완료/미검토)를 펼친다. 시드 외 반환 중 제외 패턴 비율이
  50% 이상인 시드는 **동음이의 의심**으로 표시된다 — 시드 자체를 `exclude`할지 판단한다.
- 판단은 층 사전에 적는다: 무관하면 `exclude`에 `{"pattern": 정규식, "reason": 사유}`(canonical 대상 · 사유 필수),
  가설과 맞으면 `reviewed`에 키워드를 적는다. 가설 제품 대신 쓴 시드는 `proxies`에 적는다.
- `exclude`에 걸린 키워드는 2단 선정·층 집계에서 빠지고 카드의 «제외한 검색» 표에 남는다.
- `proxies`와 그 확장 반환 중 `reviewed`에 없는 것은 **미검토 프록시**다. 층 하한 볼륨의 50% 이상이거나 방향 판정
  그룹의 과반이면 카드가 그 층에 «인용 금지»를 찍는다 `[가정]`.

### STEP 4 · 층 사전 작성 (`layers.json`)

`assets/layers.example.json`을 복사해 가설에 맞게 고친다. 스키마는 `themes.json`과 같다
(`rules.변형치환` · `themes[].name/pattern` · `brands` · `no_match`) — **themes 배열의 각 항목이 층**이다.

- **층 배정은 규칙(정규식)이다.** 모델 판단으로 층을 붙이지 않는다 — 같은 입력에 같은 층이 나와야
  재현된다. 규칙에 안 걸린 키워드는 `(미분류)` 층으로 남고, 그 비중이 크면 사전을 보강한다.
- **층 순서가 곧 우선순위다.** 여러 층에 걸리면 먼저 선언된 층이 `theme_primary`가 된다.
  결정에 가까운 «제품 탐색»을 위에 둔다. 걸린 층 전부는 `facets`에 남는다.
- 패턴은 canonical 문자열(공백 제거·소문자·치환 후)에 대해 평가된다. 공백 있는 패턴은 안 걸린다.
- **표기변형(T5)**: `rules.변형치환`에 같은 수요가 두 표기로 갈리는 쌍을 넣는다(예: `슈가→슈거`).
  API가 요청하지 않은 변형을 함께 돌려주므로, 치환이 없으면 `제로슈가`·`제로슈거`가 서로 다른 그룹으로
  갈려 층 볼륨에 조용히 합산된다. 한 그룹으로 묶여야 STEP 6에서 하한·상한이 드러난다.
- **부정형 표현(«~없는»·«~프리»·«무~»)의 층** — «백탁 없는 선크림»·«눈시림 없는 선스틱»은 문제 단어(백탁·눈시림)를 담고 있지만
  검색 의도는 **문제를 피한 해결책을 찾는 것**이다. 문제 층 패턴이 먼저 걸리면 해결책 검색이 문제 층 볼륨으로 들어간다.
  ① 부정형 패턴(`백탁없는|눈시림없는|무향|프리`)을 해결책(또는 제품 탐색) 층에 **문제 층보다 먼저** 선언하거나
  ② 문제 층 패턴에 부정 후방탐색(`백탁(?!없)`)을 건다. 어느 쪽인지 층 사전 `_설명`에 적는다 `[가정]`.
  «무기자차»처럼 «무»로 시작하는 범주명은 부정형이 아니라 해결책 이름이다(층 판단은 표현 단위로 한다).
- **브랜드 사전(T8)**: `brands`는 비워서 시작하고, STEP 3 끝 유니버스 볼륨(`metrics_stage1.json`)의 **상위 볼륨 키워드에서 뽑아**
  채운다. 비어 있으면 모든 키워드가 논브랜드로 잡혀 «브랜드에 안 잠긴 여지»가 부풀려진다
  — `idea_signals.py`가 경고를 낸다.

### STEP 5 · 유니버스 볼륨 + 2단 선정

유니버스 볼륨(`metrics_stage1.json`)은 STEP 3 끝에서 이미 받았다. 여기서는 2단 대상을 고르고 `all`을 조회한다.

```python
keyword_info(keywords=stage2, gl="kr", data_type="all")           # 10 × M → metrics_stage2.json
```

**2단 대상(stage2) 선정 규칙** — 기저 게이트(T4)의 1차 적용이다. 스크립트가 한다:

```bash
python3 scripts/build_universe.py --metrics metrics_stage1.json --themes layers.json -o universe_pre.csv
python3 scripts/prepare_stages.py stage2 --universe universe_pre.csv --layers layers.json -o stage2_keywords.json
```

1. `exclude`에 걸린 행 · 같은 검색의 중복(`dup_of`) · 볼륨 0·미반환 행(죽은 시드)은 뺀다
2. 층마다 canonical 그룹 대표 키워드만 남긴다(표기변형 중복 조회 금지)
3. `volume_total`(최근 12개월 합) ≥ 1,200건인 그룹 — 월평균 100건 미만은 전년 대비가 흔들린다 `[가정]`
4. 층당 최대 15개 · 층마다 최소 3개는 넣는다(방향 판정의 최소 표본). 게이트 통과가 3개 미만이면 게이트 아래에서
   볼륨순으로 채우고 출력에 «채움 [가정]»으로 남긴다
5. `(미분류)`·브랜드 무층 행은 2단에 넣지 않는다 — 건수·볼륨 비중을 출력하고, `(미분류)` 비중이 20% 이상이면
   층 사전을 보강하라고 경고한다
6. 출력의 `10 × M`을 사용자에게 알린 뒤 2단을 조회한다. 미검토 프록시가 들어가면 경고한다

`volume_avg`는 **최근 3개월 평균**이라 계절 카테고리에서는 성수기·비수기 값이 그대로 들어간다.
수요 크기는 `volume_total`(12개월 합)로 말한다.

### STEP 5.5 · 데이터 기준월 확인 + 전년 동기 비교 ⚠️ 생략 금지

```bash
python3 scripts/check_refmonth.py metrics_stage2.json --queried-at 2026-09-28
python3 scripts/trend_yoy.py metrics_stage2.json -o trend.csv --gate 300
python3 scripts/build_universe.py --metrics metrics_stage1.json --themes layers.json \
    --seeds seeds.json --round "S1=seeds.json" --round "R1=if_저당아이스크림.json" \
    --round "R1=if_다이어트아이스크림.json" --trend trend.csv --queried-at 2026-09-28 -o keyword_universe.csv
```

- 카드 헤더에 **`데이터 기준월 / 조회일 / 지연`** 세 값을 적는다(T1). **기준월은 응답에서 읽는다** —
  `monthly_volume`의 최신 월이다. 고정값으로 쓰지 않는다.
  9월 말 조회라도 데이터는 조회 달이 아니라 기준월까지이고, 크기(`volume_total`)는 기준월까지의 12개월 합이라
  «지금 비수기라 작게 나온다»는 전제는 성립하지 않는다. 계절 카테고리는 기준월이 성수기인지 먼저 본다.
- `check_refmonth.py`가 **마지막 달 완결성**도 검사한다(T2). 의심 건수를 카드에 적는다.
- 성장은 `volume_trend`로 판정하지 않는다(T3). 검증한 전년 대비와 부호가 어긋난 사례가 계약 감사와
  이 스킬의 실데이터 평가에서 모두 나왔다. 다른 카테고리에서 얼마나 어긋날지는 이 사례로 정할 수 없다 — 필드를 판정에 쓰지 않는 것이 규칙이다.
- `trend.csv`의 `sum_3m_cur`·`sum_3m_prev_year`는 **마지막 달을 포함한** 3개월 창(기준월로 끝남)과 그 전년 같은
  창의 합이다. `yoy_ex_last_month`는 한 달 앞당긴 창이고, 그 창의 합은 CSV에 없다. 그래서 STEP 6의 게이트는
  `trend.csv`의 `sum_3m_prev_year`가 아니라 **2단 응답 원본에서 판정 창과 같은 창의 전년 합**을 다시 계산해 쓴다.
  `trend_yoy.py`가 `monthly_volume`에서 **전년 같은 3개월**과 직접 비교한다. 직전 달 대비로 재면
  계절 진입이 곧 성장으로 잡힌다.

### STEP 6 · 층별 신호 집계 + 카드

```bash
python3 scripts/idea_signals.py --universe keyword_universe.csv --trend trend.csv \
    --stage2-metrics metrics_stage2.json --layers layers.json --seed-check seed_check.json \
    --expansion "if_저당아이스크림.json@50" --expansion "if_다이어트아이스크림.json@50" \
    --queried-at 2026-09-28 --idea low-sugar-icecream-kr \
    -o layer_signals_low-sugar-icecream-kr.csv \
    --brand-out brand_share_low-sugar-icecream-kr.csv \
    --card idea_signal_card_low-sugar-icecream-kr.md
```

`idea_signals.py`가 하는 일:

- **동음이의·무관 검색 제외**: 층 사전 `exclude`에 걸린 키워드를 집계에서 빼고 «제외한 검색» 표(사유 포함)로 남긴다.
  **미검토 프록시**가 층을 좌우하면 `proxy_flag`와 카드 경고(인용 금지)를 낸다(STEP 3.5).
- **같은 검색의 중복은 한 번만 센다**(계약 T5 ①) — 2단 시계열이 완전히 같은 행(어순·복수형 변형 포함 ·
  `series_dedup.dedup_map`)과 1단 지표가 같은 행(`dup_of`). 어순 변형(다이어트 아이스크림 / 아이스크림 다이어트)은
  시계열이 같을 때만 합치고, 다르면 **별개 검색으로 두고 그 쌍 수를 카드에 적는다**. 한국어 어순 변형은
  대조한 사례 대부분에서 다른 검색이었다(계약 T5).

- **표기변형 그룹 볼륨은 하한과 상한을 함께 낸다**(T5) — 하한 = 그룹 내 최댓값(변형이 같은 검색의
  중복일 때), 상한 = 그룹 내 합(서로 다른 검색일 때). 응답은 어느 쪽인지 알려주지 않고, 실데이터 대조에서
  두 경우가 모두 나왔다(`런닝화` vs `러닝화` — 다른 값 · `드롱기 커피머신 as` = `드롱기 커피머신as` — 같은 값). 그래서 볼륨·논브랜드 볼륨·비중·순위 컬럼은 모두 `_lo`/`_hi` 쌍이고 `[추정]`이다.
  비중은 하한은 하한 분모로, 상한은 상한 분모로 나눈다. 카드는 «하한 X ~ 상한 Y»로 적는다.
- **순위는 하한 기준**이다. 상한 기준 순위와 다르면 `rank_flip=뒤집힘`이 찍히고 카드 상단에 경고가
  나온다 — 한쪽을 조용히 고르지 않는다. 층 방향·수요 관측 판정은 집계 방식과 무관하다(하한 > 0 ⇔ 상한 > 0,
  전년 대비는 그룹 대표 행 하나의 값).
- 그룹의 전년 대비는 **2단 조회 대표 행**(전년 기저가 가장 큰 행) 하나에서 온다 — 하한 기준값이다.
  상한 기준 시계열은 만들지 않는다.
- **전년 대비는 마지막 달을 뺀 창**(`yoy_ex_last_month`)이 기본이다(T2). `--include-last-month`로
  바꾸면 카드에 «잠정»이 찍힌다.
- 전년 동기 3개월 합이 `--gate`(기본 300건) 미만이면 **방향 판정에서 뺀다**(T4) — 기저 0의
  `+수천 %`가 층 방향을 뒤집지 않게 한다. 이 기저는 **판정에 쓰는 전년 대비와 같은 창**(기본: 마지막 달 제외)에서
  계산한다. 제외 수는 `gated_out_groups`로 남는다.
- 비교 창에 **결측 월(`nv_code`)**이 있으면 «계산 불가»로 센다(T6). 0으로 채우지 않는다.
  `not_computable_groups`로 남는다.
- 확장 호출 중 하나라도 반환이 limit에 붙었으면 모든 층에 `expansion_truncated=하한`(T7).
- 층마다 **논브랜드 볼륨·비중**(하한·상한)을, 전체에 대해 **브랜드 집중도**(검색량 기준 근사, 하한·상한)를 낸다(T8).
  논브랜드 비중은 **시드 인접 공간 안의 비중**이다 — 논브랜드 시드에서 확장하면 브랜드 검색이 덜 들어와 높게
  치우친다(실데이터 평가: 브랜드 지배 카테고리인 무선 이어폰에서도 해결책 층 논브랜드 비중이 높게 나왔다). 카드가 이를 적는다.
- **카드 필수 항목**(스크립트가 쓴다): 기준월/조회일/지연 · 마지막 달 의심 건수(T2) · 게이트 미달·계산 불가·
  2단 밖 그룹 수(T4·T6) · 같은 검색 중복·어순 변형 수 · 죽은 시드 목록과 «검색 신호 없음 `[데이터 공백]`» 문장 ·
  제외한 검색 · 미검토 프록시 경고 · 절단 기록 · 층별 신호 표 · 브랜드 집중도 · 라벨.
- 층 방향: 판정 가능 그룹이 `--min-groups`(기본 3) 미만이면 «판정 불가», 전년 대비 중앙값 > 0이고
  상승 그룹 비율 ≥ 60%면 «상승», 중앙값 < 0이고 비율 ≤ 40%면 «하락», 나머지는 «혼조» `[가정]`.

### STEP 7 · 해석 — 판정이 아니라 읽는 법

카드의 층 패턴을 아래처럼 **서술**한다. 점수로 합치지 않는다.

| 패턴 | 읽는 법 (단정 금지) |
|---|---|
| 해결책 층 관측 · 상승 · 논브랜드 비중 높음 | 해결책 범주를 이미 이름으로 찾고, 특정 브랜드에 덜 묶여 있다는 신호 |
| 해결책 층 관측 · 브랜드 집중도 높음 | 수요는 있으나 상위 브랜드 검색에 모여 있다 — 대체 제안이 필요한 자리 |
| 문제·목표 층 관측 · 해결책 층 공백 | 문제 인식은 있으나 해결책 이름이 없다 — 기회일 수도, 해결책 불필요일 수도 있다 |
| 전 층 공백 | 검색 신호 없음. 프록시·표현을 바꿔 재시도하거나 검색 외 방법(인터뷰 등)으로 넘긴다 |
| 층에 «미검토 프록시 — 인용 금지» | 그 층의 볼륨·방향을 말하지 않는다. 반환을 검토해 다시 돌린 뒤에만 서술한다 |
| 논브랜드 비중 높음 | «시드 인접 검색 안에서» 브랜드 비중이 낮다까지만 말한다 — 카테고리가 브랜드에 덜 잠겼다는 근거가 아니다(시드 인접 편향) |
| 층 방향 «판정 불가» 다수 | 표본 부족. 방향을 말하지 않는다 |

- 권장 문구는 «~라는 신호가 보인다 / 보이지 않는다»다. «출시하라», «PMF 확보», «N개 팔린다»는 쓰지 않는다.
- 검색량은 **건**이다. 사람 수가 아니다.

## 산출물

**리포트 세 문서**: `scripts/to_report.py <실행 폴더> -o report.json` → `scripts/render_report.py report.json -o report.html`. 분석 리포트 · 전략 브리프 · 부록을 저장본만으로(0크레딧) 그린다. 핵심 그림은 층(속성) 레이더다: 축 = 검색어에 나온 층 + 시드로 물었지만 연관 검색어에 단어가 없는 층(검색 신호 없음), 계열 = 전체 검색 · 브랜드 없는 검색. 숫자는 사실 목록에서만 오고, 핵심 판단의 초점 · 후속 검증 질문은 `idea_signals.py`의 답 단계와 같다. 예시는 `assets/report.example.json`(선세럼 기대 속성 kr 실측).

아래 컬럼 목록은 스크립트의 실제 출력이다. 스크립트를 고치면 이 목록도 함께 고친다
(`scripts/selftest_ideas.py`가 대조한다).

```
layer_signals_{idea}.csv
  layer, groups, keywords, volume_lo, volume_hi,
  nonbrand_volume_lo, nonbrand_volume_hi, nonbrand_share_lo, nonbrand_share_hi,
  rank_lo, rank_hi, rank_flip,
  brand_groups, yoy_eligible_groups, yoy_median, rising_share,
  gated_out_groups, not_computable_groups, not_in_stage2_groups,
  excluded_keywords, excluded_volume, same_search_dup_rows,
  unreviewed_proxy_volume_lo, unreviewed_proxy_share_lo,
  demand_status, direction, proxy_flag, expansion_truncated

brand_share_{idea}.csv
  brand, groups, volume_lo, volume_hi,
  share_of_brand_volume_lo, share_of_brand_volume_hi,
  share_of_total_volume_lo, share_of_total_volume_hi,
  rank_lo, rank_hi, rank_flip
```

- `excluded_*` = `exclude`로 뺀 키워드 수·볼륨 · `same_search_dup_rows` = 한 번만 센 중복 행 ·
  `unreviewed_proxy_*` = 미검토 프록시 하한 볼륨·비중 · `proxy_flag` = 인용 금지 사유(비어 있으면 없음).
- `_lo` = 표기변형 그룹 하한(그룹 내 최댓값) 기준, `_hi` = 상한(그룹 내 합) 기준 `[추정]`.
  `rank_*`는 볼륨 내림차순(동률 같은 순위), `rank_flip`은 두 순위가 다르면 `뒤집힘`.

- `keyword_universe.csv` — 키워드 단위 분해(`build_universe.py` 출력: 층=`theme_primary`,
  `canonical`, `brand`, `yoy`, `yoy_ex_last_month`, `missing_months_in_window` 등). 행은 보존된다.
- `seed_check.json` · `proxy_review.csv` · `stage2_keywords.json` — `prepare_stages.py` 산출(STEP 2·3.5·5).
- `idea_signal_card_{idea}.md` — 헤더(기준월/조회일/지연) · 전년 대비 창 · 마지막 달 의심 · 게이트 제외 수 · 표기변형 그룹 수 ·
  같은 검색 중복·어순 변형 · 죽은 시드 · 제외한 검색 · 미검토 프록시 경고 ·
  그룹 볼륨 «하한 X ~ 상한 Y» · 순위 뒤집힘 경고 ·
  확장 호출 절단 기록 · 층별 신호 표 · 브랜드 집중도 · 라벨 · 마지막에 핵심 판단(60자 이하) · 경영진 요약
  (현황 · 우선 검증 과제 · 핵심 리스크) · 후속 검증 과제(«?» 칩 · 연계 스킬 spot-trends · find-customer-needs).
  실행 과제 칸은 없다. STEP 0의 가설 문장과 STEP 7의 서술,
  «이번 분석 소진»(`cost_detail.total_cost` 합)을 사람이 덧붙인다.

## 리포트 문체

리포트(·알림)의 글은 컨설팅 리포트 문체 정본 `references/consulting-voice.md`(어휘 표 · 핵심 판단 · 경영진 요약 · 후속 검증 과제 문장 틀)를 따른다. 스크립트가 써 넣는 문장 · 표 머리 · 상태 값도 같은 규칙을 따른다.

- 본문 문장(요약 · 해석 · 시사점 · 한계)은 합쇼체(~습니다 · ~입니다)로 끝낸다. 한 리포트 안에서 '~다'체와 섞지 않는다.
- 표 칸 · 차트 라벨 · 각주 · 경영진 요약은 명사형으로 짧게 쓴다(예: «전년 동기 3개월 대비 -12%»).
- 한 메시지는 완결된 한 문장이다. 메시지가 둘이면 불릿으로 나눈다. 결론을 먼저 쓰고 근거를 뒤에 둔다.
- 해석 · 가설은 문장 끝에 (해석) · (가설)을 붙이고 인과를 단정하지 않는다.
- 변화는 현재형으로 쓰고 비교 기준을 적는다(예: «전년 동기 3개월 대비 늘고 있습니다» · «최근 12개월 검색량»). 기간은 3개월 · 12개월로 쓴다.
- 업무 용어로 쓴다: 따라서(그래서 아님) · 파일럿(시험 아님) · 조회 한도 · 조회 표본 · 지점 · 자사. 데이터 · 도구 이름(필드 이름 · 커넥터 이름)은 본문에 쓰지 않는다.
- 줄표 · 수사 · 은유를 쓰지 않는다. 검색량 단위는 «건»이다.
- 검색어 · 검색 결과 화면 인용은 원문 그대로 둔다.

**답과 후속 검증 (2026-12-13 사용자 결정)**: 이 스킬은 실행을 권하지 않는다. 리포트에 **실행 과제 칸을 두지 않고**(이름을 바꿔 남기지도 않는다 · `report-contract` §8-2 `no_tasks`), 마지막 단계로 다음을 둔다. 수요 신호 카드(`idea_signal_card.md`)가 스크립트 집계값으로 쓴다.

1. **전략적 핵심 판단**: 결론 한 문장(60자 이하). 주목할 변화 하나 = 방향이 판정된 층 중 검색량이 가장 큰 층(없으면 검색량 1위 층).
2. **경영진 요약**: 현황 · 우선 검증 과제 · 핵심 리스크, 칸마다 셋까지 개조식 명사형.
3. **후속 검증 과제**: «?»로 끝나는 32자 이하 질문 칩(판단할 핵심어 `**굵게**`)마다 검증 방법 · 판단 기준(결과별로 다음에 무엇을 정하는지) · 연계 스킬과 인계 항목 · 비용. 연계 스킬은 `spot-trends`(방향이 나온 층의 추세가 이어지는지) · `find-customer-needs`(가설 검색 뒤의 핵심 불편).
숫자는 스크립트 출력에서만 가져온다. 자가검증이 길이 · 물음표 · 금지 어휘(키트 `shared/scripts/check_voice_examples.py`)를 검사한다.

## 4-Label

| 라벨 | 이 스킬에서의 적용 |
|---|---|
| `[실제 데이터]` | `volume_total`·`monthly_volume` 원본과 그로부터의 직접 계산(행 단위 전년 대비) |
| `[추정]` | 동음이의 제외(검토 규칙) · 같은 검색의 중복 판정 · 층 배정(규칙 사전) · 층 방향 · 브랜드 집중도 · 예산표 총액 · STEP 7 서술 · 표기변형 그룹 하한(최댓값)·상한(합) 볼륨과 그로부터의 비중·순위(규칙 기반 집계 — 어느 쪽이 맞는지는 응답에 없다) |
| `[가정]` | 2단 선정 기준(1,200건 · 최소 3 채움) · 동음이의 의심 50% · 미검토 프록시 50% · `--gate` 300 · 방향 임계(60%/40%) · 최소 그룹 수 3 · 마지막 달 제외 |
| `[데이터 공백]` | 죽은 시드 · 볼륨 없는 층 · 결측 월로 계산 불가 · 2단 조회 밖 그룹 · 절단된 확장의 미반환분 |

## 한계

- **월 그레인 · 1개월 이상 지연**(응답에서 읽는다). 출시 타이밍을 주 단위로 말할 수 없다
- 검색은 구매·사용이 아니라 **관심 신호**다. 수요 신호가 판매로 이어진다는 보장은 없다
- **잠재 수요는 검색에 안 보인다.** 사람들이 아직 이름을 모르는 제품은 공백이 정상이다
- B2B·고관여 전문재는 검색 의존도가 낮다 — 공백을 부정 근거로 쓰지 않는다
- 층 배정은 사전 규칙의 품질에 달려 있다. `(미분류)` 비중을 카드에 함께 적는다
- `intent_finder` 확장은 시드 인접 키워드만 가져온다. 시드에 없는 표현의 수요는 빠질 수 있다
- 브랜드 집중도는 브랜드 사전이 잡은 만큼만 정확하다. 논브랜드 비중은 시드 인접 공간 안의 값이다
- 동음이의 제외는 사람의 검토 규칙이다. 확장하지 않은 프록시는 검토되지 않은 채 남는다
