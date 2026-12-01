#!/usr/bin/env python3
"""report.json 조립 — cep_map.json(저장 계산 결과)과 ledger.jsonl(수집 원장)에서만 만든다 (이 스킬 고유 · 0크레딧).

  - 겉모양은 «컨설팅 한 장»(meta.layout = consulting): 답 → 핵심 그림(상황별 브랜드 없는 검색량 막대) →
    메시지 2~4 → 의미 → 권고(할 일) → 위험 · 다음 → 받침 자료(접힘). 한 장은 요약(summary) 섹션에서 만든다
  - facts(사실 목록)는 cep_map.json 의 값으로만 만든다. 문구의 숫자는 {{ID}}로만 부른다
  - provenance.calls 는 ledger.jsonl 그대로 — 손으로 적지 않는다(렌더링 계약 §9)
  - 문장은 규칙이 데이터에서 고르는 틀 문장이다(방향어는 값의 부호 · 추세 판정에서, 할 일은 상황의 브랜드 연결에서).
    에이전트가 쓴 문장은 --notes 로 바꿔 넣는다. 어느 쪽이든 해석은 [추정]이다.
    notes 문장에 숫자를 직접 쓰면 렌더러가 멈춘다 — {{ID}}만 쓴다
  - 화면 말(계약 §3-9): CEP 는 «구매 상황», 사전 테마의 «축:» 접두사는 빼고 «종류» 열로, 실행 시기 대신 순서(A1 → A2)

    python3 build_report.py --map out/cep_map.json --ledger ledger.jsonl -o report.json [--notes notes.json] [--estimate 6000]
    python3 render_report.py report.json -o report.html

notes.json 형식(모두 선택):
  {"M1": {"so_what": "… (해석)"}, "D1": {"interpretation": "…", "alternatives": "…"},
   "A1": {"title": "…한다", "hypothesis": "…", "deliverable": "…", "owner_role": "…", "internal_data": "…",
          "expand": "…", "revise": "…", "stop": "…"}}
"""
import argparse, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cep_lib import load_json, utf8_console, window  # noqa: E402

TOP = 6   # 핵심 그림 · 표에 싣는 순위 상황 수 (나머지는 받침 자료 전체 표)
AXIS = {"계기": "계기", "시점": "때", "장소": "장소", "사람": "대상", "문제": "고민", "목표": "목표"}


def skill_version():
    t = (pathlib.Path(__file__).resolve().parent.parent / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r'^\s*version:\s*"?([\w.]+)"?', t, re.M)
    return m.group(1) if m else "0"


# ── 조사 — 앞말의 받침으로 고른다(«아기·아이»가 · «여름»이)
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
    """j("«여름»", "이가") → «여름»이 · 쌍: 이가 · 은는 · 을를 · 과와 · 이다(다) · 으로(로)."""
    b = _batchim(word)
    if pair == "으로":
        return word + ("으로" if b and b != 8 else "로")
    if pair == "이다":
        return word + ("이다" if b else "다")
    a, c = pair[0], pair[1]
    return word + (a if b else c)


