#!/usr/bin/env python3
"""이 스킬 고유 회귀 검사 — 합성 픽스처(assets/fixtures) · API 호출 없음.

  G1 수집 — 빈 issue_list 만 있으면 exit 3(90일로 넓혀 재조회) · 이슈를 지어내지 않는다
  G2 수집 — 시드 표기 우선 · 범위 밖 제외 · issue_list 절단(total > 반환 = limit) · intent_finder 절단(반환 = limit) (T7)
            · 크레딧 결정식 50 × 결과 있는 호출 + 2 × 반환 = cost_detail 합 · 빈 결과 호출 0 · 원장 기록
  G3 스크린 — volume_avg × 3 ≥ gate 만 all 대상 · 미반환은 [데이터 공백]으로 남김
  G4 kr 세그먼트 — 기저 폭발(글로우 쿠션 +9900%)은 급등 순위에서 빠짐(T4) · 세그먼트 기저 미달 · 신규(과거 창 결측)
            · 같은 검색의 중복(T5) · demography 미반환은 순위에서 빼고 [데이터 공백] · 비교 창 결측 월은 계산 불가(T6)
            · 마지막 달 급락은 «잠정»(T2) · 작은 볼륨 과대 지수는 순위에서 빠짐(T4) · 작은 대상은 헤드라인에서 빠짐
  G5 jp — demography 사양상 없음 → 세그먼트 미적용 · 과대 지수 없음 · 그 사실을 notes 에 적음
  G6 demography 파서 — 퍼센트 · 비율(0~1) · 중첩형 · 알 수 없는 모양은 «형식 확인 필요»
  G7 리포트(v0.2.0 — 후보 → 해석 → 검토 → 조립) · kr · jp · assets/report.example.json(실측 예시) 렌더 통과 · assets/fixtures/report.expected.json 대조
     · brief 가 사실 · 후보 · 작성 틀을 낸다 · 후보 종류(빠르게 는다 · 반대 · 비중 변화 · 고객층 비중 · 새로 나타남)와 근거 강도
     · 작성 틀로는 조립 거부 · 견본 해석 조립 · 견본 = 빌더 출력 · 합쇼체 아닌 문장 · 사실 목록에 없는 숫자와 ID · 층 낱말 · 순위에서 뺀 후보를 주어로 ·
       검색을 판매로 · 방향어와 부호 거부 · 검토 지문(해석을 고치면 PASS 무효 · 세 번째 REVISE 에서 멈춤)
     · 컨설팅 한 장 — layout consulting · unit 품목 · exhibit_level 세그먼트 후보 · 답에 «먼저 할 일» · 핵심 그림(세그먼트 후보 전체 막대 · 점그림 크기 범례)
       · 메시지 2~4 · 의미 · 할 일 · 위험 · 다음 질문 각 하나 · 나머지 섹션은 접힘 · 첫 화면에 내부 말과 실행 시기가 없다
  G8 SKILL.md 산출물 컬럼 목록 = 실제 출력
  G9 범위 점검(v0.1.1 P0) — trend_finder 단독 후보: 시드어 포함 · 연관어 토큰 공유는 «확인», 겹침 없는 인명 이슈는
     «범위 미확인»으로 급등 1위 기준을 넘어도 순위 · 헤드라인(D1 · A1 · 대상 순위)에서 빠지고 표에는 남는다 ·
     --include(collect · segment_risers 둘 다)로 승격하면 순위에 들고 원장 · summary · 리포트에 남는다 · 보류한 이름을 쓴 해석은 조립 거부 ·
     이슈 첫 인덱스가 창 끝보다 뒤면 «창 이후 이슈 — 원인 근거 아님»(P1)

    python3 scripts/selftest_segments.py        # 스킬 폴더에서 실행
"""
import csv, json, os, pathlib, re, shutil, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
FIX = HERE.parent / "assets" / "fixtures"
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")
RULES = '{"썬":"선"}'
NOTE = "합성 픽스처 예시(assets/fixtures) · 실제 시장 값 아님"   # 견본 부제의 합성 표시
sys.path.insert(0, str(HERE))


SCREEN_BANNED = ["과대 지수", "후보 풀", "기저", "게이트", "T4", "yoy_other_mode", "segment_risers.py", "엔티티", "분기", "다음 달"]
EXAMPLE_BANNED = ["합성", "초안", "used_credits", "monthly_used", "user_type", "/Users/", "99_Scratch", "운영 서버", "Bearer "]   # 실측 예시에 실리면 안 되는 문자열


def consulting_faults(rj, html_path):
    """컨설팅 한 장의 칸이 다 있고, 첫 화면에 내부 말 · 실행 시기가 없는가(렌더 계약 §5 · §8-1 · §3-9)."""
    out = []
    if (rj.get("meta") or {}).get("layout") != "consulting":
        out.append("meta.layout 이 consulting 이 아니다")
    if "먼저 할 일" not in rj.get("lede_html", ""):
        out.append("답(lede_html)에 «먼저 할 일»이 없다")
    if not 2 <= len(rj.get("support") or []) <= 3:
        out.append("답을 받치는 사실(support)이 2~3개가 아니다")
    m_ = rj.get("meta") or {}
    if m_.get("unit") != "품목" or m_.get("exhibit_level") != "세그먼트 후보" or m_.get("review") not in ("none", "PASS", "REVISE"):
        out.append(f"meta 의 층(unit · exhibit_level) · 검토 상태가 틀린다: {m_}")
    summ = rj["sections"][0]
    if summ.get("kind") != "summary" or summ.get("fold"):
        out.append("첫 섹션이 펼친 요약이 아니다")
    bl = summ.get("blocks") or []
    bars = [b for b in bl if b.get("chart") == "bar"]
    if not bl or bl[0].get("type") != "chart" or not bars or len((bars[0].get("data") or {}).get("labels") or []) < 2:
        out.append("요약이 그림으로 시작하지 않거나 세그먼트 후보 전체를 같은 축으로 보이는 막대가 없다")
    if any(b.get("chart") == "scatter" for b in bl) and bl[0].get("chart") != "scatter":
        out.append("고객층 비중 배수 그림이 있는데 첫 그림이 아니다")
    if any(b.get("chart") == "scatter" and not (b.get("data") or {}).get("size_label") for b in bl):
        out.append("점그림에 크기 범례가 없다")
    cnt = lambda t_: sum(1 for b in bl if b.get("type") == t_)
    msgs = [b for b in bl if b.get("type") == "message"]
    if not 2 <= len(msgs) <= 4 or len({m["head"] for m in msgs}) != len(msgs):
        out.append(f"메시지가 2~4개가 아니거나 헤드가 겹친다({len(msgs)}개)")
    if any(not re.search(r"\((?:해석|가설)\)\s*$", m.get("so_what", "")) for m in msgs):
        out.append("so-what 이 (해석) · (가설)로 끝나지 않는다")
    for t_ in ("implication", "tasks", "risks", "next"):
        if cnt(t_) != 1:
            out.append(f"요약의 {t_} 블록이 하나가 아니다")
    for b in bl:
        if b.get("type") == "tasks":
            for it in b["items"]:
                if not it.get("why") or not (it.get("kpi") or {}).get("rule"):
                    out.append(f"할 일 {it.get('id')} 에 근거(why) · 판단 기준(kpi.rule)이 없다")
        if b.get("type") == "next":
            if not b.get("questions") or any(not q.get("branches") for q in b["questions"]):
                out.append("다음 질문이 없거나 결과별 행동(branches)이 없다")
    if any(not s_.get("fold") for s_ in rj["sections"][1:] if s_.get("kind") != "appendix"):
        out.append("요약 밖 섹션이 접혀 있지 않다(받침 자료)")
    page = pathlib.Path(html_path).read_text(encoding="utf-8") if pathlib.Path(html_path).is_file() else ""
    first = re.sub(r"<[^>]+>", " ", page.split('class="bk"')[0])
    hit = [w for w in SCREEN_BANNED if w in first]
    if hit:
        out.append(f"첫 화면에 내부 말 · 실행 시기 {hit}")
    return out


