#!/usr/bin/env python3
"""STEP 10 · 저장된 계산 결과(forecast_result.json) + 수집 원장(ledger.json) + 해석(analysis.json) → report.json (컨설팅 한 장).

  python3 scripts/build_report.py brief       out/forecast_result.json --ledger ledger.json --category 선크림
  python3 scripts/build_report.py review-task out/forecast_result.json --ledger ledger.json --category 선크림 --analysis analysis.json
  python3 scripts/build_report.py review      out/forecast_result.json --analysis analysis.json --verdict PASS --by "검토자"
  python3 scripts/build_report.py assemble    out/forecast_result.json --ledger ledger.json --category 선크림 --analysis analysis.json -o report.json
  python3 scripts/render_report.py report.json -o report.html

누가 무엇을 하나 (분석 계층 규칙 — 한 단계 아래가 주인공이다):
- 이 스크립트: 숫자(사실 목록) · 그림 · 표 · **상위(품목)와 다르게 움직이는 세그먼트 후보**까지 만든다. 문장을 지어내지 않는다.
- 분석가 해석(에이전트): `brief` 가 낸 입력만 읽고 `analysis.json` 에 답 · 메시지 · 의미 · 할 일을 쓴다. 숫자는 사실 ID 로만.
- 쓰지 않은 검토자: `review-task` 가 낸 과제로 PASS · REVISE 를 판정하고 `review` 로 기록한다(해석 파일 지문에 묶인다).
- `assemble`: 해석을 검사하고(칸 · 후보 인용 · 글 규칙 · 날짜 · 글자 수) 어긋나면 조립하지 않는다. 검토 기록이 없으면 한 장에 «검토 전 초안»이 찍힌다.

품목을 입력했으므로 핵심 그림과 메시지의 주인공은 세그먼트다 — 품목 합계는 숫자 칩(맥락)으로만 둔다.
`provenance.calls` 는 원장의 호출 줄을 옮기되 호출 조건과 단계 이름은 화면 말로 바꾼다. 임계값(후보 기준 · 글자 수 상한)은 [가정]이다.
"""
import argparse, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from forecast_core import month_add, month_diff                # noqa: E402
import analysis_gate as gate                                   # noqa: E402

LBL_REAL, LBL_EST, LBL_ASM, LBL_GAP = "[실제 데이터]", "[추정]", "[가정]", "[데이터 공백]"
# 상위와 다르게 움직인다고 보는 기준 [가정] — 후보일 뿐이고, 메시지로 쓸지는 해석 단계가 정한다
PEAK_GAP, FASTER_PP, OPPOSITE_MIN, DRIVER_SHARE, SHARE_PP = 2, 10.0, 3.0, 0.5, 2.0
OWNER = "시즌 계획 담당(상품기획 · 콘텐츠 · 캠페인)"
KW_FACTS = 8                                                   # 몰린 세그먼트에서 사실로 내는 검색어 수 상한
CONC_MONTH = 2 / 3                                             # 한 달 쏠림 문턱: 3개월 창에서 고르게 나뉜 몫의 두 배 [가정]
CONC_SHARE = 0.5                                              # 증감의 절반 이상이 한 검색어 · 한 달이면 «쏠림» [가정]
# 문안 길이 상한 — references/consulting-voice.md §3(핵심 판단 · 인사이트) · meta.slide_title 은 계약 §8-2
COPY_MAX = {"thesis": 60, "head": 45, "point": 70, "so_what": 80, "slide_title": 46, "exec": 70, "tag": 30, "question": 32, "task": 30}
HEDGE = ("가설", "지만", "다만", "기준의", "추정", "계산됩니다", "보입니다")      # 핵심 판단 · 인사이트 머리에 넣지 않는 단서 · 방법 말(꼬리표 · note 로)
KIND_LABEL = {"peak": "품목과 다른 정점", "faster": "품목보다 빠른 증가", "opposite": "품목과 반대 방향",
              "driver": "품목 증감 기여율 큼", "share": "품목 안 비중 변화"}


def plan_text(c, queried):
    """일정 상태 문장 — 조회일 기준 상태를 따른다. 지난 준비 · 출시 날짜를 «이때 시작하라»로 쓰지 않는다(0.1.2 결함)."""
    st, prep, launch, peak = c.get("status") or "", c.get("prep"), c.get("launch"), c.get("peak")
    if not prep or not peak:
        return None
    nxt = month_add(prep, 12)
    if st.startswith("준비 가능"):
        return f"{prep}부터 준비 · {peak} 정점 대응 가능"
    if st.startswith("준비 촉박"):
        return f"준비 권장 시점({prep}) 지남 · {peak} 정점은 출시({launch})까지 준비 단축"
    if st.startswith("캠페인"):
        return f"준비 · 출시 시점 지남 · {peak} 정점은 캠페인 대응 · 다음 시즌 준비 {nxt}부터"
    if st.startswith("시즌 진행"):
        return f"이번 시즌 진행 중 · 남은 기간은 캠페인 · 재고 대응 · 다음 시즌 준비 {nxt}부터"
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


def last_peak(prof):
    """가장 최근 12개월 묶음에서 값이 가장 큰 달(달력 월). 묶음이 없으면 None."""
    bl = (prof or {}).get("blocks") or []
    if not bl:
        return None
    b = max(bl, key=lambda x: x["label"])
    vals = [(v, m) for m, v in zip(_months(b["label"]), b["values"]) if v is not None]
    return int(max(vals)[1][5:]) if vals else None


def share_cell(x):
    """몫 칸. 반대로 움직인 것이 있어 한 검색어 · 한 달의 증감이 전체 증감보다 크면 퍼센트 대신 그 사실을 적는다."""
    return "" if x is None else "전체 증감보다 큼" if x > 1 else f"{x * 100:.1f}%"


def sp(x):
    """부호와 소수 한 자리를 늘 붙인 퍼센트 숫자(«+8.0» · «-35.0»)."""
    return "" if x is None else f"{x:+.1f}"


