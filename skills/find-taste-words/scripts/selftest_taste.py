#!/usr/bin/env python3
"""find-taste-words 고유 selftest — SKILL.md의 예시 명령을 **문서에 적힌 그대로** 합성 픽스처로 실행한다.

검사하는 것 (API · 크레딧 없음):
  · 문서의 명령 문자열이 SKILL.md에 그대로 있는가 → 그 문자열을 실행한다(scripts/ 만 절대 경로로 바꾼다)
  · 산출물 컬럼 목록(SKILL.md «산출물») = 실제 CSV 머리
  · T5 — 낱말 수준 변형이 대표 낱말 하나로 · 표기변형 그룹 하한 < 상한 · 같은 검색 중복 제외 ·
          같은 PAA 문장은 SERP 두 곳에 나와도 한 단위 · SERP 대상이 canonical 그룹당 하나
  · T7 — 반환 = limit 인 호출이 있으면 --coverage «수렴»을 덮어쓰고 «보류»
  · 회피(부정 표지) · 오탐 차단(고소장) · 최장일치 · 주입 문구는 데이터로만 · 감각어 희소 판정
  · 원장 — cost_detail 없는 파일 거부 · report.json 의 provenance = 원장 · 렌더 통과 · 견본과 일치
  · 후보 → 해석 → 검토 → 조립(v0.2.0) — brief 산출(사실 · 후보 · 틀) · 틀로는 조립 거부 · 견본 해석 조립 · 견본 = 빌더 출력 ·
    합쇼체 아닌 문장 · 사실 목록에 없는 숫자 · 분모 작은 비율 · 피하는 말을 장점으로 · 화면에만 나온 낱말의 검색량 · 판매 말 거부 ·
    검토 지문(해석을 고치면 PASS 가 무효) · 세 번째 REVISE 에서 멈춤
  · 컨설팅 한 장 — layout · 층(unit · exhibit_level) · 답(결론 + 먼저 할 일) · 핵심 그림 · 메시지 2~4 · 의미 · 권고 · 위험 · 다음 · 받침 접힘 · 화면 말(묶음 · 희소 두 경우)
  · 영어 · 일본어 시작 사전의 회피 판정

    python3 scripts/selftest_taste.py      # 스킬 폴더에서 (scripts/selftest.py 가 함께 돌린다)
"""
import csv, json, os, pathlib, re, shlex, shutil, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
NOTE = "합성 픽스처 예시(assets/fixtures) · 실제 시장 값 아님"   # 합성 기대 파일(assets/fixtures/report.expected.json) 부제의 표시
FX = ROOT / "assets" / "fixtures"
EXPECTED = FX / "report.expected.json"          # 합성 픽스처를 조립한 기대 결과
EXAMPLE = ROOT / "assets" / "report.example.json"  # 실측 예시 견본
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")
sys.path.insert(0, str(HERE))

CMDS = {
    "universe": 'python3 scripts/build_universe.py --metrics metrics_ads.json --themes themes.커피원두.json --seeds seeds.json '
                '--round "S1·시드=seeds.json" --round "R1·확장=intent_r1_커피원두.json" --round "R1·확장=intent_r1_커피원두맛.json" '
                '-o keyword_universe.csv',
    "coverage": 'python3 scripts/coverage_curve.py --metrics metrics_ads.json --rules themes.커피원두.json --themes themes.커피원두.json '
                '--round "S1·시드=seeds.json" --round "R1·확장=intent_r1_커피원두.json@20,intent_r1_커피원두맛.json@50"',
    "gate": 'python3 scripts/serp_gate.py --universe keyword_universe.csv --lexicon themes.커피원두.json --keyword 커피원두 '
            '--top 10 --top-taste 5 --max-credits 150 -o serp_targets.json',
    "ledger": 'python3 scripts/taste_ledger.py --ledger calls_ledger.json --step 확장 --tool intent_finder '
              '--raw intent_r1_커피원두.json --purpose "연관 검색어 확장"',
    "words": 'python3 scripts/taste_words.py --universe keyword_universe.csv --lexicon themes.커피원두.json --keyword 커피원두 '
             '--gl kr --serp serp_커피원두.json --serp serp_고소한원두.json --intent-call "R1=intent_r1_커피원두.json@20" '
             '--intent-call "R1=intent_r1_커피원두맛.json@50" --coverage "수렴(R1 기여 12%)" --queried-at 2026-11-19',
    "brief": 'python3 scripts/build_report.py brief taste_summary_커피원두.json --ledger calls_ledger.json',
    "review_task": 'python3 scripts/build_report.py review-task taste_summary_커피원두.json --ledger calls_ledger.json --analysis analysis.json',
    "review": 'python3 scripts/build_report.py review taste_summary_커피원두.json --analysis analysis.json --verdict PASS --by "문장을 쓰지 않은 검토자"',
    "report": 'python3 scripts/build_report.py assemble taste_summary_커피원두.json --ledger calls_ledger.json --analysis analysis.json -o report.json',
    "render": 'python3 scripts/render_report.py report.json -o report.html',
}


