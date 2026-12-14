#!/usr/bin/env python3
"""리포트 결과물 — 실행 폴더를 keyword_universe.csv · trend.csv 와 리포트 숫자(summary.json)로 낸다. 호출 없음.

사용법: python3 export_universe.py <run> [--out <폴더>] [--gate 3000]     coverage.py 뒤(판정이 «도달» · «부분 도달» · 마지막 라운드)
쓰는 것: <out>/keyword_universe.csv · <out>/trend.csv · work/universe/summary.json(리포트 숫자 — 리포트에는 이 값만 옮긴다)
        · work/universe/answer.md(리포트 8절 — 핵심 판단 · 경영진 요약 · 실행 과제 · 후속 검증 과제, 그대로 붙인다)

- 행은 분류에서 제외되지 않은 검색어 전부다(검색량이 비어도 행은 남는다 — 계약 T6).
- 지표 결합 · canonical · 같은 검색의 중복(dup_of) · 하한~상한은 공유 build_universe.py 가 계산한다.
  brand · theme_primary · facets 칸은 그 스크립트의 문자열 매칭 대신 classify.py 의 분류로 바꿔 쓴다 —
  엑셀과 CSV 의 브랜드 · 세부 카테고리가 같아야 하고, 짧은 브랜드 별칭을 부분 문자열로 찾으면 다른 낱말 속 글자까지 브랜드로 센다.
  theme_primary = 세부 카테고리 · facets = 분류 축 값(«축=값», | 로 구분).
- 추세는 공유 trend_yoy.py(전년 동기 3개월 · 게이트 --gate [가정 3,000건]).
- summary.json 은 리포트 1 · 3 · 5절의 숫자다: 행 · 중복 · 그룹 · 하한~상한 · 논브랜드 비중(두 기준) · 세부 카테고리별 볼륨(상한 기준 행 합)과 논브랜드 비중.
"""
import argparse, csv, glob, json, os, subprocess, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from series_dedup import canon  # noqa: E402

ROUNDS = [("R1", ("r0_", "r1_")), ("R2", ("r2_",)), ("R3", ("r3_",)), ("R4", ("r4_",)), ("R5", ("r5_",)), ("R6", ("r6_",))]


# ── 핵심 판단 · 경영진 요약 · 실행 과제 · 후속 검증 과제 (consulting-voice.md §2 · §3 · 2026-12-13 사용자 결정)
#    숫자는 이 스크립트가 계산한 값만 쓴다. 길이: 핵심 판단 60자 · 과제 이름 30자 · 질문 32자(** 제외).
THESIS_MAX, TASK_MAX, QUESTION_MAX = 60, 30, 32
CATALOG = "https://lm-skill-catalog.vercel.app/skills/{}/"


def fit(cands, n):
    """후보 문장 중 n자 이하인 첫 문장(질문은 ** 를 빼고 센다). 모두 길면 마지막 후보."""
    for c in cands:
        if c and len(c.replace("**", "")) <= n:
            return c
    return cands[-1]


def answer_lines(ans):
    """ans = {thesis, tag, situation[], action[], risks[], tasks[{id,title,scope,kpi,scale,stop}],
    questions[{id,q,how,branches,skill,pass}]} → 마크다운 줄."""
    L = ["## 핵심 판단과 실행 과제", "",
         "### 전략적 핵심 판단", "", f"**{ans['thesis']}**", ""]
    if ans.get("tag"):
        L += [f"- 근거 수준: {ans['tag']}", ""]
    L += ["### 경영진 요약", ""]
    for head, key in (("현황", "situation"), ("우선 실행 과제", "action"), ("핵심 리스크", "risks")):
        L += [f"**{head}**", ""] + [f"- {x}" for x in ans[key][:3]] + [""]
    L += ["### 실행 과제", "",
          "| ID | 과제 | 적용 대상 (Scope) | 측정 지표 (KPI) | 확대 조건 (Scale) | 중단 조건 (Stop) |",
          "|---|---|---|---|---|---|"]
    for t in ans["tasks"]:
        L.append(f"| {t['id']} | {t['title']} | {t['scope']} | {t['kpi']} | {t['scale']} | {t['stop']} |")
    L += ["", "### 후속 검증 과제", ""]
    for q in ans["questions"]:
        L += [f"- **{q['id']}** {q['q']}",
              f"  - 검증 방법: {q['how']}",
              f"  - 판단 기준: {q['branches']}",
              f"  - 연계 스킬: [`{q['skill']}`]({CATALOG.format(q['skill'])}) · 인계 항목: {q['pass']}"]
    L += ["", "본 판단은 검색 관심 지표에 근거한 가설이며, 판매 · 매출 · 광고 성과는 포함하지 않았습니다."]
    return L