def main():
    utf8_console()
    ap = argparse.ArgumentParser(description="report.json 조립 (0크레딧)")
    ap.add_argument("--map", required=True); ap.add_argument("--ledger", required=True)
    ap.add_argument("--notes"); ap.add_argument("--estimate", type=int)
    ap.add_argument("--version", default=skill_version())
    ap.add_argument("--subtitle-note", default="", help="부제 뒤에 붙일 말(견본이면 «합성 픽스처 … 실제 시장 값이 아니다»)")
    ap.add_argument("-o", "--out", default="report.json")
    a = ap.parse_args()

    doc = load_json(a.map)
    m, ceps = doc["meta"], doc["ceps"]
    notes = load_json(a.notes) if a.notes else {}
    calls = [json.loads(l) for l in open(a.ledger, encoding="utf-8") if l.strip()]
    if not calls:
        sys.exit("수집 원장이 비었다 — 호출 기록 없는 리포트는 만들지 않는다")
    first = {}
    for c in calls:   # 사실 출처로 쓸 호출 ID — 도구별 첫(재사용 아닌) 호출
        if c.get("cost", 0) >= 0 and c["tool"] not in first and not c.get("reused_from"):
            first[c["tool"]] = c["id"]
    src_vol = first.get("keyword_info", calls[0]["id"])
    src_all = next((c["id"] for c in calls if c["tool"] == "keyword_info" and "all" in str(c.get("params"))), src_vol)

    facts, n = {}, [0]

    def F(value, unit, label, source, calc, signed=False):
        n[0] += 1
        fid = f"F{n[0]}"
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc, **({"signed": True} if signed else {})}
        return "{{" + fid + "}}"

    fid = lambda ph: ph.strip("{}")
    pct = lambda x: round(float(x) * 100, 1)
    kw = m["keyword"]
    KW = j(f"«{kw}»", "이가")
    focal = m.get("focal_brand") or ""
    we = j(focal, "이가") if focal else "자사 브랜드가"
    name = lambda c: c["cep"].split(":", 1)[1] if ":" in c["cep"] else c["cep"]
    Q = lambda c: f"«{name(c)}»"
    kind_of = lambda c: AXIS.get(c.get("cep_axis") or c["cep"].split(":", 1)[0], "")

    sit = [c for c in ceps if c["kind"] == "상황"]
    ranked = sorted([c for c in sit if c["priority_rank"] != ""], key=lambda c: c["priority_rank"])
    gated = [c for c in sit if c["gated_out"] == "Y"]

    # ── 창 합(전년 같은 12개월 · 최근 12개월) — 절대 증감은 증감률과 늘 함께 쓴다
    W = m["windows"]

    def sums(c):
        if not W["cur12"]:
            return None, None
        s = {r["month"]: r["v"] for r in c.get("series") or []}
        cur, prev = window(W["cur12"].split("~")[1], 12), window(W["prev12"].split("~")[1], 12)
        if any(s.get(x) is None for x in cur + prev):
            return None, None
        return sum(s[x] for x in prev), sum(s[x] for x in cur)

    f_sit = F(m["situation_volume_lo"], "건", "[추정]", src_vol, f"구매 상황 묶음 하한 합(12개월 · {KW} 함께 든 검색어)")
    f_nb = F(m["situation_nonbrand_lo"], "건", "[추정]", src_vol, "그중 브랜드명이 없는 검색어(하한)")
    f_unc = F(pct(m["unclassified_share_lo"] or 0), "%", "[추정]", src_vol, f"미분류 하한 ÷ {KW} 함께 든 검색량 하한")
    f_gate = F(m["gates"]["cep_12m"], "건", "[가정]", "cep_map.py --gate", "순위에 넣는 구매 상황의 12개월 검색량 하한 기준")
    f_tpct = F(pct(m["gates"]["trend_pct"]), "%", "[가정]", "cep_map.py --trend-pct", "작년 대비 «상승 · 하락» 판정 기준(이보다 작으면 보합)")
    f_trunc = F(len(m["truncated_calls"]), "건", "[실제 데이터]", "pool_calls.csv", "반환 수가 요청 한도와 같은 호출(잘림)")
    f_susp = F(m["last_month_suspect"], "건", "[추정]", src_all, "기준월의 전월 대비가 작년 같은 구간보다 크게 나쁜 검색어 수(미완결 의심)")
    f_cost = F(sum(c["cost"] for c in calls), "크레딧", "[실제 데이터]", "ledger.jsonl", "cost_detail.total_cost 합")
    shifts = m.get("rank_shifts_incl_last") or []
    f_shift = F(len(shifts), "개", "[추정]", src_all,
                f"순위 창({m.get('rank_window')}) 순위와 기준월 포함 12개월 순위가 다른 구매 상황 수"
                + (f" — {' · '.join(shifts[:5])}" if shifts else ""))
    f_part = F(pct(m.get("partial_token_share_lo") or 0), "%", "[추정]", src_vol,
               "구매 상황 검색량 하한 중 사전 낱말이 더 긴 낱말의 앞부분에 걸린 비중 — 잘못 분류됐을 위험 신호")

    per = {}
    for c in ranked[:TOP]:
        k, q = c["cep"], Q(c)
        p = per[k] = {"nb": F(c["window_nonbrand_lo"], "건", "[추정]", src_vol,
                              f"{q} 브랜드명이 없는 검색어 묶음 하한 합 · 순위 창 {c['rank_window']}"),
                      "all": F(c["volume_12m_lo"], "건", "[추정]", src_vol, f"{q} 묶음 하한 합(volume_total · 기준월 포함 12개월)")}
        b, cu = sums(c)
        if c["yoy_12m"] != "":
            p["yoy"] = F(pct(c["yoy_12m"]), "%", "[실제 데이터]", src_all,
                         f"{q} 대표 검색어 월 합 {W['cur12']} ÷ {W['prev12']} − 1", signed=True)
            if b is not None:
                p["abs"] = F(cu - b, "건", "[실제 데이터]", src_all, f"{q} 대표 검색어 월 합 {W['cur12']} − {W['prev12']}", signed=True)
        if c["volume_12m_lo"]:
            p["bshare"] = F(pct(c["brand_volume_lo"] / c["volume_12m_lo"]), "%", "[추정]", src_vol,
                            f"{q} 브랜드명이 든 검색어 하한 ÷ 상황 검색어 하한")
            if focal and c.get("focal_share") not in ("", None):
                p["focal"] = F(pct(c["focal_share"]), "%", "[추정]", src_vol, f"{q} 검색어 중 {j('«' + focal + '»', '이가')} 든 검색어 하한 ÷ 상황 하한")
            if c.get("top_competitor") and c.get("top_competitor_share") not in ("", None) and float(c["top_competitor_share"]) > 0:
                p["comp"] = F(pct(c["top_competitor_share"]), "%", "[추정]", src_vol,
                              f"{q} 검색어 중 {j('«' + c['top_competitor'] + '»', '이가')} 든 검색어 하한 ÷ 상황 하한")
    ev = lambda c, *ks: [fid(per[c["cep"]][k]) for k in ks if k in per.get(c["cep"], {})] or [fid(f_sit)]

    top = ranked[0] if ranked else None
    second = ranked[1] if len(ranked) > 1 else None
    pos = lambda c: c["yoy_12m"] != "" and float(c["yoy_12m"]) > 0
    weak = lambda c: str(c["brand_link_call"]).startswith("미점유")
    cand = next((c for c in ranked[1:TOP] if weak(c) and pos(c)), None)                 # 선점 후보 = 브랜드 검색 거의 없음 + 작년보다 많음
    comp = next((c for c in ranked[:TOP] if c["brand_link_call"] == "경쟁 브랜드 우위" and c is not top and c is not cand), None)

    def trend_word(c):      # 방향어는 추세 판정과 값의 부호에서
        if c["yoy_12m"] == "":
            return "작년 대비는 판정하지 않았다"
        y = float(c["yoy_12m"])
        if c["trend_call"] == "상승":
            return "작년보다 늘었다"
        if c["trend_call"] == "하락":
            return "작년보다 줄었다"
        return "작년보다 조금 많다" if y > 0 else ("작년보다 조금 적다" if y < 0 else "작년과 같다")

    def yoy_txt(c):
        p = per.get(c["cep"], {})
        if "yoy" not in p:
            return "작년 대비 판정 보류(비교할 월별 검색량 없음)"
        return f"작년 같은 12개월 대비 {p['yoy']}" + (f"({p['abs']})" if "abs" in p else "")

    def short_trend(c):
        return {"상승": "상승", "하락": "하락", "보합": "보합"}.get(c["trend_call"], "추세 보류")

    def note(cid, key, default):
        return (notes.get(cid) or {}).get(key) or default

    def role(c):
        if c is cand:
            return "first"
        call = c["brand_link_call"]
        return {"기준 브랜드 우위": "keep", "경쟁 브랜드 우위": "challenge"}.get(call, "first" if weak(c) else "general")

    tc = lambda c: c.get("top_competitor") if "comp" in per.get(c["cep"], {}) else ""

    def rival_txt(c):       # 브랜드 검색 비중 뒤에 붙는 경쟁 브랜드 말 — 둘이 같으면 숫자를 되풀이하지 않는다
        p = per[c["cep"]]
        if not tc(c):
            return ""
        if c["top_competitor_share"] and c["volume_12m_lo"] and abs(float(c["top_competitor_share"]) - c["brand_volume_lo"] / c["volume_12m_lo"]) < 0.0005:
            return f" — 모두 «{tc(c)}» 검색"
        return f" — «{tc(c)}» {p['comp']}"

    # ── 메시지 (겹치지 않게 — 가장 큰 상황 · 선점 후보 · 경쟁 브랜드가 쥔 상황)
    msgs = []
    strength_note = []
    if m["truncated_calls"]:
        strength_note.append("연관 검색 일부 호출이 반환 한도에서 잘렸다")
    if shifts:
        strength_note.append("기준월을 넣으면 순서가 바뀌는 상황이 있다")
    strength_note.append("상황 분류는 규칙 사전 [추정]")

    def msg_top(c):
        p, r = per[c["cep"]], role(c)
        pts = [f"브랜드 없는 검색 {p['nb']}(12개월 · 하한)" + (f" — 2위 {Q(second)} {per[second['cep']]['nb']}" if second else ""),
               yoy_txt(c)]
        if "bshare" in p:
            tail = {"keep": f" — 브랜드 검색은 {j(focal, '이가')} 가장 많다 ({p.get('focal', '')})" if "focal" in p else "",
                    "challenge": f" — «{tc(c)}» {p['comp']}" if tc(c) else "",
                    "first": " — 어느 브랜드도 이 상황 검색에 거의 붙지 않았다"}.get(r, "")
            pts.append(f"이 상황 검색 중 브랜드 검색 비중 {p['bshare']}{tail}")
        if c.get("peak_months"):
            pts.append("검색이 많은 달 " + "·".join(str(c["peak_months"]).split("|")) + "월")
        sw = {"keep": f"가장 큰 상황에서 {j(focal, '이가')} 이미 함께 검색된다 — 이 상황 문구를 앞세워 지금의 연결을 키울 자리다 (해석)",
              "challenge": f"가장 큰 상황이지만 브랜드 검색은 «{tc(c)}» 쪽이 많다 — 브랜드 없는 검색어로 들어가는 자리다 (해석)",
              "first": "가장 큰 상황인데 아직 브랜드 연결이 약하다 — 먼저 상황 문구를 내는 브랜드가 이 검색을 받을 수 있다 (가설)",
              "general": "가장 큰 상황이다 — 브랜드 연결은 이 자료로 갈리지 않는다 (해석)"}[r]
        return {"type": "message", "id": "M1", "head": f"{j(Q(c), '이가')} 브랜드 없이 가장 많이 찾는 구매 상황이다 — {trend_word(c)}",
                "points": pts, "so_what": note("M1", "so_what", sw),
                "strength": "중간" if strength_note[:-1] else "높음", "note": " · ".join(strength_note)}

    def msg_cand(c, k):
        p = per[c["cep"]]
        pts = [f"이 상황 검색 중 브랜드 검색 비중 {p['bshare']}", yoy_txt(c),
               f"브랜드 없는 검색 {p['nb']} — 순위 {c['priority_rank']}위"]
        flat = c["trend_call"] != "상승"
        if flat:
            pts.append(f"늘어난 폭이 판정 기준 {f_tpct}보다 작아 추세 판정은 «{short_trend(c)}»")
        return {"type": "message", "id": f"M{k}", "head": f"{j(Q(c), '은는')} 브랜드 검색이 거의 없는데 {trend_word(c)} — 선점 후보다",
                "points": pts,
                "so_what": note(f"M{k}", "so_what", "아직 어느 브랜드도 이 상황 말을 쥐지 않았다 — 먼저 상황 문구를 내는 브랜드가 이 검색을 받을 수 있다 (가설)"),
                "strength": "낮음" if flat else "중간",
                "note": ("작년 대비 증가가 판정 기준 아래다 · " if flat else "") + "브랜드 사전에 없는 브랜드가 있으면 비중이 낮게 나온다"}

    def msg_comp(c, k):
        p = per[c["cep"]]
        rival = tc(c)
        pts = [f"이 상황 검색 중 브랜드 검색 비중 {p['bshare']}" + rival_txt(c),
               f"브랜드 없는 검색 {p['nb']} — 순위 {c['priority_rank']}위", yoy_txt(c)]
        if focal and "focal" in p:
            pts.append(f"이 상황 검색 중 {focal} 비중 {p['focal']}")
        return {"type": "message", "id": f"M{k}", "head": f"{j(Q(c), '은는')} " + (f"{j('«' + rival + '»', '이가')} 브랜드 검색을 쥔 상황이다" if rival else "경쟁 브랜드가 브랜드 검색을 쥔 상황이다")
                + " — 정면 대결은 뒤로 미룬다",
                "points": pts,
                "so_what": note(f"M{k}", "so_what", "이 상황에서 브랜드를 붙여 찾는 검색은 경쟁 쪽이 많다 — 같은 상황 문구로 맞서기보다 "
                                "브랜드 없는 검색어에만 들어가는 편이 낫다 (해석)"),
                "strength": "중간", "note": "함께 검색됨은 연상 · 선호가 아니다 · 브랜드 사전 기준"}

    def msg_next(c, k):
        p = per[c["cep"]]
        return {"type": "message", "id": f"M{k}", "head": f"{j(Q(c), '은는')} {c['priority_rank']}위 상황이다 — {trend_word(c)}",
                "points": [f"브랜드 없는 검색 {p['nb']}", yoy_txt(c)] + ([f"이 상황 검색 중 브랜드 검색 비중 {p['bshare']}"] if "bshare" in p else []),
                "so_what": note(f"M{k}", "so_what", "1위 상황 다음으로 메시지를 걸 후보다 — 브랜드 연결은 «"
                                + str(c["brand_link_call"]).split("(")[0] + "» (해석)"),
                "strength": "중간", "note": " · ".join(strength_note)}

    if top:
        msgs.append(msg_top(top))
        if cand:
            msgs.append(msg_cand(cand, len(msgs) + 1))
        if comp:
            msgs.append(msg_comp(comp, len(msgs) + 1))
        for c in ranked[1:TOP]:
            if len(msgs) >= 2:
                break
            if c is not cand and c is not comp:
                msgs.append(msg_next(c, len(msgs) + 1))

    # ── 할 일 — 상황의 브랜드 연결로 할 일이 갈린다(지키기 · 선점 · 우회)
    picks = [c for c in (top, cand, comp) if c][:3]
    if len(picks) < 2 and second and second not in picks:
        picks.append(second)
    TASK = {
        "keep": lambda c, p: dict(
            title=f"{Q(c)} 상황 문구를 자사 제품 첫 화면 · 검색 광고에 앞세운다", owner="브랜드 마케터",
            why=f"브랜드 없는 검색 1위 {p['nb']} · 브랜드 검색은 {j(focal, '이가')} 가장 많다",
            metric=f"{Q(c)} 상황 검색어 광고의 클릭 · 제품 페이지 유입, 이 상황 검색 중 {focal} 비중",
            baseline=f"{focal} 비중 {p['focal']}" if "focal" in p else "",
            expand=f"{focal} 비중이 오르고 유입이 대조 문구보다 많음", revise="유입은 늘었으나 전환이 낮음 — 상황 문구를 바꿔 다시 시험",
            stop="같은 예산의 대조 문구와 클릭 · 유입 차이가 없음",
            hypothesis=f"{Q(c)} 상황을 먼저 말하는 문구가 이 상황의 브랜드 없는 검색 유입을 자사 제품으로 더 끌어온다 [추정]",
            deliverable="상황 문구 2~3안 · 제품 첫 화면 문구 · 검색 광고 문안 묶음",
            internal_data="상황 문구별 클릭 · 유입 · 전환, 자사 브랜드 검색량"),
        "first": lambda c, p: dict(
            title=f"{Q(c)} 상황을 내건 콘텐츠 · 검색 광고를 먼저 낸다", owner="콘텐츠 · 검색 광고 담당",
            why=f"브랜드 검색 비중 {p.get('bshare', '—')} · " + yoy_txt(c),
            metric=f"{Q(c)} 상황 검색어에서 {we} 함께 검색되는 양 · 상황 콘텐츠 유입",
            baseline=f"{focal} 비중 {p['focal']}" if "focal" in p else "",
            expand=f"상황 검색어에 {we} 함께 검색되기 시작함", revise="클릭은 있으나 함께 검색이 없음 — 상황 문구를 바꿔 다시 시험",
            stop="대조 상황 문구와 유입 차이가 없음",
            hypothesis=f"브랜드가 비어 있는 {Q(c)} 상황을 먼저 말하면 이 상황 검색에 자사 브랜드가 함께 붙기 시작한다 [가설]",
            deliverable="상황 안내 콘텐츠 1편 · 상황 검색어 광고 문안 · 랜딩 첫 화면 문구",
            internal_data="상황 콘텐츠 유입 · 상황 검색어 광고 클릭, 자사 브랜드 검색량"),
        "challenge": lambda c, p: dict(
            title=f"{Q(c)} 상황은 브랜드 없는 검색어에만 상황 광고를 건다", owner="검색 광고 담당",
            why=f"브랜드 검색 비중 {p.get('bshare', '—')}" + rival_txt(c),
            metric="브랜드 없는 상황 검색어 광고의 클릭 단가 · 전환", baseline="",
            expand="클릭 단가가 다른 상황 광고보다 낮음", revise="클릭은 있으나 전환이 낮음 — 비교 기준을 바꾼 문구로 다시 시험",
            stop="클릭 단가가 다른 상황 광고보다 높음",
            hypothesis=f"경쟁 브랜드가 쥔 {Q(c)} 상황도 브랜드 없는 검색어에서는 다른 상황 문구로 유입을 받을 수 있다 [가설]",
            deliverable="브랜드 없는 상황 검색어 목록 · 상황 광고 문안",
            internal_data="상황 검색어별 클릭 단가 · 전환"),
        "general": lambda c, p: dict(
            title=f"{Q(c)} 상황을 앞세운 메시지를 시험한다", owner="브랜드 마케터",
            why=f"브랜드 없는 검색 {p['nb']} · " + yoy_txt(c),
            metric=f"{Q(c)} 상황 문구의 클릭 · 유입", baseline="",
            expand="대조 문구보다 유입이 많음", revise="유입은 있으나 전환이 낮음 — 상황 문구를 바꿔 다시 시험",
            stop="대조 문구와 유입 차이가 없음",
            hypothesis=f"{Q(c)} 상황을 앞세운 메시지가 이 상황의 브랜드 없는 검색 유입을 받는다 [추정]",
            deliverable="상황 메시지 초안 · 랜딩 첫 화면 문구 · 검색 광고 문안 묶음",
            internal_data="캠페인별 유입 · 전환 · 상황 문구별 클릭"),
    }
    brand_names = [focal] + list(m.get("competitors") or [])
    tasks, actions, task_of = [], [], {}
    for i, c in enumerate(picks, 1):
        aid = f"A{i}"
        t = TASK[role(c)](c, per[c["cep"]])
        t = {k: note(aid, k, v) for k, v in t.items()}
        task_of[c["cep"]] = aid
        rule = f"확대 — {t['expand']} · 수정 — {t['revise']} · 중단 — {t['stop']}"
        tasks.append({"id": aid, "title": t["title"], "owner": note(aid, "owner_role", t["owner"]), "why": t["why"],
                      "kpi": {"metric": t["metric"], "baseline": t["baseline"], "rule": rule},
                      "keywords": [x for x in (c.get("top_keywords") or "").split("|")
                                   if x and not (role(c) == "challenge" and any(bn and bn in x for bn in brand_names))][:3]})
        actions.append({"type": "action", "id": aid, "evidence": ev(c, "nb", "yoy", "abs", "bshare", "focal", "comp"),
                        "hypothesis": t["hypothesis"], "deliverable": t["deliverable"], "owner_role": note(aid, "owner_role", t["owner"]),
                        "internal_data": t["internal_data"], "criteria": {"expand": t["expand"], "revise": t["revise"], "stop": t["stop"]}})

    # ── 의미 · 위험 · 다음
    role_word = {"keep": "지금의 연결을 키우기", "first": "선점", "challenge": "브랜드 없는 검색어로 우회", "general": "메시지 시험"}
    order = " → ".join(f"{Q(c)}({role_word[role(c)]})" for c in picks)
    implication = {"type": "implication",
                   "html": note("I", "html", f"구매 상황 메시지를 {order} 순서로 거는 쪽을 권함 — 순위 밖 상황은 받침 자료 표에만 둔다"),
                   "unreviewed": ["제작 · 광고 비용", "실제 판매 · 전환", "상황 문구의 광고 표현 심의"]}
    risks = ["검색은 판매가 아니다 — 브랜드가 함께 검색됨은 연상 · 선호가 아니고, 구매 · 전환은 이 자료로 알 수 없다"]
    if m["truncated_calls"]:
        risks.append(f"연관 검색 일부 호출이 반환 한도에서 잘렸다(잘린 호출 {f_trunc}) — 받은 검색어 기준 지도이고 «전체 상황»이 아니다")
    risks.append(f"어느 상황에도 들지 않은 검색이 {kw} 검색량의 {f_unc}(미분류) — 사전에 없는 상황은 지도에 없다")
    if m["last_month_suspect"] or shifts:
        risks.append(f"기준월 {m['data_ref_month']}은 덜 찬 것으로 보이는 검색어가 있어(의심 {f_susp}) 순위 · 추세는 그 달을 뺀 12개월로 매겼다"
                     + (f" — 그 달을 넣으면 순서가 바뀌는 상황 {f_shift}" if shifts else ""))
    if m.get("partial_token_share_lo"):
        risks.append(f"구매 상황 검색량의 {f_part}는 사전 낱말이 더 긴 낱말의 앞부분에 걸린 것이다 — 잘못 분류됐을 수 있다")
    risks.append("상황 이름 · 분류는 규칙 사전에 따른 해석이다 [추정] · 다음 성수기는 아직 관측하지 않았다")
    steps = [" → ".join(f"{t['id']} {t['title']}" for t in tasks),
             "앞 할 일의 판단 기준(확대 · 수정 · 중단)이 나온 뒤 다음 할 일의 범위를 정한다"]
    questions = []
    if m["truncated_calls"]:
        questions.append({"q": "잘린 연관 검색을 더 받으면 새 구매 상황이 상위에 드나",
                          "how": "잘린 호출만 반환 한도를 올려 다시 부르고 저장본으로 다시 집계한다",
                          "cost": "연관 검색 호출 한 번(반환 검색어 수에 비례)",
                          "branches": [{"if": "새 상황이 1위 상황보다 작으면", "then": "할 일 순서를 그대로 간다"},
                                       {"if": "새 상황이 상위에 들면", "then": "그 상황의 브랜드 연결로 할 일을 다시 고르고 순서를 다시 정한다"}]})
    if doc.get("unclassified_top"):
        questions.append({"q": "미분류 상위 검색어가 구매 상황이면 순서가 바뀌나",
                          "how": "받침 자료의 미분류 표를 보고 상황이면 사전에 넣어 다시 집계한다",
                          "cost": "없음(저장본 재집계 · 0크레딧)",
                          "branches": [{"if": "상황이 아니면(구매 탐색 · 사용법)", "then": "할 일 순서를 그대로 간다"},
                                       {"if": "상황이면", "then": "다시 매긴 순위로 A1 · A2 대상을 고른다"}]})
    if m["last_month_suspect"] or shifts:
        questions.append({"q": "기준월이 다 차면 상위 상황 순서가 바뀌나",
                          "how": "기준월이 지난 뒤 대표 검색어 월별 검색량을 다시 받아 순위를 다시 매긴다",
                          "cost": "대표 검색어 수만큼(검색어당 월별 조회 단가)",
                          "branches": [{"if": "바뀌지 않으면", "then": "할 일 순서를 그대로 간다"},
                                       {"if": "1위가 바뀌면", "then": "A1 대상을 새 1위 상황으로 옮긴다"}]})
    questions = questions[:3]

    # ── 핵심 그림 — 상황별 브랜드 없는 검색량(1위 · 선점 후보 표시, 막대 옆 말 = 작년 대비 판정)
    bars = ranked[:TOP]

    def bar_label(c):
        mark = " · 1위" if c is top else (" · 선점 후보" if c is cand else "")
        return f"{name(c)} · {short_trend(c)}{mark}"

    exhibit = None
    if bars:
        take = f"{j(Q(top), '이가')} 가장 크다" + (f" · {j(Q(cand), '은는')} 브랜드 검색이 거의 없는 선점 후보다" if cand else "") \
            + f" — 이름 옆 말은 작년 대비 판정(±{f_tpct} 기준)"
        exhibit = {"type": "chart", "chart": "bar",
                   "meta": {"title": "구매 상황별 브랜드 없는 검색량", "takeaway": take,
                            "period": m.get("rank_window") or W["cur12"] or "—", "unit": "건(12개월 합 · 하한)",
                            "method": "상황마다 브랜드명이 없는 검색어의 표기 묶음 하한을 순위 창 12개월(기준월 제외)로 더한다 · "
                                      "작년 대비 판정은 대표 검색어 월 합을 작년 같은 12개월과 견준다",
                            "source": "intent_finder · path_finder · keyword_info 원본 응답",
                            "limits": "받은 검색어 기준 · 사전에 없는 상황은 빠진다 · 순위 기준(12개월 검색량 하한) 미만 상황은 그리지 않는다 · 검색량은 판매가 아니다"},
                   "data": {"labels": [bar_label(c) for c in bars], "values": [c["window_nonbrand_lo"] for c in bars], "value_unit": "건"}}

    # ── 받침 — 발견 카드(요약 섹션 안 · 접힘)
    findings = []
    if top:
        p = per[top["cep"]]
        findings.append({"type": "finding", "id": "D1", "evidence": ev(top, "nb", "all", "yoy", "abs", "bshare"),
                         "observed": f"{Q(top)} 브랜드 없는 검색 {p['nb']}(하한) · 전체 {p['all']} · {yoy_txt(top)}",
                         "interpretation": note("D1", "interpretation", "브랜드 없이 검색되는 구매 상황 중 가장 크다 — 먼저 메시지를 걸 후보 [추정]"),
                         "alternatives": note("D1", "alternatives",
                                              "사전 순서 때문에 다른 상황의 검색어가 이 상황으로 모였을 수 있다 — 두 상황에 함께 걸린 검색어를 본다"),
                         "limits": "검색은 구매 · 브랜드 연상이 아니다 · 순위는 브랜드 없는 검색 하한 기준 · 분류는 규칙 사전 [추정]",
                         "actions": [task_of[top["cep"]]]})
    if comp:
        p = per[comp["cep"]]
        findings.append({"type": "finding", "id": "D2", "evidence": ev(comp, "bshare", "comp", "nb"),
                         "observed": f"{Q(comp)} 브랜드 검색 비중 {p.get('bshare', '—')}" + rival_txt(comp),
                         "interpretation": note("D2", "interpretation", "경쟁 브랜드가 이 상황과 함께 검색된다 — 정면 대결보다 우회 [추정]"),
                         "alternatives": note("D2", "alternatives", "브랜드 사전에 없는 브랜드가 있으면 비중이 달라진다 — 상위 브랜드 검색어를 본다"),
                         "limits": "함께 검색됨은 연상 · 선호가 아니다 · 경로 동반은 세션 인접 집계",
                         "actions": [task_of[comp["cep"]]] if comp["cep"] in task_of else []})

    # ── 추세(접힘)
    trows = []
    for c in sit:
        b, cu = sums(c)
        row = {"q": name(c), "k": kind_of(c), "b": b, "c": cu, "d": (cu - b) if b is not None else None,
               "p": pct(c["yoy_12m"]) if c["yoy_12m"] != "" else None, "s": c["trend_call"]}
        if c["gated_out"] == "Y":
            row["note"] = "순위 기준 미만 — 순위 문장에 쓰지 않음"
        elif b is None:
            row["note"] = "월별 검색량 없음 또는 빈 달 — 견주지 않음"
        elif row["p"] is None:
            row["note"] = "작년 창 합이 판정 기준 미만 — 증감률 내지 않음"
        trows.append(row)
    season = [c for c in sit if c.get("season_index")]
    trend = [{"type": "table", "caption": "구매 상황별 작년 같은 12개월과 최근 12개월",
              "columns": [{"key": "q", "label": "구매 상황"}, {"key": "k", "label": "종류"},
                          {"key": "b", "label": "작년 같은 12개월", "role": "base"},
                          {"key": "c", "label": "최근 12개월", "role": "compare"},
                          {"key": "d", "label": "절대 증감", "role": "abs_change"},
                          {"key": "p", "label": "증감률(%)", "role": "pct_change"}, {"key": "s", "label": "판정"}],
              "rows": trows,
              "meta": {"title": "구매 상황별 작년 같은 12개월과 최근 12개월", "takeaway": "증감률과 절대 증감을 함께 본다",
                       "period": f"{W['prev12']} vs {W['cur12']}", "unit": "건 · %",
                       "method": "상황마다 비교 창에 빈 달이 없는 대표 검색어의 월 합 · 기준월 제외",
                       "source": "keyword_info all 원본 응답", "limits": "월별 검색량을 받은 대표 검색어만 합산 · volume_trend 미사용"}}]
    if season:
        rows_raw = []
        for c in season:
            by = {}
            for r in c["series"]:
                if r["v"] is not None:
                    by.setdefault(int(r["month"][5:7]), []).append(r["v"])
            rows_raw.append([round(sum(by[k]) / len(by[k])) if by.get(k) else None for k in range(1, 13)])
        trend.append({"type": "chart", "chart": "heatmap",
                      "meta": {"title": "구매 상황별 달력 월 계절 지수", "takeaway": "성수기 달이 상황마다 다르다 — 같은 달에 견주면 반대 계절 상황이 작게 보인다",
                               "period": f"{season[0]['series'][0]['month']}~{m['window_end']}", "unit": "지수(월평균=1) · 월평균 건",
                               "method": "달력 월 평균 ÷ 전체 월평균 · 빈 달이 있는 검색어는 모집단에서 뺌",
                               "source": "keyword_info all 원본 응답", "limits": "월별 검색량을 받은 대표 검색어만 · 검색어 표본 합 — 시장 전체가 아님"},
                      "data": {"rows": [name(c) for c in season], "cols": [f"{k}월" for k in range(1, 13)],
                               "values": [[c["season_index"].get(str(k), c["season_index"].get(k)) for k in range(1, 13)] for c in season],
                               "raw": rows_raw}})

    # ── 구조(접힘)
    srows = [{"r": c["priority_rank"] or "—", "q": name(c), "k": kind_of(c), "nb": c["window_nonbrand_lo"], "nbh": c["window_nonbrand_hi"],
              "ri": c["priority_rank_incl_last"] or "—",
              "bv": c["brand_volume_lo"], "so": c["situation_only_volume_lo"], "pp": c["path_pre_paths"],
              "pk": c["peak_months"].replace("|", "·") or "—", "bl": c["brand_link_call"].replace("게이트 미달", "순위 기준 미만")} for c in sit]
    pts = [{"label": name(c), "x": pct(c["yoy_12m"]), "y": pct(c["brand_volume_lo"] / c["volume_12m_lo"]),
            "size": c["window_nonbrand_lo"]} for c in ranked if c["yoy_12m"] != "" and c["volume_12m_lo"]]
    structure = [{"type": "table", "caption": "구매 상황 지도 — 브랜드 없는 검색량 순",
                  "columns": [{"key": "r", "label": "순위"}, {"key": "q", "label": "구매 상황"}, {"key": "k", "label": "종류"},
                              {"key": "nb", "label": "브랜드 없는 검색 하한(순위 창)", "num": True},
                              {"key": "nbh", "label": "브랜드 없는 검색 상한(순위 창)", "num": True},
                              {"key": "ri", "label": "기준월 포함 순위"},
                              {"key": "bv", "label": "브랜드 검색", "num": True}, {"key": "so", "label": f"상황만(«{kw}» 없음)", "num": True},
                              {"key": "pp", "label": "분석 키워드 앞 경로", "num": True}, {"key": "pk", "label": "검색이 많은 달"},
                              {"key": "bl", "label": "브랜드 연결"}],
                  "rows": srows,
                  "meta": {"title": "구매 상황 지도", "takeaway": "순위는 브랜드 없는 검색 하한 하나로 매기고 추세 · 계절 · 브랜드는 옆 열로 본다",
                           "period": m.get("rank_window") or W["cur12"] or "—", "unit": "건(순위 창 12개월 합)",
                           "method": "상황 사전 규칙 분류 · 표기 묶음 하한(최댓값) · 상한(합) · 같은 검색 중복 제외",
                           "source": "intent_finder · path_finder · keyword_info 원본 응답",
                           "limits": "사전에 없는 상황은 미분류 · 상황만 열은 다른 모집단이라 합산하지 않음 · 월별 검색량 없는 묶음은 기준월 포함 12개월 합으로 대신함"}}]
    if pts:
        structure.append({"type": "chart", "chart": "scatter",
                          "meta": {"title": "작년 대비 × 브랜드 검색 비중", "takeaway": "브랜드 비중이 낮고 작년보다 많은 상황이 선점 후보다",
                                   "period": f"{W['prev12']} vs {W['cur12']}", "unit": "% · 건",
                                   "method": "x = 작년 같은 12개월 대비 증감률, y = 브랜드 검색어 하한 ÷ 상황 하한, 면적 = 브랜드 없는 검색 하한",
                                   "source": "keyword_info 원본 응답", "limits": "순위 상황만 · 브랜드 사전에 없는 브랜드가 있으면 y가 낮게 나온다"},
                          "data": {"x_label": "작년 같은 12개월 대비(%)", "y_label": "브랜드 검색 비중(%)",
                                   "size_label": "브랜드 없는 검색량(건)", "points": pts}})
    byname = {c["cep"]: name(c) for c in ceps}
    br = [{**b, "cep": byname.get(b["cep"], b["cep"]), "role": {"기준": "자사", "경쟁": "경쟁"}.get(b["role"], b["role"])}
          for b in doc["brands"] if b["cooccur_volume_lo"] or b["path_cooccur_paths"]]
    if br:
        structure.append({"type": "table", "caption": "브랜드 × 구매 상황",
                          "columns": [{"key": "cep", "label": "구매 상황"}, {"key": "brand", "label": "브랜드"}, {"key": "role", "label": "역할"},
                                      {"key": "cooccur_volume_lo", "label": "함께 검색된 검색량", "num": True},
                                      {"key": "path_cooccur_paths", "label": "같은 경로에 나온 수", "num": True},
                                      {"key": "cep_paths", "label": "상황 경로 수", "num": True}],
                          "rows": br,
                          "meta": {"title": "브랜드 × 구매 상황", "takeaway": "자사 · 경쟁 브랜드가 그 상황 검색에 함께 나오는 정도",
                                   "period": W["cur12"] or "—", "unit": "건 · 경로 수",
                                   "method": "상황 검색어에 브랜드명이 든 묶음의 하한 합 · 같은 경로에 브랜드 검색어가 있는 경로 수",
                                   "source": "keyword_info · path_finder 원본 응답",
                                   "limits": "함께 검색됨은 연상 · 선호가 아니다 · 경로는 세션 인접"}})

    if not actions:
        actions.append({"type": "paragraph", "html": "순위 기준을 넘는 구매 상황이 없다 — 사전 보강 또는 분석 키워드 추가 후 다시 본다."})

    # ── 부록
    unc_rows = [{"q": r["keyword"], "v": r["volume_lo"]} for r in doc.get("unclassified_top") or []]
    appendix = [{"type": "paragraph", "html":
                 f"계산 정의 — 순위 = 12개월 검색량 하한이 {f_gate} 이상인 구매 상황의 브랜드 없는 검색 하한 순(가중 합성 점수 없음) · "
                 "검색량은 추세와 같은 창(기준월 제외)의 월 합. 추세 = 대표 검색어 월 합의 작년 같은 12개월 비교(기준월 제외) · "
                 f"작년 대비 ±{f_tpct} 미만은 보합. 계절 지수 = 달력 월 평균 ÷ 전체 월평균. 이번 산출물 소진 {f_cost}."},
                {"type": "paragraph", "html":
                 f"{KW} 함께 든 구매 상황 검색량은 {f_sit}, 그중 브랜드 없는 검색 {f_nb}다. "
                 "세션 인접 경로는 개인 여정이 아니다 · 상황 이름과 메시지 문장은 규칙 · 에이전트가 쓴 [추정]이다."}]
    if unc_rows:
        appendix.append({"type": "table", "caption": "미분류 상위 검색어 — 사전 보강 후보",
                         "columns": [{"key": "q", "label": "검색어"}, {"key": "v", "label": "12개월 하한", "num": True}],
                         "rows": unc_rows,
                         "meta": {"title": "미분류 상위 검색어", "takeaway": "상황이면 사전에 넣고 다시 집계한다(0크레딧)",
                                  "period": W["cur12"] or "—", "unit": "건", "method": "미분류 묶음 하한 상위",
                                  "source": "keyword_info 원본 응답", "limits": "구매 탐색어는 미분류가 아니라 비상황으로 둔다"}})

    # ── 답 · 받치는 사실 · 숫자 칩
    if top:
        lede = (f"먼저 메시지를 걸 구매 상황은 {j(Q(top), '이다')} — 브랜드 없이 가장 많이 찾는 상황이고 {trend_word(top)}."
                + (f" 다음은 브랜드 검색이 거의 없는 {j(Q(cand), '이다')}(선점 후보)." if cand else ""))
        lede = note("lede", "html", lede) + (f"<br><b>먼저 할 일</b> {tasks[0]['id']} · {tasks[0]['title']}" if tasks else "")
        summary_title = (f"브랜드 없이 가장 많이 찾는 구매 상황은 {j(Q(top), '이다')}"
                         + (f" — {j(Q(cand), '은는')} 브랜드 검색이 거의 없는 선점 후보다" if cand else ""))
    else:
        lede = "순위 기준을 넘는 구매 상황이 없다 — 사전을 보강하거나 분석 키워드를 더해 다시 집계한다."
        summary_title = "순위 기준을 넘는 구매 상황이 없다"
    support = []
    if top and second:
        support.append(f"{Q(top)} 브랜드 없는 검색 {per[top['cep']]['nb']} — 2위 {Q(second)} {per[second['cep']]['nb']}")
    if cand:
        p = per[cand["cep"]]
        support.append(f"{Q(cand)} 브랜드 검색 비중 {p['bshare']} · {yoy_txt(cand)}")
    if comp:
        p = per[comp["cep"]]
        support.append(f"{Q(comp)} 브랜드 검색 비중 {p.get('bshare', '—')}" + rival_txt(comp))
    kpis = []
    if top:
        p = per[top["cep"]]
        kpis.append({"fact": fid(p["nb"]), "label": f"{Q(top)} 브랜드 없는 검색(12개월)"})
        if "yoy" in p:
            kpis.append({"fact": fid(p["yoy"]), "label": "작년 같은 12개월 대비"})
        if "abs" in p:
            kpis.append({"fact": fid(p["abs"]), "label": "작년 대비 증감(건)"})
        if "bshare" in p:
            kpis.append({"fact": fid(p["bshare"]), "label": "그 상황의 브랜드 검색 비중"})

    summary = ([exhibit] if exhibit else []) + msgs + [implication, {"type": "tasks", "items": tasks} if tasks else None,
                                                       {"type": "risks", "items": risks}, {"type": "next", "steps": steps, "questions": questions}]
    summary = [b for b in summary if b] + findings
    sub = f"{m['gl']} · {m.get('domain') or '분야 미지정'}" + (f" — {a.subtitle_note}" if a.subtitle_note else "")
    rep = {
        "meta": {"title": f"{kw} 구매 상황 지도 — 어느 상황에 먼저 메시지를 걸까", "subtitle": sub,
                 "skill": "map-entry-situations", "version": a.version, "layout": "consulting"},
        "kpis": kpis, "support": support[:4],
        "boundary": (f"{m['data_ref_month']}까지의 검색에서 본 구매 상황(CEP — 사람들이 {j(kw, '을를')} 떠올리는 때 · 장소 · 대상 · 고민) 지도이며, "
                     "다음 성수기 · 구매 · 브랜드 연상(인식)은 관측하지 않았다"),
        "lede_html": lede,
        "scope": {"collected_at": m["queried_at"], "latest_month": m["data_ref_month"], "gl": m["gl"],
                  "selection": "분석 키워드 · 상황 탐침어의 연관 검색어(intent_finder) + 분석 키워드 앞 세션 인접 검색(path_finder) → 상황 사전 규칙 분류",
                  "missing": f"미반환 {len(m['not_returned'])}개 · 비교 창에 빈 달이 있는 검색어는 추세 모집단에서 뺌 · 지연 {m['lag_months']}개월",
                  "excluded": f"뜻 고정 제외(경계 밖) {len(m['excluded_boundary'])}개 · 같은 검색 중복 {m['dup_rows']}행 · 순위 기준 미만 상황 {len(gated)}개",
                  "windows": {"기준": W["prev12"], "비교": W["cur12"], "기준월": m["last_month"]}},
        "facts": facts,
        "sections": [{"kind": "summary", "title": summary_title, "blocks": summary},
                     {"kind": "trend", "title": "구매 상황마다 검색이 많은 달이 달라 작년 같은 12개월과만 견준다", "fold": True, "blocks": trend},
                     {"kind": "structure", "title": "브랜드 연결이 상황마다 달라 할 일도 지키기 · 선점 · 우회로 갈린다", "fold": True, "blocks": structure},
                     {"kind": "action", "title": "할 일마다 확대 · 수정 · 중단 조건을 미리 정해 둔다", "fold": True, "blocks": actions},
                     {"kind": "appendix", "title": "숫자가 어디서 왔나 — 계산 정의 · 미분류 · 호출 기록", "blocks": appendix}],
        "provenance": {"calls": calls, "currency": "크레딧", **({"estimate": a.estimate} if a.estimate else {})},
    }
    json.dump(rep, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"사실 {len(facts)}개 · 메시지 {len(msgs)}개 · 할 일 {len(tasks)}개 · 호출 {len(calls)}건 · 섹션 {len(rep['sections'])}개 → {a.out}")


if __name__ == "__main__":
    main()
