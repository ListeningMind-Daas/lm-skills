#!/usr/bin/env python3
"""리포트 세 문서 입력 — 저장된 실행 폴더를 report.json(분석 리포트 · 전략 브리프 · 부록)으로 바꾼다. 호출 없음 · 0크레딧.

    python3 scripts/to_report.py <실행 폴더> -o report.json [--review PASS --review-by 검토자 --review-date 2026-12-14]
    python3 scripts/render_report.py report.json -o report.html

읽는 것(실행 폴더): benchmark.json(설정) · out/benchmark_<cat>.csv · bounds_<cat>.csv · message_share_<cat>.csv ·
theme_coverage_<cat>.csv · ledger.json(호출 원장) · body_stage1.json · body_stage2.json(조회 조건).
- 숫자는 모두 facts 에 계산 근거(calc)와 함께 올리고, 문장은 {{ID}} 로만 부른다. 이 스크립트가 숫자를 만들지 않는다 —
  CSV 의 값을 옮기거나(점유율 · 증감) 같은 CSV 의 월 검색량을 더한다(전년 동기 3개월 합).
- 핵심 판단 · 실행 과제 · 후속 검증 과제는 brand_benchmark.py 의 답 단계(bench_answer)를 그대로 쓴다.
- 호출 기록은 ledger.json 에서만 만든다(이번 실행의 호출 비용 · 계정의 월간 누적은 쓰지 않는다).
- 경고 기준은 brand_benchmark.py 를 돌릴 때와 같은 값으로 준다(--sov-pp · --yoy-pct · --gate · --min-theme-coverage).
"""
import argparse, csv, glob, json, pathlib, re, sys
from types import SimpleNamespace

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from brand_benchmark import bench_answer, CELL_S2, ALONE_WARN  # noqa: E402
from bench_common import shift, NONBRAND, MULTI  # noqa: E402

SKILL = "benchmark-competitors"


def rows(p):
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(x):
    if x in ("", None):
        return None
    try:
        return float(x)
    except ValueError:
        return None


