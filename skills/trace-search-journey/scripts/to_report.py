#!/usr/bin/env python3
"""trace-search-journey 실행 폴더 → 리포트 세 문서 입력(report.json). 저장 파일만 읽는다(API · 네트워크 없음).

    python3 scripts/to_report.py <실행 폴더> -o report.json [--category sunscreen-kr] [--queried-at 2026-12-09]
        [--review review.json]          # {"verdict": "PASS", "reviewer": "…", "date": "…", "note": "…"}
    python3 scripts/render_report.py report.json -o report.html --no-pptx

읽는 파일(실행 폴더) — ledger.json(호출마다 endpoint · note · est · cost · returned · out · at) · 경로 응답(원장의 out) ·
stages.json(단계 사전) · path_plan.csv(있으면 · 보류한 출발 후보) · start_metrics.json(있으면 · 분석 키워드 검색량) · path_budget.txt(있으면 · 예산)
집계와 결정은 journey_paths.py 를 저장 응답에 다시 돌려(임시 폴더 · 0크레딧) 같은 표 · 같은 결정(journey_answer_<cat>.json)을 쓴다.
문구의 숫자는 모두 사실 목록(facts)의 {{ID}} 로만 쓴다. 계정의 월간 누적 사용량은 읽지도 싣지도 않는다.
"""
from __future__ import annotations

import argparse, collections, csv, json, pathlib, re, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import journey_paths as JP  # noqa: E402

SKILL = HERE.parent.name
TP = {"curr": "최신 월"}
COPY = {"thesis": 60, "head": 45, "point": 70, "so_what": 80, "question": 32, "appx": 20}
DECISION = {"call": "본 조회", "pilot_done": "파일럿 조회", "hold_not_selected": "이번 범위 밖(지정 분석 키워드 외)",
            "hold_unrequested": "요청하지 않은 표기 변형", "hold_volume": "검색량 기준 미달", "hold_budget": "예산 초과"}