def mini_analysis(out_dir, path):
    """brief 산출(후보 · 사실)만으로 만든 시험용 해석 — 검사를 통과하는 가장 작은 모양(견본이 아니다)."""
    K = json.loads((out_dir / "candidates.json").read_text(encoding="utf-8"))
    k1, k2 = K[0], K[min(1, len(K) - 1)]
    line = lambda k: f"{k['segment']} 후보의 값은 {{{{{k['facts'][0]}}}}}입니다."
    an = {"lede": "첫 세그먼트 후보부터 기획에 올리기를 권하는 가설입니다.", "headings": {"summary": "시험용 결론 한 줄입니다"},
          "support": [line(k1), line(k2)],
          "messages": [{"about": [k["id"]], "head": f"{k['segment']} 후보를 {w} 다룹니다", "points": [line(k), "시험용 사실 줄입니다."],
                        "so_what": "기획 후보로 둘 만합니다 (가설)"} for k, w in ((k1, "먼저"), (k2, "다음으로"))],
          "implication": {"html": "첫 후보부터 검토하기를 권합니다.", "unreviewed": ["판매량"]},
          "actions": [{"id": "A1", "title": f"{k1['segment']} 후보에 콘텐츠 배정", "target": k1["segment"], "why": "시험용 근거",
                       "metric": "월 검색량", "expand": "증가 유지", "stop": "증가 중단"}]}
    path.write_text(json.dumps(an, ensure_ascii=False), encoding="utf-8")
    return an


def br_args(summ, led):
    return [summ, "--ledger", led, "--queried-at", "2026-10-15"]