def nb_trend(rd, trend):
    """세부 카테고리별 논브랜드 검색어의 3개월 합 {세부 카테고리: [최근 3개월, 전년 같은 3개월, 검색어 수]} — 결측 월이 있는 검색어 · 중복 행 제외"""
    agg = defaultdict(lambda: [0, 0, 0])
    for r in rd:
        if r["dup_of"] or r["brand"]:
            continue
        t = trend.get(r["keyword"])
        if not t or t.get("missing_months_in_window") not in ("", "0"):
            continue
        try:
            c, p = int(float(t["sum_3m_cur"])), int(float(t["sum_3m_prev_year"]))
        except (KeyError, TypeError, ValueError):
            continue
        g = agg[r["theme_primary"]]; g[0] += c; g[1] += p; g[2] += 1
    return dict(agg)


def map_answer(S, sub_nb, fallback, seed, trend=None):
    """커버리지 리포트 8절(답 · 과제 · 후속 질문). 자사가 없는 스킬이라 대상은 논브랜드 검색량이 가장 큰 세부 카테고리(주목할 지점)다.
    trend = nb_trend() 결과(선택) — 주목 세부 카테고리의 논브랜드 검색이 전년 동기보다 줄고 있으면 후속 질문 1을 «감소가 이어지는가»로 바꾼다."""
    cov = S["coverage"].get("verdict", "판정 없음")
    closed = cov == "도달"
    cov = {"한 라운드 더": "추가 수집 필요", "판정 없음": "미반영"}.get(cov, cov)   # 화면 말(판정 코드는 summary 그대로)
    named = {k: v for k, v in sub_nb.items() if k and k != fallback and v > 0}
    focus = max(named, key=named.get) if named else None
    fv = named.get(focus, 0)
    nb_lo, nb_hi = S["nonbrand_share_lo"], S["nonbrand_share_hi"]
    pct = lambda x: "미반영" if x is None else f"{x:.1%}"
    if focus and closed:
        thesis = fit([f"«{focus}» 논브랜드 검색 대응 콘텐츠부터 파일럿합니다.", "논브랜드 검색이 가장 큰 세부 카테고리부터 파일럿합니다."], THESIS_MAX)
    elif focus:
        thesis = fit([f"논브랜드 검색이 가장 큰 «{focus}»부터 콘텐츠 파일럿으로 검증합니다.", "논브랜드 검색이 가장 큰 세부 유형부터 파일럿으로 검증합니다."], THESIS_MAX)
    else:
        thesis = "논브랜드 검색 공간이 없어, 브랜드 사전 점검부터 진행합니다."
    situation = [f"검색어 {S['rows']:,}개 · 최근 12개월 검색량 하한 {S['volume_lo']:,}건 ~ 상한 {S['volume_hi']:,}건",
                 f"논브랜드 비중 하한 기준 {pct(nb_lo)} · 상한 기준 {pct(nb_hi)}",
                 (f"«{focus}» 논브랜드 검색량 {fv:,}건 (상한 기준) · 커버리지 판정 {cov}" if focus else f"커버리지 판정 {cov}")]
    tasks = []
    if focus:
        tasks.append(dict(id="A1", title=fit([f"«{focus}» 논브랜드 콘텐츠 파일럿", "논브랜드 검색 대응 콘텐츠 파일럿"], TASK_MAX),
                          scope=f"«{focus}» 브랜드 없는 검색어 상위", kpi=f"«{focus}» 논브랜드 검색어의 자사 유입 · 노출 순위",
                          scale="자사 유입이 늘어날 경우 단계적 확대", stop="유입 변화가 없을 경우 현행으로 원복"))
    tasks.append(dict(id=f"A{len(tasks) + 1}", title="브랜드 사전 점검 후 논브랜드 재집계",
                      scope="논브랜드 상위 50개 검색어", kpi="보강 전후 브랜드 수 · 논브랜드 비중",
                      scale="브랜드 혼입이 없을 경우 논브랜드 비중 확정 후 단계적 확대", stop="사전 보강 후에도 혼입이 남을 경우 현행으로 원복"))
    if not closed:
        tasks.append(dict(id=f"A{len(tasks) + 1}", title="확장 수집 후 수집 범위 재판정",
                          scope="조회 한도에 걸린 수집 단계의 기준 검색어", kpi="마지막 수집 단계의 신규 검색량 비율",
                          scale="비율이 판정 기준치 아래일 경우 세부 카테고리 비율 확정 후 단계적 확대", stop="추가 수집 3회 뒤에도 기준치 위일 경우 현행으로 원복"))
    risks = ["검색량 기준 근사, 구매 · 판매 미반영", f"커버리지 판정 {cov}, 수집 범위 밖 검색어 미확인"]
    if S.get("no_volume_rows"):
        risks.append(f"검색량 없는 검색어 {S['no_volume_rows']:,}개 (미반영)")
    else:
        risks.append("분류 사전 구성에 따른 민감도")
    tgt = f"«{focus}»" if focus else "논브랜드"
    jong = bool(fallback) and "가" <= fallback[-1] <= "힣" and (ord(fallback[-1]) - 0xAC00) % 28 > 0
    excl = f"«{fallback}»{'을' if jong else '를'} 뺀 " if fallback else ""
    ft = (trend or {}).get(focus) if focus else None
    down = bool(ft and ft[1] > 0 and ft[0] < ft[1])
    q1 = (dict(id="Q1", q=fit([f"{tgt} **논브랜드 감소**가 이어집니까?", "**논브랜드 감소**가 이어집니까?"], QUESTION_MAX),
               how="다음 기준월 월별 검색량을 조회해 같은 전년 동기 3개월 비교를 다시 집계 (크레딧 소요)",
               branches=f"감소가 이어질 경우 A1 대상을 {excl}세부 카테고리 중 논브랜드 검색이 늘고 있는 가장 큰 곳으로 재설정 · 멈출 경우 A1 유지",
               skill="spot-trends", **{"pass": f"{tgt} 논브랜드 상위 검색어 · 국가"}) if down else
          dict(id="Q1", q=fit([f"{tgt} **논브랜드 수요**가 늘고 있습니까?", "**논브랜드 수요**가 늘고 있습니까?"], QUESTION_MAX),
               how="trend.csv 에서 해당 세부 카테고리 논브랜드 검색어의 전년 동기 대비 증감 확인 (비용 없음)",
               branches=f"증가할 경우 A1 유지 · 감소할 경우 A1 대상을 {excl}세부 카테고리 중 논브랜드 검색이 늘고 있는 가장 큰 곳으로 재설정",
               skill="spot-trends", **{"pass": f"{tgt} 논브랜드 상위 검색어 · 국가"}))
    qs = [
        q1,
        dict(id="Q2", q="**논브랜드에 남은 브랜드**는 없습니까?",
             how="논브랜드 상위 50개 검색어에서 브랜드 이름 후보 점검 (비용 없음)",
             branches="브랜드가 있을 경우 사전 보강 후 재집계 · 없을 경우 논브랜드 비중 확정",
             skill="rank-category-brands", **{"pass": "확정 브랜드 · 제품 라인 목록 · 국가"}),
        dict(id="Q3", q=fit([f"{tgt} 검색은 **어떤 니즈**입니까?", "논브랜드 검색은 **어떤 니즈**입니까?"], QUESTION_MAX),
             how="논브랜드 상위 검색어의 기능 · 속성 · 불편 분류 (크레딧 소요)",
             branches="불편 · 요구가 뚜렷할 경우 A1 콘텐츠 주제로 반영 · 흩어질 경우 A1 범위 축소",
             skill="find-customer-needs", **{"pass": f"«{seed}» · {tgt} 논브랜드 상위 검색어"}),
    ]
    return dict(thesis=thesis, tag="검색 관심 지표 기반 가설 · 사내 지표 검증" + ("" if closed else " · 수집 범위 판정 보류"), situation=situation,
                action=[f"{t['id']} {t['title']}" for t in tasks], risks=risks, tasks=tasks, questions=qs)