def skill_version():
    m = re.search(r"^\s*version:\s*\"?([\w.]+)", (HERE.parent / "SKILL.md").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else "?"


def rows(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


class Facts(dict):
    def add(self, fid, value, unit, label, source, calc, digits=None):
        f = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc}
        if digits is not None:
            f["digits"] = digits
        self[fid] = f
        return "{{" + fid + "}}"


def j(w, pair):
    return JP.josa(w, pair)


def build(run: pathlib.Path, a) -> dict:
    ledger = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    stages_p = run / "stages.json"
    plan_p = run / "path_plan.csv"
    plan = rows(plan_p) if plan_p.is_file() else []
    pilot = {p["keyword"] for p in plan if p.get("decision") == "pilot_done"}
    for c in ledger:                                    # 파일럿 호출은 원장 메모에 «파일럿»으로 남는다
        if c.get("endpoint", "").startswith("path_finder") and "파일럿" in (c.get("note") or "") and c.get("out"):
            b_ = json.loads((run / c["out"]).read_text(encoding="utf-8")) if (run / c["out"]).is_file() else {}
            if (b_.get("request_detail") or {}).get("keyword"):
                pilot.add(b_["request_detail"]["keyword"])
    cat = a.category or next((p.stem.replace("journey_edges_", "") for p in sorted((run / "out").glob("journey_edges_*.csv"))), run.name)

    # ── 호출 기록과 경로 응답
    calls, specs, resp_of, vol = [], [], {}, {}
    for i, c in enumerate(ledger, 1):
        cid, ep, out = f"C{i}", c.get("endpoint", ""), c.get("out", "")
        body = json.loads((run / out).read_text(encoding="utf-8")) if out and (run / out).is_file() else {}
        req = body.get("request_detail") or {}
        if ep.startswith("path_finder"):
            seed = req.get("keyword")
            specs.append((seed, run / out, req.get("limit")))
            resp_of[seed] = (cid, body)
            tool, step = "path_finder", ("파일럿" if seed in pilot else "본 조회")
            params = f"분석 키워드 {seed} · 국가 {req.get('gl')} · 데이터 시점 {TP.get(req.get('time_point'), req.get('time_point'))} · 조회 한도 {req.get('limit')}"
            purpose = "분석 키워드 앞뒤 검색 경로" + (" · 다음 호출의 비용 추정" if seed in pilot else "")
        else:
            tool, step = "keyword_info", "분석 키워드 후보"
            kws = req.get("keywords") or []
            params = f"검색량 요약 조회 · 국가 {req.get('gl')} · 검색어 {len(kws)}개"
            purpose = "분석 키워드 후보의 최근 3개월 평균 검색량"
            for x in body.get("data") or []:
                vol[x["keyword"]] = ((x.get("ads_metrics") or {}).get("volume_avg"), cid)
        calls.append({"id": cid, "step": step, "at": (c.get("at") or "").replace("T", " ")[:16], "tool": tool, "params": params,
                      "purpose": purpose, "returned": c.get("returned"), "cost": c.get("cost", 0), "raw": out,
                      "data_through": None, "status": "정상"})
    if not specs:
        sys.exit(f"{run}: 원장에 검색 경로 호출이 없다")
    gl = next((b.get("request_detail", {}).get("gl") for _, b in resp_of.values()), "") or "kr"
    tp_raw = next((b.get("request_detail", {}).get("time_point") for _, b in resp_of.values()), "") or "curr"
    tp = {"curr": "최신 월"}.get(tp_raw) or (tp_raw.replace("m", "개월 전") if re.fullmatch(r"\d+m", tp_raw) else tp_raw)
    queried = a.queried_at or (ledger[0].get("at") or "")[:10]

    # ── 같은 집계 · 같은 결정 (journey_paths.py 를 저장 응답에 다시 돌린다)
    with tempfile.TemporaryDirectory() as td:
        cmd = [sys.executable, str(HERE / "journey_paths.py"), "--stages", str(stages_p), "--category", cat, "--out-dir", td,
               "--queried-at", queried] + (["--plan", str(plan_p)] if plan else [])
        for seed, path, lim in sorted(specs, key=lambda x: x[0] in pilot):   # 파일럿은 뒤로 — 결정의 주 분석 키워드가 되지 않는다
            cmd += ["--run", f"{seed}={path}" + (f"@{lim}" if lim else "")]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode:
            sys.exit(f"journey_paths.py 실패:\n{p.stderr or p.stdout}")
        E = rows(pathlib.Path(td) / f"journey_edges_{cat}.csv")
        N = rows(pathlib.Path(td) / f"journey_nodes_{cat}.csv")
        D = json.loads((pathlib.Path(td) / f"journey_answer_{cat}.json").read_text(encoding="utf-8"))

    stages = json.loads(stages_p.read_text(encoding="utf-8"))
    canon = JP.make_canon(stages.get("rules", {}).get("변형치환", {}))
    main = D.get("main_seed")
    seeds = [s for s, *_ in specs]
    order = ([main] if main else []) + [s for s in seeds if s != main and s not in pilot] + [s for s in seeds if s != main and s in pilot]
    S = {s: f"S{i}" for i, s in enumerate(order, 1)}

    F = Facts()
    REAL, EST, ASM = "[실제 데이터 · 자체 집계]", "[추정]", "[가정]"
    info = {}
    for s in order:
        k, (cid, body) = S[s], resp_of[s]
        paths = JP.clean_paths(body)
        cs_all = [[canon(x) for x in p] for p in paths]
        sc = canon(s)
        stems = collections.Counter(JP.stem_of(cs, 3) for cs in cs_all)
        ex = {}
        for p_, cs in zip(paths, cs_all):
            for x, c in zip(p_, cs):
                ex.setdefault(c, x)
        two, two_st = collections.Counter(), collections.defaultdict(set)
        for cs in cs_all:
            if sc in cs:
                i = cs.index(sc)
                if i + 2 < len(cs):
                    two[(cs[i + 1], cs[i + 2])] += 1
                    two_st[(cs[i + 1], cs[i + 2])].add(JP.stem_of(cs, 3))
        es = [e for e in E if e["seed"] == s]
        nxt = sorted((e for e in es if e["from_canonical"] == sc), key=lambda e: -int(e["path_count"]))
        prv = sorted((e for e in es if e["to_canonical"] == sc), key=lambda e: -int(e["path_count"]))
        ns = {n["canonical"]: n for n in N if n["seed"] == s}
        direct = {e["to_canonical"] for e in nxt}
        later = sorted((n for c, n in ns.items() if c != sc and c not in direct and int(n["post_seed_paths"] or 0)),
                       key=lambda n: -int(n["post_seed_paths"]))
        lim = int(body.get("request_detail", {}).get("limit") or 0)
        info[s] = {"k": k, "cid": cid, "paths": len(paths), "lim": lim, "nxt": nxt, "prv": prv, "two": two, "two_st": two_st, "ex": ex,
                   "stems": stems, "later": later, "ns": ns, "uniq": len({x for p_ in paths for x in p_})}
        F.add(f"{k}_PATHS", len(paths), "개", REAL, cid, f"«{s}» 조회 표본의 경로 수")
        F.add(f"{k}_LIMIT", lim, "개", ASM, cid, f"«{s}» 조회 한도(요청한 최대 경로 수)")
        F.add(f"{k}_UNIQ", info[s]["uniq"], "개", REAL, cid, f"«{s}» 경로 안 고유 검색어 수(비용 산식의 단위)")
        F.add(f"{k}_STEMS", len(stems), "개", REAL, cid, f"«{s}» 경로의 서로 다른 시작 경로(앞 3걸음) 수")
        F.add(f"{k}_TOPSTEM", stems.most_common(1)[0][1] if stems else 0, "개", REAL, cid, f"«{s}» 가장 큰 시작 경로를 공유하는 경로 수")
        F.add(f"{k}_POST", sum(int(e["path_count"]) for e in nxt), "건", REAL, cid, f"«{s}» 바로 다음 검색으로 이어진 인접 수 합")
        F.add(f"{k}_PRE", sum(int(e["path_count"]) for e in prv), "건", REAL, cid, f"«{s}» 바로 앞 검색에서 이어진 인접 수 합")
        if s in vol and vol[s][0] is not None:
            F.add(f"{k}_VOL", int(vol[s][0]), "건", "[실제 데이터]", vol[s][1], f"«{s}» 최근 3개월 평균 월 검색량")
        for tag_, lst, key in (("N", nxt, "to"), ("P", prv, "from")):
            for i, e in enumerate(lst[:3], 1):
                F.add(f"{k}_{tag_}{i}", int(e["path_count"]), "건", REAL, cid, f"«{s}» → «{e[key + '_example']}» 인접 수" if tag_ == "N"
                      else f"«{e[key + '_example']}» → «{s}» 인접 수")
                F.add(f"{k}_{tag_}{i}_ST", int(e["stem_count"]), "개", REAL, cid, "그 인접이 나온 서로 다른 시작 경로 수")
        post = sum(int(e["path_count"]) for e in nxt)
        if nxt and post >= 10:
            F.add(f"{k}_N1_SH", round(int(nxt[0]["path_count"]) / post * 100, 1), "%", REAL, cid, "바로 다음 검색 1위 인접 수 ÷ 바로 다음 검색 인접 수 합")
        for i, ((n1, n2), c) in enumerate(sorted(two.items(), key=lambda kv: -kv[1])[:6], 1):
            F.add(f"{k}_X{i}", c, "개", REAL, cid, f"«{s}» → «{ex[n1]}» → «{ex[n2]}» 경로 수")
        if later:
            F.add(f"{k}_TOP", int(later[0]["post_seed_paths"]), "개", REAL, cid,
                  f"«{s}» 뒤(두 걸음 이상)에 «{later[0]['example']}»이 나오는 경로 수")
            F.add(f"{k}_TOP_ST", int(later[0]["stems_with_keyword"]), "개", REAL, cid,
                  f"«{later[0]['example']}»이 나오는 경로의 서로 다른 시작 경로 수")
    F.add("COST", sum(int(c["cost"] or 0) for c in calls), "크레딧", "[실제 데이터]", " · ".join(c["id"] for c in calls),
          "이번 분석의 호출 비용 합(호출 기록)")
    bt = (run / "path_budget.txt").read_text(encoding="utf-8") if (run / "path_budget.txt").is_file() else ""
    mb = re.search(r"예산 (\d+)", bt)
    if mb:
        F.add("BUDGET", int(mb.group(1)), "크레딧", ASM, "분석 전 정한 예산", "이번 분석의 크레딧 상한(호출 전 결정)")
    F.add("STEM_LEN", 3, "걸음", ASM, "분석 기본 설정", "시작 경로로 볼 앞 걸음 수")

    def X(s, n1c):
        """다음 검색 하나 뒤의 그다음 검색 — (예시 표기, 사실 ID) 목록."""
        k, out = info[s]["k"], []
        for i, ((a1, a2), c) in enumerate(sorted(info[s]["two"].items(), key=lambda kv: -kv[1])[:6], 1):
            if a1 == n1c:
                out.append((info[s]["ex"][a2], f"{{{{{k}_X{i}}}}}"))
        return out

    # ── 한 장 문장
    messages, kpis = [], []
    m = info.get(main)
    s2 = next((s for s in order[1:] if s not in pilot and info[s]["nxt"]), None)
    if m and m["nxt"]:
        k, n1 = m["k"], m["nxt"][0]
        n1e = n1["to_example"]
        pts = [f"«{main}» 바로 다음 검색 {{{{{k}_POST}}}} 가운데 «{n1e}»{j(n1e, '이가')} {{{{{k}_N1}}}}"
               + (f"({{{{{k}_N1_SH}}}})" if f"{k}_N1_SH" in F else "") + "입니다.",
               f"«{n1e}»{j(n1e, '은는')} 서로 다른 시작 경로 {{{{{k}_N1_ST}}}}에서 나옵니다."]
        xs = X(main, n1["to_canonical"])[:2]
        if xs:
            pts.append("그다음 검색 상위는 " + " · ".join(f"«{x}» 경로 {fid}" for x, fid in xs) + "입니다.")
        broad = int(n1["stem_count"]) >= 3
        messages.append({"type": "message", "id": "M1",
                         "head": JP.fit([f"«{main}» 바로 다음 검색은 «{n1e}»{j(n1e, '이가')} 가장 많습니다", "바로 다음 검색 1위가 가장 넓게 이어집니다"], COPY["head"]),
                         "points": pts[:3],
                         "so_what": (f"«{n1e}»{j(n1e, '이가')} 여러 시작 경로에서 «{main}» 바로 뒤에 나오므로 A1 안내의 적용 지점으로 둡니다 (해석)"
                                     if len(f"«{n1e}»{j(n1e, '이가')} 여러 시작 경로에서 «{main}» 바로 뒤에 나오므로 A1 안내의 적용 지점으로 둡니다 (해석)") <= COPY["so_what"]
                                     else "다음 검색 1위가 여러 시작 경로에서 나오므로 A1 안내의 적용 지점으로 둡니다 (해석)"),
                         "strength": "중간" if broad else "낮음",
                         "note": "조회 표본 {{" + k + "_PATHS}} 기준 · 조회 한도 도달로 표본 외 경로 미확인" if m["paths"] >= m["lim"] else "조회 표본 기준"})
        if len(m["nxt"]) > 1 and int(m["nxt"][1]["stem_count"]) == 1:
            n2 = m["nxt"][1]
            n2e = n2["to_example"]
            xs = X(main, n2["to_canonical"])[:1]
            pts = [f"«{n2e}»{j(n2e, '은는')} 바로 다음 검색 {{{{{k}_N2}}}}이지만 서로 다른 시작 경로는 {{{{{k}_N2_ST}}}}뿐입니다."]
            if xs:
                pts.append(f"그다음 검색은 «{xs[0][0]}»이고 경로는 {xs[0][1]}입니다.")
            messages.append({"type": "message", "id": f"M{len(messages) + 1}",
                             "head": JP.fit([f"«{n2e}» 검색은 한 시작 경로에서만 나옵니다", "두 번째 다음 검색은 한 시작 경로에서만 나옵니다"], COPY["head"]),
                             "points": pts[:3],
                             "so_what": "한 시작 경로에서만 나온 흐름이라 실행 과제로 두지 않습니다 (해석)",
                             "strength": "낮음", "note": "앞 3걸음이 같은 경로가 여러 번 세어짐 · 세션 수가 아님"})
    if s2:
        i2 = info[s2]
        k2 = i2["k"]
        a1, a2 = i2["nxt"][0]["to_example"], (i2["nxt"][1]["to_example"] if len(i2["nxt"]) > 1 else None)
        top = i2["later"][0]["example"] if i2["later"] else None
        pts = [f"바로 다음 검색 {{{{{k2}_POST}}}} 가운데 «{a1}» {{{{{k2}_N1}}}}" + (f" · «{a2}» {{{{{k2}_N2}}}}" if a2 else "") + "입니다."]
        if top:
            pts.append(f"«{top}»{j(top, '이가')} 뒤에 나오는 경로는 조회 표본 {{{{{k2}_PATHS}}}} 가운데 {{{{{k2}_TOP}}}}입니다.")
        if top:
            pts.append(f"«{top}»{j(top, '이가')} 나오는 경로의 서로 다른 시작 경로는 {{{{{k2}_TOP_ST}}}}입니다.")
        messages.append({"type": "message", "id": f"M{len(messages) + 1}",
                         "head": JP.fit([f"«{s2}» 뒤 «{top}» 경로는 소수 시작 경로에 몰려 있습니다" if top else f"«{s2}» 다음 검색은 소수 시작 경로에 몰려 있습니다",
                                         f"«{s2}» 뒤 경로는 소수 시작 경로에 몰려 있습니다"], COPY["head"]),
                         "points": pts[:3],
                         "so_what": "소수 시작 경로에 집중된 결과라 특정 제품 쏠림으로 일반화하지 않습니다 (해석)",
                         "strength": "낮음", "note": "시작 경로가 적어 세션 빈도로 읽지 않음"})
    if m and m["prv"] and len(messages) < 4:
        k, p1 = m["k"], m["prv"][0]
        p1e = p1["from_example"]
        messages.append({"type": "message", "id": f"M{len(messages) + 1}",
                         "head": f"«{main}» 바로 앞 검색은 표본이 작습니다",
                         "points": [f"바로 앞 검색 {{{{{k}_PRE}}}} 가운데 «{p1e}»{j(p1e, '이가')} {{{{{k}_P1}}}}입니다.",
                                    f"이 검색은 서로 다른 시작 경로 {{{{{k}_P1_ST}}}}에서 나옵니다."],
                         "so_what": (f"«{p1e}»에서 «{main}»으로 넘어오는 지점이 A2 연결 콘텐츠의 후보입니다 (가설)"
                                     if len(f"«{p1e}»에서 «{main}»으로 넘어오는 지점이 A2 연결 콘텐츠의 후보입니다 (가설)") <= COPY["so_what"]
                                     else "바로 앞 검색 1위에서 넘어오는 지점이 A2 연결 콘텐츠의 후보입니다 (가설)"),
                         "strength": "낮음", "note": "바로 앞 검색 인접이 적음"})
    if len(messages) < 2:
        messages.append({"type": "message", "id": f"M{len(messages) + 1}", "head": "조회 표본 안의 결과입니다",
                         "points": ["이번 분석 크레딧은 {{COST}}입니다."], "so_what": "표본 밖 경로로 일반화하지 않습니다 (해석)", "strength": "낮음"})
    if m:
        k = m["k"]
        kpis = ([{"fact": f"{k}_VOL", "label": f"«{main}» 월평균 검색량"}] if f"{k}_VOL" in F else []) + \
               [{"fact": f"{k}_PATHS", "label": "조회 표본 경로"}] + ([{"fact": f"{k}_N1", "label": f"다음 검색 1위 «{m['nxt'][0]['to_example']}» 인접"}] if m["nxt"] else []) + \
               [{"fact": "COST", "label": "이번 분석 크레딧"}]

    # 실행 과제
    owners = ["1순위 · 콘텐츠 · 검색 광고 담당", "2순위 · 콘텐츠 기획자"]
    items = []
    for i, tk in enumerate(D["tasks"]):
        kws = re.findall(r"«(.+?)»", tk["scope"])
        if m and tk["id"] == "A1":
            why = f"«{main}» 바로 다음 검색 1위 · 이어진 경우 {{{{{m['k']}_N1}}}} · 서로 다른 시작 경로 {{{{{m['k']}_N1_ST}}}} [실제 데이터]"
        elif m and m["prv"]:
            why = f"바로 앞 검색 1위 · 이어진 경우 {{{{{m['k']}_P1}}}}(바로 앞 검색 {{{{{m['k']}_PRE}}}} 중) · 근거 약함"
        else:
            why = ""
        items.append({"id": tk["id"], "title": tk["title"], "owner": owners[min(i, 1)], "keywords": kws, "why": why,
                      "kpi": {"metric": "적용 지점 자사 유입 · 클릭", "baseline": "", "rule": f"확대: {tk['scale']} · 중단: {tk['stop']}"}})
    ex_action = ([f"{items[0]['id']} {items[0]['title']}", f"{owners[0]}(제안)", "확대 조건: 적용 지점 자사 유입 기준값 이상"] if items
                 else ["실행 과제 없음 · 표기 확인 후 재집계"])
    situation = []
    if m and m["nxt"]:
        situation.append(f"«{main}» 바로 다음 검색 1위 «{m['nxt'][0]['to_example']}» {{{{{m['k']}_N1}}}} · 서로 다른 시작 경로 {{{{{m['k']}_N1_ST}}}}")
    if s2 and info[s2]["later"]:
        situation.append(f"«{s2}» 뒤 «{info[s2]['later'][0]['example']}» 등장 경로 {{{{{info[s2]['k']}_TOP}}}}(조회 표본 {{{{{info[s2]['k']}_PATHS}}}} 중) · 시작 경로 {{{{{info[s2]['k']}_TOP_ST}}}}에 집중")
    if m and m["prv"]:
        situation.append(f"«{main}» 바로 앞 검색 {{{{{m['k']}_PRE}}}} · 표본 작음")
    risks_ex = [(f"조회 표본 {{{{{m['k']}_PATHS}}}} 기준 · 조회 한도 도달로 표본 외 경로 미확인" if m and m["paths"] >= m["lim"] else "조회 표본 기준 · 세션 인접 검색만 반영"),
                "단계 분류는 규칙 기반 추정 · 사전 구성에 따른 민감도", "검색 목적 · 구매 전환 미검토"]

    # 후속 검증 과제 — decide 의 질문 · 연계 스킬 그대로
    questions = []
    for q in D["qs"]:
        mm = re.match(r"(.*?)\s*\(([^()]*)\)\s*\.?$", q["how"])
        how_t, cost = (mm.group(1).rstrip(" .") + ".", mm.group(2)) if mm else (q["how"], "")
        qq = {"q": q["q"], "how": how_t, "cost": cost, "branches": q["branches"],
              "skill": q["skill"] or (SKILL if "trace-search-journey" in (q.get("via") or "") else "")}
        if q.get("pass"):
            qq["pass"] = q["pass"]
        elif qq["skill"] == SKILL and main:
            qq["pass"] = [{"label": "분석 키워드", "values": [main]}, {"label": "국가", "values": [gl]},
                          {"label": "현재 조회 한도", "values": [str(m["lim"])]}, {"label": "조정 항목", "values": ["조회 한도 확대"]}]
        if not qq["skill"]:
            qq.pop("skill")
        questions.append(qq)
    steps = [" → ".join(f"{it['id']} {it['title']}" for it in items) + (" → Q1 검색 목적 확인" if items else "")] if items else ["Q1 표기 확인 후 재집계"]

    risks = ["이 결과는 같은 검색 세션 안에서 바로 앞뒤로 붙은 검색어의 집계이며 한 사람의 구매 여정이 아닙니다.",
             "조회 표본은 조회 한도에 도달해 끊겼으므로 비중은 조회 표본 기준이고 표본 밖 경로는 알 수 없습니다." if m and m["paths"] >= m["lim"]
             else "비중은 조회 표본 기준입니다.",
             "앞 3걸음이 같은 경로가 여러 개면 같은 흐름이 여러 번 세어지므로, 인접 수가 실제 세션 수보다 크게 보일 수 있습니다.",
             "단계(탐색 · 구매 · 비교 등)는 단계 사전 규칙으로 나눈 추정입니다.",
             "검색 목적 · 구매 · 전환 · 성 · 연령은 이 데이터에 없습니다."]
    if pilot:
        risks.append(f"파일럿 «{sorted(pilot)[0]}»은 조회 한도가 달라 다른 분석 키워드와 비중을 나란히 비교하지 않습니다.")

    # ── 그림
    def flow(s, title, marks):
        i = info[s]
        nodes = [{"id": "n0", "stage": 1, "label": s, "value": len(i["stems"]), "count": i["paths"]}]
        for e in i["prv"][:3]:
            nodes.append({"id": f"p{len(nodes)}", "stage": 0, "label": e["from_example"], "value": int(e["stem_count"]), "count": int(e["path_count"]), "parent": "n0"})
        for e in i["nxt"][:3]:
            nid = f"n{len(nodes)}"
            nodes.append({"id": nid, "stage": 2, "label": e["to_example"], "value": int(e["stem_count"]), "count": int(e["path_count"]), "parent": "n0"})
            for (a1, a2), c in sorted(i["two"].items(), key=lambda kv: -kv[1]):
                if a1 == e["to_canonical"] and sum(1 for n in nodes if n.get("parent") == nid) < 3:
                    nodes.append({"id": f"x{len(nodes)}", "stage": 3, "label": i["ex"][a2], "value": len(i["two_st"][(a1, a2)]), "count": c, "parent": nid})
        mk = []
        for g, lab in marks:
            nn = next((n for n in nodes if n["label"] == lab and n["stage"] in (0, 2)), None)
            if nn:
                nn["group"] = g
                mk.append({"node": nn["id"], "text": g, "group": g})
        return {"type": "chart", "chart": "flow", "meta": {
            "title": title, "takeaway": "칸마다 서로 다른 시작 경로 수 · 경로 수 · 선 굵기는 경로 수",
            "period": f"데이터 시점 {tp}(조회일 {queried})", "unit": "경로 수(개)",
            "method": "조회 표본에서 분석 키워드 바로 앞 · 바로 다음 · 그다음 검색을 집계 · 단계마다 상위 3개만 표시",
            "source": f"검색 경로 조회 ({i['cid']})", "limits": "조회 표본 기준 · 개인 여정이 아닌 집계 순서 · 시작 경로가 1개인 칸은 한 시작 경로 아래 분기"},
            "data": {"stages": ["바로 앞 검색", "분석 키워드", "바로 다음 검색", "그다음 검색"], "count_label": "경로", "value_label": "시작 경로", "value_unit": "개",
                     "nodes": nodes, "marks": mk}}

    charts = []
    if m:
        mk = [("A1", m["nxt"][0]["to_example"])] if m["nxt"] else []
        if D.get("prev_keyword"):
            mk.append(("A2", D["prev_keyword"]))
        charts.append(flow(main, f"«{main}» 앞뒤 검색 경로", mk))
    if s2:
        charts.append(flow(s2, f"«{s2}» 앞뒤 검색 경로", []))

    # ── 표 (부록 항목 · 제목 20자 이하)
    meta_t = lambda method, limits, unit="경로 수(개)": {"period": f"데이터 시점 {tp}(조회일 {queried})", "unit": unit, "method": method,
                                                     "source": "검색 경로 조회 (" + " · ".join(info[s]["cid"] for s in order) + ")", "limits": limits}
    t_sample = {"type": "table", "caption": "분석 키워드별 조회 표본",
                "columns": [{"key": "s", "label": "분석 키워드"}, {"key": "l", "label": "조회 한도"}, {"key": "n", "label": "조회 표본 경로"},
                            {"key": "u", "label": "고유 검색어"}, {"key": "st", "label": "서로 다른 시작 경로"},
                            {"key": "ts", "label": "가장 큰 시작 경로의 경로 수"}, {"key": "c", "label": "호출 비용(크레딧)"}],
                "rows": [{"s": s, "l": info[s]["lim"], "n": info[s]["paths"], "u": info[s]["uniq"], "st": len(info[s]["stems"]),
                          "ts": info[s]["stems"].most_common(1)[0][1] if info[s]["stems"] else 0,
                          "c": next(c["cost"] for c in calls if c["id"] == info[s]["cid"]),
                          "note": ("파일럿 · 조회 한도가 달라 비중 비교 제외" if s in pilot else ("조회 한도 도달" if info[s]["paths"] >= info[s]["lim"] else None))}
                         for s in order],
                "meta": meta_t("응답 경로를 그대로 셈 · 시작 경로는 앞 3걸음(표기 정규화)", "조회 한도에 도달하면 표본 밖 경로 미확인", "개 · 크레딧")}
    adj = []
    for s in order:
        i = info[s]
        post, pre = sum(int(e["path_count"]) for e in i["nxt"]), sum(int(e["path_count"]) for e in i["prv"])
        for d_, lst, key, tot in (("바로 다음", i["nxt"], "to", post), ("바로 앞", i["prv"], "from", pre)):
            for e in lst[:5]:
                adj.append({"s": s, "d": d_, "q": e[key + "_example"], "g": e[key + "_stage"], "c": int(e["path_count"]), "st": int(e["stem_count"]),
                            "sh": round(int(e["path_count"]) / tot * 100, 1) if tot >= 10 else None,
                            "note": ("표본 10건 미만 · 비중 미표시" if tot < 10 else None)})
    t_adj = {"type": "table", "caption": "바로 다음 · 바로 앞 검색",
             "columns": [{"key": "s", "label": "분석 키워드"}, {"key": "d", "label": "방향"}, {"key": "q", "label": "검색어"},
                         {"key": "g", "label": "단계(추정)"}, {"key": "c", "label": "인접 수"}, {"key": "st", "label": "서로 다른 시작 경로"},
                         {"key": "sh", "label": "방향 내 비중(%)"}],
             "rows": adj, "meta": meta_t("분석 키워드와 바로 붙은 검색어의 인접 수 · 방향별 상위 5개", "단계는 단계 사전 규칙 분류(추정) · 표본 10건 미만이면 비중 미표시", "건")}
    two_rows = []
    for s in order:
        i = info[s]
        for (a1, a2), c in sorted(i["two"].items(), key=lambda kv: -kv[1])[:5]:
            two_rows.append({"s": s, "a": i["ex"][a1], "b": i["ex"][a2], "c": c, "note": None})
    t_two = {"type": "table", "caption": "두 걸음 뒤 검색",
             "columns": [{"key": "s", "label": "분석 키워드"}, {"key": "a", "label": "바로 다음"}, {"key": "b", "label": "그다음"}, {"key": "c", "label": "경로 수"}],
             "rows": two_rows, "meta": meta_t("분석 키워드 → 바로 다음 → 그다음 검색 순서가 같은 경로 수 · 분석 키워드마다 상위 5개", "조회 표본 기준 · 같은 시작 경로 아래 분기 포함")}
    stage_rows = []
    for s in order:
        sc = canon(s)
        es = [e for e in E if e["seed"] == s and sc not in (e["from_canonical"], e["to_canonical"])]
        tot = sum(int(e["path_count"]) for e in es)
        cnt = collections.Counter()
        for e in es:
            cnt[(e["from_stage"], e["to_stage"])] += int(e["path_count"])
        for (f_, t_), c in cnt.most_common(4):
            stage_rows.append({"s": s, "f": f_, "t": t_, "c": c, "sh": round(c / tot * 100, 1) if tot >= 10 else None, "note": None})
    t_stage = {"type": "table", "caption": "단계 간 이동 상위",
               "columns": [{"key": "s", "label": "분석 키워드"}, {"key": "f", "label": "출발 단계"}, {"key": "t", "label": "도착 단계"},
                           {"key": "c", "label": "인접 수"}, {"key": "sh", "label": "비중(%)"}],
               "rows": stage_rows, "meta": meta_t("분석 키워드가 낀 인접을 뺀 나머지 인접을 단계 쌍으로 집계 · 상위 4개", "단계는 단계 사전 규칙 분류(추정)", "건")}
    blocks_struct = [t_sample, t_adj, t_two, t_stage]
    held = [p for p in plan if p.get("decision", "").startswith("hold")]
    if held:
        blocks_struct.append({"type": "table", "caption": "조회하지 않은 후보",
                              "columns": [{"key": "q", "label": "후보"}, {"key": "v", "label": "월평균 검색량"}, {"key": "d", "label": "판정"}],
                              "rows": [{"q": p["keyword"], "v": int(float(p["volume_avg"])) if p.get("volume_avg") else None,
                                        "d": DECISION.get(p["decision"], p["decision"]), "note": None} for p in held],
                              "meta": {"period": f"조회일 {queried} · 최근 3개월 평균", "unit": "건(월평균)", "method": "분석 키워드 후보 중 이번에 경로를 조회하지 않은 후보",
                                       "source": f"검색량 요약 조회 ({next((c['id'] for c in calls if c['tool'] == 'keyword_info'), 'C1')})",
                                       "limits": "보류는 범위 · 예산 판단 [가정]"}})

    rv = json.loads(pathlib.Path(a.review).read_text(encoding="utf-8")) if a.review else {}
    kv = [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}]
    from render_report import plain                       # 표 칸은 {{ID}} 를 치환하지 않는다 — 화면과 같은 표기로 미리 채운다
    crit = [{"k": "집계 단위", "v": "같은 검색 세션 안에서 바로 앞뒤로 붙은 검색어 쌍(인접)의 수"},
            {"k": "데이터 시점", "v": f"{tp} · 조회일 {queried} · 월 단위 스냅샷"},
            {"k": "시작 경로 (가정)", "v": "경로의 앞 {{STEM_LEN}}을 정규화 표기로 묶은 것 · 앞 3걸음이 같은 경로는 같은 흐름이 여러 번 세어진 것으로 봄"},
            {"k": "표기 정규화 (가정)", "v": "띄어쓰기 · «썬»과 «선» · «올영»과 «올리브영»을 같은 검색어로 묶음"},
            {"k": "단계 사전 (가정)", "v": "사용 · 구매 · 비교 · 탐색 · 속성 · 대상 · 제형 · 브랜드 단계를 낱말 규칙으로 분류"},
            {"k": "비중 표시", "v": "방향별 인접 수 합이 10건 이상일 때만 비중을 표시"},
            {"k": "작성 분담", "v": "집계와 결정은 스크립트 · 문장 검토는 문장을 쓰지 않은 검토자"}]
    coll = [{"k": "분석 키워드", "v": " · ".join(f"{s}({'파일럿 · ' if s in pilot else ''}조회 한도 {info[s]['lim']})" for s in order)},
            {"k": "이번 분석 크레딧", "v": "호출 비용 합 {{COST}}" + (" · 상한 {{BUDGET}}" if "BUDGET" in F else "")}]
    for r_ in crit + coll:
        r_["v"] = plain(r_["v"], dict(F))
    review = [{"k": "판정", "v": rv.get("verdict", "검토 전")}, {"k": "검토자", "v": rv.get("reviewer", "문장을 쓰지 않은 검토자")},
              {"k": "판정일", "v": rv.get("date", "미반영")}, {"k": "메모", "v": rv.get("note", "미반영")}]

    n1e = m["nxt"][0]["to_example"] if m and m["nxt"] else None
    lede = ((f"«{main}» 검색 바로 뒤에는 «{n1e}»{j(n1e, '이가')} 가장 많고 여러 시작 경로에서 고르게 나오므로, 이 지점의 안내를 먼저 파일럿하기를 권합니다."
             if m and int(m["nxt"][0]["stem_count"]) >= 3 else D["thesis"]) if n1e else D["thesis"]) \
        + (f"<br><b>먼저 할 일</b> {items[0]['id']} · {items[0]['title']}" if items else "")
    support = []
    if m:
        support.append(f"«{main}» 조회 표본은 {{{{{m['k']}_PATHS}}}}이고 서로 다른 시작 경로는 {{{{{m['k']}_STEMS}}}}입니다.")
    if s2:
        support.append(f"«{s2}» 조회 표본은 {{{{{info[s2]['k']}_PATHS}}}}이고 서로 다른 시작 경로는 {{{{{info[s2]['k']}_STEMS}}}}입니다.")
    boundary = (f"분석 키워드 {len(order)}개의 검색 경로를 데이터 시점 {tp}(조회일 {queried})로 조회했습니다. "
                "같은 세션에서 앞뒤로 붙은 검색의 집계이며, 한 사람의 여정 · 구매 · 전환 · 성 · 연령은 이 자료로 알 수 없습니다.")
    title = f"{main or order[0]} · 검색 앞뒤 여정"
    summary_title = (f"«{main}» 검색 바로 뒤에는 «{n1e}»{j(n1e, '이가')} 가장 많고 여러 시작 경로에서 나옵니다. «{s2}» 뒤 경로는 소수 시작 경로에 몰려 있습니다"
                     if n1e and s2 else f"«{main or order[0]}» 앞뒤 검색 요약")

    report = {
        "meta": {"title": title, "subtitle": f"실측 예시 · 데이터 시점 {tp} · 조회일 {queried} · 조회 표본 기준",
                 "skill": SKILL, "version": skill_version(), "layout": "consulting", "unit": "분석 키워드", "exhibit_level": "다음 검색",
                 "review": rv.get("verdict", "none"), "slide_title": D["thesis"] if len(D["thesis"]) <= 46 else title,
                 "focus": [n1e] if n1e else []},
        "thesis": {"text": D["thesis"], "tag": D["tag"],
                   "points": [f"«{main}» 바로 뒤에 «{n1e}»{j(n1e, '이가')} 이어진 경우는 {{{{{m['k']}_N1}}}}입니다.",
                              f"«{n1e}»{j(n1e, '은는')} 서로 다른 시작 경로 {{{{{m['k']}_N1_ST}}}}에서 나옵니다."] if n1e else []},
        "exec_summary": {"situation": situation[:3], "action": ex_action[:3], "risks": risks_ex},
        "basis": {"context": {"state": "예시", "note": "분석 키워드 · 단계 사전"},
                  "rules": {"assumed": ["시작 경로 길이(앞 3걸음)", "표기 정규화 규칙", "단계 사전 분류", "비중 표시 최소 표본"], "company": []},
                  "may_change": ["단계 분류와 단계 간 이동", "실행 과제의 적용 지점", "이번에 조회하지 않은 분석 키워드 후보"]},
        "boundary": boundary, "lede_html": lede, "support": support, "kpis": kpis[:4],
        "scope": {"collected_at": queried, "latest_month": f"{tp} 스냅샷", "gl": gl,
                  "selection": "분석 키워드 " + " · ".join(order) + "의 검색 경로(조회 한도까지)",
                  "missing": "분석 키워드가 없는 경로 · 방향별 인접이 없는 경우는 집계하지 않음",
                  "excluded": "표기만 바뀐 인접(같은 검색어의 띄어쓰기 · 표기 변형)은 이동에서 제외",
                  "windows": {"데이터 시점": tp, "조회일": queried}},
        "facts": dict(F),
        "provenance": {"calls": calls, "currency": "크레딧", "estimate": sum(int(c.get("est") or 0) for c in ledger)},
        "sections": [
            {"kind": "summary", "title": summary_title,
             "blocks": charts + messages[:4] + [
                 {"type": "implication",
                  "html": (f"«{main}» 바로 다음 검색 1위인 «{n1e}» 지점에 비교 · 추천 안내를 두고, 자사 유입으로 확대 여부를 정하기를 권합니다." if n1e
                           else "분석 키워드 전후 검색이 확인되지 않으므로 표기 확인과 재집계를 먼저 권합니다."),
                  "unreviewed": ["검색 목적(검색 결과 화면 근거)", "구매 · 전환", "경쟁 · 자사 노출"]},
                 {"type": "tasks", "items": items} if items else None,
                 {"type": "risks", "items": risks},
                 {"type": "next", "steps": steps, "questions": questions}]},
            {"kind": "structure", "title": "분석 키워드별 표본 · 앞뒤 검색 · 단계 이동 표", "fold": True, "blocks": blocks_struct},
            {"kind": "appendix", "title": "분석 기준 · 수집 기록 · 검토 기록",
             "blocks": [{"type": "table", "caption": "분석 기준", "columns": kv, "rows": crit},
                        {"type": "table", "caption": "수집 기록", "columns": kv, "rows": coll},
                        {"type": "table", "caption": "독립 검토 기록 · 문장을 쓰지 않은 검토자의 판정", "columns": kv, "rows": review}]}]}
    report["sections"][0]["blocks"] = [b for b in report["sections"][0]["blocks"] if b]
    if not items:
        report["meta"]["no_tasks"] = True
    return report


