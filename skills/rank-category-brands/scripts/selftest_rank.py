#!/usr/bin/env python3
"""rank-category-brands 고유 자가검증 — SKILL.md 의 예시 명령을 합성 픽스처로 그대로 실행한다. API 호출 없음.

검사:
  1. SKILL.md bash 블록의 `python3 scripts/…` 명령을 적힌 그대로 실행 — 전부 exit 0
  2. SKILL.md «산출물» 절의 컬럼 목록 = 스크립트가 실제로 쓴 CSV 헤더 (순서까지)
  3. 함정 처리 — 픽스처(assets/fixtures/, 합성 값)에 심어 둔 사례
     T1/T2 기준월 · 마지막 달 제외 · 의심 행 / T3 volume_trend 미사용 / T4 작은 기저 × 큰 성장(써코니) · 세그먼트 게이트 /
     T5 시계열 동일 어순 변형(나이키) · canonical 변형 하한·상한과 순위 뒤집힘(아디다스) / T6 2024년에 생긴 검색어(온러닝) ·
     결측 월(미즈노) · 짧은 시계열 / T8 논브랜드 분리 · 두 분모 합 / 브랜드명 단독은 순위 밖 / gl≠kr 세그먼트 사양 /
     리포트 사실 · 원장 비용
  3-1. 리포트 네 단계(v0.2.0) — brief 산출(사실 · 후보 · 작성 틀) · 작성 틀로는 조립 거부 · 견본 해석 조립 · 견본 = 빌더 출력 ·
     합쇼체 아닌 문장 · 사실 목록에 없는 숫자 · «점유» · 분모 작은 비율 · 방향어와 부호 · 자사 없는 실행에서 «자사» 거부 ·
     검토 지문(해석을 고치면 판정이 무효) · --require-review
  4. v0.1.1 회귀(P0 2건) — 생활가전 렌탈 합성 사전(공개 브랜드 문자열 · 지어낸 볼륨, `hr_*`):
     variants 만 걸리는 패밀리 검색(«쿠쿠 정수기» · «lg 정수기» · «웰스 정수기»)이 논브랜드로 새지 않는다 ·
     분야어가 든 별칭(«코지마 안마의자» · «노비타 비데» · 정식명 «세스코 정수기»)이 단독으로 버려지지 않는다 ·
     1단에 «코지마 안마의자 안마의자» 같은 분야어 중복 조합이 없다 · variants 를 뺀 사전에서는 «별칭 누락 의심»이
     그 행들을 찍고 리포트 요약 제목이 «판정 보류»가 된다 · 음성 대조(«정수기 렌탈» 논브랜드 · «청호나이스» 단독 · «얼음 정수기» 미의심)
"""
import csv, json, os, pathlib, re, shlex, shutil, subprocess, sys, tempfile

SKILL = pathlib.Path(__file__).resolve().parents[1]
FX = SKILL / "assets" / "fixtures"
CAT = "running-shoes-kr"
NOTE = "합성 픽스처 예시(assets/fixtures) · 실제 시장 값 아님"   # 합성 기대 파일 부제의 합성 표시
EXPECTED = FX / "report.expected.json"                         # 합성 픽스처를 조립한 기대 파일
REAL_NOTE = "실측 예시"                                        # 실측 견본(assets/report.example.json) 부제의 표시
FORBIDDEN = ("초안", "합성", "실제 시장 값", "used_credits", "monthly_used", "user_type", "/Users/", "99_Scratch", "운영 서버")
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")


def utf8_console():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def doc_commands():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    cmds = []
    for block in re.findall(r"```bash\n(.*?)```", text, re.S):
        joined = re.sub(r"\\\n\s*", " ", block)
        for ln in joined.splitlines():
            ln = ln.split("  #")[0].strip()
            if ln.startswith("python3 scripts/") and "selftest" not in ln:
                cmds.append(ln)
    return cmds


def doc_columns():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    sec = text.split("## 산출물", 1)[1].split("\n## ", 1)[0]
    cols, cur = {}, None
    for ln in sec.splitlines():
        m = re.match(r"^(\w+)_\{category\}\.csv", ln.strip())
        if m:
            cur = m.group(1); cols[cur] = []
        elif cur and re.match(r"^\s{2}[a-z][a-z0-9_,\s]+$", ln):
            cols[cur] += [c.strip() for c in ln.split(",") if c.strip()]
        elif cur and ln.strip() and not ln.startswith("  "):
            cur = None
    return cols


