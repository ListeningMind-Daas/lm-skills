#!/usr/bin/env python3
"""하위 시장(유형) 판정 — 시드의 연관 검색어를 한정어로 나누고, 유형별 규모 · 추세를 낸다 (SKILL.md STEP 3·5·6·7).

하위 시장 = 시드 품목 안에서 소비자가 서로 견주는 **대체 제품 단위**(유형)다. 함께 검색되는 묶음(군집)이나
시드에 대한 질문 · 행위(«선크림 바르지마라» · «바르는 법»)는 하위 시장이 아니다. 판정은 품목 지식 없이 한다:

  1. 꼬리 규칙(assets/tails.json · 언어마다 하나): 시드 낱말을 지운 나머지가 행위 · 질문 · 정보원이면 «관심 주제»,
     고르기 · 가격 · 판매처면 «구매 단계»로 뺀다.
  2. 후보 낱말: 비교 · 대체 꼬리(차이 · vs · 대신)에 함께 나온 낱말 + 한정어 검색량 상위 + 시드 낱말 없는 검색어(유형 확장
     응답)의 검색량 상위 낱말. 세 경로의 합집합이다. 시드와 붙은 복합어 유형(로봇청소기)은 검색량에서, 확장으로 들어온
     검색어의 브랜드(«ahc 선스틱»)는 세 번째 경로에서 잡힌다.
  3. 분류(labels.json): 후보 낱말을 정해진 범주(유형 · 속성 · 연관 제품 · 브랜드 · 채널 · 인물 · 서비스 · 주제 · 시드 표기 · 불명)로 판정한다.
     유형인지는 숫자가 아니라 정의로 정한다 — 품목 3개 저장본 대조에서 유형과 속성을 가르는 수치 기준이 없었다.
  4. 유형별 집계: 검색량 하한~상한(계약 T5) · 논브랜드 · 시드 낱말 포함 비중 · 비교 등장 수 · 전년 동기 추세.

명령:
  budget        호출 전 예산(결정식) — 시드 확인 · 연관 검색어 · 지표 · 유형 확장 · 2단 all
  qualifiers    연관 검색어 + 지표 → 검색어 갈래(관심 주제 · 구매 단계 · 비교 · 한정어 · 시드 낱말 없음) ·
                후보 낱말 근거표(qualifiers.csv) · 분류 과제(classify_task.json)
  check-labels  분류 결과(labels.json)가 과제의 후보를 빠짐없이 정해진 범주로 판정했는지 검사한다
  types         분류 결과로 유형별 하위 시장 표 · 속성 수요 표 · 구성 표 · 2단 조회 대상을 낸다
                (--trend 를 주면 추세를 붙이고 2단 대상은 다시 고르지 않는다)
  merge-all     STEP 1 시드 all + 2단 all 응답을 키워드당 한 행으로 합친다(trend_yoy.py 입력 1개)

사용법:
  python3 submarkets.py budget --pool-limit 1000 [--types 3] [--cap 6000]
  python3 submarkets.py qualifiers --pool pool.json --metrics metrics.json --seed 선크림 --alias 썬크림 \\
      --lang kr [--rules themes.json] -o qualifiers.csv --task classify_task.json
  python3 submarkets.py check-labels --task classify_task.json --labels labels.json
  python3 submarkets.py types --pool pool.json --metrics metrics.json --labels labels.json --task classify_task.json \\
      --seed 선크림 --alias 썬크림 --lang kr --seed-all seed_all.json -o submarkets.csv
  python3 submarkets.py types ... --trend trend.csv --series all_plus_seed.json   # STEP 7 (12개월 증감 · 2단 대상 재선정 없음)
  python3 submarkets.py types ... --report-out submarket_report.md --queried-at 2026-12-11   # STEP 8 리포트 md
  python3 submarkets.py merge-all seed_all.json all.json -o all_plus_seed.json

종료 코드: 0 정상 · 1 budget 상한 초과 · 2 입력 거부(빈 시드 · 빈 연관 검색어 · 분류 누락) · 3 types 기준월 없음.
| tee 로 출력을 저장하면 종료 코드가 tee 의 것(0)이 된다 — set -o pipefail 을 먼저 켜거나 파이프 없이 리다이렉트한다.

검색량 집계(계약 T5): ① 같은 검색의 중복(시계열 · 지표 일치 — series_dedup.dedup_map)은 한 번만 센다.
② 나머지 표기변형 그룹(canonical)은 하한(그룹 최댓값) · 상한(그룹 합)을 함께 낸다 [추정 — 규칙 기반 집계].
판정 · 순위는 하한 기준이고, 상한에서 달라지면 verdict_flip · rank_flip 에 «예»를 단다.
한 검색어가 두 유형에 함께 걸리면(«선스틱 선쿠션 차이») 양쪽에 센다 — 유형 검색량은 더해서 쓰지 않는다(overlap_n).
"""
import argparse, csv, json, pathlib, re, statistics, sys, unicodedata
from collections import Counter, defaultdict

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from series_dedup import apply_rules, canon as rule_canon, collapse_identical, dedup_map, load_rules  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")   # Windows cp949 콘솔에서 «—» · «⚠» 출력이 죽지 않게
except (AttributeError, ValueError):
    pass

TAILS = HERE.parent / "assets" / "tails.json"
LABELS = ["유형", "속성", "연관 제품", "브랜드", "채널", "인물", "서비스", "주제", "시드 표기", "불명"]
ATTR_KINDS = ["대상", "고민", "기능", "성분", "용도", "크기", "가격", "원산지", "기타"]
BRANDISH = {"브랜드", "채널", "인물", "서비스"}
KINDS = ["시드", "관심 주제", "구매 단계", "비교", "한정어", "시드 낱말 없음"]
TYPE_ORDER = ["숨은 하위 시장", "하위 시장", "규모 미달", "지표 부족"]
COLUMNS = ["type_name", "submarket_type", "tokens", "n_keywords", "seed_word_share_lo",
           "volume_lo", "volume_hi", "nonbrand_volume_lo", "nonbrand_volume_hi", "nonbrand_share_lo",
           "share_of_types_lo", "cmp_n", "overlap_n", "head_keyword", "head_volume", "top_keywords",
           "missing_metrics", "dup_rows", "seedless_n", "expand_advice",
           "submarket_type_hi", "verdict_flip", "rank_in_type_lo", "rank_in_type_hi", "rank_flip",
           "trend_status", "yoy_12m", "yoy_12m_cur", "yoy_12m_prev", "yoy_12m_n", "yoy_12m_missing_n",
           "yoy_ex_last_median", "yoy_n", "yoy_gated_n", "yoy_uncomputable_n",
           "last_month_flag_n", "data_ref_month"]
KW_COLUMNS = ["keyword", "kind", "types", "attributes", "brandish", "volume_total", "volume_avg",
              "canonical", "dup_of", "is_group_rep"]
ATTR_COLUMNS = ["token", "attr_kind", "n_keywords", "volume_lo", "volume_hi", "nonbrand_volume_lo",
                "cmp_n", "top_keywords"]
MIX_COLUMNS = ["group", "n_keywords", "volume_lo", "volume_hi", "top_keywords"]
Q_COLUMNS = ["token", "source", "cmp_n", "cmp_volume_lo", "qual_n", "qual_volume_lo", "qual_volume_hi",
             "own_n", "own_volume_lo", "own_volume_hi", "head_keyword", "head_volume", "examples"]


# ── 읽기 ──────────────────────────────────────────────────────────────

def load_json(path):
    return json.load(open(path, encoding="utf-8"))


TRUNCATED = []   # (파일, 반환 수, limit) — 반환 수 = limit 이면 연관 검색어가 잘렸다(계약 T7)


def load_pool(paths):
    """intent_finder 응답(data = 키워드 문자열 배열) 또는 키워드 배열 JSON 여러 개 → 순서 보존 합집합."""
    out, seen, cost = [], set(), 0
    TRUNCATED.clear()
    for p in paths or []:
        o = load_json(p)
        d = o.get("data", o) if isinstance(o, dict) else o
        if isinstance(o, dict):
            cost += (o.get("cost_detail") or {}).get("total_cost") or 0
            lim = to_int((o.get("request_detail") or {}).get("limit"))
            if lim and len(d or []) >= lim:
                TRUNCATED.append((p, len(d), lim))
        for x in d or []:
            k = x if isinstance(x, str) else (x or {}).get("keyword")
            if k and k not in seen:
                seen.add(k); out.append(k)
    return out, cost


def truncation_note():
    for p, n, lim in TRUNCATED:
        print(f"⚠️ 절단: {p} 반환 {n:,}개 = limit {lim:,} — 검색량 순 상위만 받았다. 작은 유형 · 시드 낱말 없는 유형이 "
              "빠졌을 수 있으니 «유형 없음 · 숨은 하위 시장 없음»으로 결론 내지 않는다(판정 잠정)")


