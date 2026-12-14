#!/usr/bin/env python3
"""저장된 실행 폴더 → 리포트 세 문서(분석 리포트 · 전략 브리프 · 부록)의 입력 report.json.

  python3 to_report.py <실행 폴더> -o report.json [--review PASS --review-note "…" --review-date 2026-12-14]
  python3 render_report.py report.json -o report.html

읽는 것(저장본만 · API 호출 없음 · 0크레딧):
  intent_layers_<제목>.csv     (intent_layers.py report 출력 · 묶음 대표 행으로 분포를 다시 센다)
  intent_summary_<제목>.md     (미반환 검색어 수 · 상류 보강 판정 줄)
  seeds.json · ledger.json     (시드 · 호출 기록 · 이번 분석 크레딧 — 계정의 월간 누적은 쓰지 않는다)
같은 폴더를 다시 넣으면 같은 report.json 이 나온다(정렬 · 반올림 고정).

숫자는 모두 facts 에 계산 근거와 함께 넣고, 문장은 {{ID}} 로만 부른다. 핵심 판단 · 후속 검증 질문은
intent_layers.py 의 답 단계(answer_step)와 같은 규칙으로 고른다(브랜드 없는 검색의 1위 층 · 연계 스킬).
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
import sys
from collections import defaultdict

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import intent_layers as il  # noqa: E402  답 단계 규칙을 그대로 쓴다

SKILL = "decode-search-intent"
UNC = il.UNCLASSIFIED
# 층 화면 이름 — 사전 층 이름(L1 니즈 …)의 업무 말
LAYER_NAME = {"L1": "니즈", "L2": "목표", "L3": "제품 유형", "L4": "제품 라인", "L5": "브랜드"}
LAYER_DESC = {"L1": "불편 · 고민을 말하는 검색", "L2": "원하는 결과 · 사용 상황을 말하는 검색", "L3": "제품 유형을 찾는 검색",
              "L4": "제품 라인 이름을 찾는 검색", "L5": "브랜드 이름을 찾는 검색"}
STAGE_CODE = {"구매": "BUY", "비교": "CMP", "탐색": "EXP", UNC: "UNC"}


def version() -> str:
    m = re.search(r'version:\s*"([^"]+)"', (HERE.parent / "SKILL.md").read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def code(layer: str) -> str:
    return layer.split()[0] if layer and layer[:1] == "L" else "UNC"


def lname(layer: str) -> str:
    return LAYER_NAME.get(code(layer), "미분류")


def words(t: str) -> str:
    """답 단계 문구의 작업 말 → 리포트 화면 말."""
    return str(t or "").replace("상류 보강 조회", "추가 시드 조회").replace("논브랜드", "브랜드 없는")


def dist(key, subset):
    """intent_layers.cmd_report 의 dist 와 같은 계산 — 구분별 (묶음 수, 하한, 상한, 하한 비중, 상한 비중, 하한 순위, 상한 순위)."""
    t_lo = sum(r["_vol"] for r in subset) or 1
    t_hi = sum(r["_hi"] for r in subset) or 1
    lo, hi, cnt = defaultdict(float), defaultdict(float), defaultdict(int)
    for r in subset:
        lo[r[key]] += r["_vol"]; hi[r[key]] += r["_hi"]; cnt[r[key]] += 1
    order_lo = sorted(lo, key=lambda k: (-lo[k], k))
    rank_hi = {k: i for i, k in enumerate(sorted(hi, key=lambda k: (-hi[k], k)), 1)}
    return {k: (cnt[k], lo[k], hi[k], lo[k] / t_lo, hi[k] / t_hi, i, rank_hi[k]) for i, k in enumerate(order_lo, 1)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", help="실행 폴더")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--review", default="미검토", help="독립 검토 판정(PASS · REVISE · 미검토)")
    ap.add_argument("--review-note", default="")
    ap.add_argument("--review-date", default="")
    a = ap.parse_args(argv)
    run = pathlib.Path(a.run)

    csv_p = sorted(run.glob("intent_layers_*.csv"))[0]
    title = csv_p.stem[len("intent_layers_"):]
    rows = list(csv.DictReader(csv_p.open(encoding="utf-8-sig")))
    for r in rows:
        r["_vol"] = float(r["group_volume_lo"] or 0)
        r["_hi"] = float(r["group_volume_hi"] or 0)
    summ = (run / f"intent_summary_{title}.md")
    summ_txt = summ.read_text(encoding="utf-8") if summ.is_file() else ""
    seeds = json.loads((run / "seeds.json").read_text(encoding="utf-8"))
    ledger = json.loads((run / "ledger.json").read_text(encoding="utf-8"))

    reps = [r for r in rows if r["is_group_representative"] == "Y"]
    nonbrand = [r for r in reps if not r["brand"]]
    da, dn = dist("layer", reps), dist("layer", nonbrand)
    sa, sn = dist("stage", reps), dist("stage", nonbrand)
    grp_lo, grp_hi = sum(r["_vol"] for r in reps), sum(r["_hi"] for r in reps)
    refm = rows[0]["data_ref_month"]
    queried = rows[0]["queried_at"] or ledger[0]["at"][:10]

    # ── 호출 기록 (원장 순서 = C1…) ────────────────────────────────────
    calls, if_calls = [], []
    for i, e in enumerate(ledger, 1):
        ep, note = e.get("endpoint") or "", e.get("note") or ""
        cid = f"C{i}"
        if ep.startswith("intent_finder"):
            seed = re.search(r"시드\s+(\S+)", note).group(1).replace("_", " ")
            lim = int(re.search(r"limit\s*(\d+)", note).group(1))
            if_calls.append((cid, seed, lim, e.get("returned")))
            calls.append({"id": cid, "step": "확장", "at": e["at"].replace("T", " ")[:16], "tool": "intent_finder",
                          "params": f"시드 {seed} · 국가 kr · 반환 상한 {lim}개 · 검색량 순",
                          "purpose": "시드의 연관 검색어로 분석 대상 확대", "returned": e.get("returned"), "cost": e.get("cost"),
                          "raw": e.get("out"), "data_through": None, "status": "ok"})
        else:
            stage1 = "1단" in note
            n = re.search(r"[UK]=(\d+)", note)
            calls.append({"id": cid, "step": "1차 검색량" if stage1 else "월별 · 의도 조회", "at": e["at"].replace("T", " ")[:16],
                          "tool": "keyword_info",
                          "params": (f"12개월 검색량 요약 조회 · 국가 kr · 검색어 {n.group(1)}개" if stage1
                                     else f"월별 검색량 · 검색 의도 · 성 · 연령 조회 · 국가 kr · 검색어 {n.group(1)}개"),
                          "purpose": ("연관 검색어 전체의 12개월 검색량" if stage1 else "층 · 단계별 대표 묶음의 의도 구분과 기준월"),
                          "returned": e.get("returned"), "cost": e.get("cost"), "raw": e.get("out"),
                          "data_through": None if stage1 else refm, "status": "ok"})
    c_ki1 = next((c["id"] for c in calls if c["step"] == "1차 검색량"), calls[-1]["id"])
    c_all = calls[-1]["id"]
    truncated = sum(1 for _, _, lim, n in if_calls if n is not None and n >= lim)
    m = re.search(r"미반환 \[데이터 공백\]: 1단 (\d+)개.*?2단 (\d+)개", summ_txt)
    missing = int(m.group(1)) + int(m.group(2)) if m else 0
    agree = [r for r in reps if r["stage_api_agree"] in ("Y", "N")]
    agree_rate = (sum(1 for r in agree if r["stage_api_agree"] == "Y") / len(agree)) if agree else None
    unc = sum(r["_vol"] for r in reps if r["layer"] == UNC) / (grp_lo or 1)
    flips = []
    for t_, (x, y) in (("의도 층", (da, dn)), ("구매 단계", (sa, sn))):
        for scope, dd in (("전체", x), ("브랜드 없는 검색", y)):
            if any(v[5] != v[6] for v in dd.values()):
                flips.append(f"{t_}·{scope}")
    ans = il.answer_step({"layer": (da, dn), "stage": (sa, sn)}, truncated, unc, flips, agree, agree_rate, [None] * missing)

    facts, metrics = {}, {}

    def F(fid, value, unit, lab, src, calc, metric, digits=None):
        facts[fid] = {"value": value, "unit": unit, "label": lab, "source": src, "calc": calc, "metric": metric}
        if digits is not None:
            facts[fid]["digits"] = digits
        return "{{" + fid + "}}"

    def M(mid, name, kind, formula, unit, source=None, inputs=None, threshold=None, note=None):
        metrics[mid] = {k: v for k, v in (("id", mid), ("name", name), ("kind", kind), ("source", source), ("inputs", inputs),
                                          ("formula", formula), ("unit", unit), ("threshold", threshold), ("note", note)) if v not in (None, [])}

    M("vol12", "검색어 12개월 검색량", "원값", "응답 값 그대로(데이터 기준월로 끝나는 12개월 합 · 구글 · 네이버 합)", "건",
      source="검색량 조회 → 12개월 검색량", note="리포트에 낱개로 싣지 않음")
    M("grp_vol", "표기 묶음 검색량", "집계", "표기만 다른 검색어 묶음의 가장 큰 값(하한) 또는 합(상한)", "건", inputs=["vol12"])
    M("share", "층 · 단계별 검색량 비중", "파생", "그 층(단계) 묶음 검색량 합 ÷ 대상 묶음 검색량 합 × 100(하한은 하한끼리 · 상한은 상한끼리)",
      "%", inputs=["grp_vol"], note="대상 = 전체 묶음 또는 브랜드 없는 묶음")
    M("incl", "층 포함률(시드 표현 제외)", "파생", "시드에 든 표현을 빼고도 그 층 표현이 들어간 묶음 검색량 합 ÷ 전체 묶음 검색량 합(하한) × 100",
      "%", inputs=["grp_vol"])
    M("agree", "단계 판정과 의도 구분 일치율", "파생", "단계 판정과 같은 의도 구분(탐색 = 정보 · 비교 = 비교 · 구매 = 거래)이 켜진 묶음 수 ÷ 대조 묶음 수 × 100",
      "%", inputs=["grp_vol"], threshold=f"대조 {il.AGREE_MIN_N}묶음 이상일 때 결론에 사용")
    M("count", "묶음 · 호출 수", "집계", "조건에 해당하는 묶음 또는 호출의 수", "개")
    M("credits", "이번 분석 크레딧", "집계", "호출 기록의 호출별 비용 합", "크레딧", source="호출 기록 → 비용")

    def P(v):
        return round(v * 100, 1)

    for scope, dd, pre in (("전체", da, "LA"), ("브랜드 없는 검색", dn, "LN")):
        for k, (c, lo, hi, s_lo, s_hi, i, j) in dd.items():
            F(f"{pre}_{code(k)}", P(s_lo), "%", "[추정]", c_ki1, f"{scope} 묶음 검색량 하한 중 «{lname(k)}» 층 {lo:,.0f}건 · 묶음 {c}개", "share")
            F(f"{pre}H_{code(k)}", P(s_hi), "%", "[추정]", c_ki1, f"{scope} 묶음 검색량 상한 중 «{lname(k)}» 층 {hi:,.0f}건", "share")
    for scope, dd, pre in (("전체", sa, "SA"), ("브랜드 없는 검색", sn, "SN")):
        for k, (c, lo, hi, s_lo, s_hi, i, j) in dd.items():
            F(f"{pre}_{STAGE_CODE.get(k, 'X')}", P(s_lo), "%", "[추정]", c_ki1, f"{scope} 묶음 검색량 하한 중 «{k}» 단계 {lo:,.0f}건 · 묶음 {c}개", "share")
            F(f"{pre}H_{STAGE_CODE.get(k, 'X')}", P(s_hi), "%", "[추정]", c_ki1, f"{scope} 묶음 검색량 상한 중 «{k}» 단계 {hi:,.0f}건", "share")
    inc_b = defaultdict(float)
    for r in reps:
        for f_ in set(r["layer_facets_beyond_seed"].split("|")) - {""}:
            inc_b[f_] += r["_vol"]
    for f_, v in inc_b.items():
        F(f"INC_{code(f_)}", P(v / (grp_lo or 1)), "%", "[추정]", c_ki1, f"시드 표현을 빼고 «{lname(f_)}» 표현이 든 묶음 검색량 {v:,.0f}건 ÷ 전체 하한 {grp_lo:,.0f}건", "incl")
    F("N_GROUPS", len(reps), "개", "[추정]", c_ki1, f"검색어 {len(rows)}개를 표기 묶음으로 합친 수", "count")
    F("N_NB", len(nonbrand), "개", "[추정]", c_ki1, "브랜드 이름이 없는 표기 묶음 수", "count")
    F("N_TRUNC", truncated, "건", "[실제 데이터]", if_calls[0][0] if if_calls else c_ki1, "반환 수가 반환 상한에 도달한 연관 검색어 조회 수", "count")
    F("N_IF", len(if_calls), "건", "[실제 데이터]", if_calls[0][0] if if_calls else c_ki1, "연관 검색어 조회 수", "count")
    if agree_rate is not None:
        F("AGREE", P(agree_rate), "%", "[추정]", c_all, f"대조 {len(agree)}묶음 중 일치 {sum(1 for r in agree if r['stage_api_agree'] == 'Y')}묶음", "agree")
        F("N_AGREE", len(agree), "개", "[추정]", c_all, "단계가 정해지고 의도 표시가 있는 대조 묶음 수", "count")
    credits = sum(c["cost"] or 0 for c in calls)
    F("CREDITS", credits, "크레딧", "[실제 데이터]", c_all, f"호출 {len(calls)}건 비용 합", "credits")

    # ── 초점 = 답 단계의 브랜드 없는 검색 1위 층 ─────────────────────────
    base = dn or da
    ranked = [k for k in base if k != UNC]
    fk = ranked[0]
    fc = code(fk)
    pre = "LN" if dn else "LA"
    scope_w = "브랜드 없는 검색" if dn else "전체 검색"
    seed_layers = {code(r["layer"]) for r in rows if r["is_seed"] == "Y"}
    seed_bias = fc in seed_layers

    # 1위 층이 시드 층이면 그 비중은 시드 선택의 결과다 — 핵심 판단은 브랜드 비중으로 쓰고 1위 층은 조건부로 적는다
    lead_brand = seed_bias and "L5 브랜드" in da
    if lead_brand:
        thesis = "표본 검색량의 {{LA_L5}}는 브랜드 이름을 찾는 검색입니다."
        th_points = [f"시드가 «{lname(fk)}» 표현이어서 {scope_w}은 대부분({{{{{pre}_{fc}}}}}) «{lname(fk)}» 층으로 분류됩니다."]
        if f"INC_{fc}" in facts:
            th_points.append(f"시드 표현을 빼면 «{lname(fk)}» 표현이 든 검색 비중은 {{{{INC_{fc}}}}}입니다.")
    else:
        thesis = f"{scope_w}의 {{{{{pre}_{fc}}}}}가 {LAYER_DESC.get(fc, lname(fk) + ' 층 검색')}입니다."
        th_points = ["표본 검색량의 {{LA_L5}}는 브랜드 이름을 찾는 검색입니다." if "L5 브랜드" in da else "브랜드 이름 검색은 없습니다."]
    if truncated:
        th_points.append("연관 검색어 조회 {{N_TRUNC}}" + (" 모두" if truncated == len(if_calls) else "") + " 반환 상한 도달로 분포는 검색량 상위 표본의 구성입니다.")

    situation = (["표본 검색량 중 «브랜드» 층 비중 {{LA_L5}}, 표기 합산 기준 {{LAH_L5}}"] if lead_brand else [])
    situation.append(f"{scope_w} 1위 «{lname(fk)}» 층 비중 {{{{{pre}_{fc}}}}}" + (", 시드 표현 영향" if seed_bias else f", 표기 합산 기준 {{{{{pre}H_{fc}}}}}"))
    if len(ranked) > 1 and not lead_brand:
        situation.append(f"{scope_w} 2위 «{lname(ranked[1])}» 층 비중 {{{{{pre}_{code(ranked[1])}}}}}")
    if "구매" in sa:
        situation.append("구매 단계 수식어 검색 비중 {{SA_BUY}}, 표기 합산 기준 {{SAH_BUY}}")
    checks = [f"«{lname(fk)}» 층 비중의 표본 확대 후 유지 여부 검증", "구매 단계 검색어의 실제 구매 신호 여부 검증",
              "니즈 · 목표 검색의 핵심 불편 유형 검증"]
    risks_ex = []
    if truncated:
        risks_ex.append("연관 검색어 조회 {{N_TRUNC}} 반환 상한 도달, 니즈 · 목표 층 비중 과소 가능")
    if seed_bias:
        risks_ex.append(f"시드가 «{lname(fk)}» 층 표현, 1위 층 비중의 시드 의존")
    if flips:
        risks_ex.append("하한 · 상한 기준 구매 · 비교 단계 순위 뒤집힘" if any(x.startswith("구매 단계") for x in flips) else "하한 · 상한 기준 순위 뒤집힘")
    risks_ex.append("검색 관심 지표 기준, 구매 전환 미확인")

    lede = ((f"{title} 연관 검색어 표본에서 검색량의 {{{{LA_L5}}}}는 브랜드 이름을 찾는 검색입니다. " if lead_brand else
             f"{title} 연관 검색어를 의도 층과 구매 단계로 나누면, {scope_w}의 {{{{{pre}_{fc}}}}}가 {LAYER_DESC.get(fc, '')}입니다. ")
            + f"시드 표현을 빼면 불편 · 목표 표현이 든 검색 비중은 "
            + (", ".join(f"«{lname(k)}» {{{{INC_{code(k)}}}}}" for k in sorted(inc_b, key=lambda k: -inc_b[k]) if code(k) in ("L1", "L2")) or "없음")
            + "입니다.<br><b>먼저 검증할 질문</b> 표본을 늘려도 1위 층 비중이 유지되는지 확인합니다")
    boundary = (f"«{title}» 시드 {len(seeds)}개(" + " · ".join(seeds) + f")의 연관 검색어를 {refm}로 끝나는 12개월 검색량으로 의도 층과 구매 단계에 나눴습니다. "
                "연관 검색어 조회는 검색량 상위만 반환하므로 시장 전체가 아니라 상위 표본의 구성입니다. "
                "이 자료로는 구매 전환 · 변화 원인 · 기간별 변화를 알 수 없습니다. 의도 사전은 예시 사전입니다.")

    # ── 차트 · 표 ────────────────────────────────────────────────────
    src = "검색량 조회 응답 · 연관 검색어 조회 응답(호출 기록 참고)"
    order = sorted(da, key=lambda k: code(k))
    bar = {"type": "chart", "chart": "bar",
           "meta": {"title": "의도 층별 검색량", "takeaway": "막대 = 층별 표기 묶음 검색량(하한) · «브랜드 없는 검색» = 그 층 묶음이 모두 브랜드 이름 없음",
                    "period": f"{refm}로 끝나는 12개월", "unit": "건(12개월 합 · 하한)",
                    "method": "검색어마다 사전 패턴으로 주 층 하나를 정하고 표기 묶음 검색량(가장 큰 값)을 더함",
                    "source": src, "limits": "검색량 상위 표본 · 사전 패턴에 따른 분류 · 한 검색어는 한 층에만 집계"},
           "data": {"labels": [lname(k) + (" · 브랜드 없는 검색" if k in dn and dn[k][0] == da[k][0] else "") for k in order],
                    "values": [da[k][1] for k in order], "value_unit": "건"}}
    stages = [s for s in ("탐색", "비교", "구매", UNC) if s in sa]
    heat_vals, heat_raw = [], []
    for k in order:
        rr = [r for r in reps if r["layer"] == k]
        heat_raw.append([sum(r["_vol"] for r in rr if r["stage"] == s) for s in stages])
        heat_vals.append([round(v / (grp_lo or 1) * 100, 1) for v in heat_raw[-1]])
    heat = {"type": "chart", "chart": "heatmap",
            "meta": {"title": "층 × 구매 단계 비중", "takeaway": "칸 = 전체 묶음 검색량(하한) 가운데 그 층 · 단계 칸의 비중 · 칸 아래 = 검색량",
                     "period": f"{refm}로 끝나는 12개월", "unit": "% · 칸 아래 건(12개월 합 · 하한)",
                     "method": "주 층과 구매 단계(수식어 패턴)를 교차 집계 · 단계 수식어가 없으면 미분류",
                     "source": src, "limits": "단계는 검색어에 붙은 수식어 기준 · 구매 전환 아님"},
            "data": {"rows": [lname(k) for k in order], "cols": stages, "values": heat_vals, "raw": heat_raw}}

    def dist_tbl(cap, dd_all, dd_nb, namef):
        rows_ = []
        for k, (c, lo, hi, s_lo, s_hi, i, j) in dd_all.items():
            nb = dd_nb.get(k)
            rows_.append({"k": namef(k), "c": c, "lo": round(lo), "hi": round(hi), "s": P(s_lo), "sh": P(s_hi),
                          "rk": f"{i}" if i == j else f"{i} → {j} (바뀜)",
                          "ns": P(nb[3]) if nb else None, "nrk": (f"{nb[5]}" if nb[5] == nb[6] else f"{nb[5]} → {nb[6]} (바뀜)") if nb else "없음"})
        return {"type": "table", "caption": cap,
                "meta": {"period": f"{refm}로 끝나는 12개월", "unit": "개 · 건 · % · 순위",
                         "method": "하한 = 표기 묶음의 가장 큰 값 · 상한 = 묶음 합 · 순위 = 하한 → 상한", "source": src,
                         "limits": "검색량 상위 표본 · 순위가 바뀌는 구분은 한쪽으로 단정하지 않음"},
                "columns": [{"key": "k", "label": "구분"}, {"key": "c", "label": "묶음 수", "num": True},
                            {"key": "lo", "label": "검색량 하한", "num": True}, {"key": "hi", "label": "검색량 상한", "num": True},
                            {"key": "s", "label": "전체 비중 하한 %", "num": True}, {"key": "sh", "label": "전체 비중 상한 %", "num": True},
                            {"key": "rk", "label": "전체 순위"}, {"key": "ns", "label": "브랜드 없는 검색 비중 하한 %", "num": True},
                            {"key": "nrk", "label": "브랜드 없는 검색 순위"}],
                "rows": rows_}
    layer_tbl = dist_tbl("의도 층 분포", da, dn, lname)
    stage_tbl = dist_tbl("구매 단계 분포", sa, sn, lambda s: s)
    inc_tbl = {"type": "table", "caption": "층 포함률",
               "meta": {"period": f"{refm}로 끝나는 12개월", "unit": "%", "method": "주 층과 무관하게 그 층 표현이 들어간 묶음 검색량 ÷ 전체 하한",
                        "source": src, "limits": "시드 표현 제외 열이 니즈 근거 · 한 검색어가 여러 층에 들어갈 수 있어 층별 합계가 전체와 다름"},
               "columns": [{"key": "k", "label": "층"}, {"key": "b", "label": "시드 표현 제외 %", "num": True}],
               "rows": [{"k": lname(k), "b": P(inc_b[k] / (grp_lo or 1))} for k in sorted(inc_b, key=lambda k: -inc_b[k])]}
    top_nb = sorted(nonbrand, key=lambda r: -r["_vol"])[:10]
    top_tbl = {"type": "table", "caption": "브랜드 없는 상위 검색어",
               "meta": {"period": f"{refm}로 끝나는 12개월", "unit": "건", "method": "브랜드 없는 표기 묶음의 대표 검색어 · 하한 검색량 순",
                        "source": src, "limits": "검색어 원문 · 층과 단계는 사전 패턴 판정"},
               "columns": [{"key": "k", "label": "검색어"}, {"key": "v", "label": "검색량 하한", "num": True},
                           {"key": "l", "label": "주 층"}, {"key": "s", "label": "구매 단계"}],
               "rows": [{"k": f"«{r['keyword']}»", "v": round(r["_vol"]), "l": lname(r["layer"]), "s": r["stage"]} for r in top_nb]}
    up_raw = next((ln for ln in summ_txt.splitlines() if ln.startswith("- 미발동") or ln.startswith("- 발동")), "")
    up_n = re.search(r"(\d+)\s*개", up_raw)
    up_line = (("추가 시드 조회 없음 · " if "미발동" in up_raw else "추가 시드 조회 실행 · ")
               + (f"시드 밖 니즈 · 목표 브랜드 없는 묶음 {up_n.group(1)}개(기준 {il.UPSTREAM_MIN}개 이상)" if up_n else "")) if up_raw else ""

    # ── 메시지 ───────────────────────────────────────────────────────
    msgs = []
    if "L5 브랜드" in da:
        msgs.append({"type": "message", "id": "M1", "head": "표본 검색의 다수는 브랜드 이름을 찾는 검색입니다",
                     "points": ["표본 검색량에서 «브랜드» 층 비중은 {{LA_L5}}이고 표기 합산 기준 {{LAH_L5}}입니다.",
                                f"브랜드 없는 검색에서는 «{lname(fk)}» 층이 {{{{{pre}_{fc}}}}}입니다."]
                     + ([f"«{lname(ranked[1])}» 층은 {{{{{pre}_{code(ranked[1])}}}}}입니다."] if len(ranked) > 1 else []),
                     "so_what": (f"이 표본의 검색 관심은 브랜드 이름에 집중되어 있고 «{lname(fk)}» 비중은 시드 영향이 커 판단에서 제외합니다 (해석)" if lead_brand else f"이 표본의 검색 관심은 브랜드와 «{lname(fk)}» 이름에 집중되어 있습니다 (해석)"),
                     "strength": "중간", "note": "검색량 상위 표본 · 사전 패턴 분류"})
    need = [k for k in sorted(inc_b, key=lambda k: -inc_b[k]) if code(k) in ("L1", "L2")]
    if need:
        msgs.append({"type": "message", "id": f"M{len(msgs) + 1}", "head": "불편 · 목표를 말하는 검색은 소수입니다",
                     "points": [f"시드 표현을 빼면 «{lname(k)}» 표현이 든 검색 비중은 {{{{INC_{code(k)}}}}}입니다." for k in need][:2]
                     + (["연관 검색어 조회가 반환 상한에 도달해 낮은 검색량의 니즈 표현은 빠졌을 수 있습니다."] if truncated else []),
                     "so_what": "이 표본에서는 니즈 표현 검색량이 작아 니즈 판단은 별도 조회가 필요합니다 (해석)",
                     "strength": "낮음", "note": "검색량 상위 표본 · 꼬리 검색어 미포함"})
    if "구매" in sa:
        pts = ["구매 단계 수식어(가격 · 구매처)가 붙은 검색 비중은 {{SA_BUY}}이고 표기 합산 기준 {{SAH_BUY}}입니다."]
        if "비교" in sa:
            pts.append("비교 단계(추천 · 후기 · 비교) 검색 비중은 {{SA_CMP}}이고 표기 합산 기준 {{SAH_CMP}}입니다.")
        if agree_rate is not None:
            pts.append("검색 데이터의 의도 구분(정보 · 비교 · 거래)과 단계 판정의 일치율은 {{AGREE}}로, 단계 판정을 뒷받침하지 못합니다.")
        msgs.append({"type": "message", "id": f"M{len(msgs) + 1}", "head": "구매 · 비교 단계 검색은 비슷한 규모입니다",
                     "points": pts,
                     "so_what": "두 단계의 순위가 집계 기준에 따라 바뀌어 어느 쪽이 크다고 단정하지 않습니다 (해석)",
                     "strength": "낮음", "note": "하한 · 상한 기준 순위 뒤집힘 · 단계는 수식어 기준 · 일치율 대조 묶음은 결론에 쓰는 최소 수준"})

    risks = [
        "검색은 구매가 아닙니다. 구매 단계 비중은 가격 · 구매처 수식어가 붙은 검색의 비중이며 구매 전환율이 아닙니다.",
        "연관 검색어 조회는 검색량 상위만 반환합니다. 분포는 시장 전체가 아니라 검색량 상위 표본의 구성입니다."
        + (" 이번 연관 검색어 조회는 {{N_TRUNC}} 모두 반환 상한에 도달했습니다." if truncated == len(if_calls) and truncated else ""),
        "층과 단계는 의도 사전의 패턴으로 판정합니다. 사전을 바꾸면 분포가 달라질 수 있습니다.",
        "표기만 다른 검색어가 같은 검색인지 다른 검색인지는 알 수 없어 하한(가장 큰 값)과 상한(합)을 함께 적었습니다. 결론은 하한 기준입니다.",
    ]
    if seed_bias:
        risks.append(f"시드가 «{lname(fk)}» 층 표현이어서 모든 연관 검색어에 그 표현이 들어갑니다. 니즈 근거로는 시드 표현을 뺀 포함률을 씁니다.")
    if agree_rate is not None:
        risks.append("검색 데이터의 의도 구분(정보 · 비교 · 거래)과 단계 판정의 일치율은 대조 {{N_AGREE}} 기준이며 단계 판정의 정확도를 보증하지 않습니다.")

    def pass_of(skill):
        if skill == "separate-buyers-from-browsers":
            kws = [r["keyword"] for r in sorted(reps, key=lambda r: -r["_vol"]) if r["stage"] in ("구매", "비교")][:5]
            return [{"label": "구매 · 비교 단계 검색어", "value": " · ".join(kws)}, {"label": "국가", "value": "kr"}]
        if skill == "find-customer-needs":
            kws = [r["keyword"] for r in sorted(nonbrand, key=lambda r: -r["_vol"])
                   if {"L1 니즈", "L2 목표"} & set(r["layer_facets_beyond_seed"].split("|"))][:5]
            return [{"label": "니즈 · 목표 표현 검색어", "value": " · ".join(kws)}, {"label": "국가", "value": "kr"}]
        return [{"label": "시드", "value": " · ".join(seeds)}, {"label": "의도 사전", "file": "intent_dict.json"}]

    qs = []
    for q in ans["questions"]:
        br = []
        for b in q["branches"]:
            k, _, v = b.partition(": ")
            br.append({"if": k.strip(), "then": v.strip().replace(fk, lname(fk))})
        sk = q.get("skill") or SKILL
        qs.append({"q": q["q"], "how": words(q["how"]), "cost": q["cost"], "branches": br, "skill": sk, "pass": pass_of(sk)})
    nxt = {"type": "next", "steps": [re.sub(r"^Q\d+\s*", "", x).replace(fk, lname(fk)) for x in ans["checks"]], "questions": qs}
    impl = {"type": "implication",
            "html": f"이 결과는 {title} 검색 관심이 어떤 말로 표현되는지 보인 것이므로, 콘텐츠 · 광고 검색어의 우선순위는 구매 신호와 니즈 검증 결과를 함께 보고 정하기를 권합니다.",
            "unreviewed": ["판매 · 전환 자료", "광고 성과 지표", "검색량 하위 꼬리 검색어", "기간별 변화"]}

    std = {"type": "table", "caption": "분석 기준 · 항목별 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
           "rows": [{"k": "분석 시점", "v": f"기준월 {refm} · 조회일 {queried}"},
                    {"k": "검색량", "v": f"{refm}로 끝나는 12개월 검색량(구글 · 네이버 합)"},
                    {"k": "시드", "v": " · ".join(seeds)},
                    {"k": "의도 층 (가정)", "v": " · ".join(f"{LAYER_NAME[c_]}: {LAYER_DESC[c_]}" for c_ in ("L1", "L2", "L3", "L4", "L5"))},
                    {"k": "구매 단계 (가정)", "v": "탐색: 사용법 · 성분 · 효과 / 비교: 추천 · 후기 · 비교 / 구매: 가격 · 구매처 · 할인 · 채널 이름"},
                    {"k": "판정 순서", "v": "사전의 층 선언 순서대로 처음 걸린 층 하나를 주 층으로 둠 · 브랜드 이름이 있으면 브랜드 층"},
                    {"k": "표기 처리", "v": "표기만 다른 검색어는 묶음으로 두고 하한(가장 큰 값)과 상한(합)을 함께 산출 · 비중과 순위는 하한 기준"},
                    {"k": "추가 시드 조회 판정", "v": up_line or "미반영"},
                    {"k": "일치율 대조 (가정)", "v": f"대조 {il.AGREE_MIN_N}묶음 이상일 때 결론에 사용 · 두 개 이상 켜진 의도 구분은 해당 구분만 확인"},
                    {"k": "작성 분담", "v": "수치 계산은 스크립트 · 메시지 문장은 분석가 해석 · 판정은 독립 검토자"}]}
    rev = {"type": "table", "caption": "독립 검토 기록", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}],
           "rows": [{"k": "판정", "v": a.review}, {"k": "검토자", "v": "문장을 쓰지 않은 독립 검토 에이전트"},
                    {"k": "판정일", "v": a.review_date or "미기재"}, {"k": "메모", "v": a.review_note or "지적 없음"}]}

    sections = [
        {"kind": "summary", "title": (f"{title} 표본 검색은 브랜드 이름 중심이고 니즈 표현은 소수입니다" if lead_brand else f"{title} 표본 검색은 브랜드와 «{lname(fk)}» 이름 중심이고 니즈 표현은 소수입니다"),
         "blocks": [bar, heat] + msgs + [impl, {"type": "risks", "items": risks}, nxt]},
        {"kind": "trend", "title": "구매 단계 분포와 하한 · 상한 순위", "blocks": [stage_tbl]},
        {"kind": "structure", "title": "의도 층 분포 · 층 포함률 · 상위 검색어", "blocks": [layer_tbl, inc_tbl, top_tbl]},
        {"kind": "appendix", "title": "분석 기준 · 검토 기록 · 호출 기록", "blocks": [std, rev]},
    ]
    report = {
        "meta": {"title": f"{title} 검색 의도 분해", "subtitle": f"실측 예시 · 조회일 {queried} · kr · 기준월 {refm}",
                 "skill": SKILL, "version": version(), "layout": "consulting", "unit": "품목", "exhibit_level": "의도 층",
                 "review": a.review, "no_tasks": True, "focus": [lname(fk)]},
        "thesis": {"text": thesis, "tag": "검색량 상위 표본 · 사전 패턴 분류", "points": th_points[:3]},
        "exec_summary": {"situation": situation[:3], "action": checks, "risks": risks_ex[:3]},
        "basis": {"context": {"state": "예시", "note": "시드 · 카테고리 경계 · 의도 사전"},
                  "rules": {"assumed": ["의도 층과 구매 단계 사전 패턴", "층 선언 순서", "짧은 브랜드 이름의 단어 일치 규칙", "일치율을 결론에 쓰는 최소 대조 묶음 수"],
                            "company": []},
                  "may_change": ["층 · 단계 분포(사전을 바꾸면)", "1위 층 비중(시드를 늘리면)", "구매 · 비교 단계 순위"]},
        "boundary": boundary, "lede_html": lede,
        "support": ["표기 묶음 {{N_GROUPS}} 가운데 브랜드 없는 묶음은 {{N_NB}}입니다.",
                    f"이번 분석은 호출 {len(calls)}건에 {{{{CREDITS}}}}를 썼습니다."],
        "kpis": [{"fact": "LA_L5", "label": "표본 «브랜드» 층 비중"} if "L5 브랜드" in da else None,
                 {"fact": f"{pre}_{fc}", "label": f"{scope_w} «{lname(fk)}» 층 비중"},
                 {"fact": "SA_BUY", "label": "구매 단계 검색 비중"} if "구매" in sa else None,
                 {"fact": "N_GROUPS", "label": "표기 묶음"}],
        "scope": {"collected_at": queried, "latest_month": refm, "gl": "kr",
                  "selection": f"시드 {len(seeds)}개의 연관 검색어(검색량 순 상위) · 표기 묶음 {len(reps)}개",
                  "missing": f"응답에 없는 검색어 {missing}개 · 0으로 채우지 않음",
                  "excluded": "카테고리 경계 밖 검색어(사전 제외 패턴) · 같은 검색의 중복",
                  "windows": {"검색량 12개월": f"{refm}로 끝나는 12개월"}},
        "facts": facts,
        "metrics": [m_ for m_ in metrics.values() if any(f["metric"] == m_["id"] for f in facts.values()) or m_["id"] == "vol12"],
        "provenance": {"calls": calls, "currency": "크레딧", "estimate": float(sum(e.get("est") or 0 for e in ledger))},
        "sections": sections,
    }
    report["kpis"] = [k for k in report["kpis"] if k]
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"report.json: {a.out} · 사실 {len(facts)} · 호출 {len(calls)}건 · 초점 «{lname(fk)}» · {thesis}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