def prepare(R, led, name):
    """결과 파일에서 사실 · 후보 · 그림 · 표를 만든다. brief 와 assemble 이 같은 함수를 쓰므로 사실 ID 가 같다."""
    M, segs, cat = R["meta"], R["segments"], R["category"]
    steps = led.get("steps") or {}
    col, scr = steps.get("collect") or {}, steps.get("screen") or {}
    calls = led.get("calls") or []
    c_all = next((c["id"] for c in calls if c.get("data_through")), calls[-1]["id"] if calls else "C1")
    H, ref, hm, W = M["horizon"], M["data_ref_month"], M["horizon_months"], M["window"]
    span = f"{hm[0]}~{hm[-1]}"
    last_note = f"기준월 {ref}을 뺀 " if M.get("last_month_mode") == "제외" else ""    # 마지막 달은 집계가 덜 찼을 수 있어 비율 계산에서 뺀다
    qm = str(M["queried_at"])[:7]
    cal_cat = cat["calendar"]
    facts = {}
    E = M.get("ratio_end") or (month_add(ref, -1) if M.get("last_month_mode") == "제외" else ref)
    last12 = f"{month_add(E, -11)}~{E}"                          # 최근 12개월 · 최근 시즌 묶음은 비교 기간 끝으로 끝난다
    rl = M.get("rules") or {}
    cap = f"{rl.get('R_MIN', 0.5):g}~{rl.get('R_MAX', 2.0):g}배로 자르고"
    rule_r = f"비율은 {last_note}최근 {W}개월 합 ÷ 전년 동기 {W}개월 합({cap} 전년 합이 {M['gate']:,}건 미만이거나 0이면 1)"
    rule_c = f"비율 후보는 각각 {cap} 전년 합이 하한 미만이면 1"
    rule_12 = f"{cap} 그 전 12개월 합이 {M['gate'] * 12 // W:,}건 미만이거나 0이면 0"
    n_rule = f"계산 기간({M.get('calc_window')})에 빈 달이 없는 검색어 수 · 같은 검색과 표기만 다른 검색어는 하나만 · 범위 밖 제외"

    def F(fid, value, unit, label, calc, source=None, signed=False):
        if value is None:
            return None
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source or c_all, "calc": calc, **({"signed": True} if signed else {})}
        return fid

    def lead(c):
        return month_diff(c["prep"], c["peak"]) if c.get("prep") and c.get("peak") else None

    F("C_NEXT", cat["next_total"], "건", LBL_EST, f"세그먼트별 (전년 동기 검색량 × 비율)의 합 · {span} · {rule_r}")
    F("C_LY", cat["next_total_last_year"], "건", LBL_REAL, "전년 동기 합 · 예측 기간의 12개월 전")
    F("C_YOY", pct(cat["next_yoy"]), "%", LBL_EST, f"(예측 합 ÷ 전년 동기 합 − 1) × 100 · 예측은 세그먼트별 비율 적용 · {rule_r}", signed=True)
    F("C_ABS", cat["next_abs_change"], "건", LBL_EST, "예측 합 − 전년 동기 합", signed=True)
    F("C_LO", cat["next_lo"], "건", LBL_EST, f"세그먼트별 전년 동기 합 × 비율 후보(마지막 달 제외 · 포함 · 12개월) 중 최소의 합 · {rule_c}")
    F("C_HI", cat["next_hi"], "건", LBL_EST, f"세그먼트별 전년 동기 합 × 비율 후보 중 최대의 합 · {rule_c}")
    if H >= 2:
        def head2(key):                                      # 첫 2개월 범위: 세그먼트마다 전년 첫 2개월 합 × (그 세그먼트 범위 ÷ 전년 합)
            tot = 0
            for s_ in R["segments"]:
                ly2 = sum(f["last_year"] or 0 for f in s_["forecast"][:2])
                tot += ly2 * s_[key] / s_["next_total_last_year"] if s_["next_total_last_year"] else sum(f["forecast"] or 0 for f in s_["forecast"][:2])
            return round(tot)
        F("C_LO2", head2("next_lo"), "건", LBL_EST, f"예측 기간 첫 2개월({hm[0]}~{hm[1]})의 범위 하단: 세그먼트별 전년 동기 2개월 합 × (범위 하단 ÷ 전년 동기 합)의 합 · 전년 동기 합이 0인 세그먼트는 첫 2개월 예측 합")
        F("C_HI2", head2("next_hi"), "건", LBL_EST, f"예측 기간 첫 2개월({hm[0]}~{hm[1]})의 범위 상단: 세그먼트별 전년 동기 2개월 합 × (범위 상단 ÷ 전년 동기 합)의 합 · 전년 동기 합이 0인 세그먼트는 첫 2개월 예측 합")
    F("C_BT", pct(cat.get("backtest_err")), "%", LBL_EST, f"(점검 예측 합 ÷ 실측 합 − 1) × 100 · 비교 기간 끝을 {H}개월 앞당겨 같은 규칙으로 예측한 다음 {H}개월을 실측과 비교 · 모든 세그먼트가 점검되면 세그먼트 합으로, 아니면 품목 합계로 계산", signed=True)
    F("C_PEAK", cal_cat.get("peak_month"), "월", LBL_REAL, f"품목 계절 지수(최근 3개 12개월 블록 평균)가 가장 큰 달 · {M['profile_window']} · 같으면 이른 달")
    F("C_PEAK_LAST", last_peak(cat.get("profile")), "월", LBL_REAL, f"품목의 최근 12개월({last12})에서 검색량이 가장 많았던 달 · 같으면 늦은 달")
    F("C_YOY12", None if cat.get("r_12m") is None else pct(cat["r_12m"] - 1), "%", LBL_REAL, f"(품목 최근 12개월({last12}) 합 ÷ 그 전 12개월 합 − 1) × 100 · {rule_12}", signed=True)
    F("C_N", cat.get("n_keywords"), "개", LBL_REAL, f"예측에 들어간 검색어 수: {n_rule}")
    F("C_LEAD", lead(cal_cat), "개월", LBL_ASM, "준비 시작에서 정점까지의 달 수(규칙: 상승 시작 2개월 전부터 준비)", "계산 규칙 [가정]")
    F("GATE", M["gate"], "건", LBL_ASM, f"세그먼트 비율을 쓰는 전년 {W}개월 합 하한", "계산 규칙 [가정]")
    F("TH_QERR", round(M.get("rules", {}).get("QUALITY_ERR", 0.25) * 100), "%", LBL_ASM, "점검 기준: 과거 점검 오차의 크기가 이만큼을 넘으면 «참고»", "계산 규칙 [가정]")
    F("TH_CONC", round(CONC_SHARE * 100), "%", LBL_ASM, "쏠림 기준: 최근 증감에서 한 검색어의 비율이 이 값 이상이고 반대 방향 검색어가 있음", "계산 규칙 [가정]")
    F("TH_CONC_M", round(CONC_MONTH * 100, 1), "%", LBL_ASM, f"한 달 쏠림 기준: 최근 {W}개월 증감에서 한 달의 비율이 이 값 이상(균등 배분 비율의 2배)", "계산 규칙 [가정]")
    F("TH_FAST", FASTER_PP, "%p", LBL_ASM, "후보 기준: 늘어나는 세그먼트의 증감률이 품목보다 이만큼 이상 높으면 «빠르게 는다»", "계산 규칙 [가정]")
    F("TH_SHARE", SHARE_PP, "%p", LBL_ASM, "후보 기준: 품목 안 비중이 이만큼 이상 달라지면 «비중이 달라진다»", "계산 규칙 [가정]")
    if scr.get("screened_share") is not None:
        F("SHARE", round(scr["screened_share"] * 100, 1), "%", LBL_EST, "(월별 검색량 조회분 최근 12개월 검색량 합 ÷ 측정된 검색어 전체 최근 12개월 검색량 합) × 100 · 같은 검색은 한 번만",
          next((c["id"] for c in calls if "ads_metrics" in c.get("params", "")), c_all))
    rc = M.get("refmonth_check")
    if rc and rc.get("suspect"):
        F("SUSP", rc.get("suspect"), "행", LBL_EST, f"마지막 달 완결성 점검: 검사 {rc.get('checked')}행 중 의심 행", "마지막 달 점검")

    tot, tot_ly = cat["next_total"] or 0, cat["next_total_last_year"] or 0
    S = []
    for i, s in enumerate(segs, 1):
        k, c = f"S{i}", s["calendar"]
        sh = round(s["next_total"] / tot * 100, 1) if tot else None
        sh_ly = round(s["next_total_last_year"] / tot_ly * 100, 1) if tot_ly else None
        gated = s["gated"] == "예"
        gap = None if gated or s["next_yoy"] is None or cat["next_yoy"] is None else round((s["next_yoy"] - cat["next_yoy"]) * 100, 1)
        F(f"{k}_NEXT", s["next_total"], "건", LBL_EST, f"{s['segment']} 전년 동기 검색량 × 비율의 합 · {span} · {rule_r}")
        F(f"{k}_LY", s["next_total_last_year"], "건", LBL_REAL, f"{s['segment']} 전년 동기 합")
        F(f"{k}_YOY", pct(s["next_yoy"]), "%", LBL_EST, f"{s['segment']} (예측 ÷ 전년 − 1) × 100 · {rule_r}", signed=True)
        F(f"{k}_ABS", s["next_abs_change"], "건", LBL_EST, f"{s['segment']} 예측 − 전년", signed=True)
        F(f"{k}_SHARE", sh, "%", LBL_EST, f"{s['segment']} 예측 합 ÷ 품목 예측 합 × 100")
        F(f"{k}_SHARE_LY", sh_ly, "%", LBL_REAL, f"{s['segment']} 전년 동기 합 ÷ 품목 전년 동기 합 × 100")
        F(f"{k}_DSHARE", None if sh is None or sh_ly is None else round(sh - sh_ly, 1), "%p", LBL_EST, f"{s['segment']} 품목 안 비중의 변화: 예측 비중 − 전년 비중(각각 소수 한 자리로 반올림한 값의 차)", signed=True)
        F(f"{k}_GAP", gap, "%p", LBL_EST, f"{s['segment']} 증감률 − 품목 증감률", signed=True)
        ca_ = cat["next_abs_change"] or 0
        F(f"{k}_DRIVE", None if gated or not ca_ or (s["next_abs_change"] or 0) * ca_ <= 0 else round(s["next_abs_change"] / ca_ * 100, 1), "%", LBL_EST,
          f"{s['segment']} 증감 ÷ 품목 증감 × 100(순증 기준 · 반대 방향 세그먼트가 있으면 비율 합이 100%를 넘음 · 같은 방향일 때만)")
        F(f"{k}_PEAK", c.get("peak_month"), "월", LBL_REAL, f"{s['segment']} 계절 지수(최근 3개 12개월 묶음 평균)가 가장 큰 달 · 같으면 이른 달")
        F(f"{k}_LEAD", lead(c), "개월", LBL_ASM, f"{s['segment']} 준비 시작에서 정점까지의 달 수(규칙)", "계산 규칙 [가정]")
        pl = last_peak(s.get("profile"))
        ld = lead(c)
        if c.get("prep"):
            F(f"{k}_PREP_M", int(c["prep"][5:]), "월", LBL_ASM, f"{s['segment']} 준비 시작 달(세 해 평균 정점 기준 · 규칙)", "계산 규칙 [가정]")
        if pl and c.get("peak_month") and pl != c["peak_month"] and ld is not None:
            F(f"{k}_PREP_LAST_M", (pl - ld - 1) % 12 + 1, "월", LBL_ASM, f"{s['segment']} 준비 시작 달(가장 최근 시즌 정점 기준 · 같은 준비 기간을 그 정점에 적용)", "계산 규칙 [가정]")
        F(f"{k}_PEAK_LAST", pl, "월", LBL_REAL, f"{s['segment']}의 최근 12개월({last12})에서 검색량이 가장 많았던 달 · 같으면 늦은 달")
        F(f"{k}_N", s.get("n_keywords"), "개", LBL_REAL, f"{s['segment']} 예측에 들어간 검색어 수: {n_rule}")
        F(f"{k}_LO", s["next_lo"], "건", LBL_EST, f"{s['segment']} 범위 하단: 전년 동기 합 × 비율 후보(마지막 달 제외 · 포함 · 12개월) 중 최소 · {rule_c}")
        F(f"{k}_HI", s["next_hi"], "건", LBL_EST, f"{s['segment']} 범위 상단: 전년 동기 합 × 비율 후보 중 최대 · {rule_c}")
        F(f"{k}_RECENT", None if gated or not s.get("prior_sum") else pct(s["recent_sum"] / s["prior_sum"] - 1), "%", LBL_REAL,
          f"{s['segment']} ({last_note}최근 {W}개월({s['ratio_window'].split(' vs ')[0]}) 합 ÷ 전년 동기 합 − 1) × 100 · 자르지 않은 값", signed=True)
        F(f"{k}_YOY12", None if s.get("r_12m") is None else pct(s["r_12m"] - 1), "%", LBL_REAL, f"{s['segment']} (최근 12개월({last12}) 합 ÷ 그 전 12개월 합 − 1) × 100 · {rule_12}", signed=True)
        F(f"{k}_BT", pct(s.get("backtest_err")), "%", LBL_EST, f"{s['segment']} (점검 예측 합 ÷ 실측 합 − 1) × 100 · 비교 기간 끝을 {H}개월 앞당겨 같은 규칙으로 예측한 다음 {H}개월을 실측과 비교", signed=True)
        cc = s.get("concentration") or {}
        if cc.get("top_keyword") and not gated and cc["top_keyword_share"] <= 1:
            F(f"{k}_TOPKW", pct(cc["top_keyword_share"]), "%", LBL_REAL,
              f"{s['segment']} {last_note}최근 {W}개월 증감과 같은 방향으로 가장 크게 움직인 검색어 «{cc['top_keyword']}»의 증감 ÷ 세그먼트 증감 × 100(검색어 {cc['n_keywords']}개 중 · 반대로 움직인 검색어 {cc['n_opposite']}개)")
        if cc.get("top_month") and not gated and cc["top_month_share"] <= 1:
            F(f"{k}_TOPMONTH", pct(cc["top_month_share"]), "%", LBL_REAL,
              f"{s['segment']} {last_note}최근 {W}개월 증감과 같은 방향으로 가장 크게 움직인 달 {cc['top_month']}의 증감 ÷ 세그먼트 증감 × 100")
        flips = (s["next_lo"] - s["next_total_last_year"]) * (s["next_hi"] - s["next_total_last_year"]) < 0
        peak_moved = bool(pl and c.get("peak_month") and pl != c.get("peak_month"))
        skew = bool(not gated and (cc.get("top_keyword_share") or 0) >= CONC_SHARE and (cc.get("n_opposite") or 0) >= 1)   # 한 검색어 몫이 절반 이상인데 반대로 움직인 검색어가 있다
        if skew:                                             # 몰린 세그먼트는 검색어별 값을 사실로 낸다(해석이 검색어 이름과 값을 쓸 수 있게)
            for i_, kw in enumerate((cc.get("keywords") or [])[:KW_FACTS], 1):
                F(f"{k}_KW{i_}_LY", kw["prior"], "건", LBL_REAL, f"{s['segment']}의 검색어 «{kw['keyword']}» 전년 동기 {W}개월 합")
                if H >= 2:
                    F(f"{k}_KW{i_}_LY2", kw.get("prior_head2"), "건", LBL_REAL, f"{s['segment']}의 검색어 «{kw['keyword']}» 예측 기간 첫 2개월({hm[0]}~{hm[1]})의 전년 동기 합")
                F(f"{k}_KW{i_}_CHG", kw["change"], "건", LBL_REAL, f"{s['segment']}의 검색어 «{kw['keyword']}» 최근 {W}개월 합 − 전년 동기 {W}개월 합", signed=True)
        skew_m = bool(not gated and CONC_MONTH <= (cc.get("top_month_share") or 0) <= 1)   # 한 달 몫이 문턱 이상(위험 문장으로만 알린다)
        ly2 = sum(f["last_year"] or 0 for f in s["forecast"][:2]) if H >= 2 else None
        F(f"{k}_LY2", ly2, "건", LBL_REAL, f"{s['segment']} 예측 기간 첫 2개월({hm[0]}~{hm[1]})의 전년 동기 합" if H >= 2 else "")
        fm = [f["month"] for f in s["forecast"]]
        for suf, mo, basis in (("_LYP2", int(c["prep"][5:]) if c.get("prep") else None, "세 해 평균 정점 기준"),
                               ("_LYP2_LAST", facts.get(f"{k}_PREP_LAST_M", {}).get("value"), "최근 시즌 정점 기준")):
            i0 = next((i for i, m_ in enumerate(fm) if mo and int(m_[5:]) == mo), None)
            if i0 is not None and i0 + 2 <= len(fm):                # 준비 시작 달부터 2개월이 예측 기간 안에 있을 때만
                F(f"{k}{suf}", sum(f["last_year"] or 0 for f in s["forecast"][i0:i0 + 2]), "건", LBL_REAL,
                  f"{s['segment']} 준비 시작 달부터 2개월({fm[i0]}~{fm[i0 + 1]} · {basis})의 전년 동기 합")
        if skew and cc.get("top_keyword_change") is not None:
            F(f"{k}_REST_CHG", cc["window_change"] - cc["top_keyword_change"], "건", LBL_REAL,
              f"{s['segment']} 최근 {W}개월 증감에서 «{cc['top_keyword']}»을 뺀 나머지 검색어의 증감 합", signed=True)
        weak = gated or bool(s["provisional"]) or s["quality"] != "양호" or flips or skew
        S.append({"code": k, "name": s["segment"], "raw": s, "gated": gated, "gap": gap, "share": sh, "dshare": facts.get(f"{k}_DSHARE", {}).get("value"),
                  "strength": "낮음" if weak else "중간",
                  "why_weak": " · ".join(x for x in ("전년 검색량이 기준 미달이라 비율 미적용" if gated else "",
                                                     "마지막 달 포함 시 방향 바뀜(잠정)" if s["provisional"] else "",
                                                     "범위 안에서 증감 방향이 갈림" if flips and not s["provisional"] else "",
                                                     "최근 증감이 한 검색어에 쏠리고 반대 방향 검색어가 있음" if skew else "",
                                                     "과거 점검 오차 큼" if s["quality"] != "양호" else "") if x),
                  "peak_last": pl, "peak_moved": peak_moved, "conc": cc, "flips": flips, "skew": skew, "skew_m": skew_m})

    # ── 상위(품목)와 다르게 움직이는 세그먼트 후보
    cands = []

    def cand(kind, s, text, fids):
        cands.append({"id": f"K{len(cands) + 1}", "kind": kind, "segment": s["name"], "code": s["code"], "text": text,
                      "facts": [f for f in fids if f in facts], "strength": "낮음" if kind == "peak" and s["peak_moved"] else s["strength"],
                      "why_weak": " · ".join(x for x in (s["why_weak"], "최근 시즌 정점이 평균 정점과 다른 달" if kind == "peak" and s["peak_moved"] else "",
                                                         "최근 증감이 한 달에 쏠림(근거 강도 유지 · 리스크로 표기)" if s["skew_m"] and kind != "peak" else "") if x)})
    cy = pct(cat["next_yoy"]) or 0
    for s in S:
        c, k, r = s["raw"]["calendar"], s["code"], s["raw"]
        pm, cm = c.get("peak_month"), cal_cat.get("peak_month")
        if pm and cm and min((pm - cm) % 12, (cm - pm) % 12) >= PEAK_GAP:
            cand("peak", s, f"정점 {ref_(k + '_PEAK')} · 품목 정점 {ref_('C_PEAK')}과 다름 · 가장 최근 시즌 정점 {ref_(k + '_PEAK_LAST')} · 조회일 기준 «{c.get('status') or '미정'}»", [f"{k}_PEAK", "C_PEAK", f"{k}_PEAK_LAST", f"{k}_NEXT"])
        if s["gated"]:
            continue
        sy = pct(r["next_yoy"]) or 0
        if s["gap"] is not None and s["gap"] >= FASTER_PP and sy > 0:
            cand("faster", s, f"증감률 {ref_(k + '_YOY')}(절대 {ref_(k + '_ABS')}) · 품목 {ref_('C_YOY')}과의 차이 {ref_(k + '_GAP')}", [f"{k}_YOY", f"{k}_ABS", "C_YOY", f"{k}_GAP"])
        if cy and sy and (sy > 0) != (cy > 0) and abs(sy) >= OPPOSITE_MIN:
            cand("opposite", s, f"품목은 {ref_('C_YOY')}인데 이 세그먼트는 {ref_(k + '_YOY')}(절대 {ref_(k + '_ABS')})", [f"{k}_YOY", f"{k}_ABS", "C_YOY"])
        ca = cat["next_abs_change"] or 0
        if ca and (r["next_abs_change"] or 0) / ca >= DRIVER_SHARE:
            cand("driver", s, f"품목 증감 {ref_('C_ABS')} 가운데 {ref_(k + '_DRIVE')}({ref_(k + '_ABS')})가 이 세그먼트에서 발생", [f"{k}_ABS", "C_ABS", f"{k}_DRIVE"])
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
        line_series.append({"name": "기타", "values": series_of([s["raw"] for s in rest])})
    line = {"type": "chart", "chart": "line",
            "meta": {"title": f"세그먼트별 월 검색량 · 실측과 다음 {H}개월 예측",
                     "takeaway": "선 하나는 세그먼트 하나 · 세로 점선 뒤는 예측 [추정]",
                     "period": f"{hx[0]}~{hm[-1]}", "unit": "건(월)",
                     "method": "실측은 세그먼트 검색어 합(같은 검색은 한 번만) · 예측은 전년 동기 × 그 세그먼트의 최근 전년비 · 예측 합이 큰 다섯과 정점이 다른 세그먼트를 그리고 나머지는 «기타»",
                     "source": "월별 검색량 조회 응답(부록 호출 기록)", "limits": "예측 구간은 미관측 · 모은 검색어 기준 · 검색량은 판매량이 아님"},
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
                "meta": {"title": "세그먼트별 검색이 많은 달 · 계절 지수",
                         "takeaway": "줄마다 가장 진한 칸이 그 세그먼트의 정점 · 맨 아래 줄은 품목 합계",
                         "period": M["profile_window"], "unit": "지수(그 세그먼트의 월평균이 1) · 건(달 평균)",
                         "method": "최근 3개 12개월 블록에서 그 달 값 ÷ 블록 월평균의 평균", "source": "월별 검색량 조회 응답(부록 호출 기록)",
                         "limits": "지수는 세그먼트 내부 상대값 · 세그먼트 간 크기 비교는 월평균 건수로"},
                "data": {"rows": [n for n, _ in hrows], "cols": [f"{c}월" for c in range(1, 13)],
                         "values": [[p["si"].get(str(c)) for c in range(1, 13)] for _, p in hrows],
                         "raw": [month_avg(p) for _, p in hrows]}}

    # ── 받침 표 · 차트
    seg_rows = []
    for s in segs + [cat]:
        note = [t for t in ("전년 검색량이 기준 미달이라 비율 미적용" if s["gated"] == "예" else "", "잠정" if s["provisional"] else "",
                            "정점이 품목과 다름" if s["calendar"].get("anti_phase") == "예" else "") if t]
        seg_rows.append({"seg": "품목 합계" if s is cat else s["segment"], "b": s["next_total_last_year"], "c": s["next_total"], "d": s["next_abs_change"],
                         "p": pct(s["next_yoy"]), "rng": f"{s['next_lo']:,}~{s['next_hi']:,}", "up": s["next_total_upper"], "q": "점검 불가" if s.get("backtest_err") is None else f"오차 {sp(pct(s['backtest_err']))}%" + (" · 참고" if s["quality"] == "참고" else ""),
                         "n": s.get("n_keywords"), "y12": "" if s.get("r_12m") is None else sp(pct(s["r_12m"] - 1)) + "%",
                         "note": " · ".join(note) or None})
    table_seg = {"type": "table", "caption": f"세그먼트별 다음 {H}개월 예측",
                 "columns": [{"key": "seg", "label": "세그먼트"}, {"key": "n", "label": "검색어 수"}, {"key": "b", "label": "전년 동기 합", "role": "base"},
                             {"key": "c", "label": "예측 합", "role": "compare"}, {"key": "d", "label": "절대 증감", "role": "abs_change"},
                             {"key": "p", "label": "증감률(%)", "role": "pct_change"}, {"key": "rng", "label": "범위"},
                             {"key": "y12", "label": "최근 12개월 전년비"},
                             {"key": "up", "label": "표기만 다른 검색어까지 더한 상한"}, {"key": "q", "label": "과거 점검 오차"}],
                 "rows": seg_rows,
                 "meta": {"takeaway": "증감률과 증감 건수를 함께 표기", "period": f"{span} vs 12개월 전", "unit": "건(기간 합) · %",
                          "method": "예측은 전년 동기 × 최근 전년비 · 범위는 비율 후보 최소~최대", "source": "월별 검색량 조회 응답(부록 호출 기록)",
                          "limits": "전년 검색량이 기준 미달인 세그먼트는 비율 미적용 · 순위 문장에서 제외 · 증감률은 최근 3개월 전년비를 옮긴 값이라 최근 12개월 전년비와 함께 보기 · 상한은 표기만 다른 검색어를 따로 세어 더한 값이라 예측 합보다 클 수 있음 · 과거 점검 오차의 크기가 " + ref_("TH_QERR") + "를 넘으면 «참고»"}}
    bar = {"type": "chart", "chart": "bar",
           "meta": {"title": "세그먼트별 예측 전년비", "takeaway": "증감률 막대 옆에 증감 건수 병기", "period": f"{span} vs 12개월 전",
                    "unit": "% · 건", "method": "예측 합 ÷ 전년 동기 합 − 1", "source": "월별 검색량 조회 응답(부록 호출 기록)",
                    "limits": "전년 검색량이 기준 미달인 세그먼트는 비율 미적용이라 막대가 0에 가까움"},
           "data": {"labels": [s["segment"] for s in segs], "values": [pct(s["next_yoy"]) for s in segs],
                    "abs": [s["next_abs_change"] for s in segs], "value_unit": "%"}}
    def prep_last(s):                                        # 최근 시즌 정점이 평균 정점과 다르면 같은 준비 기간을 그 정점에 적용한 달
        c_, pl_ = s["calendar"], last_peak(s.get("profile"))
        if not (pl_ and c_.get("peak_month") and pl_ != c_["peak_month"] and c_.get("prep") and c_.get("peak")):
            return None
        return f"{(pl_ - month_diff(c_['prep'], c_['peak']) - 1) % 12 + 1}월"
    cal_rows = [{"seg": "품목 합계" if s is cat else s["segment"], "peak_last": last_peak(s.get("profile")), "prep_last": prep_last(s), **{k: s["calendar"].get(k) for k in
                ("season_type", "peak_month", "peak_consistency", "prep", "launch", "campaign_from", "peak", "end", "status")}} for s in segs + [cat]]
    table_cal = {"type": "table", "caption": "시즌 일정표",
                 "columns": [{"key": "seg", "label": "세그먼트"}, {"key": "season_type", "label": "유형"}, {"key": "peak_month", "label": "정점 월"},
                             {"key": "peak_consistency", "label": "정점 반복"}, {"key": "peak_last", "label": "최근 시즌 정점 월"}, {"key": "prep", "label": "준비 시작"}, {"key": "prep_last", "label": "최근 시즌 정점 기준 준비 시작 월"}, {"key": "launch", "label": "출시"},
                             {"key": "campaign_from", "label": "캠페인 시작"}, {"key": "peak", "label": "정점"}, {"key": "end", "label": "시즌 끝"},
                             {"key": "status", "label": "조회일 기준"}],
                 "rows": cal_rows,
                 "meta": {"takeaway": "날짜는 이 표에만 표기 · 실행 과제는 «정점 N개월 전부터»로 표기", "period": M["profile_window"], "unit": "월",
                          "method": "세그먼트별 준비 · 출시 · 캠페인 · 정점 · 시즌 끝 월 · 상승 시작은 정점에서 거꾸로 지수가 1 이상인 첫 달 · 준비는 상승 2개월 전 · 출시는 1개월 전",
                          "source": "월별 검색량 조회 응답(부록 호출 기록)", "limits": "규칙 기반 [가정] · 업종 준비 기간에 맞춰 조정 · 정점 월은 세 해 평균이라 최근 시즌 정점 월과 다를 수 있음 · 다르면 같은 준비 기간을 최근 시즌 정점에 적용한 달을 함께 표시"}}
    table_cand = {"type": "table", "caption": "주목 세그먼트 후보",
                  "columns": [{"key": "id", "label": "번호"}, {"key": "seg", "label": "세그먼트"}, {"key": "kind", "label": "무엇이 다른가"},
                              {"key": "st", "label": "근거 강도"}],
                  "rows": [{"id": k["id"], "seg": k["segment"], "kind": KIND_LABEL[k["kind"]], "st": k["strength"], "note": k["why_weak"] or None} for k in cands],
                  "meta": {"period": M["profile_window"], "unit": "세그먼트", "source": "월별 검색량 조회 응답(부록 호출 기록)",
                           "method": "품목과 다르게 움직이는 세그먼트를 규칙으로 계산(정점 · 증감률 · 방향 · 품목 증감 기여율 · 비중 변화) · 기준은 부록 «분석 기준»",
                           "limits": "규칙 계산 후보 [가정] · 근거 강도가 낮은 후보는 해석의 주어로 쓰지 않음"}}

    conc_rows = []
    for s in S:
        cc = s["conc"]
        if not cc or s["gated"]:
            continue
        conc_rows.append({"seg": s["name"], "n": cc["n_keywords"], "d": cc["window_change"], "kw": cc.get("top_keyword"),
                          "ks": share_cell(cc.get("top_keyword_share")), "opp": cc["n_opposite"],
                          "mo": cc.get("top_month"), "ms": share_cell(cc.get("top_month_share"))})
    table_conc = {"type": "table", "caption": "증감 쏠림 점검",
                  "columns": [{"key": "seg", "label": "세그먼트"}, {"key": "n", "label": "검색어 수"}, {"key": "d", "label": f"최근 {W}개월 증감(건)"},
                              {"key": "kw", "label": "가장 크게 움직인 검색어"}, {"key": "ks", "label": "해당 검색어 비율"},
                              {"key": "opp", "label": "반대로 움직인 검색어 수"}, {"key": "mo", "label": "가장 크게 움직인 달"}, {"key": "ms", "label": "해당 월 비율"}],
                  "rows": conc_rows,
                  "meta": {"takeaway": "비율이 절반을 넘으면 세그먼트 전체 흐름으로 해석하지 않음", "period": segs[0]["ratio_window"] + (f" · 기준월 {ref} 제외" if last_note else ""), "unit": "건 · %",
                           "method": f"최근 {W}개월 증감이 한 검색어 · 한 달에 쏠렸는지 점검 · 최근 {W}개월 합 − 전년 동기 합을 검색어별 · 월별로 분해 · 비율은 세그먼트 증감과 같은 방향 항목 중 최대값",
                           "source": "월별 검색량 조회 응답(부록 호출 기록)", "limits": "«전체 증감보다 큼»은 반대 방향 검색어나 월이 있어 서로 상쇄된 경우 · 검색어 이름은 조회 응답의 표기 그대로"}} if conc_rows else None

    prov = [s["segment"] for s in segs if s["provisional"]]
    gated = [s["segment"] for s in segs if s["gated"] == "예"]
    weakq = [s["segment"] for s in segs if s["quality"] != "양호"]
    skewed = [s["name"] for s in S if s["skew"]]
    skewed_m = [s["name"] for s in S if s["skew_m"]]
    moved = [s["name"] for s in S if s["peak_moved"]]
    risks = ["검색량은 관심 신호이며 판매량이 아닙니다. 대응 규모는 사내 판매 · 재고와 대조해 정합니다.",
             "예측은 최근 전년비가 이어진다는 가정에 기댑니다. 범위는 확률 구간이 아닙니다. 예측 기간의 실제 검색량은 아직 관측되지 않았습니다"
             + ("(조회일 기준 일부 달은 경과 또는 진행 중)." if M["horizon_elapsed_at_query"] else "."),
             "수집한 검색어 기준이며 합계를 시장 규모로 해석하지 않습니다." + (f" 월별 검색량을 조회한 검색어의 검색량은 측정 검색어 전체의 {ref_('SHARE')}입니다." if "SHARE" in facts else "")
             + (f" 연관 검색어가 조회 한도에 도달해 표본 밖 검색어는 미확인입니다(분석 키워드 {', '.join(col['truncated'])})." if col.get("truncated") else "")]
    care = [x for x in (f"마지막 달을 넣으면 전년비 방향이 바뀜(잠정): {', '.join(prov)}" if prov else "",
                        f"전년 검색량이 기준 미달이라 비율 미적용: {', '.join(gated)}" if gated else "",
                        f"과거 점검 오차 큼: {', '.join(weakq)}" if weakq else "",
                        f"최근 증감의 절반 이상이 한 검색어에서 발생하고 반대 방향 검색어가 있음: {', '.join(skewed)}" if skewed else "",
                        f"최근 증감이 한 달에 쏠림: {', '.join(skewed_m)}" if skewed_m else "",
                        f"가장 최근 시즌의 정점 달이 평균 정점과 다름: {', '.join(moved)}" if moved else "") if x]
    if care:
        risks.append("아래 세그먼트는 값을 그대로 해석하기 어렵습니다. " + " · ".join(care) + ".")
    if "SUSP" in facts:
        risks.append(f"마지막 달이 덜 찬 것으로 보이는 검색량 행이 {ref_('SUSP')} 있어 그 달은 비율 계산에서 제외했습니다.")
    elif not rc:
        risks.append("마지막 달 완결성은 점검하지 않았습니다 [데이터 공백].")
    lo2, hi2 = ref_('C_LO2' if 'C_LO2' in facts else 'C_LO'), ref_('C_HI2' if 'C_HI2' in facts else 'C_HI')
    questions = [{"q": "첫 2개월 검색량이 **예측 범위 안**에 듭니까?",
                  "how": f"새 기준월의 같은 검색어 월별 검색량을 재조회해 {name} 첫 2개월 실측을 예측 범위 {lo2}~{hi2}와 대조",
                  "cost": "검색어 수만큼의 월별 검색량 조회(호출 전에 견적)",
                  "branches": [{"if": "범위 상단 초과", "then": "실행 과제 대응 규모를 범위 상단 기준으로 재설정"},
                               {"if": "범위 안", "then": "실행 과제 순서와 대응 규모 유지"},
                               {"if": "2개월 연속 범위 하단 미만", "then": "대응 규모를 범위 하단 기준으로 재설정 · 일정은 재계산한 정점 월 기준으로 조정"}]}]
    if prov:
        questions.append({"q": "마지막 달 확정 뒤에도 **잠정 세그먼트 방향**이 유지됩니까?",
                          "how": f"마지막 달 값이 확정된 월별 검색량을 재조회해 같은 사전으로 재집계(잠정 세그먼트: {', '.join(prov)})", "cost": "검색어 수만큼의 월별 검색량 조회(호출 전에 견적)",
                          "branches": [{"if": "방향 유지", "then": "해당 세그먼트 대응 규모 유지"},
                                       {"if": "방향 전환", "then": "해당 세그먼트 대응 규모를 전년 동기 기준으로 재설정"}]})
    return {"M": M, "segs": segs, "cat": cat, "S": S, "cands": cands, "facts": facts, "line": line, "heat": heat, "table_seg": table_seg, "bar": bar,
            "table_cal": table_cal, "table_cand": table_cand, "table_conc": table_conc, "risks": risks, "questions": questions, "calls": calls, "col": col, "scr": scr,
            "H": H, "W": W, "span": span, "ref": ref, "qm": qm, "c_all": c_all, "name": name, "hm": hm}


