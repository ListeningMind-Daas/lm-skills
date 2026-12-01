#!/usr/bin/env python3
"""report.json 조립 — rank_brands.py 의 저장 결과 + 호출 원장 → 공통 렌더러 입력 (rank-category-brands STEP 7, 이 스킬 고유).

  python3 scripts/build_report.py --outdir out --category running-shoes-kr --ledger ledger.jsonl -o report.json

- 레이아웃은 «컨설팅 한 장»(meta.layout = consulting). 한 장은 요약 섹션에서 만든다:
  답(lede · support · 숫자 칩) → 핵심 그림(브랜드별 분야 검색량 막대 · 논브랜드 함께) → 메시지 2~3 → 의미 → 권고(할 일) → 위험 · 다음 질문.
  추이 · 점유 구조 · 판단 기준 카드 · 부록은 접힌 받침 자료다.
- 사실 목록(facts)은 out/ 의 CSV · 요약 JSON 값에서만 만든다. 문구의 숫자는 {{F…}} 로만 부른다.
- 문장은 값에서 고르는 틀 문장이다 — 방향어(늘었다/줄었다) · 순위 기준(증감률 · 절대 증감) · «1위보다 크다/작다» ·
  «절반 이상» · «순위가 바뀐다»는 값으로 정한다(렌더링 계약 §3-8).
- 확인은 할 일이 아니다 — «다음 기준월에도 이어지나» · «판매 순위와 같은 방향인가»는 결과별 행동을 붙인 다음 질문으로 둔다.
- 회사 맥락(자사 브랜드)을 모른다 — 할 일 문장은 관점 중립으로 쓴다(«대응하는 브랜드»).
- provenance.calls 는 log_call.py 가 쓴 원장(ledger.jsonl)에서 만든다 — 손으로 적지 않는다.
- 전년 검색량이 작은 브랜드(변화율 게이트 미만)의 변화율은 답 · 헤드라인 · 순위 문장의 주어로 쓰지 않는다(계약 T4).
- 요약 제목은 값에서 고른다 — 논브랜드가 1위 브랜드 몫 이상이고 «별칭 누락 의심»이 없을 때만 «브랜드 없는 검색이 가장 크다».
  의심 행이 있으면 논브랜드 몫을 판정 보류로 적고, 논브랜드 콘텐츠 할 일을 빼고, 의심 검색어 표를 부록에 넣는다.
"""
import argparse, csv, json, pathlib, re, sys

SKILL_MD = pathlib.Path(__file__).resolve().parents[1] / "SKILL.md"
LBL = {"real": "[실제 데이터]", "est": "[추정]", "asm": "[가정]", "gap": "[데이터 공백]"}


