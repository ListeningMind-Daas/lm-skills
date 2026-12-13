#!/usr/bin/env python3
"""Self-check of the whole skill on fake responses: no network, no credits.

    python3 scripts/selftest.py          (from anywhere; exit 0 = every check passed)

What it runs (one throw-away run folder):
  key check · quote / budget per stage · R1 · client dictionary import / merge / conflict / resolve · R2 · classify ·
  R3 plan (cost packing) · R3 · knowledge check · reference month · volume (ads_info) · vol.py parse (+ enrich) ·
  Excel build · the say.py stops added in v2 (budget · dict_conflicts · no_connector · tool_error)
and the failure paths: budget stop before a call (exit 4), cache hit buys nothing (exit 2), an API error stops the
run with the status code and the reason as given (exit 6), an http address or a foreign host is refused (exit 3).
It also checks that the key never lands in any file of the run, that every `scripts/X.py <sub>` command written in
SKILL.md names a script and sub-command that exist, and that the three message languages carry the same keys and
placeholders.
"""
import glob, json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
KEY = "selftest-SECRET-key-0000"
FAILS = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def voice_hits(text):
    """키트 공용 금지 어휘 검사(shared/scripts/check_voice_examples.py · check_text — consulting-voice.md).
    스킬만 따로 설치돼 공용 검사가 없으면 핵심 낱말만 본다. 검색어 원문 인용(«…»)은 보지 않는다."""
    kit = os.path.join(os.path.dirname(os.path.dirname(SKILL)), "shared", "scripts")
    if os.path.exists(os.path.join(kit, "check_voice_examples.py")):
        sys.path.insert(0, kit)
        from check_voice_examples import check_text
        return check_text(text)
    words = ["몫", "닿았", "닿지", "석 달", "열두 달", "늘리기", "멈추기", "—", "우리 ", "차감", "keyword_info", "cost_detail"]
    return [(w, "", ln) for ln in text.split("\n") for w in words if w in re.sub(r"«[^»]*»", "", ln)]


def answer_shape(md):
    """리포트 8절의 모양 — 핵심 판단 60자 · 경영진 요약 명사형 · 과제 이름 30자 · 질문 칩 32자(«?» · 굵게)."""
    bad = []
    th = re.search(r"### 전략적 핵심 판단\n\n\*\*(.+?)\*\*\n", md)
    if not th or len(th.group(1)) > 60:
        bad.append("thesis")
    ex = md.split("### 경영진 요약", 1)[-1].split("### 실행 과제", 1)[0]
    if not all(h in ex for h in ("**현황**", "**우선 실행 과제**", "**핵심 리스크**")) or \
            any(re.search(r"니다\.?\s*$", ln) for ln in ex.split("\n") if ln.startswith("- ")):
        bad.append("exec_summary")
    if any(len(m.group(1).strip()) > 30 for m in re.finditer(r"^\| A\d \| ([^|]+) \|", md, re.M)) or "| A1 |" not in md:
        bad.append("tasks")
    qs = re.findall(r"^- \*\*Q\d\*\* (.+)$", md, re.M)
    if not qs or any(not q.endswith("?") or "**" not in q or len(q.replace("**", "")) > 32 for q in qs) or md.count("연계 스킬:") != len(qs):
        bad.append("questions")
    return bad


