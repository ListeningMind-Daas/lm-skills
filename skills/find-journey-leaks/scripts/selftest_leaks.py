#!/usr/bin/env python3
"""find-journey-leaks 고유 스크립트 자가검증 — SKILL.md 예시 명령 · 함정 처리 · 문서 컬럼 = 실제 출력.

공유 `selftest.py`가 이 파일도 함께 돌린다. 합성 픽스처(assets/fixtures — 런닝화 KR 모양)만 쓰므로
API 호출도 크레딧도 필요 없다. 픽스처는 일부러 함정을 밟는다:
  T5 — 시드 표기 흔들림(런닝화/러닝화/런닝 화) · 표기변형 인접 · 같은 그룹 다른 볼륨(하한≠상한) · 완전 중복 행 · 같은 검색 중복
  T7 — 반환 = limit 인 본 호출(절단)과 반환 < limit 인 본 호출 · 대체된 파일럿
  T8 — 브랜드 없이 끝나는 경로 · 미등록 브랜드(호카) · 브랜드 비교 검색
  그 밖 — 브랜드 시드 · path_finder 시드 표기 변경 · 예산 초과 시드
  리포트(0.2.0) — 후보 계산(brief) → 해석 파일 검사(틀 · 합쇼체 · 사실 목록 밖 숫자 · 작은 분모 비율 · 판매 말 · 부재 단정) → 검토 지문 → 조립 · 견본 일치
  별칭 대조(0.1.1 P0 회귀) — 라틴+한글 혼합 짧은 별칭의 공백 변형(`sk 매직`) · 짧은 라틴 별칭 경계(`hp`↔`hp코리아`/`php`) ·
    `on`↔`running` · 별칭 누락 의심 경고(`alias_misses`)

    python3 scripts/selftest_leaks.py      # 스킬 폴더에서
"""
import csv, json, os, pathlib, re, shutil, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analysis_gate as AG  # noqa: E402
ROOT = HERE.parent
SKILL = ROOT / "SKILL.md"
FIX = ROOT / "assets" / "fixtures"
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")
CAT = "running-shoes-kr"


