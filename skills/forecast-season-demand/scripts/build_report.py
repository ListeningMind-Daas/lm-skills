#!/usr/bin/env python3
"""STEP 10 · 저장된 계산 결과(forecast_result.json) + 수집 원장(ledger.json) + 해석(analysis.json) → report.json (컨설팅 한 장).

  python3 scripts/build_report.py brief       out/forecast_result.json --ledger ledger.json --category 선크림
  python3 scripts/build_report.py review-task out/forecast_result.json --ledger ledger.json --category 선크림 --analysis analysis.json
  python3 scripts/build_report.py review      out/forecast_result.json --analysis analysis.json --verdict PASS --by "검토자"
  python3 scripts/build_report.py assemble    out/forecast_result.json --ledger ledger.json --category 선크림 --analysis analysis.json -o report.json
  python3 scripts/render_report.py report.json -o report.html

누가 무엇을 하나 (분석 계층 규칙 — 한 단계 아래가 주인공이다):
- 이 스크립트: 숫자(사실 목록) · 그림 · 표 · **상위(품목)와 다르게 움직이는 세그먼트 후보**까지 만든다. 문장을 지어내지 않는다.
- 해석 단계(에이전트): `brief` 가 낸 입력만 읽고 `analysis.json` 에 답 · 메시지 · 의미 · 할 일을 쓴다. 숫자는 사실 ID 로만.
- 쓰지 않은 검토자: `review-task` 가 낸 과제로 PASS · REVISE 를 판정하고 `review` 로 기록한다(해석 파일 지문에 묶인다).
- `assemble`: 해석을 검사하고(칸 · 후보 인용 · 글 규칙 · 날짜 · 글자 수) 어긋나면 조립하지 않는다. 검토 기록이 없으면 한 장에 «검토 전 초안»이 찍힌다.

품목을 입력했으므로 핵심 그림과 메시지의 주인공은 세그먼트다 — 품목 합계는 숫자 칩(맥락)으로만 둔다.
`provenance.calls` 는 원장의 호출 줄을 그대로 옮긴다. 임계값(후보 기준 · 글자 수 상한)은 [가정]이다.
"""
import argparse, datetime, hashlib, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from forecast_core import month_add, month_diff                # noqa: E402
from render_report import prose_numbers                        # noqa: E402

LBL_REAL, LBL_EST, LBL_ASM, LBL_GAP = "[실제 데이터]", "[추정]", "[가정]", "[데이터 공백]"
# 상위와 다르게 움직인다고 보는 기준 [가정] — 후보일 뿐이고, 메시지로 쓸지는 해석 단계가 정한다
PEAK_GAP, FASTER_PP, OPPOSITE_MIN, DRIVER_SHARE, SHARE_PP = 2, 10.0, 3.0, 0.5, 2.0
TEXT_BUDGET = 1300                                             # 한 장에 쓰는 해석 글자 수 상한 [가정]
RHETORIC = ("가를 ", "가른", "쥔 ", "쥐지", "정면 대결", "추격", "몰려", "입구", "주인이 없")
JARGON = ("역위상", "게이트", "기저", "volume_trend", "시드", "limit", "r=")
ANALYSIS_KEYS = ("lede", "headings", "support", "messages", "implication", "actions")
OWNER = "상품기획 · MD · 캠페인 담당"
KIND_LABEL = {"peak": "정점이 품목과 다르다", "faster": "품목보다 빠르게 는다", "opposite": "품목과 반대로 움직인다",
              "driver": "품목 증감의 큰 몫이다", "share": "품목 안 비중이 달라진다"}


def plan_text(c, queried):
    """일정 상태 문장 — 조회일 기준 상태를 따른다. 지난 준비 · 출시 날짜를 «이때 시작하라»로 쓰지 않는다(0.1.2 결함)."""
    st, prep, launch, peak = c.get("status") or "", c.get("prep"), c.get("launch"), c.get("peak")
    if not prep or not peak:
        return None
    nxt = month_add(prep, 12)
    if st.startswith("준비 가능"):
        return f"{prep}부터 준비하면 {peak} 정점의 수요 상승에 맞출 수 있다"
    if st.startswith("준비 촉박"):
        return f"준비 권장 시점({prep})은 지났으니 {peak} 정점에 맞추려면 출시({launch})까지 준비를 줄여 잡는다"
    if st.startswith("캠페인"):
        return f"준비 · 출시 시점은 이미 지났으니 {peak} 정점은 캠페인으로 대응하고, 다음 시즌 준비는 {nxt}부터 잡는다"
    if st.startswith("시즌 진행"):
        return f"이번 시즌은 이미 진행 중이니 남은 기간은 캠페인 · 재고로 대응하고, 다음 시즌 준비는 {nxt}부터 잡는다"
    return None


def past_dates(text, queried):
    """문장 속 «…부터 · 에 시작» 날짜 중 조회 달보다 앞선 것."""
    return [m for m in re.findall(r"\b(20\d\d-\d\d)(?:부터|에 시작|에 준비)", text or "") if month_diff(queried, m) < 0]


