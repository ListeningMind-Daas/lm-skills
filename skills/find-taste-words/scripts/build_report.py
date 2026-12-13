#!/usr/bin/env python3
"""STEP 8 · 저장된 계산 결과(taste_summary_*.json 과 같은 폴더의 CSV) + 호출 원장 + 해석(analysis.json) → report.json (컨설팅 한 장).

  python3 scripts/build_report.py brief       taste_summary_커피원두.json --ledger calls_ledger.json
  python3 scripts/build_report.py review-task taste_summary_커피원두.json --ledger calls_ledger.json --analysis analysis.json
  python3 scripts/build_report.py review      taste_summary_커피원두.json --analysis analysis.json --verdict PASS --by "검토자"
  python3 scripts/build_report.py assemble    taste_summary_커피원두.json --ledger calls_ledger.json --analysis analysis.json -o report.json
  python3 scripts/render_report.py report.json -o report.html

누가 무엇을 하나 (분석 계층 규칙 — 입력보다 한 단계 아래가 한 장의 주인공이다):
- 이 스크립트: 숫자(사실 목록) · 그림 · 표 · **품목 전체와 다르게 쓰이는 취향 표현 후보**까지 만든다. 문장을 지어내지 않는다.
- 해석 단계(에이전트): `brief` 가 낸 입력만 읽고 `analysis.json` 에 답 · 메시지 · 의미 · 할 일을 쓴다. 숫자는 사실 ID 로만.
- 쓰지 않은 검토자: `review-task` 가 낸 과제로 PASS · REVISE 를 판정하고 `review` 로 기록한다(해석 파일 지문에 묶인다).
- `assemble`: 공통 검사(analysis_gate.py) + 이 스킬의 검사를 통과해야 report.json 을 낸다. 검토 PASS 가 없으면 한 장에 초안 표시가 붙는다.

품목(키워드)을 입력했으므로 핵심 그림과 메시지의 주인공은 그 아래 취향 표현(낱말 · 함께 쓰인 묶음)이다 — 품목 합계는 숫자 칩(맥락)으로만 둔다.
이 스킬은 월별 추이를 읽지 않는다. 그래서 «다르게 움직인다»는 «늘고 준다»가 아니라 «쓰임이 다르다»다(피하는 쓰임 · 함께 쓰임 · 검색량 치우침 · 화면에만 · 검색어에만).
`provenance.calls` 는 원장을 그대로 옮긴다. 후보 기준(임계값)은 [가정]이다.
"""
import argparse, csv, json, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from taste_words import utf8_console  # noqa: E402
import analysis_gate as gate          # noqa: E402

LBL_REAL, LBL_EST, LBL_ASM = "[실제 데이터]", "[추정]", "[가정]"
# 품목 전체와 다르게 쓰인다고 보는 기준 [가정] — 후보일 뿐이고, 메시지로 쓸지는 해석 단계가 정한다
AVOID_MIN = 2            # 피하는 쓰임이 이만큼 이상이고 원하는 쓰임보다 적지 않으면 «피하는 말»
SHARE_MIN = 30.0         # 낱말별 검색량 합에서 한 낱말이 이 비중(%) 이상이면 «검색량이 치우친 말»
SCREEN_MIN = 2           # 검색어에는 없고 화면 문장이 이만큼 이상이면 «화면에만 나오는 말»
QUERY_ONLY_MIN = 1200    # 화면 문장에는 없고 검색량이 이만큼(건) 이상이면 «검색어에만 있는 말»
STRONG_UNITS = 10        # 낱말이 든 검색어 · 화면 문장이 이보다 적으면 근거 강도 «낮음»
SUSPECT_WORD_SHARE = 0.2  # 낱말 하나에서 더 긴 낱말 속 일치 의심이 이 비중 이상이면 위험 칸에 낱말별로 적는다
UPPER, LOWER = "품목", "취향 표현"
OWNER = "마케터 · 상품기획자"
KIND_LABEL = {"pair": "다른 낱말은 따로 쓰이는데 함께 쓰인다", "avoid": "원하는 말이 아니라 피하는 말로 쓰인다",
              "share": "검색량이 이 낱말에 치우친다", "screen_only": "화면 문장에는 나오는데 검색어에는 없다",
              "query_only": "검색어에는 있는데 화면 문장에는 없다", "thin": "걸린 낱말이 적어 판정을 보류했다"}
JARGON = ("자카드", "절단", "canonical", "SERP", "intent_finder", "keyword_info", "트라이브", "공기 묶음", "스니펫", "PAA")
# 이 스킬의 표현 규칙 — 검색을 판매 · 선호 · 사람 수로, 함께 쓰임을 같은 사람으로, 화면 문구를 소비자 말로, 낱말을 효능 · 품질로 쓰지 않는다
AS_SALES = re.compile(r"판매량|매출|점유|선호도|선호 비율|구매율|고객 수|사람 수|\d\s*명|명이 |인기")
AS_PEOPLE = re.compile(r"같은 사람|취향 집단|취향족|팬층|마니아|부족\b")
AS_VOICE = re.compile(r"소비자(?:가|들이|는)\s*(?:말|평가|느끼|좋아|싫어)|후기|입소문")
AS_CLAIM = re.compile(r"효능|효과가 (?:있|좋|크)|건강에 좋|치료|예방|맛있|맛이 좋|품질이 (?:좋|뛰어)|입증|검증된")
PRAISE = re.compile(r"강조|내세|앞세|장점으로")
PRAISE_NEG = re.compile(r"않|없는|덜한|빼|바꾸|바꿈|피하|대신|금지|제외|삭제|교체")
# 컨설팅 문체(references/consulting-voice.md) — 화면 문안 길이 상한과 쓰지 않는 말
COPY_MAX = {"thesis": 60, "head": 45, "point": 70, "so_what": 80, "slide_title": 46, "question": 32, "task": 30}
VOCAB = ((re.compile(r"시험(?! 캠페인)"), "«시험» 대신 «파일럿»(consulting-voice.md §2)"),
         (re.compile(r"늘리기|멈추기|늘리는 조건|멈추는 조건"), "«늘리기 · 멈추기» 대신 «확대 조건 · 중단 조건»"),
         (re.compile(r"열두 달|석 달|여섯 달"), "기간은 «12개월 · 3개월 · 6개월»"),
         (re.compile(r"그래서"), "«그래서» 대신 «따라서»"),
         (re.compile(r"우리(?:는|가|의|를| 회사| 제품)"), "«우리» 대신 «자사 · 사내»"),
         (re.compile(r"차감"), "크레딧은 차감이 아니라 소진 · 누적"))
HEDGE = re.compile(r"이지만|지만,|다만|기준의 가설|가설이|일 수 있|수 있습니다")   # 핵심 판단(thesis)에 넣지 않는 단서


def skill_version():
    """판 번호의 정본은 SKILL.md frontmatter 다."""
    f = HERE.parent / "SKILL.md"
    m = re.search(r'^\s*version:\s*"?([\w.]+)"?', f.read_text(encoding="utf-8"), re.M) if f.is_file() else None
    return m.group(1) if m else "0"


