#!/usr/bin/env python3
"""저장된 실행 폴더 → 리포트 세 문서(분석 리포트 · 전략 브리프 · 부록)의 입력 report.json.

  python3 to_report.py <실행 폴더> -o report.json [--review PASS --review-note "…" --review-date 2026-12-14]
  python3 render_report.py report.json -o report.html

읽는 것(저장본만 · API 호출 없음 · 0크레딧):
  keyword_universe.csv          (검색어 · 12개월 검색량 · 브랜드 · 속성 · 전년 동기 대비)
  layer_signals_<가설>.csv      (idea_signals.py 출력 · 층별 방향 판정)
  layers.json · seed_check.json (층 사전 · 1단 존재 확인 결과)
  metrics_category.json · trend_category.csv (가설 품목 검색어의 월별 검색량 · 전년 동기 대비)
  ledger.json                   (호출 기록 · 이번 분석 크레딧 — 계정의 월간 누적은 쓰지 않는다)
같은 폴더를 다시 넣으면 같은 report.json 이 나온다(정렬 · 반올림 고정).

핵심 그림은 층 레이더다: 축 = 검색어에 나온 층 + 시드로 물었지만 연관 검색어에 단어가 없는 층(검색 신호 없음),
계열 = 전체 검색 · 브랜드 없는 검색. 한 검색어가 여러 층에 걸리면 층마다 센다(facets).
숫자는 모두 facts 에 계산 근거와 함께 넣고, 문장은 {{ID}} 로만 부른다. 핵심 판단의 초점 · 후속 검증 질문은
idea_signals.py 의 답 단계(answer_step)와 같은 규칙으로 고른다(방향이 판정된 층 중 검색량 1위).
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import idea_signals as isg  # noqa: E402  답 단계 규칙을 그대로 쓴다

SKILL = "validate-product-ideas"
BRAND_LAYER, UNC = "브랜드·제품명", "(미분류)"
# 속성 축 밖에 두는 층 — 범주 이해 · 제품 탐색 검색은 기대 속성이 아니다
NON_ATTR = {"선크림과 차이 · 쓰는 법", "제품 탐색", BRAND_LAYER, UNC}
SRC = "검색량 조회 응답 · 연관 검색어 조회 응답(호출 기록 참고)"


def version() -> str:
    m = re.search(r'version:\s*"([^"]+)"', (HERE.parent / "SKILL.md").read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


PRODUCT = ""


def josa(word: str, pair: str) -> str:
    """«…» 뒤 조사 — pair 는 "을/를" · "은/는" · "이/가" · "과/와"."""
    w = re.sub(r"[»)\s]+$", "", word)
    ch = w[-1:] if w else ""
    has = "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0
    a, b = pair.split("/")
    return word + (a if has else b)


def words(t: str) -> str:
    """답 단계 문구의 작업 말 → 리포트 화면 말(이 분석의 층은 속성이다)."""
    t = str(t or "")
    for a, b in (("논브랜드", "브랜드 없는"), ("1단 존재 확인", "시드 검색량 조회"), ("죽은 시드", "검색량이 없는 시드"),
                 ("» 층", "» 속성"), ("층 시드", "속성 시드"), ("층별 신호 표", "속성별 검색량 표"), ("그 층", "그 속성"),
                 ("해당 층", "해당 속성"), ("다른 층", "다른 속성"), ("1위 층", "1위 속성"), ("층을", "속성을"),
                 ("시드 검색량 조회을 다시 조회합니다", "시드 검색량을 다시 조회합니다"), ("시드당 1단 조회", "시드마다 검색량 조회"),
                 ("가설 검색 뒤의 **핵심 불편**", f"{PRODUCT or '품목'}을 찾는 소비자의 **핵심 불편**"), ("가설 검색 뒤의", f"{PRODUCT or '품목'}을 찾는 소비자의"), ("가설과 맞으면", "속성 결과와 맞으면"),
                 ("가설 문장을 유지하고", "속성 목록을 유지하고"), ("가설 문장을 재설정하고", "속성 목록을 다시 정하고"),
                 ("묶음 검색어", "검색어"), ("대체 표현 시드의 검색 신호 여부", "다른 표현 검색어의 검색 신호 여부"),
                 ("대체 표현 시드로 시드 검색량을 다시 조회합니다", "다른 표현의 검색어로 검색량을 다시 조회합니다"),
                 ("시드마다 검색량 조회", "검색어당 검색량 조회"), ("**신호 없는 표현**을 바꾸면 수요가 잡힙니까?", "**표현을 바꾸면** 검색 신호가 잡힙니까?"),
                 ("속성 결과와 맞으면", "불편 유형이 속성 목록과 겹치면"), ("다르면", "겹치지 않으면"),
                 ("속성 목록을 다시 정하고 속성 시드를 다시 정합니다", "속성 사전과 시드를 고칩니다"),
                 ("증감 방향의 지속 여부", "검색 증가의 지속 여부")):
        t = t.replace(a, b)
    return t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", help="실행 폴더")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--review", default="미검토", help="독립 검토 판정(PASS · REVISE · 미검토)")
    ap.add_argument("--review-note", default="")
    ap.add_argument("--review-date", default="")
    a = ap.parse_args(argv)
    run = pathlib.Path(a.run)

    uni = [r for r in csv.DictReader((run / "keyword_universe.csv").open(encoding="utf-8-sig")) if not r["dup_of"]]
    sig_p = sorted(run.glob("layer_signals_*.csv"))[0]
    idea = sig_p.stem[len("layer_signals_"):]
    sig_rows = list(csv.DictReader(sig_p.open(encoding="utf-8-sig")))
    lay = json.loads((run / "layers.json").read_text(encoding="utf-8"))
    seedck = json.loads((run / "seed_check.json").read_text(encoding="utf-8"))
    cat_t = next(csv.DictReader((run / "trend_category.csv").open(encoding="utf-8-sig")))
    cat_m = json.loads((run / "metrics_category.json").read_text(encoding="utf-8"))["data"][0]
    ledger = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    v1_p = run / "layers_v1_seed.json"
    v1 = json.loads(v1_p.read_text(encoding="utf-8")) if v1_p.is_file() else {"themes": []}
    global PRODUCT
    product = PRODUCT = cat_t["keyword"]
    refm = cat_t["data_ref_month"]
    queried = next((r["queried_at"] for r in uni if r["queried_at"]), ledger[0]["at"][:10])

    vol = lambda r: float(r["volume_total"] or 0)   # noqa: E731
    fac = lambda r: set((r["facets"] or "").split("|")) - {""}   # noqa: E731
    TOT = sum(map(vol, uni))

    # ── 답 단계(idea_signals.answer_step) 입력을 저장된 층별 신호 표에서 다시 만든다 ─────────
    layers = []
    for r in sig_rows:
        x = dict(r)
        for k in ("groups", "volume_lo", "volume_hi", "nonbrand_volume_lo", "nonbrand_volume_hi", "yoy_eligible_groups",
                  "gated_out_groups", "not_computable_groups", "not_in_stage2_groups"):
            x[k] = int(float(r[k] or 0))
        x["yoy_median"] = float(r["yoy_median"]) if r["yoy_median"] not in ("", None) else ""
        layers.append(x)
    n_gated = sum(x["gated_out_groups"] for x in layers)
    n_nc = sum(x["not_computable_groups"] for x in layers)
    flips = [x["layer"] for x in layers if x["rank_flip"]]
    truncated = any(x["expansion_truncated"] for x in layers)
    ans = isg.answer_step(layers, [], truncated, seedck, n_gated, n_nc, flips, refm)
    sig = {x["layer"]: x for x in layers}

    # ── 레이더 축: 검색어에 나온 속성(검색량 순) + 시드로 물었지만 단어가 없는 속성 ─────────
    themes = [t["name"] for t in lay["themes"] if t["name"] not in NON_ATTR]
    A = {}
    for t in [t["name"] for t in lay["themes"]]:
        rs = sorted((r for r in uni if t in fac(r)), key=lambda r: (-vol(r), r["keyword"]))
        A[t] = {"n": len(rs), "v": sum(map(vol, rs)), "nb": sum(vol(r) for r in rs if not r["brand"]), "rows": rs}
    seen = sorted([t for t in themes if A[t]["v"] > 0], key=lambda t: (-A[t]["v"], t))
    # 처음 사전(시드 사전)의 층 가운데 지금 사전에 없고 그 단어가 연관 검색어 어디에도 없는 층 = 검색 신호 없음
    canon = lambda s: s.replace(" ", "").lower().replace("썬", "선")   # noqa: E731
    none_ = []
    for t in v1.get("themes", []):
        if t["name"] in NON_ATTR or any(t["name"].split(" · ")[0] in s for s in seen):
            continue
        if not [r for r in uni if re.search(t["pattern"], canon(r["keyword"]))]:
            none_.append(t["name"])
    dead = seedck.get("dead", [])
    dead_by = {}
    for d in dead:
        dead_by.setdefault(d.get("layer"), []).append(d["seed"])
    axes = seen + none_
    s_all = [A[t]["v"] for t in seen] + [0] * len(none_)
    s_nb = [A[t]["nb"] for t in seen] + [0] * len(none_)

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
      source="검색량 조회 → 12개월 검색량")
    M("attr_vol", "속성별 검색량", "집계", "속성 단어가 든 검색어의 12개월 검색량 합 · 한 검색어가 여러 속성에 들면 속성마다 셈", "건",
      inputs=["vol12"])
    M("share", "검색량 비중", "파생", "조건에 해당하는 검색어 검색량 합 ÷ 기준 검색어 검색량 합 × 100", "%", inputs=["vol12"])
    M("yoy3", "속성별 전년 동기 대비 증감률", "판정",
      "검색어마다 최근 3개월(마지막 달 제외) 검색량 ÷ 전년 같은 3개월 검색량 − 1 · 속성별 중앙값", "%", inputs=["vol12"],
      threshold="전년 같은 3개월 검색량 하한과 최소 검색어 수를 넘을 때 방향 판정(분석 기준 표)", note="속성은 검색어마다 첫 속성(주 속성) 기준")
    M("cat_yoy", "품목 검색어 전년 동기 대비 증감률", "파생", "품목 검색어의 최근 3개월(마지막 달 제외) 검색량 ÷ 전년 같은 3개월 − 1", "%",
      inputs=["vol12"])
    M("month_vol", "품목 검색어 월별 검색량", "원값", "응답 값 그대로(구글 · 네이버 합)", "건", source="검색량 조회 → 월별 검색량")
    M("count", "검색어 · 시드 · 호출 수", "집계", "조건에 해당하는 검색어 · 시드 · 호출의 수", "개")
    M("credits", "이번 분석 크레딧", "집계", "호출 기록의 호출별 비용 합", "크레딧", source="호출 기록 → 비용")

    # ── 호출 기록 (원장 순서 = C1…) ────────────────────────────────────
    calls = []
    for i, e in enumerate(ledger, 1):
        ep, note = e.get("endpoint") or "", e.get("note") or ""
        cid = f"C{i}"
        if ep.startswith("intent_finder"):
            seed = re.search(r"확장\s+(.+?)\s*\(limit", note).group(1)
            lim = int(re.search(r"limit\s*(\d+)", note).group(1))
            calls.append({"id": cid, "step": "확장" + (" 2차" if "2라운드" in note else ""), "at": e["at"].replace("T", " ")[:16],
                          "tool": "intent_finder", "params": f"시드 {seed} · 국가 kr · 반환 상한 {lim}개 · 검색량 순",
                          "purpose": "시드의 연관 검색어로 분석 대상 확대", "returned": e.get("returned"), "cost": e.get("cost"),
                          "raw": e.get("out"), "data_through": None, "status": "ok"})
        else:
            n = re.search(r"[HNM]=(\d+)", note)
            n_ = n.group(1) if n else str(e.get("returned"))
            if "1단" in note:
                step, par, pur = "시드 검색량", f"12개월 검색량 요약 조회 · 국가 kr · 시드 {n_}개", "시드마다 검색량이 있는지 확인"
            elif "유니버스" in note:
                step, par, pur = "1차 검색량", f"12개월 검색량 요약 조회 · 국가 kr · 검색어 {n_}개", "연관 검색어 전체의 12개월 검색량"
            elif "카테고리" in note:
                step, par, pur = "품목 맥락", f"월별 검색량 조회 · 국가 kr · 검색어 «{product}»", "품목 검색어의 월별 흐름"
            else:
                step, par, pur = "월별 검색량", f"월별 검색량 조회 · 국가 kr · 검색어 {n_}개", "속성별 전년 동기 대비 판정"
            calls.append({"id": cid, "step": step, "at": e["at"].replace("T", " ")[:16], "tool": "keyword_info",
                          "params": par, "purpose": pur, "returned": e.get("returned"), "cost": e.get("cost"), "raw": e.get("out"),
                          "data_through": refm if step in ("월별 검색량", "품목 맥락") else None, "status": "ok"})
    c_uni = next(c["id"] for c in calls if c["step"] == "1차 검색량")
    c_seed = next(c["id"] for c in calls if c["step"] == "시드 검색량")
    c_m = next(c["id"] for c in calls if c["step"] == "월별 검색량")
    c_cat = next(c["id"] for c in calls if c["step"] == "품목 맥락")
    credits = sum(c["cost"] or 0 for c in calls)

    def P(v):
        return round(v * 100, 1)

    key = {}
    for i, t in enumerate(seen, 1):
        k = f"A{i}"
        key[t] = k
        F(f"V_{k}", round(A[t]["v"]), "건", "[실제 데이터]", c_uni, f"«{t}» 단어가 든 검색어 {A[t]['n']}개의 12개월 검색량 합", "attr_vol")
        F(f"NB_{k}", round(A[t]["nb"]), "건", "[실제 데이터]", c_uni, f"«{t}» 검색어 가운데 브랜드 이름이 없는 검색어의 검색량 합", "attr_vol")
        F(f"N_{k}", A[t]["n"], "개", "[실제 데이터]", c_uni, f"«{t}» 단어가 든 검색어 수", "count")
    for t in [x for x in A if x in sig]:
        s = sig[t]
        k = key.get(t) or {"선크림과 차이 · 쓰는 법": "LEARN", "제품 탐색": "SHOP"}.get(t)
        if not k:
            continue
        if t not in key:
            F(f"V_{k}", round(A[t]["v"]), "건", "[실제 데이터]", c_uni, f"«{t}» 단어가 든 검색어 {A[t]['n']}개의 12개월 검색량 합", "attr_vol")
            F(f"NB_{k}", round(A[t]["nb"]), "건", "[실제 데이터]", c_uni, f"«{t}» 검색어 가운데 브랜드 이름이 없는 검색어의 검색량 합", "attr_vol")
        if s["yoy_median"] != "":
            F(f"Y_{k}", round(s["yoy_median"] * 100, 0), "%", "[추정]", c_m,
              f"{josa(f'«{t}»', '을/를')} 주 속성으로 둔 검색어 {s['yoy_eligible_groups']}개의 전년 동기 대비 중앙값 · 방향 {s['direction']}", "yoy3", digits=0)
            facts[f"Y_{k}"]["signed"] = True
            F(f"YN_{k}", s["yoy_eligible_groups"], "개", "[추정]", c_m, f"«{t}» 방향 판정 기준을 넘은 검색어 수", "count")
    attr_rows = [r for r in uni if fac(r) & set(seen)]
    av = sum(map(vol, attr_rows))
    F("TOT", round(TOT), "건", "[실제 데이터]", c_uni, f"연관 검색어 {len(uni)}개의 12개월 검색량 합", "vol12")
    F("N_KW", len(uni), "개", "[실제 데이터]", c_uni, "시드 · 연관 검색어에서 같은 검색의 중복을 뺀 검색어 수", "count")
    F("ATTR_SHARE", P(av / TOT), "%", "[추정]", c_uni, f"속성 단어가 든 검색어 {len(attr_rows)}개의 검색량 {av:,.0f}건 ÷ 전체 {TOT:,.0f}건", "share")
    F("ATTR_BRAND", P(sum(vol(r) for r in attr_rows if r["brand"]) / av), "%", "[추정]", c_uni,
      "속성 단어가 든 검색어 검색량 가운데 브랜드 · 제품 이름이 든 검색어의 비중", "share")
    F("BRAND_SHARE", P(sum(vol(r) for r in uni if r["brand"]) / TOT), "%", "[추정]", c_uni,
      "전체 검색량 가운데 브랜드 · 제품 이름이 든 검색어의 비중", "share")
    F("N_SEED", seedck.get("requested") or len(seedck.get("alive", [])) + len(dead), "개", "[실제 데이터]", c_seed, "시드 검색량 조회에 넣은 시드 수", "count")
    F("N_DEAD", len(dead), "개", "[실제 데이터]", c_seed, "검색량 응답이 없는 시드 수", "count")
    F("N_NONE", len(none_), "개", "[추정]", c_uni, "시드로 물었지만 연관 검색어 어디에도 단어가 없는 속성 수", "count")
    mvm = {m["month"]: m["total"] for m in cat_m["monthly_volume"]}
    wins = [m for m in sorted(mvm) if m < refm][-3:]
    prev = [f"{int(m[:4]) - 1}{m[4:]}" for m in wins]
    c3, p3 = sum(mvm[m] for m in wins), sum(mvm[m] for m in prev)
    assert abs((c3 / p3 - 1) - float(cat_t["yoy_ex_last_month"])) < 1e-3, "품목 증감률이 저장된 추세 표와 다르다"
    F("CAT_YOY", round((c3 / p3 - 1) * 100, 1), "%", "[추정]", c_cat,
      f"«{product}» {wins[0]}~{wins[-1]} 검색량 {c3:,}건 ÷ 전년 같은 3개월 {p3:,}건 − 1(마지막 달 {refm} 제외)", "cat_yoy")
    facts["CAT_YOY"]["signed"] = True
    card = next(run.glob("idea_signal_card_*.md"), None)
    gm = re.search(r"≥\s*([\d,]+)\s*건\s*·\s*층당 판정 가능 그룹\s*≥\s*(\d+)", card.read_text(encoding="utf-8")) if card else None
    gate, min_n = (int(gm.group(1).replace(",", "")), int(gm.group(2))) if gm else (300, 3)
    F("CREDITS", credits, "크레딧", "[실제 데이터]", calls[-1]["id"], f"호출 {len(calls)}건 비용 합", "credits")

    lead = seen[0]
    second = seen[1] if len(seen) > 1 else None
    kl, k2 = key[lead], key.get(second)
    up = [t for t in seen if sig.get(t, {}).get("direction") == "상승"]
    focus = re.search(r"«(.+?)»", ans["thesis"])
    focus = focus.group(1) if focus else lead
    fk = key.get(focus) or {"선크림과 차이 · 쓰는 법": "LEARN"}.get(focus, kl)
    ym_n = re.sub(r"\D", "", f"{sig[focus]['yoy_median']:+.0%}") if focus in sig and sig[focus]["yoy_median"] != "" else ""
    assert ym_n, "초점 속성의 전년 동기 대비가 없다 — 핵심 판단을 다시 쓴다"
    assert A[lead]["v"] >= A[second]["v"], "속성 순서가 바뀌었다"
    close = second and A[second]["v"] / A[lead]["v"] >= 0.9   # 두 속성이 비슷하면 1위를 단정하지 않는다

    # 두 속성에 함께 든 검색어 · 방향 판정에 쓴 검색어(자료에서 다시 고른다)
    ov = [r for r in uni if lead in fac(r) and second in fac(r)] if second else []
    F("OV_N", len(ov), "개", "[실제 데이터]", c_uni, f"«{lead}» · «{second}» 두 속성에 함께 든 검색어 수", "count")
    F("OV_V", round(sum(map(vol, ov))), "건", "[실제 데이터]", c_uni, "두 속성에 함께 든 검색어의 12개월 검색량 합", "attr_vol")
    F("CAT_YOY_ALL", round(float(cat_t["yoy"]) * 100, 1), "%", "[추정]", c_cat,
      f"«{product}» 마지막 달 {refm}을 포함한 최근 3개월 ÷ 전년 같은 3개월 − 1", "cat_yoy")
    facts["CAT_YOY_ALL"]["signed"] = True
    st2 = {d["keyword"]: {m["month"]: m.get("total") for m in d.get("monthly_volume") or []}
           for d in json.loads((run / "metrics_stage2.json").read_text(encoding="utf-8"))["data"]}
    elig = []
    for r in sorted(uni, key=lambda r: (-vol(r), r["keyword"])):
        mm = st2.get(r["keyword"])
        if r["theme_primary"] != focus or not mm or r["yoy_ex_last_month"] in ("", None):
            continue
        if sum(mm.get(m, 0) or 0 for m in prev) >= gate:
            elig.append(r["keyword"])
    assert focus not in sig or len(elig) == sig[focus]["yoy_eligible_groups"], f"방향 판정 검색어를 다시 고르지 못했다 {elig}"
    nm = lambda ns: ", ".join(f"«{n}»" for n in ns)   # noqa: E731

    # ── 핵심 판단 · 경영진 요약 ─────────────────────────────────────────
    if close and focus == lead:
        thesis = f"{josa(f'«{lead}»', '과/와')} «{second}» 단어가 든 검색이 가장 크고, «{lead}» 쪽은 늘고 있습니다."
        if len(thesis) > 60:
            thesis = f"«{lead}» · «{second}» 검색이 가장 크고, «{lead}» 검색은 늘고 있습니다."
    else:
        thesis = f"«{focus}» 단어가 든 검색이 전년 동기 대비 늘고 있습니다(중앙값 {{{{Y_{fk}}}}})."
    th_points = [f"«{lead}» 검색량은 {{{{V_{kl}}}}}, {josa(f'«{second}»', '은/는')} {{{{V_{k2}}}}}이며 두 속성에 함께 든 검색어는 {{{{OV_N}}}}입니다." if second else f"«{lead}» 검색량은 {{{{V_{kl}}}}}입니다.",
                 f"«{focus}» 검색어 {{{{YN_{fk}}}}}의 전년 동기 대비 중앙값은 {{{{Y_{fk}}}}}이고, 품목 검색어 {josa(f'«{product}»', '은/는')} {{{{CAT_YOY}}}}입니다.",
                 "속성 단어가 든 검색의 {{ATTR_BRAND}}는 브랜드 · 제품 이름이 든 검색입니다."]
    situation = [f"«{lead}» 검색량 {{{{V_{kl}}}}}, «{second}» {{{{V_{k2}}}}}" + (" (비슷한 규모)" if close else ""),
                 f"«{focus}» 전년 동기 대비 중앙값 {{{{Y_{fk}}}}}, 품목 검색어 {{{{CAT_YOY}}}}",
                 nm(none_) + " 속성 검색 신호 없음" if none_ else "검색 신호 없는 속성 없음"]
    checks = [words(re.sub(r"^Q\d+\s*", "", x)) + " 검증" for x in ans["checks"]]
    risks_ex = ["속성 단어가 든 검색의 {{ATTR_BRAND}}가 브랜드 · 제품 이름, 소비자 기대와 제품 이름 구분 불가",
                f"«{product}» 품목 검색어도 증가, 속성 고유의 증가 여부 미확인",
                "검색 관심 지표 기준, 출시 판정 · 판매 예측 아님"]

    lede = (f"{josa(f'«{product}»', '과/와')} 함께 검색되는 말에서 속성 단어를 세면 «{lead}»({{{{V_{kl}}}}})과 «{second}»({{{{V_{k2}}}}})이 가장 큽니다. "
            + (nm(none_) + "은 시드로 물었지만 검색 신호가 없습니다." if none_ else "")
            + "<br><b>먼저 검증할 질문</b> " + words(ans["questions"][0]["q"]).replace("**", ""))
    alive = seedck.get("alive", [])
    r2 = sum(1 for c in calls if c["step"] == "확장 2차")
    boundary = (f"검색량이 있는 시드{'와 추가 확장 검색어' if r2 else ''}의 연관 검색어를 "
                f"{refm}로 끝나는 12개월 검색량으로 속성 사전에 따라 분류했습니다. "
                "속성 이름은 분석가가 성분 · 사용감 · 제품 단어를 묶어 붙인 이름이고, 속성 단어는 대부분 제품 이름 안에 있습니다. "
                "이 자료로는 구매 전환 · 변화 원인 · 검색 밖 기대(리뷰 · 인터뷰)를 알 수 없습니다.")

    # ── 차트 ────────────────────────────────────────────────────────
    radar = {"type": "chart", "chart": "radar",
             "meta": {"title": "속성별 검색량", "takeaway": "실선 = 전체 검색 · 점선 = 브랜드 · 제품 이름이 없는 검색 · 회색 축 = 시드로 물었지만 검색 신호 없음",
                      "period": f"{refm}로 끝나는 12개월", "unit": "건(12개월 합)",
                      "method": "속성 단어가 든 검색어의 검색량 합 · 한 검색어가 여러 속성에 들면 속성마다 셈 · 브랜드 사전에 든 브랜드 · 제품 이름이 있으면 브랜드 검색",
                      "source": SRC, "limits": "검색량 상위 연관 검색어 · 속성 이름은 분석가가 붙인 이름 · 속성 단어 대부분이 제품 이름 안에 있음"},
             "data": {"axes": axes, "series": [{"name": "전체 검색", "values": [round(v) for v in s_all]},
                                               {"name": "브랜드 없는 검색", "values": [round(v) for v in s_nb]}],
                      "value_unit": "건"}}
    mv = [m for m in cat_m["monthly_volume"] if m["month"] <= refm][-24:]
    line = {"type": "chart", "chart": "line",
            "meta": {"title": f"«{product}» 월별 검색량", "takeaway": "선 = 품목 검색어 월 검색량 · 속성 검색 증가와 함께 보는 기준",
                     "period": f"{mv[0]['month']}~{mv[-1]['month']}", "unit": "건(월 검색량)",
                     "method": "품목 검색어 한 개의 월 검색량(구글 · 네이버 합)", "source": SRC,
                     "limits": f"마지막 달 {refm}은 미완결 의심으로 증감률 계산에서 제외 · 포함하면 증감률 {{{{CAT_YOY_ALL}}}} · 단월 증감은 달마다 다름"},
            "data": {"x": [m["month"] for m in mv], "series": [{"name": product, "values": [m["total"] for m in mv]}]}}

    # ── 메시지 ───────────────────────────────────────────────────────
    nb_rev = second and A[second]["nb"] > A[lead]["nb"]
    msgs = [{"type": "message", "id": "M1", "head": f"{josa(f'«{lead}»', '과/와')} «{second}» 단어가 든 검색이 가장 큽니다",
             "points": [f"«{lead}» 검색량은 {{{{V_{kl}}}}}이고 {josa(f'«{second}»', '은/는')} {{{{V_{k2}}}}}입니다.",
                        "두 속성에 함께 든 검색어는 {{OV_N}}이고 검색량은 {{OV_V}}입니다.",
                        (f"브랜드 · 제품 이름이 없는 검색에서는 «{second}»({{{{NB_{k2}}}}})이 «{lead}»({{{{NB_{kl}}}}})보다 큽니다." if nb_rev
                         else f"브랜드 · 제품 이름이 없는 검색은 «{lead}» {{{{NB_{kl}}}}}, «{second}» {{{{NB_{k2}}}}}입니다.")],
             "so_what": f"이 표본에서 속성 단어가 든 검색은 {josa(f'«{lead}»', '과/와')} «{second}»에 모여 있습니다 (해석)",
             "strength": "중간", "note": "속성 이름은 분석가가 붙인 이름 · 두 속성 검색량은 비슷한 규모"}]
    if none_:
        msgs.append({"type": "message", "id": "M2", "head": nm(none_) + "은 검색 신호가 없습니다",
                     "points": ["시드 {{N_SEED}} 가운데 {{N_DEAD}}는 검색량 응답이 없었습니다.",
                                nm(none_) + f" 단어는 연관 검색어 {{{{N_KW}}}} 어디에도 없습니다."],
                     "so_what": "검색 신호가 없다는 것은 수요가 없다는 뜻이 아니라 검색으로 확인되지 않았다는 뜻입니다 (해석)",
                     "strength": "중간", "note": "시드 표현 · 연관 검색어 상위 표본 기준"})
    pts = [f"«{t}» 검색어 {{{{YN_{key[t]}}}}}의 전년 동기 대비 중앙값은 {{{{Y_{key[t]}}}}}입니다." for t in up][:2]
    if sig.get("선크림과 차이 · 쓰는 법", {}).get("direction") == "상승":
        pts.append("«선크림과 차이 · 쓰는 법» 검색어 {{YN_LEARN}}(모두 브랜드 없음)의 중앙값은 {{Y_LEARN}}입니다.")
    msgs.append({"type": "message", "id": f"M{len(msgs) + 1}", "head": f"«{focus}» 검색은 전년 동기보다 늘고 있습니다",
                 "points": pts[:3],
                 "so_what": f"품목 검색어 {josa(f'«{product}»', '이/가')} {{{{CAT_YOY}}}} 늘고 있어, 속성 고유의 증가인지는 이 자료로 구분되지 않습니다 (해석)",
                 "strength": "낮음", "note": "방향 판정 검색어 수가 적음 · 검색어마다 첫 속성 기준 · 마지막 달 제외"})

    risks = [
        "검색은 구매가 아닙니다. 속성별 검색량은 그 단어가 든 검색의 크기이며 구매 의향이나 판매량이 아닙니다.",
        "속성 단어가 든 검색의 {{ATTR_BRAND}}는 브랜드 · 제품 이름이 든 검색입니다. 소비자가 기대해서 찾은 말인지 제품 이름에 들어 있어서 찾은 말인지 이 자료로 가르지 못합니다.",
        "연관 검색어 조회는 검색량 상위만 반환합니다. 낮은 검색량의 속성 표현은 빠졌을 수 있습니다.",
        "속성은 이 분석에서 정한 사전의 단어로 판정합니다. 사전을 바꾸면 속성별 검색량이 달라질 수 있습니다.",
        "전년 동기 대비는 검색어별 중앙값이고, 방향 판정에 쓴 검색어 수가 적습니다.",
    ]

    # ── 표 ─────────────────────────────────────────────────────────
    meta12 = lambda unit, method, limits: {"period": f"{refm}로 끝나는 12개월", "unit": unit, "method": method,   # noqa: E731
                                           "source": SRC, "limits": limits}
    attr_tbl = {"type": "table", "caption": "속성별 검색량 · 비중",
                "meta": meta12("개 · 건 · %", "속성 단어가 든 검색어 수 · 검색량 합 · 브랜드 없는 검색어 비중",
                               "한 검색어가 여러 속성에 들면 속성마다 셈 · 합계가 전체와 다름"),
                "columns": [{"key": "k", "label": "속성"}, {"key": "n", "label": "검색어 수", "num": True},
                            {"key": "v", "label": "검색량", "num": True}, {"key": "nb", "label": "브랜드 없는 검색 %", "num": True},
                            {"key": "ex", "label": "검색량 상위 검색어"}],
                "rows": [{"k": t, "n": A[t]["n"], "v": round(A[t]["v"]), "nb": P(A[t]["nb"] / A[t]["v"]) if A[t]["v"] else None,
                          "ex": " · ".join(f"«{r['keyword']}»" for r in A[t]["rows"][:3])} for t in seen]
                + [{"k": t, "n": 0, "v": 0, "nb": None, "ex": "검색 신호 없음"} for t in none_]}
    other_tbl = {"type": "table", "caption": "속성 밖 검색",
                 "meta": meta12("개 · 건 · %", "기대 속성이 아닌 범주 이해 · 제품 탐색 검색의 검색어 수 · 검색량",
                                "한 검색어가 여러 갈래에 들면 각각 셈".replace("갈래", "구분")),
                 "columns": [{"key": "k", "label": "구분"}, {"key": "n", "label": "검색어 수", "num": True},
                             {"key": "v", "label": "검색량", "num": True}, {"key": "nb", "label": "브랜드 없는 검색 %", "num": True},
                             {"key": "ex", "label": "검색량 상위 검색어"}],
                 "rows": [{"k": t, "n": A[t]["n"], "v": round(A[t]["v"]), "nb": P(A[t]["nb"] / A[t]["v"]) if A[t]["v"] else None,
                           "ex": " · ".join(f"«{r['keyword']}»" for r in A[t]["rows"][:3])}
                          for t in ("선크림과 차이 · 쓰는 법", "제품 탐색") if t in A]}
    none_tbl = {"type": "table", "caption": "검색 신호 없는 속성",
                "meta": {"period": f"조회일 {queried}", "unit": "시드 · 단어", "method": "시드 검색량 조회와 연관 검색어 단어 대조",
                         "source": SRC, "limits": "검색 신호 없음은 수요 없음이 아님 · 다른 표현은 미조회"},
                "columns": [{"key": "k", "label": "속성"}, {"key": "s", "label": "조회한 시드"}, {"key": "r", "label": "결과"}],
                "rows": [{"k": t, "s": " · ".join(f"«{x}»" for x in dead_by.get(t, [])) or "없음",
                          "r": "시드 검색량 없음 · 연관 검색어에 단어 없음"} for t in none_]}
    trend_rows = []
    for t in seen + ["선크림과 차이 · 쓰는 법", "제품 탐색"]:
        s = sig.get(t)
        if not s:
            continue
        trend_rows.append({"k": t, "n": s["yoy_eligible_groups"],
                           "m": round(s["yoy_median"] * 100) if s["yoy_median"] != "" else None,
                           "r": round(float(s["rising_share"]) * 100) if s["rising_share"] else None,
                           "d": s["direction"]})
    trend_tbl = {"type": "table", "caption": "속성별 전년 동기 대비",
                 "meta": {"period": "최근 3개월(마지막 달 제외) · 전년 같은 3개월", "unit": "개 · %",
                          "method": "검색어마다 증감률 · 속성별 중앙값과 증가 검색어 비율 · 판정 최소 검색어 수 이상일 때 방향 판정",
                          "source": SRC, "limits": "검색어마다 첫 속성(주 속성) 하나로 셈 · 전년 같은 3개월 검색량이 판정 최소값 미만인 검색어 제외(분석 기준 표)"},
                 "columns": [{"key": "k", "label": "속성"}, {"key": "n", "label": "판정 검색어 수", "num": True},
                             {"key": "m", "label": "증감률 중앙값 %", "num": True}, {"key": "r", "label": "증가 검색어 비율 %", "num": True},
                             {"key": "d", "label": "방향"}],
                 "rows": trend_rows}
    bshare = list(csv.DictReader(next(run.glob("brand_share_*.csv")).open(encoding="utf-8-sig")))[:8]
    brand_tbl = {"type": "table", "caption": "브랜드별 검색량 상위",
                 "meta": meta12("개 · 건 · %", "브랜드 이름이 든 검색어의 검색량 합 · 전체 검색량 대비 비중", "검색량 상위 연관 검색어 · 브랜드 사전 기준"),
                 "columns": [{"key": "k", "label": "브랜드"}, {"key": "n", "label": "검색어 수", "num": True},
                             {"key": "v", "label": "검색량", "num": True}, {"key": "s", "label": "전체 대비 %", "num": True}],
                 "rows": [{"k": b["brand"], "n": int(b["groups"]), "v": int(b["volume_lo"]), "s": round(float(b["share_of_total_volume_lo"]) * 100, 1)}
                          for b in bshare]}

    def pass_of(skill, q):
        if skill == "spot-trends":
            return [{"label": f"«{focus}» 방향 판정 검색어 {len(elig)}개", "value": " · ".join(elig)},
                    {"label": "데이터 기준월", "value": refm}, {"label": "국가", "value": "kr"}]
        if skill == "find-customer-needs":
            nb = [r["keyword"] for r in sorted(uni, key=lambda r: (-vol(r), r["keyword"])) if not r["brand"] and fac(r)][:5]
            return [{"label": "브랜드 없는 상위 검색어", "value": " · ".join(nb)}, {"label": "국가", "value": "kr"}]
        return [{"label": "검색 신호 없는 속성", "value": ", ".join(none_)}, {"label": "속성 사전", "file": "layers.json"}]

    qs = []
    for q in ans["questions"]:
        br = []
        for b in q["branches"]:
            k, _, v = b.partition(": ")
            br.append({"if": words(k.strip()), "then": words(v.strip())})
        sk = q.get("skill") or SKILL
        qs.append({"q": words(q["q"]), "how": words(q["how"]), "cost": words(q["cost"]), "branches": br, "skill": sk, "pass": pass_of(sk, q)})
    nxt = {"type": "next", "steps": [words(re.sub(r"^Q\d+\s*", "", x)) for x in ans["checks"]], "questions": qs}
    impl = {"type": "implication",
            "html": f"제품 설명의 속성 순서는 리뷰 · 인터뷰 같은 검색 밖 자료와 함께 검증한 뒤 정하기를 권합니다. 이 결과는 {josa(f'«{product}»', '과/와')} 함께 검색되는 속성 단어의 크기를 보인 것입니다.",
            "unreviewed": ["리뷰 · 인터뷰 같은 검색 밖 자료", "판매 · 전환 자료", "검색량 하위 꼬리 검색어", "경쟁 제품의 속성 표기"]}

    std = {"type": "table", "caption": "분석 기준 · 항목별 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
           "rows": [{"k": "분석 시점", "v": f"데이터 마지막 달 {refm} · 조회일 {queried}"},
                    {"k": "검색량", "v": f"{refm}로 끝나는 12개월 검색량(구글 · 네이버 합)"},
                    {"k": "시드", "v": " · ".join(seedck.get("alive", []) + [d["seed"] for d in dead])},
                    {"k": "속성 사전 (가정)", "v": " / ".join(f"{t['name']}: " + ", ".join(t["pattern"].split("|")) for t in lay["themes"] if t["name"] not in NON_ATTR)},
                    {"k": "속성 밖 구분 (가정)", "v": "선크림과 차이 · 쓰는 법: 범주를 이해하는 검색 / 제품 탐색: 속성 없이 고르는 단계의 말"},
                    {"k": "사전 갱신", "v": "처음 사전의 시드 다수가 검색량 응답이 없어 연관 검색어에 실제로 나온 단어로 속성을 다시 정함"},
                    {"k": "속성 세기", "v": "레이더 · 속성별 표는 한 검색어가 여러 속성에 들면 속성마다 셈 · 전년 동기 대비는 검색어의 주 속성 하나로 셈"},
                    {"k": "증감률 (가정)", "v": f"최근 3개월(마지막 달 제외) ÷ 전년 같은 3개월 · 전년 같은 3개월 {gate:,}건 이상 검색어 {min_n}개 이상일 때 방향 판정"},
                    {"k": "마지막 달", "v": f"{refm}은 일부 검색어에서 미완결 의심으로 증감률 계산에서 제외"},
                    {"k": "작성 분담", "v": "수치 계산은 스크립트 · 메시지 문장은 분석가 해석 · 판정은 독립 검토자"}]}
    rev = {"type": "table", "caption": "독립 검토 기록", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}],
           "rows": [{"k": "판정", "v": a.review}, {"k": "검토자", "v": "문장을 쓰지 않은 독립 검토 에이전트"},
                    {"k": "판정일", "v": a.review_date or "미기재"}, {"k": "메모", "v": a.review_note or "미기재"}]}

    sections = [
        {"kind": "summary", "title": f"{product} 속성 단어가 든 검색은 {josa(f'«{lead}»', '과/와')} «{second}»이 가장 크고 일부 속성은 검색 신호가 없습니다",
         "blocks": [radar] + msgs + [impl, {"type": "risks", "items": risks}, nxt]},
        {"kind": "trend", "title": "속성별 전년 동기 대비와 품목 검색량 흐름", "blocks": [trend_tbl, line]},
        {"kind": "structure", "title": "속성별 검색량 · 검색 신호 없는 속성 · 브랜드", "blocks": [attr_tbl, none_tbl, other_tbl, brand_tbl]},
        {"kind": "appendix", "title": "분석 기준 · 검토 기록 · 호출 기록", "blocks": [std, rev]},
    ]
    report = {
        "meta": {"title": f"{product} 기대 속성 검증", "subtitle": f"실측 예시 · 조회일 {queried} · kr · 데이터 마지막 달 {refm}",
                 "skill": SKILL, "version": version(), "layout": "consulting", "unit": "품목", "exhibit_level": "속성",
                 "review": a.review, "no_tasks": True, "focus": [focus]},
        "thesis": {"text": thesis, "tag": "검색량 상위 표본 · 속성 사전 분류", "points": th_points[:3]},
        "exec_summary": {"situation": situation[:3], "action": checks, "risks": risks_ex[:3]},
        "basis": {"context": {"state": "예시", "note": "품목 · 시드 · 속성 사전"},
                  "rules": {"assumed": ["속성 사전의 단어", "방향 판정 기준(전년 같은 3개월 검색량 하한 · 최소 검색어 수)", "마지막 달 제외"],
                            "company": []},
                  "may_change": ["속성별 검색량(사전을 바꾸면)", "검색 신호 없는 속성(다른 표현으로 조회하면)", "증감 방향(판정 검색어가 늘면)"]},
        "boundary": boundary, "lede_html": lede,
        "support": ["속성 단어가 든 검색은 전체 검색량의 {{ATTR_SHARE}}이고, 브랜드 이름이 든 검색은 전체의 {{BRAND_SHARE}}입니다.",
                    f"이번 분석은 호출 {len(calls)}건에 {{{{CREDITS}}}}를 썼습니다."],
        "kpis": [{"fact": f"V_{kl}", "label": f"«{lead}» 검색량"}, {"fact": f"V_{k2}", "label": f"«{second}» 검색량"},
                 {"fact": f"Y_{fk}", "label": f"«{focus}» 전년 동기 대비"}, {"fact": "N_NONE", "label": "검색 신호 없는 속성"}],
        "scope": {"collected_at": queried, "latest_month": refm, "gl": "kr",
                  "selection": f"시드 {seedck.get('requested')}개 · 연관 검색어 확장 2차까지 · 검색어 {len(uni)}개",
                  "missing": f"검색량 응답이 없는 시드 {len(dead)}개 · 0으로 채우지 않음",
                  "excluded": "같은 검색의 중복 · 마지막 달(증감률 계산)",
                  "windows": {"검색량 12개월": f"{refm}로 끝나는 12개월", "전년 동기 대비": "최근 3개월(마지막 달 제외) · 전년 같은 3개월"}},
        "facts": facts,
        "metrics": [m_ for m_ in metrics.values() if any(f["metric"] == m_["id"] for f in facts.values()) or m_["id"] in ("vol12", "month_vol")],
        "provenance": {"calls": calls, "currency": "크레딧", "estimate": float(sum(e.get("est") or 0 for e in ledger))},
        "sections": sections,
    }
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"report.json: {a.out} · 사실 {len(facts)} · 호출 {len(calls)}건 · 초점 «{focus}» · 레이더 축 {len(axes)}(신호 없음 {len(none_)}) · {thesis}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
