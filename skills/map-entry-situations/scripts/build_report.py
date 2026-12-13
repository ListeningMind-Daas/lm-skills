#!/usr/bin/env python3
"""STEP 8 · 저장된 계산 결과(cep_map.json) + 수집 원장(ledger.jsonl) + 해석(analysis.json) → report.json (컨설팅 한 장 · 0크레딧).

  python3 scripts/build_report.py brief       out/cep_map.json --ledger ledger.jsonl
  python3 scripts/build_report.py review-task out/cep_map.json --ledger ledger.jsonl --analysis analysis.json
  python3 scripts/build_report.py review      out/cep_map.json --analysis analysis.json --verdict PASS --by "검토자"
  python3 scripts/build_report.py assemble    out/cep_map.json --ledger ledger.jsonl --analysis analysis.json -o report.json
  python3 scripts/render_report.py report.json -o report.html

누가 무엇을 하나 (한 단계 아래가 주인공이다):
- 이 스크립트: 숫자(사실 목록) · 그림 · 표 · **품목과 다르게 움직이는 구매 상황 후보**까지 만든다. 문장을 지어내지 않는다.
- 해석 단계(에이전트): `brief` 가 낸 입력만 읽고 `analysis.json` 에 답 · 메시지 · 의미 · 할 일을 쓴다. 숫자는 사실 ID 로만.
- 쓰지 않은 검토자: `review-task` 가 낸 과제로 PASS · REVISE 를 판정하고 `review` 로 기록한다(해석 파일 지문에 묶인다).
- `assemble`: 공통 검사(analysis_gate) + 이 스킬의 검사를 통과해야 조립한다. 검토 PASS 가 없으면 한 장에 초안 표시가 찍힌다.

품목(분석 키워드)을 입력했으므로 핵심 그림과 메시지의 주인공은 그 아래 구매 상황이다 — 품목 값은 숫자 칩(맥락)으로만 둔다.
`provenance.calls` 는 원장 그대로다(손으로 적지 않는다). 후보 기준은 [가정]이다.
"""
import argparse, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cep_lib import load_json, utf8_console, window  # noqa: E402
import analysis_gate as gate                         # noqa: E402
from render_report import plain as screen_plain       # noqa: E402  화면 표기(사실 값을 채운 글자) — 문안 길이를 화면 기준으로 잰다

LBL_REAL, LBL_EST, LBL_ASM = "[실제 데이터]", "[추정]", "[가정]"
# 품목과 다르게 움직인다고 보는 기준 [가정] — 후보일 뿐이고, 메시지로 쓸지는 해석 단계가 정한다
FASTER_PP = 10.0      # 상황 증감률 − 품목 대표 검색어 증감률(%p)
SHARE_PP = 2.0        # 순위 상황 안 비중의 변화(%p)
BRAND_PP = 15.0       # 상황의 브랜드 검색 비중 − 구매 상황 전체의 브랜드 검색 비중(%p)
PATH_PP = 30.0        # 상황 경로 중 브랜드 검색이 함께 나온 몫 − 전체 몫(%p)
PATH_MIN = 10         # 경로 수가 이보다 작으면 근거 강도 «낮음»
PARTIAL_MAX = 0.3     # 사전 낱말이 더 긴 낱말의 앞부분에 걸린 비중이 이 이상이면 «낮음»
AXIS = {"계기": "계기", "시점": "때", "장소": "장소", "사람": "대상", "문제": "고민", "목표": "목표"}
OWNER = "브랜드 · 콘텐츠 · 검색 광고 담당"
UPPER, LOWER = "품목", "구매 상황"
KIND_LABEL = {"faster": "품목보다 빠른 증가", "slower": "품목과 다른 감소", "peak": "검색이 많은 달이 품목과 다름",
              "share": "상황 안 비중 변화", "brand": "브랜드 연결 비율이 다름"}
# 호출 기록을 화면에 보일 때 쓰는 말 — 원장 파일의 원문은 그대로 둔다
PARAM_WORDS = {"gl": "국가", "volume_threshold": "검색량 하한", "limit": "받는 수", "keyword": "검색어", "keywords": "검색어"}
PARAM_VALUES = {("time_point", "curr"): "최근 시점", ("data_type", "ads_metrics"): "검색량 요약", ("data_type", "all"): "검색량 요약과 월별 검색량",
                ("sort", "volume_total"): "12개월 검색량 순", ("order", "desc"): "많은 것부터", ("order", "asc"): "적은 것부터"}
PARAM_DROP = {"is_skills", "response_format"}
PURPOSE_WORDS = [(" — ", " · "), ("—", "·"), ("상황 탐침어", "상황 검색어"), ("탐침어", "상황 검색어"), ("파일럿", "사전 소량 조회"), ("r 실측", "경로마다 검색어 수 확인"),
                 ("시드", "분석 키워드"), ("후보 풀", "후보 검색어"), ("본 호출", "본 조회"), ("절단", "끊김"), ("게이트", "기준")]
STEP_WORDS = {"볼륨": "검색량", "시계열": "월별 검색량"}
JARGON = ("CEP", "논브랜드", "결속", "multi_cep", "미점유", "어절", "순위 창", "앵커", "canonical")
# 검색 행동을 판매 · 점유 · 인식으로 쓰는 말 — 본문 문장에서 막는다
NOT_SEARCH = re.compile(r"점유|인지도|연상|선호|고객\s*수|구매자|\}\}\s*명|\d\s*명(?![가-힣])")
CAUSAL = re.compile(r"때문|덕분|영향으로|원인")
UP = re.compile(r"늘[고어었며]|늘 |는다|늡니다|증가|커지|커집|오르|상승")
DOWN = re.compile(r"줄[고어었며]|준다|줍니다|감소|작아|떨어|하락")
# 컨설팅 리포트 문안 길이 · 어휘(references/consulting-voice.md) — 화면 글자(사실 값을 채운 뒤) 기준
LIMIT = {"thesis": 60, "head": 45, "point": 70, "so_what": 80, "exec": 60, "slide_title": 46, "tag": 24, "question": 32, "task": 30}
HEDGE = re.compile(r"지만|으나|이나,|다만|보이|듯|일 수|가능성")
VOICE_BAN = (("열두 달", "12개월"), ("석 달", "3개월"), ("여섯 달", "6개월"), ("그래서", "따라서"), ("늘리기", "확대 조건"),
             ("멈추기", "중단 조건"), ("줄이기", "중단 조건"), ("차감", "사용량 · 누적"), ("—", "· 또는 문장 나누기"))
OURS = re.compile(r"우리(?:\s|는|가|의|를|에)")
TAG = "가설 기반 파일럿 · 사내 지표 검증"


def skill_version():
    t = (pathlib.Path(__file__).resolve().parent.parent / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r'^\s*version:\s*"?([\w.\-]+)"?', t, re.M)
    return m.group(1) if m else "0"


def _batchim(word):
    w = re.sub(r"[»«\"'”’)\]\s]+$", "", str(word))
    if not w:
        return 0
    ch = w[-1]
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28
    if ch.isdigit():
        return {"0": 21, "1": 8, "3": 16, "6": 1, "7": 8, "8": 8}.get(ch, 0)
    return 4 if ch.lower() in "lmn" else 0


def j(word, pair):
    """조사 — 앞말의 받침으로 고른다. j("«여름»", "이가") → «여름»이 · 쌍: 이가 · 은는 · 을를 · 과와."""
    b = _batchim(word)
    return word + (pair[0] if b else pair[1])


def link_label(call):
    """cep_map 의 브랜드 연결 판정을 화면 말로 바꾼다."""
    call = str(call or "")
    if call.startswith("미점유"):
        return "브랜드 검색 거의 없음"
    if call.startswith("판정 보류"):
        return "순위 기준 미만"
    if call.startswith("경쟁 구도만"):
        return "경쟁 브랜드만 함께 검색"
    return {"기준 브랜드 우위": "자사 브랜드가 더 많이 함께 검색", "경쟁 브랜드 우위": "경쟁 브랜드가 더 많이 함께 검색",
            "기타 브랜드 연결": "다른 브랜드가 함께 검색", "브랜드 지정 없음": "자사 · 경쟁 브랜드 지정 없음"}.get(call, "판정 없음")


def screen_call(c):
    """원장 한 줄을 화면용으로 — 파라미터 원문과 작업 말을 업무 말로 바꾼다(비용 · 반환 수 · 원본 파일은 그대로)."""
    parts = []
    for kv in str(c.get("params") or "").split(" · "):
        k, sep, v = kv.partition("=")
        if not sep:
            parts.append(kv)
        elif k in PARAM_DROP:
            continue
        elif (k, v) in PARAM_VALUES:
            parts.append(PARAM_VALUES[(k, v)])
        else:
            parts.append(f"{PARAM_WORDS.get(k, k)} {v}")
    purpose = str(c.get("purpose") or "")
    for a, b in PURPOSE_WORDS:
        purpose = purpose.replace(a, b)
    return {**c, "params": " · ".join(x for x in parts if x), "purpose": purpose, "step": STEP_WORDS.get(c.get("step"), c.get("step"))}


def ref_(fid):
    return "{{" + fid + "}}"


def pct(x):
    return round(float(x) * 100, 1)


def load_calls(path):
    calls = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    if not calls:
        sys.exit("수집 원장이 비었다 — 호출 기록 없는 리포트는 만들지 않는다")
    return calls


