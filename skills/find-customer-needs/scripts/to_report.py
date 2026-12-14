#!/usr/bin/env python3
"""저장된 고객 니즈 분석 폴더 → 리포트 세 문서(분석 리포트 · 전략 브리프 · 부록) 입력 report.json.

  python3 scripts/to_report.py <분석 폴더> -o report.json
  python3 scripts/render_report.py report.json -o report.html

읽는 것(분석 폴더 저장본만 · API · 네트워크 없음 · 0크레딧):
  roadmap_priority_<품목>.csv (voc_axes.py 항목 표) · roadmap_priority_<품목>.md 의 머리 줄(수집 범위 판정 · 그룹 검색량 합 · 게이트)
  voc_axes.txt (같은 실행의 요약 출력 · 분류율 · 그룹 수) · ledger.json (호출 원장)
같은 폴더면 같은 report.json 이 나온다(결정적). 문장의 숫자는 모두 사실 목록(facts)의 {{ID}} 로만 쓴다.
결론 · 실행 과제 · 후속 검증 과제는 voc_axes.py 의 답 단계(answer_step)와 같은 규칙으로 고른다.
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
import sys

SKILL = pathlib.Path(__file__).resolve().parents[1]
AXES = ("Pain", "Feature", "Attribute")
AXK = {"Pain": "불편", "Feature": "기능", "Attribute": "속성"}
CODE = {"Pain": "P", "Feature": "F", "Attribute": "R"}
ACT = {"Pain": ("불편 대응 개선안", "불편"), "Feature": ("기능 반영안", "기능"), "Attribute": ("속성 강조 콘텐츠", "속성")}   # voc_axes.py 와 같다
TOOL = {"keyword_info": "keyword_info", "intent_finder/keyword_list": "intent_finder"}


def skill_version():
    m = re.search(r'version:\s*"([^"]+)"', (SKILL / "SKILL.md").read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def josa(w, pair="을/를"):
    c = re.sub(r"\s*\([^)]*\)", "", re.sub(r"[»\]]+$", "", w or "")).rstrip("»")[-1:]
    a, b = pair.split("/")
    return a if c and "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 else b


def vis(s):
    return re.sub(r"\{\{[^}]+\}\}", "0000", s.replace("**", ""))


def fit(limit, *cands):
    for c in cands:
        if c and len(vis(c)) <= limit:
            return c
    return cands[-1]


def ref(fid):
    return "{{" + fid + "}}"


def fl(v):
    return float(v) if str(v).strip() != "" else None


def i(v):
    return int(float(v)) if str(v).strip() != "" else None


def short(x):
    """괄호 풀이를 뺀 항목 이름(«사용 대상(아기·남성·임산부)» → «사용 대상»)."""
    return re.sub(r"\s*\([^)]*\)", "", x).strip() or x


def named(x, n):
    return f"«{x}»" + ("" if x.endswith(n) else f" {n}")


def call_rows(L):
    out = []
    for n, c in enumerate(L, 1):
        ep, note = c["endpoint"], c.get("note") or ""
        m = re.search(r"R(\d)\S*(?: 보완\(불편 탐침\))? (.+?) \(limit (\d+) · 문턱 (\d+)\)", note)
        if ep.startswith("intent_finder") and m:
            step = "1차 확장" if m.group(1) == "1" else "보완 확장"
            params = f"연관 검색어 · 기준어 «{m.group(2)}» · 한도 {m.group(3)}개 · 최소 검색량 {m.group(4)}"
            purpose = f"«{m.group(2)}» 연관 검색어 수집"
        elif "시드 존재" in note or "탐침어 존재" in note:
            step, params, purpose = "기준 검색어 확인", f"12개월 검색량 요약 · 검색어 {c.get('est')}개", "기준 검색어 · 불편 확인용 검색어의 검색량 확인"
        elif "STEP 4" in note:
            step, params, purpose = "검색량 조회", f"12개월 검색량 요약 · 검색어 {c.get('returned')}개", "분석 검색어 전량의 12개월 검색량"
        elif "STEP 5" in note:
            step, params, purpose = "추세 조회", f"월별 검색량 · 검색어 {c.get('returned')}개", "항목 대표 검색어의 월별 검색량(전년 동기 증감)"
        else:
            step, params, purpose = "기타", note, note
        out.append({"id": f"C{n}", "step": step, "at": (c.get("at") or "").replace("T", " ")[:16], "tool": TOOL.get(ep, ep),
                    "params": params, "purpose": purpose, "returned": c.get("returned"), "cost": c.get("cost") or 0,
                    "raw": c.get("out"), "data_through": None, "status": "ok"})
    return out


def attach_metrics(report):
    """references/metrics.json 의 facts 모양으로 사실마다 지표를 붙인다(공용 metrics_check.attach 와 같은 규칙)."""
    sheet = json.loads((SKILL / "references/metrics.json").read_text(encoding="utf-8"))
    pat = lambda p: re.compile("".join(r"\d+" if ch == "#" else ".*?" if ch == "*" else re.escape(ch) for ch in p))
    pats = [(m["id"], pat(p)) for m in sheet["metrics"] for p in m.get("facts") or []]
    used, errs = set(), []
    for f in report["facts"]:
        hit = sorted({mid for mid, rx in pats if rx.fullmatch(f)})
        if len(hit) != 1:
            errs.append(f"사실 {f}: 맞는 지표 {len(hit)}개")
            continue
        report["facts"][f]["metric"] = hit[0]
        used.add(hit[0])
    if errs:
        sys.exit("✗ 지표 정의서와 사실이 맞지 않는다:\n  " + "\n  ".join(errs))
    by = {m["id"]: m for m in sheet["metrics"]}
    todo = list(used)
    while todo:
        for x in by[todo.pop()].get("inputs") or []:
            if x not in used:
                used.add(x); todo.append(x)
    report["metrics"] = [{k: v for k, v in m.items() if k != "facts"} for m in sheet["metrics"] if m["id"] in used]


def build(run):
    run = pathlib.Path(run)
    rp = sorted(run.glob("roadmap_priority_*.csv"))
    if not rp:
        sys.exit(f"✗ {run}: roadmap_priority_<품목>.csv 가 없다(voc_axes.py 출력)")
    cat = rp[0].stem.split("_", 2)[2]
    with open(rp[0], encoding="utf-8-sig") as f:
        R = list(csv.DictReader(f))
    md = rp[0].with_suffix(".md").read_text(encoding="utf-8")
    txt = (run / "voc_axes.txt").read_text(encoding="utf-8")
    L = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    calls = call_rows(L)
    c_ads = next((c["id"] for c in calls if c["step"] == "검색량 조회"), calls[-1]["id"])
    c_tr = next((c["id"] for c in calls if c["step"] == "추세 조회"), c_ads)
    ref_month = R[0]["data_ref_month"]
    win = R[0]["yoy_window"]
    wm = re.match(r"(\S+) vs (\S+)", win)
    cur_w, prev_w = (wm.group(1), wm.group(2)) if wm else (win, "")
    queried = calls[0]["at"][:10]
    cov = (re.search(r"수집 범위 판정: (\S+?)\(", md) or re.search(r"수집 범위 판정: (\S+)", md))
    cov = cov.group(1) if cov else ""
    gm = re.search(r"게이트\(전년 창\) 그룹 ([\d,]+)건 · 항목 합산 ([\d,]+)건", md)
    tot = re.search(r"그룹 볼륨 합 \[추정\]: 하한 ([\d,]+) ~ 상한 ([\d,]+)", md)
    cls = re.search(r"canonical (\d+)그룹 · 분류율 하한 기준 ([\d.]+)% ~ 상한 기준 ([\d.]+)% · 논브랜드 비중 하한 기준 ([\d.]+)%", txt)
    rows_n = re.search(r"^(\d+)행 →", txt, re.M)

    facts = {}

    def F(fid, value, unit, label, calc, source=None, signed=False):
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source or c_ads, "calc": calc, **({"signed": True} if signed else {})}
        return ref(fid)

    base = fl(R[0]["baseline_yoy"]) if any(r["baseline_yoy"] for r in R) else None
    base = next((fl(r["baseline_yoy"]) for r in R if r["baseline_yoy"] != ""), None)
    if base is not None:
        F("BASE_YOY", round(base * 100, 1), "%", "[실제 데이터]", f"카테고리 기준선(«{cat}») 대표 검색어의 최근 3개월({cur_w}) ÷ 전년 같은 3개월({prev_w}) − 1", c_tr, True)
    nb = {ax: [r for r in R if r["axis"] == ax and r["brand_scope"] == "논브랜드"] for ax in AXES}
    code = {}
    for ax in AXES:
        for r in nb[ax]:
            c = f"{CODE[ax]}{i(r['axis_rank'])}"
            code[(ax, r["need_item"])] = c
            nm = f"{AXK[ax]} «{r['need_item']}»(논브랜드)"
            F(f"{c}_VOL", i(r["volume_12m_lo"]), "건", "[추정]", f"{nm} 검색어 묶음의 12개월 검색량 합(하한 · 표기만 다른 검색어는 가장 큰 값 하나)")
            F(f"{c}_SH", round(fl(r["volume_share_in_axis_lo"]) * 100, 1), "%", "[추정]", f"{nm} 검색량 ÷ {AXK[ax]} 축 논브랜드 검색량 합 × 100(하한)")
            if r["yoy"] != "":
                F(f"{c}_YOY", round(fl(r["yoy"]) * 100, 1), "%", "[실제 데이터]", f"{nm} 대표 검색어 합의 최근 3개월 ÷ 전년 같은 3개월 − 1", c_tr, True)
                F(f"{c}_REL", round(fl(r["yoy_rel_baseline"]) * 100, 1), "%", "[추정]", f"{nm} (1 + 전년 동기 증감률) ÷ (1 + 기준선 증감률) − 1", c_tr, True)
    n_items = sum(len(v) for v in nb.values())
    F("N_ITEMS", n_items, "개", "[추정]", "논브랜드 니즈 항목 수(불편 · 기능 · 속성 합 · 분류는 분석가 해석)")
    for ax in AXES:
        F(f"N_{CODE[ax]}", len(nb[ax]), "개", "[추정]", f"{AXK[ax]} 축 논브랜드 항목 수")
    weak_p = [r for r in nb["Pain"] if r["trend_call_rel"] == "기준선보다 약함"]
    calc_p = [r for r in nb["Pain"] if r["yoy"] != ""]
    F("N_P_WEAK", len(weak_p), "개", "[추정]", "불편 축 논브랜드 항목 중 기준선보다 약한 항목 수")
    F("N_P_CALC", len(calc_p), "개", "[실제 데이터]", "불편 축 논브랜드 항목 중 전년 동기 증감을 계산한 항목 수", c_tr)
    flips = [r for r in R if r["flip_under_hi"]]
    F("N_FLIP", len(flips), "개", "[추정]", "표기 변형을 모두 더하면(상한) 순위가 바뀌는 항목 수")
    if cls:
        F("N_GROUPS", int(cls.group(1)), "개", "[추정]", "표기만 다른 검색어를 하나로 묶은 검색어 묶음 수")
        F("CLS_RATE", float(cls.group(2)), "%", "[추정]", "니즈 항목에 분류된 묶음의 검색량 ÷ 전체 묶음 검색량 × 100(하한)")
        F("NB_RATE", float(cls.group(4)), "%", "[추정]", "논브랜드 묶음의 검색량 ÷ 전체 묶음 검색량 × 100(하한)")
    if rows_n:
        F("N_KW", int(rows_n.group(1)), "개", "[실제 데이터]", "분석한 검색어 수(기준 검색어 · 연관 검색어 · 불편 확인용 검색어 추가 조회 합 · 중복 제외)", c_ads)
    if tot:
        F("TOT_LO", int(tot.group(1).replace(",", "")), "건", "[추정]", "모든 검색어 묶음의 12개월 검색량 합(하한)")
    if gm:
        F("GATE_G", int(gm.group(1).replace(",", "")), "건", "[가정]", "전년 동기 증감을 내는 묶음의 전년 같은 3개월 검색량 하한")
        F("GATE_I", int(gm.group(2).replace(",", "")), "건", "[가정]", "전년 동기 증감을 내는 항목 합산의 전년 같은 3개월 검색량 하한")
    F("TH_REL", 10.0, "%", "[가정]", "기준선보다 강함 · 약함 판정 기준(기준선 대비 증감률의 크기)")
    F("CREDITS", sum(c["cost"] for c in calls), "크레딧", "[실제 데이터]", "이번 분석 호출 비용의 합(호출 기록)", calls[-1]["id"])

    # ── 답 단계 — voc_axes.py answer_step 과 같은 규칙
    top = {ax: next((r for r in nb[ax] if i(r["axis_rank"]) == 1), None) for ax in AXES}
    strong = sorted((r for ax in AXES for r in nb[ax] if r["trend_call_rel"] == "기준선보다 강함"), key=lambda r: -i(r["volume_12m_lo"]))
    focus = (strong[0] if strong else None) or top["Pain"] or top["Feature"] or top["Attribute"]
    if not focus:
        sys.exit("✗ 분류된 니즈 항목이 없다 · 이 예시 빌더는 항목이 있는 분석만 다룬다")
    ax, it = focus["axis"], focus["need_item"]
    fc = code[(ax, it)]
    act, noun = ACT[ax]
    act_f = act.removeprefix(noun + " ") if it.endswith(noun) else act
    thesis = fit(60, f"«{it}» {act_f}{josa(act_f)} 우선 검토 과제로 파일럿합니다.", f"«{short(it)}» {act_f}{josa(act_f)} 우선 검토 과제로 파일럿합니다.", f"{AXK[ax]} 1위 {act}{josa(act)} 우선 검토 과제로 파일럿합니다.")
    tasks_src = []

    def add(row, axis):
        tid = f"A{len(tasks_src) + 1}"
        ac, nn = ACT[axis]
        ac2 = ac.removeprefix(nn + " ") if row["need_item"].endswith(nn) else ac
        c = code[(axis, row["need_item"])]
        rep = row["top_keywords"].split(" · ")[0]
        tasks_src.append({"id": tid, "axis": axis, "row": row,
                          "title": fit(30, f"«{row['need_item']}» {ac2} 파일럿", f"«{short(row['need_item'])}» {ac2} 파일럿", f"{AXK[axis]} 1위 {ac} 파일럿"),
                          "kw": [rep] if rep else [], "scope": f"대표 검색어 «{rep}» 외 상위 검색어",
                          "why": f"{AXK[axis]} «{row['need_item']}» 12개월 검색량 {ref(c + '_VOL')}" + (f" · 전년 동기 {ref(c + '_YOY')} · 기준선 대비 {ref(c + '_REL')}" if row["yoy"] != "" else ""),
                          "metric": f"{nn} 검색량 기준선 대비 · 사내 CS · 리뷰 언급 건수",
                          "expand": f"사내 CS · 리뷰에서도 상위 {nn}인 경우 단계적 확대",
                          "stop": "사내 CS · 리뷰에서 확인되지 않는 경우 현행으로 원복"})
    add(focus, ax)
    for a2 in AXES:
        if a2 != ax and top[a2] and len(tasks_src) < 3:
            add(top[a2], a2)
    tid = {t["axis"]: t["id"] for t in tasks_src}
    tasks = [{"id": t["id"], "title": t["title"], "owner": f"{n}순위 · 상품기획 · 브랜드 담당(제안)", "why": t["why"],
              "lines": [{"label": "검색어 범위", "html": t["scope"]}],
              "kpi": {"metric": t["metric"], "baseline": "", "rule": f"확대: {t['expand']} · 중단: {t['stop']}"},
              **({"keywords": t["kw"]} if t["kw"] else {})} for n, t in enumerate(tasks_src, 1)]
    situation = [f"{AXK[ax]} 논브랜드 «{it}» 12개월 검색량 {ref(fc + '_VOL')}"]
    if focus["yoy"] != "":
        situation.append(f"«{it}» 전년 동기 {ref(fc + '_YOY')} · 기준선 대비 {ref(fc + '_REL')}")
    situation.append(f"카테고리 기준선 전년 동기 {ref('BASE_YOY')}" if base is not None else "카테고리 기준선 전년 동기 계산 불가")
    risk_n = ["검색 관심 지표 기준, 구매 · 만족도 미반영"]
    if not cov or "보류" in cov:
        risk_n.append(f"수집 범위 판정 {'보류' if cov else '미기재'}, 검색량이 적은 개별 불편 검색어 누락 가능")
    if flips:
        risk_n.append(f"상한 기준 순위 뒤집힘 {ref('N_FLIP')} 항목")
    exec_summary = {"situation": situation[:3], "action": [f"{t['id']} {t['title']}" for t in tasks_src][:3], "risks": risk_n[:3]}
    pain = top["Pain"] or focus
    at = tid.get("Attribute")
    qs = [{"q": fit(32, f"{named(it, noun)}{josa(named(it, noun), '이/가')} **사내 VOC에서도 상위**입니까?",
                    f"{named(short(it), noun)}{josa(named(short(it), noun), '이/가')} **사내 VOC에서도 상위**입니까?", f"이 {noun}이 **사내 VOC에서도 상위**입니까?"),
           "how": "사내 CS · 리뷰 분류 건수와 니즈 항목 순위 대조", "cost": "비용 없음 · 사내 자료",
           "branches": [{"if": "상위이면", "then": f"{tid[ax]} 단계적 확대"}, {"if": "하위이면", "then": f"{tid[ax]} 현행으로 원복"}]}]
    if top["Pain"]:
        pn = named(pain["need_item"], "불편")
        qs.append({"q": fit(32, f"{pn}{josa(pn, '은/는')} **어떤 상황**에서 검색됩니까?", "상위 불편은 **어떤 상황**에서 검색됩니까?"),
                   "how": "불편 상위 항목 대표 검색어로 검색 상황 · 진입 맥락 분류", "cost": "크레딧 소요 · 연계 스킬 견적 기준",
                   "skill": "map-entry-situations", "pass": [{"label": "불편 상위 항목", "value": pain["need_item"]},
                                                             {"label": "대표 검색어", "value": pain["top_keywords"].split(" · ")[0]}, {"label": "국가", "value": "kr"}],
                   "branches": [{"if": "특정 상황에 모이면", "then": f"{tid['Pain']} 적용 대상을 그 상황으로 재설정"}, {"if": "흩어지면", "then": f"{tid['Pain']} 유지"}]})
    ar = top["Attribute"]
    qs.append({"q": "원하는 속성을 **어떤 표현**으로 찾습니까?", "how": "속성 상위 항목 대표 검색어로 감각 · 취향 표현 수집",
               "cost": "크레딧 소요 · 연계 스킬 견적 기준", "skill": "find-taste-words",
               "pass": [{"label": "속성 상위 항목", "value": ar["need_item"] if ar else ""}, {"label": "대표 검색어", "value": ar["top_keywords"].split(" · ")[0] if ar else ""}],
               "branches": ([{"if": "표현이 모이면", "then": f"{at} 콘텐츠 문구에 반영"}, {"if": "흩어지면", "then": f"{at} 중단"}] if at else
                            [{"if": "표현이 모이면", "then": "속성 강조 콘텐츠 과제 추가"}, {"if": "흩어지면", "then": "과제 추가 없음"}])})

    # ── 메시지
    msgs = []
    if focus in strong:
        msgs.append({"type": "message", "id": "M1",
                     "head": fit(45, f"«{it}» 검색은 카테고리 기준선보다 강합니다", f"{AXK[ax]} 1위 항목이 기준선보다 강합니다"),
                     "points": [f"«{it}»의 12개월 검색량은 {ref(fc + '_VOL')}이며 {AXK[ax]} 축 논브랜드의 {ref(fc + '_SH')}를 차지합니다 [추정].",
                                f"전년 동기 증감은 {ref(fc + '_YOY')}, 카테고리 기준선은 {ref('BASE_YOY')}입니다.",
                                f"기준선 대비 증감률은 {ref(fc + '_REL')}입니다 [추정]."],
                     "so_what": (f"카테고리 전체가 줄 때도 늘어 관심이 상대적으로 강하므로 (해석), A1은 이 {noun}부터 시작합니다 (가설)"
                                 if base is not None and base < 0 and fl(focus["yoy"]) > 0 else
                                 f"카테고리 기준선보다 강하게 움직이므로 (해석), A1은 이 {noun}부터 시작합니다 (가설)"),
                     "strength": "중간", "note": "최근 3개월 전년 동기 비교 · 대표 검색어 합"})
    if top["Pain"]:
        p1, p2, p3 = (nb["Pain"] + [None, None])[:3]
        c1 = code[("Pain", p1["need_item"])]
        all_weak = len(weak_p) == len(calc_p) and calc_p
        msgs.append({"type": "message", "id": f"M{len(msgs) + 1}",
                     "head": fit(45, f"불편 1위는 «{p1['need_item']}»이고 증감을 잰 논브랜드 불편은 모두 기준선보다 약합니다" if all_weak else f"불편 검색 1위는 «{p1['need_item']}»입니다",
                                 "증감을 잰 논브랜드 불편은 모두 기준선보다 약합니다" if all_weak else "",
                                 "불편 검색은 모두 기준선보다 약합니다" if all_weak else "불편 검색 1위 항목이 따로 있습니다"),
                     "points": [p for p in [
                         f"«{p1['need_item']}»의 12개월 검색량은 {ref(c1 + '_VOL')}이며 불편 축의 {ref(c1 + '_SH')}를 차지합니다 [추정].",
                         (f"«{p2['need_item']}» {ref(code[('Pain', p2['need_item'])] + '_VOL')}, «{p3['need_item']}» {ref(code[('Pain', p3['need_item'])] + '_VOL')}이 뒤를 잇습니다." if p2 and p3 else ""),
                         (f"전년 동기 증감을 계산한 논브랜드 불편 {ref('N_P_CALC')} 모두 기준선({ref('BASE_YOY')})보다 약합니다." if all_weak else
                          f"«{p1['need_item']}» 전년 동기 증감은 {ref(c1 + '_YOY')}입니다." if p1["yoy"] != "" else "")] if p][:3],
                     "so_what": "불편 검색이 줄어도 불만이 줄었다고 단정할 수 없으므로 (해석), A2는 사내 CS와 대조한 뒤 진행합니다 (가설)",
                     "strength": "중간", "note": ""})
    if top["Feature"]:
        f1 = top["Feature"]
        c1 = code[("Feature", f1["need_item"])]
        fl_items = [r for r in flips if r["axis"] == "Feature" and r["brand_scope"] == "논브랜드"]
        msgs.append({"type": "message", "id": f"M{len(msgs) + 1}",
                     "head": fit(45, f"기능 검색은 «{f1['need_item']}»{josa(f1['need_item'], '이/가')} 가장 큽니다", "기능 검색 1위 항목이 따로 있습니다"),
                     "points": [p for p in [
                         f"«{f1['need_item']}»의 12개월 검색량은 {ref(c1 + '_VOL')}이며 기능 축의 {ref(c1 + '_SH')}를 차지합니다 [추정].",
                         (f"전년 동기 증감은 {ref(c1 + '_YOY')}이며 판정은 «{f1['trend_call_rel']}»입니다." if f1["yoy"] != "" else ""),
                         ("표기 변형을 모두 더하면 " + " · ".join(f"«{r['need_item']}»" for r in fl_items) + "의 순위가 바뀝니다 [추정]." if fl_items else "")] if p][:3],
                     "so_what": "1위는 같지만 2 · 3위는 세는 기준에 따라 바뀌므로 (해석), 기능 과제는 1위 항목 하나로 둡니다 (가설)" if fl_items else
                                "기능 1위가 분명하므로 (해석), 기능 과제는 1위 항목 하나로 둡니다 (가설)",
                     "strength": "중간", "note": "상한 기준 순위 뒤집힘 있음" if fl_items else ""})
    msgs = msgs[:4]
    implication = {"html": "이 결과는 검색으로 드러난 불편 · 기능 · 속성의 크기와 방향만 보인 것이므로, 과제의 확대 여부는 사내 CS · 리뷰 건수로 정하기를 권합니다.",
                   "unreviewed": ["사내 CS · 리뷰 · 반품 사유", "제품별 판매 · 재구매", "경쟁 제품의 기능 · 속성 표기", "검색량이 적어 수집되지 않은 개별 불편 검색어"]}
    risks = ["검색은 구매 · 사용 · 만족도가 아닙니다. 불편 검색이 줄었다고 불만이 줄었다고 단정하지 않습니다.",
             "니즈 항목 분류와 항목 이름은 분석가 해석입니다. 분류에 들지 않은 검색어는 항목 검색량에 들어가지 않습니다.",
             f"전년 동기 증감은 최근 3개월({cur_w})과 전년 같은 3개월({prev_w})의 비교이며, 기준월 {ref_month}은 집계가 끝나지 않았을 수 있어 제외했습니다.",
             "변화의 원인(출시 · 광고 · 계절 · 이슈)은 판정하지 않습니다."]
    if not cov or "보류" in cov:
        risks.insert(2, "수집 범위 판정이 보류여서 검색량이 적은 개별 불편 검색어가 빠졌을 수 있습니다.")
    if flips:
        risks.append(f"표기 변형을 모두 더해 세면(상한) 순위가 바뀌는 항목이 {ref('N_FLIP')}입니다.")

    # ── 그림 · 표
    def ax_chart(axn):
        rows = nb[axn]
        return {"type": "chart", "chart": "bar", "meta": {
            "title": f"{AXK[axn]} 항목별 검색량", "takeaway": f"막대 = {AXK[axn]} 항목별 논브랜드 검색어 묶음의 12개월 검색량",
            "period": f"기준월 {ref_month}까지 12개월", "unit": "건(12개월 합 · 하한)", "method": "항목에 분류된 논브랜드 검색어 묶음의 12개월 검색량 합 · 표기만 다른 검색어는 가장 큰 값 하나",
            "source": "검색량 조회 응답(호출 기록 참고)", "limits": "검색량 기준 근사 · 구매 · 만족도 아님 · 항목 분류는 분석가 해석"},
            "data": {"labels": [r["need_item"] for r in rows], "values": [i(r["volume_12m_lo"]) for r in rows], "value_unit": "건"}}
    yo = [r for ax_ in AXES for r in nb[ax_] if r["yoy"] != ""]
    ab = lambda r: round(fl(r["yoy_basis_prev_year"]) * fl(r["yoy"]))
    yo_s = sorted(yo, key=lambda r: -fl(r["yoy"]))
    rel_chart = {"type": "chart", "chart": "bar", "meta": {
        "title": "항목별 전년 동기 증감률", "takeaway": "막대 = 항목별 전년 동기 증감률 · 마지막 막대 = 카테고리 기준선 · 기준선과의 차이가 판정 기준을 넘는 항목만 강함 · 약함 판정(표 «항목별 전년 동기 증감»)",
        "period": f"{prev_w} 대비 {cur_w}", "unit": "% · 옆 숫자 = 절대 증감(건 · 추정)",
        "method": "항목 대표 검색어 합의 최근 3개월 ÷ 전년 같은 3개월 − 1 · 절대 증감 = 전년 같은 3개월 합 × 증감률",
        "source": "월별 검색량 조회 응답(호출 기록 참고)", "limits": "항목 대표 검색어 합 · 최근 3개월 비교 · 계산 불가 항목 제외 · 절대 증감은 증감률에서 역산한 근사 · 기준선은 절대 증감 없음"},
        "data": {"labels": [f"{AXK[r['axis']]} · {r['need_item']}" for r in yo_s] + (["카테고리 기준선"] if base is not None else []),
                 "values": [round(fl(r["yoy"]) * 100, 1) for r in yo_s] + ([round(base * 100, 1)] if base is not None else []),
                 "abs": [ab(r) for r in yo_s] + ([None] if base is not None else []), "value_unit": "%"}}
    t_yoy = {"type": "table", "caption": "항목별 전년 동기 증감",
             "columns": [{"key": "a", "label": "축"}, {"key": "t", "label": "항목"}, {"key": "b", "label": f"전년 같은 3개월 {prev_w}", "role": "base"},
                         {"key": "c", "label": f"최근 3개월 {cur_w} (추정)", "role": "compare"}, {"key": "d", "label": "절대 증감 (추정)", "role": "abs_change"},
                         {"key": "p", "label": "증감률", "role": "pct_change"}, {"key": "r", "label": "기준선 대비 %", "num": True}, {"key": "j", "label": "판정"}],
             "rows": [{"a": AXK[r["axis"]], "t": r["need_item"], "b": i(r["yoy_basis_prev_year"]), "c": i(r["yoy_basis_prev_year"]) + ab(r), "d": ab(r),
                       "p": round(fl(r["yoy"]) * 100, 1), "r": round(fl(r["yoy_rel_baseline"]) * 100, 1), "j": r["trend_call_rel"]} for r in yo],
             "meta": {"period": f"{prev_w} 대비 {cur_w}", "unit": "건 · %", "method": "항목 대표 검색어의 월별 검색량 합 · 최근 3개월 = 전년 같은 3개월 × (1 + 증감률)",
                      "source": "월별 검색량 조회 응답", "limits": "최근 3개월 값과 절대 증감은 증감률에서 역산한 근사 [추정] · 전년 검색량이 하한 미만인 항목 제외"}}

    def ax_table(axn, scope):
        rows = [r for r in R if r["axis"] == axn and r["brand_scope"] == scope]
        return {"type": "table", "caption": f"{AXK[axn]} 항목 · {scope}",
                "columns": [{"key": "k", "label": "순위", "num": True}, {"key": "t", "label": "항목"}, {"key": "v", "label": "12개월 검색량(건)", "num": True},
                            {"key": "s", "label": "축 내 비중 %", "num": True}, {"key": "y", "label": "전년 동기 %", "num": True}, {"key": "j", "label": "판정"},
                            {"key": "top", "label": "대표 검색어"}],
                "rows": [{"k": i(r["axis_rank"]), "t": r["need_item"], "v": i(r["volume_12m_lo"]), "s": round(fl(r["volume_share_in_axis_lo"]) * 100, 1),
                          "y": round(fl(r["yoy"]) * 100, 1) if r["yoy"] != "" else None, "j": r["trend_call_rel"] or "계산 불가",
                          "top": r["top_keywords"], **({"note": "표기 변형을 모두 더하면 " + r["flip_under_hi"]} if r["flip_under_hi"] else {})} for r in rows],
                "meta": {"period": f"기준월 {ref_month}까지 12개월 · 증감 {prev_w} 대비 {cur_w}", "unit": "건 · %",
                         "method": "항목에 분류된 검색어 묶음의 12개월 검색량 합(하한) · 축 내 비중 = 항목 검색량 ÷ 같은 축 같은 범위 검색량 합",
                         "source": "검색량 · 월별 검색량 조회 응답", "limits": "항목 분류는 분석가 해석 [추정] · 비어 있는 증감은 계산 불가(시계열 없음 · 하한 미달)"}}
    struct = [t_yoy] + [ax_table(a_, s_) for a_ in AXES for s_ in ("논브랜드", "브랜드") if any(r["axis"] == a_ and r["brand_scope"] == s_ for r in R)]
    crit = [("데이터 기준월", f"{ref_month} · 조회일 {queried}", None),
            ("12개월 검색량", f"기준월 {ref_month}까지 12개월 검색량 요약 응답값", None),
            ("전년 동기 비교", f"최근 3개월 {cur_w} · 전년 같은 3개월 {prev_w} · 기준월은 미완결 가능성으로 제외", None),
            ("검색어 수집", "기준 검색어 · 불편 확인용 검색어의 연관 검색어 + 추가 조회", f"분석 검색어 {ref('N_KW')} · 묶음 {ref('N_GROUPS')}" if rows_n and cls else None),
            ("분류율", "니즈 항목에 분류된 묶음의 검색량 비율(하한)", f"{ref('CLS_RATE')} · 논브랜드 {ref('NB_RATE')}" if cls else None),
            ("증감 하한 (가정)", "묶음과 항목 합산의 전년 같은 3개월 검색량이 하한 이상일 때만 증감 계산", f"묶음 {ref('GATE_G')} · 항목 {ref('GATE_I')}" if gm else None),
            ("기준선 대비 (가정)", "기준선 대비 증감률이 기준 이상이면 «강함», 기준 이하(음수)면 «약함»", f"기준 ± {ref('TH_REL')}"),
            ("수집 범위 판정", cov or "미기재", None),
            ("작성 분담", "집계 · 판정은 스크립트 · 항목 분류는 분석가 해석 · 문장 검토는 독립 검토자", None)]
    appendix = [{"type": "table", "caption": "분석 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                 "rows": [{"k": a_, "v": b_, **({"note": n_} if n_ else {})} for a_, b_, n_ in crit]}]
    boundary = (f"«{cat}» 검색어를 불편 · 기능 · 속성 니즈 항목으로 나눠 {ref_month}까지 12개월 검색량과 최근 3개월 전년 동기 증감을 집계했습니다. "
                "항목 분류는 분석가 해석이며, 이 자료로는 구매 · 만족도 · 변화 원인을 알 수 없습니다.")
    lede = (f"«{cat}» 니즈 가운데 {AXK[ax]} «{it}»" + (f"은 전년 동기 {ref(fc + '_YOY')}로 카테고리 기준선({ref('BASE_YOY')})보다 강하게 움직이므로" if focus in strong else "이 가장 크므로")
            + f", «{it}» {act_f}{josa(act_f)} 우선 검토 과제로 파일럿하는 것이 타당합니다 (가설).")
    support = []
    if top["Pain"]:
        support.append(f"불편 1위 «{top['Pain']['need_item']}»의 12개월 검색량은 {ref(code[('Pain', top['Pain']['need_item'])] + '_VOL')}입니다.")
    if cls:
        support.append(f"니즈 항목에 분류된 검색량은 전체의 {ref('CLS_RATE')}이고 논브랜드 비중은 {ref('NB_RATE')}입니다 [추정].")
    report = {
        "meta": {"title": f"{cat} 고객 니즈 분해", "subtitle": f"실측 예시 · 조회일 {queried} · kr · 기준월 {ref_month}",
                 "skill": "find-customer-needs", "version": skill_version(), "layout": "consulting",
                 "unit": "품목", "exhibit_level": "니즈 항목", "review": "none", "focus": [it]},
        "thesis": {"text": thesis, "tag": "검토 후보 · 사내 VOC 검증",
                   "points": [p for p in [msgs[0]["points"][0] if msgs else "", msgs[0]["points"][1] if msgs and len(msgs[0]["points"]) > 1 else "",
                                          support[0] if support else ""] if p]},
        "exec_summary": exec_summary,
        "basis": {"context": {"state": "예시", "note": "회사 맥락 미반영 · 스킬 기본 축 사전과 판정 기준"},
                  "rules": {"assumed": ["전년 동기 증감 하한(묶음 · 항목)", "기준선 대비 강함 · 약함 기준"], "company": []},
                  "may_change": ["니즈 항목 분류와 이름", "항목 순위(표기 변형 합산 기준)", "주목할 변화로 고른 항목"]},
        "boundary": boundary,
        "lede_html": f"{lede}<br><b>먼저 할 일</b> A1 · {tasks_src[0]['title']}",
        "support": support,
        "kpis": [k for k in [{"fact": fc + "_VOL", "label": f"«{it}» 12개월 검색량"}, {"fact": fc + "_YOY", "label": f"«{it}» 전년 동기"} if focus["yoy"] != "" else None,
                             {"fact": "BASE_YOY", "label": "카테고리 기준선 전년 동기"} if base is not None else None, {"fact": "N_ITEMS", "label": "논브랜드 니즈 항목"}] if k],
        "scope": {"collected_at": queried, "latest_month": ref_month, "gl": "kr",
                  "selection": "기준 검색어(카테고리 · 기능)와 불편 확인용 검색어의 연관 검색어 + 불편 확인용 검색어 추가 조회",
                  "missing": "검색량 미반환 묶음은 0으로 채우지 않음 · 시계열이 없거나 하한 미만인 항목은 증감 비움",
                  "excluded": "카테고리 경계 밖 검색어 · 같은 검색의 중복 · 미분류 검색어(항목 검색량에서)",
                  "windows": {"12개월 검색량": f"기준월 {ref_month}까지", "최근 3개월": cur_w, "전년 같은 3개월": prev_w}},
        "facts": facts,
        "provenance": {"calls": calls, "currency": "크레딧"},
        "sections": [
            {"kind": "summary", "title": f"«{cat}» 니즈 중 «{it}»{josa(it, '이/가')} 기준선보다 강하고 논브랜드 불편 검색은 기준선보다 약합니다" if focus in strong and top["Pain"] else f"«{cat}» 니즈 항목별 검색량과 방향",
             "blocks": [ax_chart(focus["axis"]), rel_chart] + msgs + [
                 {"type": "implication", **implication}, {"type": "tasks", "items": tasks}, {"type": "risks", "items": risks},
                 {"type": "next", "steps": [" → ".join(f"{t['id']} {t['title']}" for t in tasks_src)], "questions": qs}]},
            {"kind": "structure", "title": "항목별 전년 동기 증감 · 축별 항목 표", "fold": True, "blocks": struct},
            {"kind": "appendix", "title": "분석 기준과 호출 기록", "blocks": appendix}]}
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", help="분석 폴더(voc_axes.py 출력이 있는 곳)")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--review", choices=["none", "PASS"], default="none", help="문장을 쓰지 않은 검토자의 판정(PASS 일 때만)")
    a = ap.parse_args()
    r = build(a.run)
    attach_metrics(r)
    r["meta"]["review"] = a.review
    pathlib.Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"report.json · 사실 {len(r['facts'])}개 · 호출 {len(r['provenance']['calls'])}건 → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
