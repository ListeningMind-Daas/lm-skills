#!/usr/bin/env python3
"""map-entry-situations 고유 검증 — 합성 픽스처(assets/fixtures/)로 STEP 1~8 명령을 그대로 돌려 함정 처리와
문서 컬럼을 검사한다. API 호출 · 크레딧 없음. `python3 scripts/selftest.py`가 끝에 함께 돌린다.

픽스처(선크림 KR, 합성): 절단된 intent_finder 호출 · 뜻 고정 제외어(선크림 노래) · 미반환(아기 외출) ·
요청 안 한 같은 검색 중복(선 크림) · 응답 안 완전 중복 행 · 표기변형(썬크림) · 결측 월(골프 선크림) ·
마지막 달 급락(여름 선크림) · 역위상 계절(여름 CEP vs 겨울 CEP) · 브랜드 지배 CEP(골프) · 게이트 미달 CEP ·
시드 표기 변경 경로(썬크림만 온 응답) · volume_trend 0.9(쓰면 안 되는 값).

    python3 scripts/selftest_cep.py     # 스킬 폴더에서
"""
import csv, json, os, pathlib, re, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
FX = SKILL / "assets" / "fixtures"
THEMES = SKILL / "assets" / "themes.json"
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")


def run(args, cwd):
    p = subprocess.run([sys.executable] + [str(x) for x in args], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout + p.stderr


def header(p):
    return next(csv.reader(open(p, encoding="utf-8-sig")))


def documented():
    """SKILL.md «산출물» 코드 블록의 파일명 → 컬럼 목록."""
    md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    sec = md.split("## 산출물", 1)[1].split("\n## ", 1)[0]
    block = sec.split("```", 2)[1]
    out, cur = {}, None
    for ln in block.splitlines():
        if re.match(r"^\S+\.csv\s*$", ln.strip()) and not ln.startswith(" "):
            cur = ln.strip(); out[cur] = []
        elif cur and ln.startswith("  ") and ln.strip():
            out[cur] += [c.strip() for c in ln.split(",") if c.strip()]
    return out


# ── v0.1.1 회귀 — 앱 캐시 재생 비교에서 나온 P0 두 건. 문자열은 실패 사례 그대로, 볼륨은 지어낸 값이다.
WP_SENSE = {"keyword": "정수기", "gl": "kr", "domain": "물을 정수하는 가전", "anchor_terms": ["정수기"], "seeds": [],
            "exclude": [], "focal_brand": "", "competitors": [], "confirmed_by_user": True}
# v0.1.0 이 공백을 지운 canonical 아무 데서나 건 일치 — (원문, v0.1.0 패턴, 걸린 테마). 이제는 걸리면 안 된다
P0_1_FALSE = [("직수정수기", "수정", "문제:땀·피지·지속"), ("직수 정수기", "수정", "문제:땀·피지·지속"),
              ("얼음정수기미니", "기미", "목표:예방·관리"), ("정수기미세플라스틱", "기미", "목표:예방·관리"),
              ("정수 영어로", "수영", "장소:바다·물놀이"), ("미세플라스틱", "스틱", "비상황:제품 속성"),
              ("미세 플라스틱", "스틱", "비상황:제품 속성"), ("아이스 정수기", "아이", "사람:아기·아이")]
P0_1_TRUE = [("이사 정수기", "계기:이사·입주·결혼"), ("아기 분유 정수기", "사람:아기·아이"), ("사무실 정수기", "장소:실내·사무실")]
# 배포 사전이 다른 낱말 앞머리에서 걸리면 안 되는 말(재발 검사 — 짧은 패턴을 새로 넣을 때 여기에 걸린다)
COLLISION_WORDS = ["아이콘", "아이스", "아이폰", "스키니", "젤리", "플라스틱", "수정과", "봄버", "유아인"]


def lexicon_boundary_tests(check):
    sys.path.insert(0, str(HERE))
    from cep_lib import Lexicon
    from series_dedup import canon
    lex = Lexicon(json.loads(THEMES.read_text(encoding="utf-8")), WP_SENSE)
    for kw, old, theme in P0_1_FALSE:
        check(old in canon(kw), f"픽스처 오류: «{kw}» canonical 에 v0.1.0 오탐 «{old}»가 없다")
        m = lex.match(kw)
        check(theme not in m["facets"], f"P0-1: «{kw}»가 낱말 경계를 넘어 «{theme}»에 걸린다(v0.1.0 «{old}» 오탐 재발)", str(m))
    for kw, theme in P0_1_TRUE:
        m = lex.match(kw)
        check(m["bucket"] == theme and m["kind"] == "상황" and m["scope"] == "어절",
              f"P0-1: 참 사례 «{kw}»가 «{theme}»(어절 일치)로 분류되지 않는다", str(m))
    m = lex.match("아기분유정수기")
    check(m["bucket"] == "사람:아기·아이" and m["scope"] == "어절 일부",
          "P0-1: 붙여 쓴 합성어의 어절 앞부분 일치를 «어절 일부»로 표시하지 않는다", str(m))
    for w in COLLISION_WORDS:
        m = lex.match(w)
        check(not m["facets"], f"배포 사전 충돌: «{w}»가 다른 낱말 앞머리 패턴에 걸린다", str(m))
    lex3 = Lexicon({"themes": [{"name": "사람:아기·아이", "pattern": "아기"}], "brands": []},
                   {**WP_SENSE, "focal_brand": "가나", "brand_lines": {"가나": ["맑은샘"]}})
    check(lex3.brands_in(lex3.canon("맑은샘 정수기")) == ["가나"] and lex3.match("맑은샘 정수기")["kind"] == "브랜드·제품명"
          and lex3.match("아기 맑은샘 정수기")["bucket"] == "사람:아기·아이" and not lex3.brands_in(lex3.canon("직수 정수기")),
          "brand_lines: 제품 라인 이름만 든 검색어가 그 브랜드의 검색으로 세지지 않는다")
    lex2 = Lexicon({"themes": [{"name": "장소:캠핑·야외", "pattern": "간이정수기|휴대용"}]}, WP_SENSE)
    check(lex2.match("간이 정수기")["bucket"] == "장소:캠핑·야외",
          "P0-1: 패턴에 적힌 카테고리어가 마스킹과 같이 바뀌지 않아 «간이정수기» 패턴이 죽는다")


def _months(start, n):
    y, m = int(start[:4]), int(start[5:7])
    out = []
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def rank_window_tests(check):
    """P0-2: 기준월(마지막 달) 한 달 폭증이 순위를 움직이면 안 된다. 순위 창 = 추세 창(마지막 달 제외)."""
    months = _months("2023-11", 36)            # 기준월 2026-10
    flat = lambda v, last=None: [{"month": mo, "gg": 0, "nv": v, "total": (last if (last is not None and mo == months[-1]) else v)}
                                 for mo in months]
    series = {"정수기": flat(80000), "아기 분유 정수기": flat(2000), "사무실 정수기": flat(1800, last=20000),
              "이사 정수기": flat(1500)}
    vols = {"직수정수기": 300000, "직수 정수기": 120000, "얼음정수기미니": 5000, "정수기미세플라스틱": 30000,
            "정수 영어로": 5000, "미세플라스틱": 60000, "미세 플라스틱": 20000, "아이스 정수기": 40000}
    ads = []
    for kw, ser in series.items():
        tot = sum(x["total"] for x in ser[-12:])
        ads.append({"keyword": kw, "ads_metrics": {"volume_total": tot, "volume_trend": 0.9}})
    ads += [{"keyword": k, "ads_metrics": {"volume_total": v, "volume_trend": 0.9}} for k, v in vols.items()]
    kws = [r["keyword"] for r in ads]
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        w = lambda n, o: (t / n).write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
        w("sense.json", WP_SENSE)
        (t / "themes.json").write_text(THEMES.read_text(encoding="utf-8"), encoding="utf-8")
        w("if_정수기.json", {"request_detail": {"keywords": ["정수기"], "limit": 100}, "data": kws})
        w("metrics_ads.json", {"request_detail": {"keywords": kws}, "data": ads})
        w("metrics_all.json", {"request_detail": {"keywords": list(series)},
                               "data": [{"keyword": k, "ads_metrics": {"volume_total": sum(x["total"] for x in v[-12:])},
                                         "monthly_volume": v} for k, v in series.items()]})
        rc, out = run([HERE / "situation_pool.py", "--sense", "sense.json", "--themes", "themes.json",
                       "--intent", "if_정수기.json@100", "-o", "pool.csv", "--keywords-out", "pool_keywords.json",
                       "--calls-out", "pool_calls.csv"], t)
        check(rc == 0, "P0 회귀 픽스처: situation_pool 실패", out)
        rc, out = run([HERE / "cep_map.py", "--pool", "pool.csv", "--metrics", "metrics_ads.json", "--monthly", "metrics_all.json",
                       "--sense", "sense.json", "--themes", "themes.json", "--queried-at", "2026-11-20", "--out-dir", "out"], t)
        check(rc == 0, "P0 회귀 픽스처: cep_map 실패", out)
        if rc != 0:
            return
        doc = json.loads((t / "out" / "cep_map.json").read_text(encoding="utf-8"))
        C = {c["cep"]: c for c in doc["ceps"]}
        K = {r["keyword"]: r for r in csv.DictReader(open(t / "out" / "cep_keywords.csv", encoding="utf-8-sig"))}
        # P0-1 — 지도 수준: 오탐 CEP가 생기지 않고 참 사례는 남는다
        for kw, _, theme in P0_1_FALSE:
            check(K[kw]["cep"] != theme, f"P0-1: «{kw}»가 지도에서 오탐 CEP «{theme}»로 집계됐다",
                  str({k: K[k]["cep"] for k in vols}))
        for theme in ("문제:땀·피지·지속", "목표:예방·관리", "장소:바다·물놀이"):
            check(theme not in C, f"P0-1: 해당 검색어가 없는데 지도에 «{theme}» CEP가 생겼다")
        for kw, theme in P0_1_TRUE:
            check(K[kw]["cep"] == theme and C[theme]["priority_rank"] != "", f"P0-1: 참 사례 «{kw}»가 «{theme}» 순위에 없다")
        check(K["직수정수기"]["kind"] == "미분류" and K["직수 정수기"]["cep"] == K["직수정수기"]["cep"],
              "P0-1: «직수정수기» 그룹이 미분류가 아니거나 같은 canonical 표기가 서로 다른 CEP로 갈렸다")
        check(doc["meta"]["partial_token_share_lo"] is not None and "partial_token_share" in C["사람:아기·아이"],
              "P0-1: 정밀도 신호(partial_token_share)가 지도에 기록되지 않는다")
        # P0-2 — 순위 창
        baby, office, move = C["사람:아기·아이"], C["장소:실내·사무실"], C["계기:이사·입주·결혼"]
        check(doc["meta"]["rank_window"] == "2025-10~2026-09" and baby["rank_window"] == "2025-10~2026-09",
              "P0-2: 순위 창이 추세 창(마지막 달 제외)과 다르다", str(doc["meta"].get("rank_window")))
        check(baby["priority_rank"] == 1 and office["priority_rank"] == 2 and move["priority_rank"] == 3,
              "P0-2: 마지막 달 폭증 검색어(사무실 정수기)가 순위를 끌어올렸다",
              str({c["cep"]: (c["priority_rank"], c["window_nonbrand_lo"]) for c in (baby, office, move)}))
        check(office["window_nonbrand_lo"] == 21600 and office["nonbrand_volume_lo"] == 39800
              and office["priority_rank_incl_last"] == 1 and office["rank_shift_incl_last"] == "1→2"
              and office["window_series_share"] == 1.0,
              "P0-2: 마지막 달 포함 옆 열 · 순위 변동 표시가 틀렸다",
              str({k: office[k] for k in ("window_nonbrand_lo", "nonbrand_volume_lo", "priority_rank_incl_last",
                                          "rank_shift_incl_last", "window_series_share")}))
        check(any("장소:실내·사무실" in x for x in doc["meta"]["rank_shifts_incl_last"]),
              "P0-2: 순위 변동 CEP가 지도 머리에 없다")


def consulting_checks(check, rep, page):
    """STEP 8 리포트가 «컨설팅 한 장»인가 — 답 · 핵심 그림(구매 상황 전체) · 메시지 · 의미 · 권고 · 위험 · 다음 · 화면 말."""
    import html as _h
    sec = rep.get("sections") or [{}]
    blocks = sec[0].get("blocks") or []
    types = [b.get("type") for b in blocks]
    facts = rep.get("facts") or {}
    meta = rep.get("meta", {})
    check(meta.get("layout") == "consulting" and sec[0].get("kind") == "summary" and meta.get("unit") == "품목"
          and meta.get("exhibit_level") == "구매 상황" and meta.get("review") == "PASS",
          "리포트: layout · 입력 층(unit) · 주인공 층(exhibit_level) · 검토(review)가 meta 에 없다", str(meta))
    ex = blocks[0] if blocks else {}
    check(ex.get("chart") == "bar" and ex["data"]["labels"][0].startswith("아기·아이") and len(ex["data"]["labels"]) == 6
          and ex["data"]["values"] == sorted(ex["data"]["values"], reverse=True),
          "핵심 그림 ①: 요약의 첫 블록이 순위 상황 전체의 브랜드 없는 검색량 막대(큰 순)가 아니다", str(ex.get("data"))[:300])
    hm = blocks[1] if len(blocks) > 1 else {}
    check(hm.get("chart") == "heatmap" and "품목" in hm["data"]["rows"][-1] and len(hm["data"]["rows"]) == 7,
          "핵심 그림 ②: 상황 × 달 계절 지수(맨 아래 줄 = 품목 대표 검색어)가 메시지 앞에 없다", str(hm.get("data", {}).get("rows")))
    msgs = [b for b in blocks if b.get("type") == "message"]
    check(types.index("message") > 1, "핵심 그림이 메시지 앞에 있지 않다", str(types))
    check(2 <= len(msgs) <= 4 and all(re.search(r"\((?:해석|가설)\)$", b["so_what"]) and 2 <= len(b["points"]) <= 5 and b.get("strength") in ("중간", "낮음")
                                      and re.search(r"니다$", b["head"]) and "—" not in b["head"] for b in msgs)
          and len({b["head"] for b in msgs}) == len(msgs),
          "메시지: 2~4개 · 사실 2~5 · so-what (해석)/(가설) · 근거 강도 · 합쇼체 헤드 · 줄표 없음", str([b.get("head") for b in msgs]))
    check(any(b["strength"] == "낮음" and "(가설)" in b["so_what"] for b in msgs), "보합 판정 상황에 기댄 메시지가 낮음 · (가설)로 나오지 않는다")
    for t in ("implication", "tasks", "risks", "next"):
        check(types.count(t) == 1, f"한 장: 요약 섹션에 {t} 블록이 하나가 아니다", str(types))
    im = next((b for b in blocks if b.get("type") == "implication"), {})
    check("권합니다" in im.get("html", "") and im.get("unreviewed"), "의미: «…을 권합니다» · 보지 않은 것(unreviewed)이 없다")
    tasks = next((b["items"] for b in blocks if b.get("type") == "tasks"), [])
    titles = [x["title"] for x in tasks]
    check(1 <= len(tasks) <= 3 and len(set(titles)) == len(titles)
          and all(x.get("why") and x.get("kpi", {}).get("metric") and x["kpi"].get("rule") and "{{" in (x["kpi"].get("baseline") or "") for x in tasks)
          and not any(re.search(r"확인|점검|살펴|(?:다|요)\.?$", x) for x in titles),
          "권고: 할 일 1~3 · 근거 · 무엇으로 잴까 · 기준값(사실 ID) · 판단 기준 · 명사형 · 확인이 아님", str(titles))
    check(not any(re.search(r"\d+\s*(?:달|개월|주|일)\s*(?:동안|안에)|20\d\d-\d\d", json.dumps(x, ensure_ascii=False)) for x in tasks),
          "권고: 실행 시기 · 날짜가 있다 — 순서 · 조건으로")
    check(not any(b in k for x in tasks for k in x.get("keywords") or [] for b in ("아넷사", "닥터지")), "권고: 키워드 칩에 경쟁 브랜드 검색어가 실렸다")
    nxt = next((b for b in blocks if b.get("type") == "next"), {})
    check(nxt.get("steps") and nxt.get("questions") and all(len(q.get("branches") or []) >= 2 for q in nxt["questions"]),
          "다음: 할 일 순서 · 결과마다 행동이 갈리는 질문이 없다")
    risks = next((b["items"] for b in blocks if b.get("type") == "risks"), [])
    check(risks and all(re.search(r"니다\.$", x) for x in risks), "위험: 합쇼체 문장이 아니다", str(risks)[:300])
    check("먼저 할 일" in rep.get("lede_html", "") and "아기·아이" in rep["lede_html"] and "초안" not in rep.get("boundary", "")
          and re.search(r"니다\.$", rep.get("boundary", "")), "답: 결론 한 문장 + 먼저 할 일 · 경계 문장(합쇼체 · 통과본에는 초안 표시 없음)이 아니다", rep.get("lede_html"))
    kp = [k["fact"] for k in rep.get("kpis") or []]
    check(len(kp) >= 3 and not any("small_base" in facts[k] for k in kp) and not any(k in str(rep.get("support")) for k in kp),
          "숫자 칩: 품목 맥락 사실이 아니거나 분모 작은 비율이거나 support 가 칩을 되풀이한다", str(kp))
    check(2 <= len(rep.get("support") or []) <= 3, "답을 받치는 사실(support)이 2~3개가 아니다")
    check(all(s.get("fold") for s in sec[1:] if s.get("kind") != "appendix"), "받침 자료 섹션이 접혀 있지 않다")
    app = next((s for s in sec if s.get("kind") == "appendix"), {})
    check(any("독립 검토 기록" in (b.get("caption") or "") for b in app.get("blocks") or [])
          and "[가정]" in json.dumps(app, ensure_ascii=False), "부록: 독립 검토 기록 표 · 후보 기준 [가정] 문단이 없다")
    small = [k for k, f in facts.items() if isinstance(f.get("small_base"), (int, float)) and f["small_base"] < 10]
    check(small and not any("{{" + k + "}}" in json.dumps(rep["sections"], ensure_ascii=False) + rep["lede_html"] for k in small),
          "분모가 작은 비율 사실이 표시되지 않았거나 한 장에 쓰였다", str(small))
    # 화면 말 — 사전 접두사 · 내부 용어 · 조사
    vis = _h.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)))
    front = vis.split("06 · 분석 범위 및 데이터")[0]
    bad = [w for w in ("사람:", "시점:", "장소:", "문제:", "게이트", "multi_cep", "결속", "논브랜드", "가능한 결정", "아이»이", "라운드랩가", "«선크림»가", "미점유")
           if w in vis]
    check(page and not bad and "CEP" not in front.split("지도입니다")[1] if "지도입니다" in front else False,
          "화면 말: 사전 코드 접두사 · 내부 용어 · 조사 오류가 화면에 남았다(CEP 는 경계 문장에서 한 번만 풀어 쓴다)", str(bad))
    order = [page.find(x) for x in ('class="answer"', 'class="chart', 'class="pts"', 'class="impl"', 'class="recs"', 'id="r6"')]
    check(-1 not in order and order == sorted(order), "렌더: 한 장의 순서(답 → 그림 → 메시지 → 의미 → 권고 → 받침)가 아니다", str(order))


