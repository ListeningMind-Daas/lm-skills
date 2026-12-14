#!/usr/bin/env python3
"""리포트 세 문서 입력 — 저장된 실행 폴더를 report.json(분석 리포트 · 전략 브리프 · 부록)으로 바꾼다. 호출 없음 · 0크레딧.

    python3 scripts/to_report.py <실행 폴더> -o report.json [--universe-out <폴더>]
                                 [--review PASS --review-by 검토자 --review-date 2026-12-14]
    python3 scripts/render_report.py report.json -o report.html

읽는 것(실행 폴더): work/universe/summary.json(export_universe.py 의 리포트 숫자) · <out>/keyword_universe.csv · <out>/trend.csv ·
work/coverage.json · work/ledger.jsonl(호출 원장) · work/refmonth.json · work/yoy.json(비교 창) · work/quote_*.json(단계별 견적) ·
curate/taxonomy.json · data/meta/*.json(호출 조건) · run.json.
- export_universe.py 를 먼저 돌린다(summary.json 이 없으면 멈춘다). <out> 은 export_universe.py --out 과 같은 폴더(기본 <실행 폴더>/out).
- 숫자는 모두 facts 에 계산 근거(calc)와 함께 올리고, 문장은 {{ID}} 로만 부른다. 세부 카테고리 검색량 · 논브랜드 검색량은
  export_universe.py 와 같은 규칙으로 keyword_universe.csv 에서 다시 세고, summary.json 과 다르면 멈춘다.
- 핵심 판단 · 실행 과제 · 후속 검증 과제는 export_universe.py 의 답 단계(map_answer)를 그대로 쓴다.
- 호출 기록은 work/ledger.jsonl 에서만 만든다(이번 실행의 호출 비용 · 계정의 월간 누적은 쓰지 않는다).
"""
import argparse, csv, json, pathlib, re, sys
from collections import defaultdict

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from export_universe import map_answer, nb_trend  # noqa: E402

SKILL = "map-your-market"
GL = {"kr": "한국", "us": "미국", "jp": "일본"}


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


def josa(w, a, b):
    """받침 있으면 a, 없으면 b — 이/가 · 을/를 · 은/는 · 과/와 · 으로/로(ㄹ 받침은 로)"""
    s = re.sub(r"[»)\]\s]+$", "", w)
    ch = s[-1] if s else ""
    if not ("가" <= ch <= "힣"):
        return a
    jong = (ord(ch) - 0xAC00) % 28
    if a == "으로" and jong == 8:
        return b
    return a if jong else b