def version():
    m = re.search(r"^\s*version:\s*\"?([\d.]+)", (HERE.parent / "SKILL.md").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else ""


def mj(m, a, b):
    """월 표기(2026-10) 뒤 조사 — 끝자리 읽기에 받침이 있으면 a(0 · 1 · 3 · 6 · 7 · 8)"""
    return a if str(m)[-1:] in "013678" else b


def branches(s):
    """«A일 경우 X · B일 경우 Y» → [{if, then}]"""
    segs = []
    for part in s.split(" · "):        # 갈래는 «… 경우 …» 하나씩 · 조건 안의 « · »(비교 · 구매)는 앞 조각에 붙인다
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
    {"id": "vol_month", "name": "월 검색량", "kind": "원값", "source": "월별 검색량 조회 → 월별 검색량",
     "formula": "같은 뜻의 표기변형은 대표 검색어 하나로 집계(네이버에서만 따로 잡히는 표기변형은 네이버 검색량만 더함) · 한국은 구글 · 네이버 합", "unit": "건"},
    {"id": "sum3", "name": "3개월 검색량 합", "kind": "집계", "inputs": ["vol_month"],
     "formula": "분석 월로 끝나는 3개월(또는 전년 같은 3개월)의 월 검색량 합", "unit": "건"},
    {"id": "yoy3", "name": "전년 동기 3개월 증감률", "kind": "파생", "inputs": ["sum3"],
     "formula": "(최근 3개월 합 − 전년 같은 3개월 합) ÷ 전년 같은 3개월 합 × 100", "unit": "%"},
    {"id": "sov_brandset", "name": "브랜드 합 대비 점유율", "kind": "파생", "inputs": ["vol_month"],
     "formula": "브랜드 월 검색량 ÷ 비교 브랜드 월 검색량 합 × 100", "unit": "%"},
    {"id": "sov_category", "name": "카테고리 대비 비중", "kind": "파생", "inputs": ["vol_month"],
     "formula": "구분별 월 검색량 ÷ (비교 브랜드 + 여러 브랜드 검색 + 브랜드 없는 검색) 월 검색량 합 × 100", "unit": "%"},
    {"id": "sov_delta", "name": "점유율 변화", "kind": "파생", "inputs": ["sov_brandset"],
     "formula": "분석 월 점유율 − 비교 월(전월 또는 전년 동월) 점유율", "unit": "%p"},
    {"id": "vol12", "name": "12개월 검색량", "kind": "집계", "source": "검색량 요약 조회 · 월별 검색량 조회 → 12개월 검색량",
     "formula": "같은 검색 묶음마다 묶음 기준(최댓값 하나) 또는 개별 집계(표기변형을 각각 합산 · 구글 값은 한 번만)를 더함", "unit": "건"},
    {"id": "theme_share", "name": "테마 내 점유", "kind": "파생", "inputs": ["vol_month"],
     "formula": "그 수식어 테마 안 브랜드 월 검색량 ÷ 테마 월 검색량 합 × 100", "unit": "%"},
    {"id": "alerts", "name": "경고 수", "kind": "판정", "inputs": ["sov_delta", "yoy3", "theme_share", "th_sov", "th_yoy"],
     "formula": "점유율 변화 · 전년 동기 증감 · 테마 내 점유 이동이 기준을 넘은 항목 수", "unit": "건"},
    {"id": "n_set", "name": "분석 설정 수", "kind": "기준값", "formula": "설정 파일의 브랜드 수 · 산출 월 수", "unit": "개"},
    {"id": "th_sov", "name": "점유율 경고 기준", "kind": "기준값", "formula": "점유율 변화 경고 기준(설정 값)", "unit": "%p"},
    {"id": "th_yoy", "name": "전년 동기 경고 기준", "kind": "기준값", "formula": "전년 동기 3개월 증감률 경고 기준(설정 값)", "unit": "%"},
    {"id": "th_gate", "name": "전년 동기 최소 검색량", "kind": "기준값", "formula": "전년 같은 3개월 검색량이 이 값 미만이면 증감률 미산출", "unit": "건"},
    {"id": "th_cov", "name": "테마 커버리지 기준", "kind": "기준값", "formula": "테마 커버리지가 이 값 미만이면 메시지 경고 보류", "unit": "%"},
]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--sov-pp", type=float, default=2.0)
    ap.add_argument("--yoy-pct", type=float, default=0.20)
    ap.add_argument("--gate", type=int, default=3000)
    ap.add_argument("--min-theme-coverage", type=float, default=0.5)
    ap.add_argument("--review", default="", help="문장을 쓰지 않은 검토자의 판정(PASS · REVISE)")
    ap.add_argument("--review-by", default="")
    ap.add_argument("--review-date", default="")
    ap.add_argument("--subtitle-note", default="실측 예시", help="부제 앞 표시")
    a = ap.parse_args()
    run = pathlib.Path(a.run)
    cfg = json.loads((run / "benchmark.json").read_text(encoding="utf-8"))
    brands, focal = cfg["brands"], cfg.get("focal_brand", "")
    found = sorted(glob.glob(str(run / "out" / "benchmark_*.csv")))
    if not found:
        sys.exit("out/benchmark_<category>.csv 가 없다 — brand_benchmark.py 먼저")
    cat = pathlib.Path(found[0]).stem[len("benchmark_"):]
    B = rows(run / "out" / f"benchmark_{cat}.csv")
    BD = {r["brand"]: r for r in rows(run / "out" / f"bounds_{cat}.csv")}
    MS = rows(run / "out" / f"message_share_{cat}.csv")
    TC = rows(run / "out" / f"theme_coverage_{cat}.csv")
    ledger = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    gl = json.loads((run / "body_stage2.json").read_text(encoding="utf-8")).get("gl", "")
    cat_name = (cfg.get("category_terms") or [cat])[0]
    end, data_ref = B[0]["analysis_end_month"], B[0]["data_ref_month"]
    months = sorted({r["month"] for r in B})
    themes = [t["name"] for t in cfg.get("themes", [])]
    V = {(r["brand"], r["month"]): r for r in B}
    at = {}
    for b in brands + [MULTI, NONBRAND]:
        r = dict(V[(b, end)])
        for k in ("sov_brandset", "sov_category", "sov_brandset_delta_prev_month_pp", "sov_brandset_delta_prev_year_pp",
                  "yoy_3m", "brand_alone_share"):
            x = num(r[k]); r[k] = "" if x is None else x
        r["yoy_gated_out"] = int(r["yoy_gated_out"] or 0)
        at[b] = r
    vol = lambda b, m: num(V[(b, m)]["volume"]) if (b, m) in V else None
    def s3(b, m):
        xs = [vol(b, shift(m, i)) for i in range(3)]
        return None if None in xs else int(sum(xs))
    prev_y = shift(end, 12)
    ms = {(x["month"], x["theme"], x["brand"]): x for x in MS}
    tsh = lambda m, t, b: num(ms[(m, t, b)]["share_within_theme"]) if (m, t, b) in ms else None

    # ── 경고 · 판정 보류 (brand_benchmark.py 와 같은 규칙 · 같은 CSV 값)
    cov = {}
    for t in themes:
        v1 = sum(num(x["stage1_volume_12m_lo"]) or 0 for x in TC if x["theme"] == t)
        v2 = sum(num(x["stage2_volume_12m_lo"]) or 0 for x in TC if x["theme"] == t)
        cov[t] = (v2 / v1) if v1 else None
    weak = [t for t in themes if cov[t] is not None and cov[t] < a.min_theme_coverage]
    alerts, held, gaps, moves = [], [], [], []
    for b in brands:
        r = at[b]
        for col in ("sov_brandset_delta_prev_year_pp", "sov_brandset_delta_prev_month_pp"):
            if r[col] != "" and abs(r[col]) >= a.sov_pp:
                alerts.append((b, col))
        if r["yoy_3m"] != "" and abs(r["yoy_3m"]) >= a.yoy_pct:
            alerts.append((b, "yoy_3m"))
    if focal:
        cell = {(x["theme"], x["brand"]): x for x in TC}
        for t in themes:
            comp = [(b, vol_t) for b in brands if b != focal and (vol_t := num(ms.get((end, t, b), {}).get("volume"))) not in (None, 0)]
            if not comp:
                continue
            c = cell.get((t, focal), {})
            fv = num(ms.get((end, t, focal), {}).get("volume"))
            if c.get("cell_status") == CELL_S2:
                if fv == 0:
                    gaps.append((t,)); alerts.append((focal, "gap"))
            elif (num(c.get("stage1_volume_12m_lo")) or 0) == 0 and c.get("stage1_groups") not in ("", None) and int(c.get("stage1_groups") or 0) > 0:
                gaps.append((t,)); alerts.append((focal, "gap"))
            else:
                held.append((t, focal))
    for t in themes:
        for b in brands:
            cur, old = tsh(end, t, b), tsh(prev_y, t, b)
            if cur is not None and old is not None and abs(cur - old) * 100 >= a.sov_pp and b != focal:
                if t in weak:
                    held.append((t, b))
                else:
                    moves.append((b, t)); alerts.append((b, "move"))
    flips = [b for b in brands if BD[b]["rank_flip"] == "yes"]
    for b in flips:
        alerts.append((b, "flip"))
    heavy = [b for b in brands if isinstance(at[b]["brand_alone_share"], float) and at[b]["brand_alone_share"] >= ALONE_WARN]
    ok_month = all(V[(b, end)]["month_complete"] == "1" for b in brands)
    ans = bench_answer(SimpleNamespace(sov_pp=a.sov_pp), SimpleNamespace(focal=focal), at, end, data_ref, brands, ok_month,
                       alerts, held, gaps, moves, heavy, flips, [], weak)

    # ── 사실 목록
    facts = {}
    def F(k, value, unit, label, calc, source="C2", signed=False, metric=None, digits=None):
        facts[k] = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc, "metric": metric}
        if signed:
            facts[k]["signed"] = True
        if digits is not None:
            facts[k]["digits"] = digits
        return "{{" + k + "}}"
    bid = {b: f"B{i}" for i, b in enumerate(brands, 1)}
    s3w = f"{shift(end, 2)}~{end}"
    s3p = f"{shift(prev_y, 2)}~{prev_y}"
    def dyr(b):
        """전년 동월 대비 점유 변화 — 화면에 보이는 두 점유율(소수 한 자리)의 차로 맞춘다"""
        ly_ = num(V[(b, prev_y)]["sov_brandset"]) if (b, prev_y) in V else None
        now_ = at[b]["sov_brandset"]
        if ly_ is not None and now_ != "":
            return round(round(now_ * 100, 1) - round(ly_ * 100, 1), 1)
        return round(at[b]["sov_brandset_delta_prev_year_pp"], 1)

    for b in brands:
        i, r = bid[b], at[b]
        F(f"{i}_VOL", int(vol(b, end)), "건", "[실제 데이터]", f"{b} {end} 월 검색량(대표 검색어 합)", metric="vol_month")
        if r["sov_brandset"] != "":
            F(f"{i}_SOV", round(r["sov_brandset"] * 100, 1), "%", "[추정]", f"{b} {end} 검색량 ÷ 비교 브랜드 {len(brands)}개 검색량 합", metric="sov_brandset")
        ly = num(V[(b, prev_y)]["sov_brandset"]) if (b, prev_y) in V else None
        if ly is not None:
            F(f"{i}_SOV_LY", round(ly * 100, 1), "%", "[추정]", f"{b} {prev_y} 브랜드 합 대비 점유율", metric="sov_brandset")
        F(f"{i}_CAT", round(r["sov_category"] * 100, 1), "%", "[추정]", f"{b} {end} 검색량 ÷ 카테고리 전체 검색량", metric="sov_category")
        if r["sov_brandset_delta_prev_year_pp"] != "":
            F(f"{i}_DY", dyr(b), "%p", "[추정]", f"{b} 점유율 {end} − {prev_y}", signed=True, metric="sov_delta")
        if r["sov_brandset_delta_prev_month_pp"] != "":
            F(f"{i}_DM", round(r["sov_brandset_delta_prev_month_pp"], 1), "%p", "[추정]", f"{b} 점유율 {end} − {shift(end, 1)}", signed=True, metric="sov_delta")
        cur, prv = s3(b, end), s3(b, prev_y)
        if cur is not None and prv is not None:
            F(f"{i}_S3", cur, "건", "[실제 데이터]", f"{b} {s3w} 월 검색량 합", metric="sum3")
            F(f"{i}_S3_LY", prv, "건", "[실제 데이터]", f"{b} {s3p} 월 검색량 합", metric="sum3")
        if r["yoy_3m"] != "":
            F(f"{i}_Y3", round(r["yoy_3m"] * 100, 1), "%", "[추정]", f"{b} ({s3w} 합 ÷ {s3p} 합 − 1)", signed=True, metric="yoy3")
        bd = BD[b]
        F(f"{i}_V12", int(num(bd["volume_12m_lo"])), "건", "[추정]", f"{b} 12개월 검색량(묶음 기준 · 같은 뜻의 표기변형은 최댓값 하나)", source="C1", metric="vol12")
        F(f"{i}_V12H", int(num(bd["volume_12m_hi"])), "건", "[추정]", f"{b} 12개월 검색량(개별 집계 · 표기변형을 각각 합산)", source="C1", metric="vol12")
    nb = at[NONBRAND]
    F("NB_SH", round(nb["sov_category"] * 100, 1), "%", "[추정]", f"브랜드 없는 검색 {end} 검색량 ÷ 카테고리 전체 검색량", metric="sov_category")
    if nb["yoy_3m"] != "":
        F("NB_Y3", round(nb["yoy_3m"] * 100, 1), "%", "[추정]", f"브랜드 없는 검색 ({s3w} 합 ÷ {s3p} 합 − 1)", signed=True, metric="yoy3")
    F("NB_VOL", int(vol(NONBRAND, end)), "건", "[실제 데이터]", f"브랜드 없는 검색 {end} 월 검색량", metric="vol_month")
    mv = {}
    for k, (b, t) in enumerate(moves, 1):
        F(f"MV{k}_OLD", round(tsh(prev_y, t, b) * 100, 1), "%", "[추정]", f"{b}의 «{t}» 테마 내 점유 {prev_y}", metric="theme_share")
        F(f"MV{k}_NOW", round(tsh(end, t, b) * 100, 1), "%", "[추정]", f"{b}의 «{t}» 테마 내 점유 {end}", metric="theme_share")
        F(f"MV{k}_D", round(round(tsh(end, t, b) * 100, 1) - round(tsh(prev_y, t, b) * 100, 1), 1), "%p", "[추정]", f"{b}의 «{t}» 테마 내 점유 {end} − {prev_y}", signed=True, metric="theme_share")
        mv[(b, t)] = k
    F("N_ALERT", len(alerts), "건", "[추정]", "점유율(전년 동월 · 전월) · 전년 동기 3개월 · 테마 내 점유 이동 · 순위 뒤집힘 경고 수", metric="alerts")
    AK = {"sov_brandset_delta_prev_year_pp": "AL_DY", "sov_brandset_delta_prev_month_pp": "AL_DM", "yoy_3m": "AL_Y3", "move": "AL_MV", "gap": "AL_GAP", "flip": "AL_FL"}
    AN = {"AL_DY": "점유율 전년 동월 대비 변화 경고", "AL_DM": "점유율 전월 대비 변화 경고", "AL_Y3": "전년 동기 3개월 증감률 경고",
          "AL_MV": "테마 내 점유 이동 경고", "AL_GAP": "메시지 공백 경고", "AL_FL": "순위 뒤집힘 경고"}
    for col, k in AK.items():
        F(k, sum(1 for _, c in alerts if c == col), "건", "[추정]", AN[k], metric="alerts")
    F("N_HELD", len(held), "건", "[추정]", "테마 커버리지 미달 · 조회 기준 밖 칸으로 판정을 보류한 항목 수", metric="alerts")
    F("N_BR", len(brands), "개", "[실제 데이터]", "설정 파일의 비교 브랜드 수", metric="n_set")
    F("N_MONTHS", len(months), "개월", "[실제 데이터]", f"산출 기간 {months[0]}~{months[-1]}", metric="n_set")
    F("TH_SOV", a.sov_pp, "%p", "[가정]", "점유율 변화 경고 기준(설정 값)", source="분석 설정(가정)", metric="th_sov")
    F("TH_YOY", round(a.yoy_pct * 100), "%", "[가정]", "전년 동기 3개월 증감률 경고 기준(설정 값)", source="분석 설정(가정)", metric="th_yoy", digits=0)
    F("GATE", a.gate, "건", "[가정]", "전년 같은 3개월 최소 검색량(설정 값)", source="분석 설정(가정)", metric="th_gate")
    F("TH_COV", round(a.min_theme_coverage * 100), "%", "[가정]", "테마 커버리지 기준(설정 값)", source="분석 설정(가정)", metric="th_cov", digits=0)

    # ── 주목 브랜드(답 단계와 같은 대상)와 문장
    Fb = focal or max([b for b in brands if at[b]["sov_brandset_delta_prev_year_pp"] != ""] or brands,
                      key=lambda b: abs(at[b]["sov_brandset_delta_prev_year_pp"] or 0))
    fi = bid[Fb]
    dyF = at[Fb]["sov_brandset_delta_prev_year_pp"]
    word = lambda x: "낮아지고" if x < 0 else "높아지고"
    f_moves = [(b, t) for b, t in moves if b == Fb]
    up = [b for b in brands if b != Fb and at[b]["sov_brandset_delta_prev_year_pp"] != "" and at[b]["sov_brandset_delta_prev_year_pp"] >= a.sov_pp]
    dn = [b for b in brands if b != Fb and at[b]["sov_brandset_delta_prev_year_pp"] != "" and at[b]["sov_brandset_delta_prev_year_pp"] <= -a.sov_pp]
    y3 = {b: at[b]["yoy_3m"] for b in brands if at[b]["yoy_3m"] != ""}
    all_down = len(y3) == len(brands) and all(v < 0 for v in y3.values())
    tq = lambda t: f"«{t}»"

    msgs = []
    pts = [f"{Fb}의 브랜드 합 대비 점유율은 {{{{{fi}_SOV}}}}로 전년 동월({{{{{fi}_SOV_LY}}}}) 대비 {{{{{fi}_DY}}}}입니다."]
    pts += [f"{tq(t)} 테마 내 {Fb} 점유는 전년 동월 {{{{MV{mv[(b, t)]}_OLD}}}}에서 {{{{MV{mv[(b, t)]}_NOW}}}}로 바뀌고 있습니다 [추정]." for b, t in f_moves[:2]]
    if len(pts) < 3 and f"{fi}_Y3" in facts:
        pts.append(f"{Fb}의 전년 동기 3개월 검색량 증감률은 {{{{{fi}_Y3}}}}입니다.")
    msgs.append({"type": "message", "id": "M1", "head": f"{Fb} 점유율이 전년 동월보다 {word(dyF)} 있습니다", "points": pts[:3],
                 "so_what": (f"테마 내 점유 이동이 {' · '.join(tq(t) for _, t in f_moves[:2])}에서 함께 나타나므로 (해석), A1은 해당 테마 검색어에서 시작합니다 (가설)"
                             if f_moves else f"테마 내 점유 이동은 기준 아래여서 (해석), A1은 {Fb} 수식어 검색 전체로 둡니다 (가설)"),
                 "strength": "중간" if f_moves else "낮음",
                 "note": "점유율 변화는 기준 이상 · 테마 분류는 수식어 사전 기준 [추정] · 검색량이 작은 테마 칸은 비율이 크게 흔들림"})
    if up:
        names = " · ".join(up[:2])
        pts = [", ".join(f"{b} {{{{{bid[b]}_DY}}}}" for b in up[:2]) + f"로 경고 기준 {{{{TH_SOV}}}}를 넘습니다."]
        if all(b in y3 for b in up[:2]):
            pts.append(f"{names}의 전년 동기 3개월 검색량 증감률은 " + ", ".join(f"{{{{{bid[b]}_Y3}}}}" for b in up[:2]) + "입니다.")
        um = [(b, t) for b, t in moves if b in up[:2]]
        if um:
            b, t = um[0]
            pts.append(f"{tq(t)} 테마 내 {b} 점유는 전년 동월 {{{{MV{mv[(b, t)]}_OLD}}}}에서 {{{{MV{mv[(b, t)]}_NOW}}}}로 바뀌고 있습니다 [추정].")
        neg = all(b in y3 and y3[b] < 0 for b in up[:2])
        msgs.append({"type": "message", "id": "M2", "head": f"{names}의 점유율은 전년 동월보다 높아지고 있습니다", "points": pts[:3],
                     "so_what": ("점유율이 오른 브랜드도 전년 동기 3개월 검색량은 줄고 있어 (해석), 점유율 상승을 수요 증가로 읽지 않습니다 (가설)" if neg
                                 else "점유율 상승이 검색량 증가와 함께 나타나 (해석), 경쟁 대응은 A1 결과를 본 뒤 정합니다 (가설)"),
                     "strength": "중간", "note": "분석 월 한 달의 전년 동월 비교 · 3개월 합은 별도 기준"})
    if all_down:
        lo_b, hi_b = min(y3, key=y3.get), max(y3, key=y3.get)
        pts = [f"전년 동기 3개월 감소폭이 가장 큰 브랜드는 {lo_b}({{{{{bid[lo_b]}_Y3}}}}), 가장 작은 브랜드는 {hi_b}({{{{{bid[hi_b]}_Y3}}}})입니다.",
               "브랜드 없는 검색의 카테고리 대비 비중은 {{NB_SH}}, 전년 동기 3개월 증감률은 {{NB_Y3}}입니다."]
        msgs.append({"type": "message", "id": f"M{len(msgs) + 1}", "head": "비교 브랜드 {{N_BR}} 모두 전년 동기 3개월 검색량이 줄고 있습니다",
                     "points": pts, "so_what": "비교 브랜드 모두 검색이 줄고 있어 (해석), A1 성과는 검색량이 아니라 테마 내 점유율로 판단하는 것이 맞습니다 (가설)",
                     "strength": "높음", "note": "월 검색량 직접 계산" + (" · 분석 월 한 달 기준으로는 검색량이 늘어난 브랜드도 있음(" + " · ".join(b for b in brands if vol(b, end) > (vol(b, prev_y) or 0)) + ")" if any(vol(b, end) > (vol(b, prev_y) or 0) for b in brands) else "")})
    elif dn:
        b = dn[0]
        msgs.append({"type": "message", "id": f"M{len(msgs) + 1}", "head": f"{b}의 점유율도 전년 동월보다 낮아지고 있습니다",
                     "points": [f"{b}의 점유율 변화는 {{{{{bid[b]}_DY}}}}입니다.", "브랜드 없는 검색의 카테고리 대비 비중은 {{NB_SH}}입니다."],
                     "so_what": "하락 브랜드가 둘 이상이어서 (해석), A1 결과를 본 뒤 대상 확대를 정합니다 (가설)", "strength": "중간"})
    if len(msgs) < 2:
        msgs.append({"type": "message", "id": "M2", "head": "브랜드 없는 검색이 카테고리의 큰 비중을 차지합니다",
                     "points": ["브랜드 없는 검색의 카테고리 대비 비중은 {{NB_SH}}입니다."],
                     "so_what": "브랜드 합 대비 점유율만 보면 이 수요가 빠지므로 (해석), 카테고리 대비 비중을 함께 봅니다 (가설)", "strength": "중간"})

    # ── 차트 · 표
    lab = lambda b: f"{b} · 주목" if b == Fb else b
    order = sorted(brands, key=lambda b: at[b]["sov_brandset_delta_prev_year_pp"] if at[b]["sov_brandset_delta_prev_year_pp"] != "" else 0)
    src2 = "월별 검색량 조회 응답(호출 기록 참고)"
    ch_dy = {"type": "chart", "chart": "bar", "meta": {
        "title": "브랜드별 점유율 변화",
        "takeaway": "막대 = 브랜드 합 대비 점유율의 전년 동월 대비 변화 · 옆 «절대» 숫자 = 같은 달 검색량의 전년 동월 대비 증감(건)",
        "period": f"{prev_y} 대비 {end}", "unit": "%p · 옆 숫자 = 검색량 증감(건)",
        "method": "분석 월 점유율 − 전년 동월 점유율 · 분모는 비교 브랜드 검색량 합 · 같은 뜻의 표기변형은 한 번만 집계",
        "source": src2, "limits": "검색량 기준 근사 · 판매 점유율 아님 · 한 달 비교 · 원인 미판정"},
        "data": {"labels": [lab(b) for b in order],
                 "values": [dyr(b) if at[b]["sov_brandset_delta_prev_year_pp"] != "" else None for b in order],
                 "abs": [int(vol(b, end) - vol(b, prev_y)) if vol(b, prev_y) is not None else None for b in order], "value_unit": "%p"}}
    ch_line = {"type": "chart", "chart": "line", "meta": {
        "title": "월별 브랜드 점유율",
        "takeaway": "선 하나 = 브랜드 하나 · 브랜드 합 대비 점유율",
        "period": f"{months[0]}~{months[-1]}", "unit": "%",
        "method": "월마다 브랜드 검색량 ÷ 비교 브랜드 검색량 합 · 결측 월은 비움",
        "source": src2, "limits": f"마지막 달({data_ref})은 집계 미완결 가능성으로 제외 · 월 단위 데이터"},
        "data": {"x": months, "series": [{"name": lab(b), "values": [round(num(V[(b, m)]["sov_brandset"]) * 100, 1)
                                                                    if num(V[(b, m)]["sov_brandset"]) is not None else None for m in months]}
                                        for b in brands], "normalized": False}}
    t_share = {"type": "table", "caption": "분석 월 브랜드 점유율",
               "columns": [{"key": "b", "label": "브랜드"}, {"key": "v", "label": f"{end} 검색량(건)", "num": True},
                           {"key": "ly", "label": f"점유율 {prev_y}(%)", "role": "base"},
                           {"key": "now", "label": f"점유율 {end}(%)", "role": "compare"},
                           {"key": "dy", "label": "전년 동월 대비(%p)", "role": "abs_change"},
                           {"key": "dm", "label": "전월 대비(%p)"}, {"key": "cat", "label": "카테고리 대비(%)"}],
               "rows": [{"b": b, "v": int(vol(b, end)),
                         "ly": round(num(V[(b, prev_y)]["sov_brandset"]) * 100, 1) if (b, prev_y) in V and num(V[(b, prev_y)]["sov_brandset"]) is not None else None,
                         "now": round(at[b]["sov_brandset"] * 100, 1) if at[b]["sov_brandset"] != "" else None,
                         "dy": dyr(b) if at[b]["sov_brandset_delta_prev_year_pp"] != "" else None,
                         "dm": round(at[b]["sov_brandset_delta_prev_month_pp"], 1) if at[b]["sov_brandset_delta_prev_month_pp"] != "" else None,
                         "cat": round(at[b]["sov_category"] * 100, 1)} for b in brands]
               + [{"b": "브랜드 없는 검색", "v": int(vol(NONBRAND, end)), "ly": None, "now": None, "dy": None, "dm": None,
                   "cat": round(nb["sov_category"] * 100, 1)}],
               "meta": {"period": f"{end} · 비교 {prev_y} · {shift(end, 1)}", "unit": "건 · % · %p",
                        "method": "브랜드 합 대비 = 브랜드 ÷ 비교 브랜드 합 · 카테고리 대비 = 구분별 검색량 ÷ (브랜드 + 여러 브랜드 검색 + 브랜드 없는 검색)",
                        "source": src2, "limits": "검색량 기준 근사 · 브랜드 없는 검색은 브랜드 합 대비 점유율 없음"}}
    t_y3 = {"type": "table", "caption": "전년 동기 3개월 검색량",
            "columns": [{"key": "b", "label": "브랜드"}, {"key": "p", "label": f"전년 동기 {s3p}", "role": "base"},
                        {"key": "c", "label": f"최근 3개월 {s3w}", "role": "compare"},
                        {"key": "d", "label": "절대 증감", "role": "abs_change"}, {"key": "y", "label": "증감률(%)", "role": "pct_change"}],
            "rows": [{"b": b, "p": s3(b, prev_y), "c": s3(b, end),
                      "d": (s3(b, end) - s3(b, prev_y)) if s3(b, end) is not None and s3(b, prev_y) is not None else None,
                      "y": round(at[b]["yoy_3m"] * 100, 1) if at[b]["yoy_3m"] != "" else None}
                     for b in brands + [NONBRAND]],
            "meta": {"period": f"{s3p} 대비 {s3w}", "unit": "건 · %",
                     "method": "3개월 월 검색량 합의 비율 · 전년 같은 3개월이 {{GATE}} 미만이면 증감률 비움",
                     "source": src2, "limits": "검색은 관심 신호이며 판매가 아님 · 원인 미판정"}}
    for r in t_y3["rows"]:
        if r["b"] == NONBRAND:
            r["b"] = "브랜드 없는 검색"
    t_bd = {"type": "table", "caption": "12개월 검색량 범위",
            "columns": [{"key": "b", "label": "브랜드"}, {"key": "lo", "label": "묶음 기준(건)", "num": True},
                        {"key": "hi", "label": "개별 집계(건)", "num": True}, {"key": "s", "label": "브랜드 합 대비(묶음 기준 · %)"},
                        {"key": "rk", "label": "순위 묶음 / 개별"}],
            "rows": [{"b": b, "lo": int(num(BD[b]["volume_12m_lo"])), "hi": int(num(BD[b]["volume_12m_hi"])),
                      "s": round(num(BD[b]["sov_brandset_12m_lo"]) * 100, 1), "rk": f"{BD[b]['rank_lo']} / {BD[b]['rank_hi']}"} for b in brands],
            "meta": {"period": f"{shift(data_ref, 11)}~{data_ref}", "unit": "건 · % · 순위",
                     "method": "같은 검색 묶음마다 묶음 기준 = 최댓값 하나, 개별 집계 = 표기변형을 각각 합산(구글 값은 한 번만) · 순위는 묶음 기준",
                     "source": "검색량 요약 조회 · 월별 검색량 조회 응답", "limits": f"검색량 요약 조회의 12개월 값이라 마지막 달 {data_ref}{mj(data_ref, '을', '를')} 포함함 · 본문 점유율 · 증감 수치에는 쓰지 않음 · 두 집계 기준이 다르면 순위가 달라짐"}}
    hm = {"type": "chart", "chart": "heatmap", "meta": {
        "title": "테마별 브랜드 지수",
        "takeaway": "지수 = 그 수식어 테마 안 비율 ÷ 카테고리 전체 비율 · 지수가 높은 칸 = 그 테마에서 상대적으로 더 많이 검색되는 브랜드",
        "period": end, "unit": "지수(정수로 반올림 · 전체 비율과 같으면 기준값) · 칸 아래 검색량(건)",
        "method": "(테마 안 브랜드 검색량 ÷ 테마 검색량 합) ÷ (브랜드 검색량 ÷ 카테고리 검색량 합) · 분모에 여러 브랜드 검색 · 브랜드 없는 검색 포함",
        "source": src2, "limits": "수식어 분류는 설정 파일의 패턴 기준 [추정] · 한 달 값 · 검색량이 작은 칸은 지수가 크게 흔들림"},
        "data": {"rows": themes, "cols": [lab(b) for b in brands],
                 "values": [[round((tsh(end, t, b) or 0) / at[b]["sov_category"] * 100) if at[b]["sov_category"] else None for b in brands] for t in themes],
                 "raw": [[int(num(ms[(end, t, b)]["volume"]) or 0) for b in brands] for t in themes]}}
    t_mv = {"type": "table", "caption": "테마 내 점유 이동",
            "columns": [{"key": "b", "label": "브랜드"}, {"key": "t", "label": "테마"},
                        {"key": "o", "label": f"{prev_y}(%)", "role": "base"}, {"key": "n", "label": f"{end}(%)", "role": "compare"},
                        {"key": "d", "label": "변화(%p)", "role": "abs_change"}],
            "rows": [{"b": b, "t": t, "o": round(tsh(prev_y, t, b) * 100, 1), "n": round(tsh(end, t, b) * 100, 1),
                      "d": round(round(tsh(end, t, b) * 100, 1) - round(tsh(prev_y, t, b) * 100, 1), 1)} for b, t in moves],
            "meta": {"period": f"{prev_y} 대비 {end}", "unit": "% · %p",
                     "method": "테마 내 점유의 전년 동월 대비 변화가 ±{{TH_SOV}} 이상인 칸",
                     "source": src2, "limits": "테마 커버리지 미달 테마는 판정 보류 · 수식어 분류는 [추정]"}}
    t_cov = {"type": "table", "caption": "테마 커버리지",
             "columns": [{"key": "t", "label": "테마"}, {"key": "c", "label": "커버리지(%)"}],
             "rows": [{"t": t, "c": round(cov[t] * 100, 1) if cov[t] is not None else None} for t in themes],
             "meta": {"period": "12개월(묶음 기준)", "unit": "%",
                      "method": "월별 조회에 들어간 테마 검색량 ÷ 1차 선별에서 찾은 테마 검색량",
                      "source": "검색량 요약 조회 · 월별 검색량 조회 응답",
                      "limits": f"{{{{TH_COV}}}} 미만 테마는 메시지 경고 보류 · 12개월 값이라 마지막 달 {data_ref}{mj(data_ref, '을', '를')} 포함함"}}

    # ── 답 · 과제 · 다음 질문(답 단계 그대로)
    t1 = ans["tasks"]
    KM = rows(run / "out" / f"keyword_map_{cat}.csv")
    rep_kw = sorted((r for r in KM if r["bucket"] == Fb and r["representative"] == "1" and not r["excluded"]),
                    key=lambda r: -(num(r["volume_total"]) or 0))
    fkw = [r["keyword"] for r in rep_kw]
    mv_th = [t for _, t in f_moves[:2]]
    theme_kw = [next((r["keyword"] for r in rep_kw if r["theme_primary"] == t), None) for t in mv_th]      # 테마마다 검색량 1위부터
    theme_kw = [k for k in theme_kw if k] + [r["keyword"] for r in rep_kw if r["theme_primary"] in set(mv_th)]
    theme_kw = list(dict.fromkeys(theme_kw))
    why1 = (f"{Fb} 점유율 전년 동월 대비 {{{{{fi}_DY}}}}"
            + (" · " + " · ".join(f"«{t}»" for _, t in f_moves[:2]) + " 테마 내 점유 하락" if f_moves and dyF < 0 else ""))
    tasks = []
    for k, t in enumerate(t1):
        tasks.append({"id": t["id"], "title": t["title"], "owner": f"{k + 1}순위 · 브랜드 · 퍼포먼스 마케팅 담당",
                      "why": (why1 if k == 0 else f"적용 대상 {t['scope']}"),
                      "keywords": theme_kw[:3] if k == 0 else [],
                      "lines": [{"label": "규모", "html": t["scope"], "more": True},
                                {"label": "무엇을", "html": (f"{Fb}가 자사일 경우의 과제 · 해당 테마 검색어의 검색광고 문구와 상품 상세 콘텐츠를 테마에 맞춰 조정 (자사 브랜드 미지정)" if k == 0 else
                                                            "브랜드 사전에 별칭 · 표기변형을 보강하고 점유율 다시 집계")}],
                      "kpi": {"metric": t["kpi"], "baseline": (f"{end} 테마 내 점유율 " + " · ".join(f"{tq(t)} {{{{MV{mv[(b, t)]}_NOW}}}}(전년 동월 대비 {{{{MV{mv[(b, t)]}_D}}}})" for b, t in f_moves[:2])) if k == 0 and f_moves else (f"{{{{{fi}_DY}}}}(점유율 {{{{{fi}_SOV}}}})" if k == 0 and f"{fi}_DY" in facts else ""),
                              "rule": f"확대: {t['scale']} · 중단: {t['stop']}"}})
    pass_for = {
        "spot-trends": [{"label": "주목 브랜드", "value": Fb}, {"label": "변화 상위 검색어", "value": " · ".join(fkw[:3])},
                        {"label": "국가", "value": gl}, {"label": "분석 월", "value": end}],
        "read-search-context": [{"label": "기준 검색어", "value": (theme_kw or fkw or [Fb])[0]}, {"label": "국가", "value": gl}],
}
    qs = []
    for q in ans["questions"]:
        inhouse = not q["skill"] and "사내" in q["how"]
        qs.append({"q": q["q"], "how": re.sub(r"\s*\((?:STEP \d+ · )?(비용 없음|크레딧 소요|사내 데이터 필요[^)]*)\)", "", q["how"]),
                   "cost": ("크레딧 없음 · 사내 판매 · 유입 데이터 필요(키트에 맞는 스킬 없음)" if inhouse else
                            "추가 조회 없이 저장된 결과로 확인" if "비용 없음" in q["how"] else "연계 스킬 견적 기준"),
                   "free": True if inhouse or "비용 없음" in q["how"] else False,
                   "branches": branches(q["branches"]), "skill": q["skill"],
                   "pass": [] if not q["skill"] else pass_for.get(q["skill"], [{"label": q["pass"]}])})
    sit = [f"{Fb} 브랜드 합 대비 점유율 {{{{{fi}_SOV}}}}, 전년 동월 대비 {{{{{fi}_DY}}}}"]
    if f"{fi}_Y3" in facts:
        sit.append(f"{Fb} 전년 동기 3개월 검색량 증감률 {{{{{fi}_Y3}}}}")
    sit.append("비교 브랜드 {{N_BR}} 전부 전년 동기 3개월 검색량 감소" if all_down else "경고 {{N_ALERT}} · 판정 보류 {{N_HELD}}")
    risks_es = ["검색량 기준 근사, 판매 점유율 미반영", f"월 단위 데이터, 분석 월 {end}까지 · 마지막 달 {data_ref} 집계 미완결로 제외",
                "비교 브랜드 {{N_BR}} 한정, 설정 밖 브랜드 검색 미포함"]
    thesis = {"text": ans["thesis"], "tag": ans["tag"] + ("" if focal else f" · {Fb}가 자사일 경우"),
              "points": [f"{Fb}의 점유율은 전년 동월 대비 {{{{{fi}_DY}}}}입니다.",
                         *( [f"{Fb}의 전년 동기 3개월 검색량 증감률은 {{{{{fi}_Y3}}}}입니다."] if f"{fi}_Y3" in facts else []),
                         "브랜드 없는 검색의 카테고리 대비 비중은 {{NB_SH}}입니다 [추정]."]}
    lede = (f"{cat_name} 비교 브랜드 {{{{N_BR}}}} 가운데 {Fb}의 점유율 변화가 전년 동월 대비 {{{{{fi}_DY}}}}로 가장 크므로, "
            f"{Fb} 수식어 검색의 {'하락' if dyF < 0 else '상승'} 대응 파일럿이 타당합니다 (가설)."
            f"<br><b>먼저 할 일</b> {tasks[0]['id']} · {tasks[0]['title']}")
    support = []
    if all_down:
        support.append("비교 브랜드 {{N_BR}} 모두 전년 동기 3개월 검색량이 줄고 있으며, 한 달 기준 점유율 변화와는 따로 읽습니다 [추정].")
    support.append(f"기준을 넘은 변화 경고는 {{{{N_ALERT}}}}이고, 두 집계 기준의 순위가 {'다른 브랜드가 있습니다' if flips else '모든 브랜드에서 같습니다'} [추정].")
    summary_title = (f"{Fb} 점유율이 전년 동월보다 {word(dyF)} 있고"
                     + (f" {' · '.join(up[:2])}의 점유율은 높아지고 있습니다" if up else " 다른 브랜드의 변화는 기준 아래입니다"))
    review = []
    if a.review:
        review = [{"type": "table", "caption": "독립 검토 기록", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}],
                   "rows": [{"k": "판정", "v": a.review}, {"k": "검토자", "v": a.review_by or "문장을 쓰지 않은 검토자"},
                            {"k": "판정일", "v": a.review_date or "미반영"},
                            {"k": "검토 범위", "v": "렌더된 화면 글자 전부 · 사실 오류 · 오해 소지 · 사실과의 모순 · 금지 어휘 · 경영진 가독성"}]}]
    calls = []
    for i, c in enumerate(ledger, 1):
        s1 = "stage1" in c.get("out", "")
        body = run / ("body_stage1.json" if s1 else "body_stage2.json")
        n_kw = len(json.loads(body.read_text(encoding="utf-8")).get("keywords") or []) if body.exists() else c.get("returned")
        calls.append({"id": f"C{i}", "step": "1차 선별" if s1 else "월별 조회", "at": c.get("at", "").replace("T", " ")[:16],
                      "tool": c.get("endpoint"),
                      "params": f"{'12개월 검색량 요약 조회' if s1 else '월별 검색량 조회'} · 국가 {gl} · 검색어 {n_kw}개",
                      "purpose": "브랜드 · 수식어 검색어의 12개월 검색량(월별 조회 대상 선별)" if s1 else "선별한 검색어의 월별 검색량",
                      "returned": c.get("returned"), "cost": c.get("cost"), "raw": c.get("out"),
                      "data_through": None if s1 else data_ref, "status": "정상"})
    collected = (ledger[0].get("at") or "")[:10] if ledger else ""
    rep = {
        "meta": {"title": f"{cat_name} 브랜드 검색 점유율 벤치마크",
                 "subtitle": f"{a.subtitle_note} · 조회일 {collected} · 비교 브랜드 설정은 예시 · {gl} · 분석 월 {end}",
                 "skill": SKILL, "version": version(), "layout": "consulting", "unit": "품목", "exhibit_level": "브랜드",
                 "review": a.review or "none", "focus": [Fb]},
        "thesis": thesis,
        "exec_summary": {"situation": sit[:3], "action": [f"{t['id']} {t['title']}" + ("" if focal or k else f" ({Fb}가 자사일 경우)") for k, t in enumerate(tasks)][:2] + [f"확대 조건: {t1[0]['scale']}"],
                         "risks": risks_es},
        "basis": {"context": {"state": "예시", "note": "비교 브랜드 · 카테고리 경계 · 수식어 테마"},
                  "rules": {"assumed": ["점유율 변화 경고 기준", "전년 동기 증감 경고 기준", "전년 동기 최소 검색량",
                                        "테마 커버리지 기준", "마지막 달 제외"], "company": []},
                  "may_change": ["주목 브랜드(점유율 변화가 가장 큰 브랜드)", "경고 목록", "테마별 점유", "실행 과제의 대상과 기준값"]},
        "boundary": (f"{cat_name} 비교 브랜드 {{{{N_BR}}}}의 월별 검색량과 점유율을 {end}까지 {{{{N_MONTHS}}}} 집계했습니다. "
                     "점유율은 검색량 기준 근사이며 판매 점유율이 아닙니다. "
                     f"마지막 달({data_ref})은 집계 미완결 가능성으로 제외했고, 점유율 변화의 원인은 판정하지 않습니다."),
        "lede_html": lede, "support": support,
        "kpis": [{"fact": f"{fi}_SOV", "label": f"{Fb} 점유율"}, {"fact": f"{fi}_DY", "label": f"{Fb} 전년 동월 대비"},
                 {"fact": "NB_SH", "label": "브랜드 없는 검색 비중"}, {"fact": "N_ALERT", "label": "기준을 넘은 변화 경고"}],
        "scope": {"collected_at": collected, "latest_month": end, "gl": gl,
                  "selection": f"설정 파일의 비교 브랜드 · 별칭 · 브랜드별 검색어에 카테고리 이름({' · '.join(cfg.get('category_terms') or [])})을 붙인 검색 · 1차 선별 뒤 월별 조회",
                  "missing": "빈 달은 0으로 채우지 않음 · 결측 월은 점유율 계산 불가로 표시",
                  "excluded": "브랜드명만 검색한 것 · 브랜드명 + 범용 수식어(추천 · 순위 · 후기 · 가격) · 카테고리 밖 제품군",
                  "windows": {"분석 월": end, "전년 동월": prev_y, "최근 3개월": s3w, "전년 동기 3개월": s3p,
                              "월별 추이": f"{months[0]}~{months[-1]}"}},
        "facts": facts, "metrics": [m for m in METRICS if any(f.get("metric") == m["id"] for f in facts.values())
                                     or any(m["id"] in (x.get("inputs") or []) for x in METRICS)],
        "provenance": {"calls": calls, "currency": "크레딧", "estimate": sum(c.get("est") or 0 for c in ledger)},
        "sections": [
            {"kind": "summary", "title": summary_title,
             "blocks": [ch_dy, ch_line] + msgs[:4] + [
                 {"type": "implication", "html": "이 결과는 설정한 브랜드 다섯 곳의 검색 관심 크기와 그 안의 비율이므로, 파일럿의 확대 여부는 점유율 변화와 함께 자사 광고 · 유입 지표로 확인하기를 권합니다.".replace("다섯 곳", "{{N_BR}}"),
                  "unreviewed": ["판매 · 매출 · 광고 성과", "설정 밖 브랜드의 검색", "점유율 변화의 원인(출시 · 광고 · 이슈)"]},
                 {"type": "tasks", "items": tasks},
                 {"type": "risks", "items": [
                     "검색은 판매가 아닙니다. 점유율은 검색 관심의 크기이며 판매 점유율이 아닙니다.",
                     "비교 브랜드는 설정 파일에 넣은 브랜드뿐이어서, 설정 밖 브랜드의 검색은 브랜드 없는 검색에 들어갑니다.",
                     f"마지막 달({data_ref})은 집계 미완결 가능성으로 제외하고 {end}까지 분석했습니다.",
                     "수식어 테마는 설정 파일의 패턴으로 나눈 것이어서, 패턴을 바꾸면 테마별 점유가 달라집니다.",
                     "이 분석은 전년 동월 · 전년 동기와의 비교이며, 변화의 원인은 판정하지 않습니다."]},
                 {"type": "next", "steps": [" → ".join(f"{t['id']} {t['title']}" for t in tasks)], "questions": qs}]},
            {"kind": "structure", "title": "브랜드 점유율 근거 자료", "fold": True, "blocks": [t_share, t_y3, t_bd]},
            {"kind": "structure", "title": "수식어 테마 근거 자료", "fold": True, "blocks": [hm, t_mv, t_cov]},
            {"kind": "appendix", "title": "분석 기준 · 검토 기록 · 호출 기록", "blocks": [
                {"type": "table", "caption": "분석 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                 "rows": [{"k": "분석 시점", "v": f"분석 월 {end} · 데이터 마지막 달 {data_ref}(집계 미완결로 제외) · 조회일 {collected}"},
                          {"k": "월별 집계", "v": "같은 검색 묶음마다 대표 검색어 하나(네이버에서만 따로 잡히는 표기변형은 네이버 검색량만 더함)"},
                          {"k": "점유율 분모", "v": "브랜드 합 대비 = 비교 브랜드 합 · 카테고리 대비 = 브랜드 + 여러 브랜드 검색 + 브랜드 없는 검색"},
                          {"k": "경고 기준 (가정)", "v": "점유율 변화 · 전년 동기 3개월 증감률", "note": "점유율 {{TH_SOV}} · 증감률 {{TH_YOY}}"},
                          {"k": "출처 라벨", "v": "[실제 데이터] = 월 검색량 원값 · 3개월 검색량 합 · 설정 파일의 브랜드 수 · 산출 기간 / [추정] = 원값으로 계산한 점유율 · 카테고리 대비 비중 · 점유 변화 · 증감률 · 테마 내 점유 · 지수, 12개월 검색량(요약 조회 · 표기변형 처리에 따라 달라짐), 경고 · 보류 건수 / [가정] = 판정 기준 설정 값(경고 기준 · 최소 검색량 · 테마 커버리지)"},
                          {"k": "경고 구성", "v": "기준을 넘은 변화 경고의 유형별 건수", "note": "전체 {{N_ALERT}} = 점유율 전년 동월 대비 {{AL_DY}} · 전월 대비 {{AL_DM}} · 전년 동기 3개월 {{AL_Y3}} · 테마 내 점유 이동 {{AL_MV}} · 메시지 공백 {{AL_GAP}} · 순위 뒤집힘 {{AL_FL}}"},
                          {"k": "전년 동기 최소 검색량 (가정)", "v": "전년 같은 3개월 검색량이 기준 미만이면 증감률 미산출", "note": "기준 {{GATE}}"},
                          {"k": "테마 커버리지 기준 (가정)", "v": "기준 미만 테마는 메시지 경고 보류", "note": "기준 {{TH_COV}}"},
                          {"k": "주목 브랜드", "v": ("관점 브랜드 " + focal) if focal else "관점 브랜드 미지정 · 전년 동월 대비 점유율 변화가 가장 큰 브랜드"},
                          {"k": "작성 분담", "v": "수치 · 경고는 계산 코드로 산출 · 핵심 판단과 실행 과제는 작성 규칙 적용 · 문구는 별도 검토자 확인"},
                          {"k": "데이터 공백", "v": f"판정 보류 {len(held)}건 · 순위 뒤집힘 {len(flips)}개 브랜드 · 테마 커버리지 미달 {len(weak)}개"
                           if len(held) <= 12 and len(flips) <= 12 and len(weak) <= 12 else "판정 보류 · 순위 뒤집힘 · 커버리지 미달은 경고 목록 참고"}]},
                *review]},
        ],
    }
    pathlib.Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {a.out} · 사실 {len(facts)} · 호출 {len(calls)}건 · 주목 {Fb} · 핵심 판단 «{ans['thesis']}»")


if __name__ == "__main__":
    main()