def load(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def rows(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig"))) if p.is_file() else []


def num(v):
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def ref_(fid):
    return "{{" + fid + "}}"


def q(w):
    return f"«{w}»"


def shown(t, facts):
    """화면에 보일 글 — 사실 ID 를 값 + 단위로 바꾼 평문(문안 길이를 잴 때만 쓴다)."""
    def sub(m):
        f = facts.get(m.group(1))
        if not f:
            return "00000"
        v = f.get("value")
        return (f"{v:,}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)) + str(f.get("unit") or "")
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", sub, gate.plain(t))


def josa(word, with_final, without_final):
    """이름 뒤 조사를 받침에 맞춘다(한글이 아니면 받침 없는 쪽)."""
    ch = (word or " ").rstrip("»)] ")[-1:]
    if "가" <= ch <= "힣":
        return with_final if (ord(ch) - 0xAC00) % 28 else without_final
    return without_final


def undash(t):
    """제3자 웹 문구의 줄표를 화면에서 « · »로 바꾼다(원문 식별은 유지 · 줄표 금지 규칙). 문장 앞 줄표는 뺀다."""
    t = re.sub(r"^\s*[—–]\s*", "", str(t or ""))
    return re.sub(r"\s*[—–]\s*", " · ", t)


def shown_variants(name, variants, n=2):
    """대표 낱말 옆에 적을 실제 표기 — 많이 나온 순서로, 앞 두 글자가 같은 활용형은 하나만. 대표 낱말과 같은 표기 하나뿐이면 비운다."""
    kept = []
    for v in [x for x in (variants or "").split("|") if x]:
        if not any(v[:2] == k[:2] for k in kept):
            kept.append(v)
    kept = kept[:n]
    return "" if kept in ([], [name]) else " · ".join(kept)


def prepare(summary_path, ledger_path):
    """저장 결과에서 사실 · 후보 · 그림 · 표를 만든다. brief · review-task · assemble 이 같은 함수를 쓰므로 사실 ID 가 같다."""
    sp = pathlib.Path(summary_path)
    s, d = load(sp), sp.parent
    o = s["outputs"]
    words, tribes = rows(d / o["words"]), rows(d / o["tribes"])
    cooc = rows(d / o["cooc"]) if o.get("cooc") else []
    coll, evid = rows(d / o["collection"]), rows(d / o["evidence"])
    led = load(ledger_path)
    calls = led.get("calls") or []
    ids_of = lambda tool: [c["id"] for c in calls if c["tool"] == tool]                     # noqa: E731
    span = lambda ids: (ids[0] + (f"~{ids[-1]}" if len(ids) > 1 else "")) if ids else "원장"   # noqa: E731
    cids, if_ids, ki_ids, serp_ids = [c["id"] for c in calls], ids_of("intent_finder"), ids_of("keyword_info"), ids_of("serp")
    kw, sumf = s["keyword"], sp.name
    sparse = s["verdict"].startswith("감각어 희소")
    vol = lambda w: num(w["query_volume_lo"]) or 0          # noqa: E731
    n_ = lambda w, k: num(w[k]) or 0                         # noqa: E731
    words = sorted(words, key=lambda w: (-vol(w), -n_(w, "units"), w["word"]))
    facts = {}

    def F(fid, value, unit, label, calc, source, small_base=None):
        if value is None:
            return None
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc,
                      **({"small_base": small_base} if small_base is not None else {})}
        return fid

    # ── 품목 합계(맥락)
    n_units = s["n_units"]
    prm = s.get("params") or {}
    min_units, min_co, link = prm.get("min_units", 2), prm.get("min_co", 2), prm.get("link", 0.2)
    F("C_UNITS", n_units, "개", LBL_REAL, "읽은 검색어 그룹 + 검색결과 화면 문장(같은 검색 · 같은 문장은 한 번)", sumf)
    F("C_Q", s["n_query_groups"], "개", LBL_REAL, "검색어 그룹 수(같은 검색의 표기 중복 · 분석 범위 밖 검색어 제외)", f"{span(ki_ids)} · {sumf}")
    F("C_S", s["n_serp_units"], "개", LBL_REAL, "검색결과 화면 문구를 문장으로 자르고 같은 문장을 한 번만 센 수(이미지 · 동영상 · 뉴스 등 문구가 짧은 블록 제외 · 공백 빼고 네 글자 미만 · 검색어 그룹과 같은 문장 제외)", f"{span(serp_ids)} · {sumf}")
    F("C_TASTE", s.get("n_taste_units"), "개", LBL_EST, "맛 · 감정 낱말이 하나 이상 든 검색어 그룹 · 화면 문장 수(사전 매칭 · 분석 키워드와 품목 말은 가린 뒤 어절 첫머리 일치만)", sumf)
    F("C_DENS", round(s["taste_density"] * 100, 1), "%", LBL_EST, "맛 · 감정 낱말이 든 검색어 그룹 · 화면 문장 ÷ 읽은 검색어 그룹 · 화면 문장 전체 × 100", sumf, small_base=n_units)
    F("C_WORDS", s["n_words"], "개", LBL_EST, "사전에 걸린 대표 낱말 수(표기 변형은 한 낱말)", sumf)
    F("C_PAIRS", s["n_tribes"], "개", LBL_EST, f"구성 낱말 2개 이상인 함께 쓰인 묶음 수({min_units}곳 이상 나온 낱말만 · 묶음 낱말들과 함께 쓰인 정도 평균이 {link} 이상이면 합류)", sumf)
    F("C_SERP_KW", len(s["serp_keywords"]), "개", LBL_REAL, "검색결과 화면을 조회한 검색어 수", span(serp_ids))
    F("C_TRUNC", s["n_truncated_calls"], "건", LBL_REAL, "연관 검색어 호출 중 반환 수가 조회 한도 이상인 호출(조회 한도가 기록된 호출만 · 더 있을 수 있음)", f"{span(if_ids)} · {o['collection']}")
    F("C_COST", sum(c.get("cost") or 0 for c in calls), "크레딧", LBL_REAL, "조회 기록에 적힌 조회별 비용의 합", span(cids))
    F("C_HITS", s.get("n_word_hits"), "개", LBL_EST, "검색어 그룹 · 화면 문장마다 걸린 서로 다른 사전 낱말 수의 합(한 곳에서 같은 낱말은 한 번)", sumf)
    F("C_SUSPECT_N", s.get("n_boundary_suspect"), "개", LBL_EST, "적중 가운데 그곳에서 낱말이 모두 더 긴 낱말의 앞부분으로만 나온 수(부정 표지가 붙은 출현은 의심에서 뺌)", sumf)
    F("C_SUSPECT", round(s.get("boundary_suspect_share", 0) * 100, 1), "%", LBL_EST, "경계 의심 적중 ÷ 사전 낱말 적중 × 100", sumf, small_base=s.get("n_word_hits") or 0)
    vsum = sum(vol(w) for w in words)
    F("C_WVOL", vsum or None, "건", LBL_EST, "낱말별 검색량(하한)의 합 · 한 검색어에 낱말이 둘이면 두 번 셈(비중의 분모로만 씀)", o["words"])
    F("TH_AVOID", AVOID_MIN, "개", LBL_ASM, "후보 기준: 피하는 쓰임이 이 수 이상이고 원하는 쓰임보다 적지 않으면 «피하는 말»", "스킬 기본 판정 기준")
    F("TH_SHARE", SHARE_MIN, "%", LBL_ASM, "후보 기준: 낱말별 검색량 합에서 한 낱말이 이 비중 이상이면 «검색량이 치우친 말»", "스킬 기본 판정 기준")
    F("TH_SCREEN", SCREEN_MIN, "개", LBL_ASM, "후보 기준: 검색어에는 없고 화면 문장이 이 수 이상이면 «화면에만 나오는 말»", "스킬 기본 판정 기준")
    F("TH_QONLY", QUERY_ONLY_MIN, "건", LBL_ASM, "후보 기준: 화면 문장에는 없고 검색량 하한이 이 값 이상이면 «검색어에만 있는 말»", "스킬 기본 판정 기준")
    F("TH_UNITS", STRONG_UNITS, "개", LBL_ASM, "근거 강도 기준: 낱말(묶음은 구성 낱말)이 든 검색어 그룹 · 화면 문장이 이 수 미만이면 «낮음»", "스킬 기본 판정 기준")

    # ── 낱말(주인공)
    W = []
    for i, w in enumerate(words, 1):
        k, name, units = f"W{i}", w["word"], n_(w, "units")
        src = o["words"]
        if n_(w, "query_hits"):
            F(f"{k}_VOL", vol(w), "건", LBL_REAL, f"{q(name)} 든 검색어 그룹마다 표기 변형 가운데 가장 큰 검색량을 더한 값(하한)", src)
            if num(w["query_volume_hi"]) != vol(w):
                F(f"{k}_VOL_HI", num(w["query_volume_hi"]), "건", LBL_EST, f"{q(name)} 든 검색어 그룹마다 표기 변형 검색량을 모두 더한 값(상한)", src)
            F(f"{k}_VSHARE", round(vol(w) / vsum * 100, 1) if vsum else None, "%", LBL_EST, f"{q(name)} 검색량 하한 ÷ 낱말별 검색량 합 × 100(한 검색어에 낱말이 둘이면 두 번 센 합)", src)
        F(f"{k}_UNITS", units, "개", LBL_EST, f"{q(name)} 나온 검색어 그룹 · 화면 문장 수", src)
        F(f"{k}_Q", n_(w, "query_hits"), "개", LBL_EST, f"{q(name)} 든 검색어 그룹 수", src)
        F(f"{k}_S", n_(w, "serp_units"), "개", LBL_EST, f"{q(name)} 나온 검색결과 화면 문장 수", src)
        F(f"{k}_WANT", n_(w, "want_units"), "개", LBL_EST, f"{q(name)} 부정 표지 없이 나온 검색어 그룹 · 화면 문장 수(한 문장에 부정 표지가 붙은 출현도 함께 있으면 피하는 쓰임에도 셈 · 글쓴이의 선호가 아니라 문장 표지 기준)", src)
        F(f"{k}_AVOID", n_(w, "avoid_units"), "개", LBL_EST, f"{q(name)} 앞뒤에 «없는 · 덜한 · 안» 같은 부정 표지가 붙은 검색어 그룹 · 화면 문장 수(한 문장에 표지 없는 출현도 함께 있으면 원하는 쓰임에도 셈 · 감정 낱말과 사전에서 부정을 보지 않게 한 낱말은 세지 않음)", src)
        if n_(w, "avoid_units"):
            F(f"{k}_AVOID_SHARE", round((num(w["avoid_share"]) or 0) * 100, 1), "%", LBL_EST, f"{q(name)} 피하는 쓰임 ÷ 나온 검색어 그룹 · 화면 문장 × 100", src, small_base=units)
        if n_(w, "serp_exposure_lo"):
            F(f"{k}_EXPO", n_(w, "serp_exposure_lo"), "건", LBL_EST, f"{q(name)} 나온 화면을 조회한 검색어마다 검색량 하한을 더한 값(검색량 없는 검색어는 0 · 읽은 수가 아님)", src)
        suspect = n_(w, "boundary_suspect") if "boundary_suspect" in w else 0
        if suspect:
            F(f"{k}_SUSPECT", suspect, "개", LBL_EST, f"{q(name)} 나온 검색어 그룹 · 화면 문장 가운데 더 긴 낱말 속 앞부분 일치로만 나온 수", src)
        avoid = n_(w, "avoid_units") > 0 and n_(w, "avoid_units") >= n_(w, "want_units")
        weak = units < STRONG_UNITS
        W.append({"code": k, "name": name, "raw": w, "vol": vol(w), "units": units, "avoid": avoid, "suspect": suspect,
                  "shown": shown_variants(name, w.get("variants")),
                  "share": facts.get(f"{k}_VSHARE", {}).get("value"),
                  "strength": "낮음" if weak else "중간",
                  "why_weak": f"낱말이 든 검색어 · 화면 문장 {units}개(기준 {STRONG_UNITS}개 미만)" if weak else ""})
    byname = {w["name"]: w for w in W}

    # ── 함께 쓰인 묶음
    G = []
    for j, t in enumerate([t for t in tribes if t["status"] == "묶음"], 1):
        k, name, names = f"T{j}", t["words"], t["words"].split(" · ")
        src = o["tribes"]
        co = max((n_(c, "co_units") for c in cooc if c["word_a"] in names and c["word_b"] in names), default=None)
        F(f"{k}_VOL", num(t["query_volume_lo"]), "건", LBL_EST, f"{q(name)} 구성 낱말 중 하나라도 든 검색어 그룹마다 표기 변형 가운데 가장 큰 검색량을 더한 값(겹치는 그룹은 한 번 · 하한)", src)
        if num(t["query_volume_hi"]) != num(t["query_volume_lo"]):
            F(f"{k}_VOL_HI", num(t["query_volume_hi"]), "건", LBL_EST, f"{q(name)} 구성 낱말 중 하나라도 든 검색어 그룹마다 표기 변형 검색량을 모두 더한 값(겹치는 그룹은 한 번 · 상한)", src)
        F(f"{k}_UNITS", num(t["units"]), "개", LBL_EST, f"{q(name)} 구성 낱말 중 하나라도 든 검색어 그룹 · 화면 문장 수(겹치는 곳은 한 번)", src)
        F(f"{k}_CO", co, "개", LBL_EST, f"{q(name)} 구성 낱말 두 개씩 짝 가운데 같은 검색어 그룹 · 같은 화면 문장에 가장 많이 함께 나온 짝의 수", o.get("cooc") or src)
        F(f"{k}_COH", num(t["cohesion"]), "", LBL_EST, f"{q(name)} 함께 쓰인 정도(0~1 · 두 낱말씩 짝마다 함께 나온 수 ÷ (낱말 A가 나온 수 + 낱말 B가 나온 수 − 함께 나온 수)의 평균 · 함께 나온 수가 {min_co} 미만인 짝은 0)", src)
        units = num(t["units"]) or 0
        weak = units < STRONG_UNITS
        G.append({"code": k, "name": name, "names": names, "raw": t, "units": units, "strength": "낮음" if weak else "중간",
                  "why_weak": f"구성 낱말이 든 검색어 · 화면 문장 {units}개(기준 {STRONG_UNITS}개 미만)" if weak else ""})
    alone = [t["words"] for t in tribes if t["status"] == "단독"]

    # ── 품목 전체와 다르게 쓰이는 취향 표현 후보 — 희소 판정이면 걸린 낱말(셋까지)만 «판정 보류» 후보로 낸다
    cands = []

    def cand(kind, x, text, fids):
        cands.append({"id": f"K{len(cands) + 1}", "kind": kind, "target": x["name"], "code": x["code"], "text": text,
                      "facts": [f for f in fids if f in facts], "strength": x["strength"], "why_weak": x["why_weak"]})
    if sparse:
        for w in W[:3]:
            k = w["code"]
            cand("thin", {**w, "strength": "낮음", "why_weak": "감각어 희소 판정" + (f" · {w['why_weak']}" if w["why_weak"] else "")},
                 f"사전에 걸린 낱말 {ref_('C_WORDS')} 가운데 하나 · 나온 검색어 그룹 {ref_(k + '_Q')} · 화면 문장 {ref_(k + '_S')}", ["C_WORDS", f"{k}_Q", f"{k}_S", f"{k}_VOL"])
    else:
        for g in G:
            k = g["code"]
            cand("pair", g, f"{q(g['name'])} 함께 나온 수 {ref_(k + '_CO')} · 구성 낱말이 든 검색어 검색량 {ref_(k + '_VOL')}"
                 + (f" · 나머지 낱말({' · '.join(alone)})은 함께 쓰인 짝이 기준에 못 미친다" if alone else ""), [f"{k}_CO", f"{k}_VOL", f"{k}_UNITS", f"{k}_COH"])
        for w in W:
            k, r = w["code"], w["raw"]
            if w["avoid"] and n_(r, "avoid_units") >= AVOID_MIN:
                cand("avoid", w, f"나온 {ref_(k + '_UNITS')} 가운데 피하는 쓰임 {ref_(k + '_AVOID')} · 원하는 쓰임 {ref_(k + '_WANT')}"
                     + (f" · 검색량 {ref_(k + '_VOL')}" if f"{k}_VOL" in facts else ""), [f"{k}_UNITS", f"{k}_AVOID", f"{k}_WANT", f"{k}_VOL"])
            if w["share"] is not None and w["share"] >= SHARE_MIN:
                cand("share", w, f"검색량 {ref_(k + '_VOL')} · 낱말별 검색량 합 {ref_('C_WVOL')}의 {ref_(k + '_VSHARE')}", [f"{k}_VOL", f"{k}_VSHARE", "C_WVOL"])
            if not n_(r, "query_hits") and n_(r, "serp_units") >= SCREEN_MIN:
                cand("screen_only", w, f"검색어 그룹 {ref_(k + '_Q')} · 화면 문장 {ref_(k + '_S')}", [f"{k}_Q", f"{k}_S", f"{k}_EXPO"])
            if not n_(r, "serp_units") and w["vol"] >= QUERY_ONLY_MIN:
                cand("query_only", w, f"검색량 {ref_(k + '_VOL')} · 화면 문장 {ref_(k + '_S')}", [f"{k}_VOL", f"{k}_S", f"{k}_Q"])

    # ── 핵심 그림 ① 낱말별 검색량(원함 · 피함) ② 낱말별 화면 문장 수 — 낱말 전체를 같은 순서로
    mark = lambda w: f"{w['name']}{'(' + w['shown'] + ')' if w['shown'] else ''} · {w['raw']['axis']} · {'피함' if w['avoid'] else '원함'}"   # noqa: E731
    fig1 = {"type": "chart", "chart": "bar",
            "meta": {"title": "낱말별 검색량 · 원함과 피함",
                     "takeaway": "막대 하나 = 사전의 대표 낱말 하나(괄호 안은 실제로 많이 나온 표기) · «피함» = 피하는 쓰임이 원하는 쓰임보다 적지 않은 낱말 · 막대 없음 = 화면 문장에만 나온 낱말 [추정]",
                     "period": "최근 12개월 검색량", "unit": "건",
                     "method": "낱말이 든 검색어 그룹별 최대 검색량의 합(하한) · «피함»은 «없는 · 덜한» 같은 부정 표지로 판정",
                     "source": o["words"], "limits": "표기 변형이 다른 검색이면 상한까지 클 수 있음 · 검색량은 맛 평가나 구매가 아님 · «원함» · «피함»은 부정 표지가 있는지로 가른 것이며 소비자의 선호가 아님"},
            "data": {"labels": [mark(w) for w in W], "values": [w["vol"] for w in W], "value_unit": "건"}}
    q_only = any(w["vol"] and not n_(w["raw"], "serp_units") for w in W)
    s_only = any(not w["vol"] and n_(w["raw"], "serp_units") for w in W)
    fig2_take = "위 그림과 같은 순서 · 낱말이 나온 화면 문장 수" + (" · 검색량은 있는데 화면 문장이 없는 낱말 있음" if q_only else "") \
        + (" · 위 그림에 막대가 없는 낱말은 화면 문장에만 나온 낱말" if s_only else "") + " [추정]"
    fig2 = {"type": "chart", "chart": "bar",
            "meta": {"title": "낱말별 검색결과 화면 문장 수",
                     "takeaway": fig2_take,
                     "period": "검색결과 화면 저장 스냅샷", "unit": "개",
                     "method": "낱말이 나온 화면 문장 수(같은 문장은 한 번)", "source": o["words"],
                     "limits": "화면 문장은 판매자 · 매체 · AI 개요가 쓴 글 · 조회한 화면에 한정"},
            "data": {"labels": [mark(w) for w in W], "values": [n_(w["raw"], "serp_units") for w in W], "value_unit": "개"}} if s["n_serp_units"] and W else None

    # ── 받침 표
    tname = {t["tribe"]: (t["words"] if t["status"] == "묶음" else "단독") for t in tribes}
    tribe_label = lambda tid: tname.get(tid, "묶음 계산 제외(나온 곳 1개)" if str(tid).startswith("희소") else tid if not str(tid).startswith("T") else "단독")   # noqa: E731
    w_lab = {"word": "낱말", "axis": "축", "variants": "실제 표기(많이 나온 순)", "query_volume_lo": "검색량 하한", "query_volume_hi": "검색량 상한",
             "serp_units": "화면 문장", "serp_exposure_lo": "화면 노출 검색량", "want_units": "원하는 쓰임", "avoid_units": "피하는 쓰임", "tribe": "묶음",
             "units": "검색어 · 화면 문장", "avoid_share": "피하는 비중"}
    wnum = ("query_volume_lo", "query_volume_hi", "serp_units", "serp_exposure_lo", "want_units", "avoid_units", "units", "avoid_share")
    wrow = lambda w, keys: {k: (num(w[k]) if k in wnum else tribe_label(w[k]) if k == "tribe" else w[k].replace("|", " · ") if k == "variants" else w[k]) for k in keys}   # noqa: E731
    w_keys = ("word", "axis", "variants", "units", "query_volume_lo", "query_volume_hi", "serp_units", "serp_exposure_lo", "want_units", "avoid_units", "tribe")
    table_words = {"type": "table", "caption": "낱말별 검색량 · 쓰임", "columns": [{"key": k, "label": w_lab[k]} for k in w_keys],
                   "rows": [wrow(w["raw"], w_keys) for w in W],
                   "meta": {"title": "낱말별 검색량 · 쓰임", "takeaway": "검색량과 화면 노출은 다른 무게 · 합산 금지",
                            "period": "최근 12개월 검색량 · 검색결과 화면 저장 스냅샷", "unit": "건 · 개",
                            "method": "낱말별 검색량 · 원하는 쓰임과 피하는 쓰임 · 화면 노출 · 검색량은 낱말이 든 검색어 그룹 합 · 화면 노출은 낱말이 나온 화면의 검색어 검색량 합계(하한)",
                            "source": o["words"], "limits": "화면 노출은 그 문구를 실제로 읽은 수가 아님 · 사전 밖 표현은 빠짐"}}
    t_cols = [{"key": "words", "label": "낱말"}, {"key": "status", "label": "상태"},
              {"key": "axes", "label": "감각 축"}, {"key": "units", "label": "검색어 · 화면 문장"},
              {"key": "query_volume_lo", "label": "검색량 하한"}, {"key": "query_volume_hi", "label": "검색량 상한"},
              {"key": "serp_exposure_lo", "label": "화면 노출 검색량"}, {"key": "avoid_words", "label": "피하는 말"},
              {"key": "cohesion", "label": "함께 쓰인 정도"}]
    table_tribes = {"type": "table", "caption": "함께 쓰인 낱말 묶음", "columns": t_cols,
                    "rows": [{c["key"]: (num(t[c["key"]]) if c["key"] in ("units", "query_volume_lo", "query_volume_hi", "serp_exposure_lo", "cohesion")
                                         else t[c["key"]]) for c in t_cols} for t in tribes],
                    "meta": {"title": "함께 쓰인 낱말 묶음", "takeaway": "묶음 = 같은 검색어 · 같은 문장에 함께 나온 낱말 · 단독 = 짝이 기준에 못 미친 낱말",
                             "period": "검색량은 최근 12개월 · 화면은 저장 스냅샷", "unit": "검색어 그룹 검색량 건 · 문장 개",
                             "method": "낱말을 많이 나온 순서로 한 번씩 보며 함께 쓰인 정도(0~1)의 평균이 기준 이상인 묶음에 넣음(같은 입력이면 같은 결과) · 하한은 그룹 최댓값 · 상한은 그룹 합",
                             "source": f"{o['tribes']} · {span(cids)}", "limits": "함께 쓰임은 연관이며 인과나 같은 사람이 아님 · 사전 밖 표현은 빠짐"}}
    table_cand = {"type": "table", "caption": "주목 취향 표현 후보",
                  "columns": [{"key": "id", "label": "번호"}, {"key": "target", "label": "취향 표현"}, {"key": "kind", "label": "무엇이 다른가"},
                              {"key": "st", "label": "근거 강도"}],
                  "rows": [{"id": k["id"], "target": k["target"], "kind": KIND_LABEL[k["kind"]], "st": k["strength"], "note": k["why_weak"] or None} for k in cands],
                  "meta": {"title": "주목 취향 표현 후보", "takeaway": "품목 전체와 다르게 쓰이는 취향 표현 후보 · 메시지와 실행 과제의 출발점",
                           "period": "최근 12개월 검색량 · 검색결과 화면 저장 스냅샷", "unit": "후보",
                           "method": "품목 전체와 다르게 쓰이는 취향 표현을 스크립트가 계산 · 함께 쓰인 묶음 · 피하는 말 · 검색량 치우침 · 화면에만 출현 · 검색어에만 출현 다섯 기준(분석 기준 표)",
                           "source": f"{o['words']} · {o['tribes']}", "limits": "후보 기준은 가정 · 후보는 판정이 아니라 메시지로 쓸지 고를 목록 · 사전 밖 표현은 빠짐"}}

    # ── 위험 · 다음 질문(스크립트가 붙이는 공통 문장)
    cov_word = s["coverage_status"]
    cov_risk = {"보류": f"수집 범위 판정은 보류입니다. 연관 검색어 호출 {ref_('C_TRUNC')}이 조회 한도에 도달해 표본 밖 검색어는 미확인입니다.",
                "수렴": "수집 회차마다 새로 더해지는 검색어 비중이 기준 아래로 내려와 수집 범위를 수렴으로 판정했습니다.",
                "미판정": "수집 범위는 판정하지 않았습니다. 수집 회차마다 새로 더해지는 검색어의 비중을 계산하지 않았습니다 [데이터 공백]."}[cov_word]
    cov_gaejo = {"보류": f"연관 검색어 호출 {ref_('C_TRUNC')} 조회 한도 도달, 표본 밖 검색어 미확인",
                 "수렴": "사전 규칙 분류, 사전 밖 표현 미집계",
                 "미판정": "수집 범위 미판정, 표본 밖 검색어 미확인"}[cov_word]
    risks = ["검색은 구매나 실제 맛 · 사용 평가가 아닙니다. 검색량은 판매 · 선호 비율 · 사람 수가 아니라 검색 관심 지표입니다.",
             "함께 쓰임은 연관이며 같은 사람의 취향이라는 뜻이 아닙니다. 화면 문장은 판매자 · 매체 · AI 개요가 쓴 문구일 수 있습니다.",
             cov_risk,
             f"낱말은 사전 규칙으로 분류해 사전 밖 표현은 집계하지 않았습니다. 사전 낱말 적중 {ref_('C_HITS')} 가운데 {ref_('C_SUSPECT_N')}은 더 긴 낱말 속 일치로 의심됩니다.",
             "이 분석은 월별 추이를 읽지 않습니다. 낱말별 증감은 이 결과로 판단하지 않습니다 [데이터 공백]."]
    for w in [w for w in W if w["suspect"] >= 2 and w["units"] and w["suspect"] / w["units"] >= SUSPECT_WORD_SHARE][:3]:
        risks.append(f"{q(w['name'])}{josa(w['name'], '이', '가')} 나온 {ref_(w['code'] + '_UNITS')} 가운데 {ref_(w['code'] + '_SUSPECT')}은 더 긴 낱말 속 일치로 의심됩니다 [추정].")
    weak_names = sorted({k["target"] for k in cands if k["strength"] == "낮음"})
    if weak_names:
        risks.append(f"{', '.join(weak_names)}{josa(weak_names[-1], '은', '는')} 근거가 약한 표현입니다. 낱말이 든 검색어 · 화면 문장이 {ref_('TH_UNITS')} 미만입니다.")
    top_w = max(W, key=lambda w: w["vol"]) if W and any(w["vol"] for w in W) else None
    questions = [{"q": "자사 리뷰에도 **같은 낱말 · 같은 쓰임**이 나옵니까?",
                  "how": "자사 리뷰 · 상담 원문에 같은 사전을 적용해 낱말별 원하는 쓰임 · 피하는 쓰임 재집계(추가 호출 없음)", "cost": "0크레딧",
                  "branches": [{"if": "같은 낱말이 같은 쓰임으로 반복", "then": "A1 파일럿 적용 범위 단계적 확대"},
                               {"if": "거의 나오지 않음", "then": "A1 파일럿 범위 유지 · 문구 낱말 재설정"}]}]
    if cov_word == "보류":
        questions.append({"q": "표본을 늘려도 **낱말 순서와 묶음**이 유지됩니까?",
                          "how": "조회 한도에 도달한 연관 검색어 호출을 더 큰 조회 한도로 표본 확대 재조회한 뒤 같은 사전으로 재집계",
                          "cost": "연관 검색어 호출 값(조회된 검색어 수에 비례) · 새 검색어의 검색량 조회 값",
                          "branches": [{"if": "같은 순서 · 같은 묶음 유지", "then": "실행 과제 순서 유지"},
                                       {"if": "새 낱말 · 새 묶음 등장", "then": "문구 시안에 새 낱말 추가 · A1 대상 재설정"}]})
    if sparse:
        questions.append({"q": "**기능 · 조건 표현**이 이 품목 검색을 이끕니까?",
                          "how": "연계 스킬로 같은 분석 키워드의 니즈를 기능 · 속성 · 불편으로 나눠 문구 기준 표현 대조",
                          "cost": "연계 스킬의 견적(실행 전 고지)", "skill": "find-customer-needs",
                          "pass": [{"label": "분석 키워드", "value": kw}, {"label": "국가", "value": s["gl"]}],
                          "branches": [{"if": "기능 · 조건 표현의 검색량이 큼", "then": "A1 메시지 초안을 그 표현 중심으로 재설정"},
                                       {"if": "뚜렷한 표현 없음", "then": "A1 범위 유지 · 사전 보강 뒤 재집계"}]})
    elif top_w:
        questions.append({"q": f"{q(top_w['name'])} 검색은 **구매 직전 단계**입니까?",
                          "how": "연계 스킬로 같은 분석 키워드의 검색 의도 층(정보 · 비교 · 구매)을 나눠 검색량 1위 낱말이 든 검색어의 층 대조",
                          "cost": "연계 스킬의 견적(실행 전 고지)", "skill": "decode-search-intent",
                          "pass": [{"label": "분석 키워드", "value": kw}, {"label": "검색량 1위 취향 낱말", "value": top_w["name"]},
                                   {"label": "국가", "value": s["gl"]}],
                          "branches": [{"if": "비교 · 구매 층 비중이 큼", "then": "A1 파일럿 범위 유지"},
                                       {"if": "정보 탐색 층 비중이 큼", "then": "A1 문구를 정보 탐색 단계 안내 문구로 재설정"}]})
    return {"s": s, "kw": kw, "o": o, "W": W, "G": G, "byname": byname, "cands": cands, "facts": facts, "fig1": fig1, "fig2": fig2,
            "table_words": table_words, "table_tribes": table_tribes, "table_cand": table_cand, "risks": risks, "questions": questions,
            "calls": calls, "led": led, "coll": coll, "evid": evid, "sparse": sparse, "alone": alone, "sumf": sumf, "cov_risk": cov_risk, "cov_gaejo": cov_gaejo,
            "span": span, "cids": cids, "if_ids": if_ids, "serp_ids": serp_ids, "w_lab": w_lab, "wrow": wrow,
            "kpi_ids": tuple(f for f in (("C_DENS" if n_units >= gate.SMALL_BASE else "C_TASTE"), "C_WORDS", "C_PAIRS", "C_UNITS") if f in facts)}


PARAM_LABEL = {"keywords": "키워드", "keyword": "키워드", "gl": "국가", "data_type": "조회 항목", "limit": "조회 한도",
               "volume_threshold": "검색량 하한", "num": "화면 결과 수", "device": "기기", "features": "화면 블록", "sort": "정렬", "order": "순서"}
PARAM_VALUE = {"ads_metrics": "검색량 · 광고 지표", "ads_info": "검색량 · 월별 검색량", "all": "전체 항목", "volume_total": "최근 12개월 검색량",
               "volume_avg": "최근 3개월 평균 검색량", "desc": "큰 순", "asc": "작은 순", "mobile": "모바일", "desktop": "데스크톱"}


STEP_LABEL = {"시드": "키워드 확인", "지표": "검색량"}   # 원장의 단계 이름 가운데 화면에서 풀어 쓸 것


def screen_params(text):
    """호출 기록의 조건 칸 — 원장에 적힌 `이름=값` 을 화면에서는 업무 말로 보인다(원장 파일은 그대로 둔다)."""
    out = []
    for part in str(text or "").split(" · "):
        k, eq, val = part.partition("=")
        if not eq or k not in PARAM_LABEL:
            out.append(part if not eq else part.replace("=", " "))
            continue
        out.append(f"{PARAM_LABEL[k]} {PARAM_VALUE.get(val, val)}")
    return " · ".join(out)


def targets_of(D):
    return {w["name"] for w in D["W"]} | {g["name"] for g in D["G"]} | {UPPER}


def out_dir(result):
    d = pathlib.Path(result).resolve().parent / "out"
    d.mkdir(exist_ok=True)
    return d


# ───────────────────────── brief
def cmd_brief(a):
    D = prepare(a.result, a.ledger)
    out, s, kw, facts = out_dir(a.result), D["s"], D["kw"], D["facts"]
    v = lambda fid: facts.get(fid, {}).get("value", "없음")   # noqa: E731
    L = [f"# 해석 입력: {kw} 취향 언어 · 판정 «{s['verdict']}» · 수집 범위 «{s['coverage_status']}» · {s['gl']}", "",
         "아래 데이터만 근거로 `analysis.json` 을 쓴다(모양은 `analysis.template.json`). 결정 질문: «제품 문구에 어떤 맛 · 감각 낱말을 쓰고 어떤 낱말을 피할까».",
         f"- **{UPPER}을 물었으니 주인공은 그 아래 {LOWER}(낱말 · 함께 쓰인 묶음)이다.** 품목 합계는 숫자 칩으로 따로 나가니, 메시지는 «품목 전체와 다르게 쓰이는 표현» 후보(K 번호)에서 고른다. 후보가 둘 이상이면 메시지 둘 이상이 후보를 가리켜야 한다.",
         "- 숫자는 사실 ID(`{{W1_VOL}}`)로만 쓴다. 사실 ID 는 단위까지 붙어 나오므로 뒤에 단위를 다시 쓰지 않는다.",
         f"- 분모가 {gate.SMALL_BASE} 미만인 비율(`small_base`)은 문장에 쓰지 못한다. «{{{{W2_UNITS}}}} 가운데 {{{{W2_AVOID}}}}»처럼 수로 쓴다.",
         "- 본문 문장(답 · thesis · support · head · points · so_what · implication · risks · 후속 검증 질문)은 합쇼체(~습니다)로, 할 일의 칸(title · why · metric · expand · stop)은 명사형으로 짧게 쓴다.",
         f"- **문체는 `references/consulting-voice.md`** 를 따른다. `thesis`(전략적 핵심 판단)는 무엇을 · 어디에 하는지만 쓴 결론 한 문장({COPY_MAX['thesis']}자 이하 · 단서와 두 번째 권고 없이). `lede` 는 사실(수치 + 비교 기준) → 해석 → «따라서 … 접근이 타당합니다».",
         f"- 메시지 `head` 는 결론 한 문장({COPY_MAX['head']}자 이하 · 숫자 하나까지 · 단서 · 방법 설명 없이), `points` 는 셋까지 한 줄({COPY_MAX['point']}자 이하)씩, `so_what` 은 실행 과제와 이어지는 한 문장({COPY_MAX['so_what']}자 이하)이다. 글자 수는 사실 ID 를 값으로 바꾼 길이다.",
         "- `so_what` 은 «따라서 문구를 어떻게 하나»를 쓰고 (해석) 또는 (가설)로 끝낸다. 근거 강도가 낮은 후보에만 기댄 메시지는 (가설)이다. 표본 단서는 스크립트가 근거 강도 옆에 붙인다.",
         "- 할 일 이름은 «대상 + 조치 + 파일럿», `expand` · `stop` 은 «… 경우 단계적 확대» · «… 경우 현행 문구로 원복»으로 끝낸다. «시험 · 늘리기 · 멈추기 · 그래서 · 열두 달»을 쓰지 않는다(파일럿 · 확대 조건 · 중단 조건 · 따라서 · 12개월).",
         "- **피하는 말을 장점으로 쓰지 않는다.** 화면에만 나오는 낱말에 검색량을 붙이지 않는다. 순위 말(«가장 큰»)은 값으로 확인한다.",
         "- 검색량을 판매 · 선호 비율 · 사람 수로, 함께 쓰임을 같은 사람의 취향으로, 화면 문장을 소비자가 한 말로 쓰지 않는다. 낱말로 제품의 효능 · 품질을 단정하지 않는다(광고 표현 검토 전 초안).",
         "- 이 스킬은 월별 추이를 읽지 않는다. «늘고 있다 · 뜨고 있다»를 쓰지 않는다.",
         "- **낱말 이름은 사전의 대표 낱말이다.** 실제로 나온 글자는 아래 표의 «실제 표기»다. 대표 낱말이 실제 표기와 다르면(«묵직» ← «바디감») 문장과 할 일에 실제 표기를 함께 적는다. 표에 없는 표기를 쓰지 않는다.",
         "- 할 일의 `baseline`(기준값)은 잴 지표의 지금 값이다. 검색 자료에는 없으므로 비워 두면 «사내 지표 입력» 칸으로 나간다. 검색량이나 화면 문장 수를 기준값으로 적지 않는다.",
         "- **확인은 할 일이 아니다.** 답이 없는 것은 `next_questions`(결과마다 무엇을 할지)로 쓴다. 실행 시기 · 날짜를 쓰지 않는다. 할 일은 순서로만 쓴다.",
         f"- 줄표 · 꾸미는 말 · 내부 말(묶음 번호 · 도구 이름)을 쓰지 않는다. 사전으로 묶은 것을 «세그먼트»라 부르지 않는다. 해석 글자 수 합은 {gate.TEXT_BUDGET}자까지다.", "",
         "## 품목 합계(맥락 · 숫자 칩으로 나간다)",
         f"- 읽은 검색어 그룹 C_Q {v('C_Q')} + 화면 문장 C_S {v('C_S')} = C_UNITS {v('C_UNITS')} · 그중 맛 · 감정 낱말이 든 것 C_TASTE {v('C_TASTE')}(C_DENS {v('C_DENS')}%)",
         f"- 사전에 걸린 낱말 C_WORDS {v('C_WORDS')} · 함께 쓰인 묶음 C_PAIRS {v('C_PAIRS')} · 낱말별 검색량 합 C_WVOL {v('C_WVOL')}(겹침 포함 · 비중의 분모로만)",
         "", f"## {LOWER}: 낱말(주인공)",
         "| 코드 | 낱말 | 축 | 실제 표기(많이 나온 순) | 낱말이 든 검색어 | 검색량(하한) | 비중 | 검색어 그룹 | 화면 문장 | 원하는 쓰임 | 피하는 쓰임 | 더 긴 낱말 속 일치 의심 | 묶음 | 근거 강도 |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for w in D["W"]:
        r = w["raw"]
        L.append(f"| {w['code']} | {w['name']} | {r['axis']} | {(r.get('variants') or '').replace('|', ' · ') or '없음'} | {(r.get('top_queries') or '').replace(' | ', ' · ') or '없음'} | {w['vol']:,} | {'' if w['share'] is None else str(w['share']) + '%'} | {r['query_hits']} | {r['serp_units']} | "
                 f"{r['want_units']} | {r['avoid_units']} | {w['suspect']} | {next((g['name'] for g in D['G'] if w['name'] in g['names']), '없음')} | "
                 f"{w['strength']}{' (' + w['why_weak'] + ')' if w['why_weak'] else ''} |")
    L += ["", "낱말마다 쓸 수 있는 사실 ID: `W1_VOL` · `W1_VOL_HI` · `W1_VSHARE` · `W1_UNITS` · `W1_Q` · `W1_S` · `W1_WANT` · `W1_AVOID` · `W1_AVOID_SHARE` · `W1_EXPO` · `W1_SUSPECT` (있는 것만 · `facts.json`)",
          "", "## 함께 쓰인 묶음"]
    L += [f"- {g['code']} {q(g['name'])}: 함께 나온 수 {g['code']}_CO {v(g['code'] + '_CO')} · 검색량 {g['code']}_VOL {v(g['code'] + '_VOL')} · 검색어 · 화면 문장 {g['code']}_UNITS {v(g['code'] + '_UNITS')} · 함께 쓰인 정도 {g['code']}_COH {v(g['code'] + '_COH')}"
          for g in D["G"]] or ["- 없음. 함께 쓰인 짝이 기준을 넘은 낱말이 없다."]
    L += ["", f"## 품목 전체와 다르게 쓰이는 {LOWER} 후보 [가정: 함께 쓰인 묶음 · 피하는 쓰임 {AVOID_MIN}개 이상이고 원하는 쓰임보다 적지 않음 · 검색량 비중 {SHARE_MIN:g}% 이상 · "
          f"검색어에는 없고 화면 문장 {SCREEN_MIN}개 이상 · 화면 문장에는 없고 검색량 {QUERY_ONLY_MIN:,}건 이상 · 근거 강도는 검색어 · 화면 문장 {STRONG_UNITS}개 미만이면 낮음]"]
    L += [f"- **{k['id']}** {k['target']} · {KIND_LABEL[k['kind']]}: {k['text']} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "") for k in D["cands"]] \
        or ["- 후보 없음. 이 결과로는 한 장을 조립하지 않는다(품목 합계만 다루는 메시지는 하나까지다). 사전을 보강해 다시 돌리거나 `find-customer-needs` · `decode-search-intent` 로 넘긴다."]
    if D["sparse"]:
        L.append("- 판정이 «감각어 희소»다. 낱말 · 묶음을 결론으로 쓰지 않는다. 메시지 하나는 품목 기준(`about: [\"total\"]`), 하나는 걸린 낱말이 왜 약한지로 쓰고, 답은 가설로 낮추며, 할 일의 대상은 «품목»으로 둔다.")
    L += ["", "## 스크립트가 붙이는 위험 · 다음 질문(되풀이하지 않는다)"] + [f"- {x}" for x in D["risks"]] + [f"- 질문: {x['q']}" for x in D["questions"]]
    (out / "brief.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "candidates.json").write_text(json.dumps(D["cands"], ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = {"thesis": f"전략적 핵심 판단 한 문장({COPY_MAX['thesis']}자 이하): 무엇을 어디에 하는지만 · «…부터 진행합니다»",
           "lede": "결론 한 문장: 사실(수치 + 비교 기준) → 해석 → 따라서 … 접근이 타당합니다(합쇼체 · 숫자는 사실 ID 로)",
           "headings": {"summary": "핵심 그림이 말하는 결론 한 줄(답 문장과 다르게 · 줄표 없이 · 합쇼체)"},
           "support": ["답을 받치는 사실 2~3줄 · 숫자 칩(" + " · ".join(D["kpi_ids"]) + ")과 겹치지 않게 낱말 사실로"],
           "messages": [{"about": ["K1"], "head": f"결론 한 줄({COPY_MAX['head']}자 이하 · 합쇼체)", "points": [f"사실 2~3줄 · 줄마다 {COPY_MAX['point']}자 이하 · «고소»가 든 검색어 검색량은 {{{{W1_VOL}}}}입니다 처럼"], "so_what": "따라서 문구를 어떻게 합니까 · A1 과 이어지게 (해석)"},
                        {"about": ["total"], "head": "(후보가 없을 때만) 품목 기준 메시지", "points": ["…", "…"], "so_what": "… (가설)"}],
           "implication": {"html": "먼저 검토할 방향: …을 권합니다", "unreviewed": ["제품의 실제 맛 · 특성", "광고 표현 기준 적합 여부", "자사 리뷰 원문"]},
           "actions": [{"id": "A1", "title": f"대상 + 조치 + 파일럿({COPY_MAX['task']}자 이하 명사구 · 날짜 없이 · 먼저 할 일부터)", "target": "낱말 이름 · 묶음 이름 또는 품목", "why": "근거 한 줄(명사형)",
                        "metric": "측정 지표 (KPI)", "baseline": "(선택) 측정 지표의 지금 값 · 모르면 이 칸을 지운다", "expand": "확대 조건 · «… 경우 단계적 확대»", "stop": "중단 조건 · «… 경우 현행 문구로 원복»"}],
           "risks": ["(선택) 이 분석만의 위험 · 공통 위험은 스크립트가 붙인다(합쇼체)"],
           "next_questions": [{"q": f"(선택) 관련 질문 칩 한 줄({COPY_MAX['question']}자 이하 · «~습니까?» · 판단 핵심어를 **굵게** · 데이터 받는 방식은 how 로)", "how": "검증 방법", "cost": "추가 비용",
                               "branches": [{"if": "결과 1", "then": "바뀌는 실행 과제(A1 …)"}, {"if": "결과 2", "then": "바뀌는 실행 과제"}],
                               "skill": "(선택) 후속 검증을 맡는 연계 스킬 이름 · 없으면 이 칸을 지운다", "pass": [{"label": "인계 항목", "value": "값"}]}]}
    (out / "analysis.template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"해석 입력 → {out / 'brief.md'} · 사실 {len(facts)}개 · 다르게 쓰이는 {LOWER} 후보 {len(D['cands'])}개 → candidates.json · 작성 틀 → analysis.template.json")
    return 0


# ───────────────────────── 해석 검사 — 공통 + 이 스킬의 규칙
def check_analysis(an, D):
    errs, strength = gate.check_common(
        an, facts=D["facts"], cands=D["cands"], targets=targets_of(D), upper=UPPER, lower=LOWER,
        kpi_ids=D["kpi_ids"], total_quality_ok=not D["sparse"], jargon=JARGON)
    if not all(an.get(k) for k in gate.ANALYSIS_KEYS):
        return errs, strength
    need = lambda ok, msg: errs.append(msg) if not ok else None
    plain = gate.plain
    cmap = {k["id"]: k for k in D["cands"]}
    msgs, acts, im = an.get("messages") or [], an.get("actions") or [], an.get("implication") or {}
    claims = [("lede", plain(an["lede"])), ("headings.summary", plain((an.get("headings") or {}).get("summary")))] \
        + [(f"support[{i}]", plain(x)) for i, x in enumerate(an.get("support") or [], 1)] \
        + [(f"messages[{i}].{k}", plain(m.get(k))) for i, m in enumerate(msgs, 1) for k in ("head", "so_what")] \
        + [(f"messages[{i}].points[{j}]", plain(p)) for i, m in enumerate(msgs, 1) for j, p in enumerate(m.get("points") or [], 1)] \
        + [("implication", plain(im.get("html")))] + [(f"{x.get('id')}.{k}", plain(x.get(k))) for x in acts for k in ("title", "why")]
    for w, t in claims:
        for rx, why in ((AS_SALES, "검색 행동을 판매 · 선호 · 사람 수로 쓰지 않는다(검색량 단위는 건)"),
                        (AS_PEOPLE, "함께 쓰임은 연관이지 같은 사람의 취향이 아니다"),
                        (AS_VOICE, "화면 문장은 판매자 · 매체 · AI 개요의 글이다 — 소비자가 한 말로 쓰지 않는다"),
                        (AS_CLAIM, "낱말로 제품의 효능 · 품질을 단정하지 않는다(광고 표현 검토 전 초안)")):
            m = rx.search(t)
            need(not m, f"{w}: «{m.group(0) if m else ''}» — {why}")
        need(not re.search(r"늘고 있|줄고 있|뜨고 있|급상승|상승세|하락세", t), f"{w}: 이 스킬은 월별 추이를 읽지 않는다 — 늘고 준다는 말을 쓰지 않는다")
        need("세그먼트" not in t, f"{w}: 사전으로 묶은 낱말 · 묶음을 «세그먼트»라 부르지 않는다")
    # 후보의 대상 낱말이 메시지에 나와야 한다
    for i, m in enumerate(msgs, 1):
        text = " ".join(plain(x) for x in [m.get("head"), m.get("so_what")] + list(m.get("points") or []))
        for kid in m.get("about") or []:
            k = cmap.get(kid)
            if k:
                names = k["target"].split(" · ")
                need(all(n in text for n in names), f"messages[{i}]: 후보 {kid} 의 대상 «{k['target']}» 이 메시지에 나오지 않는다")
    # 피하는 말을 장점으로 쓰지 않는다
    avoid_words = [w["name"] for w in D["W"] if w["avoid"]]
    advice = [("lede", plain(an["lede"])), ("implication", plain(im.get("html")))] + [(f"messages[{i}].so_what", plain(m.get("so_what"))) for i, m in enumerate(msgs, 1)] \
        + [(f"{x.get('id')}.title", plain(x.get("title"))) for x in acts]
    for w, t in advice:
        for part in re.split(r"(?<=[.])\s+|,\s*|하고\s|이고\s|며\s", t):
            for aw in avoid_words:
                if aw in part and PRAISE.search(part) and not PRAISE_NEG.search(part):
                    need(False, f"{w}: «{aw}» 는 피하는 쓰임이 원하는 쓰임보다 적지 않은 낱말이다 — 장점으로 내세우지 않는다")
    # 화면에만 나온 낱말에 검색량을 붙이지 않는다 · 순위 말은 값과 맞아야 한다
    screen_only = [w["name"] for w in D["W"] if not (num(w["raw"]["query_hits"]) or 0)]
    top = max(D["W"], key=lambda w: w["vol"])["name"] if D["W"] else None
    for w, t in claims:
        for part in re.split(r"(?<=[.])\s+", t):
            for sw in screen_only:
                need(not (f"«{sw}»" in part and "검색량" in part and not re.search(r"없|아니", part)),
                     f"{w}: «{sw}» 는 검색어에 없고 화면 문장에만 나온 낱말이다 — 검색량을 붙이지 않는다")
            if top and re.search(r"검색량이? 가장 (?:큰|크|많)", part):
                named = re.findall(r"«([^»]+)»", part)
                need(not named or top in named[0].split(" · "), f"{w}: 검색량이 가장 큰 낱말은 «{top}» 이다 — 순위 말을 값에 맞춘다")
    # 기준값은 잴 지표의 지금 값이다 — 검색량 · 화면 문장 수를 기준값으로 쓰지 않는다
    for x in acts:
        need(not re.search(r"검색량|화면 문장|검색어 그룹|\{\{", str(x.get("baseline") or "")),
             f"{x.get('id')}.baseline: 기준값은 잴 지표의 지금 값이다 — 검색량 · 화면 문장 수 · 사실 ID 를 적지 않는다(모르면 비운다)")
    # 스킬이 더한 칸의 글 규칙
    for i, x in enumerate(an.get("risks") or [], 1):
        need(gate.POLITE.search(plain(x)), f"risks[{i}]: 본문 문장은 합쇼체(~습니다)로 끝낸다")
    for i, x in enumerate(an.get("next_questions") or [], 1):
        qt = shown(str(x.get("q") or "").replace("**", ""), D["facts"])
        need(gate.POLITE.search(plain(x.get("q"))) and qt.endswith("?"), f"next_questions[{i}].q: 질문은 «~습니까?»로 끝낸다")
        need(len(qt) <= COPY_MAX["question"] and "**" in str(x.get("q")), f"next_questions[{i}].q: 관련 질문 칩처럼 {COPY_MAX['question']}자 이하 · 판단 핵심어를 **굵게** — 받은 {len(qt)}자")
        need(len(x.get("branches") or []) >= 2 and x.get("how") and x.get("cost"), f"next_questions[{i}]: 확인 방법 · 비용 · 결과별 행동 둘 이상")
    # 컨설팅 문체 — 핵심 판단 · 인사이트 길이(사실 ID 를 값으로 바꾼 길이) · 쓰지 않는 말(consulting-voice.md)
    facts = D["facts"]
    th = an.get("thesis")
    if th is not None:
        tt = th.get("text") if isinstance(th, dict) else th
        tx = plain(tt)
        need(tx and gate.POLITE.search(tx), "thesis: 핵심 판단은 합쇼체 결론 한 문장")
        need(len(shown(tt, facts)) <= COPY_MAX["thesis"], f"thesis: 핵심 판단은 {COPY_MAX['thesis']}자 이하 — 받은 {len(shown(tt, facts))}자")
        need(len(re.findall(r"[.?!](?:\s|$)", tx)) <= 1, "thesis: 결론 한 문장 — 두 번째 권고는 실행 과제로")
        need(not HEDGE.search(tx), f"thesis: 단서({(HEDGE.search(tx) or [''])[0]})는 문장에 넣지 않는다 — 꼬리표(tag)로")
        need("—" not in tx and not gate.bare_numbers(tx) and not gate.SCHEDULE.search(tx), "thesis: 줄표 · 사실 목록을 거치지 않은 숫자 · 시기 표현을 쓰지 않는다")
        if isinstance(th, dict):
            need(len(th.get("points") or []) <= 3, "thesis.points 는 셋까지")
    for i, m in enumerate(msgs, 1):
        n = len(shown(m.get("head"), facts))
        need(n <= COPY_MAX["head"], f"messages[{i}].head: 결론 한 문장 {COPY_MAX['head']}자 이하 — 받은 {n}자")
        need(len(m.get("points") or []) <= 3, f"messages[{i}].points: 근거는 셋까지")
        for j, pt in enumerate(m.get("points") or [], 1):
            n = len(shown(pt, facts))
            need(n <= COPY_MAX["point"], f"messages[{i}].points[{j}]: 한 줄 {COPY_MAX['point']}자 이하 — 받은 {n}자")
        n = len(shown(m.get("so_what"), facts))
        need(n <= COPY_MAX["so_what"], f"messages[{i}].so_what: 한 문장 {COPY_MAX['so_what']}자 이하 — 받은 {n}자")
    for x in acts:
        n = len(shown(x.get("title"), facts))
        need(n <= COPY_MAX["task"], f"{x.get('id')}.title: 실행 과제 이름은 행동 명사구 {COPY_MAX['task']}자 이하 — 받은 {n}자")
    strs = []
    walk = lambda o: [walk(v) for v in o.values()] if isinstance(o, dict) else [walk(v) for v in o] if isinstance(o, list) else strs.append(str(o)) if isinstance(o, str) else None   # noqa: E731
    walk({k: v for k, v in an.items() if k != "about"})
    for rx, why in VOCAB:
        hit = next((m.group(0) for t in strs for m in [rx.search(t)] if m), None)
        need(not hit, f"«{hit}» — {why}")
    if D["sparse"]:
        need(all(x.get("target") == UPPER for x in acts), "판정이 «감각어 희소»다 — 낱말 · 묶음을 할 일의 대상으로 쓰지 않는다(target 은 «품목»)")
    return errs, strength


# ───────────────────────── 검토
CRITERIA = gate.criteria(UPPER, LOWER, extra=[
    ("취향 언어", "피하는 말을 장점으로 쓰지 않았는가 · 화면에만 나온 낱말을 검색하는 말처럼 쓰지 않았는가 · 함께 쓰임을 같은 사람의 취향으로, 화면 문장을 소비자가 한 말로 쓰지 않았는가"),
    ("업종 표현", "낱말로 제품의 효능 · 품질을 단정하지 않았는가 · 월별 추이를 읽지 않았는데 늘고 준다고 쓰지 않았는가")])


def cmd_review_task(a):
    D = prepare(a.result, a.ledger)
    f = gate.write_review_task(out_dir(a.result), a.analysis, title=f"{D['kw']} 취향 언어 한 장의 해석", crit=CRITERIA, facts=D["facts"], sections=[
        (f"품목 전체와 다르게 쓰이는 {LOWER} 후보(스크립트 계산)",
         [f"- {k['id']} {k['target']} · {KIND_LABEL[k['kind']]} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "") for k in D["cands"]]
         or ["- 후보 없음"]),
        ("낱말 이름과 실제 표기(낱말 이름은 사전의 대표 낱말 · 표기는 많이 나온 순)",
         [f"- {w['name']}({w['raw']['axis']}): {(w['raw'].get('variants') or '').replace('|', ' · ') or '없음'}"
          + (f" · 낱말이 든 검색어: {w['raw']['top_queries'].replace(' | ', ' · ')}" if w["raw"].get("top_queries") else " · 낱말이 든 검색어 없음") for w in D["W"]]),
        ("판정과 수집 범위", [f"- 판정: «{D['s']['verdict']}» · 수집 범위: «{D['s']['coverage']}»",
                       "- 이 분석은 월별 추이를 읽지 않았다. 검색량은 최근 12개월 합이다."]),
        ("스크립트가 한 장에 붙이는 위험 문장(판정 대상 아님 · 참고)", [f"- {x}" for x in D["risks"]])])
    print(f"검토 과제 → {f} · 쓰지 않은 검토자에게 넘긴다. 판정은 `build_report.py review … --verdict PASS|REVISE --by <검토자>` 로 기록")
    return 0


# ───────────────────────── 핵심 판단 · 경영진 요약(consulting-voice.md §2 · §3)
SIT = {"pair": lambda n, k: f"{q(n)} 같은 검색어 · 문장 동시 출현 {ref_(k + '_CO')}, 함께 쓰인 묶음",
       "avoid": lambda n, k: f"{q(n)} 출현 {ref_(k + '_UNITS')} 중 피하는 쓰임 {ref_(k + '_AVOID')}, 회피 표현 우세",
       "share": lambda n, k: f"{q(n)} 검색량 {ref_(k + '_VOL')}, 취향 낱말 검색량의 {ref_(k + '_VSHARE')} 집중",
       "screen_only": lambda n, k: f"{q(n)} 화면 문장 {ref_(k + '_S')} 출현, 검색어 미출현",
       "query_only": lambda n, k: f"{q(n)} 검색량 {ref_(k + '_VOL')}, 화면 문장 미출현",
       "thin": lambda n, k: f"{q(n)} 검색어 {ref_(k + '_Q')} · 화면 문장 {ref_(k + '_S')}, 판정 보류"}
HYPO_TAG = "가설 기반 파일럿 · 사내 지표 검증"


def make_thesis(an, D):
    """전략적 핵심 판단 — 해석이 쓴 `thesis` 를 옮긴다. 없으면 첫 실행 과제 이름으로 «…부터 진행합니다» 한 문장을 만든다.
    단서는 문장에 넣지 않고 꼬리표로: 희소 판정이거나 답이 가설이면 «가설 기반 파일럿 · 사내 지표 검증»."""
    th = an.get("thesis")
    th = {"text": th} if isinstance(th, str) else dict(th or {})
    if not th.get("text"):
        first = an["actions"][0]
        th["text"] = f"{first['title']}부터 진행합니다."
        if len(shown(th["text"], D["facts"])) > COPY_MAX["thesis"]:
            th["text"] = (f"{D['kw']} 상품 문구 파일럿부터 진행합니다." if first["target"] == UPPER
                          else f"{q(first['target'])} 중심 상품 문구 파일럿부터 진행합니다.")
    if not th.get("tag") and (D["sparse"] or "가설" in gate.plain(an["lede"])):
        th["tag"] = HYPO_TAG
    return {k: th[k] for k in ("text", "tag", "points") if th.get(k)}


def make_exec_summary(an, D, tasks):
    """경영진 요약 세 칸 — 개조식 명사형(«~입니다.»로 끝내지 않는다). 숫자는 사실 ID 로만.
    현황 = 품목 맥락 + 메시지가 가리킨 후보(메시지 순서 · 둘까지) · 우선 실행 과제 = A1 · 순위와 담당 · 확대 기준 · 핵심 리스크 = 한계 명사구."""
    facts, cmap = D["facts"], {k["id"]: k for k in D["cands"]}
    sit = []
    if "C_TASTE" in facts:
        sit.append(f"«{D['kw']}» 검색어 · 화면 문장 {ref_('C_UNITS')} 중 맛 · 감정 표현 포함 {ref_('C_TASTE')}"
                   + (", 감각어 희소 판정" if D["sparse"] else ""))
    seen = set()
    for m in an["messages"]:
        k = next((cmap[x] for x in m["about"] if x in cmap), None)
        if k and k["id"] not in seen and len(sit) < 3:
            seen.add(k["id"])
            w = next((w for w in D["W"] if w["code"] == k["code"]), None)
            mixed = k["kind"] == "share" and w and (num(w["raw"]["want_units"]) or 0) and (num(w["raw"]["avoid_units"]) or 0)
            sit.append(f"{q(k['target'])} 검색량 {ref_(k['code'] + '_VOL')}, 원하는 쓰임 {ref_(k['code'] + '_WANT')} · 피하는 쓰임 {ref_(k['code'] + '_AVOID')} 혼재"
                       if mixed else SIT[k["kind"]](k["target"], k["code"]))
    if tasks:
        t0, x0 = tasks[0], an["actions"][0]
        act = [f"{t0['id']} {t0['title']}", f"{t0['owner'].replace(' · ', ' · 담당 ', 1)}", f"확대 기준: {x0['expand']}"]
    else:
        act = [re.sub(r"\s*\?$", "", x["q"].replace("**", "")).rstrip() + " 검증" for x in D["questions"][:2]]
    risks = ["검색 관심 지표 기준, 판매 · 선호 · 실제 맛 평가 미반영", D["cov_gaejo"], "월별 추이 미분석, 낱말별 증감 판단 불가"]
    return {"situation": sit[:3], "action": act[:3], "risks": risks}


# ───────────────────────── assemble
def cmd_assemble(a):
    D = prepare(a.result, a.ledger)
    an = load(a.analysis)
    errs, strength = check_analysis(an, D)
    if errs:
        print("✗ 해석(analysis.json)을 고친 뒤 다시 조립한다:\n" + "\n".join(f"  - {e}" for e in errs), file=sys.stderr)
        return 1
    rv = gate.review_state(pathlib.Path(a.result).resolve().parent, a.analysis)
    passed = bool(rv and rv["verdict"] == "PASS")
    if a.require_review and not passed:
        print("✗ 쓰지 않은 검토자의 PASS 기록이 없다(해석을 고쳤으면 다시 검토받는다) — `review-task` → 검토 → `review`", file=sys.stderr)
        return 1
    s, kw, o, facts = D["s"], D["kw"], D["o"], D["facts"]
    cmap = {k["id"]: k for k in D["cands"]}
    messages = []
    for i, m in enumerate(an["messages"], 1):
        ks = [cmap[x] for x in m["about"] if x in cmap]
        why = sorted({k["why_weak"] for k in ks if k["why_weak"]})
        note = (" · ".join(why) if why else "사전 규칙으로 분류한 값") if ks else ("품목 합계 기준 · 감각어 희소 판정" if D["sparse"] else "품목 합계 기준 · 사전 규칙으로 분류한 값")
        messages.append({"type": "message", "id": f"M{i}", "head": m["head"], "points": m["points"], "so_what": m["so_what"],
                         "strength": strength[i], "note": note})
    tasks = []
    for i, x in enumerate(an["actions"], 1):
        base = str(x.get("baseline") or "").strip()   # 잴 지표의 지금 값 — 검색 자료에는 없으므로 해석이 주지 않으면 비운다(렌더러가 «사내 지표 입력»으로 표시)
        tasks.append({"id": x["id"], "title": x["title"], "owner": f"{i}순위 · {x.get('owner') or OWNER}", "why": x["why"],
                      "kpi": {"metric": x["metric"], **({"baseline": base} if base else {}), "rule": f"확대: {x['expand']} · 중단: {x['stop']}"}})
    first = an["actions"][0]
    thesis, exec_summary = make_thesis(an, D), make_exec_summary(an, D, tasks)
    th_text = thesis["text"]
    slide = th_text if len(shown(th_text, facts)) <= COPY_MAX["slide_title"] else None
    first_c = next((cmap[x] for m in an["messages"] for x in m["about"] if x in cmap), None)
    focus = [] if D["sparse"] or not first_c else first_c["target"].split(" · ")
    summary = [D["fig1"]] + ([D["fig2"]] if D["fig2"] else []) + messages + [
        {"type": "implication", "html": an["implication"]["html"], "unreviewed": an["implication"].get("unreviewed") or []},
        {"type": "tasks", "items": tasks},
        {"type": "risks", "items": D["risks"] + [x for x in an.get("risks") or [] if str(x).strip()]},
        {"type": "next", "steps": [" → ".join(f"{x['id']} {x['title']}" for x in an["actions"])],
         "questions": D["questions"] + list(an.get("next_questions") or [])}]
    span, sc = D["span"], s["serp_collected_at"]
    w_all = ("word", "axis", "variants", "units", "query_volume_lo", "query_volume_hi", "serp_exposure_lo", "avoid_share", "tribe")
    appendix = [
        {"type": "table", "caption": "분석 기준", "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
         "rows": [
             {"k": '분석 범위', "v": '검색어 그룹과 검색결과 화면 문장'},
             {"k": '화면 자료', "v": f"검색결과 화면 호출({span(D['serp_ids'])})의 저장본"},
             {"k": '수집 범위', "v": {"보류": "조회 한도에 도달한 연관 검색어 호출 있음 · 판정 보류", "수렴": "수집 회차별 새 검색어 비중이 기준 아래 · 수렴", "미판정": "미판정"}[s["coverage_status"]]},
             {"k": '분류 기준', "v": '사전의 대표 낱말과 표기 변형 · 어절 첫머리에서 시작하는 일치만 집계'},
             {"k": '피하는 쓰임 판정', "v": '같은 어절과 앞뒤 어절의 부정 표지(«없는 · 덜한 · 안»)로 판정'},
             {"k": '경계 의심 적중', "v": '같은 어절에 조사 · 어미가 아닌 글자가 이어지는 적중 · 고유명사나 더 긴 낱말 속 일치 가능'},
             {"k": '검색량 하한 · 상한', "v": '하한은 검색어 그룹별 최대 검색량의 합 · 상한은 그룹별 검색량 전체의 합'},
             {"k": '판정 기준 (가정) · 함께 쓰임', "v": '함께 쓰인 묶음에 든 낱말'},
             {"k": '판정 기준 (가정) · 피하는 말', "v": '피하는 쓰임이 기준 이상이고 원하는 쓰임 이상인 낱말'},
             {"k": '판정 기준 (가정) · 검색량 치우침', "v": '낱말별 검색량 합에서 기준 비중 이상인 낱말'},
             {"k": '판정 기준 (가정) · 화면에만 출현', "v": '검색어에는 없고 화면 문장이 기준 이상인 낱말'},
             {"k": '판정 기준 (가정) · 검색어에만 출현', "v": '화면 문장에는 없고 검색량이 기준 이상인 낱말'},
             {"k": '근거 강도', "v": '낱말이 든 검색어 · 화면 문장이 기준 미만이면 «낮음»'},
             {"k": '작성 분담', "v": '숫자와 후보는 스크립트 계산 · 메시지와 실행 과제 문장은 분석가 해석으로 작성 · 문장을 쓰지 않은 검토자 판정'},
             {"k": '사용 크레딧', "v": '이번 산출물의 호출 비용 합'}]},
        {"type": "paragraph", "html": f"분석 범위는 검색어 그룹 {ref_('C_Q')}와 화면 문장 {ref_('C_S')}입니다. "
                                      f"판정 기준값은 피하는 쓰임 {ref_('TH_AVOID')} · 검색량 비중 {ref_('TH_SHARE')} · 화면 문장 {ref_('TH_SCREEN')}입니다 [가정]. "
                                      f"검색어에만 출현 기준은 검색량 {ref_('TH_QONLY')}, 근거 강도 기준은 {ref_('TH_UNITS')}입니다 [가정]. "
                                      f"경계 의심 적중은 {ref_('C_SUSPECT_N')}이고, 이번 산출물 소진은 {ref_('C_COST')}입니다."},
        gate.review_table(rv),
        {"type": "details", "summary": "수집 범위 · 연관 검색어 호출별 조회 한도와 반환 수", "blocks": [
            {"type": "table", "caption": "호출별 조회 한도 · 반환 수",
             "columns": [{"key": k, "label": lb} for k, lb in (("round", "회차"), ("file", "파일"), ("seeds", "분석 키워드"),
                                                              ("limit", "조회 한도"), ("returned", "반환 수"), ("truncated", "조회 한도 도달"))],
             "rows": [{**c, "limit": num(c["limit"]), "returned": num(c["returned"])} for c in D["coll"]],
             "meta": {"title": "호출별 조회 한도 · 반환 수", "takeaway": "조회 한도에 도달한 호출이 하나라도 있으면 수집 범위 판정 보류",
                      "period": "이번 수집", "unit": "개", "method": "연관 검색어 호출마다 조회 한도와 반환 수 대조 · 반환 수가 조회 한도 이상이면 조회 한도 도달",
                      "source": f"{o['collection']} · {span(D['if_ids'])}", "limits": "조회 한도가 기록되지 않은 호출은 도달 여부 미확인"}}]},
        {"type": "details", "summary": "전체 낱말", "blocks": [
            {"type": "table", "caption": "전체 낱말", "columns": [{"key": k, "label": D["w_lab"].get(k, k)} for k in w_all],
             "rows": [D["wrow"](w["raw"], w_all) for w in D["W"]],
             "meta": {"title": "전체 낱말", "takeaway": "사전에 걸린 모든 낱말", "period": "최근 12개월 검색량 · 검색결과 화면 저장 스냅샷",
                      "unit": "건 · 개", "method": "겹치는 일치는 긴 쪽 우선 · 부정 표지 규칙 · 검색어 그룹 하한/상한",
                      "source": o["words"], "limits": "사전 밖 표현은 빠짐"}}]},
        {"type": "details", "summary": "근거 문장과 출처 주소 · 제3자 웹 문구(데이터로만 읽음)", "blocks": [
            {"type": "table", "caption": "근거 문장", "columns": [{"key": k, "label": lb} for k, lb in
                                                              (("word", "낱말"), ("polarity", "쓰임"), ("source", "출처 구분"),
                                                               ("serp_keyword", "화면 검색어"), ("text", "문장"), ("url", "주소"))],
             "rows": [{k: ("화면 문장" if k == "source" and e[k].startswith("SERP") else undash(e[k]) if k == "text" else e[k]) for k in ("word", "polarity", "source", "serp_keyword", "text", "url")} for e in D["evid"]],
             "meta": {"title": "근거 문장", "takeaway": "낱말마다 앞의 몇 문장만 표시", "period": "검색결과 화면 저장 스냅샷",
                      "unit": "문장", "method": "낱말별 처음 나온 문장", "source": o["evidence"],
                      "limits": "화면 문구는 판매자 · 매체 · AI 개요가 쓴 글 · 소비자 발화로 단정하지 않음"}}]},
    ]
    report = {
        "meta": {"title": f"{kw} 취향 언어 · 문구에 쓸 낱말과 피할 낱말",
                 "subtitle": (f"{a.subtitle_note} · " if a.subtitle_note else "") + f"연관 검색어 · 검색결과 화면 문구 · {s['gl']}",
                 "skill": "find-taste-words", "version": skill_version(), "layout": "consulting",
                 "unit": UPPER, "exhibit_level": f"{LOWER}(낱말 · 함께 쓰인 묶음)", "review": rv["verdict"] if rv else "none",
                 **({"slide_title": slide} if slide else {}), **({"focus": focus} if focus else {})},
        "boundary": f"{kw}의 연관 검색어와 상위 검색어 검색결과 화면 문구에서 맛 · 감정 낱말을 찾았습니다. "
                    "낱말은 검색어 그룹과 화면 문장마다 한 번씩 셌습니다. "
                    "비중의 분모는 분석한 검색어 그룹과 화면 문장 전체입니다. "
                    "실제 맛 · 사용 경험 · 구매와 화면 밖 리뷰는 이 자료로 알 수 없습니다." + gate.draft_note(rv),
        "thesis": thesis,
        "exec_summary": exec_summary,
        "lede_html": f"{an['lede']}<br><b>먼저 할 일</b> {first['id']} · {first['title']}",
        "support": an["support"],
        "kpis": [{"fact": f, "label": lab} for f, lab in (("C_DENS", "맛 · 감정 표현 포함 비중"), ("C_TASTE", "맛 · 감정 표현 포함 문장 수"),
                                                         ("C_WORDS", "분석 취향 낱말 수"), ("C_PAIRS", "함께 쓰인 낱말 묶음 수"),
                                                         ("C_UNITS", "분석 검색어 · 화면 문장 수")) if f in D["kpi_ids"]],
        "scope": {"collected_at": s.get("queried_at") or "미기재", "latest_month": "기준월 미사용 · 최근 12개월 검색량 합계",
                  "gl": s["gl"],
                  "selection": "분석 키워드 · 맛 · 향 표지어 키워드의 연관 검색어 · 검색량 상위와 감각어 포함 상위 검색어의 화면 문구",
                  "missing": ("검색량 없는 화면 검색어: " + ", ".join(s["serp_keywords_without_volume"]))
                             if s["serp_keywords_without_volume"] else "검색량 미반환 검색어 없음 · 결측은 0으로 채우지 않음",
                  "excluded": f"같은 검색 중복 행 · 분석 범위 밖 검색어 · 이미지 · 동영상 등 짧은 화면 블록 · 품목어({', '.join(s['params']['heads'])})",
                  "windows": {"검색량": "최근 12개월 검색량",
                              "검색결과 화면 스냅샷": (sc[0][:10] + (" ~ " + sc[-1][:10] if len(sc) > 1 else "")) if sc else "수집 시각 없음"}},
        "facts": facts,
        "provenance": {"calls": [{**c, "params": screen_params(c.get("params")), "step": STEP_LABEL.get(c.get("step"), c.get("step"))} for c in D["calls"]], "currency": D["led"].get("currency", "크레딧"),
                       **({"estimate": D["led"]["estimate"]} if D["led"].get("estimate") is not None else {})},
        "sections": [
            {"kind": "summary", "title": an["headings"]["summary"], "blocks": summary},
            {"kind": "structure", "fold": True, "title": f"낱말별 크기 · 함께 쓰인 묶음 · 다르게 쓰이는 {LOWER} 후보",
             "blocks": [D["table_words"], D["table_tribes"]] + ([D["table_cand"]] if D["cands"] else [])},
            {"kind": "appendix", "fold": True, "title": "분석 기준 · 검토 기록 · 근거 문장", "blocks": appendix}],
    }
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report.json — 사실 {len(facts)}개 · 메시지 {len(messages)}개 · 할 일 {len(tasks)}개 · 호출 {len(D['calls'])}건 · 소진 {facts['C_COST']['value']:,} · "
          f"독립 검토 {'통과' if passed else '기록 없음(초안 표시)' if not rv else rv['verdict']} → {a.out}")
    print(f"다음: python3 scripts/render_report.py {a.out} -o report.html")
    return 0


def main():
    utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, analysis=False):
        p.add_argument("result", help="taste_summary_<키워드>.json (taste_words.py 의 저장 결과 — 같은 폴더의 CSV 를 함께 읽는다)")
        p.add_argument("--ledger", required=True, help="호출 원장(taste_ledger.py)")
        if analysis:
            p.add_argument("--analysis", required=True)
        return p
    common(sub.add_parser("brief", help="해석 입력 · 사실 · 후보 · 작성 틀 → 결과 파일 옆 out/"))
    gate.add_review_args(sub, common)
    p = common(sub.add_parser("assemble", help="해석 검사 + report.json"), True)
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--subtitle-note", default="", help="부제 앞에 붙일 표시 — 예: «실측 예시 · 조회일 2026-12-08»")
    p.add_argument("--require-review", action="store_true", help="쓰지 않은 검토자의 PASS 기록이 없으면 조립하지 않는다")
    a = ap.parse_args()
    return {"brief": cmd_brief, "review-task": cmd_review_task, "review": gate.cmd_review, "review-cycle": gate.cmd_review_cycle, "assemble": cmd_assemble}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
