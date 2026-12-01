#!/usr/bin/env python3
"""저장된 계산 결과 → report.json (이 스킬 고유 · 컨설팅 한 장). SKILL.md STEP 9.

  python3 build_report.py --summary out/segment_summary_{category}.json --ledger ledger.json \\
      --queried-at 2026-10-15 -o report.json
  python3 render_report.py report.json -o report.html

· 사실 목록(facts)은 segment_summary · segment_keywords · segment_entities 의 값에서만 만든다. 문구 숫자는 {{ID}} 로만 쓴다.
· provenance.calls 는 호출 원장(ledger.json — segment_candidates.py collect · screen · ledger 가 쓴다)에서 옮긴다.
· 문장은 템플릿이다 — 순위 문장의 기준(세그먼트 절대 증가 · 전년비)과 방향어는 값에서 고른다(렌더링 계약 §3-8).
· 범위 미확인으로 보류한 후보(summary.scope_held)는 답 · 메시지 · D1 · A1 주어가 되지 않는다 — 별도 표와 위험에만 둔다.
· 레이아웃은 consulting(렌더링 계약 §8-1) — 한 장은 요약 섹션에서 만든다: 핵심 그림 → 메시지 → 의미 → 할 일 → 위험 → 다음.
  나머지 섹션은 접힌 받침 자료다. 화면 말은 업무 말로 쓴다(«과대 지수» → «세그먼트 비중 배수» · 실행 시기 없이 순서로만).
"""
import argparse, csv, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from segment_candidates import utf8_console  # noqa: E402

CALL_KEYS = ["id", "step", "at", "tool", "params", "purpose", "returned", "cost", "raw", "data_through", "status"]


def skill_version():
    """판 번호의 정본은 SKILL.md frontmatter 다."""
    f = pathlib.Path(__file__).resolve().parent.parent / "SKILL.md"
    m = re.search(r'^\s*version:\s*"?([\w.]+)"?', f.read_text(encoding="utf-8"), re.M) if f.is_file() else None
    return m.group(1) if m else "0"


class Facts:
    def __init__(self):
        self.d = {}

    def add(self, value, unit, label, source, calc, signed=False):
        fid = f"F{len(self.d) + 1}"
        self.d[fid] = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc}
        if signed:
            self.d[fid]["signed"] = True
        return "{{" + fid + "}}"

    def ids(self, *refs):
        return [r.strip("{}") for r in refs if r]


def read_csv(p):
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(v):
    if v in ("", None):
        return None
    f = float(v)
    return int(f) if f.is_integer() else f


def jo(word, pair):
    """조사 — 받침이 있으면 앞 것(이/은/을/이다), 없으면 뒤 것. 한글이 아니면 «은(는)»처럼 둘 다."""
    a, b = pair.split("/")
    ch = str(word).strip()[-1:] if str(word).strip() else ""
    if "가" <= ch <= "힣":
        return a if (ord(ch) - 0xAC00) % 28 else b
    return a if a == b or not b or pair == "이다/다" else f"{a}({b})"


def q(k):
    return f"«{k}»"


def qj(k, pair):
    return q(k) + jo(k, pair)


