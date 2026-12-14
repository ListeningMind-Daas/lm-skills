#!/usr/bin/env python3
"""spot-trends 실행 폴더 → 리포트 세 문서 입력(report.json). 저장 파일만 읽는다(API · 네트워크 없음).

    python3 scripts/to_report.py <실행 폴더> -o report.json [--category 선크림] [--gl kr] [--queried-at 2026-12-09]
        [--review review.json]          # {"verdict": "PASS", "reviewer": "…", "date": "…", "note": "…"}
    python3 scripts/render_report.py report.json -o report.html --no-pptx

읽는 파일(실행 폴더) — trend_signals_*.csv(주 모드 · _w12 · _inclast 제외) · trend_issue_only_*.csv · issue_meta.json ·
check_refmonth.txt · ledger.json(호출마다 endpoint · note · est · cost · returned · out · at) · body_*.json(호출 조건)
핵심 판단 · 실행 과제 · 후속 검증 과제는 write_alert.py 의 decide() 와 같은 결정을 쓴다(알림 md 와 리포트가 같은 답).
문구의 숫자는 모두 사실 목록(facts)의 {{ID}} 로만 쓴다. 계정의 월간 누적 사용량은 읽지도 싣지도 않는다.
"""
from __future__ import annotations

import argparse, csv, json, pathlib, re, sys
from types import SimpleNamespace

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import write_alert as WA  # noqa: E402  같은 결정(decide)

SKILL = HERE.parent.name
COPY = {"thesis": 60, "head": 45, "point": 70, "so_what": 80, "question": 32, "appx": 20}
GRADE_TIERS = (("S", 50, 6, 0), ("A", 30, 3, -20), ("B", 15, 2, None))   # trend_signals.py ABS_TIERS 와 같다 [가정]


def skill_version():
    t = (HERE.parent / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r"^\s*version:\s*\"?([\w.]+)", t, re.M)
    return m.group(1) if m else "?"


def rows(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def pick(run: pathlib.Path, pat: str, skip=("_w12", "_inclast", "_issue_only")):
    hits = sorted(p for p in run.glob(pat) if not any(s in p.stem for s in skip))
    return hits[0] if hits else None


def win(end: str, n: int, back_years=0):
    y, m = int(end[:4]) - back_years, int(end[5:7])
    k = y * 12 + m - 1 - (n - 1)
    return f"{k // 12}-{k % 12 + 1:02d}~{y}-{m:02d}"


class Facts(dict):
    def add(self, fid, value, unit, label, source, calc, signed=False, digits=None):
        f = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc}
        if signed:
            f["signed"] = True
        if digits is not None:
            f["digits"] = digits
        self[fid] = f
        return "{{" + fid + "}}"