def prepare(doc, calls):
    """결과 파일에서 사실 · 후보 · 그림 · 표를 만든다. brief 와 assemble 이 같은 함수를 쓰므로 사실 ID 가 같다."""
    m, ceps = doc["meta"], doc["ceps"]
    first = {}
    for c in calls:   # 사실 출처로 쓸 호출 ID — 도구별 첫(재사용 아닌) 호출
        if c.get("cost", 0) >= 0 and c["tool"] not in first and not c.get("reused_from"):
            first[c["tool"]] = c["id"]
    src_vol = first.get("keyword_info", calls[0]["id"])
    src_all = next((c["id"] for c in calls if c["tool"] == "keyword_info" and "all" in str(c.get("params"))), src_vol)
    src_path = first.get("path_finder", src_vol)
    kw, W = m["keyword"], m["windows"]
    KW = j(f"«{kw}»", "이가")
    focal = m.get("focal_brand") or ""
    facts = {}

    def F(fid, value, unit, label, calc, source, signed=False, small_base=None):
        if value is None or value == "":
            return None
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc,
                      **({"signed": True} if signed else {}), **({"small_base": small_base} if small_base is not None else {})}
        return fid

    name = lambda c: c["cep"].split(":", 1)[1] if ":" in c["cep"] else c["cep"]
    kind_of = lambda c: AXIS.get(c.get("cep_axis") or c["cep"].split(":", 1)[0], "")

    def sums(c):
        """대표 검색어 월 합 — (전년 같은 12개월, 최근 12개월). 빈 달이 있으면 (None, None)."""
        if not W.get("cur12"):
            return None, None
        s = {r["month"]: r["v"] for r in c.get("series") or []}
        cur, prev = window(W["cur12"].split("~")[1], 12), window(W["prev12"].split("~")[1], 12)
        if not s or any(s.get(x) is None for x in cur + prev):
            return None, None
        return sum(s[x] for x in prev), sum(s[x] for x in cur)

    def sums_nb(c):
        """브랜드명이 없는 대표 검색어만의 월 합 — (전년 같은 12개월, 최근 12개월). 없거나 빈 달이 있으면 (None, None)."""
        if not W.get("cur12") or not c.get("series_nonbrand_groups"):
            return None, None
        s = {r["month"]: r["v"] for r in c.get("series_nonbrand") or []}
        cur, prev = window(W["cur12"].split("~")[1], 12), window(W["prev12"].split("~")[1], 12)
        if any(s.get(x) is None for x in cur + prev):
            return None, None
        return sum(s[x] for x in prev), sum(s[x] for x in cur)

    def call_of(y):
        tp = pct(m["gates"]["trend_pct"])
        return "상승" if y >= tp else ("하락" if y <= -tp else "보합")

    def peak_of(c):
        si = c.get("season_index") or {}
        vals = {k: si.get(str(k), si.get(k)) for k in range(1, 13)}
        vals = {k: v for k, v in vals.items() if v is not None}
        return max(vals, key=vals.get) if vals and c.get("peak_months") else None

    peak_set = lambda c: {int(x) for x in str(c.get("peak_months") or "").split("|") if x}
    sit = [c for c in ceps if c["kind"] == "상황"]
    ranked = sorted([c for c in sit if c["priority_rank"] != ""], key=lambda c: c["priority_rank"])
    gated = [c for c in sit if c["gated_out"] == "Y"]
    core = next((c for c in ceps if c["kind"] == "코어"), None)
    shifts = m.get("rank_shifts_incl_last") or []

    # ── 품목(맥락) · 운영 사실
    cb, cc = sums(core) if core else (None, None)
    cy = pct(core["yoy_12m"]) if core and core.get("yoy_12m") not in ("", None) else None
    # 계산 설명에 함께 적는 조건 — 순위 기간 합의 대체값 · 증감률 계산 기준 · 검색이 많은 달의 조건
    win_txt = (f"{W['cur12']} 월 합(빈 달이 있으면 기준월을 넣은 12개월 검색량으로 대신)" if W.get("cur12")
               else "기준월을 넣은 12개월 검색량")
    yoy_txt = (f"월 합 {W.get('cur12')} ÷ {W.get('prev12')} − 1, ×100 · 빈 달이 있는 대표 검색어 제외 · "
               f"전년 합이 {m['gates']['trend_12m']:,}건 미만이면 계산하지 않음")
    peak_txt = (f"계절 지수(달 평균 ÷ 전체 월평균)가 가장 큰 달 · 지수 {m['gates'].get('peak', 1.3)} 이상인 달이 있을 때만 · "
                "최근 36개월 중 24개월 이상, 달마다 2번 이상 관측된 경우만")
    if core:
        F("C_VOL", core["window_volume_lo"], "건", LBL_EST, f"«{kw}» 대표 검색어 묶음 합계(하한) · {win_txt}", src_vol)
        F("C_YOY", cy, "%", LBL_REAL, f"«{kw}» 대표 검색어 {yoy_txt}", src_all, signed=True)
        if cb is not None:
            F("C_ABS", cc - cb, "건", LBL_REAL, f"«{kw}» 대표 검색어 월 합 {W.get('cur12')} − {W.get('prev12')}", src_all, signed=True)
        F("C_PEAK", peak_of(core), "월", LBL_EST, f"«{kw}» 대표 검색어의 {peak_txt}", src_all)
    F("T_SIT", m["situation_volume_lo"], "건", LBL_EST, f"구매 상황 묶음 합계(하한)(12개월 · {KW} 함께 든 검색어)", src_vol)
    F("T_NB", m["situation_nonbrand_lo"], "건", LBL_EST, "그중 브랜드명이 없는 검색어(하한)", src_vol)
    t_bshare = pct(1 - float(m["situation_nonbrand_share_lo"])) if m.get("situation_nonbrand_share_lo") not in ("", None) else None
    F("T_BSHARE", t_bshare, "%", LBL_EST, "구매 상황 검색량 하한 중 브랜드명이 든 검색어의 비율", src_vol)
    if focal and m.get("focal_share_lo") is not None:
        lines = [n for n in (m.get("brand_lines") or {}).get(focal, []) if n]
        how = f"«{focal}»" + (f" 또는 제품 라인 이름({' · '.join(lines)})" if lines else "")
        F("B_FOCAL", m["focal_volume_lo"], "건", LBL_EST, f"{j(how, '이가')} 든 검색어 묶음 합계(하한)(구매 상황 밖 검색 포함 · 기준월 포함 12개월)", src_vol)
        F("B_FOCAL_SHARE", pct(m["focal_share_lo"]), "%", LBL_EST, f"{j(how, '이가')} 든 검색어 묶음 합계(하한) ÷ {KW} 함께 든 검색량 하한", src_vol)
    F("N_RANKED", len(ranked), "개", LBL_EST, "순위 기준을 넘은 구매 상황 수", "계산 결과")
    F("N_GATED", len(gated), "개", LBL_EST, "순위 기준에 못 미쳐 표에만 둔 구매 상황 수", "계산 결과")
    F("UNC", pct(m["unclassified_share_lo"] or 0), "%", LBL_EST, f"어느 상황에도 들지 않은 검색 하한 ÷ {KW} 함께 든 검색량 하한", src_vol)
    F("GATE", m["gates"]["cep_12m"], "건", LBL_ASM, "순위에 넣는 구매 상황의 12개월 검색량 하한 기준", "계산 설정(순위 기준)")
    F("TPCT", pct(m["gates"]["trend_pct"]), "%", LBL_ASM, "전년 대비 «상승 · 하락» 판정 기준(이보다 작으면 보합)", "계산 설정(추세 판정 기준)")
    F("TH_FAST", FASTER_PP, "%p", LBL_ASM, "후보 기준 · 상황 증감률과 품목 대표 검색어 증감률의 차이", "리포트 후보 기준")
    F("TH_SHARE", SHARE_PP, "%p", LBL_ASM, "후보 기준 · 순위 상황 안 비중의 변화", "리포트 후보 기준")
    F("TH_BRAND", BRAND_PP, "%p", LBL_ASM, "후보 기준 · 상황의 브랜드 검색 비중과 구매 상황 전체 비중의 차이", "리포트 후보 기준")
    F("TH_PATHPP", PATH_PP, "%p", LBL_ASM, "후보 기준 · 상황 경로 중 브랜드 검색이 함께 나온 비율과 전체 비율의 차이", "리포트 후보 기준")
    F("TH_PATH", PATH_MIN, "건", LBL_ASM, "경로 수가 이보다 작으면 경로 사실을 비율로 쓰지 않고 근거 강도를 낮춤", "리포트 후보 기준")
    F("TRUNC", len(m["truncated_calls"]), "건", LBL_REAL, "반환 수가 요청 한도와 같은 호출(더 받을 수 있었던 조회)", "호출 기록")
    F("SUSP", m["last_month_suspect"], "개", LBL_EST, "기준월의 전월 대비가 전년 동기보다 크게 나쁜 검색어 수(덜 찬 달 의심)", src_all)
    F("SHIFT", len(shifts), "개", LBL_EST, "기준월을 넣은 12개월 순위가 달라지는 구매 상황 수" + (f" · {' · '.join(shifts[:5])}" if shifts else ""), src_all)
    F("PART", pct(m.get("partial_token_share_lo") or 0), "%", LBL_EST,
      "구매 상황 검색량 하한 중 사전 낱말이 더 긴 낱말의 앞부분에 걸린 비중(잘못 분류됐을 위험 신호)", src_vol)
    F("COST", sum(c["cost"] for c in calls), "크레딧", LBL_REAL, "호출마다 응답에 적힌 비용의 합", "호출 기록")

    # ── 구매 상황(주인공) 사실
    paths = {}
    for b in doc.get("brands") or []:
        p = paths.setdefault(b["cep"], {"n": b.get("cep_paths") or 0, "b": 0, "brand": ""})
        if (b.get("path_cooccur_paths") or 0) > p["b"]:
            p["b"], p["brand"] = b["path_cooccur_paths"], b["brand"]
    base = [(c, *sums(c)) for c in ranked]
    tot_prev = sum(b for _, b, _ in base if b is not None)
    tot_cur = sum(cu for _, b, cu in base if b is not None)
    if tot_prev:
        F("T_YOY", round((tot_cur / tot_prev - 1) * 100, 1), "%", LBL_REAL, "순위 상황 대표 검색어 월 합 전체의 전년 동기 12개월 대비", src_all, signed=True)
    p_n = sum(paths.get(c["cep"], {}).get("n", 0) for c in ranked)
    p_b = sum(paths.get(c["cep"], {}).get("b", 0) for c in ranked)
    F("P_N", p_n, "건", LBL_REAL, "순위 상황의 검색어가 나온 경로 수 합(상황마다 따로 센 합)", src_path)
    F("P_B", p_b, "건", LBL_REAL, "순위 상황마다 가장 많이 함께 나온 브랜드 하나의 경로 수를 더한 값", src_path)
    p_rate = round(p_b / p_n * 100, 1) if p_n else None
    F("P_RATE", p_rate, "%", LBL_EST, "상황마다 가장 많이 함께 나온 브랜드 하나의 경로 수 합 ÷ 순위 상황 경로 수 합, ×100", src_path, small_base=p_n)

    S = []
    for i, (c, b, cu) in enumerate(base, 1):
        k, q = f"S{i}", f"«{name(c)}»"
        F(f"{k}_NB", c["window_nonbrand_lo"], "건", LBL_EST, f"{q} 브랜드명이 없는 검색어 묶음 합계(하한) · {win_txt}", src_vol)
        F(f"{k}_ALL", c["window_volume_lo"], "건", LBL_EST, f"{q} 검색어 묶음 합계(하한)(브랜드명이 든 검색 포함) · {win_txt}", src_vol)
        F(f"{k}_KW", c["keywords"], "개", LBL_REAL, f"{q} 상황으로 분류된 검색어 행 수(검색량을 받지 못한 검색어와 같은 검색의 중복 행 포함 · 표기가 다른 것은 따로 셈)", src_vol)
        F(f"{k}_GRP", c["canonical_groups"], "개", LBL_EST, f"{q} 상황 검색어를 같은 표기끼리 묶은 묶음 수", src_vol)
        sy = pct(c["yoy_12m"]) if c["yoy_12m"] != "" else None
        F(f"{k}_YOY", sy, "%", LBL_REAL, f"{q} 대표 검색어 {yoy_txt}", src_all, signed=True)
        if b is not None and sy is not None:
            F(f"{k}_ABS", cu - b, "건", LBL_REAL, f"{q} 대표 검색어 월 합 {W.get('cur12')} − {W.get('prev12')}", src_all, signed=True)
        nb_b, nb_c = sums_nb(c)
        nby = round((nb_c / nb_b - 1) * 100, 1) if nb_b and nb_b >= m["gates"]["trend_12m"] else None
        if nby is not None:
            part_nb = "" if c.get("series_nonbrand_groups") == c.get("nonbrand_groups") else " · 월별 검색량을 받은 묶음만"
            F(f"{k}_NBYOY", nby, "%", LBL_REAL, f"{q} 브랜드명이 없는 대표 검색어 {yoy_txt}{part_nb}", src_all, signed=True)
            F(f"{k}_NBABS", nb_c - nb_b, "건", LBL_REAL, f"{q} 브랜드명이 없는 대표 검색어 월 합 {W.get('cur12')} − {W.get('prev12')}{part_nb}", src_all, signed=True)
        nb_call = call_of(nby) if nby is not None else ""
        gap = None if sy is None or cy is None else round(sy - cy, 1)
        F(f"{k}_GAP", gap, "%p", LBL_EST, f"{q} 증감률 − 품목 대표 검색어 증감률", src_all, signed=True)
        sh = sh_ly = dsh = None
        if b is not None and tot_prev and tot_cur:
            sh, sh_ly = round(cu / tot_cur * 100, 1), round(b / tot_prev * 100, 1)
            dsh = round(sh - sh_ly, 1)
            F(f"{k}_SHARE_LY", sh_ly, "%", LBL_REAL, f"{q} 대표 검색어 월 합 ÷ 순위 상황 합 · {W.get('prev12')}", src_all)
            F(f"{k}_SHARE", sh, "%", LBL_REAL, f"{q} 대표 검색어 월 합 ÷ 순위 상황 합 · {W.get('cur12')}", src_all)
            F(f"{k}_DSHARE", dsh, "%p", LBL_REAL, f"{q} 순위 상황 안 비중의 변화", src_all, signed=True)
        bsh = pct(c["brand_volume_lo"] / c["volume_12m_lo"]) if c["volume_12m_lo"] else None
        bgap = None if bsh is None or t_bshare is None else round(bsh - t_bshare, 1)
        F(f"{k}_BSHARE", bsh, "%", LBL_EST, f"{q} 브랜드명이 든 검색어 하한 ÷ 상황 검색어 하한(기준월 포함 12개월)", src_vol)
        F(f"{k}_BGAP", bgap, "%p", LBL_EST, f"{q} 브랜드 검색 비중 − 구매 상황 전체의 브랜드 검색 비중", src_vol, signed=True)
        if focal and c.get("focal_share") not in ("", None):
            f_lines = [n for n in (m.get("brand_lines") or {}).get(focal, []) if n]
            f_how = f"«{focal}»" + (f" 또는 제품 라인 이름({' · '.join(f_lines)})" if f_lines else "")
            F(f"{k}_FOCAL", pct(c["focal_share"]), "%", LBL_EST, f"{q} 검색어 중 {j(f_how, '이가')} 든 검색어 하한 ÷ 상황 하한", src_vol)
        tc = c.get("top_competitor") if c.get("top_competitor_share") not in ("", None) and float(c["top_competitor_share"]) > 0 else ""
        if tc:
            F(f"{k}_COMP", pct(c["top_competitor_share"]), "%", LBL_EST, f"{q} 검색어 중 경쟁 브랜드 {j('«' + tc + '»', '이가')} 든 검색어 하한 ÷ 상황 하한", src_vol)
        F(f"{k}_PEAK", peak_of(c), "월", LBL_EST, f"{q} {peak_txt}", src_all)
        pp = paths.get(c["cep"], {"n": 0, "b": 0, "brand": ""})
        F(f"{k}_PATH_N", pp["n"], "건", LBL_REAL, f"{q} 검색어가 나온 경로 수", src_path)
        F(f"{k}_PATH_B", pp["b"], "건", LBL_REAL, f"{q} 경로 중 가장 많이 함께 나온 브랜드 하나" + (f"(«{ {'기타 브랜드': '자사 · 경쟁 밖 브랜드 전체'}.get(pp['brand'], pp['brand'])}»)" if pp["brand"] else "") + "의 검색이 같은 경로에 나온 수", src_path)
        prate = round(pp["b"] / pp["n"] * 100, 1) if pp["n"] else None
        F(f"{k}_PATH_RATE", prate, "%", LBL_EST, f"{q} 가장 많이 함께 나온 브랜드 하나의 경로 수 ÷ 상황 경로 수, ×100", src_path, small_base=pp["n"])
        weak_all = [x for x in ("사전 낱말이 더 긴 단어의 일부로 잡힌 검색어 비중이 큼(오분류 가능성)"
                                if c.get("partial_token_share") not in ("", None) and float(c["partial_token_share"]) >= PARTIAL_MAX else "",
                                "기준월을 넣으면 순위가 달라짐" if c.get("rank_shift_incl_last") else "") if x]
        weak_trend = weak_all + [x for x in ("증감 폭이 추세 판정 기준 미만(판정 보합)" if c["trend_call"] == "보합" else "",
                                             f"브랜드 미포함 검색만 보면 전년 대비 판정이 다름(«{nb_call}»)"
                                             if nb_call and nb_call != str(c["trend_call"]).replace("(잠정)", "") else "",
                                             "빈 달이 있는 검색어를 빼고 계산" if c.get("series_excluded_missing") else "",
                                             "월별 검색량을 받은 검색어가 상황 검색량의 절반 미만(잠정)"
                                             if c.get("series_coverage") not in ("", None) and float(c["series_coverage"]) < 0.5 else "") if x]
        S.append({"code": k, "name": name(c), "raw": c, "kind": kind_of(c), "yoy": sy, "gap": gap, "share": sh, "share_ly": sh_ly, "dshare": dsh,
                  "bshare": bsh, "bgap": bgap, "tc": tc, "nb_call": nb_call, "nby": nby, "path": pp, "prate": prate, "prev": b, "cur": cu,
                  "weak_all": weak_all, "weak_trend": weak_trend})

    # ── 품목과 다르게 움직이는 구매 상황 후보
    cands = []

    def cand(kind, s, text, fids, weak):
        cands.append({"id": f"K{len(cands) + 1}", "kind": kind, "situation": s["name"], "code": s["code"], "text": text,
                      "facts": [f for f in fids if f in facts], "strength": "낮음" if weak else "중간", "why_weak": " · ".join(weak)})

    core_peaks = peak_set(core) if core else set()
    for s in S:
        k, c = s["code"], s["raw"]
        if s["gap"] is not None and s["gap"] >= FASTER_PP and s["yoy"] > 0:
            cand("faster", s, f"전년 동기 12개월 대비 {ref_(k + '_YOY')}({ref_(k + '_ABS')}) · 품목 대표 검색어 {ref_('C_YOY')}보다 {ref_(k + '_GAP')} 높음 · 추세 판정 «{c['trend_call']}»",
                 [f"{k}_YOY", f"{k}_ABS", "C_YOY", f"{k}_GAP"], s["weak_trend"])
        if s["gap"] is not None and s["gap"] <= -FASTER_PP and s["yoy"] < 0:
            cand("slower", s, f"전년 동기 12개월 대비 {ref_(k + '_YOY')}({ref_(k + '_ABS')}) · 품목 대표 검색어 {ref_('C_YOY')}보다 {ref_(k + '_GAP')} 낮음 · 추세 판정 «{c['trend_call']}»",
                 [f"{k}_YOY", f"{k}_ABS", "C_YOY", f"{k}_GAP"], s["weak_trend"])
        ps = peak_set(c)
        if ps and core_peaks and not (ps & core_peaks):
            cand("peak", s, f"검색이 많은 달 {'·'.join(str(x) for x in sorted(ps))}월(가장 큰 달 {ref_(k + '_PEAK')}) · 품목 {'·'.join(str(x) for x in sorted(core_peaks))}월(가장 큰 달 {ref_('C_PEAK')})과 겹치지 않음",
                 [f"{k}_PEAK", "C_PEAK", f"{k}_NB"], s["weak_all"])
        if s["dshare"] is not None and abs(s["dshare"]) >= SHARE_PP:
            cand("share", s, f"순위 상황 안 비중 {ref_(k + '_SHARE_LY')} → {ref_(k + '_SHARE')}({ref_(k + '_DSHARE')})",
                 [f"{k}_SHARE_LY", f"{k}_SHARE", f"{k}_DSHARE"], s["weak_trend"])
        by_vol = s["bgap"] is not None and abs(s["bgap"]) >= BRAND_PP
        by_path = s["prate"] is not None and p_rate is not None and s["path"]["b"] >= 1 and abs(s["prate"] - p_rate) >= PATH_PP
        path_txt = (f"경로 {ref_(k + '_PATH_N')} 중 {ref_(k + '_PATH_B')}에서 브랜드 검색" + (f"(«{s['path']['brand']}»)" if s["path"]["brand"] else "") + "이 함께 나옴"
                    if s["path"]["n"] else "이 상황 검색어가 나온 경로 없음")
        small = [f"경로 표본 {s['path']['n']}건 · 비율로 쓰지 않음"] if s["path"]["n"] < PATH_MIN else []
        if by_vol:
            who = (f" · 경쟁 브랜드 «{s['tc']}» {ref_(k + '_COMP')}" if s["tc"] else "") + (f" · 자사 {ref_(k + '_FOCAL')}" if f"{k}_FOCAL" in facts else "")
            cand("brand", s, f"브랜드 검색 비중 {ref_(k + '_BSHARE')} · 구매 상황 전체 {ref_('T_BSHARE')}와 {ref_(k + '_BGAP')} 차이{who} · {path_txt}",
                 [f"{k}_BSHARE", "T_BSHARE", f"{k}_BGAP", f"{k}_COMP", f"{k}_FOCAL", f"{k}_NB", f"{k}_PATH_N", f"{k}_PATH_B"], s["weak_all"])
        elif by_path:
            cand("brand", s, f"{path_txt} · 검색량으로 본 브랜드 검색 비중은 {ref_(k + '_BSHARE')}로 구매 상황 전체 {ref_('T_BSHARE')}와 차이가 기준보다 작음",
                 [f"{k}_PATH_N", f"{k}_PATH_B", f"{k}_BSHARE", "T_BSHARE", f"{k}_FOCAL", f"{k}_COMP"], s["weak_all"] + (small or ["검색량에서는 차이가 기준 미만 · 경로에서만 관측"]))

    # ── 핵심 그림 ① 순위 상황 전체의 브랜드 미포함 검색량(이름 옆 말 = 전년 대비 판정)
    short = lambda c: {"상승": "상승", "하락": "하락", "보합": "보합"}.get(c["trend_call"], "추세 보류")
    bar = None
    if S:
        bar = {"type": "chart", "chart": "bar",
               "meta": {"title": "구매 상황별 브랜드 미포함 검색량", "takeaway": "막대 하나가 구매 상황 하나 · 이름 옆 말은 전년 대비 판정",
                        "period": m.get("rank_window") or W.get("cur12") or "기간 없음", "unit": "건 · 최근 12개월 합계 하한",
                        "method": "상황마다 브랜드명이 없는 검색어를 같은 검색끼리 묶은 하한을 기준월을 뺀 12개월로 합산 · "
                                  "전년 대비 판정은 대표 검색어 월 합을 전년 동기 12개월과 비교",
                        "source": "intent_finder · path_finder · keyword_info 원본 응답",
                        "limits": "조회 표본 검색어 기준 · 사전에 없는 상황 제외 · 순위 기준(12개월 검색량 하한) 미만 상황 제외 · 검색량은 판매가 아님"},
               "data": {"labels": [f"{s['name']} · {short(s['raw'])}" for s in S], "values": [s["raw"]["window_nonbrand_lo"] for s in S], "value_unit": "건"}}

    # ── 핵심 그림 ② 상황 × 달 계절 지수(맨 아래 줄 = 품목 대표 검색어)
    def month_avg(c):
        by = {}
        for r in c.get("series") or []:
            if r["v"] is not None:
                by.setdefault(int(r["month"][5:7]), []).append(r["v"])
        return [round(sum(by[x]) / len(by[x])) if by.get(x) else None for x in range(1, 13)]

    hrows = [(s["name"], s["raw"]) for s in S if s["raw"].get("season_index")] + ([(f"{kw}(품목 대표 검색어)", core)] if core and core.get("season_index") else [])
    heat = None
    if len(hrows) >= 2:
        first_m = next((r["month"] for _, c in hrows for r in (c.get("series") or [])[:1]), "")
        heat = {"type": "chart", "chart": "heatmap",
                "meta": {"title": "구매 상황마다 검색이 많은 달 · 계절 지수", "takeaway": "줄마다 가장 진한 칸이 그 상황의 검색이 많은 달 · 맨 아래 줄은 품목 대표 검색어",
                         "period": f"{first_m}~{m['window_end']}", "unit": "지수 · 상황별 월평균 1 기준 · 건 · 달 평균",
                         "method": "달력 월 평균 ÷ 전체 월평균 · 빈 달이 있는 검색어 제외",
                         "source": "keyword_info 월별 검색량 응답", "limits": "지수는 상황 안에서의 높낮이 · 상황끼리의 크기는 작은 숫자(달 평균 건수)로 비교 · 월별 검색량이 있는 대표 검색어만"},
                "data": {"rows": [n for n, _ in hrows], "cols": [f"{x}월" for x in range(1, 13)],
                         "values": [[(c["season_index"].get(str(x), c["season_index"].get(x))) for x in range(1, 13)] for _, c in hrows],
                         "raw": [month_avg(c) for _, c in hrows]}}

    # ── 받침 표 · 차트
    trows, nby_of = [], {s["raw"]["cep"]: s["nby"] for s in S}
    for c in sit:
        b, cu = sums(c)
        row = {"q": name(c), "k": kind_of(c), "b": b, "c": cu, "d": (cu - b) if b is not None else None,
               "p": pct(c["yoy_12m"]) if c["yoy_12m"] != "" else None, "s": c["trend_call"],
               "nbp": "계산 불가" if nby_of.get(c["cep"]) is None else f"{nby_of[c['cep']]:+.1f}%"}
        if c["gated_out"] == "Y":
            row["note"] = "순위 기준 미만 · 순위 문장에 쓰지 않음" + (" · 전년 합이 판정 기준 미만이라 증감률 미산출" if (b is not None and row["p"] is None) else "")
        elif b is None:
            row["note"] = "월별 검색량 없음 또는 빈 달 · 비교 제외"
        elif row["p"] is None:
            row["note"] = "전년 합이 판정 기준 미만 · 증감률 미산출"
        trows.append(row)
    table_trend = {"type": "table", "caption": "구매 상황별 전년 동기 대비 최근 12개월 검색량",
                   "columns": [{"key": "q", "label": "구매 상황"}, {"key": "k", "label": "종류"},
                               {"key": "b", "label": "전년 동기 12개월", "role": "base"}, {"key": "c", "label": "최근 12개월", "role": "compare"},
                               {"key": "d", "label": "절대 증감", "role": "abs_change"}, {"key": "p", "label": "증감률(%)", "role": "pct_change"},
                               {"key": "s", "label": "판정"}, {"key": "nbp", "label": "브랜드 미포함 검색 증감률"}],
                   "rows": trows,
                   "meta": {"title": "구매 상황별 전년 동기 대비 최근 12개월 검색량", "takeaway": "증감률과 절대 증감을 함께 표기",
                            "period": f"{W.get('prev12')} vs {W.get('cur12')}", "unit": "건 · %",
                            "method": "상황마다 비교 기간에 빈 달이 없는 대표 검색어의 월 합 · 기준월 제외",
                            "source": "keyword_info 월별 검색량 응답", "limits": "월별 검색량이 있는 대표 검색어만 합산 · 응답의 추세 지표 미사용 · 증감률과 판정은 브랜드명이 든 검색까지 합친 값이고 브랜드 미포함 검색만의 증감률은 옆 열"}}
    srows = [{"r": c["priority_rank"] or "순위 밖", "q": name(c), "k": kind_of(c), "nb": c["window_nonbrand_lo"], "nbh": c["window_nonbrand_hi"],
              "ri": c["priority_rank_incl_last"] or "순위 밖", "bv": c["brand_volume_lo"], "so": c["situation_only_volume_lo"], "pp": c["path_pre_paths"],
              "pk": c["peak_months"].replace("|", "·") or "뚜렷한 달 없음",
              "rh": c["priority_rank_hi"] or "순위 밖", "bl": link_label(c["brand_link_call"])} for c in sit]
    table_map = {"type": "table", "caption": "구매 상황 지도",
                 "columns": [{"key": "r", "label": "순위(하한 기준)"}, {"key": "q", "label": "구매 상황"}, {"key": "k", "label": "종류"},
                             {"key": "nb", "label": "브랜드 미포함 검색 하한", "num": True}, {"key": "nbh", "label": "브랜드 미포함 검색 상한", "num": True},
                             {"key": "rh", "label": "상한 기준 순위(참고)"}, {"key": "ri", "label": "기준월 포함 순위"}, {"key": "bv", "label": "브랜드 검색", "num": True},
                             {"key": "so", "label": f"«{kw}» 미포함 상황 검색", "num": True}, {"key": "pp", "label": "분석 키워드 직전 경로 수", "num": True},
                             {"key": "pk", "label": "검색이 많은 달"}, {"key": "bl", "label": "브랜드 연결"}],
                 "rows": srows,
                 "meta": {"title": "구매 상황 지도", "takeaway": "순위는 하한 기준 · 상한으로 매긴 순위가 다르면 검색어를 묶는 방식에 따라 순서가 달라지는 상황",
                          "period": m.get("rank_window") or W.get("cur12") or "기간 없음", "unit": "건 · 12개월 합계",
                          "method": "브랜드 미포함 검색량 순 정렬 · 상황 사전 규칙 분류 · 같은 검색끼리 묶어 하한은 묶음 안 최댓값, 상한은 묶음 안 합 · 본문의 순위와 문장은 하한 기준",
                          "source": "intent_finder · path_finder · keyword_info 원본 응답",
                          "limits": "사전에 없는 상황은 미분류 · 상황만 열은 다른 모집단이라 합산하지 않음"}}
    pts = [{"label": s["name"], "x": s["yoy"], "y": s["bshare"], "size": s["raw"]["window_nonbrand_lo"]} for s in S if s["yoy"] is not None and s["bshare"] is not None]
    scatter = None
    if pts:
        scatter = {"type": "chart", "chart": "scatter",
                   "meta": {"title": "상황별 증감 · 브랜드 비중", "takeaway": "오른쪽 아래일수록 전년보다 많고 브랜드 검색이 적은 상황",
                            "period": f"{W.get('prev12')} vs {W.get('cur12')}", "unit": "% · 건",
                            "method": "x = 전년 동기 12개월 대비 증감률, y = 브랜드 검색어 하한 ÷ 상황 하한, 면적 = 브랜드 미포함 검색 하한",
                            "source": "keyword_info 원본 응답", "limits": "순위 상황만 · 브랜드 사전에 없는 브랜드가 있으면 y 가 낮게 나옴"},
                   "data": {"x_label": "전년 동기 대비 증감률(%)", "y_label": "브랜드 검색 비중(%)", "size_label": "브랜드 미포함 검색량(건)", "points": pts}}
    byname = {c["cep"]: name(c) for c in ceps}
    br = [{**b, "cep": byname.get(b["cep"], b["cep"]), "brand": {"기타 브랜드": "자사 · 경쟁 밖의 브랜드"}.get(b["brand"], b["brand"]),
           "role": {"기준": "자사", "경쟁": "경쟁", "기타": "기타"}.get(b["role"], b["role"])}
          for b in doc.get("brands") or [] if b["cooccur_volume_lo"] or b["path_cooccur_paths"]]
    table_brand = None
    if br:
        table_brand = {"type": "table", "caption": "브랜드 × 구매 상황",
                       "columns": [{"key": "cep", "label": "구매 상황"}, {"key": "brand", "label": "브랜드"}, {"key": "role", "label": "역할"},
                                   {"key": "cooccur_volume_lo", "label": "함께 검색된 검색량", "num": True},
                                   {"key": "path_cooccur_paths", "label": "같은 경로에 나온 수", "num": True},
                                   {"key": "cep_paths", "label": "상황 경로 수", "num": True}],
                       "rows": br,
                       "meta": {"title": "브랜드 × 구매 상황", "takeaway": "자사 · 경쟁 브랜드가 그 상황 검색에 함께 나오는 정도",
                                "period": W.get("cur12") or "기간 없음", "unit": "건 · 경로 수",
                                "method": "상황 검색어에 브랜드명이 든 묶음의 합계(하한) · 같은 경로에 브랜드 검색어가 있는 경로 수",
                                "source": "keyword_info · path_finder 원본 응답", "limits": "함께 검색됨은 브랜드를 떠올림이 아님 · 경로는 한 번의 검색 흐름에서 이웃한 검색"}}
    table_cand = {"type": "table", "caption": "주목 구매 상황 후보",
                  "meta": {"title": "주목 구매 상황 후보", "takeaway": "품목과 다르게 움직이는 구매 상황 · 근거 강도 함께 표기",
                           "period": f"{W.get('prev12')} vs {W.get('cur12')}", "unit": "후보 · 근거 강도",
                           "method": "품목과 다르게 움직이는 구매 상황을 후보 기준 [가정]으로 계산해 선정 · 기준은 부록 분석 기준 표",
                           "source": "intent_finder · path_finder · keyword_info 원본 응답", "limits": "순위 기준 미만 상황 제외 · 후보는 메시지 선택의 근거일 뿐 판정이 아님"},
                  "columns": [{"key": "id", "label": "번호"}, {"key": "sit", "label": "구매 상황"}, {"key": "kind", "label": "무엇이 다른가"},
                              {"key": "st", "label": "근거 강도"}],
                  "rows": [{"id": k["id"], "sit": k["situation"], "kind": KIND_LABEL[k["kind"]], "st": k["strength"], "note": k["why_weak"] or None} for k in cands]}
    unc_rows = [{"q": r["keyword"], "v": r["volume_lo"]} for r in doc.get("unclassified_top") or []]
    table_unc = None
    if unc_rows:
        table_unc = {"type": "table", "caption": "미분류 상위 검색어 · 사전 보강 후보",
                     "columns": [{"key": "q", "label": "검색어"}, {"key": "v", "label": "12개월 하한", "num": True}], "rows": unc_rows,
                     "meta": {"title": "미분류 상위 검색어", "takeaway": "구매 상황이면 사전에 추가 후 재집계 · 추가 비용 없음",
                              "period": W.get("cur12") or "기간 없음", "unit": "건", "method": "미분류 묶음 하한 상위",
                              "source": "keyword_info 원본 응답", "limits": "구매 탐색어는 미분류가 아니라 상황 아님으로 분류"}}

    # ── 리스크 · 후속 검증(스크립트가 붙이는 공통분 — 해석이 더할 수 있다)
    # risks = 본문 문장(합쇼체) · ex_risks = 경영진 요약의 «핵심 리스크»(개조식 명사구 · 같은 한계를 짧게)
    risks = ["검색량은 관심 신호이며 판매량이 아닙니다. 브랜드가 함께 검색된 것은 그 상황에서 그 브랜드를 떠올린다는 뜻이 아닙니다.",
             "브랜드 사전에 없는 브랜드가 있으면 브랜드 검색 비중이 실제보다 낮게 나옵니다."]
    ex_risks = ["검색량 기준 관심 신호 · 판매 · 전환 미반영"]
    if m["truncated_calls"]:
        risks.append(f"연관 검색어 조회 {ref_('TRUNC')}이 조회 한도에 도달했습니다. 조회 표본 기준의 지도이며 표본 밖 구매 상황은 미확인입니다.")
        ex_risks.append(f"연관 검색어 조회 {ref_('TRUNC')} 한도 도달 · 표본 밖 구매 상황 미확인")
    risks.append(f"어느 구매 상황에도 들지 않은 검색이 {kw} 검색량의 {ref_('UNC')}입니다. 사전에 없는 상황은 지도에 반영되지 않았습니다.")
    ex_risks.append(f"미분류 검색 {ref_('UNC')} · 사전 밖 구매 상황 미반영")
    if unc_rows and S:
        low = min(S, key=lambda s: s["raw"]["window_nonbrand_lo"])
        F("UNC_TOP", unc_rows[0]["v"], "건", LBL_EST, f"어느 상황에도 들지 않은 검색어 묶음 가운데 가장 큰 «{unc_rows[0]['q']}»의 12개월 하한", src_vol)
        if unc_rows[0]["v"] > low["raw"]["window_nonbrand_lo"]:
            risks.append(f"미분류 검색어 {j('«' + unc_rows[0]['q'] + '»', '은는')} {ref_('UNC_TOP')}으로 순위 상황 가운데 가장 작은 {low['name']}의 브랜드 미포함 검색 {ref_(low['code'] + '_NB')}보다 큽니다. 이 검색어가 구매 상황이면 지도 순서가 달라집니다.")
    if m["last_month_suspect"] or shifts:
        risks.append(f"기준월 {m['data_ref_month']}에는 미확정으로 보이는 검색어가 {ref_('SUSP')} 있어 순위와 추세를 기준월을 제외한 12개월로 계산했습니다."
                     + (f" 기준월을 넣으면 순서가 달라지는 상황은 {ref_('SHIFT')}입니다." if shifts else ""))
        ex_risks.append(f"기준월 미확정 검색어 {ref_('SUSP')} · 기준월 제외 12개월로 순위 산정")
    if m.get("partial_token_share_lo"):
        risks.append(f"구매 상황 검색량의 {ref_('PART')}는 사전 낱말이 더 긴 단어의 일부로 잡힌 검색이라 오분류됐을 수 있습니다.")
    if S and max(s["path"]["n"] for s in S) < PATH_MIN:
        risks.append(f"상황마다 경로 수가 {ref_('TH_PATH')}에 못 미칩니다. 경로 사실은 비율이 아니라 건수로만 읽습니다.")
    risks.append("상황 이름과 분류는 사전 규칙에 따른 것입니다 [추정]. 다음 성수기는 아직 관측되지 않았습니다.")
    ex_risks.append("상황 분류는 사전 규칙 기준 [추정] · 사전 구성에 따른 민감도")
    # 후속 검증 — 질문은 무엇을 판단하는지, 데이터를 받는 방식은 how(검증 방법)에. %A1% 은 조립 때 첫 실행 과제 번호로 바뀐다
    questions = []
    if m["truncated_calls"]:
        questions.append({"q": "한도를 늘려도 **상위 구매 상황 순위가 유지**됩니까?",
                          "how": "한도에 도달한 연관 검색어 조회만 한도를 늘려 재조회하고 기존 응답과 합쳐 재집계합니다(비용 확인 · 승인 후)",
                          "cost": "연관 검색어 조회 1회 · 반환 검색어 수에 비례",
                          "branches": [{"if": "새 구매 상황이 순위 하위 상황보다 작음", "then": "실행 과제 순서 유지"},
                                       {"if": "새 구매 상황이 순위 안에 진입", "then": "해당 상황을 넣어 실행 과제 순서 재설정"}]})
    if unc_rows:
        questions.append({"q": "**미분류 상위 검색어**는 구매 상황입니까?",
                          "how": "부록의 미분류 검색어 표에서 구매 상황인 검색어를 사전에 넣고 저장된 응답으로 재집계합니다",
                          "cost": "비용 없음 · 추가 조회 없음",
                          "branches": [{"if": "구매 상황 아님(구매 탐색 · 사용법)", "then": "실행 과제 순서 유지"},
                                       {"if": "구매 상황임", "then": "재집계 순위로 %A1% 대상 재설정"}]})
    if m["last_month_suspect"] or shifts:
        questions.append({"q": "기준월이 확정돼도 **상위 순위가 유지**됩니까?",
                          "how": "대표 검색어의 월별 검색량을 재조회해 기준월 값 변화를 보고 순위를 재집계합니다",
                          "cost": "대표 검색어 수만큼 월별 검색량 조회",
                          "branches": [{"if": "순위 유지", "then": "실행 과제 순서 유지"},
                                       {"if": "1위 상황 변경", "then": "%A1% 대상을 새 1위 상황으로 교체"}]})
    return {"m": m, "kw": kw, "focal": focal, "W": W, "S": S, "sit": sit, "ranked": ranked, "gated": gated, "core": core, "cands": cands, "facts": facts,
            "bar": bar, "heat": heat, "table_trend": table_trend, "table_map": table_map, "scatter": scatter, "table_brand": table_brand,
            "table_cand": table_cand, "table_unc": table_unc, "risks": risks, "ex_risks": ex_risks[:3], "questions": questions[:3], "calls": calls, "shifts": shifts,
            "name": name, "kpi_ids": tuple(f for f in ("C_VOL", "C_YOY", "T_NB", "T_BSHARE") if f in facts)}