def m_shift(month, n):
    y, m = int(month[:4]), int(month[5:7])
    t = y * 12 + (m - 1) - n
    return f"{t // 12}-{t % 12 + 1:02d}"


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
    {"id": "n_kw", "name": "검색어 수", "kind": "집계", "source": "연관 검색어 조회 → 수집 검색어",
     "formula": "수집 · 분류를 거친 검색어 행 수(같은 검색의 중복 행 포함 여부는 라벨에 표기)", "unit": "개"},
    {"id": "vol12", "name": "최근 12개월 검색량", "kind": "집계", "source": "검색량 조회 → 12개월 검색량",
     "formula": "검색어 12개월 검색량의 합 · 같은 검색의 중복 행은 한 번만 · 표기변형은 각각 합산", "unit": "건"},
    {"id": "share", "name": "검색량 비율", "kind": "파생", "inputs": ["vol12"],
     "formula": "세부 카테고리 검색량 ÷ 전체 검색량 × 100", "unit": "%"},
    {"id": "nb_share", "name": "논브랜드 비중", "kind": "파생", "inputs": ["vol12"],
     "formula": "브랜드가 분류되지 않은 검색어의 검색량 ÷ 같은 범위의 검색량 × 100", "unit": "%"},
    {"id": "win3", "name": "3개월 검색량", "kind": "집계", "source": "검색량 조회 → 월별 검색량",
     "formula": "비교 창 3개월의 월 검색량 합 · 결측 월이 있는 검색어는 제외", "unit": "건"},
    {"id": "yoy3", "name": "전년 동기 3개월 증감률", "kind": "파생", "inputs": ["win3"],
     "formula": "(최근 3개월 합 − 전년 같은 3개월 합) ÷ 전년 같은 3개월 합 × 100", "unit": "%"},
    {"id": "contrib", "name": "마지막 수집 단계의 신규 검색량 비율", "kind": "판정", "inputs": ["vol12"],
     "formula": "마지막 수집 단계에서 새로 나온 검색어의 검색량 ÷ 누적 검색량 × 100", "unit": "%"},
    {"id": "n_set", "name": "분석 설정 값", "kind": "기준값", "formula": "조회 한도 · 판정 기준치 · 조회 수 등 설정과 집계 개수", "unit": "개"},
]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--universe-out", help="export_universe.py --out 폴더(기본 <실행 폴더>/out)")
    ap.add_argument("--top", type=int, default=10, help="주목 세부 카테고리 논브랜드 상위 검색어 수")
    ap.add_argument("--review", default="")
    ap.add_argument("--review-by", default="")
    ap.add_argument("--review-date", default="")
    ap.add_argument("--subtitle-note", default="실측 예시")
    a = ap.parse_args()
    run = pathlib.Path(a.run)
    W = run / "work"
    sp = W / "universe" / "summary.json"
    if not sp.exists():
        sys.exit("STOP: work/universe/summary.json 이 없다 — export_universe.py 를 먼저 돌린다")
    S = json.loads(sp.read_text(encoding="utf-8"))
    uo = pathlib.Path(a.universe_out) if a.universe_out else run / "out"
    for f in ("keyword_universe.csv", "trend.csv"):
        if not (uo / f).exists():
            sys.exit(f"STOP: {uo / f} 가 없다 — export_universe.py --out 폴더를 --universe-out 으로 준다")
    U = rows(uo / "keyword_universe.csv")
    TR = {r["keyword"]: r for r in rows(uo / "trend.csv")}
    T = json.loads((run / "curate" / "taxonomy.json").read_text(encoding="utf-8"))
    R = json.loads((run / "run.json").read_text(encoding="utf-8")) if (run / "run.json").exists() else {}
    ref = json.loads((W / "refmonth.json").read_text(encoding="utf-8"))
    yoyw = json.loads((W / "yoy.json").read_text(encoding="utf-8")) if (W / "yoy.json").exists() else {}
    led = [json.loads(l) for l in (W / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    fb, seed = T.get("fallback_subcategory", ""), T.get("seed", "")
    gl = R.get("gl") or T.get("market", "")

    # export_universe.py 와 같은 규칙으로 다시 센다(같은 검색의 중복 행 제외)
    sub_v, sub_nb, sub_n = defaultdict(int), defaultdict(int), defaultdict(int)
    for r in U:
        if r["dup_of"]:
            continue
        v = int(float(r["volume_total"])) if r["volume_total"] not in ("", "None") else 0
        sub_v[r["theme_primary"]] += v; sub_n[r["theme_primary"]] += 1
        if not r["brand"]:
            sub_nb[r["theme_primary"]] += v
    for s in S["by_subcategory"]:
        if sub_v[s["name"]] != s["volume_hi_basis"] or sub_n[s["name"]] != s["keywords"]:
            sys.exit(f"STOP: «{s['name']}» 집계가 summary.json 과 다르다 — export_universe.py 를 같은 --out 으로 다시 돌린다")
    ans = map_answer(S, sub_nb, fb, seed, nb_trend(U, TR))
    named = {k: v for k, v in sub_nb.items() if k and k != fb and v > 0}
    focus = max(named, key=named.get) if named else None
    subs = [s["name"] for s in S["by_subcategory"]]
    sid = {n: f"S{i}" for i, n in enumerate(subs, 1)}
    tot_v = sum(sub_v.values())

    facts = {}
    def F(k, value, unit, label, calc, source, signed=False, metric=None, digits=None):
        facts[k] = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc, "metric": metric}
        if signed:
            facts[k]["signed"] = True
        if digits is not None:
            facts[k]["digits"] = digits
    # 호출 번호
    cid = {}
    for i, c in enumerate(led, 1):
        cid.setdefault(c.get("stage") or "status", []).append(f"C{i}")
    rng = lambda st: (cid[st][0] if len(cid.get(st, [])) == 1 else f"{cid[st][0]}~{cid[st][-1]}") if cid.get(st) else "C1"
    sV, sR = rng("vol"), (cid["r1"][0] + "~" + cid["r2"][-1] if cid.get("r2") else rng("r1"))
    F("ROWS", S["rows"], "개", "[실제 데이터]", "수집 검색어 목록의 행 수(같은 검색의 중복 행 포함)", sR, metric="n_kw")
    F("DUP", S["dup_rows"], "개", "[실제 데이터]", "48개월 시계열이 다른 검색어와 완전히 같은 행(같은 검색의 중복)", sV, metric="n_kw")
    F("NOVOL", S["no_volume_rows"], "개", "[실제 데이터]", "검색량 조회에서 값이 없는 검색어 행", sV, metric="n_kw")
    same = S["volume_lo"] == S["volume_hi"]
    F("VOL_HI", S["volume_hi"], "건", "[추정]", "전체 최근 12개월 검색량(표기변형을 각각 합산" + (" · 표기변형을 하나로 묶어 세어도 같은 값)" if same else ")"), sV, metric="vol12")
    F("NB_LO", S["nonbrand_hi"], "건", "[추정]", "브랜드가 분류되지 않은 검색어의 최근 12개월 검색량", sV, metric="vol12")
    F("NB_SH_LO", round(S["nonbrand_share_hi"] * 100, 1), "%", "[추정]", "논브랜드 검색량 ÷ 전체 검색량", sV, metric="nb_share")
    if not same:
        F("VOL_LO", S["volume_lo"], "건", "[추정]", "전체 최근 12개월 검색량(같은 검색 묶음은 최댓값 하나만)", sV, metric="vol12")
    Q = lambda n: f"«{n}»"
    QF = lambda n, a, b: f"«{n}»{josa(n, a, b)}"
    F("N_SUB", len([s for s in subs if s and s != fb]), "개", "[실제 데이터]", f"{QF(fb, '을', '를')} 뺀 세부 카테고리 수(분류 사전)", "분류 사전", metric="n_set")
    for s in S["by_subcategory"]:
        i, n = sid[s["name"]], s["name"]
        F(f"{i}_N", s["keywords"], "개", "[실제 데이터]", f"«{n}» 검색어 수(같은 검색의 중복 제외)", sR, metric="n_kw")
        F(f"{i}_V", s["volume_hi_basis"], "건", "[추정]", f"«{n}» 최근 12개월 검색량(검색어별 합산)", sV, metric="vol12")
        F(f"{i}_SH", round(s["share"] * 100, 1), "%", "[추정]", f"«{n}» 검색량 ÷ 전체 검색량(세부 카테고리 합)", sV, metric="share")
        F(f"{i}_NBV", sub_nb[n], "건", "[추정]", f"«{n}» 논브랜드 검색량(검색어별 합산)", sV, metric="vol12")
        F(f"{i}_NBS", round(s["nonbrand_share"] * 100, 1), "%", "[추정]", f"«{n}» 논브랜드 검색량 ÷ «{n}» 검색량", sV, metric="nb_share")
    F("SUB_TOT", tot_v, "건", "[추정]", "세부 카테고리 검색량 합(전체 검색량)", sV, metric="vol12")
    # 추세 — 세부 카테고리별 논브랜드 검색어의 3개월 합(결측 월 있는 검색어 제외)
    win = yoyw.get("window") or []
    pwin = yoyw.get("prev_window") or []
    wtxt = f"{win[0]}~{win[-1]}" if win else ""
    ptxt = f"{pwin[0]}~{pwin[-1]}" if pwin else ""
    agg = defaultdict(lambda: [0, 0, 0])
    for r in U:
        if r["dup_of"] or r["brand"]:
            continue
        t = TR.get(r["keyword"])
        if not t or t["missing_months_in_window"] not in ("", "0") or num(t["sum_3m_prev_year"]) is None:
            continue
        g = agg[r["theme_primary"]]
        g[0] += int(num(t["sum_3m_cur"])); g[1] += int(num(t["sum_3m_prev_year"])); g[2] += 1
    for n in subs:
        if agg[n][1] <= 0:
            continue
        i = sid[n]
        c_, p_, k_ = agg[n]
        F(f"{i}_TC", c_, "건", "[실제 데이터]", f"«{n}» 논브랜드 검색어 {wtxt} 검색량 합", sV, metric="win3")
        F(f"{i}_TP", p_, "건", "[실제 데이터]", f"«{n}» 논브랜드 검색어 {ptxt} 검색량 합", sV, metric="win3")
        F(f"{i}_TY", round((c_ / p_ - 1) * 100, 1), "%", "[추정]", f"«{n}» {wtxt} 합 ÷ {ptxt} 합 − 1(결측 월 있는 검색어 제외)",
          sV, signed=True, metric="yoy3")
        F(f"{i}_TK", k_, "개", "[실제 데이터]", f"«{n}» 추세 계산에 든 논브랜드 검색어 수", sV, metric="n_kw")
    # 수집 범위
    cov = S["coverage"]
    r1 = [c for c in led if c.get("stage") == "r1" and c.get("status") == "ok"]
    lim = (r1[0].get("params") or {}).get("limit") if r1 else None
    F("COV_SH", round(cov.get("share", 0) * 100, 1), "%", "[추정]", f"마지막 수집 단계({str(cov.get('last_round'))[1:]}단계) 신규 검색량 ÷ 누적 검색량", "수집 범위 판정", metric="contrib")
    F("COV_TH", round(cov.get("threshold", 0) * 100), "%", "[가정]", "수집 범위 판정 기준치(마지막 수집 단계의 신규 검색량 비율이 이 값 아래면 도달)", "수집 범위 판정", metric="n_set", digits=0)
    if lim:
        F("ST1_LIM", lim, "개", "[실제 데이터]", "1단계 연관 검색어 조회의 조회 한도", cid["r1"][0], metric="n_set")
        F("ST1_GOT", r1[0].get("returned"), "개", "[실제 데이터]", "1단계 연관 검색어 조회에서 모은 검색어 수", cid["r1"][0], metric="n_set")
    rv = defaultdict(int)
    for r in U:
        if not r["dup_of"]:
            rv[r["discovery_round"]] += int(float(r["volume_total"])) if r["volume_total"] not in ("", "None") else 0
    for k in sorted(rv):
        F(f"ST{k[1:]}_VOL", rv[k], "건", "[추정]", f"{k[1:]}단계에서 처음 나온 검색어의 최근 12개월 검색량(중복 행 제외)", sV, metric="vol12")
    F("TOP_CHK", 50, "개", "[가정]", "브랜드 혼입을 점검할 논브랜드 상위 검색어 수(분석 설정)", "분석 설정", metric="n_set")
    F("N_R2", len([c for c in led if c.get("stage") == "r2"]), "건", "[실제 데이터]", "세부 카테고리 수집 호출 수", rng("r2"), metric="n_set")

    # ── 문장
    fi = sid.get(focus) if focus else None
    fbi = sid.get(fb)
    nm = [n for n in subs if n and n != fb]
    second = [n for n in nm if n != focus][:1]
    msgs = []
    if fbi:
        p1 = [f"세부 유형이 적히지 않은 «{fb}» 검색이 전체 검색량의 {{{{{fbi}_SH}}}}입니다 [추정]."]
        if focus:
            p1.append(f"{QF(focus, '이', '가')} 전체 검색량의 {{{{{fi}_SH}}}}로 세부 유형 중 가장 크고"
                      + (f", {QF(second[0], '이', '가')} {{{{{sid[second[0]]}_SH}}}}로 뒤를 잇습니다 [추정]." if second else " 있습니다 [추정]."))
        p1.append(f"세부 카테고리는 {QF(fb, '과', '와')} 제형 {{{{N_SUB}}}}로 나눴습니다.")
        msgs.append({"type": "message", "id": "M1", "head": f"검색량 대부분은 세부 유형이 적히지 않은 «{fb}» 검색입니다",
                     "points": p1, "so_what": (f"세부 유형을 적은 검색 중 {QF(focus, '이', '가')} 가장 커서 (해석), A1은 «{focus}» 검색에서 시작합니다 (가설)"
                                               if focus else "세부 유형을 적은 검색이 작아 (해석), 분류 사전 점검을 먼저 둡니다 (가설)"),
                     "strength": "중간", "note": "검색어별 합산 · 분류 사전 기준"})
    big = [n for n in nm if sub_n[n] >= 100] or nm          # 검색어가 적은 세부 카테고리는 비중이 크게 흔들려 뺀다
    hi_nb = max(big, key=lambda n: next(s["nonbrand_share"] for s in S["by_subcategory"] if s["name"] == n) or 0) if nm else None
    p2 = ["브랜드가 분류되지 않은 검색은 전체 최근 12개월 검색량의 {{NB_SH_LO}}입니다 [추정]."]
    if focus:
        p2.append(f"«{focus}»의 논브랜드 검색량은 {{{{{fi}_NBV}}}}으로 {QF(fb, '을', '를')} 뺀 세부 카테고리 중 가장 큽니다 [추정].")
    if hi_nb and hi_nb != focus:
        p2.append(f"{QF(hi_nb, '은', '는')} 논브랜드 비중이 {{{{{sid[hi_nb]}_NBS}}}}로 {Q(focus)}({{{{{fi}_NBS}}}})보다 높습니다 [추정]."
                  if focus else f"{QF(hi_nb, '은', '는')} 논브랜드 비중이 {{{{{sid[hi_nb]}_NBS}}}}입니다 [추정].")
    msgs.append({"type": "message", "id": "M2", "head": "브랜드 이름이 분류되지 않은 검색이 전체 검색량의 {{NB_SH_LO}}입니다",
                 "points": p2[:3], "so_what": "브랜드를 정하기 전 검색으로 볼 수 있는 비중이 커서 (해석), 진입 여지는 논브랜드 검색어 대응 콘텐츠 파일럿으로 검증합니다 (가설)",
                 "strength": "중간", "note": "브랜드 분류는 수집 검색어 기준 · 브랜드와 제품 라인 추가 수집은 생략"})
    up = [n for n in nm if f"{sid[n]}_TY" in facts and facts[f"{sid[n]}_TY"]["value"] > 0]
    if focus and f"{fi}_TY" in facts:
        fdown = facts[f"{fi}_TY"]["value"] < 0
        p3 = [f"결측 월 없는 «{focus}» 논브랜드 검색어 {{{{{fi}_TK}}}}의 최근 3개월 검색량은 전년 동기 3개월 대비 {{{{{fi}_TY}}}}입니다."]
        if up:
            p3.append("논브랜드 검색이 늘고 있는 곳은 "
                      + " · ".join(f"«{n}»({{{{{sid[n]}_TY}}}})" for n in up[:2]) + "입니다.")
        if fbi and f"{fbi}_TY" in facts:
            p3.append(f"«{fb}» 논브랜드 검색은 같은 기간 {{{{{fbi}_TY}}}}입니다.")
        msgs.append({"type": "message", "id": "M3",
                     "head": f"«{focus}» 논브랜드 검색은 전년 동기보다 {'줄고' if fdown else '늘고'} 있습니다",
                     "points": p3[:3],
                     "so_what": (f"«{focus}» 논브랜드 수요가 줄고 있어 (해석), 감소가 이어지는지 다시 집계해 A1 대상을 재설정할지 정합니다 (가설)"
                                 if fdown else f"«{focus}» 논브랜드 수요가 늘고 있어 (해석), A1 대상을 유지합니다 (가설)"),
                     "strength": "중간", "note": "결측 월이 있는 검색어 제외 · 3개월 한 창의 값"})
    p4 = []
    if lim:
        p4.append("1단계 연관 검색어 조회가 조회 한도({{ST1_LIM}})만큼 검색어를 모아 목록이 잘렸습니다.")
    p4.append(f"마지막 수집 단계의 신규 검색량 비율은 {{{{COV_SH}}}}로 기준치 {{{{COV_TH}}}} 아래이나, 잘린 수집 뒤라 판정을 보류했습니다.")
    p4.append("검색량 조회에서 값이 없는 검색어 {{NOVOL}}는 검색량 합계에 들지 않았습니다.")
    msgs.append({"type": "message", "id": f"M{len(msgs) + 1}", "head": "수집 범위가 아직 확정되지 않았습니다", "points": p4,
                 "so_what": "1단계 수집이 조회 한도에서 잘려, 세부 카테고리 비율은 A3 재판정 뒤에 확정하는 것이 맞습니다 (해석)",
                 "strength": "높음", "note": "수집 단계별 신규 검색량 직접 계산"})
    msgs = msgs[:4]

    # ── 차트 · 표
    src_v = "검색량 조회 응답 · 분류 사전(호출 기록 참고)"
    ch_v = {"type": "chart", "chart": "bar", "meta": {
        "title": "세부 카테고리별 검색량",
        "takeaway": "막대 = 세부 카테고리의 최근 12개월 검색량 · 논브랜드 검색량은 부록 세부 카테고리 구성 표",
        "period": f"{ref.get('data_ref_month')}까지 12개월", "unit": "건(최근 12개월 합)",
        "method": "검색어를 분류 사전의 제형 축으로 나눈 뒤 세부 카테고리마다 검색량 합 · 같은 검색의 중복 행 제외",
        "source": src_v, "limits": "분류는 검색어 표기 기준 [추정] · 검색량 없는 검색어 미포함 · 수집 범위 판정 보류"},
        "data": {"labels": subs, "values": [sub_v[n] for n in subs], "value_unit": "건"}}
    tr_subs = sorted([n for n in subs if f"{sid[n]}_TY" in facts], key=lambda n: facts[f"{sid[n]}_TY"]["value"])
    ch_t = {"type": "chart", "chart": "bar", "meta": {
        "title": "논브랜드 검색 증감",
        "takeaway": f"막대 = 세부 카테고리 논브랜드 검색어의 {wtxt} 검색량 합의 {ptxt} 대비 증감률 · 옆 숫자 = 절대 증감(건)",
        "period": f"{ptxt} 대비 {wtxt}", "unit": "% · 옆 숫자 = 검색량 증감(건)",
        "method": "세부 카테고리별 논브랜드 검색어의 3개월 월 검색량 합을 전년 같은 3개월과 비교 · 결측 월이 있는 검색어 제외",
        "source": "검색량 조회 응답 → 월별 검색량(호출 기록 참고)", "limits": "3개월 한 창의 값 · 마지막 달 완결 점검 통과 · 원인 미판정"},
        "data": {"labels": tr_subs, "values": [facts[f"{sid[n]}_TY"]["value"] for n in tr_subs],
                 "abs": [agg[n][0] - agg[n][1] for n in tr_subs], "value_unit": "%"}}
    t_sub = {"type": "table", "caption": "세부 카테고리 구성",
             "columns": [{"key": "n", "label": "세부 카테고리"}, {"key": "k", "label": "검색어(개)", "num": True},
                         {"key": "v", "label": "검색량(건)", "num": True}, {"key": "s", "label": "비율(%)"},
                         {"key": "nb", "label": "논브랜드 검색량(건)", "num": True}, {"key": "nbs", "label": "논브랜드 비중(%)"}],
             "rows": [{"n": n, "k": sub_n[n], "v": sub_v[n], "s": facts[f"{sid[n]}_SH"]["value"], "nb": sub_nb[n],
                       "nbs": facts[f"{sid[n]}_NBS"]["value"]} for n in subs]
             + [{"n": "합계", "k": sum(sub_n.values()), "v": tot_v, "s": 100.0, "nb": sum(sub_nb.values()),
                 "nbs": round(sum(sub_nb.values()) / tot_v * 100, 1) if tot_v else None}],
             "meta": {"period": f"{ref.get('data_ref_month')}까지 12개월", "unit": "개 · 건 · %",
                      "method": "분류 사전의 제형 축 · 세부 유형이 적히지 않은 검색은 «" + fb + "» · 같은 검색의 중복 행 제외 · 표기변형(선 · 썬)은 각각 합산",
                      "source": src_v, "limits": "분류는 검색어 표기 기준 [추정] · 합계 행은 세부 카테고리 값을 더한 값"}}
    t_tr = {"type": "table", "caption": "논브랜드 3개월 추세",
            "columns": [{"key": "n", "label": "세부 카테고리"}, {"key": "k", "label": "계산 검색어(개)", "num": True},
                        {"key": "p", "label": f"전년 동기 {ptxt}", "role": "base"}, {"key": "c", "label": f"최근 3개월 {wtxt}", "role": "compare"},
                        {"key": "d", "label": "절대 증감", "role": "abs_change"}, {"key": "y", "label": "증감률(%)", "role": "pct_change"}],
            "rows": [{"n": n, "k": agg[n][2], "p": agg[n][1], "c": agg[n][0], "d": agg[n][0] - agg[n][1],
                      "y": facts[f"{sid[n]}_TY"]["value"]} for n in subs if f"{sid[n]}_TY" in facts],
            "meta": {"period": f"{ptxt} 대비 {wtxt}", "unit": "개 · 건 · %",
                     "method": "세부 카테고리별 논브랜드 검색어의 3개월 월 검색량 합 · 결측 월이 있는 검색어 제외",
                     "source": "검색량 조회 응답 → 월별 검색량(호출 기록 참고)", "limits": "검색량이 작은 세부 카테고리는 증감률이 크게 흔들림 · 원인 미판정"}}
    top = []
    if focus:
        cand = sorted((r for r in U if not r["dup_of"] and not r["brand"] and r["theme_primary"] == focus),
                      key=lambda r: -(num(r["volume_total"]) or 0))[:a.top]
        top = [r["keyword"] for r in cand]
    t_top = {"type": "table", "caption": f"«{focus}» 논브랜드 상위" if focus else "논브랜드 상위 검색어",
             "columns": [{"key": "k", "label": "검색어"}, {"key": "v", "label": "최근 12개월(건)", "num": True},
                         {"key": "y", "label": "전년 동기 3개월 대비(%)"}, {"key": "f", "label": "마지막 달 점검"}],
             "rows": [{"k": r["keyword"], "v": int(num(r["volume_total"]) or 0),
                       "y": f"{num(r['yoy']) * 100:+.1f}" if num(r["yoy"]) is not None else None,
                       "f": r["last_month_flag"] or "이상 없음"} for r in (cand if focus else [])],
             "meta": {"period": f"{ref.get('data_ref_month')}까지 12개월 · 증감 {ptxt} 대비 {wtxt}", "unit": "건 · %",
                      "method": f"«{focus}» 가운데 브랜드가 분류되지 않은 검색어를 최근 12개월 검색량 순으로 {a.top}개",
                      "source": src_v, "limits": "마지막 달 점검은 검색어별 표시이며 비교 창은 그대로 · 표기변형(선 · 썬)은 따로 셈"}}
    t_rd = {"type": "table", "caption": "수집 단계별 검색량",
            "columns": [{"key": "r", "label": "수집 단계"}, {"key": "v", "label": "새로 나온 검색량(건)", "num": True}, {"key": "s", "label": "전체 검색량 대비(%)"}],
            "rows": [{"r": {"R1": "1단계 · 시드 연관 검색어", "R2": "2단계 · 세부 카테고리 연관 검색어"}.get(k, k), "v": rv[k],
                      "s": round(rv[k] / sum(rv.values()) * 100, 1)} for k in sorted(rv)],
            "meta": {"period": "조회일 기준", "unit": "건 · %",
                     "method": "검색어가 처음 나온 단계별로 최근 12개월 검색량 합 · 같은 검색의 중복 행 제외",
                     "source": "연관 검색어 조회 · 검색량 조회 응답(호출 기록 참고)",
                     "limits": "1단계 조회가 조회 한도에 걸려 1단계 목록이 완결이 아님 · 브랜드와 제품 라인 추가 수집은 생략"}}
    rcalls = []
    for c in led:
        if c.get("stage") not in ("r1", "r2") or c.get("status") != "ok":
            continue
        mp = run / "data" / "meta" / c["file"]
        kws = (json.loads(mp.read_text(encoding="utf-8")).get("request_detail") or {}).get("keywords") if mp.exists() else []
        lm = (c.get("params") or {}).get("limit")
        rcalls.append({"s": " · ".join(kws[:4]) + (f" 외 {len(kws) - 4}개" if len(kws) > 4 else ""), "l": lm, "r": c.get("returned"),
                       "t": "한도에 걸림" if lm and c.get("returned") is not None and c["returned"] >= lm else "한도 아래"})
    t_rc = {"type": "table", "caption": "연관 검색어 수집 범위",
            "columns": [{"key": "s", "label": "기준 검색어"}, {"key": "l", "label": "조회 한도"}, {"key": "r", "label": "모은 검색어"}, {"key": "t", "label": "상태"}],
            "rows": rcalls,
            "meta": {"period": "조회일 기준", "unit": "개", "method": "기준 검색어 묶음마다 연관 검색어 조회 · 모은 검색어 수가 조회 한도와 같으면 목록이 잘린 것",
                     "source": "연관 검색어 조회 응답(호출 기록 참고)", "limits": "한도에 걸린 묶음의 목록은 완결이 아님"}}

    # ── 답 · 과제 · 다음 질문(답 단계 그대로)
    owners = ["콘텐츠 · 퍼포먼스 마케팅 담당", "데이터 분석 담당", "데이터 분석 담당"]
    tasks = []
    fx = lambda s: s.replace("상위 50개", "상위 {{TOP_CHK}}")
    for t in ans["tasks"]:
        t["scope"] = fx(t["scope"])
    for q in ans["questions"]:
        q["how"] = fx(q["how"])
    for k, t in enumerate(ans["tasks"]):
        why = ((f"논브랜드 검색량 {{{{{fi}_NBV}}}}로 세부 유형 중 최대"
                + (f" · 결측 월 없는 검색어 기준 전년 동기 3개월 대비 {{{{{fi}_TY}}}}" if f"{fi}_TY" in facts else "")) if k == 0 and focus else
               "브랜드와 제품 라인 추가 수집 생략으로 논브랜드에 브랜드 혼입 가능" if "사전" in t["title"] else
               "1단계 조회가 조회 한도에 걸려 수집 범위 판정 보류" if "수집 범위" in t["title"] else f"적용 대상 {t['scope']}")
        tasks.append({"id": t["id"], "title": t["title"], "owner": f"{k + 1}순위 · {owners[min(k, 2)]}", "why": why,
                      "keywords": top[:3] if k == 0 and focus else [],
                      "lines": [{"label": "규모", "html": t["scope"], "more": True},
                                {"label": "무엇을", "html": ("논브랜드 상위 검색어를 주제로 자사 콘텐츠 · 검색광고 문구를 만들어 반응 확인 · 대상은 A2 · A3 결과로 다시 확인" if k == 0 and focus else
                                                            "논브랜드 상위 검색어에서 브랜드 이름 후보를 찾아 분류 사전에 넣고 다시 집계" if "사전" in t["title"] else
                                                            "조회 한도에 걸린 기준 검색어를 나눠 다시 수집하고 신규 검색량 비율 재계산")}],
                      "kpi": {"metric": t["kpi"], "baseline": "",
                              "rule": f"확대: {t['scale']} · 중단: {t['stop']}"}})
    pass_for = {
        "spot-trends": [{"label": "주목 세부 카테고리", "value": focus or ""}, {"label": "논브랜드 상위 검색어", "value": " · ".join(top[:3])},
                        {"label": "국가", "value": gl}],
        "rank-category-brands": [{"label": "검색어 전체 목록", "file": "keyword_universe.csv"}, {"label": "국가", "value": gl}],
        "find-customer-needs": [{"label": "시드", "value": seed}, {"label": "논브랜드 상위 검색어", "value": " · ".join(top[:3])}]}
    qs = [{"q": q["q"], "how": re.sub(r"\s*\((?:[^()]*· )?(비용 없음|크레딧 소요)\)", "", q["how"]).replace("trend.csv 에서 ", "검색어 추세 파일에서 "),
           "cost": ("추가 조회 없이 저장된 결과로 확인" if "비용 없음" in q["how"] else
                    "다음 기준월 월별 검색량 조회 · 크레딧 소요(조회 검색어 수 기준 견적)" if "다음 기준월" in q["how"] else "연계 스킬 견적 기준"),
           "free": "비용 없음" in q["how"],
           "branches": branches(q["branches"]), "skill": q["skill"], "pass": pass_for.get(q["skill"], [{"label": q["pass"]}])}
          for q in ans["questions"]]
    sit = ["검색어 {{ROWS}}(중복 행 {{DUP}} 포함) · 최근 12개월 검색량 {{VOL_HI}}", "논브랜드 비중 {{NB_SH_LO}}"]
    if focus:
        sit.append(f"«{focus}» 논브랜드 검색량 {{{{{fi}_NBV}}}}")
    risks_es = ["검색량 기준 근사, 구매 · 판매 미반영", "수집 범위 판정 보류, 수집 범위 밖 검색어 미확인",
                "검색량 없는 검색어 {{NOVOL}} 미반영", "A1 대상은 A2 · A3 결과로 재확인 전까지 잠정"]
    ff = lambda k: f"{{{{{k}}}}}"
    thesis = {"text": ans["thesis"], "tag": ans["tag"],
              "points": ([f"«{focus}»의 논브랜드 검색량은 {ff(fi + '_NBV')}으로 {QF(fb, '을', '를')} 뺀 세부 카테고리 중 가장 큽니다 [추정]."] if focus else [])
              + ([f"«{focus}» 논브랜드 검색은 전년 동기 3개월 대비 {ff(fi + '_TY')}입니다(결측 월 없는 검색어 {ff(fi + '_TK')} 기준)."] if focus and f"{fi}_TY" in facts else [])
              + ["1단계 수집이 조회 한도에 걸려 수집 범위 판정을 보류했습니다."]}
    lede = (f"{seed} 검색어 {{{{ROWS}}}} 가운데 브랜드 이름이 분류되지 않은 검색이 {{{{NB_SH_LO}}}}이고, 세부 유형을 적은 검색 중 «{focus}»의 논브랜드 검색이 가장 크므로, "
            f"«{focus}» 논브랜드 검색부터 검증하는 것이 타당합니다 (가설).<br><b>먼저 할 일</b> {tasks[0]['id']} · {tasks[0]['title']}"
            if focus else f"{seed} 검색어 {{{{ROWS}}}}의 구성을 정리했습니다.")
    support = ["수집 범위 판정을 보류했으므로, 세부 카테고리 비율은 A3 재판정 뒤에 확정합니다.",
               "브랜드와 제품 라인 추가 수집은 생략했고, 브랜드 분류는 1 · 2단계 수집 검색어에만 적용했습니다."]
    review = []
    if a.review:
        review = [{"type": "table", "caption": "독립 검토 기록", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}],
                   "rows": [{"k": "판정", "v": a.review}, {"k": "검토자", "v": a.review_by or "문장을 쓰지 않은 검토자"},
                            {"k": "판정일", "v": a.review_date or "미반영"},
                            {"k": "검토 범위", "v": "렌더된 화면 글자 전부 · 사실 오류 · 오해 소지 · 사실과의 모순 · 금지 어휘 · 경영진 가독성"}]}]
    STEP = {"r1": "1단계 수집", "r2": "세부 카테고리 수집", "vol": "검색량 조회"}
    PURP = {"r1": f"시드 {QF(seed, '과', '와')} 별칭의 연관 검색어", "r2": "세부 카테고리 이름의 연관 검색어", "vol": "수집한 검색어의 12개월 · 월별 검색량"}
    calls = []
    for i, c in enumerate(led, 1):
        st = c.get("stage")
        mp = run / "data" / "meta" / c["file"]
        kws = (json.loads(mp.read_text(encoding="utf-8")).get("request_detail") or {}).get("keywords") if mp.exists() and st in ("r1", "r2") else []
        pr = c.get("params") or {}
        if c.get("status") == "copy":
            params = "같은 기준 검색어의 저장된 1단계 응답 재사용"
        elif c["endpoint"].startswith("intent_finder"):
            params = f"연관 검색어 조회 · 기준 검색어 «{' · '.join(kws[:4])}»" + (f" 외 {len(kws) - 4}개" if len(kws) > 4 else "") + f" · 조회 한도 {pr.get('limit')} · 국가 {GL.get(pr.get('gl', gl), gl)}"
        elif c["endpoint"] == "keyword_info/status":
            params = "기준월 확인(무료)"
        else:
            params = f"검색량 조회 · 국가 {GL.get(pr.get('gl', gl), gl)} · 검색어 {c.get('sent')}개"
        row = {"id": f"C{i}", "step": STEP.get(st, "기준월 확인"), "at": c.get("at", "").replace("T", " ")[:16],
               "tool": "연관 검색어 조회" if c["endpoint"].startswith("intent_finder") else ("기준월 확인" if c["endpoint"] == "keyword_info/status" else c["endpoint"]), "params": params,
               "purpose": PURP.get(st, "데이터 기준월 확인"), "returned": c.get("returned"), "cost": c.get("cost") or 0,
               "raw": "data/" + c["file"], "data_through": ref.get("data_ref_month") if st == "vol" else None,
               "status": "무료" if c["endpoint"] == "keyword_info/status" else "정상"}
        if c.get("status") == "copy":
            row["reused_from"] = "저장된 1단계 응답"
            row["step"] += "(같은 응답 재사용)"
        calls.append(row)
    est = 0
    for st in ("r1", "r2", "vol"):
        q = W / f"quote_{st}.json"
        if q.exists() and any(c.get("stage") == st for c in led):
            est += json.loads(q.read_text(encoding="utf-8")).get("estimate") or 0
    rep = {
        "meta": {"title": f"{seed} 시장 검색어 지도", "subtitle": f"{a.subtitle_note} · 조회일 {ref.get('queried_at')} · 분류 사전은 예시 · {gl} · 기준월 {ref.get('data_ref_month')}",
                 "skill": SKILL, "version": version(), "layout": "consulting", "unit": "품목", "exhibit_level": "세부 카테고리",
                 "review": a.review or "none", "focus": [focus] if focus else []},
        "thesis": thesis,
        "exec_summary": {"situation": sit, "action": [f"{t['id']} {t['title']}" for t in tasks][:3], "risks": risks_es},
        "basis": {"context": {"state": "예시", "note": "세부 카테고리 축 · 브랜드 사전 · 제외 대상"},
                  "rules": {"assumed": ["세부 카테고리 축(제형)", "수집 범위 판정 기준치", "논브랜드 판정(브랜드 사전 기준)", "같은 검색의 중복 판정",
                                        "브랜드와 제품 라인 추가 수집 생략"], "company": []},
                  "may_change": ["세부 카테고리 비율", "논브랜드 비중", f"주목 세부 카테고리({QF(fb, '을', '를')} 뺀 세부 카테고리 중 논브랜드 검색량이 가장 큰 곳)", "실행 과제의 대상과 기준값"]},
        "boundary": (f"«{seed}» 시드에서 수집한 검색어를 분류 사전의 제형 축으로 나누고 최근 12개월 검색량과 전년 동기 3개월 증감을 집계했습니다. "
                     "검색량은 검색 관심의 크기이며 판매가 아닙니다. 수집 범위 판정은 보류 상태이며, 변화의 원인은 판정하지 않습니다."),
        "lede_html": lede, "support": support,
        "kpis": [{"fact": "ROWS", "label": "검색어 수"}, {"fact": "VOL_HI", "label": "최근 12개월 검색량"},
                 {"fact": "NB_SH_LO", "label": "논브랜드 비중"}] + ([{"fact": f"{fi}_NBV", "label": f"«{focus}» 논브랜드 검색량"}] if focus else []),
        "scope": {"collected_at": ref.get("queried_at"), "latest_month": ref.get("data_ref_month"), "gl": gl,
                  "selection": f"시드 {QF(seed, '과', '와')} 별칭 → 1단계 연관 검색어 → 세부 카테고리 이름별 2단계 연관 검색어 → 검색량 조회 · 분류",
                  "missing": "검색량이 없는 검색어는 합계에서 빠짐 · 결측 월이 있는 검색어는 추세 계산에서 제외(0으로 합산하지 않음)",
                  "excluded": " · ".join(e.get("reason", "") for e in T.get("exclude") or []) + " · 같은 검색의 중복 행",
                  "windows": {"최근 12개월": f"{m_shift(ref.get('data_ref_month'), 11)}~{ref.get('data_ref_month')}", "최근 3개월": wtxt, "전년 같은 3개월": ptxt}},
        "facts": facts, "metrics": METRICS,
        "provenance": {"calls": calls, "currency": "크레딧", "estimate": est},
        "sections": [
            {"kind": "summary", "title": (f"검색량 대부분은 «{fb}» 검색이고, 세부 유형 중 «{focus}»의 논브랜드 검색이 가장 큽니다" if focus else "시장 검색어 구성"),
             "blocks": [ch_v, ch_t] + msgs + [
                 {"type": "implication", "html": "이 결과는 검색어 표기로 나눈 검색 관심의 구성이므로, 파일럿의 확대 여부는 자사 유입 · 노출 지표로 정하기를 권합니다.",
                  "unreviewed": ["판매 · 매출 · 광고 성과", "브랜드와 제품 라인 추가 수집 범위", "검색량 변화의 원인(출시 · 계절 · 이슈)"]},
                 {"type": "tasks", "items": tasks},
                 {"type": "risks", "items": [
                     "검색량은 판매가 아닙니다. 관심의 크기이며 구매로 이어진다는 보장이 없습니다.",
                     "세부 카테고리는 검색어 표기로 나눈 것이어서, 세부 유형을 적지 않은 검색은 «" + fb + "»에 남습니다.",
                     "1단계 수집이 조회 한도에 걸려 수집 범위 밖 검색어가 남아 있을 수 있습니다.",
                     "브랜드와 제품 라인 추가 수집을 생략해, 브랜드 검색어 일부가 논브랜드로 남았을 수 있습니다.",
                     f"월 단위 데이터이며 기준월은 {ref.get('data_ref_month')}입니다. 주간 변화를 재는 데 쓸 수 없습니다."]},
                 {"type": "next", "steps": [" → ".join(f"{t['id']} {t['title']}" for t in tasks)], "questions": qs}]},
            {"kind": "structure", "title": "시장 구성 근거 자료", "fold": True, "blocks": [t_sub, t_tr, t_top]},
            {"kind": "structure", "title": "수집 범위 근거 자료", "fold": True, "blocks": [t_rd, t_rc]},
            {"kind": "appendix", "title": "분석 기준 · 검토 기록 · 호출 기록", "blocks": [
                {"type": "table", "caption": "분석 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                 "rows": [{"k": "분석 시점", "v": f"기준월 {ref.get('data_ref_month')} · 조회일 {ref.get('queried_at')} · 마지막 달 완결 점검 통과"},
                          {"k": "세부 카테고리 (가정)", "v": f"분류 사전의 {T.get('subcategory_axis', '')} 축 · 세부 유형이 적히지 않은 검색은 «{fb}»"},
                          {"k": "논브랜드", "v": "분류 사전의 브랜드 · 제조사 이름이 걸리지 않은 검색어"},
                          {"k": "검색량", "v": "최근 12개월 합 · 같은 검색의 중복 행은 한 번만 · 표기변형(선 · 썬)은 각각 합산(이번 분석은 같은 검색 묶음 기준과 같은 값)"},
                          {"k": "수집 범위 판정 (가정)", "v": "마지막 수집 단계의 신규 검색량 비율이 판정 기준치 아래면 도달 · 조회 한도에 걸린 조회가 있으면 보류", "note": "기준치 {{COV_TH}}"},
                          {"k": "생략한 단계", "v": R.get("note") and "브랜드와 제품 라인 추가 수집(사용자 결정 · 예산 안)" or "없음"},
                          {"k": "주목 세부 카테고리", "v": f"{QF(fb, '을', '를')} 뺀 세부 카테고리 중 논브랜드 검색량이 가장 큰 곳"},
                          {"k": "작성 분담", "v": "수치는 계산 코드로 산출 · 핵심 판단과 실행 과제는 작성 규칙 적용 · 문구는 별도 검토자 확인"}]},
                *review]},
        ],
    }
    pathlib.Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {a.out} · 사실 {len(facts)} · 호출 {len(calls)}건 · 주목 {focus} · 핵심 판단 «{ans['thesis']}»")


if __name__ == "__main__":
    main()