def run_py(args):
    r = subprocess.run([sys.executable] + args, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(f"STOP: {os.path.basename(args[0])} 실패\n{r.stdout}\n{r.stderr}")
    return r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--out")
    ap.add_argument("--gate", type=int, default=3000)
    a = ap.parse_args()
    run = a.run
    D, W = os.path.join(run, "data"), os.path.join(run, "work")
    U = os.path.join(W, "universe")
    out = a.out or os.path.join(run, "out")
    os.makedirs(U, exist_ok=True); os.makedirs(out, exist_ok=True)
    cov = os.path.join(W, "coverage.json")
    if not os.path.exists(cov):
        sys.exit("STOP: coverage.py 먼저 — 리포트는 커버리지 판정과 함께 낸다")
    T = json.load(open(os.path.join(run, "curate", "taxonomy.json"), encoding="utf-8"))
    C = json.load(open(os.path.join(W, "classified.json"), encoding="utf-8"))
    rows = {r["kw"]: r for r in C["rows"] if not r["excluded"]}
    ref = (json.load(open(os.path.join(W, "refmonth.json"), encoding="utf-8")) if os.path.exists(os.path.join(W, "refmonth.json")) else {})
    vr = json.load(open(os.path.join(W, "vol_rows.json"), encoding="utf-8"))["data"]
    have = {d["keyword"] for d in vr}
    data = [d for d in vr if d["keyword"] in rows] + [{"keyword": k, "ads_metrics": {}, "monthly_volume": []}
                                                     for k in rows if k not in have]   # 행이 오지 않은 검색어도 남긴다
    pm = os.path.join(U, "metrics_all.json")
    json.dump({"data": data}, open(pm, "w", encoding="utf-8"), ensure_ascii=False)
    themes = {"rules": {"변형치환": {}}, "brands": [],
              "themes": [{"name": s["name"], "pattern": "|".join(s.get("patterns") or [s["name"]])} for s in T.get("subcategories", [])],
              "no_match": {"with_brand": T.get("fallback_subcategory", ""), "without_brand": T.get("fallback_subcategory", "")}}
    pt = os.path.join(U, "themes.json"); json.dump(themes, open(pt, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ps = os.path.join(U, "seeds.json")
    json.dump(list(dict.fromkeys([T.get("seed", "")] + T.get("seed_aliases", []))), open(ps, "w", encoding="utf-8"), ensure_ascii=False)
    rargs = []
    for label, pre in ROUNDS:
        fs = [f for f in sorted(glob.glob(os.path.join(D, "r*.json"))) if os.path.basename(f).startswith(pre)]
        if fs:   # 라운드 파일이 여럿이면 하나로 합쳐 넘긴다(발견 라운드 = 처음 가져온 라운드)
            merged = []
            for f in fs:
                d = json.load(open(f, encoding="utf-8"))
                merged += d.get("data", []) if isinstance(d, dict) else d
            p = os.path.join(U, f"round_{label}.json"); json.dump(merged, open(p, "w", encoding="utf-8"), ensure_ascii=False)
            rargs += ["--round", f"{label}={p}"]
    trend_csv = os.path.join(out, "trend.csv")
    targs = [os.path.join(HERE, "trend_yoy.py"), pm, "-o", trend_csv, "--gate", str(a.gate)]
    if ref.get("data_ref_month"):
        targs += ["--ref-month", ref["data_ref_month"]]
    tr = run_py([a for a in targs])
    uni = os.path.join(out, "keyword_universe.csv")
    bu = run_py([os.path.join(HERE, "build_universe.py"), "--metrics", pm, "--themes", pt, "--seeds", ps, *rargs,
                 "--trend", trend_csv, "--ref-month", ref.get("data_ref_month", ""), "--queried-at", ref.get("queried_at", ""),
                 "-o", uni])
    # brand · theme_primary · facets 를 분류 결과로 바꿔 쓴다
    with open(uni, encoding="utf-8-sig") as f:
        rd = list(csv.DictReader(f))
    for r in rd:
        c = rows.get(r["keyword"]) or {}
        r["brand"] = c.get("maker") or ""
        r["theme_primary"] = c.get("subcategory") or ""
        r["facets"] = "|".join(f"{k}={v}" for k, v in (c.get("facets") or {}).items() if v)
    with open(uni, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rd[0].keys())); w.writeheader(); w.writerows(rd)
    # 리포트 숫자 — 하한(그룹 최댓값) ~ 상한(그룹 합), 같은 검색의 중복은 한 번만(계약 T5)
    lo, hi, lo_nb, hi_nb = {}, {}, {}, {}
    sub_v, sub_nb, sub_n = defaultdict(int), defaultdict(int), defaultdict(int)
    for r in rd:
        if r["dup_of"]:
            continue
        v = int(float(r["volume_total"])) if r["volume_total"] not in ("", "None") else 0
        c = r["canonical"]
        lo[c] = max(lo.get(c, 0), v); hi[c] = hi.get(c, 0) + v
        sub_v[r["theme_primary"]] += v; sub_n[r["theme_primary"]] += 1
        if not r["brand"]:
            lo_nb[c] = max(lo_nb.get(c, 0), v); hi_nb[c] = hi_nb.get(c, 0) + v
            sub_nb[r["theme_primary"]] += v
    t_lo, t_hi = sum(lo.values()), sum(hi.values())
    summary = {
        "rows": len(rd), "dup_rows": sum(1 for r in rd if r["dup_of"]), "groups": len(lo),
        "volume_lo": t_lo, "volume_hi": t_hi,
        "nonbrand_lo": sum(lo_nb.values()), "nonbrand_hi": sum(hi_nb.values()),
        "nonbrand_share_lo": round(sum(lo_nb.values()) / t_lo, 4) if t_lo else None,
        "nonbrand_share_hi": round(sum(hi_nb.values()) / t_hi, 4) if t_hi else None,
        "no_volume_rows": sum(1 for r in rd if r["volume_total"] in ("", "None")),
        "by_subcategory": [{"name": k, "keywords": sub_n[k], "volume_hi_basis": v,
                            "share": round(v / sum(sub_v.values()), 4) if sum(sub_v.values()) else None,
                            "nonbrand_share": round(sub_nb[k] / v, 4) if v else None}
                           for k, v in sorted(sub_v.items(), key=lambda x: -x[1])],
        "data_ref_month": ref.get("data_ref_month"), "queried_at": ref.get("queried_at"), "lag_months": ref.get("lag_months"),
        "coverage": json.load(open(cov, encoding="utf-8")), "trend_gate": a.gate,
        "labels": {"rows": "실제 데이터", "volume": "추정(하한~상한)", "nonbrand": "추정(분류 기반)", "by_subcategory": "추정(상한 기준 행 합)"},
    }
    json.dump(summary, open(os.path.join(U, "summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 리포트 8절 — 핵심 판단 · 경영진 요약 · 실행 과제 · 후속 검증 과제(숫자는 summary 값뿐)
    with open(trend_csv, encoding="utf-8-sig") as f:
        trend_rows = {r["keyword"]: r for r in csv.DictReader(f)}
    ans = answer_lines(map_answer(summary, sub_nb, T.get("fallback_subcategory", ""), T.get("seed", ""), nb_trend(rd, trend_rows)))
    open(os.path.join(U, "answer.md"), "w", encoding="utf-8").write("\n".join(ans) + "\n")
    print(bu.strip().splitlines()[0] if bu.strip() else "")
    print(f"→ {uni}\n→ {trend_csv}\n→ {os.path.join(U, 'summary.json')}\n→ {os.path.join(U, 'answer.md')} (리포트 8절)")
    print(f"행 {summary['rows']:,} · 그룹 {summary['groups']:,} · 볼륨 하한 {t_lo:,} ~ 상한 {t_hi:,} · 논브랜드 비중 "
          f"{summary['nonbrand_share_lo']} ~ {summary['nonbrand_share_hi']} [추정] · 커버리지 {summary['coverage']['verdict']}")
    print("(build_universe 가 출력한 «논브랜드 비중 · 테마 구성»은 문자열 매칭 값이다 — 리포트에는 summary.json 만 쓴다)")


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    main()
