#!/usr/bin/env python3
"""report.json 조립 — find-taste-words STEP 8 · 컨설팅 한 장(layout consulting).

taste_words.py의 저장 계산 결과(taste_summary_*.json · taste_words_*.csv · taste_tribes_*.csv ·
taste_collection_*.csv · taste_evidence_*.csv)와 호출 원장(taste_ledger.py)만 읽는다. 숫자를 새로 만들지 않는다.
  · 사실 목록(facts)은 위 파일의 값에서 만들고, 문구의 숫자는 {{F…}}로만 부른다
  · provenance.calls 는 원장을 그대로 옮긴다 — 손으로 적지 않는다
  · 판정이 «감각어 희소»(또는 함께 쓰인 묶음 없음)이면 묶음을 결론으로 쓰지 않고 선택 기준 언어로 돌린다
  · 한 장(요약 섹션): 답(결론 + 먼저 할 일) → 핵심 그림(낱말별 검색량 막대 · 원함/피함 표시) → 메시지 2~3 → 의미 → 권고 → 위험 · 다음.
    문장은 틀 문장이다 — «가장 큰» · «하나다» · «몰려 있다» 같은 말은 값에서 조건으로 고른다

    python3 scripts/build_report.py --summary taste_summary_커피원두.json --ledger calls_ledger.json -o report.json
    python3 scripts/render_report.py report.json -o report.html
"""
import argparse, csv, json, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from taste_words import utf8_console  # noqa: E402


def skill_version():
    """판 번호의 정본은 SKILL.md frontmatter 다."""
    f = HERE.parent / "SKILL.md"
    m = re.search(r'^\s*version:\s*"?([\w.]+)"?', f.read_text(encoding="utf-8"), re.M) if f.is_file() else None
    return m.group(1) if m else "0"