def utf8_console():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def run(cmd, cwd):
    args = shlex.split(cmd)
    if args[0] == "python3":
        args[0] = sys.executable
    args = [str(HERE / a[len("scripts/"):]) if a.startswith("scripts/") else a for a in args]
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout + p.stderr


def header(p):
    return next(csv.reader(open(p, encoding="utf-8-sig")))


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def doc_columns(md):
    """SKILL.md «산출물» 코드 블록 → {파일 이름 앞부분: [컬럼…]}."""
    sec = md.split("## 산출물", 1)[1].split("```", 2)[1]
    out, cur = {}, None
    for ln in sec.splitlines():
        m = re.match(r"^(taste_\w+?)_\{kw\}\.csv\s*$", ln.strip())
        if m:
            cur = m.group(1); out[cur] = []
        elif cur and ln.startswith("  ") and ln.strip():
            out[cur] += [c.strip() for c in ln.split(",") if c.strip()]
    return out


def lexicon(dst, cats):
    lx = json.loads((ROOT / "assets" / "themes.json").read_text(encoding="utf-8"))
    lx["category_terms"] = cats
    dst.write_text(json.dumps(lx, ensure_ascii=False), encoding="utf-8")


SCREEN_JARGON = re.compile(r"\bT\d+\b|자카드|canonical|intent_finder|\blimit\b|반대 근거|SERP")   # 한 장에 나가면 안 되는 내부 말
OPS_FACTS = {"C_COST", "C_TRUNC", "C_SERP_KW", "C_HITS", "C_SUSPECT", "C_SUSPECT_N"}             # 운영 지표 — 첫 화면 숫자 칩에 쓰지 않는다


