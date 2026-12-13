#!/usr/bin/env python3
"""STEP 7 · rank_brands.py 의 저장 결과 + 호출 원장 + 해석(analysis.json) → report.json (컨설팅 한 장 · 이 스킬 고유).

  python3 scripts/build_report.py brief       out/rank_summary_running-shoes-kr.json --ledger ledger.jsonl
  python3 scripts/build_report.py review-task out/rank_summary_running-shoes-kr.json --ledger ledger.jsonl --analysis analysis.json
  python3 scripts/build_report.py review      out/rank_summary_running-shoes-kr.json --analysis analysis.json --verdict PASS --by "검토자"
  python3 scripts/build_report.py assemble    out/rank_summary_running-shoes-kr.json --ledger ledger.jsonl --analysis analysis.json -o report.json
  python3 scripts/render_report.py report.json -o report.html

누가 무엇을 하나 (분석 계층 규칙 — 한 단계 아래가 주인공이다):
- 이 스크립트: 숫자(사실 목록) · 그림 · 표 · **품목과 다르게 움직이는 브랜드 후보**까지 만든다. 문장을 지어내지 않는다.
- 해석 단계(에이전트): `brief` 가 낸 입력만 읽고 `analysis.json` 에 답 · 메시지 · 의미 · 할 일을 쓴다. 숫자는 사실 ID 로만.
- 쓰지 않은 검토자: `review-task` 가 낸 과제로 PASS · REVISE 를 판정하고 `review` 로 기록한다(해석 파일 지문에 묶인다).
- `assemble`: 공통 검사(analysis_gate.check_common)와 이 스킬 고유 검사를 통과해야 조립한다. 검토 PASS 가 없으면 한 장에 초안 표시가 찍힌다.

품목(분야)을 입력했으므로 핵심 그림과 메시지의 주인공은 브랜드다 — 품목 합계는 숫자 칩(맥락)으로만 둔다.
자사 브랜드(`--own` 또는 `--context` 의 brands.ours)를 주면 자사의 순위 · 증감 · 가장 가까운 경쟁 브랜드와의 차이가 사실과 후보로 나온다.
주지 않으면 자사 관점은 생략하고 한 장에 그렇게 적는다. 후보 기준(임계값)은 [가정]이다.
`provenance.calls` 는 log_call.py 가 쓴 원장(ledger.jsonl)에서 만든다 — 손으로 적지 않는다.
"""
import argparse, csv, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import analysis_gate as G                                      # noqa: E402

SKILL_MD = pathlib.Path(__file__).resolve().parents[1] / "SKILL.md"
LBL = {"real": "[실제 데이터]", "est": "[추정]", "asm": "[가정]", "gap": "[데이터 공백]"}
# 품목과 다르게 움직인다고 보는 기준 [가정] — 후보일 뿐이고, 메시지로 쓸지는 해석 단계가 정한다
FASTER_PP = 10.0      # 브랜드 증감률이 품목 증감률보다 이만큼(%p) 이상 높다
OPPOSITE_MIN = 3.0    # 품목과 방향이 반대이고 증감률 크기가 이만큼(%) 이상이다
RANK_MOVE = 1         # 전년 순위와 최근 순위가 이만큼(계단) 이상 다르다
SHARE_PP = 1.0        # 품목 안 검색량 기준 비중이 이만큼(%p) 이상 달라진다
DRIVER_SHARE = 0.3    # 품목 증감 가운데 이 몫 이상이 한 브랜드에서 나온다
OWN_GAP_MOVE = 0.1    # 자사와 가장 가까운 경쟁 브랜드의 차이가 전년 차이의 이 몫 이상 달라진다
UPPER, LOWER = "품목", "브랜드"
NONBRAND = "브랜드 없는 검색"
OWNER = "브랜드 · 카테고리 담당"
THESIS_MAX, HEAD_MAX, POINT_MAX, SO_WHAT_MAX, SLIDE_TITLE_MAX, QUESTION_MAX, TITLE_MAX = 60, 45, 70, 80, 46, 32, 30   # consulting-voice.md §3 · 렌더러 COPY_LIMITS 와 같은 값
RECENT_GAP_PP = 10.0  # 품목의 최근 3개월 증감률이 12개월 증감률과 이만큼(%p) 이상 다르면 위험 줄로 알린다
KIND_LABEL = {"faster": "품목보다 빠른 증가", "opposite": "품목과 반대 방향", "rank": "순위 변화",
              "share": "품목 내 비중 변화", "driver": "품목 증감 주도",
              "own_gap": "자사와 가장 가까운 경쟁 브랜드와의 격차 변화"}
SHARE_WORDS = ("점유",)                                         # 검색량 기준 비중을 점유율 · 시장 점유로 쓰지 않는다
UP_WORDS = re.compile(r"늘|오르|올랐|증가|상승")
DOWN_WORDS = re.compile(r"줄|감소|내리|내렸|하락|떨어")
FASTEST = re.compile(r"가장 빠르|증감률(?:이)? (?:1위|가장)")
MOST_ABS = re.compile(r"가장 많이 (?:늘|오르)|절대 증감(?:이)? (?:1위|가장)")