def analysis_flow_tests(check, t, S):
    """brief → (해석) → 검토 → assemble — 틀 문장으로는 조립되지 않고, 견본은 빌더 출력과 같아야 한다."""
    B = [S / "build_report.py"]
    base = ["out/cep_map.json", "--ledger", "ledger.jsonl"]
    rc, out = run(B + ["brief"] + base, t)
    o = t / "out"
    check(rc == 0 and all((o / f).is_file() for f in ("brief.md", "facts.json", "candidates.json", "analysis.template.json")), "brief 가 네 파일을 내지 않는다", out)
    if rc != 0:
        return None
    cands = json.loads((o / "candidates.json").read_text(encoding="utf-8"))
    facts = json.loads((o / "facts.json").read_text(encoding="utf-8"))
    kinds = {k["kind"] for k in cands}
    check({"faster", "slower", "peak", "share", "brand"} <= kinds and all(k["strength"] in ("중간", "낮음") and k["facts"] for k in cands)
          and all(k["why_weak"] for k in cands if k["strength"] == "낮음"), "후보: 종류 다섯 가지 · 근거 사실 · 근거 강도 · 낮은 이유가 없다", str(kinds))
    by = {(k["situation"], k["kind"]): k for k in cands}
    check(by.get(("아기·아이", "faster"), {}).get("strength") == "중간" and by.get(("여름", "faster"), {}).get("strength") == "낮음"
          and by.get(("겨울", "peak")) and by.get(("골프·야외운동", "brand"), {}).get("strength") == "중간"
          and by.get(("아기·아이", "brand"), {}).get("strength") == "낮음" and "경로 표본" in by[("아기·아이", "brand")]["why_weak"],
          "후보: 보합 판정 · 경로 표본이 작은 후보가 낮음으로 나오지 않거나 기대한 후보가 없다", str(sorted(by)))
    check(not any(k["situation"] in ("스키·겨울레저", "군대·현장", "여행·휴가") for k in cands), "후보: 순위 기준 미만 상황이 후보에 들었다")
    check(facts["S1_PATH_RATE"].get("small_base") == 1 and facts["S1_PATH_N"]["value"] == 1 and facts["S1_PATH_B"]["value"] == 1
          and facts["S1_YOY"]["value"] == 27.8 and facts["S1_YOY"].get("signed") and facts["C_YOY"]["value"] == 0.0,
          "사실: 분모 작은 비율(small_base)과 «N건 중 M건» 사실 · 부호 있는 증감 사실이 없다", str(facts.get("S1_PATH_RATE")))
    asm = lambda an, *extra: run(B + ["assemble"] + base + ["--analysis", an, "-o", "r.json"] + list(extra), t)
    rc, out = asm("out/analysis.template.json")
    check(rc == 1 and "고친 뒤" in out, "틀(analysis.template.json)로 조립이 거부되지 않는다", out)
    src = (FX / "analysis.json").read_bytes()
    (o / "analysis.json").write_bytes(src)
    (o / "review.json").write_bytes((FX / "review.json").read_bytes())
    note = "합성 픽스처 예시(assets/fixtures) · 실제 시장 값 아님"
    rc, out = run(B + ["assemble"] + base + ["--analysis", "out/analysis.json", "-o", "report.json", "--require-review", "--subtitle-note", note], t)
    check(rc == 0, "견본 해석(assets/fixtures/analysis.json)이 검토 통과본으로 조립되지 않는다", out)
    if rc != 0:
        return None
    rep = json.loads((t / "report.json").read_text(encoding="utf-8"))
    expected = FX / "report.expected.json"
    if os.environ.get("REWRITE_EXPECTED") == "1":
        expected.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    check(rep == json.loads(expected.read_text(encoding="utf-8")),
          "assets/fixtures/report.expected.json 이 빌더 출력과 다르다 — REWRITE_EXPECTED=1 로 다시 만든다")
    an = json.loads(src.decode("utf-8"))

    def variant(name, fn):
        v = json.loads(json.dumps(an, ensure_ascii=False)); fn(v)
        (o / name).write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
        return f"out/{name}"
    rc, out = asm(variant("v_plain.json", lambda v: v.__setitem__("lede", v["lede"].replace("만합니다.", "만하다."))))
    check(rc == 1 and "합쇼체" in out, "합쇼체가 아닌 문장을 거부하지 않는다", out)
    rc, out = asm(variant("v_num.json", lambda v: v["messages"][0].__setitem__("head", "아기·아이는 61,520건으로 가장 큰 상황입니다")))
    check(rc == 1 and "사실 목록을 거치지 않은 숫자" in out, "사실 목록에 없는 숫자를 거부하지 않는다", out)
    rc, out = asm(variant("v_id.json", lambda v: v["support"].__setitem__(0, "아기·아이의 브랜드 없는 검색은 {{S9_NB}}입니다.")))
    check(rc == 1 and "사실 목록에 없는 ID" in out, "사실 목록에 없는 ID 를 거부하지 않는다", out)
    rc, out = asm(variant("v_dir.json", lambda v: v["messages"][0]["points"].__setitem__(0, "작년 같은 열두 달보다 {{S1_YOY}}({{S1_ABS}}) 줄고 있습니다")))
    check(rc == 1 and "방향어" in out, "고유 검사: 방향어와 값의 부호가 다른 문장을 거부하지 않는다", out)
    rc, out = asm(variant("v_small.json", lambda v: v["messages"][0]["points"].__setitem__(2, "경로의 {{S1_PATH_RATE}}에서 자사 브랜드 검색이 함께 나왔습니다")))
    check(rc == 1 and "N건 중 M건" in out, "분모가 작은 비율을 문장에 쓰면 거부하지 않는다", out)
    rc, out = asm(variant("v_share.json", lambda v: v["messages"][2].__setitem__("so_what", "골프·야외운동은 경쟁 브랜드가 점유한 상황입니다 (해석)")))
    check(rc == 1 and "판매 · 인식" in out, "고유 검사: 검색 행동을 점유 · 인식으로 쓴 문장을 거부하지 않는다", out)
    rc, out = asm(variant("v_gated.json", lambda v: v["headings"].__setitem__("summary", "스키·겨울레저는 겨울에 검색이 많습니다")))
    check(rc == 1 and "순위 기준 미만" in out, "고유 검사: 순위 기준 미만 상황을 헤드라인에 쓰면 거부하지 않는다", out)
    edited = variant("v_edit.json", lambda v: v["implication"]["unreviewed"].append("유통 채널"))
    rc, out = asm(edited, "--require-review")
    check(rc == 1 and "PASS 기록이 없다" in out, "검토 지문: 해석을 고쳤는데 앞선 PASS 가 그대로 통한다", out)
    rc, out = asm(edited)
    d = json.loads((t / "r.json").read_text(encoding="utf-8")) if rc == 0 else {}
    check(rc == 0 and "초안" in d.get("boundary", "") and d.get("meta", {}).get("review") == "none",
          "검토 기록이 없는 해석에 초안 표시가 붙지 않는다", out)
    rc, out = run(B + ["review-task"] + base + ["--analysis", edited], t)
    check(rc == 0 and "쓰지 않은 검토자" in (o / "review_task.md").read_text(encoding="utf-8"), "review-task 가 과제 파일을 내지 않는다", out)
    rc, out = run(B + ["review", "out/cep_map.json", "--analysis", edited, "--verdict", "PASS", "--by", "selftest", "--date", "2026-01-01"], t)
    rc2, out2 = asm(edited, "--require-review")
    check(rc == 0 and rc2 == 0, "review 로 기록한 PASS 가 같은 지문의 해석에 통하지 않는다", out + out2)
    return rep


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    fails = []

    def check(cond, what, detail=""):
        if not cond:
            fails.append((what, detail[-300:] if detail else ""))

    S = HERE
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        for f in FX.glob("*.json"):
            (t / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
        (t / "themes.json").write_text(THEMES.read_text(encoding="utf-8"), encoding="utf-8")
        (t / "raw").mkdir()

        # STEP 0 — 사용자 확인 전 뜻 고정 파일은 거부
        s = json.loads((t / "sense.json").read_text(encoding="utf-8")); s["confirmed_by_user"] = False
        (t / "sense_unconfirmed.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
        rc, out = run([S / "situation_pool.py", "--sense", "sense_unconfirmed.json", "--themes", "themes.json",
                       "--intent", "if_선크림.json@12"], t)
        check(rc != 0 and "confirmed_by_user" in out, "STEP 0: 확인 전 sense.json을 거부하지 않는다", out)

        # STEP 1~2 — 원장 · 파일럿 · 예산 게이트
        L = [S / "ledger.py", "add", "--ledger", "ledger.jsonl"]
        for args in (["--tool", "intent_finder", "--step", "확장", "--raw", "if_선크림.json", "--limit", "12"],
                     ["--tool", "intent_finder", "--step", "확장", "--raw", "if_여름선크림.json", "--limit", "50"],
                     ["--tool", "intent_finder", "--step", "확장", "--raw", "if_아기선크림.json", "--limit", "50"],
                     ["--tool", "path_finder", "--step", "경로", "--raw", "path_pilot.json", "--limit", "3"]):
            rc, out = run(L + args + ["--at", "2026-09-28 10:00"], t)
            check(rc == 0, "ledger add 실패", out)
        rc, out = run([S / "path_gate.py", "--budget", "3000", "--ledger", "ledger.jsonl", "--reserve", "200",
                       "--limit", "10", "--pilot", "path_pilot.json", "--json"], t)
        g = json.loads(out) if rc == 0 else {}
        check(g.get("decision") == "call" and g.get("planned_cost") == 50 + 40 * 24 and g.get("spent") == 460,
              "path_gate: 파일럿 r · 원장 소진으로 계획을 세우지 않는다", out)
        rc, out = run([S / "path_gate.py", "--budget", "1200", "--ledger", "ledger.jsonl", "--limit", "10",
                       "--pilot", "path_pilot.json", "--json"], t)
        g = json.loads(out) if rc == 0 else {}
        check(g.get("decision") == "hold" and g.get("max_limit_in_room", -1) >= 0
              and 50 + 40 * -(-g["max_limit_in_room"] * 7 // 3) <= g["room"],
              "path_gate: 예산 초과를 hold로 막고 예산 안 최대 limit을 내지 않는다", out)
        for args in (["--tool", "path_finder", "--step", "경로", "--raw", "path_main.json", "--limit", "10"],
                     ["--tool", "keyword_info", "--step", "볼륨", "--raw", "metrics_ads.json"],
                     ["--tool", "keyword_info", "--step", "시계열", "--raw", "metrics_all.json"]):
            rc, out = run(L + args + ["--at", "2026-09-28 10:00"], t)
            check(rc == 0, "ledger add 실패", out)
        rc, out = run([S / "ledger.py", "total", "--ledger", "ledger.jsonl"], t)
        check("1,301" in out, "ledger total: cost_detail 합이 맞지 않는다", out)

        # STEP 3 — 후보 풀 · 절단(T7) · 경계 밖 · 시드 표기 변경
        pool_cmd = [S / "situation_pool.py", "--sense", "sense.json", "--themes", "themes.json",
                    "--intent", "if_선크림.json@12", "--intent", "if_여름선크림.json@50", "--intent", "if_아기선크림.json@50",
                    "--paths", "path_main.json@10", "-o", "pool.csv", "--keywords-out", "pool_keywords.json",
                    "--calls-out", "pool_calls.csv"]
        rc, out = run(pool_cmd, t)
        check(rc == 0, "situation_pool 비정상 종료", out)
        if rc == 0:
            calls = list(csv.DictReader(open(t / "pool_calls.csv", encoding="utf-8-sig")))
            check(any(c["truncated"] == "Y" and c["seed"] == "선크림" for c in calls) and "보류" in out,
                  "T7: 반환 = limit 호출을 절단으로 기록하지 않는다", out)
            kws = json.loads((t / "pool_keywords.json").read_text(encoding="utf-8"))
            check("선크림 노래" not in kws and "여름 휴가 준비물" in kws,
                  "뜻 고정: exclude 검색어를 요청 목록에서 빼지 않거나 시드 앞 검색을 놓친다", str(kws))
            check(len(kws) == len(json.loads((t / "metrics_ads.json").read_text(encoding="utf-8"))["request_detail"]["keywords"]),
                  "픽스처 불일치: 요청 목록과 metrics_ads 요청 수가 다르다")
        norule = json.loads(THEMES.read_text(encoding="utf-8")); norule["rules"]["변형치환"].pop("썬", None)
        (t / "themes_norule.json").write_text(json.dumps(norule, ensure_ascii=False), encoding="utf-8")
        rc, out = run([S / "situation_pool.py", "--sense", "sense.json", "--themes", "themes_norule.json",
                       "--paths", "path_variant.json@5", "-o", "v.csv", "--keywords-out", "v.json", "--calls-out", "vc.csv"], t)
        check(rc == 3 and "변형치환" in out, "시드 표기 변경(썬크림만 온 경로)에서 멈추지 않는다", out)
        rc, out = run([S / "situation_pool.py", "--sense", "sense.json", "--themes", "themes.json",
                       "--paths", "path_variant.json@5", "-o", "v.csv", "--keywords-out", "v.json", "--calls-out", "vc.csv"], t)
        check(rc == 0, "변형치환 규칙이 있는데도 시드 표기 변경에서 멈춘다", out)

        # STEP 5 — 2단 대상(규칙) · 크레딧 10 × M
        rc, out = run([S / "select_stage2.py", "--pool", "pool.csv", "--metrics", "metrics_ads.json", "--sense", "sense.json",
                       "--themes", "themes.json", "-o", "stage2_keywords.json"], t)
        check(rc == 0, "select_stage2 비정상 종료", out)
        if rc == 0:
            s2 = json.loads((t / "stage2_keywords.json").read_text(encoding="utf-8"))
            fx = json.loads((t / "metrics_all.json").read_text(encoding="utf-8"))["request_detail"]["keywords"]
            check(s2["credit"] == 10 * len(s2["keywords"]) and sorted(s2["keywords"]) == sorted(fx),
                  "2단 대상이 픽스처 metrics_all 요청과 다르거나 크레딧이 10 × M 이 아니다", out)
            check("바다 여행" not in s2["keywords"] and "선크림 추천" not in s2["keywords"] and "선크림" in s2["keywords"],
                  "2단 대상 규칙: 카테고리어 없는 상황·비상황을 사거나 기준선을 빼먹는다", str(s2["keywords"]))

        # STEP 5.5 — 기준월(T1) · 마지막 달(T2)
        rc, out = run([S / "check_refmonth.py", "metrics_all.json", "--queried-at", "2026-09-28"], t)
        check(rc == 0 and "2026-08" in out and "이상 의심: 1행" in out, "check_refmonth: 기준월·마지막 달 급락 미검출", out)

        # STEP 6 — CEP 지도
        map_cmd = [S / "cep_map.py", "--pool", "pool.csv", "--metrics", "metrics_ads.json", "--monthly", "metrics_all.json",
                   "--sense", "sense.json", "--themes", "themes.json", "--paths", "path_main.json@10",
                   "--calls", "pool_calls.csv", "--stage2", "stage2_keywords.json", "--queried-at", "2026-09-28",
                   "--coverage", "보류(R1 절단)", "--out-dir", "out"]
        rc, out = run(map_cmd, t)
        check(rc == 0, "cep_map 비정상 종료", out)
        if rc == 0:
            doc = json.loads((t / "out" / "cep_map.json").read_text(encoding="utf-8"))
            m = doc["meta"]
            C = {c["cep"]: c for c in doc["ceps"]}
            K = {r["keyword"]: r for r in csv.DictReader(open(t / "out" / "cep_keywords.csv", encoding="utf-8-sig"))}
            check(m["data_ref_month"] == "2026-08" and m["lag_months"] == 1, "T1: 기준월·지연을 응답에서 읽지 않는다", str(m)[:200])
            check(m["window_end"] == "2026-07" and m["last_month_suspect"] >= 1, "T2: 마지막 달을 기본 제외하지 않거나 의심 건수 없음")
            check(abs(float(C["시점:여름"]["yoy_12m"]) - 0.10) < 0.005, "T2: 마지막 달 급락이 여름 CEP 추세에 섞였다",
                  str(C["시점:여름"]["yoy_12m"]))
            check(all(str(c["yoy_12m"]) not in ("0.9", "0.9000") for c in doc["ceps"]), "T3: volume_trend(0.9)가 추세로 쓰였다")
            sk = C["장소:스키·겨울레저"]
            check(sk["gated_out"] == "Y" and sk["priority_rank"] == "" and sk["trend_call"] == "판정 보류",
                  "T4: 게이트 미달 CEP가 순위·추세 판정에 들어갔다", str({k: sk[k] for k in ("gated_out", "priority_rank", "trend_call")}))
            check(K["선 크림"]["dup_of"] == "선크림" and m["merged_identical"] == 1,
                  "T5: 같은 검색 중복(dup_of) · 응답 안 완전 중복 행 합침이 안 된다")
            core = C["카테고리 코어"]
            check(core["volume_12m_lo"] == 840000 and core["volume_12m_hi"] == 1140000,
                  "T5: 표기변형 그룹 하한(최댓값)·상한(합) 병기가 틀렸다", f"{core['volume_12m_lo']} {core['volume_12m_hi']}")
            golf = C["장소:골프·야외운동"]
            check(golf["series_excluded_missing"] == 1 and K["골프 선크림"]["series_status"] == "결측 월",
                  "T6: 결측 월 검색어를 시계열 모집단에서 빼지 않는다")
            check(any("intent_finder 선크림" in x for x in m["truncated_calls"]), "T7: 절단 호출이 지도 머리에 없다")
            check(golf["brand_link_call"] == "경쟁 브랜드 우위" and golf["top_competitor"] == "아넷사"
                  and golf["nonbrand_volume_lo"] < golf["volume_12m_lo"], "T8: 브랜드 지배 CEP를 분리하지 못한다")
            rank = {c["cep"]: c["priority_rank"] for c in doc["ceps"] if c["priority_rank"] != ""}
            check(rank.get("사람:아기·아이") == 1 and rank.get("장소:골프·야외운동") == 4,
                  "T8: 우선순위가 논브랜드 하한 순이 아니다", str(rank))
            check(C["사람:아기·아이"]["brand_link_call"] == "기준 브랜드 우위"
                  and C["장소:바다·물놀이"]["brand_link_call"] == "미점유(브랜드 연결 약함)", "브랜드 연결 판정 규칙 불일치")
            win = C["시점:겨울"]
            check({"12", "1"} <= set(str(win["peak_months"]).split("|")) and "7" in str(C["시점:여름"]["peak_months"]).split("|")
                  and win["yoy_3m"] == "", "역위상 계절: 겨울 CEP 성수기·3개월 게이트 처리가 틀렸다",
                  f"{win['peak_months']} {win['yoy_3m']}")
            check("미분류" in C and C["미분류"]["volume_12m_lo"] == 48000 and K["아기 외출"]["returned"] == "N",
                  "미분류 버킷 · 미반환 행이 없다")
            check(C["장소:바다·물놀이"]["situation_only_volume_lo"] == 480000 and C["장소:바다·물놀이"]["path_pre_paths"] == 1,
                  "시드 앞 검색(상황만)이 따로 집계되지 않는다")
            # 문서 컬럼 = 실제 출력
            doc_cols = documented()
            for fn, path in (("pool.csv", t / "pool.csv"), ("pool_calls.csv", t / "pool_calls.csv"),
                             ("cep_keywords.csv", t / "out" / "cep_keywords.csv"), ("cep_map.csv", t / "out" / "cep_map.csv"),
                             ("cep_brand.csv", t / "out" / "cep_brand.csv")):
                check(doc_cols.get(fn) == header(path), f"SKILL.md 산출물 컬럼 ≠ 실제 출력: {fn}",
                      f"문서 {doc_cols.get(fn)} / 실제 {header(path)}")
            rc, out = run(map_cmd[:-2] + ["--include-last-month", "--out-dir", "out_last"], t)
            d2 = json.loads((t / "out_last" / "cep_map.json").read_text(encoding="utf-8")) if rc == 0 else {"meta": {}}
            check(d2["meta"].get("window_end") == "2026-08" and d2["meta"].get("last_month") == "포함",
                  "--include-last-month 가 창을 바꾸지 않는다", out)

            # STEP 8 — brief → 해석 → 검토 → assemble → 공통 렌더러
            rep = analysis_flow_tests(check, t, S)
            if rep:
                check(len(rep["provenance"]["calls"]) == 7 and sum(c["cost"] for c in rep["provenance"]["calls"]) == 1301,
                      "provenance.calls 가 원장과 다르다")
                rc, out = run([S / "render_report.py", "report.json", "-o", "report.html"], t)
                check(rc == 0 and (t / "report.calls.csv").is_file(), "report.json 이 렌더링 계약을 어긴다", out)
                consulting_checks(check, rep, (t / "report.html").read_text(encoding="utf-8") if rc == 0 else "")
                rc, out = run([S / "render_report.py", "report.json", "--check"], t)
                check(rc == 0 and "⚠" not in out and "경고" not in out, "견본 렌더 검사에 경고가 남았다", out)
                bad = dict(rep); bad["lede_html"] = "브랜드 없는 검색량 64,263건"
                (t / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
                rc, out = run([S / "render_report.py", "bad.json", "--check"], t)
                check(rc == 1, "사실 목록을 거치지 않은 숫자를 렌더러가 막지 않는다", out)
        rc, out = run([S / "render_report.py", SKILL / "assets" / "report.example.json", "-o", "ex.html"], t)
        check(rc == 0, "assets/report.example.json 이 렌더되지 않는다", out)
        ex_txt = (SKILL / "assets" / "report.example.json").read_text(encoding="utf-8")
        ex = json.loads(ex_txt)
        ex_html = (t / "ex.html").read_text(encoding="utf-8") if rc == 0 else ""
        check(ex["meta"].get("skill") == "map-entry-situations" and "실측 예시" in ex["meta"].get("subtitle", ""),
              "실측 견본의 meta.skill 또는 부제(«실측 예시»)가 맞지 않는다", str(ex["meta"]))
        check(ex["meta"].get("review") == "PASS" and "초안" not in ex_txt and "판정 전 초안" not in ex_html, "실측 견본에 초안 표시가 남았다")
        banned = ("합성", "used_credits", "monthly_used", "user_type", "/Users/", "99_Scratch", "운영 서버", "개발 서버", "Bearer ", "api_key")
        hit = [b for b in banned if b in ex_txt]
        check(not hit and "{{" not in re.sub(r"<(script|style)[\s\S]*?</\1>", "", ex_html), "실측 견본에 실리면 안 되는 문자열 또는 미치환 자리표시자가 있다", str(hit))

    lexicon_boundary_tests(check)
    rank_window_tests(check)

    if fails:
        print(f"selftest_cep 실패 {len(fails)}건")
        for w, d in fails:
            print(f"  ✗ {w}" + (f"\n      {d.strip()[:300]}" if d else ""))
        return 1
    print("selftest_cep 통과 — STEP 0~8 명령 · 함정 T1~T8 · 문서 컬럼 = 실제 출력 · brief → 해석 → 검토 → assemble (API 호출 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