def run(argv, cwd):
    p = subprocess.run([sys.executable] + argv, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout + p.stderr


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def series(kw):
    rows = json.load(open(FX / "stage2_all.json", encoding="utf-8"))["data"]
    r = next(x for x in rows if x["keyword"] == kw)
    return {m["month"]: m.get("total") for m in r["monthly_volume"]}


def y0(kw, end="2026-09"):
    s = series(kw)
    ms = sorted(s)
    i = ms.index(end)
    return sum(s[m] for m in ms[i - 11: i + 1])


def setup(tmp):
    shutil.copy(SKILL / "assets" / "brands.running-shoes-kr.example.json", tmp / "brands.json")
    for f in ("stage1_ads_metrics.json", "stage2_all.json", "analysis.json", "company_dict.csv"):   # 회사 사전 = 예시 사전과 같은 항목(합쳐도 결과가 같아야 한다)
        shutil.copy(FX / f, tmp / f)
    (tmp / "references").mkdir(exist_ok=True)                 # 문서 예시 «metrics_check.py table references/metrics.json»
    shutil.copy(SKILL / "references" / "metrics.json", tmp / "references" / "metrics.json")


def main():
    utf8_console()
    fails = []
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        setup(tmp)
        cmds = doc_commands()
        need = ("plan_queries.py combos", "plan_queries.py stage2", "log_call.py", "check_refmonth.py",
                "rank_brands.py", "build_report.py", "render_report.py")
        miss = [n for n in need if not any(n in c for c in cmds)]
        if miss:
            fails.append(("SKILL.md", f"예시 명령을 찾지 못함 {miss}", ""))
        for c in cmds:
            argv = shlex.split(c)[1:]
            argv[0] = str(SKILL / argv[0])
            rc, out = run(argv, tmp)
            if rc:
                fails.append((argv[0].split(os.sep)[-1].split("/")[-1], f"문서 예시가 실패한다: {c[:90]}", out[-400:]))

        out = tmp / "out"
        files = {k: out / f"{k}_{CAT}.csv" for k in ("brand_rank", "brand_trend", "segment_rank", "keyword_map")}
        if not all(p.is_file() for p in files.values()):
            fails.append(("rank_brands", "산출 CSV 가 없다", str([p.name for p in files.values() if not p.is_file()])))
            return report(fails)
        for name, want in doc_columns().items():
            got = next(csv.reader(open(files[name], encoding="utf-8-sig")))
            if got != want:
                fails.append((name, "문서 컬럼 ≠ 실제 헤더", f"문서 {want}\n실제 {got}"))
        R = {r["brand"]: r for r in read(files["brand_rank"])}
        T = {r["brand"]: r for r in read(files["brand_trend"])}
        SEG = read(files["segment_rank"])
        KM = {r["keyword"]: r for r in read(files["keyword_map"])}
        S = json.load(open(out / f"rank_summary_{CAT}.json", encoding="utf-8"))

        # T1 · T2
        if S["data_ref_month"] != "2026-10" or S["lag_months"] != 1:
            fails.append(("T1", "기준월 · 지연을 응답에서 읽지 못했다", f"{S['data_ref_month']} · {S['lag_months']}"))
        if {r["analysis_end_month"] for r in R.values()} != {"2026-09"} or R["나이키"]["last_month_included"] != "no":
            fails.append(("T2", "마지막 달 제외 기본값 위반", ""))
        if S["last_month_suspect"] < 1:
            fails.append(("T2", "마지막 달 급락 픽스처(나이키 러닝화)를 의심으로 세지 못했다", ""))
        md = (out / f"rank_{CAT}.md").read_text(encoding="utf-8")
        if "데이터 기준월 2026-10 / 조회일 2026-11-19 / 지연 1개월" not in md:
            fails.append(("T1", "요약 헤더에 기준월 / 조회일 / 지연 3종이 없다", md[:200]))
        incl = out.parent / "out_incl" / f"brand_rank_{CAT}.csv"
        if incl.is_file():
            ri = read(incl)
            if {r["analysis_end_month"] for r in ri} != {"2026-10"} or ri[0]["last_month_included"] != "yes(잠정)":
                fails.append(("T2", "--include-last-month 가 기준월까지 쓰지 않거나 «잠정» 표기가 없다", ""))

        # T5 같은 검색의 중복 — «러닝화 나이키»는 «나이키 러닝화»와 시계열이 같아 한 번만
        exp = y0("나이키 러닝화") + y0("nike 러닝화") + y0("나이키 페가수스")
        if int(R["나이키"]["volume_12m_lo"]) != exp or int(R["나이키"]["volume_12m_hi"]) != exp:
            fails.append(("T5", f"같은 검색의 중복을 두 번 셌다: 나이키 {R['나이키']['volume_12m_lo']} ≠ {exp}", ""))
        if KM.get("러닝화 나이키", {}).get("dup_of") != "나이키 러닝화":
            fails.append(("T5", "keyword_map 에 같은 검색의 중복(dup_of)이 기록되지 않았다", ""))
        # T5 canonical 변형 — 하한 = 최댓값 · 상한 = 합 · 순위 뒤집힘
        a1, a2 = y0("아디다스 러닝화"), y0("아디다스 런닝화")
        if int(R["아디다스"]["volume_12m_lo"]) != max(a1, a2) or int(R["아디다스"]["volume_12m_hi"]) != a1 + a2:
            fails.append(("T5", "표기변형 묶음의 하한(최댓값) · 상한(합)이 틀렸다", f"{R['아디다스']['volume_12m_lo']} / {R['아디다스']['volume_12m_hi']}"))
        if R["아디다스"]["rank_flip"] != "yes" or "아디다스" not in S["rank_flips"]:
            fails.append(("T5", "하한·상한 순위가 다른데 «순위 뒤집힘»을 표시하지 않았다", ""))

        # T4 작은 기저 × 큰 성장
        s = R["써코니"]
        if s["yoy_12m"] or s["yoy_gated_out"] != "1" or s["rank_yoy"] or not s["yoy_base_12m"]:
            fails.append(("T4", "기저 게이트 미만 브랜드의 변화율을 내거나 순위에 올렸다(기준값은 남아야 한다)", str(s)[:200]))
        if T["써코니"]["chg_3y"] or T["써코니"]["chg_3y_gated_out"] != "1":
            fails.append(("T4", "3년 변화율에 게이트가 걸리지 않았다", ""))
        sg = [r for r in SEG if r["brand"] == "써코니"]
        if not sg or any(r["rank_in_segment"] or r["seg_gated_out"] != "1" for r in sg):
            fails.append(("T4", "세그먼트(그룹) 순위에 게이트 미만 브랜드가 올랐다", ""))
        top_yoy = min((r for r in R.values() if r["rank_yoy"]), key=lambda r: int(r["rank_yoy"]))
        if top_yoy["brand"] != "호카":
            fails.append(("T4", f"게이트 통과 증감률 1위가 예상(호카)과 다르다: {top_yoy['brand']}", ""))

        # T6 고정 모집단
        o = T["온러닝"]
        if o["volume_y2"] or not o["trend_status"].startswith("계산 불가") or o["groups_excluded_3y"] != "1":
            fails.append(("T6", "2024년에 생긴 검색어가 3년 합을 깨거나 0 으로 채워졌다", str(o)[:200]))
        if not R["온러닝"]["yoy_12m"]:
            fails.append(("T6", "전년 창이 모두 있는 신규 검색어의 전년 동기를 지웠다", ""))
        m = R["미즈노"]
        if m["yoy_12m"] or m["yoy_groups_n"] != "0" or not m["volume_12m_lo"]:
            fails.append(("T6", "결측 월이 있는 창을 0 으로 합산했다(미즈노 2025-02)", str(m)[:200]))
        fix = [t for t in T.values() if t["volume_y2"]]
        if any(int(t["volume_y0"]) - int(t["volume_y2"]) != int(t["abs_chg_3y"]) for t in fix):
            fails.append(("T6", "3년 절대 증감이 같은 모집단의 차가 아니다", ""))

        # T3
        if KM["나이키 러닝화"]["api_volume_trend_do_not_use"] in ("", None) or R["나이키"]["yoy_12m"] == "90.0":
            fails.append(("T3", "volume_trend 를 참고 컬럼으로 보존하지 않거나 판정에 썼다", ""))

        # T8 두 분모
        nb = R.get("_논브랜드")
        if not nb or not nb["share_genre_lo"] or nb["share_brandset_lo"]:
            fails.append(("T8", "논브랜드 행이 없거나 브랜드 합 대비 몫에 섞였다", ""))
        sb = sum(float(r["share_brandset_lo"]) for r in R.values() if r["share_brandset_lo"])
        sgn = sum(float(r["share_genre_lo"]) for r in R.values() if r["share_genre_lo"])
        if abs(sb - 1) > 2e-3 or abs(sgn - 1) > 2e-3:
            fails.append(("T8", f"두 분모의 몫 합이 1 이 아니다 ({sb:.4f} · {sgn:.4f})", ""))
        if not float(R["나이키"]["share_genre_lo"]) < float(R["나이키"]["share_brandset_lo"]):
            fails.append(("T8", "분야 전체 대비 몫이 브랜드 합 대비보다 작지 않다 — 논브랜드가 분모에 없다", ""))

        # 브랜드명 단독은 순위 밖
        if R["나이키"]["brand_alone_12m"] != "2780000" or KM["나이키"]["kind"] != "alone":
            fails.append(("귀속", "브랜드명 단독을 따로 보고하지 않았다", R["나이키"]["brand_alone_12m"]))
        if KM.get("나이키 양말", {}).get("kind") != "off_genre" or KM.get("러닝화 끈", {}).get("kind") != "excluded":
            fails.append(("귀속", "분야어 없는 브랜드 검색 · exclude 를 순위 밖으로 빼지 않았다", ""))
        if set(S["unreturned"]) & {"on running 러닝화", "on running"}:
            fails.append(("대조", "2단 요청에 없던 키워드를 미반환으로 셌다", str(S["unreturned"])))

        # 리포트 · 원장
        rep = tmp / "report.json"
        if rep.is_file():
            r = json.loads(rep.read_text(encoding="utf-8"))
            sm = next(sct for sct in r["sections"] if sct["kind"] == "summary")
            heads = [r["lede_html"], sm["title"]] + [b["head"] for b in sm["blocks"] if b.get("type") == "message"] \
                + [k["label"] for k in r.get("kpis") or []]
            if any("써코니" in h for h in heads):
                fails.append(("T4", "게이트 미만 브랜드가 답 · 헤드라인 · 숫자 칩의 주어가 됐다", str([h[:60] for h in heads if "써코니" in h])))
            consulting_checks(r, fails)
            costs = [c["cost"] for c in r["provenance"]["calls"]]
            if costs != [44, 200]:
                fails.append(("원장", f"provenance.calls 비용이 원본 cost_detail 과 다르다: {costs}", ""))
        cost = tmp / "report.cost.json"
        if not cost.is_file() or "244" not in cost.read_text(encoding="utf-8"):
            fails.append(("render_report", "비용 보고서가 없거나 소진 합(244)이 다르다", ""))
        bad = tmp / "nocost.json"
        bad.write_text(json.dumps({"data": []}), encoding="utf-8")
        rc, outp = run([str(SKILL / "scripts" / "log_call.py"), "--ledger", "l2.jsonl", "--step", "x", "--raw", "nocost.json"], tmp)
        if rc == 0:
            fails.append(("log_call", "cost_detail 이 없는 응답을 원장에 비용 없이 적었다", outp[-200:]))

        # gl≠kr — 세그먼트는 사양으로 비고 · 짧은 시계열 — 3년 흐름 계산 불가
        cfg = json.loads((tmp / "brands.json").read_text(encoding="utf-8")); cfg["gl"] = "us"
        (tmp / "brands_us.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        s2 = json.loads((tmp / "stage2_all.json").read_text(encoding="utf-8"))
        for row in s2["data"]:
            row.pop("demography", None)
            row["monthly_volume"] = row["monthly_volume"][-24:]
        (tmp / "stage2_us_short.json").write_text(json.dumps(s2, ensure_ascii=False), encoding="utf-8")
        rc, outp = run([str(SKILL / "scripts" / "rank_brands.py"), "stage2_us_short.json", "--config", "brands_us.json",
                        "--category", "us", "--queried-at", "2026-11-19", "--outdir", "out_us"], tmp)
        if rc:
            fails.append(("rank_brands", "gl=us · 24개월 응답에서 비정상 종료", outp[-300:]))
        else:
            su = json.loads((tmp / "out_us" / "rank_summary_us.json").read_text(encoding="utf-8"))
            if "gl 사양" not in su["segment_status"] or read(tmp / "out_us" / "segment_rank_us.csv"):
                fails.append(("segment", "gl≠kr 인데 세그먼트를 만들거나 사양으로 적지 않았다", su["segment_status"]))
            tu = read(tmp / "out_us" / "brand_trend_us.csv")
            if any(t["volume_y2"] or "36개월" not in t["trend_status"] for t in tu):
                fails.append(("T6", "시계열이 36개월 창보다 짧은데 3년 흐름을 계산했다", ""))

        four_steps(tmp, fails)
        recent_direction(tmp, fails)

        hr_regression(tmp, fails)

    # 견본 리포트가 이 스킬 모양인가 (견본 = 빌더 출력 대조는 four_steps 에서)
    ex = json.loads(EXPECTED.read_text(encoding="utf-8"))
    if ex.get("meta", {}).get("skill") != "rank-category-brands":
        fails.append(("report.expected.json", "합성 기대 파일이 이 스킬의 결과 모양이 아니다", ""))
    if not ex.get("meta", {}).get("subtitle", "").startswith(NOTE):
        fails.append(("report.expected.json", "합성 기대 파일 부제에 합성 픽스처 표시가 없다", ex.get("meta", {}).get("subtitle", "")))
    real_example(fails)
    return report(fails)


# ── v0.1.1 회귀 — 생활가전 렌탈 합성 픽스처 (공개 브랜드 문자열 · 볼륨은 지어낸 값 · 실측 아님)
HR_VOL = {  # 12개월 볼륨(12의 배수 — 월별 값이 일정한 합성 시계열)
    "청호나이스": 2_400_000, "청호나이스 정수기": 960_000, "쿠쿠 정수기": 720_000, "lg 정수기": 360_000,
    "쿠쿠 정수기 렌탈": 144_000, "웰스 정수기": 96_000, "코지마 안마의자": 372_000, "코지마 안마의자 렌탈": 12_000,
    "노비타 비데": 312_000, "세스코 정수기": 36_000, "정수기 렌탈": 600_000, "얼음 정수기": 60_000,
}
HR_STAGE1_ONLY = {"청호나이스"}          # 단독은 2단에 가지 않는다
HR_PREV = {"코지마 안마의자": 240_000, "노비타 비데": 384_000}   # 최근 12개월 이전의 12개월 값 — 품목과 다르게 움직이는 브랜드 후보용(나머지는 일정)


def hr_config(with_variants):
    return {"genre": "생활가전 렌탈(합성)", "gl": "kr", "rules": {"변형치환": {}}, "themes": [],
            "brands": ["청호나이스", "쿠쿠 렌탈", "LG 가전구독", "교원웰스", "코지마", "노비타", "세스코 정수기", "현대큐밍"],
            "brand_aliases": {"청호나이스": ["청호"], "쿠쿠 렌탈": ["쿠쿠홈시스"], "LG 가전구독": ["lg 케어솔루션"],
                              "코지마": ["코지마 안마의자"], "노비타": ["노비타 비데"],
                              "현대큐밍": ["현대렌탈케어"]},
            "variants": ({"쿠쿠 렌탈": ["쿠쿠 정수기", "쿠쿠 비데"], "LG 가전구독": ["lg 정수기"], "교원웰스": ["웰스 정수기"]}
                         if with_variants else {}),
            "genre_terms": ["렌탈", "정수기", "비데", "안마의자"], "category_terms": ["정수기 렌탈"],
            "exclude": "", "probe_alone": True}


def hr_rows(keys, stage2):
    months = [f"{y}-{m:02d}" for y in range(2022, 2027) for m in range(1, 13)][10:58]   # 2022-11 ~ 2026-10
    out = []
    for i, k in enumerate(keys):
        v = HR_VOL[k]
        row = {"keyword": k, "ads_metrics": {"volume_total": v, "volume_avg": v // 12, "volume_trend": 0.0,
                                             "cpc": round(0.5 + i / 100, 2), "competition": "MEDIUM", "competition_index": 40 + i}}
        if stage2:
            row["monthly_volume"] = [{"month": m, "total": (v if m >= "2025-10" else HR_PREV.get(k, v)) // 12} for m in months]
        out.append(row)
    return out


def hr_regression(tmp, fails):
    sys.path.insert(0, str(SKILL / "scripts"))
    import importlib
    rc_mod = importlib.import_module("rank_common")
    hr = tmp / "hr"
    hr.mkdir()
    for name, wv in (("brands_hr.json", True), ("brands_hr_gap.json", False)):
        (hr / name).write_text(json.dumps(hr_config(wv), ensure_ascii=False), encoding="utf-8")
    s1 = {"cost_detail": {"total_cost": len(HR_VOL)}, "data": hr_rows(list(HR_VOL), False)}
    s2 = {"cost_detail": {"total_cost": 10 * (len(HR_VOL) - 1)},
          "data": hr_rows([k for k in HR_VOL if k not in HR_STAGE1_ONLY], True)}
    (hr / "stage1_ads_metrics.json").write_text(json.dumps(s1, ensure_ascii=False), encoding="utf-8")
    (hr / "stage2_all.json").write_text(json.dumps(s2, ensure_ascii=False), encoding="utf-8")

    # ① 귀속 규칙 단위 대조 (rank_common.classify)
    fixed = rc_mod.load_config(hr / "brands_hr.json")
    want = {"쿠쿠 정수기": ("쿠쿠 렌탈", "model"), "쿠쿠 정수기 렌탈": ("쿠쿠 렌탈", "model"), "lg 정수기": ("LG 가전구독", "model"),
            "웰스 정수기": ("교원웰스", "model"), "코지마 안마의자": ("코지마", "genre"), "노비타 비데": ("노비타", "genre"),
            "세스코 정수기": ("세스코 정수기", "genre"), "쿠쿠 렌탈": ("쿠쿠 렌탈", "genre"),
            "코지마": ("코지마", "alone"), "청호나이스": ("청호나이스", "alone"), "청호나이스 정수기": ("청호나이스", "genre"),
            "정수기 렌탈": ("_논브랜드", "category"), "얼음 정수기": ("_논브랜드", "category"), "청호나이스 고객센터": ("청호나이스", "off_genre"),
            "현대렌탈케어": ("현대큐밍", "alone"), "현대렌탈케어 정수기": ("현대큐밍", "genre")}   # 회사명 가운데 «렌탈»은 분야어 별칭이 아니다
    bad = {k: rc_mod.classify(k, fixed) for k in want if rc_mod.classify(k, fixed) != want[k]}
    if bad:
        fails.append(("P0 귀속", "variants · 분야어 든 별칭 귀속이 SKILL.md 규칙과 다르다", str(bad)))

    # ② 1단 조합 — 분야어 든 별칭에 분야어를 다시 붙이지 않는다
    rc, outp = run([str(SKILL / "scripts" / "plan_queries.py"), "combos", "--config", "brands_hr.json", "-o", "s1_req.json"], hr)
    req = json.loads((hr / "s1_req.json").read_text(encoding="utf-8")) if rc == 0 else []
    dup = [q for q in req if q in ("코지마 안마의자 안마의자", "노비타 비데 비데", "세스코 정수기 정수기", "쿠쿠 렌탈 렌탈")]
    keep = {"코지마 안마의자", "노비타 비데", "세스코 정수기", "쿠쿠 렌탈", "현대렌탈케어 정수기", "코지마 안마의자 렌탈"}
    if rc or dup or not keep <= set(req):
        fails.append(("1단 조합", "분야어 든 별칭에 분야어를 또 붙이거나 그 별칭을 빠뜨렸다", f"{dup} {outp[-200:]}"))

    # ③ 끝까지 — 보정 사전(variants 있음): 패밀리 · 분야어 든 별칭이 브랜드로, 논브랜드는 진짜 일반어만
    common = ["--stage1", "stage1_ads_metrics.json", "--queried-at", "2026-11-19"]
    rc, outp = run([str(SKILL / "scripts" / "rank_brands.py"), "stage2_all.json", "--config", "brands_hr.json",
                    "--category", "hr", "--outdir", "out_fixed"] + common, hr)
    if rc:
        fails.append(("P0 끝까지", "합성 렌탈 픽스처에서 rank_brands 비정상 종료", outp[-300:]))
        return
    R = {r["brand"]: r for r in read(hr / "out_fixed" / "brand_rank_hr.csv")}
    S = json.loads((hr / "out_fixed" / "rank_summary_hr.json").read_text(encoding="utf-8"))
    exp = {"쿠쿠 렌탈": HR_VOL["쿠쿠 정수기"] + HR_VOL["쿠쿠 정수기 렌탈"], "LG 가전구독": HR_VOL["lg 정수기"],
           "교원웰스": HR_VOL["웰스 정수기"], "코지마": HR_VOL["코지마 안마의자"] + HR_VOL["코지마 안마의자 렌탈"],
           "노비타": HR_VOL["노비타 비데"], "세스코 정수기": HR_VOL["세스코 정수기"], "청호나이스": HR_VOL["청호나이스 정수기"],
           "_논브랜드": HR_VOL["정수기 렌탈"] + HR_VOL["얼음 정수기"]}
    got = {b: int(R[b]["volume_12m_lo"] or 0) for b in exp}
    if got != exp:
        fails.append(("P0 과소집계", "패밀리 검색 · 분야어 든 별칭이 브랜드 순위에 들어가지 않았다(또는 논브랜드가 부풀었다)",
                      str({b: (got[b], exp[b]) for b in exp if got[b] != exp[b]})))
    if R["청호나이스"]["brand_alone_12m"] != str(HR_VOL["청호나이스"]) or R["청호나이스"]["rank_lo"] != "1":
        fails.append(("귀속 음성", "브랜드명 단독 «청호나이스»가 순위에 섞이거나 단독 보고가 빠졌다", str(R["청호나이스"])[:200]))
    if S["alias_suspect_nonbrand"]:
        fails.append(("별칭 누락 의심", "보정 사전인데 진짜 논브랜드(«정수기 렌탈» · «얼음 정수기»)를 의심으로 찍었다",
                      str(S["alias_suspect_nonbrand"])))

    # ④ variants 를 뺀 사전 — 패밀리 검색은 논브랜드로 가지만 «별칭 누락 의심»이 반드시 찍히고 리포트에 오른다
    rc, outp = run([str(SKILL / "scripts" / "rank_brands.py"), "stage2_all.json", "--config", "brands_hr_gap.json",
                    "--category", "hr", "--outdir", "out_gap"] + common, hr)
    if rc:
        fails.append(("별칭 누락 의심", "variants 없는 사전에서 rank_brands 비정상 종료", outp[-300:]))
        return
    SG = json.loads((hr / "out_gap" / "rank_summary_hr.json").read_text(encoding="utf-8"))
    flagged = {x["keyword"]: x["near_brand"] for x in SG["alias_suspect_nonbrand"]}
    want_f = {"쿠쿠 정수기": "쿠쿠 렌탈", "lg 정수기": "LG 가전구독", "쿠쿠 정수기 렌탈": "쿠쿠 렌탈", "웰스 정수기": "교원웰스"}
    if flagged != want_f:
        fails.append(("별칭 누락 의심", "사전 브랜드와 닮은 고볼륨 논브랜드 행을 찍지 못했거나 진짜 논브랜드를 찍었다",
                      f"찍힘 {flagged} · 기대 {want_f}"))
    if SG["alias_suspect_nonbrand_volume"] != sum(HR_VOL[k] for k in want_f) or SG["alias_suspect_n"] < len(want_f):
        fails.append(("별칭 누락 의심", "의심 볼륨 합 · 건수가 틀렸다", str(SG["alias_suspect_nonbrand_volume"])))
    KG = {r["keyword"]: r for r in read(hr / "out_gap" / "keyword_map_hr.csv")}
    if KG["쿠쿠 정수기"]["alias_suspect_brand"] != "쿠쿠 렌탈" or KG["정수기 렌탈"]["alias_suspect_brand"]:
        fails.append(("별칭 누락 의심", "keyword_map 의 alias_suspect_brand 가 틀렸다", ""))
    md = (hr / "out_gap" / "rank_hr.md").read_text(encoding="utf-8")
    if "별칭 누락 의심 4행" not in md:
        fails.append(("별칭 누락 의심", "요약 md 에 의심 행 경고가 없다", md[:200]))
    for sub in ("out_gap", "out_fixed"):
        for raw, step in (("stage1_ads_metrics.json", "1단"), ("stage2_all.json", "2단")):
            run([str(SKILL / "scripts" / "log_call.py"), "--ledger", f"{sub}.ledger.jsonl", "--step", step, "--raw", raw,
                 "--at", "2026-11-19 10:00"], hr)
    BR = str(SKILL / "scripts" / "build_report.py")
    for sub in ("out_gap", "out_fixed"):
        res, led = f"{sub}/rank_summary_hr.json", f"{sub}.ledger.jsonl"
        rc, outp = run([BR, "brief", res, "--ledger", led], hr)
        if rc:
            fails.append(("리포트", f"{sub} brief 실패", outp[-300:]))
            continue
        cands = json.loads((hr / sub / "candidates.json").read_text(encoding="utf-8"))
        kinds = {(k["brand"], k["kind"]) for k in cands}
        if not {("코지마", "faster"), ("노비타", "opposite")} <= kinds:
            fails.append(("후보", f"{sub}: 품목보다 빠른 브랜드 · 품목과 반대로 움직이는 브랜드 후보를 내지 못했다", str(sorted(kinds))))
            continue
        weak_rank = [k for k in cands if k["kind"] == "rank" and "별칭 누락" in k["why_weak"]]
        if (sub == "out_gap") != bool(weak_rank) and any(k["kind"] == "rank" for k in cands):
            fails.append(("후보", f"{sub}: 별칭 누락 의심이 순위 후보의 근거 강도에 반영되지 않았다(또는 의심이 없는데 낮췄다)", str(cands)[:200]))
        (hr / f"{sub}.an.json").write_text(json.dumps(neutral_analysis(cands), ensure_ascii=False), encoding="utf-8")
        rc, outp = run([BR, "assemble", res, "--ledger", led, "--analysis", f"{sub}.an.json", "-o", f"{sub}.report.json"], hr)
        rc2, outp2 = run([str(SKILL / "scripts" / "render_report.py"), f"{sub}.report.json", "-o", f"{sub}.html"], hr) if rc == 0 else (1, "")
        if rc or rc2:
            fails.append(("리포트", f"{sub} 리포트 조립 · 렌더 실패", (outp + outp2)[-300:]))
            continue
        rj = json.loads((hr / f"{sub}.report.json").read_text(encoding="utf-8"))
        consulting_checks(rj, fails, where=sub)
        if rj["meta"]["version"] != skill_version():
            fails.append(("리포트", "report.json meta.version 이 SKILL.md 판과 다르다", rj["meta"]["version"]))
        has_tbl = any(b.get("type") == "table" and "별칭 누락 의심" in b.get("caption", "") for sc in rj["sections"] for b in sc["blocks"])
        hold = "판정을 보류" in rj["boundary"]
        if (sub == "out_gap") != has_tbl or (sub == "out_gap") != hold:
            fails.append(("리포트", f"{sub}: 별칭 누락 의심 표 · 경계 문장의 판정 보류가 의심 유무와 맞지 않는다", rj["boundary"]))
        if "자사 관점은 생략" not in rj["boundary"] or rj["meta"].get("own"):
            fails.append(("리포트", f"{sub}: 자사 브랜드 없이 조립했는데 생략 표시가 없다", rj["boundary"]))
        # 판정 보류 사실(브랜드 없는 검색)을 답에 쓰면 — 의심이 있을 때만 막는다
        bad = neutral_analysis(cands)
        bad["lede"] = "브랜드 없는 검색이 품목의 {{NB_SHARE}}이므로 품목 콘텐츠부터 준비하기를 권합니다."
        (hr / f"{sub}.bad.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        rc, outp = run([BR, "assemble", res, "--ledger", led, "--analysis", f"{sub}.bad.json", "-o", f"{sub}.bad_report.json"], hr)
        if (sub == "out_gap") != (rc == 1 and "판정을 보류한 사실" in outp):
            fails.append(("리포트", f"{sub}: 판정 보류 사실을 답에 쓴 해석의 처리(의심 있으면 거부 · 없으면 통과)가 틀렸다", outp[-300:]))


def neutral_analysis(cands):
    """자사 없는 실행용 시험 해석 — 후보에서 기계적으로 채운다(문장 품질이 아니라 조립 경로를 시험한다)."""
    kf = next(k for k in cands if k["kind"] == "faster")
    ko = next((k for k in cands if k["kind"] == "opposite"), kf)
    cf, co = kf["code"], ko["code"]
    return {"thesis": {"text": f"{kf['brand']} 에 대응하는 메시지부터 파일럿합니다."},
            "exec_summary": {"situation": [f"{kf['brand']} 전년 대비 증감 {{{{{cf}_ABS}}}}, 품목 대비 빠른 증가"]},
            "lede": f"품목보다 빠르게 늘고 있는 {kf['brand']} 에 대응하는 쪽의 메시지부터 준비하기를 권합니다.",
            "headings": {"summary": f"{kf['brand']} 검색은 품목보다 빠르게 늘고 {ko['brand']} 검색은 품목과 다르게 움직이고 있습니다"},
            "support": [f"브랜드 {kf['brand']} 의 전년 대비 증감은 {{{{{cf}_ABS}}}}({{{{{cf}_YOY}}}})입니다.",
                        f"브랜드 {ko['brand']} 의 전년 대비 증감은 {{{{{co}_ABS}}}}({{{{{co}_YOY}}}})입니다."],
            "messages": [{"about": [kf["id"]], "head": f"{kf['brand']} 검색이 품목보다 빠르게 늘고 있습니다",
                          "points": [f"증감률은 품목보다 {{{{{cf}_GAP}}}} 높습니다.", f"전년 대비 증감은 {{{{{cf}_ABS}}}}입니다."],
                          "so_what": "대응하는 브랜드가 A1 의 첫 비교 대상입니다 (해석)"},
                         {"about": [ko["id"]], "head": f"{ko['brand']} 검색은 품목과 다른 방향입니다",
                          "points": [f"전년 대비 증감은 {{{{{co}_ABS}}}}입니다.", f"증감률은 {{{{{co}_YOY}}}}입니다."],
                          "so_what": "품목이 느는 동안의 변화여서 원인은 따로 가려야 합니다 (가설)"}],
            "implication": {"html": f"{kf['brand']} 에 대응하는 메시지를 먼저 준비하는 순서를 권합니다.", "unreviewed": ["판매 · 재고 · 가격 자료"]},
            "actions": [{"id": "A1", "title": f"{kf['brand']} 에 대응하는 메시지 초안 작성", "target": kf["brand"], "why": f"증감 {{{{{cf}_ABS}}}}",
                         "metric": "대응하는 브랜드의 검색 유입(사내 지표)", "expand": "유입 증가", "stop": "유입 변화 없음"}]}


def recent_direction(tmp, fails):
    """최근 석 달 방향이 열두 달과 다른 브랜드의 후보는 근거 강도가 낮아야 한다(합성 픽스처의 최근 석 달을 꺾어 확인)."""
    d = tmp / "recent"
    d.mkdir()
    for f in ("brands.json", "stage1_ads_metrics.json"):
        shutil.copy(tmp / f, d / f)
    s2 = json.loads((FX / "stage2_all.json").read_text(encoding="utf-8"))
    for row in s2["data"]:
        if "호카" in row["keyword"]:
            for m in row["monthly_volume"]:
                if m["month"] in ("2026-07", "2026-08", "2026-09"):
                    m["total"] = m["total"] // 4
    (d / "stage2_all.json").write_text(json.dumps(s2, ensure_ascii=False), encoding="utf-8")
    rc, out = run([str(SKILL / "scripts" / "rank_brands.py"), "stage2_all.json", "--config", "brands.json", "--category", CAT,
                   "--stage1", "stage1_ads_metrics.json", "--queried-at", "2026-11-19", "--outdir", "out"], d)
    if rc:
        fails.append(("최근 석 달", "최근 석 달을 꺾은 픽스처에서 rank_brands 비정상 종료", out[-300:]))
        return
    for raw, step in (("stage1_ads_metrics.json", "1단"), ("stage2_all.json", "2단")):
        run([str(SKILL / "scripts" / "log_call.py"), "--ledger", "ledger.jsonl", "--step", step, "--raw", raw, "--at", "2026-11-19 10:00"], d)
    rc, out = run([str(SKILL / "scripts" / "build_report.py"), "brief", f"out/rank_summary_{CAT}.json", "--ledger", "ledger.jsonl"], d)
    if rc:
        fails.append(("최근 석 달", "brief 실패", out[-300:]))
        return
    cands = [k for k in json.loads((d / "out" / "candidates.json").read_text(encoding="utf-8")) if "호카" in json.dumps(k, ensure_ascii=False)]
    hit = [k for k in cands if "최근 3개월" in (k.get("why_weak") or "") and k.get("strength") == "낮음"]
    if not cands or not hit:
        fails.append(("최근 석 달", "최근 석 달 방향이 열두 달과 다른데 후보의 근거 강도가 낮아지지 않는다", str([(k.get("id"), k.get("strength"), k.get("why_weak")) for k in cands])))


def four_steps(tmp, fails):
    """리포트 네 단계 — brief → (해석) → review-task · review → assemble. 문서 예시 명령을 돌린 뒤의 tmp 에서 실행한다."""
    BR = str(SKILL / "scripts" / "build_report.py")
    RES, OWN = f"out/rank_summary_{CAT}.json", "아식스"
    base = [RES, "--ledger", "ledger.jsonl", "--own", OWN]
    ASM = base + ["--spelling", "both"]                # 픽스처는 자사 · 견줄 상대의 순위가 세는 기준에 따라 달라진다 → 조립에 기준 선택이 필요하다
    AN = json.loads((FX / "analysis.json").read_text(encoding="utf-8"))
    check = lambda ok, why, d="": fails.append(("네 단계", why, d)) if not ok else None

    rc, out = run([BR, "brief"] + base, tmp)
    check(rc == 0 and all((tmp / "out" / f).is_file() for f in ("brief.md", "facts.json", "candidates.json", "analysis.template.json")),
          "brief 가 해석 입력 · 사실 · 후보 · 작성 틀을 내지 않는다", out[-300:])
    if rc:
        return
    facts = json.loads((tmp / "out" / "facts.json").read_text(encoding="utf-8"))
    cands = json.loads((tmp / "out" / "candidates.json").read_text(encoding="utf-8"))
    brief = (tmp / "out" / "brief.md").read_text(encoding="utf-8")
    check("주인공은 브랜드" in brief and "확인은 할 일이 아니다" in brief and "합쇼체" in brief and "자사는 아식스" in brief, "brief 에 해석 규칙 · 자사 표시가 없다")
    kinds = {(k["brand"], k["kind"]) for k in cands}
    want = {("호카", "faster"), ("호카", "rank"), ("호카", "share"), ("호카", "driver"), ("아디다스", "opposite"), ("아디다스", "rank"), ("온러닝", "faster"), ("아식스", "own_gap")}
    check(kinds == want, "후보(품목과 다르게 움직이는 브랜드)가 픽스처 기대와 다르다", f"{sorted(kinds)}")
    check(all(set(k) >= {"id", "kind", "brand", "facts", "strength", "why_weak"} and k["strength"] in ("중간", "낮음") and (k["strength"] == "중간") == (not k["why_weak"]) for k in cands),
          "후보에 id · kind · 대상 · 근거 사실 · 근거 강도 · 약한 이유가 없다")
    check(not any(k["brand"] in ("써코니", "미즈노") for k in cands), "전년 검색량이 작은 브랜드가 후보에 올랐다(T4)")
    weak = {(k["brand"], k["kind"]) for k in cands if k["strength"] == "낮음"}
    check({("호카", "rank"), ("아디다스", "rank"), ("온러닝", "faster"), ("아식스", "own_gap")} == weak, "근거 강도 낮음(표기 합산 순위 · 세 해 흐름 없음 · 세는 방법에 따라 달라지는 가장 가까운 브랜드)이 기대와 다르다", str(sorted(weak)))
    check("B9_YOY" not in facts and "B9_LY" in facts and facts.get("UP_RATE", {}).get("small_base") == facts["N_BR"]["value"] < 10
          and facts["OWN_GAP_LY"]["value"] - facts["OWN_GAP_NOW"]["value"] == -facts["OWN_GAP_CHG"]["value"],
          "사실 목록 — 게이트 미만 증감률 제외 · 분모 작은 비율의 small_base · 자사 차이 계산이 틀렸다")

    def assemble_with(mut, tag, own=True, extra=()):
        an = json.loads(json.dumps(AN))
        mut(an)
        (tmp / f"{tag}.json").write_text(json.dumps(an, ensure_ascii=False, indent=1), encoding="utf-8")
        return run([BR, "assemble", RES, "--ledger", "ledger.jsonl"] + (["--own", OWN, "--spelling", "both"] if own else []) + ["--analysis", f"{tag}.json", "-o", f"{tag}_report.json"] + list(extra), tmp)

    rc, out = run([BR, "assemble"] + ASM + ["--analysis", "out/analysis.template.json", "-o", "tpl_report.json"], tmp)
    check(rc == 1 and not (tmp / "tpl_report.json").exists(), "작성 틀(analysis.template.json)을 그대로 조립했다", out[-300:])

    def m_plain(an): an["support"][0] = "아식스는 전년 열두 달보다 {{B2_ABS}} 늘었다."
    def m_num(an): an["lede"] = an["lede"].replace("파일럿하는", "100,772건 파일럿하는")
    def m_unknown(an): an["support"][1] = "호카는 같은 기간 {{B3_NOPE}} 늘고 있습니다."
    def m_share(an): an["messages"][0]["points"][2] = "품목 안 점유율은 {{B3_SH_LY}}에서 {{B3_SH_NOW}}로 커지고 있습니다."
    def m_small(an): an["messages"][2]["points"][1] = "증감률을 낸 브랜드의 {{UP_RATE}}가 전년보다 많습니다."
    def m_dir(an): an["messages"][2]["points"][0] = "아디다스는 전년 열두 달보다 {{B5_ABS}} 늘고 있습니다."
    def m_gated(an): an["messages"][2]["head"] = "써코니는 품목이 느는 동안 다르게 움직이고 있습니다"
    def m_fast(an): an["messages"][1]["head"] = "아식스가 가장 빠르게 늘고 있습니다"
    def m_check(an): an["actions"][0]["title"] = "호카 검색량 추이 확인"
    def m_sched(an): an["actions"][0]["title"] = "2027-01까지 아식스 러닝화 메시지 초안 작성"
    def m_cell(an): an["actions"][0]["why"] = "호카가 품목보다 빠르게 늘고 있습니다"
    def m_noown(an): an["actions"][0]["target"] = "호카"
    def m_total(an):
        for m in an["messages"]: m["about"] = ["total"]
    for mut, tag, want_msg in ((m_plain, "plain", "합쇼체"), (m_num, "num", "사실 목록을 거치지 않은 숫자"), (m_unknown, "unknown", "사실 목록에 없는 ID"),
                               (m_share, "share", "«점유»"), (m_small, "small", "분모가"), (m_dir, "dir", "값은 줄었는데"), (m_gated, "gated", "증감률을 내지 않은 브랜드"),
                               (m_fast, "fast", "증감률 1위"), (m_check, "chk", "확인 · 점검은 할 일이 아니다"), (m_sched, "sched", "실행 시기"),
                               (m_cell, "cell", "명사형"), (m_noown, "noown", "자사(아식스)를 대상으로 한 할 일"), (m_total, "total", "주인공은 브랜드")):
        rc, out = assemble_with(mut, tag)
        check(rc == 1 and want_msg in out and not (tmp / f"{tag}_report.json").exists(), f"assemble 이 «{want_msg}» 위반을 막지 않는다({tag})", out[-300:])
    # 자사 브랜드 없이 — 자사 사실(OWN_…)과 «자사»를 쓴 견본 해석은 거부된다
    rc, out = assemble_with(lambda an: None, "ownless", own=False)
    check(rc == 1 and ("자사 브랜드를 받지 않았다" in out or "사실 목록에 없는 ID" in out), "자사 브랜드 없이도 «자사» 문장을 조립했다", out[-300:])
    (tmp / "neutral.json").write_text(json.dumps(neutral_analysis(cands), ensure_ascii=False), encoding="utf-8")
    rc, out = run([BR, "assemble", RES, "--ledger", "ledger.jsonl", "--analysis", "neutral.json", "-o", "neutral_report.json"], tmp)
    nr = json.loads((tmp / "neutral_report.json").read_text(encoding="utf-8")) if rc == 0 else {}
    check(rc == 0 and "자사 관점은 생략" in nr.get("boundary", "") and not any(k.startswith("OWN_") for k in nr.get("facts", {}))
          and nr["meta"].get("focus") and nr.get("thesis", {}).get("text") and nr.get("exec_summary", {}).get("action"),
          "자사 브랜드 없는 실행 — 생략 표시가 없거나 자사 사실이 나왔거나 주목할 변화(meta.focus) · 핵심 판단 · 경영진 요약이 없다", out[-300:])
    (tmp / "ctx.json").write_text(json.dumps({"brands": {"ours": ["없는브랜드", OWN]}}, ensure_ascii=False), encoding="utf-8")
    rc, out = run([BR, "brief", RES, "--ledger", "ledger.jsonl", "--context", "ctx.json"], tmp)
    check(rc == 0 and "자사 아식스" in out, "--context 의 brands.ours 에서 자사 브랜드를 읽지 못했다", out[-200:])
    rc, out = run([BR, "brief", RES, "--ledger", "ledger.jsonl", "--own", "없는브랜드"], tmp)
    check(rc != 0, "순위에 없는 자사 브랜드를 받고도 진행했다", out[-200:])
    run([BR, "brief"] + base, tmp)

    # 결론에 닿는 표기 문제 — 기준 선택 없이는 조립하지 않는다 · 두 기준 병기 · 확인한 보수 기준
    check("결론에 닿는 표기 문제" in brief and "--spelling both" in brief, "brief 가 결론에 닿는 표기 문제와 조립 선택지를 알리지 않는다")
    rc, out = run([BR, "assemble"] + base + ["--analysis", "analysis.json", "-o", "nospell.json"], tmp)
    check(rc == 1 and "결정 필요" in out and "--spelling both" in out and not (tmp / "nospell.json").exists(),
          "자사 · 견줄 상대의 순위가 세는 기준에 따라 달라지는데 기준 선택 없이 조립했다", out[-300:])
    rc, out = run([BR, "assemble"] + base + ["--spelling", "conservative", "--analysis", "analysis.json", "-o", "noby.json"], tmp)
    check(rc == 1 and "--spelling-by" in out, "확인한 사람 없이 보수 기준으로 확정했다", out[-200:])
    rc, out = run([BR, "assemble"] + base + ["--spelling", "conservative", "--spelling-by", "시험 담당", "--analysis", "analysis.json", "-o", "cons.json"], tmp)
    cs = json.loads((tmp / "cons.json").read_text(encoding="utf-8")) if rc == 0 else {}
    if cs:
        sm = next(sc for sc in cs["sections"] if sc["kind"] == "summary")["blocks"]
        check("세는 기준에 따라 달라지는 결론" not in cs["lede_html"] and any("보수 기준으로 확정했습니다(확인 시험 담당)" in x for x in sm[-2]["items"])
              and not any(q["q"].startswith("표기 합산 시 순위가") for q in sm[-1]["questions"]),
              "보수 기준 확정 — 병기 줄이 남았거나 확인 기록 · 다음 질문 정리가 없다")
    else:
        check(False, "확인한 사람을 적은 보수 기준 확정을 조립하지 못한다", out[-300:])
    def m_nostd(an): an["lede"] = an["lede"].replace("보수 기준으로 ", "").replace("보수 기준 ", "")
    rc, out = assemble_with(m_nostd, "nostd")
    check(rc == 1 and "세는 기준" in out, "답에 세는 기준이 없는데 조립했다", out[-300:])
    rc, out = run([BR, "assemble"] + ASM + ["--analysis", "analysis.json", "-o", "both.json"], tmp)
    bo = json.loads((tmp / "both.json").read_text(encoding="utf-8")) if rc == 0 else {}
    if bo:
        qs = next(sc for sc in bo["sections"] if sc["kind"] == "summary")["blocks"][-1]["questions"]
        check("세는 기준에 따라 달라지는 결론" in bo["lede_html"] and "{{OWN_GAP_HI}}" in bo["lede_html"] and "아디다스" in bo["lede_html"]
              and "두 기준을 함께" in bo["boundary"] and qs[0]["q"].startswith("표기 합산 시 순위가"),
              "두 기준 병기 — 답 카드의 병기 줄 · 경계 문장 · 맨 앞 다음 질문이 없다", bo.get("lede_html", "")[-200:])
    else:
        check(False, "두 기준 병기로 조립하지 못한다", out[-300:])

    # 검토 — 과제 · 지문 · --require-review
    rev = tmp / "out" / "review.json"
    rev.unlink(missing_ok=True)
    rc, out = run([BR, "assemble"] + ASM + ["--analysis", "analysis.json", "-o", "rr.json", "--require-review"], tmp)
    check(rc == 1 and "PASS 기록이 없다" in out, "--require-review 인데 검토 기록 없이 조립했다", out[-200:])
    rc, out = run([BR, "assemble"] + ASM + ["--analysis", "analysis.json", "-o", "draft.json"], tmp)
    dr = json.loads((tmp / "draft.json").read_text(encoding="utf-8")) if rc == 0 else {}
    check(rc == 0 and "판정 전 초안" in dr.get("boundary", "") and dr["meta"].get("review") == "none"
          and dr["meta"].get("unit") == "품목" and dr["meta"].get("exhibit_level") == "브랜드" and dr["meta"].get("own") == OWN
          and any(b.get("type") == "table" and "독립 검토 기록" in b.get("caption", "") for sc in dr["sections"] for b in sc["blocks"]),
          "검토 전 조립 — 초안 표시 · meta(unit · exhibit_level · review · own) · 부록 검토 표가 없다", out[-300:])
    if dr:
        sm = next(sc for sc in dr["sections"] if sc["kind"] == "summary")["blocks"]
        charts = [b for b in sm if b.get("type") == "chart"]
        first_msg = next(i for i, b in enumerate(sm) if b.get("type") == "message")
        check(len(charts) == 2 and all(sm.index(c) < first_msg for c in charts) and all(len(c["data"]["labels"]) >= 8 for c in charts)
              and "품목 전체" in charts[1]["data"]["labels"] and any("자사" in x for x in charts[0]["data"]["labels"]),
              "핵심 그림 — 브랜드 전체를 같은 축으로 보이는 그림 두 장(검색량 · 증감률과 품목 전체)이 메시지 앞에 없다")
        body = [dr["boundary"]] + sm[-2]["items"] + [q["q"] for q in sm[-1]["questions"]] + [b["html"] for sc in dr["sections"] for b in sc["blocks"] if b.get("type") == "paragraph"]
        plain_end = [t for t in body if not re.search(r"(?:니다|니까)(?:\([^)]*\))?[.?]?\s*$", re.sub(r"\{\{\w+\}\}", "", t).strip())]
        check(not plain_end, "빌더가 내는 고정 문장(경계 · 위험 · 다음 질문 · 부록 문단)이 합쇼체가 아니다", str(plain_end[:2]))
        blob = json.dumps(dr, ensure_ascii=False)
        check("점유" not in blob and "세그먼트" not in blob, "리포트에 «점유» 또는 판정을 거치지 않은 «세그먼트» 낱말이 있다")
    rc, out = run([BR, "review-task"] + base + ["--analysis", "analysis.json"], tmp)
    task = (tmp / "out" / "review_task.md").read_text(encoding="utf-8") if rc == 0 else ""
    check(rc == 0 and "쓰지 않은 검토자" in task and "OWN_GAP_NOW" in task and '"verdict"' in task and "**자사**" in task and "**검색량 기준**" in task,
          "review-task 가 과제(공통 기준 + 스킬 기준 · 사실 · 해석)를 내지 않는다", out[-200:])
    run([BR, "review", RES, "--analysis", "analysis.json", "--verdict", "PASS", "--by", "시험 검토자", "--date", "2026-11-28"], tmp)
    rc, out = run([BR, "assemble"] + ASM + ["--analysis", "analysis.json", "-o", "ok.json", "--require-review"], tmp)
    ok = json.loads((tmp / "ok.json").read_text(encoding="utf-8")) if rc == 0 else {}
    check(rc == 0 and ok["meta"]["review"] == "PASS" and "초안" not in ok["boundary"] and "반영 전" not in ok["boundary"], "PASS 기록이 있는데 초안 표시가 남았다", out[-200:])
    rc, out = assemble_with(lambda an: an["support"].__setitem__(1, "호카는 같은 기간 {{B3_ABS}} 늘고 있습니다."), "edited", extra=["--require-review"])
    check(rc == 1 and "PASS 기록이 없다" in out, "해석을 고쳤는데 앞선 PASS 가 그대로 통했다(검토 지문)", out[-200:])
    for i in range(3):
        rc, out = run([BR, "review", RES, "--analysis", "edited.json", "--verdict", "REVISE", "--by", "시험 검토자"], tmp)
    check(rc == 3, "세 번째 REVISE 에서 멈춤 신호(종료 코드 3)를 내지 않는다", out[-200:])

    # 견본 = 빌더 출력 (견본 해석 + 견본 검토 기록 · 호출 시각만 빼고 대조)
    shutil.copyfile(FX / "review.json", rev)
    log = json.loads(rev.read_text(encoding="utf-8"))
    sha = __import__("hashlib").sha256((FX / "analysis.json").read_bytes()).hexdigest()[:16]
    last = next((r for r in reversed(log) if r["sha"] == sha), None)
    check(last is not None, "견본 해석(assets/fixtures/analysis.json)이 검토 기록(review.json)의 지문과 다르다 — 해석을 고쳤으면 다시 검토받는다")
    rc, out = run([BR, "assemble"] + ASM + ["--analysis", "analysis.json", "--subtitle-note", NOTE, "--estimate", "244", "-o", "ex.json"]
                  + (["--require-review"] if last and last["verdict"] == "PASS" else []), tmp)
    if rc:
        check(False, "견본 해석을 조립하지 못한다", out[-300:])
        return
    if os.environ.get("LM_WRITE_EXAMPLE"):                # 합성 기대 파일 다시 만들기 — 빌더 출력을 그대로 쓴다(실측 견본은 건드리지 않는다)
        shutil.copyfile(tmp / "ex.json", EXPECTED)
    strip = lambda r: [c.pop("at", None) for c in r["provenance"]["calls"]] and r
    got, ex = strip(json.loads((tmp / "ex.json").read_text(encoding="utf-8"))), strip(json.loads(EXPECTED.read_text(encoding="utf-8")))
    check(got["meta"]["subtitle"].startswith(NOTE + " · "), "--subtitle-note 표시가 부제 앞에 붙지 않는다", got["meta"]["subtitle"])
    check(got == ex, "합성 기대 파일(assets/fixtures/report.expected.json)이 빌더 출력과 다르다 — 기대 파일을 다시 만든다",
          str([k for k in got if got.get(k) != ex.get(k)]))
    check(ex["meta"].get("review") == (last or {}).get("verdict"), "합성 기대 파일의 검토 상태가 검토 기록과 다르다", str(ex["meta"].get("review")))


def skill_version():
    m = re.search(r'^\s*version:\s*"?([\d.]+)"?', (SKILL / "SKILL.md").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else ""


CHECK_WORDS = re.compile(r"(?:확인|살펴|점검|지켜보|다시\s*(?:잰|재|본|보))[가-힣]*\s*\.?$")
SCREEN_JARGON = ["하한", "상한", "기저 게이트", "1단", "2단", "묶음", "D1", "D2", "점유", "세그먼트", "논브랜드"]


def consulting_checks(r, fails, where="리포트"):
    """컨설팅 한 장 칸 — layout · 답(먼저 할 일) · support · 숫자 칩 · 핵심 그림 · 메시지 · 의미 · 권고 · 위험 · 다음 · 받침 접힘."""
    w = f"컨설팅 한 장({where})"
    if (r.get("meta") or {}).get("layout") != "consulting":
        fails.append((w, "meta.layout 이 consulting 이 아니다", str(r.get("meta"))))
        return
    F = r.get("facts") or {}
    sm = next((s for s in r["sections"] if s["kind"] == "summary"), {"blocks": []})
    B = sm["blocks"]
    typ = lambda t: [b for b in B if b.get("type") == t]
    if not B or B[0].get("type") != "chart" or B[0].get("chart") != "bar":
        fails.append((w, "요약 섹션의 첫 블록이 핵심 그림(브랜드별 검색량 막대)이 아니다", str(B[0].get("type") if B else None)))
    else:
        labs = B[0]["data"]["labels"]
        if not any("브랜드 없는 검색" in x for x in labs) or not any("1위" in x for x in labs):
            fails.append((w, "핵심 그림에 브랜드 없는 검색 막대 · 1위 표시가 없다", str(labs)))
    if "<b>먼저 할 일</b> A1" not in r.get("lede_html", ""):
        fails.append((w, "답(lede_html)에 «먼저 할 일 A1»이 없다", r.get("lede_html", "")[:120]))
    if any(x in r.get("lede_html", "") for x in ("개 가운데", "개 중")):
        fails.append((w, "답이 데이터 설명(개수 나열)이다", r["lede_html"][:120]))
    if not 2 <= len(r.get("support") or []) <= 3:
        fails.append((w, "support 는 답을 받치는 사실 문장 2~3개", str(len(r.get("support") or []))))
    kp = r.get("kpis") or []
    if not kp or any(k["fact"] not in F for k in kp):
        fails.append((w, "숫자 칩이 없거나 사실 목록 밖 값을 쓴다", str(kp)))
    for k in kp:                                       # 증감률 칩은 절대 증감 칩과 함께(계약 §3-1)
        if "증감률" in k["label"] and not any("증감" in x["label"] and "증감률" not in x["label"] for x in kp):
            fails.append((w, "증감률 칩에 절대 증감 칩이 없다", k["label"]))
    for k in kp:
        if ("증감" in k["label"]) and not F[k["fact"]].get("signed"):
            fails.append((w, "증감 사실에 signed 가 없다", k["label"]))
    ms = typ("message")
    if not 2 <= len(ms) <= 4:
        fails.append((w, "메시지는 2~4개", str(len(ms))))
    heads = [m["head"] for m in ms]
    if len(set(heads)) != len(heads):
        fails.append((w, "메시지 헤드라인이 겹친다", str(heads)))
    for m in ms:
        if not 2 <= len(m.get("points") or []) <= 4 or not re.search(r"\((?:해석|가설)\)\s*$", m.get("so_what", "")) or m.get("strength") not in ("중간", "낮음"):
            fails.append((w, f"메시지 {m.get('id')} — 사실 2~4 · so_what (해석)/(가설) 끝 · 근거 강도", m.get("so_what", "")[-40:]))
    imp = typ("implication")
    if len(imp) != 1 or "권합니다" not in imp[0]["html"] or not imp[0].get("unreviewed"):
        fails.append((w, "의미(implication)는 «…을 권합니다» 하나 + unreviewed", str(imp)[:120]))
    ts = typ("tasks")
    items = ts[0]["items"] if len(ts) == 1 else []
    if not 1 <= len(items) <= 3:
        fails.append((w, "권고(tasks)는 하나 · 할 일 1~3개", str(len(items))))
    for t in items:
        if CHECK_WORDS.search(t["title"]) or not t.get("why") or not (t.get("kpi") or {}).get("metric") or not t["kpi"].get("rule"):
            fails.append((w, f"할 일 {t['id']} — 확인이 아닌 할 일 · why · kpi(metric · rule) 필수", t["title"]))
    if items and items[0]["id"] != "A1":
        fails.append((w, "먼저 할 일이 A1 이 아니다", items[0]["id"]))
    if len(typ("risks")) != 1 or not any("판매" in x for x in typ("risks")[0]["items"]):
        fails.append((w, "위험(risks) 하나 — «검색은 판매가 아니다» 포함", ""))
    nx = typ("next")
    if len(nx) != 1 or not nx[0].get("questions") or any(not q.get("branches") for q in nx[0]["questions"]):
        fails.append((w, "다음(next) 하나 — 질문마다 결과별 행동(branches)", ""))
    for s in r["sections"][1:]:
        if s["kind"] != "appendix" and not s.get("fold"):
            fails.append((w, f"받침 섹션 {s['kind']} 이 접혀 있지 않다", s["title"]))
    if any(t == s["title"] for s in r["sections"] for t in ("같은 정의로 다음 기준월을 다시 잰다", "최근 12개월은 전년과 같은 묶음으로만 비교했다")):
        fails.append((w, "헤딩이 방법 · 확인 문장이다", ""))
    text = json.dumps({k: r.get(k) for k in ("lede_html", "support", "kpis")} | {"summary": sm, "titles": [s["title"] for s in r["sections"]]},
                      ensure_ascii=False)
    hit = [x for x in SCREEN_JARGON if x in text]
    if hit:
        fails.append((w, f"한 장 문구에 내부 용어 {hit}", ""))


def real_example(fails):
    """실측 견본(assets/report.example.json) — 렌더 통과 · 이 스킬 · 실측 표시 · 초안과 합성 표시 없음 · 실어서는 안 되는 문자열 없음."""
    path = SKILL / "assets" / "report.example.json"
    text = path.read_text(encoding="utf-8")
    ex = json.loads(text)
    meta = ex.get("meta", {})
    if meta.get("skill") != "rank-category-brands":
        fails.append(("report.example.json", "실측 견본이 이 스킬의 결과 모양이 아니다", str(meta.get("skill"))))
    if REAL_NOTE not in meta.get("subtitle", ""):
        fails.append(("report.example.json", "실측 견본 부제에 «실측 예시» 표시가 없다", meta.get("subtitle", "")))
    if meta.get("review") != "PASS":
        fails.append(("report.example.json", "실측 견본에 독립 검토 통과 기록이 없다", str(meta.get("review"))))
    with tempfile.TemporaryDirectory() as d:
        out = pathlib.Path(d) / "example.html"
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "render_report.py"), str(path), "-o", str(out)], capture_output=True, text=True)
        if r.returncode or not out.exists():
            fails.append(("report.example.json", "실측 견본이 렌더되지 않는다", (r.stdout + r.stderr)[-300:]))
            return
        html = out.read_text(encoding="utf-8")
    for word in FORBIDDEN:
        if word in text or word in html:
            fails.append(("report.example.json", f"실측 견본에 실어서는 안 되는 문자열 «{word}»", ""))
    if "{{" in html:
        fails.append(("report.example.json", "실측 견본 렌더에 치환되지 않은 사실 ID 가 남았다", ""))


def report(fails):
    if fails:
        print(f"selftest_rank 실패 {len(fails)}건")
        for n, why, d in fails:
            print(f"  ✗ {n}: {why}")
            if d:
                print(f"      {d.strip()[:300]}")
        return 1
    print("selftest_rank 통과 — 문서 예시 명령 · 컬럼 · 함정(T1·T2·T3·T4·T5·T6·T8) · 리포트 원장 · "
          "리포트 네 단계(brief · 검사 · 검토 지문 · 견본 = 빌더 출력) · v0.1.1 회귀(패밀리 귀속 · 분야어 든 별칭 · 별칭 누락 의심) 검증 (API 호출 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
