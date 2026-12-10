#!/usr/bin/env python3
"""확장 라운드 계획 — 커버리지 판정이 «한 라운드 더» · «부분 도달»일 때 다음 라운드(R4 · R5 · R6)의 시드를 고른다. 호출 없음.

사용법:
  python3 seeds_next.py <run> [--nonbrand] [--top 20]
     → work/r<N>_plan.json  {"round", "file", "seeds", "mode", "from_round"}
  그다음: lm_api.py quote <run> --stage r<N> → say.py budget <run> --stage r<N> → lm_api.py budget
          → lm_api.py intent <run> <file> --seeds "<seeds를 | 로>"  → merge.py → classify.py → vol.py(새 검색어만)
          → coverage.py 로 다시 판정

규칙 (map-your-market v1 의 STEP 2 를 이 흐름으로 옮김)
- 시드 = 직전 라운드가 «처음» 가져온 검색어 중 검색량(최근 12개월 합) 상위 --top 개 [가정 20].
  분류에서 제외된 검색어와 검색량이 없는 검색어는 쓰지 않는다. 앞 라운드에서 이미 시드로 보낸 말은 다시 보내지 않는다.
- --nonbrand: 전체 곡선은 수렴했지만 논브랜드 기여율이 임계 위일 때(«부분 도달») — 브랜드가 없는 검색어만 고른다.
  신규 진입자가 쓸 수 있는 공간은 논브랜드 쪽이라서다(계약 T8).
- 라운드는 R6 까지 [가정]. 그래도 닿지 않으면 리포트에 «미도달»로 적는다 — 라운드를 더 늘리지 않는다.
"""
import argparse, glob, json, os, re, sys, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROUND = lambda name: 1 if name.startswith(("r0_", "r1_")) else int(name[1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--nonbrand", action="store_true")
    ap.add_argument("--top", type=int, default=20)
    a = ap.parse_args()
    run, W = a.run, os.path.join(a.run, "work")
    files = sorted(os.path.basename(f) for f in glob.glob(os.path.join(run, "data", "r[0-6]_*.json")))
    if not files:
        sys.exit("STOP: no round files")
    last = max(ROUND(f) for f in files)
    nxt = max(4, last + 1)
    if nxt > 6:
        sys.exit("STOP: R6 까지 돌았다 — 더 늘리지 않는다. 커버리지 리포트에 «미도달»로 적는다")
    kws = json.load(open(os.path.join(W, "keywords.json"), encoding="utf-8"))
    rows = {r["kw"]: r for r in json.load(open(os.path.join(W, "classified.json"), encoding="utf-8"))["rows"]}
    vp = os.path.join(W, "volumes.json")
    if not os.path.exists(vp):
        sys.exit("STOP: work/volumes.json 이 없다 — vol.py parse 뒤에 고른다(시드는 검색량 순이다)")
    V = json.load(open(vp, encoding="utf-8"))["vol"]
    used = set()
    for f in glob.glob(os.path.join(run, "data", "meta", "r*.json")):   # 앞 라운드에서 보낸 시드
        m = json.load(open(f, encoding="utf-8"))
        used |= {s.lower() for s in ((m.get("request_detail") or {}).get("keywords") or [])}
    for f in glob.glob(os.path.join(W, "r[4-6]_plan.json")):
        used |= {s.lower() for s in json.load(open(f, encoding="utf-8"))["seeds"]}
    cand = []
    for k in kws:
        if ROUND(k["src"][0]) != last:
            continue
        r = rows.get(k["kw"])
        if not r or r["excluded"] or (a.nonbrand and r.get("maker")):
            continue
        v = sum(x for x in (V.get(k["kw"]) or [])[-12:] if x)
        if v > 0 and k["kw"].lower() not in used:
            cand.append((v, k["kw"]))
    cand.sort(key=lambda x: (-x[0], x[1]))
    # 대소문자 · 띄어쓰기 · 하이픈만 다른 표기는 한 번만 보낸다(시드 하나 = 30크레딧 · 분류기는 어차피 같은 말로 본다)
    seeds, seen = [], set()
    for _, k in cand:
        c = re.sub(r"[\s\-_.·・]+", "", unicodedata.normalize("NFKC", k).lower())
        if c not in seen:
            seen.add(c); seeds.append(k)
        if len(seeds) >= a.top:
            break
    if not seeds:
        sys.exit(f"STOP: R{last} 가 처음 가져온 검색어 중 쓸 시드가 없다 — 리포트에 그 사실과 판정을 적는다")
    mode = "nonbrand" if a.nonbrand else "expand"
    plan = {"round": nxt, "file": f"r{nxt}_01_{mode}.json", "seeds": seeds, "mode": mode, "from_round": last}
    json.dump(plan, open(os.path.join(W, f"r{nxt}_plan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"R{nxt} 계획: R{last} 가 처음 가져온 검색어 {len(cand):,}개 중 검색량 상위 {len(seeds)}개"
          + (" (논브랜드만)" if a.nonbrand else "") + f" → work/r{nxt}_plan.json")
    print(f"next: lm_api.py quote {run} --stage r{nxt} → say.py budget {run} --stage r{nxt} → lm_api.py budget "
          f"→ lm_api.py intent {run} {plan['file']} --seeds \"{'|'.join(seeds)}\"")


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    main()