def load_all(a):
    return prepare(load_json(a.result), load_calls(a.ledger))


def cand_lines(D):
    return [f"- **{k['id']}** {k['situation']} · {KIND_LABEL[k['kind']]}: {k['text']} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "")
            for k in D["cands"]]


def situation_lines(D):
    f = D["facts"]
    v = lambda k: "—" if k not in f else f"{'+' if f[k].get('signed') and f[k]['value'] > 0 else ''}{f[k]['value']:,}{f[k]['unit']}"
    L = ["| 코드 | 구매 상황 | 종류 | 조회 표본 검색어(묶음) | 브랜드 미포함 검색 | 상황 전체 전년 대비(절대) | 브랜드 미포함 검색만 전년 대비(절대) | 품목과의 차이 | 판정(상황 전체) | 비중(전년→최근) | 브랜드 검색 비중 | 자사 · 경쟁 | 검색이 많은 달 | 경로(브랜드 함께) |", "|" + "---|" * 14]
    for s in D["S"]:
        k, c = s["code"], s["raw"]
        who = " · ".join(x for x in (f"자사 {v(k + '_FOCAL')}" if f"{k}_FOCAL" in f else "", f"{s['tc']} {v(k + '_COMP')}" if s["tc"] else "") if x) or "—"
        nbt = f"{v(k + '_NBYOY')}({v(k + '_NBABS')}) «{s['nb_call']}»" if f"{k}_NBYOY" in f else "계산 불가"
        L.append(f"| {k} | {s['name']} | {s['kind']} | {v(k + '_KW')}({v(k + '_GRP')}) | {v(k + '_NB')} | {v(k + '_YOY')}({v(k + '_ABS')}) | {nbt} | {v(k + '_GAP')} | {c['trend_call']} | "
                 f"{v(k + '_SHARE_LY')}→{v(k + '_SHARE')} | {v(k + '_BSHARE')} | {who} | {c['peak_months'].replace('|', '·') or '뚜렷한 달 없음'} | "
                 f"{s['path']['n']}건 중 {s['path']['b']}건 |")
    return L