def skill_version():
    m = re.search(r'^\s*version:\s*"?([\d.]+)"?', SKILL_MD.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else "0"


VERSION = skill_version()   # 정본은 SKILL.md metadata.version


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def num(x):
    if x in ("", None):
        return None
    f = float(x)
    return int(f) if f.is_integer() and "." not in str(x) else f


def josa(word, a, b):
    """받침 여부로 조사를 고른다 — a = 받침 없을 때(가 · 는 · 를 · 와), b = 받침 있을 때(이 · 은 · 을 · 과)."""
    ch = word[-1] if word else ""
    if "가" <= ch <= "힣":
        return word + (b if (ord(ch) - 0xAC00) % 28 else a)
    return word + a


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="out")
    ap.add_argument("--category", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--estimate", type=float, help="호출 전 안내한 견적(1 × K1 + 10 × K2)")
    ap.add_argument("--subtitle-note", default="", help="부제 앞에 붙일 표시 — 견본은 «합성 픽스처 예시(assets/fixtures) — 실제 시장 값이 아니다»")
    ap.add_argument("-o", "--out", default="report.json")
    a = ap.parse_args()
    od, cat = pathlib.Path(a.outdir), a.category
    S = json.load(open(od / f"rank_summary_{cat}.json", encoding="utf-8"))
    rank = read(od / f"brand_rank_{cat}.csv")
    trend = read(od / f"brand_trend_{cat}.csv")
    seg = read(od / f"segment_rank_{cat}.csv")
    kmap_p = od / f"keyword_map_{cat}.csv"
    kmap = read(kmap_p) if kmap_p.is_file() else []
    calls = [json.loads(l) for l in open(a.ledger, encoding="utf-8") if l.strip()]
    if not calls:
        sys.exit("호출 원장이 비었다 — log_call.py 로 원본 응답마다 기록할 것")
    c_all = next((c["id"] for c in reversed(calls) if c.get("data_type") == "all"), calls[-1]["id"])
    c_ads = next((c["id"] for c in calls if c.get("data_type") == "ads_metrics"), c_all)
    genre = S["genre"] or cat
    W = S["windows"]
    brands = [r for r in rank if r["bucket_type"] == "brand" and r["rank_lo"]]
    brands.sort(key=lambda r: int(r["rank_lo"]))
    top = [r for r in brands if r["in_top"] == "1"]
    nb = next(r for r in rank if r["bucket_type"] == "nonbrand")
    if not brands:
        sys.exit("순위에 오른 브랜드가 없다 — 사전 · 2단 응답을 확인할 것")
    facts, n = {}, [0]

    def F(value, unit, label, source, calc, signed=False):
        n[0] += 1
        fid = f"F{n[0]}"
        facts[fid] = {"value": value, "unit": unit, "label": LBL[label], "source": source, "calc": calc,
                      **({"signed": True} if signed else {})}
        return "{{" + fid + "}}"

    fid = lambda ref: ref[2:-2]
    pctv = lambda x: round(float(x) * 100, 1)
    names = lambda rs: " · ".join(r["brand"] for r in rs)

    # ── 사실 — 1위 · 상위 3 · 논브랜드
    b1 = brands[0]
    B1 = b1["brand"]
    f_v1 = F(num(b1["volume_12m_lo"]), "건", "est", c_all, f"{B1} 12개월({W['y0']}) 분야 검색량 — 표기만 다른 검색어는 가장 큰 값 하나만 더한 보수 기준")
    f_s1 = F(pctv(b1["share_brandset_lo"]), "%", "est", c_all, "브랜드 검색 중 몫 = 이 브랜드 ÷ 사전 브랜드 합(보수 기준)")
    f_g1 = F(pctv(b1["share_genre_lo"]), "%", "est", c_all, "분야 전체 중 몫 = 이 브랜드 ÷ (브랜드 + 비교 + 논브랜드) 합(보수 기준)")
    top3 = brands[:3]
    s_t3 = sum(float(r["share_brandset_lo"]) for r in top3)
    f_t3 = F(round(s_t3 * 100, 1), "%", "est", c_all, "상위 3개 브랜드의 브랜드 검색 중 몫 합(보수 기준)")
    f_nb = F(pctv(nb["share_genre_lo"]), "%", "est", c_all, "논브랜드 분야 검색 ÷ 분야 전체(보수 기준)")
    f_nbv = F(num(nb["volume_12m_lo"]), "건", "real", c_all, f"논브랜드 분야 검색 12개월({W['y0']}) 합 — 보수 기준")
    nb_abs, nb_pct = num(nb["yoy_abs_12m"]), num(nb["yoy_12m"])
    f_nbp = F(nb_pct, "%", "real", c_all, "논브랜드 분야 검색 최근 12개월 ÷ 전년 12개월 − 1", signed=True) if nb_pct is not None else None
    f_nba = F(nb_abs, "건", "real", c_all, "논브랜드 분야 검색 최근 12개월 − 전년 12개월", signed=True) if nb_abs is not None else None
    sus = S.get("alias_suspect_nonbrand") or []
    f_sus = f_susv = None
    if sus:
        f_sus = F(len(sus), "행", "est", c_all, f"논브랜드로 판정됐지만 분야 이름 앞부분이 사전 브랜드와 닮은 검색어(12개월 {S['gates'].get('suspect_min_volume', 600)}건 이상)")
        f_susv = F(S["alias_suspect_nonbrand_volume"], "건", "real", c_all, "별칭 누락 의심 검색어의 12개월 검색량 합")
    flips = S["rank_flips"]
    f_flip = F(len(flips), "개", "est", c_all, "보수 기준과 표기 합산 기준에서 12개월 순위가 다른 브랜드 수") if flips else None
    f_susp = F(S["last_month_suspect"], "행", "real", c_all, f"기준월 {S['data_ref_month']} 전월 대비가 전년보다 30%p 이상 나쁜 검색어") if S["last_month_suspect"] else None
    alone1 = num(b1["brand_alone_12m"])
    f_al = F(alone1, "건", "real", c_ads, f"{B1} 브랜드명만 검색한 12개월 검색량(1차 선별 응답 · 순위 밖)") if alone1 else None

    # ── 사실 — 전년 대비(변화율 게이트 통과 브랜드만 순위)
    ranked_yoy = sorted([r for r in brands if r["rank_yoy"]], key=lambda r: int(r["rank_yoy"]))
    gated = [r for r in brands if r["yoy_gated_out"] == "1" and r["yoy_base_12m"]]
    up = ranked_yoy[0] if ranked_yoy and float(ranked_yoy[0]["yoy_12m"]) > 0 else None       # 증감률 1위 — 늘었을 때만 «오른다»
    by_abs = max(ranked_yoy, key=lambda x: float(x["yoy_abs_12m"])) if ranked_yoy else None
    if by_abs is not None and float(by_abs["yoy_abs_12m"]) <= 0:
        by_abs = None
    downs = [r for r in ranked_yoy if float(r["yoy_abs_12m"]) < 0]
    dec = min(downs, key=lambda x: float(x["yoy_abs_12m"])) if downs else None                # 절대 감소가 가장 큰 브랜드
    yf = {}

    def yoy_facts(r):
        if r["brand"] not in yf:
            b = r["brand"]
            yf[b] = {"p": F(num(r["yoy_12m"]), "%", "real", c_all, f"{b} 최근 12개월 ÷ 전년 12개월 − 1 (두 해 모두 값이 있는 검색어만)", signed=True),
                     "a": F(num(r["yoy_abs_12m"]), "건", "real", c_all, f"{b} 최근 12개월 − 전년 12개월", signed=True),
                     "b": F(num(r["yoy_base_12m"]), "건", "real", c_all, f"{b} 전년 12개월({W['y1']})"),
                     "c": F(num(r["yoy_compare_12m"]), "건", "real", c_all, f"{b} 최근 12개월({W['y0']})")}
        return yf[r["brand"]]

    U = yoy_facts(up) if up else None
    A = yoy_facts(by_abs) if by_abs and (not up or by_abs["brand"] != up["brand"]) else None
    D = yoy_facts(dec) if dec else None
    same_leader = bool(up and by_abs and up["brand"] == by_abs["brand"])

    nb_big = float(nb["share_genre_lo"] or 0) >= float(b1["share_genre_lo"] or 0)
    nb_terms = []
    for r in sorted([k for k in kmap if k.get("bucket") == "_논브랜드" and k.get("group_rep") == k.get("keyword") and not k.get("excluded_reason")],
                    key=lambda k: -float(k.get("volume_y0") or 0)):
        if r["keyword"] not in nb_terms:
            nb_terms.append(r["keyword"])
    nb_terms = nb_terms[:3]

    # ── 할 일 — 순서는 값에서: 논브랜드가 가장 크고 의심이 없으면 분야 콘텐츠가 먼저, 아니면 오르는 브랜드 대응이 먼저
    T = []
    if up:
        ub = up["brand"]
        T.append({"key": "rise", "title": f"빠르게 오르는 {ub}에 맞춘 브랜드 대응 메시지를 정한다",
                  "owner": "브랜드 · 카테고리 담당자",
                  "why": f"{ub} 전년 대비 {U['p']}({U['a']}) — 증감률 1위" + (" · 절대 증감도 1위" if same_leader else ""),
                  "kpi": {"metric": f"{josa(ub, '와', '과')} 대응하는 브랜드의 {genre} 분야 검색량 차이(같은 정의)", "baseline": f"{ub} 최근 12개월 {U['c']}",
                          "rule": "차이가 줄면 메시지를 넓힌다 · 벌어지면 메시지를 바꾼다"},
                  "keywords": [f"{ub} {genre}"],
                  "evidence": [fid(U["p"]), fid(U["a"]), fid(U["b"]), fid(U["c"])],
                  "hypothesis": f"{ub}의 상승이 이어지면 {genre} 분야 검색 순위가 바뀐다 — 그 전에 {josa(ub, '와', '과')} 견주는 검색에 낼 메시지를 정해 두면 대응이 늦지 않다.",
                  "deliverable": f"{ub} 대비 메시지 초안 · 견줄 검색어 목록(브랜드 사전의 별칭 · 모델 기준)",
                  "internal_data": "브랜드별 판매량 · 매장/온라인 유입 수(값은 내부에서만 대조)",
                  "criteria": {"expand": f"다음 기준월에도 {ub}의 증감 방향이 같으면 메시지를 매체로 넓힌다",
                               "revise": "증감률은 높지만 절대 증감이 작아지면 대상 검색어를 좁힌다",
                               "stop": "검색 증가가 내부 판매 · 유입과 반복해서 어긋나면 이 대응을 멈춘다"}})
    if not sus:
        t_kw = " · ".join(f"«{x}»" for x in nb_terms[:2]) or "브랜드 없는 분야 검색"
        T.append({"key": "nonbrand", "title": f"{t_kw} 같은 브랜드 없는 검색을 잡는 분야 콘텐츠를 만든다",
                  "owner": "콘텐츠 · 검색 광고 담당자",
                  "why": f"논브랜드가 분야 전체의 {f_nb} — 1위 {B1}의 {f_g1}보다 " + ("크다" if nb_big else "작다"),
                  "kpi": {"metric": "논브랜드 검색어에서 그 콘텐츠의 노출 · 유입(사내 지표)", "baseline": "",
                          "rule": "유입이 늘면 다음 논브랜드 검색어로 넓힌다 · 늘지 않으면 주제를 바꾼다"},
                  "keywords": nb_terms,
                  "evidence": [fid(f_nb), fid(f_nbv), fid(f_g1)],
                  "hypothesis": f"브랜드를 정하기 전 {genre} 검색에서 보이는 브랜드가 다음 선택 후보에 오를 수 있다.",
                  "deliverable": "논브랜드 상위 검색어별 분야 콘텐츠(고르는 법 · 비교 기준) 초안",
                  "internal_data": "콘텐츠 노출 · 유입 · 전환(사내 지표)",
                  "criteria": {"expand": "유입이 늘면 다음 논브랜드 검색어로 넓힌다",
                               "revise": "노출은 되지만 유입이 없으면 주제를 바꾼다",
                               "stop": "사전을 보강한 뒤 논브랜드 몫이 1위 브랜드 몫보다 작아지면 우선순위를 내린다"}})
    T.append({"key": "leader", "title": f"1위 {B1}의 몫을 기준선으로 브랜드별 검색 목표 몫을 정한다",
              "owner": "브랜드 · 카테고리 담당자, 리서처",
              "why": f"{B1} 브랜드 검색 중 {f_s1} · 상위 3개 합 {f_t3}",
              "kpi": {"metric": "브랜드 검색 중 몫(같은 정의 · 보수 기준)", "baseline": f"{B1} {f_s1}",
                      "rule": "목표 몫에 다가가면 유지 · 멀어지면 할 일 순서를 바꾼다"},
              "keywords": [f"{B1} {genre}"],
              "evidence": [fid(f_v1), fid(f_s1), fid(f_t3)],
              "hypothesis": f"1위 {B1}의 몫을 기준선으로 두면 브랜드마다 쫓을 목표 몫을 같은 정의로 정할 수 있다.",
              "deliverable": "브랜드별 목표 몫 표(보수 · 표기 합산 두 기준)",
              "internal_data": "브랜드별 판매 몫(값은 내부에서만 대조)",
              "criteria": {"expand": "검색 몫과 판매 몫이 같은 방향이면 목표 몫을 계획 지표로 쓴다",
                           "revise": "별칭 누락 의심 · 순위 뒤집힘이 나오면 사전을 고친 뒤 목표를 다시 정한다",
                           "stop": "검색 순위와 판매 순위가 반복해서 어긋나면 이 지표를 결정 근거에서 뺀다"}})
    if nb_big and not sus:
        T.sort(key=lambda t: {"nonbrand": 0, "rise": 1, "leader": 2}[t["key"]])
    for i, t in enumerate(T, 1):
        t["id"] = f"A{i}"
    tid = {t["key"]: t["id"] for t in T}

    # ── 답 · 받침 사실
    if up and same_leader:
        rise_txt = f"{josa(up['brand'], '가', '이')} 전년 대비 {U['p']}({U['a']})로 가장 빠르게 · 가장 많이 오른다"
    elif up:
        rise_txt = f"{josa(up['brand'], '가', '이')} 전년 대비 {U['p']}({U['a']})로 가장 빠르게 오른다" + \
                   (f"(절대 증감 1위는 {by_abs['brand']} {A['a']})" if A else "")
    else:
        rise_txt = "전년보다 검색이 늘어난 브랜드는 없다"
    if sus:
        answer = f"{genre} 분야 검색 1위는 {josa(B1, '고', '이고')} {rise_txt} — 논브랜드 몫은 별칭이 빠졌을 수 있어 판정을 미룬다."
    elif nb_big:
        answer = f"{genre} 분야 검색의 가장 큰 몫({f_nb})은 브랜드를 정하지 않은 검색이고, 브랜드 중엔 {josa(B1, '가', '이')} 1위, {rise_txt}."
    else:
        answer = f"{genre} 분야 검색 1위는 {B1}(분야 전체 중 {f_g1}), {rise_txt}."
    lede_html = f"{answer}<br><b>먼저 할 일</b> {T[0]['id']} · {T[0]['title']}"
    support = [f"{B1} — {genre}가 붙은 검색 12개월 {f_v1}, 브랜드 검색 중 {f_s1} · 분야 전체 중 {f_g1}."]
    if U:
        support.append(f"{up['brand']} — 전년 12개월 {U['b']} → 최근 12개월 {U['c']}.")
    support.append(f"논브랜드 분야 검색 12개월 {f_nbv} — 분야 전체의 {f_nb}." + (" 별칭 누락 의심 검색어가 섞여 있다." if sus else ""))
    kpis = [{"fact": fid(f_s1), "label": f"1위 {B1} · 브랜드 검색 중 몫"},
            {"fact": fid(f_nb), "label": "논브랜드 · 분야 전체 중 몫" + (" (판정 보류)" if sus else "")}]
    if U:
        kpis += [{"fact": fid(U["p"]), "label": f"{up['brand']} · 전년 대비 증감률(1위)"},
                 {"fact": fid(U["a"]), "label": f"{up['brand']} · 전년 대비 증감(건)"}]
    if A:
        kpis.append({"fact": fid(A["a"]), "label": f"{by_abs['brand']} · 절대 증감 1위(건)"})

    # ── 핵심 그림 — 브랜드별 분야 검색량 막대(논브랜드 함께) · 1위와 가장 빠른 상승 표시
    bars = [(r["brand"], num(r["volume_12m_lo"]), num(r["yoy_abs_12m"])) for r in top] + \
           [("논브랜드 분야 검색", num(nb["volume_12m_lo"]), nb_abs)]
    bars.sort(key=lambda x: -(x[1] or 0))

    def tagname(b):
        tags = (["1위"] if b == B1 else []) + (["가장 빠른 상승"] if up and b == up["brand"] else [])
        return b + (" · " + " · ".join(tags) if tags else "")
    exhibit = {"type": "chart", "chart": "bar",
               "meta": {"title": f"브랜드별 {genre} 분야 검색량 — 논브랜드와 함께",
                        "takeaway": (f"막대 중 가장 긴 것은 브랜드 없는 검색이고, 브랜드 중엔 {josa(B1, '가', '이')} 가장 길다."
                                     if nb_big else f"브랜드 중 {josa(B1, '가', '이')} 가장 길고, 논브랜드 검색보다도 길다.")
                                    + (f" 옆 숫자의 절대 증감은 {josa(up['brand'], '가', '이')} 브랜드 중 가장 크다." if same_leader else ""),
                        "period": W["y0"], "unit": "건(12개월 합) · 옆 숫자 = 전년 대비 절대 증감(건)",
                        "method": "분야 이름이 붙은 검색만 센다 · 표기만 다른 검색어는 가장 큰 값 하나만 더한다(보수 기준) · 절대 증감 = 최근 12개월 − 전년 12개월(두 해 모두 값이 있는 검색어만)",
                        "source": "keyword_info 월별 검색량 응답(호출 기록 참고)",
                        "limits": "검색량 기준 근사 — 판매 점유가 아니다 · 사전에 없는 브랜드는 논브랜드로 잡힌다 · 여러 브랜드를 함께 찾는 비교 검색은 막대에 없다"},
               "data": {"labels": [tagname(b) for b, _, _ in bars], "values": [v for _, v, _ in bars],
                        "abs": [x for _, _, x in bars], "value_unit": "건"}}

    # ── 메시지 2~3 (구도 · 변화 · 논브랜드 — 겹치지 않게)
    msgs = []
    half = float(b1["share_brandset_lo"]) >= 0.5
    pts = [f"{B1} — 12개월 {f_v1}, 브랜드 검색 중 {f_s1}",
           f"상위 3개({names(top3)})의 몫 합 — 브랜드 검색 중 {f_t3}"]
    if flips:
        pts.append(f"표기를 모두 더해 세면 순위가 바뀌는 브랜드 {f_flip}({', '.join(flips)})" +
                   (" — 1위도 세는 방법에 따라 바뀐다" if B1 in flips else " — 1위는 두 기준에서 같다"))
    if f_al:
        pts.append(f"{B1} 브랜드명만 검색한 {f_al}은 다른 품목 수요가 섞여 순위에서 뺐다")
    if flips and B1 not in flips:
        so = f"{josa(genre, '를', '을')} 찾을 때 가장 먼저 떠올리는 브랜드는 {josa(B1, '지만', '이지만')}, 2위 아래는 세는 방법에 따라 자리가 바뀔 만큼 가깝다 (해석)"
    elif flips:
        so = "1위부터 세는 방법에 따라 자리가 바뀐다 — 순위보다 몫의 크기로 읽는다 (해석)"
    else:
        so = f"{josa(genre, '를', '을')} 찾을 때 가장 먼저 떠올리는 브랜드는 {josa(B1, '고', '이고')}, 세는 방법을 바꿔도 상위 순위가 같다 (해석)"
    msgs.append({"type": "message", "id": "M1",
                 "head": (f"{josa(B1, '가', '이')} 브랜드 검색의 절반 이상을 쥔 1강 구도다" if half
                          else f"{josa(B1, '가', '이')} 1위지만 한 브랜드가 쥔 구도는 아니다"),
                 "points": pts[:5], "so_what": so, "strength": "중간" if flips else "높음",
                 "note": "순위가 세는 방법(보수 · 표기 합산)에 따라 바뀌는 브랜드가 있다" if flips else "두 세는 방법의 순위가 같다"})
    if ranked_yoy:
        if up and same_leader:
            head = f"{josa(up['brand'], '가', '이')} 증감률 · 절대 증감 모두 1위로 가장 크게 오른다"
        elif up:
            head = f"증감률 1위는 {up['brand']}, 절대 증감 1위는 {josa(by_abs['brand'], '다', '이다') if by_abs else '없다'}"
        else:
            head = "전년보다 검색이 늘어난 브랜드가 없다"
        p2 = []
        if U:
            p2.append(f"{up['brand']} — 전년 12개월 {U['b']} → 최근 12개월 {U['c']}, {U['p']}({U['a']})")
        if A:
            p2.append(f"절대 증감 1위 {by_abs['brand']} — {A['a']}({A['p']})")
        if D:
            p2.append(f"{dec['brand']} — {D['p']}({D['a']}), 줄어든 브랜드 중 절대 감소가 가장 크다")
        if gated:
            p2.append(f"전년 검색량이 작은 {josa(names(gated), '는', '은')} 비율이 크게 나오기 쉬워 증감률 순위에서 뺐다")
        if f_nbp and f_nba:
            p2.append(f"분야 전체의 바탕인 논브랜드 검색은 전년보다 {f_nbp}({f_nba}) " + ("늘었다" if nb_abs > 0 else "줄었다" if nb_abs < 0 else "같다"))
        while len(p2) < 2:
            p2.append("한 해(최근 12개월 대 전년 12개월) 비교다 — 세 해 흐름은 받침 자료의 선 그림에 있다")
        if up:
            so2 = f"1위 구도보다 {up['brand']}의 추격이 다음 순위 변화를 가를 수 있다 — 원인(출시 · 광고 · 이슈)은 이 자료로 판정하지 않는다 (가설)"
        else:
            so2 = "분야 안에서 검색이 늘어나는 브랜드가 없다 — 분야 관심이 브랜드 밖으로 옮겨 가는지 논브랜드 흐름과 함께 본다 (해석)"
        msgs.append({"type": "message", "id": "M2", "head": head, "points": p2[:5], "so_what": so2, "strength": "중간",
                     "note": "한 해 비교 한 번이다 — 한 해 변화로 지속 성장을 판정하지 않는다"})
    p3 = [f"논브랜드 분야 검색 — 12개월 {f_nbv}, 분야 전체 중 {f_nb}",
          f"1위 {B1}의 분야 전체 중 몫 — {f_g1}"]
    if nb_terms:
        p3.append("논브랜드 상위 검색어 — " + " · ".join(f"«{x}»" for x in nb_terms))
    if sus:
        p3.append(f"논브랜드로 잡힌 검색어 {f_sus}(12개월 {f_susv})이 사전 브랜드와 닮았다 — 별칭 누락 의심")
    if sus:
        h3 = "논브랜드 몫은 별칭이 빠졌을 수 있어 판정을 미룬다"
        so3 = "사전을 보강하기 전에는 논브랜드 몫도 브랜드 순위도 실제와 다를 수 있다 (해석)"
        st3, nt3 = "낮음", "별칭 누락 의심 검색어가 논브랜드에 섞여 있다"
    elif nb_big:
        h3 = "분야 검색의 가장 큰 몫은 브랜드를 정하지 않은 검색이다 — 1위 브랜드 몫보다 크다"
        so3 = "브랜드를 고르기 전 단계의 검색이 크다 — 이 검색에서 보이는 브랜드가 다음 선택 후보에 오를 여지가 있다 (가설)"
        st3, nt3 = "중간", "사전에 없는 브랜드는 논브랜드로 잡혀 이 몫을 키울 수 있다"
    else:
        h3 = "논브랜드 검색은 1위 브랜드 몫보다 작다 — 분야 관심이 이미 브랜드 이름으로 들어온다"
        so3 = "분야 관심의 큰 몫을 브랜드 검색이 차지한다 — 브랜드 사이의 몫 다툼이 먼저다 (해석)"
        st3, nt3 = "중간", "사전에 없는 브랜드는 논브랜드로 잡힌다"
    msgs.append({"type": "message", "id": "M3", "head": h3, "points": p3, "so_what": so3, "strength": st3, "note": nt3})

    gist = {"rise": f"빠르게 오르는 {up['brand']}에 맞춘 대응 메시지" if up else "",
            "nonbrand": "브랜드 없는 분야 검색을 잡는 콘텐츠", "leader": ""}
    first_two = [gist[t["key"]] for t in T if gist[t["key"]]][:2]
    impl = {"type": "implication",
            "html": ("논브랜드 몫은 사전(별칭)을 보강한 뒤 다시 정하고, " if sus else "") +
                    (f"1위 {B1}의 몫을 목표를 정하는 기준선으로 두고, " +
                     josa(f"{josa(first_two[0], '와', '과')} {first_two[1]}" if len(first_two) == 2 else first_two[0], "를", "을")
                     + " 먼저 검토하기를 권함." if first_two else
                     f"1위 {B1}의 몫을 기준선으로 브랜드별 목표 몫을 먼저 정하기를 권함."),
            "unreviewed": ["제작 · 매체 비용", "판매 · 재고 · 가격 자료", "어느 브랜드의 입장인지(회사 맥락 없음 — 할 일은 관점 중립으로 썼다)"]}
    task_block = {"type": "tasks", "items": [{"id": t["id"], "title": t["title"], "owner": t["owner"], "why": t["why"], "kpi": t["kpi"],
                                              "keywords": t["keywords"]} for t in T]}
    risks = ["검색은 판매가 아니다 — 검색 순위 · 몫은 관심의 크기이지 판매 순위 · 판매 점유가 아니다",
             "사전에 없는 브랜드 · 별칭은 논브랜드로 잡혀 논브랜드 몫이 커지고 그 브랜드는 작게 잡힌다",
             f"브랜드명만 검색한 것 · {genre}가 붙지 않은 브랜드 검색은 다른 품목 수요가 섞여 뺐다 — 분야 이름 없이 모델명만 찾는 수요는 사전 모델 목록에 없으면 빠진다",
             f"마지막 달({S['data_ref_month']})은 덜 찼을 수 있어 빼고 {S['analysis_end_month']}까지 본다",
             "순위 변화의 원인(출시 · 광고 · 이슈 · 가격)은 이 자료로 판정하지 않는다"]
    if seg:
        risks.append("성별 · 연령대 값은 대표 검색어의 성 · 연령 비율로 나눈 추정이다")
    else:
        risks.append(f"성별 · 연령대 순위 — {S['segment_status']}")
    if S["chg3y_unavailable"]:
        risks.append(f"세 해 흐름은 {', '.join(S['chg3y_unavailable'])}에서 계산하지 못했다(빈 해가 있어 0 으로 채우지 않았다)")
    steps = [" → ".join(f"{t['id']} {t['title']}" for t in T)]
    questions = []
    if up:
        questions.append({"q": f"{up['brand']}의 상승은 다음 기준월에도 이어지나",
                          "how": "같은 브랜드 사전 · 같은 정의로 다음 기준월에 이 스킬을 다시 돌린다",
                          "cost": "이번과 같은 견적(1차 선별 검색어당 1 크레딧 + 월별 조회 검색어당 10 크레딧)",
                          "branches": [{"if": "이어지면", "then": f"{tid['rise']} 메시지를 매체로 넓힌다"},
                                       {"if": "꺾이면", "then": f"{josa(tid['rise'], '를', '을')} 멈추고 {tid['leader']}의 목표 몫으로 돌아간다"}]})
    if sus:
        questions.append({"q": "별칭을 보강하면 논브랜드 몫이 1위 브랜드 몫 아래로 줄어드나",
                          "how": "부록의 별칭 누락 의심 검색어를 사전에 넣고 다시 돌린다",
                          "cost": "다시 돌리는 견적만큼",
                          "branches": [{"if": "1위 브랜드 몫 아래로 줄면", "then": "브랜드 대응과 목표 몫을 먼저 한다"},
                                       {"if": "그래도 크면", "then": "브랜드 없는 분야 검색을 잡는 콘텐츠를 할 일에 넣는다"}]})
    elif flips:
        questions.append({"q": f"표기를 모두 더해 세면 바뀌는 순위({', '.join(flips)})는 같은 검색인가",
                          "how": "받침 자료의 순위 표에서 두 기준 값이 다른 브랜드의 검색어를 사전 담당자가 본다",
                          "cost": "추가 크레딧 없음 — 저장 결과",
                          "branches": [{"if": "같은 검색이면", "then": f"표기 합산 순위로 {tid['leader']}의 목표 몫을 다시 정한다"},
                                       {"if": "다른 제품 검색이면", "then": "보수 기준 순위를 그대로 쓴다"}]})
    questions.append({"q": "검색 순위가 사내 판매 순위와 같은 방향인가",
                      "how": "브랜드별 판매 · 유입 자료를 이 순위표와 나란히 둔다",
                      "cost": "추가 크레딧 없음 — 사내 자료",
                      "branches": [{"if": "같은 방향이면", "then": f"검색 몫을 {tid['leader']} 목표 몫의 근거로 쓴다"},
                                   {"if": "어긋나면", "then": "검색 몫은 관심 지표로만 두고 결정 근거에서 뺀다"}]})

    if sus:
        s_title = f"{josa(B1, '가', '이')} 분야 검색 1위 — 논브랜드 몫은 별칭 누락 의심으로 판정 보류"
    elif nb_big:
        s_title = f"분야 검색의 가장 큰 몫은 브랜드 없는 검색이고, 브랜드 중엔 {josa(B1, '가', '이')} 1위다"
    else:
        s_title = f"{josa(B1, '가', '이')} 분야 검색 1위다"
    if up:
        s_title += f" · {josa(up['brand'], '가', '이')} 가장 빠르게 오른다"
    summary_blocks = [exhibit] + msgs + [impl, task_block, {"type": "risks", "items": risks},
                                         {"type": "next", "steps": steps, "questions": questions}]

    # ── 받침 — 추이
    rows = []
    for r in top:
        row = {"brand": r["brand"], "b": num(r["yoy_base_12m"]), "c": num(r["yoy_compare_12m"]),
               "d": num(r["yoy_abs_12m"]), "p": num(r["yoy_12m"]), "q": num(r["yoy_3m"])}
        if r["yoy_gated_out"] == "1":
            row["note"] = "전년 검색량이 작거나 빈 달이 있어 증감률을 비우고 순위에서 뺐다 [데이터 공백]"
        rows.append(row)
    trend_blocks = [{
        "type": "table", "caption": "상위 브랜드의 전년 대비 — 두 해 모두 값이 있는 검색어끼리",
        "columns": [{"key": "brand", "label": "브랜드"}, {"key": "b", "label": f"전년 12개월 {W['y1']}", "role": "base"},
                    {"key": "c", "label": f"최근 12개월 {W['y0']}", "role": "compare"},
                    {"key": "d", "label": "절대 증감", "role": "abs_change"}, {"key": "p", "label": "증감률", "role": "pct_change"},
                    {"key": "q", "label": "최근 3개월 전년비 %", "num": True}],
        "rows": rows,
        "meta": {"period": f"{W['y1']} 대비 {W['y0']}", "unit": "건 · %",
                 "method": "두 해 모두 값이 있는 검색어만 더한 합의 비율 · 응답의 추세 필드는 쓰지 않음",
                 "source": "keyword_info 월별 검색량 응답",
                 "limits": "전년 검색량이 작은 브랜드는 증감률을 비운다 · 검색은 관심 신호이며 판매가 아니다"}}]
    tr = {t["brand"]: t for t in trend}
    t5 = [r["brand"] for r in top[:5] if tr.get(r["brand"], {}).get("volume_y2")]
    if t5:
        rising3 = [b for b in t5 if (num(tr[b]["volume_y2"]) or 0) < (num(tr[b]["volume_y1"]) or 0) < (num(tr[b]["volume_y0"]) or 0)]
        trend_blocks.append({
            "type": "chart", "chart": "line",
            "meta": {"title": "상위 브랜드의 세 해 검색량(12개월 합)",
                     "takeaway": (f"{josa(' · '.join(rising3), '는', '은')} 세 해 연속 늘었다." if rising3 else "세 해 연속 늘어난 상위 브랜드는 없다."),
                     "period": f"{W['y2']} · {W['y1']} · {W['y0']}", "unit": "건(12개월 합)",
                     "method": "분석 월로 끝나는 12개월 창 셋 · 세 해 모두 값이 있는 검색어만 더해 해마다 같은 검색어를 견준다",
                     "source": "keyword_info 월별 검색량 응답",
                     "limits": "응답 시계열이 짧거나 빈 달이 있는 브랜드는 빠진다"},
            "data": {"x": ["2년 전", "전년", "최근"],
                     "series": [{"name": b, "values": [num(tr[b]["volume_y2"]), num(tr[b]["volume_y1"]), num(tr[b]["volume_y0"])]} for b in t5],
                     "normalized": False}})
    if ranked_yoy:
        trend_blocks.append({
            "type": "chart", "chart": "bar",
            "meta": {"title": "전년 대비 증감률 — 증감률 순위에 든 브랜드",
                     "takeaway": (f"증감률 · 절대 증감 1위가 모두 {up['brand']}다." if same_leader else
                                  f"증감률 1위는 {up['brand']}, 절대 증감 1위는 {josa(by_abs['brand'], '다', '이다') if by_abs else '없다'}." if up else
                                  "증감률이 양수인 브랜드가 없다."),
                     "period": f"{W['y1']} 대비 {W['y0']}", "unit": "% · 절대 증감 건", "method": "최근 12개월 ÷ 전년 12개월 − 1",
                     "source": "keyword_info 월별 검색량 응답", "limits": "전년 검색량이 작은 브랜드는 표시하지 않는다"},
            "data": {"labels": [r["brand"] for r in ranked_yoy], "values": [num(r["yoy_12m"]) for r in ranked_yoy],
                     "abs": [num(r["yoy_abs_12m"]) for r in ranked_yoy], "value_unit": "%"}})
    t_title = (f"{josa(up['brand'], '가', '이')} 전년보다 가장 크게 늘었다" if up and same_leader else
               f"증감률은 {up['brand']}, 절대 증감은 {josa(by_abs['brand'], '가', '이') if by_abs else '늘어난 브랜드 없이 증감률만'} 가장 크다" if up else
               "전년보다 검색이 늘어난 브랜드가 없다") + (f" · {josa(dec['brand'], '는', '은')} 줄었다" if dec else "")

    # ── 받침 — 몫의 구조
    share_rows = [{"rank": f"{r['rank_lo']} / {r['rank_hi']}", "brand": r["brand"], "lo": num(r["volume_12m_lo"]),
                   "hi": num(r["volume_12m_hi"]), "sb": pctv(r["share_brandset_lo"]), "sg": pctv(r["share_genre_lo"]),
                   **({"note": "표기를 모두 더해 세면 순위가 다르다 [추정]"} if r["rank_flip"] == "yes" else {})}
                  for r in top]
    share_rows.append({"rank": "—", "brand": "논브랜드 분야 검색", "lo": num(nb["volume_12m_lo"]), "hi": num(nb["volume_12m_hi"]),
                       "sb": None, "sg": pctv(nb["share_genre_lo"])})
    struct = [{"type": "table", "caption": "검색 몫 — 브랜드 검색 중 몫과 분야 전체 중 몫",
               "columns": [{"key": "rank", "label": "순위 보수 / 표기 합산"}, {"key": "brand", "label": "브랜드"},
                           {"key": "lo", "label": "12개월 보수 기준", "num": True}, {"key": "hi", "label": "12개월 표기 합산", "num": True},
                           {"key": "sb", "label": "브랜드 검색 중 %", "num": True}, {"key": "sg", "label": "분야 전체 중 %", "num": True}],
               "rows": share_rows,
               "meta": {"period": W["y0"], "unit": "건 · %", "method": "보수 기준 = 표기만 다른 검색어 중 가장 큰 값 하나만 더함 · 표기 합산 = 모두 더함 · 같은 검색의 중복은 한 번만",
                        "source": "keyword_info 월별 검색량 응답", "limits": "검색량 기준 근사 — 판매 점유가 아니다 · 브랜드명만 검색한 것은 뺐다"}}]
    if seg:
        sb = [r["brand"] for r in top if any(s["brand"] == r["brand"] for s in seg)]
        cols = list(dict.fromkeys((s["segment_type"], s["segment"], s["segment_label"]) for s in seg))
        look = {(s["brand"], s["segment_type"], s["segment"]): s for s in seg}
        struct.append({
            "type": "chart", "chart": "heatmap",
            "meta": {"title": "성별 · 연령대 지수 — 그 세그먼트 안 몫 ÷ 전체 몫", "takeaway": "지수가 높은 칸은 그 세그먼트에서 상대적으로 더 많이 검색되는 브랜드다.",
                     "period": W["y0"], "unit": "지수(전체 몫과 같으면 기준값) · 칸 아래 절대 검색량 추정",
                     "method": "브랜드 12개월 보수 기준 검색량 × 대표 검색어 성 · 연령 비율(검색량 가중)", "source": "keyword_info 성 · 연령 응답",
                     "limits": "성별과 연령대는 따로 계산한다 · 비율 기간은 응답 사양을 따른다 · 순위는 세그먼트 검색량이 충분한 브랜드만"},
            "data": {"rows": sb, "cols": [c[2] for c in cols],
                     "values": [[num(look[(b, c[0], c[1])]["index_vs_all"]) if (b, c[0], c[1]) in look else None for c in cols] for b in sb],
                     "raw": [[num(look[(b, c[0], c[1])]["segment_volume_12m"]) if (b, c[0], c[1]) in look else None for c in cols] for b in sb]}})
        seg_rows = []
        for c in cols:
            ranked = sorted([s for s in seg if (s["segment_type"], s["segment"]) == c[:2] and s["rank_in_segment"]],
                            key=lambda s: int(s["rank_in_segment"]))
            seg_rows.append({"seg": c[2], "r1": ranked[0]["brand"] if ranked else "—",
                             "r2": ranked[1]["brand"] if len(ranked) > 1 else "—", "r3": ranked[2]["brand"] if len(ranked) > 2 else "—"})
        struct.append({"type": "table", "caption": "성별 · 연령대별 순위 — 세그먼트 검색량이 충분한 브랜드",
                       "columns": [{"key": "seg", "label": "세그먼트"}, {"key": "r1", "label": "1위"},
                                   {"key": "r2", "label": "2위"}, {"key": "r3", "label": "3위"}],
                       "rows": seg_rows,
                       "meta": {"period": W["y0"], "unit": "순위", "method": "세그먼트 추정 검색량 내림차순",
                                "source": "keyword_info 성 · 연령 응답", "limits": "세그먼트 검색량이 작거나 성 · 연령 값이 모자란 브랜드는 순위에 없다 [가정]"}})
    else:
        struct.append({"type": "paragraph", "html": f"성별 · 연령대 순위 — {S['segment_status']}."})

    # ── 받침 — 판단 기준 카드(할 일과 같은 id)
    acts = [{"type": "action", "id": t["id"], "evidence": t["evidence"], "hypothesis": t["hypothesis"], "deliverable": t["deliverable"],
             "owner_role": t["owner"], "internal_data": t["internal_data"], "criteria": t["criteria"]} for t in T]

    gl = [r for r in rank if r["bucket_type"] == "brand" and not r["rank_lo"]]
    appendix = [{"type": "paragraph", "html":
                 f"데이터 기준월 {S['data_ref_month']} / 조회일 {S['queried_at']} / 지연 {S['lag_months']}개월. "
                 f"분석 기간은 {S['analysis_end_month']}로 끝나는 12개월 셋({W['y2']} · {W['y1']} · {W['y0']})이다. "
                 "순위는 12개월 검색량 보수 기준(표기만 다른 검색어는 가장 큰 값 하나만)이고, 몫은 «브랜드 검색 중»과 «분야 전체(논브랜드 포함) 중» 두 가지로 낸다. "
                 "브랜드명만 검색한 것 · 분야 이름 없는 브랜드 검색은 다른 품목 수요가 섞여 순위 · 몫에서 뺐다. "
                 "증감률 순위에 넣을 전년 검색량 하한 · 세그먼트 순위에 넣을 검색량 하한 · 해마다 같은 검색어만 견주는 규칙은 [가정]이다."},
                {"type": "paragraph", "html":
                 f"데이터 공백 — 전년 검색량이 작아 증감률 순위에서 뺀 브랜드: {names(gated) or '없음'} · 세 해 흐름 계산 불가: {', '.join(S['chg3y_unavailable']) or '없음'} · "
                 f"월별 검색량 없음: {names(gl) or '없음'} · 별칭 누락 의심: {'있음' if (S['alias_suspect'] or sus) else '없음'}"
                 + (f" · 마지막 달 이상 의심 검색어 {f_susp}(그 달은 집계에서 뺐다)" if f_susp else "") + "."}]
    if sus:
        appendix.append({"type": "table", "caption": "별칭 누락 의심 — 논브랜드로 잡혔지만 사전 브랜드와 닮은 검색어",
                         "columns": [{"key": "q", "label": "검색어"}, {"key": "v", "label": "12개월 검색량"},
                                     {"key": "b", "label": "닮은 브랜드"}],
                         "rows": [{"q": x["keyword"], "v": x["volume_12m"], "b": x["near_brand"]} for x in sus[:15]],
                         "meta": {"period": W["y0"], "unit": "건", "method": "분야 이름 앞부분이 사전의 이름 · 별칭 · 모델과 겹치는 논브랜드 검색어",
                                  "source": "keyword_info 응답(1차 선별 · 월별 조회)", "limits": "의심이지 판정이 아니다 — 사전을 고쳐 다시 돌린 뒤 판단한다 [추정]"}})

    excluded = "브랜드명만 검색한 것 · 분야 이름 없는 브랜드 검색(다른 품목 수요) · 사전의 제외 규칙 · 같은 검색의 중복"
    report = {
        "meta": {"title": f"{genre} 브랜드 검색 순위", "subtitle": (f"{a.subtitle_note} · " if a.subtitle_note else "") + f"{S['gl']} · 분석 월 {S['analysis_end_month']}",
                 "skill": "rank-category-brands", "version": VERSION, "layout": "consulting"},
        "kpis": kpis,
        "support": support,
        "boundary": f"{S['analysis_end_month']}까지의 {genre} 분야 검색 관심 순위이며, 판매 점유 · 원인 · 기준월 이후 변화는 관측하지 않았다",
        "lede_html": lede_html,
        "scope": {"collected_at": S["queried_at"], "latest_month": S["analysis_end_month"], "gl": S["gl"],
                  "selection": "사용자가 확인한 브랜드 사전(정식명 · 별칭 · 모델)에 분야 이름을 붙인 검색어 → 1차 검색량 선별 → 통과분 월별 · 성연령 조회",
                  "missing": "빈 달은 0 으로 바꾸지 않았다 — 기간에 빈 달이 있는 검색어는 그 비교에서 뺐다",
                  "excluded": excluded,
                  "windows": {"최근 12개월": W["y0"], "전년 12개월": W["y1"], "2년 전 12개월": W["y2"], "최근 3개월": W["l3"]}},
        "facts": facts,
        "provenance": {"calls": [{k: v for k, v in c.items() if k != "data_type"} for c in calls], "currency": "크레딧",
                       **({"estimate": a.estimate} if a.estimate is not None else {})},
        "sections": [
            {"kind": "summary", "title": s_title, "blocks": summary_blocks},
            {"kind": "trend", "title": t_title, "fold": True, "blocks": trend_blocks},
            {"kind": "structure", "title": f"{B1}의 몫은 브랜드 검색 중 {f_s1}, 논브랜드를 넣은 분야 전체 중 {f_g1}이다", "fold": True, "blocks": struct},
            {"kind": "action", "title": "할 일마다 넓힐 · 고칠 · 멈출 기준을 둔다", "fold": True, "blocks": acts},
            {"kind": "appendix", "title": "순위는 분야 이름이 붙은 검색만, 같은 검색은 한 번만 센 값이다", "blocks": appendix}]}
    json.dump(report, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"report.json — 사실 {len(facts)}개 · 메시지 {len(msgs)}개 · 할 일 {len(T)}개 · 호출 {len(calls)}건 · 섹션 {len(report['sections'])}개 → {a.out}")


if __name__ == "__main__":
    main()
