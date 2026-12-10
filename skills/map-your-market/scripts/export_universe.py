#!/usr/bin/env python3
"""리포트 결과물 — 실행 폴더를 keyword_universe.csv · trend.csv 와 리포트 숫자(summary.json)로 낸다. 호출 없음.

사용법: python3 export_universe.py <run> [--out <폴더>] [--gate 3000]     coverage.py 뒤(판정이 «도달» · «부분 도달» · 마지막 라운드)
쓰는 것: <out>/keyword_universe.csv · <out>/trend.csv · work/universe/summary.json(리포트 숫자 — 리포트에는 이 값만 옮긴다)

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
    print(bu.strip().splitlines()[0] if bu.strip() else "")
    print(f"→ {uni}\n→ {trend_csv}\n→ {os.path.join(U, 'summary.json')}")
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
