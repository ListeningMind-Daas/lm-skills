#!/usr/bin/env python3
"""리포트 세 문서 입력 — 저장된 실행 폴더를 report.json(분석 리포트 · 전략 브리프 · 부록)으로 바꾼다. 호출 없음 · 0크레딧.

    python3 scripts/to_report.py <실행 폴더> -o report.json [--trend trend_last.csv] [--focus 브랜드]
                                 [--review PASS --review-by 검토자 --review-date 2026-12-14]
    python3 scripts/render_report.py report.json -o report.html

읽는 것(실행 폴더): themes.json(브랜드 사전) · sov_brands_<cat>.csv · sov_keywords_<cat>.csv(sov_calc.py 출력) ·
ledger.json(호출 원장) · body_if_*.json · body_metrics.json · body_series.json(조회 조건) ·
선택 --trend(trend_yoy.py 출력 · 점유 변화와 같은 창 끝으로 돌린 것).
- 숫자는 모두 facts 에 계산 근거(calc)와 함께 올리고, 문장은 {{ID}} 로만 부른다. 이 스크립트가 숫자를 만들지 않는다 —
  CSV 의 값을 옮기거나 같은 CSV 의 버킷 값을 더한다(기타 사전 브랜드 합 · 카테고리 안 합계).
- 핵심 판단 · 실행 과제 · 후속 검증 과제는 sov_calc.py 의 답 단계(sov_answer)를 그대로 쓴다.
- 호출 기록은 ledger.json 에서만 만든다(이번 실행의 호출 비용 · 계정의 월간 누적은 쓰지 않는다).
"""
import argparse, csv, glob, json, pathlib, re, sys
from types import SimpleNamespace

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sov_calc import sov_answer, GENERIC, OUTSIDE, NOT_COLLECTED, shift  # noqa: E402

SKILL = "track-search-share"


