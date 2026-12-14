#!/usr/bin/env python3
"""저장된 실행 폴더 → 리포트 세 문서(분석 리포트 · 전략 브리프 · 부록)의 입력 report.json.

  python3 to_report.py <실행 폴더> -o report.json [--review PASS --review-note "…" --review-date 2026-12-14]
  python3 render_report.py report.json -o report.html

읽는 것(저장본만 · API 호출 없음 · 0크레딧):
  cross_country_<카테고리>.csv · cross_country_<카테고리>_keywords.csv  (cross_country.py compare 출력)
  all_<gl>.json   (2단 월별 검색량 응답 · 비교 창 검색량과 시즌 흐름)
  concepts.json   (동의어 마스터 · 기준 검색어 · 제외어)
  ledger.json     (호출 기록 · 이번 분석 크레딧 · 계정의 월간 누적은 쓰지 않는다)
같은 폴더를 다시 넣으면 같은 report.json 이 나온다(정렬 · 반올림 고정).

숫자는 모두 facts 에 계산 근거와 함께 넣고, 문장은 {{ID}} 로만 부른다. 핵심 판단 · 후속 검증 질문은
cross_country.py 의 답 단계(answer_step)와 같은 규칙으로 고른다(초점 개념 · 연계 스킬).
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
import cross_country as cc  # noqa: E402  답 단계 규칙을 그대로 쓴다

SKILL = "compare-markets-across-countries"
COUNTRY = cc.COUNTRY
ANCHOR = "__anchor__"


def version() -> str:
    m = re.search(r'version:\s*"([^"]+)"', (HERE.parent / "SKILL.md").read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def words(t: str) -> str:
    """답 단계 문구의 작업 말 → 리포트 화면 말."""
    t = re.sub(r"기준어(?! 검색어)", "기준 검색어", str(t or ""))
    return t.replace("동의어 마스터", "동의어 표").replace("개념 검색어", "유형 검색어").replace("상위어", "일반 검색어")


def num(v):
    """CSV 칸 → 수(빈칸은 "") — cross_country.compare 가 쓰는 행 모양과 같게."""
    if v in ("", None):
        return ""
    try:
        f = float(v)
    except ValueError:
        return v
    return int(f) if f.is_integer() and "." not in str(v) else f


def clean(s) -> str:
    """옛 판 상태 문구의 줄표를 화면 문구 기준(가운뎃점)으로."""
    return re.sub(r"\s*—\s*", " · ", str(s or "")).strip()


def short(label: str) -> str:
    """«무기자차(미네랄·논케미컬)» → «무기자차» · «톤업·틴티드» → «톤업»."""
    return re.split(r"[(·]", label or "")[0].strip() or label


def josa(word: str, pair: str) -> str:
    """받침에 맞는 조사 — pair 는 «은/는» · «이/가» · «과/와»(앞이 받침 있을 때)."""
    w = re.sub(r"[»)\]\s]+$", "", word or "")
    ch = w[-1:] if w else ""
    has = "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0
    a, b = pair.split("/")
    return word + (a if has else b)


def shift(month: str, n: int) -> str:
    y, m = int(month[:4]), int(month[5:7]) - n
    while m <= 0:
        m += 12; y -= 1
    return f"{y:04d}-{m:02d}"


def months(end: str, size: int) -> list:
    return [shift(end, size - 1 - i) for i in range(size)]


def load_json(p):
    d = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    return d.get("data", d) if isinstance(d, dict) else d


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", help="실행 폴더")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--review", default="미검토", help="독립 검토 판정(PASS · REVISE · 미검토)")
    ap.add_argument("--review-note", default="")
    ap.add_argument("--review-date", default="")
    a = ap.parse_args(argv)
    run = pathlib.Path(a.run)

    main_csv = next(p for p in sorted(run.glob("cross_country_*.csv")) if not p.stem.endswith("_keywords"))
    cat_key = main_csv.stem[len("cross_country_"):]
    rows = [{k: num(v) if k not in ("country", "concept_id", "concept_label", "peak_month", "data_ref_month",
                                       "window_end", "base_country") else v for k, v in r.items()}
            for r in csv.DictReader(main_csv.open(encoding="utf-8-sig"))]
    kws = list(csv.DictReader((run / f"cross_country_{cat_key}_keywords.csv").open(encoding="utf-8-sig")))
    concepts = json.loads((run / "concepts.json").read_text(encoding="utf-8"))
    ledger = json.loads((run / "ledger.json").read_text(encoding="utf-8"))

    base = rows[0]["base_country"]
    gls = [base] + sorted({r["country"] for r in rows} - {base}, key=lambda g: list(COUNTRY).index(g) if g in COUNTRY else 9)
    cids = [c["id"] for c in concepts["concepts"] if any(r["concept_id"] == c["id"] for r in rows)]
    label = {c["id"]: short(c["label"]) for c in concepts["concepts"]}
    full = {c["id"]: c["label"] for c in concepts["concepts"]}
    cat = concepts["anchor"][base][0]
    cell = {(r["concept_id"], r["country"]): r for r in rows}
    end = rows[0]["window_end"]
    refm = rows[0]["data_ref_month"]
    cur, prev, prof = months(end, 3), [shift(x, 12) for x in months(end, 3)], months(end, 12)
    queried = ledger[0]["at"][:10]

    # ── 호출 기록 (원장 순서 = C1…) ────────────────────────────────────
    calls, call_of = [], {}
    for i, e in enumerate(ledger, 1):
        out = e.get("out") or ""
        gl = re.search(r"_(\w\w)\.json$", out).group(1)
        body = run / f"body_{out}"
        n_kw = len(json.loads(body.read_text(encoding="utf-8"))["keywords"]) if body.is_file() else e.get("returned")
        stage1 = "ads_metrics" in (e.get("note") or "") or out.startswith("screen_")
        cid = f"C{i}"
        call_of[("1" if stage1 else "2", gl)] = cid
        calls.append({"id": cid, "step": "1차 선별" if stage1 else "월별 조회",
                      "at": e["at"].replace("T", " ")[:16], "tool": "keyword_info",
                      "params": (f"12개월 검색량 요약 조회 · 국가 {gl} · 검색어 {n_kw}개" if stage1
                                 else f"월별 검색량 · 성 · 연령 조회 · 국가 {gl} · 검색어 {n_kw}개"),
                      "purpose": ("동의어 후보의 12개월 검색량으로 월별 조회 대상 선별" if stage1
                                  else "선별된 검색어의 월별 검색량 · 성 · 연령(한국만 반환)"),
                      "returned": e.get("returned"), "cost": e.get("cost"), "raw": out,
                      "data_through": None if stage1 else refm, "status": "ok"})
    src2 = {gl: call_of.get(("2", gl), calls[-1]["id"]) for gl in gls}

    # ── 원자료: 대표 검색어의 비교 창 · 시즌 흐름 ───────────────────────
    raw = {gl: {d["keyword"]: d for d in load_json(run / f"all_{gl}.json")} for gl in gls}
    reps = {}
    for k in kws:
        if k["representative"] == "True":
            reps.setdefault((k["country"], k["concept_id"]), []).append(k["keyword"])
    rep = {key: max(v, key=lambda kw: max(int(x["volume_total"] or 0) for x in kws if x["keyword"] == kw)) for key, v in reps.items()}

    def mv(gl, cid):
        """그 칸의 묶음 대표 검색어(묶음마다 하나)를 달마다 더한 값 — cross_country 의 성장 · 시즌 기준과 같다."""
        out = {}
        for kw in reps.get((gl, cid), []):
            for m in (raw[gl].get(kw) or {}).get("monthly_volume") or []:
                out[m["month"]] = out.get(m["month"], 0) + (m.get("total") or 0)
        return out

    facts, metrics = {}, {}

    def F(fid, value, unit, lab, src, calc, metric, signed=False, digits=None):
        facts[fid] = {"value": value, "unit": unit, "label": lab, "source": src, "calc": calc, "metric": metric}
        if signed:
            facts[fid]["signed"] = True
        if digits is not None:
            facts[fid]["digits"] = digits
        return "{{" + fid + "}}"

    def M(mid, name, kind, formula, unit, source=None, inputs=None, threshold=None, note=None):
        metrics[mid] = {k: v for k, v in (("id", mid), ("name", name), ("kind", kind), ("source", source), ("inputs", inputs),
                                          ("formula", formula), ("unit", unit), ("threshold", threshold), ("note", note)) if v not in (None, [])}

    M("month_vol", "검색어 월 검색량", "원값", "응답 값 그대로(한국은 구글 · 네이버 합, 미국 · 일본은 합계만)", "건",
      source="월별 검색량 조회 → 월별 검색량", note="리포트에 낱개로 싣지 않음")
    M("vol12", "유형 12개월 검색량", "집계", "시즌 프로필 기간 12개월 월 검색량 합 · 표기만 다른 검색어 묶음은 가장 큰 값 하나(보수 기준) 또는 합(표기 합산)",
      "건", inputs=["month_vol"])
    M("share", "기준 검색어 대비 비율", "파생", "유형 12개월 검색량 ÷ 그 나라 기준 검색어 12개월 검색량 × 100(보수 기준은 보수 기준끼리 · 표기 합산은 합산끼리)",
      "%", inputs=["vol12"], note="나라 안 상대 지표 · 국가 간 절대 검색량 비교 아님")
    M("win3", "3개월 검색량", "집계", "비교 창 3개월의 대표 검색어 월 검색량 합(대표 = 묶음 안 12개월 검색량 최대)", "건", inputs=["month_vol"])
    M("yoy3", "3개월 전년 동기 대비", "파생", "(최근 3개월 합 − 전년 같은 3개월 합) ÷ 전년 같은 3개월 합 × 100", "%", inputs=["win3"])
    M("abs3", "3개월 절대 증감", "파생", "최근 3개월 합 − 전년 같은 3개월 합", "건", inputs=["win3"])
    M("corr", "기준국 대비 시즌 상관", "파생", "12개월 월별 비중의 피어슨 상관(기준국 같은 유형과 비교)", "", inputs=["month_vol"])
    M("cells", "판정 조합 수", "판정", "유형 × 국가 조합 가운데 조건에 해당하는 조합의 수", "개")
    M("credits", "이번 분석 크레딧", "집계", "호출 기록의 호출별 비용 합", "크레딧", source="호출 기록 → 비용")

    def gid(cid, gl):
        return f"{re.sub(r'[^A-Z0-9]', '_', cid.upper())}_{gl.upper()}"

    def lab_of(r, field="yoy"):
        if field == "yoy":
            return "[추정]" if r.get("bucket_warning") or r.get("variant_yoy_split") else "[실제 데이터]"
        return "[추정]" if r.get("multi_variant_groups") or r.get("bucket_warning") else "[실제 데이터]"

    win = {}
    for (cid, gl), r in cell.items():
        k = gid(cid, gl)
        s = mv(gl, cid)
        c3 = sum(s.get(x) or 0 for x in cur)
        p3 = sum(s.get(x) or 0 for x in prev)
        if r["prev_year_window_volume"] != "" and p3 != r["prev_year_window_volume"]:
            sys.exit(f"{gl}/{cid}: 저장 응답의 전년 3개월 합 {p3} 이 비교 표 {r['prev_year_window_volume']} 와 다르다 — 같은 실행의 파일인지 확인")
        if r["yoy_3m"] != "" and p3 and abs((c3 - p3) / p3 - r["yoy_3m"]) > 0.0005:
            sys.exit(f"{gl}/{cid}: 저장 응답의 증감률이 비교 표와 다르다")
        win[(cid, gl)] = (p3, c3)
        if cid == ANCHOR:
            continue
        F(f"IX_{k}", round(r["volume_12m_lo"] / r["anchor_volume_12m_lo"] * 100, 1), "%", lab_of(r, "ix"), src2[gl],
          f"{COUNTRY[gl]} {label[cid]} 12개월({prof[0]}~{prof[-1]}) 검색량 보수 기준 {r['volume_12m_lo']:,}건 ÷ 기준 검색어 보수 기준 {r['anchor_volume_12m_lo']:,}건 × 100",
          "share", digits=1)
        if r["index_vs_anchor_hi"] not in ("", r["index_vs_anchor_lo"]):
            F(f"IXH_{k}", round(r["volume_12m_hi"] / r["anchor_volume_12m_hi"] * 100, 1), "%", "[추정]", src2[gl],
              f"{COUNTRY[gl]} {label[cid]} 검색량 표기 합산 {r['volume_12m_hi']:,}건 ÷ 기준 검색어 표기 합산 {r['anchor_volume_12m_hi']:,}건 × 100",
              "share", digits=1)
        if r["yoy_3m"] != "":
            F(f"G_{k}", round((c3 - p3) / p3 * 100, 1), "%", lab_of(r), src2[gl],
              f"묶음 대표 검색어 " + " · ".join(f"«{k}»" for k in reps.get((gl, cid), [])) + f" {cur[0]}~{cur[-1]} 합 {c3:,}건 vs {prev[0]}~{prev[-1]} 합 {p3:,}건"
              + (f" · {clean(r['bucket_warning'])}" if r.get("bucket_warning") else ""), "yoy3", signed=True)
            F(f"GA_{k}", c3 - p3, "건", lab_of(r), src2[gl], f"{cur[0]}~{cur[-1]} 합 − {prev[0]}~{prev[-1]} 합", "abs3", signed=True)
        if gl != base and r["season_corr_vs_base"] != "":
            F(f"SC_{k}", r["season_corr_vs_base"], "", "[추정]", src2[gl],
              f"{COUNTRY[gl]} · {COUNTRY[base]} {label[cid]} 12개월 월별 비중 상관", "corr", digits=2)

    # ── 초점: 답 단계와 같은 규칙(cross_country.answer_step) ─────────────
    flips = [f"{r['concept_id']}/{r['country']}" for r in rows if r.get("index_rank_flip")]
    ans = cc.answer_step(rows, base, {gl: refm for gl in gls}, flips)
    concept_rows = [r for r in rows if r["concept_id"] != ANCHOR]
    by = {c: [r for r in concept_rows if r["concept_id"] == c] for c in cids}
    clean_rows = {c: [r for r in rs if r["yoy_3m"] != "" and not r.get("bucket_warning") and not r.get("offseason_flag")
                      and not r.get("variant_yoy_split")] for c, rs in by.items()}
    spread = {c: rs for c, rs in clean_rows.items() if len(rs) >= 2}
    if spread:
        focus = max(spread, key=lambda c: max(r["yoy_3m"] for r in spread[c]) - min(r["yoy_3m"] for r in spread[c]))
    else:
        idx = {c: [r for r in rs if r["index_vs_anchor_lo"] not in ("", 0) and r["index_vs_anchor_hi"] != ""
                   and not r.get("index_rank_flip")] for c, rs in by.items()}
        idx = {c: rs for c, rs in idx.items() if len(rs) >= 2}
        focus = max(idx, key=lambda c: max(r["index_vs_anchor_lo"] for r in idx[c]) / min(r["index_vs_anchor_lo"] for r in idx[c]))
    frs = sorted(by[focus], key=lambda r: -r["index_vs_anchor_lo"])
    hi_gl, lo_gl = frs[0]["country"], frs[-1]["country"]
    fl = label[focus]
    ix = lambda c, g: "{{IX_" + gid(c, g) + "}}"
    g_ = lambda c, g: "{{G_" + gid(c, g) + "}}"

    # 나라별 비율 최대 유형 — 하한 · 상한 모두에서 가장 커야 그 나라 최대로 쓴다(SKILL.md STEP 5)
    top = {}
    for gl in gls:
        rs = [r for r in concept_rows if r["country"] == gl and r["index_vs_anchor_lo"] != ""]
        lo_top = max(rs, key=lambda r: r["index_vs_anchor_lo"])
        hi_top = max(rs, key=lambda r: r["index_vs_anchor_hi"] if r["index_vs_anchor_hi"] != "" else r["index_vs_anchor_lo"])
        top[gl] = lo_top["concept_id"] if lo_top is hi_top else None

    # 성장: 근거 등급 실제 데이터 칸 중 증감 폭이 가장 큰 칸
    real = [r for r in concept_rows if r["yoy_3m"] != "" and lab_of(r) == "[실제 데이터]"]
    gmax = max(real, key=lambda r: abs(r["yoy_3m"])) if real else None

    n_bucket = sum(1 for r in rows if r.get("bucket_warning"))
    n_thin = sum(1 for r in concept_rows if r["groups_used"] == 1)
    n_cells = len(concept_rows)
    F("N_CELLS", n_cells, "개", "[실제 데이터]", calls[-1]["id"], f"유형 {len(cids)}개 × 국가 {len(gls)}개", "cells")
    F("N_BUCKET", n_bucket, "개", "[추정]", calls[-1]["id"], "구글 검색량 구간 반올림 값만 있거나 표기만 다른 검색어끼리 증감 방향이 갈린 항목(기준 검색어 포함)", "cells")
    F("N_THIN", n_thin, "개", "[추정]", calls[-1]["id"], "동의어 묶음 1개로 비율을 낸 국가 · 유형 조합", "cells")
    F("N_FLIP", len(flips), "개", "[추정]", calls[-1]["id"], "보수 · 표기 합산 기준에서 국가 순위가 바뀌는 조합", "cells")
    credits = sum(c["cost"] or 0 for c in calls)
    F("CREDITS", credits, "크레딧", "[실제 데이터]", calls[-1]["id"], f"호출 {len(calls)}건 비용 합", "credits")
    if any(f"SC_{gid(c, g)}" in facts for c in cids for g in gls):
        sc = [(facts[f"SC_{gid(c, g)}"]["value"], c, g) for c in cids for g in gls if f"SC_{gid(c, g)}" in facts]
        sc_min = min(sc)
    else:
        sc_min = None

    # ── 핵심 판단 · 요약 ─────────────────────────────────────────────
    others = [g for g in gls if g not in (hi_gl, lo_gl)]
    thesis = f"«{fl}» 검색 비율은 {COUNTRY[hi_gl]} {ix(focus, hi_gl)}, {COUNTRY[lo_gl]} {ix(focus, lo_gl)}로 국가 차이가 가장 큽니다."
    th_points = [f"{COUNTRY[g]} «{fl}» 비율은 {ix(focus, g)}입니다." for g in others]
    if n_thin == n_cells:
        th_points.append("모든 국가 · 유형 조합이 동의어 묶음 1개라 동의어를 더하면 비율이 커질 수 있습니다.")
    th_points.append("비율은 그 나라 기준 검색어 대비 값이며 국가 간 절대 검색량 비교가 아닙니다.")

    situation = [f"{COUNTRY[hi_gl]} «{fl}» 비율 {ix(focus, hi_gl)}, 세 나라 중 최고" if len(gls) == 3 else f"{COUNTRY[hi_gl]} «{fl}» 비율 {ix(focus, hi_gl)}, 비교 국가 중 최고",
                 f"{COUNTRY[lo_gl]} «{fl}» 비율 {ix(focus, lo_gl)}, 세 나라 중 최저" if len(gls) == 3 else f"{COUNTRY[lo_gl]} «{fl}» 비율 {ix(focus, lo_gl)}"]
    if gmax:
        situation.append(f"{COUNTRY[gmax['country']]} «{label[gmax['concept_id']]}» 3개월 검색량 전년 동기 대비 {g_(gmax['concept_id'], gmax['country'])}")
    checks = [words(re.sub(r"^Q\d+\s*", "", x)) + " 검증" for x in ans["checks"]]
    risks_ex = [f"구글 반올림 값 또는 표기별 증감 방향 불일치 {{{{N_BUCKET}}}}, 증감률 추정치",
                f"동의어 묶음 1개로 집계한 국가 · 유형 조합 {{{{N_THIN}}}}, 비율 과소 가능",
                "국가 간 절대 검색량 비교 불가, 나라 안 비율만 비교"]

    lede = (f"{cat} 일반 검색 대비 «{fl}» 검색 비율은 " + ", ".join(f"{COUNTRY[g]} {ix(focus, g)}" for g in [r['country'] for r in frs])
            + "입니다. 비율은 나라마다 그 나라 기준 검색어로 나눈 값이므로 국가 간 절대 검색량 비교가 아닙니다."
            f"<br><b>먼저 검증할 질문</b> {COUNTRY[hi_gl]} 하위 시장에서도 «{fl}» 비율이 높은지 확인합니다")
    boundary = (f"{cat} 검색을 {' · '.join(COUNTRY[g] for g in gls)}에서 같은 유형의 동의어로 묶어 {prof[0]}~{prof[-1]} 12개월 검색량으로 비교했습니다. "
                f"유형별 비율의 분모는 그 나라 기준 검색어 검색량입니다. 이 자료로는 판매 · 변화 원인 · 국가 간 절대 시장 크기를 알 수 없습니다. "
                "비교 유형과 기준 검색어는 예시로 둔 설정입니다.")

    # ── 차트 · 표 ────────────────────────────────────────────────────
    src_txt = "월별 검색량 조회 응답(호출 기록 참고)"
    heat = {"type": "chart", "chart": "heatmap",
            "meta": {"title": "유형별 국가 비율", "takeaway": "칸 = 그 나라 기준 검색어 대비 유형 검색 비율(보수 기준) · 칸 아래 = 유형 12개월 검색량(보수 기준)",
                     "period": f"{prof[0]}~{prof[-1]}", "unit": "% · 칸 아래 건(12개월 합)",
                     "method": "유형 동의어 12개월 검색량 ÷ 기준 검색어 12개월 검색량 · 표기만 다른 검색어는 가장 큰 값 하나(보수 기준)",
                     "source": src_txt, "limits": "나라 안 상대 지표 · 국가 간 절대 검색량 비교 아님 · 동의어 묶음 1개 조합은 비율 과소 가능"},
            "data": {"rows": [label[c] for c in cids], "cols": [COUNTRY[g] for g in gls],
                     "values": [[round(cell[(c, g)]["volume_12m_lo"] / cell[(c, g)]["anchor_volume_12m_lo"] * 100, 1) if (c, g) in cell and cell[(c, g)]["index_vs_anchor_lo"] != "" else None for g in gls] for c in cids],
                     "raw": [[cell[(c, g)]["volume_12m_lo"] if (c, g) in cell else None for g in gls] for c in cids]}}
    blabels, bvals, babs = [], [], []
    for c in cids:
        for g in gls:
            r = cell.get((c, g))
            if r and r["yoy_3m"] != "":
                p3, c3 = win[(c, g)]
                blabels.append(f"{label[c]} · {COUNTRY[g]}" + (" · 추정" if lab_of(r) == "[추정]" else ""))
                bvals.append(round((c3 - p3) / p3 * 100, 1))
                babs.append(c3 - p3)
    bar = {"type": "chart", "chart": "bar",
           "meta": {"title": "유형별 3개월 증감률", "takeaway": "막대 = 최근 3개월 검색량 전년 동기 대비 증감률 · 옆 숫자 = 절대 증감 · «추정» = 구글 반올림 값 또는 표기별 방향 갈림",
                    "period": f"{cur[0]}~{cur[-1]} vs {prev[0]}~{prev[-1]}", "unit": "% · 옆 숫자 = 절대 증감(건)",
                    "method": "묶음 대표 검색어(12개월 검색량 최대)의 3개월 합 비교", "source": src_txt,
                    "limits": "미국 · 일본은 구글 구간 반올림 값만 있어 증감률이 0으로 보이거나 거칠 수 있음 · 원인 판정 아님"},
           "data": {"labels": blabels, "values": bvals, "abs": babs, "value_unit": "%"}}

    yoy_rows = []
    for c in [ANCHOR] + cids:
        for g in gls:
            r = cell.get((c, g))
            if not r or r["yoy_3m"] == "":
                continue
            p3, c3 = win[(c, g)]
            yoy_rows.append({"c": "기준 검색어" if c == ANCHOR else label[c], "g": COUNTRY[g], "b": p3, "n": c3, "d": c3 - p3,
                             "p": round((c3 - p3) / p3 * 100, 1) if p3 else None, "l": lab_of(r).strip("[]"),
                             "w": clean(r.get("variant_yoy_split")) or ("구글 반올림 값" if r.get("bucket_warning") else "")})
    yoy_tbl = {"type": "table", "caption": "3개월 전년 동기 대비",
               "meta": {"period": f"{cur[0]}~{cur[-1]} vs {prev[0]}~{prev[-1]}", "unit": "건 · %", "method": "묶음 대표 검색어의 3개월 합 비교",
                        "source": src_txt, "limits": "표기별 방향이 갈린 항목은 대표 검색어 선택에 따라 방향이 바뀜"},
               "columns": [{"key": "c", "label": "유형"}, {"key": "g", "label": "국가"},
                           {"key": "b", "label": f"전년 3개월 {prev[0]}~{prev[-1]}", "role": "base"},
                           {"key": "n", "label": f"최근 3개월 {cur[0]}~{cur[-1]}", "role": "compare"},
                           {"key": "d", "label": "절대 증감", "role": "abs_change"}, {"key": "p", "label": "증감률", "role": "pct_change"},
                           {"key": "l", "label": "근거 등급"}, {"key": "w", "label": "단서"}],
               "rows": yoy_rows}

    series = []
    for g in gls:
        s = mv(g, ANCHOR)
        tot = sum(s.get(x) or 0 for x in prof)
        series.append({"name": f"{COUNTRY[g]} 기준 검색어", "values": [round((s.get(x) or 0) / tot * 100, 1) if tot else None for x in prof]})
    season = {"type": "chart", "chart": "line",
              "meta": {"title": "나라별 월별 검색 비중", "takeaway": "선 = 12개월 검색량 가운데 그달 비중 · 성수기 위치 비교",
                       "period": f"{prof[0]}~{prof[-1]}", "unit": "%(12개월 합 대비 월별 비중)",
                       "method": "나라별 기준 검색어 대표 검색어의 월 검색량 ÷ 12개월 합", "source": src_txt,
                       "limits": "한 해 흐름 · 전년 반복 여부 미확인"},
              "data": {"x": prof, "series": series, "normalized": True}}

    ix_rows = []
    for c in cids:
        for g in gls:
            r = cell.get((c, g))
            if not r:
                continue
            ix_rows.append({"c": label[c], "g": COUNTRY[g], "lo": round(r["volume_12m_lo"] / r["anchor_volume_12m_lo"] * 100, 1),
                            "hi": round(r["volume_12m_hi"] / r["anchor_volume_12m_hi"] * 100, 1),
                            "rk": f"{r['index_rank_lo']} → {r['index_rank_hi']}" + (" (바뀜)" if r.get("index_rank_flip") else ""),
                            "n": r["groups_used"]})
    ix_tbl = {"type": "table", "caption": "유형별 비율 두 기준",
              "meta": {"period": f"{prof[0]}~{prof[-1]}", "unit": "% · 순위 · 개",
                       "method": "보수 기준 = 표기만 다른 검색어 묶음의 가장 큰 값 · 표기 합산 기준 = 묶음 합(분자 · 분모 모두) · 순위 = 같은 유형 안 국가 순위(보수 → 합산)",
                       "source": src_txt, "limits": "순위가 바뀌는 조합은 한쪽으로 단정하지 않음"},
              "columns": [{"key": "c", "label": "유형"}, {"key": "g", "label": "국가"}, {"key": "lo", "label": "비율 보수 기준 %", "num": True},
                          {"key": "hi", "label": "비율 표기 합산 기준 %", "num": True}, {"key": "rk", "label": "국가 순위 보수 → 합산"},
                          {"key": "n", "label": "표기 묶음 수", "num": True}],
              "rows": ix_rows}
    top_tbl = {"type": "table", "caption": "나라별 비율 1위 유형",
               "meta": {"period": f"{prof[0]}~{prof[-1]}", "unit": "%", "method": "보수 · 표기 합산 두 기준 모두에서 가장 큰 유형만 1위로 표기",
                        "source": src_txt, "limits": "두 기준에서 1위가 다르면 «판정 보류»"},
               "columns": [{"key": "g", "label": "국가"}, {"key": "t", "label": "비율 1위 유형"}, {"key": "v", "label": "비율 보수 기준 %", "num": True}],
               "rows": [{"g": COUNTRY[g], "t": label[top[g]] if top[g] else "판정 보류",
                         "v": facts[f"IX_{gid(top[g], g)}"]["value"] if top[g] else None} for g in gls]}
    kw_rows = []
    for c in cids:
        for g in gls:
            ks = [k for k in kws if k["country"] == g and k["concept_id"] == c and k["used_in_hi"] == "True"]
            kw_rows.append({"c": label[c], "g": COUNTRY[g], "k": " · ".join(f"«{k['keyword']}»" for k in ks) or "없음",
                            "m": " · ".join(sorted({k["match_type"] for k in ks if k["match_type"]}))})
    kw_tbl = {"type": "table", "caption": "국가별 동의어 대응",
              "meta": {"period": f"{prof[0]}~{prof[-1]}", "unit": "검색어", "method": "동의어 표의 유형별 검색어 중 월별 조회를 통과한 것",
                       "source": "동의어 표 · 1차 선별 결과", "limits": "동의어가 나라 간 같은 수요를 가리킨다는 것은 가정"},
              "columns": [{"key": "c", "label": "유형"}, {"key": "g", "label": "국가"}, {"key": "k", "label": "집계한 검색어"}, {"key": "m", "label": "대응 방식"}],
              "rows": kw_rows}
    demo = [r for r in rows if r["country"] == base and r.get("f_gender_ratio") != ""]
    age = {"a10": "10대", "a20": "20대", "a30": "30대", "a40": "40대", "a50": "50대 이상"}
    demo_tbl = {"type": "table", "caption": f"{COUNTRY[base]} 유형별 고객층",
                "meta": {"period": "응답 사양 기간", "unit": "% · 연령대", "method": "대표 검색어의 성 · 연령 비율",
                         "source": "성 · 연령 조회 응답", "limits": f"성 · 연령은 {COUNTRY[base]}만 반환(조회 사양) · 다른 나라는 미반환"},
                "columns": [{"key": "c", "label": "유형"}, {"key": "f", "label": "여성 비율 %", "num": True}, {"key": "a", "label": "가장 많은 연령대"}],
                "rows": [{"c": "기준 검색어" if r["concept_id"] == ANCHOR else label[r["concept_id"]], "f": r["f_gender_ratio"],
                          "a": age.get(r["top_age_band"], r["top_age_band"])} for r in sorted(demo, key=lambda r: (r["concept_id"] != ANCHOR, cids.index(r["concept_id"]) if r["concept_id"] in cids else -1))]}

    # ── 메시지 ───────────────────────────────────────────────────────
    msgs = [{"type": "message", "id": "M1", "head": f"«{fl}» 비율은 {josa(COUNTRY[hi_gl], '이/가')} 가장 높고 {josa(COUNTRY[lo_gl], '이/가')} 가장 낮습니다",
             "points": [f"{COUNTRY[r['country']]} «{fl}» 비율은 {ix(focus, r['country'])}입니다." for r in frs][:3],
             "so_what": f"{COUNTRY[hi_gl]}에서는 {josa('«' + fl + '»', '이/가')} {cat} 검색 안에서 큰 비중을 차지하는 유형입니다 (해석)",
             "strength": "중간" if any(r["groups_used"] == 1 for r in by[focus]) else "높음",
             "note": ("모든 국가 · 유형 조합이 동의어 묶음 1개라 비율 과소 가능" if n_thin == n_cells else "동의어 묶음 1개 조합은 비율 과소 가능") if any(r["groups_used"] == 1 for r in by[focus]) else ""}]
    tops = [g for g in gls if top[g]]
    if len({top[g] for g in tops}) > 1:
        msgs.append({"type": "message", "id": "M2", "head": "나라마다 비율 1위 유형이 다릅니다",
                     "points": [f"{josa(COUNTRY[g], '은/는')} «{label[top[g]]}» 비율이 {ix(top[g], g)}로 가장 높습니다." for g in tops][:3],
                     "so_what": "나라별 제품 유형 우선순위를 따로 두는 근거 후보입니다 (가설)",
                     "strength": "중간", "note": "보수 · 표기 합산 두 기준 모두에서 1위인 유형만 표기"})
    if gmax:
        c, g = gmax["concept_id"], gmax["country"]
        pts = [f"{COUNTRY[g]} «{label[c]}» 최근 3개월 검색량은 전년 동기 대비 {g_(c, g)}({{{{GA_{gid(c, g)}}}}})입니다."]
        pts += [f"{COUNTRY[o]} {josa('«' + label[c] + '»', '은/는')} {g_(c, o)}입니다 [추정]." for o in gls if o != g and f"G_{gid(c, o)}" in facts][:2]
        msgs.append({"type": "message", "id": f"M{len(msgs) + 1}",
                     "head": f"{COUNTRY[g]} «{label[c]}» 최근 3개월 검색량은 전년 동기보다 {'적습니다' if gmax['yoy_3m'] < 0 else '많습니다'}",
                     "points": pts,
                     "so_what": f"{COUNTRY[g]}에서 «{label[c]}» 검색 관심이 전년 같은 시기보다 {'낮은' if gmax['yoy_3m'] < 0 else '높은'} 상태입니다 (해석)",
                     "strength": "낮음", "note": "3개월 한 구간 비교 · 다른 나라 값은 구글 반올림 값이어서 방향 비교 보류 · 원인 판정 아님"})

    risks = [
        "검색은 판매가 아닙니다. 비율은 검색 관심의 구성이며 판매 비중이나 시장 점유가 아닙니다.",
        "비율의 분모는 나라마다 다른 기준 검색어입니다. 국가 간 절대 검색량이나 시장 크기를 비교한 값이 아닙니다.",
        "동의어가 나라 간 같은 수요를 가리킨다는 것은 가정입니다. 대응 방식이 «유사 대응»인 조합은 해석에 주의가 필요합니다.",
        f"동의어 묶음 1개로 집계한 국가 · 유형 조합은 {{{{N_THIN}}}}입니다. 다른 동의어를 더하면 그 조합의 비율이 커질 수 있습니다.",
        f"미국 · 일본은 구글 검색량 구간 반올림 값만 있어 증감률이 거칩니다. 반올림 값이거나 표기별 증감 방향이 다른 항목은 기준 검색어 포함 {{{{N_BUCKET}}}}입니다.",
        f"데이터 마지막 달({refm})은 집계가 끝나지 않았을 수 있어 제외하고 {end}까지 분석했습니다.",
    ]
    if flips:
        risks.append(f"보수 기준과 표기 합산 기준에서 국가 순위가 바뀌는 조합이 {{{{N_FLIP}}}} 있어 그 유형의 국가 순위는 단정하지 않습니다.")

    def q_block(q):
        br = []
        for b in q["branches"]:
            k, _, v = b.partition(": ")
            br.append({"if": words(k.strip()), "then": words(v.strip())})
        out = {"q": words(q["q"]), "how": words(q["how"]), "cost": words(q["cost"]), "branches": br}
        if q.get("skill"):
            out["skill"] = q["skill"]
            out["pass"] = [{"label": "국가", "value": hi_gl}, {"label": "기준 검색어", "value": " · ".join(concepts["anchor"][hi_gl])},
                           {"label": f"«{fl}» 검색어", "value": rep.get((hi_gl, focus), "")}, {"label": "데이터 마지막 달", "value": refm}]
        else:   # 기준 검색어를 바꿔 이 스킬을 다시 쓴다
            out["skill"] = SKILL
            out["pass"] = [{"label": "국가", "value": " · ".join(gls)}, {"label": "동의어 표", "file": "concepts.json"}]
        return out
    nxt = {"type": "next", "steps": [words(re.sub(r"^Q\d+\s*", "", x)) for x in ans["checks"]],
           "questions": [q_block(q) for q in ans["questions"]]}
    impl = {"type": "implication",
            "html": f"이 결과는 나라별 {cat} 검색 관심의 유형 구성을 보인 것이므로, 진출 국가와 주력 유형은 그 나라 시장 구조와 사내 판매 자료로 함께 판단하기를 권합니다.",
            "unreviewed": ["판매 · 유통 · 가격 자료", "나라별 규제와 표기 기준", "국가 간 절대 시장 크기", "브랜드가 붙은 검색"]}

    # ── 부록 ─────────────────────────────────────────────────────────
    std = {"type": "table", "caption": "분석 기준 · 항목별 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
           "rows": [{"k": "분석 시점", "v": f"분석 마지막 달 {end} · 데이터 마지막 달 {refm}(집계 제외) · 조회일 {queried}"},
                    {"k": "분석 기간", "v": f"비율 {prof[0]}~{prof[-1]} · 증감 {cur[0]}~{cur[-1]} vs {prev[0]}~{prev[-1]}"},
                    {"k": "비교 국가", "v": " · ".join(f"{COUNTRY[g]}({g})" for g in gls) + f" · 시즌 기준국 {COUNTRY[base]}"},
                    {"k": "기준 검색어 (가정)", "v": " / ".join(f"{COUNTRY[g]} " + " · ".join(concepts['anchor'][g]) for g in gls)},
                    {"k": "비교 유형", "v": " · ".join(full[c] for c in cids)},
                    {"k": "표기 처리", "v": "표기만 다른 검색어는 묶음으로 두고 보수 기준(가장 큰 값)과 표기 합산 기준(합)을 함께 산출 · 순위는 보수 기준"},
                    {"k": "중복 처리", "v": "월별 검색량이 완전히 같은 검색어는 같은 검색으로 보고 한 번만 집계"},
                    {"k": "제외 대상", "v": " / ".join(f"{COUNTRY[g]} " + " · ".join(v) for g, v in concepts.get("exclude", {}).items())},
                    {"k": "성장률 근거 등급", "v": "구글 반올림 값만 있거나 표기별 방향이 갈린 항목은 추정"},
                    {"k": "작성 분담", "v": "수치 계산은 스크립트 · 메시지 문장은 분석가 해석 · 판정은 독립 검토자"}]}
    rev = {"type": "table", "caption": "독립 검토 기록", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}],
           "rows": [{"k": "판정", "v": a.review}, {"k": "검토자", "v": "문장을 쓰지 않은 독립 검토 에이전트"},
                    {"k": "판정일", "v": a.review_date or "미기재"}, {"k": "메모", "v": a.review_note or "지적 없음"}]}

    sections = [
        {"kind": "summary", "title": f"«{fl}» 비율의 국가 차이가 가장 크고 나라마다 1위 유형이 다릅니다",
         "blocks": [heat, bar] + msgs + [impl, {"type": "risks", "items": risks}, nxt]},
        {"kind": "trend", "title": "3개월 전년 동기 대비와 나라별 월별 흐름", "blocks": [yoy_tbl, season]},
        {"kind": "structure", "title": "유형별 비율 범위 · 나라별 1위 유형 · 동의어 대응 · 고객층",
         "blocks": [ix_tbl, top_tbl, kw_tbl] + ([demo_tbl] if demo else [])},
        {"kind": "appendix", "title": "분석 기준 · 검토 기록 · 호출 기록", "blocks": [std, rev]},
    ]
    report = {
        "meta": {"title": f"{cat} 국가별 유형 비교", "subtitle": f"실측 예시 · 조회일 {queried} · {' · '.join(gls)} · 분석 월 {end}",
                 "skill": SKILL, "version": version(), "layout": "consulting", "unit": "품목", "exhibit_level": "유형",
                 "review": a.review, "no_tasks": True, "focus": [fl]},
        "thesis": {"text": thesis, "tag": "검색량 기준 근사 · 나라 안 상대 지표", "points": th_points[:3]},
        "exec_summary": {"situation": situation[:3], "action": checks[:3], "risks": risks_ex},
        "basis": {"context": {"state": "예시", "note": "비교 국가 · 유형 · 기준 검색어"},
                  "rules": {"assumed": ["동의어가 나라 간 같은 수요를 가리킨다는 전제", "나라별 기준 검색어 선택", "1차 선별 검색량 기준", "성장률 산출 검색량 기준"],
                            "company": []},
                  "may_change": ["유형별 국가 순위(기준 검색어를 바꾸면)", "나라별 1위 유형(표기를 늘리면)", "동의어 묶음 1개 조합의 비율(동의어를 더하면)"]},
        "boundary": boundary, "lede_html": lede,
        "support": ([f"{josa(COUNTRY[sc_min[2]], '과/와')} {COUNTRY[base]}의 «{label[sc_min[1]]}» 월별 흐름 상관은 {{{{SC_{gid(sc_min[1], sc_min[2])}}}}}로 비교 칸 가운데 가장 낮습니다."] if sc_min else [])
                   + [f"이번 분석은 호출 {len(calls)}건에 {{{{CREDITS}}}}를 썼습니다."],
        "kpis": [{"fact": f"IX_{gid(focus, r['country'])}", "label": f"{COUNTRY[r['country']]} «{fl}» 비율"} for r in frs][:3]
                + [{"fact": "N_CELLS", "label": "비교한 국가 · 유형 조합"}],
        "scope": {"collected_at": queried, "latest_month": end, "gl": " · ".join(gls),
                  "selection": f"나라별 {cat} 기준 검색어와 유형 동의어 {len(cids)}개(" + " · ".join(label[c] for c in cids) + ") · 표기 묶음 단위",
                  "missing": "빈 달은 0으로 채우지 않음 · 빈 달이 있는 검색어는 해당 비교에서 제외",
                  "excluded": "다른 품목을 포괄하는 말(제외어) · 브랜드가 붙은 검색 · 동의어 표에 없는 반환 검색어",
                  "windows": {"비율 12개월": f"{prof[0]}~{prof[-1]}", "최근 3개월": f"{cur[0]}~{cur[-1]}", "전년 3개월": f"{prev[0]}~{prev[-1]}"}},
        "facts": facts,
        "metrics": [m for m in metrics.values() if any(f["metric"] == m["id"] for f in facts.values()) or m["id"] == "month_vol"],
        "provenance": {"calls": calls, "currency": "크레딧", "estimate": float(sum(e.get("est") or 0 for e in ledger))},
        "sections": sections,
    }
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"report.json: {a.out} · 사실 {len(facts)} · 호출 {len(calls)}건 · 초점 «{fl}» · {thesis}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
