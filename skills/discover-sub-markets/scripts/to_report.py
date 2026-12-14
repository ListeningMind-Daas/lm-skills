#!/usr/bin/env python3
"""저장된 하위 시장 분석 폴더 → 리포트 세 문서(분석 리포트 · 전략 브리프 · 부록) 입력 report.json.

  python3 scripts/to_report.py <분석 폴더> -o report.json
  python3 scripts/render_report.py report.json -o report.html

읽는 것(분석 폴더 저장본만 · API · 네트워크 없음 · 0크레딧):
  submarkets_<시드>.csv · attributes_<시드>.csv · mix_<시드>.csv  (submarkets.py types 출력)
  types_step7.txt (같은 실행의 요약 출력 · 판정 기준과 조회 한도 도달 줄) · ledger.json (호출 원장)
같은 폴더면 같은 report.json 이 나온다(결정적). 문장의 숫자는 모두 사실 목록(facts)의 {{ID}} 로만 쓴다.
결론 · 실행 과제 · 후속 검증 과제는 submarkets.py 의 답 단계(answer_step)와 같은 규칙으로 고른다.
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
import sys

SKILL = pathlib.Path(__file__).resolve().parents[1]
HIDDEN, SUB = "숨은 하위 시장", "하위 시장"
TOOL = {"keyword_info": "keyword_info", "intent_finder/keyword_list": "intent_finder", "intent_finder": "intent_finder"}


def skill_version():
    m = re.search(r'version:\s*"([^"]+)"', (SKILL / "SKILL.md").read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def josa(w, pair="을/를"):
    """받침이 있으면 앞, 없으면 뒤(«…» 는 건너뛰고 마지막 글자로)."""
    c = w.rstrip("»")[-1:] if w else ""
    a, b = pair.split("/")
    return a if c and "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 else b


def eul(w):
    return josa(w, "을/를")


def vis(s):
    return re.sub(r"\{\{[^}]+\}\}", "0000", s.replace("**", ""))


def fit(limit, *cands):
    for c in cands:
        if c and len(vis(c)) <= limit:
            return c
    return cands[-1]


def rows(p):
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def i(v):
    return int(float(v)) if str(v).strip() != "" else None


def fl(v):
    return float(v) if str(v).strip() != "" else None


def ref(fid):
    return "{{" + fid + "}}"


def load(run):
    run = pathlib.Path(run)
    sm = sorted(run.glob("submarkets_*.csv"))
    if not sm:
        sys.exit(f"✗ {run}: submarkets_<시드>.csv 가 없다(submarkets.py types 출력)")
    seed = sm[0].stem.split("_", 1)[1]
    T = rows(sm[0])
    A = rows(run / f"attributes_{seed}.csv")
    M = rows(run / f"mix_{seed}.csv")
    S = (run / "types_step7.txt").read_text(encoding="utf-8")
    L = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    return seed, T, A, M, S, L


def parse_summary(S):
    g = {}
    m = re.search(r"size_gate ([\d,]+) · hidden_share ([\d.]+) · expand_min (\d+) · yoy_gate ([\d,]+)", S)
    if m:
        g = {"size": int(m.group(1).replace(",", "")), "hidden": float(m.group(2)), "expand": int(m.group(3)),
             "yoy": int(m.group(4).replace(",", ""))}
    trunc = re.findall(r"절단: (\S+) 반환 ([\d,]+)개 = limit ([\d,]+)", S)
    ov = re.search(r"두 유형에 함께 걸린 검색어 (\d+)개", S)
    per = re.search(r"유형당 ≤ ([\d,]+) 크레딧", S)
    return g, trunc, int(ov.group(1)) if ov else 0, int(per.group(1).replace(",", "")) if per else None


def call_rows(L):
    out = []
    for n, c in enumerate(L, 1):
        ep, note = c["endpoint"], c.get("note") or ""
        x = re.search(r"유형 확장 (\S+) limit (\d+)", note)
        if x:
            step, params, purpose = "유형 확장", f"연관 검색어 · 기준어 «{x.group(1)}» · 한도 {x.group(2)}개", f"유형 «{x.group(1)}» 이름으로 시드 낱말 없는 검색 수요 조회"
        elif "STEP 1" in note:
            step, params, purpose = "시드 조회", "월별 검색량 · 시드 1개", "시드 검색량 · 데이터 기준월 확인"
        elif ep.startswith("intent_finder"):
            lim = re.search(r"limit (\d+)", note)
            step, params, purpose = "연관 검색어", f"연관 검색어 · 기준어 시드 · 한도 {lim.group(1) if lim else '미기재'}개", "시드 연관 검색어 수집"
        elif "확장 새 키워드" in note:
            step, params, purpose = "유형 확장", f"12개월 검색량 요약 · 검색어 {c.get('returned')}개", "확장으로 새로 생긴 검색어의 검색량"
        elif "STEP 2" in note:
            step, params, purpose = "연관 검색어", f"12개월 검색량 요약 · 검색어 {c.get('returned')}개", "연관 검색어 전량의 검색량"
        elif "STEP 6" in note:
            step, params, purpose = "추세 조회", f"월별 검색량 · 검색어 {c.get('returned')}개", "유형 대표 검색어의 월별 검색량(12개월 증감)"
        else:
            step, params, purpose = "기타", note, note
        out.append({"id": f"C{n}", "step": step, "at": (c.get("at") or "").replace("T", " ")[:16], "tool": TOOL.get(ep, ep),
                    "params": params, "purpose": purpose, "returned": c.get("returned"), "cost": c.get("cost") or 0,
                    "raw": c.get("out"), "data_through": None, "status": "ok"})
    return out


def attach_metrics(report):
    """references/metrics.json 의 facts 모양으로 사실마다 지표를 붙인다(공용 metrics_check.attach 와 같은 규칙 · 하나만 맞아야 한다)."""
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
    seed, T, A, M, S, L = load(run)
    gates, trunc, ov, per_type = parse_summary(S)
    calls = call_rows(L)
    last_ads = next((c["id"] for c in reversed(calls) if c["tool"] == "keyword_info" and "요약" in c["params"]), calls[-1]["id"])
    c_trend = next((c["id"] for c in calls if c["step"] == "추세 조회"), last_ads)
    c_pool = next((c["id"] for c in calls if c["step"] == "연관 검색어" and c["tool"] == "intent_finder"), calls[0]["id"])
    ref_month = T[0]["data_ref_month"]
    queried = calls[0]["at"][:10]
    y, mth = int(ref_month[:4]), int(ref_month[5:7])
    ym = lambda k: f"{(y * 12 + mth - 1 - k) // 12}-{(y * 12 + mth - 1 - k) % 12 + 1:02d}"
    W = {"cur": f"{ym(11)}~{ref_month}", "prev": f"{ym(23)}~{ym(12)}"}

    facts = {}

    def F(fid, value, unit, label, calc, source=None, signed=False, digits=None):
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source or last_ads, "calc": calc,
                      **({"signed": True} if signed else {}), **({"digits": digits} if digits is not None else {})}
        return ref(fid)

    passing = [r for r in T if r["submarket_type"] in (HIDDEN, SUB)]
    hidden = [r for r in passing if r["submarket_type"] == HIDDEN]
    order = sorted(passing, key=lambda r: -i(r["nonbrand_volume_lo"]))
    code = {r["type_name"]: f"T{n}" for n, r in enumerate(order, 1)}
    for r in passing:
        c, nm = code[r["type_name"]], r["type_name"]
        F(f"{c}_NB", i(r["nonbrand_volume_lo"]), "건", "[실제 데이터]",
          f"«{nm}» 유형 논브랜드 검색어의 12개월 검색량 합(하한 · 표기만 다른 검색어는 가장 큰 값 하나)")
        F(f"{c}_VOL", i(r["volume_lo"]), "건", "[실제 데이터]", f"«{nm}» 유형 검색어 전체(브랜드 포함)의 12개월 검색량 합(하한)")
        F(f"{c}_SEED", round(fl(r["seed_word_share_lo"]) * 100, 1), "%", "[실제 데이터]",
          f"«{nm}» 유형 검색량(브랜드 포함 · 하한) 가운데 시드 낱말이 든 검색어의 비율 × 100")
        F(f"{c}_NBSH", round(fl(r["nonbrand_share_lo"]) * 100, 1), "%", "[실제 데이터]",
          f"«{nm}» 논브랜드 검색량 ÷ 유형 검색량(하한) × 100")
        F(f"{c}_CMP", i(r["cmp_n"]), "개", "[실제 데이터]", f"«{nm}»이 다른 유형과 함께 든 비교 검색어 수")
        F(f"{c}_KW", i(r["n_keywords"]), "개", "[실제 데이터]", f"«{nm}» 유형에 든 검색어 수")
        if r["yoy_12m"] != "":
            F(f"{c}_YOY", round(fl(r["yoy_12m"]) * 100, 1), "%", "[실제 데이터]",
              f"«{nm}» 대표 검색어 월별 검색량의 (최근 12개월 합 ÷ 그 전 12개월 합 − 1) × 100", c_trend, signed=True)
            F(f"{c}_CUR", i(r["yoy_12m_cur"]), "건", "[실제 데이터]", f"«{nm}» 대표 검색어 최근 12개월({W['cur']}) 월별 검색량 합", c_trend)
            F(f"{c}_PREV", i(r["yoy_12m_prev"]), "건", "[실제 데이터]", f"«{nm}» 대표 검색어 그 전 12개월({W['prev']}) 월별 검색량 합", c_trend)
            F(f"{c}_ABS", i(r["yoy_12m_cur"]) - i(r["yoy_12m_prev"]), "건", "[실제 데이터]",
              f"«{nm}» 대표 검색어 최근 12개월 합 − 그 전 12개월 합", c_trend, signed=True)
            F(f"{c}_TN", i(r["yoy_12m_n"]), "개", "[실제 데이터]", f"«{nm}» 12개월 증감을 계산한 대표 검색어 수", c_trend)
    n_types = len(T)
    F("N_TYPES", n_types, "개", "[추정]", "판정한 유형 수(유형 이름은 분석가 해석)")
    F("N_HIDDEN", len(hidden), "개", "[추정]", "숨은 하위 시장으로 판정된 유형 수")
    F("N_SUB", len(passing) - len(hidden), "개", "[추정]", "하위 시장(시드와 함께 검색)으로 판정된 유형 수")
    pool_n = next((c["returned"] for c in calls if c["id"] == c_pool), None)
    F("POOL_N", pool_n, "개", "[실제 데이터]", "시드 연관 검색어 조회에서 반환된 검색어 수", c_pool)
    n_kw = sum(i(r["n_keywords"]) for r in M)
    F("N_KW", n_kw, "개", "[실제 데이터]", "분석한 검색어 수(연관 검색어 + 유형 확장 · 중복 제외) = 구성 묶음 검색어 수 합")
    F("OVERLAP", ov, "개", "[실제 데이터]", "두 유형에 함께 걸린 검색어 수(유형 검색량은 서로 더하지 않음)")
    F("N_TRUNC", len(trunc), "개", "[실제 데이터]", "반환 수가 조회 한도와 같은 연관 검색어 호출 수", c_pool)
    F("CREDITS", sum(c["cost"] for c in calls), "크레딧", "[실제 데이터]", "이번 분석 호출 비용의 합(호출 기록)", calls[-1]["id"])
    if gates:
        F("GATE_SIZE", gates["size"], "건", "[가정]", "하위 시장 규모 기준 = 논브랜드 12개월 검색량 하한")
        F("TH_HIDDEN", round(gates["hidden"] * 100, 1), "%", "[가정]", "숨은 하위 시장 기준 = 시드 낱말 포함 비중이 이 값 미만")
        F("TH_EXPAND", gates["expand"], "개", "[가정]", "확장 권고 기준 = 시드 낱말 없는 검색어 수가 이 값 미만")
        F("GATE_YOY", 4 * gates["yoy"], "건", "[가정]", "12개월 증감을 내는 유형 그 전 12개월 검색량 하한(3개월 추세 기준 × 4)")
    seed_grp = next((r for r in M if r["group"] == "시드"), None)
    for n, r in enumerate(M, 1):
        F(f"G{n}_N", i(r["n_keywords"]), "개", "[추정]", f"구성 묶음 «{r['group']}»의 검색어 수")
        F(f"G{n}_VOL", i(r["volume_lo"]), "건", "[추정]", f"구성 묶음 «{r['group']}»의 12개월 검색량 합(하한)")
    for n, r in enumerate(A[:8], 1):
        F(f"A{n}_NB", i(r["nonbrand_volume_lo"]), "건", "[실제 데이터]", f"속성 «{r['token']}» 논브랜드 검색어의 12개월 검색량 합(하한)")

    # ── 답 단계 — submarkets.py answer_step 과 같은 규칙
    pool = hidden or passing
    focus = max(pool, key=lambda r: (fl(r["yoy_12m"]) if r["yoy_12m"] != "" else -9, i(r["nonbrand_volume_lo"]))) if pool else None
    second = next((r for r in passing if focus and r["type_name"] != focus["type_name"]), None)
    expand = [r for r in T if r["expand_advice"]]
    flips = [r for r in T if r["verdict_flip"] or r["rank_flip"]]
    if not focus:
        sys.exit("✗ 판정을 통과한 유형이 없다 · 이 예시 빌더는 유형이 있는 분석만 다룬다")
    fn, fc, ftyp = focus["type_name"], code[focus["type_name"]], focus["submarket_type"]
    big = order[0]
    bc = code[big["type_name"]]
    big_h = max(hidden, key=lambda r: i(r["nonbrand_volume_lo"])) if hidden else big
    hc = code[big_h["type_name"]]
    ups = [r for r in passing if r["yoy_12m"] != "" and fl(r["yoy_12m"]) > 0]
    weak = focus["yoy_12m"] != "" and i(focus["yoy_12m_n"]) <= 2
    thesis = fit(60, f"«{fn}» {ftyp}{eul(ftyp)} 겨냥한 전용 검색 대응을 파일럿합니다.", f"1위 {ftyp}{eul(ftyp)} 겨냥한 전용 검색 대응을 파일럿합니다.")
    th_points = [f"유형 {ref('N_TYPES')} 가운데 {ref('N_HIDDEN')}가 시드 낱말 없이 주로 검색되는 숨은 하위 시장입니다 [추정].",
                 (f"«{fn}»의 12개월 검색량은 그 전 12개월 대비 {ref(fc + '_YOY')}입니다" + (" (검색어 " + ref(fc + "_TN") + " 기준 · 방향 참고)." if weak else "."))
                 if focus["yoy_12m"] != "" else f"«{fn}»의 논브랜드 검색량은 {ref(fc + '_NB')}입니다.",
                 f"가장 큰 숨은 하위 시장은 «{big_h['type_name']}»이며 논브랜드 검색량은 {ref(hc + '_NB')}입니다."]
    situation = [f"«{fn}» {ftyp} · 논브랜드 검색량 {ref(fc + '_NB')}",
                 f"유형 {ref('N_TYPES')} 중 숨은 하위 시장 {ref('N_HIDDEN')} · 하위 시장 {ref('N_SUB')}"]
    if focus["yoy_12m"] != "":
        situation.append(f"«{fn}» 12개월 검색량 {ref(fc + '_YOY')} (그 전 12개월 대비" + (" · 방향 참고)" if weak else ")"))
    tasks_src = []
    hk = focus["head_keyword"] or focus["top_keywords"].split("|")[0]
    k = len([x for x in focus["top_keywords"].split("|") if x])
    tasks_src.append({"id": "A1", "title": fit(30, f"«{fn}» 전용 검색 대응 파일럿", "1위 하위 시장 전용 검색 대응 파일럿"),
                      "scope": f"대표 검색어 «{hk}» 포함 상위 검색어 {k}개", "kw": [hk],
                      "why": f"«{fn}» 논브랜드 검색량 {ref(fc + '_NB')} · 시드 낱말 포함 비중 {ref(fc + '_SEED')}"
                             + (f" · 12개월 {ref(fc + '_YOY')}" if focus["yoy_12m"] != "" else ""),
                      "metric": "유형 검색어 유입 · 노출 점유율(자사 광고 · 사이트 지표)",
                      "expand": "유입 대비 전환이 품목 평균 이상인 경우 단계적 확대",
                      "stop": "유입 대비 전환이 품목 평균 미만인 경우 현행으로 원복"})
    if second:
        n2, c2 = second["type_name"], code[second["type_name"]]
        tasks_src.append({"id": "A2", "title": fit(30, f"«{n2}» 상품 구성 점검 파일럿", "2위 하위 시장 상품 구성 점검 파일럿"),
                          "scope": f"«{n2}» 논브랜드 상위 검색어", "kw": [second["head_keyword"]] if second["head_keyword"] else [],
                          "why": f"«{n2}» 논브랜드 검색량 {ref(c2 + '_NB')}" + (f" · 12개월 {ref(c2 + '_YOY')}" if second["yoy_12m"] != "" else ""),
                          "metric": "유형 검색량 12개월 증감 · 자사 해당 유형 판매(사내 지표)",
                          "expand": "점검 후 자사 해당 유형 판매가 전년 동기보다 늘어난 경우 단계적 확대",
                          "stop": "점검 후 자사 해당 유형 판매가 늘지 않은 경우 현행으로 원복"})
    tasks = [{"id": t["id"], "title": t["title"], "owner": f"{n}순위 · 브랜드 · 카테고리 담당(제안)", "why": t["why"],
              "lines": [{"label": "검색어 범위", "html": t["scope"]}],
              "kpi": {"metric": t["metric"], "baseline": "", "rule": f"확대: {t['expand']} · 중단: {t['stop']}"},
              **({"keywords": t["kw"]} if t["kw"] else {})} for n, t in enumerate(tasks_src, 1)]
    risk_nouns = []
    if expand:
        risk_nouns.append(f"확장 전 값 유형 {ref('N_EXPAND')}, 검색량 과소 추정 가능")
        F("N_EXPAND", len(expand), "개", "[데이터 공백]", "확장 권고가 붙은 유형 수(시드 낱말 없는 검색어가 확장 권고 기준 미만)")
    if trunc:
        risk_nouns.append("조회 한도 도달, 표본 밖 유형 미확인")
    if flips:
        risk_nouns.append(f"상한 기준 판정 · 순위 뒤집힘 {len(flips)}개 유형")
    risk_nouns.append("검색 관심 지표 기준, 판매 · 전환 미반영")
    exec_summary = {"situation": situation[:3], "action": [f"{t['id']} {t['title']}" for t in tasks_src][:2] + [f"확대 기준: {tasks_src[0]['expand']}"],
                    "risks": risk_nouns[:3]}

    qs = [{"q": fit(32, f"«{fn}» 안 **떠오르는 고객층**이 있습니까?", "하위 시장 안 **떠오르는 고객층**이 있습니까?"),
           "how": "유형 대표 검색어로 고객층 · 세그먼트 후보별 12개월 증감 비교", "cost": "크레딧 소요 · 연계 스킬 견적 기준",
           "skill": "spot-segment-risers", "pass": [{"label": "유형 이름", "value": fn}, {"label": "대표 검색어", "value": hk}, {"label": "국가", "value": "kr"}],
           "branches": [{"if": "떠오르는 고객층이 있으면", "then": "A1 적용 대상을 그 고객층으로 재설정"}, {"if": "없으면", "then": "A1 적용 대상 유지"}]},
          {"q": fit(32, f"«{fn}» 안 **브랜드 검색 점유**는 어떻습니까?", "하위 시장 안 **브랜드 검색 점유**는 어떻습니까?"),
           "how": "유형 대표 검색어와 브랜드 낱말로 브랜드별 검색 점유 산출", "cost": "크레딧 소요 · 연계 스킬 견적 기준",
           "skill": "track-search-share", "pass": [{"label": "유형 이름", "value": fn}, {"label": "대표 검색어", "value": hk}],
           "branches": [{"if": "선두 브랜드 점유가 과반이면", "then": "A1 중단 조건 재설정"}, {"if": "분산되어 있으면", "then": "A1 단계적 확대 근거로 활용"}]}]
    if expand:
        en = expand[0]["type_name"]
        qs.append({"q": fit(32, f"확장 조회 뒤에도 «{en}»{josa(en, '은/는')} **숨은 하위 시장**입니까?", "확장 조회 뒤에도 **숨은 하위 시장**입니까?"),
                   "how": f"«{en}» 이름으로 연관 검색어 · 검색량 재조회 후 분류부터 다시 집계",
                   "cost": "크레딧 소요 · 유형 확장 견적 기준",
                   "skill": "discover-sub-markets", "pass": [{"label": "확장 권고 유형", "value": ", ".join(r["type_name"] for r in expand)}],
                   "branches": [{"if": "판정이 유지되면", "then": f"«{en}»{eul(en)} A1 다음 파일럿 후보에 추가 · 하위 시장 표에 확장 반영 값 기재"},
                                {"if": "하위 시장으로 바뀌면", "then": f"«{en}»{eul(en)} 숨은 하위 시장 목록에서 제외 · A1 유지"}]})

    # ── 메시지 2~3개
    expanded = [m.group(1) for c in L for m in [re.search(r"유형 확장 (\S+) limit", c.get("note") or "")] if m]
    re_hidden = [r["type_name"] for r in hidden if r["type_name"] in expanded]
    msgs = [{"type": "message", "id": "M1",
             "head": fit(45, f"숨은 하위 시장 {ref('N_HIDDEN')}는 시드 낱말 없이 주로 검색됩니다", "숨은 하위 시장은 시드 낱말 없이 주로 검색됩니다"),
             "points": [f"«{big_h['type_name']}» 논브랜드 검색량은 {ref(hc + '_NB')}, 시드 낱말 포함 비중은 {ref(hc + '_SEED')}입니다.",
                        (f"숨은 하위 시장 중 {' · '.join(f'«{x}»' for x in re_hidden)}{josa(re_hidden[-1], '은/는')} 유형 이름으로 다시 조회했습니다."
                         if re_hidden else f"시드 연관 검색어 {ref('POOL_N')}로 판정했습니다."),
                        f"유형과 속성은 분석가 해석으로 나눈 결과입니다 [추정]."],
             "so_what": "시드 낱말로 모은 검색어 목록은 이 수요를 놓치므로 (해석), 유형 이름을 목록에 더해야 합니다 (가설)",
             "strength": "중간", "note": "조회 한도 도달 · 판정 잠정" if trunc else ""}]
    if focus["yoy_12m"] != "":
        others = [r for r in passing if r["yoy_12m"] != "" and r is not focus]
        lead = f"추세를 잰 유형 중 «{fn}»만 12개월 검색량이 늘고 있습니다" if len(ups) == 1 and ups[0] is focus else f"«{fn}»의 12개월 증감률이 가장 높습니다"
        pts = [f"«{fn}» 대표 검색어의 최근 12개월은 {ref(fc + '_CUR')}이며 그 전 12개월 대비 {ref(fc + '_ABS')}입니다.",
               "다른 유형은 " + ", ".join(f"«{r['type_name']}» {ref(code[r['type_name']] + '_YOY')}" for r in others[:3]) + "입니다." if others else "",
               f"«{fn}»의 논브랜드 비중은 {ref(fc + '_NBSH')}로 브랜드 제품명 검색이 많습니다."]
        msgs.append({"type": "message", "id": "M2", "head": fit(45, lead, "증가하는 유형이 하나뿐입니다"),
                     "points": [p for p in pts if p][:3],
                     "so_what": ("증감은 대표 검색어 " + ref(fc + "_TN") + " 기준이어서 (해석), A1은 파일럿 규모로 둡니다 (가설)") if weak else
                                "증가하는 유형이 따로 있으므로 (해석), A1은 이 유형부터 시작합니다 (가설)",
                     "strength": "낮음" if weak else "중간", "note": "대표 검색어 수가 적어 방향 참고" if weak else ""})
    if second and second["yoy_12m"] != "":
        n2, c2 = second["type_name"], code[second["type_name"]]
        cmp_pair = sorted(passing, key=lambda r: -i(r["cmp_n"]))[:2]
        msgs.append({"type": "message", "id": "M3",
                     "head": fit(45, f"«{n2}»{josa(n2, '은/는')} 가장 큰 숨은 하위 시장이며 12개월 합이 그 전보다 적습니다" if second is big_h and fl(second["yoy_12m"]) < 0 else f"«{n2}»{josa(n2, '은/는')} 두 번째 실행 대상입니다",
                                 "두 번째 유형은 규모가 크고 12개월 합이 그 전보다 적습니다"),
                     "points": [f"«{n2}» 논브랜드 검색량은 {ref(c2 + '_NB')}, 12개월 증감은 {ref(c2 + '_YOY')}입니다(대표 검색어 {ref(c2 + '_TN')} 기준).",
                                f"«{n2}»의 논브랜드 비중은 {ref(c2 + '_NBSH')}입니다.",
                                f"두 유형에 함께 걸린 검색어 {ref('OVERLAP')}는 양쪽에 세어, 유형 검색량을 서로 더하지 않습니다."],
                     "so_what": "규모는 크지만 대표 검색어의 12개월 합이 그 전 12개월보다 적어 (해석), A2는 상품 구성 점검으로 둡니다 (가설)",
                     "strength": "낮음", "note": "대표 검색어 몇 개의 12개월 합 · 최근 추세 아님"})
    implication = {"html": f"이 결과는 검색 관심의 크기와 12개월 방향만 보인 것이므로, «{fn}» 파일럿의 확대 여부는 자사 유입 · 전환 지표로 정하기를 권합니다.",
                   "unreviewed": ["판매 · 재고 · 가격 자료", "현재 광고 검색어 목록과 예산", "유형별 경쟁 브랜드의 상품 구성", "조회 한도 밖의 작은 유형"]}
    risks = ["검색은 판매가 아닙니다. 유형별 검색량은 관심의 크기이며 판매량이 아닙니다.",
             "유형 · 속성 · 브랜드 분류와 유형 이름은 분석가 해석입니다. 같은 낱말이 분류자에 따라 유형 또는 속성으로 갈릴 수 있습니다.",
             "변화의 원인(출시 · 광고 · 계절 · 이슈)은 판정하지 않습니다."]
    if trunc:
        risks.insert(1, f"연관 검색어 호출 {ref('N_TRUNC')}가 조회 한도에 도달해 검색량 상위만 반영했습니다. 작은 유형은 빠졌을 수 있어 판정은 잠정입니다.")
    if expand:
        risks.insert(2, f"«{', '.join(r['type_name'] for r in expand)}»{josa(expand[-1]['type_name'], '은/는')} 유형 확장을 하지 않아 확장 전 값입니다. 검색량이 실제보다 작게 잡혔을 수 있습니다.")
    if weak:
        risks.append(f"«{fn}»의 12개월 증감은 대표 검색어 {ref(fc + '_TN')}로 계산해 방향 참고 수준입니다.")

    # ── 그림 · 표
    nb_chart = {"type": "chart", "chart": "bar", "meta": {
        "title": "유형별 논브랜드 검색량", "takeaway": "막대 = 유형별 논브랜드 검색어의 12개월 검색량 · 라벨에 판정",
        "period": W["cur"], "unit": "건(12개월 합 · 하한)", "method": "유형 낱말이 든 논브랜드 검색어의 12개월 검색량 합 · 표기만 다른 검색어는 가장 큰 값 하나",
        "source": "연관 검색어 · 검색량 조회 응답(호출 기록 참고)", "limits": "검색량 기준 근사 · 판매 규모 아님 · 두 유형에 함께 걸린 검색어는 양쪽에 셈"},
        "data": {"labels": [f"{r['type_name']} · {'숨은' if r['submarket_type'] == HIDDEN else '하위 시장'}" for r in order],
                 "values": [i(r["nonbrand_volume_lo"]) for r in order], "value_unit": "건"}}
    yo = [r for r in order if r["yoy_12m"] != ""]
    yoy_chart = {"type": "chart", "chart": "bar", "meta": {
        "title": "유형별 12개월 증감률", "takeaway": "0 위 = 그 전 12개월보다 늘어난 유형 · 옆 숫자 = 절대 증감",
        "period": f"{W['prev']} 대비 {W['cur']}", "unit": "% · 옆 숫자 = 절대 증감(건)",
        "method": "유형 대표 검색어 월별 검색량의 최근 12개월 합 ÷ 그 전 12개월 합 − 1",
        "source": "월별 검색량 조회 응답(호출 기록 참고)", "limits": "유형마다 대표 검색어 몇 개의 합 · 유형 전체 추세 아님 · 추세 미조회 유형 제외"},
        "data": {"labels": [r["type_name"] for r in yo], "values": [round(fl(r["yoy_12m"]) * 100, 1) for r in yo],
                 "abs": [i(r["yoy_12m_cur"]) - i(r["yoy_12m_prev"]) for r in yo], "value_unit": "%"}}
    t_types = {"type": "table", "caption": "하위 시장 유형별 판정",
               "columns": [{"key": "t", "label": "유형"}, {"key": "v", "label": "판정"}, {"key": "nb", "label": "논브랜드 검색량(건)", "num": True},
                           {"key": "sh", "label": "논브랜드 비중 %", "num": True}, {"key": "sd", "label": "시드 낱말 포함 비중 %", "num": True},
                           {"key": "c", "label": "비교 검색어 수", "num": True}, {"key": "h", "label": "대표 검색어"}],
               "rows": [{"t": r["type_name"], "v": r["submarket_type"] + (" · 확장 전 값" if r["expand_advice"] else ""),
                         "nb": i(r["nonbrand_volume_lo"]), "sh": round(fl(r["nonbrand_share_lo"]) * 100, 1), "sd": round(fl(r["seed_word_share_lo"]) * 100, 1),
                         "c": i(r["cmp_n"]), "h": r["head_keyword"]} for r in order],
               "meta": {"period": W["cur"], "unit": "건 · % · 개", "method": "유형 낱말이 든 검색어를 묶어 하한으로 집계 · 숨은 하위 시장 = 시드 낱말 포함 비중이 기준 미만",
                        "source": "연관 검색어 · 검색량 조회 응답", "limits": "유형 이름과 분류는 분석가 해석 [추정] · 판정 기준은 부록 «분석 기준»"}}
    t_yoy = {"type": "table", "caption": "유형별 12개월 증감",
             "columns": [{"key": "t", "label": "유형"}, {"key": "b", "label": f"그 전 12개월 {W['prev']}", "role": "base"},
                         {"key": "c", "label": f"최근 12개월 {W['cur']}", "role": "compare"}, {"key": "d", "label": "절대 증감", "role": "abs_change"},
                         {"key": "p", "label": "증감률", "role": "pct_change"}, {"key": "n", "label": "대표 검색어 수", "num": True}],
             "rows": [{"t": r["type_name"], "b": i(r["yoy_12m_prev"]), "c": i(r["yoy_12m_cur"]), "d": (i(r["yoy_12m_cur"]) - i(r["yoy_12m_prev"])) if r["yoy_12m"] != "" else None,
                       "p": round(fl(r["yoy_12m"]) * 100, 1) if r["yoy_12m"] != "" else None, "n": i(r["yoy_12m_n"]),
                       **({"note": "추세 미조회"} if r["yoy_12m"] == "" else {"note": "대표 검색어가 적어 방향 참고"} if i(r["yoy_12m_n"]) <= 2 else {})} for r in order],
             "meta": {"period": f"{W['prev']} 대비 {W['cur']}", "unit": "건 · %", "method": "유형마다 추세 조회 대상 대표 검색어의 월별 검색량 합 · 두 기간 모두 값이 있는 달만",
                      "source": "월별 검색량 조회 응답", "limits": "대표 검색어 합이며 유형 전체 추세 아님 · 그 전 기간 검색량이 기준 미만인 검색어 제외"}}
    t_attr = {"type": "table", "caption": "속성 수요 상위",
              "columns": [{"key": "a", "label": "속성"}, {"key": "k", "label": "종류"}, {"key": "n", "label": "검색어 수", "num": True},
                          {"key": "nb", "label": "논브랜드 검색량(건)", "num": True}, {"key": "top", "label": "상위 검색어"}],
              "rows": [{"a": r["token"], "k": r["attr_kind"], "n": i(r["n_keywords"]), "nb": i(r["nonbrand_volume_lo"]),
                        "top": " · ".join(r["top_keywords"].split("|")[:3])} for r in A[:10]],
              "meta": {"period": W["cur"], "unit": "건 · 개", "method": "여러 유형에 붙는 조건 낱말(기능 · 대상 · 성분 등)을 유형과 따로 집계",
                       "source": "연관 검색어 · 검색량 조회 응답", "limits": "속성은 하위 시장이 아님 · 속성 · 유형 구분은 분석가 해석 [추정]"}}
    t_mix = {"type": "table", "caption": "연관 검색어 구성",
             "columns": [{"key": "g", "label": "묶음"}, {"key": "n", "label": "검색어 수", "num": True}, {"key": "v", "label": "검색량(건)", "num": True},
                         {"key": "top", "label": "상위 검색어"}],
             "rows": [{"g": r["group"], "n": i(r["n_keywords"]), "v": i(r["volume_lo"]), "top": " · ".join(r["top_keywords"].split("|")[:3])} for r in M],
             "meta": {"period": W["cur"], "unit": "개 · 건", "method": "분석한 검색어를 시드 · 유형 · 속성 · 브랜드 · 관심 주제 · 구매 단계로 나눠 집계",
                      "source": "연관 검색어 · 검색량 조회 응답", "limits": "관심 주제 · 구매 단계는 같은 시장의 질문 · 고르기 검색이며 하위 시장 아님"}}
    crit = [("데이터 기준월", f"{ref_month} · 조회일 {queried}", None),
            ("분석 기간", f"최근 12개월 {W['cur']} · 그 전 12개월 {W['prev']}", None),
            ("검색어 수집", "시드 연관 검색어 + 유형 이름 확장 조회", f"연관 검색어 {ref('POOL_N')} · 분석 검색어 {ref('N_KW')}"),
            ("유형 판정 (가정)", "논브랜드 검색량이 규모 기준 이상인 제품 유형", f"기준 {ref('GATE_SIZE')}" if gates else None),
            ("숨은 하위 시장 (가정)", "유형 검색량 중 시드 낱말 포함 비중이 기준 미만", f"기준 {ref('TH_HIDDEN')}" if gates else None),
            ("확장 권고 (가정)", "시드 낱말 없는 검색어 수가 기준 미만인 유형", f"기준 {ref('TH_EXPAND')}" if gates else None),
            ("12개월 증감 (가정)", "대표 검색어의 그 전 12개월 합이 하한 이상인 유형만", f"하한 {ref('GATE_YOY')}" if gates else None),
            ("검색량 범위", "표기만 다른 검색어는 가장 큰 값 하나(하한) · 이번 분석은 하한과 상한이 같음" if not any(r["volume_lo"] != r["volume_hi"] for r in T) else "하한 기준 · 상한은 표에 병기", None),
            ("판정 뒤집힘", "없음 · 상한 기준으로 계산해도 판정과 순위가 같음" if not flips else "있음 · 상한 기준 판정 병기", None),
            ("작성 분담", "집계 · 판정은 스크립트 · 유형 이름과 분류는 분석가 해석 · 문장 검토는 독립 검토자", None)]
    appendix = [{"type": "table", "caption": "분석 기준",
                 "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                 "rows": [{"k": a, "v": b, **({"note": n} if n else {})} for a, b, n in crit]}]
    trunc_names = sorted({re.sub(r"^pool_x\d+_|\.json$|^pool$", "", p.replace(".json", "")) or "시드" for p, _, _ in trunc})
    boundary = (f"«{seed}»의 연관 검색어를 제품 유형으로 묶어 {ref_month}까지 12개월 검색량으로 하위 시장을 판정했습니다. "
                "유형 이름과 분류는 분석가 해석이며, 이 자료로는 판매 규모 · 변화 원인 · 기준월 이후 변화를 알 수 없습니다."
                + (" 연관 검색어 조회가 한도에 도달해 판정은 잠정입니다." if trunc else ""))
    lede = (f"«{seed}» 주변 유형 {ref('N_TYPES')} 가운데 {ref('N_HIDDEN')}는 시드 낱말 없이 주로 검색되는 숨은 하위 시장이고, "
            f"이 중 «{fn}»{'만' if len(ups) == 1 and ups[0] is focus else josa(fn, '이/가')} 12개월 검색량이 {ref(fc + '_YOY')}이므로, «{fn}» 전용 검색 대응을 파일럿으로 여는 것이 타당합니다 (가설)."
            if focus["yoy_12m"] != "" else
            f"«{seed}» 주변 유형 {ref('N_TYPES')} 가운데 {ref('N_HIDDEN')}는 숨은 하위 시장이므로, «{fn}» 전용 검색 대응을 파일럿으로 여는 것이 타당합니다 (가설).")
    support = [f"시드 낱말이 든 유형 «{r['type_name']}»{josa(r['type_name'], '은/는')} 시드 낱말 포함 비중 {ref(code[r['type_name']] + '_SEED')}로 하위 시장 판정입니다." for r in passing if r["submarket_type"] == SUB][:1]
    if A:
        support.append(f"속성 «{A[0]['token']}»의 논브랜드 검색량은 {ref('A1_NB')}로 크지만, 여러 유형에 붙는 조건이어서 하위 시장으로 세지 않았습니다 [추정].")
    report = {
        "meta": {"title": f"{seed} 하위 시장 유형 판정", "subtitle": f"실측 예시 · 조회일 {queried} · kr · 기준월 {ref_month}",
                 "skill": "discover-sub-markets", "version": skill_version(), "layout": "consulting",
                 "unit": "품목", "exhibit_level": "하위 시장 유형", "review": "none", "focus": [fn]},
        "thesis": {"text": thesis, "tag": "가설 기반 파일럿 · 사내 지표 검증", "points": th_points},
        "exec_summary": exec_summary,
        "basis": {"context": {"state": "예시", "note": "회사 맥락 미반영 · 스킬 기본 판정 기준"}, "rules": {"assumed": ["하위 시장 규모 기준", "숨은 하위 시장 기준(시드 낱말 포함 비중)", "확장 권고 기준", "12개월 증감 하한"], "company": []},
                  "may_change": ["유형 이름과 유형 · 속성 구분", "숨은 하위 시장 판정", "주목할 변화로 고른 유형"]},
        "boundary": boundary,
        "lede_html": f"{lede}<br><b>먼저 할 일</b> A1 · {tasks_src[0]['title']}",
        "support": support,
        "kpis": [{"fact": "N_TYPES", "label": "판정한 유형"}, {"fact": "N_HIDDEN", "label": "숨은 하위 시장"},
                 {"fact": hc + "_NB", "label": f"«{big_h['type_name']}» 논브랜드 검색량"}, {"fact": "N_KW", "label": "분석 검색어"}],
        "scope": {"collected_at": queried, "latest_month": ref_month, "gl": "kr",
                  "selection": f"시드 «{seed}»" + (f"(같은 표기 {', '.join(x for x in seed_grp['top_keywords'].split('|') if x != seed and ' ' not in x)})" if seed_grp else "")
                               + " 연관 검색어 + 유형 이름 확장 조회",
                  "missing": "검색량 미반환 검색어는 0으로 채우지 않음 · 추세 미조회 유형은 증감 비움",
                  "excluded": "관심 주제 · 구매 단계 검색(하위 시장 아님) · 미분류 한정어 검색 · 같은 검색의 중복",
                  "windows": {"최근 12개월": W["cur"], "그 전 12개월": W["prev"]}},
        "facts": facts,
        "provenance": {"calls": calls, "currency": "크레딧"},
        "sections": [
            {"kind": "summary", "title": f"«{seed}» 주변 유형 {ref('N_TYPES')} 중 {ref('N_HIDDEN')}가 숨은 하위 시장이고 «{fn}»의 증가가 두드러집니다",
             "blocks": [nb_chart, yoy_chart] + msgs + [
                 {"type": "implication", **implication}, {"type": "tasks", "items": tasks}, {"type": "risks", "items": risks},
                 {"type": "next", "steps": [" → ".join(f"{t['id']} {t['title']}" for t in tasks_src)], "questions": qs}]},
            {"kind": "structure", "title": "유형별 판정 · 12개월 증감 · 속성 수요 · 연관 검색어 구성", "fold": True,
             "blocks": [t_types, t_yoy, t_attr, t_mix]},
            {"kind": "appendix", "title": "분석 기준과 호출 기록", "blocks": appendix}]}
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", help="분석 폴더(submarkets.py types 출력이 있는 곳)")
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