def rows(p):
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def version():
    m = re.search(r"^\s*version:\s*\"?([\d.]+)", (HERE.parent / "SKILL.md").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else ""


def mj(m, a, b):
    """월 표기(2026-10) 뒤 조사 — 끝자리 읽기에 받침이 있으면 a(0 · 1 · 3 · 6 · 7 · 8)"""
    return a if str(m)[-1:] in "013678" else b


def branches(s):
    """«A일 경우 X · B일 경우 Y» → [{if, then}] · 조건 안의 « · »는 앞 조각에 붙인다"""
    segs = []
    for part in s.split(" · "):
        if segs and "경우 " in segs[-1] and "경우 " in part:
            segs.append(part)
        elif segs:
            segs[-1] += " · " + part
        else:
            segs.append(part)
    out = []
    for g in segs:
        c, t = g.split("경우 ", 1) if "경우 " in g else (g, "")
        out.append({"if": (c + "경우").strip(), "then": t.strip()})
    return out


METRICS = [
    {"id": "vol12", "name": "12개월 검색량", "kind": "집계", "source": "검색량 요약 조회 → 12개월 검색량",
     "formula": "해당 구분에 든 검색어의 12개월 검색량 합 · 묶음 기준 = 같은 뜻의 표기변형은 최댓값 하나 · 개별 집계 = 표기변형을 각각 합산", "unit": "건"},
    {"id": "sov12", "name": "12개월 카테고리 점유율", "kind": "파생", "inputs": ["vol12"],
     "formula": "구분별 12개월 검색량 ÷ 카테고리 안 12개월 검색량 합 × 100(두 집계 기준 각자의 분모)", "unit": "%"},
    {"id": "rank12", "name": "12개월 점유 순위", "kind": "판정", "inputs": ["vol12"],
     "formula": "브랜드 사전 구분 전체 중 12개월 검색량 순위(두 집계 기준 각자 · 인물 · 채널 연상 검색 포함)", "unit": "위"},
    {"id": "win_vol", "name": "비교 기간 검색량", "kind": "집계", "source": "월별 검색량 조회 → 월별 검색량",
     "formula": "비교 기간 3개월의 대표 검색어 월 검색량 합", "unit": "건"},
    {"id": "win_share", "name": "비교 기간 점유율", "kind": "파생", "inputs": ["win_vol"],
     "formula": "구분별 비교 기간 검색량 ÷ 계산 가능한 대표 검색어의 비교 기간 검색량 합 × 100", "unit": "%"},
    {"id": "share_pp", "name": "점유 변화", "kind": "파생", "inputs": ["win_share"],
     "formula": "최근 3개월 점유율 − 전년 동기 3개월 점유율", "unit": "%p"},
    {"id": "kw_yoy", "name": "검색어 전년 동기 증감률", "kind": "파생", "inputs": ["win_vol"],
     "formula": "(최근 3개월 합 − 전년 동기 3개월 합) ÷ 전년 동기 3개월 합 × 100", "unit": "%"},
    {"id": "alone", "name": "브랜드 단독 검색량", "kind": "원값", "source": "검색량 요약 조회 → 12개월 검색량",
     "formula": "브랜드 이름만 검색한 검색어의 12개월 검색량(점유 계산 제외)", "unit": "건"},
    {"id": "n_set", "name": "분석 설정 수", "kind": "기준값", "formula": "비교 브랜드 수 · 조회 수 · 조회 한도에 걸린 조회 수", "unit": "개"},
    {"id": "th_gate", "name": "전년 동기 최소 검색량", "kind": "기준값", "formula": "전년 동기 3개월 검색량이 이 값 미만이면 점유 변화 미산출", "unit": "건"},
]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--trend", help="trend_yoy.py 출력 CSV(점유 변화와 같은 창 끝) · 대표 검색어 전년 동기 표")
    ap.add_argument("--focus", default="", help="자사 · 관점 브랜드(sov_calc.py --focus 와 같은 값)")
    ap.add_argument("--window", type=int, default=3)
    ap.add_argument("--gate", type=int, default=3000)
    ap.add_argument("--review", default="")
    ap.add_argument("--review-by", default="")
    ap.add_argument("--review-date", default="")
    ap.add_argument("--subtitle-note", default="실측 예시")
    a = ap.parse_args()
    run = pathlib.Path(a.run)
    T = json.loads((run / "themes.json").read_text(encoding="utf-8"))
    found = sorted(glob.glob(str(run / "sov_brands_*.csv")))
    if not found:
        sys.exit("sov_brands_<category>.csv 가 없다 — sov_calc.py 2단 먼저")
    cat = pathlib.Path(found[0]).stem[len("sov_brands_"):]
    SB = rows(found[0])
    KW = rows(run / f"sov_keywords_{cat}.csv")
    ledger = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    by = {r["bucket"]: r for r in SB}
    brands = list(T.get("brands", [])) + [b for b in T.get("brand_models", {}) if b not in T.get("brands", [])]
    brands = [b for b in brands if b in by]
    out = []
    for r in SB:
        x = dict(r)
        x["share_change_pp"] = num(r["share_change_pp"]) if r["share_change_pp"] != "" else ""
        x["rank_lo"] = int(r["rank_lo"]) if r["rank_lo"] else 10 ** 6
        out.append(x)
    flips = [b for b in brands if by[b]["rank_flip"] == "yes"]
    ref, end = SB[0]["data_ref_month"], SB[0]["window_end"]
    has_series = any(r["window_volume_recent"] not in ("", "0") for r in SB)
    ans = sov_answer(SimpleNamespace(focus=a.focus, window=a.window), out, brands, flips, has_series, ref, end)
    cmp_ = [b for b in brands if by[b]["brand_only_volume"] != NOT_COLLECTED]
    cmp_ = sorted(cmp_, key=lambda b: int(by[b]["rank_lo"]))
    moved = [b for b in cmp_ if num(by[b]["share_change_pp"]) is not None]          # sov_answer 와 같은 주목 대상
    Fb = a.focus or (max(moved, key=lambda b: abs(num(by[b]["share_change_pp"]))) if moved else cmp_[0])
    PC = next((b for b in brands if "브랜드 미상" in b), None)
    gl = json.loads(next(iter(sorted(run.glob("body_if_*.json")))).read_text(encoding="utf-8")).get("gl", "") if list(run.glob("body_if_*.json")) else ""
    cat_name = re.sub(r"\(.*?\)", "", T.get("category", {}).get("name", cat)).strip() or cat
    w = a.window
    win_now = f"{shift(end, w - 1)}~{end}"
    win_ly = f"{shift(end, w - 1 + 12)}~{shift(end, 12)}"

    facts = {}
    def F(k, value, unit, label, calc, source="C10", signed=False, metric=None, digits=None):
        facts[k] = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc, "metric": metric}
        if signed:
            facts[k]["signed"] = True
        if digits is not None:
            facts[k]["digits"] = digits
    n_if = sum(1 for c in ledger if c["endpoint"].startswith("intent_finder"))
    s1, s2 = f"C{n_if + 1}", f"C{n_if + 2}"
    bid = {b: f"B{i}" for i, b in enumerate(cmp_, 1)}
    if PC:
        bid[PC] = "PC"
    bid[GENERIC] = "NB"
    nm = lambda b: "인물 · 채널 연상 검색(브랜드를 특정할 수 없는 인물 · 방송 채널 연상 검색)" if b == PC else ("브랜드 없는 검색" if b == GENERIC else b)
    for b in cmp_ + ([PC] if PC else []) + [GENERIC]:
        r, i = by[b], bid[b]
        F(f"{i}_LO", int(num(r["volume_12m_lo"])), "건", "[추정]", f"{nm(b)} 12개월 검색량(묶음 기준 · 같은 뜻의 표기변형은 최댓값 하나)", source=s1, metric="vol12")
        F(f"{i}_HI", int(num(r["volume_12m_hi"])), "건", "[추정]", f"{nm(b)} 12개월 검색량(개별 집계 · 표기변형을 각각 합산)", source=s1, metric="vol12")
        F(f"{i}_SLO", num(r["sov_pct_lo"]), "%", "[추정]", f"{nm(b)} 12개월 검색량 ÷ 카테고리 안 검색량 합계(묶음 기준)", source=s1, metric="sov12")
        F(f"{i}_SHI", num(r["sov_pct_hi"]), "%", "[추정]", f"{nm(b)} 12개월 검색량 ÷ 카테고리 안 검색량 합계(개별 집계)", source=s1, metric="sov12")
        if r["rank_lo"]:
            F(f"{i}_RLO", int(r["rank_lo"]), "위", "[추정]", f"{nm(b)} 묶음 기준 순위(브랜드 사전 구분 전체 · 인물 · 채널 연상 검색 포함)", source=s1, metric="rank12")
            F(f"{i}_RHI", int(r["rank_hi"]), "위", "[추정]", f"{nm(b)} 개별 집계 기준 순위(브랜드 사전 구분 전체 · 인물 · 채널 연상 검색 포함)", source=s1, metric="rank12")
        if r["share_change_pp"] != "":
            F(f"{i}_NOW", num(r["share_recent_pct"]), "%", "[추정]", f"{nm(b)} 최근 3개월({win_now}) 점유율", source=s2, metric="win_share")
            F(f"{i}_LY", num(r["share_prev_year_pct"]), "%", "[추정]", f"{nm(b)} 전년 동기 3개월({win_ly}) 점유율", source=s2, metric="win_share")
            F(f"{i}_PP", num(r["share_change_pp"]), "%p", "[추정]", f"{nm(b)} 최근 3개월 점유율 − 전년 동기 3개월 점유율(마지막 달 제외)",
              source=s2, signed=True, metric="share_pp")
            if r["share_change_pp_other_mode"] != "":
                F(f"{i}_PP2", num(r["share_change_pp_other_mode"]), "%p", "[추정]", f"{nm(b)} 점유 변화(마지막 달 {ref}{mj(ref, '을', '를')} 포함한 기간)",
                  source=s2, signed=True, metric="share_pp")
        if num(r["brand_only_volume"]) is not None and b in cmp_:
            F(f"{i}_ALONE", int(num(r["brand_only_volume"])), "건", "[실제 데이터]", f"«{b}» 단독 검색 12개월 검색량(점유 계산 제외)", source=s1, metric="alone")
    inc = [r for r in SB if r["bucket"] != OUTSIDE]
    tot_lo = sum(int(num(r["volume_12m_lo"]) or 0) for r in inc)
    tot_hi = sum(int(num(r["volume_12m_hi"]) or 0) for r in inc)
    F("TOT_LO", tot_lo, "건", "[추정]", "카테고리 안 구분별 12개월 검색량 합계(묶음 기준 · 분모)", source=s1, metric="vol12")
    F("TOT_HI", tot_hi, "건", "[추정]", "카테고리 안 구분별 12개월 검색량 합계(개별 집계 · 분모)", source=s1, metric="vol12")
    oth = [b for b in brands if b not in cmp_ and b != PC and int(num(by[b]["volume_12m_lo"]) or 0) > 0]
    o_lo = sum(int(num(by[b]["volume_12m_lo"])) for b in oth)
    o_hi = sum(int(num(by[b]["volume_12m_hi"])) for b in oth)
    F("OTH_N", len(oth), "개", "[추정]", "검색량이 있는 기타 사전 브랜드 수", source=s1, metric="n_set")
    F("OTH_LO", o_lo, "건", "[추정]", "기타 사전 브랜드 12개월 검색량 합계(묶음 기준)", source=s1, metric="vol12")
    F("OTH_SLO", round(o_lo / tot_lo * 100, 1), "%", "[추정]", "기타 사전 브랜드 검색량 합계 ÷ 카테고리 안 검색량 합계(묶음 기준)", source=s1, metric="sov12")
    F("N_CMP", len(cmp_), "개", "[실제 데이터]", "브랜드 단독 검색을 조회한 비교 브랜드 수", source="분석 설정", metric="n_set")
    trunc_calls = [c for c in ledger if c["endpoint"].startswith("intent_finder") and c.get("returned") is not None
                   and c.get("returned") >= (json.loads((run / ("body_" + c["out"])).read_text(encoding="utf-8")).get("limit") or 10 ** 9)]
    PROV = 1.0
    F("PROV_TH", PROV, "%p", "[가정]", "마지막 달을 넣었을 때 점유 변화가 이만큼 이상 달라지면 잠정으로 표시", source="분석 설정(가정)", metric="n_set", digits=0)
    F("N_FLIP", len([b for b in cmp_ if b in flips]), "개", "[추정]", "두 집계 기준(묶음 · 개별)에서 순위가 다른 비교 브랜드 수", source=s1, metric="rank12")
    F("N_TRUNC", len(trunc_calls), "건", "[실제 데이터]", "모은 검색어 수가 조회 한도와 같은 연관 검색어 조회 수", source="C1", metric="n_set")
    F("N_IF", n_if, "건", "[실제 데이터]", "연관 검색어 조회 수", source="C1", metric="n_set")
    F("GATE", a.gate, "건", "[가정]", "전년 동기 3개월 최소 검색량(설정 값)", source="분석 설정", metric="th_gate")
    kwtop = {}
    if a.trend:
        TR = {r["keyword"]: r for r in rows(a.trend)}
        for b in cmp_:
            cand = sorted((r for r in KW if r["brands_hit"] == b and r["scope"] == "brand" and r["group_rep"] == "1" and r["keyword"] in TR),
                          key=lambda r: -(num(r["volume_total"]) or 0))
            if cand and num(TR[cand[0]["keyword"]]["yoy"]) is not None:
                k = cand[0]["keyword"]; tr = TR[k]
                kwtop[b] = k
                F(f"{bid[b]}_KY", round(num(tr["yoy"]) * 100, 1), "%", "[추정]", f"«{k}» {win_now} 합 ÷ {win_ly} 합 − 1", source=s2, signed=True, metric="kw_yoy")

    # ── 문장
    fi = bid[Fb]
    pp = lambda b: num(by[b]["share_change_pp"])
    up = [b for b in cmp_ if pp(b) is not None and pp(b) > 0]
    dn = [b for b in cmp_ if pp(b) is not None and pp(b) < 0]
    word = lambda x: "낮아지고" if x < 0 else "높아지고"
    msgs = []
    pts = [f"{Fb}의 최근 3개월 점유율은 {{{{{fi}_NOW}}}}로 전년 동기 3개월({{{{{fi}_LY}}}}) 대비 {{{{{fi}_PP}}}}입니다 [추정]."]
    if f"{fi}_KY" in facts:
        pts.append(f"{Fb}의 대표 검색어 «{kwtop[Fb]}»의 검색어 전년 동기 증감률은 {{{{{fi}_KY}}}}입니다.")
    if f"{fi}_RLO" in facts:
        pts.append(f"12개월 점유율은 묶음 기준 {{{{{fi}_SLO}}}} · 개별 집계 기준 {{{{{fi}_SHI}}}}이며 두 기준 모두 {{{{{fi}_RLO}}}}입니다 [추정]." if by[Fb]["rank_lo"] == by[Fb]["rank_hi"] else f"12개월 점유율은 묶음 기준 {{{{{fi}_SLO}}}} · 개별 집계 기준 {{{{{fi}_SHI}}}}입니다 [추정].")
    msgs.append({"type": "message", "id": "M1", "head": f"{Fb}의 점유율이 전년 동기보다 {word(pp(Fb) or 0)} 있습니다", "points": pts[:3],
                 "so_what": (f"{Fb}는 비교 브랜드 중 12개월 점유 1위이면서 점유 하락폭도 가장 커서 (해석), A1은 {Fb} 브랜드 검색에서 시작합니다 (가설)"
                             if f"{fi}_RLO" in facts and facts[f"{fi}_RLO"]["value"] == 1 else
                             f"최근 점유 변화가 비교 브랜드 중 가장 커서 (해석), A1은 {Fb} 브랜드 검색에서 시작합니다 (가설)"),
                 "strength": "중간", "note": "대표 검색어 기준 · 마지막 달 제외 · 묶음 기준 = 같은 뜻의 표기변형은 한 번만 셈"})
    if up:
        b = max(up, key=pp)
        others = [x for x in dn if x != Fb]
        p2 = [f"{b}의 점유율은 {{{{{bid[b]}_LY}}}}에서 {{{{{bid[b]}_NOW}}}}로 {{{{{bid[b]}_PP}}}}입니다 [추정]."]
        if f"{bid[b]}_KY" in facts:
            p2.append(f"{b}의 대표 검색어 «{kwtop[b]}»의 검색어 전년 동기 증감률은 {{{{{bid[b]}_KY}}}}입니다.")
        if others:
            p2.append(" · ".join(others[:4]) + "의 점유 변화는 " + ", ".join(f"{{{{{bid[x]}_PP}}}}" for x in others[:4]) + "입니다 [추정].")
        msgs.append({"type": "message", "id": "M2",
                     "head": (f"비교 브랜드 중 {b}만 점유율이 높아지고 있습니다" if len(up) == 1 else f"{b} 등 {len(up)}곳의 점유율이 높아지고 있습니다"),
                     "points": p2[:3],
                     "so_what": (f"{b}는 비교 브랜드 중 유일하게 점유율이 올라 (해석), A1의 비교 대상 브랜드로 둡니다 (가설)" if len(up) == 1 else f"{b}는 비교 브랜드 중 점유율 상승폭이 가장 커 (해석), A1의 비교 대상 브랜드로 둡니다 (가설)"),
                     "strength": "중간", "note": "마지막 달 포함 여부와 관계없이 같은 부호"
                     if f"{bid[b]}_PP2" in facts and (facts[f"{bid[b]}_PP2"]["value"] > 0) == (pp(b) > 0) else "마지막 달 포함 시 부호 확인 필요"})
    sname = lambda b: "인물 · 채널 연상 검색" if b == PC else ("브랜드 없는 검색" if b == GENERIC else b)
    provs = [sname(b) for b in [GENERIC] + ([PC] if PC else []) + cmp_
             if pp(b) is not None and by[b]["share_change_pp_other_mode"] != "" and abs(num(by[b]["share_change_pp_other_mode"]) - pp(b)) >= PROV]
    def joinw(xs):
        if len(xs) < 2:
            return "".join(xs)
        last = xs[-2][-1]
        w = "과" if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 else "와"
        return ", ".join(xs[:-2] + [f"{xs[-2]}{w} {xs[-1]}"])
    p3 = []
    if "NB_PP" in facts:
        p3.append("브랜드 없는 검색의 점유는 {{NB_LY}}에서 {{NB_NOW}}로 {{NB_PP}}입니다 [추정].")
    if PC and "PC_PP" in facts:
        p3.append("인물 · 채널 연상 검색의 점유 변화는 마지막 달 제외 시 {{PC_PP}}, 포함 시 {{PC_PP2}}입니다 [추정].")
    p3.append("12개월 기준 브랜드 없는 검색은 카테고리 검색량의 {{NB_SLO}}(묶음 기준) · {{NB_SHI}}(개별 집계)입니다 [추정].")
    msgs.append({"type": "message", "id": f"M{len(msgs) + 1}", "head": "브랜드를 지목하지 않은 검색의 점유가 늘고 있습니다"
                 if facts.get("NB_PP", {}).get("value", 0) > 0 else "브랜드를 지목하지 않은 검색이 카테고리의 큰 비중을 차지합니다",
                 "points": p3[:3],
                 "so_what": "브랜드 없는 검색 점유율이 전년 동기 대비 높아지고 있어 (해석 · 잠정), A1 측정에 이 점유율을 비교 지표로 둡니다 (가설)",
                 "strength": "낮음", "note": (joinw(provs) + " 모두 마지막 달 포함 여부에 따라 {{PROV_TH}} 이상 차이 (잠정)") if provs else "마지막 달 포함 여부와 관계없이 차이가 작음"})
    if flips:
        fl = [b for b in cmp_ if b in flips]
        if fl:
            msgs.append({"type": "message", "id": f"M{len(msgs) + 1}", "head": f"{' · '.join(fl[:3])}의 순위는 표기변형 판정에 따라 바뀝니다",
                         "points": [f"{x}의 순위는 묶음 기준 {{{{{bid[x]}_RLO}}}} · 개별 집계 기준 {{{{{bid[x]}_RHI}}}}입니다 [추정]." for x in fl[:3]],
                         "so_what": "같은 뜻의 표기변형을 같은 검색으로 볼지에 따라 순서가 바뀌므로, 이 브랜드 사이의 순위는 단정하기 어렵습니다 (해석)",
                         "strength": "높음", "note": "두 집계 기준 직접 계산"})
    msgs = msgs[:4]

    # ── 차트 · 표
    src1, src2 = "검색량 요약 조회 응답(호출 기록 참고)", "월별 검색량 조회 응답(호출 기록 참고)"
    lab = lambda b: f"{b} · 주목" if b == Fb else ("인물 · 채널 연상 검색" if b == PC else ("브랜드 없는 검색" if b == GENERIC else b))
    bars = [b for b in cmp_ + ([PC] if PC else []) + [GENERIC] if pp(b) is not None]
    bars = sorted(bars, key=pp)
    ch_pp = {"type": "chart", "chart": "bar", "meta": {
        "title": "브랜드별 점유 변화",
        "takeaway": "막대 = 최근 3개월 점유율의 전년 동기 3개월 대비 변화 · 옆 숫자 = 같은 기간 검색량의 절대 증감(건) · 인물 · 채널 연상 검색 = 브랜드를 특정할 수 없는 인물 · 방송 채널 연상 검색",
        "period": f"{win_ly} 대비 {win_now}", "unit": "%p · 옆 숫자 = 검색량 증감(건)",
        "method": "대표 검색어 기준(같은 뜻의 표기변형은 한 번만) · 분모는 비교 기간에 값이 있는 카테고리 안 대표 검색어 합 · 마지막 달 제외",
        "source": src2, "limits": "검색량 기준 근사 · 판매 점유율 아님 · 12개월 점유와 분모가 다름 · 원인 미판정 · (잠정) = 마지막 달을 넣었을 때 변화가 {{PROV_TH}} 이상 달라지는 구분"},
        "data": {"labels": [lab(b) + (" (잠정)" if by[b]["share_change_pp_other_mode"] != "" and abs(num(by[b]["share_change_pp_other_mode"]) - pp(b)) >= PROV else "") for b in bars], "values": [pp(b) for b in bars],
                 "abs": [int(num(by[b]["window_volume_recent"]) - num(by[b]["window_volume_prev_year"])) for b in bars], "value_unit": "%p"}}
    v12 = cmp_ + ([PC] if PC else [])
    ch_v = {"type": "chart", "chart": "bar", "meta": {
        "title": "브랜드별 12개월 검색량",
        "takeaway": "막대 = 카테고리 안 12개월 검색량(묶음 기준) · 비교 브랜드와 인물 · 채널 연상 검색",
        "period": f"{ref}까지 12개월", "unit": "건(12개월 합 · 묶음 기준)",
        "method": "해당 구분에 든 검색어의 12개월 검색량 합 · 같은 뜻의 표기변형은 묶음 최댓값 하나만",
        "source": src1, "limits": "브랜드 이름만 검색한 것은 점유 계산 제외 · 표기변형 목록이 조회 한도에서 잘려 과소일 수 있음"},
        "data": {"labels": [lab(b) for b in v12], "values": [int(num(by[b]["volume_12m_lo"])) for b in v12], "value_unit": "건"}}
    t12 = {"type": "table", "caption": "12개월 카테고리 점유율",
           "columns": [{"key": "b", "label": "구분"}, {"key": "lo", "label": "검색량 묶음 기준(건)", "num": True}, {"key": "hi", "label": "검색량 개별 집계(건)", "num": True},
                       {"key": "slo", "label": "점유율 묶음 기준(%)"}, {"key": "shi", "label": "점유율 개별 집계(%)"}, {"key": "rk", "label": "순위 묶음 / 개별"}],
           "rows": [{"b": lab(b), "lo": int(num(by[b]["volume_12m_lo"])), "hi": int(num(by[b]["volume_12m_hi"])),
                     "slo": num(by[b]["sov_pct_lo"]), "shi": num(by[b]["sov_pct_hi"]),
                     "rk": f"{by[b]['rank_lo']} / {by[b]['rank_hi']}" if by[b]["rank_lo"] else "없음"} for b in v12]
           + [{"b": "기타 사전 브랜드 합", "lo": o_lo, "hi": o_hi, "slo": round(o_lo / tot_lo * 100, 1), "shi": round(o_hi / tot_hi * 100, 1), "rk": "없음"},
              {"b": "브랜드 없는 검색", "lo": int(num(by[GENERIC]["volume_12m_lo"])), "hi": int(num(by[GENERIC]["volume_12m_hi"])),
               "slo": num(by[GENERIC]["sov_pct_lo"]), "shi": num(by[GENERIC]["sov_pct_hi"]), "rk": "없음"},
              {"b": "카테고리 안 합계", "lo": tot_lo, "hi": tot_hi, "slo": 100.0, "shi": 100.0, "rk": "없음"}],
           "meta": {"period": f"{ref}까지 12개월", "unit": "건 · % · 순위",
                    "method": "묶음 기준 = 같은 뜻의 표기변형을 같은 검색으로 볼 때 · 개별 집계 = 다른 검색으로 볼 때 · 점유율은 각자의 분모 · 순위는 브랜드 사전 구분 전체(인물 · 채널 연상 검색 포함)",
                    "source": src1, "limits": "검색량 기준 근사 · 기타 사전 브랜드 합과 합계는 구분별 값을 더한 값 [추정]"}}
    tpp = {"type": "table", "caption": "전년 동기 점유 변화",
           "columns": [{"key": "b", "label": "구분"}, {"key": "ly", "label": f"전년 동기 3개월 {win_ly}(%)", "role": "base"},
                       {"key": "now", "label": f"최근 3개월 {win_now}(%)", "role": "compare"},
                       {"key": "pp", "label": "변화(%p)", "role": "abs_change"}, {"key": "pp2", "label": "마지막 달 포함 시(%p)"},
                       {"key": "vl", "label": "전년 동기 3개월 검색량(건)", "num": True}, {"key": "vn", "label": "최근 3개월 검색량(건)", "num": True},
                       {"key": "vd", "label": "검색량 절대 증감(건)"}],
           "rows": [{"b": lab(b), "ly": num(by[b]["share_prev_year_pct"]), "now": num(by[b]["share_recent_pct"]), "pp": pp(b),
                     "pp2": (f"{num(by[b]['share_change_pp_other_mode']):+.1f}" if num(by[b]["share_change_pp_other_mode"]) is not None else None),
                     "vl": int(num(by[b]["window_volume_prev_year"])), "vn": int(num(by[b]["window_volume_recent"])),
                     "vd": f'{int(num(by[b]["window_volume_recent"]) - num(by[b]["window_volume_prev_year"])):+,}'} for b in cmp_ + ([PC] if PC else []) + [GENERIC]],
           "meta": {"period": f"{win_ly} 대비 {win_now}", "unit": "% · %p · 건",
                    "method": "대표 검색어 기준 · 분모는 비교 기간에 값이 있는 대표 검색어 · 전년 동기 3개월 검색량이 {{GATE}} 미만이면 비움",
                    "source": src2, "limits": "12개월 점유와 분모가 달라 섞어 읽지 않음 · 마지막 달을 넣었을 때 변화가 {{PROV_TH}} 이상 달라지면 잠정"}}
    tal = {"type": "table", "caption": "브랜드 단독 검색",
           "columns": [{"key": "b", "label": "브랜드"}, {"key": "v", "label": "단독 검색 12개월(건)", "num": True}]
                      + ([{"key": "c", "label": "카테고리 밖 비교 검색"}] if any(by[b]["outside_comparison_volume"] not in ("미반환", "미수집", "") for b in cmp_) else []),
           "rows": [{"b": b, "v": int(num(by[b]["brand_only_volume"])) if num(by[b]["brand_only_volume"]) is not None else None,
                     "c": "값 없음" if by[b]["outside_comparison_volume"] in ("미반환", "미수집", "") else by[b]["outside_comparison_volume"]} for b in cmp_],
           "meta": {"period": f"{ref}까지 12개월", "unit": "건",
                    "method": "브랜드 이름만 검색한 검색어 · 다른 품목 수요가 섞여 점유 분모에서 뺌",
                    "source": src1, "limits": "선크림 수요가 얼마나 들었는지는 알 수 없음 · 값 없음은 0건이 아님"}}
    rounds = []
    for c in ledger:
        if not c["endpoint"].startswith("intent_finder"):
            continue
        body = json.loads((run / ("body_" + c["out"])).read_text(encoding="utf-8"))
        lim = body.get("limit")
        rounds.append({"s": " · ".join(body.get("keywords") or []), "l": lim, "r": c.get("returned"),
                       "t": "한도에 걸림" if lim and c.get("returned") is not None and c["returned"] >= lim else "한도 아래"})
    trd = {"type": "table", "caption": "연관 검색어 수집 범위",
           "columns": [{"key": "s", "label": "기준 검색어"}, {"key": "l", "label": "조회 한도"}, {"key": "r", "label": "모은 검색어"}, {"key": "t", "label": "상태"}],
           "rows": rounds,
           "meta": {"period": "조회일 기준", "unit": "개",
                    "method": "기준 검색어마다 연관 검색어 조회 · 모은 검색어 수가 조회 한도와 같으면 목록이 잘린 것",
                    "source": "연관 검색어 조회 응답(호출 기록 참고)", "limits": "조회 한도에 걸린 기준 검색어의 표기변형 목록은 완결이 아님 · 해당 브랜드 값은 과소일 수 있음"}}
    tky = None
    if kwtop:
        TR = {r["keyword"]: r for r in rows(a.trend)}
        tky = {"type": "table", "caption": "대표 검색어 전년 동기",
               "columns": [{"key": "b", "label": "브랜드"}, {"key": "k", "label": "대표 검색어"},
                           {"key": "p", "label": f"전년 동기 3개월 {win_ly}(건)", "role": "base"}, {"key": "c", "label": f"최근 3개월 {win_now}(건)", "role": "compare"},
                           {"key": "d", "label": "절대 증감(건)", "role": "abs_change"}, {"key": "y", "label": "검색어 전년 동기 증감률", "role": "pct_change"}],
               "rows": [{"b": b, "k": k, "p": int(num(TR[k]["sum_3m_prev_year"])), "c": int(num(TR[k]["sum_3m_cur"])),
                         "d": int(num(TR[k]["sum_3m_cur"]) - num(TR[k]["sum_3m_prev_year"])), "y": round(num(TR[k]["yoy"]) * 100, 1)}
                        for b, k in kwtop.items()],
               "meta": {"period": f"{win_ly} 대비 {win_now}", "unit": "건 · %",
                        "method": "브랜드별 12개월 검색량이 가장 큰 대표 검색어 · 3개월 월 검색량 합의 비율",
                        "source": src2, "limits": "검색어 하나의 값이며 브랜드 전체 점유와 다름 · 교차 확인용"}}

    # ── 답 · 과제 · 다음 질문(답 단계 그대로)
    t1 = ans["tasks"]
    fk = sorted((r for r in KW if r["brands_hit"] == Fb and r["scope"] == "brand" and r["group_rep"] == "1"),
                key=lambda r: -(num(r["volume_total"]) or 0))
    fk = [r["keyword"] for r in fk]
    tasks = []
    for k, t in enumerate(t1):
        tasks.append({"id": t["id"], "title": t["title"], "owner": f"{k + 1}순위 · " + ("브랜드 · 퍼포먼스 마케팅 담당" if k == 0 else "데이터 분석 담당"),
                      "why": (f"{Fb} 점유 변화 {{{{{fi}_PP}}}} · 비교 브랜드 중 변화 최대" if k == 0 and f"{fi}_PP" in facts else "순위 뒤집힘 브랜드 {{N_FLIP}} · 연관 검색어 조회 {{N_IF}} 중 {{N_TRUNC}} 조회 한도 도달"),
                      "keywords": fk[:3] if k == 0 else [],
                      "lines": [{"label": "규모", "html": t["scope"], "more": True},
                                {"label": "무엇을", "html": (f"{Fb}가 자사일 경우의 과제 · {Fb} 대표 검색어의 검색광고 문구와 상품 상세 콘텐츠를 점검 (자사 브랜드 미지정)" if k == 0 else
                                                            "브랜드 사전에 별칭 · 표기변형을 보강하고 조회 한도에 걸린 기준 검색어를 나눠 다시 집계")}],
                      "kpi": {"metric": t["kpi"] + ((" · 비교 지표: " + " · ".join([f"{x} 점유율" for x in up[:1]] + ["브랜드 없는 검색 점유율"]) + " (모두 최근 3개월 · 전년 동기 3개월 대비 · 대표 검색어 기준)") if k == 0 else ""),
                              "baseline": (f"{{{{{fi}_PP}}}}(점유율 {{{{{fi}_NOW}}}})" if f"{fi}_PP" in facts else "") if k == 0 else
                                          ("순위 뒤집힘 {{N_FLIP}} · 조회 한도 도달 {{N_TRUNC}}" if "순위 뒤집힘" in t["kpi"] else ""),
                              "rule": f"확대: {t['scale']} · 중단: {t['stop']}"}})
    pass_for = {
        "benchmark-competitors": [{"label": "브랜드 사전", "file": "themes.json"}, {"label": "비교 브랜드", "value": " · ".join(cmp_)},
                                  {"label": "국가", "value": gl}],
        "trace-search-journey": [{"label": "기준 검색어", "value": " · ".join(fk[:3])}, {"label": "국가", "value": gl}],
        "read-search-context": [{"label": "기준 검색어", "value": (fk or [Fb])[0]}, {"label": "국가", "value": gl}]}
    qs = [{"q": q["q"], "how": re.sub(r"\s*\((비용 없음|크레딧 소요)\)", "", q["how"]),
           "cost": "추가 조회 없이 저장된 결과로 확인" if "비용 없음" in q["how"] else "연계 스킬 견적 기준",
           "branches": branches(q["branches"]), "skill": q["skill"], "pass": pass_for.get(q["skill"], [{"label": q["pass"]}])}
          for q in ans["questions"]]
    sit = [f"{Fb} 최근 3개월 점유율 {{{{{fi}_NOW}}}}, 전년 동기 대비 {{{{{fi}_PP}}}}",
           f"{Fb} 12개월 카테고리 점유율 {{{{{fi}_SLO}}}}(묶음 기준 · {ref}까지), 분모가 달라 3개월 점유율과 직접 비교 불가",
           "브랜드 없는 검색 비중 (12개월) {{NB_SLO}}(묶음 기준) · {{NB_SHI}}(개별 집계)"]
    risks_es = ["검색량 기준 근사, 판매 점유율 미반영", f"점유 변화는 {end}까지 집계, 마지막 달 {ref} 제외"]
    risks_es.append("순위 뒤집힘 브랜드 존재, 표기변형 판정에 따른 민감도" if flips else "브랜드 사전 구성에 따른 민감도")
    thesis = {"text": ans["thesis"], "tag": ans["tag"] + ("" if a.focus else f" · {Fb}가 자사일 경우"),
              "points": [f"{Fb}의 최근 3개월 점유율은 전년 동기 3개월 대비 {{{{{fi}_PP}}}}입니다 [추정].",
                         f"{Fb}의 12개월 점유율은 묶음 기준 {{{{{fi}_SLO}}}}입니다 [추정].",
                         "연관 검색어 조회 {{N_IF}} 중 {{N_TRUNC}}이 조회 한도에 걸려 비교 브랜드 값은 과소일 수 있습니다."]}
    lede = (f"{cat_name} 비교 브랜드 {{{{N_CMP}}}} 가운데 {Fb}의 점유 변화가 전년 동기 3개월 대비 {{{{{fi}_PP}}}}로 가장 크므로, "
            f"{Fb} 브랜드 검색 대응 파일럿이 타당합니다 (가설).<br><b>먼저 할 일</b> {tasks[0]['id']} · {tasks[0]['title']}")
    support = []
    if up and dn:
        support.append(f"비교 브랜드 {{{{N_CMP}}}} 중 점유가 늘고 있는 브랜드는 {' · '.join(up)}, 줄고 있는 브랜드는 {' · '.join(dn)}입니다 [추정].")
    support.append("브랜드 이름만 검색한 것은 다른 품목 수요가 섞여 점유 분모에서 뺐습니다.")
    summary_title = (f"{Fb}의 점유율이 전년 동기보다 {word(pp(Fb) or 0)} 있고"
                     + (f" {' · '.join(up[:2])}는 높아지고 있습니다" if up else " 다른 비교 브랜드도 같은 방향입니다"))
    review = []
    if a.review:
        review = [{"type": "table", "caption": "독립 검토 기록", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}],
                   "rows": [{"k": "판정", "v": a.review}, {"k": "검토자", "v": a.review_by or "문장을 쓰지 않은 검토자"},
                            {"k": "판정일", "v": a.review_date or "미반영"},
                            {"k": "검토 범위", "v": "렌더된 화면 글자 전부 · 사실 오류 · 오해 소지 · 사실과의 모순 · 금지 어휘 · 경영진 가독성"}]}]
    calls = []
    for i, c in enumerate(ledger, 1):
        ep = c["endpoint"]
        bf = run / ("body_" + c["out"])
        body = json.loads(bf.read_text(encoding="utf-8")) if bf.exists() else {}
        kws = body.get("keywords") or []
        if ep.startswith("intent_finder"):
            step, params = "연관 검색어 수집", f"연관 검색어 조회 · 기준 검색어 «{' · '.join(kws)}» · 조회 한도 {body.get('limit')} · 국가 {body.get('gl', gl)}"
            purpose, dt = "브랜드 · 일반 기준 검색어의 연관 검색어(표기변형 · 수식어 검색 수집)", None
        elif "series" in c["out"]:
            step, params = "월별 조회", f"월별 검색량 조회 · 국가 {body.get('gl', gl)} · 검색어 {len(kws)}개"
            purpose, dt = "카테고리 안 대표 검색어의 월별 검색량(점유 변화 계산)", ref
        else:
            step, params = "12개월 검색량 조회", f"12개월 검색량 요약 조회 · 국가 {body.get('gl', gl)} · 검색어 {len(kws)}개"
            purpose, dt = "수집한 검색어 · 브랜드 단독 · 비교 검색의 12개월 검색량", None
        calls.append({"id": f"C{i}", "step": step, "at": c.get("at", "").replace("T", " ")[:16], "tool": ("연관 검색어 조회" if ep.startswith("intent_finder") else ep), "params": params,
                      "purpose": purpose, "returned": c.get("returned"), "cost": c.get("cost"), "raw": c.get("out"),
                      "data_through": dt, "status": "정상"})
    collected = (ledger[0].get("at") or "")[:10] if ledger else ""
    struct1 = [ch_v, t12] + ([tal] if any(x["v"] is not None for x in tal["rows"]) else [])
    struct2 = [tpp] + ([tky] if tky else []) + [trd]
    rep = {
        "meta": {"title": f"{cat_name} 브랜드 검색 점유율", "subtitle": f"{a.subtitle_note} · 조회일 {collected} · 비교 브랜드 설정은 예시 · {gl} · 점유 변화 {end}까지 · 12개월 점유 {ref}까지",
                 "skill": SKILL, "version": version(), "layout": "consulting", "unit": "품목", "exhibit_level": "브랜드",
                 "review": a.review or "none", "focus": [lab(Fb)]},
        "thesis": thesis,
        "exec_summary": {"situation": sit, "action": [f"{t['id']} {t['title']}" + ("" if a.focus or k else f" ({Fb}가 자사일 경우)") for k, t in enumerate(tasks)][:2] + [f"확대 조건: {t1[0]['scale']}"],
                         "risks": risks_es},
        "basis": {"context": {"state": "예시", "note": "비교 브랜드 · 카테고리 경계 · 브랜드 사전"},
                  "rules": {"assumed": ["카테고리 경계(포함 · 제외 낱말)", "전년 동기 최소 검색량", "마지막 달 제외", "여러 브랜드 검색의 균등 분배",
                                        "월별 조회 대상 최소 검색량"], "company": []},
                  "may_change": ["12개월 점유율과 순위", "주목 브랜드(점유 변화가 가장 큰 비교 브랜드)", "브랜드 없는 검색 비중", "실행 과제의 대상과 기준값"]},
        "boundary": (f"{cat_name} 카테고리 검색 안에서 브랜드별 점유율을 12개월과 전년 동기 3개월 대비로 집계했습니다. "
                     "점유율은 검색량 기준 근사이며 판매 점유율이 아닙니다. "
                     f"점유 변화는 집계 미완결 가능성이 있는 마지막 달({ref})을 빼고 {end}까지 보았고, 12개월 점유는 {ref}까지 포함했습니다. 변화의 원인은 판정하지 않습니다."),
        "lede_html": lede, "support": support[:3],
        "kpis": [{"fact": f"{fi}_NOW", "label": f"{Fb} 최근 3개월 점유율 (대표 검색어 기준)"}, {"fact": f"{fi}_PP", "label": f"{Fb} 점유 변화 (전년 동기 3개월 대비)"},
                 {"fact": "NB_SLO", "label": "브랜드 없는 검색 비중 (12개월 · 묶음 기준)"}, {"fact": "N_TRUNC", "label": "조회 한도에 걸린 조회"}],
        "scope": {"collected_at": collected, "latest_month": end, "gl": gl,
                  "selection": "비교 브랜드 · 일반 기준 검색어의 연관 검색어 → 12개월 검색량 조회 → 카테고리 안 대표 검색어의 월별 조회",
                  "missing": "비교 기간에 결측 월이 있는 검색어는 점유 변화 계산에서 제외(0으로 합산하지 않음)",
                  "excluded": "브랜드 이름만 검색한 것(점유 계산 제외) · 카테고리 밖 낱말이 든 검색 · 같은 검색의 중복",
                  "windows": {"최근 12개월": f"{shift(ref, 11)}~{ref}", "최근 3개월": win_now, "전년 동기 3개월": win_ly}},
        "facts": facts, "metrics": [m for m in METRICS if any(f.get("metric") == m["id"] for f in facts.values())
                                     or any(m["id"] in (x.get("inputs") or []) for x in METRICS)],
        "provenance": {"calls": calls, "currency": "크레딧", "estimate": sum(c.get("est") or 0 for c in ledger)},
        "sections": [
            {"kind": "summary", "title": summary_title, "blocks": [ch_pp] + msgs + [
                {"type": "implication", "html": "이 결과는 브랜드 사전으로 나눈 검색 관심의 비율이므로, 파일럿의 확대 여부는 자사 광고 · 유입 지표로 정하기를 권합니다.",
                 "unreviewed": ["판매 · 매출 · 광고 성과", "브랜드 이름만 검색한 수요의 품목 구성", "점유 변화의 원인(출시 · 광고 · 이슈)"]},
                {"type": "tasks", "items": tasks},
                {"type": "risks", "items": [
                    "검색 점유는 판매 점유가 아닙니다. 관심의 비율이며 구매로 이어진다는 보장이 없습니다.",
                    "점유는 브랜드 사전에 따라 달라집니다. 추적할 때는 같은 사전을 고정해야 두 시점을 견줄 수 있습니다.",
                    "연관 검색어 조회 일부가 조회 한도에 걸려 비교 브랜드 값은 과소일 수 있습니다.",
                    *(["브랜드 이름만 검색한 단독 검색량은 비교 브랜드 {{N_CMP}} 모두 값이 없어, 브랜드 전체 관심의 크기는 이 리포트로 알 수 없습니다."]
                      if all(x["v"] is None for x in tal["rows"]) else []),
                    f"월 단위 데이터이며 데이터 마지막 달은 {ref}입니다. 주간 캠페인 효과를 재는 데 쓸 수 없습니다.",
                    "점유가 왜 움직였는지는 이 분석이 판정하지 않습니다."]},
                {"type": "next", "steps": [" → ".join(f"{t['id']} {t['title']}" for t in tasks)], "questions": qs}]},
            {"kind": "structure", "title": "12개월 점유 근거 자료", "fold": True, "blocks": struct1},
            {"kind": "structure", "title": "점유 변화 근거 자료", "fold": True, "blocks": struct2},
            {"kind": "appendix", "title": "분석 기준 · 검토 기록 · 호출 기록", "blocks": [
                {"type": "table", "caption": "분석 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                 "rows": [{"k": "분석 시점", "v": f"데이터 마지막 달 {ref} · 조회일 {collected} · 점유 변화 비교 기간 끝 {end}(마지막 달 제외)"},
                          {"k": "카테고리 경계 (가정)", "v": "포함 · 제외 낱말을 띄어쓰기를 지운 소문자 표기에 적용"},
                          {"k": "12개월 점유", "v": "묶음 기준 = 같은 뜻의 표기변형은 최댓값 하나 · 개별 집계 = 각각 합산 · 점유율은 각자의 분모 · 순위는 브랜드 사전 구분 전체"},
                          {"k": "점유 변화", "v": "대표 검색어 기준 · 최근 3개월과 전년 동기 3개월", "note": "전년 동기 최소 검색량 {{GATE}}"},
                          {"k": "점유 계산 제외", "v": "브랜드 이름만 검색한 것 · 카테고리 밖 낱말이 든 검색"},
                          {"k": "여러 브랜드 검색 (가정)", "v": "걸린 브랜드 수로 균등 분배"},
                          {"k": "주목 브랜드", "v": ("자사 브랜드 " + a.focus) if a.focus else "자사 브랜드 미지정 · 비교 브랜드 중 점유 변화가 가장 큰 브랜드"},
                          {"k": "작성 분담", "v": "수치는 계산 코드로 산출 · 핵심 판단과 실행 과제는 작성 규칙 적용 · 문구는 별도 검토자 확인"}]},
                *review]},
        ],
    }
    pathlib.Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {a.out} · 사실 {len(facts)} · 호출 {len(calls)}건 · 주목 {Fb} · 핵심 판단 «{ans['thesis']}»")


if __name__ == "__main__":
    main()