def skill_version():
    m = re.search(r'^\s*version:\s*"?([\d.]+)"?', SKILL_MD.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else "0"


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def num(x):
    if x in ("", None):
        return None
    f = float(x)
    return int(f) if f.is_integer() and "." not in str(x) else f


def pctv(x):
    return None if x in ("", None) else round(float(x) * 100, 1)


def josa(word, pair):
    """이름 · 값 뒤 조사를 받침에 맞춘다 · pair 는 «와/과» · «로/으로» · «는/은» 처럼 받침 없을 때/있을 때 순서."""
    a, b = pair.split("/")
    ch = str(word).strip()[-1:]
    if not ("가" <= ch <= "힣"):
        return a
    jong = (ord(ch) - 0xAC00) % 28
    return a if not jong or (pair == "로/으로" and jong == 8) else b


PARAM_WORDS = (("data_type=ads_metrics", "12개월 검색량 요약 조회"), ("data_type=all", "월별 검색량 · 성 · 연령 조회"),
               ("data_type=ads_info", "월별 검색량 조회"), ("gl=", "국가 "))


def plain_params(text):
    """호출 기록 화면의 조건 칸 — 원장에 적힌 호출 조건 원문을 업무 말로 바꿔 보인다(원장 파일은 그대로)."""
    out = str(text or "")
    for a, b in PARAM_WORDS:
        out = out.replace(a, b)
    return out


def strength_note(ks):
    """메시지 카드의 근거 강도 설명 — 묶은 후보의 강도가 섞였으면 브랜드별로 갈라 적는다."""
    groups = {}
    for k in ks:
        groups.setdefault((k["strength"], k["why_weak"]), []).append(k["brand"])
    if len(groups) == 1:
        (_, why), = groups
        return why or "전년 대비 비교만 · 원인 미판정"
    parts = []
    for (st, why), brands in sorted(groups.items(), key=lambda g: (g[0][0] != "낮음", g[0][1])):
        names = " · ".join(dict.fromkeys(brands))
        parts.append(f"{names} {st}" + (f"({why})" if why else ""))
    return " / ".join(parts)


def idx(x):
    """지수 표기 — 정수로 반올림한다(표 안 소수 자리를 한 가지로)."""
    v = num(x)
    return None if v is None else int(round(v))


def whole(x):
    """기준값 표기를 한 가지로 — 정수로 떨어지는 값은 소수 자리 없이 적는다."""
    return int(x) if float(x).is_integer() else x


def ref_(fid):
    return "{{" + fid + "}}"


def own_from_context(path):
    ctx = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    ours = (ctx.get("brands") or {}).get("ours") or []
    return [str(x).strip() for x in (ours if isinstance(ours, list) else [ours]) if str(x).strip() and "⬜" not in str(x)]


def load_inputs(a):
    res = pathlib.Path(a.result).resolve()
    S = json.loads(res.read_text(encoding="utf-8"))
    od, cat = res.parent, S["category"]
    files = S.get("files") or {}
    rd = lambda k: read(od / files.get(k, f"{k}_{cat}.csv")) if (od / files.get(k, f"{k}_{cat}.csv")).is_file() else []
    calls = [json.loads(l) for l in open(a.ledger, encoding="utf-8") if l.strip()]
    if not calls:
        sys.exit("호출 원장이 비었다 — log_call.py 로 원본 응답마다 기록할 것")
    own = (a.own or "").strip() or None
    if not own and getattr(a, "context", None):
        ranked = {r["brand"] for r in rd("brand_rank")}
        own = next((x for x in own_from_context(a.context) if x in ranked), None)
    return prepare(S, rd("brand_rank"), rd("brand_trend"), rd("segment_rank"), rd("keyword_map"), calls, own), od


def prepare(S, rank, trend, seg, kmap, calls, own=None):
    """저장 결과에서 사실 · 후보 · 그림 · 표를 만든다. brief 와 assemble 이 같은 함수를 쓰므로 사실 ID 가 같다."""
    c_all = next((c["id"] for c in reversed(calls) if c.get("data_type") == "all"), calls[-1]["id"])
    c_ads = next((c["id"] for c in calls if c.get("data_type") == "ads_metrics"), c_all)
    genre, W = S["genre"] or S["category"], S["windows"]
    brands = sorted([r for r in rank if r["bucket_type"] == "brand" and r["rank_lo"]], key=lambda r: int(r["rank_lo"]))
    if not brands:
        sys.exit("순위에 오른 브랜드가 없다 — 사전 · 월별 조회 응답을 확인할 것")
    if own and own not in {r["brand"] for r in brands}:
        sys.exit(f"자사 브랜드 «{own}» 가 순위에 오른 브랜드에 없다 — 브랜드 사전의 정식 이름으로 준다: {' · '.join(r['brand'] for r in brands)}")
    nb = next(r for r in rank if r["bucket_type"] == "nonbrand")
    tr = {t["brand"]: t for t in trend}
    sus = S.get("alias_suspect_nonbrand") or []
    sus_brands = {x.get("near_brand") for x in sus} | {x.get("brand") for x in (S.get("alias_suspect") or []) if isinstance(x, dict)}
    flips = set(S.get("rank_flips") or [])
    facts, direction = {}, {}

    def F(fid, value, unit, label, calc, source=None, signed=False, small_base=None):
        if value is None:
            return None
        facts[fid] = {"value": value, "unit": unit, "label": LBL[label], "source": source or c_all, "calc": calc,
                      **({"signed": True} if signed else {}), **({"small_base": small_base} if small_base is not None else {})}
        if signed and unit in ("%", "건") and isinstance(value, (int, float)) and value:
            direction[fid] = 1 if value > 0 else -1
        return fid

    def DROP(fid, name):
        """부호 없는 감소폭 — «감소 · 하락 · 축소»와 함께 쓰는 값(«감소 -927,786건» 같은 부호 중복을 막는다)."""
        f = facts.get(fid)
        if f and isinstance(f["value"], (int, float)) and f["value"] < 0:
            F(fid + "_DROP", abs(f["value"]), f["unit"], [k for k, v in LBL.items() if v == f["label"]][0],
              f"{name} 감소폭 · {f['calc']}의 절댓값", source=f["source"])

    # ── 품목 합계(맥락) — 전년 대비는 두 해 모두 값이 있는 검색어끼리
    both = [r for r in rank if r["yoy_base_12m"] and r["yoy_compare_12m"]]
    c_ly, c_now = sum(num(r["yoy_base_12m"]) for r in both), sum(num(r["yoy_compare_12m"]) for r in both)
    c_abs = c_now - c_ly
    g12 = S["gates"]["gate_12m"]
    g3 = S["gates"].get("gate_3m", g12 // 4)
    ALL3 = "브랜드 · 여러 브랜드를 함께 찾는 검색 · 브랜드 없는 검색 포함"
    c_yoy = round((c_now / c_ly - 1) * 100, 1) if c_ly else None
    F("C_VOL", S["totals"]["genre_lo"], "건", "est", f"{genre} 품목 12개월({W['y0']}) 검색량 = 브랜드 + 여러 브랜드를 함께 찾는 검색 + 브랜드 없는 검색(보수 기준)")
    F("C_LY", c_ly, "건", "real", f"품목 전체 전년 12개월({W['y1']}) 합({ALL3}) · 두 해 모두 값이 있는 검색어만")
    F("C_NOW", c_now, "건", "real", f"품목 전체 최근 12개월({W['y0']}) 합({ALL3}) · 두 해 모두 값이 있는 검색어만")
    F("C_ABS", c_abs, "건", "real", "품목 전체 최근 12개월 − 전년 12개월(브랜드 없는 검색 포함 · 두 해 모두 값이 있는 검색어만)", signed=True)
    DROP("C_ABS", "품목")
    F("C_YOY", c_yoy, "%", "real", "품목 전체 (최근 12개월 ÷ 전년 12개월 − 1) × 100(브랜드 없는 검색 포함 · 두 해 모두 값이 있는 검색어만)", signed=True)
    dic = S.get("dictionary") or {}
    if dic:
        F("N_DICT_BR", dic["brands"], "개", "asm", "브랜드 사전에 넣은 브랜드 수 · 이 목록이 순위의 대상", "브랜드 사전")
        F("N_MODEL_MIN", dic["variants_min"], "개", "asm", "브랜드 하나에 넣은 모델 이름 수 가운데 가장 적은 값(사전)", "브랜드 사전")
        F("N_MODEL_MAX", dic["variants_max"], "개", "asm", "브랜드 하나에 넣은 모델 이름 수 가운데 가장 많은 값(사전)", "브랜드 사전")
    c_3m = (S.get("genre_3m") or {}).get("yoy")
    F("C_3M", c_3m, "%", "real", f"품목 전체 (최근 3개월 ÷ 전년 같은 3개월 − 1) × 100 · 최근 3개월 {W['l3']} · 두 기간 모두 값이 있는 검색어만 · 전년 같은 3개월이 {g3:,}건 이상일 때만", signed=True)
    F("BR_VOL", S["totals"]["brands_lo"], "건", "est", "사전 브랜드의 품목 검색량 합(보수 기준)")
    F("NB_VOL", num(nb["volume_12m_lo"]), "건", "real", f"브랜드 없는 품목 검색 12개월({W['y0']}) 합 · 표기만 다른 검색어는 가장 큰 값 하나만(보수 기준)")
    F("NB_SHARE", pctv(nb["share_genre_lo"]), "%", "est", "브랜드 없는 검색 ÷ 품목 전체 × 100(검색량 기준 비중 · 보수 기준)")
    F("NB_YOY", num(nb["yoy_12m"]), "%", "real", f"브랜드 없는 검색 (최근 12개월 ÷ 전년 12개월 − 1) × 100 · 전년 12개월이 {g12:,}건 이상일 때만", signed=True)
    F("NB_ABS", num(nb["yoy_abs_12m"]), "건", "real", "브랜드 없는 검색 최근 12개월 − 전년 12개월", signed=True)
    DROP("NB_ABS", "브랜드 없는 검색")
    F("NB_3M", num(nb["yoy_3m"]), "%", "real", f"브랜드 없는 검색 (최근 3개월 ÷ 전년 같은 3개월 − 1) × 100 · 최근 3개월 {W['l3']} · 전년 같은 3개월이 {g3:,}건 이상일 때만", signed=True)
    if nb["yoy_base_12m"] and c_ly and c_now:
        F("NB_SH_LY", round(num(nb["yoy_base_12m"]) / c_ly * 100, 1), "%", "est", "브랜드 없는 검색 전년 12개월 ÷ 품목 전체 전년 12개월 × 100(두 해 모두 값이 있는 검색어끼리)")
        F("NB_SH_NOW", round(num(nb["yoy_compare_12m"]) / c_now * 100, 1), "%", "est", "브랜드 없는 검색 최근 12개월 ÷ 품목 전체 최근 12개월 × 100(두 해 모두 값이 있는 검색어끼리)")
    hold = {k for k in facts if k.startswith("NB_")} if sus else set()
    F("GATE", S["gates"]["gate_12m"], "건", "asm", "증감률을 내는 데 필요한 전년 12개월 검색량의 최소값 · 세 해 흐름은 2년 전 12개월에, 최근 3개월 증감률은 이 값의 4분의 1을 전년 같은 3개월에 적용", "SKILL.md STEP 5")
    F("TH_FAST", whole(FASTER_PP), "%p", "asm", "후보 기준 · 브랜드가 전년보다 늘었고 증감률이 품목보다 이만큼 이상 높음", "스킬 기본 판정 기준")
    F("TH_OPP", whole(OPPOSITE_MIN), "%", "asm", "후보 기준 · 품목과 방향이 반대이고 증감률 크기가 이만큼 이상", "스킬 기본 판정 기준")
    F("TH_SHARE", whole(SHARE_PP), "%p", "asm", "후보 기준 · 품목 안 검색량 기준 비중이 이만큼 이상 변화", "스킬 기본 판정 기준")
    F("TH_DRIVE", round(DRIVER_SHARE * 100), "%", "asm", "후보 기준 · 품목 증감 가운데 한 브랜드의 비율이 이 값 이상", "스킬 기본 판정 기준")
    F("TH_RECENT", whole(RECENT_GAP_PP), "%p", "asm", "위험 줄 기준 · 품목의 최근 3개월 증감률과 12개월 증감률의 차이가 이만큼 이상", "스킬 기본 판정 기준")
    F("TH_OWN", round(OWN_GAP_MOVE * 100), "%", "asm", "후보 기준 · 자사와 가장 가까운 경쟁 브랜드의 격차가 전년 격차 대비 이 비율 이상 변화", "스킬 기본 판정 기준")
    if sus:
        F("SUS_N", len(sus), "행", "est", f"브랜드 없는 검색으로 판정됐지만 사전 브랜드와 닮은 검색어(12개월 {S['gates'].get('suspect_min_volume', 600)}건 이상)")
        F("SUS_VOL", S["alias_suspect_nonbrand_volume"], "건", "real", "별칭 누락 의심 검색어의 12개월 검색량 합")
    if flips:
        F("FLIP_N", len(flips), "개", "est", "보수 기준과 표기 합산 기준에서 12개월 순위가 다른 브랜드 수")
    if S.get("last_month_suspect"):
        F("SUSP", S["last_month_suspect"], "행", "real", f"기준월 {S['data_ref_month']}에 전월보다 줄었고 그 전월 대비 증감률이 전년 같은 달보다 30%p 넘게 낮은 검색어 수(네 달 모두 값이 있는 검색어 가운데)")

    # ── 브랜드(주인공) — 코드 Bn 의 n 은 12개월 검색량 순위(보수 기준)
    cmp_rows = sorted([r for r in brands if r["yoy_base_12m"] and r["yoy_compare_12m"]], key=lambda r: -num(r["yoy_base_12m"]))
    rank_ly = {r["brand"]: i for i, r in enumerate(cmp_rows, 1)}
    rank_now = {r["brand"]: i for i, r in enumerate(sorted(cmp_rows, key=lambda r: -num(r["yoy_compare_12m"])), 1)}
    B = []
    for r in brands:
        b, k = r["brand"], f"B{r['rank_lo']}"
        gated = r["yoy_gated_out"] == "1"
        ly, now, ab = num(r["yoy_base_12m"]), num(r["yoy_compare_12m"]), num(r["yoy_abs_12m"])
        yoy = None if gated else num(r["yoy_12m"])
        m3 = None if gated else num(r["yoy_3m"])
        t = tr.get(b, {})
        F(f"{k}_VOL", num(r["volume_12m_lo"]), "건", "est", f"{b} 12개월({W['y0']}) 품목 검색량 · 표기만 다른 검색어는 가장 큰 값 하나만 더한 보수 기준")
        F(f"{k}_RANK", int(r["rank_lo"]), "위", "est", f"{b} 12개월 검색량 순위(보수 기준)")
        if r["rank_flip"] == "yes":
            F(f"{k}_HI", num(r["volume_12m_hi"]), "건", "est", f"{b} 12개월 검색량 · 표기만 다른 검색어를 모두 더한 값(표기 합산)")
            F(f"{k}_RANK_HI", int(r["rank_hi"]), "위", "est", f"{b} 12개월 검색량 순위(표기 합산 기준)")
        F(f"{k}_SHARE", pctv(r["share_genre_lo"]), "%", "est", f"{b} ÷ 품목 전체 × 100(검색량 기준 비중 · 보수 기준)")
        F(f"{k}_BSHARE", pctv(r["share_brandset_lo"]), "%", "est", f"{b} ÷ 사전 브랜드 합 × 100(브랜드 검색 안 검색량 기준 비중 · 보수 기준)")
        F(f"{k}_LY", ly, "건", "real", f"{b} 전년 12개월({W['y1']}) · 두 해 모두 값이 있는 검색어만")
        F(f"{k}_NOW", now, "건", "real", f"{b} 최근 12개월({W['y0']}) · 두 해 모두 값이 있는 검색어만")
        F(f"{k}_ABS", ab, "건", "real", f"{b} 최근 12개월 − 전년 12개월", signed=True)
        DROP(f"{k}_ABS", b)
        F(f"{k}_YOY", yoy, "%", "real", f"{b} (최근 12개월 ÷ 전년 12개월 − 1) × 100 · 전년 12개월이 {g12:,}건 이상일 때만", signed=True)
        gap = None if yoy is None or c_yoy is None else round(yoy - c_yoy, 1)
        F(f"{k}_GAP", gap, "%p", "est", f"{b} 증감률 − 품목 증감률", signed=True)
        F(f"{k}_3M", m3, "%", "real", f"{b} (최근 3개월 ÷ 전년 같은 3개월 − 1) × 100 · 최근 3개월 {W['l3']} · 전년 같은 3개월이 {g3:,}건 이상이고 전년 12개월이 {g12:,}건 이상일 때만", signed=True)
        gap3 = None if m3 is None or c_3m is None else round(m3 - c_3m, 1)
        F(f"{k}_GAP3", gap3, "%p", "est", f"{b} 최근 3개월 증감률 − 품목 최근 3개월 증감률", signed=True)
        sh_ly = round(ly / c_ly * 100, 1) if ly and c_ly else None
        sh_now = round(now / c_now * 100, 1) if now and c_now and ly else None
        dsh = None if sh_ly is None or sh_now is None else round(sh_now - sh_ly, 1)
        F(f"{k}_SH_LY", sh_ly, "%", "est", f"{b} 전년 12개월 ÷ 품목 전체 전년 12개월 × 100(두 해 모두 값이 있는 검색어끼리)")
        F(f"{k}_SH_NOW", sh_now, "%", "est", f"{b} 최근 12개월 ÷ 품목 전체 최근 12개월 × 100(두 해 모두 값이 있는 검색어끼리)")
        F(f"{k}_DSH", dsh, "%p", "est", f"{b} 품목 안 검색량 기준 비중의 변화(최근 − 전년)", signed=True)
        if b in rank_ly:
            F(f"{k}_RANK_LY", rank_ly[b], "위", "est", f"{b} 전년 12개월 순위 · 두 해 모두 값이 있는 브랜드끼리")
            F(f"{k}_RANK_NOW", rank_now[b], "위", "est", f"{b} 최근 12개월 순위 · 두 해 모두 값이 있는 브랜드끼리")
        drive = None if gated or not c_abs or not ab or ab * c_abs <= 0 else round(ab / c_abs * 100, 1)
        F(f"{k}_DRIVE", drive, "%", "est", f"{b} 증감 ÷ 품목 증감 × 100(같은 방향일 때만 · 전년 12개월이 {g12:,}건 미만인 브랜드 제외 · 방향이 다른 브랜드가 있으면 비율의 합이 100%를 넘을 수 있음)")
        if t.get("volume_y2") and t.get("chg_3y"):
            F(f"{k}_Y3", num(t["chg_3y"]), "%", "real", f"{b} (최근 12개월 ÷ 2년 전 12개월 − 1) × 100 · 2년 전 {W['y2']} · 세 해 모두 값이 있는 검색어만 · 2년 전 12개월이 {g12:,}건 이상일 때만", signed=True)
            F(f"{k}_Y3ABS", num(t["abs_chg_3y"]), "건", "real", f"{b} 최근 12개월 − 2년 전 12개월(세 해 모두 값이 있는 검색어만 · 2년 전 12개월이 {g12:,}건 이상일 때만)", signed=True)
        F(f"{k}_ALONE", num(r["brand_alone_12m"]), "건", "real", f"{b} 브랜드명만 검색한 검색어의 12개월 검색량 합(12개월 검색량 요약 조회 값 · 순위와 비중에서 제외)", c_ads)
        weak = [x for x in ("세 해 흐름을 계산하지 못해 전년 대비 비교만 있음" if str(t.get("trend_status", "")).startswith("계산 불가") else "",
                            "최근 3개월 방향이 12개월 방향과 다름" if yoy and m3 and (yoy > 0) != (m3 > 0) else "",
                            "최근 3개월은 품목 대비 차이 방향이 12개월과 다름" if gap and gap3 and (gap > 0) != (gap3 > 0) else "",
                            "별칭 누락 의심 검색어가 있어 값이 작게 잡혔을 수 있음" if b in sus_brands else "") if x]
        B.append({"code": k, "name": b, "raw": r, "gated": gated, "yoy": yoy, "abs": ab, "gap": gap, "gap3": gap3, "dsh": dsh, "drive": drive, "m3": m3,
                  "rank_ly": rank_ly.get(b), "rank_now": rank_now.get(b), "flip": r["rank_flip"] == "yes", "weak": weak})
    by_name = {s["name"]: s for s in B}

    # ── 브랜드 수(작은 분모 — 비율 대신 «N개 중 M개»)
    comp = [s for s in B if s["yoy"] is not None]
    F("N_BR", len(comp), "개", "real", f"전년 대비 증감률을 낸 브랜드 수(전년 12개월이 {g12:,}건 미만이거나 두 해 모두 값이 있는 검색어가 없는 브랜드 제외)")
    F("N_UP", sum(1 for s in comp if s["yoy"] > 0), "개", "real", "증감률을 낸 브랜드 가운데 전년보다 늘어난 브랜드 수")
    F("N_DOWN", sum(1 for s in comp if s["yoy"] < 0), "개", "real", "증감률을 낸 브랜드 가운데 전년보다 줄어든 브랜드 수")
    if c_yoy is not None:
        F("N_FASTER", sum(1 for s in comp if s["yoy"] > c_yoy), "개", "real", "증감률을 낸 브랜드 가운데 증감률이 품목 증감률보다 높은 브랜드 수")
    if comp:
        F("UP_RATE", round(sum(1 for s in comp if s["yoy"] > 0) / len(comp) * 100, 1), "%", "est",
          "전년보다 늘어난 브랜드 수 ÷ 증감률을 낸 브랜드 수 × 100", small_base=len(comp))

    # ── 자사 관점
    O = None
    if own:
        o = by_name[own]
        others = [s for s in B if s["name"] != own]
        near = min(others, key=lambda s: abs(num(s["raw"]["volume_12m_lo"]) - num(o["raw"]["volume_12m_lo"]))) if others else None
        near_hi = min(others, key=lambda s: abs(num(s["raw"]["volume_12m_hi"]) - num(o["raw"]["volume_12m_hi"]))) if others else None
        O = {"own": o, "near": near, "near_hi": near_hi if near_hi is not near else None, "gap_ly": None, "gap_now": None}
        if O["near_hi"]:
            oh, nh = num(o["raw"]["volume_12m_hi"]), num(near_hi["raw"]["volume_12m_hi"])
            F("OWN_GAP_HI", abs(oh - nh), "건", "est", f"표기를 모두 더해 세면 자사 {own}{josa(own, '와/과')} 검색량이 가장 가까운 브랜드는 {near_hi['name']} · 그 차이({own if oh >= nh else near_hi['name']} 쪽이 큼)")
        F("OWN_RANK", int(o["raw"]["rank_lo"]), "위", "est", f"자사 {own} 12개월 검색량 순위(보수 기준)")
        if near:
            ov, nv = num(o["raw"]["volume_12m_lo"]), num(near["raw"]["volume_12m_lo"])
            F("OWN_GAP", abs(ov - nv), "건", "est", f"자사 {own}{josa(own, '와/과')} 검색량이 가장 가까운 {near['name']}의 12개월 검색량 차이({own if ov >= nv else near['name']} 쪽이 큼)")
            oly, onow, nly, nnow = (num(o["raw"]["yoy_base_12m"]), num(o["raw"]["yoy_compare_12m"]),
                                    num(near["raw"]["yoy_base_12m"]), num(near["raw"]["yoy_compare_12m"]))
            if None not in (oly, onow, nly, nnow):
                O["gap_ly"], O["gap_now"] = oly - nly, onow - nnow
                F("OWN_GAP_LY", abs(oly - nly), "건", "real", f"전년 12개월 {own}{josa(own, '와/과')} {near['name']}의 차이({own if oly >= nly else near['name']} 쪽이 큼 · 두 해 모두 값이 있는 검색어만)")
                F("OWN_GAP_NOW", abs(onow - nnow), "건", "real", f"최근 12개월 {own}{josa(own, '와/과')} {near['name']}의 차이({own if onow >= nnow else near['name']} 쪽이 큼 · 두 해 모두 값이 있는 검색어만)")
                F("OWN_GAP_CHG", abs(onow - nnow) - abs(oly - nly), "건", "real", f"{own}{josa(own, '와/과')} {near['name']}의 차이 변화(최근 − 전년 · 음수면 좁혀짐)", signed=True)
                direction.pop("OWN_GAP_CHG", None)
                DROP("OWN_GAP_CHG", f"{own}{josa(own, '와/과')} {near['name']}의 차이")

    # ── 결론에 닿는 표기 문제 — 자사 · 견줄 상대의 순위나 «가장 가까운 브랜드»가 세는 기준에 따라 달라지는가
    key_flip = []
    if O:
        key_flip = [x for x in ([own] if O["own"]["flip"] else []) + ([O["near"]["name"]] if O["near"] and O["near"]["flip"] else [])
                    + ([O["near_hi"]["name"]] if O["near_hi"] else [])]
        key_flip = list(dict.fromkeys(key_flip))

    # ── 품목과 다르게 움직이는 브랜드 후보
    cands = []

    def cand(kind, s, text, fids, extra_weak=()):
        why = list(dict.fromkeys(list(s["weak"]) + [x for x in extra_weak if x]))
        cands.append({"id": f"K{len(cands) + 1}", "kind": kind, "brand": s["name"], "code": s["code"], "text": text,
                      "facts": [f for f in fids if f in facts], "strength": "낮음" if why else "중간", "why_weak": " · ".join(why),
                      **({"own": True} if own and s["name"] == own else {})})
    for s in B:
        k = s["code"]
        if s["gated"] or s["yoy"] is None:
            continue
        if s["gap"] is not None and s["gap"] >= FASTER_PP and s["yoy"] > 0:
            cand("faster", s, f"증감률 {ref_(k + '_YOY')}(절대 {ref_(k + '_ABS')}) · 품목 {ref_('C_YOY')}보다 {ref_(k + '_GAP')} 높음",
                 [f"{k}_YOY", f"{k}_ABS", "C_YOY", f"{k}_GAP"])
        if c_yoy and s["yoy"] and (s["yoy"] > 0) != (c_yoy > 0) and abs(s["yoy"]) >= OPPOSITE_MIN:
            cand("opposite", s, f"품목은 {ref_('C_YOY')}인데 이 브랜드는 {ref_(k + '_YOY')}(절대 {ref_(k + '_ABS')})", [f"{k}_YOY", f"{k}_ABS", "C_YOY"])
        if s["rank_ly"] and s["rank_now"] and abs(s["rank_ly"] - s["rank_now"]) >= RANK_MOVE:
            cand("rank", s, f"전년 {ref_(k + '_RANK_LY')} → 최근 {ref_(k + '_RANK_NOW')}(두 해 모두 값이 있는 브랜드끼리)", [f"{k}_RANK_LY", f"{k}_RANK_NOW", f"{k}_LY", f"{k}_NOW"],
                 ["표기를 모두 더해 세면 순위가 다름" if s["flip"] else "", "별칭 누락 의심이 있어 순위가 달라질 수 있음" if sus else ""])
        if s["dsh"] is not None and abs(s["dsh"]) >= SHARE_PP:
            cand("share", s, f"품목 안 검색량 기준 비중 {ref_(k + '_SH_LY')} → {ref_(k + '_SH_NOW')}({ref_(k + '_DSH')})", [f"{k}_SH_LY", f"{k}_SH_NOW", f"{k}_DSH"])
        if s["drive"] is not None and s["drive"] >= DRIVER_SHARE * 100:
            cand("driver", s, f"품목 증감 {ref_('C_ABS')} 가운데 {ref_(k + '_DRIVE')}({ref_(k + '_ABS')})가 이 브랜드에서 나옴", [f"{k}_ABS", "C_ABS", f"{k}_DRIVE"])
    if O and O["near"] and O["gap_ly"] is not None and O["gap_ly"] and abs(abs(O["gap_now"]) - abs(O["gap_ly"])) / abs(O["gap_ly"]) >= OWN_GAP_MOVE:
        n_ = O["near"]
        cand("own_gap", O["own"], f"검색량이 가장 가까운 경쟁 브랜드 {n_['name']} · 차이 {ref_('OWN_GAP_LY')} → {ref_('OWN_GAP_NOW')}({ref_('OWN_GAP_CHG')})"
             + (" · 앞뒤가 바뀜" if (O["gap_ly"] > 0) != (O["gap_now"] > 0) else ""),
             ["OWN_GAP_LY", "OWN_GAP_NOW", "OWN_GAP_CHG", "OWN_GAP_HI", f"{n_['code']}_YOY", f"{O['own']['code']}_YOY"],
             list(n_["weak"]) + ([f"표기를 모두 더해 세면 가장 가까운 브랜드가 {O['near_hi']['name']}{josa(O['near_hi']['name'], '로/으로')} 달라짐"] if O["near_hi"] else []))

    # ── 핵심 그림 ① 브랜드별 품목 검색량(브랜드 없는 검색 함께 · 옆 숫자 = 전년 대비 절대 증감)
    top = [r for r in brands if r["in_top"] == "1"]
    bars = [(r["brand"], num(r["volume_12m_lo"]), num(r["yoy_abs_12m"])) for r in top] + [(NONBRAND, num(nb["volume_12m_lo"]), num(nb["yoy_abs_12m"]))]
    bars.sort(key=lambda x: -(x[1] or 0))
    B1 = brands[0]["brand"]

    def tagname(b):
        tags = (["1위"] if b == B1 else []) + (["자사"] if own and b == own else [])
        return b + (" · " + " · ".join(tags) if tags else "")
    ex_vol = {"type": "chart", "chart": "bar",
              "meta": {"title": f"브랜드별 {genre} 검색량과 전년 대비 증감",
                       "takeaway": "막대 = 브랜드별 12개월 검색량 · 옆 숫자 = 전년 대비 절대 증감 · 브랜드 없는 검색 함께 표시",
                       "period": W["y0"], "unit": "건(12개월 합) · 옆 숫자 = 전년 대비 절대 증감(건)",
                       "method": "품목 이름이 붙은 검색만 집계 · 표기만 다른 검색어는 가장 큰 값 하나만(보수 기준) · 절대 증감 = 최근 12개월 − 전년 12개월(두 해 모두 값이 있는 검색어만)",
                       "source": "월별 검색량 조회 응답(호출 기록 참고)",
                       "limits": "검색량 기준 근사 · 판매 순위 아님 · 사전에 없는 브랜드는 브랜드 없는 검색에 포함 · 여러 브랜드를 함께 찾는 검색은 막대에 없음"},
              "data": {"labels": [tagname(b) for b, _, _ in bars], "values": [v for _, v, _ in bars], "abs": [x for _, _, x in bars], "value_unit": "건"}}
    # ── 핵심 그림 ② 브랜드별 전년 대비 증감률 — 품목 전체와 같은 축
    ex_yoy = None
    if comp and c_yoy is not None:
        yb = sorted([(tagname(s["name"]), s["yoy"], s["abs"]) for s in comp] + [("품목 전체", c_yoy, c_abs)], key=lambda x: -x[1])
        ex_yoy = {"type": "chart", "chart": "bar",
                  "meta": {"title": "브랜드별 전년 대비 증감률과 품목 전체",
                           "takeaway": "«품목 전체» 막대보다 위 = 증감률이 품목보다 높은 브랜드 · 0 아래 = 전년보다 줄어든 브랜드 · 옆 숫자 = 절대 증감",
                           "period": f"{W['y1']} 대비 {W['y0']}", "unit": "% · 옆 숫자 = 절대 증감(건)",
                           "method": "최근 12개월 ÷ 전년 12개월 − 1 · 두 해 모두 값이 있는 검색어만",
                           "source": "월별 검색량 조회 응답(호출 기록 참고)",
                           "limits": "전년 검색량이 작거나 빈 달이 있는 브랜드는 제외 · 전년 대비 비교만 · 원인 미판정"},
                  "data": {"labels": [x[0] for x in yb], "values": [x[1] for x in yb], "abs": [x[2] for x in yb], "value_unit": "%"}}

    # ── 받침 — 전년 대비 표 · 세 해 흐름
    rows = []
    for r in top:
        row = {"brand": r["brand"], "b": num(r["yoy_base_12m"]), "c": num(r["yoy_compare_12m"]),
               "d": num(r["yoy_abs_12m"]), "p": num(r["yoy_12m"]), "q": num(r["yoy_3m"]),
               "rk": f"{rank_ly[r['brand']]} → {rank_now[r['brand']]}" if r["brand"] in rank_ly else "·"}
        if r["yoy_gated_out"] == "1":
            row["note"] = "전년 검색량이 작거나 빈 달이 있어 증감률 비움 [데이터 공백]"
        rows.append(row)
    rows.append({"brand": NONBRAND, "b": num(nb["yoy_base_12m"]), "c": num(nb["yoy_compare_12m"]), "d": num(nb["yoy_abs_12m"]),
                 "p": num(nb["yoy_12m"]), "q": num(nb["yoy_3m"]), "rk": "·"})
    rows.append({"brand": "품목 전체", "b": c_ly, "c": c_now, "d": c_abs, "p": c_yoy, "q": c_3m, "rk": "·"})
    table_yoy = {"type": "table", "caption": "브랜드별 전년 대비 · 두 해 모두 값이 있는 검색어끼리",
                 "columns": [{"key": "brand", "label": "브랜드"}, {"key": "b", "label": f"전년 12개월 {W['y1']}", "role": "base"},
                             {"key": "c", "label": f"최근 12개월 {W['y0']}", "role": "compare"},
                             {"key": "d", "label": "절대 증감", "role": "abs_change"}, {"key": "p", "label": "증감률", "role": "pct_change"},
                             {"key": "q", "label": "최근 3개월 전년비 %", "num": True}, {"key": "rk", "label": "순위 전년 → 최근"}],
                 "rows": rows,
                 "meta": {"period": f"{W['y1']} 대비 {W['y0']}", "unit": "건 · %",
                          "method": "두 해 모두 값이 있는 검색어만 더한 합의 비율 · 응답에 든 추세 값 미사용",
                          "source": "월별 검색량 조회 응답",
                          "limits": "전년 검색량이 작은 브랜드는 증감률 비움 · 검색은 관심 신호이며 판매 아님"}}
    t5 = [r["brand"] for r in top[:6] if tr.get(r["brand"], {}).get("volume_y2")]
    line3 = None
    if t5:
        line3 = {"type": "chart", "chart": "line",
                 "meta": {"title": "상위 브랜드의 세 해 검색량(12개월 합)", "takeaway": "선 하나 = 브랜드 하나 · 세 해 모두 값이 있는 검색어끼리",
                          "period": f"{W['y2']} · {W['y1']} · {W['y0']}", "unit": "건(12개월 합)",
                          "method": "분석 월로 끝나는 12개월 기간 3개 · 세 해 모두 값이 있는 검색어만",
                          "source": "월별 검색량 조회 응답", "limits": "세 해 모두 값이 있는 검색어만 합산하므로 최근 값이 순위 표 · 전년 대비 표의 12개월 검색량보다 작을 수 있음 · 응답 시계열이 짧거나 빈 달이 있는 브랜드 제외"},
                 "data": {"x": ["2년 전", "전년", "최근"],
                          "series": [{"name": b, "values": [num(tr[b]["volume_y2"]), num(tr[b]["volume_y1"]), num(tr[b]["volume_y0"])]} for b in t5],
                          "normalized": False}}

    # ── 받침 — 검색량 기준 비중 · 고객층(성별 · 연령대)
    share_rows = [{"rank": r["rank_lo"], "brand": r["brand"], "lo": num(r["volume_12m_lo"]),
                   "sb": pctv(r["share_brandset_lo"]), "sg": pctv(r["share_genre_lo"])} for r in top]
    share_rows.append({"rank": "·", "brand": NONBRAND, "lo": num(nb["volume_12m_lo"]), "sb": None, "sg": pctv(nb["share_genre_lo"])})
    table_share = {"type": "table", "caption": "브랜드별 검색량 비중",
                   "columns": [{"key": "rank", "label": "순위"}, {"key": "brand", "label": "브랜드"},
                               {"key": "lo", "label": "12개월 검색량", "num": True},
                               {"key": "sb", "label": "브랜드 검색 내 비중 %", "num": True, "unit": "%"}, {"key": "sg", "label": "품목 전체 내 비중 %", "num": True, "unit": "%"}],
                   "rows": share_rows,
                   "meta": {"period": W["y0"], "unit": "건 · %", "method": "보수 기준(표기만 다른 검색어 중 가장 큰 값 하나만) · 브랜드 검색 내 비중과 품목 전체 내 비중 · 같은 검색의 중복은 한 번만",
                            "source": "월별 검색량 조회 응답", "limits": "검색량 기준 근사 · 판매 비중 아님 · 브랜드명만 검색한 것 제외 · 전년 대비 비중 변화는 두 해 모두 값이 있는 검색어끼리 계산해 이 표의 비중과 소수 자리에서 다를 수 있음"}}
    cmp_rows = [{"brand": r["brand"], "lo": num(r["volume_12m_lo"]), "hi": num(r["volume_12m_hi"]),
                 "d": (num(r["volume_12m_hi"]) or 0) - (num(r["volume_12m_lo"]) or 0), "rk": f"{r['rank_lo']} / {r['rank_hi']}",
                 **({"note": "표기 합산 시 순위가 다름 [추정]"} if r["rank_flip"] == "yes" else {})} for r in top]
    table_cmp = {"type": "table", "caption": "보수 vs 표기 합산 비교",
                 "columns": [{"key": "brand", "label": "브랜드"}, {"key": "lo", "label": "12개월 보수 기준", "num": True},
                             {"key": "hi", "label": "12개월 표기 합산", "num": True}, {"key": "d", "label": "차이", "num": True},
                             {"key": "rk", "label": "순위 보수 / 표기 합산"}],
                 "rows": cmp_rows,
                 "meta": {"period": W["y0"], "unit": "건 · 순위",
                          "method": "보수 기준 = 표기만 다른 검색어 중 가장 큰 값 하나만 · 표기 합산 = 모두 더함 · 차이 = 표기 합산 − 보수 기준",
                          "source": "월별 검색량 조회 응답", "limits": "표기가 다른 검색어가 같은 검색인지는 사전 담당자 확인 전 [추정]"}}
    struct, heat = [table_cmp, table_share], []
    if seg:
        sb = [r["brand"] for r in top if any(s["brand"] == r["brand"] for s in seg)]
        cols = list(dict.fromkeys((s["segment_type"], s["segment"], s["segment_label"]) for s in seg))
        look = {(s["brand"], s["segment_type"], s["segment"]): s for s in seg}
        heat.append({
            "type": "chart", "chart": "heatmap",
            "meta": {"title": "성별·연령대별 상세 지수", "takeaway": "지수 = 그 고객층 안 비중 ÷ 전체 비중 · 지수가 높은 칸 = 그 고객층에서 상대적으로 더 많이 검색되는 브랜드",
                     "period": W["y0"], "unit": "지수(정수로 반올림 · 전체 비중과 같으면 기준값) · 칸 아래 절대 검색량 추정",
                     "method": "브랜드 12개월 보수 기준 검색량 × 대표 검색어 성 · 연령 비율(검색량 가중)", "source": "성 · 연령 조회 응답",
                     "limits": "성별과 연령대는 따로 계산 · 비율 기간은 응답 사양 · 순위는 고객층 검색량이 충분한 브랜드만"},
            "data": {"rows": sb, "cols": [c[2] for c in cols],
                     "values": [[idx(look[(b, c[0], c[1])]["index_vs_all"]) if (b, c[0], c[1]) in look else None for c in cols] for b in sb],
                     "raw": [[num(look[(b, c[0], c[1])]["segment_volume_12m"]) if (b, c[0], c[1]) in look else None for c in cols] for b in sb]}})
        seg_rows = []
        for c in cols:
            ranked = sorted([s for s in seg if (s["segment_type"], s["segment"]) == c[:2] and s["rank_in_segment"]], key=lambda s: int(s["rank_in_segment"]))
            seg_rows.append({"seg": c[2], "r1": ranked[0]["brand"] if ranked else "·",
                             "r2": ranked[1]["brand"] if len(ranked) > 1 else "·", "r3": ranked[2]["brand"] if len(ranked) > 2 else "·"})
        struct.append({"type": "table", "caption": "고객층별 브랜드 순위",
                       "columns": [{"key": "seg", "label": "고객층"}, {"key": "r1", "label": "1위"}, {"key": "r2", "label": "2위"}, {"key": "r3", "label": "3위"}],
                       "rows": seg_rows,
                       "meta": {"period": W["y0"], "unit": "순위", "method": "고객층 추정 검색량 내림차순 · 고객층 검색량이 충분한 브랜드만",
                                "source": "성 · 연령 조회 응답", "limits": "고객층 검색량이 작거나 성 · 연령 값이 모자란 브랜드는 순위에 없음 [가정]"}})
    else:
        struct.append({"type": "paragraph", "html": f"성별 · 연령대 순위는 내지 않았습니다. 사유는 «{str(S['segment_status']).replace('세그먼트', '고객층')}»입니다."})
    struct = heat + struct
    table_cand = {"type": "table", "caption": "주목 브랜드 후보",
                  "meta": {"period": f"{W['y1']} 대비 {W['y0']}", "unit": "후보 번호 · 근거 강도", "method": "품목과 다르게 움직이는 브랜드를 스크립트가 계산한 후보 · 판정 기준은 부록 «분석 기준»",
                           "source": "월별 검색량 조회 응답", "limits": "후보이며 판정 아님 · 원인 미판정"},
                  "columns": [{"key": "id", "label": "번호"}, {"key": "b", "label": "브랜드"}, {"key": "kind", "label": "차이 유형"}, {"key": "st", "label": "근거 강도"}],
                  "rows": [{"id": k["id"], "b": k["brand"], "kind": KIND_LABEL[k["kind"]], "st": k["strength"], "note": k["why_weak"] or None} for k in cands]}

    # ── 공통 위험 · 다음 질문(해석 단계가 더할 수 있다)
    gated = [s["name"] for s in B if s["gated"]]
    risks = ["검색은 판매가 아닙니다. 검색 순위와 검색량 기준 비중은 관심의 크기이며 판매 순위나 판매 비중이 아닙니다.",
             "사전에 없는 브랜드와 별칭은 브랜드 없는 검색으로 집계되어, 해당 브랜드의 검색량이 실제보다 작게 나옵니다.",
             f"브랜드명만 검색한 것과 {genre} 이름이 없는 브랜드 검색은 다른 품목 수요가 섞여 있어 집계에서 제외했습니다.",
             f"마지막 달({S['data_ref_month']})은 집계가 완료되지 않았을 수 있어 제외하고 {S['analysis_end_month']}까지 분석했습니다."
             + (f" 마지막 달에 전월 대비 감소폭이 전년 같은 달보다 크게 나타난 검색어는 {ref_('SUSP')}입니다." if "SUSP" in facts else ""),
             "이 분석은 전년 12개월과의 비교이며, 변화의 원인(출시 · 광고 · 이슈 · 가격)은 판정하지 않습니다."]
    # 경영진 요약 «핵심 리스크» 칸 — 같은 위험의 명사구(consulting-voice §2 · 해석이 exec_summary.risks 를 주면 그것을 쓴다)
    risk_nouns = [f"검색 관심 기준, 판매 순위 · 판매 비중과 별개"]
    recent_gap = c_3m is not None and c_yoy is not None and abs(c_3m - c_yoy) >= RECENT_GAP_PP
    if recent_gap:
        risks.append(f"품목 전체의 최근 3개월 증감률은 {ref_('C_3M')}이고 12개월 증감률은 {ref_('C_YOY')}입니다. 두 값의 차이가 커서 12개월 기준 판단이 최근 3개월에는 맞지 않을 수 있습니다.")
        risk_nouns.append(f"품목 최근 3개월 {ref_('C_3M')} · 12개월 {ref_('C_YOY')}, 12개월 기준 판단의 최근 적용 한계")
    if flips:
        risks.append(f"표기를 모두 더해 세면 순위가 달라지는 브랜드가 있습니다({', '.join(S['rank_flips'])}).")
        risk_nouns.append(f"표기 합산 시 순위 변동 브랜드 {ref_('FLIP_N')}, 사전 구성에 따른 민감도")
    if gated:
        risks.append(f"전년 검색량이 작거나 빈 달이 있어 증감률을 내지 않은 브랜드가 있습니다({', '.join(gated)}).")
    if S.get("chg3y_unavailable"):
        risks.append(f"세 해 흐름을 계산하지 못한 브랜드가 있습니다({', '.join(S['chg3y_unavailable'])}).")
    if seg:
        risks.append("성별 · 연령대 값은 대표 검색어의 성 · 연령 비율을 적용한 추정치입니다.")
    if sus:
        risks.append(f"브랜드 없는 검색으로 잡힌 검색어 {ref_('SUS_N')}(12개월 {ref_('SUS_VOL')})이 사전 브랜드와 닮아 브랜드 없는 검색의 비중 판정을 보류했습니다.")
        risk_nouns.append(f"별칭 누락 의심 검색어 {ref_('SUS_N')}, 브랜드 없는 검색 비중 판정 보류")
    if not own:
        risks.append("자사 브랜드를 받지 않아 자사의 순위 · 증감 · 경쟁 브랜드와의 차이는 다루지 않았습니다.")
    risk_nouns.append("변화 원인(출시 · 광고 · 이슈 · 가격) 미판정")
    # 후속 검증 과제 — 무엇을 판단하는지 쓰고 받는 방법은 how 로. «{A}» 는 조립 때 첫 실행 과제 ID 로 바뀐다
    questions = [{"q": "검색 순위가 **사내 판매 방향**과 같습니까?",
                  "how": "브랜드별 판매 · 유입 자료를 전년 대비 표와 나란히 대조", "cost": "비용 없음 · 사내 자료",
                  "branches": [{"if": "같은 방향이면", "then": "검색량 기준 비중을 참고 지표로 활용 · {A} 실행 순서 유지"},
                               {"if": "어긋나면", "then": "검색량 기준 비중을 직접 근거에서 제외 · {A} 측정 지표를 사내 판매 지표로 교체"}]}]
    if sus:
        questions.append({"q": "별칭을 보강해도 **브랜드 순위가 유지**됩니까?",
                          "how": "부록의 별칭 누락 의심 검색어를 사전에 넣고 저장 응답으로 재집계", "cost": "비용 없음 · 저장 응답",
                          "branches": [{"if": "브랜드 쪽으로 옮겨 가면", "then": "브랜드 순위와 {A} 대상을 새 값으로 교체"},
                                       {"if": "유지되면", "then": "판정 보류 해제 · {A} 실행 순서 유지"}]})
    if flips and (key_flip or not sus):
        questions.insert(0 if key_flip else len(questions), {"q": "표기 합산 시 순위가 바뀐 브랜드는 **같은 검색**입니까?",
                          "how": f"근거 자료의 비중 표에서 두 기준 값이 다른 브랜드({', '.join(S['rank_flips'])})의 검색어를 사전 담당자가 대조", "cost": "비용 없음 · 저장 결과",
                          "branches": [{"if": "같은 검색이면", "then": "표기 합산 순위로 교체 · {A} 비교 대상 재설정"}, {"if": "다른 제품 검색이면", "then": "보수 기준 순위 유지 · {A} 실행 순서 유지"}]})
    return {"S": S, "W": W, "genre": genre, "brands": brands, "B": B, "by_name": by_name, "nb": nb, "facts": facts, "cands": cands, "own": own, "O": O,
            "ex_vol": ex_vol, "ex_yoy": ex_yoy, "table_yoy": table_yoy, "line3": line3, "struct": struct, "table_cand": table_cand, "risks": risks,
            "questions": questions, "risk_nouns": risk_nouns, "calls": calls, "key_flip": key_flip, "sus": sus, "hold": hold, "flips": flips, "gated": gated, "direction": direction,
            "c_yoy": c_yoy, "kpi_ids": [f for f in ("C_VOL", "C_ABS", "C_YOY", "NB_SHARE") if f in facts],
            "total_ids": [f for f in ("C_VOL", "C_LY", "C_NOW", "C_ABS", "C_YOY") if f in facts],
            "targets": [s["name"] for s in B] + [UPPER, NONBRAND]}


# ───────────────────────── brief
def cmd_brief(a):
    D, out = load_inputs(a)
    S, own, O, f = D["S"], D["own"], D["O"], D["facts"]
    fv = lambda fid, sfx="": "" if fid not in f else (("+" if f[fid].get("signed") and f[fid]["value"] > 0 else "") + f"{f[fid]['value']:,}{f[fid]['unit']}{sfx}")
    L = [f"# 해석 입력 · {D['genre']} 브랜드 검색 순위 · 분석 월 {S['analysis_end_month']} · 기준월 {S['data_ref_month']} · 조회일 {S['queried_at']}", "",
         "아래 데이터만 근거로 `analysis.json` 을 쓴다(모양은 `analysis.template.json`).",
         "- **품목을 물었으니 주인공은 브랜드다.** 품목 합계는 숫자 칩으로 따로 나가니, 메시지는 «품목과 다르게 움직이는 브랜드» 후보(K 번호)에서 고른다. 후보가 둘 이상이면 메시지 둘 이상이 후보를 가리켜야 한다.",
         "- 숫자는 사실 ID(`{{B3_ABS}}`)로만 쓴다. 사실 ID 는 단위와 부호까지 붙어 나온다(`{{C_YOY}}` → «+7.1%») · 뒤에 단위를 다시 쓰지 않는다.",
         "- 증감률은 절대 증감과 함께 쓴다. «가장 빠르게» · «가장 많이»는 값으로 확인한다. 전년 검색량이 작아 증감률을 내지 않은 브랜드를 답 · 헤드라인의 주어로 쓰지 않는다.",
         "- **본문 문장은 합쇼체**(~습니다): lede · support · head · points · so_what · implication. **할 일 칸**(title · why · metric · expand · stop)은 명사형으로 짧게.",
         "- 변화는 현재형과 비교 기준으로 쓴다(«전년 12개월보다 늘고 있습니다»). `so_what` 은 (해석) 또는 (가설)로 끝낸다. 근거 강도가 낮은 후보에만 기댄 메시지는 (가설).",
         f"- **문체 · 어휘는 `references/consulting-voice.md`** · 12개월 · 3개월(열두 달 · 석 달 금지) · 파일럿(시험 금지) · 확대 조건 · 중단 조건 · 따라서. "
         f"`thesis.text` 는 결론 한 문장 {THESIS_MAX}자 이하(무엇을 · 어디에 · 단서와 두 번째 권고 없이 · 단서는 `thesis.tag`). "
         f"메시지 `head` 는 {HEAD_MAX}자 이하 결론(숫자 하나까지 · «기준으로» · «계산됩니다» 같은 단서 없이) · `points` 는 셋까지 {POINT_MAX}자 이하(수치 + 비교 기준) · `so_what` 은 {SO_WHAT_MAX}자 이하로 실행 과제와 잇는다(«A1 파일럿 …»). 글자 수는 사실 ID 를 값으로 바꾼 길이다.",
         "- **경영진 요약 `exec_summary.situation`** 은 개조식 명사형 셋까지(«…입니다»로 끝내지 않는다 · 대상 + 수치 + 판정 명사). `action` · `risks` 는 비우면 스크립트가 첫 실행 과제와 위험에서 채운다.",
         "- 음수 사실 뒤에 «줄고»를 겹쳐 쓰지 않는다(«증감은 {{B5_ABS}}입니다»). «감소 · 하락 · 축소»와 함께 쓸 때는 부호 없는 감소폭 `…_ABS_DROP`(예: «품목 감소폭 {{C_ABS_DROP}}»)을 쓴다 · 음수끼리 «크다»로 견주지 않고 감소폭으로 견준다. 재지 않은 검색(예: 두 브랜드를 함께 찾는 검색)과 받지 않은 사내 사정(지금 쓰는 목표 지표)을 전제로 쓰지 않는다.",
         "- 최근 3개월 값은 품목의 같은 3개월 값(`{{C_3M}}`) 또는 품목과의 차이(`{{B3_GAP3}}`)와 함께 쓴다. 12개월 기준에서만 성립하는 판단은 `note` 가 아니라 근거 줄이나 `so_what` 에서 한정한다.",
         "- 검색량 기준 비중을 «점유율» · «시장 점유»로 쓰지 않는다. 검색을 판매 · 고객 수로 쓰지 않는다. 단위는 «건». 원인을 단정하지 않는다.",
         "- **확인은 할 일이 아니다.** 무엇을 바꾸는지 쓴다. 답이 없는 것은 `next_questions`(결과마다 무엇을 할지)로. 실행 시기 · 날짜를 쓰지 않는다 · 순서로만.",
         f"- 실행 과제 `title` 은 {TITLE_MAX}자 이하 행동 명사구(«대상 + 조치 + 파일럿»). 후속 검증 `q` 는 관련 질문 칩처럼 «?»로 끝나는 {QUESTION_MAX}자 이하 한 문장 · 판단할 핵심어를 **굵게**(«표본을 늘려도 **비교 대상이 유지**됩니까?») · 방법 · 비용 · 분기는 how · cost · branches 로.",
         "- 줄표와 꾸미는 말(추격 · 격전 · 판도 · 쥔다)을 쓰지 않는다. 표본이 작으면 비율 대신 «N개 중 M개»(`{{N_BR}}` · `{{N_UP}}`). "
         f"해석 글자 수 합은 {G.TEXT_BUDGET}자까지다.",
         (f"- **자사는 {own}다.** 답과 할 일이 자사의 결정에 닿게 쓴다 · 할 일 하나 이상의 `target` 이 자사다." if own else
          "- **자사 브랜드를 받지 않았다.** «자사»를 지어내지 않는다 · 할 일은 관점을 밝혀 쓴다(예: 대응하는 브랜드 쪽). 한 장에는 자사 관점 생략이 찍힌다."), "",
         "## 품목 합계(맥락 · 숫자 칩으로 나간다)",
         f"- 품목 12개월 검색량 C_VOL {fv('C_VOL')} · 전년 대비 C_ABS {fv('C_ABS')} · C_YOY {fv('C_YOY')}(두 해 모두 값이 있는 검색어끼리 C_LY {fv('C_LY')} → C_NOW {fv('C_NOW')}) · 최근 3개월 전년비 C_3M {fv('C_3M')}",
         f"- 브랜드 없는 검색 NB_VOL {fv('NB_VOL')} · 품목 안 검색량 기준 비중 NB_SHARE {fv('NB_SHARE')} · 전년 대비 NB_YOY {fv('NB_YOY')}(NB_ABS {fv('NB_ABS')}) · 최근 3개월 전년비 NB_3M {fv('NB_3M')} · 비중 NB_SH_LY {fv('NB_SH_LY')} → NB_SH_NOW {fv('NB_SH_NOW')}"
         + (" · **판정 보류**(별칭 누락 의심 · NB_ 사실을 답 · 헤드라인 · 그래서 · 할 일에 쓰지 않는다)" if D["sus"] else ""),
         f"- 증감률을 낸 브랜드 N_BR {fv('N_BR')} 중 늘어난 브랜드 N_UP {fv('N_UP')} · 줄어든 브랜드 N_DOWN {fv('N_DOWN')} · 품목보다 빠른 브랜드 N_FASTER {fv('N_FASTER')}(비율 UP_RATE 는 분모가 작아 문장에 쓰지 못한다)",
         *([f"- 세는 범위(브랜드 사전): 브랜드 N_DICT_BR {fv('N_DICT_BR')} · 브랜드 하나에 넣은 모델 이름 N_MODEL_MIN {fv('N_MODEL_MIN')} ~ N_MODEL_MAX {fv('N_MODEL_MAX')} · "
            "브랜드 이름에 품목 이름을 붙인 검색과 이 모델 이름 검색만 셌다 · 순위와 증감은 이 범위 안의 값이다"] if "N_DICT_BR" in f else []),
         "", "## 브랜드(주인공)",
         "| 코드 | 브랜드 | 12개월 검색량 | 순위(보수/표기 합산) | 전년 → 최근 | 증감 | 증감률 | 품목과의 차이 | 품목 안 비중(전년→최근) | 순위(전년→최근) | 최근 3개월 전년비(품목과의 차이) | 세 해 변화 | 비고 |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in D["B"]:
        r, k = s["raw"], s["code"]
        note = " · ".join(x for x in (["자사"] if own and s["name"] == own else []) + (["전년 검색량이 작거나 빈 달이 있어 증감률 없음"] if s["gated"] else []) + s["weak"])
        L.append(f"| {k} | {s['name']} | {fv(k + '_VOL')} | {r['rank_lo']}/{r['rank_hi']} | {fv(k + '_LY')} → {fv(k + '_NOW')} | {fv(k + '_ABS')} | {fv(k + '_YOY')} | {fv(k + '_GAP')} | "
                 f"{fv(k + '_SH_LY')} → {fv(k + '_SH_NOW')}({fv(k + '_DSH')}) | {fv(k + '_RANK_LY')} → {fv(k + '_RANK_NOW')} | {fv(k + '_3M')}({fv(k + '_GAP3')}) | {fv(k + '_Y3')} | {note} |")
    L += ["", "브랜드마다 쓸 수 있는 사실 ID: `B1_VOL` · `B1_RANK` · `B1_HI` · `B1_RANK_HI` · `B1_SHARE` · `B1_BSHARE` · `B1_LY` · `B1_NOW` · `B1_ABS` · `B1_ABS_DROP`(감소일 때만 · 부호 없는 감소폭) · `B1_YOY` · `B1_GAP` · `B1_3M` · `B1_GAP3` · "
              "`B1_SH_LY` · `B1_SH_NOW` · `B1_DSH` · `B1_RANK_LY` · `B1_RANK_NOW` · `B1_DRIVE` · `B1_Y3` · `B1_Y3ABS` · `B1_ALONE` (있는 것만 · `facts.json`)", ""]
    if O:
        o, n_ = O["own"], O["near"]
        L += [f"## 자사 관점 · {own}",
              f"- 순위 OWN_RANK {fv('OWN_RANK')}" + (f"(표기 합산 기준 {fv(o['code'] + '_RANK_HI')})" if o["flip"] else "") + f" · 증감률 {fv(o['code'] + '_YOY')}(절대 {fv(o['code'] + '_ABS')}) · 품목과의 차이 {fv(o['code'] + '_GAP')}"]
        if n_:
            L.append(f"- 검색량이 가장 가까운 경쟁 브랜드 {n_['name']}({n_['code']}) · 차이 OWN_GAP {fv('OWN_GAP')}"
                     + (f" · 전년 OWN_GAP_LY {fv('OWN_GAP_LY')} → 최근 OWN_GAP_NOW {fv('OWN_GAP_NOW')}(OWN_GAP_CHG {fv('OWN_GAP_CHG')} · 음수면 좁혀짐)" if "OWN_GAP_LY" in f else " · 전년 차이는 계산하지 못함"))
        if O["near_hi"]:
            L.append(f"- 표기를 모두 더해 세면 가장 가까운 브랜드는 {O['near_hi']['name']}({O['near_hi']['code']}) · 차이 OWN_GAP_HI {fv('OWN_GAP_HI')} · «가장 가까운»에는 세는 기준을 붙여 쓴다")
        L.append("")
    else:
        L += ["## 자사 관점", "- 생략 · 자사 브랜드를 받지 않았다(`--own 브랜드` 또는 `--context context.json` 으로 준다).", ""]
    L += [f"## 품목과 다르게 움직이는 브랜드 후보 [가정: 증감률이 품목보다 {FASTER_PP:g}%p 이상 높음 · 방향 반대(크기 {OPPOSITE_MIN:g}% 이상) · 순위 {RANK_MOVE}계단 이상 이동 · "
          f"품목 안 비중 {SHARE_PP:g}%p 이상 변화 · 품목 증감의 {DRIVER_SHARE:.0%} 이상 · 자사와 가장 가까운 경쟁 브랜드의 차이가 전년 차이의 {OWN_GAP_MOVE:.0%} 이상 변화]"]
    L += [f"- **{k['id']}** {k['brand']}{' (자사)' if k.get('own') else ''} · {KIND_LABEL[k['kind']]}: {k['text']} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "")
          for k in D["cands"]] or ["- 후보 없음 · 브랜드가 품목과 같이 움직인다."]
    L += ["", "## 읽을 때 주의",
          f"- 표기를 모두 더해 세면 순위가 달라지는 브랜드: {', '.join(S.get('rank_flips') or []) or '없음'} · 이 브랜드의 순위를 단정하지 않는다",
          f"- 전년 검색량이 작거나 빈 달이 있어 증감률을 내지 않은 브랜드: {', '.join(D['gated']) or '없음'} · 답 · 헤드라인의 주어로 쓰지 않는다",
          f"- 세 해 흐름을 계산하지 못한 브랜드: {', '.join(S.get('chg3y_unavailable') or []) or '없음'}",
          f"- 별칭 누락 의심: {'있음 · 브랜드 없는 검색의 비중은 판정 보류' if D['sus'] else '없음'}",
          *([f"- **결론에 닿는 표기 문제**: {' · '.join(D['key_flip'])} · 자사나 견줄 상대의 순위가 세는 기준에 따라 달라진다. 답(lede)에 세는 기준(«보수 기준»)을 붙여 쓴다 · "
             "`assemble`은 `--spelling both`(두 기준을 답에 나란히) 또는 `--spelling conservative --spelling-by <확인한 사람>`(다른 검색임을 확인) 없이는 조립하지 않는다"]
            if D["key_flip"] else []),
          f"- 할 일의 `target` 으로 쓸 수 있는 이름: {' · '.join(D['targets'])}"]
    (out / "brief.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "candidates.json").write_text(json.dumps(D["cands"], ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = {"thesis": {"text": f"전략적 핵심 판단 한 문장({THESIS_MAX}자 이하 · 합쇼체) · 무엇을 어디에 하는지만", "tag": "(선택 · 가설일 때) 가설 기반 파일럿 · 사내 지표 검증",
                      "points": ["(선택 · 셋까지) 근거 수치 한 줄(합쇼체) · {{B3_ABS}} 처럼"]},
           "exec_summary": {"situation": ["대상 + 수치 + 판정 명사(개조식 · 셋까지) · 예: «호카» 12개월 증감 {{B3_ABS}} 품목 대비 빠른 증가"],
                            "action": ["(선택 · 비우면 스크립트가 첫 실행 과제로 채움)"], "risks": ["(선택 · 비우면 스크립트가 위험에서 채움)"]},
           "slide_title": f"(선택) PPT 한 장 제목 한 줄({SLIDE_TITLE_MAX}자 이하) · 비우면 thesis.text",
           "lede": "결론 한 문장(합쇼체) · 사실(수치 + 비교 기준) → 해석 → «따라서 … 권합니다»",
           "headings": {"summary": "핵심 그림이 말하는 결론 한 줄(답 문장과 다르게 · 줄표 없이 · 합쇼체)"},
           "support": ["답을 받치는 사실 2~3줄(합쇼체) · 숫자 칩(C_VOL · C_ABS · C_YOY · NB_SHARE)과 겹치지 않게 브랜드 사실로"],
           "messages": [{"about": ["K1"], "head": f"결론 한 줄({HEAD_MAX}자 이하 · 합쇼체)", "points": [f"수치 + 비교 기준 한 줄({POINT_MAX}자 이하 · 셋까지) · {{{{B3_YOY}}}}(절대 {{{{B3_ABS}}}}) 처럼"],
                         "so_what": f"따라서 무엇을 뜻하는지 · 실행 과제와 이어서({SO_WHAT_MAX}자 이하) (해석)"},
                        {"about": ["total"], "head": "(하나까지) 품목 기준 메시지", "points": ["…", "…"], "so_what": "… (가설)"}],
           "implication": {"html": "먼저 검토할 방향 · …을 권합니다.", "unreviewed": ["판매 · 재고 · 가격", "제작 · 매체 비용"]},
           "actions": [{"id": "A1", "title": f"대상 + 조치 + 파일럿({TITLE_MAX}자 이하 명사구 · 날짜 없이 · 먼저 할 일부터)", "target": "브랜드 이름 · 품목 · 브랜드 없는 검색 중 하나", "why": "근거 한 줄(명사형)",
                        "metric": "측정 지표(명사형)", "baseline": "(선택) 측정 지표의 지금 값 · 비우면 «사내 지표 기준값 입력»으로 표시", "expand": "확대 조건(명사형 · «… 경우 단계적 확대»)", "stop": "중단 조건(명사형 · «… 경우 현행으로 원복»)"}],
           "risks": ["(선택) 이 분석만의 위험(합쇼체) · 공통 위험은 스크립트가 붙인다"],
           "next_questions": [{"q": f"(선택) 관련 질문 칩 · «?»로 끝나는 {QUESTION_MAX}자 이하 · 판단할 핵심어를 **굵게** · 데이터를 받는 방식은 how 로", "how": "검증 방법", "cost": "비용",
                               "branches": [{"if": "결과 1", "then": "어느 실행 과제가 어떻게 바뀌는지(«A1 실행 순서 유지»)"}, {"if": "결과 2", "then": "«A1 파일럿 대상을 … 로 교체»"}],
                               "skill": "(선택) 다른 스킬이 하는 일이면 스킬 폴더 이름", "pass": [{"label": "(선택) 인계 항목", "value": "값"}]}]}
    (out / "analysis.template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"해석 입력 → {out / 'brief.md'} · 사실 {len(f)}개 · 품목과 다르게 움직이는 브랜드 후보 {len(D['cands'])}개 → candidates.json · 작성 틀 → analysis.template.json"
          + (f" · 자사 {own}" if own else " · 자사 브랜드 없음(자사 관점 생략)"))
    return 0


# ───────────────────────── 해석 검사 — 공통(analysis_gate) + 이 스킬 고유
def text_units(an):
    """(자리, 글) — 고유 검사가 보는 해석 글 칸."""
    th = an.get("thesis") if isinstance(an.get("thesis"), dict) else {"text": an.get("thesis")}
    ex = an.get("exec_summary") or {}
    out = [("thesis.text", th.get("text")), ("thesis.tag", th.get("tag"))] + [(f"thesis.points[{i}]", x) for i, x in enumerate(th.get("points") or [], 1)]
    out += [(f"exec_summary.{k}[{i}]", x) for k in ("situation", "action", "risks") for i, x in enumerate(ex.get(k) or [], 1)]
    out += [("slide_title", an.get("slide_title"))]
    out += [("lede", an.get("lede")), ("headings.summary", (an.get("headings") or {}).get("summary"))]
    out += [(f"support[{i}]", x) for i, x in enumerate(an.get("support") or [], 1)]
    for i, m in enumerate(an.get("messages") or [], 1):
        out += [(f"messages[{i}].head", m.get("head")), (f"messages[{i}].so_what", m.get("so_what"))]
        out += [(f"messages[{i}].points[{j}]", p) for j, p in enumerate(m.get("points") or [], 1)]
    out.append(("implication", (an.get("implication") or {}).get("html")))
    for x in an.get("actions") or []:
        out += [(f"{x.get('id')}.{k}", x.get(k)) for k in ("title", "why", "metric", "expand", "stop")]
    out += [(f"risks[{i}]", x) for i, x in enumerate(an.get("risks") or [], 1)]
    for i, q in enumerate(an.get("next_questions") or [], 1):
        out += [(f"next_questions[{i}].q", q.get("q"))] + [(f"next_questions[{i}].then", b.get("then")) for b in q.get("branches") or []]
    return [(w, G.plain(t)) for w, t in out if t]


def check_skill(an, D):
    errs = []
    need = lambda ok, msg: errs.append(msg) if not ok else None
    units = text_units(an)
    own, facts, direction = D["own"], D["facts"], D["direction"]
    for w, t in units:
        hit = [x for x in SHARE_WORDS if x in t]
        need(not hit, f"{w}: «점유»를 쓰지 않는다 · 검색량 기준 비중은 «검색량 기준 비중»으로 쓴다")
        # 방향어와 부호 — 한 구절에 든 증감 사실의 부호가 모두 방향어와 반대면 막는다
        for clause in re.split(r"(?:[,;·]|이고|이며|지만|는데|으나)\s", t):
            signs = {direction[f] for f in G.refs_in(clause) if f in direction}
            up, down = bool(UP_WORDS.search(clause)), bool(DOWN_WORDS.search(clause))
            if len(signs) == 1 and up != down:
                need(not (up and signs == {-1}), f"{w}: 값은 줄었는데 «는다 · 오른다»로 썼다 · «{clause.strip()[:30]}»")
                need(not (down and signs == {1}), f"{w}: 값은 늘었는데 «준다 · 내린다»로 썼다 · «{clause.strip()[:30]}»")
    errs += check_voice(an, facts)
    for w, t in [u for u in units if u[0].startswith(("risks", "next_questions")) and u[0].endswith(("]", ".q"))]:
        need(G.POLITE.search(t), f"{w}: 위험 · 다음 질문은 합쇼체로 끝낸다 · «{t[-14:]}»")
    heads = [(w, t) for w, t in units if w in ("lede", "headings.summary") or w.endswith((".head", ".title"))]
    for w, t in heads:
        g = [b for b in D["gated"] if b in t]
        need(not g, f"{w}: 전년 검색량이 작아 증감률을 내지 않은 브랜드({' · '.join(g)})를 답 · 헤드라인 · 할 일의 주어로 쓰지 않는다")
    comp = [s for s in D["B"] if s["yoy"] is not None]
    names = [s["name"] for s in D["B"]]
    if comp:
        top_p = max(comp, key=lambda s: s["yoy"])["name"]
        top_a = max(comp, key=lambda s: s["abs"] or 0)["name"]
        for w, t in units:
            named = [b for b in names if b in t]
            if named and FASTEST.search(t):
                need(top_p in named, f"{w}: «가장 빠르게»의 주어가 증감률 1위({top_p})가 아니다")
            if named and MOST_ABS.search(t):
                need(top_a in named, f"{w}: «가장 많이»의 주어가 절대 증감 1위({top_a})가 아니다")
    if D["hold"]:
        for w, t in [(w, x) for w, x in [("lede", an.get("lede")), ("headings.summary", (an.get("headings") or {}).get("summary"))]
                     + [(f"messages[{i}].{k}", m.get(k)) for i, m in enumerate(an.get("messages") or [], 1) for k in ("head", "so_what")]
                     + [(f"{x.get('id')}.{k}", x.get(k)) for x in an.get("actions") or [] for k in ("title", "why")]]:
            bad = sorted(G.refs_in(str(t or "")) & D["hold"])
            need(not bad, f"{w}: 별칭 누락 의심으로 판정을 보류한 사실({' · '.join(bad)})을 답 · 헤드라인 · 그래서 · 할 일에 쓰지 않는다")
        need(not any(x.get("target") == NONBRAND for x in an.get("actions") or []), "별칭 누락 의심이 있는 동안 «브랜드 없는 검색»을 할 일의 대상으로 두지 않는다")
    acts = an.get("actions") or []
    if D["key_flip"]:
        need(any(x in G.plain(an.get("lede")) for x in ("보수 기준", "표기")),
             f"lede: 자사 · 견줄 상대({' · '.join(D['key_flip'])})의 순위가 세는 기준에 따라 달라진다 · 답에 세는 기준(«보수 기준»)을 붙여 쓴다")
    if own:
        need(own in G.plain(an.get("lede")) or "자사" in G.plain(an.get("lede")), f"lede: 자사({own})를 받았다 · 답이 자사의 결정에 닿아야 한다(자사 이름 또는 «자사»)")
        need(any(x.get("target") == own for x in acts), f"actions: 자사({own})를 대상으로 한 할 일이 하나 이상 있어야 한다")
    else:
        for w, t in units:
            need("자사" not in t and "우리 브랜드" not in t, f"{w}: 자사 브랜드를 받지 않았다 · «자사»를 지어내지 않는다")
    return [e for e in errs if e]


# 컨설팅 리포트 문체(consulting-voice.md) — 쓰지 않는 말 → 쓰는 말
VOICE_WORDS = (("열두 달", "12개월"), ("석 달", "3개월"), ("여섯 달", "6개월"), ("시험", "파일럿"), ("늘리기", "확대 조건"), ("넓히기", "확대 조건"),
               ("멈추기", "중단 조건"), ("그래서", "따라서"), ("받은 경로", "조회 표본"), ("다시 잡", "재설정"), ("다시 세", "재집계"),
               ("지켜보", "모니터링"), ("견줄 상대", "벤치마크 경쟁사"), ("우리", "자사"), ("몫", "비율"), ("해석 단계", "분석가 해석"),
               ("기록 없음", "미반영"), ("차감", "누적 정산"), ("즉시", "현행으로 원복(시기 표현 금지)"))
HEDGE = re.compile(r"기준으로|계산됩니다|로 보입니다|일 수 있|추정|\[")      # 결론 머리에 넣지 않는 단서 · 방법 설명


def screen_len(t, facts):
    """화면 글자 수 — 사실 ID 를 화면 값(단위 · 부호 포함)으로 바꾼 길이(렌더러의 문안 길이 점검과 같은 셈)."""
    import render_report as RR                                 # 공유 렌더러의 표기 함수만 빌린다
    return len(RR.plain(t, facts))


def check_voice(an, facts):
    """핵심 판단 · 경영진 요약 · 인사이트 길이와 어휘 — consulting-voice.md §2 · §3."""
    errs = []
    need = lambda ok, msg: errs.append(msg) if not ok else None
    th = an.get("thesis")
    th = th if isinstance(th, dict) else {"text": th}
    tt = G.plain(th.get("text"))
    need(tt, "thesis.text 가 비었다 · 전략적 핵심 판단 한 문장(무엇을 · 어디에)을 쓴다")
    if tt:
        need(screen_len(tt, facts) <= THESIS_MAX, f"thesis.text 는 {THESIS_MAX}자 이하 · 받은 {screen_len(tt, facts)}자 · 단서는 tag 로, 근거는 points 로")
        need(G.POLITE.search(tt) and len(re.findall(r"[.?!](?:\s|$)", tt)) <= 1, "thesis.text 는 합쇼체 한 문장")
        need(not re.search(r"지만|이나 |가설|추정", tt), "thesis.text 에 단서(«…지만» · «가설»)를 넣지 않는다 · tag 로 옮긴다")
    need(len(th.get("points") or []) <= 3, "thesis.points 는 셋까지")
    import render_report as RR
    clash = [m.group(0) for w, t in text_units(an) for m in RR.SIGN_CLASH.finditer(RR.plain(t or "", facts))]
    need(not clash, f"부호 중복 {list(dict.fromkeys(clash))} · «감소 · 하락 · 축소»와 함께 쓰는 값은 부호 없는 감소폭(…_ABS_DROP)으로")
    ex = an.get("exec_summary") or {}
    need(1 <= len(ex.get("situation") or []) <= 3, "exec_summary.situation 은 1~3줄(개조식 명사형 · 대상 + 수치 + 판정 명사)")
    for k in ("situation", "action", "risks"):
        xs = ex.get(k) or []
        need(len(xs) <= 3, f"exec_summary.{k} 는 셋까지")
        for i, x in enumerate(xs, 1):
            need(not re.search(r"(?:니다|니까|[다요])\s*[.?]?\s*$", G.plain(x)), f"exec_summary.{k}[{i}]: 경영진 요약은 개조식 명사형 · «…입니다»로 끝내지 않는다")
    st = G.plain(an.get("slide_title"))
    need(not st or screen_len(st, facts) <= SLIDE_TITLE_MAX, f"slide_title 은 한 줄 {SLIDE_TITLE_MAX}자 이하")
    for i, m in enumerate(an.get("messages") or [], 1):
        h = G.plain(m.get("head"))
        need(screen_len(h, facts) <= HEAD_MAX, f"messages[{i}].head 는 {HEAD_MAX}자 이하 결론 · 받은 {screen_len(h, facts)}자")
        need(len(G.refs_in(h)) <= 1, f"messages[{i}].head 의 숫자는 하나까지")
        need(not HEDGE.search(h), f"messages[{i}].head 에 단서 · 방법 설명(«기준으로» · «계산됩니다» · [추정])을 넣지 않는다 · 근거 줄이나 note 로")
        pts = m.get("points") or []
        need(len(pts) <= 3, f"messages[{i}].points 는 셋까지 · 받은 {len(pts)}개")
        for j, x in enumerate(pts, 1):
            need(screen_len(x, facts) <= POINT_MAX, f"messages[{i}].points[{j}] 는 {POINT_MAX}자 이하 · 받은 {screen_len(x, facts)}자")
        need(screen_len(m.get("so_what"), facts) <= SO_WHAT_MAX, f"messages[{i}].so_what 은 {SO_WHAT_MAX}자 이하 · 받은 {screen_len(m.get('so_what'), facts)}자")
    for x in an.get("actions") or []:
        need(screen_len(x.get("title"), facts) <= TITLE_MAX, f"{x.get('id')}.title 은 {TITLE_MAX}자 이하 행동 명사구(«대상 + 조치 + 파일럿») · 받은 {screen_len(x.get('title'), facts)}자 · 다음 단계 카드로도 나간다")
    blob = " ".join(G.plain(t) for _, t in text_units(an))
    bad = [f"«{a}»→«{b}»" for a, b in VOICE_WORDS if re.search(re.escape(a) + (r"(?! 캠페인)" if a == "시험" else ""), blob)]
    need(not bad, f"컨설팅 리포트 어휘(consulting-voice.md §2)로 바꾼다: {' · '.join(bad)}")
    need("—" not in blob, "화면 문안에 줄표(—)를 쓰지 않는다")
    for i, q in enumerate(an.get("next_questions") or [], 1):
        qt = G.plain(q.get("q")).replace("**", "")
        need(qt.endswith("?") and screen_len(qt, facts) <= QUESTION_MAX and "**" in str(q.get("q")),
             f"next_questions[{i}].q 는 관련 질문 칩 · «?»로 끝나는 {QUESTION_MAX}자 이하 한 문장 · 판단할 핵심어를 **굵게** · 받은 {screen_len(qt, facts)}자")
        need(not re.search(r"받(?:은|아)|호출|요청한 수|조회하면", G.plain(q.get("q"))), f"next_questions[{i}].q: 데이터를 받는 방식은 how 로 · 질문은 무엇을 판단하는지")
        need(not q.get("pass") or q.get("skill"), f"next_questions[{i}]: 인계 항목(pass)이 있으면 연계 스킬(skill)을 적는다")
    return [e for e in errs if e]


def check_all(an, D):
    errs, strength = G.check_common(an, facts=D["facts"], cands=D["cands"], targets=D["targets"], upper=UPPER, lower=LOWER,
                                    total_ids=D["total_ids"], kpi_ids=D["kpi_ids"], total_quality_ok=not D["sus"])
    if strength or not errs:                                   # 칸이 비어 공통 검사가 일찍 끝났으면 고유 검사를 건너뛴다
        errs = errs + check_skill(an, D)
    return errs, strength


EXTRA_CRITERIA = [
    ("자사", "자사 브랜드가 주어졌으면 답과 할 일이 자사의 결정(무엇을 먼저 바꾸나)에 닿는가 · 주어지지 않았으면 자사를 지어내지 않았는가"),
    ("검색량 기준", "검색량 기준 비중을 점유율 · 시장 점유 · 판매로 쓰지 않았는가 · 세는 방법에 따라 달라지는 순위와 판정을 보류한 값을 단정하지 않았는가"),
]


# ───────────────────────── 검토 과제
def cmd_review_task(a):
    D, out = load_inputs(a)
    S, O = D["S"], D["O"]
    sections = [("품목과 다르게 움직이는 브랜드 후보(스크립트 계산)",
                 [f"- {k['id']} {k['brand']}{' (자사)' if k.get('own') else ''} · {KIND_LABEL[k['kind']]} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "")
                  for k in D["cands"]] or ["- 후보 없음"]),
                ("자사 관점", [f"- 자사 {D['own']} · 검색량이 가장 가까운 경쟁 브랜드(보수 기준) {O['near']['name'] if O['near'] else '없음'}"
                               + (f" · 표기를 모두 더해 세면 {O['near_hi']['name']}" if O.get("near_hi") else "")] if O else
                 ["- 자사 브랜드를 받지 않았다 · 자사 관점은 생략이 맞다"]),
                ("읽을 때 주의",
                 [f"- 표기를 모두 더해 세면 순위가 달라지는 브랜드: {', '.join(S.get('rank_flips') or []) or '없음'}",
                  f"- 전년 검색량이 작거나 빈 달이 있어 증감률을 내지 않은 브랜드: {', '.join(D['gated']) or '없음'}",
                  f"- 세 해 흐름을 계산하지 못한 브랜드: {', '.join(S.get('chg3y_unavailable') or []) or '없음'}",
                  f"- 별칭 누락 의심: {'있음 · 브랜드 없는 검색의 비중은 판정 보류' if D['sus'] else '없음'}",
                  "- 브랜드 코드 Bn 의 n 은 12개월 검색량 순위(보수 기준)다 · 사실 ID 는 한 장에서 값(단위 · 부호 포함)으로 바뀌어 나온다"])]
    f = G.write_review_task(out, a.analysis, title=f"{D['genre']} 브랜드 검색 순위 한 장의 해석", crit=G.criteria(UPPER, LOWER, EXTRA_CRITERIA),
                            facts=D["facts"], sections=sections)
    print(f"검토 과제 → {f} · 쓰지 않은 검토자에게 넘긴다. 판정은 `build_report.py review … --verdict PASS|REVISE --by <검토자>` 로 기록")
    return 0


# ───────────────────────── assemble
def cmd_assemble(a):
    D, out = load_inputs(a)
    an = json.loads(pathlib.Path(a.analysis).read_text(encoding="utf-8"))
    errs, strength = check_all(an, D)
    if errs:
        print("✗ 해석(analysis.json)을 고친 뒤 다시 조립한다:\n" + "\n".join(f"  - {e}" for e in errs), file=sys.stderr)
        return 1
    rv = G.review_state(out, a.analysis)
    passed = bool(rv and rv["verdict"] == "PASS")
    if a.require_review and not passed:
        print("✗ 쓰지 않은 검토자의 PASS 기록이 없다(해석을 고쳤으면 다시 검토받는다) · `review-task` → 검토 → `review`", file=sys.stderr)
        return 1
    S, W, genre, facts, own = D["S"], D["W"], D["genre"], D["facts"], D["own"]
    dic = S.get("dictionary") or {}
    O, kf, spell_line, spell_note = D["O"], D["key_flip"], "", ""
    if kf and not a.spelling:
        print(f"✗ 결정 필요 · 자사나 견줄 상대({' · '.join(kf)})의 순위가 세는 기준(보수 기준 / 표기 합산)에 따라 달라진다. 하나를 골라 다시 조립한다:\n"
              "  - `--spelling both` · 어느 기준이 맞는지 확인 전 · 답 카드에 두 기준의 결론을 나란히 적는다\n"
              "  - `--spelling conservative --spelling-by <확인한 사람>` · 표기가 다른 검색어가 서로 다른 검색임을 사전 담당자가 확인했다 · 보수 기준으로 확정한다\n"
              "  표기가 같은 검색으로 확인되면 `--spelling both`로 두고 답(lede)을 표기 합산 기준으로 다시 쓴 뒤 검토받는다", file=sys.stderr)
        return 1
    if kf and a.spelling == "conservative" and not (a.spelling_by or "").strip():
        print("✗ `--spelling conservative`는 확인한 사람(`--spelling-by`)을 함께 적는다 · 확인 전이면 `--spelling both`", file=sys.stderr)
        return 1
    if kf and a.spelling == "both":
        o, n_, nh = O["own"], O["near"], O["near_hi"]
        bits = ([f"자사 {own}의 순위는 {ref_(o['code'] + '_RANK_HI')}(보수 기준 {ref_('OWN_RANK')})"] if o["flip"] else [])
        if nh:
            bits.append(f"검색량이 가장 가까운 브랜드는 {n_['name']} 대신 {nh['name']}(차이 {ref_('OWN_GAP_HI')})")
        elif n_ and n_["flip"]:
            bits.append(f"견줄 상대 {n_['name']}의 순위는 {ref_(n_['code'] + '_RANK_HI')}(보수 기준 {ref_(n_['code'] + '_RANK')})")
        spell_line = "<br><b>세는 기준에 따라 달라지는 결론</b> 표기를 모두 더해 세면 " + "입니다. ".join(bits) + "입니다. 어느 기준이 맞는지는 확인 전입니다."
        spell_note = " 자사와 견줄 상대의 순위는 세는 기준에 따라 달라져 답에 두 기준을 함께 적었습니다."
    elif kf:
        by = a.spelling_by.strip()
        D["risks"] = [x for x in D["risks"] if not x.startswith("표기를 모두 더해 세면 순위가 달라지는")] + [
            f"표기를 모두 더해 세면 순위가 달라지는 브랜드({', '.join(S['rank_flips'])})는 표기가 다른 검색어가 서로 다른 검색임을 확인해 보수 기준으로 확정했습니다(확인 {by})."]
        D["questions"] = [q for q in D["questions"] if not q["q"].startswith("표기 합산 시 순위가 바뀐")]
    a_own_example = bool(own and getattr(a, "own_example", False))
    cmap = {k["id"]: k for k in D["cands"]}
    messages = []
    for i, m in enumerate(an["messages"], 1):
        ks = [cmap[x] for x in m["about"] if x in cmap]
        note = strength_note(ks) if ks else "품목 합계 기준 · 전년 대비 비교만"
        messages.append({"type": "message", "id": f"M{i}", "head": m["head"], "points": m["points"], "so_what": m["so_what"], "strength": strength[i], "note": note})
    tasks = []
    for i, x in enumerate(an["actions"], 1):
        tg = x["target"]
        tasks.append({"id": x["id"], "title": x["title"], "owner": f"{i}순위 · {x.get('owner') or OWNER}", "why": x["why"],
                      "kpi": {"metric": x["metric"], "baseline": str(x.get("baseline") or "").strip(), "rule": f"확대: {x['expand']} · 중단: {x['stop']}"},
                      **({"keywords": [f"{tg} {genre}"]} if tg in D["by_name"] else {})})
    first = an["actions"][0]
    fill = lambda q: {**q, "branches": [{**b, "then": str(b.get("then") or "").replace("{A}", first["id"])} for b in q.get("branches") or []]}
    th = an["thesis"] if isinstance(an["thesis"], dict) else {"text": an["thesis"]}
    exa = an.get("exec_summary") or {}
    o1 = tasks[0]["owner"].split(" · ", 1)
    exec_summary = {"situation": list(exa.get("situation") or []),
                    "action": list(exa.get("action") or [f"{first['id']} {first['title']}", f"{o1[0]} · 담당 {o1[-1].removesuffix(' 담당')}(제안)", f"확대 기준: {first['expand']}"]),
                    "risks": list(exa.get("risks") or D["risk_nouns"][:3])}
    slide = G.plain(an.get("slide_title")) or (G.plain(th.get("text")) if screen_len(th.get("text"), facts) <= SLIDE_TITLE_MAX else "")
    focus = [] if own else list(dict.fromkeys(cmap[x]["brand"] for x in an["messages"][0]["about"] if x in cmap))
    summary = [D["ex_vol"]] + ([D["ex_yoy"]] if D["ex_yoy"] else []) + messages + [
        {"type": "implication", "html": an["implication"]["html"], "unreviewed": an["implication"].get("unreviewed") or []},
        {"type": "tasks", "items": tasks},
        {"type": "risks", "items": D["risks"] + [x for x in an.get("risks") or [] if str(x).strip()]},
        {"type": "next", "steps": [" → ".join(f"{x['id']} {x['title']}" for x in an["actions"])],
         "questions": [fill(q) for q in D["questions"] + list(an.get("next_questions") or [])]}]
    gap_txt = ", ".join(D["gated"]) or "없음"
    y3_txt = ", ".join(S.get("chg3y_unavailable") or []) or "없음"
    own_txt = (f"자사 브랜드 {own}" + (" · 예시 설정" if a_own_example else "")) if own else "자사 브랜드 미지정 · 자사 관점 생략"
    alias_txt = "있음" if (S.get("alias_suspect") or D["sus"]) else "없음"
    crit = [("분석 시점", f"기준월 {S['data_ref_month']} · 조회일 {S['queried_at']} · 지연 {S['lag_months']}개월", None),
            ("분석 기간", f"{S['analysis_end_month']}로 끝나는 12개월 기간 3개({W['y2']} · {W['y1']} · {W['y0']})", None),
            ("순위 기준", "12개월 검색량 보수 기준 · 표기만 다른 검색어는 가장 큰 값 하나만 집계", None),
            ("비중 기준", "브랜드 검색 내 비중과 품목 전체 내 비중을 따로 산출", None),
            ("제외 대상", "브랜드명만 검색한 것 · 품목 이름이 없는 브랜드 검색(다른 품목 수요 혼입)", None),
            ("증감률 하한 (가정)", "전년 12개월 검색량이 하한 미만인 브랜드는 증감률 미산출", f"하한 {ref_('GATE')}"),
            ("판정 기준 (가정) · 빠른 증가", "증감률이 품목보다 기준 이상 높은 브랜드", f"기준 {ref_('TH_FAST')}"),
            ("판정 기준 (가정) · 반대 방향", "품목과 증감 방향이 반대이고 증감률 크기가 기준 이상인 브랜드", f"기준 {ref_('TH_OPP')}"),
            ("판정 기준 (가정) · 순위 변화", "전년 순위와 최근 순위가 다른 브랜드", None),
            ("판정 기준 (가정) · 비중 변화", "품목 내 비중 변화가 기준 이상인 브랜드", f"기준 {ref_('TH_SHARE')}"),
            ("판정 기준 (가정) · 증감 주도", "품목 증감 가운데 한 브랜드의 비율이 기준 이상인 브랜드", f"기준 {ref_('TH_DRIVE')}"),
            ("판정 기준 (가정) · 격차 변화", "자사와 가장 가까운 경쟁 브랜드의 격차가 전년 격차 대비 기준 이상 달라진 경우", f"기준 {ref_('TH_OWN')}"),
            ("근거 강도", "최근 3개월의 품목 대비 차이 방향이 12개월과 다르거나 세 해 흐름이 없으면 «낮음»", None),
            ("리스크 기준 (가정)", "품목의 최근 3개월 증감률과 12개월 증감률 차이가 기준 이상이면 리스크에 기재", f"기준 {ref_('TH_RECENT')}"),
            ("작성 분담", "후보 계산은 스크립트 · 메시지와 실행 과제 문장은 분석가 해석 · 판정은 독립 검토자", None),
            ("자사 설정", own_txt, None),
            ("데이터 공백", f"증감률 미산출 브랜드 {gap_txt} · 세 해 흐름 미산출 브랜드 {y3_txt} · 별칭 누락 의심 {alias_txt}",
             f"마지막 달 이상 의심 검색어 {ref_('SUSP')} · 그 달은 집계에서 제외" if "SUSP" in facts else None)]
    appendix = [{"type": "table", "caption": "분석 기준 · 항목별 기준",
                 "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                 "rows": [{"k": k, "v": v, **({"note": n} if n else {})} for k, v, n in crit]},
                G.review_table(rv)]
    if D["sus"]:
        appendix.append({"type": "table", "caption": "별칭 누락 의심 · 브랜드 없는 검색으로 잡혔지만 사전 브랜드와 닮은 검색어",
                         "columns": [{"key": "q", "label": "검색어"}, {"key": "v", "label": "12개월 검색량"}, {"key": "b", "label": "닮은 브랜드"}],
                         "rows": [{"q": x["keyword"], "v": x["volume_12m"], "b": x["near_brand"]} for x in D["sus"][:15]],
                         "meta": {"period": W["y0"], "unit": "건", "method": "품목 이름 앞부분이 사전의 이름 · 별칭 · 모델과 겹치는 검색어",
                                  "source": "검색량 조회 응답(1차 선별 · 월별 조회)", "limits": "의심이며 판정 아님 · 사전을 고쳐 재계산한 뒤 판단 [추정]"}})
    boundary = (f"{genre} 품목의 브랜드별 검색량을 {S['analysis_end_month']}까지 12개월 단위로 집계했습니다. 표기만 다른 검색어는 가장 큰 값 하나만 셌습니다. "
                "비중의 분모는 품목 전체 검색량입니다. 이 자료로는 판매 · 변화 원인 · 기준월 이후 변화를 알 수 없습니다."
                + ((f" 자사 {own}{josa(own, '는/은')} 예시로 둔 설정입니다." if a_own_example else "") if own else " 자사 브랜드를 받지 않아 자사 관점은 생략했습니다.")
                + (" 브랜드 없는 검색의 비중은 별칭 누락 의심으로 판정을 보류했습니다." if D["sus"] else "") + spell_note + G.draft_note(rv))
    kpi_label = {"C_VOL": "품목 12개월 검색량", "C_ABS": "품목 전년 대비 증감", "C_YOY": "품목 전년 대비 증감률",
                 "NB_SHARE": "브랜드 없는 검색 비중" + (" · 판정 보류" if D["sus"] else "")}
    report = {
        "meta": {"title": f"{genre} 브랜드 검색 순위", "subtitle": (f"{a.subtitle_note} · " if a.subtitle_note else "") + f"{S['gl']} · 분석 월 {S['analysis_end_month']}",
                 "skill": "rank-category-brands", "version": skill_version(), "layout": "consulting",
                 "unit": UPPER, "exhibit_level": LOWER, "review": rv["verdict"] if rv else "none", **({"own": own} if own else {}),
                 **({"slide_title": slide} if slide else {}), **({"focus": focus} if focus else {})},
        "thesis": {k: v for k, v in (("text", th.get("text")), ("tag", th.get("tag")), ("points", th.get("points"))) if v},
        "exec_summary": exec_summary,
        "basis": {**({"context": {"state": "예시" if a_own_example else "회사", "note": "자사 · 경쟁 · 품목 경계"}} if own and (a_own_example or getattr(a, "context", None)) else {}),
                  "rules": {"assumed": ["증감률을 내는 전년 검색량 하한", "품목보다 빠른 증가 기준", "품목과 반대 방향 기준", "비중 변화 기준", "품목 증감 주도 기준",
                                        "자사와 가장 가까운 경쟁 브랜드의 차이 변화 기준", "최근 3개월 차이 위험 기준"], "company": []},
                  "may_change": ["브랜드 순위(표기 합산 기준)", "품목과 다르게 움직이는 브랜드 후보와 근거 강도"] + (["자사와 가장 가까운 경쟁 브랜드"] if own else [])},
        "boundary": boundary,
        "lede_html": f"{an['lede']}<br><b>먼저 할 일</b> {first['id']} · {first['title']}{spell_line}",
        "support": an["support"],
        "kpis": [{"fact": f, "label": kpi_label[f]} for f in D["kpi_ids"]],
        "scope": {"collected_at": S["queried_at"], "latest_month": S["analysis_end_month"], "gl": S["gl"],
                  "selection": "브랜드 사전의 정식명 · 별칭 · 모델 이름에 품목 이름을 붙인 검색어"
                               + (f" · 브랜드 {dic['brands']}개 · 브랜드당 모델 이름 {dic['variants_min']}개" + (f"~{dic['variants_max']}개" if dic['variants_max'] != dic['variants_min'] else "") if dic else ""),
                  "missing": "빈 달은 0으로 채우지 않음 · 빈 달이 있는 검색어는 해당 비교에서 제외",
                  "excluded": "브랜드명만 검색한 것 · 품목 이름이 없는 브랜드 검색 · 사전의 제외 규칙 · 중복 검색어",
                  "windows": {"최근 12개월": W["y0"], "전년 12개월": W["y1"], "2년 전 12개월": W["y2"], "최근 3개월": W["l3"]}},
        "facts": facts,
        "provenance": {"calls": [{k: (plain_params(v) if k == "params" else v) for k, v in c.items() if k != "data_type"} for c in D["calls"]], "currency": "크레딧",
                       **({"estimate": a.estimate} if a.estimate is not None else {})},
        "sections": [
            {"kind": "summary", "title": an["headings"]["summary"], "blocks": summary},
            {"kind": "trend", "title": "브랜드별 전년 대비 표와 세 해 흐름", "fold": True, "blocks": [D["table_yoy"]] + ([D["line3"]] if D["line3"] else [])},
            {"kind": "structure", "title": "검색량 기준 비중 · 고객층별 순위 · 품목과 다르게 움직이는 브랜드 후보", "fold": True,
             "blocks": D["struct"] + ([D["table_cand"]] if D["cands"] else [])},
            {"kind": "appendix", "title": "집계 규칙 · 후보 기준 · 검토 기록 · 호출 기록", "blocks": appendix}]}
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report.json · 사실 {len(facts)}개 · 메시지 {len(messages)}개 · 할 일 {len(tasks)}개 · 호출 {len(D['calls'])}건 · "
          f"독립 검토 {'통과' if passed else '기록 없음(초안 표시)' if not rv else rv['verdict']} → {a.out}")
    print(f"다음: python3 scripts/render_report.py {a.out} -o report.html")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, analysis=False):
        p.add_argument("result", help="out/rank_summary_<category>.json (rank_brands.py 의 요약 · 같은 폴더의 CSV 를 함께 읽는다)")
        p.add_argument("--ledger", required=True, help="log_call.py 가 쓴 호출 원장(ledger.jsonl)")
        p.add_argument("--own", help="자사 브랜드(브랜드 사전의 정식 이름). 없으면 자사 관점을 생략하고 한 장에 그렇게 적는다")
        p.add_argument("--context", help="맥락 파일(context.json) · brands.ours 중 순위에 오른 첫 브랜드를 자사로 쓴다(--own 이 먼저)")
        if analysis:
            p.add_argument("--analysis", required=True)
        return p
    common(sub.add_parser("brief", help="해석 입력 · 사실 · 후보 · 작성 틀"))
    G.add_review_args(sub, common)
    p = common(sub.add_parser("assemble", help="해석 검사 + report.json"), True)
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--estimate", type=float, help="호출 전 안내한 견적(1 × K1 + 10 × K2)")
    p.add_argument("--subtitle-note", default="", help="부제 앞에 붙일 표시 · 합성 픽스처로 만든 결과는 «합성 픽스처 예시(assets/fixtures) · 실제 시장 값 아님»")
    p.add_argument("--own-example", action="store_true", help="자사 브랜드가 예시로 둔 설정일 때 · 첫 화면 경계 문장과 부록에 그렇게 적는다")
    p.add_argument("--spelling", choices=["both", "conservative"],
                   help="자사 · 견줄 상대의 순위가 세는 기준에 따라 달라질 때 필수 · both = 확인 전(답에 두 기준 병기) · conservative = 다른 검색임을 확인(보수 기준 확정)")
    p.add_argument("--spelling-by", default="", help="--spelling conservative 일 때 표기를 확인한 사람")
    p.add_argument("--require-review", action="store_true", help="쓰지 않은 검토자의 PASS 기록이 없으면 조립하지 않는다")
    a = ap.parse_args()
    return {"brief": cmd_brief, "review-task": cmd_review_task, "review": G.cmd_review, "review-cycle": G.cmd_review_cycle, "assemble": cmd_assemble}[a.cmd](a)


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