def main():
    utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", required=True)
    ap.add_argument("--keywords", help="기본: summary 옆 segment_keywords_*.csv")
    ap.add_argument("--entities", help="기본: summary 옆 segment_entities_*.csv")
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--queried-at", required=True)
    ap.add_argument("--version", default=skill_version())
    ap.add_argument("--subtitle-note", default="", help="부제 앞에 붙일 표시 — 견본은 «합성 픽스처 예시(assets/fixtures) — 실제 시장 값이 아니다»")
    ap.add_argument("-o", "--out", default="report.json")
    a = ap.parse_args()

    sp = pathlib.Path(a.summary)
    S = json.loads(sp.read_text(encoding="utf-8"))
    K = read_csv(a.keywords or sp.with_name(S["files"]["keywords"]))
    E = read_csv(a.entities or sp.with_name(S["files"]["entities"]))
    L = json.loads(pathlib.Path(a.ledger).read_text(encoding="utf-8"))
    calls = [{k: c.get(k) for k in CALL_KEYS if k in c} for c in L.get("calls", [])]
    kw_call = next((c["id"] for c in reversed(calls) if c.get("tool") == "keyword_info" and c.get("data_through")), None)
    if not kw_call:
        sys.exit("원장에 keyword_info all 호출(data_through 있음)이 없다 — segment_candidates.py ledger 로 덧붙인 뒤 다시 돌린다")
    src = f"{kw_call} · {S['files']['keywords']}"

    F = Facts()
    seg, win, g = S["segment"], S["window"], S["gates"]
    applied = bool(seg["applied"])
    label = seg["label"] if applied else "전체(세그먼트 미적용)"
    who = seg["label"] if applied else "전체 검색"            # 화면 문장의 주어 — 세그먼트가 없으면 전체 검색
    ref, gl = S["data_ref_month"], S["gl"]
    n_win = int(win.get("size") or 3)
    cur_n = "최근 석 달" if n_win == 3 else f"최근 {n_win}개월"
    prev_n = "작년 같은 석 달" if n_win == 3 else f"작년 같은 {n_win}개월"
    seg_lab = "[추정]" if applied else "[실제 데이터]"    # 세그먼트 검색량 = 전체 × 현재 비중 — 파생(세그먼트 없으면 전체 그대로)
    f_gate = F.add(g["gate"], "건", "[가정]", "SKILL.md STEP 7 기본값", "전체 검색량 최소 기준 — 작년 같은 창")
    f_sgate = F.add(g["seg_gate"], "건", "[가정]", "SKILL.md STEP 7 기본값", "세그먼트 검색량 최소 기준")
    f_ming = F.add(round(g["min_growth"] * 100, 1), "%", "[가정]", "SKILL.md STEP 7 기본값", "급등으로 볼 최소 전년비")
    f_mini = F.add(g["min_index"], "배", "[가정]", "SKILL.md STEP 7 기본값", "세그먼트 비중 배수의 최소값")
    C = S["counts"]
    f_rows = F.add(C["rows"], "개", "[실제 데이터]", src, "keyword_info all 응답 행(완전 중복 합친 뒤)")
    surge, newc, over = S["tabs"]["surge"], S["tabs"]["newcomer"], S["tabs"]["overindex"]
    exploded_kw = {r["keyword"] for r in S.get("exploded_out", [])}

    def sfacts(t, rank):
        """급등 행 하나의 사실 — 작년 · 최근 · 절대 증가(부호) · 전년비(부호) · 비중 배수."""
        k = t["keyword"]
        o = {"prev": F.add(num(t["segment_volume_prev_year"]), "건", seg_lab, src, f"{k} {who} 작년 같은 창({win['prev']}) = 전체 × 현재 비중"),
             "cur": F.add(num(t["segment_volume_window"]), "건", seg_lab, src, f"{k} {who} 최근 창({win['cur']})"),
             "abs": F.add(num(t["segment_abs_change"]), "건", seg_lab, src, f"{k} {who} 절대 증가(급등 {rank}위)", signed=True),
             "yoy": F.add(round(float(t["yoy"]) * 100, 1), "%", "[실제 데이터]", src,
                          f"{k} 전체 전년비 — 세그먼트 전년비와 같다(현재 비중을 양쪽 창에 씌움)", signed=True)}
        if t.get("over_index") not in ("", None):
            o["idx"] = F.add(num(t["over_index"]), "배", "[추정]", src, f"{k} {who} 비중 ÷ 함께 본 검색어의 평균 비중")
        if t.get("segment_share") not in ("", None) and applied:
            o["share"] = F.add(round(float(t["segment_share"]) * 100, 1), "%", "[추정]", src, f"{k} 검색 가운데 {who} 비중(현재 시점)")
        return o

    facts_top = sfacts(surge[0], 1) if surge else {}
    more = [(r, sfacts(r, i)) for i, r in enumerate(surge[1:3], 2)]
    ty = S.get("top_surge_by_yoy")
    f_ty = None
    if surge and ty and ty["keyword"] != surge[0]["keyword"]:
        f_ty = F.add(round(float(ty["yoy"]) * 100, 1), "%", "[실제 데이터]", src, f"{ty['keyword']} 전년비(판정 행 중 최고)", signed=True)
    f_expl = [(r, F.add(round(float(r["yoy"]) * 100, 1), "%", "[실제 데이터]", src, f"{r['keyword']} 전년비 — 작년 값이 최소 기준 미만", signed=True),
               F.add(num(r["volume_prev_year_window"]), "건", "[실제 데이터]", src, f"{r['keyword']} 작년 같은 창 전체 검색량"))
              for r in S.get("exploded_out", [])[:3]]
    f_base = F.add(round(S["baseline_share"] * 100, 1), "%", "[추정]", src,
                   f"함께 본 검색어(대표 검색어)의 {who} 비중 — 검색량 가중 평균") if S.get("baseline_share") else None
    f_new = None
    if newc:
        r = newc[0]
        f_new = {"cur": F.add(num(r["segment_volume_window"]), "건", seg_lab, src, f"{r['keyword']} {who} 최근 창({win['cur']}) — 작년 창 결측")}
        if r.get("over_index") not in ("", None):
            f_new["idx"] = F.add(num(r["over_index"]), "배", "[추정]", src, f"{r['keyword']} {who} 비중 ÷ 함께 본 검색어의 평균 비중")
    o_top = over[0] if over else None
    f_otop = (F.add(num(o_top["over_index"]), "배", "[추정]", src, f"{o_top['keyword']} {who} 비중 배수 — 최근 검색량 기준을 넘은 검색어 가운데 가장 큼")
              if o_top and (not surge or o_top["keyword"] != surge[0]["keyword"]) else None)

    # ── 표 (받침 자료 · 접힘)
    idx_lab = f"{who} 비중 배수"

    def surge_rows(rs):
        out = []
        for r in rs:
            b, c_ = num(r["segment_volume_prev_year"]), num(r["segment_volume_window"])
            out.append({"q": r["keyword"], "e": r["entity"], "b": b, "c": c_, "d": num(r["segment_abs_change"]),
                        "p": round(float(r["yoy"]) * 100, 1) if r["yoy"] != "" else None,
                        "i": num(r["over_index"]),
                        "note": " · ".join(x for x in (
                            "잠정 — 마지막 달 처리를 바꾸면 급등 기준을 넘나든다" if r["provisional"] else "",
                            "창 이후 이슈 — 원인 근거 아님" if str(r.get("issue_timing", "")).startswith("창 이후") else "",
                            "사람 판단으로 승격(처음엔 범위 미확인)" if str(r.get("scope", "")).startswith("승격") else "") if x)})
        return out
    cols_surge = [{"key": "q", "label": "검색어"}, {"key": "e", "label": "대상 [추정]"},
                  {"key": "b", "label": f"{who} {win['prev']}", "role": "base"},
                  {"key": "c", "label": f"{who} {win['cur']}", "role": "compare"},
                  {"key": "d", "label": "절대 증가", "role": "abs_change"},
                  {"key": "p", "label": "전년비", "role": "pct_change"}, {"key": "i", "label": idx_lab}]
    meta_common = {"period": f"{win['cur']} vs {win['prev']} (기준월 {ref})", "unit": "건(창 합계)",
                   "source": "keyword_info all 원본 응답",
                   "limits": ("세그먼트 검색량은 현재 성·연령 비율을 씌운 추정 · 검색은 구매가 아니다" if applied
                              else "전체 검색량 — 성·연령 비율 없음 · 검색은 구매가 아니다")}
    expl_rows = [{"q": r["keyword"], "e": r["entity"], "b": num(r["segment_volume_prev_year"]), "c": num(r["segment_volume_window"]),
                  "d": num(r["segment_abs_change"]), "p": round(float(r["yoy"]) * 100, 1), "i": num(r["over_index"]),
                  "note": "작년 전체 검색량이 최소 기준 미만 — 순위에서 뺐다"} for r in S.get("exploded_out", [])]
    expl_rows += [{"q": r["keyword"], "e": r["entity"], "b": num(r["segment_volume_prev_year"]), "c": num(r["segment_volume_window"]),
                   "d": num(r["segment_abs_change"]), "p": round(float(r["yoy"]) * 100, 1), "i": num(r["over_index"]),
                   "note": f"작년 {who} 검색량이 최소 기준 미만 — 순위에서 뺐다"} for r in S.get("seg_small_out", [])]

    trend_blocks = [{"type": "table", "caption": f"급등 — {who} 절대 증가 순", "columns": cols_surge,
                     "rows": surge_rows(surge),
                     "meta": dict(meta_common, method="전체 최소 기준 · 세그먼트 최소 기준 · 급등 최소 전년비를 모두 넘은 검색어만, 절대 증가 순 "
                                  "(마지막 달 제외 · 기준값은 부록 사실 목록의 [가정] 항목)")}]
    if surge:
        trend_blocks.append({"type": "chart", "chart": "bar",
                             "meta": dict(meta_common, title=f"{who} 절대 증가 상위",
                                          takeaway=f"1위 {q(surge[0]['keyword'])} — {who}에서 {facts_top['abs']} 늘었다",
                                          method="최근 창 합 − 작년 같은 창 합" + (", 둘 다 현재 세그먼트 비중을 곱함" if applied else ""), unit="건"),
                             "data": {"labels": [r["keyword"] for r in surge[:8]],
                                      "values": [num(r["segment_abs_change"]) for r in surge[:8]], "value_unit": "건"}})
    if expl_rows:
        trend_blocks.append({"type": "table", "caption": "순위에서 뺀 급등 — 작년 값이 작아 증가율이 부풀었다", "columns": cols_surge, "rows": expl_rows,
                             "meta": dict(meta_common, method="최소 기준 미달 행 — 작년 값이 작으면 전년비가 작은 변화에도 크게 움직인다. 참고로만 둔다")})
    held = S.get("scope_held", [])
    if held:
        hrows = surge_rows(held)
        for h, r in zip(hrows, held):
            h["note"] = " · ".join(x for x in (
                "범위 미확인 — 순위 보류" + (f"(기준 충족: {'·'.join(r.get('would_tabs') or [])})" if r.get("would_tabs") else ""),
                "창 이후 이슈 — 원인 근거 아님" if str(r.get("issue_timing", "")).startswith("창 이후") else "") if x)
        trend_blocks.append({"type": "table", "caption": "범위 미확인으로 순위에서 보류한 후보 — 급상승 이슈에서만 왔고 분석 키워드 · 연관 검색어와 겹침 없음",
                             "columns": cols_surge, "rows": hrows,
                             "meta": dict(meta_common, method="범위 점검(분석 키워드·카테고리어 포함 또는 연관 검색어와 낱말 공유)을 통과하지 못한 행 — "
                                          "값은 계산했지만 순위 · 비중 배수의 평균 · 답에서 뺐다. 사람이 확인하면 --include 로 승격한다")})
    new_rows = [{"q": r["keyword"], "e": r["entity"], "m": r["first_active_month"], "c": num(r["segment_volume_window"]),
                 "i": num(r["over_index"]), "note": "작년 창 결측 — 전년비 없음"} for r in newc]
    trend_blocks.append({"type": "table", "caption": "새로 나타난 검색 — 작년엔 없다가 최근 등장",
                         "columns": [{"key": "q", "label": "검색어"}, {"key": "e", "label": "대상 [추정]"},
                                     {"key": "m", "label": "검색 시작 월"}, {"key": "c", "label": f"{who} {win['cur']}"},
                                     {"key": "i", "label": idx_lab}],
                         "rows": new_rows, "meta": dict(meta_common, method=f"검색 시작 월이 최근 창 끝에서 {g['new_within']}개월 안 · 그 전 달은 결측 또는 0 · "
                                                        "세그먼트 최근 창이 세그먼트 최소 기준 이상 (기준값은 부록 사실 목록)")})

    over_rows = [{"q": r["keyword"], "e": r["entity"], "s": num(r["segment_share"]), "i": num(r["over_index"]),
                  "c": num(r["segment_volume_window"]), "note": "작년 값이 작아 급등 순위에서 뺐다" if r["keyword"] in exploded_kw else ""}
                 for r in over]
    struct_blocks = []
    if applied:
        struct_blocks.append({"type": "table", "caption": f"{who} 비중이 평균보다 큰 검색어 — 비중 배수 순",
                              "columns": [{"key": "q", "label": "검색어"}, {"key": "e", "label": "대상 [추정]"},
                                          {"key": "s", "label": f"{who} 비중"}, {"key": "i", "label": idx_lab},
                                          {"key": "c", "label": f"{who} {win['cur']}"}],
                              "rows": over_rows,
                              "meta": dict(meta_common, method=f"비중 배수 = 그 검색어의 {who} 비중 ÷ 함께 본 검색어의 평균 비중 · 배수 최소값 · 전체 최근 창 최소 기준 · "
                                           "세그먼트 최근 창 최소 기준을 모두 넘은 행만 (기준값은 부록 사실 목록)",
                                           limits="평균은 이번에 함께 본 검색어 기준이지 시장 전체가 아니다 · 성별 × 연령 곱은 독립 가정")})
        if over:
            struct_blocks.append({"type": "chart", "chart": "bar",
                                  "meta": dict(meta_common, title=f"{who} 비중 배수 상위", unit="배",
                                               takeaway=f"최근 검색량 기준을 넘은 검색어 가운데 {qj(over[0]['keyword'], '의/의')} {who} 비중이 평균보다 가장 크다 — 배수는 검색량과 함께 본다",
                                               method=f"그 검색어의 {who} 비중 ÷ 함께 본 검색어의 평균 비중",
                                               limits="평균은 이번에 함께 본 검색어 기준 · 배수만으로 순위를 정하지 않는다"),
                                  "data": {"labels": [r["keyword"] for r in over[:8]],
                                           "values": [num(r["over_index"]) for r in over[:8]], "value_unit": "배"}})
    ent_rows = [{"r": num(e["rank_entity"]), "e": e["entity"], "n": num(e["n_keywords"]), "lo": num(e["segment_volume_lo"]),
                 "hi": num(e["segment_volume_hi"]), "b": num(e["segment_prev_year_lo"]), "d": num(e["segment_abs_change_lo"]),
                 "p": round(float(e["yoy_lo"]) * 100, 1) if e["yoy_lo"] != "" else None, "i": num(e["over_index_wavg"]),
                 "note": ("범위 미확인 — 표에만 둔다" if e["note"].startswith("범위 미확인") else "작년 값이 작다 — 표에만 둔다")
                 if e["headline_ok"] == "아니오" else ("새로 나타난 검색어 포함" if e["has_newcomer"] else "")}
                for e in E]
    struct_blocks.append({"type": "table", "caption": f"대상별 {who} 규모와 증가 — 규칙 묶음 [추정]",
                          "columns": [{"key": "r", "label": "순위"}, {"key": "e", "label": "대상"}, {"key": "n", "label": "검색어 수"},
                                      {"key": "lo", "label": "최근 하한", "role": "compare"}, {"key": "hi", "label": "최근 상한"},
                                      {"key": "b", "label": "작년 하한", "role": "base"}, {"key": "d", "label": "절대 증가(하한)", "role": "abs_change"},
                                      {"key": "p", "label": "전년비(하한)", "role": "pct_change"}, {"key": "i", "label": f"{idx_lab}(가중)"}],
                          "rows": ent_rows,
                          "meta": dict(meta_common, method="대표 검색어만 · 하한 = 표기만 다른 묶음의 최댓값 합 · 상한 = 같은 검색을 뺀 합 · "
                                       "순위는 하한 절대 증가 · 작년 값이 작은 대상은 순위 없음",
                                       limits="대상 묶음은 불용어 규칙이다 — 이름은 [추정]")})

    # ── 핵심 그림 — 두 축(비중 배수 × 절대 증가)이 있으면 점그림, 없으면 절대 증가 막대
    judged = [r for r in K if r.get("gate_status") == "판정" and not str(r.get("scope", "")).startswith("범위 미확인")
              and r.get("segment_abs_change") not in ("", None)]
    pts = [{"label": r["keyword"], "x": num(r["over_index"]), "y": num(r["segment_abs_change"]), "size": num(r["segment_volume_window"])}
           for r in judged if r.get("over_index") not in ("", None)]
    ex_meta = dict(meta_common, period=f"{win['cur']} vs {win['prev']} (기준월 {ref})")
    exhibit = None
    if applied and len(pts) >= 2:
        exhibit = {"type": "chart", "chart": "scatter",
                   "meta": dict(ex_meta, title=f"{who} 비중 배수 × 절대 증가 — 판정한 검색어",
                                takeaway=(f"오른쪽 위일수록 {who} 비중이 평균보다 크고 검색도 많이 늘었다 — 절대 증가 1위는 {q(surge[0]['keyword'])}"
                                          if surge else f"오른쪽 위일수록 {who} 비중이 평균보다 크고 검색도 많이 늘었다"),
                                unit="배 · 건", method=f"가로 = {who} 비중 ÷ 함께 본 검색어의 평균 비중(1 = 평균) · 세로 = {who} 절대 증가 · "
                                                     f"점 면적 = {who} {cur_n} 검색량",
                                limits=meta_common["limits"] + " · 작년 값이 작아 순위에서 뺀 검색어는 그리지 않는다"),
                   "data": {"points": pts, "x_label": f"{who} 비중 배수(1 = 평균)", "y_label": f"{who} 절대 증가(건)",
                            "size_label": f"{who} {cur_n} 검색량(건)"}}
    elif judged:
        rows_b = sorted(judged, key=lambda r: -(num(r["segment_abs_change"]) or 0))[:8]
        exhibit = {"type": "chart", "chart": "bar",
                   "meta": dict(ex_meta, title=f"{who} 절대 증가 — 판정한 검색어",
                                takeaway=(f"절대 증가 1위는 {q(surge[0]['keyword'])}" if surge else "급등 기준을 넘은 검색어가 없다 — 절대 증가만 나란히 둔다"),
                                unit="건", method="최근 창 합 − 작년 같은 창 합(마지막 달 제외)"),
                   "data": {"labels": [r["keyword"] for r in rows_b], "values": [num(r["segment_abs_change"]) for r in rows_b], "value_unit": "건"}}

    # ── 한 장 — 답 · 메시지 · 의미 · 할 일 · 위험 · 다음
    f_j = F.add(C["judged"], "개", "[실제 데이터]", src, "최소 기준을 넘어 판정한 검색어")
    t = surge[0] if surge else None
    tk = t["keyword"] if t else None
    tgt = tk or (over[0]["keyword"] if over else None)
    if t:
        a1_title = f"{q(tk)} 주제로 {who if applied else '전체'} 대상 콘텐츠 기획안과 상품 구색 점검표를 만든다"
    elif tgt:
        a1_title = f"{q(tgt)} 주제로 {who} 대상 콘텐츠 기획안을 만든다"
    else:
        a1_title = "기획 순서는 그대로 두고 검색어 묶음을 넓혀 후보를 다시 고른다"
    tasks = [{"id": "A1", "title": a1_title, "owner": "1순위 · 콘텐츠 기획자 · MD", "keywords": [tgt] if tgt else []}]
    if t:
        tasks[0]["why"] = (f"{who} 절대 증가 1위 {facts_top['abs']}(전년비 {facts_top['yoy']})"
                           + (f" · {who} 비중이 평균의 {facts_top['idx']}" if "idx" in facts_top else ""))
        tasks[0]["kpi"] = {"metric": f"{q(tk)} {who} 검색 증가와 해당 상품군 판매·문의",
                           "baseline": f"검색 {facts_top['abs']}({cur_n} − {prev_n}) · 판매는 사내 지표",
                           "rule": f"기준월이 더 쌓여도 전년비가 {f_ming} 이상이고 판매가 함께 오르면 확대 · {f_ming} 아래로 내려가면 중단"}
    else:
        tasks[0]["why"] = f"판정한 검색어 {f_j} 가운데 전년비 {f_ming} 이상이 없다"
        tasks[0]["kpi"] = {"metric": "새 후보 가운데 급등 기준을 넘는 검색어 수", "baseline": "",
                           "rule": f"전년비 {f_ming} 이상이 나오면 그 검색어로 A1 을 다시 쓴다"}
    if more:
        names = [r["keyword"] for r, _ in more]
        tasks.append({"id": "A2", "title": " · ".join(q(x) for x in names) + jo(names[-1], "을/를") + " A1 다음 기획 후보로 올린다",
                      "owner": "2순위 · 콘텐츠 기획자", "keywords": names,
                      "why": "절대 증가 다음 순위 — " + " · ".join(f"{q(r['keyword'])} {fx['abs']}" for r, fx in more),
                      "kpi": {"metric": "두 주제의 검색 증가와 해당 상품군 판매·문의",
                              "baseline": "검색 " + " · ".join(fx["abs"] for _, fx in more) + " · 판매는 사내 지표",
                              "rule": f"전년비가 {f_ming} 이상으로 남는 주제만 기획에 넣는다"}})
    first = tasks[0]
    if t:
        lede = (f"{who}에서는 {qj(tk, '이/가')} 절대 증가 기준으로 가장 크게 늘고 있다({facts_top['abs']} · {facts_top['yoy']}) — "
                f"이 주제를 먼저 기획 대상에 올린다")
        head_sum = f"{who}에서 {qj(tk, '이/가')} 가장 크게 늘고 있다 — 먼저 다룰 주제다"
    else:
        lede = f"{who}에서는 급등 기준({f_ming})을 넘는 검색이 없다 — 지금 기획 순서를 바꿀 근거가 검색에는 없다"
        head_sum = f"{who}에서 급등 기준을 넘는 검색어가 없다"
    lede_html = f"{lede}<br><b>먼저 할 일</b> {first['id']} · {first['title']}"

    support = []
    if t:
        support.append(f"{q(tk)} {who} 검색 — {prev_n} {facts_top['prev']} → {cur_n} {facts_top['cur']}")
        if "idx" in facts_top and applied:
            support.append(f"{qj(tk, '의/의')} {who} 비중은 함께 본 검색어 평균의 {facts_top['idx']}")
        support.append(f"증가율 1위는 {q(ty['keyword'])}({f_ty}) — 절대 증가 1위와 기준이 다르다" if f_ty
                       else "증가율로 봐도 급등 검색어 가운데 1위다")
    if newc:
        support.append(f"작년엔 없다가 새로 나타난 검색 {q(newc[0]['keyword'])} — {cur_n} {f_new['cur']}")

    msgs = []
    if t:
        pts1 = [f"{prev_n} {facts_top['prev']} → {cur_n} {facts_top['cur']} ({facts_top['abs']} · {facts_top['yoy']})",
                (f"증가율 1위는 {q(ty['keyword'])}({f_ty}) — 절대 증가 1위와 다르다" if f_ty else "증가율로 봐도 급등 검색어 가운데 1위다")]
        for k_, (r, fx) in enumerate(more, 2):
            pts1.append(f"{k_}위 {q(r['keyword'])} {fx['abs']} · {fx['yoy']}"
                        + (" — 마지막 달 처리를 바꾸면 급등 기준 아래로 내려가는 잠정 값" if r.get("provisional") else ""))
        so1 = (f"절대 증가와 증가율이 모두 {qj(tk, '을/를')} 가리켜, {who}의 관심이 가장 크게 붙는 주제로 읽힌다 (해석)" if not f_ty
               else f"규모로는 {q(tk)}, 속도로는 {qj(ty['keyword'], '이/가')} 앞선다 — 기획 우선순위를 규모로 정하면 {q(tk)}부터다 (해석)")
        msgs.append({"head": f"{who}에서 가장 크게 늘고 있는 검색은 {q(tk)}{jo(tk, '이다/다')}", "points": pts1[:5], "so_what": so1,
                     "strength": "중간" if applied else "높음",
                     "note": ("세그먼트 값은 현재 성·연령 비율을 작년 창에도 씌운 추정 · 전년비 자체는 전체 검색량 실측" if applied
                              else "전체 검색량 실측 · 절대 증가와 증가율을 함께 봤다")})
    else:
        msgs.append({"head": f"{who}에서 급등 기준을 넘는 검색이 없다",
                     "points": [f"판정한 검색어 {f_j} 가운데 전년비 {f_ming} 이상이 없다", f"keyword_info 응답 {f_rows} 기준"],
                     "so_what": "이번에 모은 검색어 안에서는 기획 순서를 바꿀 만한 새 관심이 보이지 않는다 (해석)", "strength": "중간",
                     "note": "검색어 묶음이 좁거나 창이 비수기일 수 있다"})
    if applied and t and "idx" in facts_top and f_base:
        rest = [(r, fx) for r, fx in more if "idx" in fx]
        allhi = float(t["over_index"]) > 1 and all(float(r["over_index"]) > 1 for r, _ in rest)
        top_hi = float(t["over_index"]) > 1
        head2 = (f"늘고 있는 검색은 {who} 비중이 평균보다 큰 주제에 몰려 있다" if allhi and rest
                 else f"{qj(tk, '은/는')} {who} 비중이 평균보다 큰 검색이다" if top_hi
                 else f"급등 1위 {qj(tk, '은/는')} {who} 비중이 평균보다 크지 않다")
        pts2 = [f"{qj(tk, '의/의')} {who} 비중" + (f" {facts_top['share']}" if "share" in facts_top else "")
                + f" — 함께 본 검색어 평균 {f_base}의 {facts_top['idx']}"]
        if rest:
            pts2.append("다른 급등 검색어의 비중 배수 — " + " · ".join(f"{q(r['keyword'])} {fx['idx']}" for r, fx in rest))
        if f_otop:
            why_o = ("급등 검색어이기도 하다" if o_top["keyword"] in {r["keyword"] for r in surge}
                     else "작년 값이 작아 급등 순위에서 뺐다" if o_top["keyword"] in exploded_kw
                     else "작년 값이 없는 새 검색이다" if o_top.get("is_newcomer") or o_top.get("first_active_month") and o_top.get("segment_volume_prev_year") in ("", None)
                     else "급등 기준은 넘지 않았다")
            pts2.append(f"최근 검색량 기준을 넘은 검색어 가운데 비중 배수 1위는 {q(o_top['keyword'])}({f_otop}) — {why_o}")
        if len(pts2) < 2:
            pts2.append(f"비중 배수가 {f_mini} 이상이면 {who}에 치우친 검색으로 본다 — 평균은 함께 본 검색어의 검색량 가중 평균")
        so2 = (f"늘어난 검색이 {who}에 상대적으로 몰려 있어, 전체 대상보다 {who} 대상 기획에서 먼저 다룰 근거가 된다 (해석)" if top_hi
               else f"검색은 늘었지만 {who}에 치우친 관심은 아니어서, 대상을 {who}로 좁히기 전에 구매 비중부터 맞춰 볼 필요가 있다 (해석)")
        msgs.append({"head": head2, "points": pts2, "so_what": so2, "strength": "중간",
                     "note": "성·연령 비율은 현재 시점 한 값 · 성별 × 연령은 독립 가정의 곱 · 평균은 이번에 함께 본 검색어 기준"})
    used_expl = False
    if newc:
        r = newc[0]
        pts3 = [f"검색 시작 {r['first_active_month']} · {cur_n} {who} {f_new['cur']}", "작년 값이 없어 증가율은 낼 수 없다"]
        if "idx" in f_new and applied:
            pts3.append(f"{who} 비중이 평균의 {f_new['idx']}")
        msgs.append({"head": f"{qj(r['keyword'], '은/는')} 작년엔 검색이 없다가 새로 나타났다", "points": pts3,
                     "so_what": f"아직 작년과 견줄 수 없지만 {who}에서 새로 생긴 관심이라, 기준월이 더 쌓이면 다음 기획 후보가 될 수 있다 (가설)",
                     "strength": "낮음", "note": "관측 기간이 짧고 작년 값이 없다 — 크기 비교 불가"})
    if (not newc or len(msgs) < 2) and f_expl:
        used_expl = True
        pts4 = [f"{q(r['keyword'])} 전년비 {fy} — {prev_n} 전체 {fb}" for r, fy, fb in f_expl[:2]]
        pts4.append(f"전체 검색량 최소 기준 {f_gate}보다 작년 값이 작아 순위에서 뺐다")
        msgs.append({"head": "증가율이 가장 큰 검색은 작년 값이 작아 순위에서 뺐다", "points": pts4,
                     "so_what": "급등처럼 보이는 숫자 일부는 작은 작년 값에서 나온 것이라, 기획 우선순위는 절대 증가로 정하는 편이 안전하다 (해석)",
                     "strength": "높음", "note": "작년 · 최근 전체 검색량 실측에서 바로 나온다"})
    if len(msgs) < 2:
        msgs.append({"head": "판정한 검색어가 적어 순위는 좁은 범위의 결과다",
                     "points": [f"keyword_info 응답 {f_rows} · 판정 {f_j}", f"전체 검색량 최소 기준 {f_gate}"],
                     "so_what": "순위가 바뀔 여지가 커서, 검색어 묶음을 넓힌 뒤 다시 고르는 편이 안전하다 (해석)", "strength": "낮음",
                     "note": "판정한 검색어 수가 작다"})
    msgs = [{"type": "message", "id": f"M{k}", **m} for k, m in enumerate(msgs[:4], 1)]

    if t:
        impl = (f"{who if applied else '전체'} 대상 기획에서 {qj(tk, '을/를')} 첫 주제로 두고"
                + (", " + " · ".join(q(r["keyword"]) for r, _ in more) + jo(more[-1][0]["keyword"], "을/를") + " 그다음 후보로 묶어" if more else "")
                + " 검토하기를 권함. 근거는 검색 관심이므로, 사내 판매 · 회원 데이터로 대상 세그먼트를 맞춰 본 뒤 범위를 정한다")
    else:
        impl = "지금 기획 순서는 그대로 두고, 검색어 묶음을 넓혀 급등 후보를 다시 고르기를 권함"
    implication = {"type": "implication", "html": impl, "unreviewed": ["제작 · 구색 비용", "재고와 원가", "다른 세그먼트의 같은 주제 수요", "경쟁 상품 현황"]}

    risks = ["검색은 판매가 아니다 — 검색량은 관심 신호이고 사람 수 · 구매 수가 아니다"]
    if applied:
        risks.append(f"{who} 검색량은 현재 시점 성·연령 비율 하나를 작년 창에도 씌운 추정이다 — 그래서 세그먼트 전년비는 전체 전년비와 같고, "
                     "비중 자체가 바뀐 이동은 이 자료로 잡지 못한다")
    if f_expl and not used_expl:
        risks.append("증가율이 가장 큰 검색어 일부는 작년 값이 작아 순위에서 뺐다: "
                     + ", ".join(f"{q(r['keyword'])} {fy}({prev_n} {fb})" for r, fy, fb in f_expl))
    prov = [r for r in surge[:3] if r.get("provisional")]
    if prov:
        risks.append(", ".join(q(r["keyword"]) for r in prov) + "의 급등은 잠정이다 — 마지막 달 처리를 바꾸면 급등 기준 아래로 내려간다")
    if S.get("small_overindex_out"):
        risks.append(f"{who} 비중 배수는 크지만 검색량이 작아 순위에서 뺀 검색어: " + ", ".join(q(x) for x in S["small_overindex_out"]))
    if S.get("entities_small"):
        risks.append(f"작년 {who} 검색량이 작거나 계산할 수 없는 대상은 순위 문장에 쓰지 않고 표에만 둔다: " + ", ".join(S["entities_small"]))
    if held:
        risks.append(f"범위 미확인 후보 {len(held)}개(급상승 이슈에서만 왔고 분석 키워드 · 연관 검색어와 겹침 없음)는 순위 문장에 쓰지 않고 별도 표에만 둔다"
                     + (": 기준을 넘었던 것 " + ", ".join(r["keyword"] for r in held if r.get("would_tabs"))
                        if any(r.get("would_tabs") for r in held) else ""))
    if t and str(t.get("scope", "")).startswith("승격"):
        risks.append(f"{q(tk)}는 범위 미확인이었다가 사람 판단으로 승격됐다 — 범위 판단이 바뀌면 답도 바뀐다")
    if S.get("issue_after_window"):
        risks.append("이슈가 계산 창보다 뒤에 처음 잡힌 검색어는 이 창 증감의 원인 근거로 쓰지 않는다: " + ", ".join(S["issue_after_window"]))
    risks.append("평균은 이번에 함께 본 검색어 기준이지 시장 전체가 아니다 · 월 단위 자료라 주간 변화는 보지 못한다")

    steps = [" → ".join(f"{x['id']} {x['title']}" for x in tasks)]
    questions = []
    if applied:
        questions.append({"q": f"{who} 비중이 실제 구매에서도 큰가", "how": "사내 회원 구매 데이터에서 해당 상품군의 성·연령 비중을 본다",
                          "cost": "검색 데이터 추가 비용 없음(사내 데이터)",
                          "branches": [{"if": "크면", "then": "A1 대상을 그대로 둔다"},
                                       {"if": "작으면", "then": "구매 비중이 큰 세그먼트로 다시 골라 A1 대상을 바꾼다"}]})
    for r in prov:
        questions.append({"q": f"{q(r['keyword'])} 증가는 마지막 달까지 차도 급등 기준({f_ming}) 위에 남나",
                          "how": "기준월이 한 달 더 찬 뒤 월별 검색량을 다시 받아 같은 창으로 계산한다", "cost": "검색량 조회 — 검색어 한 개",
                          "branches": [{"if": "남으면", "then": "A2 후보에 그대로 둔다"}, {"if": "내려가면", "then": "A2 에서 뺀다"}]})
    if newc:
        questions.append({"q": f"{q(newc[0]['keyword'])} 검색이 이어지나", "how": "기준월이 쌓인 뒤 같은 창으로 다시 계산한다",
                          "cost": "검색량 조회 — 검색어 한 개",
                          "branches": [{"if": "이어지면", "then": "다음 기획 후보에 넣는다"}, {"if": "꺼지면", "then": "일시적 관심으로 보고 후보에서 뺀다"}]})
    if not questions:
        questions.append({"q": "검색어 묶음을 넓히면 급등 후보가 바뀌나", "how": "연관 검색어 수를 늘려 같은 계산을 다시 한다",
                          "cost": "연관 검색어 · 검색량 조회 크레딧(견적 후 확인)",
                          "branches": [{"if": "바뀌면", "then": "새 1위로 A1 을 다시 쓴다"}, {"if": "그대로면", "then": "A1 을 그대로 간다"}]})

    # ── 받침 — 발견 카드 D1 · 실행 카드 A1
    if t:
        obs = (f"{who} 검색량 {facts_top['prev']} → {facts_top['cur']} (절대 증가 {facts_top['abs']} · 전년비 {facts_top['yoy']})"
               + (f" · {who} 비중 배수 {facts_top['idx']}" if "idx" in facts_top else ""))
        if f_ty:
            obs += f" · 전년비 1위는 {ty['keyword']}({f_ty}) — 순위 기준이 다르다"
        promoted_note = (" · 이 검색어는 범위 미확인이었다가 --include 로 승격됐다(사람 판단)"
                         if str(t.get("scope", "")).startswith("승격") else "")
        d1 = {"type": "finding", "id": "D1", "evidence": F.ids(*facts_top.values(), f_ty), "observed": obs,
              "interpretation": f"{qj(tk, '은/는')} {who}에서 절대 증가가 가장 크다 — 먼저 다룰 후보 [추정]",
              "alternatives": "세그먼트 비중이 작년에도 지금과 같았다는 전제다 — 비중이 바뀌었다면 세그먼트 증가는 다르다 · "
                              "이슈·계절 행사로 한 해만 튄 값일 수 있다" + promoted_note,
              "limits": "성·연령 비율은 현재 시점 한 값 · 월 단위 · 검색은 구매가 아니다", "actions": ["A1"]}
    else:
        d1 = {"type": "finding", "id": "D1", "evidence": F.ids(f_j, f_ming),
              "observed": f"판정한 검색어 {f_j} 중 전년비 {f_ming} 이상인 것이 없다",
              "interpretation": f"이번에 모은 검색어에서는 {who}의 뚜렷한 급등이 보이지 않는다 [추정]",
              "alternatives": "검색어 묶음이 좁거나(절단 · 범위 밖 제외) 창이 비수기일 수 있다",
              "limits": "이번에 모은 검색어 밖은 보지 않았다", "actions": ["A1"]}
    act_ev = F.ids(*(list(facts_top.values())[:3] or [f_rows]))
    tname = q(tgt) if tgt else "새 후보"
    action = {"type": "action", "id": "A1", "evidence": act_ev,
              "hypothesis": f"{who} 대상 콘텐츠·상품 기획에서 {tname}{jo(tgt or '후보', '을/를')} 먼저 다루면 이 세그먼트의 늘어나는 관심을 먼저 잡는다",
              "deliverable": f"{tname} 주제 콘텐츠 기획안 하나와 상품 구색 점검표",
              "owner_role": "콘텐츠 기획자 · MD",
              "internal_data": "해당 상품군 월 판매량 · 세그먼트별 회원 구매 비중(사내 데이터로 성·연령 비율을 맞춰 본다)",
              "criteria": {"expand": f"기준월이 더 쌓여도 {who} 절대 증가가 이어지고 전년비가 급등 기준(부록 기준값) 이상이며 사내 판매·문의가 함께 오르면 확대",
                           "revise": "검색은 오르는데 사내 구매 비중이 다른 세그먼트로 나오면 대상 세그먼트를 고친다",
                           "stop": "전년비가 급등 기준(부록 기준값) 아래로 내려가면 중단"}}

    summary_blocks = ([exhibit] if exhibit else []) + msgs + [implication, {"type": "tasks", "items": tasks},
                                                             {"type": "risks", "items": risks},
                                                             {"type": "next", "steps": steps, "questions": questions}, d1]

    # ── 범위
    tf_calls = [c for c in L.get("calls", []) if c.get("tool") == "trend_finder"]
    if_calls = [c for c in L.get("calls", []) if c.get("tool") == "intent_finder"]
    scr = L.get("screen") or {}
    selection = (f"분석 키워드 주변 급상승 이슈 · 연관 검색어 · 분석 키워드 자체를 모아 월 검색량으로 걸러낸 뒤 상세 조회 "
                 f"(급상승 이슈 조회 {len(tf_calls)}건 · 연관 검색어 조회 {len(if_calls)}건"
                 + (f" · 절단 {sum(1 for c in L['calls'] if c.get('truncated'))}건" if any(c.get("truncated") for c in L["calls"]) else "")
                 + ")")
    missing = []
    if S.get("no_demography"):
        missing.append("성·연령 미반환 [데이터 공백]: " + ", ".join(S["no_demography"]))
    if S.get("not_returned"):
        missing.append("요청했지만 응답 없음: " + ", ".join(S["not_returned"]))
    missing.append(f"비교 창 결측 월로 계산 불가 {C['uncomputable']}개 — 0으로 바꾸지 않음")
    excluded = [f"최소 기준 미달 {C['gated']}개 · 세그먼트 작년 값 미달 {C['seg_gated']}개 · 같은 검색의 중복 {C['dup']}개 · 표기만 다른 검색 {C['variant']}개"]
    if L.get("exclude"):
        excluded.append(f"범위 밖 정규식 «{L['exclude']}»")
    if held:
        excluded.append(f"범위 미확인 순위 보류 {len(held)}개")
    inc_all = [x for x in ((L.get("scope") or {}).get("include"), S.get("include")) if x]
    prom = list(dict.fromkeys(((L.get("scope") or {}).get("promoted") or []) + (S.get("scope_promoted") or [])))
    if prom:
        excluded.append(f"--include «{' · '.join(inc_all)}»로 승격 {len(prom)}개: {', '.join(prom)}")
    if scr:
        excluded.append(scr.get("summary", ""))
    lab_ref = "마지막 달 포함(잠정)" if S["include_last_month"] else "마지막 달 제외"
    boundary = (f"{win['prev']} 대비 {win['cur']} 검색량과 현재 시점 성·연령 비율을 관측했고, 세그먼트별 월 추이 · {ref} 이후 · 구매는 관측하지 못했다"
                if applied else
                f"{win['prev']} 대비 {win['cur']} 전체 검색량만 관측했다 — gl={gl}에는 성·연령 비율이 없어 세그먼트 순위는 내지 않았다")
    kpis = []
    if t:
        kpis = [{"fact": facts_top["abs"].strip("{}"), "label": f"{q(tk)} {who} 절대 증가"},
                {"fact": facts_top["yoy"].strip("{}"), "label": "전년비"}]
        if "idx" in facts_top and applied:
            kpis.append({"fact": facts_top["idx"].strip("{}"), "label": f"{who} 비중 배수(평균 대비)"})
        kpis.append({"fact": facts_top["cur"].strip("{}"), "label": f"{who} {cur_n} 검색량"})
    report = {
        "meta": {"title": f"{S['category']} — {who}에서 늘고 있는 검색과 먼저 다룰 주제",
                 "subtitle": (f"{a.subtitle_note} · " if a.subtitle_note else "") + f"데이터 기준월 {ref} · 조회일 {a.queried_at} · {lab_ref}",
                 "skill": "spot-segment-risers", "version": a.version, "layout": "consulting"},
        "kpis": kpis,
        "support": support[:4],
        "boundary": boundary,
        "lede_html": lede_html,
        "scope": {"collected_at": a.queried_at, "latest_month": ref, "gl": gl, "selection": selection,
                  "missing": " · ".join(missing), "excluded": " · ".join(x for x in excluded if x),
                  "windows": {"기준": win["prev"], "비교": win["cur"], "처리": lab_ref}},
        "facts": None,
        "sections": [
            {"kind": "summary", "title": head_sum, "blocks": summary_blocks},
            {"kind": "trend", "title": (f"급등 1위는 {q(tk)} — 작년 값이 작은 급등은 따로 둔다" if t
                                        else "급등 기준을 넘은 검색어가 없다 — 작년 값이 작은 급등은 따로 둔다"),
             "fold": True, "blocks": trend_blocks},
            {"kind": "structure", "title": (f"최근 검색량 기준을 넘은 검색어 가운데 {who} 비중이 평균보다 가장 큰 것은 {q(over[0]['keyword'])} — 대상별 규모는 하한~상한으로 본다"
                                            if applied and over else
                                            f"대상별 규모와 증가 — {'세그먼트 없음(gl 사양)' if not applied else '비중 배수 기준을 넘은 검색어 없음'}"),
             "fold": True, "blocks": struct_blocks},
            {"kind": "action", "title": f"{tname} 기획을 넓힐지 · 고칠지 · 멈출지 정하는 조건", "fold": True, "blocks": [action]},
            {"kind": "appendix", "title": "숫자가 어디서 왔나 — 기준값 · 계산 정의 · 전체 판정", "blocks": [
                {"type": "paragraph", "html": f"기준값 [가정] — 전체 검색량 최소 기준 {f_gate} · 세그먼트 최소 기준 {f_sgate} · 급등 최소 전년비 {f_ming} · "
                                              f"비중 배수 최소 {f_mini}" + (f" · 함께 본 검색어의 평균 비중 {f_base} [추정]" if f_base else "")},
                {"type": "paragraph", "html": "세그먼트 비중 = 성별 비율 × 연령 비율(둘 다 고르면 독립 가정의 곱 [추정]) · "
                                              "세그먼트 검색량 = 전체 월 검색량 합 × 현재 비중 [추정] · 비중 배수 = 그 검색어의 세그먼트 비중 ÷ 함께 본 검색어의 검색량 가중 평균 비중 · "
                                              "전년비는 마지막 달을 뺀 창과 작년 같은 창의 비교 · "
                                              "대상 이름은 불용어 규칙 묶음이다 [추정]"},
                {"type": "details", "summary": "수집 기록 — 원장 · 세그먼트 메모 원문", "blocks": [{
                    "type": "table", "caption": "수집 기록 — 원장 · 세그먼트 메모 원문",
                    "columns": [{"key": "k", "label": "출처"}, {"key": "n", "label": "내용"}],
                    "rows": [{"k": "원장", "n": str(n)} for n in L.get("notes", [])] + [{"k": "세그먼트", "n": str(n)} for n in S.get("notes", [])],
                    "meta": dict(meta_common, method="수집 · 계산 스크립트가 남긴 메모 그대로", unit="문장")}]},
                {"type": "details", "summary": "검색어 전체 판정", "blocks": [{
                    "type": "table", "caption": "검색어별 판정 상태",
                    "columns": [{"key": "q", "label": "검색어"}, {"key": "s", "label": "판정"}, {"key": "d", "label": "성·연령"},
                                {"key": "v", "label": "최근 창"}, {"key": "b", "label": "작년 창"}, {"key": "t", "label": "든 목록"},
                                {"key": "sc", "label": "범위"}],
                    "rows": [{"q": r["keyword"], "s": r["gate_status"], "d": r["demography_status"], "v": num(r["volume_window"]),
                              "b": num(r["volume_prev_year_window"]), "t": r["tabs"].replace("과대 지수", "비중 배수"), "sc": r.get("scope", "")} for r in K],
                    "meta": dict(meta_common, method="계산 스크립트의 판정 상태 그대로", unit="건(창 합계 · 전체)")}]}]},
        ],
        "provenance": {"calls": calls, "currency": "크레딧"},
    }
    report["facts"] = F.d
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ {a.out} · 사실 {len(F.d)}개 · 메시지 {len(msgs)}개 · 할 일 {len(tasks)}개 · 호출 {len(calls)}건 (cost 합 {sum(c.get('cost') or 0 for c in calls)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