def run(args, cwd):
    p = subprocess.run([sys.executable] + args, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout + p.stderr


def doc_columns(name):
    lines = SKILL.read_text(encoding="utf-8").splitlines()
    for i, ln in enumerate(lines):
        if ln.strip() == name:
            cols = []
            for nxt in lines[i + 1:]:
                if not re.match(r"^\s{2}[a-z][a-z0-9_,\s]+$", nxt):
                    break
                cols += [c.strip() for c in nxt.split(",") if c.strip()]
            return cols
    return None


def rows(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def header(path):
    with open(path, encoding="utf-8-sig") as f:
        return next(csv.reader(f))


def doc_command(step_title):
    """SKILL.md 의 해당 STEP 첫 bash 블록 명령(줄 이음 합침)."""
    text = SKILL.read_text(encoding="utf-8")
    sec = text.split(step_title, 1)[1]
    block = sec.split("```bash", 1)[1].split("```", 1)[0]
    cmd = block.replace("\\\n", " ").strip().splitlines()[0]
    return cmd


def shell_split(cmd):
    import shlex
    return shlex.split(cmd)


def alias_cases():
    """별칭 대조 단위 검사 (0.1.1 P0 회귀) → 실패 목록. 공개 브랜드 문자열만 쓴다."""
    sys.path.insert(0, str(HERE))
    from leak_lib import LeakDict
    D = LeakDict({"gl": "kr", "seeds": ["정수기"],
                  "brand_sets": {"my": {"name": "HP코리아", "aliases": ["HP", "에이치피"]},
                                 "competitors": [{"name": "SK매직", "aliases": []}, {"name": "쿠쿠", "aliases": []},
                                                 {"name": "On", "aliases": ["on"]}, {"name": "아디다스", "aliases": ["adidas"]}]},
                  "themes": [{"name": "일반", "class": "generic", "pattern": "정수기|런닝|running|shoes"}]})
    want = {
        "sk 매직 얼음정수기": ("competitor", "SK매직"),    # 실데이터 P0 — 0.1.0은 generic
        "sk매직": ("competitor", "SK매직"),
        "SK 매직": ("competitor", "SK매직"),
        "SK  매직  정수기": ("competitor", "SK매직"),
        "hp코리아 정수기": ("my_brand", "HP코리아"),
        "hp 정수기": ("my_brand", "HP코리아"),
        "HP코리아": ("my_brand", "HP코리아"),
        "에이치피 정수기": ("my_brand", "HP코리아"),
        "쿠쿠정수기": ("competitor", "쿠쿠"),          # 한글 복합어 — 0.1.0과 같다
        "쿠쿠 정수기": ("competitor", "쿠쿠"),
        "php 정수기": ("generic", ""),                  # 짧은 라틴 별칭이 라틴 단어 안에 걸리면 안 된다
        "hpv 정수기": ("generic", ""),
        "msk매직 정수기": ("generic", ""),                # 혼합 별칭의 라틴 쪽 끝도 경계를 본다
        "running shoes": ("generic", ""),                 # `on` ↛ running
        "salomon running": ("generic", ""),
        "on running": ("competitor", "On"),
        "onrunning": ("generic", ""),                      # 붙여 쓴 짧은 라틴 별칭은 잡지 않는다(0.1.0과 같다)
        "adidasshoes": ("competitor", "아디다스"),         # 5자 이상 라틴 별칭 부분 일치 — 0.1.0과 같다
        "sk매직 vs 쿠쿠": ("brand_vs", "SK매직/쿠쿠"),
    }
    bad = []
    for kw, (c, b) in want.items():
        r = D.classify(kw)
        if (r["node_class"], r["brand"]) != (c, b):
            bad.append(f"{kw!r} → {r['node_class']}/{r['brand']} (기대 {c}/{b})")
    miss = D.alias_misses("php 정수기", [])
    if miss != [("HP코리아", "hp")]:
        bad.append(f"별칭 누락 검사가 php ⊃ hp 를 내놓지 않는다: {miss}")
    if D.alias_misses("sk 매직 얼음정수기", ["SK매직"]):
        bad.append("이미 그 브랜드로 분류된 노드를 별칭 누락으로 내놓는다")
    return bad


NOTE = "합성 픽스처 예시(assets/fixtures) · 실제 시장 값 아님"       # 합성 기대 파일(assets/fixtures/report.expected.json) 부제용


def mini_analysis(cands):
    """시험용 최소 해석 — 후보 번호만 받아 모양과 글 규칙을 지키는 문장을 만든다(견본이 아니다 · 숫자를 쓰지 않는다)."""
    ks = [k["id"] for k in cands[:2]]
    msg = lambda about, head: {"about": about, "head": head, "points": ["받은 경로에서 계산한 후보입니다.", "지난 경로가 작아 개수로만 읽습니다."],
                               "so_what": "더 큰 표본에서 같은 순서인지에 따라 뜻이 달라질 수 있습니다 (가설)"}
    msgs = [msg([k], f"후보 {i} 자리는 여정 전체와 다르게 움직입니다") for i, k in enumerate(ks, 1)]
    if len(msgs) < 2:
        msgs.append(msg(["total"], "여정 전체에서는 자리별 차이가 뚜렷하지 않습니다"))
    return {"lede": "받은 경로가 작아 가설이지만, 경쟁 브랜드에 먼저 닿는 자리부터 진입 정보를 채우는 쪽이 맞습니다.",
            "headings": {"summary": "자리마다 처음 닿는 브랜드가 다릅니다"},
            "support": ["받은 경로에서 자리별 경로 수를 세었습니다.", "자리마다 지난 경로가 작습니다."],
            "messages": msgs,
            "implication": {"html": "경쟁 브랜드에 먼저 닿는 자리를 진입 지점 후보로 먼저 검토하기를 권합니다.", "unreviewed": ["콘텐츠 · 광고 비용"]},
            "actions": [{"id": "A1", "title": "진입용 비교 · 선택 가이드 파일럿", "target": "검색 여정 전체", "why": "자리별 처음 닿는 브랜드 차이",
                         "metric": "검색어 유입(사내 지표)", "expand": "다시 받은 경로에서 같은 순서", "stop": "다시 받은 경로에서 순서 변경"}]}


SCREEN_BANNED = ["시드", "허브", "노드", "줄기", "canonical", "off_seed", "seed_terminal", "win_back", "switch", "반대 근거",
                 "no_brand", "brand_vs", "D1 ", "근거 F"]


def consulting_problems(rep):
    """컨설팅 한 장 칸 검사 (0.1.4 · 0.2.0) → 문제 목록. 렌더러가 막는 것 위에 이 스킬이 약속한 모양을 본다."""
    bad = []
    meta = rep.get("meta") or {}
    if meta.get("layout") != "consulting":
        bad.append("meta.layout 이 consulting 이 아니다")
    if meta.get("unit") != "검색 여정" or meta.get("exhibit_level") != "다음 검색 자리" or meta.get("review") not in ("none", "PASS", "REVISE"):
        bad.append(f"meta 의 unit(입력 층) · exhibit_level(주인공 층) · review 가 틀렸다 — {meta}")
    F_ = rep.get("facts") or {}
    small = [k["fact"] for k in rep.get("kpis") or [] if str(F_.get(k["fact"], {}).get("unit", "")).startswith("%") and (F_[k["fact"]].get("small_base") or 0) < 10]
    if small:
        bad.append(f"숫자 칩에 분모가 작은 비율 {small}")
    secs = rep.get("sections") or []
    summ = next((x for x in secs if x.get("kind") == "summary"), {})
    blocks = summ.get("blocks") or []
    types = [b.get("type") for b in blocks]
    first_chart = next((b for b in blocks if b.get("type") == "chart"), None)
    if not first_chart or first_chart.get("chart") != "flow":
        bad.append("요약의 첫 차트(핵심 그림)가 검색 순서 맵(flow)이 아니다")
    elif first_chart["data"]["nodes"][0].get("parent"):
        bad.append("검색 순서 맵의 첫 노드가 분석 키워드(뿌리)가 아니다")
    elif not any(n.get("group") for n in first_chart["data"]["nodes"]):
        bad.append("검색 순서 맵에 처음 닿은 브랜드 색(group)이 없다")
    if types and types[0] != "chart":
        bad.append("요약 섹션이 핵심 그림으로 시작하지 않는다")
    if len(blocks) < 2 or blocks[1].get("chart") != "bar" or len(blocks[1]["data"]["labels"]) < 2 or blocks[1]["data"].get("value_unit") != "개":
        bad.append("핵심 그림 ②가 다음 검색 자리 전체를 같은 축(경로 수)으로 그린 막대가 아니다")
    if any(m.get("group") in {n.get("group") for n in (first_chart or {}).get("data", {}).get("nodes", [])} for m in (first_chart or {}).get("data", {}).get("marks", [])):
        bad.append("검색 순서 맵: 할 일 배지가 브랜드 색(group)을 다시 쓴다 — 색의 뜻이 둘이 된다")
    msgs = [b for b in blocks if b.get("type") == "message"]
    if not 2 <= len(msgs) <= 4:
        bad.append(f"메시지는 2~4개 — {len(msgs)}개")
    if len({m["head"] for m in msgs}) != len(msgs):
        bad.append("메시지 헤드라인이 겹친다")
    for m in msgs:
        if not m.get("so_what", "").rstrip(" .").endswith(("(해석)", "(가설)")) or m.get("strength") not in ("높음", "중간", "낮음"):
            bad.append(f"메시지 {m.get('id')} 의 so_what 끝 · 근거 강도가 틀렸다")
    for t in ("implication", "tasks", "risks", "next"):
        if types.count(t) != 1:
            bad.append(f"요약 섹션의 {t} 블록이 하나가 아니다 — {types.count(t)}개")
    tasks = next((b for b in blocks if b.get("type") == "tasks"), {}).get("items") or []
    if not tasks or tasks[0].get("id") != "A1" or not all(t.get("why") and (t.get("kpi") or {}).get("metric") and (t.get("kpi") or {}).get("rule") for t in tasks):
        bad.append("권고는 A1 부터 · 항목마다 why · kpi.metric · kpi.rule 이 있어야 한다")
    if "<b>먼저 할 일</b> A1" not in rep.get("lede_html", ""):
        bad.append("답(lede_html)에 «먼저 할 일 A1»이 없다")
    if not 2 <= len(rep.get("support") or []) <= 3:
        bad.append("support(답을 받치는 사실 문장)는 2~3개")
    if any(not x.get("fold") for x in secs if x.get("kind") != "summary"):
        bad.append("요약 밖 섹션은 접힌 받침 자료(fold)여야 한다")
    nq = next((b for b in blocks if b.get("type") == "next"), {})
    if any(not q.get("branches") for q in nq.get("questions") or []):
        bad.append("다음 질문마다 결과별 행동(branches)이 있어야 한다")
    screen = json.dumps({k: rep.get(k) for k in ("boundary", "lede_html", "support", "kpis", "sections")}, ensure_ascii=False)
    hit = [w for w in SCREEN_BANNED if w in screen]
    if hit:
        bad.append(f"화면 문구에 내부 용어 {hit}")
    return bad


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    fails = []
    ok = lambda cond, what, detail="": None if cond else fails.append((what, str(detail)[-400:]))
    S = str(HERE)
    for b in alias_cases():
        ok(False, "별칭 대조 회귀(0.1.1 P0)", b)
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        (t / "raw").mkdir()
        for f in FIX.glob("*.json"):
            shutil.copy(f, t / "raw" / f.name)
        shutil.copytree(ROOT / "assets", t / "assets", dirs_exist_ok=True)
        shutil.copytree(HERE, t / "scripts", dirs_exist_ok=True)
        shutil.copy(SKILL, t / "SKILL.md")                 # 빌더가 판 번호를 SKILL.md 에서 읽는다

        # ── STEP 1 문서 명령 그대로
        cmd = shell_split(doc_command("### STEP 1"))
        ok(cmd[:2] == ["python3", "scripts/make_leak_dict.py"], "STEP 1 문서 명령을 찾지 못했다", cmd)
        rc, out = run(cmd[1:], t)
        ok(rc == 0 and (t / "leak_dict.json").is_file(), "STEP 1 문서 명령이 비정상 종료", out)
        d = json.loads((t / "leak_dict.json").read_text(encoding="utf-8"))
        ok(all(th.get("pattern") for th in d["themes"]), "사전 themes 패턴이 비었다", d["themes"])
        ok(d["brand_sets"]["my"]["name"] == "아식스" and len(d["brand_sets"]["competitors"]) == 3,
           "브랜드 슬롯이 실행 입력으로 채워지지 않았다", d["brand_sets"])

        # 브랜드 시드 거부 (eval 1)
        rc, out = run([f"{S}/make_leak_dict.py", "--gl", "kr", "--seeds", "나이키 런닝화", "--my", "아식스",
                       "--competitor", "나이키;nike", "-o", "bs.json"], t)
        ok(rc == 4 and "브랜드" in out, "브랜드 시드를 거부하지 않는다(종료 코드 4)", out)
        rc, out = run([f"{S}/make_leak_dict.py", "--gl", "kr", "--seeds", "나이키 런닝화", "--competitor", "나이키;nike",
                       "--allow-brand-seed", "-o", "bs.json"], t)
        ok(rc == 0 and json.loads((t / "bs.json").read_text(encoding="utf-8")).get("brand_seed"),
           "--allow-brand-seed 로 브랜드 출발 표본을 표시하지 않는다", out)
        rc, out = run([f"{S}/make_leak_dict.py", "--gl", "kr", "--seeds", "런닝화", "--competitor", "나이키;n",
                       "-o", "x.json"], t)
        ok(rc == 2, "2글자 미만 별칭을 막지 않는다", out)
        rc, out = run([f"{S}/make_leak_dict.py", "--gl", "kr", "--seeds", "런닝화", "--my", "아식스;asics",
                       "--competitor", "오니츠카;asics", "-o", "x.json"], t)
        ok(rc == 2, "두 브랜드에 겹친 별칭을 막지 않는다", out)

        # ── STEP 2 · 3 원장 + 예산 게이트
        rec = lambda *a: run([f"{S}/record_call.py", "--ledger", "calls.jsonl", "--gl", "kr", *a], t)
        rc, out = rec("--tool", "keyword_info", "--role", "seed_volume", "--raw", "raw/ki_seeds.json", "--step", "시드 확인")
        ok(rc == 0, "record_call keyword_info 비정상 종료", out)
        rc, out = rec("--tool", "path_finder", "--role", "pilot", "--seed", "런닝화", "--limit", "5",
                      "--raw", "raw/pf_pilot_running.json", "--step", "파일럿")
        ok(rc == 0 and "절단" in out, "record_call 이 반환 = limit 을 절단으로 적지 않는다(T7)", out)
        rc, out = run([f"{S}/leak_budget.py", "--ledger", "calls.jsonl", "--seeds", "런닝화,러닝화 추천", "--limit", "12",
                       "--budget", "3000", "--volume-nodes", "7", "-o", "leak_plan.csv"], t)
        plan = rows(t / "leak_plan.csv") if not rc else []
        ok(rc == 0 and [p["decision"] for p in plan] == ["recall_pilot", "hold_budget"],
           "예산 게이트: 파일럿 시드 재호출 · 예산 초과 시드 보류가 아니다", out)
        ok("1330" in out and "예산 안 최대 limit" in out, "계획 비용 50 + 40 × ceil(12 × 2.0 × 1.3) 또는 최대 limit 제안이 없다", out)
        ok(header(t / "leak_plan.csv") == doc_columns("leak_plan.csv"), "leak_plan.csv 컬럼 ≠ SKILL.md",
           header(t / "leak_plan.csv"))
        rec("--tool", "path_finder", "--role", "main", "--seed", "런닝화", "--limit", "12", "--raw", "raw/pf_running.json", "--step", "본 호출")
        rec("--tool", "path_finder", "--role", "main", "--seed", "러닝화 추천", "--limit", "12", "--raw", "raw/pf_running_reco.json", "--step", "본 호출")
        rec("--tool", "keyword_info", "--role", "node_volume", "--raw", "raw/ki_nodes.json", "--step", "노드 볼륨")

        # ── STEP 4 문서 명령 그대로
        cmd = shell_split(doc_command("### STEP 4"))
        rc, out = run(cmd[1:], t)
        ok(rc == 0, "STEP 4 문서 명령이 비정상 종료", out)
        o = t / "out"
        for name, fn in [("leak_calls_{category}.csv", f"leak_calls_{CAT}.csv"), ("leak_share_{category}.csv", f"leak_share_{CAT}.csv"),
                         ("leak_edges_{category}.csv", f"leak_edges_{CAT}.csv"), ("leak_hubs_{category}.csv", f"leak_hubs_{CAT}.csv"),
                         ("leak_nodes_{category}.csv", f"leak_nodes_{CAT}.csv"), ("brand_candidates_{category}.csv", f"brand_candidates_{CAT}.csv")]:
            ok((o / fn).is_file() and header(o / fn) == doc_columns(name), f"{name} 컬럼 ≠ SKILL.md",
               header(o / fn) if (o / fn).is_file() else "파일 없음")
        R = json.loads((o / f"leak_result_{CAT}.json").read_text(encoding="utf-8"))
        calls = {c["id"]: c for c in rows(o / f"leak_calls_{CAT}.csv")}
        hubs = {h["canonical"]: h for h in rows(o / f"leak_hubs_{CAT}.csv")}
        nodes = {n["canonical"]: n for n in rows(o / f"leak_nodes_{CAT}.csv")}
        share = rows(o / f"leak_share_{CAT}.csv")
        edges = rows(o / f"leak_edges_{CAT}.csv")
        summary = (o / f"leak_summary_{CAT}.md").read_text(encoding="utf-8")

        # T7 — 요청 limit vs 반환, 절단이면 판정 보류
        ok(calls["C3"]["requested"] == "12" and calls["C3"]["returned"] == "12" and calls["C3"]["truncated"] == "yes",
           "T7: 절단 호출의 요청 limit · 반환 · 절단이 원장 CSV 에 없다", calls.get("C3"))
        ok(calls["C4"]["truncated"] == "no" and calls["C2"]["used_in_analysis"] == "superseded",
           "T7: 비절단 호출 · 대체된 파일럿 표시가 틀렸다", (calls.get("C4"), calls.get("C2")))
        ok("판정 보류" in hubs["러닝화순위"]["verdict_note"], "T7: 절단 시드의 내 브랜드 0 허브에 판정 보류가 없다", hubs["러닝화순위"])
        ok("반환분 기준" in summary and R["verdict_hold"], "T7: 요약에 «반환분 기준» 절단 경고가 없다")
        ok(next(s for s in share if s["seed"] == "전체")["truncated"] == "mixed", "T7: 전체 행 절단이 mixed 가 아니다")
        ok(all(c["cost_actual"] == c["cost_formula"] for c in calls.values()), "실측 비용 ≠ 식 재계산 (50 + 40 × U · 1 × N)", calls)

        # T5 — canonical · 표기변형 인접 · 볼륨 하한/상한
        ok(R["totals"]["variant_loops"] == 2, "T5: 표기변형 인접(런닝화→러닝화 · 런닝화→런닝 화)을 2건으로 세지 않는다", R["totals"])
        ok(all(e["from_canonical"] != e["to_canonical"] for e in edges), "T5: 같은 canonical 인접이 엣지에 들어갔다")
        ok({"런닝화", "러닝화", "런닝 화"} <= set(nodes["러닝화"]["variants"].split(";")), "T5: 시드 표기변형이 한 그룹으로 묶이지 않았다",
           nodes.get("러닝화"))
        h = hubs["러닝화순위"]
        ok((h["volume_lo"], h["volume_hi"]) == ("1000", "1400"), "T5: 표기변형 그룹 볼륨 하한(최댓값)·상한(합)이 틀렸다", h)
        h = hubs["쿠션좋은러닝화"]
        ok((h["volume_lo"], h["volume_hi"]) == ("720", "720"), "T5: 같은 검색의 중복(지표 일치)을 상한에 이중 계상했다", h)
        ok(nodes["디시러닝화"]["volume_status"] == "not_returned", "요청했는데 미반환인 볼륨을 데이터 공백으로 남기지 않는다")
        ok("완전 중복 행 1행 합침" in out, "keyword_info 완전 중복 행을 합치지 않는다", out)

        # T8 — 두 분모 · no_brand · 미등록 브랜드 후보 · 허브는 논브랜드
        allr = [s for s in share if s["seed"] == "전체"]
        nb = next(s for s in allr if s["outcome"] == "no_brand")
        comp = next(s for s in allr if s["brand"] == "나이키")
        ok(nb["paths"] == "3" and nb["share_branded_paths"] == "", "T8: no_brand 행이 없거나 브랜드 도달 분모에 들어갔다", nb)
        ok(comp["share_all_paths"] == "0.25" and comp["share_branded_paths"] == "0.3077",
           "T8: 진행 경로 대비 · 브랜드 도달 경로 대비 두 분모가 아니다", comp)
        ok(any(c["token"] == "호카" for c in rows(o / f"brand_candidates_{CAT}.csv")), "T8: 미등록 브랜드(호카) 후보를 못 뽑는다")
        ok(all(x["node_class"] not in ("competitor", "brand_vs", "seed") for x in hubs.values()), "T8: 허브 표에 브랜드 · 시드 노드가 들어갔다")
        ok(hubs["러닝화순위"]["group"] == "leaking" and hubs["쿠션좋은러닝화"]["group"] == "contested",
           "허브 그룹 판정이 정의와 다르다", (hubs["러닝화순위"]["group"], hubs["쿠션좋은러닝화"]["group"]))
        ok(any(e["edge_type"] == "switch" for e in edges), "내 브랜드 → 경쟁 브랜드 인접(switch)을 못 잡는다")
        ok(R["totals"]["off_seed"] == 1 and R["totals"]["seed_terminal"] == 1, "off_seed · seed_terminal 을 분모에서 빼고 세지 않는다", R["totals"])
        vr = json.loads((o / f"volume_request_{CAT}.json").read_text(encoding="utf-8"))
        ok(vr["planned_cost"] == len(vr["keywords"]) > 0, "노드 볼륨 요청 목록의 계획 비용이 1 × M 이 아니다", vr)

        # 시드 표기 변경 — path_finder 가 시드를 다른 표기로 돌려주면 멈춘다
        rc, _ = run([f"{S}/make_leak_dict.py", "--gl", "kr", "--seeds", "런닝화", "--competitor", "나이키;nike", "-o", "nv.json"], t)
        run([f"{S}/record_call.py", "--ledger", "v.jsonl", "--tool", "path_finder", "--role", "main", "--seed", "런닝화",
             "--limit", "3", "--raw", "raw/pf_seed_variant.json"], t)
        rc, out = run([f"{S}/journey_leaks.py", "--ledger", "v.jsonl", "--dict", "nv.json", "--category", "v", "--out-dir", "ov"], t)
        ok(rc == 3 and "러닝화" in out, "시드 표기 변경(0경로)을 멈추고 규칙을 제안하지 않는다(종료 코드 3)", out)

        # ── STEP 6 리포트 — 후보 계산(brief) → 해석 파일 → 검토 기록 → 조립 (0.2.0 · 분석 계층: 한 단계 아래가 주인공)
        BLD, RES = f"{S}/build_leak_report.py", f"out/leak_result_{CAT}.json"
        AN = ROOT / "assets" / "fixtures" / "analysis.json"
        cmd = shell_split(doc_command("### STEP 6"))
        ok(cmd[1:3] == ["scripts/build_leak_report.py", "brief"], "STEP 6 첫 문서 명령이 brief 가 아니다", cmd)
        rc, out = run(cmd[1:], t)
        ok(rc == 0 and all((o / f).is_file() for f in ("brief.md", "facts.json", "candidates.json", "analysis.template.json")),
           "brief 가 해석 입력 · 사실 · 후보 · 작성 틀을 내지 않는다", out)
        K = json.loads((o / "candidates.json").read_text(encoding="utf-8")) if rc == 0 else []
        FJ = json.loads((o / "facts.json").read_text(encoding="utf-8")) if rc == 0 else {}
        kinds_by = {(k["name"], k["kind"]) for k in K}
        ok({("런닝화 순위", "leak"), ("아식스 젤카야노", "after_mine"), ("아식스 노바블라스트", "after_mine"), ("쿠션 좋은 런닝화", "no_brand"),
            ("디시 런닝화", "hold"), ("분석 키워드 바로 다음", "direct")} <= kinds_by and ("쿠션 좋은 런닝화", "leak") not in kinds_by,
           "여정 전체와 다르게 움직이는 자리 후보가 틀린다(경쟁 먼저 · 자사 검색 뒤 경쟁 · 브랜드 없이 끝남 · 자사 먼저 · 분석 키워드 바로 다음)", sorted(kinds_by))
        ok(K and all(k["strength"] == "낮음" and k["why_weak"] and k["id"].startswith("K") and k["facts"] for k in K),
           "작은 표본 · 요청 수만큼 돌아온 호출인데 후보의 근거 강도가 낮음이 아니다", K[:2])
        p2 = next((k[:-2] for k, v in FJ.items() if k.endswith("_N") and "런닝화 순위" in v["calc"]), "P?")
        ok(FJ.get(f"{p2}_COMP_PCT", {}).get("small_base") == 3 and FJ.get(f"{p2}_COMP_OF", {}).get("value") == "3개 중 2개"
           and FJ.get("T_COMP_PCT", {}).get("small_base") == 16 and FJ.get("T_COMP", {}).get("value") == 7 and FJ.get("T_MY", {}).get("value") == 5,
           "작은 분모 비율에 small_base 가 없거나 «N개 중 M개» 사실이 없다", {k: FJ.get(k) for k in (f"{p2}_COMP_PCT", f"{p2}_COMP_OF", "T_COMP_PCT")})
        brief = (o / "brief.md").read_text(encoding="utf-8") if rc == 0 else ""
        ok("주인공은 다음 검색 자리" in brief and "확인은 할 일이 아니다" in brief and "합쇼체" in brief and "닿지 않는다" in brief, "brief 에 해석 규칙이 없다")
        # 틀로는 조립하지 않는다
        rc, out = run([BLD, "assemble", RES, "--analysis", "out/analysis.template.json", "-o", "tpl_report.json"], t)
        ok(rc == 1 and not (t / "tpl_report.json").exists(), "작성 틀(analysis.template.json)을 그대로 조립했다", out[-300:])
        an = json.loads(AN.read_text(encoding="utf-8"))

        def assemble_with(mut, tag):
            bad = json.loads(json.dumps(an)); mut(bad)
            (t / f"{tag}.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
            return run([BLD, "assemble", RES, "--analysis", f"{tag}.json", "-o", f"{tag}_report.json"], t)
        k_hold = next((k["id"] for k in K if k["kind"] == "hold"), "K?")
        for tag, mut, want in (
                ("total_only", lambda b: [m.__setitem__("about", ["total"]) for m in b["messages"]], "주인공은 다음 검색 자리"),
                ("plain_end", lambda b: b["messages"][0].__setitem__("head", "«런닝화 순위» 검색 뒤에는 경쟁 브랜드에 먼저 닿는다"), "합쇼체"),
                ("cell_polite", lambda b: b["actions"][0].__setitem__("title", "«런닝화 순위» 검색용 비교 가이드를 제작합니다"), "명사형"),
                ("nofact", lambda b: b["support"].__setitem__(0, "«런닝화 순위»를 지난 경로는 {{F999}}였습니다."), "사실 목록에 없는 ID"),
                ("barenum", lambda b: b["messages"][0].__setitem__("head", "«런닝화 순위» 뒤 경쟁 먼저 비중은 66.7%입니다"), "사실 목록을 거치지 않은 숫자"),
                ("small_ratio", lambda b: b["support"].__setitem__(0, "«런닝화 순위»를 지난 경로의 {{%s_COMP_PCT}}가 경쟁 브랜드에 먼저 닿았습니다." % p2), "비율 대신"),
                ("chips", lambda b: b["support"].__setitem__(0, "여정 전체에서 경쟁 먼저는 {{T_COMP_PCT}}입니다."), "숫자 칩"),
                ("sales", lambda b: b["messages"][0].__setitem__("so_what", "순위 검색에서 경쟁 브랜드의 점유율이 높습니다 (가설)"), "판매 · 점유"),
                ("absent", lambda b: b["support"].__setitem__(0, "«런닝화 순위» 뒤에서는 자사에 닿지 않습니다."), "받은 경로 기준으로만"),
                ("broad", lambda b: b["support"].__setitem__(0, "«런닝화 순위»를 지난 경로는 대부분 경쟁 브랜드에 먼저 닿았습니다."), "표본이 작다"),
                ("one_denom", lambda b: b["support"].__setitem__(0, "브랜드에 닿은 경로 가운데 경쟁 먼저는 {{T_COMP_BR}}입니다."), "두 분모"),
                ("direction", lambda b: b["support"].__setitem__(0, "여정 전체에서 자사 먼저 {{T_MY}}가 경쟁 먼저보다 많습니다."), "방향어가 값과 다르다"),
                ("rank", lambda b: b["messages"][2].update(about=[k_hold], head="«디시 런닝화» 뒤에서 자사에 먼저 닿는 경로가 가장 많습니다"), "최댓값이 아니다"),
                ("check_task", lambda b: b["actions"][0].__setitem__("title", "«런닝화 순위» 검색 결과 확인"), "할 일이 아니다"),
                ("schedule", lambda b: b["actions"][0].__setitem__("expand", "다음 달 안에 자사 먼저 경로 발생"), "실행 시기"),
                ("dash", lambda b: b["messages"][0].__setitem__("head", "«런닝화 순위» 뒤 — 경쟁 브랜드에 먼저 닿습니다"), "줄표"),
                ("jargon", lambda b: b["messages"][0].__setitem__("so_what", "순위 검색이 누수 지점일 수 있습니다 (가설)"), "내부 말"),
                ("rhetoric", lambda b: b["messages"][0].__setitem__("so_what", "순위 검색에서 경쟁 브랜드에 뺏기고 있을 수 있습니다 (가설)"), "꾸미는 말"),
                ("nolabel", lambda b: b["messages"][0].__setitem__("so_what", "순위 검색이 중요합니다"), "(해석) 또는 (가설)"),
                ("sure", lambda b: b.__setitem__("lede", "경쟁 브랜드에 먼저 닿는 자리는 «런닝화 순위» 검색 뒤이므로 자사 비교 정보부터 채워야 합니다."), "가설로 쓴다"),
                ("unit", lambda b: b["support"].__setitem__(1, "자사 검색 바로 다음이 경쟁 브랜드 검색인 이음은 {{SW_N}}개입니다."), "단위를 또"),
                ("long", lambda b: b["messages"][0]["points"].__setitem__(0, "경쟁 브랜드에 먼저 닿습니다 " * 120), "글자 수"),
                ("badk", lambda b: b["messages"][0].__setitem__("about", ["K99"]), "잘못된 값"),
                ("badtarget", lambda b: b["actions"][0].__setitem__("target", "없는 자리"), "target")):
            rc, out = assemble_with(mut, tag)
            ok(rc == 1 and want in out and not (t / f"{tag}_report.json").exists(), f"assemble 이 «{want}» 위반을 막지 않는다({tag})", out[-300:])
        rc, out = run([BLD, "assemble", RES, "--analysis", str(AN), "-o", "report.json", "--require-review"], t)
        ok(rc == 1 and "PASS 기록이 없다" in out, "--require-review 인데 검토 기록 없이 조립했다", out)
        rc, out = run([BLD, "assemble", RES, "--analysis", str(AN), "-o", "report.json", "--estimate", "1789"], t)
        ok(rc == 0, "견본 해석(assets/fixtures/analysis.json)을 조립하지 못한다", out)
        rep = json.loads((t / "report.json").read_text(encoding="utf-8")) if rc == 0 else {"provenance": {"calls": []}, "sections": [{"blocks": []}]}
        ok([c["id"] for c in rep["provenance"]["calls"]] == ["C1", "C2", "C3", "C4", "C5"]
           and rep["provenance"]["calls"][2]["cost"] == 850, "provenance.calls 가 원장과 다르다", rep["provenance"]["calls"])
        rc, out = run([f"{S}/render_report.py", "report.json", "-o", "report.html"], t)
        ok(rc == 0 and "⚠" not in out, "report.json 이 렌더링 계약을 어기거나 경고를 낸다", out)
        ok("판정 전 초안" in rep.get("boundary", "") and (rep.get("meta") or {}).get("review") == "none"
           and "미기록" in json.dumps(rep["sections"][-1], ensure_ascii=False), "검토 기록이 없는데 «검토 전 초안» 표시 · 부록 검토 표가 없다", rep.get("boundary"))
        for b in consulting_problems(rep):
            ok(False, "컨설팅 한 장(0.2.0)", b)
        flow = next((b for b in rep["sections"][0]["blocks"] if b.get("type") == "chart"), {"data": {"nodes": [], "marks": []}})
        by_label = {n["label"]: n for n in flow["data"]["nodes"]}
        hubnode = by_label.get("런닝화 순위")
        ok(hubnode and any(m["node"] == hubnode["id"] and m["text"] == "A1" for m in flow["data"]["marks"]),
           "검색 순서 맵: 첫 할 일의 대상 자리 «런닝화 순위»에 A1 배지가 없다(배지는 해석의 actions.target 에서 온다)", flow["data"]["marks"])
        ok(any(m["text"] == "A2" and any(n["id"] == m["node"] and n["label"] == "아식스 젤카야노" for n in flow["data"]["nodes"]) for m in flow["data"]["marks"]),
           "검색 순서 맵: 둘째 할 일의 대상 자리 «아식스 젤카야노»에 A2 배지가 없다", flow["data"]["marks"])
        ok(hubnode and hubnode["count"] == 3 and sum(n["count"] for n in flow["data"]["nodes"] if n.get("parent") == "n0") == R["totals"]["outbound_paths"],
           "검색 순서 맵: 선 굵기(경로 수)가 집계와 다르다(뿌리 아래 합 = 진행 경로)", hubnode)
        ok(all(n.get("note", "").split(" · ")[0] in ("자사", "경쟁", "비교") for n in flow["data"]["nodes"] if n.get("group"))
           and all(k in flow["meta"]["limits"] for k in ("자사", "경쟁", "비교", "색 없음")),
           "검색 순서 맵: 색(group)의 뜻이 상자 글자 · 설명과 맞지 않는다", flow.get("meta"))
        pb = rep["sections"][0]["blocks"][1] if len(rep["sections"][0]["blocks"]) > 1 else {"data": {"labels": [], "values": []}}
        ok(dict(zip([x.split(" · ")[0] for x in pb["data"]["labels"]], pb["data"]["values"])).get("런닝화 순위") == 2 and len(pb["data"]["labels"]) == len(hubs),
           "핵심 그림 ②의 값이 자리 표(경쟁 먼저 경로 수)와 다르다", pb["data"])
        msgs = [b for b in rep["sections"][0]["blocks"] if b.get("type") == "message"]
        ok(len(msgs) == len(an["messages"]) and all(m.get("strength") == "낮음" and m.get("note") for m in msgs), "메시지의 근거 강도 · 메모가 후보에서 오지 않았다", [m.get("strength") for m in msgs])
        tasks = next((b for b in rep["sections"][0]["blocks"] if b.get("type") == "tasks"), {}).get("items") or []
        ok(tasks and "baseline" not in tasks[0]["kpi"] and tasks[0].get("keywords") == ["런닝화 순위"], "권고의 기준값 칸은 비워 둔다(사내 지표의 시험 전 값은 이 자료에 없다) · 검색어 칩이 틀렸다", tasks[:1])
        # 검토 기록 — 해석 파일 지문에 묶인다 · PASS 뒤에 고치면 무효 · 세 번째 REVISE 에서 멈춘다
        rc, out = run([BLD, "review-task", RES, "--analysis", str(AN)], t)
        task = (o / "review_task.md").read_text(encoding="utf-8") if rc == 0 else ""
        ok(rc == 0 and "쓰지 않은 검토자" in task and "T_COMP" in task and '"verdict"' in task and "두 분모" in task and "분모 3" in task
           and "런닝화 순위 → 나이키 페가수스" in task, "review-task 가 과제(기준 · 사실 · 자리 표 · 이음 · 해석)를 내지 않는다", out)
        run([BLD, "review", RES, "--analysis", str(AN), "--verdict", "PASS", "--by", "시험 검토자", "--date", "2026-11-28"], t)
        rc, out = run([BLD, "assemble", RES, "--analysis", str(AN), "-o", "report_ok.json", "--require-review"], t)
        ok_rep = json.loads((t / "report_ok.json").read_text(encoding="utf-8")) if rc == 0 else {}
        ok(rc == 0 and ok_rep.get("meta", {}).get("review") == "PASS" and "초안" not in ok_rep.get("boundary", "")
           and '"v": "시험 검토자"' in json.dumps(ok_rep, ensure_ascii=False), "PASS 기록이 있는데 통과로 조립되지 않는다", out)
        edited = json.loads(json.dumps(an)); edited["support"][0] += " "
        (t / "edited.json").write_text(json.dumps(edited, ensure_ascii=False), encoding="utf-8")
        rc, out = run([BLD, "assemble", RES, "--analysis", "edited.json", "-o", "edited_report.json", "--require-review"], t)
        ok(rc == 1, "PASS 뒤에 해석을 고쳤는데 통과로 남는다(검토가 해석 지문에 묶이지 않았다)", out)
        for _ in range(3):
            rc, out = run([BLD, "review", RES, "--analysis", "edited.json", "--verdict", "REVISE", "--by", "시험 검토자"], t)
        ok(rc == 3 and "세 번째 REVISE" in out, "세 번째 REVISE 에서 멈추지 않는다", out)
        # 견본 — 픽스처의 검토 기록(실제 쓰지 않은 검토자의 판정)이 해석 지문과 맞아야 통과로 조립되고, 견본은 지금 빌더 출력과 같아야 한다
        saved = json.loads((FIX / "report.expected.json").read_text(encoding="utf-8"))
        strip = lambda r: {k: v for k, v in r.items() if k != "provenance"}
        ex_args = [BLD, "assemble", RES, "--label", "러닝화", "--analysis", str(AN), "-o", "ex.json", "--estimate", "1789", "--subtitle-note", NOTE]
        fixrev = json.loads((FIX / "review.json").read_text(encoding="utf-8")) if (FIX / "review.json").is_file() else []
        mine = [r for r in fixrev if r.get("sha") == AG.sha_of(AN)]
        (o / "review.json").unlink()
        if fixrev:
            shutil.copyfile(FIX / "review.json", o / "review.json")
        ok(not fixrev or mine, "견본 해석(assets/fixtures/analysis.json)이 검토 기록(review.json)의 지문과 다르다 — 해석을 고쳤으면 다시 검토받는다")
        if mine and mine[-1]["verdict"] == "PASS":
            rc, out = run(ex_args + ["--require-review"], t)
            ok(rc == 0, "PASS 기록이 있는 견본 해석을 --require-review 로 조립하지 못한다", out)
        else:                                              # PASS 가 없으면 견본은 초안 표시가 붙은 것이어야 한다(스스로 PASS 를 적지 않는다)
            rc, out = run(ex_args + ["--require-review"], t)
            ok(rc == 1, "PASS 기록이 없는데 --require-review 로 조립된다", out)
            rc, out = run(ex_args, t)
            ok(rc == 0 and saved["meta"].get("review") != "PASS" and ("판정 전 초안" in saved.get("boundary", "") or "고쳐 쓰기 판정" in saved.get("boundary", "")),
               "검토 PASS 가 없는데 견본에 초안 표시가 없다", out)
        fresh = json.loads((t / "ex.json").read_text(encoding="utf-8")) if rc == 0 else {}
        ok(saved["meta"]["title"].startswith("러닝화 ") and CAT not in saved["meta"]["title"] and CAT in rep["meta"]["title"],
           "제목의 품목 이름: --label 을 주면 사람이 읽는 이름이, 없으면 파일 식별자가 나와야 한다(견본은 «러닝화»)", saved["meta"]["title"])
        ok(saved["meta"]["subtitle"].startswith(NOTE), "assets/fixtures/report.expected.json 부제에 합성 픽스처 표시가 없다", saved["meta"]["subtitle"])
        ok(rc == 0 and strip(fresh) == strip(saved), "assets/fixtures/report.expected.json 이 지금 빌더 · 픽스처 해석과 다르다 — 합성 기대 파일을 다시 만든다", out)

        # 경쟁 지형 모드(내 브랜드 없음)도 리포트까지 간다
        run([f"{S}/make_leak_dict.py", "--gl", "kr", "--seeds", "런닝화,러닝화 추천", "--competitor", "나이키;nike",
             "--competitor", "아디다스;adidas", "--variant", "런닝=러닝", "-o", "land.json"], t)
        rc, out = run([f"{S}/journey_leaks.py", "--ledger", "calls.jsonl", "--dict", "land.json", "--category", "land", "--out-dir", "ol"], t)
        rc2, out2 = run([BLD, "brief", "ol/leak_result_land.json"], t)
        LK = json.loads((t / "ol" / "candidates.json").read_text(encoding="utf-8")) if rc2 == 0 else []
        LF = json.loads((t / "ol" / "facts.json").read_text(encoding="utf-8")) if rc2 == 0 else {}
        ok(rc2 == 0 and "T_MY" not in LF and not any(k["kind"] in ("hold", "after_mine") for k in LK), "경쟁 지형 모드인데 자사 사실 · 자사 후보가 나왔다", out2)
        (t / "land_an.json").write_text(json.dumps(mini_analysis(LK), ensure_ascii=False), encoding="utf-8")
        rc2, out2 = run([BLD, "assemble", "ol/leak_result_land.json", "--analysis", "land_an.json", "-o", "land_r.json"], t)
        rc3, out3 = run([f"{S}/render_report.py", "land_r.json", "-o", "land.html"], t)
        ok(rc == rc2 == rc3 == 0 and "⚠" not in out3, "경쟁 지형 모드에서 리포트까지 가지 않는다", out + out2 + out3)
        if rc2 == 0:
            for b in consulting_problems(json.loads((t / "land_r.json").read_text(encoding="utf-8"))):
                ok(False, "경쟁 지형 모드 컨설팅 한 장", b)
        ok(all(h["group"] != "winning" for h in rows(t / "ol" / "leak_hubs_land.csv")), "내 브랜드 없이 winning 그룹이 나왔다")

        # 별칭 대조 통합 (0.1.1 P0 회귀) — 혼합 별칭 공백 변형이 경쟁 노드 · 누수 엣지가 되고, 경계로 뺀 노드는 경고 · 반대 근거에 뜬다
        (t / "raw" / "pf_alias.json").write_text(json.dumps({
            "request_detail": {"keyword": "정수기", "gl": "kr", "limit": 10, "time_point": "curr"},
            "cost_detail": {"total_cost": 370, "unit": "unique_keywords", "input_count": 8},
            "data": [["정수기", "얼음정수기 비교", "sk 매직 얼음정수기"], ["정수기", "얼음정수기 비교", "SK매직 정수기"],
                     ["정수기", "hp 정수기"], ["정수기", "php 정수기", "쿠쿠 정수기"], ["정수기", "얼음정수기 비교", "hp코리아 정수기"]]},
            ensure_ascii=False), encoding="utf-8")
        run([f"{S}/make_leak_dict.py", "--gl", "kr", "--seeds", "정수기", "--my", "HP코리아;HP;에이치피",
             "--competitor", "SK매직", "--competitor", "쿠쿠", "--category-terms", "정수기", "-o", "al.json"], t)
        run([f"{S}/record_call.py", "--ledger", "al.jsonl", "--tool", "path_finder", "--role", "main", "--seed", "정수기",
             "--limit", "10", "--raw", "raw/pf_alias.json"], t)
        rc, out = run([f"{S}/journey_leaks.py", "--ledger", "al.jsonl", "--dict", "al.json", "--category", "al", "--out-dir", "oa"], t)
        ok(rc == 0, "별칭 회귀 픽스처에서 journey_leaks 비정상 종료", out)
        if rc == 0:
            an = {n["canonical"]: n for n in rows(t / "oa" / "leak_nodes_al.csv")}
            ok(an["sk매직얼음정수기"]["node_class"] == "competitor" and an["sk매직얼음정수기"]["brand"] == "SK매직",
               "P0 회귀: `sk 매직 얼음정수기`가 SK매직 경쟁 노드가 아니다", an.get("sk매직얼음정수기"))
            ae = [(e["from_canonical"], e["to_canonical"], e["edge_type"], e["path_count"]) for e in rows(t / "oa" / "leak_edges_al.csv")]
            ok(("얼음정수기비교", "sk매직얼음정수기", "leak", "1") in ae and ("얼음정수기비교", "sk매직정수기", "leak", "1") in ae,
               "P0 회귀: 얼음정수기 비교 → SK매직 누수 엣지가 없다", ae)
            ah = {h["canonical"]: h for h in rows(t / "oa" / "leak_hubs_al.csv")}
            ok("sk매직얼음정수기" not in ah, "P0 회귀: 경쟁 브랜드 노드가 허브(미확보 기회)로 올라갔다", list(ah))
            AR = json.loads((t / "oa" / "leak_result_al.json").read_text(encoding="utf-8"))
            ok([(m["canonical"], m["brand"]) for m in AR["alias_misses"]] == [("php정수기", "HP코리아")],
               "별칭 누락 검사가 경계로 뺀 노드만 정확히 내놓지 않는다", AR.get("alias_misses"))
            ok(any("별칭 누락 의심" in w for w in AR["warnings"]) and "별칭 누락 의심" in out, "별칭 누락 의심 경고가 출력 · 결과에 없다", out)
            rc, out = run([BLD, "brief", "oa/leak_result_al.json"], t)
            AK = json.loads((t / "oa" / "candidates.json").read_text(encoding="utf-8")) if rc == 0 else []
            (t / "al_an.json").write_text(json.dumps(mini_analysis(AK), ensure_ascii=False), encoding="utf-8")
            rc, out = run([BLD, "assemble", "oa/leak_result_al.json", "--analysis", "al_an.json", "-o", "al_r.json"], t)
            rc2, out2 = run([f"{S}/render_report.py", "al_r.json", "-o", "al.html"], t)
            ok(rc == rc2 == 0 and "별칭 누락 의심" in (t / "al_r.json").read_text(encoding="utf-8"),
               "리포트 위험에 별칭 누락 의심이 없다", out + out2)

    # 견본 리포트
    rc, out = run([f"{S}/render_report.py", str(ROOT / "assets" / "report.example.json"), "--check"], ROOT)
    ok(rc == 0 and "⚠" not in out, "assets/report.example.json 이 렌더링 계약을 어기거나 경고를 낸다", out)
    rc, out = run([f"{S}/render_report.py", str(FIX / "report.expected.json"), "--check"], ROOT)
    ok(rc == 0 and "⚠" not in out, "assets/fixtures/report.expected.json 이 렌더링 계약을 어기거나 경고를 낸다", out)
    # 실측 견본 — 이 스킬의 것 · 실측 예시 표시 · 검토 통과본 · 싣지 않는 문자열 없음
    ex_txt = (ROOT / "assets" / "report.example.json").read_text(encoding="utf-8")
    ex = json.loads(ex_txt)
    ok(ex["meta"].get("skill") == "find-journey-leaks" and "실측 예시" in ex["meta"].get("subtitle", ""),
       "assets/report.example.json 이 이 스킬의 실측 예시가 아니다(meta.skill · 부제)", ex["meta"])
    ok(ex["meta"].get("review") == "PASS" and "판정 전 초안" not in ex_txt and "고쳐 쓰기 판정" not in ex.get("boundary", ""),
       "assets/report.example.json 에 초안 표시가 남아 있다", ex.get("boundary"))
    banned = [w for w in ("합성", "used_credits", "monthly_used", "user_type", "LM-API-KEY", "/Users/", "99_Scratch", "운영 서버", "dev") if w in ex_txt]
    ok(not banned, "assets/report.example.json 에 싣지 않는 문자열이 있다", banned)
    # 화면 어휘(consulting-voice.md §2) — 렌더한 견본의 보이는 글자에 업무 말이 아닌 낱말이 없다(검토 기록 메모는 원문 기록이라 뺀다)
    import html as _html
    with tempfile.TemporaryDirectory() as td:
        rc, out = run([f"{S}/render_report.py", str(ROOT / "assets" / "report.example.json"), "-o", str(pathlib.Path(td) / "ex.html")], ROOT)
        page = (pathlib.Path(td) / "ex.html").read_text(encoding="utf-8") if rc == 0 else ""
    vis = _html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S)))
    for r_ in (b.get("rows") or [] for s_ in ex.get("sections") or [] for b in s_.get("blocks") or [] if b.get("caption", "").startswith("독립 검토")):
        for row in r_:
            vis = vis.replace(_html.unescape(str(row.get("v") or "")), "")
    words = [w for w in ("몫", "이음", "자리", "닿", "진행 경로", "해석 단계") if w in vis]
    ok(rc == 0 and not words, "렌더한 견본의 화면 글자에 업무 말이 아닌 낱말이 있다(consulting-voice.md §2)", words or out[-300:])
    for line in ("문안 길이 초과", "thesis 없음", "⚠"):
        ok(line not in out, f"견본 렌더 출력에 «{line}»이 있다(consulting-voice.md)", out[-300:])

    if fails:
        print(f"selftest_leaks 실패 {len(fails)}건")
        for what, detail in fails:
            print(f"  ✗ {what}")
            if detail:
                print(f"      {detail[:300]}")
        return 1
    print("selftest_leaks 통과 — 예시 명령 · T5 · T7 · T8 · 별칭 대조(0.1.1 P0) · 브랜드 시드 · 시드 표기 변경 · 예산 게이트 · 후보 계산 · 해석 검사 · 검토 지문 · 컨설팅 한 장 · 견본 = 빌더 출력 · 컬럼 대조 (API 호출 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