def load_metrics(paths):
    """keyword_info 응답 여러 개 → (keyword → 행, 완전 중복으로 합친 행 수). 같은 키워드는 먼저 준 파일의 행."""
    rows, merged = [], 0
    for p in paths or []:
        o = load_json(p)
        d = o.get("data", o) if isinstance(o, dict) else o
        rows += [r for r in (d or []) if isinstance(r, dict) and r.get("keyword")]
    rows, merged, _ = collapse_identical(rows)
    by = {}
    for r in rows:
        by.setdefault(r["keyword"], r)
    return by, merged


def to_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def vol(row, key="volume_total"):
    return to_int(((row or {}).get("ads_metrics") or {}).get(key))


def ref_month_of(path):
    """keyword_info all 응답의 기준월 = 행마다 monthly_volume month 최댓값 중 가장 이른 달(배열 순서 가정 없음 · 계약 v1.6)."""
    if not path:
        return ""
    o = load_json(path)
    data = o.get("data", o) if isinstance(o, dict) else o
    lasts = [max(ms) for d in data if isinstance(d, dict)
             for ms in [[m.get("month") for m in (d.get("monthly_volume") or []) if isinstance(m, dict) and m.get("month")]] if ms]
    return min(lasts) if lasts else ""                    # 계약 v1.6 — 행마다 마지막 달 중 가장 이른 달


def read_series(path):
    """keyword_info(all) 응답 → {검색어: {달: 행}} (같은 검색어가 두 번 오면 처음 것)."""
    if not path:
        return {}
    o = load_json(path)
    data = o.get("data", o) if isinstance(o, dict) else o
    out = {}
    for d in data:
        if isinstance(d, dict) and d.get("keyword") and d.get("monthly_volume"):
            out.setdefault(d["keyword"], {m["month"]: m for m in d["monthly_volume"] if isinstance(m, dict) and m.get("month")})
    return out


def months_back(end, n):
    """end로 끝나는 n개월 (오래된 달 → 최신 달)."""
    y, m = int(end[:4]), int(end[5:7])
    t = y * 12 + m - 1
    return [f"{(t - i) // 12}-{(t - i) % 12 + 1:02d}" for i in range(n - 1, -1, -1)]


def sum_months(series, months):
    """(합계, 결측 달 수) — total 키가 없는 달은 0이 아니라 결측."""
    tot = miss = 0
    for mo in months:
        r = series.get(mo)
        if r is None or r.get("total") is None:
            miss += 1
        else:
            tot += r["total"]
    return tot, miss


def read_trend(path):
    rows = {}
    if not path:
        return rows, None
    reader = csv.DictReader(open(path, encoding="utf-8-sig"))
    prev_col = next((c for c in reader.fieldnames if c.startswith("sum_") and c.endswith("_prev_year")), None)
    for r in reader:
        rows[r["keyword"]] = r
    return rows, prev_col


# ── 검색어 쪼개기 (품목과 무관 · 언어별 꼬리 규칙) ─────────────────────────

class Splitter:
    def __init__(self, seed, aliases, lang, rules, tails_path=TAILS):
        t = load_json(tails_path)
        if lang not in t:
            raise SystemExit(f"✗ 꼬리 규칙에 언어 «{lang}»이 없다 — {', '.join(k for k in t if not k.startswith('_'))} 중 하나")
        L = t[lang]
        extra = [t[x] for x in (t.get("_also") or {}).get(lang, []) if x in t]   # kr · jp 연관 검색어에 섞인 영어 검색어
        join = lambda key: "|".join(f"(?:{d[key]})" for d in [L] + extra if d.get(key))
        comp = lambda s: re.compile(s, re.I) if s else None
        self.topic, self.buy, self.cmp = comp(join("topic")), comp(join("buy")), comp(join("cmp"))
        self.stop = comp(f"^(?:{join('stop')})$") if join("stop") else None
        self.particle = comp(f"(?:{L['particle']})$") if L.get("particle") else None
        self.rules = rules or {}
        self.lang = lang
        names = [seed] + [a for a in aliases if a]
        pats = []
        for a in sorted({self.norm(x) for x in names if x and x.strip()}, key=len, reverse=True):
            core = r"\s*".join(re.escape(ch) for ch in a.replace(" ", ""))
            if re.fullmatch(r"[a-z0-9 ]+", a):     # 로마자 시드는 낱말 경계 + 복수형
                core = r"(?<![a-z0-9])" + core + r"(?:e?s)?(?![a-z0-9])"
            pats.append(core)
        self.seed_re = re.compile("|".join(pats)) if pats else None
        self.seed_norms = {self.norm(x).replace(" ", "") for x in names if x and x.strip()}

    def norm(self, k):
        s = unicodedata.normalize("NFKC", k).lower().strip()
        return re.sub(r"\s+", " ", apply_rules(s, self.rules) if self.rules else s)

    def tokens(self, text, drop_tail=True):
        out = []
        for w in text.split():
            if self.particle and len(w) > 2:
                w2 = self.particle.sub("", w)
                w = w2 or w
            if len(w) < 2 or (self.stop and self.stop.match(w)) or w.replace(" ", "") in self.seed_norms:
                continue
            if drop_tail and ((self.topic and self.topic.search(w)) or (self.buy and self.buy.search(w))):
                continue
            out.append(w)
        return out

    def split(self, k):
        """(kind, 시드 포함 여부, 나머지, 후보 낱말들, 비교 낱말들)."""
        n = self.norm(k)
        has = bool(self.seed_re and self.seed_re.search(n))
        rest = re.sub(r"\s+", " ", self.seed_re.sub(" ", n)).strip() if has else n
        is_cmp = bool(self.cmp and self.cmp.search(n))
        cmp_toks = self.tokens(self.cmp.sub(" ", rest)) if is_cmp else []
        if has and not rest:
            kind = "시드"
        elif self.topic and self.topic.search(rest):
            kind = "관심 주제"
        elif is_cmp:
            kind = "비교"
        elif self.buy and self.buy.search(rest):
            kind = "구매 단계"
        elif has:
            kind = "한정어"
        else:
            kind = "시드 낱말 없음"
        return kind, has, rest, self.tokens(self.cmp.sub(" ", rest) if is_cmp else rest), cmp_toks


# ── 검색량 집계 (계약 T5) ───────────────────────────────────────────────

class Volumes:
    def __init__(self, metrics, rules):
        self.m = metrics
        self.rules = rules
        self.dmap = dedup_map(list(metrics.values()), rules) if metrics else {}

    def rep(self, k):
        return (self.dmap.get(k) or {}).get("rep", k)

    def agg(self, keys):
        """(하한, 상한, 지표 없는 수, 같은 검색의 중복으로 뺀 수, 대표 표기 목록 — 하한 큰 순)."""
        seen_rep, groups, gsum, missing, dups = set(), {}, Counter(), 0, 0
        for k in keys:
            v = vol(self.m.get(k))
            if v is None:
                missing += 1
                continue
            r = self.rep(k)
            if r != k and r in keys or r in seen_rep:
                dups += 1
                continue
            seen_rep.add(r)
            c = rule_canon(k, self.rules)
            gsum[c] += v
            if c not in groups or v > groups[c][1]:
                groups[c] = (k, v)
        lo = sum(v for _, v in groups.values())
        reps = [k for k, _ in sorted(groups.values(), key=lambda g: -g[1])]
        return lo, sum(gsum.values()), missing, dups, reps


# ── budget ─────────────────────────────────────────────────────────────

def cmd_budget(a):
    L, K, Lt = a.pool_limit, a.types, a.type_limit
    pool = 30 + 2 * L
    per_type = 30 + 2 * Lt + Lt
    total = 10 + pool + L + K * per_type
    print(f"예산 결정식 (연관 검색어 limit {L:,} · 유형 확장 {K}개 × limit {Lt:,})")
    print(f"  STEP 1 시드 keyword_info(all)            10 × 1 = 10")
    print(f"  STEP 2 intent_finder(시드)               30 + 2 × 반환 ≤ 30 + 2 × {L:,} = {pool:,}")
    print(f"  STEP 2 keyword_info(ads_metrics) 반환 전량 1 × 반환 ≤ {L:,}   (한 호출 1,000개까지 — 넘으면 나눠 부른다)")
    if K:
        print(f"  STEP 5 유형 확장 {K}개                     {K} × (30 + 2 × {Lt:,} + 1 × {Lt:,}) ≤ {K * per_type:,}")
    else:
        print("  STEP 5 유형 확장                         0 — 시드 낱말 없이 검색되는 유형이 나오면 types 가 확장을 권한다(유형당 "
              f"≤ {per_type:,})")
    print(f"  STEP 6 2단 keyword_info(all)             10 × S")
    print(f"  총액 ≤ {total:,} + 10 × S   (반환이 limit 보다 적으면 그만큼 준다 · 반환 0건이면 intent_finder 과금 0)")
    print("  S = 2단 조회 대상 수(types 가 고른다). 단가는 배포 환경마다 다를 수 있다 — 첫 호출 cost_detail 로 확인한다.")
    if a.cap:
        room = a.cap - total
        if room < 0:
            print(f"  ✗ 상한 {a.cap:,} 초과 ({-room:,} 부족) — limit 이나 확장 유형 수를 줄이거나 상한을 조정한다")
            return 1
        print(f"  상한 {a.cap:,} 안 — 2단 조회 S ≤ {room // 10:,}개까지 가능")
    return 0