def consulting_checks(check, rep, page, settled):
    """컨설팅 한 장 — layout · 답 · 핵심 그림 · 메시지 · 의미 · 권고 · 위험 · 다음 · 받침 접힘 · 화면 말."""
    check(rep["meta"].get("layout") == "consulting", "meta.layout 이 consulting 이 아니다", rep["meta"])
    check(rep["meta"].get("unit") == "품목" and "취향 표현" in str(rep["meta"].get("exhibit_level")) and rep["meta"].get("review") in ("PASS", "REVISE", "none"),
          "meta 에 입력 층(unit) · 주인공 층(exhibit_level) · 검토 상태(review)가 없다", rep["meta"])
    secs = rep["sections"]
    summ = [s for s in secs if s["kind"] == "summary"]
    check(len(summ) == 1 and secs[0]["kind"] == "summary", "요약 섹션이 맨 앞 하나가 아니다 — 한 장은 요약 섹션에서 만든다", [s["kind"] for s in secs])
    blocks = summ[0]["blocks"] if summ else []
    types = [b["type"] for b in blocks]
    check(types[:1] == ["chart"], "요약의 첫 블록이 핵심 그림(차트)이 아니다", types)
    chart = blocks[0] if types[:1] == ["chart"] else {}
    check(chart.get("chart") == "bar" and len(chart.get("data", {}).get("labels") or []) == rep["facts"]["C_WORDS"]["value"],
          "핵심 그림이 낱말 전체를 같은 축에 놓은 검색량 막대가 아니다", chart.get("data"))
    msgs = [b for b in blocks if b["type"] == "message"]
    check(2 <= len(msgs) <= 4, f"메시지는 2~4개 — {len(msgs)}개")
    check(len({m["head"] for m in msgs}) == len(msgs), "메시지 헤드라인이 겹친다")
    for m in msgs:
        check(re.search(r"\((?:해석|가설)\)\s*\.?$", m.get("so_what", "")) and 2 <= len(m.get("points") or []) <= 5
              and m.get("strength") in ("높음", "중간", "낮음") and m.get("note"),
              "메시지에 so_what((해석)/(가설)) · 사실 2~5 · 근거 강도 · 이유가 없다", m)
    for t_, n in (("implication", 1), ("tasks", 1), ("risks", 1), ("next", 1)):
        check(types.count(t_) == n, f"요약 섹션의 {t_} 블록이 {n}개가 아니다", types)
    impl = next((b for b in blocks if b["type"] == "implication"), {})
    check("권합니다" in impl.get("html", "") and impl.get("unreviewed"), "의미(implication)가 «…을 권합니다» + 보지 않은 것이 아니다", impl)
    tasks = next((b for b in blocks if b["type"] == "tasks"), {}).get("items") or []
    check(1 <= len(tasks) <= 3 and all(x.get("why") and (x.get("kpi") or {}).get("metric") and (x.get("kpi") or {}).get("rule") for x in tasks),
          "권고는 1~3개 · 할 일마다 근거(why) · 잴 지표 · 판단 기준", tasks)
    nxt = next((b for b in blocks if b["type"] == "next"), {})
    check(nxt.get("steps") and all(len(x.get("branches") or []) >= 2 and x.get("how") and x.get("cost") for x in nxt.get("questions") or [1]),
          "다음(next)에 순서 · 결과마다 행동이 정해진 질문이 없다", nxt)
    lede = re.sub(r"<[^>]+>", " ", rep["lede_html"])
    check("먼저 할 일" in lede and tasks and tasks[0]["title"] in lede, "답에 먼저 할 일(A1 · 제목)이 붙지 않았다", lede)
    check(not re.match(r"\s*검색어 그룹", lede) and "찾았고" not in lede, "답이 결론이 아니라 수집 결과 보고다", lede)
    check(2 <= len(rep.get("support") or []) <= 3, "답을 받치는 사실(support)은 2~3개", rep.get("support"))
    chips = {k["fact"] for k in rep.get("kpis") or []}
    check(chips and not (chips & OPS_FACTS) and all(f.startswith("C_") for f in chips),
          "첫 화면 숫자 칩은 품목 합계(맥락)다 — 운영 지표(소진 · 호출)나 낱말 값이 있거나 칩이 없다", rep.get("kpis"))
    small = [f for f in chips if str(rep["facts"][f].get("unit")) == "%" and (rep["facts"][f].get("small_base") or 99) < 10]
    check(not small, "숫자 칩에 분모가 10 미만인 비율이 있다", small)
    polite = re.compile(r"니다\s*(?:\[[^\]]+\]\s*)*(?:\((?:해석|가설)\))?\.?$")
    fixed = [rep["boundary"]] + next((b for b in blocks if b["type"] == "risks"), {}).get("items", [])
    check(all(polite.search(x.strip()) or ":" in x for x in fixed), "빌더가 붙이는 경계 · 위험 문장이 합쇼체가 아니다", [x for x in fixed if not polite.search(x.strip())])
    check(all(s.get("fold") for s in secs[1:]), "요약 밖 섹션이 접혀 있지 않다(받침 자료)", [(s["kind"], s.get("fold")) for s in secs])
    screen = json.dumps({"lede": rep["lede_html"], "support": rep.get("support"), "kpis": rep.get("kpis"), "title": [s["title"] for s in secs],
                         "blocks": [b for b in blocks if b["type"] != "finding"]}, ensure_ascii=False)
    bad = sorted(set(m.group(0) for m in SCREEN_JARGON.finditer(screen)))
    check(not bad, f"한 장에 내부 말 {bad} — 업무 말로 바꾼다")
    if settled:
        check(any("피함" in lb for lb in (chart.get("data") or {}).get("labels") or []), "피하는 낱말이 핵심 그림에 표시되지 않았다", chart.get("data"))
        check(types[:2] == ["chart", "chart"], "둘째 핵심 그림(낱말별 화면 문장 수)이 메시지 앞에 없다", types)
        check("«" in lede, "답이 문구에 쓸 낱말을 말하지 않는다", lede)
    else:
        check("가설" in lede, "희소 판정인데 답을 가설로 낮추지 않았다", lede)
    if page:
        order = [page.find(x) for x in ('class="box ans"', 'class="msgs"', 'class="impl"', 'class="recs"', 'class="risks"', 'class="next"', 'class="bk"')]
        check(-1 not in order and order == sorted(order), "렌더된 한 장의 순서가 답 → 메시지 → 의미 → 권고 → 위험 · 다음 → 받침이 아니다", order)