CALL_WORDS = ((r"seed=", "분석 키워드 "), (r"limit (\S+)", r"최대 \1개"), (r"gl=", "국가 "), (r"data_type=ads_metrics", "검색량 요약"),
              (r"data_type=all", "월별 검색량"), (r"^STEP \d+ ", ""), (r"볼륨 스크린", "검색량 확인"))


def call_view(c):
    """호출 기록을 화면 말로 바꾼다(원장 파일의 원문은 그대로 둔다)."""
    for k in ("params", "step"):
        for a, b in CALL_WORDS:
            c[k] = re.sub(a, b, c[k]) if c.get(k) else c.get(k)
    return c


def facts_v(D, fid):
    return (D["facts"].get(fid) or {}).get("value")


# ───────────────────────── brief
def cmd_brief(a):
    D = prepare(load(a.result), load(a.ledger), a.category)
    out = pathlib.Path(a.result).resolve().parent
    M, cat, name = D["M"], D["cat"], D["name"]
    L = [f"# 해석 입력 — {name} 시즌 수요 예측 · 다음 {D['H']}개월({D['span']}) · 기준월 {D['ref']} · 조회일 {M['queried_at']}", "",
         "아래 데이터만 근거로 `analysis.json` 을 쓴다(모양은 `analysis.template.json`).",
         "- **품목을 물었으니 주인공은 세그먼트다.** 품목 합계는 숫자 칩으로 따로 나가니, 메시지는 «품목과 다르게 움직이는 세그먼트» 후보(K 번호)에서 고른다. 후보가 둘 이상이면 메시지 둘 이상이 후보를 가리켜야 한다.",
         "- 숫자는 사실 ID(`{{S3_ABS}}`)로만 쓴다. 사실 ID 는 단위와 부호까지 붙어 나온다(`{{C_YOY}}` → «+12.7%») — 뒤에 단위를 다시 쓰지 않는다.",
         "- 증감률은 절대 증감과 함께 쓴다. 순위 말(«가장 크게»)은 값으로 확인하고, 전년 검색량이 기준 미달이라 비율을 쓰지 않은 세그먼트를 순위의 주어로 쓰지 않는다.",
         "- 메시지의 `so_what` 은 «전략적 함의»(그래서 무엇을 뜻하나)를 쓰고 (해석) 또는 (가설)로 끝낸다. 근거 강도는 스크립트가 후보에서 붙인다.",
         "- **날짜를 쓰지 않는다**(결론 · 헤드라인 · 전략적 함의 · 의미 · 할 일). 일정은 «정점 몇 달 전부터»(`{{S3_LEAD}}`)로 말한다 — 날짜는 받침 자료의 일정표에 있다.",
         "- 조회일 기준 상태가 «출시 시점 지남» · «시즌 진행 중»인 세그먼트에 «준비한다»를 권하지 않는다 — 이번 시즌은 캠페인 · 재고로, 준비는 다음 시즌으로 쓴다.",
         "- **확인은 할 일이 아니다.** «확인한다 · 다시 잰다»는 `next_questions`(결과마다 무엇을 할지)로 쓴다. 실행 시기 말(«N월 안에» · «다음 분기»)도 쓰지 않는다 — 할 일은 순서로만.",
         f"- **본문 문장(답 · support · head · points · so_what · implication)은 합쇼체**(~습니다)로, **할 일 항목(title · why · metric · expand · stop)은 명사형**으로 쓴다.",
         f"- 글은 짧게 — 답 한 문장, 헤드라인은 한 줄, 줄표(—)와 꾸미는 말(가른다 · 쥔다 · 정면 대결 · 추격)을 쓰지 않는다. 해석 글자 수 합은 {gate.TEXT_BUDGET}자까지다.",
         "- 인과를 단정하지 않는다. 검색을 판매 · 점유 · 사람 수로 쓰지 않는다.",
         f"- **컨설팅 문체**(`references/consulting-voice.md`): `thesis.text` 는 결론 한 문장({COPY_MAX['thesis']}자 이하 · 무엇을 어디에) · 단서는 `tag`, 근거 수치는 `points`(셋까지). "
         f"`exec_summary`(현황 · 우선 실행 과제 · 핵심 리스크)는 칸마다 셋까지 **개조식 명사형**(«~입니다» 없이 · 실행 과제 첫 줄은 «A1 …»). "
         f"메시지 `head` 는 결론 {COPY_MAX['head']}자 이하(숫자 하나까지 · «추정 · 계산됩니다 · 보입니다» 같은 단서는 `note` 로) · `points` 셋까지 줄마다 {COPY_MAX['point']}자 이하 · "
         f"`so_what` 은 실행 과제(A1 …)와 잇는 한 문장 {COPY_MAX['so_what']}자 이하. 어휘: 3개월 · 12개월 · 전년 동기 · 파일럿 · 확대 조건 · 중단 조건 · 따라서 · 조회 표본. «우리» · 줄표 · «차감» 금지.",
         "- **후속 검증 질문**(`next_questions.q`)은 관련 질문 칩처럼 «?»로 끝나는 32자 이하 한 문장으로, 판단할 핵심어를 `**굵게**` 표시한다(«첫 2개월에도 **증가 검색어 증가**가 유지됩니까?»). 무엇을 판단하는지 쓰고 데이터를 받는 방식은 `how` 로 쓴다. 갈래(`branches`)의 `then` 은 어느 과제가 어떻게 바뀌는지(«A1 실행 순서 유지»). 다른 스킬이 이어 받으면 `skill`(스킬 폴더 이름) · `pass`([{label, value}])를 적는다.",
         "- **증감률은 최근 3개월 전년비를 예측 기간에 옮긴 값이다.** 세그먼트 범위(`S3_LO`~`S3_HI`)가 전년 동기 합(`S3_LY`)을 사이에 두면 방향을 단정하지 않고 범위와 함께 잠정으로 쓴다. 최근 12개월 전년비(`S3_YOY12`)와 방향 · 크기가 다르면 그 사실을 함께 적는다.",
         f"- **쏠림을 먼저 본다.** 아래 «읽을 때 볼 것» 표에서 한 검색어 비율(`S3_TOPKW`)이 절반 이상이고 반대로 움직인 검색어가 있으면 세그먼트 전체의 흐름으로 일반화하지 않고, 권고 대상을 그 검색어로 좁혀 이름을 적는다(이름은 표의 표기 그대로). 검색어가 하나뿐인 세그먼트는 그 검색어의 흐름이라고 적는다. 한 달 비율(`S3_TOPMONTH`)이 `TH_CONC_M` 이상이면 그 증감이 예측 기간 내내 이어진다고 쓰지 않는다. 할 일의 기준값과 판단 기준은 같은 기간으로 쓴다. 성과는 준비를 시작한 뒤의 기간으로 잰다(준비 시작 달부터 2개월은 `S3_LYP2` · 최근 시즌 정점 기준은 `S3_LYP2_LAST` · 예측 기간 첫 2개월 `S3_LY2` 는 준비 시작이 예측 첫 달일 때만).",
         "- **정점은 세 해 평균(`S3_PEAK`)과 가장 최근 시즌(`S3_PEAK_LAST`)을 함께 본다.** 둘이 다르면 «정점이 늦다 · 다르다»를 단정하지 않고 준비 시작 달 두 개(`S3_PREP_M` · `S3_PREP_LAST_M`)를 달 이름으로 함께 적는다. 달 이름은 위 «날짜를 쓰지 않는다»의 날짜(연-월)가 아니다.",
         "- 부호가 붙어 나오는 사실 ID(증감 · 차이) 뒤에 방향어(늘어 · 줄어 · 높게 · 낮게)를 겹쳐 쓰지 않는다. 숫자를 글자로 풀어 쓰지 않는다(사실 ID 가 없는 수는 쓰지 않는다).", "",
         "## 품목 합계(맥락 — 숫자 칩으로 나간다)",
         f"- 예측 합 C_NEXT {cat['next_total']:,} · 전년 동기 합 C_LY {cat['next_total_last_year']:,} · 증감 C_ABS · 증감률 C_YOY {sp(pct(cat['next_yoy']))}% · 최근 12개월 전년비 C_YOY12 {sp(facts_v(D, 'C_YOY12'))}%",
         f"- 범위 C_LO~C_HI {cat['next_lo']:,}~{cat['next_hi']:,}" + (f" · 과거 점검 오차 C_BT {sp(pct(cat['backtest_err']))}%" if cat.get("backtest_err") is not None else ""),
         f"- 정점 C_PEAK {cat['calendar'].get('peak_month')}월(세 해 평균) · 가장 최근 시즌 정점 C_PEAK_LAST {facts_v(D, 'C_PEAK_LAST')}월 · 정점 반복 {cat['calendar'].get('peak_consistency')} · 준비는 정점 C_LEAD 전부터(규칙) · 조회일 기준 «{cat['calendar'].get('status')}»",
         "", "## 세그먼트(주인공)", "| 코드 | 세그먼트 | 예측 합 | 전년 동기 합 | 증감 | 증감률 | 품목과의 차이 | 비중(전년→예측) | 정점 | 조회일 기준 | 근거 강도 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in D["S"]:
        r, c = s["raw"], s["raw"]["calendar"]
        L.append(f"| {s['code']} | {s['name']} | {r['next_total']:,} | {r['next_total_last_year']:,} | {r['next_abs_change']:+,} | {sp(pct(r['next_yoy']))}% | "
                 f"{'' if s['gap'] is None else f'{s['gap']:+.1f}%p'} | {D['facts'].get(s['code'] + '_SHARE_LY', {}).get('value')}→{s['share']}% | "
                 f"{c.get('peak_month') or '—'}월 | {c.get('status') or '—'} | {s['strength']}{' (' + s['why_weak'] + ')' if s['why_weak'] else ''} |")
    L += ["", "## 읽을 때 볼 것(세그먼트 범위 · 12개월 전년비 · 최근 시즌 정점 · 쏠림)",
          "| 코드 | 세그먼트 | 검색어 수 | 범위(하단~상단) | 최근 3개월 전년비 | 최근 12개월 전년비 | 과거 점검 오차 | 정점(평균 → 최근 시즌) | 가장 크게 움직인 검색어(비율) | 가장 크게 움직인 달(비율) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for s in D["S"]:
        r, cc, k = s["raw"], s["conc"] or {}, s["code"]
        fv = lambda f: facts_v(D, f"{k}_{f}")
        L.append(f"| {k} | {s['name']} | {r.get('n_keywords')} | {r['next_lo']:,}~{r['next_hi']:,}{' (전년 합을 사이에 둠)' if s['flips'] else ''} | "
                 f"{sp(fv('RECENT')) + '%' if fv('RECENT') is not None else '비율 미적용'} | {sp(fv('YOY12')) + '%' if fv('YOY12') is not None else ''} | "
                 f"{sp(fv('BT')) + '%' if fv('BT') is not None else ''} | {r['calendar'].get('peak_month') or ''}월 → {s['peak_last'] or ''}월 | "
                 f"{'«' + cc['top_keyword'] + '» ' + share_cell(cc['top_keyword_share']) + ' · 반대 방향 ' + str(cc['n_opposite']) + '개' if cc.get('top_keyword') and not s['gated'] else ''} | "
                 f"{cc['top_month'] + ' ' + share_cell(cc['top_month_share']) if cc.get('top_month') and not s['gated'] else ''} |")
    kwl = [f"- {s['name']}: " + " · ".join(f"«{kw['keyword']}» 전년 `{s['code']}_KW{i_}_LY` {kw['prior']:,} · 증감 `{s['code']}_KW{i_}_CHG` {kw['change']:+,} · 첫 2개월 전년 `{s['code']}_KW{i_}_LY2` {kw.get('prior_head2') or 0:,}"
                                              for i_, kw in enumerate((s["conc"].get("keywords") or [])[:KW_FACTS], 1)) for s in D["S"] if s["skew"]]
    if kwl:
        L += ["", f"### 몰린 세그먼트의 검색어별 값(최근 {D['W']}개월 합과 전년 동기 합의 차이)"] + kwl
    L += ["", "세그먼트마다 쓸 수 있는 사실 ID: `S1_NEXT` · `S1_LY` · `S1_YOY` · `S1_ABS` · `S1_LO` · `S1_HI` · `S1_RECENT` · `S1_YOY12` · `S1_BT` · `S1_N` · `S1_SHARE` · `S1_SHARE_LY` · `S1_DSHARE` · `S1_GAP` · `S1_DRIVE` · `S1_PEAK` · `S1_PEAK_LAST` · `S1_LEAD` · `S1_TOPKW` · `S1_TOPMONTH` · `S1_LY2` · `S1_LYP2` · `S1_LYP2_LAST` · `S1_PREP_M` · `S1_PREP_LAST_M` (있는 것만 · `facts.json`)",
          "", f"## 품목과 다르게 움직이는 세그먼트 후보 [가정: 정점 {PEAK_GAP}개월 이상 차이 · 증감률 {FASTER_PP:g}%p 이상 높음 · 방향 반대 · 품목 증감의 {DRIVER_SHARE:.0%} 이상 · 비중 {SHARE_PP:g}%p 이상 변화]"]
    L += [f"- **{k['id']}** {k['segment']} — {KIND_LABEL[k['kind']]}: {k['text']} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "") for k in D["cands"]] or ["- 후보 없음 — 세그먼트가 품목과 같이 움직인다. 메시지는 품목 기준으로 쓰고 그 사실을 적는다."]
    L += ["", "## 일정 상태(문장에는 날짜 대신 «정점 몇 달 전»)"]
    for s in D["S"] + [{"name": "품목 합계", "raw": cat}]:
        t = plan_text(s["raw"]["calendar"], D["qm"])
        if t:
            L.append(f"- {s['name']}: «{s['raw']['calendar'].get('status')}» · 최근 세 번의 12개월 묶음 중 정점이 같은 묶음 {s['raw']['calendar'].get('peak_consistency') or '—'} — {t}")
    (out / "brief.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(D["facts"], ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "candidates.json").write_text(json.dumps(D["cands"], ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = {"thesis": {"text": "전략적 핵심 판단 한 문장(60자 이하 · 합쇼체) — 무엇을 어디에 하는지만, 단서 · 두 번째 권고 없이",
                      "tag": "(가설이면) 짧은 꼬리표 — 예: 가설 기반 파일럿 · 사내 지표 검증",
                      "points": ["(선택) 근거 수치 한 줄 {{S1_ABS}} — 셋까지 · 합쇼체 · 70자 이하"]},
           "exec_summary": {"situation": ["대상 + 수치({{S1_ABS}}) + 판정 명사 — 개조식 명사형 · 셋까지"],
                            "action": ["A1 대상 + 행동 명사(… 파일럿)", "1순위 · 담당", "확대 기준 명사구"],
                            "risks": ["한계 명사구 — 예: 최근 3개월 전년비 지속 가정, 표본 외 검색어 미확인"]},
           "slide_title": "(선택) PPT 한 장 제목 한 줄(46자 이하)",
           "lede": "결론 한 문장 — 다음 시즌에 어느 세그먼트를 어떻게 다르게 준비해야 하나(날짜 없이)",
           "headings": {"summary": "핵심 그림이 말하는 결론 한 줄(답 문장과 다르게 · 줄표 없이)"},
           "support": ["답을 받치는 사실 2~3줄 — 숫자 칩(C_NEXT · C_ABS · C_YOY · C_PEAK)과 겹치지 않게 세그먼트 사실로"],
           "messages": [{"about": ["K1"], "head": "결론 한 문장(45자 이하 · 숫자 하나까지 · 단서 없이)", "points": ["사실 2~3줄(줄마다 70자 이하) — {{S1_YOY}}(절대 {{S1_ABS}}) 처럼 수치 + 비교 기준만"],
                         "note": "(선택) 단서 — 추정 · 조회 표본 기준 · 가정(근거 강도 옆에 붙는다)", "so_what": "전략적 함의 한 문장(80자 이하 · 실행 과제와 잇기) (해석)"},
                        {"about": ["category"], "head": "(후보가 없을 때만) 품목 기준 메시지", "points": ["…", "…"], "so_what": "… (가설)"}],
           "implication": {"html": "먼저 검토할 방향을 한 문장으로 쓰고 «…을 권합니다»로 끝낸다", "unreviewed": ["판매량 · 재고", "업종별 준비 기간"]},
           "actions": [{"id": "A1", "title": "대상 + 조치 + 파일럿(짧은 행동 명사구 30자 이하 · 날짜 없이 · 먼저 할 일부터)", "target": "세그먼트 이름 또는 품목", "why": "근거 한 줄",
                        "metric": "측정 지표(KPI)", "expand": "확대 조건(… 경우 단계적 확대)", "stop": "중단 조건(… 경우 현행으로 원복)"}],
           "_actions_note": "줄이는 방향의 할 일이면 조건 표지를 바꾼다: \"expand_label\": \"유지\", \"stop_label\": \"되돌리기\" (없으면 «확대» · «중단»). 대상이 세그먼트가 아니라 검색어 하나면 \"baseline\" 에 그 검색어의 기준값을 사실 ID 로 적는다(없으면 세그먼트의 전년 동기 합)",
           "risks": ["(선택) 이 분석만의 위험 — 공통 위험은 스크립트가 붙인다"],
           "next_questions": [{"q": "(선택) 관련 질문 칩 — «?»로 끝나는 32자 이하 · 핵심어 **굵게**", "how": "확인 방법", "cost": "추가 비용",
                               "branches": [{"if": "결과 1", "then": "이어질 행동"}, {"if": "결과 2", "then": "이어질 행동"}]}]}
    (out / "analysis.template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"해석 입력 → {out / 'brief.md'} · 사실 {len(D['facts'])}개 · 다르게 움직이는 세그먼트 후보 {len(D['cands'])}개 → candidates.json · 작성 틀 → analysis.template.json")
    return 0


# ───────────────────────── 해석 검사
sha_of, plain = gate.sha_of, gate.plain


def check_analysis(an, D):
    names = {s["name"]: s for s in D["S"]}
    errs, strength = gate.check_common(
        an, facts=D["facts"], cands=D["cands"], targets=set(names) | {"품목"}, upper="품목", lower="세그먼트",
        kpi_ids=("C_NEXT", "C_ABS", "C_YOY", "C_PEAK"), total_quality_ok=D["cat"]["quality"] == "양호", jargon=("역위상",))
    need = lambda ok, msg: errs.append(msg) if not ok else None
    for x in an.get("actions") or []:
        tg = x.get("target")
        if tg not in names and tg != "품목":
            continue
        st = (names[tg]["raw"] if tg in names else D["cat"])["calendar"].get("status") or ""
        if st.startswith(("캠페인", "시즌 진행")) and "준비" in plain(x.get("title")):
            need("다음 시즌" in plain(x.get("title")), f"{x.get('id')}: «{tg}» 는 조회일 기준 «{st}» — 이번 시즌 준비를 권하지 않는다(캠페인 · 재고로, 준비는 다음 시즌)")
    ids = lambda t: re.findall(r"\{\{(\w+)\}\}", str(t or ""))
    for x in an.get("actions") or []:                        # 기준값과 판단 기준은 같은 기간
        rule, base = plain(x.get("expand")) + " " + plain(x.get("stop")), ids(x.get("baseline"))
        two, three = bool(re.search(r"두 달|2개월", rule)), bool(re.search(r"석 달|3개월", rule))
        if two or three or base:
            need(bool(base), f"{x.get('id')}: 판단 기준이 «{'2개월' if two else '3개월'}» 합인데 기준값(baseline)이 없다(기본 기준값은 예측 기간 전체 합이다)")
            need(not base or two == all(i.endswith(("_LY2", "_LYP2", "_LYP2_LAST")) for i in base),
                 f"{x.get('id')}: 기준값과 판단 기준의 기간이 다르다(첫 2개월로 판단하면 기준값은 `…_LY2`, 준비 시작 달부터 2개월이면 `…_LYP2` · `…_LYP2_LAST`, 다른 기간이면 그 기간의 사실)")
    errs += copy_errors(an, D["facts"])
    lines = list(an.get("support") or []) + [p_ for m in an.get("messages") or [] for p_ in m.get("points") or []] + [x.get("why") for x in an.get("actions") or []]
    for ln in lines:                                         # 증감률은 같은 대상의 절대 증감과 함께
        got = ids(ln)
        for i in got:
            if i.endswith("_YOY") and i[:-4] + "_ABS" not in got:
                need(False, f"증감률 `{i}` 를 쓴 문장에 같은 대상의 절대 증감 `{i[:-4]}_ABS` 가 없다: «{str(ln)[:40]}»")
    return errs, strength


def shown(t, facts):
    """화면에 나가는 글자 — 사실 자리를 화면 표기로 채운 글(렌더러와 같은 셈)."""
    import render_report as RR                               # 공통 렌더러의 사실 표기를 그대로 쓴다(값을 새로 만들지 않는다)
    return RR.plain(t, facts)


def copy_errors(an, facts):
    """컨설팅 문체 검사(references/consulting-voice.md) — 핵심 판단 · 경영진 요약 · 인사이트 길이 · 후속 검증 연계."""
    errs = []
    need = lambda ok, msg: errs.append(msg) if not ok else None
    th = an.get("thesis")
    th = {"text": th} if isinstance(th, str) else (th or {})
    tt = shown(th.get("text"), facts)
    need(tt, "`thesis.text` 가 비었다 — 전략적 핵심 판단 한 문장(무엇을 · 어디에)")
    if tt:
        need(len(tt) <= COPY_MAX["thesis"], f"thesis.text 는 {COPY_MAX['thesis']}자 이하 · 지금 {len(tt)}자 — 근거는 points, 단서는 tag 로")
        need(len(re.findall(r"[.?!](?:\s|$)", tt)) <= 1 and gate.POLITE.search(tt), "thesis.text 는 합쇼체 한 문장")
        bad = [w for w in HEDGE if w in tt]
        need(not bad, f"thesis.text 에 단서 · 방법 말 {bad} — 꼬리표(tag)로 옮긴다")
        need(not gate.bare_numbers(th.get("text")) and not gate.SCHEDULE.search(tt), "thesis.text: 숫자는 사실 ID 로만 · 날짜 · 실행 시기 없이")
    need(len(shown(th.get("tag"), facts)) <= COPY_MAX["tag"], f"thesis.tag 는 짧은 꼬리표({COPY_MAX['tag']}자 이하)")
    tp = th.get("points") or []
    need(len(tp) <= 3, f"thesis.points 는 셋까지 · 지금 {len(tp)}개")
    for i, x in enumerate(tp, 1):
        s = shown(x, facts)
        need(len(s) <= COPY_MAX["point"] and gate.POLITE.search(s), f"thesis.points[{i}]: 합쇼체 한 줄({COPY_MAX['point']}자 이하) · 지금 {len(s)}자")
    ex = an.get("exec_summary") or {}
    act_ids = [x.get("id") for x in an.get("actions") or []]
    for k in ("situation", "action", "risks"):
        xs = ex.get(k) or []
        need(1 <= len(xs) <= 3, f"exec_summary.{k} 는 1~3줄(개조식 명사형)")
        for i, x in enumerate(xs, 1):
            s = shown(x, facts)
            need(not (gate.POLITE.search(s) or gate.PLAIN_END.search(s)), f"exec_summary.{k}[{i}]: 개조식 명사형으로 쓴다(«~입니다.» 금지) — «{s[-14:]}»")
            need(len(s) <= COPY_MAX["exec"], f"exec_summary.{k}[{i}]: 한 줄({COPY_MAX['exec']}자 이하) · 지금 {len(s)}자")
            need(not gate.bare_numbers(x), f"exec_summary.{k}[{i}]: 숫자는 사실 ID 로만 {gate.bare_numbers(x)[:3]}")
    if act_ids and ex.get("action"):
        need(str(ex["action"][0]).startswith(tuple(act_ids)), "exec_summary.action 첫 줄은 과제 ID 로 시작한다(«A1 … 파일럿»)")
    for i, m in enumerate(an.get("messages") or [], 1):
        h, sw = shown(m.get("head"), facts), shown(m.get("so_what"), facts)
        need(len(h) <= COPY_MAX["head"], f"messages[{i}].head 는 결론 한 문장 {COPY_MAX['head']}자 이하 · 지금 {len(h)}자")
        need(len(re.findall(r"\{\{", str(m.get("head") or ""))) <= 1, f"messages[{i}].head 의 숫자는 하나까지")
        bad = [w for w in HEDGE if w in h]
        need(not bad, f"messages[{i}].head 에 단서 · 방법 말 {bad} — note 로 옮긴다")
        pts = m.get("points") or []
        need(len(pts) <= 3, f"messages[{i}].points 는 셋까지 · 지금 {len(pts)}개")
        for j, x in enumerate(pts, 1):
            s = shown(x, facts)
            need(len(s) <= COPY_MAX["point"], f"messages[{i}].points[{j}] 는 한 줄 {COPY_MAX['point']}자 이하 · 지금 {len(s)}자")
        need(len(sw) <= COPY_MAX["so_what"] and re.search(r"\bA\d", sw), f"messages[{i}].so_what 은 실행 과제(A…)와 잇는 한 문장 {COPY_MAX['so_what']}자 이하 · 지금 {len(sw)}자")
    for x in an.get("actions") or []:                          # 실행 과제 제목은 후속 검증 로드맵 카드에도 나간다(«A1 …» · 짧은 행동 명사구)
        tt_ = shown(x.get("title"), facts)
        need(len(tt_) <= COPY_MAX["task"], f"{x.get('id')}.title 은 짧은 행동 명사구 {COPY_MAX['task']}자 이하 · 지금 {len(tt_)}자")
        need("시험" not in tt_, f"{x.get('id')}.title: «시험» 대신 «파일럿»")
    st = shown(an.get("slide_title"), facts)
    need(len(st) <= COPY_MAX["slide_title"], f"slide_title 은 한 줄 {COPY_MAX['slide_title']}자 이하 · 지금 {len(st)}자")
    for i, q in enumerate(an.get("next_questions") or [], 1):
        qs = shown(str(q.get("q") or "").replace("**", ""), facts)
        need(len(qs) <= COPY_MAX["question"] and qs.endswith("?") and "**" in str(q.get("q") or ""),
             f"next_questions[{i}].q 는 관련 질문 칩 — «?»로 끝나는 {COPY_MAX['question']}자 이하 한 문장 · 판단 핵심어를 **굵게** · 지금 {len(qs)}자")
        need(not re.search(r"다시 받|받은 경로|요청한 수|호출", str(q.get("q") or "")), f"next_questions[{i}].q 는 무엇을 판단하는지 쓴다 — 데이터를 받는 방식은 how 로")
        sk = q.get("skill")
        need(not sk or re.fullmatch(r"[a-z0-9-]+", str(sk)), f"next_questions[{i}].skill 은 스킬 폴더 이름")
        need(not q.get("pass") or (sk and all(isinstance(x, dict) and x.get("label") for x in q["pass"])),
             f"next_questions[{i}].pass 는 skill 과 함께 [{{label, value}}] 목록")
    blob = json.dumps(an, ensure_ascii=False)
    need("우리" not in blob, "«우리» 대신 자사 · 사내")
    need("—" not in blob, "줄표(—)를 쓰지 않는다 — 구분은 « · »")
    need("차감" not in blob, "크레딧에 «차감»을 쓰지 않는다")
    return errs


# ───────────────────────── 검토
CRITERIA = gate.criteria("품목", "세그먼트", extra=[
    ("시즌", "지난 시즌의 준비를 권하지 않는가 · 정점 달과 준비 시작을 날짜(연-월)가 아니라 «정점 몇 달 전부터»로 말하는가(평균 정점과 최근 시즌 정점이 다른 세그먼트는 준비 시작 달 두 개를 달 이름으로 함께 적을 수 있다)")])


def cmd_review_task(a):
    D = prepare(load(a.result), load(a.ledger), a.category)
    out = pathlib.Path(a.result).resolve().parent
    f = gate.write_review_task(out, a.analysis, title=f"{D['name']} 시즌 수요 예측 한 장의 해석", crit=CRITERIA, facts=D["facts"], sections=[
        ("품목과 다르게 움직이는 세그먼트 후보(규칙 계산)",
         [f"- {k['id']} {k['segment']}: {KIND_LABEL[k['kind']]} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "") for k in D["cands"]]),
        ("일정 상태(최근 세 번의 12개월 묶음 중 정점 달이 같은 묶음 수 포함)",
         [f"- {s['name']}: «{s['raw']['calendar'].get('status')}» · 정점 반복 {s['raw']['calendar'].get('peak_consistency') or '없음'}" for s in D["S"]]
         + [f"- 품목 합계: «{D['cat']['calendar'].get('status')}» · 정점 반복 {D['cat']['calendar'].get('peak_consistency') or '없음'}"])])
    print(f"검토 과제 → {f} · 쓰지 않은 검토자에게 넘긴다. 판정은 `build_report.py review … --verdict PASS|REVISE --by <검토자>` 로 기록")
    return 0


cmd_review = gate.cmd_review


def review_state(result, analysis):
    return gate.review_state(pathlib.Path(result).resolve().parent, analysis)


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
        note = (" · ".join(why) if why else "최근 전년비가 이어진다는 가정 하나에 기댄 예측") if ks else "품목 합계 기준 · 가정 하나에 기댄 예측"
        note = " · ".join(x for x in (m.get("note"), note) if x)          # 해석이 옮긴 단서(조회 표본 · 추정)를 근거 강도 옆에
        messages.append({"type": "message", "id": f"M{i}", "head": m["head"], "points": m["points"], "so_what": m["so_what"],
                         "strength": strength[i], "note": note})
    tasks = []
    for i, x in enumerate(an["actions"], 1):
        code = names[x["target"]]["code"] if x["target"] in names else "C"
        tasks.append({"id": x["id"], "title": x["title"] if x["target"] in x["title"] else f"{x['target']} · {x['title']}", "owner": f"{i}순위 · {x.get('owner') or OWNER}", "why": x["why"],
                      "kpi": {"metric": x["metric"], "baseline": x.get("baseline") or f"전년 동기 합 {ref_(code + '_LY')}",
                              "rule": f"{x.get('expand_label') or '확대'}: {x['expand']} · {x.get('stop_label') or '중단'}: {x['stop']}"}})
    first = an["actions"][0]
    draft = gate.draft_note(rv)
    texts = [("lede", an["lede"])] + [(x["id"], x["title"]) for x in an["actions"]] + [(f"M{i}", m["so_what"]) for i, m in enumerate(an["messages"], 1)]
    late = [(w, d) for w, t in texts for d in past_dates(t, D["qm"])]
    if late:
        print(f"✗ 조회 달({D['qm']})보다 앞선 날짜를 권고한다: {late}", file=sys.stderr)
        return 1
    summary = [D["line"]] + ([D["heat"]] if D["heat"] else []) + messages + [
        {"type": "implication", "html": an["implication"]["html"], "unreviewed": an["implication"].get("unreviewed") or []},
        {"type": "tasks", "items": tasks},
        {"type": "risks", "items": [x for x in an.get("risks") or [] if str(x).strip()] + D["risks"]},
        {"type": "next", "steps": [" → ".join(f"{x['id']} {x['title']}" for x in an["actions"])],
         "questions": list(an.get("next_questions") or []) + D["questions"]}]
    col, scr, segs = D["col"], D["scr"], D["segs"]
    th = an["thesis"] if isinstance(an["thesis"], dict) else {"text": an["thesis"]}
    thesis = {k: th[k] for k in ("text", "tag", "points") if th.get(k)}
    first_about = [cands[x]["segment"] for x in (an["messages"][0].get("about") or []) if x in cands]
    focus = list(an.get("focus") or dict.fromkeys(first_about))       # 강조 한 곳 — 자사가 없으니 첫 인사이트의 세그먼트(«주목할 변화»)
    status_rows = [{"k": k, "v": v} for k, v in (M.get("keyword_counts") or {}).items()]
    rv_tbl = gate.review_table(rv)
    report = {
        "meta": {"title": f"{name} 시즌 수요 예측 · 다음 {D['H']}개월", "subtitle": (f"{a.subtitle_note} · " if a.subtitle_note else "") + f"검색량 기준 · 데이터 기준월 {D['ref']}",
                 "skill": "forecast-season-demand", "version": skill_version(), "layout": "consulting",
                 "unit": "품목", "exhibit_level": "세그먼트", "review": rv["verdict"] if rv else "none",
                 **({"slide_title": an["slide_title"]} if an.get("slide_title") else {}), "focus": focus},
        "thesis": thesis,
        "exec_summary": {k: list(an["exec_summary"].get(k) or []) for k in ("situation", "action", "risks")},
        "boundary": f"{D['ref']}까지의 월별 검색량과 과거 3년 계절 패턴으로 {D['span']} 검색량을 예측했습니다. "
                    "집계 단위는 수집한 검색어의 세그먼트별 월 검색 건수입니다. 증감률의 분모는 같은 검색어의 전년 동기 검색량입니다. "
                    "예측 기간의 실제 검색량은 아직 관측되지 않았습니다"
                    + (f"(조회일 기준 {M['horizon_elapsed_at_query']}개월 경과 또는 진행 중)" if M["horizon_elapsed_at_query"] else "") + ". "
                    "이 자료는 판매량과 시장 규모를 보여 주지 않습니다." + draft,
        "lede_html": f"{an['lede']}<br><b>먼저 할 일</b> {first['id']} · {tasks[0]['title']}",
        "support": an["support"],
        "kpis": [{"fact": f, "label": lab} for f, lab in (("C_NEXT", "품목 예측 검색량"), ("C_ABS", "전년 동기 대비 증감"),
                                                         ("C_YOY", "전년 동기 대비 증감률"), ("C_PEAK", "품목 검색 정점 월")) if f in facts],
        "scope": {"collected_at": M["queried_at"], "latest_month": D["ref"], "gl": M.get("gl") or col.get("gl") or "미반영",
                  "selection": f"분석 키워드 {' · '.join(col.get('seeds') or [])}의 연관 검색어 중 검색량 기준 통과분 · 48개월 월별 검색량 · 세그먼트 사전 분류",
                  "missing": f"결측 월 · 이력 부족 검색어 {len(M.get('excluded_missing') or [])}개(합계 제외) · 응답 없는 검색어 {len(M.get('unreturned') or [])}개 [데이터 공백]",
                  "excluded": f"범위 밖 검색어 {col.get('n_excluded', 0)}개 · 검색량 기준 미달 {(scr.get('counts') or {}).get('게이트 미달', 0)}개 · 표기 변형 중복(1회만 집계)",
                  "windows": {"전년비 계산 기간": segs[0]["ratio_window"], "예측 기간": D["span"], "계절 지수 계산 기간": M["profile_window"], "마지막 달 처리": M["last_month_mode"]}},
        "facts": facts,
        "sections": [
            {"kind": "summary", "title": an["headings"]["summary"], "blocks": summary},
            {"kind": "trend", "title": "세그먼트별 예측 표와 전년비", "fold": True, "blocks": [D["table_seg"], D["bar"]]},
            {"kind": "structure", "title": "시즌 일정표 · 증감 쏠림 점검 · 주목 세그먼트 후보", "fold": True,
             "blocks": [D["table_cal"]] + ([D["table_conc"]] if D["table_conc"] else []) + ([D["table_cand"]] if D["cands"] else [])},
            {"kind": "appendix", "title": "계산 규칙 · 검토 기록 · 호출 기록",
             "blocks": [{"type": "table", "caption": "분석 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                         "rows": [
                             {"k": "분석 범위", "v": "분석 키워드의 연관 검색어 중 검색량 기준을 통과한 검색어의 48개월 월별 검색량"},
                             {"k": "분류 기준", "v": "세그먼트 사전의 패턴으로 검색어를 세그먼트에 배정"},
                             {"k": "제외 대상", "v": "범위 밖 검색어 · 결측 월이 있는 검색어 · 표기만 다른 같은 검색의 중복"},
                             {"k": "예측 방식", "v": f"전년 동기 실측 × 최근 {D['W']}개월 전년비", "note": f"마지막 달 {M['last_month_mode']}"},
                             {"k": "전년비", "v": f"최근 {D['W']}개월 합 ÷ 전년 동기 {D['W']}개월 합"},
                             {"k": "비율 적용 하한 (가정)", "v": "전년 합이 하한 미만이면 전년 값을 그대로 사용", "note": f"하한 {ref_('GATE')}"},
                             {"k": "예측 범위", "v": "비율 후보 3개(마지막 달 제외 · 포함 · 12개월)의 최소~최대 · 확률 구간 아님"},
                             {"k": "계절 지수 · 일정 (가정)", "v": "최근 3개 12개월 묶음의 월 지수 평균 · 준비는 상승 2개월 전 · 출시는 1개월 전"},
                             {"k": "후보 판정: 정점 (가정)", "v": "품목 정점과 2개월 이상 차이"},
                             {"k": "후보 판정: 증가 속도 (가정)", "v": "증감률이 품목보다 기준 이상 높음", "note": f"기준 {ref_('TH_FAST')}"},
                             {"k": "후보 판정: 방향 (가정)", "v": "품목과 반대 방향"},
                             {"k": "후보 판정: 기여율 (가정)", "v": "품목 증감의 절반 이상이 해당 세그먼트에서 발생"},
                             {"k": "후보 판정: 비중 (가정)", "v": "품목 안 비중 변화가 기준 이상", "note": f"기준 {ref_('TH_SHARE')}"},
                             {"k": "근거 강도", "v": "잠정 · 비율 미적용 · 과거 점검 오차 큼 · 범위 안 방향 갈림 · 한 검색어 쏠림이면 낮음, 나머지는 중간"},
                             {"k": "사용하지 않은 지표", "v": "응답의 검색량 추세 지표"},
                             {"k": "작성 분담", "v": "숫자 · 그림 · 후보는 스크립트 계산 · 인사이트와 실행 과제 문장은 분석가 해석 · 판정은 독립 검토자"},
                             {"k": "사용 크레딧", "v": "부록의 호출 기록 · 비용 보고서"}]},
                        rv_tbl,
                        {"type": "table", "caption": "검색어 처리 결과", "columns": [{"key": "k", "label": "상태"}, {"key": "v", "label": "검색어 수"}], "rows": status_rows}]}],
        "provenance": {"calls": [call_view({k: c.get(k) for k in ("id", "step", "at", "tool", "params", "purpose", "returned", "cost", "raw", "data_through", "status")}) for c in D["calls"]],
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
    c = sub.add_parser("review-cycle", help="세 번째 REVISE 뒤 사람이 고칠 방향을 승인했을 때 새 검토 회차를 연다")
    c.add_argument("result", help="계산 결과 파일(같은 폴더의 review.json 에 적는다)")
    c.add_argument("--by", required=True, help="승인한 사람"); c.add_argument("--notes", help="승인한 고칠 방향")
    p = common(sub.add_parser("assemble", help="해석 검사 + report.json"), analysis=True)
    p.add_argument("-o", "--out", required=True); p.add_argument("--estimate", type=int, help="호출 전에 제시한 예산(결정식 상한)")
    p.add_argument("--subtitle-note", default="", help="부제 앞에 붙일 표시. 견본은 «합성 픽스처 예시(assets/fixtures) — 실제 시장 값이 아니다»")
    p.add_argument("--require-review", action="store_true", help="쓰지 않은 검토자의 PASS 기록이 없으면 조립하지 않는다")
    a = ap.parse_args()
    return {"brief": cmd_brief, "review-task": cmd_review_task, "review": cmd_review, "review-cycle": gate.cmd_review_cycle, "assemble": cmd_assemble}[a.cmd](a)


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