def rows(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig"))) if p.is_file() else []


def num(v):
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def josa(word, pair):
    """낱말 끝 받침으로 조사를 고른다 — pair 는 («은», «는») 처럼 (받침 있음, 없음)."""
    ch = str(word)[-1:] or "가"
    if not ("가" <= ch <= "힣"):
        return pair[1]
    jong = (ord(ch) - 0xAC00) % 28
    if pair == ("으로", "로") and jong == 8:
        return "로"
    return pair[0] if jong else pair[1]


def q(w, pair=None):
    return f"«{w}»" + (josa(w, pair) if pair else "")


def strength(n):
    """근거 강도 — 낱말이 든 검색어 · 화면 문장 수로만 정한다 [가정]."""
    return "높음" if n >= 50 else "중간" if n >= 15 else "낮음"


def main():
    utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--top-words", type=int, default=10)
    ap.add_argument("--subtitle-note", default="", help="부제 앞에 붙일 표시 — 견본은 «합성 픽스처 예시(assets/fixtures) — 실제 시장 값이 아니다»")
    ap.add_argument("-o", "--out", default="report.json")
    a = ap.parse_args()

    sp = pathlib.Path(a.summary)
    s = json.loads(sp.read_text(encoding="utf-8"))
    d = sp.parent
    o = s["outputs"]
    words, tribes = rows(d / o["words"]), rows(d / o["tribes"])
    coll, evid = rows(d / o["collection"]), rows(d / o["evidence"])
    led = json.loads(pathlib.Path(a.ledger).read_text(encoding="utf-8"))
    calls = led.get("calls") or []
    cids = [c["id"] for c in calls]
    if_ids = [c["id"] for c in calls if c["tool"] == "intent_finder"]
    ki_ids = [c["id"] for c in calls if c["tool"] == "keyword_info"]
    serp_ids = [c["id"] for c in calls if c["tool"] == "serp"]
    span = lambda ids: (ids[0] + (f"–{ids[-1]}" if len(ids) > 1 else "")) if ids else "원장"   # noqa: E731
    kw, sumf = s["keyword"], sp.name
    sparse = s["verdict"].startswith("감각어 희소")
    groups = [t for t in tribes if t["status"] == "묶음"]
    top = max(groups, key=lambda t: (num(t["query_volume_lo"]) or 0, num(t["units"]) or 0)) if groups else None
    settled = bool(top) and not sparse                       # 묶음을 결론으로 쓰는가
    tw_names = top["words"].split(" · ") if top else []
    vol = lambda w: num(w["query_volume_lo"]) or 0          # noqa: E731
    avoid = sorted((w for w in words if num(w["avoid_units"]) and num(w["avoid_units"]) >= num(w["want_units"])),
                   key=lambda w: (-num(w["avoid_units"]), w["word"]))
    avoid_set = {w["word"] for w in avoid}
    av = next((w for w in avoid if w["word"] not in tw_names), None)       # 결론에 쓰는 피하는 말 — 묶음 밖에서
    tname = {t["tribe"]: (t["words"] if t["status"] == "묶음" else "단독") for t in tribes}
    tribe_label = lambda tid: tname.get(tid, tid if not str(tid).startswith("T") else "단독")   # noqa: E731

    F = {}

    def fact(fid, value, unit, label, source, calc):
        F[fid] = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc}
        return "{{%s}}" % fid

    f_q = fact("F1", s["n_query_groups"], "개", "[실제 데이터]", f"{span(ki_ids)} · {sumf}",
               "검색어 그룹 수 — 같은 검색의 표기 중복 · 경계 밖 제외")
    f_s = fact("F2", s["n_serp_units"], "개", "[실제 데이터]", f"{span(serp_ids)} · {sumf}",
               "검색결과 화면 문구를 문장으로 자르고 같은 문장을 한 번만 센 수")
    f_dens = fact("F3", round(s["taste_density"] * 100, 1), "%", "[추정]", sumf,
                  "감각어 · 감정어가 하나 이상 든 검색어 그룹 · 화면 문장 ÷ 전체 (사전 매칭)")
    f_w = fact("F4", s["n_words"], "개", "[추정]", sumf, "사전에 걸린 대표 낱말 수(표기 변형은 한 낱말)")
    f_t = fact("F5", s["n_tribes"], "개", "[추정]", sumf, "구성 낱말 2개 이상인 함께 쓰임 묶음 수")
    fact("F6", len(s["serp_keywords"]), "개", "[실제 데이터]", span(serp_ids), "검색결과 화면을 조회한 검색어 수(게이트 통과)")
    f_tr = fact("F7", s["n_truncated_calls"], "건", "[실제 데이터]", f"{span(if_ids)} · {o['collection']}",
                "연관 검색어 호출 중 받은 수가 요청 수에 닿은 호출(더 있을 수 있다)")
    f_cost = fact("F8", sum(c.get("cost") or 0 for c in calls), "크레딧", "[실제 데이터]", span(cids),
                  "호출 원장 cost_detail.total_cost 합")
    f_sus = fact("F15", round(s.get("boundary_suspect_share", 0) * 100, 1), "%", "[추정]", sumf,
                 "낱말 적중 중 매칭 뒤 같은 어절에 조사 · 어미가 아닌 글자가 이어지는 것(더 긴 낱말 속 앞부분 일치 의심)의 비중")
    screen_only = [w["word"] for w in words if vol(w) == 0 and (num(w["serp_units"]) or 0) > 0]
    f_so = fact("F18", len(screen_only), "개", "[추정]", o["words"], "검색어에는 없고 검색결과 화면 문장에만 나온 낱말 수")
    if top:
        tlo, thi = num(top["query_volume_lo"]), num(top["query_volume_hi"])
        f_tlo = fact("F9", tlo, "건", "[추정]", o["tribes"],
                     f"«{top['words']}» 구성 낱말이 든 검색어 그룹 검색량 합 — 그룹 최댓값 기준(하한)")
        f_thi = fact("F10", thi, "건", "[추정]", o["tribes"], f"«{top['words']}» 같은 검색어 그룹의 그룹 합 기준(상한)")
        f_tu = fact("F11", num(top["units"]), "개", "[추정]", o["tribes"], f"«{top['words']}» 구성 낱말이 든 검색어 그룹 · 화면 문장 수")
        f_coh = fact("F12", num(top["cohesion"]), "", "[추정]", o["tribes"],
                     f"«{top['words']}» 구성 낱말 쌍이 같은 문장에 함께 나온 정도의 평균(0~1 · 자카드)")
        anyw = " 또는 ".join(q(n) for n in tw_names)                # 묶음 검색량은 구성 낱말 중 하나라도 든 검색어의 합
        tvol = f_tlo if tlo == thi else f"{f_tlo} ~ {f_thi}(표기 변형을 따로 센 상한)"
        byw = {w["word"]: w for w in words}
        tws = [byw[n] for n in tw_names if n in byw][:3]
        wf = {w["word"]: fact(f"F{19 + i}", vol(w), "건", "[실제 데이터]", o["words"],
                              f"{q(w['word'], ('이', '가'))} 든 검색어 그룹 검색량 합(그룹 최댓값 기준 · 하한)") for i, w in enumerate(tws)}
    if av:
        f_av = fact("F13", num(av["avoid_units"]), "개", "[추정]", o["words"],
                    f"«{av['word']}» 뒤 · 앞에 부정 표지(없는 · 덜한 · 안)가 붙은 검색어 그룹 · 화면 문장 수")
        f_avs = fact("F14", round(num(av["avoid_share"]) * 100, 1), "%", "[추정]", o["words"], f"«{av['word']}» 피하는 말로 쓰인 수 ÷ 나온 수")
        f_avu = fact("F16", num(av["units"]), "개", "[추정]", o["words"], f"{q(av['word'], ('이', '가'))} 나온 검색어 그룹 · 화면 문장 수")
        f_avv = fact("F17", vol(av), "건", "[실제 데이터]", o["words"], f"{q(av['word'], ('이', '가'))} 든 검색어 그룹 검색량 합(하한)")

    cov_word = s["coverage_status"]
    cov_risk = {"보류": f"수집 범위는 보류다 — 연관 검색어 호출 {f_tr}이 받을 수 있는 최대치까지 돌아와 검색어가 더 있을 수 있다",
                "수렴": "수집 범위는 라운드마다 새로 더해지는 검색어 기준으로 수렴했다(최대치까지 돌아온 호출 없음)",
                "미판정": "수집 범위는 판정하지 않았다 — 라운드마다 새로 더해지는 검색어 곡선을 돌리지 않았다"}[cov_word]

    # ── 핵심 그림 — 낱말별 검색량(원함 · 피함 표시)
    chart_words = sorted((w for w in words if vol(w) > 0), key=lambda w: (-vol(w), w["word"]))[: a.top_words]
    mark = lambda w: f"{w['word']} · {'피함' if w['word'] in avoid_set else '원함'}"   # noqa: E731
    lead = chart_words[0]["word"] if chart_words else None
    av_in_chart = av and any(w["word"] == av["word"] for w in chart_words)
    take = (f"검색량이 가장 큰 낱말은 {q(lead, ('이다', '다'))}." if lead else "검색어에 직접 들어간 감각어가 없다.") + \
        (f" {q(av['word'], ('은', '는'))} 원하는 말보다 피하는 말로 더 자주 쓰였다 — 막대 이름에 «피함»으로 표시했다." if av_in_chart else "") + \
        " 화면 문장에만 나온 말은 막대가 없다."
    exhibit = {"type": "chart", "chart": "bar",
               "meta": {"title": "낱말별 검색량 — 원하는 말과 피하는 말", "takeaway": take,
                        "period": "최신 12개월 합", "unit": "건",
                        "method": "낱말이 든 검색어 그룹의 그룹 최댓값 합(하한) · «피함»은 «없는 · 덜한» 같은 부정 표지가 붙은 쓰임이 원하는 쓰임보다 적지 않은 낱말",
                        "source": o["words"], "limits": "표기 변형이 다른 검색이면 상한까지 클 수 있다 · 검색량은 맛 평가나 구매가 아니다"},
               "data": {"labels": [mark(w) for w in chart_words], "values": [vol(w) for w in chart_words], "value_unit": "건"}}

    # ── 메시지 · 의미 · 권고 · 위험 · 다음
    msgs = []
    if settled:
        pts = [f"{anyw}{josa(tw_names[-1], ('이', '가'))} 든 검색어 검색량 {tvol}",
               f"구성 낱말이 든 검색어 · 화면 문장 {f_tu}",
               "낱말별 검색량 — " + " · ".join(f"{q(n)} {wf[n]}" for n in wf)]
        if len(groups) > 1:
            pts.append(f"함께 쓰인 묶음 {f_t} 가운데 검색량이 가장 크다")
        vs = sorted((vol(w), w["word"]) for w in tws)
        if len(vs) >= 2 and vs[-1][0] >= 3 * max(vs[0][0], 1):
            so = (f"검색량은 {q(vs[-1][1])}에 몰려 있고 {q(vs[0][1], ('은', '는'))} 같은 문장에 붙어 그 맛을 풀어 주는 말로 나온다 — "
                  "두 낱말을 한 문구로 묶어 시험할 만하다 (가설)")
        else:
            so = "구성 낱말은 검색량도 비슷하고 같은 문장에 함께 나온다 — 한 문구로 묶어 시험할 만하다 (가설)"
        msgs.append({"head": f"{q(top['words'], ('이', '가'))} 함께 쓰이는 짝이다" + (" — 함께 쓰인 묶음은 이것 하나다" if len(groups) == 1 else ""),
                     "points": pts, "so_what": so, "strength": strength(num(top["units"]) or 0),
                     "note": f"함께 쓰인 정도 {f_coh} · 함께 쓰임은 연관이지 같은 사람의 취향이 아니다"})
    if av:
        pts = [f"{q(av['word'], ('이', '가'))} 든 검색어 검색량 {f_avv}",
               f"{q(av['word'], ('이', '가'))} 나온 검색어 · 화면 문장 {f_avu} 가운데 «없는 · 덜한» 같은 말이 붙은 것 {f_avs}(수로는 {f_av})"]
        more = [w["word"] for w in avoid if w["word"] != av["word"]][:3]
        if more:
            pts.append("같은 모양의 낱말 — " + " · ".join(q(m) for m in more) + "(피하는 쓰임이 원하는 쓰임보다 적지 않다)")
        msgs.append({"head": f"{q(av['word'], ('은', '는'))} 원하는 맛이 아니라 피하는 맛으로 더 자주 쓰인다",
                     "points": pts,
                     "so_what": f"{q(av['word'], ('을', '를'))} 장점으로 내세우면 소비자가 쓰는 말과 반대가 된다 — 쓰려면 «{av['word']} 없는 · 덜한»처럼 피하는 쪽으로 말한다 (해석)",
                     "strength": strength(num(av["units"]) or 0), "note": "피하는 말 판정은 사전의 부정 표지 규칙이다 · 나온 수가 작으면 비중이 크게 흔들린다"})
    dense = s["taste_density"] >= 0.3
    pts = [f"검색어 · 화면 문장 가운데 맛 · 감정 낱말이 든 비중 {f_dens}", f"사전에 걸린 낱말 {f_w}"]
    if screen_only:
        pts.append(f"검색어에는 없고 화면 문장에만 나온 낱말 {f_so} — " + " · ".join(q(x) for x in screen_only[:4]))
    if not settled:
        pts.append(f"함께 쓰인 묶음 {f_t}")
    if settled or dense:
        msgs.append({"head": "맛의 말로 찾는 카테고리다 — 낱말이 검색어 자체에 들어 있다" if (dense and chart_words) else "맛의 말은 검색의 일부다",
                     "points": pts,
                     "so_what": ("맛 낱말을 광고 키워드 · 상세 페이지 문구로 바로 옮길 수 있다 · 화면 문장에만 나온 말은 판매자 · 매체 문구일 수 있어 뒤로 미룬다 (해석)"
                                 if chart_words else "맛 낱말은 화면 문장에만 있다 — 판매자 · 매체 문구일 수 있어 검색 문구의 근거로 약하다 (해석)"),
                     "strength": strength(s["n_units"]), "note": f"사전 규칙 분류 · 경계 의심 적중 {f_sus}"})
    else:
        msgs.append({"head": "감각 낱말이 든 검색어 · 화면 문장은 적다 — 맛의 말로 고르는 카테고리로 보이지 않는다",
                     "points": pts,
                     "so_what": "이 카테고리는 감각보다 조건 · 가격 · 절차의 말로 고르는 것으로 보인다 — 취향 문구보다 선택 기준 문구가 먼저다 (해석)",
                     "strength": strength(s["n_units"]), "note": f"사전 규칙 분류 · 경계 의심 적중 {f_sus}"})
        if len(msgs) < 2:
            msgs.append({"head": "사전이 이 카테고리의 말을 못 담았을 수 있다",
                         "points": [f"사전에 걸린 낱말 {f_w}", f"검색어에는 없고 화면 문장에만 나온 낱말 {f_so}"],
                         "so_what": "사전 밖 후보를 보고 보강하면 판정이 바뀔 수 있다 — 판정은 잠정이다 (가설)",
                         "strength": "낮음", "note": "사전 밖 표현은 세지 않는다"})
    for k, m in enumerate(msgs, 1):
        m["id"] = f"M{k}"

    tasks, acts = [], []
    if settled:
        tt = top["words"]
        tasks.append({"id": "A1", "title": f"{q(tt)} 문구 시안을 현행 문구와 나란히 낸다", "owner": "1순위 · 마케터 · 상품기획자",
                      "why": f"{anyw}{josa(tw_names[-1], ('이', '가'))} 든 검색어 검색량 {f_tlo} — 함께 쓰인 묶음" + (" 가운데 가장 크다" if len(groups) > 1 else "은 이것 하나다"),
                      "kpi": {"metric": "상세 페이지 첫 화면 · 검색 광고의 클릭률 · 전환율(시안 대 현행)", "baseline": "",
                              "rule": "시안이 높고 리뷰에도 같은 낱말이 나오면 확대 · 차이가 없으면 둘째 낱말로 바꾼다"},
                      "lines": [{"label": "무엇을", "html": "상세 페이지 첫 화면 · 검색 광고 문구 시안 두 벌(묶음 낱말 / 현행)", "more": True}]})
        acts.append({"type": "action", "id": "A1", "evidence": ["F9", "F10", "F12"],
                     "hypothesis": f"[가정] {q(tt)} 낱말로 쓴 제품 문구가 지금 문구보다 상세 페이지 첫 화면에서 더 오래 읽힌다",
                     "deliverable": "상세 페이지 첫 화면 · 검색 광고 문구 시안 두 벌(묶음 낱말 사용 / 현행)",
                     "owner_role": "마케터 · 상품기획자", "internal_data": "상세 페이지 체류 · 클릭률 · 전환율, 리뷰 원문의 같은 낱말 빈도",
                     "criteria": {"expand": "묶음 낱말 시안의 클릭률 · 전환율이 현행보다 높고 리뷰에도 같은 낱말이 나온다",
                                  "revise": "차이가 없으면 둘째 묶음 낱말로 바꿔 다시 시험한다",
                                  "stop": "회피 낱말이 리뷰 불만과 겹치면 그 낱말을 쓰지 않는다"}})
        if av:
            aw = av["word"]
            tasks.append({"id": "A2", "title": f"지금 문구에서 {q(aw, ('을', '를'))} 장점으로 쓴 곳을 피하는 표현으로 바꾼다",
                          "owner": "2순위 · 마케터",
                          "why": f"{q(aw, ('이', '가'))} 나온 검색어 · 화면 문장 가운데 «없는 · 덜한»이 붙은 비중 {f_avs}",
                          "kpi": {"metric": "바꾼 문구의 클릭률 · 리뷰의 같은 낱말 불만 언급", "baseline": "",
                                  "rule": "클릭률이 떨어지지 않으면 다른 문구에도 넓힌다 · 떨어지면 원래 문구로 돌린다"},
                          "lines": [{"label": "무엇을", "html": f"{q(aw, ('이', '가'))} 들어간 상세 페이지 · 광고 문구 목록과 바꾼 문안", "more": True}]})
            acts.append({"type": "action", "id": "A2", "evidence": ["F13", "F14", "F16"],
                         "hypothesis": f"[가정] {q(aw, ('을', '를'))} 장점으로 쓴 문구는 그 맛을 피하려는 검색과 어긋난다",
                         "deliverable": f"{q(aw, ('이', '가'))} 들어간 문구 목록과 «{aw} 없는 · 덜한» 쪽으로 바꾼 문안",
                         "owner_role": "마케터", "internal_data": "문구별 클릭률, 리뷰 원문의 같은 낱말 불만 언급",
                         "criteria": {"expand": "바꾼 문구의 클릭률이 떨어지지 않고 리뷰 불만 언급이 늘지 않는다",
                                      "revise": "제품이 실제로 그 맛이 강하면 피하는 표현 대신 맛 설명을 바꾼다",
                                      "stop": "바꾼 문구의 클릭률이 떨어지면 원래 문구로 돌린다"}})
    else:
        tasks.append({"id": "A1", "title": "감각 낱말 대신 선택 기준 말로 메시지 초안을 쓴다", "owner": "1순위 · 상품기획자 · 마케터",
                      "why": f"맛 · 감정 낱말이 든 비중 {f_dens} · 함께 쓰인 묶음 {f_t}",
                      "kpi": {"metric": "문의 유형 · 리뷰 원문의 선택 기준 언급", "baseline": "",
                              "rule": "리뷰에서도 감각 표현이 반복되면 사전을 보강해 다시 돌린다 · 거의 없으면 취향 문구 작업을 접는다"},
                      "lines": [{"label": "무엇을", "html": "구매 기준 언어 점검 — 기능 · 속성 · 불편과 검색 의도 결과와 대조한 메시지 초안", "more": True}]})
        acts.append({"type": "action", "id": "A1", "evidence": ["F3", "F4"],
                     "hypothesis": "[가정] 이 카테고리의 선택 언어는 감각이 아니라 조건 · 절차 · 신뢰다",
                     "deliverable": "구매 기준 언어 점검 — find-customer-needs(기능·속성·불편) · decode-search-intent(의도 층) 결과와 대조한 메시지 초안",
                     "owner_role": "상품기획자 · 마케터", "internal_data": "상담 · 리뷰 원문의 감정 표현, 문의 유형",
                     "criteria": {"expand": "리뷰 원문에서 감각 · 감정 표현이 반복되면 사전을 보강해 이 스킬을 다시 돌린다",
                                  "revise": "사전 밖 후보에 감각어가 많으면 사전을 고친 뒤 재집계(0크레딧)",
                                  "stop": "리뷰에서도 감각 언어가 거의 없으면 취향 메시지 작업을 접는다"}})

    if settled:
        impl = (f"{q(top['words'])} 낱말로 쓴 상세 페이지 첫 화면 · 검색 광고 문구를 현행 문구와 나란히 시험하고"
                + (f", {q(av['word'], ('은', '는'))} 장점이 아니라 «{av['word']} 없는 · 덜한»처럼 피하는 쪽으로만 쓰기를 권함" if av else "하기를 권함"))
    else:
        impl = "취향 낱말로 문구를 정하지 말고, 구매 조건 · 가격 · 절차의 말로 메시지를 먼저 정하기를 권함"
    unrev = ["제품의 실제 맛 · 특성과 문구가 맞는지", "광고 표현 검토", "시안 제작 비용", "자사 리뷰 원문의 같은 낱말"]
    risks = ["검색은 구매나 실제 맛 평가가 아니다 — 검색량을 판매 · 선호 비율 · 사람 수로 읽지 않는다",
             "함께 쓰임은 연관이지 같은 사람의 취향이 아니다 · 화면 문장은 판매자 · 매체 · AI 개요가 쓴 문구일 수 있다",
             cov_risk,
             f"사전 규칙 분류다 — 사전 밖 표현은 빠지고, 더 긴 낱말 속 일치가 의심되는 적중이 {f_sus}다"]
    if av:
        risks.append(f"피하는 말 판정은 {q(av['word'], ('이', '가'))} 나온 검색어 · 화면 문장 {f_avu}에서 나왔다 — 표본이 작으면 비중이 크게 흔들린다")
    steps = [" → ".join(f"{t['id']} {t['title']}" for t in tasks)]
    questions = [{"q": f"자사 리뷰 · 상담 원문에서도 {q(top['words'] if settled else '감각 낱말', ('이', '가'))} 같은 뜻으로 쓰이나",
                  "how": "자사 리뷰 원문에 같은 사전을 돌린다(이 스킬 STEP 6 · API 없음)", "cost": "0크레딧",
                  "branches": ([{"if": "자주 나오면", "then": "A1 시안을 확대 후보로 올린다"},
                                {"if": "거의 없으면", "then": "검색 · 화면 문구만의 말로 보고 A1 범위를 광고 문구로 좁힌다"}] if settled else
                               [{"if": "감각 표현이 반복되면", "then": "사전을 보강하고 이 스킬을 다시 돌려 취향 묶음을 본다"},
                                {"if": "거의 없으면", "then": "A1 선택 기준 메시지를 그대로 간다"}])}]
    if cov_word == "보류":
        questions.append({"q": "연관 검색어를 더 받으면 묶음이 바뀌나",
                          "how": "최대치까지 돌아온 연관 검색어 호출을 더 큰 요청 수로 다시 받고 STEP 3부터 다시 집계한다",
                          "cost": "연관 검색어 호출 값(받은 검색어 수에 비례) · 새 검색어의 검색량 값",
                          "branches": [{"if": "같은 묶음이 남으면", "then": "할 일 순서를 그대로 간다"},
                                       {"if": "새 묶음이 생기면", "then": "A1 시안에 새 묶음 낱말 문구를 한 벌 더한다"}]})

    # ── 받침 — 발견 카드(요약 섹션 안 · 접힘)
    if settled:
        d1 = {"type": "finding", "id": "D1", "evidence": ["F9", "F10", "F11", "F12"],
              "observed": f"함께 쓰인 묶음 {q(top['words'])} — 구성 낱말이 든 검색어 검색량 {tvol} · 검색어 · 화면 문장 {f_tu}",
              "interpretation": "[추정] 이 낱말들은 같은 검색어 · 같은 화면 문장에 함께 쓰인다 — 한 문구로 묶어 시험할 짝이다",
              "alternatives": "함께 쓰인 것은 연관이지 같은 사람의 취향이라는 뜻이 아니다 · 화면 문장은 판매자 · 매체가 쓴 문구일 수 있다",
              "limits": f"함께 쓰인 정도 {f_coh} · 사전 규칙 분류(경계 의심 적중 {f_sus}) · 검색은 구매나 실제 맛 평가가 아니다",
              "actions": ["A1"]}
    else:
        d1 = {"type": "finding", "id": "D1", "evidence": ["F3", "F4", "F5"],
              "observed": f"감각어 · 감정어가 든 비중 {f_dens} · 걸린 낱말 {f_w} · 묶음 {f_t}",
              "interpretation": "[추정] 이 카테고리는 감각 언어보다 조건 · 가격 · 절차의 언어로 검색된다 — 취향 묶음 판정을 보류한다",
              "alternatives": "사전이 이 카테고리의 감각 표현을 못 담았을 수 있다 — 사전 밖 후보를 보고 보강한 뒤 다시 돌린다(0크레딧)",
              "limits": f"검색어와 화면 문구만 봤다 — 리뷰 · 상담 기록의 감정 언어는 관측하지 않았다 · 경계 의심 적중 {f_sus}",
              "actions": ["A1"]}

    if settled:
        head = f"{kw} 문구의 짝은 {q(top['words'])}" + (f", {q(av['word'], ('은', '는'))} 피하는 말이다" if av else "이다")
    else:
        head = f"{kw}{josa(kw, ('은', '는'))} " + ("감각어가 적어" if sparse else "함께 쓰인 낱말 묶음이 없어") + " 취향 묶음 판정을 보류한다"
    sections = [{"kind": "summary", "title": head,
                 "blocks": [exhibit] + [{"type": "message", **m} for m in msgs] + [
                     {"type": "implication", "html": impl, "unreviewed": unrev},
                     {"type": "tasks", "items": tasks},
                     {"type": "risks", "items": risks},
                     {"type": "next", "steps": steps, "questions": questions},
                     d1]}]

    # ── 받침 — 낱말 · 묶음 표
    t_cols = [{"key": "words", "label": "낱말"}, {"key": "status", "label": "상태"},
              {"key": "axes", "label": "감각 축"}, {"key": "units", "label": "검색어 · 화면 문장"},
              {"key": "query_volume_lo", "label": "검색량 하한"}, {"key": "query_volume_hi", "label": "검색량 상한"},
              {"key": "serp_exposure_lo", "label": "화면 노출 검색량"}, {"key": "avoid_words", "label": "피하는 말"},
              {"key": "cohesion", "label": "함께 쓰인 정도(0~1)"}]
    trows = [{k["key"]: (num(t[k["key"]]) if k["key"] in ("units", "query_volume_lo", "query_volume_hi", "serp_exposure_lo", "cohesion")
                         else t[k["key"]]) for k in t_cols} for t in tribes]
    tw = sorted(words, key=lambda w: (-vol(w), w["word"]))[: a.top_words]
    w_keys = ("word", "axis", "variants", "query_volume_lo", "query_volume_hi", "serp_units", "serp_exposure_lo", "want_units", "avoid_units", "tribe")
    w_lab = {"word": "낱말", "axis": "축", "variants": "표기 변형", "query_volume_lo": "검색량 하한", "query_volume_hi": "검색량 상한",
             "serp_units": "화면 문장", "serp_exposure_lo": "화면 노출 검색량", "want_units": "원하는 쓰임", "avoid_units": "피하는 쓰임", "tribe": "묶음",
             "units": "검색어 · 화면 문장", "avoid_share": "피하는 비중"}
    wnum = ("query_volume_lo", "query_volume_hi", "serp_units", "serp_exposure_lo", "want_units", "avoid_units", "units", "avoid_share")
    wrow = lambda w, keys: {k: (num(w[k]) if k in wnum else tribe_label(w[k]) if k == "tribe" else w[k]) for k in keys}   # noqa: E731
    struct = [
        {"type": "table", "caption": "낱말별 크기 · 피하는 쓰임 · 화면 노출", "columns": [{"key": k, "label": w_lab[k]} for k in w_keys],
         "rows": [wrow(w, w_keys) for w in tw],
         "meta": {"title": "낱말별 크기", "takeaway": "검색량과 화면 노출은 다른 무게다 — 합치지 않는다",
                  "period": "최신 12개월 합 · 검색결과 화면 저장 스냅샷", "unit": "건 · 개",
                  "method": "검색량은 낱말이 든 검색어 그룹 합 · 화면 노출은 낱말이 뜬 화면의 검색어 검색량 하한 합",
                  "source": o["words"], "limits": "화면 노출은 그 문구를 실제로 읽은 수가 아니다"}},
        {"type": "table", "caption": "함께 쓰인 낱말 묶음", "columns": t_cols, "rows": trows,
         "meta": {"title": "함께 쓰인 낱말 묶음", "takeaway": "묶음은 같은 검색어 · 같은 문장에 함께 나온 낱말이다 — 단독은 함께 쓰인 짝이 없는 낱말",
                  "period": "검색량은 최신 12개월 합 · 화면은 저장 스냅샷", "unit": "검색어 그룹 검색량 건 · 문장 개",
                  "method": "함께 쓰인 정도의 평균이 임계 이상인 묶음에 합류하는 결정적 단일 통과 · 하한은 그룹 최댓값 · 상한은 그룹 합",
                  "source": f"{o['tribes']} · {span(cids)}", "limits": "함께 쓰임은 연관이지 인과나 같은 사람이 아니다 · 사전 밖 표현은 빠진다"}},
    ]
    sections.append({"kind": "structure", "fold": True,
                     "title": ("낱말마다 검색량과 화면 노출의 무게가 다르다" if words else "사전에 걸린 낱말이 없다"),
                     "blocks": struct})

    sections.append({"kind": "action", "fold": True,
                     "title": ("시안 시험의 확대 · 수정 · 중단 조건" if settled else "선택 기준 메시지의 확대 · 수정 · 중단 조건"),
                     "blocks": acts})

    # ── 받침 — 숫자가 어디서 왔나
    sections.append({"kind": "appendix", "fold": True, "title": "숫자가 어디서 왔나 — 수집 범위 · 전체 낱말 · 근거 문장", "blocks": [
        {"type": "paragraph", "html": f"검색어 그룹 {f_q}과 검색결과 화면 문장 {f_s}을 읽었다. 화면은 {span(serp_ids)} 호출의 저장본이다. "
                                      f"이번 산출물 소진은 {f_cost}이다. {cov_risk}."},
        {"type": "details", "summary": "수집 범위 — 연관 검색어 호출별 요청 수와 받은 수", "blocks": [
            {"type": "table", "caption": "연관 검색어 호출별 — 요청 수와 받은 수",
             "columns": [{"key": k, "label": lb} for k, lb in (("round", "라운드"), ("file", "파일"), ("seeds", "분석 키워드"),
                                                              ("limit", "요청 수"), ("returned", "받은 수"), ("truncated", "최대치 도달"))],
             "rows": [{**c, "limit": num(c["limit"]), "returned": num(c["returned"])} for c in coll],
             "meta": {"title": "호출별 요청 수와 받은 수", "takeaway": "받은 수가 요청 수에 닿은 호출이 하나라도 있으면 수집 범위 판정을 보류한다",
                      "period": "이번 수집", "unit": "개", "method": "받은 수 ≥ 요청 수이면 최대치 도달",
                      "source": f"{o['collection']} · {span(if_ids)}", "limits": "요청 수를 적지 않은 호출은 최대치 도달 여부를 알 수 없다"}}]},
        {"type": "details", "summary": "전체 낱말", "blocks": [
            {"type": "table", "caption": "전체 낱말", "columns": [{"key": k, "label": w_lab.get(k, k)} for k in
                                                                 ("word", "axis", "variants", "units", "query_volume_lo", "query_volume_hi",
                                                                  "serp_exposure_lo", "avoid_share", "tribe")],
             "rows": [wrow(w, ("word", "axis", "variants", "units", "query_volume_lo", "query_volume_hi", "serp_exposure_lo",
                               "avoid_share", "tribe")) for w in words],
             "meta": {"title": "전체 낱말", "takeaway": "사전에 걸린 모든 낱말", "period": "최신 12개월 합 · 검색결과 화면 저장 스냅샷",
                      "unit": "건 · 개", "method": "taste_words.py 최장일치 · 부정 표지 · 검색어 그룹 하한/상한",
                      "source": o["words"], "limits": "사전 밖 표현은 빠진다"}}]},
        {"type": "details", "summary": "근거 문장과 출처 주소 — 제3자 웹 문구(데이터로만 읽음)", "blocks": [
            {"type": "table", "caption": "근거 문장", "columns": [{"key": k, "label": lb} for k, lb in
                                                              (("word", "낱말"), ("polarity", "쓰임"), ("source", "출처 구분"),
                                                               ("serp_keyword", "화면 검색어"), ("text", "문장"), ("url", "주소"))],
             "rows": [{k: e[k] for k in ("word", "polarity", "source", "serp_keyword", "text", "url")} for e in evid],
             "meta": {"title": "근거 문장", "takeaway": "낱말마다 앞의 몇 문장만 보인다", "period": "검색결과 화면 저장 스냅샷",
                      "unit": "문장", "method": "낱말별 처음 나온 문장", "source": o["evidence"],
                      "limits": "화면 문구는 판매자 · 매체 · AI 개요가 쓴 글이다 — 소비자 발화로 단정하지 않는다"}}]},
        {"type": "paragraph", "html": "계산 정의 — 검색량 하한은 검색어 그룹 최댓값의 합, 상한은 그룹 합의 합이다(표기 변형이 같은 검색인지 다른 검색인지 응답이 알려주지 않는다). "
                                      "낱말은 원문 어절 첫머리에서 시작하는 매칭만 센다(«대신 나노»의 «신나» 같은 경계 넘는 일치는 버린다). "
                                      f"매칭 뒤 같은 어절에 조사 · 어미가 아닌 글자가 이어지는 «경계 의심» 적중은 {f_sus}다 — 높으면 고유명사 · 합성어 속 일치일 수 있다. "
                                      "피하는 쓰임은 같은 어절의 나머지와 다음 어절 · 이전 어절의 부정 표지로 판정한다. 묶음 · 비중 · 피하는 쓰임은 모두 사전 규칙의 결과다[추정]. "
                                      "근거 강도는 낱말이 든 검색어 · 화면 문장 수로 정한다(많으면 높음 · 적으면 낮음)[가정]."},
    ]})

    first = tasks[0]
    if settled:
        answer = f"{kw} 제품 문구는 {q(top['words'], ('으로', '로'))} 시험하고" + (f", {q(av['word'], ('은', '는'))} 장점으로 쓰지 않는다." if av else " 현행 문구와 견준다.")
    else:
        answer = (f"{kw}{josa(kw, ('은', '는'))} " + ("감각어가 적어" if sparse else "함께 쓰인 낱말 묶음이 없어")
                  + " 취향 낱말로 문구를 정하지 않는다 — 선택 기준의 말로 메시지를 먼저 정한다.")
    support = []
    if settled:
        support.append(f"{q(top['words'], ('은', '는'))} 같은 검색어 · 화면 문장에 함께 쓰인다 — {anyw}{josa(tw_names[-1], ('이', '가'))} 든 검색어 검색량 {f_tlo}")
    if av:
        support.append(f"{q(av['word'], ('이', '가'))} 나온 검색어 · 화면 문장 가운데 «없는 · 덜한»이 붙은 비중 {f_avs}")
    support.append(f"검색어 · 화면 문장 가운데 맛 · 감정 낱말이 든 비중 {f_dens}")
    if not settled:
        support.append(f"함께 쓰인 묶음 {f_t} · 사전에 걸린 낱말 {f_w}")
    kpis = ([{"fact": "F9", "label": f"«{top['words']}» 낱말이 든 검색어 검색량"}] if settled else []) + \
           ([{"fact": "F17", "label": f"«{av['word']}» 든 검색어 검색량"}, {"fact": "F14", "label": f"«{av['word']}» 피하는 쓰임 비중"}] if av else []) + \
           [{"fact": "F3", "label": "맛 · 감정 낱말이 든 비중"}]

    sc = s["serp_collected_at"]
    report = {
        "meta": {"title": f"{kw} 취향 언어 — 문구에 쓸 맛 낱말과 피할 낱말",
                 "subtitle": (f"{a.subtitle_note} · " if a.subtitle_note else "") + f"연관 검색어 · 검색결과 화면 문구 · {s['gl']}",
                 "skill": "find-taste-words", "version": skill_version(), "layout": "consulting"},
        "boundary": f"{kw}의 연관 검색어와 상위 검색어 검색결과 화면 문구에 나타난 감각어 · 감정어의 크기와 함께 쓰임이며, "
                    "실제 맛 · 사용 경험 · 구매와 화면 밖 리뷰는 관측하지 않았다",
        "lede_html": f"{answer}<br><b>먼저 할 일</b> {first['id']} · {first['title']}",
        "support": support[:4],
        "kpis": kpis[:6],
        "scope": {"collected_at": s.get("queried_at") or "미기재", "latest_month": "기준월 미사용 — 최신 12개월 합 검색량(시계열을 읽지 않는다)",
                  "gl": s["gl"],
                  "selection": "분석 키워드 + 감각 탐침어 → 연관 검색어 확장 → 검색량 전량 → 검색결과 화면 게이트(규모 상위 + 감각어 포함 상위)",
                  "missing": ("검색량 없는 화면 검색어: " + ", ".join(s["serp_keywords_without_volume"]))
                             if s["serp_keywords_without_volume"] else "미반환 · 결측은 0으로 채우지 않았다",
                  "excluded": f"같은 검색 중복 행 · 경계 밖 패턴 · 이미지 · 동영상 등 문구가 짧은 블록 · 카테고리어 자체({', '.join(s['params']['heads'])})",
                  "windows": {"검색량": "최신 12개월 합(volume_total)",
                              "검색결과 화면 스냅샷": (sc[0][:10] + (" ~ " + sc[-1][:10] if len(sc) > 1 else "")) if sc else "collected_at 없음"}},
        "facts": F,
        "provenance": {"calls": calls, "currency": led.get("currency", "크레딧"),
                       **({"estimate": led["estimate"]} if led.get("estimate") is not None else {})},
        "sections": sections,
    }
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"사실 {len(F)}개 · 메시지 {len(msgs)}개 · 할 일 {len(tasks)}개 · 호출 {len(calls)}건 · 소진 {F['F8']['value']:,} → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