def copy_problems(r: dict) -> list:
    """문안 길이 · 형식 — consulting-voice.md 기준. 렌더 전에 빌더가 먼저 멈춘다."""
    from render_report import plain  # noqa: E402
    fx, out = r["facts"], []
    ln = lambda x: len(plain(str(x).replace("**", ""), fx))
    if ln(r["thesis"]["text"]) > COPY["thesis"]:
        out.append(f"핵심 판단 {ln(r['thesis']['text'])}자")
    for s in r["sections"]:
        for b in s["blocks"]:
            if b["type"] == "message":
                if ln(b["head"]) > COPY["head"]:
                    out.append(f"{b['id']} 머리 {ln(b['head'])}자")
                out += [f"{b['id']} 근거 {ln(p)}자" for p in b["points"] if ln(p) > COPY["point"]]
                if ln(b["so_what"]) > COPY["so_what"] or not re.search(r"\((해석|가설)\)$", b["so_what"]):
                    out.append(f"{b['id']} 전략적 함의 형식")
            if b["type"] == "next":
                out += [f"질문 {ln(q['q'])}자" for q in b["questions"] if ln(q["q"]) > COPY["question"] or not q["q"].endswith("?")]
            if b["type"] == "tasks":
                for it in b["items"]:
                    rule = it["kpi"]["rule"]
                    if not ("경우 단계적 확대" in rule and "경우 현행으로 원복" in rule):
                        out.append(f"{it['id']} 확대 · 중단 조건 끝말")
            if s["kind"] == "structure" and b["type"] in ("table", "chart"):
                cap = b.get("caption") or (b.get("meta") or {}).get("title") or ""
                if ln(cap) > COPY["appx"]:
                    out.append(f"부록 항목 이름 «{cap}» {ln(cap)}자")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", help="실행 폴더(ledger.json · 경로 응답 · stages.json …)")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--category", default="", help="산출 파일 접미사(없으면 out/journey_edges_<접미사>.csv 에서)")
    ap.add_argument("--queried-at", default="", help="조회일(없으면 원장 첫 호출 날짜)")
    ap.add_argument("--review", default="", help="독립 검토 판정 JSON")
    a = ap.parse_args()
    r = build(pathlib.Path(a.run).expanduser().resolve(), a)
    bad = copy_problems(r)
    if bad:
        print("문안 기준 위반 — 쓰지 않는다:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 1
    pathlib.Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {a.out} · 사실 {len(r['facts'])} · 호출 {len(r['provenance']['calls'])} · 핵심 판단 «{r['thesis']['text']}»")
    return 0


if __name__ == "__main__":
    sys.exit(main())
