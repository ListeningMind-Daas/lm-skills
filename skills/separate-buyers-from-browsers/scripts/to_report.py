#!/usr/bin/env python3
"""저장된 구매 의도 분리 분석 폴더 → 리포트 세 문서(분석 리포트 · 전략 브리프 · 부록) 입력 report.json.

  python3 scripts/to_report.py <분석 폴더> -o report.json
  python3 scripts/render_report.py report.json -o report.html

읽는 것(분석 폴더 저장본만 · API · 네트워크 없음 · 0크레딧):
  intent_class_<품목>.csv (buyer_share.py 행 표) · report_<품목>.md 또는 buyer_signal_<품목>.md 의 채널 · 대조 줄 · ledger.json (호출 기록)
의도 구분 비중은 행 표에서 buyer_share.py 와 같은 규칙(대표 행 · 하한 / 상한 · 논브랜드 · 충돌 제외)으로 다시 계산한다.
같은 폴더면 같은 report.json 이 나온다(결정적). 문장의 숫자는 모두 사실 목록(facts)의 {{ID}} 로만 쓴다.
결론 · 실행 과제 · 후속 검증 과제는 buyer_share.py 의 답 단계(answer_step)와 같은 규칙으로 고른다.
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
import sys
from collections import defaultdict

SKILL = pathlib.Path(__file__).resolve().parents[1]
TIERS = ["buyer", "brand_nav", "browser", "owner", "resale", "unclassified"]
TIER_KO = {"buyer": "거래 의도", "brand_nav": "브랜드 이름", "browser": "탐색", "owner": "구매 후 · 보유자", "resale": "중고 · 리셀", "unclassified": "미분류"}
TC = {"buyer": "BUY", "brand_nav": "BRAND", "browser": "BRW", "owner": "OWN", "resale": "RES", "unclassified": "UNC"}


def skill_version():
    m = re.search(r'version:\s*"([^"]+)"', (SKILL / "SKILL.md").read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def josa(w, pair="을/를"):
    c = re.sub(r"[»\]]+$", "", w or "")[-1:]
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


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def call_rows(L):
    out = []
    for n, c in enumerate(L, 1):
        note = c.get("note") or ""
        if "ads_metrics" in note:
            m = re.search(r"(\d+)/(\d+)", note)
            step = "검색량 조회"
            params = f"12개월 검색량 · 클릭당 비용 · 경쟁도 · 검색어 {c.get('est')}개" + (f" · 분할 조회 {m.group(1)}/{m.group(2)}" if m else "")
            purpose = "분석 검색어 전량의 검색량" + (" · 반환 수는 표기 변형 행 포함" if (c.get("returned") or 0) > (c.get("est") or 0) else "")
        elif "2단" in note:
            step = "상세 조회"
            params = f"전체 지표 · 검색어 {c.get('est', 0) // 10 if c.get('est') else ''}개"
            purpose = "미분류 · 두 의도 표현이 함께 붙은 검색어의 검색 의도 표시 · 월별 검색량 · 반환 수는 표기 변형 행 포함"
        else:
            step, params, purpose = "기타", note, note
        out.append({"id": f"C{n}", "step": step, "at": (c.get("at") or "").replace("T", " ")[:16], "tool": "keyword_info",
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
    ic = sorted(run.glob("intent_class_*.csv"))
    if not ic:
        sys.exit(f"✗ {run}: intent_class_<품목>.csv 가 없다(buyer_share.py 출력)")
    cat = ic[0].stem.split("_", 2)[2]
    with open(ic[0], encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    _tp0 = next(iter(sorted(run.glob("intent_themes*.json"))), None)
    _AL = (json.loads(_tp0.read_text(encoding="utf-8")) if _tp0 else {}).get("channel_aliases") or {}
    alias_note = lambda nm: (f"({' · '.join(a for a in _AL[nm] if a.lower() != nm.lower())} 포함)" if nm in _AL else "")   # 같은 채널의 다른 이름
    mdp = run / f"report_{cat}.md"
    if not mdp.exists():
        mdp = run / f"buyer_signal_{cat}.md"
    md = mdp.read_text(encoding="utf-8")
    sig = (run / f"buyer_signal_{cat}.md").read_text(encoding="utf-8") if (run / f"buyer_signal_{cat}.md").exists() else md
    L = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    calls = call_rows(L)
    c1 = " · ".join(c["id"] for c in calls if c["step"] == "검색량 조회") or calls[0]["id"]   # 검색량을 나눠 부른 호출 전부
    c2 = next((c["id"] for c in calls if c["step"] == "상세 조회"), calls[-1]["id"])
    m = re.search(r"조회일:? (\d{4}-\d\d-\d\d) · 데이터 기준월:? (\d{4}-\d\d)", sig) or re.search(r"조회일 (\d{4}-\d\d-\d\d) · 데이터 기준월 (\d{4}-\d\d)", md)
    queried, ref_month = (m.group(1), m.group(2)) if m else (calls[0]["at"][:10], "")

    inscope = [r for r in rows if r["in_scope"] == "yes"]
    outside = [r for r in rows if r["in_scope"] != "yes"]
    reps = [r for r in rows if r["is_group_rep"] == "1" and r["group_volume_lo"] != ""]
    for r in reps:
        r["lo"], r["hi"] = float(r["group_volume_lo"]), float(r["group_volume_hi"])
    B = ("lo", "hi")

    def dist(sub, b):
        v = defaultdict(float)
        for r in sub:
            v[r["tier"]] += r[b]
        return v, sum(v.values())

    sh = lambda n, d: round(n / d * 100, 1) if d else 0.0
    ds = {b: {"전체": dist(reps, b), "브랜드 포함": dist([r for r in reps if r["brand"]], b), "논브랜드": dist([r for r in reps if not r["brand"]], b)} for b in B}
    strict = {b: dist([r for r in reps if not r["conflict"]], b) for b in B}

    facts = {}

    def F(fid, value, unit, label, calc, source=None, signed=False, digits=None):
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source or c1, "calc": calc,
                      **({"signed": True} if signed else {}), **({"digits": digits} if digits is not None else {})}
        return ref(fid)

    BK = {"lo": "하한", "hi": "상한"}
    for b in B:
        v, t = ds[b]["전체"]
        for tier in TIERS:
            if v[tier]:
                F(f"{TC[tier]}_{b.upper()}", sh(v[tier], t), "%", "[추정]", f"{TIER_KO[tier]} 의도 구분 그룹 검색량 ÷ 전체 그룹 검색량 × 100({BK[b]} 기준)")
        nv, nt = ds[b]["논브랜드"]
        F(f"NB_TOT_{b.upper()}", int(nt), "건", "[추정]", f"논브랜드 그룹 검색량 합(브랜드 이름이 들어간 검색을 모든 의도 구분에서 뺀 범위 · {BK[b]} 기준)")
        F(f"NB_BUY_{b.upper()}", sh(nv["buyer"], nt), "%", "[추정]", f"논브랜드 거래 의도 그룹 검색량 ÷ 논브랜드 그룹 검색량 × 100({BK[b]} 기준)")
        F(f"PLUS_{b.upper()}", sh(v["buyer"] + v["brand_nav"], t), "%", "[추정]", f"(거래 의도 + 브랜드 이름) 그룹 검색량 ÷ 전체 × 100({BK[b]} 기준)")
        sv, st = strict[b]
        F(f"STRICT_{b.upper()}", sh(sv["buyer"], st), "%", "[추정]", f"두 의도 표현이 함께 붙은 그룹을 뺀 거래 의도 비중({BK[b]} 기준)")
        F(f"CONF_{b.upper()}", sh(sum(r[b] for r in reps if r["conflict"]), t), "%", "[추정]", f"두 의도 표현이 함께 붙은 그룹 검색량 ÷ 전체 × 100({BK[b]} 기준)")
        F(f"TOT_{b.upper()}", int(t), "건", "[추정]", f"카테고리 안 그룹 검색량 합({BK[b]} · {'그룹 내 최댓값' if b == 'lo' else '그룹 내 합'})")
    F("N_GROUPS", len(reps), "개", "[추정]", "표기만 다른 검색어를 하나로 묶은 그룹 수(카테고리 안)")
    F("N_ROWS", len(inscope), "개", "[실제 데이터]", "카테고리 안 검색어 행 수")
    F("N_OUT", len(outside), "개", "[가정]", "카테고리 경계 밖으로 뺀 검색어 수")
    F("N_CONF", sum(1 for r in reps if r["conflict"]), "개", "[추정]", "두 의도 표현이 함께 걸린 그룹 수")
    F("CREDITS", sum(c["cost"] for c in calls), "크레딧", "[실제 데이터]", "이번 분석 소진(호출 비용의 합 · 호출 기록)", " · ".join(c["id"] for c in calls))
    F("N_REQ", sum(c.get("est") or 0 for c in L if "ads_metrics" in (c.get("note") or "")), "개", "[실제 데이터]", "검색량 조회에 요청한 검색어 수")

    def cpc(tier):
        pairs = [(num(r["cpc"]), r["lo"]) for r in reps if r["tier"] == tier and num(r["cpc"]) is not None]
        w = sum(x for _, x in pairs)
        return round(sum(c * x for c, x in pairs) / w, 2) if w else None
    for tier in ("buyer", "browser"):
        if cpc(tier) is not None:
            F(f"CPC_{TC[tier]}", cpc(tier), "달러", "[추정]", f"{TIER_KO[tier]} 의도 구분 검색어의 클릭당 비용을 그룹 검색량(하한)으로 가중 평균(달러)", digits=2)

    top = {t: sorted((r for r in reps if r["tier"] == t), key=lambda r: -r["lo"]) for t in TIERS}
    tv = ds["lo"]["전체"][0]
    for t, pre in (("buyer", "B"), ("browser", "W"), ("owner", "O"), ("unclassified", "U")):
        for k, r in enumerate(top[t][:3], 1):
            F(f"{pre}{k}_VOL", int(r["lo"]), "건", "[추정]", f"«{r['keyword']}» 그룹 검색량(하한)")
            F(f"{pre}{k}_SH", sh(r["lo"], tv[t]), "%", "[추정]", f"«{r['keyword']}» 그룹 검색량 ÷ {TIER_KO[t]} 의도 구분 검색량 × 100(하한)")
    brw_cmp = sum(r["lo"] for r in top["browser"] if r["intent_class"] == "비교·검토")
    F("BRW_CMP_SH", sh(brw_cmp, tv["browser"]), "%", "[추정]", "탐색 의도 구분 중 비교 · 검토 표현(추천 · 차이 등) 그룹의 검색량 비중(하한)")
    buy_ch = sum(r["lo"] for r in top["buyer"] if r["intent_class"] == "채널 지명")
    F("BUY_CH_SH", sh(buy_ch, tv["buyer"]), "%", "[추정]", "거래 의도 의도 구분 중 판매 채널 이름이 붙은 그룹의 검색량 비중(하한)")
    chm = re.search(r"채널별 몫\([^)]*\): (.+)", md)
    chans = []
    if chm:
        for k, (nm, vol, pc) in enumerate(re.findall(r"(\S+) ([\d,]+)건\((\d+)%\)", chm.group(1))[:3], 1):
            chans.append(nm)
            F(f"CH{k}_VOL", int(vol.replace(",", "")), "건", "[추정]", f"거래 의도 검색어 중 검색어에 먼저 나온 판매 채널 이름이 «{nm}»{alias_note(nm)}인 그룹의 검색량 합(하한)")
            F(f"CH{k}_SH", float(pc), "%", "[추정]", f"«{nm}»{alias_note(nm)} 채널 검색량 ÷ 거래 의도 의도 구분 검색량 × 100(하한 · 정수 반올림)", digits=0)
    lm = re.search(r"(\d+)그룹\(하한 ([\d,]+)건\)을 LM 의도 플래그로 대조한 결과는 거래 (\d+)그룹 (\d+)%", md)
    if lm:
        F("S2_N", int(lm.group(1)), "개", "[가정]", "상세 조회 대상 그룹 수(미분류 · 두 의도 표현이 함께 붙은 그룹 중 검색량 상위 · 요청 50개 검색어가 표기 그룹으로 합쳐진 수)", c2)
        F("S2_VOL", int(lm.group(2).replace(",", "")), "건", "[추정]", "상세 조회 대상 그룹의 검색량 합(하한)", c2)
        F("S2_BUY_N", int(lm.group(3)), "개", "[실제 데이터]", "상세 조회 대상 중 검색 의도 플래그가 «거래»인 그룹 수(플래그 중복 가능)", c2)
        F("S2_BUY_SH", float(lm.group(4)), "%", "[추정]", "검색 의도 플래그가 «거래»인 상세 조회 대상 그룹의 검색량 ÷ 상세 조회 대상 검색량 × 100", c2)

    # ── 답 단계 — buyer_share.py answer_step 과 같은 규칙
    buy, brw = top["buyer"], top["browser"]
    _tp = next(iter(sorted(run.glob("intent_themes*.json"))), None)
    _BR = re.compile("|".join(th["pattern"] for th in (json.loads(_tp.read_text(encoding="utf-8")) if _tp else {}).get("themes", []) if th.get("tier") == "browser") or "$^")
    buy_pure = [r for r in buy if not _BR.search(r["canonical"])] or buy   # 광고 대상 · 인계 항목은 추천 · 비교 표현이 붙지 않은 거래 검색어로
    nb_focus = facts["NB_BUY_LO"]["value"] > facts["BUY_LO"]["value"]
    buy_ad = ([r for r in buy_pure if not r["brand"]] or buy_pure) if nb_focus else buy_pure   # A1 대상 = 함의와 같은 집합(논브랜드면 브랜드 이름이 붙은 검색어 제외)
    brw_c = [r for r in brw if r["intent_class"] == "비교·검토"] or brw                      # A2 대상 = 비교 콘텐츠에 맞는 비교 · 검토 표현
    thesis = "거래 의도 상위 검색어에 구매 전환형 광고 · 안내를 파일럿합니다." if buy else "거래 의도 검색이 없어 탐색 검색 대응 콘텐츠부터 파일럿합니다."
    tasks_src = []
    if buy:
        tasks_src.append({"id": "A1", "title": "거래 의도 상위 검색어 전환형 광고 파일럿", "kw": [r["keyword"] for r in buy_ad[:10]], "what": "판매 채널마다 광고 그룹을 나누고 채널별 안내 페이지로 연결",
                          "scope": f"거래 의도 상위 순 {min(len(buy_ad), 10)}개 · 추천 · 비교 표현이 붙은 검색어 제외" + (" · 브랜드 이름이 붙은 검색어 제외" if nb_focus else "") + " · 상위 검색어 그림과 다를 수 있음",
                          "why": f"논브랜드 안 거래 의도 비중 {ref('NB_BUY_LO')} · «{buy[0]['keyword']}» {ref('B1_VOL')}",
                          "metric": "전환율 · 클릭당 비용(CPC)", "baseline": f"참고 값 가중 CPC {ref('CPC_BUY')}(데이터 제공처가 달러로 제공하는 검색량 가중 평균 · 확대 · 중단 판단은 사내 광고 평균 기준)" if "CPC_BUY" in facts else "",
                          "expand": "전환율이 기존 검색 광고 평균 이상인 경우 단계적 확대", "stop": "CPC가 사내 검색 광고 평균을 넘고 전환이 없는 경우 현행으로 원복"})
    if brw:
        tasks_src.append({"id": f"A{len(tasks_src) + 1}", "title": "탐색 상위 검색어 비교 콘텐츠 파일럿", "kw": [r["keyword"] for r in brw_c[:10]], "what": "비교 · 검토 검색어마다 제품 비교표와 선택 기준을 담은 콘텐츠 작성",
                          "scope": f"탐색 상위 순 {min(len(brw_c), 10)}개 · 비교 · 검토 표현이 붙은 검색어만",
                          "why": f"탐색 비중 {ref('BRW_LO')} · «{brw[0]['keyword']}» {ref('W1_VOL')} · 비교 · 검토 표현 {ref('BRW_CMP_SH')}",
                          "metric": "콘텐츠 유입 · 상세 페이지 이동", "baseline": "",
                          "expand": "유입 대비 상세 페이지 이동이 사이트 평균 이상인 경우 단계적 확대",
                          "stop": "유입 대비 상세 페이지 이동이 사이트 평균 미만인 경우 현행으로 원복"})
    tid = {("buy" if "거래" in t["title"] else "brw"): t["id"] for t in tasks_src}
    a1, a2 = tid.get("buy"), tid.get("brw")
    tasks = [{"id": t["id"], "title": t["title"], "owner": f"{n}순위 · 검색 광고 · 콘텐츠 담당(제안)", "why": t["why"],
              "lines": [{"label": "선정 기준", "html": t["scope"]}, {"label": "무엇을", "html": t["what"]}],
              "kpi": {"metric": t["metric"], "baseline": t["baseline"], "rule": f"확대: {t['expand']} · 중단: {t['stop']}"},
              "keywords": t["kw"]} for n, t in enumerate(tasks_src, 1)]
    situation = [f"거래 의도 검색 비중 하한 기준 {ref('BUY_LO')} · 상한 기준 {ref('BUY_HI')}",
                 f"논브랜드 안 거래 의도 비중 하한 기준 {ref('NB_BUY_LO')}", f"탐색 검색 비중 하한 기준 {ref('BRW_LO')}"]
    risk_n = ["검색량 기준 근사, 실제 구매 · 전환 미반영"]
    if "UNC_LO" in facts:
        risk_n.append(f"미분류 비중 하한 기준 {ref('UNC_LO')}")
    if facts["CONF_LO"]["value"]:
        risk_n.append(f"두 의도 표현이 함께 붙어 판정이 갈리는 검색 비중 하한 기준 {ref('CONF_LO')}")
    exec_summary = {"situation": situation, "action": [f"{t['id']} {t['title']}" for t in tasks_src][:3] or ["실행 과제 없음 · 후속 검증 과제 우선"], "risks": risk_n[:3]}
    qs = [{"q": "탐색 검색 뒤 **어디서 이탈**합니까?", "how": "탐색 상위 검색어를 출발점으로 검색 경로를 조회해 경쟁 브랜드 이탈 지점 확인",
           "cost": "크레딧 소요 · 연계 스킬 견적 기준", "skill": "find-journey-leaks",
           "pass": [{"label": "탐색 상위 검색어", "value": " · ".join(r["keyword"] for r in brw_c[:3])}, {"label": "국가", "value": "kr"}],
           "branches": ([{"if": "이탈 지점이 모이면", "then": f"{a2} 적용 대상을 그 지점으로 재설정"}, {"if": "흩어지면", "then": f"{a2} 유지"}] if a2 else
                        [{"if": "이탈 지점이 모이면", "then": "탐색 대응 과제 추가"}, {"if": "흩어지면", "then": "과제 추가 없음"}])}]
    qs = [{"q": "거래 의도 검색어로 **광고 그룹**이 성립합니까?", "how": "거래 의도 검색어를 상품 · 채널별로 묶어 검색 광고 초안 작성",
           "cost": "크레딧 소요 · 연계 스킬 견적 기준", "skill": "draft-search-campaigns",
           "pass": [{"label": "거래 의도 상위 검색어", "value": " · ".join(r["keyword"] for r in buy_ad[:3])}, {"label": "국가", "value": "kr"}],
           "branches": ([{"if": "성립하면", "then": f"{a1} 단계적 확대"}, {"if": "성립하지 않으면", "then": f"{a1} 적용 대상 재설정"}] if a1 else
                        [{"if": "성립하면", "then": "전환형 광고 과제 추가"}, {"if": "성립하지 않으면", "then": "과제 추가 없음"}])}] + qs   # 실행 순서(A1 → A2)와 같은 순서

    # ── 메시지 · 대표 검색어(발견이 가리키는 검색을 보인다 · 발견끼리 겹치지 않게)
    tp = next(iter(sorted(run.glob("intent_themes*.json"))), None)
    themes = json.loads(tp.read_text(encoding="utf-8")) if tp else {}
    BROWSE = re.compile("|".join(th["pattern"] for th in themes.get("themes", []) if th.get("tier") == "browser") or "$^")
    ex2 = []
    ALIASES = themes.get("channel_aliases") or {}      # 같은 판매 채널의 다른 이름(PX = px · 군마트)
    for nm in chans:                                   # 채널마다 1위 · 추천 · 비교 같은 탐색 표현이 붙은 검색은 빼고
        hit = next((r["keyword"] for r in buy if r["intent_class"] == "채널 지명" and any(a in r["canonical"] for a in ALIASES.get(nm, [nm.lower()])) and not BROWSE.search(r["canonical"])), None)
        if hit and hit not in ex2:
            ex2.append(hit)
    ex1 = [r["keyword"] for r in buy if not r["brand"] and r["keyword"] not in ex2 and not BROWSE.search(r["canonical"])][:3]
    msgs = [{"type": "message", "id": "M1",
             "head": fit(45, f"거래 의도 검색은 전체의 {ref('BUY_LO')}, 논브랜드 안에서는 {ref('NB_BUY_LO')}입니다", "거래 의도 검색은 논브랜드 안에서 더 큽니다"),
             "points": [f"거래 의도가 드러난 검색은 표기 변형을 한 번만 센 하한 기준 {ref('BUY_LO')} · 따로 센 상한 기준 {ref('BUY_HI')}입니다 [추정].",
                        f"브랜드를 정하지 않은 검색 안에서는 하한 기준 {ref('NB_BUY_LO')} · 상한 기준 {ref('NB_BUY_HI')}입니다 [추정].",
                        f"브랜드 이름만 찾는 검색이 하한 기준 {ref('BRAND_LO')}이며 기본값에서는 거래로 세지 않습니다 [가정]."],
             "so_what": "브랜드 이름 검색이 커서 전체 비중은 작지만 논브랜드에서는 커지므로 (해석), A1의 적용 대상은 논브랜드 거래 검색어로 정합니다 (가설)" if nb_focus else
                        "거래 의도 비중이 전체 기준에서 더 크므로 (해석), A1의 적용 대상은 거래 의도 상위 검색어 전체로 정합니다 (가설)",
             "strength": "중간", "note": "하한 · 상한 두 계산 · 검색량 기준 근사", "examples": ex1}]
    if buy and chans:
        msgs.append({"type": "message", "id": "M2",
                     "head": fit(45, f"거래 의도 검색은 «{chans[0]}» 등 판매 채널 이름이 붙은 검색이 이끕니다", "거래 의도 검색은 판매 채널 이름이 이끕니다"),
                     "points": [f"거래 의도 검색량 중 판매 채널 이름이 붙은 검색이 {ref('BUY_CH_SH')}입니다 [추정].",
                                f"채널별로는 «{chans[0]}»{alias_note(chans[0])} {ref('CH1_VOL')}({ref('CH1_SH')})" + (f", «{chans[1]}»{alias_note(chans[1])} {ref('CH2_VOL')}({ref('CH2_SH')})" if len(chans) > 1 else "") + "입니다 [추정].",
                                f"가장 큰 검색어는 «{buy[0]['keyword']}» {ref('B1_VOL')}입니다 [추정]."],
                     "so_what": "사려는 검색이 파는 곳을 정한 채 나오므로 (해석), A1 적용 대상은 채널 이름이 붙은 검색어부터 정합니다 (가설)",
                     "strength": "중간", "note": "검색어에 먼저 나온 채널 이름 기준 · «올리브영 선크림 추천»처럼 추천 · 비교 표현이 함께 붙은 검색어도 분류 순서에 따라 거래로 셈 [가정]",
                     "examples": ex2})
    if brw:
        msgs.append({"type": "message", "id": f"M{len(msgs) + 1}",
                     "head": fit(45, f"탐색 검색은 «{brw[0]['keyword']}» 같은 추천 · 비교 검색이 대부분입니다" if facts["BRW_CMP_SH"]["value"] >= 50 else f"탐색 검색 1위는 «{brw[0]['keyword']}»입니다",
                                 "탐색 검색 1위 검색어가 따로 있습니다"),
                     "points": [f"탐색 검색 비중은 하한 기준 {ref('BRW_LO')}입니다 [추정].",
                                f"«{brw[0]['keyword']}»{josa(brw[0]['keyword'], '이/가')} {ref('W1_VOL')}이며 탐색 검색량의 {ref('W1_SH')}를 차지합니다 [추정].",
                                f"탐색 검색량 중 추천 · 차이 같은 비교 · 검토 표현이 {ref('BRW_CMP_SH')}입니다 [추정]."],
                     "so_what": "비교 · 선택 단계의 검색이 비교 표현에 모이므로 (해석), A2는 비교 콘텐츠로 만듭니다 (가설)",
                     "strength": "중간", "note": "", "examples": [r["keyword"] for r in brw[:3]]})
    unc = top["unclassified"]
    if "UNC_LO" in facts and "S2_N" in facts and unc:
        msgs.append({"type": "message", "id": f"M{len(msgs) + 1}",
                     "head": fit(45, f"규칙으로 판정하지 못한 검색이 검색량의 {ref('UNC_LO')}이고 일부는 거래로 읽힙니다", "규칙으로 판정하지 못한 검색이 큽니다"),
                     "points": [f"규칙으로 판정하지 못한 검색(«{unc[0]['keyword']}» 등)은 검색량의 하한 기준 {ref('UNC_LO')} · 상한 기준 {ref('UNC_HI')}입니다 [추정].",
                                f"규칙으로 판정하지 못한 검색과 두 의도 표현이 함께 붙은 검색 중 검색량 상위 {ref('S2_N')}를 데이터 제공처의 검색 의도 표시와 대조하면 «거래» 표시가 붙은 그룹이 검색량의 {ref('S2_BUY_SH')}입니다(한 그룹에 표시가 여럿일 수 있음) [추정].",
                                "같은 그룹 안에서도 표기에 따라 표시가 갈려 거래 의도에 그대로 더하지 않았습니다."],
                     "so_what": "거래 의도 비중은 명시적 거래 표현 기준의 값이므로 (해석), 과제 규모는 하한 값으로 잡습니다 (가설)",
                     "strength": "낮음", "note": "데이터 제공처의 검색 의도 표시는 참고 값", "examples": ([r["keyword"] for r in unc if "거래" in (r.get("lm_reading") or "")][:3] or [r["keyword"] for r in unc[:3]])})
    msgs = msgs[:4]
    for m in msgs:                                     # 전략적 함의도 완결된 문장으로 닫는다
        if m.get("so_what") and not m["so_what"].endswith("."):
            m["so_what"] += "."
    implication = {"html": "이 결과는 검색에 드러난 거래 · 탐색 의도의 크기만 보인 것이므로, 과제의 확대 여부는 사내 광고 전환율과 콘텐츠 유입 지표로 정하기를 권합니다.",
                   "unreviewed": ["실제 구매 · 전환율 · 매출", "채널별 판매 실적", "광고 집행 이력", "규칙으로 판정하지 못한 검색의 실제 의도"]}
    flips = [ln.strip("- ⚠").strip() for ln in sig.splitlines() if ln.startswith("- ⚠ 의도 구분 순서")]
    risks = ["검색은 구매가 아닙니다. 거래 의도 비중은 구매자 비중이 아니라 파는 곳 · 가격 · 구매 표현이 붙은 검색의 비중입니다.",
             "의도 분류는 표현 사전 기준의 판정이며 분류 순서 · 카테고리 경계는 가정입니다.",
             f"규칙으로 판정하지 못한 검색이 검색량의 하한 기준 {ref('UNC_LO')}여서 거래 의도 비중이 낮게 잡혔을 수 있습니다." if "UNC_LO" in facts else "",
             "표기만 다른 검색을 모두 따로 세면(상한) 탐색과 거래 의도의 순위가 바뀝니다." if any("탐색 > 거래" in f or "거래 의도 > 탐색" in f for f in flips) else "",
             "클릭당 비용은 광고주 경쟁의 결과라 참고 값으로만 싣고 의도 판정에 쓰지 않습니다."]
    risks = [x for x in risks if x]

    # ── 그림 · 표
    order = [t for t in TIERS if ds["lo"]["전체"][0][t]]
    t_chart = {"type": "chart", "chart": "bar", "meta": {
        "title": "의도 구분별 검색량", "takeaway": "막대 = 의도 구분별 그룹 검색량(하한) · 비중은 표 «의도 구분별 검색량 비중»",
        "period": f"기준월 {ref_month}까지 12개월", "unit": "건(12개월 합 · 하한)", "method": "표기만 다른 검색어를 그룹으로 묶고 그룹 내 최댓값으로 센 검색량을 의도 구분별로 합산",
        "source": "검색량 조회 응답(호출 기록 참고)", "limits": "검색량 기준 근사 · 구매 아님 · 의도 분류는 표현 사전 판정"},
        "data": {"labels": [TIER_KO[t] for t in order], "values": [int(ds["lo"]["전체"][0][t]) for t in order], "value_unit": "건"}}
    b_chart = {"type": "chart", "chart": "bar", "meta": {
        "title": "거래 의도 상위 검색어", "takeaway": "막대 = 거래 의도 의도 구분 상위 검색어의 그룹 검색량(하한)",
        "period": f"기준월 {ref_month}까지 12개월", "unit": "건(12개월 합 · 하한)", "method": "거래 의도 의도 구분 그룹을 검색량(하한) 순으로 상위 10개",
        "source": "검색량 조회 응답", "limits": "검색량 기준 근사 · 채널 이름은 거래 의도 표현으로 판정 [가정] · 채널 이름과 추천 · 비교 표현이 함께 붙은 검색어도 분류 순서에 따라 거래로 셈 [가정]"},
        "data": {"labels": [r["keyword"] for r in buy[:10]], "values": [int(r["lo"]) for r in buy[:10]], "value_unit": "건"}}

    def tier_table():
        cols = [{"key": "t", "label": "의도 구분"}] + [{"key": f"{k}{b}", "label": f"{nm} {BK[b]} %", "num": True} for k, nm in (("a", "전체"), ("n", "논브랜드")) for b in B]
        rs = []
        for t in TIERS:
            r = {"t": TIER_KO[t]}
            for k, sc in (("a", "전체"), ("n", "논브랜드")):
                for b in B:
                    v, tt = ds[b][sc]
                    r[f"{k}{b}"] = sh(v[t], tt)
            rs.append(r)
        return {"type": "table", "caption": "의도 구분별 검색량 비중", "columns": cols, "rows": rs,
                "meta": {"period": f"기준월 {ref_month}까지 12개월", "unit": "%", "method": "하한 = 그룹 내 최댓값 · 상한 = 그룹 내 합 · 각자의 분모로 계산한 두 값",
                         "source": "검색량 조회 응답", "limits": "하한 · 상한은 범위가 아니라 두 계산 · 상한은 표기 변형을 따로 세어 분모도 커지므로, 표기 변형이 적은 구분은 상한 비중이 하한보다 작을 수 있음 · 검색량 기준 근사"}}

    def kw_table(t, cap):
        return {"type": "table", "caption": cap,
                "columns": [{"key": "k", "label": "검색어"}, {"key": "c", "label": "의도 표현"}, {"key": "lo", "label": "검색량 하한(건)", "num": True},
                            {"key": "hi", "label": "검색량 상한(건)", "num": True}, {"key": "s", "label": "의도 구분 내 비중 %", "num": True}, {"key": "lm", "label": "의도 플래그"}],
                "rows": [{"k": r["keyword"], "c": r["intent_class"].replace("채널 지명", "판매 채널 이름").replace("미분류·헤드", "미분류").replace("·", " · "), "lo": int(r["lo"]), "hi": int(r["hi"]), "s": sh(r["lo"], tv[t]),
                          "lm": r["lm_reading"] or "조회 안 함"} for r in top[t][:10]],
                "meta": {"period": f"기준월 {ref_month}까지 12개월", "unit": "건 · %", "method": "의도 구분 그룹을 검색량(하한) 순으로 상위 10개 · 의도 플래그는 상세 조회 대상만",
                         "source": "검색량 · 상세 조회 응답", "limits": "의도 표현은 표현 사전 판정 [추정] · 의도 플래그는 참고 값"}}
    struct = [tier_table(), kw_table("buyer", "거래 의도 상위 검색어"), kw_table("browser", "탐색 상위 검색어"),
              kw_table("owner", "구매 후 상위 검색어"), kw_table("unclassified", "미분류 상위 검색어")]
    crit = [("데이터 기준월", f"{ref_month} · 조회일 {queried}", None),
            ("검색량", f"기준월 {ref_month}까지 12개월 합 · 단위 건", None),
            ("«살 사람»의 정의", "파는 곳 · 가격 · 구매 표현이 붙은 검색(거래 의도) · 실제 구매자 아님", None),
            ("집계 단위", "표기만 다른 검색어를 그룹으로 묶음 · 하한 = 그룹 내 최댓값 · 상한 = 그룹 내 합", f"그룹 {ref('N_GROUPS')} · 행 {ref('N_ROWS')}"),
            ("카테고리 경계 (가정)", "얼굴 · 바디 자외선 차단 제품 · 태닝용 · 먹는 자외선 차단은 제외", f"제외 {ref('N_OUT')}"),
            ("브랜드 이름 검색 (가정)", "브랜드 이름만 있는 검색은 의도가 섞여 기본값에서 거래로 세지 않음", f"포함 시 하한 {ref('PLUS_LO')}"),
            ("두 의도 표현이 함께 붙은 검색", "두 의도 표현이 함께 붙은 그룹 · 이 그룹을 뺀 거래 의도 비중을 함께 계산", f"해당 그룹 {ref('N_CONF')} · 뺀 경우 하한 {ref('STRICT_LO')}"),
            ("논브랜드 범위", "브랜드 이름이 들어간 검색을 모든 의도 구분에서 뺀 범위 · 논브랜드 비중의 분모", f"논브랜드 그룹 검색량 하한 {ref('NB_TOT_LO')}"),
            ("상세 조회 (가정)", "미분류 · 두 의도 표현이 함께 붙은 그룹 중 검색량 상위만 조회 · 규칙 분류를 덮어쓰지 않음", f"대상 {ref('S2_N')}" if "S2_N" in facts else None),
            ("작성 분담", "집계는 스크립트 · 표현 사전은 분석가 작성 · 문장 검토는 독립 검토자", None)]
    appendix = [{"type": "table", "caption": "분석 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                 "rows": [{"k": a_, "v": b_, **({"note": n_} if n_ else {})} for a_, b_, n_ in crit]}]
    boundary = (f"«{cat}» 검색어를 거래 의도 · 브랜드 이름 · 탐색 · 구매 후 · 미분류로 나눠 {ref_month}까지 12개월 검색량 비중을 집계했습니다. "
                "«살 사람»은 거래 표현이 붙은 검색이며, 이 자료로는 구매자 수 · 전환율 · 매출을 알 수 없습니다.")
    lede = (f"«{cat}» 검색 중 거래 의도가 드러난 검색은 하한 기준 {ref('BUY_LO')}이고 논브랜드 안에서는 {ref('NB_BUY_LO')}이므로, "
            "거래 의도 상위 검색어에 구매 전환형 광고 · 안내를 파일럿하는 것이 타당합니다 (가설).")
    support = [f"거래 의도 검색량 중 판매 채널 이름이 붙은 검색이 {ref('BUY_CH_SH')}입니다 [추정].",
               f"탐색 검색은 하한 기준 {ref('BRW_LO')}이고 1위는 «{brw[0]['keyword']}»입니다." if brw else ""]
    support = [s for s in support if s]
    report = {
        "meta": {"title": f"{cat} 구매 의도 분리", "subtitle": f"실측 예시 · 조회일 {queried} · kr · 기준월 {ref_month}",
                 "skill": "separate-buyers-from-browsers", "version": skill_version(), "layout": "consulting",
                 "unit": "품목", "exhibit_level": "의도 의도 구분", "review": "none",
                 "focus": ["논브랜드 안 거래 의도 비중" if nb_focus else "거래 의도 검색 비중"]},
        "thesis": {"text": thesis, "tag": "검색량 기준 근사 · 사내 전환 지표 검증", "points": [msgs[0]["points"][0], msgs[0]["points"][1]] + support[:1]},
        "exec_summary": exec_summary,
        "basis": {"context": {"state": "예시", "note": "회사 맥락 미반영 · 스킬 기본 의도 사전과 분류 순서"},
                  "rules": {"assumed": ["분류 순서(중고 · 구매 후 · 채널 · 가격 · 비교 · 정보)", "카테고리 경계", "다이소처럼 자체 상품을 파는 곳은 판매 채널이 아니라 브랜드로 셈", "브랜드 이름 검색을 거래에서 뺀 기본값"], "company": []},
                  "may_change": ["의도 표현 사전", "브랜드 사전", "거래 의도 비중"]},
        "boundary": boundary,
        "lede_html": f"{lede}<br><b>먼저 할 일</b> A1 · {tasks_src[0]['title'] if tasks_src else '후속 검증 과제'}",
        "support": support,
        "kpis": [{"fact": "BUY_LO", "label": "거래 의도 비중(하한)"}, {"fact": "NB_BUY_LO", "label": "논브랜드 안 거래 의도(하한)"},
                 {"fact": "BRW_LO", "label": "탐색 비중(하한)"}, {"fact": "UNC_LO", "label": "미분류(하한)"}],
        "scope": {"collected_at": queried, "latest_month": ref_month, "gl": "kr",
                  "selection": f"시장 지도 분석에서 만든 선크림 검색어 목록 전량(요청 {facts['N_REQ']['value']:,}개)",
                  "missing": "검색량 미반환 · 결측 그룹은 분모에서 제외(이번 분석 0개)",
                  "excluded": "카테고리 밖(태닝용 · 먹는 자외선 차단) · 같은 검색의 중복은 한 번만",
                  "windows": {"검색량": f"기준월 {ref_month}까지 12개월"}},
        "facts": facts,
        "provenance": {"calls": calls, "currency": "크레딧"},
        "sections": [
            {"kind": "summary", "title": "선크림 검색 중 거래 의도는 작고 논브랜드 안에서 커집니다" if nb_focus else f"«{cat}» 검색의 의도 의도 구분 구성",
             "blocks": [t_chart, b_chart] + msgs + [
                 {"type": "implication", **implication}, {"type": "tasks", "items": tasks}, {"type": "risks", "items": risks},
                 {"type": "next", "steps": [" → ".join(f"{t['id']} {t['title']}" for t in tasks_src)], "questions": qs}]},
            {"kind": "structure", "title": "의도 구분별 비중 · 의도 구분별 상위 검색어", "fold": True, "blocks": struct},
            {"kind": "appendix", "title": "분석 기준과 호출 기록", "blocks": appendix}]}
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", help="분석 폴더(buyer_share.py 출력이 있는 곳)")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--review", choices=["none", "PASS"], default="none", help="문장을 쓰지 않은 검토자의 판정(PASS 일 때만)")
    a = ap.parse_args()
    r = build(a.run)
    attach_metrics(r)
    r["meta"]["review"] = a.review
    s = json.dumps(r, ensure_ascii=False, indent=1).replace("거래 의도 의도 구분", "거래 의도 구분").replace("검색 의도 플래그", "데이터 제공처의 검색 의도 표시").replace("의도 의도 구분", "의도 구분").replace("의도 플래그", "검색 의도 표시").replace("거래 플래그", "거래 표시").replace("플래그 중복", "표시 중복")
    pathlib.Path(a.out).write_text(s + "\n", encoding="utf-8")
    print(f"report.json · 사실 {len(r['facts'])}개 · 호출 {len(r['provenance']['calls'])}건 → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