# ── qualifiers ─────────────────────────────────────────────────────────

def check_seed(seed):
    if seed is None or not seed.strip():
        print("✗ 시드가 비었다 — --seed 에 시드 키워드를 넣을 것")
        return False
    return True


def analyse(a):
    """공통: 연관 검색어 · 지표 · 쪼개기 결과."""
    rules = load_rules(a.rules) if a.rules else {}
    sp = Splitter(a.seed, a.alias or [], a.lang, rules, a.tails or TAILS)
    pool, pool_cost = load_pool(a.pool)
    metrics, merged = load_metrics(a.metrics)
    keys = list(dict.fromkeys(pool + list(metrics)))
    info = {k: sp.split(k) for k in keys}
    return sp, rules, pool, pool_cost, metrics, merged, keys, info


def cmd_qualifiers(a):
    if not check_seed(a.seed):
        return 2
    sp, rules, pool, pool_cost, metrics, merged, keys, info = analyse(a)
    if not pool:
        print("[데이터 공백] 연관 검색어가 비었다 — intent_finder 반환 0건(과금 0). 시드를 상위 표현으로 바꾼다.")
        return 2
    V = Volumes(metrics, rules)
    by_kind = defaultdict(list)
    for k in keys:
        by_kind[info[k][0]].append(k)
    if not by_kind["시드"] and not by_kind["한정어"]:
        print(f"✗ 연관 검색어에 시드 «{a.seed}»가 든 검색어가 없다 — 표기를 --alias 로 더하거나(예: 썬크림) "
              "--rules 의 변형치환을 확인한다. 판정하지 않고 멈춘다.")
        return 2

    qual, cmp_, own, free, head = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(set), {}
    for k in keys:
        kind, has, rest, toks, ctoks = info[k]
        for t in set(toks) | set(ctoks):
            own[t].add(k)
            if not has:
                free[t].add(k)   # 시드 낱말 없는 검색어(유형 확장 응답) — 여기 붙은 브랜드도 분류해야 논브랜드가 맞다
        if kind == "한정어":
            for t in set(toks):
                qual[t].add(k)
        for t in set(ctoks):
            cmp_[t].add(k)
        if (has and len(toks) == 1 and rest.replace(" ", "") == toks[0].replace(" ", "")) or \
                (not has and kind == "시드 낱말 없음" and len(toks) == 1 and sp.norm(k) == toks[0]):
            v = vol(metrics.get(k)) or 0
            if v >= (head.get(toks[0], ("", -1))[1]):
                head[toks[0]] = (k, v)

    stats = {}
    for t in set(own):
        qlo, qhi, *_ = V.agg(qual[t]) if qual[t] else (0, 0, 0, 0, [])
        clo, *_ = V.agg(cmp_[t]) if cmp_[t] else (0,)
        olo, ohi, _, _, reps = V.agg(own[t])
        stats[t] = {"token": t, "cmp_n": len(cmp_[t]), "cmp_volume_lo": clo, "qual_n": len(qual[t]),
                    "qual_volume_lo": qlo, "qual_volume_hi": qhi, "own_n": len(own[t]),
                    "own_volume_lo": olo, "own_volume_hi": ohi,
                    "head_keyword": head.get(t, ("", ""))[0], "head_volume": head.get(t, ("", ""))[1],
                    "examples": "|".join(reps[:5])}
    by_qual = {t for t, _ in sorted(((t, s["qual_volume_lo"]) for t, s in stats.items() if s["qual_n"]),
                                     key=lambda x: (-x[1], x[0]))[: a.top]}
    free_vol = {t: V.agg(ks)[0] for t, ks in free.items()}
    by_free = {t for t, v in sorted(free_vol.items(), key=lambda x: (-x[1], x[0]))[: a.top_free] if v > 0}
    by_vol = by_qual | by_free
    cmp_min = a.cmp_min
    while True:   # 후보가 너무 많으면(영어 대형 연관 검색어) 비교 최소 횟수를 올린다 — 분류 과제가 읽을 수 있는 크기로
        by_cmp = {t for t, s in stats.items() if s["cmp_n"] >= cmp_min}
        if len(by_cmp | by_vol) <= a.max_candidates or not by_cmp:
            break
        cmp_min += 1
    raised = cmp_min != a.cmp_min
    cands = []
    for t in by_cmp | by_vol:
        s = dict(stats[t])
        s["source"] = "+".join(n for n, ok in (("비교", t in by_cmp), ("검색량", t in by_qual), ("시드 밖", t in by_free)) if ok)
        cands.append(s)
    cands.sort(key=lambda s: (-max(s["qual_volume_lo"], s["own_volume_lo"]), s["token"]))
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=Q_COLUMNS); w.writeheader()
        w.writerows({c: s.get(c, "") for c in Q_COLUMNS} for s in cands)
    task = {
        "seed": a.seed, "aliases": a.alias or [], "lang": a.lang, "cmp_min": cmp_min,
        "criteria": {"cmp_min_given": a.cmp_min, "cmp_min": cmp_min, "top": a.top, "top_free": a.top_free,
                     "max_candidates": a.max_candidates, "raised": raised, "pool_n": len(pool),
                     "truncated": [f"{p} 반환 {n:,}개 = limit {lim:,}" for p, n, lim in TRUNCATED]},
        "instruction": ("후보 낱말마다 label 하나를 정한다. 품목 지식이 아니라 아래 정의로 판정하고, 근거 칸(examples · cmp_n)을 "
                        "읽는다. 같은 유형의 다른 표기(스틱 · 선스틱 · 썬스틱)는 같은 type_name 으로 묶는다. 후보가 아닌 낱말도 "
                        "examples 에서 브랜드 · 채널 · 인물 · 서비스를 보면 labels 에 더해도 된다(논브랜드 집계가 정확해진다)."),
        "labels": {
            "유형": "시드 품목 안의 대체 제품 단위 — 사서 시드 대신 또는 서로 대신 쓸 수 있는 형태 · 방식 · 구조(예: 제형 · 차단 방식 · 구동 방식 · 패널). type_name 필수",
            "속성": "같은 유형을 좁혀 보는 조건 — 누가(대상) · 무엇이 걱정(고민) · 어떤 효과(기능) · 무엇이 들었나(성분) · 어디에 쓰나(용도) · 크기 · 가격대 · 원산지. attr_kind 필수",
            "연관 제품": "시드의 한 종류가 아니라 함께 쓰거나 대신 쓰는 다른 품목 · 부속품(예: TV 의 거치대 · 리모컨, 청소기의 필터) — 하위 시장에 넣지 않는다",
            "브랜드": "제조사 · 브랜드 · 제품 라인 · 모델명",
            "채널": "판매처 · 쇼핑몰 · 가격비교 · 유통 PB",
            "인물": "모델 · 광고 인물 · 연예인 · 인플루언서",
            "서비스": "제품이 아닌 서비스 · 앱 · 콘텐츠 · 플랫폼(같은 낱말이 다른 대상을 가리키는 경우 포함)",
            "주제": "꼬리 규칙이 놓친 행위 · 질문 · 정보 검색 낱말",
            "시드 표기": "시드의 다른 이름 · 다른 언어 표기(예: 선크림의 sunscreen) — 집계에서 시드처럼 다룬다",
            "불명": "근거로 정할 수 없음 — 이유를 적는다",
        },
        "attr_kinds": ATTR_KINDS,
        "output_format": {"labels": [{"token": "후보 낱말 그대로", "label": "|".join(LABELS),
                                      "type_name": "유형일 때만 — 리포트에 쓸 유형 이름", "attr_kind": "속성일 때만",
                                      "reason": "한 줄 근거(examples · cmp_n 인용)"}]},
        "candidates": [{c: s[c] for c in ("token", "source", "cmp_n", "qual_n", "own_n", "own_volume_lo",
                                           "head_keyword", "examples")} for s in cands],
    }
    json.dump(task, open(a.task, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"연관 검색어 {len(pool):,}개 · 지표 행 {len(metrics):,}개 (완전 중복 {merged}행 합침) · 분석 검색어 {len(keys):,}개")
    if pool_cost:
        print(f"intent_finder 응답 cost_detail 합 {pool_cost:,}")
    truncation_note()
    print("검색어 갈래 (꼬리 규칙 · 품목 무관 · 검색량 하한~상한 [추정]):")
    for kd in KINDS:
        ks = by_kind.get(kd, [])
        lo, hi, *_ = V.agg(set(ks)) if ks else (0, 0)
        ex = ", ".join(V.agg(set(ks))[4][:4]) if ks else ""
        print(f"  {kd:<10}{len(ks):>7,}개  {lo:>12,} ~ {hi:,}   {ex}")
    miss = [k for k in pool if k not in metrics]
    if miss:
        print(f"[데이터 공백] 지표 미반환 {len(miss)}개 (과금은 요청 수 기준 · 검색량 0 아님): "
              + ", ".join(miss[:8]) + (" …" if len(miss) > 8 else ""))
    print(f"후보 낱말 {len(cands)}개 = 비교 꼬리 {cmp_min}회 이상 {len(by_cmp)}개 ∪ 한정어 검색량 상위 {a.top}개"
          + (f" ∪ 시드 낱말 없는 검색어(유형 확장) 검색량 상위 {len(by_free)}개" if by_free else "") + " [가정]")
    if raised:
        print(f"  ⚠️ 후보가 {a.max_candidates}개를 넘어 비교 최소 횟수를 {a.cmp_min} → {cmp_min}로 올렸다 [가정] — "
              "비교에 적게 나온 유형을 놓칠 수 있다. 리포트 헤더에 적는다")
    print("  " + " · ".join(f"{s['token']}({s['source']})" for s in cands[:20]) + (" …" if len(cands) > 20 else ""))
    print(f"→ {a.out} · {a.task}")
    print("다음: 과제 파일을 읽고 labels.json 을 쓴다(STEP 4) → check-labels 로 검사한다")
    return 0


# ── check-labels ───────────────────────────────────────────────────────

def validate_labels(task_path, labels_path):
    """(문제 목록, token → 라벨 행)."""
    task = load_json(task_path)
    lab = load_json(labels_path)
    rows = lab.get("labels") if isinstance(lab, dict) else lab
    probs, by = [], {}
    for r in rows or []:
        t = (r or {}).get("token", "").strip()
        if not t:
            probs.append("token 이 빈 행"); continue
        lb = r.get("label")
        if lb not in LABELS:
            probs.append(f"«{t}» label «{lb}» — {'·'.join(LABELS)} 중 하나")
        if lb == "유형" and not (r.get("type_name") or "").strip():
            probs.append(f"«{t}» 유형인데 type_name 이 없다")
        if lb == "속성" and r.get("attr_kind") not in ATTR_KINDS:
            probs.append(f"«{t}» 속성인데 attr_kind «{r.get('attr_kind')}» — {'·'.join(ATTR_KINDS)} 중 하나")
        if not (r.get("reason") or "").strip():
            probs.append(f"«{t}» reason 이 비었다")
        if t in by and by[t].get("label") != lb:
            probs.append(f"«{t}» 가 두 번 다른 라벨로 나온다")
        by[t] = r
    missing = [c["token"] for c in task.get("candidates", []) if c["token"] not in by]
    if missing:
        probs.append(f"후보 {len(missing)}개 미판정: " + ", ".join(missing[:10]) + (" …" if len(missing) > 10 else ""))
    return probs, by


def cmd_check_labels(a):
    probs, by = validate_labels(a.task, a.labels)
    if probs:
        print(f"✗ 분류 결과 문제 {len(probs)}건 — 고친 뒤 다시 검사한다:")
        for p in probs[:30]:
            print(f"  · {p}")
        return 2
    cnt = Counter(r["label"] for r in by.values())
    print("분류 통과 — " + " · ".join(f"{lb} {cnt[lb]}" for lb in LABELS if cnt[lb]))
    types = defaultdict(list)
    for t, r in by.items():
        if r["label"] == "유형":
            types[r["type_name"].strip()].append(t)
    for n, ts in sorted(types.items()):
        print(f"  유형 «{n}» ← {', '.join(sorted(ts))}")
    if not types:
        print("  ⚠️ 유형이 하나도 없다 — 이 시드 주변에서 견주는 제품 단위를 찾지 못했다. 시드가 이미 유형 수준인지"
              "(한 단계 위 품목으로 다시 볼지) 사용자에게 묻는다.")
    return 0


# ── types ──────────────────────────────────────────────────────────────

def cmd_types(a):
    if not check_seed(a.seed):
        return 2
    probs, labels = validate_labels(a.task, a.labels)
    if probs:
        print(f"✗ 분류 결과 문제 {len(probs)}건 — check-labels 를 먼저 통과할 것. 판정하지 않고 멈춘다.")
        for p in probs[:10]:
            print(f"  · {p}")
        return 2
    sp, rules, pool, _, metrics, merged, keys, info = analyse(a)
    if not pool:
        print("[데이터 공백] 연관 검색어가 비었다.")
        return 2
    V = Volumes(metrics, rules)
    trend, prev_col = read_trend(a.trend)
    series = read_series(a.series)
    ref_months = {m for m in (ref_month_of(a.seed_all), ref_month_of(a.series)) if m}
    ref_months |= {t["data_ref_month"] for t in trend.values() if t.get("data_ref_month")}
    ref_month = min(ref_months) if ref_months else ""   # 계약 v1.6 — 모든 입력이 가진 달

    tok_label = {sp.norm(t): r for t, r in labels.items()}
    type_toks = defaultdict(set)
    for t, r in tok_label.items():
        if r["label"] == "유형":
            type_toks[r["type_name"].strip()].add(t)
    for n in list(type_toks):            # 유형 이름 자체도 그 유형의 표기다
        nn = sp.norm(n)
        if " " not in nn and (nn not in tok_label or tok_label[nn]["label"] == "유형"):
            type_toks[n].add(nn)
    tok_type = {t: n for n, ts in type_toks.items() for t in ts}

    kw_types, kw_attrs, brandish = {}, {}, {}
    for k in keys:
        _, has, rest, toks, ctoks = info[k]
        ts = set(toks) | set(ctoks)
        kw_types[k] = sorted({tok_type[t] for t in ts if t in tok_type})
        kw_attrs[k] = sorted({t for t in ts if tok_label.get(t, {}).get("label") == "속성"})
        brandish[k] = any(tok_label.get(t, {}).get("label") in BRANDISH for t in ts)

    members = defaultdict(list)
    for k in keys:
        for n in kw_types[k]:
            members[n].append(k)

    out, picks, pick_gated = [], [], []
    nb_total = 0
    for n, ms in members.items():
        s = set(ms)
        lo, hi, missing, dups, reps = V.agg(s)
        nb = {k for k in s if not brandish[k]}
        nlo, nhi, *_ , nreps = V.agg(nb) if nb else (0, 0, 0, 0, [])
        nb_total += nlo
        slo, *_ = V.agg({k for k in s if info[k][1]}) or (0,)
        share_seed = round(slo / lo, 3) if lo else ""
        heads = [k for k in s if sp.norm(k) in type_toks[n] or
                 (info[k][1] and info[k][2].replace(" ", "") in {t.replace(" ", "") for t in type_toks[n]})]
        hk = max(heads, key=lambda k: (vol(metrics.get(k)) or 0, k)) if heads else ""
        seedless_n = sum(1 for k in s if not info[k][1])
        expand = "예" if seedless_n < a.expand_min else ""   # 시드 낱말 없이 검색되는 모습을 거의 못 봤다 → 확장해야 판정 가능

        ys, unc, gated, flags, queried = [], 0, 0, 0, 0
        for k in s:
            t = trend.get(k)
            if not t:
                continue
            queried += 1
            if t.get("last_month_flag"):
                flags += 1
            if t.get("yoy_ex_last_month", "") == "" or to_int(t.get("missing_months_in_window")):
                unc += 1; continue
            base = to_int(t.get(prev_col)) if prev_col else None
            if base is not None and base < a.yoy_gate:
                gated += 1; continue
            ys.append(float(t["yoy_ex_last_month"]))
        # 유형 추세(기본) — 최근 12개월 합 ÷ 그 전 12개월 합 − 1. 같은 검색의 중복은 대표 표기만 더한다.
        c12 = p12 = n12 = miss12 = 0
        if series and ref_month:
            cur_m = months_back(ref_month, 12)
            prev_m = months_back(months_back(ref_month, 13)[0], 12)
            for k in reps:
                if k not in series:
                    continue
                c, m1 = sum_months(series[k], cur_m)
                pv, m2 = sum_months(series[k], prev_m)
                if m1 or m2:
                    miss12 += 1; continue
                c12 += c; p12 += pv; n12 += 1
        yoy12 = round(c12 / p12 - 1, 4) if n12 and p12 > 0 and p12 >= 4 * a.yoy_gate else ""
        if series:
            tstatus = ("판정" if yoy12 != "" else "게이트 미달" if n12 else
                       "계산 불가" if miss12 else "추세 미조회")
        elif not trend or not queried:
            tstatus = "추세 미조회" if trend else ""
        elif ys:
            tstatus = "판정"
        elif gated and not unc:
            tstatus = "게이트 미달"
        elif unc and not gated:
            tstatus = "계산 불가"
        else:
            tstatus = "게이트 미달·계산 불가"

        def classify(v):
            if missing * 2 >= len(s):
                return "지표 부족"
            if v < a.size_gate:
                return "규모 미달"
            return "숨은 하위 시장" if share_seed != "" and share_seed < a.hidden_share else "하위 시장"

        typ, typ_hi = classify(nlo), classify(nhi)
        out.append({
            "type_name": n, "submarket_type": typ, "tokens": "|".join(sorted(type_toks[n])),
            "n_keywords": len(s), "seed_word_share_lo": share_seed, "volume_lo": lo, "volume_hi": hi,
            "nonbrand_volume_lo": nlo, "nonbrand_volume_hi": nhi,
            "nonbrand_share_lo": round(nlo / lo, 3) if lo else "",
            "cmp_n": sum(1 for k in s if info[k][0] == "비교" or info[k][4]),
            "overlap_n": sum(1 for k in s if len(kw_types[k]) > 1),
            "head_keyword": hk, "head_volume": vol(metrics.get(hk)) if hk else "",
            "top_keywords": "|".join(reps[:5]), "missing_metrics": missing, "dup_rows": dups,
            "seedless_n": seedless_n, "expand_advice": expand, "submarket_type_hi": typ_hi, "verdict_flip": "예" if typ != typ_hi else "",
            "trend_status": tstatus, "yoy_12m": yoy12, "yoy_12m_cur": c12 if n12 else "",
            "yoy_12m_prev": p12 if n12 else "", "yoy_12m_n": n12, "yoy_12m_missing_n": miss12,
            "yoy_ex_last_median": round(statistics.median(ys), 4) if ys else "",
            "yoy_n": len(ys), "yoy_gated_n": gated, "yoy_uncomputable_n": unc, "last_month_flag_n": flags,
            "data_ref_month": ref_month,
        })
        if typ in ("숨은 하위 시장", "하위 시장"):
            order = ([hk] if hk and not brandish.get(hk) else []) + [k for k in nreps if k != hk]
            got = 0
            for k in order:
                if got >= a.pick:
                    break
                va = vol(metrics.get(k), "volume_avg")
                if va is not None and va * 3 < a.yoy_gate:
                    pick_gated.append(k); continue
                if k not in picks:
                    picks.append(k)
                got += 1
    for r in out:
        r["share_of_types_lo"] = round(r["nonbrand_volume_lo"] / nb_total, 3) if nb_total else ""
    by_type = defaultdict(list)
    for r in out:
        by_type[r["submarket_type"]].append(r)
    for rs in by_type.values():
        for key, col in (("nonbrand_volume_lo", "rank_in_type_lo"), ("nonbrand_volume_hi", "rank_in_type_hi")):
            for i, r in enumerate(sorted(rs, key=lambda r: (-r[key], r["type_name"])), 1):
                r[col] = i
        for r in rs:
            r["rank_flip"] = "예" if r["rank_in_type_lo"] != r["rank_in_type_hi"] else ""
    out.sort(key=lambda r: (TYPE_ORDER.index(r["submarket_type"]), r["rank_in_type_lo"]))

    # 속성 수요 · 구성
    attrs = defaultdict(set)
    for k in keys:
        for t in kw_attrs[k]:
            attrs[t].add(k)
    arows = []
    for t, s in attrs.items():
        lo, hi, _, _, reps = V.agg(s)
        nlo = V.agg({k for k in s if not brandish[k]})[0] if any(not brandish[k] for k in s) else 0
        arows.append({"token": t, "attr_kind": tok_label[t].get("attr_kind", ""), "n_keywords": len(s),
                      "volume_lo": lo, "volume_hi": hi, "nonbrand_volume_lo": nlo,
                      "cmp_n": sum(1 for k in s if info[k][0] == "비교" or info[k][4]),
                      "top_keywords": "|".join(reps[:5])})
    arows.sort(key=lambda r: (-r["nonbrand_volume_lo"], r["token"]))
    groups = defaultdict(set)
    for k in keys:
        kind = info[k][0]
        if kw_types[k]:
            g = "유형 있음"
        elif kind in ("관심 주제", "구매 단계", "시드"):
            g = kind
        elif brandish[k]:
            g = "브랜드 · 채널 · 인물 · 서비스"
        elif kw_attrs[k]:
            g = "속성만"
        elif kind == "시드 낱말 없음":
            g = "시드 낱말 없음 · 미분류"
        else:
            g = "한정어 · 미분류"
        groups[g].add(k)
    mrows = []
    for g in ["시드", "유형 있음", "속성만", "브랜드 · 채널 · 인물 · 서비스", "관심 주제", "구매 단계",
              "한정어 · 미분류", "시드 낱말 없음 · 미분류"]:
        if groups.get(g):
            lo, hi, _, _, reps = V.agg(groups[g])
            mrows.append({"group": g, "n_keywords": len(groups[g]), "volume_lo": lo, "volume_hi": hi,
                          "top_keywords": "|".join(reps[:5])})
    kw_rows = []
    rep_set = set()
    for n in members:
        rep_set |= set(V.agg(set(members[n]))[4])
    for k in keys:
        m = metrics.get(k)
        kw_rows.append({"keyword": k, "kind": info[k][0], "types": "|".join(kw_types[k]),
                        "attributes": "|".join(kw_attrs[k]), "brandish": "예" if brandish[k] else "",
                        "volume_total": vol(m) if m else "", "volume_avg": vol(m, "volume_avg") if m else "",
                        "canonical": rule_canon(k, rules), "dup_of": "" if V.rep(k) == k else V.rep(k),
                        "is_group_rep": "1" if k in rep_set else ""})

    def write(path, cols, rows):
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    write(a.out, COLUMNS, out)
    write(a.keywords_out, KW_COLUMNS, kw_rows)
    write(a.attributes_out, ATTR_COLUMNS, arows)
    write(a.mix_out, MIX_COLUMNS, mrows)
    stage7 = bool(a.trend or a.series)
    if not stage7:
        json.dump(picks, open(a.pick_out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)

    print(f"유형 {len(out)}개 · 속성 낱말 {len(arows)}개 · 분석 검색어 {len(keys):,}개")
    truncation_note()
    print(f"데이터 기준월 {ref_month}" if ref_month else
          "⚠️ 데이터 기준월 없음 — --seed-all 에 STEP 1 의 시드 all 응답을 넘길 것. 헤더를 비워 둔 채 리포트를 쓰지 않는다.")
    print(f"[가정] size_gate {a.size_gate:,} · hidden_share {a.hidden_share} · expand_min {a.expand_min} · "
          f"yoy_gate {a.yoy_gate:,}")
    bshare = sum(1 for k in keys if brandish[k]) / len(keys) if keys else 0
    if bshare >= 0.5:
        print(f"⚠️ 브랜드 시드 의심: 검색어 {bshare:.0%}가 브랜드 · 채널 · 인물 · 서비스 낱말을 담는다 — 결과는 하위 시장 "
              "지도가 아니라 그 브랜드의 제품 라인 지도일 수 있다. 품목 대표어 시드로 다시 볼지 사용자에게 묻는다.")
    print("구성 (검색량 하한~상한 [추정]):")
    for r in mrows:
        print(f"  {r['group']:<22}{r['n_keywords']:>7,}개  {r['volume_lo']:>12,} ~ {r['volume_hi']:,}")
    cnt = Counter(r["submarket_type"] for r in out)
    print("유형 판정: " + " · ".join(f"{t} {cnt[t]}" for t in TYPE_ORDER if cnt[t]))
    for r in out:
        yoy = (f"12개월 {r['yoy_12m']:+.0%}" if r["yoy_12m"] != ""
               else f"3개월 중앙값 {r['yoy_ex_last_median']:+.0%}" if r["yoy_ex_last_median"] != ""
               else (r["trend_status"] or "추세 미조회"))
        ss = f"{r['seed_word_share_lo']:.0%}" if r["seed_word_share_lo"] != "" else "-"
        print(f"  «{r['type_name']}» {r['submarket_type']} · 논브랜드 {r['nonbrand_volume_lo']:,} ~ "
              f"{r['nonbrand_volume_hi']:,} · 시드 낱말 포함 {ss} · 비교 {r['cmp_n']} · {yoy}")
    ex = [r for r in out if r["expand_advice"]]
    if ex:
        per = 30 + 3 * a.type_limit
        print(f"확장 조회 권고 {len(ex)}개 — 시드 낱말 없는 검색어가 {a.expand_min}개 미만이라 그 유형을 시드 낱말 없이 찾는 수요를 "
              "거의 못 봤다. 이 유형들의 검색량 · «숨은» 판정은 확장 전 값이다(작게 잡힌다) [데이터 공백].")
        print(f"  유형 이름으로 intent_finder(limit {a.type_limit}) + ads_metrics 를 부르면 유형당 ≤ {per:,} 크레딧 — "
              "비교 등장이 많은 유형부터 사용자에게 고르게 한다: "
              + ", ".join(f"{r['type_name']}(비교 {r['cmp_n']})" for r in sorted(ex, key=lambda r: (-r["cmp_n"], r["type_name"]))))
        print("  동의 후 응답을 --pool · --metrics 에 더해 STEP 3 부터 다시 돌린다")
    vf = [r for r in out if r["verdict_flip"]]
    rf = [r for r in out if r["rank_flip"]]
    for r in vf:
        print(f"⚠️ 판정 뒤집힘 «{r['type_name']}» {r['submarket_type']} → 상한 기준 {r['submarket_type_hi']}")
    if rf:
        print("⚠️ 순위 뒤집힘: " + ", ".join(f"«{r['type_name']}» {r['rank_in_type_lo']}→{r['rank_in_type_hi']}위" for r in rf))
    if not vf and not rf:
        print("판정·순위 뒤집힘 없음 — 하한·상한 어느 쪽이든 같은 결론 [추정]")
    ov = sum(1 for k in keys if len(kw_types[k]) > 1)
    if ov:
        print(f"두 유형에 함께 걸린 검색어 {ov}개 — 유형 검색량은 더해서 쓰지 않는다(overlap_n)")
    if stage7:
        print("추세 반영 완료 — 2단 대상은 다시 고르지 않는다(stage2 파일 유지 · 추가 크레딧 없음)")
    else:
        if pick_gated:
            print(f"2단 대상에서 뺀 키워드 {len(pick_gated)}개 — 최신 3개월 합(volume_avg × 3) < yoy_gate "
                  f"{a.yoy_gate:,} [가정]: " + ", ".join(pick_gated[:5]) + (" …" if len(pick_gated) > 5 else ""))
        print(f"2단 조회(all) 대상 {len(picks)}개 → 10 × {len(picks)} = {10 * len(picks):,} 크레딧")
    print(f"→ {a.out} · {a.keywords_out} · {a.attributes_out} · {a.mix_out}" + ("" if stage7 else f" · {a.pick_out}"))
    if a.report_out:
        task = load_json(a.task)
        miss = [k for k in pool if k not in metrics]
        text = report_md(a, out, arows, mrows, ref_month, task, miss, bshare, ov, stage7, len(picks))
        pathlib.Path(a.report_out).write_text(text, encoding="utf-8")
        print(f"→ {a.report_out} (리포트 · 결론과 실행 과제 · 후속 검증 과제 포함)")
    return 0 if ref_month else 3


# ── 리포트 (md) ─────────────────────────────────────────────────────────
# 문체 · 어휘는 references/consulting-voice.md(컨설팅 리포트 정본 사본)를 따른다. 숫자는 이 스크립트의 산출값만 쓴다.

def _vis(s):
    return s.replace("**", "")


def fit(limit, *cands):
    """길이 제한(굵게 표시 제외) 안에 드는 첫 후보. 다 넘으면 마지막(이름 없는 일반형)을 쓴다."""
    for c in cands:
        if c and len(_vis(c)) <= limit:
            return c
    return cands[-1]


def pct(v, signed=False):
    return "" if v in ("", None) else (f"{float(v):+.1%}" if signed else f"{float(v):.0%}")


def month_lag(ref, day):
    if not ref or len(day or "") < 7:
        return None
    return (int(day[:4]) * 12 + int(day[5:7])) - (int(ref[:4]) * 12 + int(ref[5:7]))


def trend_cell(r):
    if r["yoy_12m"] != "":
        note = " · 방향 참고" if int(r["yoy_12m_n"] or 0) <= 2 else ""
        return f"{pct(r['yoy_12m'], True)} (검색어 {r['yoy_12m_n']}개{note})"
    if r["yoy_ex_last_median"] != "":
        return f"3개월 보조 {pct(r['yoy_ex_last_median'], True)} (유형 추세 아님)"
    return r["trend_status"] or "추세 미조회"


def report_md(a, out, arows, mrows, ref_month, task, miss, bshare, ov, stage7, n_picks):
    crit = task.get("criteria") or {}
    lag = month_lag(ref_month, a.queried_at)
    passing = [r for r in out if r["submarket_type"] in ("숨은 하위 시장", "하위 시장")]
    hidden = [r for r in passing if r["submarket_type"] == "숨은 하위 시장"]
    filtered = [r for r in out if r not in passing]
    flips = [r for r in out if r["verdict_flip"] or r["rank_flip"]]
    expand = [r for r in out if r["expand_advice"]]
    trunc = crit.get("truncated") or [f"{p} 반환 {n:,}개 = limit {lim:,}" for p, n, lim in TRUNCATED]
    aliases = ", ".join(a.alias or []) or "없음"
    L = [f"# 숨은 하위 시장 발견 · {a.seed}", "",
         f"- 시드: {a.seed} · 다른 표기: {aliases} · 분석 시장: {a.lang}",
         f"- 데이터 기준월: **{ref_month or '미확인'}** · 조회일: **{a.queried_at or '미기재'}** · "
         f"지연: **{f'{lag}개월' if lag is not None else '미계산'}** (기준월은 응답에서 읽습니다)",
         f"- 연관 검색어: {crit.get('pool_n', '미기재')}개 · 조회 한도 도달: "
         + ("있음, 표본 밖 유형은 미확인 (" + " · ".join(trunc) + ")" if trunc else "없음"),
         f"- 후보 기준 [가정]: 비교 최소 {crit.get('cmp_min', task.get('cmp_min', '미기재'))}회"
         + (f"(자동 상향 {crit.get('cmp_min_given')}→{crit.get('cmp_min')}, 비교에 적게 나온 유형 누락 가능)" if crit.get("raised") else "")
         + f" · 한정어 검색량 상위 {crit.get('top', '미기재')}개 · 시드 낱말 없는 검색어 상위 {crit.get('top_free', '미기재')}개",
         f"- 판정 기준 [가정]: 규모 {a.size_gate:,}건(논브랜드 12개월 합 하한) · 숨은 하위 시장 = 시드 낱말 포함 비중 "
         f"{a.hidden_share:.0%} 미만 · 확장 권고 = 시드 낱말 없는 검색어 {a.expand_min}개 미만 · 추세 기준 {a.yoy_gate:,}건",
         f"- 분류: {a.classified_by or '미기재'} · 유형 이름은 분석가 해석입니다 [추정]",
         f"- 이번 분석 소진: {f'{a.credits:,}크레딧(응답 비용 합)' if a.credits is not None else '미기재'}"
         + ("" if stage7 else f" · 2단 조회 예정 {n_picks}개 = {10 * n_picks:,}크레딧"), ""]
    if bshare >= 0.5:
        L += [f"> 브랜드 시드 의심: 검색어 {bshare:.0%}에 브랜드 · 채널 · 인물 · 서비스 낱말이 들어 있습니다. "
              "이 결과는 하위 시장 지도가 아니라 브랜드 제품 라인 지도일 수 있으므로, 품목 대표어로 다시 보기를 권합니다.", ""]
    L += ["> 검색량 단위는 건(사람 수 아님)입니다. 하위 시장 규모는 검색량 기준 근사이며 판매 규모가 아닙니다.", "",
          "## 하위 시장 표", "",
          "| 유형 [추정] | 근거 표기 | 판정 | 논브랜드 검색량 [추정 · 하한 ~ 상한] | 시드 낱말 포함 비중 | 비교 등장 | "
          "12개월 증감 | 확장 여부 | 대표 검색어 |",
          "|---|---|---|---:|---:|---:|---|---|---|"]
    for r in passing:
        L.append(f"| {r['type_name']} | {r['tokens'].replace('|', ' · ')} | {r['submarket_type']} | "
                 f"하한 {r['nonbrand_volume_lo']:,} ~ 상한 {r['nonbrand_volume_hi']:,} | {pct(r['seed_word_share_lo']) or '-'} | "
                 f"{r['cmp_n']} | {trend_cell(r)} | {'확장 전 값' if r['expand_advice'] else '확장 반영'} | {r['head_keyword'] or '-'} |")
    if not passing:
        L.append("| 없음 | - | - | - | - | - | - | - | - |")
    L += ["", f"두 유형에 함께 걸린 검색어 {ov}개는 양쪽에 셌습니다. 유형 검색량은 서로 더하지 않습니다." if ov else
          "두 유형에 함께 걸린 검색어는 없습니다.", "",
          "## 속성 수요 표", "", "하위 시장과 섞지 않는 조건 낱말입니다.", "",
          "| 속성 | 종류 | 검색어 수 | 검색량 [추정 · 하한 ~ 상한] | 논브랜드 하한 | 상위 검색어 |", "|---|---|---:|---:|---:|---|"]
    for r in arows[:15]:
        L.append(f"| {r['token']} | {r['attr_kind']} | {r['n_keywords']} | 하한 {r['volume_lo']:,} ~ 상한 {r['volume_hi']:,} | "
                 f"{r['nonbrand_volume_lo']:,} | {r['top_keywords'].replace('|', ' · ')} |")
    if not arows:
        L.append("| 없음 | - | - | - | - | - |")
    elif len(arows) > 15:
        L.append(f"\n상위 15개만 실었습니다. 전체 {len(arows)}개는 attributes CSV에 있습니다.")
    L += ["", "## 구성 표", "", "관심 주제 · 구매 단계는 같은 시장의 질문 · 고르기 단계이며 하위 시장이 아닙니다.", "",
          "| 묶음 | 검색어 수 | 검색량 [추정 · 하한 ~ 상한] | 상위 검색어 |", "|---|---:|---:|---|"]
    for r in mrows:
        L.append(f"| {r['group']} | {r['n_keywords']:,} | 하한 {r['volume_lo']:,} ~ 상한 {r['volume_hi']:,} | "
                 f"{r['top_keywords'].replace('|', ' · ')} |")
    L += ["", f"- 지표 미반환 검색어: {len(miss)}개 [데이터 공백] (검색량 0이 아니라 미반환입니다)", "",
          "## 판정 · 순위 뒤집힘", ""]
    L += [f"- {r['type_name']}: " + " · ".join(x for x in (
        f"판정 {r['submarket_type']} → 상한 기준 {r['submarket_type_hi']}" if r["verdict_flip"] else "",
        f"순위 {r['rank_in_type_lo']}→{r['rank_in_type_hi']}위" if r["rank_flip"] else "") if x) for r in flips] or ["- 없음"]
    L += ["", "## 걸러진 유형", ""]
    L += [f"- {r['type_name']}: {r['submarket_type']} · 논브랜드 하한 {r['nonbrand_volume_lo']:,}건"
          + (f" · 지표 미반환 {r['missing_metrics']}개" if r["submarket_type"] == "지표 부족" else "") for r in filtered] or ["- 없음"]
    L += ["", "## 라벨", "",
          "- `[실제 데이터]` 연관 검색어 · 검색량 · 월별 검색량과 그 직접 집계(검색어 수 · 비교 등장 · 12개월 증감)",
          "- `[추정]` 꼬리 규칙 갈래 · 유형 · 속성 · 브랜드 분류와 유형 이름 · 표기변형 하한 ~ 상한",
          "- `[가정]` 판정 기준 · 후보 기준 · 하한 기준 판정 · 조회 한도 선택",
          "- `[데이터 공백]` 지표 미반환 · 계산 불가 추세 · 2단 조회를 하지 않은 유형 · 확장 전 값", ""]
    L += answer_step(a, out, passing, hidden, flips, expand, trunc)
    return "\n".join(L) + "\n"


def answer_step(a, out, passing, hidden, flips, expand, trunc):
    """결론과 실행 과제 · 후속 검증 과제 (consulting-voice.md §3). 숫자는 out 행에서만 가져온다."""
    pool = hidden or passing
    focus = max(pool, key=lambda r: (float(r["yoy_12m"]) if r["yoy_12m"] != "" else -9, r["nonbrand_volume_lo"])) if pool else None
    second = next((r for r in passing if focus and r["type_name"] != focus["type_name"]), None)
    L = ["## 결론과 실행 과제", ""]
    if focus:
        n, typ = focus["type_name"], focus["submarket_type"]
        L += [f"**주목할 변화**: «{n}» {typ} · 논브랜드 검색량 하한 {focus['nonbrand_volume_lo']:,}건"
              + (f" · 12개월 {pct(focus['yoy_12m'], True)}" if focus["yoy_12m"] != "" else "")
              + (f" · 시드 낱말 포함 비중 {pct(focus['seed_word_share_lo'])}" if focus["seed_word_share_lo"] != "" else ""), ""]
        thesis = fit(60, f"«{n}» {typ}을 겨냥한 전용 검색 대응을 파일럿합니다.",
                     f"1위 {typ}을 겨냥한 전용 검색 대응을 파일럿합니다.")
    else:
        thesis = "판정을 통과한 하위 시장이 없어 시드 재설정부터 검토합니다."
    tag = "가설 기반 파일럿 · 사내 지표 검증" if focus else "시드 재설정 검토"
    L += ["### 전략적 핵심 판단", "", thesis, "", f"꼬리표: {tag}", "", "### 경영진 요약", ""]
    now = []
    if focus:
        now.append(f"«{focus['type_name']}» {focus['submarket_type']} · 논브랜드 하한 {focus['nonbrand_volume_lo']:,}건")
    now.append(f"유형 {len(out)}개 중 숨은 하위 시장 {len(hidden)}개 · 하위 시장 {len(passing) - len(hidden)}개")
    if focus and focus["yoy_12m"] != "":
        now.append(f"«{focus['type_name']}» 12개월 검색량 {pct(focus['yoy_12m'], True)} (그 전 12개월 대비)")
    elif focus and focus["seed_word_share_lo"] != "":
        now.append(f"«{focus['type_name']}» 시드 낱말 포함 비중 {pct(focus['seed_word_share_lo'])}")
    tasks = []
    if focus:
        n, hk = focus["type_name"], focus["head_keyword"] or focus["top_keywords"].split("|")[0]
        k = len([x for x in focus["top_keywords"].split("|") if x])
        tasks.append(("A1", fit(30, f"«{n}» 전용 검색 대응 파일럿", "1위 하위 시장 전용 검색 대응 파일럿"),
                      f"대표 검색어 «{hk}» 포함 상위 검색어 {k}개" if hk else f"«{n}» 상위 검색어 {k}개",
                      "유형 검색어 유입 · 노출 점유율",
                      "유입 대비 전환이 품목 평균 이상인 경우 단계적 확대",
                      "유입 대비 전환이 품목 평균 미만인 경우 현행으로 원복"))
    if second:
        n2 = second["type_name"]
        tasks.append(("A2", fit(30, f"«{n2}» 상품 구성 점검 파일럿", "2위 하위 시장 상품 구성 점검 파일럿"),
                      f"«{n2}» 논브랜드 상위 검색어",
                      "유형 검색량 12개월 증감 · 자사 해당 유형 판매",
                      "점검 후 자사 해당 유형 판매가 전년 동기보다 늘어난 경우 단계적 확대",
                      "점검 후 자사 해당 유형 판매가 늘지 않은 경우 현행으로 원복"))
    prio = [f"{t[0]} {t[1]}" for t in tasks] or ["실행 과제 없음 · 후속 검증 과제 우선"]
    risk = []
    if expand:
        risk.append(f"확장 전 값 유형 {len(expand)}개, 검색량 과소 추정 가능")
    if trunc:
        risk.append("조회 한도 도달, 표본 밖 유형 미확인")
    if flips:
        risk.append(f"상한 기준 판정 · 순위 뒤집힘 {len(flips)}개 유형")
    risk.append("검색 관심 지표 기준, 판매 · 전환 미반영")
    L += ["**현황**", ""] + [f"- {x}" for x in now[:3]] + ["", "**우선 실행 과제**", ""] + [f"- {x}" for x in prio[:3]]
    L += ["", "**핵심 리스크**", ""] + [f"- {x}" for x in risk[:3]] + [""]
    if tasks:
        L += ["### 실행 과제", "",
              "| ID | 실행 과제 | 적용 대상 (Scope) | 측정 지표 (KPI) | 확대 조건 (Scale) | 중단 조건 (Stop) |",
              "|---|---|---|---|---|---|"] + [f"| {' | '.join(t)} |" for t in tasks] + [""]
    qs = []
    if focus:
        n = focus["type_name"]
        qs.append((fit(32, f"«{n}» 안 **떠오르는 고객층**이 있습니까?", "하위 시장 안 **떠오르는 고객층**이 있습니까?"),
                   "유형 대표 검색어로 고객층 · 세그먼트 후보별 12개월 증감 비교",
                   "떠오르는 고객층이 있는 경우 A1 적용 대상을 그 고객층으로 재설정 · 없는 경우 A1 유지",
                   "spot-segment-risers", "유형 이름 · 대표 검색어 · 상위 검색어", "크레딧 소요 (연계 스킬 견적 기준)"))
        qs.append((fit(32, f"«{n}» 안 **브랜드 검색 점유**는 어떻습니까?", "하위 시장 안 **브랜드 검색 점유**는 어떻습니까?"),
                   "유형 대표 검색어와 브랜드 낱말로 브랜드별 검색 점유 산출",
                   "선두 브랜드 점유가 과반인 경우 A1 중단 조건 재설정 · 분산된 경우 A1 단계적 확대 근거",
                   "track-search-share", "유형 이름 · 대표 검색어 · 분류의 브랜드 낱말", "크레딧 소요 (연계 스킬 견적 기준)"))
    if expand:
        qs.append(("확장 조회 뒤에도 **숨은 하위 시장**입니까?",
                   "유형 이름으로 연관 검색어 · 검색량 재조회 후 분류부터 다시 집계",
                   "판정이 유지되는 경우 A1 다음 파일럿 후보에 추가 · 하위 시장으로 바뀌는 경우 숨은 하위 시장 목록에서 제외 · A1 유지",
                   "discover-sub-markets (STEP 5 유형 확장)", "확장 권고 유형 이름",
                   f"크레딧 소요 · 유형당 {30 + 3 * a.type_limit:,}크레딧 이하"))
    if focus and focus["yoy_12m"] == "":
        qs.append(("유형 검색량이 **12개월 기준으로 증가**합니까?",
                   "유형 대표 검색어 월별 검색량 조회 후 최근 12개월과 그 전 12개월 비교",
                   "증가하는 경우 A1 단계적 확대 · 감소하는 경우 A1 현행으로 원복",
                   "discover-sub-markets (STEP 6 2단 조회)", "2단 조회 대상 검색어", "크레딧 소요 · 검색어당 10크레딧"))
    if not focus:
        qs.append(("한 단계 위 품목에서 **유형이 판정**됩니까?",
                   "상위 품목 대표어로 연관 검색어 재조회 후 분류",
                   "유형이 나오는 경우 하위 시장 표부터 다시 작성 · 없는 경우 품목 단위 분석으로 전환",
                   "discover-sub-markets", "상위 품목 대표어 후보", "크레딧 소요 (예산 결정식 기준)"))
    L += ["### 후속 검증 과제", ""]
    for i, (q, how, br, sk, pas, cost) in enumerate(qs[:4], 1):
        L += [f"{i}. {q}", f"   - 검증 방법: {how}", f"   - 판단 기준: {br}",
              f"   - 연계 스킬: {sk} · 인계 항목: {pas}", f"   - 비용: {cost}"]
    L += ["", "본 결론은 검색 관심 지표에 근거한 가설이며, 판매 · 전환 · 사내 데이터는 포함하지 않았습니다.", ""]
    return L


# ── merge-all ──────────────────────────────────────────────────────────

def cmd_merge_all(a):
    """시드 all + 2단 all → 키워드당 한 행. 먼저 준 파일의 행이 남는다(같은 기준월 응답이면 값이 같다)."""
    rows, seen, dup, differ, months = [], {}, 0, [], {}
    for path in a.inputs:
        o = load_json(path)
        data = o.get("data", o) if isinstance(o, dict) else o
        months[path] = ref_month_of(path)                 # 계약 v1.6 — 행마다 마지막 달 중 가장 이른 달
        for d in data:
            if not isinstance(d, dict) or not d.get("keyword"):
                continue
            k = d["keyword"]
            if k in seen:
                dup += 1
                if (seen[k].get("monthly_volume") or []) != (d.get("monthly_volume") or []):
                    differ.append(k)
                continue
            seen[k] = d; rows.append(d)
    note = (" + ".join(a.inputs) + " 병합 · 같은 키워드는 먼저 준 파일의 행 1개만 (submarkets.py merge-all)")
    json.dump({"data": rows, "_note": note}, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(a.inputs)}개 파일 → {len(rows)}행 (같은 키워드 중복 {dup}행 제외)")
    refs = {m for m in months.values() if m}
    for p, m in months.items():
        print(f"  {p}: 기준월 {m or '(monthly_volume 없음)'}")
    if len(refs) > 1:
        print(f"⚠️ 파일마다 기준월이 다르다({', '.join(sorted(refs))}) — 같은 조회 시점의 응답끼리만 합친다. "
              "trend_yoy.py 는 모든 행이 가진 달(가장 이른 마지막 달)을 기준월로 잡는다")
    if differ:
        print(f"⚠️ 같은 키워드인데 monthly_volume 이 다른 행 {len(differ)}개: " + ", ".join(differ[:5])
              + " — 먼저 준 파일 값을 남겼다")
    print(f"→ {a.out}  (다음: trend_yoy.py {a.out} -o trend.csv)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("budget")
    b.add_argument("--pool-limit", type=int, required=True, help="시드 intent_finder limit — 반환 키워드 수 상한")
    b.add_argument("--types", type=int, default=0, help="확장 조회할 유형 수(시드 낱말 없이 검색되는 유형)")
    b.add_argument("--type-limit", type=int, default=100, help="유형 확장 intent_finder limit")
    b.add_argument("--cap", type=int, help="이번 분석 예산 상한 — 넘으면 종료 코드 1")

    def common(p):
        p.add_argument("--pool", nargs="+", required=True, help="intent_finder 응답(시드 · 유형 확장) — 키워드 배열")
        p.add_argument("--metrics", nargs="+", required=True, help="keyword_info(ads_metrics) 응답들")
        p.add_argument("--seed", required=True)
        p.add_argument("--alias", action="append", help="시드의 다른 표기(썬크림 · 자외선 차단제) — 여러 번 줄 수 있다")
        p.add_argument("--lang", required=True, choices=["kr", "us", "jp"], help="꼬리 규칙 언어 = gl")
        p.add_argument("--rules", help="변형치환 규칙 — themes.json(rules.변형치환) · 치환 사전 파일 · 인라인 JSON")
        p.add_argument("--tails", help="꼬리 규칙 파일(기본 assets/tails.json)")
    q = sub.add_parser("qualifiers"); common(q)
    q.add_argument("--cmp-min", type=int, default=1, help="비교 꼬리 등장 최소 횟수 [가정]")
    q.add_argument("--top", type=int, default=40, help="한정어 검색량 상위 몇 개를 후보로 [가정]")
    q.add_argument("--top-free", type=int, default=40,
                   help="시드 낱말 없는 검색어(유형 확장 응답)에서 검색량 상위 몇 개를 후보로 [가정]")
    q.add_argument("--max-candidates", type=int, default=200,
                   help="후보 낱말 상한 — 넘으면 비교 최소 횟수를 자동으로 올린다 [가정]")
    q.add_argument("-o", "--out", default="qualifiers.csv")
    q.add_argument("--task", default="classify_task.json")
    c = sub.add_parser("check-labels")
    c.add_argument("--task", required=True); c.add_argument("--labels", required=True)
    t = sub.add_parser("types"); common(t)
    t.add_argument("--task", required=True); t.add_argument("--labels", required=True)
    t.add_argument("--seed-all", help="STEP 1 시드 keyword_info(all) 응답 — 데이터 기준월 원천")
    t.add_argument("--trend", help="trend_yoy.py 산출 CSV (STEP 7). 주면 2단 대상을 다시 쓰지 않는다")
    t.add_argument("--size-gate", type=int, default=10000, help="유형 논브랜드 검색량 최소(12개월 합) [가정]")
    t.add_argument("--hidden-share", type=float, default=0.5,
                   help="시드 낱말 포함 비중이 이보다 작으면 «숨은 하위 시장» [가정]")
    t.add_argument("--expand-min", type=int, default=20, help="유형 검색어 중 시드 낱말 없는 것이 이보다 적으면 확장 권고 [가정]")
    t.add_argument("--type-limit", type=int, default=100, help="확장 권고 금액 계산용 intent_finder limit")
    t.add_argument("--series", help="STEP 6 keyword_info(all) 병합 응답(all_plus_seed.json) — 유형 추세(12개월 합 대비) 원천. "
                   "주면 2단 대상을 다시 쓰지 않는다")
    t.add_argument("--yoy-gate", type=int, default=3000,
                   help="기저 0 폭발 차단 — 검색어의 전년 동기 3개월 검색량 최소 · 유형 12개월 추세는 전 12개월 합이 이 값 × 4 이상일 때만 [가정]")
    t.add_argument("--pick", type=int, default=3, help="유형당 2단 조회 키워드 수")
    t.add_argument("-o", "--out", default="submarkets.csv")
    t.add_argument("--keywords-out", default="submarket_keywords.csv")
    t.add_argument("--attributes-out", default="attributes.csv")
    t.add_argument("--mix-out", default="mix.csv")
    t.add_argument("--pick-out", default="stage2_keywords.json")
    t.add_argument("--report-out", help="리포트 md 경로(STEP 8) — 헤더 · 표 · 결론과 실행 과제 · 후속 검증 과제")
    t.add_argument("--queried-at", default="", help="조회일 YYYY-MM-DD (리포트 헤더의 지연 계산)")
    t.add_argument("--classified-by", default="", help="STEP 4 분류를 한 주체(하위 에이전트 · 본 에이전트) — 리포트 헤더")
    t.add_argument("--credits", type=int, help="이번 분석 소진 크레딧(응답 cost_detail 합) — 리포트 헤더")
    m = sub.add_parser("merge-all")
    m.add_argument("inputs", nargs="+", help="keyword_info(all) 응답들 — 보통 seed_all.json all.json")
    m.add_argument("-o", "--out", default="all_plus_seed.json")
    a = ap.parse_args()
    return {"budget": cmd_budget, "qualifiers": cmd_qualifiers, "check-labels": cmd_check_labels,
            "types": cmd_types, "merge-all": cmd_merge_all}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