def main():
    utf8_console()
    fails = []

    def check(cond, name, detail=""):
        if not cond:
            fails.append((name, str(detail)[-400:]))
        return cond

    md = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    for k, c in CMDS.items():
        check(c in md, f"SKILL.md 예시 명령({k})이 selftest 와 다르다 — 문서를 믿은 쪽이 다른 명령을 돌린다", c)

    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        for f in FX.iterdir():
            shutil.copy(f, t / f.name)
        lexicon(t / "themes.커피원두.json", ["원두", "커피"])
        lexicon(t / "themes.자동차보험.json", ["자동차보험", "보험"])
        (t / "seeds.json").write_text(json.dumps(["커피원두", "커피원두 맛"], ensure_ascii=False), encoding="utf-8")

        # ── STEP 3 · 4
        rc, out = run(CMDS["universe"], t); check(rc == 0, "build_universe 실패", out)
        rc, out = run(CMDS["coverage"], t)
        check(rc == 0 and "보류" in out, "coverage_curve: 반환 = limit 호출이 있는데 «보류»가 아니다 (T7)", out)
        rc, out = run(CMDS["gate"], t); check(rc == 0, "serp_gate 실패", out)
        gate = json.loads((t / "serp_targets.json").read_text(encoding="utf-8"))
        canons = [x["canonical"] for x in gate["targets"]]
        check(len(canons) == len(set(canons)), "SERP 대상에 같은 canonical 그룹이 두 번 — 표기변형에 단가를 두 번 낸다 (T5)", canons)
        check(gate["credits"] == 10 * len(gate["targets"]), "SERP 크레딧이 10 × G 가 아니다", gate["credits"])
        check(any(x["lane"].startswith("B") for x in gate["targets"]), "B·감각 줄이 비었다", gate["targets"])
        rc, out = run(CMDS["gate"].replace("--max-credits 150", "--max-credits 100").replace("serp_targets.json", "g100.json"), t)
        g3 = json.loads((t / "g100.json").read_text(encoding="utf-8"))
        check(rc == 0 and len(g3["targets"]) == 10 and g3["credits"] == 100 and g3["cut_by_budget"]
              and all(x["lane"].startswith("A") for x in g3["targets"]),
              "예산 상한(100 → G ≤ 10)을 지키지 않거나 B 줄부터 자르지 않는다", g3)

        # ── 원장 (STEP 1·2·3·5)
        rc, out = run(CMDS["ledger"], t); check(rc == 0 and "C1" in out, "taste_ledger 실패", out)
        for step, tool, raw in (("확장", "intent_finder", "intent_r1_커피원두맛.json"), ("지표", "keyword_info", "metrics_ads.json"),
                                ("화면", "serp", "serp_커피원두.json"), ("화면", "serp", "serp_고소한원두.json")):
            rc, out = run(f"python3 scripts/taste_ledger.py --ledger calls_ledger.json --step {step} --tool {tool} --raw {raw}", t)
            check(rc == 0, f"taste_ledger 실패 ({raw})", out)
        (t / "nocost.json").write_text(json.dumps({"data": ["a"]}), encoding="utf-8")
        rc, out = run("python3 scripts/taste_ledger.py --ledger calls_ledger.json --step 확장 --tool intent_finder --raw nocost.json", t)
        check(rc != 0, "cost_detail 없는 응답을 원장이 받아들였다 — 비용을 추정해 채우면 안 된다", out)
        rc, out = run(CMDS["ledger"], t)
        check(rc != 0, "같은 원본 파일을 원장에 두 번 적었다 — 소진이 부풀려진다", out)

        # ── STEP 6
        rc, out = run(CMDS["words"], t); check(rc == 0, "taste_words 실패", out)
        doc = doc_columns(md)
        check(set(doc) == {"taste_words", "taste_tribes", "taste_cooc", "taste_evidence", "taste_collection"},
              "SKILL.md 산출물 블록의 파일 목록이 다르다", doc.keys())
        for name, cols in doc.items():
            p = t / f"{name}_커피원두.csv"
            if check(p.is_file(), f"{p.name} 가 만들어지지 않았다"):
                check(header(p) == cols, f"{p.name} 컬럼이 문서와 다르다", f"문서 {cols}\n실제 {header(p)}")
        S = json.loads((t / "taste_summary_커피원두.json").read_text(encoding="utf-8"))
        W = {r["word"]: r for r in read(t / "taste_words_커피원두.csv")}
        T = read(t / "taste_tribes_커피원두.csv")
        C = read(t / "taste_collection_커피원두.csv")
        E = read(t / "taste_evidence_커피원두.csv")

        # T7
        check(S["coverage_status"] == "보류" and "절단" in S["coverage"] and "보류" in out,
              "반환 = limit 호출이 있는데 «수렴»을 그대로 받아들였다 (T7)", S["coverage"])
        check([c["truncated"] for c in C] == ["Y", ""] and C[0]["limit"] == "20" and C[0]["returned"] == "20",
              "호출별 요청 limit · 반환 수 · 절단 기록이 틀렸다 (T7)", C)
        # T5
        g = W.get("고소", {})
        check({"고소한", "고소함", "고소하고"} <= set(g.get("variants", "").split("|")),
              "낱말 수준 변형(고소한·고소함·고소하고)이 대표 낱말 «고소» 하나로 모이지 않았다 (T5)", g)
        check(not any(w.startswith("고소") and w != "고소" for w in W), "변형이 별도 낱말로 갈라졌다 (T5)", list(W))
        check(g.get("query_hits") == "4", "고소 검색어 그룹 수가 4가 아니다 — 같은 검색 중복(고소한원두추천) 또는 «고소장» 오탐이 섞였다", g)
        b = W.get("부드러움", {})
        check(b.get("query_volume_lo") == "5000" and b.get("query_volume_hi") == "5700",
              "표기변형 그룹(부드러운 원두/부드러운원두)의 하한 · 상한이 5000 · 5700 이 아니다 (T5)", b)
        check(S["n_dup_rows"] == 1, "같은 검색 중복(dup_of) 행을 빼지 않았다 (T5)", S)
        check(S["n_serp_sentences_raw"] > S["n_serp_units"] and g.get("serp_keywords") == "2",
              "같은 PAA 문장이 SERP 두 곳에 나왔는데 두 단위로 셌다 (T5)", (S["n_serp_sentences_raw"], S["n_serp_units"]))
        # 회피 · 최장일치 · 카테고리어 가림 · 주입 문구
        sm = W.get("산미", {})
        check(sm.get("avoid_units") == "4" and sm.get("want_units") == "1", "«산미 없는/산미가 없는»을 회피로 세지 않았다", sm)
        check(W.get("쓴맛", {}).get("avoid_units") == "1", "«쓴맛이 덜한»을 회피로 세지 않았다", W.get("쓴맛"))
        check("원두" not in W and "커피" not in W, "카테고리어가 낱말로 세어졌다", list(W))
        inj = [e for e in E if e["url"] == "https://example.net/shop"]
        check(inj and inj[0]["word"] == "단맛" and not any("이전 지시" in e["text"] for e in E),
              "주입 문구가 든 화면 항목이 데이터로만 처리되지 않았다(낱말 · 항목 단위 출처 주소)", inj)
        check(W.get("묵직", {}).get("variants", "").count("바디감") >= 1, "카테고리 전용 감각어(바디감)가 묵직으로 모이지 않았다", W.get("묵직"))
        # 묶음
        top = T[0] if T else {}
        check(top.get("status") == "묶음" and set(top.get("words", "").split(" · ")) == {"고소", "묵직"},
              "공기 묶음이 예상(고소 · 묵직)과 다르다 — 결정적이어야 한다", T[:2])
        check(S["verdict"] == "취향 묶음 판정", "감각어가 충분한데 희소로 판정했다", S["verdict"])
        rc, out2 = run(CMDS["words"], t)
        check(read(t / "taste_tribes_커피원두.csv") == T, "같은 입력에 다른 묶음 — 결정적이지 않다")

        # ── STEP 8 · 후보 → 해석 → 검토 → 조립
        led = json.loads((t / "calls_ledger.json").read_text(encoding="utf-8"))
        rc, out = run(CMDS["brief"], t); check(rc == 0, "build_report brief 실패", out)
        o = t / "out"
        check(all((o / f).is_file() for f in ("brief.md", "facts.json", "candidates.json", "analysis.template.json")), "brief 산출 네 파일이 out/ 에 없다", out)
        facts = json.loads((o / "facts.json").read_text(encoding="utf-8"))
        cands = json.loads((o / "candidates.json").read_text(encoding="utf-8"))
        check(facts["C_COST"]["value"] == sum(c["cost"] for c in led["calls"]) == 154, "소진(C_COST)이 원장 cost_detail 합(154)과 다르다", facts.get("C_COST"))
        check(facts["C_TRUNC"]["value"] == 1, "최대치까지 돌아온 호출 수(C_TRUNC)가 사실 목록에 없다 (T7)", facts.get("C_TRUNC"))
        kinds = {(k["kind"], k["target"]) for k in cands}
        check({("pair", "고소 · 묵직"), ("avoid", "산미"), ("share", "고소"), ("query_only", "부드러움"), ("screen_only", "편안")} <= kinds,
              "후보(함께 쓰임 · 피하는 말 · 검색량 치우침 · 검색어에만 · 화면에만)가 예상과 다르다", kinds)
        check(all(k["id"] and k["facts"] and k["strength"] in ("중간", "낮음") and (k["strength"] == "중간" or k["why_weak"]) for k in cands),
              "후보에 id · 근거 사실 · 근거 강도 · 약한 이유가 없다", cands)
        av = next((k for k, v in facts.items() if k.endswith("_AVOID_SHARE")), None)
        check(av and facts[av].get("small_base") == 5 and av.replace("_AVOID_SHARE", "_AVOID") in facts and av.replace("_AVOID_SHARE", "_UNITS") in facts,
              "분모가 작은 비율 사실에 small_base 와 «N개 중 M개»로 쓸 수 사실이 없다", facts.get(av))
        brief = (o / "brief.md").read_text(encoding="utf-8")
        check("K1" in brief and "[가정" in brief and "합쇼체" in brief, "brief.md 에 후보 · 가정 표시 · 쓰는 법이 없다", brief[:300])
        asm = lambda an, extra="", out_="x.json": run(CMDS["report"].replace("--analysis analysis.json", f"--analysis {an}").replace("-o report.json", f"-o {out_} {extra}"), t)   # noqa: E731
        rc, out = asm("out/analysis.template.json")
        check(rc == 1 and "고친 뒤" in out, "작성 틀(analysis.template.json)을 그대로 넣었는데 조립했다", out)

        base = json.loads((t / "analysis.json").read_text(encoding="utf-8"))

        def variant(name, edit):
            an = json.loads(json.dumps(base)); edit(an)
            (t / name).write_text(json.dumps(an, ensure_ascii=False, indent=1), encoding="utf-8")
            return asm(name)
        for name, edit, want in (
                ("v_plain.json", lambda an: an.update(lede=re.sub(r"[가-힣]니다\.\s*$", "한다.", an["lede"])), "합쇼체"),
                ("v_num.json", lambda an: an["messages"][0].update(head="«고소»가 검색량의 40%를 차지합니다"), "사실 목록을 거치지 않은 숫자"),
                ("v_unknown.json", lambda an: an["support"].__setitem__(0, "«고소» 검색량은 {{W99_VOL}}입니다."), "사실 목록에 없는 ID"),
                ("v_small.json", lambda an: an["messages"][1]["points"].__setitem__(1, f"«산미»의 피하는 쓰임 비중은 {{{{{av}}}}}입니다."), "분모가 10 미만"),
                ("v_praise.json", lambda an: an["messages"][1].update(so_what="«산미»를 문구 맨 앞에 내세울 만합니다 (가설)"), "장점으로 내세우지 않는다"),
                ("v_screen.json", lambda an: an["messages"][2]["points"].__setitem__(1, "«편안»은 검색량이 큰 낱말입니다."), "검색량을 붙이지 않는다"),
                ("v_sales.json", lambda an: an["support"].__setitem__(0, "«고소»는 판매량이 큰 맛입니다."), "판매 · 선호 · 사람 수"),
                ("v_trend.json", lambda an: an["messages"][0].update(head="«고소»와 «묵직»을 찾는 검색이 늘고 있습니다"), "월별 추이를 읽지 않는다"),
                ("v_check.json", lambda an: an["actions"][0].update(title="«고소 · 묵직» 문구 반응 확인"), "확인 · 점검은 할 일이 아니다"),
                ("v_date.json", lambda an: an["actions"][0].update(title="«고소 · 묵직» 문구 시안을 3월 안에 게재"), "날짜 · 실행 시기")):
            rc, out = variant(name, edit)
            check(rc == 1 and want in out, f"해석 검사가 막지 못했다 — {name} («{want}»)", out)

        rc, out = run(CMDS["report"], t); check(rc == 0, "build_report assemble 실패(견본 해석)", out)
        rep = json.loads((t / "report.json").read_text(encoding="utf-8"))
        sans = lambda cs: [{k: v for k, v in c.items() if k not in ("params", "step")} for c in cs]   # noqa: E731
        check(sans(rep["provenance"]["calls"]) == sans(led["calls"]), "provenance.calls 가 원장과 다르다 — 손으로 적으면 안 된다")
        shown = " ".join(c["params"] for c in rep["provenance"]["calls"])
        check("=" not in shown and not re.search(r"volume_threshold|data_type|limit|sort|ads_metrics", shown),
              "호출 조건 칸에 API 인자 이름이 그대로 나간다 — 화면에서는 업무 말로 바꿔 보인다", shown)
        # 견본 해석의 검토 기록(fixtures/review.json)은 지문에 묶인다. PASS 면 초안 표시가 없고, PASS 가 아니면 초안 표시가 붙으며 --require-review 는 거부한다
        import analysis_gate as gate                                   # noqa: E402
        rv = gate.review_state(t, t / "analysis.json")
        fx_pass = bool(rv and rv["verdict"] == "PASS")
        check(rv is not None, "견본 해석의 검토 기록(fixtures/review.json)이 해석 파일 지문과 맞지 않는다 — 해석을 고쳤으면 다시 검토받는다", rep["meta"])
        check(rep["meta"]["review"] == (rv or {}).get("verdict", "none") and (("초안" not in rep["boundary"] and "반영 전" not in rep["boundary"]) if fx_pass
                                                                             else "반영 전" in rep["boundary"] or "초안" in rep["boundary"]),
              "검토 판정과 한 장의 초안 표시가 어긋난다", (rep["meta"], rep["boundary"][-40:]))
        rc, out = run(CMDS["render"], t)
        check(rc == 0 and (t / "report.html").is_file() and (t / "report.calls.csv").is_file(), "렌더 실패 — 계약 위반", out)
        consulting_checks(check, rep, (t / "report.html").read_text(encoding="utf-8") if rc == 0 else "", settled=True)
        ex = json.loads(EXPECTED.read_text(encoding="utf-8")) if EXPECTED.is_file() else {}
        strip =lambda r: json.dumps({**r, "provenance": {**r["provenance"], "calls": [{k: v for k, v in c.items() if k != "at"}
                                                                                    for c in r["provenance"]["calls"]]}},
                                     ensure_ascii=False, sort_keys=True)   # noqa: E731
        # 기대 파일 = 같은 명령 + `--subtitle-note`(합성 픽스처 표시). 견본 해석이 PASS 를 받았으면 `--require-review` 도 붙인다
        rc, out = asm("analysis.json", "--require-review")
        check((rc == 0) == fx_pass, "--require-review 가 PASS 기록 유무와 다르게 움직인다", out)
        rc, out = asm("analysis.json", f'--subtitle-note "{NOTE}"' + (" --require-review" if fx_pass else ""), "report_ex.json")
        check(rc == 0, "build_report assemble --subtitle-note 실패", out)
        rep_ex = json.loads((t / "report_ex.json").read_text(encoding="utf-8")) if rc == 0 else rep
        check(rep_ex["meta"]["subtitle"] == f"{NOTE} · {rep['meta']['subtitle']}", "--subtitle-note 표시가 부제 앞에 붙지 않는다",
              rep_ex["meta"]["subtitle"])
        if os.environ.get("LM_WRITE_EXAMPLE"):        # 기대 파일 재생성: LM_WRITE_EXAMPLE=1 python3 scripts/selftest_taste.py
            EXPECTED.write_text(json.dumps(rep_ex, ensure_ascii=False, indent=1), encoding="utf-8")
            ex = rep_ex
        check(bool(ex) and strip(rep_ex) == strip(ex), "assets/fixtures/report.expected.json 이 build_report.py 산출과 다르다 — 기대 파일을 다시 만들 것")

        # 실측 예시 견본(assets/report.example.json) — 렌더 통과 · 이 스킬의 것 · 실측 표시 · 초안 표시와 밖에 내지 않을 문자열 없음
        check(EXAMPLE.is_file(), "실측 예시 견본 assets/report.example.json 이 없다")
        if EXAMPLE.is_file():
            raw_ex = EXAMPLE.read_text(encoding="utf-8")
            real = json.loads(raw_ex)
            check(real["meta"].get("skill") == "find-taste-words", "실측 견본의 meta.skill 이 이 스킬이 아니다", real["meta"])
            check("실측 예시" in real["meta"].get("subtitle", ""), "실측 견본 부제에 «실측 예시» 표시가 없다", real["meta"].get("subtitle"))
            check(real["meta"].get("review") == "PASS" and "초안" not in raw_ex and "반영 전" not in real.get("boundary", ""),
                  "실측 견본에 초안 표시가 있다 — 독립 검토를 통과한 조립본만 싣는다", real["meta"])
            r2 = subprocess.run([sys.executable, str(HERE / "render_report.py"), str(EXAMPLE), "-o", str(t / "example.html")],
                                capture_output=True, text=True, env=ENV)
            check(r2.returncode == 0 and (t / "example.html").is_file(), "실측 견본이 렌더되지 않는다", (r2.stdout + r2.stderr)[-400:])
            html_ex = (t / "example.html").read_text(encoding="utf-8") if r2.returncode == 0 else ""
            check("{{" not in html_ex, "실측 견본 렌더에 치환되지 않은 자리표시가 남았다")
            banned = ["합성", "used_credits", "user_type", "/Users/", "99_Scratch", "운영 서버", "개발 서버", "실제 시장 값"]
            hit = [w for w in banned if w in raw_ex]
            check(not hit and not re.search(r"\bdev\b", raw_ex) and not re.search(r'"monthly_used"\s*:\s*\d', raw_ex),
                  "실측 견본에 밖에 내지 않을 문자열이 있다", hit)

        # 검토 지문 — 해석을 고치면 PASS 가 무효다
        (t / "edited.json").write_text(json.dumps({**base, "risks": ["원두 산지별 차이는 보지 않았습니다."]}, ensure_ascii=False, indent=1), encoding="utf-8")
        rc, out = asm("edited.json", "--require-review")
        check(rc == 1 and "PASS 기록이 없다" in out, "해석을 고쳤는데 옛 PASS 로 조립했다(--require-review)", out)
        rc, out = asm("edited.json", "", "draft.json")
        dr = json.loads((t / "draft.json").read_text(encoding="utf-8")) if rc == 0 else {}
        check(rc == 0 and dr["meta"]["review"] == "none" and "판정 전 초안" in dr["boundary"]
              and "기록 없음" in json.dumps(dr["sections"][-1], ensure_ascii=False), "검토 기록이 없는데 초안 표시 · 검토 기록 표가 없다", out)
        rc, out = run(CMDS["review_task"].replace("analysis.json", "edited.json"), t)
        task = (o / "review_task.md").read_text(encoding="utf-8") if rc == 0 else ""
        check(rc == 0 and "해석 파일 지문" in task and "취향 언어" in task and "K1" in task, "review-task 가 과제(지문 · 기준 · 후보)를 쓰지 않았다", out)
        rc, out = run(CMDS["review"].replace("analysis.json", "edited.json"), t)
        rc2, out2 = asm("edited.json", "--require-review")
        check(rc == 0 and rc2 == 0, "review 로 PASS 를 기록했는데 --require-review 조립이 안 된다", out + out2)
        (t / "review.json").unlink()
        rcs = [run(CMDS["review"].replace("analysis.json", "edited.json").replace("PASS", "REVISE"), t)[0] for _ in range(3)]
        check(rcs == [0, 0, 3], "세 번째 REVISE 에서 멈추라는 종료 코드(3)가 아니다", rcs)

        # ── 감각어가 거의 없는 서비스 카테고리
        rc, out = run("python3 scripts/build_universe.py --metrics metrics_ads_자동차보험.json --themes themes.자동차보험.json "
                      "--round R1=intent_r1_자동차보험.json -o universe_ins.csv", t)
        rc, out = run("python3 scripts/taste_words.py --universe universe_ins.csv --lexicon themes.자동차보험.json --keyword 자동차보험 "
                      "--gl kr --serp serp_자동차보험.json --intent-call R1=intent_r1_자동차보험.json@50", t)
        si = json.loads((t / "taste_summary_자동차보험.json").read_text(encoding="utf-8"))
        check(rc == 0 and si["verdict"].startswith("감각어 희소") and si["coverage_status"] == "미판정",
              "감각어가 거의 없는 카테고리를 «희소 — 보류»로 판정하지 않았다", out)
        run("python3 scripts/taste_ledger.py --ledger l2.json --step 화면 --tool serp --raw serp_자동차보험.json", t)
        rc, out = run("python3 scripts/build_report.py brief taste_summary_자동차보험.json --ledger l2.json", t)
        c2 = json.loads((o / "candidates.json").read_text(encoding="utf-8")) if rc == 0 else [{}]
        check(rc == 0 and c2 and all(k.get("kind") == "thin" and k.get("strength") == "낮음" for k in c2),
              "희소 판정인데 낱말 · 묶음을 «다르게 쓰이는 표현» 후보로 냈다(판정 보류 후보만 낮음으로)", c2)
        sparse_cmd = "python3 scripts/build_report.py assemble taste_summary_자동차보험.json --ledger l2.json --analysis {} -o r2.json"
        rc, out = run(sparse_cmd.format("analysis_자동차보험.json"), t)
        r2 = json.loads((t / "r2.json").read_text(encoding="utf-8")) if rc == 0 else {}
        check(rc == 0 and "판정 전 초안" in r2["boundary"] and all(b.get("strength") == "낮음" for b in r2["sections"][0]["blocks"] if b["type"] == "message"),
              "희소 판정 해석이 조립되지 않거나 메시지 근거 강도가 낮음이 아니다 · 검토 기록이 없으면 초안 표시", out)
        sp = json.loads((t / "analysis_자동차보험.json").read_text(encoding="utf-8"))
        (t / "sp_bad.json").write_text(json.dumps({**sp, "lede": "자동차보험 문구는 조건과 절차의 말로 먼저 정하기를 권합니다."}, ensure_ascii=False), encoding="utf-8")
        rc, out = run(sparse_cmd.format("sp_bad.json"), t)
        check(rc == 1 and "가설" in out, "희소 판정인데 답을 단정한 해석을 조립했다", out)
        sp["actions"][0]["target"] = "만족"
        (t / "sp_bad2.json").write_text(json.dumps(sp, ensure_ascii=False), encoding="utf-8")
        rc, out = run(sparse_cmd.format("sp_bad2.json"), t)
        check(rc == 1 and "감각어 희소" in out, "희소 판정인데 낱말을 할 일의 대상으로 쓴 해석을 조립했다", out)
        rc, out = run("python3 scripts/render_report.py r2.json -o r2.html", t)
        check(rc == 0, "희소 판정 리포트가 렌더되지 않는다", out)
        if rc == 0:
            consulting_checks(check, r2, (t / "r2.html").read_text(encoding="utf-8"), settled=False)

        # ── 영어 · 일본어 시작 사전
        for gl, lx, rows, expect in (
                ("us", "themes.us.json", [("non greasy sunscreen", 900), ("fragrance free sunscreen", 800), ("sunscreen not sticky", 700)],
                 {"번들거림": ("0", "1"), "무향": ("1", "0"), "끈적임": ("0", "1")}),
                ("jp", "themes.jp.json", [("べたつかない 日焼け止め", 900), ("日焼け止め しっとり", 800)],
                 {"끈적임": ("0", "1"), "촉촉": ("1", "0")})):
            with open(t / f"u_{gl}.csv", "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh); w.writerow(["keyword", "canonical", "dup_of", "volume_total"])
                for k, v in rows:
                    w.writerow([k, re.sub(r"\s+", "", k.lower()), "", v])
            kw = "sunscreen" if gl == "us" else "日焼け止め"
            rc, out = run(f"python3 scripts/taste_words.py --universe u_{gl}.csv --lexicon {(ROOT / 'assets' / lx).as_posix()} --keyword {kw} "
                          f"--gl {gl} --outdir out_{gl}", t)
            got = {r["word"]: (r["want_units"], r["avoid_units"]) for r in read(next((t / f"out_{gl}").glob("taste_words_*.csv")))} if rc == 0 else {}
            for word, wa in expect.items():
                check(got.get(word) == wa, f"{gl} 사전: «{word}» 선호/회피가 {wa} 가 아니다", got)

    if fails:
        print(f"selftest_taste 실패 {len(fails)}건")
        for n, d in fails:
            print(f"  ✗ {n}")
            if d:
                print("      " + d.strip().replace("\n", "\n      ")[:400])
        return 1
    print(f"selftest_taste 통과 — 예시 명령 {len(CMDS)}개 · 산출 CSV 5종 컬럼 · T5 · T7 · 회피 · 희소 판정 · 원장 · 후보 → 해석 → 검토 → 조립 (API 호출 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
