#!/usr/bin/env python3
"""커버리지 판정 — 라운드(R1 · R2 · R3 · R4~R6)마다 앞 라운드에 없던 검색어가 누적 검색량을 얼마나 늘렸나. 호출 없음.

사용법: python3 coverage.py <run> [--threshold 0.20]      검색량 조회(vol.py parse) 뒤
쓰는 것: work/coverage.txt (전체 · 논브랜드 곡선 원문) · work/coverage.json (판정)

- 곡선은 coverage_curve.py(공유)가 그린다. 검색어는 처음 가져온 라운드에 속하고, 검색량은 요청한 행의 최근 12개월 합이다.
  호출마다 limit 10,000 을 붙여 넘겨, 잘린 호출이 있으면 «보류»가 된다(계약 T7).
- 논브랜드 곡선은 분류에서 브랜드가 붙지 않은 검색어만으로 따로 그린다(계약 T8). 브랜드 판정은 classify.py 결과를 쓴다 —
  짧은 브랜드 별칭을 부분 문자열로 찾으면 다른 낱말 속 글자까지 브랜드로 센다.
- 제외된 검색어는 넣지 않는다.
- 판정표(SKILL.md «커버리지 판정»): 보류 → limit 을 올려 다시 · 전체 기여율 ≥ 임계 → 한 라운드 더(seeds_next.py)
  · 전체 < 임계, 논브랜드 ≥ 임계 → 부분 도달(seeds_next.py --nonbrand) · 둘 다 < 임계 → 도달.
  R3(브랜드 · 제품 라인)는 목표를 정해 모으는 라운드라 기여율이 크게 나오는 것이 정상이다 — 판정은 그 뒤 확장 라운드에서 닫힌다.
"""
import argparse, glob, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROUNDS = [("R1", ("r0_", "r1_")), ("R2", ("r2_",)), ("R3", ("r3_",)), ("R4", ("r4_",)), ("R5", ("r5_",)), ("R6", ("r6_",))]


def curve(metrics, D, threshold):
    args = []
    for label, pre in ROUNDS:
        fs = [f for f in sorted(glob.glob(os.path.join(D, "r*.json"))) if os.path.basename(f).startswith(pre)]
        if fs:
            args += ["--round", f"{label}=" + ",".join(f"{f}@10000" if "_qf_" not in f else f for f in fs)]
    r = subprocess.run([sys.executable, os.path.join(HERE, "coverage_curve.py"), "--metrics", metrics,
                        "--threshold", str(threshold)] + args, capture_output=True, text=True, encoding="utf-8")
    return (r.stdout + r.stderr).strip()


def verdict(txt):
    if "**보류**" in txt:
        return "보류"
    if "**커버리지 도달**" in txt:
        return "도달"
    if "**한 라운드 더**" in txt:
        return "한 라운드 더"
    return "판정 없음"


def last_share(txt):
    m = re.search(r"기여율 하한 기준 ([\d.]+)% / 상한 기준 ([\d.]+)%", txt)
    return max(float(m.group(1)), float(m.group(2))) / 100 if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--threshold", type=float, default=0.20, help="[가정] 수렴 임계 — 리포트에 함께 적는다")
    a = ap.parse_args()
    run = a.run
    D, W = os.path.join(run, "data"), os.path.join(run, "work")
    vr = os.path.join(W, "vol_rows.json")
    if not os.path.exists(vr):
        sys.exit("STOP: work/vol_rows.json 이 없다 — vol.py parse 먼저")
    rows = {r["kw"]: r for r in json.load(open(os.path.join(W, "classified.json"), encoding="utf-8"))["rows"]}
    data = json.load(open(vr, encoding="utf-8"))["data"]
    kept = [d for d in data if d["keyword"] in rows and not rows[d["keyword"]]["excluded"]]
    nonbrand = [d for d in kept if not rows[d["keyword"]].get("maker")]
    os.makedirs(os.path.join(W, "universe"), exist_ok=True)
    pk, pn = os.path.join(W, "universe", "metrics.json"), os.path.join(W, "universe", "metrics_nonbrand.json")
    json.dump({"data": kept}, open(pk, "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"data": nonbrand}, open(pn, "w", encoding="utf-8"), ensure_ascii=False)
    full, nb = curve(pk, D, a.threshold), curve(pn, D, a.threshold)
    v, vn = verdict(full), verdict(nb)
    s, sn = last_share(full), last_share(nb)
    if v == "보류":
        final = "보류"
    elif v == "한 라운드 더":
        final = "한 라운드 더"
    elif v == "도달":
        final = "도달" if vn != "한 라운드 더" else "부분 도달"
    else:
        final = "판정 없음"
    last = max((lbl for lbl, pre in ROUNDS if glob.glob(os.path.join(D, pre[0] + "*.json"))), default="-",
               key=lambda x: int(x[1]))
    out = {"verdict": final, "last_round": last, "share": s, "nonbrand_share": sn, "threshold": a.threshold,
           "next": {"보류": "잘린 호출을 나눠 다시 부른 뒤 판정", "한 라운드 더": "seeds_next.py <run>",
                    "부분 도달": "seeds_next.py <run> --nonbrand", "도달": "결과물로", "판정 없음": "곡선 원문 확인"}[final]}
    json.dump(out, open(os.path.join(W, "coverage.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    txt = f"=== 전체 ===\n{full}\n\n=== 논브랜드(분류에서 브랜드 없음) ===\n{nb}\n"
    open(os.path.join(W, "coverage.txt"), "w", encoding="utf-8").write(txt)
    print(txt)
    print(f"판정 {final} · 마지막 라운드 {last} · 기여율 {s if s is None else f'{s:.1%}'} · 논브랜드 {sn if sn is None else f'{sn:.1%}'}"
          f" · 임계 {a.threshold:.0%} [가정] → 다음: {out['next']}")


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    main()