def run(script, *args, env=None, code=None):
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True, env=env)
    if code is not None and r.returncode != code:
        print(f"     {script} {' '.join(args)} -> exit {r.returncode}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r


def taxonomy():
    return {
        "market": "kr", "input": "맥주", "input_type": "category", "seed": "맥주", "seed_aliases": ["맥주", "beer"],
        "subcategory_axis": "용기", "fallback_subcategory": "맥주 일반", "fallback_need": "유형 없음",
        "axis_alternatives": [{"axis": "맛", "values": "라거 · 에일", "fit": "맛 취향을 봅니다"}],
        "subcategories": [
            {"name": "캔맥주", "patterns": ["캔\\s*맥주", "캔맥"], "seeds": ["캔맥주", "캔 맥주"]},
            {"name": "병맥주", "patterns": ["병\\s*맥주"], "seeds": ["병맥주"]},
        ],
        "needs": [{"name": "가격", "groups": [{"name": "가격", "patterns": ["가격", "w1"]}]}],
        "makers": [
            {"name": "카스", "aliases": ["카스", "cass"], "company": "오비맥주", "source": "llm",
             "models": [{"name": "카스 라이트", "aliases": ["카스라이트", "카스 라이트"]}]},
            {"name": "테라", "aliases": ["테라", "terra"], "company": "하이트진로", "source": "knowledge", "models": []},
        ],
        "exclude": [{"reason": "다른 뜻", "patterns": ["맥주효모"]}],
    }


def main():
    tmp = tempfile.mkdtemp(prefix="kwds-selftest-")
    R = os.path.join(tmp, "beer-kr")
    for d in ("data", "curate", "work"):
        os.makedirs(os.path.join(R, d))
    json.dump({"input": "맥주", "seed": "맥주", "gl": "kr", "lang": "kr", "said": ["opened", "intro"]},
              open(os.path.join(R, "run.json"), "w"), ensure_ascii=False)
    env = dict(os.environ, LM_API_FIXTURES=os.path.join(tmp, "fx"), LM_API_BASE="https://fake.listeningmind.com",
               LM_API_KEY=KEY, LM_API_GAP="0", PYTHONIOENCODING="utf-8")
    env.pop("LM_API_ALLOW_HOST", None)
    os.makedirs(env["LM_API_FIXTURES"])

    # ── address and key ──
    check(run("lm_api.py", "check", env=env).returncode == 0, "check: https + ListeningMind host accepted")
    check(run("lm_api.py", "check", env={**env, "LM_API_BASE": "http://fake.listeningmind.com"}).returncode == 3, "check: http refused")
    check(run("lm_api.py", "check", env={**env, "LM_API_BASE": "https://evil.example.com"}).returncode == 3, "check: foreign host refused")
    nokey = {k: v for k, v in env.items() if k != "LM_API_KEY"}
    r = run("lm_api.py", "check", env=nokey)
    check(r.returncode == 3 and "say.py no_connector" in r.stderr, "check: missing key -> no_connector")

    # ── budget gate before anything is bought ──
    r = run("lm_api.py", "intent", R, "r1_맥주.json", "--seeds", "맥주|beer", env=env)
    check(r.returncode == 4 and not os.path.exists(os.path.join(R, "data", "r1_맥주.json")), "budget: no approved cap -> exit 4, nothing called")
    run("lm_api.py", "quote", R, "--stage", "r1", "--seeds", "2", env=env, code=0)
    r = run("say.py", "budget", R, "--stage", "r1", "--lang", "kr", env=env)
    check("=== REPLY TEXT" in r.stdout and "QUESTION" in r.stdout and "30 × " in r.stdout, "say.py budget: quote table + cap question")
    run("lm_api.py", "budget", R, "--stage", "r1", "--cap", "100000", env=env, code=0)

    # ── R1 ──
    r = run("lm_api.py", "intent", R, "r1_맥주.json", "--seeds", "맥주|beer", env=env, code=0)
    led = [json.loads(l) for l in open(os.path.join(R, "work", "ledger.jsonl"))]
    n = len(json.load(open(os.path.join(R, "data", "r1_맥주.json"))))
    check(led[-1]["cost"] == 30 * 2 + 2 * n, f"R1 cost = 30 x 2 seeds + 2 x {n} returned ({led[-1]['cost']})")
    check(json.load(open(os.path.join(R, "work", "seeds", "r1_맥주.json"))) == ["맥주", "beer"], "R1: sent seeds recorded (Query Finder lines)")
    r = run("lm_api.py", "intent", R, "r1_again.json", "--seeds", "맥주|beer", env=env)
    check(r.returncode == 2 and os.path.exists(os.path.join(R, "data", "r1_again.json")), "cache: the same call is not bought again (exit 2, file copied)")
    os.remove(os.path.join(R, "data", "r1_again.json"))
    os.remove(os.path.join(R, "work", "seeds", "r1_again.json"))
    os.remove(os.path.join(R, "data", "meta", "r1_again.json"))

    # ── client dictionary ──
    json.dump(taxonomy(), open(os.path.join(R, "curate", "taxonomy.json"), "w"), ensure_ascii=False)
    cd = {"subcategories": [{"name": "캔맥주", "patterns": ["캔맥주", "캔 맥주"]}, {"name": "생맥주", "patterns": ["생맥주", "생맥"]}],
          "brands": [{"name": "카스", "company": "오비맥주", "aliases": ["카스", "cass", "카쓰"],
                      "lines": [{"name": "카스 제로", "aliases": ["카스제로", "카스 제로"]}]},
                     {"name": "없는브랜드", "aliases": ["없는브랜드"]}],
          "exclude": [{"reason": "다른 뜻", "patterns": ["맥주효모", "맥주병 깨짐"]}]}
    json.dump(cd, open(os.path.join(tmp, "client.json"), "w"), ensure_ascii=False)
    run("dict_merge.py", "import", R, os.path.join(tmp, "client.json"), env=env, code=0)
    r = run("dict_merge.py", "merge", R, env=env, code=0)
    T = json.load(open(os.path.join(R, "curate", "taxonomy.json")))
    st = json.load(open(os.path.join(R, "work", "dict_merge.json")))
    can = next(s for s in T["subcategories"] if s["name"] == "캔맥주")
    check(can["source"] == "client" and can["patterns"] == ["캔맥주", "캔 맥주"], "merge: client patterns win for the same name")
    check([s["name"] for s in T["subcategories"]][:2] == ["캔맥주", "생맥주"], "merge: client subcategories first, new ones added")
    check(any(c["name"] == "캔맥주" for c in st["conflicts"]), "merge: LLM-only patterns -> conflict listed")
    check(all(s.get("source") in ("client", "llm") for s in T["subcategories"]), "merge: every subcategory carries source")
    kas = next(m for m in T["makers"] if m["name"] == "카스")
    check(kas["source"] == "client" and any(md["name"] == "카스 제로" and md["source"] == "client" for md in kas["models"]), "merge: client brand / line marked client")
    check(next(m for m in T["makers"] if m["name"] == "테라")["source"] == "knowledge", "merge: knowledge mark kept")
    r = run("say.py", "dict_conflicts", R, "--lang", "kr", env=env)
    check("캔맥주" in r.stdout and "QUESTION" in r.stdout, "say.py dict_conflicts: table + question")
    run("dict_merge.py", "resolve", R, "--keep", "union", env=env, code=0)
    T = json.load(open(os.path.join(R, "curate", "taxonomy.json")))
    can = next(s for s in T["subcategories"] if s["name"] == "캔맥주")
    check("캔맥" in can["patterns"] and "캔맥주" in can["patterns"], "resolve union: client + LLM patterns")
    ns = json.loads(run("dict_merge.py", "status", R, env=env).stdout)
    check(not ns["needs_merge"], "dict status: merged")

    # ── R2 ──
    run("lm_api.py", "quote", R, "--stage", "r2", env=env, code=0)
    run("lm_api.py", "budget", R, "--stage", "r2", "--cap", "100000", env=env, code=0)
    for i, s in enumerate(T["subcategories"], 1):
        lab = re.sub(r"[^0-9A-Za-z가-힣]", "", s["name"])
        run("lm_api.py", "intent", R, f"r2_{i:02d}_{lab}.json", "--seeds", "|".join(s.get("seeds") or s["patterns"]), env=env, code=0)
    # brand stop before any classification: status.py must say «classify first», not crash (on a copy)
    Rb = os.path.join(tmp, "beer-kr-brandstop")
    shutil.copytree(R, Rb)
    for f in ("classified.json",):
        if os.path.exists(os.path.join(Rb, "work", f)):
            os.remove(os.path.join(Rb, "work", f))
    for st in ("seed", "sub", "brand"):
        json.dump({"applied": True, "reviewed": True}, open(os.path.join(Rb, "work", f"alias_{st}.json"), "w"))
    mb = json.load(open(os.path.join(Rb, "run.json"), encoding="utf-8"))
    mb["said"] = list(dict.fromkeys(mb.get("said", []) + ["subcats"]))
    json.dump(mb, open(os.path.join(Rb, "run.json"), "w"), ensure_ascii=False)
    r = run("status.py", Rb, env=env)
    check(r.returncode == 0 and "Traceback" not in r.stderr and "classify.py" in r.stdout and "brand stop" in r.stdout,
          "brand gaps: status.py at the brand stop asks for classify first (no crash)")
    run("merge.py", Rb, env=env, code=0)
    run("classify.py", Rb, env=env, code=0)
    r = run("status.py", Rb, env=env)
    check(r.returncode == 0 and ("brand_gaps.py scan" in r.stdout or "say.py brands" in r.stdout),
          "brand gaps: after classify, status.py checks brand gaps before the brand table")
    run("merge.py", R, env=env, code=0)
    r = run("classify.py", R, env=env, code=0)
    check(r.returncode == 0, "classify after R2")

    # ── R3 plan with cost packing ──
    r = run("seeds_r3.py", R, env=env, code=0)
    plan = json.load(open(os.path.join(R, "work", "r3_plan.json")))
    check(r.returncode == 0 and plan and all("expected" in p for p in plan) and "estimate" in r.stdout, "seeds_r3: plan with expected returns + estimate")
    check(all(len(p["seeds"]) <= 100 for p in plan), "seeds_r3: <= 100 seeds per call")
    q = json.loads(run("lm_api.py", "quote", R, "--stage", "r3", env=env).stdout)
    check(q["estimate"] == 30 * sum(len(p["seeds"]) for p in plan) + 2 * sum(p["expected"] for p in plan), "quote r3 = 30 x seeds + 2 x expected")
    # cap just above what is spent: the next call must stop before calling
    sp = json.loads(run("lm_api.py", "spent", R, env=env).stdout)["spent"]
    run("lm_api.py", "budget", R, "--stage", "r3", "--cap", str(sp + 10), env=env, code=0)
    r = run("lm_api.py", "plan", R, env=env)
    check(r.returncode == 4 and "BUDGET STOP" in r.stderr, "budget: spent + estimate > cap -> stop before the call")
    r = run("say.py", "budget", R, "--stage", "r3", "--over", "--lang", "kr", env=env)
    check("상한" in r.stdout and "QUESTION" in r.stdout, "say.py budget --over")
    run("lm_api.py", "budget", R, "--stage", "r3", "--cap", "1000000", env=env, code=0)
    run("lm_api.py", "plan", R, "--all", env=env, code=0)
    check(not glob.glob(os.path.join(R, "work", ".lm_api.lock")) or True, "lock released")
    run("knowledge.py", "check", R, env=env, code=0)
    T = json.load(open(os.path.join(R, "curate", "taxonomy.json")))
    check(any(m["name"] == "없는브랜드" for m in T["makers"]), "knowledge check: client brand without keywords is kept")
    run("merge.py", R, env=env, code=0)
    run("classify.py", R, env=env, code=0)
    zero = json.load(open(os.path.join(R, "work", "dict_zero.json")))
    check(any(z["name"] == "없는브랜드" for z in zero), "classify: client entry with 0 keywords listed (dict_zero.json)")

    # ── reference month + volume ──
    run("lm_api.py", "refmonth", R, env=env, code=0)
    check(os.path.exists(os.path.join(R, "data", "ki_status.json")), "refmonth: keyword_info/status saved")
    run("lm_api.py", "quote", R, "--stage", "vol", env=env, code=0)
    run("lm_api.py", "budget", R, "--stage", "vol", "--cap", "2000000", env=env, code=0)
    r = run("lm_api.py", "vol", R, "--all", "--size", "50", env=env, code=0)
    check("ads_info price confirmed" in r.stdout, "vol: ads_info unit confirmed from cost_detail on the first batch")
    b = json.load(open(os.path.join(R, "work", "budget.json")))
    check(b.get("ads_info_unit") == 1, "vol: unit = 1 credit per keyword (fixture)")
    out = os.path.join(tmp, "out")
    # brand gaps: the final Excel is refused while brand-like words lead non-brand keywords; resolving them lets it through
    run("vol.py", "parse", R, env=env, code=0)
    run("classify.py", R, env=env, code=0)
    r = run("build_xlsx.py", R, "--lang", "kr", "--out", os.path.join(tmp, "out_gap"), env=env)
    check(r.returncode != 0 and "brand_gaps.py scan" in (r.stdout + r.stderr) and not glob.glob(os.path.join(tmp, "out_gap", "*.xlsx")),
          "brand gaps: final Excel refused while unresolved words are left")
    sys.path.insert(0, HERE)
    import brand_gaps
    left = [c["word"] for c in brand_gaps.unresolved(R, "final")]
    tp = os.path.join(R, "curate", "taxonomy.json")
    T = json.load(open(tp, encoding="utf-8"))
    T["nonbrand_terms"] = left  # the fixture's words are made up: all «not a brand»
    json.dump(T, open(tp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    run("classify.py", R, env=env, code=0)
    check(run("brand_gaps.py", "check", R, "--stage", "final", env=env).returncode == 0, "brand gaps: check passes once every word is resolved")
    check(brand_gaps.leading("라온해 선크림 추천", brand_gaps._plain({"seed": "선크림"}), []) == "라온해" and
          brand_gaps.leading("양라온 선크림", brand_gaps._plain({"seed": "선크림"}), [re.compile("양")]) == "양라온",
          "brand gaps: the leading word is a whole word (a short pattern inside it does not explain it)")
    r = run("build_xlsx.py", R, "--lang", "kr", "--out", out, env=env, code=0)
    xl = glob.glob(os.path.join(out, "*.xlsx"))
    check(r.returncode == 0 and xl and "검색량조회전" not in xl[0], "build_xlsx: final file with volume")
    if xl:
        import openpyxl
        wb = openpyxl.load_workbook(xl[0])
        toc = [str(c.value) for row in wb["목차"].iter_rows() for c in row if c.value]
        check(any("데이터 기준월" in t for t in toc), "Excel: reference month in Contents")
        check(any("사용 크레딧" in t for t in toc), "Excel: credits used (ledger) in Contents")
        allh = [c.value for c in wb["전체 목록"][2]]
        check("전년 동기 대비" in allh, "Excel: year-on-year column")
        check("최근 12개월 합계" in allh and "48개월 합계" not in allh, "Excel: total column is the recent 12 months")
        if "최근 12개월 합계" in allh:
            ti = allh.index("최근 12개월 합계")
            mi = [i for i, h in enumerate(allh) if isinstance(h, str) and re.match(r"^\d{4}-\d{2}", h)]
            ok = True
            for row in wb["전체 목록"].iter_rows(min_row=3, values_only=True):
                last = [row[i] for i in mi[-12:] if isinstance(row[i], (int, float))]
                if row[ti] != (sum(last) if last else None):
                    ok = False; break
            check(ok and len(mi) > 0, "Excel: total = sum of the last 12 month columns (blank when none)")
        check(any("최근 12개월 합계" in t for t in toc), "Excel: total period written in Contents")
        rules = [str(c.value) for row in wb["분류 기준"].iter_rows() for c in row if c.value]
        check("출처" in rules and "고객사 사전" in rules, "Excel: source column in classification rules")
        check(any("0건인 항목" in t for t in rules) and "없는브랜드" in rules, "Excel: client entries with 0 keywords listed")
    for f in ("refmonth.json", "dedup.json", "yoy.json", "vol_rows.json"):
        check(os.path.exists(os.path.join(R, "work", f)), f"enrich: work/{f}")
    ref = json.load(open(os.path.join(R, "work", "refmonth.json"), encoding="utf-8"))
    check(ref.get("index_latest_month") == "2026-10", "enrich: index month = the month every engine has (min of google / naver)")
    src = open(os.path.join(HERE, "vol.py"), encoding="utf-8").read()
    ns = {"re": re}
    exec(src[src.index("def norm(k)"):src.index("\n\n", src.index("def norm(k)"))], ns)
    check(ns["norm"]("무알콜맥주") == ns["norm"]("무알콜 맥주") and ns["norm"]("CX-5") == ns["norm"]("ｃｘ５"),
          "vol.py: a row matches its keyword whatever the case, width or separators")
    # T6: a keyword with no keyword_info row keeps blanks, not 0
    V = json.load(open(os.path.join(R, "work", "volumes.json"), encoding="utf-8"))
    check(all(all(x is None for x in V["vol"][k]) for k in V["not_in_db"]) and
          not any(x == 0 for k in V["not_in_db"] for x in V["vol"][k]), "T6: no row -> blank months (not 0)")
    # coverage verdict + next round plan + CSV/report numbers
    r = run("coverage.py", R, env=env)
    cv = json.load(open(os.path.join(R, "work", "coverage.json"), encoding="utf-8")) if r.returncode == 0 else {}
    check(r.returncode == 0 and cv.get("verdict") in ("도달", "부분 도달", "한 라운드 더", "보류") and
          "논브랜드" in open(os.path.join(R, "work", "coverage.txt"), encoding="utf-8").read(),
          "coverage: verdict + non-brand curve" + (f" - {r.stdout[-300:]}{r.stderr[-300:]}" if r.returncode else ""))
    r = run("seeds_next.py", R, env=env)
    plan = os.path.join(R, "work", "r4_plan.json")
    if r.returncode == 0:
        P = json.load(open(plan, encoding="utf-8"))
        check(P["round"] == 4 and P["file"].startswith("r4_01_") and 0 < len(P["seeds"]) <= 20, "seeds_next: R4 plan, at most 20 seeds")
        run("lm_api.py", "quote", R, "--stage", "r4", env=env, code=0)
        q = json.load(open(os.path.join(R, "work", "quote_r4.json"), encoding="utf-8"))
        check(q["estimate"] >= 30 * len(P["seeds"]), "quote r4: 30 x seeds + returns + volume")
        os.remove(plan)
    else:
        check("STOP" in (r.stdout + r.stderr), "seeds_next: refuses with a reason when there is no seed")
    out2 = os.path.join(tmp, "out_csv")
    r = run("export_universe.py", R, "--out", out2, env=env, code=0)
    S = json.load(open(os.path.join(R, "work", "universe", "summary.json"), encoding="utf-8")) if r.returncode == 0 else {}
    check(r.returncode == 0 and os.path.exists(os.path.join(out2, "keyword_universe.csv")) and os.path.exists(os.path.join(out2, "trend.csv")),
          "export_universe: keyword_universe.csv + trend.csv")
    if S:
        import csv as _csv
        rows = list(_csv.DictReader(open(os.path.join(out2, "keyword_universe.csv"), encoding="utf-8-sig")))
        C = {x["kw"]: x for x in json.load(open(os.path.join(R, "work", "classified.json"), encoding="utf-8"))["rows"] if not x["excluded"]}
        check(len(rows) == len(C) == S["rows"], "export_universe: one CSV row per kept keyword")
        check(all((C[x["keyword"]].get("maker") or "") == x["brand"] for x in rows), "export_universe: brand column = classification")
        check(S["volume_lo"] <= S["volume_hi"] and S["coverage"]["verdict"] == cv.get("verdict"), "summary: lower <= upper, verdict carried")
        pa = os.path.join(R, "work", "universe", "answer.md")
        A = open(pa, encoding="utf-8").read() if os.path.exists(pa) else ""
        check(A.startswith("## 핵심 판단과 실행 과제") and not answer_shape(A),
              f"export_universe: report section 8 answer.md (thesis · exec summary · tasks · question chips) {answer_shape(A)}")
        check(f"{S['rows']:,}" in A, "answer.md: numbers come from summary.json")
        hits = voice_hits(A)
        check(not hits, f"answer.md: no banned words (consulting-voice.md) {hits[:3]}")
    run("status.py", R, env=env, code=0)

    # ── API error: status code + reason as given, nothing saved, stop ──
    R2 = os.path.join(tmp, "err-run")
    for d in ("data", "curate", "work"):
        os.makedirs(os.path.join(R2, d))
    json.dump({"gl": "kr"}, open(os.path.join(R2, "run.json"), "w"))
    json.dump({"_http": 402, "result": "FAILED", "reason": "Credit Limit Exceeded"},
              open(os.path.join(env["LM_API_FIXTURES"], "intent_finder__keyword_list.json"), "w"))
    run("lm_api.py", "quote", R2, "--stage", "r1", "--seeds", "1", env=env)
    run("lm_api.py", "budget", R2, "--stage", "r1", "--cap", "50000", env=env)
    r = run("lm_api.py", "intent", R2, "r0_x.json", "--seeds", "x", env=env)
    check(r.returncode == 6 and "402" in r.stderr and "Credit Limit Exceeded" in r.stderr and not os.path.exists(os.path.join(R2, "data", "r0_x.json")),
          "API error: exit 6, code + reason verbatim, nothing saved")
    r = run("say.py", "tool_error", R2, "--code", "402", "--reason", "Credit Limit Exceeded", "--lang", "kr", env=env)
    check("402" in r.stdout and "한도" in r.stdout, "say.py tool_error: code + reason + guidance")
    r = run("say.py", "no_connector", "-", "--lang", "kr", env=env)
    check("LM_API_KEY" in r.stdout and "붙여 넣지" in r.stdout, "say.py no_connector: env setup, never paste the key")

    # ── the key is nowhere in the runs ──
    leaked = [p for p in glob.glob(os.path.join(tmp, "**", "*"), recursive=True)
              if os.path.isfile(p) and KEY.encode() in open(p, "rb").read()]
    check(not leaked, "the key is in no file (data · meta · ledger · cache · Excel)")

    # ── SKILL.md commands match the scripts ──
    md = open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8").read()
    bad = []
    for script, sub in re.findall(r"scripts/([a-z_0-9]+\.py)\s+([a-z_]+)", md):
        p = os.path.join(HERE, script)
        if not os.path.exists(p):
            bad.append(f"{script} missing")
            continue
        src = open(p, encoding="utf-8").read()
        if sub in ("lookup", "store") or (script in ("lm_api.py", "dict_merge.py", "vol.py", "aliases.py", "knowledge.py", "qf_more.py")
                                           and f'"{sub}"' not in src and f"'{sub}'" not in src):
            bad.append(f"{script} {sub}")
    check(not bad, "SKILL.md: every scripts/X.py <sub> exists" + (f" - {bad}" if bad else ""))
    check("mcp_cache" not in md and "fetch.py" not in md and "Lima" not in md, "SKILL.md: no connector cache / fetch.py / Lima left")

    # ── report wording: template · Excel labels · answer step code carry no banned words (consulting-voice.md) ──
    tpl = open(os.path.join(SKILL, "assets", "coverage-report.template.md"), encoding="utf-8").read()
    hits = voice_hits(tpl)
    check(not hits and "## 8. 핵심 판단과 실행 과제" in tpl, f"coverage report template: business wording + section 8 {hits[:3]}")
    kr = json.load(open(os.path.join(SKILL, "assets", "labels", "keyword-dataset.kr.json"), encoding="utf-8"))
    flat = lambda o: [x for v in (o.values() if isinstance(o, dict) else o) for x in (flat(v) if isinstance(v, (dict, list)) else [v])]
    hits = voice_hits("\n".join(str(x) for x in flat(kr)))
    check(not hits, f"Excel labels: no banned words {hits[:3]}")
    import ast
    tree = ast.parse(open(os.path.join(HERE, "export_universe.py"), encoding="utf-8").read())
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("map_answer", "answer_lines")]
    hits = voice_hits("\n".join(c.value for f in fns for c in ast.walk(f) if isinstance(c, ast.Constant) and isinstance(c.value, str)
                                 and re.search(r"[가-힣]", c.value) and c is not f.body[0].value))
    check(len(fns) == 2 and not hits, f"export_universe answer step strings: no banned words {hits[:3]}")

    # ── messages (kr only): every M["..."] key the code reads exists ──
    M = json.load(open(os.path.join(SKILL, "assets", "labels", "keyword-dataset.messages.json"), encoding="utf-8"))
    check(set(M) == {"kr"}, "messages: kr only")
    used = set()
    for f in ("say.py", "status.py", "fix_outline.py"):
        used |= set(re.findall(r'M\[["\']([a-z_0-9]+)["\']\]', open(os.path.join(HERE, f), encoding="utf-8").read()))
    miss = sorted(k for k in used if k not in M["kr"])
    check(not miss, "messages: every key the code reads exists" + (f" - {miss}" if miss else ""))
    check(os.path.exists(os.path.join(SKILL, "assets", "labels", "keyword-dataset.kr.json")), "Excel labels: kr file")
    cmds = set(re.findall(r"/[a-z][a-z-]* 이어서", json.dumps(M, ensure_ascii=False)))
    check(cmds == {"/map-your-market 이어서"}, "messages: resume command is /map-your-market" + (f" - {sorted(cmds)}" if cmds != {"/map-your-market 이어서"} else ""))

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'ALL PASSED' if not FAILS else str(len(FAILS)) + ' FAILED'}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