# ───────────────────────── brief
def cmd_brief(a):
    D = load_all(a)
    out = pathlib.Path(a.result).resolve().parent
    m, kw, f = D["m"], D["kw"], D["facts"]
    core = D["core"]
    L = [f"# 해석 입력 — {kw} 구매 상황 지도 · 기준월 {m['data_ref_month']} · 조회일 {m['queried_at']} · 순위 기간 {m.get('rank_window')}", "",
         "아래 데이터만 근거로 `analysis.json` 을 쓴다(모양은 `analysis.template.json`). 결정 질문은 «어느 구매 상황에 먼저 메시지를 걸까»다.",
         f"- **{UPPER}을 물었으니 주인공은 {LOWER}이다.** 품목 값은 숫자 칩으로 따로 나가니, 메시지는 «품목과 다르게 움직이는 구매 상황» 후보(K 번호)에서 고른다. 후보가 둘 이상이면 메시지 둘 이상이 후보를 가리켜야 한다.",
         "- 숫자는 사실 ID(`{{S1_NB}}`)로만 쓴다. 사실 ID 는 단위와 부호까지 붙어 나온다(`{{S1_YOY}}` → «+27.8%») — 뒤에 단위를 다시 쓰지 않는다.",
         "- 증감률은 절대 증감과 함께 쓴다. 방향어(늘고 있다 · 줄고 있다)는 값의 부호와 맞춘다. 판정이 «보합»인 상황을 늘거나 준다고 단정하지 않는다.",
         "- **주어와 사실의 범위를 맞춘다.** `S1_YOY` · `S1_ABS` · 비중(`S1_SHARE`)은 브랜드명이 든 검색까지 합친 상황 전체 값이고, 브랜드 미포함 검색만의 값은 `S1_NB` · `S1_NBYOY` · `S1_NBABS` 다. "
         "상황 값이 검색어 몇 개에서 나왔는지는 `S1_KW`(검색어 수) · `S1_GRP`(묶음 수)로 적는다.",
         "- 부호가 붙어 나오는 값 뒤에 같은 방향의 말(늘고 · 줄고 · 증가 · 감소)을 겹쳐 쓰지 않는다 — «전년 대비 {{S1_YOY}}({{S1_ABS}})입니다»처럼 쓴다.",
         "- 순위 말(«가장 큰»)은 값으로 확인한다. 순위 기준 미만 상황은 답 · 헤드라인의 주어로 쓰지 않는다.",
         f"- 경로 사실은 표본이 {PATH_MIN}건 미만이면 «N건 중 M건»(`{{{{S1_PATH_N}}}} 중 {{{{S1_PATH_B}}}}`)으로만 쓴다. 비율 사실(`…_PATH_RATE` · `P_RATE`)은 분모가 작으면 조립이 거부된다.",
         "- 메시지의 `so_what` 은 전략적 함의(따라서 무엇을 뜻하나)를 실행 과제와 이어 한 문장으로 쓰고 (해석) 또는 (가설)로 끝낸다. 근거 강도가 낮은 후보에만 기댄 메시지는 (가설)이다.",
         f"- **컨설팅 리포트 문안(references/consulting-voice.md · 길이는 사실 값을 채운 화면 글자).** `thesis.text` 는 결론 한 문장 {LIMIT['thesis']}자까지(무엇을 · 어디에 · 단서 · 두 번째 권고 없이 · 단서는 `tag`) · "
         f"메시지 `head` {LIMIT['head']}자까지(결론 · 숫자 하나까지 · 단서 없이) · `points` 셋까지 한 줄 {LIMIT['point']}자까지 · `so_what` {LIMIT['so_what']}자까지.",
         f"- `exec_summary.situation` 은 1~3줄 개조식 명사형(«…입니다.» 아님 · 줄마다 {LIMIT['exec']}자까지): 대상 + 수치(사실 ID) + 판정 명사. 우선 실행 과제와 핵심 리스크는 스크립트가 실행 과제 · 리스크에서 옮긴다.",
         "- 어휘: 12개월 · 3개월(열두 달 · 석 달 아님) · 파일럿 · 확대 조건 · 중단 조건 · 따라서 · 재집계 · 조회 표본. «우리» 대신 자사 · 사내. 성 · 연령은 «고객층»이다.",
         "- **검색은 판매 · 인식이 아니다.** 함께 검색됨을 «그 상황에서 그 브랜드를 떠올린다 · 좋아한다 · 차지했다»로 쓰지 않는다. 원인을 말하지 않는다. 검색량 단위는 «건»이다.",
         "- **확인은 실행 과제가 아니다.** «확인 · 점검 · 재측정»은 `next_questions` 로 쓴다 — `q` 는 무엇을 판단하는지, 데이터를 받는 방식은 `how`, 갈래(`branches`)는 어느 실행 과제가 어떻게 바뀌는지. `q` 는 관련 질문 칩처럼 «?»로 끝나는 질문 하나(32자까지)이고 판단할 핵심어를 `**굵게**` 쓴다. 날짜 · 실행 시기를 쓰지 않는다 — 실행 과제는 순서로만.",
         f"- 본문 문장(답 · support · 헤드라인 · points · so_what · 의미)은 합쇼체(~습니다), 실행 과제 칸(title · why · metric · expand · stop)은 명사형 · 과제 이름은 «대상 + 조치 + 파일럿»(30자까지 · 후속 단계 카드에 그대로 나간다). 줄표와 꾸미는 말을 쓰지 않는다. 해석 글자 수 합은 {gate.TEXT_BUDGET}자까지다.", "",
         "## 품목(맥락 — 숫자 칩으로 나간다)"]
    if core:
        L.append(f"- «{kw}» 대표 검색어: 검색량 C_VOL {core['window_volume_lo']:,} · 전년 대비 C_YOY {f.get('C_YOY', {}).get('value', '—')}% · 추세 판정 «{core['trend_call']}» · "
                 f"검색이 많은 달 {str(core.get('peak_months') or '').replace('|', '·') or '—'}월(가장 큰 달 C_PEAK)")
    L += [f"- 구매 상황 검색 합 T_SIT {m['situation_volume_lo']:,} · 그중 브랜드 미포함 검색 T_NB {m['situation_nonbrand_lo']:,} · 브랜드 검색 비중 T_BSHARE {f.get('T_BSHARE', {}).get('value', '—')}%"
          + (f" · 순위 상황 합의 전년 대비 T_YOY {f['T_YOY']['value']:+}%" if "T_YOY" in f else ""),
          f"- 순위 상황 N_RANKED {len(D['ranked'])}개 · 순위 기준(GATE {m['gates']['cep_12m']:,}건) 미만 N_GATED {len(D['gated'])}개"
          + (f"({', '.join(D['name'](c) for c in D['gated'])} — 주어로 쓰지 않는다)" if D["gated"] else ""),
          f"- 자사 브랜드: {D['focal'] or '지정 없음'} · 경쟁 브랜드: {', '.join(m.get('competitors') or []) or '지정 없음'}"
          + (f" · 자사 이름(제품 라인 이름 포함)이 든 검색 B_FOCAL {f['B_FOCAL']['value']:,}건 · 품목 검색 중 B_FOCAL_SHARE {f['B_FOCAL_SHARE']['value']}%(구매 상황 밖 검색 포함)" if "B_FOCAL" in f else ""),
          "", f"## {LOWER}(주인공 · 브랜드 미포함 검색량 순)"] + situation_lines(D)
    L += ["", "상황마다 쓸 수 있는 사실 ID: `S1_NB` · `S1_ALL` · `S1_KW` · `S1_GRP` · `S1_YOY` · `S1_ABS` · `S1_NBYOY` · `S1_NBABS` · `S1_GAP` · `S1_SHARE_LY` · `S1_SHARE` · `S1_DSHARE` · `S1_BSHARE` · `S1_BGAP` · "
          "`S1_FOCAL` · `S1_COMP` · `S1_PEAK` · `S1_PATH_N` · `S1_PATH_B` (있는 것만 — `facts.json`)",
          "", f"## 품목과 다르게 움직이는 구매 상황 후보 [가정: 증감률 차이 {FASTER_PP:g}%p 이상 · 검색이 많은 달이 겹치지 않음 · 상황 안 비중 {SHARE_PP:g}%p 이상 변화 · "
          f"브랜드 검색 비중 차이 {BRAND_PP:g}%p 이상 또는 경로의 브랜드 동반 비율 차이 {PATH_PP:g}%p 이상(경로 {PATH_MIN}건 미만이면 낮음)]"]
    L += cand_lines(D) or ["- 후보 없음 — 구매 상황이 품목과 같이 움직인다. 메시지는 품목 기준으로 쓰고 그 사실을 적는다."]
    L += ["", "## 스크립트가 붙이는 위험(되풀이하지 않는다)"] + [f"- {x}" for x in D["risks"]]
    (out / "brief.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "candidates.json").write_text(json.dumps(D["cands"], ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = {"thesis": {"text": "전략적 핵심 판단 한 문장 — 무엇을 · 어디에(합쇼체 · 60자까지 · 단서 없이)", "tag": "가설 기반 파일럿 · 사내 지표 검증",
                      "points": ["(선택) 근거 수치 한 줄 — {{S1_YOY}} 처럼 · 셋까지"]},
           "exec_summary": {"situation": ["대상 + 수치({{S1_NB}}) + 판정 명사 — 개조식 · 셋까지"]},
           "slide_title": "(선택) PPT 한 장 제목 한 줄(46자까지)",
           "lede": "결론 한 문장 — 어느 구매 상황에 먼저 메시지를 걸고 어느 상황을 다르게 다뤄야 하나(합쇼체 · 날짜 없이)",
           "headings": {"summary": "핵심 그림이 말하는 결론 한 줄(답 문장과 다르게 · 줄표 없이 · 합쇼체)"},
           "support": ["답을 받치는 사실 2~3줄 — 숫자 칩(" + " · ".join(D["kpi_ids"]) + ")과 겹치지 않게 구매 상황 사실로"],
           "messages": [{"about": ["K1"], "head": "결론 한 줄(합쇼체 · 45자까지)", "points": ["사실 2~3줄 — {{S1_YOY}}({{S1_ABS}}) 처럼 · 70자까지"], "so_what": "전략적 함의 한 문장 · 실행 과제와 이어지게 (해석)"},
                        {"about": ["total"], "head": "(후보가 없을 때만) 품목 기준 메시지", "points": ["…", "…"], "so_what": "… (가설)"}],
           "implication": {"html": "먼저 검토할 방향을 한 문장으로 쓰고 «…을 권합니다»로 끝낸다", "unreviewed": ["실제 판매 · 전환", "제작 · 광고 비용", "광고 표현 심의"]},
           "actions": [{"id": "A1", "title": "실행 과제 한 줄 — 대상 + 조치 + 파일럿(명사형 · 날짜 없이)", "target": "구매 상황 이름 또는 품목", "why": "근거 한 줄(명사형)",
                        "metric": "측정 지표 (KPI)", "expand": "확대 조건 (Scale)", "stop": "중단 조건 (Stop)"}],
           "risks": ["(선택) 이 분석만의 리스크 — 공통 리스크는 스크립트가 붙인다"],
           "next_questions": [{"q": "(선택) 관련 질문 칩 — 32자까지 · **핵심어** 굵게 · «?»로 끝냄", "how": "검증 방법", "cost": "추가 비용",
                               "branches": [{"if": "결과 1", "then": "바뀌는 실행 과제"}, {"if": "결과 2", "then": "바뀌는 실행 과제"}],
                               "skill": "(선택) 후속 검증을 맡는 연계 스킬", "pass": [{"label": "인계 항목", "value": "값"}]}]}
    (out / "analysis.template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"해석 입력 → {out / 'brief.md'} · 사실 {len(f)}개 · 다르게 움직이는 구매 상황 후보 {len(D['cands'])}개 → candidates.json · 작성 틀 → analysis.template.json")
    return 0


# ───────────────────────── 해석 검사 (공통 + 이 스킬 고유)
def check_analysis(an, D):
    names = {s["name"]: s for s in D["S"]}
    facts = D["facts"]
    errs, strength = gate.check_common(
        an, facts=facts, cands=D["cands"], targets=set(names) | {UPPER}, upper=UPPER, lower=LOWER,
        kpi_ids=D["kpi_ids"], total_quality_ok=not D["m"]["truncated_calls"], jargon=JARGON)
    if not all(an.get(k) for k in gate.ANALYSIS_KEYS):
        return errs, strength
    need = lambda ok, msg: errs.append(msg) if not ok else None
    P = gate.plain
    msgs, acts = an.get("messages") or [], an.get("actions") or []
    heads = [("lede", P(an["lede"])), ("headings.summary", P((an.get("headings") or {}).get("summary")))] \
        + [(f"messages[{i}].head", P(x.get("head"))) for i, x in enumerate(msgs, 1)]
    sentences = heads + [(f"support[{i}]", P(x)) for i, x in enumerate(an.get("support") or [], 1)] \
        + [(f"messages[{i}].points[{n}]", P(p)) for i, x in enumerate(msgs, 1) for n, p in enumerate(x.get("points") or [], 1)] \
        + [(f"messages[{i}].so_what", P(x.get("so_what"))) for i, x in enumerate(msgs, 1)] + [("implication", P((an.get("implication") or {}).get("html")))]
    body = sentences + [(f"{x.get('id')}.{k}", P(x.get(k))) for x in acts for k in ("title", "why")]
    # ① 방향어와 값의 부호 — 한 문장이 가리키는 증감 사실이 모두 같은 부호인데 반대 방향어만 있으면 막는다
    for w, t in sentences:
        vals = [facts[r]["value"] for r in gate.refs_in(t) if r in facts and facts[r].get("signed") and re.search(r"_(?:YOY|ABS|DSHARE)$", r)]
        if not vals:
            continue
        up, down = bool(UP.search(t)), bool(DOWN.search(t))
        need(not (all(v < 0 for v in vals) and up and not down), f"{w}: 가리킨 증감 값이 모두 음수인데 늘어난다고 썼다 — 방향어를 값의 부호에 맞춘다")
        need(not (all(v > 0 for v in vals) and down and not up), f"{w}: 가리킨 증감 값이 모두 양수인데 줄어든다고 썼다 — 방향어를 값의 부호에 맞춘다")
        need(not (all(v == 0 for v in vals) and (up or down)), f"{w}: 가리킨 증감 값이 0인데 늘거나 준다고 썼다")
    # ② 검색 행동을 판매 · 인식으로 쓰지 않는다 · 인과를 말하지 않는다
    for w, t in body:
        hit = NOT_SEARCH.search(t)
        need(not hit, f"{w}: «{hit.group(0) if hit else ''}» — 검색 행동을 판매 · 인식 · 사람 수로 쓰지 않는다(함께 검색됨 · 검색량 «건»으로)")
        hit = CAUSAL.search(t)
        need(not hit, f"{w}: «{hit.group(0) if hit else ''}» — 원인을 단정하지 않는다(이 자료는 원인을 관측하지 않았다)")
    # ③ 순위 기준 미만 상황은 답 · 헤드라인의 주어가 아니다
    gated = [D["name"](c) for c in D["gated"]]
    for w, t in heads:
        bad = [g for g in gated if g in t]
        need(not bad, f"{w}: 순위 기준 미만 상황 {bad} 을(를) 답 · 헤드라인에 쓰지 않는다 — 표에만 둔다")
    # ④ «가장 큰/많은» 상황은 브랜드 미포함 검색 1위와 맞아야 한다
    if D["S"]:
        top = D["S"][0]["name"]
        for w, t in heads:
            if re.search(r"가장\s*(?:큰|많|크)", t):
                named = [n for n in names if n in t]
                need(not named or top in named, f"{w}: «가장 큰» 상황으로 쓴 {named} 이(가) 브랜드 미포함 검색 1위(«{top}»)가 아니다")
    # ⑤ 보합 판정 상황의 추세 후보에만 기댄 메시지는 헤드라인에서 늘거나 준다고 단정하지 않는다
    cmap = {k["id"]: k for k in D["cands"]}
    for i, x in enumerate(msgs, 1):
        ks = [cmap[c] for c in x.get("about") or [] if c in cmap]
        if ks and all(k["kind"] in ("faster", "slower") and names[k["situation"]]["raw"]["trend_call"] == "보합" for k in ks):
            need("(가설)" in P(x.get("so_what")), f"messages[{i}]: 추세 판정이 보합인 상황의 증감에만 기댄다 — so_what 을 (가설)로 쓴다")
    # ⑥ 컨설팅 리포트 문안(consulting-voice.md) — 핵심 판단 · 경영진 요약 · 인사이트 길이 · 어휘. 길이는 사실 값을 채운 화면 글자로 잰다
    scr = lambda t: screen_plain(t, facts)
    th = an.get("thesis")
    th = {"text": th} if isinstance(th, str) else (th or {})
    tt = scr(th.get("text"))
    need(tt, "`thesis` 가 비었다 — 전략적 핵심 판단 한 문장(무엇을 · 어디에)")
    if tt:
        need(len(tt) <= LIMIT["thesis"], f"thesis: {len(tt)}자 — {LIMIT['thesis']}자까지(결론만 · 근거는 points)")
        need(gate.POLITE.search(tt) and len(re.findall(r"[.?!](?:\s|$)", tt)) <= 1, "thesis: 합쇼체 한 문장으로 끝낸다")
        hit = HEDGE.search(tt)
        need(not hit, f"thesis: 단서 «{hit.group(0) if hit else ''}» — 단서는 tag 로, 두 번째 권고는 실행 과제로")
        need(not gate.bare_numbers(P(th.get("text"))), f"thesis: 사실 목록을 거치지 않은 숫자 {gate.bare_numbers(P(th.get('text')))[:3]}")
    need(len(scr(th.get("tag"))) <= LIMIT["tag"], f"thesis.tag: {LIMIT['tag']}자까지의 짧은 꼬리표")
    tp = th.get("points") or []
    need(len(tp) <= 3, "thesis.points 는 셋까지")
    for n, x in enumerate(tp, 1):
        need(len(scr(x)) <= LIMIT["point"] and gate.POLITE.search(scr(x)), f"thesis.points[{n}]: {LIMIT['point']}자까지의 합쇼체 한 줄")
    ex = an.get("exec_summary") or {}
    sit = ex.get("situation") or []
    need(1 <= len(sit) <= 3, "exec_summary.situation 은 1~3줄(대상 + 수치 + 판정 명사)")
    for key in ("situation", "action", "risks"):
        xs = ex.get(key) or []
        need(len(xs) <= 3, f"exec_summary.{key} 는 셋까지")
        for n, x in enumerate(xs, 1):
            s = scr(x)
            need(len(s) <= LIMIT["exec"], f"exec_summary.{key}[{n}]: {len(s)}자 — {LIMIT['exec']}자까지 한 줄")
            need(not re.search(r"(?:니다|[다요])\.?$", s), f"exec_summary.{key}[{n}]: 개조식 명사형으로 끝낸다(«…입니다.» 아님) — «{s[-12:]}»")
            need(not gate.bare_numbers(P(x)), f"exec_summary.{key}[{n}]: 사실 목록을 거치지 않은 숫자 {gate.bare_numbers(P(x))[:3]}")
    for n, x in enumerate(sit, 1):
        need(gate.refs_in(str(x)), f"exec_summary.situation[{n}]: 수치는 사실 ID({{{{S1_NB}}}})로 넣는다")
    st = scr(an.get("slide_title"))
    need(len(st) <= LIMIT["slide_title"], f"slide_title: {len(st)}자 — {LIMIT['slide_title']}자까지 한 줄")
    for i, x in enumerate(msgs, 1):
        h = scr(x.get("head"))
        need(len(h) <= LIMIT["head"], f"messages[{i}].head: {len(h)}자 — {LIMIT['head']}자까지(결론만 · 숫자 하나까지)")
        need(len(gate.refs_in(str(x.get("head")))) <= 1, f"messages[{i}].head: 숫자는 하나까지")
        hit = HEDGE.search(h)
        need(not hit, f"messages[{i}].head: 단서 «{hit.group(0) if hit else ''}» — 단서는 근거 강도 옆 note 로")
        need(len(x.get("points") or []) <= 3, f"messages[{i}].points 는 셋까지")
        for n, pt in enumerate(x.get("points") or [], 1):
            need(len(scr(pt)) <= LIMIT["point"], f"messages[{i}].points[{n}]: {len(scr(pt))}자 — {LIMIT['point']}자까지 한 줄")
        sw = scr(x.get("so_what"))
        need(len(sw) <= LIMIT["so_what"], f"messages[{i}].so_what: {len(sw)}자 — {LIMIT['so_what']}자까지 한 문장(실행 과제와 이어지게)")
    for x in acts:                                                   # 실행 과제 이름 = 후속 단계 카드 — 짧은 행동 명사구
        tl = scr(x.get("title"))
        need(len(tl) <= LIMIT["task"], f"{x.get('id')}.title: {len(tl)}자 — {LIMIT['task']}자까지(대상 + 조치 + 파일럿)")
        need("시험" not in tl, f"{x.get('id')}.title: «시험» — «파일럿»으로 쓴다")
    for n, q in enumerate(an.get("next_questions") or [], 1):       # 관련 질문 칩 — 짧은 질문 하나 · 물음표 · 핵심어 **굵게**
        qt = scr(str((q or {}).get("q") or "").replace("**", ""))
        need(len(qt) <= LIMIT["question"] and qt.endswith("?") and "**" in str(q.get("q")),
             f"next_questions[{n}].q: {LIMIT['question']}자까지 · «?»로 끝나는 질문 하나 · 판단할 핵심어를 **굵게** — «{qt}»")
    blob = json.dumps(an, ensure_ascii=False)
    for w, rp in VOICE_BAN:
        need(w not in blob, f"«{w}» — «{rp}»로 쓴다(consulting-voice.md)")
    need(not OURS.search(blob), "«우리» — 자사 · 사내로 쓴다")
    return errs, strength


CRITERIA = gate.criteria(UPPER, LOWER, extra=[
    ("상황", "함께 검색됨을 그 상황에서 브랜드를 떠올린다 · 좋아한다 · 차지했다는 뜻으로 쓰지 않았는가 · 경로 몇 건을 비율이나 여정으로 넓히지 않았는가 · "
            "추세 판정이 보합인 상황을 늘거나 준다고 단정하지 않았는가 · 순위 기준 미만 상황을 주어로 쓰지 않았는가")])


def cmd_review_task(a):
    D = load_all(a)
    out = pathlib.Path(a.result).resolve().parent
    f = gate.write_review_task(out, a.analysis, title=f"{D['kw']} 구매 상황 지도 한 장의 해석(결정 질문: 어느 구매 상황에 먼저 메시지를 걸까)", crit=CRITERIA, facts=D["facts"], sections=[
        (f"{LOWER} 표(브랜드 미포함 검색량 순)", situation_lines(D)),
        ("품목과 다르게 움직이는 구매 상황 후보(계산으로 뽑음)", cand_lines(D)),
        ("순위 기준 미만이라 주어로 쓰지 않는 상황", [f"- {D['name'](c)}" for c in D["gated"]] or ["- 없음"]),
        ("스크립트가 붙이는 위험(해석과 함께 한 장에 나간다)", [f"- {x}" for x in D["risks"]])])
    print(f"검토 과제 → {f} · 쓰지 않은 검토자에게 넘긴다. 판정은 `build_report.py review … --verdict PASS|REVISE --by <검토자>` 로 기록")
    return 0


# ───────────────────────── assemble
def cmd_assemble(a):
    D = load_all(a)
    an = load_json(a.analysis)
    errs, strength = check_analysis(an, D)
    if errs:
        print("✗ 해석(analysis.json)을 고친 뒤 다시 조립한다:\n" + "\n".join(f"  - {e}" for e in errs), file=sys.stderr)
        return 1
    out_dir = pathlib.Path(a.result).resolve().parent
    rv = gate.review_state(out_dir, a.analysis)
    passed = bool(rv and rv["verdict"] == "PASS")
    if a.require_review and not passed:
        print("✗ 쓰지 않은 검토자의 PASS 기록이 없다(해석을 고쳤으면 다시 검토받는다) — `review-task` → 검토 → `review`", file=sys.stderr)
        return 1
    m, kw, facts, W = D["m"], D["kw"], D["facts"], D["W"]
    cmap = {k["id"]: k for k in D["cands"]}
    names = {s["name"]: s for s in D["S"]}
    messages = []
    for i, x in enumerate(an["messages"], 1):
        ks = [cmap[c] for c in x["about"] if c in cmap]
        why = sorted({k["why_weak"] for k in ks if k["why_weak"]})
        note = (" · ".join(why) if why else "상황 분류는 사전 규칙 [추정] · 검색량은 조회 표본 기준 하한") if ks else "품목 기준 · 조회 표본 범위"
        messages.append({"type": "message", "id": f"M{i}", "head": x["head"], "points": x["points"], "so_what": x["so_what"], "strength": strength[i], "note": note})
    tasks, rivals = [], list(m.get("competitors") or [])   # 키워드 칩에 경쟁 브랜드 검색어는 싣지 않는다
    for i, x in enumerate(an["actions"], 1):
        s = names.get(x["target"])
        tasks.append({"id": x["id"], "title": x["title"], "owner": f"{i}순위 · {x.get('owner') or OWNER}", "why": x["why"],
                      "kpi": {"metric": x["metric"], "baseline": f"브랜드 미포함 검색 {ref_(s['code'] + '_NB') if s else ref_('T_NB')}",
                              "rule": f"확대: {x['expand']} · 중단: {x['stop']}"},
                      "keywords": [k for k in (s["raw"].get("chip_keywords") or (s["raw"].get("top_keywords") or "").split("|"))
                                   if k and not any(b and b in k for b in rivals)][:3] if s else []})
    first = an["actions"][0]
    fill = lambda q: json.loads(json.dumps(q, ensure_ascii=False).replace("%A1%", first["id"]))   # 후속 검증의 갈래 → 바뀌는 실행 과제
    # 경영진 요약 · 핵심 판단 — 현황은 해석이 쓰고(사실 ID), 우선 실행 과제와 핵심 리스크는 같은 실행 과제 · 리스크에서 개조식으로 옮긴다
    ex_in = an.get("exec_summary") or {}
    exec_summary = {"situation": list(ex_in["situation"]),
                    "action": list(ex_in.get("action") or [f"{first['id']} {first['title']}",
                                                            f"1순위 · {first.get('owner') or OWNER}(제안)",
                                                            f"확대 기준: {first['expand']}"]),
                    "risks": list(ex_in.get("risks") or D["ex_risks"])}
    th = an["thesis"] if isinstance(an["thesis"], dict) else {"text": an["thesis"]}
    thesis = {"text": th["text"], "tag": th.get("tag") or TAG, **({"points": th["points"]} if th.get("points") else {})}
    tgt = names.get(first["target"])
    slide_title = an.get("slide_title") or (f"{kw} 구매 상황 지도 · {first['target']} 우선 파일럿" if tgt else "")
    summary = [b for b in (D["bar"], D["heat"]) if b] + messages + [
        {"type": "implication", "html": an["implication"]["html"], "unreviewed": an["implication"].get("unreviewed") or []},
        {"type": "tasks", "items": tasks},
        {"type": "risks", "items": D["risks"] + [x for x in an.get("risks") or [] if str(x).strip()]},
        {"type": "next", "steps": [" → ".join(f"{x['id']} {x['title']}" for x in an["actions"])],
         "questions": [fill(q) for q in (D["questions"] + list(an.get("next_questions") or []))[:4]]}]
    # 분석 기준 — 긴 문단 대신 «항목 | 기준» 표 한 장(칸마다 완결된 합쇼체 문장 · 조건이 여럿이면 줄을 나눈다)
    crit = [("분석 범위", f"{j(f'«{kw}»', '이가')} 함께 든 구매 상황 검색량은 {ref_('T_SIT')}이고 그중 브랜드 미포함 검색은 {ref_('T_NB')}입니다."),
            ("분류 기준", "검색어는 상황 사전 규칙으로 구매 상황에 분류했습니다."),
            ("순위 기준", f"12개월 검색량 하한이 {ref_('GATE')} 이상인 구매 상황을 브랜드 미포함 검색량 순으로 정렬했습니다."),
            ("추세 판정", f"대표 검색어 월 합을 전년 동기 12개월과 비교했고 ±{ref_('TPCT')} 미만은 보합으로 판정했습니다."),
            ("계절 지수", "달력 월 평균을 전체 월평균으로 나눈 값입니다."),
            ("제외 대상", "기준월과 응답에 든 검색량 추세 지표는 계산에 쓰지 않았습니다."),
            ("후보 기준 (가정) ①", f"증감률이 품목 대표 검색어와 {ref_('TH_FAST')} 이상 다르면 후보입니다 [가정]."),
            ("후보 기준 (가정) ②", "검색이 많은 달이 품목과 겹치지 않으면 후보입니다 [가정]."),
            ("후보 기준 (가정) ③", f"순위 상황 안 비중이 {ref_('TH_SHARE')} 이상 달라지면 후보입니다 [가정]."),
            ("후보 기준 (가정) ④", f"브랜드 검색 비중이 구매 상황 전체와 {ref_('TH_BRAND')} 이상 다르면 후보입니다 [가정]."),
            ("후보 기준 (가정) ⑤", f"경로의 브랜드 동반 비율이 전체와 {ref_('TH_PATHPP')} 이상 다르면 후보입니다 [가정]."),
            ("근거 강도", f"경로가 {ref_('TH_PATH')} 미만이면 비율로 쓰지 않고 근거 강도를 «낮음»으로 둡니다."),
            ("경로의 뜻", "경로는 한 번의 검색 흐름에서 이웃한 검색의 집계이며 개인의 여정이 아닙니다."),
            ("작성 분담", "후보는 계산으로 뽑았고 메시지와 실행 과제의 문장은 분석가 해석으로 작성했습니다."),
            ("사용 크레딧", f"이번 산출물에 쓴 비용은 {ref_('COST')}입니다.")]
    appendix = [
        {"type": "table", "caption": "분석 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
         "rows": [{"k": k, "v": screen_plain(v, facts)} for k, v in crit]},   # 표 칸은 사실 자리를 채우지 않으므로 같은 사실 표기로 채워 넣는다
        gate.review_table(rv)] + ([D["table_unc"]] if D["table_unc"] else [])
    sub = f"{m['gl']} · {m.get('domain') or '분야 미지정'}" + (f" · {a.subtitle_note}" if a.subtitle_note else "")
    kpi_label = {"C_VOL": f"{kw} 최근 12개월 검색량", "C_YOY": f"{kw} 전년 동기 대비 증감률",
                 "T_NB": "구매 상황 브랜드 미포함 검색량", "T_BSHARE": "구매 상황 브랜드 검색 비중"}
    rep = {
        "meta": {"title": f"{kw} 구매 상황 지도 · 우선 메시지 대상 선정", "subtitle": sub, "skill": "map-entry-situations", "version": skill_version(),
                 "layout": "consulting", "unit": UPPER, "exhibit_level": LOWER, "review": rv["verdict"] if rv else "none",
                 **({"slide_title": slide_title} if slide_title else {}), **({"focus": [first["target"]]} if tgt else {})},
        "thesis": thesis,
        "exec_summary": exec_summary,
        "kpis": [{"fact": k, "label": kpi_label[k]} for k in D["kpi_ids"]],
        "support": an["support"],
        "boundary": (f"{m['data_ref_month']}까지의 검색에서 {kw} 구매 상황(CEP · 사람들이 {j(kw, '을를')} 떠올리는 때 · 장소 · 대상 · 고민)을 정리한 지도입니다. "
                     "검색량은 같은 검색끼리 묶은 하한으로 셌습니다. "
                     f"비중의 분모는 {j(f'«{kw}»', '이가')} 함께 든 구매 상황 검색량입니다. "
                     "다음 성수기 · 구매 · 브랜드를 떠올리는 정도는 이 자료로 알 수 없습니다." + gate.draft_note(rv)),
        "lede_html": f"{an['lede']}<br><b>먼저 할 일</b> {first['id']} · {first['title']}",
        "scope": {"collected_at": m["queried_at"], "latest_month": m["data_ref_month"], "gl": m["gl"],
                  "selection": "분석 키워드 · 상황 검색어의 연관 검색어와 직전 검색 경로 · 상황 사전 규칙 분류",
                  "missing": f"검색량 미반환 검색어 {len(m['not_returned'])}개 · 빈 달 있는 검색어 추세 제외 · 데이터 지연 {m['lag_months']}개월",
                  "excluded": f"품목 범위 밖 검색어 {len(m['excluded_boundary'])}개 · 중복 검색 {m['dup_rows']}행 · 순위 기준 미만 상황 {len(D['gated'])}개",
                  "windows": {"전년 동기": W["prev12"], "최근 12개월": W["cur12"], "기준월 반영": m["last_month"]}},
        "facts": facts,
        "sections": [{"kind": "summary", "title": an["headings"]["summary"], "blocks": summary},
                     {"kind": "trend", "title": "구매 상황별 전년 동기 대비 검색량", "fold": True, "blocks": [D["table_trend"]]},
                     {"kind": "structure", "title": "구매 상황 지도 · 브랜드 연결 · 품목과 다르게 움직이는 상황 후보", "fold": True,
                      "blocks": [b for b in (D["table_map"], D["scatter"], D["table_brand"], D["table_cand"] if D["cands"] else None) if b]},
                     {"kind": "appendix", "title": "계산 규칙 · 검토 기록 · 미분류 · 조회 기록", "blocks": appendix}],
        "provenance": {"calls": [screen_call(c) for c in D["calls"]], "currency": "크레딧", **({"estimate": a.estimate} if a.estimate else {})},
    }
    pathlib.Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report.json — 사실 {len(facts)}개 · 메시지 {len(messages)}개 · 할 일 {len(tasks)}개 · 호출 {len(D['calls'])}건 · "
          f"독립 검토 {'통과' if passed else '기록 없음(초안 표시)' if not rv else rv['verdict']} → {a.out}")
    print(f"다음: python3 scripts/render_report.py {a.out} -o report.html")
    return 0


def main():
    utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, analysis=False):
        p.add_argument("result", help="out/cep_map.json")
        p.add_argument("--ledger", required=True, help="수집 원장 ledger.jsonl")
        if analysis:
            p.add_argument("--analysis", required=True)
        return p
    common(sub.add_parser("brief", help="해석 입력 · 사실 · 후보 · 작성 틀"))
    gate.add_review_args(sub, common)
    p = common(sub.add_parser("assemble", help="해석 검사 + report.json"), True)
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--estimate", type=int, help="호출 전에 제시한 예산")
    p.add_argument("--subtitle-note", default="", help="부제 뒤에 붙일 말(예: «실측 예시 · 조회일 …»)")
    p.add_argument("--require-review", action="store_true", help="쓰지 않은 검토자의 PASS 기록이 없으면 조립하지 않는다")
    a = ap.parse_args()
    return {"brief": cmd_brief, "review-task": cmd_review_task, "review": gate.cmd_review, "review-cycle": gate.cmd_review_cycle, "assemble": cmd_assemble}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