def jo(word, with_final, without_final):
    """조사 — 앞말 끝 글자에 받침이 있으면 앞의 것, 없으면 뒤의 것."""
    w = str(word).rstrip()
    last = w[-1] if w else ""
    has = ("가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 != 0) or last in "013678"
    return w + (with_final if has else without_final)


def skill_version():
    m = re.search(r'^\s*version:\s*"?([\w.\-]+)"?', (pathlib.Path(__file__).resolve().parent.parent / "SKILL.md").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else "0.0.0"


def load(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def pct(x):
    return None if x is None else round(x * 100, 1)


def ref_(fid):
    return f"{{{{{fid}}}}}"


def _months(label):
    a, b = label.split("~")
    out, m = [], a
    while True:
        out.append(m)
        if m == b:
            return out
        m = month_add(m, 1)


def prepare(R, led, name):
    """결과 파일에서 사실 · 후보 · 그림 · 표를 만든다. brief 와 assemble 이 같은 함수를 쓰므로 사실 ID 가 같다."""
    M, segs, cat = R["meta"], R["segments"], R["category"]
    steps = led.get("steps") or {}
    col, scr = steps.get("collect") or {}, steps.get("screen") or {}
    calls = led.get("calls") or []
    c_all = next((c["id"] for c in calls if c.get("data_through")), calls[-1]["id"] if calls else "C1")
    H, ref, hm, W = M["horizon"], M["data_ref_month"], M["horizon_months"], M["window"]
    span = f"{hm[0]}~{hm[-1]}"
    qm = str(M["queried_at"])[:7]
    cal_cat = cat["calendar"]
    facts = {}

    def F(fid, value, unit, label, calc, source=None, signed=False):
        if value is None:
            return None
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source or c_all, "calc": calc, **({"signed": True} if signed else {})}
        return fid

    def lead(c):
        return month_diff(c["prep"], c["peak"]) if c.get("prep") and c.get("peak") else None

    F("C_NEXT", cat["next_total"], "건", LBL_EST, f"세그먼트 예측 합 · {span}")
    F("C_LY", cat["next_total_last_year"], "건", LBL_REAL, "전년 같은 달 합 · 예측 기간의 12개월 전")
    F("C_YOY", pct(cat["next_yoy"]), "%", LBL_EST, "예측 합 ÷ 전년 같은 달 합 − 1", signed=True)
    F("C_ABS", cat["next_abs_change"], "건", LBL_EST, "예측 합 − 전년 같은 달 합", signed=True)
    F("C_LO", cat["next_lo"], "건", LBL_EST, "세그먼트별 비율 후보(마지막 달 제외 · 포함 · 12개월) 중 최소를 적용한 합")
    F("C_HI", cat["next_hi"], "건", LBL_EST, "세그먼트별 비율 후보 중 최대를 적용한 합")
    F("C_BT", pct(cat.get("backtest_err")), "%", LBL_EST, f"기준을 {H}개월 앞당겨 같은 규칙으로 맞춘 합계 오차", signed=True)
    F("C_PEAK", cal_cat.get("peak_month"), "월", LBL_REAL, f"품목 계절 지수(최근 3개 12개월 블록 평균)가 가장 큰 달 · {M['profile_window']}")
    F("C_LEAD", lead(cal_cat), "개월", LBL_ASM, "준비 시작에서 정점까지의 달 수(규칙: 상승 시작 두 달 전부터 준비)", "SKILL.md STEP 8")
    F("GATE", M["gate"], "건", LBL_ASM, f"세그먼트 비율을 쓰는 전년 {W}개월 합 하한", "SKILL.md STEP 7")
    F("TH_FAST", FASTER_PP, "%p", LBL_ASM, "후보 기준 — 세그먼트 증감률이 품목보다 이만큼 이상 높으면 «빠르게 는다»", "build_report.py")
    F("TH_SHARE", SHARE_PP, "%p", LBL_ASM, "후보 기준 — 품목 안 비중이 이만큼 이상 달라지면 «비중이 달라진다»", "build_report.py")
    if scr.get("screened_share") is not None:
        F("SHARE", round(scr["screened_share"] * 100, 1), "%", LBL_EST, "월별 검색량 조회분 검색량 합 ÷ 측정된 검색어 전체 검색량 합",
          next((c["id"] for c in calls if "ads_metrics" in c.get("params", "")), c_all))
    rc = M.get("refmonth_check")
    if rc and rc.get("suspect"):
        F("SUSP", rc.get("suspect"), "개", LBL_EST, f"마지막 달 완결성 점검 — 검사 {rc.get('checked')}행 중 의심 행", "check_refmonth.py")

    tot, tot_ly = cat["next_total"] or 0, cat["next_total_last_year"] or 0
    S = []
    for i, s in enumerate(segs, 1):
        k, c = f"S{i}", s["calendar"]
        sh = round(s["next_total"] / tot * 100, 1) if tot else None
        sh_ly = round(s["next_total_last_year"] / tot_ly * 100, 1) if tot_ly else None
        gated = s["gated"] == "예"
        gap = None if gated or s["next_yoy"] is None or cat["next_yoy"] is None else round((s["next_yoy"] - cat["next_yoy"]) * 100, 1)
        F(f"{k}_NEXT", s["next_total"], "건", LBL_EST, f"{s['segment']} 예측 합 · {span}")
        F(f"{k}_LY", s["next_total_last_year"], "건", LBL_REAL, f"{s['segment']} 전년 같은 달 합")
        F(f"{k}_YOY", pct(s["next_yoy"]), "%", LBL_EST, f"{s['segment']} 예측 ÷ 전년 − 1", signed=True)
        F(f"{k}_ABS", s["next_abs_change"], "건", LBL_EST, f"{s['segment']} 예측 − 전년", signed=True)
        F(f"{k}_SHARE", sh, "%", LBL_EST, f"{s['segment']} 예측 합 ÷ 품목 예측 합")
        F(f"{k}_SHARE_LY", sh_ly, "%", LBL_REAL, f"{s['segment']} 전년 같은 달 합 ÷ 품목 전년 같은 달 합")
        F(f"{k}_DSHARE", None if sh is None or sh_ly is None else round(sh - sh_ly, 1), "%p", LBL_EST, f"{s['segment']} 품목 안 비중의 변화(예측 − 전년)", signed=True)
        F(f"{k}_GAP", gap, "%p", LBL_EST, f"{s['segment']} 증감률 − 품목 증감률", signed=True)
        ca_ = cat["next_abs_change"] or 0
        F(f"{k}_DRIVE", None if gated or not ca_ or (s["next_abs_change"] or 0) * ca_ <= 0 else round(s["next_abs_change"] / ca_ * 100, 1), "%", LBL_EST,
          f"{s['segment']} 증감 ÷ 품목 증감(순증 기준 — 줄어드는 세그먼트가 있으면 몫의 합이 100%를 넘는다 · 같은 방향일 때만)")
        F(f"{k}_PEAK", c.get("peak_month"), "월", LBL_REAL, f"{s['segment']} 계절 지수가 가장 큰 달")
        F(f"{k}_LEAD", lead(c), "개월", LBL_ASM, f"{s['segment']} 준비 시작에서 정점까지의 달 수(규칙)", "SKILL.md STEP 8")
        weak = gated or bool(s["provisional"]) or s["quality"] != "양호"
        S.append({"code": k, "name": s["segment"], "raw": s, "gated": gated, "gap": gap, "share": sh, "dshare": facts.get(f"{k}_DSHARE", {}).get("value"),
                  "strength": "낮음" if weak else "중간",
                  "why_weak": " · ".join(x for x in ("작년 검색량이 작아 비율을 쓰지 않았다" if gated else "",
                                                     "마지막 달을 넣으면 방향이 바뀐다(잠정)" if s["provisional"] else "",
                                                     "과거 점검 오차가 크다" if s["quality"] != "양호" else "") if x)})

    # ── 상위(품목)와 다르게 움직이는 세그먼트 후보
    cands = []

    def cand(kind, s, text, fids):
        cands.append({"id": f"K{len(cands) + 1}", "kind": kind, "segment": s["name"], "code": s["code"], "text": text,
                      "facts": [f for f in fids if f in facts], "strength": s["strength"], "why_weak": s["why_weak"]})
    cy = pct(cat["next_yoy"]) or 0
    for s in S:
        c, k, r = s["raw"]["calendar"], s["code"], s["raw"]
        pm, cm = c.get("peak_month"), cal_cat.get("peak_month")
        if pm and cm and min((pm - cm) % 12, (cm - pm) % 12) >= PEAK_GAP:
            cand("peak", s, f"정점 {ref_(k + '_PEAK')} — 품목 정점 {ref_('C_PEAK')}과 다르다 · 조회일 기준 «{c.get('status') or '—'}»", [f"{k}_PEAK", "C_PEAK", f"{k}_NEXT"])
        if s["gated"]:
            continue
        sy = pct(r["next_yoy"]) or 0
        if s["gap"] is not None and s["gap"] >= FASTER_PP and sy > 0:
            cand("faster", s, f"증감률 {ref_(k + '_YOY')}(절대 {ref_(k + '_ABS')}) — 품목 {ref_('C_YOY')}보다 {ref_(k + '_GAP')} 높다", [f"{k}_YOY", f"{k}_ABS", "C_YOY", f"{k}_GAP"])
        if cy and sy and (sy > 0) != (cy > 0) and abs(sy) >= OPPOSITE_MIN:
            cand("opposite", s, f"품목은 {ref_('C_YOY')}인데 이 세그먼트는 {ref_(k + '_YOY')}(절대 {ref_(k + '_ABS')})", [f"{k}_YOY", f"{k}_ABS", "C_YOY"])
        ca = cat["next_abs_change"] or 0
        if ca and (r["next_abs_change"] or 0) / ca >= DRIVER_SHARE:
            cand("driver", s, f"품목 증감 {ref_('C_ABS')} 가운데 {ref_(k + '_DRIVE')}({ref_(k + '_ABS')})가 이 세그먼트에서 나온다", [f"{k}_ABS", "C_ABS", f"{k}_DRIVE"])
        if s["dshare"] is not None and abs(s["dshare"]) >= SHARE_PP:
            cand("share", s, f"품목 안 비중 {ref_(k + '_SHARE_LY')} → {ref_(k + '_SHARE')}({ref_(k + '_DSHARE')})", [f"{k}_SHARE_LY", f"{k}_SHARE", f"{k}_DSHARE"])

    # ── 핵심 그림 ① 세그먼트별 월 추이(실측 + 예측)
    keep = sorted(S, key=lambda s: -(s["raw"]["next_total"] or 0))[:5]
    for s in S:                                                # 정점이 다른 세그먼트는 작아도 그린다
        if any(k["kind"] == "peak" and k["code"] == s["code"] for k in cands) and s not in keep:
            keep = keep[:4] + [s]
    rest = [s for s in S if s not in keep]
    hx = list(cat["history"].keys())[-12:]
    x = hx + hm

    def series_of(raws):
        hist = [sum((r["history"].get(m) or 0) for r in raws) if all(r["history"].get(m) is not None for r in raws) else None for m in hx]
        fc = [sum(r["forecast"][j]["forecast"] for r in raws) for j in range(H)]
        return hist + fc
    line_series = [{"name": s["name"], "values": series_of([s["raw"]])} for s in keep]
    if rest:
        line_series.append({"name": "그 밖", "values": series_of([s["raw"] for s in rest])})
    line = {"type": "chart", "chart": "line",
            "meta": {"title": f"세그먼트별 월 검색량 — 실측과 다음 {H}개월 예측",
                     "takeaway": "선 하나가 세그먼트 하나다. 세로 점선 뒤는 예측이다 [추정].",
                     "period": f"{hx[0]}~{hm[-1]}", "unit": "건(월)",
                     "method": "실측 = 세그먼트 검색어 합(같은 검색은 한 번만) · 예측 = 전년 같은 달 × 그 세그먼트의 최근 전년비 · 예측 합이 큰 다섯과 정점이 다른 세그먼트를 그리고 나머지는 «그 밖»",
                     "source": f"keyword_info all ({c_all})", "limits": "예측 구간은 미관측 · 수집 검색어 표본 기준 · 검색량은 판매량이 아니다"},
            "data": {"x": x, "series": line_series, "forecast_from": hm[0]}}

    # ── 핵심 그림 ② 세그먼트 × 달 계절 지수(정점이 어디인가)
    def month_avg(prof):
        acc = {c: [] for c in range(1, 13)}
        for b in prof["blocks"]:
            for mm, v in zip(_months(b["label"]), b["values"]):
                if v is not None:
                    acc[int(mm[5:])].append(v)
        return [round(sum(v) / len(v)) if v else None for _, v in sorted(acc.items())]
    hrows = [(s["name"], s["raw"]["profile"]) for s in S if s["raw"].get("profile")] + ([("품목 합계", cat["profile"])] if cat.get("profile") else [])
    heat = None
    if len(hrows) >= 2:
        heat = {"type": "chart", "chart": "heatmap",
                "meta": {"title": "세그먼트마다 검색이 몰리는 달 — 계절 지수",
                         "takeaway": "줄마다 가장 진한 칸이 그 세그먼트의 정점이다. 맨 아래 줄이 품목 합계다.",
                         "period": M["profile_window"], "unit": "지수(그 세그먼트의 월평균 = 1) · 건(달 평균)",
                         "method": "최근 3개 12개월 블록에서 그 달 값 ÷ 블록 월평균의 평균", "source": f"keyword_info all ({c_all})",
                         "limits": "지수는 세그먼트 안에서의 높낮이다 — 세그먼트끼리 크기를 견주려면 작은 숫자(달 평균 건수)를 본다"},
                "data": {"rows": [n for n, _ in hrows], "cols": [f"{c}월" for c in range(1, 13)],
                         "values": [[p["si"].get(str(c)) for c in range(1, 13)] for _, p in hrows],
                         "raw": [month_avg(p) for _, p in hrows]}}

    # ── 받침 표 · 차트
    seg_rows = []
    for s in segs + [cat]:
        note = [t for t in ("작년 검색량이 작아 비율 미적용" if s["gated"] == "예" else "", "잠정" if s["provisional"] else "",
                            "정점이 품목과 다름" if s["calendar"].get("anti_phase") == "예" else "") if t]
        seg_rows.append({"seg": "품목 합계" if s is cat else s["segment"], "b": s["next_total_last_year"], "c": s["next_total"], "d": s["next_abs_change"],
                         "p": pct(s["next_yoy"]), "rng": f"{s['next_lo']:,}~{s['next_hi']:,}", "up": s["next_total_upper"], "q": s["quality"],
                         "note": " · ".join(note) or None})
    table_seg = {"type": "table", "caption": f"세그먼트별 다음 {H}개월 예측",
                 "columns": [{"key": "seg", "label": "세그먼트"}, {"key": "b", "label": "전년 같은 달 합", "role": "base"},
                             {"key": "c", "label": "예측 합", "role": "compare"}, {"key": "d", "label": "절대 증감", "role": "abs_change"},
                             {"key": "p", "label": "증감률(%)", "role": "pct_change"}, {"key": "rng", "label": "범위"},
                             {"key": "up", "label": "표기 합산 상한"}, {"key": "q", "label": "점검"}],
                 "rows": seg_rows,
                 "meta": {"takeaway": "증감률과 절대 증감을 함께 본다", "period": f"{span} vs 12개월 전", "unit": "건(기간 합) · %",
                          "method": "예측 = 전년 같은 달 × 최근 전년비 · 범위 = 비율 후보 최소~최대", "source": f"keyword_info all ({c_all})",
                          "limits": "작년 검색량이 작은 세그먼트는 비율을 쓰지 않고 순위 문장에서 뺀다"}}
    bar = {"type": "chart", "chart": "bar",
           "meta": {"title": "세그먼트별 예측 전년비", "takeaway": "증감률 막대 옆에 절대 증감을 함께 적었다", "period": f"{span} vs 12개월 전",
                    "unit": "% · 건", "method": "예측 합 ÷ 전년 같은 달 합 − 1", "source": f"keyword_info all ({c_all})",
                    "limits": "작년 검색량이 작은 세그먼트는 비율 미적용이라 막대가 0에 가깝다"},
           "data": {"labels": [s["segment"] for s in segs], "values": [pct(s["next_yoy"]) for s in segs],
                    "abs": [s["next_abs_change"] for s in segs], "value_unit": "%"}}
    cal_rows = [{"seg": "품목 합계" if s is cat else s["segment"], **{k: s["calendar"].get(k) for k in
                ("season_type", "peak_month", "peak_consistency", "prep", "launch", "campaign_from", "peak", "end", "status")}} for s in segs + [cat]]
    table_cal = {"type": "table", "caption": "시즌 일정 — 준비 · 출시 · 캠페인 · 정점",
                 "columns": [{"key": "seg", "label": "세그먼트"}, {"key": "season_type", "label": "유형"}, {"key": "peak_month", "label": "정점 월"},
                             {"key": "peak_consistency", "label": "정점 반복"}, {"key": "prep", "label": "준비 시작"}, {"key": "launch", "label": "출시"},
                             {"key": "campaign_from", "label": "캠페인 시작"}, {"key": "peak", "label": "정점"}, {"key": "end", "label": "시즌 끝"},
                             {"key": "status", "label": "조회일 기준"}],
                 "rows": cal_rows,
                 "meta": {"takeaway": "날짜는 이 표에만 둔다 — 할 일은 «정점 몇 달 전부터»로 말한다", "period": M["profile_window"], "unit": "월",
                          "method": "상승 시작 = 정점에서 거꾸로 지수가 1 이상인 첫 달 · 준비 = 상승 두 달 전 · 출시 = 한 달 전",
                          "source": f"keyword_info all ({c_all})", "limits": "규칙 기반 [가정] — 업종 리드타임에 맞춰 조정"}}
    table_cand = {"type": "table", "caption": "품목과 다르게 움직이는 세그먼트 후보(스크립트 계산)",
                  "columns": [{"key": "id", "label": "번호"}, {"key": "seg", "label": "세그먼트"}, {"key": "kind", "label": "무엇이 다른가"},
                              {"key": "st", "label": "근거 강도"}],
                  "rows": [{"id": k["id"], "seg": k["segment"], "kind": KIND_LABEL[k["kind"]], "st": k["strength"], "note": k["why_weak"] or None} for k in cands]}

    risks = ["검색량은 관심 신호이지 판매량이 아니다. 물량은 사내 판매 · 재고와 대조한 뒤 정한다",
             "예측은 최근 전년비가 이어진다는 가정 하나다. 범위는 확률 구간이 아니고 날씨 · 신제품 · 이슈 같은 충격은 들어 있지 않다",
             "예측 기간의 실제 검색량은 아직 관측되지 않았다" + (". 조회일 기준 그중 일부 달은 이미 지났거나 진행 중이다" if M["horizon_elapsed_at_query"] else ""),
             "수집된 검색어 표본 기준이다. 합계를 시장 규모로 쓰지 않는다" + (f" · 예측에 들어간 검색량은 측정된 검색어 전체의 {ref_('SHARE')}" if "SHARE" in facts else "")]
    prov = [s["segment"] for s in segs if s["provisional"]]
    gated = [s["segment"] for s in segs if s["gated"] == "예"]
    weakq = [s["segment"] for s in segs if s["quality"] != "양호"]
    if prov:
        risks.append(f"마지막 달을 넣으면 전년비 방향이 바뀌는 세그먼트(잠정): {', '.join(prov)}")
    if gated:
        risks.append(f"작년 같은 기간 검색량이 작아 비율을 쓰지 않고 작년 값을 그대로 둔 세그먼트: {', '.join(gated)}")
    if weakq:
        risks.append(f"과거 점검 오차가 커 참고로만 볼 세그먼트: {', '.join(weakq)}")
    if col.get("truncated"):
        risks.append(f"연관 검색어를 받을 수 있는 최대치까지 받아 일부가 빠졌을 수 있는 분석 키워드: {', '.join(col['truncated'])}")
    if "SUSP" in facts:
        risks.append(f"마지막 달이 덜 찬 것으로 보이는 검색어 {ref_('SUSP')}. 그 달은 비율 계산에서 뺐다")
    elif not rc:
        risks.append("마지막 달 완결성을 점검하지 않았다 [데이터 공백]")
    questions = [{"q": f"예측 기간 첫 두 달의 {name} 검색량 실측이 범위 {ref_('C_LO')}~{ref_('C_HI')} 안에 드는가",
                  "how": "기준월이 바뀌면 같은 검색어의 월별 검색량을 다시 받아 같은 규칙으로 예측과 견준다",
                  "cost": "검색어 수만큼의 월별 검색량 조회(호출 전에 견적)",
                  "branches": [{"if": "범위 위면", "then": "물량 · 캠페인 규모를 범위 상단 쪽으로 늘린다"},
                               {"if": "범위 안이면", "then": "일정 · 물량을 그대로 간다"},
                               {"if": "두 달 이어 범위 아래면", "then": "물량을 줄이고 정점 달을 다시 계산한다"}]}]
    if prov:
        questions.append({"q": f"잠정 세그먼트({', '.join(prov)})의 전년비 방향이 마지막 달이 찬 뒤에도 같은가",
                          "how": "최신 달이 찬 뒤 월별 검색량을 다시 받아 같은 사전으로 계산한다", "cost": "검색어 수만큼의 월별 검색량 조회(호출 전에 견적)",
                          "branches": [{"if": "방향이 같으면", "then": "세그먼트 물량 배분을 그대로 간다"},
                                       {"if": "방향이 바뀌면", "then": "그 세그먼트 물량을 전년 같은 달 수준으로 낮춰 잡는다"}]})
    return {"M": M, "segs": segs, "cat": cat, "S": S, "cands": cands, "facts": facts, "line": line, "heat": heat, "table_seg": table_seg, "bar": bar,
            "table_cal": table_cal, "table_cand": table_cand, "risks": risks, "questions": questions, "calls": calls, "col": col, "scr": scr,
            "H": H, "W": W, "span": span, "ref": ref, "qm": qm, "c_all": c_all, "name": name, "hm": hm}


# ───────────────────────── brief
def cmd_brief(a):
    D = prepare(load(a.result), load(a.ledger), a.category)
    out = pathlib.Path(a.result).resolve().parent
    M, cat, name = D["M"], D["cat"], D["name"]
    L = [f"# 해석 입력 — {name} 시즌 수요 예측 · 다음 {D['H']}개월({D['span']}) · 기준월 {D['ref']} · 조회일 {M['queried_at']}", "",
         "아래 데이터만 근거로 `analysis.json` 을 쓴다(모양은 `analysis.template.json`).",
         "- **품목을 물었으니 주인공은 세그먼트다.** 품목 합계는 숫자 칩으로 따로 나가니, 메시지는 «품목과 다르게 움직이는 세그먼트» 후보(K 번호)에서 고른다. 후보가 둘 이상이면 메시지 둘 이상이 후보를 가리켜야 한다.",
         "- 숫자는 사실 ID(`{{S3_ABS}}`)로만 쓴다. 사실 ID 는 단위와 부호까지 붙어 나온다(`{{C_YOY}}` → «+12.7%») — 뒤에 단위를 다시 쓰지 않는다.",
         "- 증감률은 절대 증감과 함께 쓴다. 순위 말(«가장 크게»)은 값으로 확인하고, 작년 검색량이 작아 비율을 쓰지 않은 세그먼트를 순위의 주어로 쓰지 않는다.",
         "- 메시지의 `so_what` 은 «그래서 무엇을 뜻하나»를 쓰고 (해석) 또는 (가설)로 끝낸다. 근거 강도는 스크립트가 후보에서 붙인다.",
         "- **날짜를 쓰지 않는다**(결론 · 헤드라인 · 그래서 · 의미 · 할 일). 일정은 «정점 몇 달 전부터»(`{{S3_LEAD}}`)로 말한다 — 날짜는 받침 자료의 일정표에 있다.",
         "- 조회일 기준 상태가 «출시 시점 지남» · «시즌 진행 중»인 세그먼트에 «준비한다»를 권하지 않는다 — 이번 시즌은 캠페인 · 재고로, 준비는 다음 시즌으로 쓴다.",
         "- **확인은 할 일이 아니다.** «확인한다 · 다시 잰다»는 `next_questions`(결과마다 무엇을 할지)로 쓴다. 실행 시기 말(«N월 안에» · «다음 분기»)도 쓰지 않는다 — 할 일은 순서로만.",
         f"- 글은 짧게 — 답 한 문장, 헤드라인은 개조식 한 줄, 줄표(—)와 꾸미는 말(가른다 · 쥔다 · 정면 대결 · 추격)을 쓰지 않는다. 해석 글자 수 합은 {TEXT_BUDGET}자까지다.",
         "- 인과를 단정하지 않는다. 검색을 판매 · 점유 · 사람 수로 쓰지 않는다.", "",
         "## 품목 합계(맥락 — 숫자 칩으로 나간다)",
         f"- 예측 합 C_NEXT {cat['next_total']:,} · 전년 같은 달 합 C_LY {cat['next_total_last_year']:,} · 증감 C_ABS · 증감률 C_YOY {pct(cat['next_yoy'])}%",
         f"- 범위 C_LO~C_HI {cat['next_lo']:,}~{cat['next_hi']:,}" + (f" · 과거 점검 오차 C_BT {pct(cat['backtest_err'])}%" if cat.get("backtest_err") is not None else ""),
         f"- 정점 C_PEAK {cat['calendar'].get('peak_month')}월 · 정점 반복 {cat['calendar'].get('peak_consistency')} · 준비는 정점 C_LEAD 전부터(규칙) · 조회일 기준 «{cat['calendar'].get('status')}»",
         "", "## 세그먼트(주인공)", "| 코드 | 세그먼트 | 예측 합 | 전년 같은 달 합 | 증감 | 증감률 | 품목과의 차이 | 비중(전년→예측) | 정점 | 조회일 기준 | 근거 강도 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in D["S"]:
        r, c = s["raw"], s["raw"]["calendar"]
        L.append(f"| {s['code']} | {s['name']} | {r['next_total']:,} | {r['next_total_last_year']:,} | {r['next_abs_change']:+,} | {pct(r['next_yoy'])}% | "
                 f"{'' if s['gap'] is None else f'{s['gap']:+}%p'} | {D['facts'].get(s['code'] + '_SHARE_LY', {}).get('value')}→{s['share']}% | "
                 f"{c.get('peak_month') or '—'}월 | {c.get('status') or '—'} | {s['strength']}{' (' + s['why_weak'] + ')' if s['why_weak'] else ''} |")
    L += ["", "세그먼트마다 쓸 수 있는 사실 ID: `S1_NEXT` · `S1_LY` · `S1_YOY` · `S1_ABS` · `S1_SHARE` · `S1_SHARE_LY` · `S1_DSHARE` · `S1_GAP` · `S1_DRIVE` · `S1_PEAK` · `S1_LEAD` (있는 것만 — `facts.json`)",
          "", f"## 품목과 다르게 움직이는 세그먼트 후보 [가정: 정점 {PEAK_GAP}달 이상 차이 · 증감률 {FASTER_PP:g}%p 이상 높음 · 방향 반대 · 품목 증감의 {DRIVER_SHARE:.0%} 이상 · 비중 {SHARE_PP:g}%p 이상 변화]"]
    L += [f"- **{k['id']}** {k['segment']} — {KIND_LABEL[k['kind']]}: {k['text']} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "") for k in D["cands"]] or ["- 후보 없음 — 세그먼트가 품목과 같이 움직인다. 메시지는 품목 기준으로 쓰고 그 사실을 적는다."]
    L += ["", "## 일정 상태(문장에는 날짜 대신 «정점 몇 달 전»)"]
    for s in D["S"] + [{"name": "품목 합계", "raw": cat}]:
        t = plan_text(s["raw"]["calendar"], D["qm"])
        if t:
            L.append(f"- {s['name']}: «{s['raw']['calendar'].get('status')}» · 최근 세 번의 열두 달 묶음 중 정점이 같은 묶음 {s['raw']['calendar'].get('peak_consistency') or '—'} — {t}")
    (out / "brief.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(D["facts"], ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "candidates.json").write_text(json.dumps(D["cands"], ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = {"lede": "결론 한 문장 — 다음 시즌에 어느 세그먼트를 어떻게 다르게 준비해야 하나(날짜 없이)",
           "headings": {"summary": "핵심 그림이 말하는 결론 한 줄(답 문장과 다르게 · 줄표 없이)"},
           "support": ["답을 받치는 사실 2~3줄 — 숫자 칩(C_NEXT · C_ABS · C_YOY · C_PEAK)과 겹치지 않게 세그먼트 사실로"],
           "messages": [{"about": ["K1"], "head": "개조식 결론 한 줄", "points": ["사실 2~4줄 — {{S1_YOY}}(절대 {{S1_ABS}}) 처럼"], "so_what": "그래서 무엇을 뜻하나 (해석)"},
                        {"about": ["category"], "head": "(후보가 없을 때만) 품목 기준 메시지", "points": ["…", "…"], "so_what": "… (가설)"}],
           "implication": {"html": "먼저 검토할 방향 — …을 권함", "unreviewed": ["판매량 · 재고", "업종별 준비 기간"]},
           "actions": [{"id": "A1", "title": "할 일 한 줄(동사로 끝낸다 · 날짜 없이 · 먼저 할 일부터)", "target": "세그먼트 이름 또는 품목", "why": "근거 한 줄",
                        "metric": "무엇으로 잴까", "expand": "늘리는 조건", "stop": "줄이는 조건"}],
           "risks": ["(선택) 이 분석만의 위험 — 공통 위험은 스크립트가 붙인다"],
           "next_questions": [{"q": "(선택) 결론을 바꿀 수 있는 질문", "how": "확인 방법", "cost": "추가 비용",
                               "branches": [{"if": "결과 1", "then": "이어질 행동"}, {"if": "결과 2", "then": "이어질 행동"}]}]}
    (out / "analysis.template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"해석 입력 → {out / 'brief.md'} · 사실 {len(D['facts'])}개 · 다르게 움직이는 세그먼트 후보 {len(D['cands'])}개 → candidates.json · 작성 틀 → analysis.template.json")
    return 0


# ───────────────────────── 해석 검사
def sha_of(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()[:16]


def plain(t):
    return re.sub(r"<[^>]+>", "", str(t or ""))


def check_analysis(an, D):
    errs = []
    need = lambda ok, msg: errs.append(msg) if not ok else None
    for k in ANALYSIS_KEYS:
        need(an.get(k), f"`{k}` 가 비었다")
    if errs:
        return errs, {}
    cands = {k["id"]: k for k in D["cands"]}
    names = {s["name"]: s for s in D["S"]}
    lede = plain(an["lede"])
    need(len(lede) <= 160 and len(re.findall(r"[.?!](?:\s|$)", lede)) <= 1, "lede 는 결론 한 문장(160자 이내)")
    hs = plain((an.get("headings") or {}).get("summary"))
    need(hs and hs not in lede and lede not in hs, "headings.summary 는 답 문장과 다른 결론 한 줄 — 같은 말을 되풀이하지 않는다")
    sup = an.get("support") or []
    need(2 <= len(sup) <= 3, "support 는 2~3줄")
    need(not [f for f in ("C_NEXT", "C_ABS", "C_YOY", "C_PEAK") if any(ref_(f) in x for x in sup)],
         "support 가 숫자 칩(C_NEXT · C_ABS · C_YOY · C_PEAK)을 되풀이한다 — 세그먼트 사실로 쓴다")
    msgs = an.get("messages") or []
    need(2 <= len(msgs) <= 4, f"messages 는 2~4개 — 받은 {len(msgs)}개")
    on_cand, strength = 0, {}
    for i, m in enumerate(msgs, 1):
        about = m.get("about") or []
        bad = [x for x in about if x != "category" and x not in cands]
        need(about and not bad, f"messages[{i}].about 은 후보 번호(K…) 또는 \"category\" — 잘못된 값 {bad or about}")
        ks = [cands[x] for x in about if x in cands]
        on_cand += bool(ks)
        strength[i] = ("낮음" if any(k["strength"] == "낮음" for k in ks) else "중간") if ks else ("중간" if D["cat"]["quality"] == "양호" else "낮음")
        need(str(m.get("head") or "").strip(), f"messages[{i}].head 가 비었다")
        need(2 <= len(m.get("points") or []) <= 4, f"messages[{i}].points 는 사실 2~4줄")
        need(re.search(r"\((?:해석|가설)\)\s*\.?$", plain(m.get("so_what"))), f"messages[{i}].so_what 은 (해석) 또는 (가설)로 끝낸다")
    want = min(2, len(cands))
    need(on_cand >= want, f"품목을 물었으니 주인공은 세그먼트다 — 후보(K)를 가리키는 메시지가 {want}개 이상이어야 한다(지금 {on_cand}개)")
    need(sum(1 for m in msgs if (m.get("about") or []) == ["category"]) <= 1, "품목 합계만 다루는 메시지는 하나까지")
    im = an.get("implication") or {}
    need("권함" in plain(im.get("html")), "implication.html 은 먼저 검토할 방향 — «…을 권함»")
    acts = an.get("actions") or []
    need(1 <= len(acts) <= 3, "actions 는 1~3개(먼저 할 일부터)")
    ids = [x.get("id") for x in acts]
    need(len(set(ids)) == len(ids) and all(ids), "actions 의 id 가 비었거나 겹친다")
    for x in acts:
        for k in ("title", "target", "why", "metric", "expand", "stop"):
            need(str(x.get(k) or "").strip(), f"{x.get('id')}.{k} 가 비었다")
        tg = x.get("target")
        need(tg == "품목" or tg in names, f"{x.get('id')}.target «{tg}» 은 세그먼트 이름 또는 «품목»")
        cal = (names[tg]["raw"] if tg in names else D["cat"])["calendar"] if (tg == "품목" or tg in names) else {}
        st = cal.get("status") or ""
        if st.startswith(("캠페인", "시즌 진행")) and "준비" in plain(x.get("title")):
            need("다음 시즌" in plain(x.get("title")), f"{x.get('id')}: «{tg}» 는 조회일 기준 «{st}» — 이번 시즌 준비를 권하지 않는다(캠페인 · 재고로, 준비는 다음 시즌)")
    # 글 규칙 — 날짜 · 줄표 · 꾸미는 말 · 내부 말 · 글자 수
    titles = [("lede", lede), ("headings.summary", hs)] + [(f"messages[{i}].head", plain(m.get("head"))) for i, m in enumerate(msgs, 1)] \
        + [(f"{x.get('id')}.title", plain(x.get("title"))) for x in acts]
    advice = titles + [(f"messages[{i}].so_what", plain(m.get("so_what"))) for i, m in enumerate(msgs, 1)] + [("implication", plain(im.get("html")))] \
        + [(f"{x.get('id')}.{k}", plain(x.get(k))) for x in acts for k in ("why", "expand", "stop")]
    for w, t in advice:
        need(not re.search(r"(?<!\d)20\d\d-\d\d(?!\d)", t), f"{w}: 날짜를 쓰지 않는다 — «정점 몇 달 전부터»로 말한다(날짜는 일정표에)")
    for w, t in titles:
        need("—" not in t, f"{w}: 제목 · 답에 줄표(—)를 쓰지 않는다")
    blob = json.dumps(an, ensure_ascii=False)
    need(not [w for w in RHETORIC if w in blob], f"꾸미는 말 {[w.strip() for w in RHETORIC if w in blob]} — 사실로 쓴다")
    need(not [w for w in JARGON if w in blob], f"내부 말 {[w for w in JARGON if w in blob]} — 업무 말로 바꾼다")
    dup = sorted(set(re.findall(r"\{\{\s*\w+\s*\}\}\s*(?:건|개월|개|월|%p|%)", blob)))
    need(not dup, f"사실 ID 뒤에 단위를 또 썼다: {dup[:4]}")
    for w, t in titles:
        need(not prose_numbers(re.sub(r"\{\{\s*\w+\s*\}\}", "", t)), f"{w}: 사실 목록을 거치지 않은 숫자 {prose_numbers(re.sub(r'{{.*?}}', '', t))[:3]}")
    body = [lede, hs] + [plain(x) for x in sup] + [plain(im.get("html"))]
    for m in msgs:
        body += [plain(m.get("head")), plain(m.get("so_what"))] + [plain(p) for p in m.get("points") or []]
    for x in acts:
        body += [plain(x.get("title")), plain(x.get("why"))]
    n = sum(len(re.sub(r"\s+", "", re.sub(r"\{\{\s*\w+\s*\}\}", "00000", t))) for t in body)
    need(n <= TEXT_BUDGET, f"해석 글자 수 {n}자 — {TEXT_BUDGET}자까지. 그림과 표가 말하는 것은 문장에서 뺀다")
    if msgs and all(v == "낮음" for v in strength.values()):
        need("가설" in lede, "메시지의 근거 강도가 모두 낮다 — 답을 단정하지 말고 가설로 쓴다(답 문장에 «가설»)")
    return errs, strength


# ───────────────────────── 검토
CRITERIA = [("답", "맨 위 답이 «어느 세그먼트를 어떻게 다르게 준비하나»에 답하는 결론 한 문장인가(데이터 설명 · 개수 나열이 아닌가)"),
            ("주인공", "메시지가 품목 합계가 아니라 품목과 다르게 움직이는 세그먼트를 다루는가"),
            ("사실", "문장의 주장(가장 큰 · 늘었다 · 다르다)이 사실 값과 맞는가 — 증감률 1위와 절대 증감 1위, 방향어와 부호"),
            ("그래서", "so_what 이 사실을 되풀이하지 않고 결정에 닿는 뜻을 말하는가 · (해석)/(가설) 구분이 맞는가"),
            ("할 일", "할 일이 실행할 수 있는 한 줄인가 · 확인이나 다시 재기가 아닌가 · 지난 시즌 준비를 권하지 않는가 · 날짜와 실행 시기가 없는가"),
            ("과장", "작은 표본 · 잠정 · 가정에 기댄 것을 단정하지 않았는가 · 인과 · 판매 · 점유로 쓰지 않았는가"),
            ("글", "짧고 업무 말인가 · 같은 말을 되풀이하지 않는가 · 줄표와 꾸미는 말이 없는가")]


def cmd_review_task(a):
    D = prepare(load(a.result), load(a.ledger), a.category)
    an = load(a.analysis)
    out = pathlib.Path(a.result).resolve().parent
    L = [f"# 검토 과제 — {D['name']} 시즌 수요 예측 한 장의 해석", "",
         "당신은 이 문장을 쓰지 않은 검토자다. 쓴 쪽의 설명을 받지 않는다. 아래 사실과 해석만 보고 판정한다. 문장을 대신 고쳐 쓰지 않는다.",
         "판정: 모든 기준을 통과하면 **PASS**, 하나라도 걸리면 **REVISE** 와 걸린 기준 · 문장 · 이유를 적는다.", "",
         f"해석 파일 지문: `{sha_of(a.analysis)}`", "", "## 기준"]
    L += [f"{i}. **{k}** — {v}" for i, (k, v) in enumerate(CRITERIA, 1)]
    L += ["", "## 사실 목록", "| ID | 값 | 라벨 | 뜻 |", "|---|---|---|---|"]
    L += [f"| {k} | {'+' if v.get('signed') and isinstance(v['value'], (int, float)) and v['value'] > 0 else ''}{v['value']}{v['unit']} | {v['label']} | {v['calc']} |" for k, v in D["facts"].items()]
    L += ["", "## 품목과 다르게 움직이는 세그먼트 후보(스크립트 계산)"]
    L += [f"- {k['id']} {k['segment']} — {KIND_LABEL[k['kind']]} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "") for k in D["cands"]]
    L += ["", "## 일정 상태(최근 세 번의 열두 달 묶음 중 정점 달이 같은 묶음 수 포함)"] \
        + [f"- {s['name']}: «{s['raw']['calendar'].get('status')}» · 정점 반복 {s['raw']['calendar'].get('peak_consistency') or '—'}" for s in D["S"]] \
        + [f"- 품목 합계: «{D['cat']['calendar'].get('status')}» · 정점 반복 {D['cat']['calendar'].get('peak_consistency') or '—'}"]
    L += ["", "## 해석(판정 대상)", "```json", json.dumps(an, ensure_ascii=False, indent=1), "```", "",
          "## 돌려줄 형식", "```", "판정: PASS | REVISE", "걸린 것: (기준 이름) «문장» — 이유", "```"]
    (out / "review_task.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"검토 과제 → {out / 'review_task.md'} · 쓰지 않은 검토자에게 넘긴다. 판정은 `build_report.py review … --verdict PASS|REVISE --by <검토자>` 로 기록")
    return 0


def cmd_review(a):
    out = pathlib.Path(a.result).resolve().parent
    f = out / "review.json"
    log = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    log.append({"sha": sha_of(a.analysis), "verdict": a.verdict, "by": a.by, "date": a.date or datetime.date.today().isoformat(), "notes": a.notes or ""})
    f.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(1 for r in log if r["verdict"] == "REVISE")
    print(f"검토 기록 → {f} · {a.verdict} · 해석 지문 {log[-1]['sha']} · 지금까지 REVISE {n}번")
    if a.verdict == "REVISE" and n >= 3:
        print("세 번째 REVISE 다 — 더 고치지 말고 멈춘 뒤 사람에게 넘긴다.", file=sys.stderr)
        return 3
    return 0


def review_state(result, analysis):
    f = pathlib.Path(result).resolve().parent / "review.json"
    if not f.is_file():
        return None
    sha = sha_of(analysis)
    recs = [r for r in json.loads(f.read_text(encoding="utf-8")) if r.get("sha") == sha]
    return recs[-1] if recs else None


# ───────────────────────── assemble
def cmd_assemble(a):
    R, led = load(a.result), load(a.ledger)
    D = prepare(R, led, a.category)
    an = load(a.analysis)
    errs, strength = check_analysis(an, D)
    if errs:
        print("✗ 해석(analysis.json)을 고친 뒤 다시 조립한다:\n" + "\n".join(f"  - {e}" for e in errs), file=sys.stderr)
        return 1
    rv = review_state(a.result, a.analysis)
    passed = bool(rv and rv["verdict"] == "PASS")
    if a.require_review and not passed:
        print("✗ 쓰지 않은 검토자의 PASS 기록이 없다(해석을 고쳤으면 다시 검토받는다) — `review-task` → 검토 → `review`", file=sys.stderr)
        return 1
    M, cat, name, facts, S = D["M"], D["cat"], D["name"], D["facts"], D["S"]
    cands = {k["id"]: k for k in D["cands"]}
    names = {s["name"]: s for s in S}
    messages = []
    for i, m in enumerate(an["messages"], 1):
        ks = [cands[x] for x in m["about"] if x in cands]
        why = sorted({k["why_weak"] for k in ks if k["why_weak"]})
        note = (" · ".join(why) if why else "예측은 최근 전년비가 이어진다는 가정 하나에 기댄다") if ks else "품목 합계 기준 · 가정 하나에 기댄 예측"
        messages.append({"type": "message", "id": f"M{i}", "head": m["head"], "points": m["points"], "so_what": m["so_what"],
                         "strength": strength[i], "note": note})
    tasks = []
    for i, x in enumerate(an["actions"], 1):
        code = names[x["target"]]["code"] if x["target"] in names else "C"
        tasks.append({"id": x["id"], "title": x["title"], "owner": f"{i}순위 · {x.get('owner') or OWNER}", "why": x["why"],
                      "kpi": {"metric": x["metric"], "baseline": f"전년 같은 달 합 {ref_(code + '_LY')}",
                              "rule": f"늘리기: {x['expand']} · 줄이기: {x['stop']}"}})
    first = an["actions"][0]
    draft = "" if passed else (" · 쓰지 않은 검토자의 판정 전 초안이다" if not rv else " · 검토에서 고쳐 쓰기 판정을 받았고 아직 반영 전이다")
    texts = [("lede", an["lede"])] + [(x["id"], x["title"]) for x in an["actions"]] + [(f"M{i}", m["so_what"]) for i, m in enumerate(an["messages"], 1)]
    late = [(w, d) for w, t in texts for d in past_dates(t, D["qm"])]
    if late:
        print(f"✗ 조회 달({D['qm']})보다 앞선 날짜를 권고한다: {late}", file=sys.stderr)
        return 1
    summary = [D["line"]] + ([D["heat"]] if D["heat"] else []) + messages + [
        {"type": "implication", "html": an["implication"]["html"], "unreviewed": an["implication"].get("unreviewed") or []},
        {"type": "tasks", "items": tasks},
        {"type": "risks", "items": D["risks"] + [x for x in an.get("risks") or [] if str(x).strip()]},
        {"type": "next", "steps": [" → ".join(f"{x['id']} {x['title']}" for x in an["actions"])],
         "questions": D["questions"] + list(an.get("next_questions") or [])}]
    col, scr, segs = D["col"], D["scr"], D["segs"]
    status_rows = [{"k": k, "v": v} for k, v in (M.get("keyword_counts") or {}).items()]
    rv_tbl = {"type": "table", "caption": "독립 검토 기록 — 문장을 쓰지 않은 검토자의 판정",
              "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}],
              "rows": ([{"k": "판정", "v": rv["verdict"]}, {"k": "검토자", "v": rv["by"]}, {"k": "판정일", "v": rv["date"]},
                        {"k": "해석 파일 지문", "v": rv["sha"]}] + ([{"k": "메모", "v": rv["notes"]}] if rv.get("notes") else []))
              if rv else [{"k": "판정", "v": "기록 없음 — 쓰지 않은 검토자의 판정 전 초안"}]}
    report = {
        "meta": {"title": f"{name} 시즌 수요 예측 — 다음 {D['H']}개월", "subtitle": (f"{a.subtitle_note} · " if a.subtitle_note else "") + f"검색량 기준 · 데이터 기준월 {D['ref']}",
                 "skill": "forecast-season-demand", "version": skill_version(), "layout": "consulting",
                 "unit": "품목", "exhibit_level": "세그먼트", "review": rv["verdict"] if rv else "none"},
        "boundary": f"{D['ref']}까지의 월별 검색량과 과거 3년 계절 패턴으로 계산한 {D['span']} 예측이다. 이 기간의 실제 검색량은 아직 관측되지 않았다"
                    + (f"(조회일 기준 그중 {M['horizon_elapsed_at_query']}개월은 이미 지났거나 진행 중)" if M["horizon_elapsed_at_query"] else "") + draft,
        "lede_html": f"{an['lede']}<br><b>먼저 할 일</b> {first['id']} · {first['title']}",
        "support": an["support"],
        "kpis": [{"fact": f, "label": lab} for f, lab in (("C_NEXT", f"품목 예측 합({D['span']})"), ("C_ABS", "전년 같은 달 대비 증감"),
                                                         ("C_YOY", "전년 같은 달 대비"), ("C_PEAK", "품목 정점")) if f in facts],
        "scope": {"collected_at": M["queried_at"], "latest_month": D["ref"], "gl": M.get("gl") or col.get("gl") or "—",
                  "selection": f"분석 키워드 {', '.join(col.get('seeds') or [])} → 연관 검색어 → 검색량으로 거르기 → 통과분 48개월 월별 검색량 → 세그먼트 사전으로 묶기",
                  "missing": f"결측 월 · 이력 부족 검색어는 모든 합계에서 뺐다({len(M.get('excluded_missing') or [])}개) · 미반환 {len(M.get('unreturned') or [])}개 [데이터 공백]",
                  "excluded": f"범위 밖 {col.get('n_excluded', 0)}개(사전 패턴) · 검색량 거르기 탈락 {(scr.get('counts') or {}).get('게이트 미달', 0)}개 · 같은 검색 중복은 한 번만",
                  "windows": {"비율 창": segs[0]["ratio_window"], "예측": D["span"], "계절 프로파일": M["profile_window"], "마지막 달": M["last_month_mode"]}},
        "facts": facts,
        "sections": [
            {"kind": "summary", "title": an["headings"]["summary"], "blocks": summary},
            {"kind": "trend", "title": "세그먼트별 예측 표와 전년비", "fold": True, "blocks": [D["table_seg"], D["bar"]]},
            {"kind": "structure", "title": "시즌 일정표와 품목과 다르게 움직이는 세그먼트 후보", "fold": True,
             "blocks": [D["table_cal"]] + ([D["table_cand"]] if D["cands"] else [])},
            {"kind": "appendix", "title": "계산 규칙 · 검토 기록 · 호출 기록",
             "blocks": [{"type": "paragraph", "html": f"예측 = 전년 같은 달 실측 × 최근 전년비. 전년비 = 최근 {D['W']}개월 합 ÷ 전년 같은 {D['W']}개월 합(마지막 달 {M['last_month_mode']}). "
                                                      f"전년 합이 {ref_('GATE')} 미만이면 비율을 쓰지 않고 전년 값 그대로 둔다. 범위는 비율 후보 셋 중 최소~최대다. 계절 지수와 일정 규칙은 [가정]이다. "
                                                      "응답에 들어 있는 검색량 추세 지표는 쓰지 않았다."},
                        {"type": "paragraph", "html": f"다르게 움직이는 세그먼트 후보의 기준 [가정]: 정점이 두 달 이상 다르다 · 증감률이 품목보다 {ref_('TH_FAST')} 이상 높다 · 방향이 반대다 · "
                                                      f"품목 증감의 절반 이상이다 · 품목 안 비중이 {ref_('TH_SHARE')} 이상 달라진다. 후보는 스크립트가 계산하고, 메시지와 할 일의 문장은 해석 단계가 썼다."},
                        rv_tbl,
                        {"type": "table", "caption": "검색어 처리 결과", "columns": [{"key": "k", "label": "상태"}, {"key": "v", "label": "검색어 수"}], "rows": status_rows}]}],
        "provenance": {"calls": [{k: c.get(k) for k in ("id", "step", "at", "tool", "params", "purpose", "returned", "cost", "raw", "data_through", "status")} for c in D["calls"]],
                       "currency": "크레딧", **({"estimate": a.estimate} if a.estimate else {})},
    }
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report.json — 사실 {len(facts)}개 · 메시지 {len(messages)}개 · 할 일 {len(tasks)}개 · 독립 검토 {'통과' if passed else '기록 없음(초안 표시)' if not rv else rv['verdict']} → {a.out}")
    print(f"다음: python3 scripts/render_report.py {a.out} -o report.html")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, ledger=True, analysis=False):
        p.add_argument("result", help="out/forecast_result.json")
        if ledger:
            p.add_argument("--ledger", required=True)
            p.add_argument("--category", required=True, help="리포트 제목에 쓸 품목 이름 (예: 선크림)")
        if analysis:
            p.add_argument("--analysis", required=True)
        return p
    common(sub.add_parser("brief", help="해석 입력 · 사실 · 후보 · 작성 틀"))
    common(sub.add_parser("review-task", help="쓰지 않은 검토자에게 줄 과제"), analysis=True)
    p = common(sub.add_parser("review", help="검토 판정 기록"), ledger=False, analysis=True)
    p.add_argument("--verdict", required=True, choices=["PASS", "REVISE"]); p.add_argument("--by", required=True)
    p.add_argument("--notes"); p.add_argument("--date")
    p = common(sub.add_parser("assemble", help="해석 검사 + report.json"), analysis=True)
    p.add_argument("-o", "--out", required=True); p.add_argument("--estimate", type=int, help="호출 전에 제시한 예산(결정식 상한)")
    p.add_argument("--subtitle-note", default="", help="부제 앞에 붙일 표시 — 견본은 «합성 픽스처 예시(assets/fixtures) — 실제 시장 값이 아니다»")
    p.add_argument("--require-review", action="store_true", help="쓰지 않은 검토자의 PASS 기록이 없으면 조립하지 않는다")
    a = ap.parse_args()
    return {"brief": cmd_brief, "review-task": cmd_review_task, "review": cmd_review, "assemble": cmd_assemble}[a.cmd](a)


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