def build(run: pathlib.Path, a) -> dict:
    sig_p = pick(run, "trend_signals_*.csv")
    if not sig_p:
        sys.exit(f"{run}: trend_signals_*.csv 가 없다")
    R = rows(sig_p)
    io_p = pick(run, "trend_issue_only_*.csv", skip=("_w12", "_inclast"))
    IO = rows(io_p) if io_p else []
    meta = json.loads((run / "issue_meta.json").read_text(encoding="utf-8")) if (run / "issue_meta.json").is_file() else {}
    ledger = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    ref, end = R[0]["data_ref_month"], R[0]["window_end"]
    txt = (run / "trend_signals.txt").read_text(encoding="utf-8") if (run / "trend_signals.txt").is_file() else ""
    m = re.search(r"계산 창 (\d+)개월", txt)
    W = int(m.group(1)) if m else 3
    seed = (meta.get("seeds") or [a.category or "?"])[0]
    cat = a.category or seed
    queried = a.queried_at or (ledger[0].get("at") or "")[:10]
    gate = int(re.search(r"gate (\d[\d,]*)", (run / "request.md").read_text(encoding="utf-8")).group(1).replace(",", "")) \
        if (run / "request.md").is_file() and re.search(r"gate (\d[\d,]*)", (run / "request.md").read_text(encoding="utf-8")) else 3000
    gl = a.gl
    if not gl:
        for b in sorted(run.glob("body_*.json")):
            gl = json.loads(b.read_text(encoding="utf-8")).get("gl") or gl
            if gl:
                break
    gl = gl or "kr"

    # ── 같은 결정 (write_alert.decide)
    live = [r for r in R if not r["gated_out"]]
    graded = [r for r in R if r["grade"]]
    basis = next((r.get("grade_basis") for r in live if r.get("grade_basis")), "")
    small = len(live) < max(WA.SMALL_POOL_ABS, WA.SMALL_POOL_SHARE * len(R))
    ns = SimpleNamespace(category=cat, gate=gate, issue_only=str(io_p) if io_p else None, gl=gl, queried_at=queried)
    D = WA.decide(ns, R, live, graded, meta, small, basis)
    focus = D["focus"]

    # ── 호출 기록 (원장 그대로 · 계정 누적 사용량 제외)
    calls, call_of = [], {}
    for i, c in enumerate(ledger, 1):
        cid = f"C{i}"
        ep, note, out = c.get("endpoint", ""), c.get("note", ""), c.get("out", "")
        body = run / ("body_" + out) if out else None
        if body and not body.is_file():                   # 수집 스크립트는 호출 조건을 body_ads · body_all 로 남긴다
            body = run / ("body_ads.json" if ("ads_metrics" in note or "ads_metrics" in out) else "body_all.json")
        bd = json.loads(body.read_text(encoding="utf-8")) if body and body.is_file() else {}
        if ep.startswith("trend_finder"):
            tool, step = "trend_finder", "이슈 후보"
            params = f"검색어 {bd.get('keyword', seed)} · 최근 {bd.get('period_days', '?')}일 · 최대 {bd.get('limit', '?')}건"
            purpose, through, key = "최근 급상승 이슈에서 후보 모으기", None, "tf"
        elif "ads_metrics" in note or bd.get("data_type") == "ads_metrics":
            tool, step = "keyword_info", "검색량 스크린"
            params = f"검색량 요약 조회 · 국가 {gl} · 검색어 {len(bd.get('keywords') or [])}개"
            purpose, through, key = "후보의 최근 3개월 평균 검색량으로 월별 조회 대상 고르기", None, "screen"
        else:
            tool, step = "keyword_info", "월별 검색량"
            params = f"월별 검색량 · 성 · 연령 조회 · 국가 {gl} · 검색어 {len(bd.get('keywords') or [])}개"
            purpose, through, key = "스크린을 통과한 검색어의 월별 검색량", ref, "all"
        call_of[key] = cid
        calls.append({"id": cid, "step": step, "at": (c.get("at") or "").replace("T", " ")[:16], "tool": tool, "params": params,
                      "purpose": purpose, "returned": c.get("returned"), "cost": c.get("cost", 0), "raw": out,
                      "data_through": through, "status": "정상"})
    C_ALL = call_of.get("all", "C1")
    C_TF = call_of.get("tf", "C1")
    C_SC = call_of.get("screen", C_TF)

    F = Facts()
    LAB_REAL, LAB_EST, LAB_ASM = "[실제 데이터]", "[추정]", "[가정]"
    w_now, w_prev = win(end, W), win(end, W, 1)
    gname = lambda r: f"«{r['keyword']}»"

    # 판정 검색어 — 등급 → 성장률 순으로 T1… (T1 = 주목할 변화)
    order = sorted(R, key=lambda r: (r is not focus, not r["grade"], WA.GRADE_ORDER.get(r["grade"], 9), -float(r["growth"] or 0)))
    T = {}
    for i, r in enumerate(order, 1):
        k = f"T{i}"
        T[r["keyword"]] = k
        prev, now = int(float(r["volume_prev_year_window"])), int(float(r["volume_window"]))
        F.add(f"{k}_PREV", prev, "건", LAB_REAL, C_ALL, f"«{r['keyword']}» 전년 동기 {W}개월({w_prev}) 월 검색량 합")
        F.add(f"{k}_NOW", now, "건", LAB_REAL, C_ALL, f"«{r['keyword']}» 최근 {W}개월({w_now}) 월 검색량 합 · 마지막 달 제외")
        F.add(f"{k}_ABS", now - prev, "건", LAB_REAL, C_ALL, "최근 3개월 합 − 전년 동기 3개월 합", signed=True)
        F.add(f"{k}_YOY", round(float(r["growth"]) * 100, 1), "%", LAB_REAL, C_ALL, "최근 3개월 합 ÷ 전년 동기 3개월 합 − 1", signed=True)
        if r["accel"] != "":
            F.add(f"{k}_GPREV", round((float(r["growth"]) - float(r["accel"])) * 100, 1), "%", LAB_REAL, C_ALL,
                  "직전 3개월 합 ÷ 그 전년 동기 3개월 합 − 1 (= 최근 증감률 − 가속도)", signed=True)
            F.add(f"{k}_ACC", round(float(r["accel"]) * 100, 1), "%p", LAB_REAL, C_ALL, "최근 3개월 증감률 − 직전 3개월 증감률", signed=True)
        F.add(f"{k}_PER", int(r["persistence_months"] or 0), "개월", LAB_REAL, C_ALL,
              "기준 달부터 거슬러 전년 같은 달보다 많은 달이 이어진 개월 수")

    # 표기 묶음 — 표기만 다른 검색어의 합(상한) · 묶음마다 G1…(최근 3개월 합 큰 순)
    groups = {}
    for r in R:
        if not r["dup_of"]:
            groups.setdefault(r["canonical"], []).append(r)
    glist = sorted(groups.items(), key=lambda kv: -sum(int(float(x["volume_window"])) for x in kv[1]))
    G, gid_of = [], {}
    for i, (cn, rs) in enumerate(glist, 1):
        k = f"G{i}"
        prev = sum(int(float(x["volume_prev_year_window"])) for x in rs)
        now = sum(int(float(x["volume_window"])) for x in rs)
        label = " · ".join(x["keyword"] for x in sorted(rs, key=lambda x: x["keyword"]))
        lab = LAB_EST if len(rs) > 1 else LAB_REAL
        F.add(f"{k}_PREV", prev, "건", lab, C_ALL, f"표기 묶음 «{label}» 전년 동기 3개월 합(표기별 합의 합)")
        F.add(f"{k}_NOW", now, "건", lab, C_ALL, f"표기 묶음 «{label}» 최근 3개월 합(표기별 합의 합)")
        F.add(f"{k}_ABS", now - prev, "건", lab, C_ALL, "묶음 최근 3개월 합 − 묶음 전년 동기 3개월 합", signed=True)
        F.add(f"{k}_YOY", round((now / prev - 1) * 100, 1) if prev else None, "%", lab, C_ALL, "묶음 최근 3개월 합 ÷ 묶음 전년 동기 3개월 합 − 1", signed=True)
        G.append((k, label, rs, prev, now))
        for x in rs:
            gid_of[x["keyword"]] = k

    gv = {k: (pv, nw) for k, _, _, pv, nw in G}
    # 개수 · 기준값
    tf = next((c for c in meta.get("calls") or []), {})
    scr = meta.get("screen") or {}
    io_live = [o for o in IO if o["reason"] != "범위 밖 제외"]
    io_out = [o for o in IO if o["reason"] == "범위 밖 제외"]
    n_screen = sum(1 for o in io_live if o["reason"] == "스크린 탈락")
    n_noret = sum(1 for o in io_live if o["reason"] == "검색량 미반환")
    n_after = sum(1 for o in io_live if o.get("after_ref_month") == "예")
    cnt = lambda fid, v, calc, src=C_ALL, lab=LAB_REAL, unit="개": F.add(fid, v, unit, lab, src, calc)
    cnt("N_ROWS", len(live), "검색량으로 판정한 검색어 수(기저 기준 · 계산 가능)")
    cnt("N_GRADED", len(graded), "등급(S · A · B)이 붙은 검색어 수", lab=LAB_EST)
    cnt("N_PROV", sum(1 for r in R if r["provisional"]), "마지막 달 포함 여부에 따라 등급 · 부호가 달라지는 등급 신호 수", lab=LAB_EST)
    cnt("N_SPLIT", sum(1 for r in graded if r.get("group_growth_split")), "같은 표기 묶음 안에서 증감 방향이 갈리는 등급 신호 수", lab=LAB_EST)
    cnt("N_ISSUE", int(tf.get("returned") or 0), "급상승 이슈 조회 반환 건수", src=C_TF, unit="건")
    cnt("N_INSCOPE", int(tf.get("in_scope") or 0), "반환 이슈 중 범위 안 건수", src=C_TF, unit="건")
    cnt("N_EXCL", len(io_out), "범위 밖 낱말 목록으로 뺀 이슈 수", src=C_TF, lab=LAB_ASM, unit="건")
    cnt("N_UNVER", len(io_live), "범위 안 이슈 중 검색량으로 판정하지 못한 후보 수", src=C_SC, unit="건")
    cnt("N_SCREEN", n_screen, "최근 3개월 검색량이 스크린 기준 미만이라 월별 조회를 하지 않은 후보 수", src=C_SC, unit="건")
    cnt("N_NORET", n_noret, "검색량 응답에 행이 없던 후보 수", src=C_SC, lab="[데이터 공백]", unit="건")
    cnt("N_AFTER", n_after, "마지막 이슈 날짜가 데이터 기준월보다 늦은 후보 수", src=C_TF, unit="건")
    cnt("N_FRESH", len(WA.fresh_rows(R)), "기저가 기준 미만이거나 전년 0인 신생 검색어 수", lab=LAB_EST)
    cnt("N_CAND", len(scr.get("rows") or []), "검색량 스크린에 올린 후보 수", src=C_SC)
    cnt("N_SENT", len(scr.get("sent") or []), "스크린을 통과해 월별 조회한 검색어 수", src=C_SC)
    n_var = max(0, len(live) - len(scr.get("sent") or []))
    var_kw = [r["keyword"] for r in live if r["keyword"] not in set(scr.get("sent") or [])]
    scr_ret = next((c["returned"] for c in calls if c["step"] == "검색량 스크린"), None)
    n_scrvar = max(0, int(scr_ret or 0) - (len(scr.get("rows") or []) - n_noret)) if scr_ret is not None else 0
    if n_scrvar:
        cnt("N_SCRVAR", n_scrvar, "검색량 스크린 응답에 함께 온 표기 변형 수(응답 행 수 − 응답이 있던 후보 수)", src=C_SC)
    if n_var:
        cnt("N_VAR", n_var, "월별 조회 응답에 함께 온 표기 변형 검색어 수(판정 검색어 수 − 월별 조회 검색어 수)", src=C_ALL)
    F.add("GATE", gate, "건", LAB_ASM, "분석 설정 기본값(판정 기준)", "전년 동기 3개월 검색량 최소 기준 · 미만이면 증감률 판정 제외")
    F.add("SCREEN_GATE", int(scr.get("gate") or gate), "건", LAB_ASM, "분석 설정 기본값(스크린 기준)",
          "최근 3개월 평균 월 검색량 × 3 의 최소 기준 · 미만이면 월별 조회 제외")
    for g, gr, pe, ac in GRADE_TIERS:
        F.add(f"TH_{g}_G", gr, "%", LAB_ASM, "분석 설정 기본값(절대 기준)", f"{g} 등급 최소 증감률", digits=0)
        F.add(f"TH_{g}_P", pe, "개월", LAB_ASM, "분석 설정 기본값(절대 기준)", f"{g} 등급 최소 연속 상승 개월")
        if ac is not None and ac != 0:
            F.add(f"TH_{g}_A", ac, "%p", LAB_ASM, "분석 설정 기본값(절대 기준)", f"{g} 등급 최소 가속도", signed=True, digits=0)
    chk, sus, _ = WA.read_refmonth(str(run / "check_refmonth.txt")) if (run / "check_refmonth.txt").is_file() else (None, None, [])
    if sus is not None:
        F.add("SUSP", sus, "개", LAB_REAL, C_ALL, f"마지막 달({ref})의 전월 대비 변화가 전년 같은 구간보다 30%p 이상 나쁜 검색어 수(마지막 달 점검)")
    F.add("LAG", WA.lag(ref, queried), "개월", LAB_REAL, C_ALL, f"조회일({queried}) − 데이터 기준월({ref})")
    F.add("COST", sum(int(c["cost"] or 0) for c in calls), "크레딧", LAB_REAL, " · ".join(c["id"] for c in calls),
          "이번 분석의 호출 비용 합(호출 기록)")

    t = lambda kw, suf: "{{" + f"{T[kw]}_{suf}" + "}}"
    g_ = lambda k, suf: "{{" + f"{k}_{suf}" + "}}"
    splits = [r for r in graded if r.get("group_growth_split")]
    seed_g = next((k for k, lab, rs, *_ in G if any(x["keyword"] == seed for x in rs)), None)

    # ── 한 장 문장
    kw = D["kw"]
    thesis_text = D["thesis"]
    th_points, messages, kpis = [], [], []
    if focus:
        fk = focus["keyword"]
        th_points.append(f"«{fk}» 최근 3개월 검색량은 전년 동기 대비 {t(fk, 'YOY')}입니다.")
        th_points.append(f"전년 같은 달보다 검색량이 많은 달이 {t(fk, 'PER')}째 이어지고 있습니다.")
        kpis = [{"fact": f"{T[fk]}_YOY", "label": f"«{fk}» 전년 동기 대비"}, {"fact": f"{T[fk]}_PER", "label": "전년 같은 달 대비 연속 상승"}]
        slowing = focus["accel"] != "" and float(focus["accel"]) < 0
        pts = [f"최근 3개월 검색량은 {t(fk, 'NOW')}이고 전년 동기 {t(fk, 'PREV')} 대비 {t(fk, 'YOY')}입니다.",
               f"전년 같은 달보다 검색량이 많은 달이 {t(fk, 'PER')}째 이어지고 있습니다."]
        if focus["accel"] != "":
            pts.append(f"전년 동기 대비 증감률이 직전 3개월 {t(fk, 'GPREV')}에서 최근 3개월 {t(fk, 'YOY')}로 "
                       + ("낮아지고 있습니다." if slowing else "높아지고 있습니다."))
        messages.append({"type": "message", "id": "M1",
                         "head": WA.fit([f"«{fk}»{WA.josa(fk, '은는')} 표기를 합쳐도 오르는 " + ("유일한 " if sum(1 for r in graded if not r.get("group_growth_split")) == 1 else "") + "등급 신호입니다",
                                         "표기를 합쳐도 오르는 등급 신호가 있습니다"], COPY["head"])
                         if not focus.get("group_growth_split") else f"«{fk}»의 등급이 가장 높습니다",
                         "points": pts[:3],
                         "so_what": ("상승은 이어지지만 폭이 줄고 있어 A1은 기존 예산과 게재 지면 안의 파일럿으로 시작합니다 (해석)" if slowing
                                     else "상승 폭도 커지고 있어 A1 파일럿의 우선순위를 가장 높게 둡니다 (해석)"),
                         "strength": "중간", "note": f"판정 검색어 {{{{N_ROWS}}}} 안의 절대 기준 등급 · 상승 원인은 미검토"})
    if splits:
        names = " · ".join(gname(r) for r in splits[:2])
        pts = []
        for r in splits[:3]:
            k = gid_of[r["keyword"]]
            other = next((x for x in groups[r["canonical"]] if x is not r), None)
            pts.append(f"{gname(r)}{WA.josa(r['keyword'], '은는')} {t(r['keyword'], 'YOY')}, {gname(other)}{WA.josa(other['keyword'], '은는')} {t(other['keyword'], 'YOY')}이고 두 표기 합계는 {g_(k, 'YOY')}입니다."
                       if other else f"{gname(r)} 표기 합계는 {g_(k, 'YOY')}입니다.")
        gv = {k: (pv, nw) for k, _, _, pv, nw in G}
        allneg = all(gv[gid_of[r["keyword"]]][1] <= gv[gid_of[r["keyword"]]][0] for r in splits)
        messages.append({"type": "message", "id": f"M{len(messages) + 1}",
                         "head": WA.fit([f"{names} 상승은 표기 합계로 보면 " + ("감소로 바뀝니다" if allneg else "작아지거나 감소로 바뀝니다"),
                                         "표기만 다른 검색어의 상승은 합계로 보면 " + ("감소로 바뀝니다" if allneg else "작아지거나 감소로 바뀝니다")], COPY["head"]),
                         "points": pts,
                         "so_what": "두 상승은 품목 수요 증가보다 표기 선택의 변화로 보고 A1 대상에서 뺍니다 (해석)" if len(splits) > 1
                         else "이 상승은 품목 수요 증가보다 표기 선택의 변화로 보고 A1 대상에서 뺍니다 (해석)",
                         "strength": "중간", "note": "표기 합계는 표기별 검색량을 더한 상한 · 같은 검색이 두 표기로 잡혔으면 과대"})
    if io_live:
        scr_ex = [o["keyword"] for o in sorted((o for o in io_live if o["reason"] == "스크린 탈락"), key=lambda o: -float(o["issue_score"] or 0))][:2]
        nr_ex = [o["keyword"] for o in io_live if o["reason"] == "검색량 미반환"][:1]
        pts = []
        if scr_ex:
            pts.append(" · ".join(f"«{x}»" for x in scr_ex) + f" 등 {{{{N_SCREEN}}}}의 최근 3개월 검색량이 스크린 기준 {{{{SCREEN_GATE}}}}에 못 미칩니다.")
        if nr_ex:
            pts.append(f"검색량 응답이 없는 후보는 «{nr_ex[0]}» {{{{N_NORET}}}}입니다." if n_noret == 1 else
                       f"검색량 응답이 없는 후보는 «{nr_ex[0]}»{WA.josa(nr_ex[0], '을를')} 포함해 {{{{N_NORET}}}}입니다.")
        if n_after == len(io_live):
            pts.append("이슈가 모두 데이터 기준월 이후에 잡혀 그 기간 검색량은 아직 월간 집계 전입니다.")
        messages.append({"type": "message", "id": f"M{len(messages) + 1}",
                         "head": "검색량으로 판정하지 못한 급상승 이슈는 등급에서 뺐습니다",
                         "points": pts[:3],
                         "so_what": "이슈가 잡힌 달의 월간 검색량이 아직 없어 지금은 이 후보의 상승 여부를 알 수 없습니다 (해석)",
                         "strength": "낮음", "note": "이슈 목록은 구글 기반 지표 · 이슈는 검색량이 아님"})
    if len(messages) < 2:                                     # 한 장은 메시지 둘 이상 — 판정 범위를 덧붙인다
        messages.append({"type": "message", "id": f"M{len(messages) + 1}", "head": "등급 신호는 판정 검색어 안의 상대 판단입니다",
                         "points": ["판정 검색어 {{N_ROWS}} 가운데 등급 신호는 {{N_GRADED}}입니다."],
                         "so_what": "등급을 품목 전체 순위로 읽지 않습니다 (해석)", "strength": "중간"})
    if seed_g:
        kpis.append({"fact": f"{seed_g}_YOY", "label": f"«{seed}» 표기 합계 전년 동기 대비"})
    kpis.append({"fact": "N_GRADED", "label": "등급 신호 검색어"})

    # 실행 과제 · 경영진 요약
    items, ex_action = [], []
    for i, (tid, title, scope, kpi, scale, stop) in enumerate(D["tasks"], 1):
        tkw = re.search(r"«(.+?)»", scope).group(1) if "«" in scope else kw
        why = (f"전년 동기 대비 {t(tkw, 'YOY')} · 연속 상승 {t(tkw, 'PER')} · 등급 {focus['grade']} [추정]"
               if focus and tkw == focus["keyword"] else "기저가 기준 미만인 신생 검색어 [추정]")
        items.append({"id": tid, "title": f"{scope} {title}", "owner": f"{i}순위 · 콘텐츠 기획자 · MD",
                      "keywords": [tkw], "why": why,
                      "kpi": {"metric": "파일럿 콘텐츠의 자사 채널 유입 · 클릭",
                              "baseline": (f"참고: 최근 3개월 검색량 {t(tkw, 'NOW')} · 유입 기준값: 자사 지표로 설정" if tkw in T else "유입 기준값: 자사 지표로 설정"),
                              "rule": f"확대: {scale} · 중단: {stop}"}})
        ex_action.append(f"{tid} {scope} {title}")
    if items:
        ex_action = ex_action[:1] + ["1순위 · 담당 콘텐츠 기획자 · MD(제안)", "확대 조건: 다음 기준월 상승 유지 · 자사 채널 유입 기준값 이상"]
    situation = []
    if focus:
        fk = focus["keyword"]
        situation.append(f"«{fk}» 전년 동기 대비 {t(fk, 'YOY')} · 연속 상승 {t(fk, 'PER')}"
                         + (" · 상승 폭 축소" if focus["accel"] != "" and float(focus["accel"]) < 0 else ""))
    if splits:
        gsum = [gv[gid_of[r["keyword"]]] for r in splits]
        situation.append(" · ".join(gname(r) for r in splits[:2]) + " 상승은 표기 합계 기준 "
                         + " 또는 ".join(dict.fromkeys(("소폭 증가" if nw > pv else "감소") for pv, nw in gsum)) + " · 표기 이동 가능성(해석)")
    situation.append("검색량 미확인 급상승 이슈 {{N_UNVER}} · 신생 검색어 {{N_FRESH}}")
    risks_ex = ["판정 검색어 {{N_ROWS}} 안의 절대 기준 등급 · 품목 전체 순위 아님",
                "잠정 신호 {{N_PROV}}(등급 신호 {{N_GRADED}} 중) · 마지막 달 처리에 따른 등급 변동",
                "상승 원인 미검토 · 이슈 요약은 AI 생성 추정"]

    # 후속 검증 과제 — decide 의 질문 · 연계 스킬 그대로
    questions = []
    for q in D["qs"]:
        how = q["how"]
        mm = re.match(r"(.*?)\s*\(([^()]*)\)\s*\.?$", how)
        how_t, cost = (mm.group(1).rstrip(" .") + ".", mm.group(2)) if mm else (how, "")
        qq = {"q": q["q"], "how": how_t, "cost": cost, "branches": [{"if": c, "then": th} for c, th in q["branches"]],
              "skill": q["skill"] or SKILL}
        if q["pass"]:
            qq["pass"] = q["pass"]
        elif not q["skill"]:                                  # 이 스킬 재실행 — 같은 조건을 넘긴다
            qq["pass"] = [{"label": "분석 키워드", "values": [seed]}, {"label": "국가", "values": [gl]},
                          {"label": "재집계 후보", "values": D["rising"] or [kw]}, {"label": "판정 표", "file": sig_p.name}]
        questions.append(qq)
    steps = [" → ".join(f"{it['id']} {it['title']}" for it in items) + " → 후속 검증 STEP 3 다음 기준월 재집계" if items else "후속 검증 STEP 1 → STEP 3 순서로 재집계"]

    risks = ["검색량은 관심 신호이며 판매량이나 사람 수가 아닙니다.",
             "등급은 판정 검색어 {{N_ROWS}} 안의 절대 기준 판단이며 품목 전체에서의 순위가 아닙니다.",
             "등급 신호 {{N_GRADED}} 가운데 잠정 신호는 {{N_PROV}}입니다. 마지막 달을 포함해 계산하면 이 신호의 등급이 달라집니다.",
             f"데이터 기준월은 {ref}으로, 조회일({queried})보다 {{{{LAG}}}} 앞선 자료입니다. 마지막 달은 집계가 덜 찼을 수 있어 계산에서 뺐습니다.",
             "급상승 이슈 요약은 AI가 만든 요약이며 출처 원문으로 확인한 문장은 없습니다. 상승 원인은 판단하지 않았습니다.",
             "급상승 이슈 지표는 구글 기반이라 국내 검색 전체의 이슈가 아닙니다."]

    # ── 그림 · 표
    period = f"{w_now} vs {w_prev} (기준월 {ref} · 마지막 달 제외)"
    src_all = f"월별 검색량 조회 ({C_ALL})"
    bar_rows = sorted(R, key=lambda r: -float(r["growth"] or 0))
    chart1 = {"type": "chart", "chart": "bar", "meta": {
        "title": f"«{seed}» 판정 검색어별 전년 동기 대비 증감", "takeaway": "막대 하나가 검색어 하나 · 등급 신호는 위쪽 세 막대",
        "period": period, "unit": "% · 건", "method": "최근 3개월 합 ÷ 전년 동기 3개월 합 − 1 · 표기별 따로 계산",
        "source": src_all, "limits": "판정 검색어만 · 검색은 구매가 아님 · 같은 표기 묶음 안 표기 이동 포함"},
        "data": {"labels": [r["keyword"] for r in bar_rows], "values": [round(float(r["growth"]) * 100, 1) for r in bar_rows],
                 "abs": [int(float(r["volume_window"])) - int(float(r["volume_prev_year_window"])) for r in bar_rows], "value_unit": "%"}}
    chart2 = {"type": "chart", "chart": "bar", "meta": {
        "title": "표기 묶음별 전년 동기 대비 증감", "takeaway": "표기만 다른 검색어를 더하면 «썬크림» 계열의 상승 폭이 작아짐" if splits else "표기 묶음 합계 기준 증감",
        "period": period, "unit": "% · 건", "method": "표기만 다른 검색어의 3개월 합을 더한 뒤 증감률 계산",
        "source": src_all, "limits": "표기 합계는 상한 · 같은 검색이 두 표기로 잡혔으면 과대"},
        "data": {"labels": [lab for _, lab, *_ in G], "values": [round((nw / pv - 1) * 100, 1) if pv else None for *_, pv, nw in G],
                 "abs": [nw - pv for *_, pv, nw in G], "value_unit": "%"}}
    if not splits:
        chart2["meta"]["takeaway"] = "표기 묶음 합계 기준 증감"
    else:
        lead = splits[0]
        chart2["meta"]["takeaway"] = "표기만 다른 검색어를 더하면 " + " · ".join(gname(r) for r in splits[:2]) + "의 상승 폭이 줄거나 감소로 바뀜"

    def note_of(r):
        n = []
        if r["provisional"]:
            n.append(f"잠정 · 마지막 달 포함 시 등급 {r['grade_other_mode'] or '없음'}")
        if r.get("group_growth_split"):
            n.append("같은 표기 묶음 안 증감 방향 갈림")
        if r["grade_floor"]:
            n.append("증가율 0 이하라 등급 없음")
        return " · ".join(n) or None

    cols_t = [{"key": "q", "label": "검색어"}, {"key": "g", "label": "등급"},
              {"key": "b", "label": "전년 동기 3개월", "role": "base"}, {"key": "c", "label": "최근 3개월", "role": "compare"},
              {"key": "d", "label": "절대 증감", "role": "abs_change"}, {"key": "p", "label": "증감률(%)", "role": "pct_change"},
              {"key": "gp", "label": "직전 3개월 증감률(%)"}, {"key": "per", "label": "연속 상승(개월)"}]
    rows_t = [{"q": r["keyword"], "g": r["grade"] or "없음", "b": int(float(r["volume_prev_year_window"])), "c": int(float(r["volume_window"])),
               "d": int(float(r["volume_window"])) - int(float(r["volume_prev_year_window"])), "p": round(float(r["growth"]) * 100, 1),
               "gp": round((float(r["growth"]) - float(r["accel"])) * 100, 1) if r["accel"] != "" else None,
               "per": int(r["persistence_months"] or 0), "note": note_of(r)} for r in order]
    tmeta = lambda method, limits, unit="건(3개월 합)": {"period": period, "unit": unit, "method": method, "source": src_all, "limits": limits}
    tbl_signals = {"type": "table", "caption": "판정 검색어 전체", "columns": cols_t, "rows": rows_t,
                   "meta": tmeta("등급 → 증감률 순 · 등급은 절대 기준(부록 «분석 기준»)", "판정 검색어 안의 판단 · 검색은 구매가 아님")}
    tbl_groups = {"type": "table", "caption": "표기 묶음별 합계",
                  "columns": [{"key": "e", "label": "표기 묶음"}, {"key": "n", "label": "검색어 수"},
                              {"key": "b", "label": "전년 동기 3개월", "role": "base"}, {"key": "c", "label": "최근 3개월", "role": "compare"},
                              {"key": "d", "label": "절대 증감", "role": "abs_change"}, {"key": "p", "label": "증감률(%)", "role": "pct_change"}],
                  "rows": [{"e": lab, "n": len(rs), "b": pv, "c": nw, "d": nw - pv, "p": round((nw / pv - 1) * 100, 1) if pv else None,
                            "note": ("표기 합계(상한)" if len(rs) > 1 else None)} for _, lab, rs, pv, nw in G],
                  "meta": tmeta("표기만 다른 검색어의 3개월 합을 더함", "표기 합계는 상한 · 같은 검색이 두 표기로 잡혔으면 과대")}
    io_meta = {"period": f"급상승 이슈 최근 {tf.get('period') or '?'}일 · 검색량은 최근 3개월 평균", "unit": "건(월평균)",
               "method": "범위 안 이슈 중 월별 조회를 하지 않았거나 응답이 없던 후보", "source": f"급상승 이슈 조회 ({C_TF}) · 검색량 요약 조회 ({C_SC})",
               "limits": "이슈는 검색량이 아님 · 이슈 지표는 구글 기반 · 미확인은 상승하지 않음이 아님"}
    tbl_io = {"type": "table", "caption": "검색량 미확인 이슈",
              "columns": [{"key": "q", "label": "검색어"}, {"key": "r", "label": "미확인 사유"},
                          {"key": "v", "label": "월평균 검색량(스크린)"}, {"key": "d", "label": "마지막 이슈 날짜"},
                          {"key": "a", "label": "기준월 이후"}],
              "rows": [{"q": o["keyword"], "r": {"검색량 미반환": "검색량 응답 없음"}.get(o["reason"], o["reason"]), "v": int(float(o["volume_avg"])) if o["volume_avg"] not in ("", None) else None,
                        "d": o["index_date_last"], "a": o["after_ref_month"] or "아니오", "note": None}
                       for o in sorted(io_live, key=lambda o: -float(o["issue_score"] or 0))],
              "meta": io_meta, "empty": "범위 안 이슈는 모두 검색량으로 판정했습니다."}
    tbl_out = {"type": "table", "caption": "범위 밖 제외 이슈",
               "columns": [{"key": "q", "label": "이슈 검색어"}, {"key": "d", "label": "마지막 이슈 날짜"}],
               "rows": [{"q": o["keyword"], "d": o["index_date_last"], "note": None} for o in io_out],
               "meta": {**io_meta, "method": "범위 밖 낱말 목록(방송 · 여행 · 메이크업 · 할인 행사 일반)에 걸린 이슈 · 검색량 미조회",
                        "limits": "낱말 목록은 사람이 정한 범위 판단 [가정]"},
               "empty": "범위 밖으로 뺀 이슈가 없습니다."}

    # 부록 — 분석 기준 · 수집 기록 · 검토 기록
    rv = json.loads(pathlib.Path(a.review).read_text(encoding="utf-8")) if a.review else {}
    crit = [{"k": "분석 시점", "v": f"데이터 기준월 {ref} · 조회일 {queried}", "note": "지연 {{LAG}}"},
            {"k": "비교 기간", "v": f"{w_prev} 대비 {w_now} · 마지막 달({ref}) 제외"},
            {"k": "기저 기준 (가정)", "v": "전년 동기 3개월 검색량이 기준 미만이면 증감률 판정 제외", "note": "기준 {{GATE}}"},
            {"k": "스크린 기준 (가정)", "v": "최근 3개월 평균 월 검색량 × 3 이 기준 미만이면 월별 조회 제외", "note": "기준 {{SCREEN_GATE}}"},
            {"k": "등급 기준 (가정) · S", "v": "증감률 {{TH_S_G}} 이상 · 연속 상승 {{TH_S_P}} 이상 · 증감률 변화 0 이상"},
            {"k": "등급 기준 (가정) · A", "v": "증감률 {{TH_A_G}} 이상 · 연속 상승 {{TH_A_P}} 이상 · 증감률 변화 {{TH_A_A}} 초과"},
            {"k": "등급 기준 (가정) · B", "v": "증감률 {{TH_B_G}} 이상 · 연속 상승 {{TH_B_P}} 이상"},
            {"k": "절대 기준을 쓴 이유", "v": "판정 검색어가 적어 백분위 순위 대신 절대 기준으로 등급 판정"},
            {"k": "잠정 표시", "v": "마지막 달 포함 계산과 등급 · 증감 방향이 다르면 잠정"},
            {"k": "표기 묶음", "v": "띄어쓰기 · «썬»과 «선»처럼 표기만 다른 검색어를 한 묶음으로 집계 [추정]"},
            {"k": "작성 분담", "v": "수치 계산과 결정은 스크립트 · 문장 검토는 문장을 쓰지 않은 검토자"}]
    if sus is not None:
        crit.append({"k": "마지막 달 점검", "v": f"{ref}의 전월 대비 변화가 전년 같은 구간보다 30%p 이상 나쁜 검색어", "note": "{{SUSP}} · 계산에서 제외한 달"})
    coll = [{"k": "급상승 이슈", "v": "조회된 이슈 {{N_ISSUE}} · 범위 안 {{N_INSCOPE}} · 범위 밖 제외 {{N_EXCL}}"},
            {"k": "검색량 스크린", "v": "후보 {{N_CAND}} 중 월별 조회 {{N_SENT}} · 스크린 미달 {{N_SCREEN}} · 응답 없음 {{N_NORET}}"
             + ((" · 표기 변형 {{N_VAR}}(" + " · ".join(f"«{k}»" for k in var_kw) + ")는 스크린과 월별 조회 응답에 함께 와 표기 묶음에 추가") if n_var else
                (" · 스크린 응답에 표기 변형 {{N_SCRVAR}} 포함" if n_scrvar else ""))},
            {"k": "판정", "v": "판정 검색어 {{N_ROWS}} · 등급 신호 {{N_GRADED}} · 잠정 {{N_PROV}} · 신생 검색어 {{N_FRESH}}"},
            {"k": "이번 분석 크레딧", "v": "호출 비용 합 {{COST}} · 호출마다의 값은 호출 기록 표"}]
    review = [{"k": "판정", "v": rv.get("verdict", "검토 전")}, {"k": "검토자", "v": rv.get("reviewer", "문장을 쓰지 않은 검토자")},
              {"k": "판정일", "v": rv.get("date", "미반영")}, {"k": "메모", "v": rv.get("note", "미반영")}]
    kv = [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}]
    from render_report import plain                       # 표 칸은 {{ID}} 를 치환하지 않는다 — 화면과 같은 표기로 미리 채운다
    for row in crit + coll:
        row["v"] = plain(row["v"], dict(F))

    lede = (f"«{seed}» 상승 신호 가운데 표기를 합쳐도 오르는 것은 «{focus['keyword']}»이므로 이 검색어의 콘텐츠 파일럿을 먼저 권합니다."
            if focus and not focus.get("group_growth_split") else f"{thesis_text}") \
        + (f"<br><b>먼저 할 일</b> {items[0]['id']} · {items[0]['title']}" if items else "")
    support = ["등급 신호 {{N_GRADED}} 가운데 같은 표기 묶음 안의 다른 표기가 줄고 있는 신호는 {{N_SPLIT}}입니다." if splits else
               "등급 신호 {{N_GRADED}}는 모두 표기 묶음 안에서 같은 방향입니다.",
               "급상승 이슈 {{N_ISSUE}} 가운데 범위 안은 {{N_INSCOPE}}이고, 검색량으로 판정한 검색어는 {{N_ROWS}}입니다."]
    boundary = (f"{w_prev} 대비 {w_now}의 월 검색량과 최근 {tf.get('period') or '?'}일 급상승 이슈를 조회했습니다. "
                f"데이터 기준월은 {ref}이고 마지막 달은 계산에서 뺐습니다. {ref} 이후 검색량과 구매는 이 자료로 알 수 없습니다.")
    title = f"{seed} · 급상승 검색어 신호"
    summary_title = (f"«{seed}» 상승 신호 가운데 표기를 합쳐도 오르는 것은 «{focus['keyword']}»이고, 상승은 이어지지만 폭이 줄고 있습니다"
                     if focus and not focus.get("group_growth_split") and focus["accel"] != "" and float(focus["accel"]) < 0
                     else f"«{seed}» 상승 신호 요약")

    report = {
        "meta": {"title": title, "subtitle": f"실측 예시 · 데이터 기준월 {ref} · 조회일 {queried} · 마지막 달 제외",
                 "skill": SKILL, "version": skill_version(), "layout": "consulting", "unit": "품목", "exhibit_level": "검색어",
                 "review": rv.get("verdict", "none"), "slide_title": thesis_text if len(thesis_text) <= 46 else title,
                 "focus": [kw] if focus or D["fresh"] else []},
        "thesis": {"text": thesis_text, "tag": D["tag"], "points": th_points[:3]},
        "exec_summary": {"situation": situation[:3], "action": ex_action[:3] or ["실행 과제 없음 · 모니터링 유지"], "risks": risks_ex},
        "basis": {"context": {"state": "예시", "note": "품목 경계 · 범위 밖 낱말 목록"},
                  "rules": {"assumed": ["기저 기준(전년 동기 3개월 검색량)", "스크린 기준(최근 3개월 검색량)", "등급 절대 기준",
                                        "마지막 달 제외", "범위 밖 낱말 목록", "표기 묶음 규칙(«썬» → «선»)"], "company": []},
                  "may_change": ["등급과 주목할 변화", "범위 밖으로 뺀 이슈", "표기 묶음 구성"]},
        "boundary": boundary, "lede_html": lede, "support": support, "kpis": kpis[:4],
        "scope": {"collected_at": queried, "latest_month": ref, "gl": gl,
                  "selection": f"«{seed}» 최근 급상승 이슈에서 범위 밖을 뺀 후보와 분석 키워드 · 검색량 스크린 통과분"
                               + (" · 응답에 함께 온 표기 변형(" + " · ".join(f"«{k}»" for k in var_kw) + ")" if var_kw else ""),
                  "missing": "검색량 응답 없음 · 스크린 미달 후보는 판정하지 않음(0으로 대체하지 않음)",
                  "excluded": "범위 밖 낱말 목록에 걸린 이슈 · 전년 동기 검색량이 기저 기준 미만인 검색어",
                  "windows": {"기준": w_prev, "비교": w_now, "처리": "마지막 달 제외"}},
        "facts": dict(F),
        "provenance": {"calls": calls, "currency": "크레딧", "estimate": sum(int(c.get("est") or 0) for c in ledger)},
        "sections": [
            {"kind": "summary", "title": summary_title,
             "blocks": [chart1, chart2] + messages[:4] + [
                 {"type": "implication",
                  "html": (f"«{focus['keyword']}»은 상승이 이어지지만 폭이 줄고 있으므로, 기존 «{seed}» 콘텐츠 예산과 게재 지면 안에서 파일럿을 진행하기를 권합니다."
                           if focus else "등급 신호가 없으므로 기존 콘텐츠 예산과 게재 지면을 유지하고 다음 기준월 재집계로 판단하기를 권합니다."),
                  "unreviewed": ["판매량 · 재고 · 마진", "경쟁 제품의 가격 · 프로모션", "상승 원인(이슈 요약 원문 확인 전)"]},
                 {"type": "tasks", "items": items} if items else None,
                 {"type": "risks", "items": risks},
                 {"type": "next", "steps": steps, "questions": questions}]},
            {"kind": "structure", "title": "검색어별 판정 · 표기 묶음 · 이슈 후보 표", "fold": True,
             "blocks": [tbl_signals, tbl_groups, tbl_io, tbl_out]},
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
    sys.path.insert(0, str(HERE))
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
                    if not (re.search(r"경우 단계적 확대", rule) and re.search(r"경우 현행으로 원복", rule)):
                        out.append(f"{it['id']} 확대 · 중단 조건 끝말")
            if s["kind"] == "structure" and b["type"] in ("table", "chart"):
                cap = b.get("caption") or (b.get("meta") or {}).get("title") or ""
                if ln(cap) > COPY["appx"]:
                    out.append(f"부록 항목 이름 «{cap}» {ln(cap)}자")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", help="실행 폴더(trend_signals_*.csv · ledger.json …)")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--category", default="", help="품목 이름(없으면 issue_meta.json 의 첫 시드)")
    ap.add_argument("--gl", default="", help="국가(없으면 body_*.json 의 gl)")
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
