#!/usr/bin/env python3
"""이 스킬 고유 스크립트의 계약 검증 — SKILL.md 의 예시 흐름과 컬럼 · 키 목록이 실제 출력과 맞는지 본다.

합성 자료(assets/fixtures)만 쓴다. 네트워크 · API 호출 · 크레딧이 없다. 설정과 실행 기록은 임시 폴더에만 쓴다.

    python3 scripts/selftest_context.py        # 스킬 폴더에서 실행 (scripts/selftest.py 가 함께 돌린다)
"""
import csv, json, os, pathlib, re, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
FX = SKILL / "assets" / "fixtures"
SYNTH_NOTE = "합성 픽스처 예시(assets/fixtures) · 실제 시장 값 아님"       # 합성 자료로 조립한 리포트(report.expected.json)에만 쓴다
EXAMPLE_BANNED = ("합성 픽스처", "합성 자료", "초안", "used_credits", "monthly_used", "user_type", "/Users/", "99_Scratch", "운영 서버", "Bearer ", "api_key")
FAKE_KEY = "SELFTEST-NOT-A-REAL-KEY"


def doc_lists():
    """SKILL.md «산출물» 코드 블록의 `파일명` + 들여쓴 컬럼 줄 → {파일명: [컬럼]}."""
    out, cur = {}, None
    for ln in (SKILL / "SKILL.md").read_text(encoding="utf-8").splitlines():
        if re.fullmatch(r"[a-z_]+\.(csv|jsonl?)", ln.strip()) and not ln.startswith(" "):
            cur = ln.strip(); out[cur] = []
        elif cur and re.fullmatch(r"\s{2}[a-z][a-z0-9_,\s]+", ln):
            out[cur] += [c.strip() for c in ln.split(",") if c.strip()]
        elif cur and not ln.strip():
            cur = None
    return out


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    fails = []
    ok = lambda cond, name, detail="": fails.append((name, str(detail)[-300:])) if not cond else None

    with tempfile.TemporaryDirectory() as td:
        ws = pathlib.Path(td)
        env = {k: v for k, v in os.environ.items() if k not in ("LM_API_BASE", "LM_API_KEY")}
        env.update(PYTHONIOENCODING="utf-8", LM_COLLECT_FIXTURES=str(FX), LM_CONFIG_DIR=str(ws / "conf"), LM_API_KEY=FAKE_KEY)

        def run(script, *args, e=None):
            p = subprocess.run([sys.executable, str(HERE / script), *args], cwd=ws, env=e or env, capture_output=True,
                               text=True, encoding="utf-8", errors="replace")
            return p.returncode, p.stdout + p.stderr

        # ── STEP 0 설정
        rc, out = run("collect.py", "status")
        ok(rc == 2 and "온보딩" in out, "status: 설정이 없으면 종료 코드 2 로 온보딩을 알린다", out)
        rc, out = run("collect.py", "setup", "--source", "api", "--base", "http://api.example.com", "--budget", "3000")
        ok(rc != 0 and "https" in out, "setup: https 가 아닌 서버 주소를 거부한다", out)
        rc, out = run("collect.py", "setup", "--source", "api", "--base", "https://api.example.com", "--gl", "kr", "--lang", "kr",
                      "--limit", "14", "--budget", "3000")
        st = ws / "work/read-search-context/settings.json"
        ok(rc == 0 and st.is_file() and "api.example.com" in out, "setup: 설정을 저장하고 호스트를 다시 보여 준다", out)
        ok(FAKE_KEY not in out and (not st.is_file() or FAKE_KEY not in st.read_text(encoding="utf-8")), "setup: 키를 화면 · 설정에 쓰지 않는다", out)
        ok((ws / "conf/api-base").is_file(), "setup: 서버 주소는 사용자 설정 폴더에 둔다(스킬 폴더 아님)")

        # 주소 · 키 찾는 순서 — 저장한 값이 먼저 · 환경변수 호스트가 다르면 멈춘다
        env2 = dict(env, LM_API_BASE="https://other-server.example.net", LM_API_KEY="SELFTEST-OTHER-KEY")
        rc, out = run("collect.py", "status", e=env2)
        ok(rc == 3 and "api.example.com" in out and "other-server.example.net" in out, "status: 저장한 주소와 환경변수 주소가 다르면 두 호스트를 보여 주고 종료 코드 3", out)
        ok("키: 있음 (사용자 설정 폴더)" not in out and "키: 있음 (환경변수)" in out, "status: 저장한 키가 없으면 환경변수 키를 쓰고 읽은 곳을 적는다", out)
        ok("다른 곳에서 읽었다" in out or "읽었다" in out, "status: 주소와 키를 읽은 곳이 다르면 알린다", out)
        rc, out = run("collect.py", "init", "--seed", "캠핑의자", e=env2)
        rx = pathlib.Path(out.strip().splitlines()[-1]) if rc == 0 else ws / "none"
        rc, out = run("collect.py", "seed", "--run", str(rx), e=env2)
        ok(rc == 5 and not (rx / "calls.jsonl").is_file(), "seed: 주소가 엇갈리면 부르기 전에 종료 코드 5 로 멈춘다", out)
        (ws / "conf/api-key").write_text("SELFTEST-SAVED-KEY\n", encoding="utf-8")
        rc, out = run("collect.py", "setup", "--source", "api", "--base", "https://api.example.com", "--gl", "kr", "--lang", "kr",
                      "--limit", "14", "--budget", "3000", "--override-env", e=env2)
        ok(rc == 0 and "사용자 설정 폴더" in out and "다른 키" in out and "SELFTEST" not in out, "setup --override-env: 확인한 환경변수 호스트를 넘기고 저장한 키를 먼저 쓴다", out)
        rc, out = run("collect.py", "seed", "--run", str(rx), e=env2)
        ok(rc == 0, "seed: 사용자가 확인한 환경변수 호스트면 진행한다", out)
        rc, out = run("collect.py", "status", e=dict(env2, LM_API_BASE="https://third.example.org"))
        ok(rc == 3 and "third.example.org" in out, "status: 환경변수 호스트가 바뀌면 다시 멈춘다", out)
        rc, out = run("collect.py", "status", e=dict(env2, LM_API_BASE="https://api.example.com/"))
        ok(rc == 0, "status: 같은 호스트면 멈추지 않는다", out)
        (ws / "conf/api-key").unlink()
        rc, out = run("collect.py", "setup", "--source", "api", "--base", "https://api.example.com", "--gl", "kr", "--lang", "kr",
                      "--limit", "14", "--budget", "3000")

        # ── STEP 1 견적 · 실행 기록 · 시드 확인
        rc, out = run("collect.py", "quote", "--limit", "100", "--serp", "18")
        ok(rc == 0 and "4342" in out and "상한이 아니다" in out and "월별 검색량" in out, "quote: 문서의 계산 예(4,342 · 월별 검색량 포함)와 같고 상한이 아님을 밝힌다", out)
        rc, out = run("collect.py", "quote", "--limit", "30", "--serp", "18", "--budget", "2000")
        ok(rc == 0 and "최대 33개" in out, "quote --budget: 관측 r 1.40 에서도 상한 안에 드는 경로 수를 낸다", out)
        rc, out = run("collect.py", "init", "--seed", "캠핑의자", "--gl", "xx", "--budget", "100")
        ok(rc != 0, "init: 모르는 국가를 거부한다", out)
        rc, out = run("collect.py", "init", "--seed", "캠핑의자", "--request", "캠핑의자 앞뒤로 뭘 검색해?")
        r = pathlib.Path(out.strip().splitlines()[-1]) if rc == 0 else ws / "none"
        ok(rc == 0 and (r / "request.json").is_file(), "init: 실행 폴더와 request.json 을 만든다", out)
        rc, out = run("collect.py", "seed", "--run", str(r))
        ok(rc == 0 and "표기가 요청과 다르다" in out, "seed: 응답 표기가 요청과 다르면 경고한다", out)

        # ── STEP 2 경로 · 검색량 · 원장
        rc, out = run("collect.py", "paths", "--run", str(r))
        ok(rc == 0 and "절단" in out and "890" in out, "paths: 받은 경로 수 = limit 이면 절단을 알린다(T7)", out)
        rc, out = run("collect.py", "volumes", "--run", str(r))
        ok(rc == 0 and (r / "raw/metrics.json").is_file(), "volumes: 검색량 원본을 한 파일로 저장한다", out)
        led = [json.loads(x) for x in (r / "calls.jsonl").read_text(encoding="utf-8").splitlines()] if (r / "calls.jsonl").is_file() else []
        ok([c["cost"] for c in led] == [1, 890, 21], "원장: 호출마다 cost_detail 실측을 적는다", led)

        # ── STEP 3 집계
        rc, out = run("context_paths.py", "--paths", str(r / "raw/path.json"), "--seed", "캠핑의자", "--metrics", str(r / "raw/metrics.json"),
                      "--limit", "14", "--out-dir", str(r / "out"))
        ok(rc == 0 and "표기변형 인접 2건" in out, "context_paths: 표기변형 인접을 세지 않고 건수를 적는다(T5)", out)
        docs = doc_lists()
        for name in ("context_edges.csv", "context_nodes.csv", "representative_paths.csv", "serp_targets.csv", "trend_targets.csv"):
            f = r / "out" / name
            head = next(csv.reader(open(f, encoding="utf-8-sig"))) if f.is_file() else []
            ok(head == docs.get(name), f"{name}: 컬럼이 SKILL.md 목록과 같다", f"문서 {docs.get(name)} · 실제 {head}")
        sm = json.loads((r / "out/context_summary.json").read_text(encoding="utf-8")) if (r / "out/context_summary.json").is_file() else {}
        ok(list(sm) == docs.get("context_summary.json"), "context_summary.json: 키가 SKILL.md 목록과 같다", list(sm))
        ok(sm.get("truncated") is True and sm.get("seed_paths") == 12 and sm.get("off_seed_paths") == 1 and sm.get("volume_missing") == 1
           and sm.get("actual_cost") == sm.get("formula_cost") == 890, "context_summary: 절단 · 시드 경로 · 공백 · 비용 대조", sm)
        nodes = {n["canonical"]: n for n in csv.DictReader(open(r / "out/context_nodes.csv", encoding="utf-8-sig"))} if (r / "out/context_nodes.csv").is_file() else {}
        ok((nodes.get("캠핑의자수리") or {}).get("volume_avg") == "" and (nodes.get("캠핑의자수리") or {}).get("volume_label") == "[데이터 공백]",
           "검색량 없는 검색어를 0 으로 바꾸지 않고 비운다", nodes.get("캠핑의자수리"))
        seed = nodes.get("캠핑의자") or {}
        ok(seed.get("volume_avg") == "74000" and seed.get("volume_avg_upper") == "83900" and seed.get("volume_label") == "[추정]",
           "표기 묶음의 검색량은 하한 · 상한을 함께 두고 [추정]으로 적는다", seed)
        ok(seed.get("google_avg") == "13320" and seed.get("naver_avg") == "60680" and seed.get("google_share") == "18.0",
           "한국 검색어 표에 하한 행의 구글 · 네이버 값과 구글 비중이 있다", {k: seed.get(k) for k in ("google_avg", "naver_avg", "google_share")})
        edges = list(csv.DictReader(open(r / "out/context_edges.csv", encoding="utf-8-sig"))) if (r / "out/context_edges.csv").is_file() else []
        top = next((e for e in edges if e["position"] == "post_seed" and e["depth"] == "1"), {})
        ok(top.get("to_canonical") == "캠핑의자추천" and top.get("path_count") == "5" and top.get("stem_count") == "3",
           "시드 바로 뒤 이음에 경로 수와 줄기 수가 함께 붙는다", top)
        ok(not any(e["from_canonical"] == e["to_canonical"] for e in edges), "같은 묶음끼리의 이음이 없다")

        # 시드 표기 변경 → 멈춤 → 규칙으로 통과
        sv = ws / "sun.json"
        sv.write_text(json.dumps({"request_detail": {"limit": 5}, "data": [["썬크림", "썬크림 추천"], ["썬크림", "썬스틱"]]}, ensure_ascii=False), encoding="utf-8")
        rc, out = run("context_paths.py", "--paths", str(sv), "--seed", "선크림", "--out-dir", str(ws / "sun"))
        ok(rc == 3 and "썬" in out and "--rules" in out, "시드 표기가 바뀌면 종료 코드 3 으로 멈추고 치환 규칙을 제안한다", out)
        rc, out = run("context_paths.py", "--paths", str(sv), "--seed", "선크림", "--rules", '{"썬":"선"}', "--out-dir", str(ws / "sun"))
        ok(rc == 0 and "절단 아님" in out, "치환 규칙(인라인 JSON)을 주면 집계한다", out)

        # 맥락 — 브랜드 표시 · 빈 칸은 건너뛴다
        ctx = ws / "context.json"
        ctx.write_text(json.dumps({"brands": {"ours": ["헬리녹스"], "competitors": ["⬜ 경쟁 브랜드", "콜맨"]}}, ensure_ascii=False), encoding="utf-8")
        rc, out = run("context_paths.py", "--paths", str(r / "raw/path.json"), "--seed", "캠핑의자", "--context", str(ctx), "--out-dir", str(ws / "ctx"))
        b = {n["canonical"]: n["brand"] for n in csv.DictReader(open(ws / "ctx/context_nodes.csv", encoding="utf-8-sig"))} if rc == 0 else {}
        ok(b.get("헬리녹스체어원") == "ours" and b.get("콜맨릴렉스체어") == "competitor" and b.get("캠핑의자") == "", "맥락 파일의 브랜드를 표시하고 빈 칸은 건너뛴다", b)
        rc, out = run("context_paths.py", "--paths", str(r / "raw/path.json"), "--seed", "캠핑의자", "--context", str(SKILL / "assets/context.starter.json"), "--out-dir", str(ws / "ctx2"))
        b2 = {n["brand"] for n in csv.DictReader(open(ws / "ctx2/context_nodes.csv", encoding="utf-8-sig"))} if rc == 0 else {"?"}
        ok(b2 == {""}, "채우지 않은 맥락 견본으로는 브랜드 표시가 생기지 않는다", b2)

        # ── STEP 3.5 작년 같은 시기와 비교
        rc, out = run("collect.py", "monthly", "--run", str(r), "--targets", str(r / "out/trend_targets.csv"))
        ok(rc == 0 and "캠핑의자 수리" in out and "캠핑 의자" in out, "monthly: 돌아오지 않은 검색어 · 요청하지 않은 표기 행을 알린다", out)
        mt = json.loads((r / "out/monthly_targets.json").read_text(encoding="utf-8")) if (r / "out/monthly_targets.json").is_file() else {}
        ok(mt and "캠핑 의자" not in {x["keyword"] for x in mt.get("data", [])} and len(mt.get("data", [])) == 8,
           "monthly: 요청한 검색어 행만 집계용 파일로 쓴다(요청하지 않은 표기 행 제외 · T5)", [x["keyword"] for x in mt.get("data", [])])
        rc, out = run("check_refmonth.py", str(r / "out/monthly_targets.json"), "--queried-at", "2026-11-25", "--json")
        (r / "out/refmonth.json").write_text(out, encoding="utf-8")
        rm = json.loads(out) if rc == 0 else {}
        ok(rm.get("data_ref_month") == "2026-10" and rm.get("lag_months") == 1 and rm.get("last_month_suspect") == 1,
           "check_refmonth: 기준월 · 지연 · 최신 달 미완결 의심을 읽는다(T1 · T2)", rm)
        rc, out = run("trend_yoy.py", str(r / "out/monthly_targets.json"), "-o", str(r / "out/trend.csv"), "--gate", "3000")
        tr = {x["keyword"]: x for x in csv.DictReader(open(r / "out/trend.csv", encoding="utf-8-sig"))} if rc == 0 else {}
        ok(tr.get("접이식 의자", {}).get("yoy") == "" and tr.get("캠핑의자", {}).get("last_month_flag") and "게이트 미만 1행" in out,
           "trend_yoy: 결측 월은 계산 불가(T6) · 최신 달 미완결 표시(T2) · 게이트 미만(T4)", out[-200:])

        # ── STEP 4 검색 결과 화면
        rc, out = run("collect.py", "serp", "--run", str(r), "--targets", str(r / "out/serp_targets.csv"))
        ok(rc == 0 and "저장본 없음" in out, "serp: 저장본 없는 대상을 공백으로 알린다", out)
        rc, out = run("serp_evidence.py", "--targets", str(r / "out/serp_targets.csv"), "--serp-dir", str(r / "raw/serp"), "--out", str(r / "out/evidence.json"))
        ev = json.loads((r / "out/evidence.json").read_text(encoding="utf-8")) if rc == 0 else []
        ok(ev and list(ev[0]) == docs.get("evidence.json"), "evidence.json: 키가 SKILL.md 목록과 같다", list(ev[0]) if ev else out)
        stc = [e["status"] for e in ev]
        ok(stc.count("ok") == 8 and stc.count("no_snapshot") == 2, "evidence: 저장본 있음 8 · 없음 2", stc)
        ok(ev and len(ev[0]["aio"]) == 4 and ev[0]["collected_at"], "AI 개요의 문단 · 목록 · 목록 안의 목록을 모두 읽고 수집일을 남긴다", ev[0] if ev else "")
        led = [json.loads(x) for x in (r / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
        ok(list(led[0]) == docs.get("calls.jsonl"), "calls.jsonl: 키가 SKILL.md 목록과 같다", list(led[0]))
        ok(sum(c["cost"] for c in led) == 1001 and [c["status"] for c in led].count("no_snapshot") == 2, "원장: 누적 1,001(월별 검색량 9행 포함) · 저장본 없는 호출은 비용 0", led[-3:])
        blob = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in r.rglob("*") if p.is_file())
        ok(FAKE_KEY not in blob and "LM-API-KEY" not in blob, "실행 폴더 어디에도 키 · 요청 헤더가 없다")

        # 예산 가드 — 계획이 남은 예산을 넘으면 부르지 않는다 · 남은 예산만큼만 serp
        rc, out = run("collect.py", "init", "--seed", "캠핑의자", "--budget", "30")
        r2 = pathlib.Path(out.strip().splitlines()[-1])
        rc, out = run("collect.py", "paths", "--run", str(r2))
        ok(r2 != r, "init: 같은 초에 다시 만들어도 앞 실행 폴더를 덮지 않는다", r2)
        ok(rc == 4 and "예산 가드" in out and not (r2 / "raw/path.json").is_file(), "paths: 계획이 남은 예산을 넘으면 부르지 않는다(종료 코드 4)", out)
        rc, out = run("collect.py", "serp", "--run", str(r2), "--targets", str(r / "out/serp_targets.csv"))
        ok(rc == 0 and "3/10" in out and len(list((r2 / "raw/serp").glob("*.json"))) == 3, "serp: 남은 예산만큼만 부르고 못 부른 대상을 알린다", out)

        # 커넥터 원본 넣기
        rc, out = run("collect.py", "ingest", "--run", str(r2), "--tool", "path_finder", "--file", str(sv), "--params", "seed=선크림")
        ok(rc != 0 and "--cost" in out, "ingest: 비용을 모르면 0 으로 채우지 않고 멈춘다", out)
        rc, out = run("collect.py", "ingest", "--run", str(r2), "--tool", "path_finder", "--file", str(sv), "--params", "seed=선크림", "--cost", "1", "--expect", "9")
        ok(rc != 0 and "기대" in out, "ingest: 건수가 다르면 넣지 않는다", out)
        rc, out = run("collect.py", "ingest", "--run", str(r2), "--tool", "path_finder", "--file", str(sv), "--params", "seed=선크림", "--cost", "1", "--expect", "2")
        ok(rc == 0 and (r2 / "raw/path.json").is_file(), "ingest: 건수가 맞으면 원본과 원장에 넣는다", out)

        # ── STEP 5 · 6 해석 입력 · 조립 · 렌더 · 맵
        rc, out = run("build_report.py", "brief", "--run", str(r))
        ok(rc == 0 and all((r / "out" / f).is_file() for f in ("brief.md", "facts.json", "analysis.template.json")), "brief: 해석 입력 · 사실 목록 · 작성 틀을 낸다", out)
        an = json.loads((FX / "analysis.json").read_text(encoding="utf-8"))
        bad = json.loads(json.dumps(an))
        bad["paths"][0]["evidence"] = ["E99-1"]; bad["actions"] = bad["actions"][:2]; bad["summary"]["counter"] = ""
        (ws / "bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        rc, out = run("build_report.py", "assemble", "--run", str(r), "--analysis", str(ws / "bad.json"), "-o", str(r / "bad_report.json"))
        ok(rc == 1 and "E99-1" in out and "3~5" in out and "counter" in out and not (r / "bad_report.json").is_file(),
           "assemble: 없는 근거 번호 · 실행 카드 부족 · 반대 근거 없음을 거부한다", out)
        dup = json.loads(json.dumps(an)); dup["summary"]["findings"][0] += " 시드를 지나는 경로는 {{F3}}개다."
        (ws / "dup.json").write_text(json.dumps(dup, ensure_ascii=False), encoding="utf-8")
        rc, out = run("build_report.py", "assemble", "--run", str(r), "--analysis", str(ws / "dup.json"), "-o", str(r / "dup_report.json"))
        ok(rc == 1 and "단위" in out, "assemble: 사실 ID 뒤에 단위를 또 쓰면 멈춘다(«100개 개» 방지)", out)
        js = json.loads(json.dumps(an)); js["summary"]["findings"][0] += " 시드 검색량은 {{F7}}로 적다."
        (ws / "josa.json").write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
        rc, out = run("build_report.py", "assemble", "--run", str(r), "--analysis", str(ws / "josa.json"), "-o", str(r / "josa_report.json"))
        ok(rc == 1 and "{{F7}}으로" in out, "assemble: «건» 뒤 «로»를 «으로»로 고치라고 멈춘다", out)
        td = json.loads(json.dumps(an)); td["actions"][0]["title"] = ""; td["actions"][1]["keywords"] = ["받은 경로에 없는 검색어"]
        td["actions"][2]["title"] = "검색량 1,234건 갈래에 글을 쓴다"; td["actions"][0].pop("rank_reason")
        td["lede"] = "첫 문장이다. 두 번째 문장이다."; td["messages"][0]["so_what"] = "추천이 중요하다"; td["implication"]["html"] = "추천 단계가 중요하다"; td["actions"][1]["title"] = "12월 안에 랜딩 페이지를 만든다"; td["headings"]["purpose"] = ""; td["branches"].pop("B2")
        (ws / "todo.json").write_text(json.dumps(td, ensure_ascii=False), encoding="utf-8")
        rc, out = run("build_report.py", "assemble", "--run", str(r), "--analysis", str(ws / "todo.json"), "-o", str(r / "todo_report.json"))
        ok(rc == 1 and "A1.title" in out and "받은 경로에 없는 검색어" in out and "A3.title" in out and "rank_reason" in out
           and "lede" in out and "headings.purpose" in out and "branches" in out and "실행 시기" in out
           and "so_what" in out and "타당합니다" in out,
           "assemble: 할 일 제목 · 검색어 · 순서 이유 · 결론 한 문장 · 필수 헤딩 · 갈래 문장이 빠지거나 틀리면 멈춘다", out)
        ok(json.loads((r / "out/facts.json").read_text(encoding="utf-8")).get("F17", {}).get("unit") == "개", "facts: 창을 옮기면 방향이 바뀌는 검색어 수(F17)가 있다")
        ok("캠핑 의자" in (nodes.get("캠핑의자") or {}).get("variants", "") or "캠핑 의자" in seed.get("variants", ""), "검색어 표의 묶인 표기에 검색량 응답 표기도 보인다", seed.get("variants"))
        facts = json.loads((r / "out/facts.json").read_text(encoding="utf-8")) if (r / "out/facts.json").is_file() else {}
        ok(facts.get("B1V", {}).get("value") == 12100, "facts: 갈래 검색량 사실(B1V)이 있다", facts.get("B1V"))
        ok(facts.get("B1G", {}).get("value") == "25.0%" and facts.get("B1G", {}).get("num") == 25.0 and facts.get("B1G", {}).get("unit") == "%",
           "facts: 갈래 구글 비중 사실(B1G)이 있다 — 비율은 소수 한 자리 글자로 싣는다", facts.get("B1G"))
        ok(all(re.fullmatch(r"[+-]?\d[\d,]*\.\d%", str(v_["value"])) for v_ in facts.values() if v_.get("unit") == "%"),
           "facts: 비율 표기가 한 가지다(소수 한 자리 · 증감률은 부호)", {k_: v_["value"] for k_, v_ in facts.items() if v_.get("unit") == "%"})
        ok(facts.get("B1C1N", {}).get("unit") == "개" and "B1C1S" in facts and "F19" in facts and "F20" in facts,
           "facts: 다음 검색 바로 뒤 연결의 경로 수 · 흐름 수와 흐름이 하나인 다음 검색 수가 있다", [k_ for k_ in facts if "C" in k_[1:]][:6])
        ok(all(f"{p_}Z" in facts and f"{p_}ZS" in facts and "→" in facts[f"{p_}Z"]["calc"] for p_ in ("P1",)),
           "facts: 대표 경로의 가장 약한 연결(경로 수 · 흐름 수)이 있다", facts.get("P1Z"))
        ok(any(re.fullmatch(r"T\d+Y", k_) for k_ in facts), "facts: 열두 달 전년비(T…Y)가 있다")
        ok(facts.get("A1E", {}).get("unit") == "개" and 1 <= facts["A1E"]["value"] <= facts["A1N"]["value"] and facts.get("A1EN", {}).get("value", 0) <= facts["A1N"]["value"]
           and "진입 줄" in facts["A1S"]["calc"], "facts: 앞 검색의 진입 줄 수 · 가장 큰 줄의 경로 수가 있고 흐름 수 뜻에 차이를 적는다", facts.get("A1E"))
        pc = json.loads(json.dumps(an)); pc["summary"]["findings"][0] += " 구글 비중은 {{B1G}}%입니다."
        (ws / "pct.json").write_text(json.dumps(pc, ensure_ascii=False), encoding="utf-8")
        rc, out = run("build_report.py", "assemble", "--run", str(r), "--analysis", str(ws / "pct.json"), "-o", str(r / "pct_report.json"))
        ok(rc == 1 and "단위" in out, "assemble: 비율 사실 뒤에 %를 또 쓰면 멈춘다", out)
        brief = (r / "out/brief.md").read_text(encoding="utf-8") if (r / "out/brief.md").is_file() else ""
        ok("더 앞:" in brief and "단위까지" in brief, "brief: 시드 앞 갈래 하위는 «더 앞:» · 단위 안내가 있다")
        rc, out = run("build_report.py", "assemble", "--run", str(r), "--analysis", str(FX / "analysis.json"), "-o", str(r / "report.json"))
        ok(rc == 0, "assemble: 견본 해석으로 report.json 을 조립한다", out)
        rc, out = run("render_report.py", str(r / "report.json"), "-o", str(r / "report.html"))
        page = (r / "report.html").read_text(encoding="utf-8") if (r / "report.html").is_file() else ""
        ok(rc == 0 and "{{" not in page and (r / "report.calls.csv").is_file() and (r / "report.cost.json").is_file(),
           "render: 조립한 리포트가 렌더링 계약을 통과하고 호출 로그 · 비용 보고서가 나온다", out)
        ok("경고" not in out.splitlines()[-1] if out.strip() else False, "render: 렌더러 경고가 없다", out)
        rep_j = json.loads((r / "report.json").read_text(encoding="utf-8")) if (r / "report.json").is_file() else {}
        rc, out = run("build_report.py", "assemble", "--run", str(r), "--analysis", str(FX / "analysis.json"), "-o", str(r / "expected.json"), "--subtitle-note", SYNTH_NOTE)
        new_j = json.loads((r / "expected.json").read_text(encoding="utf-8")) if (r / "expected.json").is_file() else {}
        exp_f = json.loads((FX / "report.expected.json").read_text(encoding="utf-8")) if (FX / "report.expected.json").is_file() else {}
        day = lambda j: re.sub(r"\d{4}-\d{2}-\d{2}", "DAY", json.dumps([j.get("facts"), j.get("sections")], ensure_ascii=False, sort_keys=True))
        ok(rc == 0 and SYNTH_NOTE in new_j.get("meta", {}).get("subtitle", "") and day(new_j) == day(exp_f),
           "assemble: 합성 자료로 조립한 사실 · 본문이 assets/fixtures/report.expected.json 과 같다(--subtitle-note 로 합성 표시)", out)
        rep_txt = json.dumps(rep_j, ensure_ascii=False)
        ok(all(k_ in rep_j.get("facts", {}) for k_ in ("D1N", "D1V")) and "다음 검색 경로" in str(rep_j["facts"]["D1N"]["value"]),
           "assemble: 대표 경로 카드의 근거 칩은 이름이 붙은 숫자다", rep_j.get("facts", {}).get("D1N"))
        ok("· 수정: " in rep_txt and "화면 저장일" in rep_txt and "화면 저장일" in str(rep_j.get("scope", {}).get("collected_at")),
           "assemble: 판단 기준에 수정 조건이 있고 조회한 날과 화면 저장일을 다른 말로 적는다")
        kinds = [s_["kind"] for s_ in rep_j.get("sections", [])]
        trend_txt = json.dumps([s_ for s_ in rep_j.get("sections", []) if s_["kind"] == "trend"], ensure_ascii=False)
        ok(kinds[:2] == ["summary", "trend"] and rep_j.get("scope", {}).get("latest_month") == "2026-10" and "2026-10" in rep_j.get("boundary", ""),
           "report: 요약 다음에 추이 섹션 · 데이터 범위와 경계 문장에 기준월", kinds)
        ok('"role": "pct_change"' in trend_txt and '"role": "abs_change"' in trend_txt and "계산 불가" in trend_txt and "순위 기준 미만" in trend_txt
           and "미완결" in trend_txt and "게이트" not in trend_txt, "report: 전년비 표에 절대 증감 · 계산 불가 · 순위 기준 미만 · 미완결 표시가 있다", trend_txt[:200])
        ok("volume_trend" not in json.dumps(rep_j.get("facts"), ensure_ascii=False), "report: volume_trend 를 사실로 쓰지 않는다(T3)")
        scr = json.dumps(rep_j, ensure_ascii=False)
        ok(not [w_ for w_ in ("시드", "게이트", "이음", "세션 인접", "부모당") if w_ in scr], "report: 화면에 작업 말(시드 · 게이트 · 이음 · 세션 인접)이 없다",
           [w_ for w_ in ("시드", "게이트", "이음", "세션 인접", "부모당") if w_ in scr])
        rk = json.dumps([b_ for b_ in rep_j.get("sections", [{}])[0].get("blocks", []) if b_.get("type") in ("risks", "next")], ensure_ascii=False)
        ok("한 달 앞당기면 바뀝니다" in rk and "최신 달 값이 찬 뒤" not in rk and "두 비교 모두 감소한 경우" in rk,
           "report: 작년 대비 방향 보류는 사유에 맞춰 쓰고(방향이 바뀜 · 최신 달 미완결) 다음 질문에 실행 시기를 쓰지 않는다", rk[:300])
        ok(rep_j.get("scope", {}).get("windows", {}).get("전년 동기 3개월") and "base" not in rep_j.get("scope", {}).get("windows", {}),
           "report: 비교 기간 이름이 화면 말이다", rep_j.get("scope", {}).get("windows"))
        rc, out = run("build_map.py", "--run", str(r), "-o", str(r / "context_map.html"))
        mp = (r / "context_map.html").read_text(encoding="utf-8") if (r / "context_map.html").is_file() else ""
        ok(rc == 0 and 'id="d"' in mp and "캠핑의자" in mp and "http" not in mp.split("<script>")[-1], "build_map: 외부 자원 없는 단독 HTML 을 낸다", out)
        summ = json.dumps(rep_j.get("sections", [{}])[0], ensure_ascii=False)
        ok('"type": "tasks"' in summ and "의자 종류(경량 · 릴렉스) 비교 글 파일럿" in summ and "헬리녹스 체어원 가격" in summ,
           "report: 요약 섹션에 할 일 목록(제목 · 검색어 · 담당)이 있다", summ[-300:])
        sec = rep_j.get("sections", [])
        fl = next((b_ for b_ in sec[0]["blocks"] if b_.get("chart") == "flow"), {}) if sec else {}
        fd = fl.get("data", {})
        nl = {n_["label"]: n_ for n_ in fd.get("nodes", [])}
        types = [b_.get("type") for b_ in sec[0]["blocks"]] if sec else []
        ok(rep_j.get("meta", {}).get("layout") == "consulting" and sec[0]["blocks"][0].get("chart") == "flow"
           and types[1:4] == ["message"] * 3 and {"implication", "tasks", "risks", "next"} <= set(types) and len(rep_j.get("support") or []) == 3
           and 'class="chart flow"' in page and 'data-kw="헬리녹스 체어원"' in page,
           "report: 컨설팅 한 장 — 답 · 받치는 사실 → 검색 순서 맵 → 메시지 셋 → 의미 → 권고 표 → 위험 · 다음 질문", types)
        order = [page.find(x) for x in ('class="answer"', 'class="chart flow"', 'class="pts"', 'class="impl"', 'class="recs"', 'class="risks"', 'class="next"', 'id="r6"')]
        ok(-1 not in order and order == sorted(order) and "사내 지표 기준값 입력" in page and "미검토 영역: 비용" in page and "(가설)" in page
           and "후속 검증 과제" in page and "감소한 경우" in page,
           "render: 한 장의 순서 · 기준값 자리(사내 지표 입력) · 미검토 표시 · so-what 라벨 · 결과별 다음 질문", order)
        ok(fd.get("stages", [None])[0] == "더 앞" and "제품 · 매장 이름" in fd.get("stages", []) and nl.get("캠핑의자 추천", {}).get("tag") == {"pct": 15.0, "abs": 8580}
           and nl.get("캠핑의자", {}).get("tag") == {"text": "방향 보류"} and nl.get("접이식 의자", {}).get("note") == "한 흐름"
           and nl.get("캠핑의자 수리", {}).get("value") is None and nl.get("백패킹 장비", {}).get("stage") == 0,
           "report: 순서 맵 — 앞 두 걸음 · 열 이름 · 작년 대비 꼬리표(절대 증감 함께) · 방향 보류 · 한 흐름 · 검색량 없음", fd.get("stages"))
        ok(sorted(m_["text"] for m_ in fd.get("marks", [])) == ["A1", "A2", "A3"] and nl.get("헬리녹스 체어원", {}).get("group") == "A2",
           "report: 할 일 A1~A3 이 걸린 단계에 표시되고 같은 색으로 칠해진다", fd.get("marks"))
        tk = json.dumps(sec[0], ensure_ascii=False)
        ok(all(w in tk for w in ('"순서 이유"', '"판단 기준"', '"수요"', "1순위")) and "먼저 할 일" in rep_j.get("lede_html", "")
           and all(ln_.get("more") for b_ in sec[0]["blocks"] if b_.get("type") == "tasks" for it_ in b_["items"] for ln_ in it_["lines"]),
           "report: 할 일 카드의 수요 · 순서 이유 · 판단 기준은 «자세히» 안, 맨 위에 먼저 할 일", rep_j.get("lede_html"))
        ok(all(s_.get("fold") for s_ in sec[1:] if s_["kind"] != "appendix") and any("경로 맵" in s_["title"] for s_ in sec)
           and "B1" in json.dumps([s_ for s_ in sec if s_.get("title") == "다음 검색 유형별 분류"], ensure_ascii=False)
           and all(len(s_["title"]) <= 20 and "(Q" not in s_["title"] for s_ in sec if s_["kind"] == "structure")
           and not any("경로 맵" in s_["title"] for s_ in sec if s_["kind"] == "structure"),
           "report: 요약(순서 맵) 밖은 모두 접힌다 · 관심 구조 섹션 이름은 20자 이하 명사형 · 경로 맵 안내는 관심 구조 밖")
        import html as _h
        vis = _h.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)))
        ok("갈래" not in vis and "줄기" not in vis, "render: 화면에 «갈래» · «줄기» 같은 내부 용어가 없다")
        ok('data-slot="context-map"' in page, "render: 맵 자리가 리포트에 있다(맵을 넣기 전)")
        js_ = mp.split("<script>")[-1]
        ok("A2" in mp and "질문 만들기" in mp and "window.claude" not in js_ and "fetch(" not in js_ and "XMLHttpRequest" not in js_,
           "build_map: 할 일을 싣고 «질문 만들기»는 AI 를 부르지 않는다(어느 플랫폼에서든 붙여 넣어 쓴다)")
        rc, out = run("build_map.py", "--run", str(r), "-o", str(r / "context_map.html"), "--embed", str(r / "report.html"))
        page2 = (r / "report.html").read_text(encoding="utf-8")
        ok(rc == 0 and page2.count('data-map="context-map"') == 1 and 'data-slot="context-map"' not in page2 and "srcdoc=" in page2,
           "build_map --embed: 리포트의 맵 자리에 맵을 넣는다", out)
        ok("data-kw-target" in page2 and "rr-keyword" in page2, "build_map --embed: 할 일 검색어 칩이 맵을 고르게 이어진다(data-kw-target · rr-keyword)")
        rc, out = run("build_map.py", "--run", str(r), "-o", str(r / "context_map.html"), "--embed", str(r / "report.html"))
        ok(rc == 0 and (r / "report.html").read_text(encoding="utf-8").count("<iframe") == 1, "build_map --embed: 다시 돌려도 맵은 한 번만 들어간다", out)
        rc, out = run("build_map.py", "--run", str(r), "-o", str(r / "context_map.html"), "--embed", str(r / "report.calls.csv"))
        ok(rc == 1 and "맵 자리" in out, "build_map --embed: 맵 자리가 없으면 멈춘다", out)

    # 문서가 가리키는 스크립트 · 하위 명령이 실제로 있는가
    md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for script, sub in set(re.findall(r"python3 scripts/(\w+\.py)(?: (\w+))?", md)):
        f = HERE / script
        ok(f.is_file(), f"SKILL.md 가 가리키는 scripts/{script} 가 있다")
        if f.is_file() and sub and script in ("collect.py", "build_report.py"):
            ok(f'"{sub}"' in f.read_text(encoding="utf-8"), f"scripts/{script} 에 하위 명령 {sub} 가 있다")
    ex = SKILL / "assets" / "report.example.json"
    ex_txt = ex.read_text(encoding="utf-8") if ex.is_file() else "{}"
    ex_j = json.loads(ex_txt)
    ok(ex.is_file() and ex_j.get("meta", {}).get("skill") == "read-search-context", "assets/report.example.json 이 이 스킬의 견본이다")
    ok("실측 예시" in ex_j.get("meta", {}).get("subtitle", ""), "견본(report.example.json)의 부제에 «실측 예시» 표시가 있다", ex_j.get("meta", {}).get("subtitle", ""))
    banned = [w for w in EXAMPLE_BANNED if w in ex_txt] + (["dev"] if re.search(r"(?<![A-Za-z])dev(?![A-Za-z])", ex_txt) else [])
    ok(not banned, "견본(report.example.json)에 합성 표시 · 초안 표시 · 계정 값 · 내부 경로가 없다", ", ".join(banned))
    with tempfile.TemporaryDirectory() as td2:
        p_ = subprocess.run([sys.executable, str(HERE / "render_report.py"), str(ex), "-o", str(pathlib.Path(td2) / "example.html")], capture_output=True, text=True)
        page2 = (pathlib.Path(td2) / "example.html").read_text(encoding="utf-8") if (pathlib.Path(td2) / "example.html").is_file() else "{{"
        ok(p_.returncode == 0 and "{{" not in page2, "견본(report.example.json)이 렌더된다", (p_.stdout + p_.stderr)[-300:])
    exp = FX / "report.expected.json"
    exp_j = json.loads(exp.read_text(encoding="utf-8")) if exp.is_file() else {}
    ok(SYNTH_NOTE in exp_j.get("meta", {}).get("subtitle", "") and exp_j.get("meta", {}).get("skill") == "read-search-context",
       "assets/fixtures/report.expected.json 은 합성 자료로 조립한 리포트이고 부제에 합성 표시가 있다", exp_j.get("meta", {}).get("subtitle", ""))

    if fails:
        print(f"실패 {len(fails)}건\n")
        for name, detail in fails:
            print(f"  ✗ {name}" + (f"\n      {detail.strip()[:260]}" if detail.strip() else ""))
        return 1
    print("통과 — read-search-context 고유 스크립트 계약 검증 완료 (API 호출 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