def run(args, cwd):
    p = subprocess.run([sys.executable] + [str(x) for x in args], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout + p.stderr


def read(p):
    with open(p, encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        return rd.fieldnames, list(rd)


def doc_columns(block):
    lines = (HERE.parent / "SKILL.md").read_text(encoding="utf-8").splitlines()
    for i, ln in enumerate(lines):
        if ln.strip() == block:
            cols = []
            for nxt in lines[i + 1:]:
                if not re.match(r"^\s+[a-z_]", nxt):
                    break
                cols += [c.strip() for c in nxt.split(",") if c.strip()]
            return cols
    return None


def g9_fixtures(t):
    """가상 볼륨 · 가상 인명(«한도윤»)으로 만든 합성 응답. 기준월 2026-09 · 창 2026-06~08 vs 2025-06~08."""
    issues = [("가방 스트랩 교체", 60.0, "2026-07-15"), ("레더 토트", 55.0, "2026-07-20"), ("한도윤", 90.0, "2026-09-10")]
    tf = {"result": "OK", "request_at": "2026-10-15T00:00:00Z", "total": 3,
          "request_detail": {"keyword": "가방", "gl": "kr", "period_days": 14, "limit": 10},
          "cost_detail": {"total_cost": 56},
          "data": [{"keyword": k, "issue_score": sc, "index_date": d, "summary": [f"{k} 관련 합성 요약"],
                    "source_links": ["https://example.com/a"]} for k, sc, d in issues]}
    ifd = {"result": "OK", "request_at": "2026-10-15T00:00:00Z", "cost_detail": {"total_cost": 34},
           "request_detail": {"keywords": ["가방"], "gl": "kr", "limit": 20}, "data": ["레더 백팩", "가방 추천"]}
    months = []
    y, m = 2022, 10
    for _ in range(48):
        months.append(f"{y}-{m:02d}"); m += 1
        if m == 13:
            y, m = y + 1, 1

    def row(kw, base, cur, f=50, ma=40):
        demo = {"f_gender_ratio": 100 - f, "m_gender_ratio": f, "a0_ratio": 0, "a13_ratio": 10, "a20_ratio": 15,
                "a25_ratio": 15, "a30_ratio": 10, "a40_ratio": 50 - ma, "a50_ratio": ma}
        mv = [{"month": mo, "total": cur if mo >= "2026-01" else base} for mo in months]
        return {"keyword": kw, "monthly_volume": mv, "demography": demo}
    data = [row("가방", 5000, 5000), row("가방 스트랩 교체", 2000, 4000), row("레더 토트", 3000, 3300),
            row("한도윤", 3000, 30000), row("레더 백팩", 4000, 4100), row("가방 추천", 3500, 3500)]
    kw = {"result": "OK", "request_at": "2026-10-15T00:00:00Z", "cost_detail": {"total_cost": 60},
          "request_detail": {"keywords": [d["keyword"] for d in data], "gl": "kr", "data_type": "all"}, "data": data}
    th = {"themes": [{"name": "소재", "pattern": "레더|가죽"}, {"name": "부품", "pattern": "스트랩"}], "brands": []}
    th2 = {"themes": th["themes"] + [{"name": "협업", "pattern": "한도윤"}], "brands": []}     # 승격한 사람은 사전에도 묶음을 더한다
    for name, o in (("g9_tf.json", tf), ("g9_if.json", ifd), ("g9_kw.json", kw), ("g9_themes.json", th), ("g9_themes2.json", th2)):
        (t / name).write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")


def g9(t, SC, SR, BR, RR, F):
    g9_fixtures(t)
    seg = ["--gl", "kr", "--gender", "m", "--age", "a50", "--category", "g9", "--themes", "g9_themes.json"]
    # ① 기본 — 승격 없음
    rc, out = run([SC, "collect", "--tf", "g9_tf.json", "--intent", "g9_if.json", "-o", "g9_c.json",
                   "--sources-out", "g9_s.csv", "--ledger", "g9_led.json"], t)
    if rc != 0:
        F.append(("G9", f"범위 점검 수집 exit {rc}", out[-300:])); return
    _, srows = read(t / "g9_s.csv")
    sc = {r["keyword"]: r["scope"] for r in srows}
    if not sc.get("가방 스트랩 교체", "").startswith("확인 — 시드"):
        F.append(("G9", "시드어를 품은 이슈 키워드가 범위 확인되지 않았다", sc.get("가방 스트랩 교체")))
    if "연관어 토큰" not in sc.get("레더 토트", ""):
        F.append(("G9", "연관어와 토큰을 공유하는 이슈 키워드가 범위 확인되지 않았다", sc.get("레더 토트")))
    if not sc.get("한도윤", "").startswith("범위 미확인"):
        F.append(("G9", "시드·연관어와 겹침 없는 인명 이슈가 «범위 미확인»이 아니다", sc.get("한도윤")))
    led = json.loads((t / "g9_led.json").read_text(encoding="utf-8"))
    if (led.get("scope") or {}).get("held") != ["한도윤"]:
        F.append(("G9", "원장 scope.held 에 범위 미확인 후보가 남지 않았다", str(led.get("scope"))[:200]))
    if "한도윤" not in json.loads((t / "g9_c.json").read_text(encoding="utf-8")):
        F.append(("G9", "범위 미확인 후보가 keyword_info 후보에서 사라졌다(표에 남아야 한다)", ""))
    run([SC, "ledger", "g9_kw.json", "--ledger", "g9_led.json"], t)
    rc, out = run([SR, "g9_kw.json"] + seg + ["--sources", "g9_s.csv", "-d", "g9o"], t)
    if rc != 0:
        F.append(("G9", f"segment_risers exit {rc}", out[-300:])); return
    _, rows = read(t / "g9o" / "segment_keywords_g9.csv")
    _, erows = read(t / "g9o" / "segment_groups_g9.csv")
    S = json.loads((t / "g9o" / "segment_summary_g9.json").read_text(encoding="utf-8"))
    R = {r["keyword"]: r for r in rows}
    h = R["한도윤"]
    if h["rank_surge"] or h["rank_overindex"] or not h["tabs"].startswith("범위 미확인"):
        F.append(("G9", "범위 미확인 인명 이슈가 순위에 들어갔거나 표에서 보류 표시가 없다", str(h)[:250]))
    if R["가방 스트랩 교체"]["rank_surge"] != "1":
        F.append(("G9", "범위 안 이슈 키워드가 급등 1위가 아니다", R["가방 스트랩 교체"]["rank_surge"]))
    held = {x["keyword"]: x for x in S.get("scope_held", [])}
    if "급등" not in (held.get("한도윤") or {}).get("would_tabs", []):
        F.append(("G9", "summary.scope_held 에 «급등 기준 충족이지만 보류»가 남지 않았다", str(S.get("scope_held"))[:200]))
    if any("한도윤" in e["keywords"] for e in erows) or "범위 미확인 검색어 1개" not in next((e["note"] for e in erows if e["group"] == "일반어"), ""):
        F.append(("G9", "범위 미확인 검색어가 묶음 합계에 들어갔거나 뺀 사실이 묶음 메모에 없다", str(erows)[:300]))
    if not h["issue_timing"].startswith("창 이후") or not R["가방 스트랩 교체"]["issue_timing"].startswith("창 안"):
        F.append(("G9", "창 끝보다 뒤 이슈를 «원인 근거 아님»으로 가르지 않았다(P1)",
                  f"{h['issue_timing']} / {R['가방 스트랩 교체']['issue_timing']}"))
    if R["가방 스트랩 교체"]["over_index"] == "" or S["pool_size"].get("g9") != 5:
        F.append(("G9", "범위 미확인 행이 과대 지수 기준 풀에 들어갔다", f"pool {S['pool_size']}"))
    base = br_args("g9o/segment_summary_g9.json", "g9_led.json")
    rc, out = run([BR, "brief", *base], t)
    if rc != 0:
        F.append(("G9", f"build_report brief exit {rc}", out[-300:])); return
    brief_blob = (t / "g9o" / "candidates.json").read_text(encoding="utf-8") + (t / "g9o" / "facts.json").read_text(encoding="utf-8")
    if "한도윤" in brief_blob:
        F.append(("G9", "범위 미확인 인명이 후보 · 사실 목록에 올랐다(P0 재발)", ""))
    an = mini_analysis(t / "g9o", t / "g9_an.json")
    rc, out = run([BR, "assemble", *base, "--analysis", "g9_an.json", "-o", "g9_r.json"], t)
    if rc != 0:
        F.append(("G9", f"build_report assemble exit {rc}", out[-300:])); return
    rj = json.loads((t / "g9_r.json").read_text(encoding="utf-8"))
    if "한도윤" in json.dumps(rj["sections"][0], ensure_ascii=False) + rj["lede_html"] + json.dumps(rj["facts"], ensure_ascii=False):
        F.append(("G9", "범위 미확인 인명이 한 장(답 · 그림 · 메시지 · 할 일 · 위험)에 올랐다(P0 재발)", rj["lede_html"][:200]))
    if "범위 미확인" not in json.dumps(rj, ensure_ascii=False) or "한도윤" not in json.dumps(rj["sections"][1], ensure_ascii=False):
        F.append(("G9", "리포트에 범위 미확인 보류 표 · 위험 문장이 없다", ""))
    bad = json.loads(json.dumps(an)); bad["messages"][0]["points"][1] = "한도윤 검색도 함께 봅니다."
    (t / "g9_bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    rc, out = run([BR, "assemble", *base, "--analysis", "g9_bad.json", "-o", "g9_bad_r.json"], t)
    if rc != 1 or "범위 미확인으로 보류한 이름" not in out:
        F.append(("G9", "보류한 이름을 쓴 해석을 조립에서 막지 않았다", out[-300:]))
    rc, out = run([RR, "g9_r.json", "-o", "g9_r.html"], t)
    if rc != 0:
        F.append(("G9", "범위 보류 표가 든 리포트가 렌더 계약을 어겼다", out[-300:]))
    # ② collect --include 로 승격 → 순위 1위 · 원장 · 리포트에 기록
    run([SC, "collect", "--tf", "g9_tf.json", "--intent", "g9_if.json", "-o", "g9_c2.json", "--sources-out", "g9_s2.csv",
         "--ledger", "g9_led2.json", "--include", "한도윤"], t)
    _, srows2 = read(t / "g9_s2.csv")
    led2 = json.loads((t / "g9_led2.json").read_text(encoding="utf-8"))
    if not {r["keyword"]: r["scope"] for r in srows2}.get("한도윤", "").startswith("승격")             or (led2.get("scope") or {}).get("promoted") != ["한도윤"] or (led2.get("scope") or {}).get("include") != "한도윤":
        F.append(("G9", "--include 승격이 근거 CSV · 원장에 기록되지 않았다", str(led2.get("scope"))[:200]))
    run([SC, "ledger", "g9_kw.json", "--ledger", "g9_led2.json"], t)
    seg2 = [x if x != "g9_themes.json" else "g9_themes2.json" for x in seg]
    run([SR, "g9_kw.json"] + seg2 + ["--sources", "g9_s2.csv", "-d", "g9p"], t)
    _, prow = read(t / "g9p" / "segment_keywords_g9.csv")
    if {r["keyword"]: r for r in prow}["한도윤"]["rank_surge"] != "1":
        F.append(("G9", "collect --include 로 승격한 후보가 순위에 들지 않았다", ""))
    base2 = br_args("g9p/segment_summary_g9.json", "g9_led2.json")
    rc, out = run([BR, "brief", *base2], t)
    if rc == 0:
        mini_analysis(t / "g9p", t / "g9_an2.json")
        rc, out = run([BR, "assemble", *base2, "--analysis", "g9_an2.json", "-o", "g9_r2.json"], t)
    rj2 = json.loads((t / "g9_r2.json").read_text(encoding="utf-8")) if rc == 0 else {}
    if "승격" not in (rj2.get("scope") or {}).get("excluded", "") or "승격" not in json.dumps((rj2.get("sections") or [{}])[0], ensure_ascii=False):
        F.append(("G9", "승격이 리포트 범위 · 위험 문장에 기록되지 않았다", out[-200:]))
    # ③ segment_risers --include(사후 승격 · 0크레딧) → summary.scope_promoted
    run([SR, "g9_kw.json"] + seg2 + ["--sources", "g9_s.csv", "--include", "한도윤", "-d", "g9q"], t)
    run([SR, "g9_kw.json"] + seg + ["--sources", "g9_s2.csv", "-d", "g9u"], t)       # 승격했지만 사전에 없으면 분류 밖 — 순위에 들지 않는다
    _, urow = read(t / "g9u" / "segment_keywords_g9.csv")
    uh = {r["keyword"]: r for r in urow}["한도윤"]
    if uh["group_kind"] != "분류 밖" or uh["rank_surge"]:
        F.append(("G9", "사전 한정어에 걸리지 않은 검색어(분류 밖)가 검색어 순위에 들었다", str(uh)[:200]))
    Sq = json.loads((t / "g9q" / "segment_summary_g9.json").read_text(encoding="utf-8"))
    if Sq.get("scope_promoted") != ["한도윤"] or not Sq["tabs"]["surge"] or Sq["tabs"]["surge"][0]["keyword"] != "한도윤":
        F.append(("G9", "segment_risers --include 사후 승격이 순위 · summary.scope_promoted 에 반영되지 않았다",
                  str(Sq.get("scope_promoted"))))


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    SC, SR, BR, RR = HERE / "segment_candidates.py", HERE / "segment_risers.py", HERE / "build_report.py", HERE / "render_report.py"
    F = []
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        for p in FIX.glob("*.json"):
            shutil.copy(p, t / p.name)

        # G1
        rc, out = run([SC, "collect", "--tf", "tf_sun_14d.json", "-o", "c0.json", "--sources-out", "s0.csv"], t)
        c0 = json.loads((t / "c0.json").read_text(encoding="utf-8")) if (t / "c0.json").is_file() else None
        if rc != 3 or "범위 안 이슈 0건" not in out:
            F.append(("G1", "빈 issue_list 에 넓힘(exit 3)을 요구하지 않았다", out[-300:]))
        if c0 != ["선크림"]:
            F.append(("G1", "빈 결과인데 시드 말고 후보가 생겼다(이슈를 지어냄)", str(c0)))

        # G2
        rc, out = run([SC, "collect", "--tf", "tf_sun_14d.json", "tf_sun_90d.json", "tf_cushion_14d.json",
                       "--intent", "if_sun.json", "if_cushion.json", "-o", "candidates.json",
                       "--sources-out", "candidate_sources.csv", "--ledger", "ledger.json", "--rules", RULES,
                       "--exclude", "광고 모델", "--scope-terms", "선스틱"], t)
        cands = json.loads((t / "candidates.json").read_text(encoding="utf-8"))
        if rc != 0:
            F.append(("G2", f"수집 exit {rc}", out[-300:]))
        if "선크림" not in cands or "썬크림" in cands:
            F.append(("G2", "시드 표기(선크림)가 후보 이름이 되지 않았다", str(cands[:4])))
        if any("광고 모델" in c for c in cands):
            F.append(("G2", "--exclude 범위 밖 이슈가 후보에 남았다", ""))
        if out.count("절단(T7)") < 2:
            F.append(("G2", "issue_list · intent_finder 절단 경고가 둘 다 나오지 않았다", out[-400:]))
        if "= 114 · cost_detail 합 114" not in out or "결정식과 다르다" in out:
            F.append(("G2", "trend_finder 크레딧 결정식(50 × 2 + 2 × 7 = 114)이 cost_detail 과 대조되지 않았다", out[-300:]))
        led = json.loads((t / "ledger.json").read_text(encoding="utf-8"))
        c1 = led["calls"][0]
        if len(led["calls"]) != 5 or c1["cost"] != 0 or not c1["status"].startswith("빈 결과"):
            F.append(("G2", "원장에 호출 5건 · 빈 결과 호출 0 크레딧이 기록되지 않았다", json.dumps(c1, ensure_ascii=False)[:200]))
        hdr, srows = read(t / "candidate_sources.csv")
        if hdr != doc_columns("candidate_sources.csv"):
            F.append(("G8", "SKILL.md candidate_sources.csv 컬럼 ≠ 실제 출력", f"{hdr} / {doc_columns('candidate_sources.csv')}"))
        if not any(r["excluded"] for r in srows):
            F.append(("G2", "범위 밖 후보가 근거 CSV 에서 사라졌다(남겨야 한다)", ""))

        # G3
        rc, out = run([SC, "screen", "ads_metrics_kr.json", "--candidates", "candidates.json", "--gate", "3000",
                       "-o", "all_candidates.json", "--ledger", "ledger.json", "--rules", RULES], t)
        sent = json.loads((t / "all_candidates.json").read_text(encoding="utf-8"))
        if "선크림 바르는 순서" in sent or "쿠션 퍼프 세척" in sent or "톤업 선크림" not in sent:
            F.append(("G3", "스크린이 volume_avg × 3 ≥ 3000 을 지키지 않았다", str(sent)))
        if "미반환 1 [데이터 공백]" not in out:
            F.append(("G3", "미반환 후보가 [데이터 공백]으로 집계되지 않았다", out[-300:]))
        rc, out = run([SC, "screen", "ads_metrics_kr.json", "--candidates", "candidates.json", "--gate", "3000", "--max-all", "4",
                       "-o", "capped.json", "--rules", RULES, "--themes", "themes.json"], t)
        capped = json.loads((t / "capped.json").read_text(encoding="utf-8")) if rc == 0 else []
        from segment_dict import KIND_SEG, classify, load_themes
        TH = load_themes(t / "themes.json")
        if len(capped) != 4 or not all(classify(k, TH)["kind"] == KIND_SEG for k in capped) or "사전에 걸린 후보" not in out:
            F.append(("G3", "상세 조회 상한 안에 세그먼트 사전에 걸린 후보가 먼저 들지 않았다(검색량 큰 일반어 · 브랜드가 자리를 먹음)", str(capped)))
        rc, out = run([SC, "screen", "ads_metrics_kr.json", "--candidates", "candidates.json", "--gate", "3000", "--max-all", "4",
                       "-o", "capped0.json", "--rules", RULES], t)
        if "세그먼트 사전 없음" not in out:
            F.append(("G3", "사전 없이 상한을 검색량 순으로만 채웠는데 경고가 없다", out[-200:]))
        run([SC, "ledger", "kw_all_kr.json", "--ledger", "ledger.json"], t)

        # G4
        rc, out = run([SR, "kw_all_kr.json", "--themes", "themes.json", "--gl", "kr", "--gender", "f", "--age", "a20s", "--category", "kr",
                       "--sources", "candidate_sources.csv", "--rules", RULES, "--requested", "all_candidates.json", "-d", "out"], t)
        if rc != 0:
            F.append(("G4", f"segment_risers exit {rc}", out[-400:]))
        else:
            hdr, rows = read(t / "out" / "segment_keywords_kr.csv")
            ehdr, erows = read(t / "out" / "segment_groups_kr.csv")
            S = json.loads((t / "out" / "segment_summary_kr.json").read_text(encoding="utf-8"))
            R = {r["keyword"]: r for r in rows}
            E = {(r["item"], r["group"]): r for r in erows}
            if hdr != doc_columns("segment_keywords_{category}.csv"):
                F.append(("G8", "SKILL.md segment_keywords 컬럼 ≠ 실제 출력", f"{hdr}"))
            if ehdr != doc_columns("segment_groups_{category}.csv"):
                F.append(("G8", "SKILL.md segment_groups 컬럼 ≠ 실제 출력", f"{ehdr}"))
            doc_s = doc_columns("segment_summary_{category}.json")
            if doc_s is None or [k for k in doc_s if k not in S] or [k for k in S if k not in doc_s]:
                F.append(("G8", "SKILL.md segment_summary 키 ≠ 실제 출력", f"{list(S)} / {doc_s}"))
            g = R["글로우 쿠션"]
            if g["rank_surge"] or not g["gate_status"].startswith("게이트 미달") or float(g["yoy"]) < 50:
                F.append(("G4", "기저 폭발(전년 창 60 → +9900%)이 급등 순위에 들어갔거나 게이트 사유가 없다(T4)", str(g)[:200]))
            if not any(x["keyword"] == "글로우 쿠션" for x in S["exploded_out"]):
                F.append(("G4", "기저 폭발 행이 summary.exploded_out 에 없다 — 반대 근거로 못 적는다", ""))
            if R["톤업 선크림"]["rank_surge"] != "1":
                F.append(("G4", "세그먼트 절대 증가 1위가 톤업 선크림이 아니다", R["톤업 선크림"]["rank_surge"]))
            if not R["남자 선크림"]["gate_status"].startswith("고객층 기저 미달") or R["남자 선크림"]["rank_surge"]:
                F.append(("G4", "전체로는 크지만 세그먼트 기저가 작은 행이 순위에 남았다", R["남자 선크림"]["gate_status"]))
            n = R["선스틱 신상"]
            if n["is_newcomer"] != "예" or n["rank_newcomer"] != "1" or n["yoy"] or n["first_active_month"] != "2026-01":
                F.append(("G4", "과거 창 결측 → 최근 등장 검색어가 신규로 잡히지 않았다", str(n)[:200]))
            if R["썬크림"]["dup_of"] != "선크림" or R["썬크림"]["tabs"]:
                F.append(("G4", "시계열 동일 행(썬크림)이 같은 검색의 중복으로 빠지지 않았다(T5)", str(R["썬크림"])[:150]))
            m = R["무기자차 선크림"]
            if not m["demography_status"].startswith("미반환") or m["tabs"] or "무기자차 선크림" not in S["no_demography"]:
                F.append(("G4", "kr 인데 demography 없는 행이 [데이터 공백]으로 빠지지 않았다", str(m)[:200]))
            if R["선쿠션"]["gate_status"] != "계산 불가(비교 창 결측 월)" or R["선쿠션"]["yoy"]:
                F.append(("G4", "비교 창 결측 월을 0으로 합산했다(T6)", R["선쿠션"]["gate_status"]))
            if not R["쿨링 선크림"]["provisional"].startswith("잠정"):
                F.append(("G4", "마지막 달 급락으로 급등 판정이 갈리는데 «잠정»이 없다(T2)", str(R["쿨링 선크림"])[:200]))
            run([SR, "kw_all_kr.json", "--themes", "themes.json", "--gl", "kr", "--gender", "f", "--age", "a20s", "--category", "kr",
                 "--rules", RULES, "--min-pool", "4", "-d", "outmp"], t)      # 쿠션 품목에도 평균이 나오게 기준 풀을 낮춰 본다
            Smp = json.loads((t / "outmp" / "segment_summary_kr.json").read_text(encoding="utf-8"))
            _, mrows = read(t / "outmp" / "segment_keywords_kr.csv")
            mk = {r["keyword"]: r for r in mrows}["마스크 쿠션"]
            if mk["rank_overindex"] or not mk["over_index"] or "마스크 쿠션" not in Smp["small_overindex_out"]:
                F.append(("G4", "작은 볼륨의 과대 지수(비중 100%)가 순위에 들어갔다(T4)", mk["over_index"]))
            if S["data_ref_month"] != "2026-09" or R["톤업 선크림"]["window_end"] != "2026-08":
                F.append(("G4", "기준월을 응답에서 읽지 않았거나 마지막 달 제외가 기본이 아니다(T1·T2)", S["data_ref_month"]))
            gw = E.get(("쿠션", "사용감"), {})
            if gw.get("headline_ok") != "아니오" or gw.get("rank_group"):
                F.append(("G4", "고객층 기저가 작은 세그먼트 후보가 순위에 들어갔다(T4)", str(gw)[:200]))
            core = E.get(("선크림", "일반어"), {})
            if core.get("group_kind") != "분류 밖" or "선크림 추천" not in core.get("keywords", "") or core.get("rank_group"):
                F.append(("G4", "사전 한정어에 걸리지 않은 품목 이름 · 일반어가 «분류 밖»으로 묶이지 않았거나 순위에 들었다", str(core)[:200]))
            if E.get(("선크림", "톤업"), {}).get("rank_group") != "1" or E.get(("선크림", "톤업"), {}).get("group_kind") != "세그먼트 후보":
                F.append(("G4", "선크림 아래 세그먼트 후보 순위 1위가 톤업이 아니다", str(E.get(("선크림", "톤업")))[:200]))
            if R["선쿠션"]["item"] != "선크림" or R["선쿠션"]["group"] != "제형" or R["쿠션 팩트 추천"]["item"] != "쿠션":
                F.append(("G4", "품목 · 세그먼트 후보 분류가 사전(품목 순서 · 테마의 품목 제한)을 따르지 않았다",
                          f"{R['선쿠션']['item']}/{R['선쿠션']['group']} · {R['쿠션 팩트 추천']['item']}"))
            if set(S["baseline_share"]) != {"선크림"} or not any("쿠션" in n and "비중 배수를 내지 않습니다" in n for n in S["notes"]):
                F.append(("G4", "비중 배수의 평균이 품목마다 따로 나오지 않았다(검색어가 적은 품목은 내지 않는다)", str(S["baseline_share"])))
            if R["쿠션 팩트 추천"]["over_index"]:
                F.append(("G4", "평균이 없는 품목(쿠션)에 비중 배수가 나왔다", R["쿠션 팩트 추천"]["over_index"]))

        # G5 jp
        run([SC, "ledger", "kw_all_jp.json", "--ledger", "ledger_jp.json"], t)
        rc, out = run([SR, "kw_all_jp.json", "--themes", "themes_jp.json", "--gender", "f", "--age", "a20s", "--category", "jp", "-d", "outjp"], t)
        if rc != 0:
            F.append(("G5", f"jp exit {rc}", out[-300:]))
        else:
            _, jrows = read(t / "outjp" / "segment_keywords_jp.csv")
            SJ = json.loads((t / "outjp" / "segment_summary_jp.json").read_text(encoding="utf-8"))
            if SJ["audience"]["applied"] or not any("사양" in n for n in SJ["notes"]):
                F.append(("G5", "jp 에서 세그먼트를 적용했거나 «데이터 사양» 메모가 없다", str(SJ["notes"])))
            if any(r["over_index"] or r["rank_overindex"] for r in jrows):
                F.append(("G5", "jp 에서 과대 지수가 나왔다(demography 없음)", ""))
            if any(not r["demography_status"].startswith("사양상 없음") for r in jrows):
                F.append(("G5", "jp demography 상태가 «사양상 없음»이 아니다(공백으로 오기)", ""))
            if any(r["rank_surge"] for r in jrows if r["keyword"] == "トーンアップ 日焼け止め"):
                F.append(("G5", "jp 기저 폭발 행이 급등 순위에 들어갔다(T4)", ""))

        # G6 demography 파서
        from segment_risers import parse_demo
        pct, st = parse_demo({"f_gender_ratio": 60, "m_gender_ratio": 40, "a20_ratio": 30, "a25_ratio": 70})
        frac, st2 = parse_demo({"f_gender_ratio": 0.6, "m_gender_ratio": 0.4, "a30_ratio": 1.0})
        nest, st3 = parse_demo({"gender": {"f": 55, "m": 45}, "age": {"a20": 100}})
        bad, st4 = parse_demo({"female": "many"})
        if not pct or abs(pct["f"] - 0.6) > 1e-9 or not frac or abs(frac["f"] - 0.6) > 1e-9:
            F.append(("G6", "퍼센트 · 비율(0~1) 모양을 같은 값으로 읽지 못했다", f"{pct} {frac}"))
        if not nest or abs(nest["a20"] - 1.0) > 1e-9:
            F.append(("G6", "중첩형 demography 를 펼치지 못했다", f"{nest} {st3}"))
        if bad is not None or not st4.startswith("형식 확인 필요"):
            F.append(("G6", "알 수 없는 모양을 «형식 확인 필요»로 막지 않았다", st4))

        # G6b — kr 이고 세그먼트가 전체면 과대 지수 없음
        rc, out = run([SR, "kw_all_kr.json", "--themes", "themes.json", "--gl", "kr", "--category", "kr_all", "--rules", RULES, "-d", "outall"], t)
        _, arows = read(t / "outall" / "segment_keywords_kr_all.csv")
        if any(r["over_index"] for r in arows) or "비중 배수는 계산하지 않고" not in out:
            F.append(("G6", "세그먼트 전체(all/all)인데 과대 지수를 냈다", out[-200:]))

        # G7 리포트 — 후보 → 해석 → 검토 → 조립
        AN, RV, EX = FIX / "analysis.json", FIX / "review.json", HERE.parent / "assets" / "report.example.json"   # EX = 실측 예시
        EXP = FIX / "report.expected.json"                     # 합성 픽스처를 조립한 기대 출력
        kr = br_args("out/segment_summary_kr.json", "ledger.json") + ["--item", "선크림"]
        jp = br_args("outjp/segment_summary_jp.json", "ledger_jp.json") + ["--item", "日焼け止め"]
        ck = lambda ok, why, d="": F.append(("G7", why, d)) if not ok else None
        if (t / "out/segment_summary_kr.json").is_file():
            rc, out = run([BR, "brief", *kr], t)
            ck(rc == 0 and all((t / "out" / f).is_file() for f in ("brief.md", "facts.json", "candidates.json", "analysis.template.json")),
               "brief 가 해석 입력 · 사실 · 후보 · 작성 틀을 내지 않는다", out[-300:])
            K = json.loads((t / "out" / "candidates.json").read_text(encoding="utf-8")) if rc == 0 else []
            kinds = {(k["segment"], k["kind"]) for k in K}
            ck({("톤업", "faster"), ("톤업", "share"), ("톤업", "lean"), ("사용감", "faster"), ("사용감", "lean"), ("제형", "new"), ("제형", "lean")} <= kinds
               and not any(k["segment"] in ("남성·아기", "일반어", "사용감 쿠션") for k in K),
               "합계와 다르게 움직이는 세그먼트 후보가 틀린다(작년 값이 작은 묶음 · 분류 밖 묶음 · 다른 품목은 후보에서 뺀다)", sorted(kinds))
            st = {(k["segment"], k["kind"]): (k["strength"], k["why_weak"]) for k in K}
            ck(st.get(("톤업", "faster"), ("",))[0] == "낮음" and st.get(("톤업", "share"), ("",))[0] == "중간"
               and st.get(("제형", "new"), ("",))[0] == "낮음" and "마지막 달" in st.get(("사용감", "faster"), ("", ""))[1],
               "후보의 근거 강도가 틀린다(검색어 하나로 된 묶음의 증감률 · 새 후보 · 잠정은 낮음)", st)
            FA = json.loads((t / "out" / "facts.json").read_text(encoding="utf-8")) if rc == 0 else {}
            ck(FA.get("P_ABS", {}).get("value") == 9195 and FA.get("E1_DRIVE", {}).get("value") == 59.7 and FA.get("E1_DSHARE", {}).get("value") == 5.4
               and FA.get("U_SHARE", {}).get("value") == 58.3 and FA.get("N_CMP", {}).get("value") == 2 and "TH_UNCLS" in FA,
               "사실 목록(합계 · 몫 · 비중 변화 · 분류 밖 비중 · 개수)이 계산 결과와 다르다", {k: FA.get(k, {}).get("value") for k in ("P_ABS", "E1_DRIVE", "E1_DSHARE", "U_SHARE", "N_CMP")})
            rc_all, out_all = run([BR, "brief", *br_args("out/segment_summary_kr.json", "ledger.json")], t)
            ck(rc_all != 0 and "품목 하나만" in out_all and "쿠션" in out_all, "품목이 둘인데 --item 없이 한 장을 만들었다", out_all[-200:])
            rc_c, out_c = run([BR, "brief", *br_args("out/segment_summary_kr.json", "ledger.json"), "--item", "쿠션"], t)
            KC = json.loads((t / "out" / "candidates.json").read_text(encoding="utf-8")) if rc_c == 0 else []
            ck(rc_c == 0 and ("제형", "faster") in {(k["segment"], k["kind"]) for k in KC} and not any(k["kind"] == "lean" for k in KC),
               "쿠션 한 장의 후보가 틀린다(비중 배수 평균이 없는 품목에 고객층 후보가 나오면 안 된다)", str(KC)[:200])
            rc, out = run([BR, "brief", *kr], t)                # 선크림 산출로 되돌린다
            brief = (t / "out" / "brief.md").read_text(encoding="utf-8") if rc == 0 else ""
            ck("주인공은 세그먼트 후보" in brief and "확인은 할 일이 아니다" in brief and "고객층 값은 추정" in brief, "brief 에 해석 규칙이 없다")
            rc, out = run([BR, "assemble", *kr, "--analysis", "out/analysis.template.json", "-o", "tpl_r.json"], t)
            ck(rc == 1 and not (t / "tpl_r.json").exists(), "작성 틀 그대로인 해석을 조립했다", out[-300:])
            an = json.loads(AN.read_text(encoding="utf-8"))

            def assemble_with(mut, tag):
                bad = json.loads(json.dumps(an)); mut(bad)
                (t / f"{tag}.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
                return run([BR, "assemble", *kr, "--analysis", f"{tag}.json", "-o", f"{tag}_r.json"], t)
            for tag, mut, want in (
                    ("total_only", lambda b: [m.__setitem__("about", ["total"]) for m in b["messages"]], "주인공은 세그먼트 후보"),
                    ("plain", lambda b: b["support"].__setitem__(0, "톤업은 {{E1_ABS}} 늘어난다."), "합쇼체"),
                    ("cell", lambda b: b["actions"][0].__setitem__("title", "톤업에 콘텐츠를 먼저 배정합니다"), "명사형"),
                    ("barenum", lambda b: b["messages"][0].__setitem__("head", "톤업은 45% 늘고 있습니다"), "사실 목록을 거치지 않은 숫자"),
                    ("nofact", lambda b: b["support"].__setitem__(0, "톤업은 {{NOPE}} 늘고 있습니다."), "사실 목록에 없는 ID"),
                    ("dated", lambda b: b["actions"][0].__setitem__("title", "톤업 콘텐츠를 다음 달 안에 배정"), "실행 시기를 쓰지 않는다"),
                    ("dash", lambda b: b["messages"][0].__setitem__("head", "톤업이 큽니다 — 절반 이상입니다"), "줄표"),
                    ("nolabel", lambda b: b["messages"][0].__setitem__("so_what", "톤업이 중요합니다"), "(해석) 또는 (가설)"),
                    ("weak", lambda b: (b["messages"][1].__setitem__("about", ["K4", "K6"]),
                                        b["messages"][1].__setitem__("so_what", "두 후보를 다음 순서로 둡니다 (해석)")), "(가설)로 쓴다"),
                    ("chips", lambda b: b["support"].__setitem__(0, "합계는 {{P_ABS}} 늘고 있습니다."), "숫자 칩"),
                    ("layer", lambda b: b["support"].__setitem__(0, "톤업 세그먼트는 {{E1_ABS}} 늘고 있습니다."), "«세그먼트»만 따로 쓰지 않는다"),
                    ("small", lambda b: b["messages"][0].__setitem__("head", "남성·아기가 가장 빠르게 늘고 있습니다"), "순위에서 뺀 후보"),
                    ("uncls", lambda b: b["messages"][0].__setitem__("head", "일반어 검색이 합계를 끌고 있습니다"), "분류 밖 묶음"),
                    ("target", lambda b: b["actions"][0].__setitem__("target", "남성·아기"), "target"),
                    ("target_out", lambda b: b["actions"][0].__setitem__("target", "일반어"), "target"),
                    ("sales", lambda b: b["support"].__setitem__(0, "톤업은 구매가 늘고 있습니다."), "판매 · 점유 · 사람 수"),
                    ("sign", lambda b: b["support"].__setitem__(0, "톤업은 {{E1_ABS}}로 줄고 있습니다."), "방향어와 부호"),
                    ("jargon", lambda b: b["support"].__setitem__(0, "톤업의 과대 지수는 {{E1_IDX}}입니다."), "내부 말"),
                    ("badk", lambda b: b["messages"][0].__setitem__("about", ["K99"]), "잘못된 값")):
                rc, out = assemble_with(mut, tag)
                ck(rc == 1 and want in out and not (t / f"{tag}_r.json").exists(), f"assemble 이 «{want}» 위반을 막지 않는다({tag})", out[-300:])
            rc, out = run([BR, "assemble", *kr, "--analysis", AN, "-o", "r_kr.json", "--require-review"], t)
            ck(rc == 1 and "PASS 기록이 없다" in out, "--require-review 인데 검토 기록 없이 조립했다", out[-200:])
            rc, out = run([BR, "assemble", *kr, "--analysis", AN, "-o", "r_kr.json"], t)
            ck(rc == 0, "견본 해석(assets/fixtures/analysis.json)이 조립되지 않는다", out[-400:])
            if rc == 0:
                rj = json.loads((t / "r_kr.json").read_text(encoding="utf-8"))
                ck("판정 전 초안" in rj["boundary"] and rj["meta"].get("review") == "none", "검토 기록이 없는데 경계 문장에 초안 표시가 없다", rj["boundary"])
                bar = rj["sections"][0]["blocks"][0]
                ck(bar.get("chart") == "scatter" and [p_["label"] for p_ in bar["data"]["points"]] == ["톤업", "사용감"],
                   "핵심 그림 ①이 세그먼트 후보의 고객층 비중 배수 점그림이 아니다(분류 밖 묶음은 넣지 않는다)", bar.get("chart"))
                bar = next(b for b in rj["sections"][0]["blocks"] if b.get("chart") == "bar")
                ck(bar["data"]["labels"] == ["톤업", "사용감", "제형", "선크림 합계"] and bar["data"]["abs"][0] == 5493,
                   "핵심 그림 ②가 세그먼트 후보 전체(견줄 수 있는 후보 · 새 후보 · 품목 합계)가 아니다", bar["data"]["labels"])
                ck("쿠션" in rj["scope"]["excluded"] and rj["meta"]["title"].startswith("선크림 · "), "다른 품목을 한 장에서 뺀 사실 · 품목 제목이 없다", rj["meta"]["title"])
                tk = next(b for b in rj["sections"][0]["blocks"] if b["type"] == "tasks")["items"]
                ms = [b for b in rj["sections"][0]["blocks"] if b["type"] == "message"]
                ck("{{E1_PREV}}" in tk[0]["kpi"]["baseline"] and [m["strength"] for m in ms] == ["중간", "낮음"] and all(m.get("note") for m in ms),
                   "권고 표의 기준값(대상 후보의 작년 · 최근 값) 또는 메시지의 근거 강도가 틀린다", [m.get("strength") for m in ms])
                ck(rj["lede_html"].endswith(f"<b>먼저 할 일</b> A1 · {tk[0]['title']}"), "답 끝에 먼저 할 일이 없다", rj["lede_html"])
            # 검토 기록 — 해석 파일 지문에 묶인다 · PASS 뒤에 고치면 무효 · 세 번째 REVISE 에서 멈춘다
            rc, out = run([BR, "review-task", *kr, "--analysis", AN], t)
            task = (t / "out" / "review_task.md").read_text(encoding="utf-8") if rc == 0 else ""
            ck(rc == 0 and "쓰지 않은 검토자" in task and "E1_ABS" in task and '"verdict"' in task and "고객층" in task and "다음 질문" in task,
               "review-task 가 과제(기준 · 사실 · 후보 · 해석)를 내지 않는다", out[-200:])
            run([BR, "review", "out/segment_summary_kr.json", "--analysis", AN, "--verdict", "PASS", "--by", "시험 검토자", "--date", "2026-12-08"], t)
            rc, out = run([BR, "assemble", *kr, "--analysis", AN, "-o", "r_ok.json", "--require-review"], t)
            okr = json.loads((t / "r_ok.json").read_text(encoding="utf-8")) if rc == 0 else {}
            ck(rc == 0 and okr.get("meta", {}).get("review") == "PASS" and "초안" not in okr.get("boundary", "") and "반영 전" not in okr.get("boundary", "")
               and '"v": "시험 검토자"' in json.dumps(okr, ensure_ascii=False), "PASS 기록이 있는데 통과로 조립되지 않는다", out[-200:])
            edited = json.loads(json.dumps(an)); edited["support"][0] += " "
            (t / "edited.json").write_text(json.dumps(edited, ensure_ascii=False), encoding="utf-8")
            rc, out = run([BR, "assemble", *kr, "--analysis", "edited.json", "-o", "edited_r.json", "--require-review"], t)
            ck(rc == 1, "PASS 뒤에 해석을 고쳤는데 통과로 남는다(지문에 묶이지 않았다)", out[-200:])
            for _ in range(3):
                rc, out = run([BR, "review", "out/segment_summary_kr.json", "--analysis", "edited.json", "--verdict", "REVISE", "--by", "시험 검토자"], t)
            ck(rc == 3 and "세 번째 REVISE" in out, "세 번째 REVISE 에서 멈추지 않는다", out[-200:])
            # 견본 = 빌더 출력 — 픽스처의 검토 기록(실제 쓰지 않은 검토자의 판정)으로 조립한 것과 같아야 한다
            (t / "out" / "review.json").unlink()
            if RV.is_file():
                shutil.copy(RV, t / "out" / "review.json")
            rc, out = run([SR, "kw_all_kr.json", "--themes", "themes.json", "--gl", "kr", "--gender", "f", "--age", "a20s", "--category", "KR 선크림·쿠션",
                           "--sources", "candidate_sources.csv", "--rules", RULES, "--requested", "all_candidates.json", "-d", "out"], t)
            rc, out = run([BR, "assemble", *br_args("out/segment_summary_KR_선크림·쿠션.json", "ledger.json"), "--item", "선크림", "--analysis", AN, "--subtitle-note", NOTE,
                           "-o", "r_note.json"], t)
            made = json.loads((t / "r_note.json").read_text(encoding="utf-8")) if rc == 0 else {}
            ex = json.loads(EXP.read_text(encoding="utf-8"))
            ck(made.get("meta", {}).get("subtitle", "").startswith(NOTE + " · "), "--subtitle-note 표시가 부제 앞에 붙지 않는다", str(made.get("meta"))[:200] + out[-200:])
            strip = lambda r: {k: ([{kk: vv for kk, vv in c.items() if kk != "at"} for c in v["calls"]] if k == "provenance" else v) for k, v in r.items()}
            ck(made and strip(made) == strip(ex), "assets/fixtures/report.expected.json 이 지금 빌더 출력(픽스처 해석 + 픽스처 검토 기록)과 다르다 — 기대 파일을 다시 만든다")
            last = [r for r in (json.loads(RV.read_text(encoding="utf-8")) if RV.is_file() else [])]
            want_rv = last[-1]["verdict"] if last else "none"
            ck(ex["meta"].get("review") == want_rv and (want_rv == "PASS") == ("초안" not in ex["boundary"] and "반영 전" not in ex["boundary"]),
               "기대 파일의 검토 상태가 픽스처 검토 기록과 다르다(통과가 아니면 경계 문장에 표시가 있어야 한다)", ex["meta"].get("review"))
            rc, out = run([RR, "r_kr.json", "-o", "r_kr.html"], t)
            ck(rc == 0 and "⚠" not in out, "kr report.json 이 렌더 계약을 경고 없이 통과하지 못한다", out[-400:])
            for why in consulting_faults(json.loads((t / "r_kr.json").read_text(encoding="utf-8")), t / "r_kr.html") if rc == 0 else []:
                F.append(("G7", f"kr 컨설팅 한 장 — {why}", ""))
            ck(sum(c["cost"] for c in made.get("provenance", {}).get("calls", [])) == sum(c["cost"] for c in json.loads((t / "ledger.json").read_text(encoding="utf-8"))["calls"]),
               "provenance.calls 비용 합이 원장과 다르다")
        if (t / "outjp/segment_summary_jp.json").is_file():       # jp — 성·연령 없음 · 기준을 넘은 후보가 없으면 «같이 움직인다»를 후보로
            rc, out = run([BR, "brief", *jp], t)
            KJ = json.loads((t / "outjp" / "candidates.json").read_text(encoding="utf-8")) if rc == 0 else []
            ck(KJ and not any(k["kind"] == "lean" for k in KJ) and {k["segment"] for k in KJ} == {"スプレー"},
               "jp 후보가 틀린다(고객층 후보가 나오면 안 되고, 분류 밖 묶음 · 기저가 작은 묶음은 후보가 아니다)", str(KJ)[:200])
            anj = mini_analysis(t / "outjp", t / "jp_an.json") if KJ else {}
            rc, out = run([BR, "assemble", *jp, "--analysis", "jp_an.json", "-o", "r_jp.json"], t)
            rc2, out2 = run([RR, "r_jp.json", "-o", "r_jp.html"], t) if rc == 0 else (1, out)
            ck(rc == 0 and rc2 == 0, "jp report.json 이 조립 · 렌더되지 않는다", (out + out2)[-400:])
            if rc == 0 and rc2 == 0:
                rj = json.loads((t / "r_jp.json").read_text(encoding="utf-8"))
                for why in consulting_faults(rj, t / "r_jp.html"):
                    F.append(("G7", f"jp 컨설팅 한 장 — {why}", ""))
                ck("고객층 순위는 내지 않았습니다" in rj["boundary"] and not any(b.get("chart") == "scatter" for b in rj["sections"][0]["blocks"]),
                   "jp 리포트 경계 문장에 «고객층 미적용»이 없거나 고객층 그림이 나왔다", rj["boundary"])
                bad = json.loads(json.dumps(anj)); bad["support"][0] = "이 고객층에서 값이 큽니다."
                (t / "jp_bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
                rc, out = run([BR, "assemble", *jp, "--analysis", "jp_bad.json", "-o", "jp_bad_r.json"], t)
                ck(rc == 1 and "성·연령 비율이 없다" in out, "성·연령이 없는 나라에서 고객층 문장을 막지 않았다", out[-200:])
        rc, out = run([RR, EX, "-o", t / "example.html"], t)
        if rc != 0:
            F.append(("G7", "assets/report.example.json 이 렌더되지 않는다", out[-300:]))
        else:
            for why in consulting_faults(json.loads(EX.read_text(encoding="utf-8")), t / "example.html"):
                F.append(("G7", f"견본 컨설팅 한 장 — {why}", ""))
        exp_sub = json.loads(EXP.read_text(encoding="utf-8"))["meta"]["subtitle"]
        if not exp_sub.startswith(NOTE):
            F.append(("G7", "assets/fixtures/report.expected.json 부제에 합성 픽스처 표시가 없다", exp_sub))
        ex_txt = EX.read_text(encoding="utf-8")                   # 실측 예시 — 검토를 통과한 조립본만 싣는다
        ex_j = json.loads(ex_txt)
        if ex_j["meta"].get("skill") != "spot-segment-risers" or "실측 예시" not in ex_j["meta"].get("subtitle", "") or ex_j["meta"].get("review") != "PASS":
            F.append(("G7", "assets/report.example.json 이 이 스킬의 실측 예시(검토 통과)가 아니다", str(ex_j["meta"])[:200]))
        ex_html = (t / "example.html").read_text(encoding="utf-8") if (t / "example.html").is_file() else ""
        for w in EXAMPLE_BANNED:
            if w in ex_txt or w in ex_html:
                F.append(("G7", f"assets/report.example.json 에 실리면 안 되는 문자열 «{w}»", ""))
        if "{{" in ex_html:
            F.append(("G7", "assets/report.example.json 렌더에 치환되지 않은 사실 ID 가 남았다", ""))

        # G9 범위 점검(v0.1.1 P0 회귀) — 합성 픽스처를 이 자리에서 만든다(가상 볼륨 · 가상 인명)
        g9(t, SC, SR, BR, RR, F)

    if F:
        print(f"실패 {len(F)}건")
        for k, why, d in F:
            print(f"  ✗ {k}: {why}")
            if d:
                print(f"      {str(d)[:300]}")
        return 1
    print("통과 — 세그먼트 경로 G1~G9 (수집 · 절단 · 스크린 · 기저 폭발 · 신규 · 중복 · 결측 · 잠정 · jp 사양 · 파서 · 리포트 · 컬럼 대조"
          " · 범위 점검)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
