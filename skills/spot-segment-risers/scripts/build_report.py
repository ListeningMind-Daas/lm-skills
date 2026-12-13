#!/usr/bin/env python3
"""STEP 9 · 저장된 계산 결과(segment_summary) + 호출 원장(ledger.json) + 해석(analysis.json) → report.json (컨설팅 한 장).

  python3 scripts/build_report.py brief       out/segment_summary_{category}.json --ledger ledger.json --queried-at 2026-10-15
  python3 scripts/build_report.py review-task out/segment_summary_{category}.json --ledger ledger.json --queried-at 2026-10-15 --analysis analysis.json
  python3 scripts/build_report.py review      out/segment_summary_{category}.json --analysis analysis.json --verdict PASS --by "검토자"
  python3 scripts/build_report.py assemble    out/segment_summary_{category}.json --ledger ledger.json --queried-at 2026-10-15 --analysis analysis.json -o report.json
  python3 scripts/render_report.py report.json -o report.html

누가 무엇을 하나 (분석 계층 규칙 — 한 단계 아래가 주인공이다):
- 이 스크립트: 숫자(사실 목록) · 그림 · 표 · **품목 합계와 다르게 움직이는 세그먼트 후보**까지 만든다. 답 · 메시지 · 할 일 문장을 지어내지 않는다.
- 해석 단계(에이전트): `brief` 가 낸 입력만 읽고 `analysis.json` 에 답 · 메시지 · 의미 · 할 일을 쓴다. 숫자는 사실 ID 로만.
- 쓰지 않은 검토자: `review-task` 가 낸 과제로 PASS · REVISE 를 판정하고 `review` 로 기록한다(해석 파일 지문에 묶인다).
- `assemble`: 공통 검사(analysis_gate.check_common) + 이 스킬 고유 검사를 통과해야 조립한다. 검토 PASS 가 없으면 한 장에 초안 표시가 찍힌다.

층: 입력은 품목 하나(--item)와 고객층 조건이고, 주인공은 그 아래 **세그먼트 후보**(세그먼트 사전의 한정어로 묶은 묶음 · segment_groups CSV)다.
사전에 걸리지 않은 브랜드 · 일반어 묶음은 «분류 밖»으로 합계에만 들고 후보 · 답 · 제목 · 할 일의 주어가 되지 않는다.
화면 말 — 성 · 연령은 «고객층», 사전 묶음은 판정 전이므로 «세그먼트 후보». 합계(품목에서 전년과 비교 가능한 묶음의 합)는 숫자 칩(맥락)으로만 둔다.
핵심 그림은 고객층 비중 배수 × 절대 증감(kr)이 먼저, 세그먼트 후보별 전년비 막대가 다음이다.
범위 미확인으로 보류한 후보(summary.scope_held)와 최소 기준 미만이라 순위에서 뺀 후보는 답 · 메시지 제목 · 할 일의 주어가 되지 않는다.
`provenance.calls` 는 원장의 호출 줄을 옮기되 호출 조건만 화면 말로 바꾼다. 후보 기준은 [가정]이다.
"""
import argparse, csv, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from segment_candidates import utf8_console  # noqa: E402
from segment_dict import ITEM_UNKNOWN, KIND_SEG, classify, load_themes  # noqa: E402
import analysis_gate as AG                   # noqa: E402

LBL_REAL, LBL_EST, LBL_ASM = "[실제 데이터]", "[추정]", "[가정]"
SRC_SET = "실행 설정 값(기본값 SKILL.md STEP 7)"
CALL_KEYS = ["id", "step", "at", "tool", "params", "purpose", "returned", "cost", "raw", "data_through", "status"]
# 품목 합계와 다르게 움직인다고 보는 기준 [가정] — 후보일 뿐이고, 메시지로 쓸지는 해석 단계가 정한다
FASTER_PP, OPPOSITE_MIN, SHARE_PP, MIN_KW, MIN_POOL, UNCLS_WARN, PROV_SHARE = 10.0, 3.0, 2.0, 2, 3, 50.0, 50.0
KIND_LABEL = {"faster": "합계 대비 빠른 증가", "opposite": "합계와 반대 방향", "share": "품목 내 비중 변화",
              "lean": "고객층 비중 기준 초과", "new": "신규 등장",
              "with": "합계와 같은 방향"}
UPPER, LOWER, TOTAL_NAME = "품목", "세그먼트 후보", "품목"
OWNER = "콘텐츠 기획자 · MD"
JARGON_X = ("과대 지수", "후보 풀", "엔티티", "demography", "over_index", "T4")
SALES = re.compile(r"점유|\}\}\s*명|(?:고객|사람|구매자|이용자)\s*수?(?:가|이|는|은)\s*(?:늘|증가|줄|감소)|(?:판매|매출|구매)(?:량)?(?:가|이|는|은)\s*(?:늘|증가|줄|감소)")
# 컨설팅 문체(references/consulting-voice.md) — 길이는 사실 ID 를 화면 표기로 바꾼 뒤 센다
COPY_MAX = {"thesis": 60, "head": 45, "point": 70, "so_what": 80, "slide_title": 46, "tag": 24, "question": 32, "task": 30}
VOCAB = (("석 달", "3개월", r"석 달"), ("열두 달", "12개월", r"열두 달"), ("여섯 달", "6개월", r"여섯 달"), ("시험", "파일럿", r"시험(?!용)"),
         ("늘리기 · 멈추기 · 줄이기", "확대 조건 · 중단 조건", r"늘리기|멈추기|줄이기"), ("그래서", "따라서", r"그래서"), ("다시 잡다", "재설정", r"다시 잡"),
         ("무엇으로 잴까", "측정 지표", r"무엇으로 잴까"), ("기록 없음", "미반영", r"기록 없음"), ("지켜보다", "모니터링", r"지켜보|지켜 보"),
         ("다시 세다", "재집계", r"다시 세"), ("우리", "자사 · 사내", r"우리"))
UP_W, DOWN_W = re.compile(r"늘|증가|커지|커집|상승|높"), re.compile(r"줄어|줄고|감소|작아|하락|낮|반대")


def skill_version():
    """판 번호의 정본은 SKILL.md frontmatter 다."""
    f = pathlib.Path(__file__).resolve().parent.parent / "SKILL.md"
    m = re.search(r'^\s*version:\s*"?([\w.\-]+)"?', f.read_text(encoding="utf-8"), re.M) if f.is_file() else None
    return m.group(1) if m else "0"


def read_csv(p):
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def num(v):
    if v in ("", None):
        return None
    f = float(v)
    return int(f) if f.is_integer() else f


def pct(v):
    return None if v in ("", None) else round(float(v) * 100, 1)


def q(k):
    return f"«{k}»"


ref_ = AG.ref_
SHOW_NAMES = 5                                                 # 한 문장에 이름을 이만큼까지만 적는다 — 나머지는 개수로
SCREEN_WORDS = (("과대 지수", "비중 배수"), ("게이트 미달", "최소 기준 미달"), ("고객층 기저 미달", "고객층 전년 값 미달"), ("고객층 전년 창", "고객층 전년 동기"),
                ("demography 미반환", "성·연령 값이 오지 않음"), ("전년 창", "전년 동기"), ("표기변형", "표기만 다른 검색"), ("시드", "분석 키워드"), ("연관어", "연관 검색어"),
                ("카테고리어", "품목 낱말"), ("첫 인덱스", "처음 잡힌 날"), ("다른 모드 전년비", "마지막 달을 넣은 전년비"), ("미반환", "응답 없음"), ("후보 넓히기", "후보 확장"), (" — ", " · "), (" → ", " 뒤 "))


def screen(s):
    """계산 스크립트의 상태 말을 화면 말로 바꾼다(값은 그대로)."""
    s = "" if s is None else str(s)
    for a, b in SCREEN_WORDS:
        s = s.replace(a, b)
    return s


def idx_show(v, base):
    """비중 배수 — 소수 둘째 자리에서 기준값과 같은 숫자로 보이면(기준과 꼭 같은 값 포함) 셋째 자리까지 적는다."""
    if v is None or base is None or round(float(v), 2) != round(float(base), 2):
        return v
    return f"{float(v):.3f}"


PARAM_WORDS = ((r"data_type=ads_metrics", "월 검색량만"), (r"data_type=all", "월별 검색량 · 성 · 연령"), (r"data_type=(\S+)", r"조회 종류 \1"),
               (r"period_days=(\d+)", r"최근 \1일"), (r"keywords?=", "검색어 "), (r"limit=(\d+)", r"최대 \1건"), (r"gl=", "나라 "))


def params_show(s):
    """원장의 호출 조건을 화면 말로 옮긴다(원장 파일에는 요청 원문이 그대로 남는다)."""
    s = str(s or "")
    for a, b in PARAM_WORDS:
        s = re.sub(a, b, s)
    return s


def some(names, count_fid=None):
    """이름 목록을 SHOW_NAMES 개까지만 적고 나머지는 개수(사실 ID)로 돌린다."""
    names = list(names)
    if len(names) <= SHOW_NAMES:
        return ", ".join(names)
    return ", ".join(names[:SHOW_NAMES]) + (f" 등 {ref_(count_fid)}" if count_fid else " 등")


def prepare(a):
    """결과 파일에서 사실 · 후보 · 그림 · 표를 만든다. brief 와 assemble 이 같은 함수를 쓰므로 사실 ID 가 같다."""
    sp = pathlib.Path(a.result)
    S = load(sp)
    K_all = read_csv(a.keywords or sp.with_name(S["files"]["keywords"]))
    E_all = read_csv(a.groups or sp.with_name(S["files"]["groups"]))
    items = [i for i in S["themes"]["items"] if i != ITEM_UNKNOWN and any(r["item"] == i for r in K_all)]
    item = a.item or (items[0] if len(items) == 1 else None)
    if item not in items:
        sys.exit(f"한 장에는 품목 하나만 싣는다 — --item 으로 고른다(이 결과의 품목: {', '.join(items)})")
    K = [r for r in K_all if r["item"] == item]
    E = [e for e in E_all if e["item"] == item]
    kw_in = {r["keyword"] for r in K}
    other_items = {(i if i != ITEM_UNKNOWN else "사전의 품목에 안 걸린 검색어"): n for i in dict.fromkeys(S["themes"]["items"] + [ITEM_UNKNOWN])
                   if i != item and (n := sum(1 for r in K_all if r["item"] == i))}
    others = [i for i in S["themes"]["items"] if i != item]
    nr = S.get("not_returned") or []
    try:                                                   # 응답이 없던 검색어도 사전으로 품목을 가른다
        fn = S["themes"]["file"]
        TH = load_themes(next((q for q in (pathlib.Path(fn), pathlib.Path(a.result).parent / fn, pathlib.Path(a.result).parent.parent / fn) if q.is_file()), fn))
        nr = [k for k in nr if classify(k, TH)["item"] in (item, ITEM_UNKNOWN)]
    except SystemExit:
        pass
    S = dict(S, not_returned=nr, scope_promoted=[k for k in S.get("scope_promoted") or [] if k in kw_in],
             notes=[n for n in S.get("notes", []) if not any(f"«{o}»" in n for o in others)])
    S = dict(S, tabs={k: [r for r in v if r["keyword"] in kw_in] for k, v in S["tabs"].items()},
             **{k: [r for r in S.get(k, []) if (r["keyword"] if isinstance(r, dict) else r) in kw_in]
                for k in ("exploded_out", "seg_small_out", "scope_held", "small_overindex_out", "small_newcomer_out", "issue_after_window", "no_demography")})
    L = load(a.ledger)
    calls = [dict({k: c.get(k) for k in CALL_KEYS if k in c}, params=params_show(c.get("params")),
                  **({"purpose": screen(c["purpose"])} if c.get("purpose") else {})) for c in L.get("calls", [])]
    kw_call = next((c["id"] for c in reversed(calls) if c.get("tool") == "keyword_info" and c.get("data_through")), None)
    if not kw_call:
        sys.exit("원장에 keyword_info all 호출(data_through 있음)이 없다 — segment_candidates.py ledger 로 덧붙인 뒤 다시 돌린다")
    src = f"{kw_call} · {S['files']['keywords']}"
    src_e = f"{kw_call} · {S['files']['groups']}"
    seg, win, g, C = S["audience"], S["window"], S["gates"], S["counts"]
    applied = bool(seg["applied"])
    who = seg["label"] if applied else "전체"
    ref, gl = S["data_ref_month"], S["gl"]
    n_win = int(win.get("size") or 3)
    cur_n = "최근 3개월" if n_win == 3 else f"최근 {n_win}개월"
    prev_n = "전년 동기 3개월" if n_win == 3 else f"전년 동기 {n_win}개월"
    seg_lab = LBL_EST if applied else LBL_REAL                 # 고객층 검색량 = 전체 × 현재 비중 — 파생
    facts = {}

    def F(fid, value, unit, label, calc, source=None, signed=False, **extra):
        if value is None:
            return None
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source or src_e, "calc": calc, **({"signed": True} if signed else {}), **extra}
        return fid

    F("GATE", g["gate"], "건", LBL_ASM, "검색어 전체 검색량 최소 기준(급등 판정은 전년 동기 · 비중 배수 순위는 최근 창)", SRC_SET)
    F("SGATE", g["seg_gate"], "건", LBL_ASM, "고객층 검색량 최소 기준", SRC_SET)
    F("MIN_GROWTH", round(g["min_growth"] * 100, 1), "%", LBL_ASM, "검색어를 급등으로 볼 최소 전년비(설정 비율 × 100)", SRC_SET)
    F("MIN_IDX", g["min_index"], "배", LBL_ASM, "고객층 비중 배수의 후보 기준(이 이상이면 «기준을 넘는다» · 1배 초과는 «평균보다 크다»일 뿐 후보가 아니다)", SRC_SET)
    F("TH_FAST", FASTER_PP, "%p", LBL_ASM, "후보 기준 · 증감률이 0보다 크고 합계보다 이만큼 이상 높으면 «빠르게 는다»", "스킬 기본 판정 기준")
    F("TH_OPP", OPPOSITE_MIN, "%", LBL_ASM, "후보 기준 · 합계와 방향이 반대이고 묶음과 합계의 증감률 크기가 모두 이 이상이면 «반대로 움직인다»", "스킬 기본 판정 기준")
    F("TH_SHARE", SHARE_PP, "%p", LBL_ASM, "후보 기준 · 합계 안 비중이 이만큼 이상 달라지면 «비중이 달라진다»", "스킬 기본 판정 기준")
    F("TH_KW", MIN_KW, "개", LBL_ASM, "증감률 근거를 중간으로 보는 최소 검색어 수 · 이보다 적은 묶음의 증감률은 근거 강도 낮음", "스킬 기본 판정 기준")
    F("N_KW", len(K), "개", LBL_REAL, f"{item}로 분류된, 월별 검색량이 조회된 검색어 수(완전 중복을 합친 뒤)", src)
    F("N_JUDGED", sum(1 for r in K if r["gate_status"] == "판정"), "개", LBL_REAL, "전년 동기의 전체 · 고객층 검색량이 모두 최소 기준 이상인 대표 검색어 수(새로 나타난 검색어와 결측 월이 있는 검색어 제외)", src)
    base_share = (S.get("baseline_share") or {}).get(item)
    if applied and base_share:
        F("BASE", round(base_share * 100, 1), "%", LBL_EST, f"{item} 검색어의 {who} 평균 비중 · 대표 검색어의 비중을 최근 창 검색량으로 가중 평균 × 100 · 범위 미확인 제외 · 검색어 {g['min_pool']}개 이상일 때만", src)

    # 잠정 묶음 = 마지막 달 처리에 따라 급등 기준을 넘나드는 검색어가 묶음 최근 창 고객층 검색량의 PROV_SHARE% 이상 [가정]
    # (검색어가 많은 묶음에서 작은 검색어 하나가 묶음 전체를 잠정으로 만들지 않게)
    prov_kw, prov_vol, grp_vol = {}, {}, {}
    for r in K:
        if r.get("dup_of") or r.get("variant_of"):
            continue
        v = num(r.get("audience_volume_window")) or 0
        grp_vol[r["group"]] = grp_vol.get(r["group"], 0) + v
        if r.get("provisional"):
            prov_kw.setdefault(r["group"], []).append(r["keyword"])
            prov_vol[r["group"]] = prov_vol.get(r["group"], 0) + v
    prov_kw = {g: ks for g, ks in prov_kw.items() if grp_vol.get(g) and prov_vol.get(g, 0) / grp_vol[g] * 100 >= PROV_SHARE}
    held_groups = {e["group"] for e in E if e["note"].startswith("범위 미확인")}
    held_names = sorted({r["keyword"] for r in S.get("scope_held", [])} | held_groups)

    ents = []
    for e in E:
        if e["group"] in held_groups:
            continue
        cur, prev, ab = num(e["audience_volume_lo"]), num(e["audience_prev_year_lo"]), num(e["audience_abs_change_lo"])
        ok = e["headline_ok"] == "예"
        ents.append({"name": e["group"], "out": e["group_kind"] != KIND_SEG, "n": int(num(e["n_keywords"]) or 0), "keywords": e["keywords"], "cur": cur, "prev": prev, "abs": ab,
                     "yoy": pct(e["yoy_lo"]), "idx": num(e["over_index_wavg"]) if applied else None, "ok": ok,
                     "cmp": ok and ab is not None and prev, "new": ok and bool(e["has_newcomer"]) and ab is None and cur is not None,
                     "prov": prov_kw.get(e["group"], []), "note": e["note"], "hi": num(e["audience_volume_hi"])})
    cmp_ = [x for x in ents if x["cmp"]]
    p_cur, p_prev = sum(x["cur"] for x in cmp_), sum(x["prev"] for x in cmp_)
    p_abs = p_cur - p_prev
    p_yoy = round((p_cur / p_prev - 1) * 100, 1) if p_prev else None
    segs, cmp_seg = [x for x in ents if not x["out"]], [x for x in cmp_ if not x["out"]]
    F("N_ENT", len(segs), "개", LBL_EST, f"{item} 아래 세그먼트 사전으로 묶은 세그먼트 후보 수(분류 밖 묶음 · 범위 미확인 검색어가 든 묶음 제외)")
    F("N_CMP", len(cmp_seg), "개", LBL_EST, "최근 창과 전년 동기가 모두 고객층 최소 기준 이상이라 전년과 비교 가능한 세그먼트 후보 수")
    F("N_UP", sum(1 for x in cmp_seg if x["abs"] > 0), "개", LBL_EST, "비교 가능한 세그먼트 후보 가운데 검색이 늘어난 수")
    if cmp_:
        F("P_CUR", p_cur, "건", seg_lab, f"{item}에서 전년과 비교 가능한 묶음(세그먼트 후보와 분류 밖 묶음)의 {who} 검색량 합 · 최근 창({win['cur']}) · 전년 값이 없는 검색어 포함")
        F("P_PREV", p_prev, "건", seg_lab, f"{item}에서 전년과 비교 가능한 묶음의 {who} 검색량 합 · 전년 동기({win['prev']})")
        F("P_ABS", p_abs, "건", seg_lab, "합계 최근 창 − 합계 전년 동기", signed=True)
        F("P_YOY", p_yoy, "%", seg_lab, "(합계 최근 창 ÷ 합계 전년 동기 − 1) × 100", signed=True)
        u_cur = sum(x["cur"] for x in cmp_ if x["out"])
        F("U_SHARE", round(u_cur / p_cur * 100, 1) if p_cur else None, "%", seg_lab,
          "분류 밖 묶음(세그먼트 사전의 한정어에 걸리지 않은 브랜드 · 일반어)의 최근 창 ÷ 합계 최근 창 × 100")
    for i, x in enumerate(ents, 1):
        k = x["code"] = f"E{i}"
        nm = x["name"]
        F(f"{k}_N", x["n"], "개", LBL_EST, f"{nm} 묶음에 든 대표 검색어 수" + (" · 분류 밖 묶음" if x["out"] else ""))
        F(f"{k}_CUR", x["cur"], "건", seg_lab, f"{nm} {who} 검색량 · 최근 창({win['cur']}) · 표기만 다른 검색은 한 번만")
        F(f"{k}_PREV", x["prev"], "건", seg_lab, f"{nm} {who} 검색량 · 전년 동기({win['prev']}) · 전년 값이 있는 검색어만")
        F(f"{k}_ABS", x["abs"], "건", seg_lab, f"{nm} 최근 창 − 전년 동기 · 전년 값이 있는 검색어만", signed=True)
        F(f"{k}_YOY", x["yoy"], "%", seg_lab, f"{nm} 증감 ÷ 전년 동기 × 100 · 전년 값이 있는 검색어만" + ("" if x["ok"] else " · 최근 창이나 전년 동기가 고객층 최소 기준 미만"), signed=True)
        iv = idx_show(x["idx"], g["min_index"])
        F(f"{k}_IDX", round(float(x["idx"]), 3) if isinstance(iv, str) else iv, "배", LBL_EST,
          f"{nm} {who} 비중 ÷ {item} 검색어의 평균 비중(검색량 가중)" + (" · 기준값과 비교할 수 있게 소수 셋째 자리까지" if isinstance(iv, str) else ""),
          **({"digits": 3} if isinstance(iv, str) else {}))
        x["gap"] = x["share"] = x["share_prev"] = x["dshare"] = None
        if x["cmp"]:
            x["gap"] = None if p_yoy is None else round(x["yoy"] - p_yoy, 1)
            x["share"], x["share_prev"] = round(x["cur"] / p_cur * 100, 1), round(x["prev"] / p_prev * 100, 1)
            x["dshare"] = round(x["share"] - x["share_prev"], 1)
            F(f"{k}_GAP", x["gap"], "%p", seg_lab, f"{nm} 증감률 − 합계 증감률", signed=True)
            F(f"{k}_SHARE", x["share"], "%", seg_lab, f"{nm} 최근 창 ÷ 합계 최근 창 × 100")
            F(f"{k}_SHARE_PREV", x["share_prev"], "%", seg_lab, f"{nm} 전년 동기 ÷ 합계 전년 동기 × 100")
            ds_raw = round(x["cur"] / p_cur * 100 - x["prev"] / p_prev * 100, 2)   # 기준값과 같은 숫자로 보이면 둘째 자리까지 적는다
            ds_fine = abs(x["dshare"]) == SHARE_PP and abs(ds_raw) != SHARE_PP
            F(f"{k}_DSHARE", ds_raw if ds_fine else x["dshare"], "%p", seg_lab,
              f"{nm} 합계 안 비중의 변화(최근 − 전년)" + (" · 반올림 전 값의 차 · 기준값과 비교할 수 있게 소수 둘째 자리까지" if ds_fine else ""),
              signed=True, **({"digits": 2} if ds_fine else {}))
            if p_abs and x["abs"] * p_abs > 0:
                F(f"{k}_DRIVE", round(x["abs"] / p_abs * 100, 1), "%", seg_lab,
                  f"{nm} 증감 ÷ 합계 증감 × 100(같은 방향일 때만 · 비율의 합은 100%와 다를 수 있음)")

    # ── 합계와 다르게 움직이는 세그먼트 후보
    cands = []

    def cand(kind, x, text, fids, weak):
        cands.append({"id": f"K{len(cands) + 1}", "kind": kind, "segment": x["name"], "code": x["code"], "text": text,
                      "facts": [f for f in fids if f in facts], "strength": "낮음" if weak else "중간", "why_weak": " · ".join(weak)})
    for x in segs:                                             # 분류 밖 묶음은 후보가 되지 않는다(합계에만 든다)
        k = x["code"]
        w_prov = [f"마지막 달 처리를 바꾸면 급등 기준을 넘나드는 검색어 포함({', '.join(x['prov'])})"] if x["prov"] else []
        w_rate = ([f"검색어 {x['n']}개로 된 묶음의 증감률"] if x["n"] < MIN_KW else []) + w_prov
        if x["new"]:
            cand("new", x, f"전년 동기에는 값이 없고 {cur_n} {ref_(k + '_CUR')}", [f"{k}_CUR", f"{k}_IDX"],
                 ["전년 값이 없어 증감을 계산할 수 없음"] + ([f"검색어 {x['n']}개로 된 묶음"] if x["n"] < MIN_KW else []))
        if x["cmp"] and p_yoy is not None:
            faster = x["gap"] >= FASTER_PP and x["yoy"] > 0
            if faster:
                cand("faster", x, f"증감률 {ref_(k + '_YOY')}(절대 {ref_(k + '_ABS')}) · 합계 {ref_('P_YOY')}보다 {ref_(k + '_GAP')} 높음",
                     [f"{k}_YOY", f"{k}_ABS", "P_YOY", f"{k}_GAP"], w_rate)
            if (not faster and p_yoy and x["yoy"] and (x["yoy"] > 0) != (p_yoy > 0)      # «빠르게 는다»와 겹치면 한 번만
                    and abs(x["yoy"]) >= OPPOSITE_MIN and abs(p_yoy) >= OPPOSITE_MIN):        # 합계가 제자리(크기 3% 미만)면 «반대»라 하지 않는다
                cand("opposite", x, f"합계는 {ref_('P_YOY')}인데 이 후보는 {ref_(k + '_YOY')}(절대 {ref_(k + '_ABS')})", [f"{k}_YOY", f"{k}_ABS", "P_YOY"], w_rate)
            if abs(x["dshare"]) >= SHARE_PP:
                cand("share", x, f"합계 안 비중 {ref_(k + '_SHARE_PREV')} → {ref_(k + '_SHARE')}({ref_(k + '_DSHARE')})",
                     [f"{k}_SHARE_PREV", f"{k}_SHARE", f"{k}_DSHARE", f"{k}_ABS"], w_prov)
        if applied and x["ok"] and x["idx"] is not None and x["idx"] >= g["min_index"] and (x["cur"] or 0) >= g["seg_gate"]:
            cand("lean", x, f"{who} 비중이 {item} 검색어 평균의 {ref_(k + '_IDX')}", [f"{k}_IDX", f"{k}_CUR"], [])

    if not cands:                                              # 다르게 움직이는 후보가 없으면 «같이 움직인다»를 후보로 낸다 — 메시지가 가리킬 하위가 있어야 한다
        for x in cmp_seg:
            k = x["code"]
            cand("with", x, f"증감률 {ref_(k + '_YOY')}(절대 {ref_(k + '_ABS')}) · 합계 {ref_('P_YOY')}와의 차이 {ref_(k + '_GAP')}",
                 [f"{k}_YOY", f"{k}_ABS", "P_YOY", f"{k}_GAP"], [f"검색어 {x['n']}개로 된 묶음의 증감률"] if x["n"] < MIN_KW else [])

    # ── 핵심 그림 ① 고객층 비중 배수 × 절대 증감(kr) ② 세그먼트 후보별 전년비와 절대 증감(같은 축) — 분류 밖 묶음은 그림에 넣지 않는다
    meta_common = {"period": f"{win['cur']} vs {win['prev']} (기준월 {ref})", "unit": "건(창 합계)", "source": f"월별 검색량 · 성 · 연령 조회 ({kw_call})",
                   "limits": ("고객층 검색량은 현재 성·연령 비율을 적용한 추정 · 검색은 구매가 아님" if applied else "전체 검색량 · 성·연령 비율 없음 · 검색은 구매가 아님")}
    shown = cmp_seg + [x for x in segs if x["new"]]
    bar = None
    if shown:
        bar = {"type": "chart", "chart": "bar",
               "meta": dict(meta_common, title=f"세그먼트 후보별 {who} 검색량 전년 동기 대비 증감",
                            takeaway=f"막대 하나가 세그먼트 후보 하나 · 맨 아래 줄이 {item} 합계 · 빈 막대는 전년 값이 없는 신규 후보",
                            unit="% · 건", method="최근 창 합 ÷ 전년 동기 합 − 1(마지막 달 제외) · 세그먼트 사전 묶음 · 표기만 다른 검색은 한 번만",
                            limits=meta_common["limits"] + " · 고객층 검색량이 최소 기준 미만이라 순위에서 뺀 후보와 분류 밖 묶음은 근거 자료의 표에만 있음"),
               "data": {"labels": [x["name"] for x in shown] + ([f"{item} 합계"] if cmp_ else []),
                        "values": [x["yoy"] if x["cmp"] else None for x in shown] + ([p_yoy] if cmp_ else []),
                        "abs": [x["abs"] if x["cmp"] else None for x in shown] + ([p_abs] if cmp_ else []), "value_unit": "%"}}
    pts = [{"label": x["name"], "x": x["idx"], "y": x["abs"], "size": x["cur"]} for x in cmp_seg if x["idx"] is not None]
    scatter = None
    if applied and len(pts) >= 2:
        scatter = {"type": "chart", "chart": "scatter",
                   "meta": dict(meta_common, title=f"{item} 세그먼트 후보별 {who} 비중 배수와 절대 증감",
                                takeaway=f"오른쪽일수록 {who} 비중이 평균보다 큰 후보 · 위일수록 검색이 많이 늘어난 후보",
                                unit="배 · 건", method=f"가로 = {who} 비중 ÷ {item} 검색어의 평균 비중(1 = 평균) · 세로 = {who} 절대 증감 · 점 면적 = {who} {cur_n} 검색량",
                                limits=meta_common["limits"] + f" · 평균은 이번에 모은 {item} 검색어 기준"),
                   "data": {"points": pts, "x_ref": 1, "x_ref_label": "품목 평균", "x_label": f"{who} 비중 배수", "y_label": f"{who} 검색량 증감(건)", "size_label": f"{who} {cur_n} 검색량(건)"}}

    # ── 근거 표
    idx_lab = f"{who} 비중 배수"
    ent_rows = []
    for x in ents:
        note = [t for t in ("최소 기준 미만이라 순위 제외" if not x["ok"] and x["cur"] is not None else "", "계산 불가(결측 월)" if x["cur"] is None else "",
                            "새로 나타남(전년 값 없음)" if x["new"] else "", "잠정" if x["prov"] else "", f"검색어 {x['n']}개" if x["n"] < MIN_KW else "") if t]
        if x["out"]:
            note = ["분류 밖(사전 한정어에 안 걸림 · 합계에만)"] + [t for t in note if t.startswith("검색어")]
        ent_rows.append({"e": x["name"], "n": x["n"], "b": x["prev"], "c": x["cur"], "d": x["abs"], "p": x["yoy"], "sh": x["share"], "i": idx_show(x["idx"], g["min_index"]),
                         "note": " · ".join(note) or None})
    table_ent = {"type": "table", "caption": "세그먼트 후보별 규모 · 증감",
                 "columns": [{"key": "e", "label": "묶음"}, {"key": "n", "label": "검색어 수"}, {"key": "b", "label": f"{prev_n}", "role": "base"},
                             {"key": "c", "label": f"{cur_n}", "role": "compare"}, {"key": "d", "label": "절대 증감", "role": "abs_change"},
                             {"key": "p", "label": "증감률(%)", "role": "pct_change"}, {"key": "sh", "label": "품목 내 비중(%)"}, {"key": "i", "label": idx_lab}],
                 "rows": ent_rows,
                 "meta": dict(meta_common, takeaway="증감률과 절대 증감을 함께 표기", method=f"세그먼트 후보별 {who} 검색 규모와 증감 · 대표 검색어만 합산 · 표기만 다른 묶음은 최댓값 · 전년 값이 작은 후보는 순위 문장에서 제외",
                              limits=meta_common["limits"] + " · 묶음은 세그먼트 사전이며 판정 전 · 분류 밖 묶음은 합계에만")}
    table_cand = {"type": "table", "caption": "주목 세그먼트 후보",
                  "meta": dict(meta_common, method="품목 합계와 다르게 움직이는 세그먼트 후보 · 스크립트 계산 · 판정 기준은 «분석 기준» 표"),
                  "columns": [{"key": "id", "label": "번호"}, {"key": "seg", "label": "세그먼트 후보"}, {"key": "kind", "label": "차이 유형"}, {"key": "st", "label": "근거 강도"}],
                  "rows": [{"id": k["id"], "seg": k["segment"], "kind": KIND_LABEL[k["kind"]], "st": k["strength"], "note": k["why_weak"] or None} for k in cands]}

    surge, newc, over = S["tabs"]["surge"], S["tabs"]["newcomer"], S["tabs"]["overindex"]
    exploded_kw = {r["keyword"] for r in S.get("exploded_out", [])}

    def kw_rows(rs, note_of):
        return [{"q": r["keyword"], "e": r["group"], "b": num(r["audience_volume_prev_year"]), "c": num(r["audience_volume_window"]),
                 "d": num(r["audience_abs_change"]), "p": pct(r["yoy"]), "i": idx_show(num(r["over_index"]), g["min_index"]), "note": note_of(r) or None} for r in rs]
    cols_kw = [{"key": "q", "label": "검색어"}, {"key": "e", "label": "세그먼트 후보"}, {"key": "b", "label": f"{who} {win['prev']}", "role": "base"},
               {"key": "c", "label": f"{who} {win['cur']}", "role": "compare"}, {"key": "d", "label": "절대 증감", "role": "abs_change"},
               {"key": "p", "label": "증감률(%)", "role": "pct_change"}, {"key": "i", "label": idx_lab}]
    trend_blocks = [{"type": "table", "caption": f"급등 검색어 · {who} 절대 증감 순", "columns": cols_kw,
                     "rows": kw_rows(surge, lambda r: " · ".join(t for t in (
                         "잠정(마지막 달 처리에 따라 급등 기준을 넘나듦)" if r.get("provisional") else "",
                         "창 이후 이슈 · 원인 근거 아님" if str(r.get("issue_timing", "")).startswith("창 이후") else "",
                         "사람 판단으로 승격(처음엔 범위 미확인)" if str(r.get("scope", "")).startswith("승격") else "") if t)),
                     "meta": dict(meta_common, method="전체 최소 기준 · 고객층 최소 기준 · 급등 최소 전년비를 모두 넘은 검색어 · 절대 증감 순(마지막 달 제외)")}]
    small = S.get("exploded_out", []) + S.get("seg_small_out", [])
    trend_blocks[0]["empty"] = ("세 기준(전체 · 고객층 최소 기준 · 급등 최소 전년비)을 모두 넘은 검색어가 없습니다."
                                + (" 전년 값이 작아 순위에서 뺀 상승은 바로 아래 표에 있습니다." if small else ""))
    if small:
        trend_blocks.append({"type": "table", "caption": "순위에서 뺀 급등 검색어 · 전년 값이 작아 증가율이 과대하게 나온 검색어", "columns": cols_kw,
                             "rows": kw_rows(small, lambda r: "전년 전체 검색량이 최소 기준 미만" if r["keyword"] in exploded_kw else f"전년 {who} 검색량이 최소 기준 미만"),
                             "meta": dict(meta_common, method="최소 기준 미달 행 · 전년 값이 작으면 작은 변화에도 증가율이 크게 움직임 · 참고용")})
    held = S.get("scope_held", [])
    if held:
        trend_blocks.append({"type": "table", "caption": "범위 미확인으로 순위에서 보류한 검색어 · 급상승 이슈에서만 왔고 분석 키워드나 연관 검색어와 겹침 없음",
                             "columns": cols_kw,
                             "rows": kw_rows(held, lambda r: " · ".join(t for t in (
                                 "범위 미확인 · 순위 보류" + (f"(기준 충족: {'·'.join(r.get('would_tabs') or [])})".replace("과대 지수", "비중 배수") if r.get("would_tabs") else ""),
                                 "창 이후 이슈 · 원인 근거 아님" if str(r.get("issue_timing", "")).startswith("창 이후") else "") if t)),
                             "meta": dict(meta_common, method="범위 점검(분석 키워드 · 카테고리어 포함 또는 연관 검색어와 낱말 공유)을 통과하지 못한 행 · 값은 계산했지만 순위 · 평균 · 한 장에서 제외 · "
                                          "사람이 범위 안이라고 확인한 것만 승격")})
    trend_blocks.append({"type": "table", "caption": "새로 나타난 검색어 · 전년엔 없다가 최근 등장",
                         "columns": [{"key": "q", "label": "검색어"}, {"key": "e", "label": "세그먼트 후보"}, {"key": "m", "label": "검색 시작 월"},
                                     {"key": "c", "label": f"{who} {win['cur']}"}, {"key": "i", "label": idx_lab}],
                         "rows": [{"q": r["keyword"], "e": r["group"], "m": r["first_active_month"], "c": num(r["audience_volume_window"]), "i": idx_show(num(r["over_index"]), g["min_index"]),
                                   "note": "전년 동기 결측 · 증감률 없음"} for r in newc],
                         "empty": f"최근 {g['new_within']}개월 안에 처음 검색되기 시작한 검색어 가운데 고객층 최소 기준을 넘은 것이 없습니다.",
                         "meta": dict(meta_common, method=f"검색 시작 월이 최근 창 끝에서 {g['new_within']}개월 안 · 그 전 달은 결측 또는 0 · 고객층 최근 창이 최소 기준 이상")})
    struct_blocks = [table_ent] + ([table_cand] if cands else [])
    if applied:
        struct_blocks.append({"type": "table", "caption": "고객층 비중 상위 검색어",
                              "columns": [{"key": "q", "label": "검색어"}, {"key": "e", "label": "세그먼트 후보"}, {"key": "s", "label": f"{who} 비중"},
                                          {"key": "i", "label": idx_lab}, {"key": "c", "label": f"{who} {win['cur']}"}],
                              "rows": [{"q": r["keyword"], "e": r["group"], "s": num(r["audience_share"]), "i": idx_show(num(r["over_index"]), g["min_index"]), "c": num(r["audience_volume_window"]),
                                        "note": "전년 값이 작아 급등 순위 제외" if r["keyword"] in exploded_kw else None} for r in over],
                              "meta": dict(meta_common, method=f"{who} 비중이 평균보다 큰 검색어 · 비중 배수 순 · 비중 배수 = 그 검색어의 {who} 비중 ÷ 함께 본 검색어의 평균 비중 · 배수 최소값 · 전체와 고객층 최근 창 최소 기준을 모두 넘은 행",
                                           limits="평균은 이번에 함께 본 검색어 기준(시장 전체 아님) · 성별 × 연령 곱은 독립 가정")})

    # ── 위험 · 다음 질문(스크립트가 붙이는 공통분 — 해석 단계가 더할 수 있다)
    risks = ["검색량은 관심 신호이며 판매량이나 사람 수가 아닙니다."]
    if applied:
        risks.append(f"{who} 검색량은 현재 성·연령 비율을 전년 동기에도 적용한 추정입니다. 따라서 검색어별 고객층 증감률은 전체 증감률과 같습니다. 고객층 비중의 변화는 이 자료로 알 수 없습니다.")
    risks.append("세그먼트 후보는 사람이 정한 세그먼트 사전의 한정어로 묶은 판정 전 묶음입니다. 실제로 경쟁 구도가 다른 하위 시장인지는 판정하지 않았습니다.")
    if "U_SHARE" in facts and facts["U_SHARE"]["value"] >= UNCLS_WARN:
        F("TH_UNCLS", UNCLS_WARN, "%", LBL_ASM, "세그먼트 후보가 품목 수요의 일부만 설명한다고 보는 분류 밖 비중 기준", "스킬 기본 판정 기준")
        risks.append(f"{item} 합계에서 분류 밖 묶음(브랜드 · 일반어)이 {ref_('U_SHARE')}를 차지합니다. 세그먼트 후보는 품목 수요의 일부만 설명합니다.")
    few = [x["name"] for x in segs if x["ok"] and x["n"] < MIN_KW]
    if few:
        F("N_FEW", len(few), "개", LBL_EST, f"검색어 {MIN_KW}개 미만으로 된 세그먼트 후보 수(최소 기준을 넘은 후보 가운데)")
        risks.append(f"검색어가 {ref_('TH_KW')} 미만인 세그먼트 후보 {ref_('N_FEW')}는 증감률 근거가 약합니다. 해당 후보의 검색어 수는 세그먼트 후보 표에 표시했습니다.")
    smalls = [x["name"] for x in segs if not x["ok"] and x["cur"] is not None]
    if smalls:
        F("N_SMALL", len(smalls), "개", LBL_EST, "최근 창이나 전년 동기가 고객층 최소 기준 미만이라 순위에서 뺀 세그먼트 후보 수")
        risks.append(f"고객층 검색량이 최소 기준 미만이라 순위 판단에서 제외한 세그먼트 후보는 {some(smalls, 'N_SMALL')}입니다. 해당 후보는 표에만 표시했습니다.")
    provs = [x["name"] for x in segs if x["prov"] and x["ok"]]
    if provs:
        F("TH_PROV", PROV_SHARE, "%", LBL_ASM, "넘나드는 검색어가 묶음 최근 창 고객층 검색량에서 이 비중 이상이면 묶음을 잠정으로 본다", "스킬 기본 판정 기준")
        F("N_PROV", len(provs), "개", LBL_EST, "마지막 달 처리에 따라 급등 기준을 넘나드는 검색어가 든 세그먼트 후보 수(최소 기준을 넘은 후보 가운데)")
        risks.append(f"마지막 달 처리에 따라 급등 판정이 바뀌는 잠정 세그먼트 후보는 {some(provs, 'N_PROV')}입니다.")
    unheld = lambda xs: [n for n in xs or [] if not any(h and h in n for h in held_names)]   # 보류한 이름은 한 장의 어느 문장에도 올리지 않는다
    prom = [k for k in dict.fromkeys(((L.get("scope") or {}).get("promoted") or []) + (S.get("scope_promoted") or [])) if k in kw_in]
    if unheld(S.get("small_overindex_out")):
        risks.append(f"{who} 비중 배수는 크지만 검색량이 작아 순위에서 제외한 검색어는 {some(unheld(S['small_overindex_out']))}입니다.")
    if held:
        risks.append("급상승 이슈에서만 수집되고 분석 키워드 · 연관 검색어와 겹치지 않는 검색어는 범위 미확인으로 분류했습니다. 해당 검색어는 근거 자료 표에만 표시했습니다.")
    if prom:
        risks.append(f"범위 미확인에서 사람 판단으로 승격한 검색어는 {', '.join(prom)}입니다. 범위 판단이 바뀌면 결론도 바뀝니다.")
    if unheld(S.get("issue_after_window")):
        risks.append(f"이슈가 계산 기간 이후에 처음 나타난 검색어는 증감의 원인 근거로 쓰지 않았습니다. 해당 검색어는 {some(unheld(S['issue_after_window']))}입니다.")
    risks.append((f"평균은 이번에 수집한 {item} 검색어 기준이며 시장 전체가 아닙니다. " if applied else "합계는 이번에 수집한 검색어 기준이며 시장 전체가 아닙니다. ") + "월 단위 자료라 주간 변화는 보지 않았습니다.")
    # 후속 검증 과제 — 질문은 무엇을 판단하는지, 데이터를 받는 방법은 «검증 방법»(how)에. «<과제>»는 조립에서 대상 후보의 실행 과제 ID 로 바뀐다
    questions = []
    lean_names = [k["segment"] for k in cands if k["kind"] == "lean"]
    if applied:
        questions.append({"q": "기준 초과 후보는 **구매에서도 고객층 비중**이 큽니까?",
                          "how": f"사내 회원 구매 데이터에서 해당 상품군의 {who} 비중을 품목 평균과 대조", "cost": "비용 없음(사내 데이터)", "_targets": lean_names,
                          "branches": [{"if": "평균보다 크면", "then": "<과제> 대상 고객층 유지"}, {"if": "평균 이하이면", "then": "<과제> 대상을 구매 비중이 큰 고객층으로 재설정"}]})
    news = [x["name"] for x in segs if x["new"]]
    if provs:                                                  # 후보마다 같은 틀의 질문을 되풀이하지 않는다 — 종류마다 하나
        questions.append({"q": "잠정 후보의 증가가 **마지막 달 확정 뒤에도 유지**됩니까?",
                          "how": f"잠정 세그먼트 후보({some(provs, 'N_PROV')})를 마지막 달 확정 뒤 월별 검색량으로 재집계 · 급등 기준 {ref_('MIN_GROWTH')}과 대조", "cost": "월별 검색량 조회 · 크레딧 소요(호출 전 견적)", "_targets": provs,
                          "branches": [{"if": "유지되면", "then": "<과제> 유지"}, {"if": "기준 아래로 내려가면", "then": "<과제> 중단 · 기획 후보에서 제외"}]})
    if news:
        F("N_NEW", len(news), "개", LBL_EST, "전년 값이 있는 검색어가 없고 새로 나타난 검색어가 든 세그먼트 후보 수(최근 창이 고객층 최소 기준 이상)")
        questions.append({"q": "신규 후보의 검색이 **전년 동기까지 지속**됩니까?",
                          "how": f"신규 세그먼트 후보({some(news, 'N_NEW')})를 전년 동기 값이 쌓인 월별 검색량으로 재집계", "cost": "월별 검색량 조회 · 크레딧 소요(호출 전 견적)", "_targets": news,
                          "branches": [{"if": "이어지면", "then": "기획 후보에 추가"}, {"if": "끊기면", "then": "일시적 관심으로 보고 기획 후보에서 제외"}]})
    if "TH_UNCLS" in facts:                                   # 분류 밖이 크면 사전부터 보강한다(분석 계층 규칙 §13)
        questions.append({"q": "분류 밖 검색어를 나누면 **후보 우선순위**가 바뀝니까?",
                          "how": f"분류 밖 검색어({ref_('U_SHARE')})의 한정어를 세그먼트 사전에 추가해 재집계 · 제품 유형 판정은 연계 스킬",
                          "cost": "사전 보강은 비용 없음 · 하위 시장 판정은 크레딧 소요(호출 전 견적)",
                          "skill": "discover-sub-markets", "pass": [{"label": "품목", "value": item}, {"label": "분류 밖 검색어 비중", "value": f"{facts['U_SHARE']['value']}%"}],
                          "branches": [{"if": "우선순위가 바뀌면", "then": "새 순서로 실행 과제 재작성"}, {"if": "유지되면", "then": "현재 실행 과제 유지"}]})
    if not questions:
        questions.append({"q": "연관 검색어를 넓혀도 **후보 우선순위가 유지**됩니까?", "how": "연관 검색어 수를 늘려 같은 계산으로 재집계",
                          "cost": "연관 검색어 · 검색량 조회 · 크레딧 소요(호출 전 견적)",
                          "branches": [{"if": "우선순위가 바뀌면", "then": "새 순서로 실행 과제 재작성"}, {"if": "유지되면", "then": "현재 실행 과제 유지"}]})
    return {"S": S, "K": K, "L": L, "ents": ents, "cmp": cmp_, "segs": segs, "cmp_seg": cmp_seg, "item": item, "other_items": other_items, "cands": cands, "facts": facts, "calls": calls, "applied": applied, "who": who, "seg": seg,
            "win": win, "g": g, "C": C, "ref": ref, "gl": gl, "cur_n": cur_n, "prev_n": prev_n, "bar": bar, "scatter": scatter, "trend_blocks": trend_blocks,
            "struct_blocks": struct_blocks, "risks": risks, "questions": questions, "held_names": held_names, "meta_common": meta_common, "kw_call": kw_call, "prom": prom,
            "pool": {"cur": p_cur, "prev": p_prev, "abs": p_abs, "yoy": p_yoy}}


def cand_lines(D):
    return [f"- **{k['id']}** {k['segment']} · {KIND_LABEL[k['kind']]}: {k['text']} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "")
            for k in D["cands"]]


def threshold_note(D):
    return (f"증감률이 합계보다 {FASTER_PP:g}%p 이상 높음 · 합계와 방향이 반대(묶음 · 합계 증감률 크기 모두 {OPPOSITE_MIN:g}% 이상) · 합계 안 비중 {SHARE_PP:g}%p 이상 변화 · "
            f"고객층 비중 배수 {D['g']['min_index']:g}배 이상 · 전년 값 없이 새로 나타남 / 검색어 {MIN_KW}개 미만 묶음의 증감률 · 잠정 · 새 후보는 근거 강도 낮음")


# ───────────────────────── brief
def cmd_brief(a):
    D = prepare(a)
    out = pathlib.Path(a.result).resolve().parent
    S, who, P = D["S"], D["who"], D["pool"]
    L = [f"# 해석 입력 · {S['category']} · {who} · {D['win']['cur']} vs {D['win']['prev']} · 기준월 {D['ref']} · 조회일 {a.queried_at}", "",
         "아래 데이터만 근거로 `analysis.json` 을 쓴다(모양은 `analysis.template.json`).",
         "- **품목을 물었으니 주인공은 세그먼트 후보다.** 합계는 숫자 칩으로 따로 나가니, 메시지는 «합계와 다르게 움직이는 세그먼트 후보»(K 번호)에서 고른다. 후보가 둘 이상이면 메시지 둘 이상이 후보를 가리켜야 한다.",
         "- 낱말: 성 · 연령은 «고객층», 세그먼트 사전 묶음은 판정 전이므로 «세그먼트 후보»로 쓴다. «세그먼트»만 따로 쓰지 않는다.",
         "- 분류 밖 묶음(브랜드 · 일반어)은 합계에만 든다. 답 · 메시지 제목 · 할 일의 주어로 쓰지 않는다.",
         "- 고객층에 대해 말할 수 있는 것은 «어느 세그먼트 후보의 고객층 비중이 품목 평균보다 큰가»다. 고객층 증감률은 전체 증감률과 같으니 고객층 자체의 변화로 쓰지 않는다.",
         "- 숫자는 사실 ID(`{{E1_ABS}}`)로만 쓴다. 사실 ID 는 단위와 부호까지 붙어 나온다(`{{P_YOY}}` → «+12.9%»). 뒤에 단위를 다시 쓰지 않는다.",
         "- 증감률은 절대 증감과 함께 쓴다. 순위 말(«가장 크게»)은 값으로 확인한다. 최소 기준 미만이라 순위에서 뺀 후보를 답 · 메시지 제목 · 할 일의 주어로 쓰지 않는다.",
         f"- **고객층 값은 추정이다.** {who} 검색량은 지금 성·연령 비율을 전년에도 씌운 값이라 «이 고객층이 늘었다 · 옮겨 왔다»처럼 고객층 자체의 변화로 쓰지 않는다. 쓸 수 있는 말은 «{who} 비중이 평균보다 큰 후보» · «그 후보의 검색이 늘고 있다»다."
         if D["applied"] else "- 이 나라 자료에는 성·연령 비율이 없다. 고객층에 관한 말을 쓰지 않고 전체 검색으로만 쓴다.",
         "- 답 · 제목 · 할 일 제목에는 사실 ID 밖의 숫자를 쓸 수 없다. 고객층 이름에 숫자가 들어 있으면(«20대 여성») 그 자리에서는 «이 고객층»으로 쓴다.",
         "- 근거 강도가 «낮음»인 후보가 하나라도 든 메시지의 `so_what` 은 (가설)로 끝낸다(조립이 메시지 아래에 가장 낮은 근거 강도를 붙인다). 메시지가 모두 낮음이면 답 문장에도 «가설»을 쓴다.",
         "- 본문 문장(lede · support · head · points · so_what · implication · risks)은 합쇼체(~습니다)로, 할 일 칸(title · why · metric · expand · stop)은 명사형으로 짧게 쓴다.",
         "- **확인은 할 일이 아니다.** «확인한다 · 다시 잰다»는 `next_questions`(결과마다 무엇을 할지)로 쓴다. 날짜와 실행 시기 말을 쓰지 않는다. 할 일은 순서로만.",
         f"- 줄표와 꾸미는 말을 쓰지 않는다. 인과를 단정하지 않는다. 검색을 판매 · 점유 · 사람 수로 쓰지 않는다. 해석 글자 수 합은 {AG.TEXT_BUDGET}자까지다.",
         f"- **컨설팅 문체(references/consulting-voice.md).** `thesis.text` 는 무엇을 · 어디에 하는지만 쓴 결론 한 문장({COPY_MAX['thesis']}자 이하 · 합쇼체 · 단서와 두 번째 권고 없이) · 단서는 `thesis.tag`, 근거 수치는 `thesis.points` 셋까지.",
         f"- 메시지 `head` 는 결론 한 문장({COPY_MAX['head']}자 이하 · 숫자 하나까지 · 단서 · 방법 설명 없이) · `points` 셋까지 한 줄({COPY_MAX['point']}자 이하)씩 · `so_what` 은 실행 과제와 이어지는 한 문장({COPY_MAX['so_what']}자 이하) · 단서는 `note`. 길이는 사실 ID 를 값으로 바꾼 뒤 센다.",
         "- `exec_summary` 세 칸(situation · action · risks)은 셋까지 개조식 명사형(«~입니다»로 끝내지 않는다) · situation = 대상 + 수치(사실 ID) + 판정 명사 · action = 과제 ID + 대상 + 행동 명사 / 우선순위 · 담당 / 확대 기준 · risks = 한계 명사구.",
         f"- 후속 검증 질문(`next_questions[].q`)은 관련 질문 칩처럼 «?»로 끝나는 한 질문({COPY_MAX['question']}자 이하) · 판단할 핵심어를 **굵게** · 방법 · 결과별 행동 · 연계 스킬 · 비용은 how · branches · skill · cost 칸에.",
         "- 문단은 한 문장에 메시지 하나 — 짧고 완결된 문장(80자 안팎)으로 쓰고 군말을 뺀다.",
         "- 어휘: " + " · ".join(f"{a_}→{b_}" for a_, b_, _ in VOCAB) + ".", "",
         "## 합계(맥락 · 숫자 칩으로 나간다)"]
    if D["cmp"]:
        L.append(f"- {D['item']}에서 전년과 비교 가능한 묶음 {len(D['cmp'])}개(세그먼트 후보 N_CMP {len(D['cmp_seg'])}개 + 분류 밖 묶음)의 {who} 검색 합: 전년 동기 P_PREV {P['prev']:,} → 최근 창 P_CUR {P['cur']:,} · 증감 P_ABS {P['abs']:+,} · 증감률 P_YOY {P['yoy']:+}%")
    else:
        L.append("- 전년과 비교 가능한 세그먼트 후보가 없다. 합계 사실이 없다.")
    if "BASE" in D["facts"]:
        L.append(f"- {D['item']} 검색어의 {who} 평균 비중 BASE {D['facts']['BASE']['value']}% · 비중 배수 1 = 이 평균")
    if "U_SHARE" in D["facts"]:
        L.append(f"- 합계 가운데 분류 밖 묶음 U_SHARE {D['facts']['U_SHARE']['value']}%")
    L += ["", "## 세그먼트 후보(주인공)", f"| 코드 | 세그먼트 후보 | 검색어 수 | 전년 동기 | 최근 창 | 증감 | 증감률 | 합계와의 차이 | 합계 안 비중(전년→최근) | {who} 비중 배수 | 상태 |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    fv = lambda v, s=None: "" if v is None else (f"{v:,}" if s is None else f"{v:+,}{s}")
    for x in D["ents"]:
        st = "비교 가능" if x["cmp"] else "새로 나타남(전년 값 없음)" if x["new"] else "계산 불가" if x["cur"] is None else "최소 기준 미만이라 순위 제외(주어로 쓰지 않는다)"
        st += " · 잠정" if x["prov"] else ""
        L.append(f"| {x['code']} | {x['name']} | {x['n']} | {fv(x['prev'])} | {fv(x['cur'])} | {fv(x['abs'], '')} | {fv(x['yoy'], '%')} | {fv(x['gap'], '%p')} | "
                 f"{'' if x['share'] is None else f'{x['share_prev']}→{x['share']}%'} | {'' if x['idx'] is None else x['idx']} | {st} |")
    L += ["", "후보마다 쓸 수 있는 사실 ID: `E1_N` · `E1_PREV` · `E1_CUR` · `E1_ABS` · `E1_YOY` · `E1_GAP` · `E1_SHARE_PREV` · `E1_SHARE` · `E1_DSHARE` · `E1_DRIVE` · `E1_IDX` (있는 것만 · `facts.json`)",
          "개수로 말할 때: `N_ENT`(후보 수) · `N_CMP`(비교 가능한 후보) · `N_UP`(그중 늘어난 후보). 표본이 작으니 비율 대신 «N개 중 M개»로 쓴다.",
          "", f"## 합계와 다르게 움직이는 세그먼트 후보 [가정: {threshold_note(D)}]"]
    L += cand_lines(D) or ["- 후보 없음. 전년과 비교 가능한 세그먼트 후보가 없다. 메시지는 합계 기준(about: total)으로 쓰고 그 사실을 적는다."]
    if any(k["kind"] == "with" for k in D["cands"]):
        L.append("- 기준을 넘은 후보가 없어 «합계와 같이 움직인다»를 후보로 냈다. 다르게 움직이는 것처럼 쓰지 않는다.")
    if D["held_names"]:
        L += ["", "## 한 장에 쓰지 않는 이름(범위 미확인 보류)", "- " + ", ".join(D["held_names"])]
    L += ["", "## 스크립트가 붙이는 위험과 다음 질문(되풀이하지 않는다)"] + [f"- {r}" for r in D["risks"]] + [f"- 질문: {x['q']}" for x in D["questions"]]
    (out / "brief.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(D["facts"], ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "candidates.json").write_text(json.dumps(D["cands"], ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = {"thesis": {"text": "결론 한 문장 — 어느 세그먼트 후보에 무엇을 하는지(60자 이하 · 합쇼체 · 단서 없이)", "tag": "(가설이면) 가설 기반 파일럿 · 사내 지표 검증",
                      "points": ["근거 수치 한 줄 — {{E1_IDX}} 처럼(셋까지)"]},
           "exec_summary": {"situation": ["대상 + 수치({{E1_YOY}}) + 판정 명사(셋까지 · 명사형)"], "action": ["A1 대상 + 행동 명사", "1순위 · 담당", "확대 기준"],
                            "risks": ["한계 명사구(셋까지)"]},
           "slide_title": "(선택) PPT 한 장 제목 한 줄(46자 이하)",
           "lede": "결론 한 문장 — 이 고객층 기획에서 어느 세그먼트 후보를 먼저 다루고 무엇을 다르게 하나(날짜 없이 · 합쇼체)",
           "headings": {"summary": "핵심 그림이 말하는 결론 한 줄(답 문장과 다르게 · 줄표 없이 · 합쇼체)"},
           "support": ["답을 받치는 사실 2~3줄 — 숫자 칩(P_CUR · P_ABS · P_YOY)과 겹치지 않게 세그먼트 후보 사실로"],
           "messages": [{"about": ["K1"], "head": "결론 한 줄", "points": ["사실 2~4줄 — {{E1_YOY}}(절대 {{E1_ABS}}) 처럼"], "so_what": "따라서 어느 실행 과제로 이어지나 (해석)", "note": "(선택) 단서 · 근거 강도 이유"},
                        {"about": ["total"], "head": "(후보가 없을 때만) 합계 기준 메시지", "points": ["…", "…"], "so_what": "… (가설)"}],
           "implication": {"html": "먼저 검토할 방향 — …을 권합니다.", "unreviewed": ["판매량 · 재고", "다른 고객층의 같은 주제 수요"]},
           "actions": [{"id": "A1", "title": "대상 + 조치 + 파일럿(명사구 30자 이하 · 날짜 없이 · 먼저 할 일부터)", "target": "세그먼트 후보 이름 또는 품목", "why": "근거 한 줄(명사형)",
                        "metric": "측정 지표(KPI)", "expand": "확대 조건", "stop": "중단 조건"}],
           "risks": ["(선택) 이 분석만의 위험 — 공통 위험은 스크립트가 붙인다"],
           "next_questions": [{"q": "(선택) 판단할 것을 묻는 짧은 질문 — 핵심어는 **굵게**?", "how": "검증 방법(데이터를 받는 방식은 여기에)", "cost": "추가 비용",
                               "skill": "(선택) 후속 검증을 맡을 연계 스킬", "pass": [{"label": "인계 항목", "value": "값"}],
                               "branches": [{"if": "결과 1", "then": "이어질 행동"}, {"if": "결과 2", "then": "이어질 행동"}]}]}
    (out / "analysis.template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"해석 입력 → {out / 'brief.md'} · 사실 {len(D['facts'])}개 · 다르게 움직이는 세그먼트 후보 {len(D['cands'])}개 → candidates.json · 작성 틀 → analysis.template.json")
    return 0


# ───────────────────────── 해석 검사
def targets_of(D):
    return {x["name"] for x in D["segs"] if x["ok"]} | {TOTAL_NAME}


def kpi_ids(D):
    return [f for f in ("P_CUR", "P_ABS", "P_YOY") if f in D["facts"]]


def texts_of(an):
    """(자리, 문장) — 해석 파일의 모든 글."""
    th = thesis_of(an) or {}
    ex = an.get("exec_summary") or {}
    out = [("lede", an.get("lede")), ("headings.summary", (an.get("headings") or {}).get("summary")), ("thesis.text", th.get("text")), ("thesis.tag", th.get("tag")),
           ("slide_title", an.get("slide_title"))]
    out += [(f"thesis.points[{i}]", x) for i, x in enumerate(th.get("points") or [], 1)]
    out += [(f"exec_summary.{k}[{i}]", x) for k in ("situation", "action", "risks") for i, x in enumerate(ex.get(k) or [], 1) if isinstance(ex, dict)]
    out += [(f"messages[{i}].note", m.get("note")) for i, m in enumerate(an.get("messages") or [], 1)]
    out += [(f"support[{i}]", x) for i, x in enumerate(an.get("support") or [], 1)]
    for i, m in enumerate(an.get("messages") or [], 1):
        out += [(f"messages[{i}].head", m.get("head")), (f"messages[{i}].so_what", m.get("so_what"))]
        out += [(f"messages[{i}].points[{j}]", p) for j, p in enumerate(m.get("points") or [], 1)]
    out.append(("implication", (an.get("implication") or {}).get("html")))
    for x in an.get("actions") or []:
        out += [(f"{x.get('id')}.{k}", x.get(k)) for k in ("title", "why", "metric", "expand", "stop")]
    out += [(f"risks[{i}]", x) for i, x in enumerate(an.get("risks") or [], 1)]
    for i, x in enumerate(an.get("next_questions") or [], 1):
        out += [(f"next_questions[{i}].q", x.get("q")), (f"next_questions[{i}].how", x.get("how"))]
    return [(w, AG.plain(t)) for w, t in out if t]


def thesis_of(an):
    """해석의 핵심 판단 — 문자열이면 {"text": …} 로 맞춘다."""
    th = an.get("thesis")
    return {"text": th} if isinstance(th, str) else th if isinstance(th, dict) else None


def screen_len(t, facts):
    """화면에 보이는 글자 수 — 사실 ID 를 렌더러와 같은 표기로 바꾼 뒤 센다."""
    import render_report as RR
    return len(RR.plain(t, facts))


def check_voice(an, D):
    """컨설팅 문체 — 핵심 판단 · 경영진 요약 · 인사이트 길이 · 어휘(references/consulting-voice.md)."""
    errs, facts = [], D["facts"]
    need = lambda ok, msg: errs.append(msg) if not ok else None
    th = thesis_of(an) or {}
    if an.get("thesis") is not None:
        t = AG.plain((th or {}).get("text"))
        need(t, "thesis.text 가 비었다 — 결론 한 문장")
        if t:
            n = screen_len(t, facts)
            need(n <= COPY_MAX["thesis"], f"thesis.text 는 결론 한 문장 {COPY_MAX['thesis']}자 이하 — 화면 {n}자(단서는 tag, 근거 수치는 points 로)")
            need(AG.POLITE.search(t) and len(re.findall(r"[.?!](?:\s|$)", t)) <= 1, "thesis.text 는 합쇼체 한 문장으로 끝낸다")
            need("—" not in t and not AG.bare_numbers(t), "thesis.text: 줄표 · 사실 목록을 거치지 않은 숫자를 쓰지 않는다")
            need(not re.search(r"지만|이나 |다만|가설|해석", t), "thesis.text 에 단서(«…지만» · 가설 표시)를 넣지 않는다 — tag 로")
        need(len(AG.plain(th.get("tag"))) <= COPY_MAX["tag"], f"thesis.tag 는 짧은 꼬리표({COPY_MAX['tag']}자 이하)")
        pts = th.get("points") or []
        need(len(pts) <= 3, "thesis.points 는 셋까지")
        for i, x in enumerate(pts, 1):
            need(screen_len(x, facts) <= COPY_MAX["point"], f"thesis.points[{i}] 는 한 줄({COPY_MAX['point']}자 이하)")
    ex = an.get("exec_summary")
    if ex is not None:
        need(isinstance(ex, dict) and set(ex) <= {"situation", "action", "risks"}, "exec_summary 는 {situation, action, risks}")
        ex = ex if isinstance(ex, dict) else {}
        ids = [x.get("id") for x in an.get("actions") or []]
        for k in ("situation", "action", "risks"):
            xs = ex.get(k) or []
            need(isinstance(xs, list) and len(xs) <= 3, f"exec_summary.{k} 는 셋까지")
            for i, x in enumerate(xs, 1):
                t = AG.plain(x)
                need(t and not (AG.POLITE.search(t) or AG.PLAIN_END.search(t)), f"exec_summary.{k}[{i}]: 개조식 명사형으로 쓴다(«~입니다»로 끝내지 않는다) — «{t[-14:]}»")
        if ex.get("situation"):
            need(any(AG.refs_in(x) for x in ex["situation"]), "exec_summary.situation: 대상 + 수치(사실 ID) + 판정 명사 — 수치가 없다")
        if ex.get("action") and ids:
            need(AG.plain(ex["action"][0]).split(" ")[0] in ids, "exec_summary.action 첫 줄은 과제 ID 로 시작한다(«A1 …»)")
    for i, m in enumerate(an.get("messages") or [], 1):
        h = AG.plain(m.get("head"))
        n = screen_len(h, facts)
        need(n <= COPY_MAX["head"], f"messages[{i}].head 는 결론 한 문장 {COPY_MAX['head']}자 이하 — 화면 {n}자(단서 · 방법은 note 로)")
        need(len(AG.refs_in(h)) <= 1, f"messages[{i}].head 에는 숫자를 하나까지")
        need(len(m.get("points") or []) <= 3, f"messages[{i}].points 는 셋까지")
        for j, x in enumerate(m.get("points") or [], 1):
            n = screen_len(x, facts)
            need(n <= COPY_MAX["point"], f"messages[{i}].points[{j}] 는 한 줄 {COPY_MAX['point']}자 이하 — 화면 {n}자")
        n = screen_len(m.get("so_what"), facts)
        need(n <= COPY_MAX["so_what"], f"messages[{i}].so_what 은 한 문장 {COPY_MAX['so_what']}자 이하 — 화면 {n}자")
    for x in an.get("actions") or []:                        # 과제 이름은 로드맵 카드(«A1 … → A2 …»)에도 나간다
        n = screen_len(x.get("title"), facts)
        need(n <= COPY_MAX["task"], f"{x.get('id')}.title 은 짧은 행동 명사구 {COPY_MAX['task']}자 이하 — 화면 {n}자(«대상 + 조치 + 파일럿»)")
    if an.get("slide_title"):
        n = screen_len(an["slide_title"], facts)
        need(n <= COPY_MAX["slide_title"], f"slide_title 은 한 줄 {COPY_MAX['slide_title']}자 이하 — 화면 {n}자")
    import render_report as RR
    for i, q in enumerate(an.get("next_questions") or [], 1):
        sk = (q or {}).get("skill")
        need(not sk or sk in RR.KIT_SKILLS, f"next_questions[{i}].skill «{sk}» 은 공개 키트 스킬 이름")
        need(all(isinstance(x, dict) and AG.plain(x.get("label")) for x in (q or {}).get("pass") or []), f"next_questions[{i}].pass 는 {{label, value}} 목록")
        qt = AG.plain((q or {}).get("q")).replace("**", "")
        need(qt.endswith("?") and screen_len(qt, facts) <= COPY_MAX["question"],
             f"next_questions[{i}].q 는 관련 질문 칩처럼 «?»로 끝나는 한 질문 {COPY_MAX['question']}자 이하(핵심어는 **굵게** · 방법은 how 로)")
    for w, t in texts_of(an):
        for bad, good, rx in VOCAB:
            if re.search(rx, t):
                errs.append(f"{w}: «{bad}» 대신 «{good}»(consulting-voice.md 어휘)")
    return errs


def check_skill(an, D):
    """이 스킬에만 있는 규칙 — 층 낱말 · 보류한 이름 · 순위에서 뺀 후보 · 방향어와 부호 · 검색을 판매나 사람 수로 쓰지 않기."""
    errs = []
    T = texts_of(an)
    subj = [(w, t) for w, t in T if w in ("lede", "headings.summary") or w.endswith((".head", ".title"))]
    for w, t in T:
        if re.search(r"세그먼트(?!\s*후보)", t):
            errs.append(f"{w}: «세그먼트»만 따로 쓰지 않는다 — 성·연령은 «고객층», 묶음은 «세그먼트 후보»")
        hit = [n for n in D["held_names"] if n and n in t]
        if hit:
            errs.append(f"{w}: 범위 미확인으로 보류한 이름 {hit} 을 한 장에 쓰지 않는다")
        if SALES.search(t):
            errs.append(f"{w}: 검색 행동을 판매 · 점유 · 사람 수로 쓰지 않는다 — «{SALES.search(t).group(0)}»")
        if not D["applied"] and (D["seg"].get("label") and D["seg"]["label"] in t or "고객층" in t):
            errs.append(f"{w}: 이 나라 자료에는 성·연령 비율이 없다 — 고객층에 관한 말을 쓰지 않는다")
        vals = [D["facts"][f]["value"] for f in AG.refs_in(t) if f in D["facts"] and re.search(r"^(?:E\d+|P)_(?:ABS|YOY)$", f)]
        if vals and all(v < 0 for v in vals) and UP_W.search(t) and not DOWN_W.search(t):
            errs.append(f"{w}: 인용한 증감이 모두 줄어든 값인데 늘었다고 쓴다 — 방향어와 부호를 맞춘다")
        if vals and all(v > 0 for v in vals) and re.search(r"줄어|줄고|감소|하락", t) and not UP_W.search(t):
            errs.append(f"{w}: 인용한 증감이 모두 늘어난 값인데 줄었다고 쓴다 — 방향어와 부호를 맞춘다")
    out_names = [x["name"] for x in D["ents"] if not x["ok"] or x["out"]]
    ok_names = [x["name"] for x in D["ents"] if x["ok"] and not x["out"]]
    for w, t in subj:
        rest, bad = t, []
        for n in sorted(ok_names + out_names, key=len, reverse=True):   # 긴 이름부터 지운다 — «쿠션»이 «글로우 쿠션» 안에서 따로 잡히지 않게
            if n and n in rest:
                rest = rest.replace(n, "□")
                bad += [n] if n in out_names else []
        if bad:
            errs.append(f"{w}: 최소 기준 미만이라 순위에서 뺀 후보나 분류 밖 묶음 {bad} 를 답 · 제목 · 할 일의 주어로 쓰지 않는다(사실 줄이나 위험에만)")
    for x in an.get("next_questions") or []:
        if not x.get("branches"):
            errs.append("next_questions: 질문마다 결과별 행동(branches)을 적는다")
    for i, x in enumerate(an.get("risks") or [], 1):
        if AG.plain(x) and not AG.POLITE.search(AG.plain(x)):
            errs.append(f"risks[{i}]: 본문 문장은 합쇼체(~습니다)로 끝낸다")
    return errs


def check_analysis(an, D):
    errs, strength = AG.check_common(an, facts=D["facts"], cands=D["cands"], targets=targets_of(D), upper=UPPER, lower=LOWER,
                                     kpi_ids=kpi_ids(D), total_quality_ok=len(D["cmp"]) >= MIN_POOL, jargon=JARGON_X)
    return errs + (check_skill(an, D) + check_voice(an, D) if an.get("lede") else []), strength


EXTRA_CRITERIA = [
    ("고객층", "고객층 값이 지금 성·연령 비율을 전년에도 씌운 추정임을 넘어, 고객층 자체가 늘었다 · 옮겨 왔다고 쓰지 않았는가"),
    ("층 낱말", "세그먼트 사전 묶음을 «세그먼트 후보»로, 성·연령을 «고객층»으로 썼는가 · 판정을 통과한 세그먼트처럼 쓰지 않았는가 · 분류 밖 묶음(브랜드 · 일반어)을 주어로 쓰지 않았는가"),
    ("작은 묶음", "검색어 한두 개로 된 묶음 · 전년 값이 작은 묶음 · 잠정 값의 증감률을 순위나 결론의 근거로 단정하지 않았는가"),
    ("배수 말", "이 스킬의 규칙: 고객층 비중 배수가 1배를 넘으면 «평균보다 크다», 1배 미만이면 «평균보다 작다»로 쓴다(사실 그대로 · 기준값과 무관). 가정한 기준 MIN_IDX 이상일 때만 «기준을 넘는다»라 쓰고 그때만 후보(K)가 된다. 1배를 넘고 기준 미만인 묶음을 «평균보다 크지만 기준 미만»으로 쓰는 것은 맞다. 이 규칙과 다르게 걸지 않는다"),
    ("근거 강도 표시", "이 스킬의 규칙: 메시지의 about 에 근거 강도 «낮음» 후보가 하나라도 들면 그 so_what 은 (가설)로 끝나야 한다(조립 검사가 강제한다). 모든 about 후보가 «중간» 이상이면 (해석)이다. 이 규칙과 다르게 걸지 않는다"),
]


def cmd_review_task(a):
    D = prepare(a)
    out = pathlib.Path(a.result).resolve().parent
    rows = [f"- {x['code']} {x['name']}: 검색어 {x['n']}개 · " + ("비교 가능" if x["cmp"] else "새로 나타남(전년 값 없음)" if x["new"] else "계산 불가" if x["cur"] is None
                                                             else "최소 기준 미만이라 순위 제외(답 · 제목 · 할 일의 주어로 쓰지 않는다)") + (" · 잠정" if x["prov"] else "") for x in D["ents"]]
    f = AG.write_review_task(out, a.analysis, title=f"{D['S']['category']} · {D['who']} 한 장의 해석",
                             crit=AG.criteria(UPPER, LOWER, EXTRA_CRITERIA), facts=D["facts"],
                             sections=[("층", [f"입력은 품목({D['item']})과 고객층 조건({D['who']})이고, 주인공은 그 아래 세그먼트 후보(세그먼트 사전 묶음 · 판정 전)다. 분류 밖 묶음은 합계에만 든다.",
                                               "합계 = 품목에서 전년과 비교 가능한 묶음(세그먼트 후보 + 분류 밖 묶음)의 합(P_ 사실). 숫자 칩으로 따로 나간다."]),
                                       ("세그먼트 후보의 상태", rows),
                                       (f"합계와 다르게 움직이는 세그먼트 후보(스크립트 계산) [가정: {threshold_note(D)}]", cand_lines(D) or ["- 없음"]),
                                       ("스크립트가 따로 붙이는 위험(해석과 겹치면 되풀이)", [f"- {r}" for r in D["risks"]]),
                                       ("스크립트가 따로 붙이는 다음 질문(한 장의 «다음» 칸에 나간다)",
                                        [f"- {x['q']} → " + " / ".join(f"{b['if']} {b['then']}" for b in x["branches"]) for x in D["questions"]])])
    print(f"검토 과제 → {f} · 쓰지 않은 검토자에게 넘긴다. 판정은 `build_report.py review … --verdict PASS|REVISE --by <검토자>` 로 기록")
    return 0


# ───────────────────────── 수집 기록(화면 말)
def call_arg(c, key):
    m = re.search(rf"{key}=([^·]+)", str(c.get("params") or ""))
    return m.group(1).strip() if m else ""


def screen_line(scr):
    """검색량으로 거른 단계 한 줄 — 원장의 행 수로 다시 센다(옵션 이름 · 필드 이름을 화면에 내지 않는다)."""
    if not scr:
        return ""
    rows = scr.get("rows") or []
    cnt = lambda s: sum(1 for r in rows if str(r.get("screen", "")).startswith(s))
    line = (f"월 검색량 기준(최근 3개월 평균 × {scr.get('window')} ≥ {int(scr.get('gate') or 0):,}건 [가정]) 적용 · 후보 {len(rows)}개 중 {len(scr.get('sent') or [])}개 상세 조회 · "
            f"기준 미달 {cnt('탈락')}개 · 응답 없음 {cnt('미반환')}개 [데이터 공백] · 같은 검색 병합 {cnt('같은')}개")
    if scr.get("capped"):
        line += f" · 상세 조회 상한 초과로 월별 값 미조회 {len(scr['capped'])}개"
    return line


def collect_lines(L):
    """수집 원장을 화면 말로 옮긴 줄들 — 조회마다 반환 상한에 닿았는지, 후보를 어떻게 줄였는지."""
    out = []
    for c in L.get("calls", []):
        if c.get("tool") == "trend_finder":
            head = f"급상승 이슈 조회 «{call_arg(c, 'keyword')}» {call_arg(c, 'period_days')}일"
            if c.get("truncated"):
                out.append(f"{head}: 맞는 이슈 {c.get('total')}건 중 {c.get('returned')}건만 받음(반환 상한) · 이슈 후보가 전부가 아님")
            elif not c.get("returned"):
                out.append(f"{head}: 그 기간에 맞는 이슈 없음 [실제 데이터]")
        elif c.get("tool") == "intent_finder" and c.get("truncated"):
            out.append(f"연관 검색어 조회 «{call_arg(c, 'keywords')}»: 받은 {c.get('returned')}개가 반환 상한과 같음 · 연관 검색어가 전부가 아님")
    col, sc = L.get("collect") or {}, L.get("scope") or {}
    if col:
        out.append(f"모은 후보 {col.get('merged')}개(표기만 다른 것은 하나로 [추정]) · 범위 밖으로 뺀 검색어 {col.get('excluded')}개 · 검색량 조회 대상 {col.get('candidates')}개")
    if sc:
        held, prom = sc.get("held") or [], sc.get("promoted") or []
        out.append(f"범위 점검 [가정]: 급상승 이슈에서만 온 후보 {int(sc.get('confirmed') or 0) + len(held) + len(prom)}개 중 범위 확인 {sc.get('confirmed')}개 · 범위 미확인 {len(held)}개(순위 보류)"
                   + (f" · 사람 확인으로 승격 {len(prom)}개: {', '.join(prom)}" if prom else ""))
    line = screen_line(L.get("screen"))
    if line:
        out.append(line)
    return out


# ───────────────────────── assemble
def cmd_assemble(a):
    D = prepare(a)
    an = load(a.analysis)
    errs, strength = check_analysis(an, D)
    if errs:
        print("✗ 해석(analysis.json)을 고친 뒤 다시 조립한다:\n" + "\n".join(f"  - {e}" for e in errs), file=sys.stderr)
        return 1
    out_dir = pathlib.Path(a.result).resolve().parent
    rv = AG.review_state(out_dir, a.analysis)
    passed = bool(rv and rv["verdict"] == "PASS")
    if a.require_review and not passed:
        print("✗ 쓰지 않은 검토자의 PASS 기록이 없다(해석을 고쳤으면 다시 검토받는다) — `review-task` → 검토 → `review`", file=sys.stderr)
        return 1
    S, L, facts, who, win, ref, applied = D["S"], D["L"], D["facts"], D["who"], D["win"], D["ref"], D["applied"]
    cmap = {k["id"]: k for k in D["cands"]}
    by_name = {x["name"]: x for x in D["ents"]}
    base_note = "고객층 검색량은 현재 성·연령 비율을 전년 동기에도 적용한 추정 · 세그먼트 사전 묶음" if applied else "전체 검색량 실측 · 세그먼트 사전 묶음"
    messages = []
    for i, m in enumerate(an["messages"], 1):
        ks = [cmap[x] for x in m["about"] if x in cmap]
        why = sorted({k["why_weak"] for k in ks if k["why_weak"]})
        note = [str(m["note"]).strip()] if str(m.get("note") or "").strip() else []
        messages.append({"type": "message", "id": f"M{i}", "head": m["head"], "points": m["points"], "so_what": m["so_what"],
                         "strength": strength[i], "note": " · ".join(note + (why or [base_note]))})
    tasks = []
    for i, x in enumerate(an["actions"], 1):
        e = by_name.get(x["target"])
        if e and e["cmp"]:
            base = f"{who} 검색 {D['prev_n']} {ref_(e['code'] + '_PREV')} · {D['cur_n']} {ref_(e['code'] + '_CUR')} · 판매는 사내 지표"
        elif e:
            base = f"{who} 검색 {D['cur_n']} {ref_(e['code'] + '_CUR')}(전년 값 없음) · 판매는 사내 지표"
        else:
            base = (f"합계 {D['prev_n']} {ref_('P_PREV')} · {D['cur_n']} {ref_('P_CUR')} · 판매는 사내 지표" if "P_CUR" in facts else "")
        tasks.append({"id": x["id"], "title": x["title"], "owner": f"{i}순위 · {x.get('owner') or OWNER}", "why": x["why"],
                      "keywords": [k.strip() for k in e["keywords"].split("/")][:4] if e else [],
                      "kpi": {"metric": x["metric"], "baseline": base, "rule": f"확대: {x['expand']} · 중단: {x['stop']}"}})
    first = an["actions"][0]

    def task_ids(names):
        ids = [x["id"] for x in an["actions"] if x["target"] in (names or [])]
        return " · ".join(ids) if ids else "해당 실행 과제"
    qs_b = [dict({k: v for k, v in q.items() if k != "_targets"},
                 branches=[{"if": b_["if"], "then": b_["then"].replace("<과제>", task_ids(q.get("_targets")))} for b_ in q["branches"]]) for q in D["questions"]]
    th = thesis_of(an)
    if not th and len(AG.plain(an["lede"])) <= COPY_MAX["thesis"]:   # 핵심 판단이 없으면 짧은 답 문장으로(길면 렌더러가 답의 첫 문장을 쓴다)
        th = {"text": an["lede"]}
    ex = {k: list(v) for k, v in (an.get("exec_summary") or {}).items() if v}
    if not ex.get("action"):                                     # 우선 실행 과제 — 과제 ID + 조치 · 우선순위와 담당 · 확대 기준
        ex["action"] = [f"{first['id']} {first['title']}", f"1순위 · 담당 {first.get('owner') or OWNER}(제안)", f"확대 기준: {first['expand']}"]
    msg_k = [k for m in an["messages"] for k in m["about"] if k in cmap]
    focus = an.get("focus") or ([cmap[msg_k[0]]["segment"]] if msg_k else [first["target"]] if first["target"] in by_name else [])
    slide = an.get("slide_title") or (th["text"] if th and len(AG.plain(th["text"])) <= COPY_MAX["slide_title"] else None)
    exhibits = [b for b in (D["scatter"], D["bar"]) if b]          # 고객층 비중 배수가 먼저 — 이 스킬이 답하는 질문
    summary = exhibits + messages + [
        {"type": "implication", "html": an["implication"]["html"], "unreviewed": an["implication"].get("unreviewed") or []},
        {"type": "tasks", "items": tasks},
        {"type": "risks", "items": D["risks"] + [x for x in an.get("risks") or [] if str(x).strip()]},
        {"type": "next", "steps": [" → ".join(f"{x['id']} {x['title']}" for x in an["actions"])],
         "questions": qs_b + list(an.get("next_questions") or [])}]
    # ── 범위
    C, held = D["C"], S.get("scope_held", [])
    tf_calls = [c for c in L.get("calls", []) if c.get("tool") == "trend_finder"]
    if_calls = [c for c in L.get("calls", []) if c.get("tool") == "intent_finder"]
    scr = L.get("screen") or {}
    n_trunc = sum(1 for c in L.get("calls", []) if c.get("truncated"))
    selection = (f"급상승 이슈 · 연관 검색어 · 분석 키워드에서 모은 검색어 중 월 검색량 기준 통과분 · 세그먼트 사전으로 분류 "
                 f"(급상승 이슈 조회 {len(tf_calls)}건 · 연관 검색어 조회 {len(if_calls)}건" + (f" · 반환 상한 도달 {n_trunc}건" if n_trunc else "") + ")")
    missing = []
    if S.get("no_demography"):
        missing.append("성·연령 값이 오지 않은 검색어 [데이터 공백]: " + ", ".join(S["no_demography"]))
    if S.get("not_returned"):
        missing.append("응답 없는 검색어: " + ", ".join(S["not_returned"]))
    missing.append(f"비교 기간 결측 월로 계산 불가 {sum(1 for r in D['K'] if r['gate_status'].startswith('계산 불가'))}개(0으로 대체하지 않음)")
    kc = lambda pre: sum(1 for r in D["K"] if r["gate_status"].startswith(pre))      # 이 품목 행만 다시 센다
    excluded = [f"최소 기준 미달 {kc('게이트 미달')}개 · 고객층 전년 값 미달 {kc('고객층 기저')}개 · 중복 검색어 {kc('같은 검색')}개 · 표기 변형 {kc('표기변형')}개"]
    if D["other_items"]:
        excluded.append("다른 품목(품목별 별도 리포트): " + " · ".join(f"{i} {n}개" for i, n in D["other_items"].items()))
    n_out = (L.get("collect") or {}).get("excluded")
    if L.get("exclude"):
        excluded.append(f"범위 밖 낱말 해당 검색어 {n_out}개" if n_out is not None else "범위 밖 낱말 해당 검색어")
    if held:
        excluded.append(f"범위 미확인으로 순위 보류 {len(held)}개")
    inc_all = [x for x in ((L.get("scope") or {}).get("include"), S.get("include")) if x]
    prom = D["prom"]
    if prom:
        excluded.append(f"사람 확인으로 범위 안 승격 {len(prom)}개: {', '.join(prom)}")
    scr_line = screen_line(scr)
    if scr_line:
        excluded.append(scr_line)
    lab_ref = "마지막 달 포함(잠정)" if S["include_last_month"] else "마지막 달 제외"
    import render_report as RR
    fv_ = lambda fid: RR.plain(ref_(fid), facts)               # 표 칸은 사실 자리를 바꾸지 않는다 — 화면 표기로 미리 옮긴다
    boundary = ((f"{win['prev']} 대비 {win['cur']}의 월 검색량과 현재 시점 성·연령 비율을 조회했습니다. 고객층 검색량은 전체 검색량에 현재 비율을 적용해 계산했습니다. "
                  f"비중 배수의 분모는 같은 품목 검색어의 평균 비중입니다. 고객층별 월 추이 · {ref} 이후 · 구매는 이 자료로 알 수 없습니다." if applied else
                 f"{win['prev']} 대비 {win['cur']}의 전체 월 검색량만 조회했습니다. 증감률의 분모는 전년 동기 검색량입니다. "
                 f"이 나라 자료에는 성·연령 비율이 없어 고객층 순위는 내지 않았습니다. {ref} 이후와 구매는 이 자료로 알 수 없습니다.") + AG.draft_note(rv))
    kp_lab = {"P_CUR": f"{D['item']} {who} {D['cur_n']} 검색량", "P_ABS": "전년 동기 대비 증감", "P_YOY": "전년 동기 대비 증감률"}
    g = D["g"]
    report = {
        "meta": {"title": f"{D['item']} · {who} 비중이 큰 세그먼트 후보와 검색 증감",
                 "subtitle": (f"{a.subtitle_note} · " if a.subtitle_note else "") + f"데이터 기준월 {ref} · 조회일 {a.queried_at} · {lab_ref}",
                 "skill": "spot-segment-risers", "version": skill_version(), "layout": "consulting",
                 "unit": "품목", "exhibit_level": "세그먼트 후보", "review": rv["verdict"] if rv else "none",
                 **({"slide_title": slide} if slide else {}), **({"focus": [str(x) for x in (focus if isinstance(focus, list) else [focus])]} if focus else {})},
        **({"thesis": th} if th else {}),
        "exec_summary": ex,
        "kpis": [{"fact": f, "label": kp_lab[f]} for f in kpi_ids(D)],
        "support": an["support"],
        "boundary": boundary,
        "lede_html": f"{an['lede']}<br><b>먼저 할 일</b> {first['id']} · {first['title']}",
        "scope": {"collected_at": a.queried_at, "latest_month": ref, "gl": D["gl"], "selection": selection,
                  "missing": " · ".join(missing), "excluded": " · ".join(x for x in excluded if x),
                  "windows": {"기준": win["prev"], "비교": win["cur"], "처리": lab_ref}},
        "facts": facts,
        "sections": [
            {"kind": "summary", "title": an["headings"]["summary"], "blocks": summary},
            {"kind": "trend", "title": "검색어별 급등 · 순위에서 뺀 급등 · 새로 나타난 검색어 표", "fold": True, "blocks": D["trend_blocks"]},
            {"kind": "structure", "title": "세그먼트 후보별 규모와 증감 표 · 합계와 다르게 움직이는 후보 목록", "fold": True, "blocks": D["struct_blocks"]},
            {"kind": "appendix", "title": "기준값 · 계산 정의 · 검토 기록 · 전체 판정", "blocks": [
                {"type": "table", "caption": "분석 기준",
                 "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                 "rows": [{"k": "분석 범위", "v": f"{D['item']} · {who} · {win['prev']} 대비 {win['cur']} · {lab_ref}"},
                          {"k": "분류 기준", "v": "사람이 정한 세그먼트 사전의 한정어로 묶은 세그먼트 후보(판정 전) [추정]"},
                          {"k": "제외 대상", "v": "사전 한정어에 걸리지 않은 브랜드 · 일반어(분류 밖 묶음 · 합계에만 포함) · 범위 미확인 검색어"},
                          {"k": "최소 기준 (가정)", "v": f"전체 검색량 {fv_('GATE')} · 고객층 검색량 {fv_('SGATE')} · 급등 최소 전년비 {fv_('MIN_GROWTH')} · 비중 배수 {fv_('MIN_IDX')}"},
                          {"k": "판정 기준 (가정) · 빠른 증가", "v": f"증감률이 합계보다 {fv_('TH_FAST')} 이상 높음"},
                          {"k": "판정 기준 (가정) · 반대 방향", "v": f"합계와 방향이 반대 · 증감률 크기 {fv_('TH_OPP')} 이상"},
                          {"k": "판정 기준 (가정) · 비중 변화", "v": f"품목 내 비중 {fv_('TH_SHARE')} 이상 변화"},
                          {"k": "판정 기준 (가정) · 고객층 비중", "v": f"고객층 비중 배수 {fv_('MIN_IDX')} 이상"},
                          {"k": "판정 기준 (가정) · 신규 등장", "v": "전년 값 없이 최근 기간에 나타난 후보"},
                          {"k": "근거 강도", "v": f"검색어 {fv_('TH_KW')} 미만 묶음의 증감률 · 잠정 값 · 신규 후보는 낮음"},
                          {"k": "계산식", "v": "고객층 비중 = 성별 비율 × 연령 비율(독립 가정) · 고객층 검색량 = 전체 월 검색량 합 × 현재 비중 [추정]"},
                          {"k": "비중 배수", "v": "검색어의 고객층 비중 ÷ 같은 품목 검색어의 검색량 가중 평균 비중"},
                          {"k": "증감률", "v": "마지막 달을 뺀 최근 기간 ÷ 전년 동기 − 1"},
                          {"k": "작성 분담", "v": "후보 · 사실 · 그림 · 표는 스크립트 · 답 · 메시지 · 실행 과제 문장은 분석가 해석"}]
                 + ([{"k": "품목 평균 비중", "v": f"{fv_('BASE')} [추정]"}] if "BASE" in facts else [])},
                AG.review_table(rv),
                {"type": "details", "summary": "수집 기록 · 수집과 계산 메모", "blocks": [{
                    "type": "table", "caption": "수집 기록 · 수집과 계산 메모",
                    "columns": [{"key": "k", "label": "출처"}, {"key": "n", "label": "내용"}],
                    "rows": [{"k": "수집", "n": n} for n in collect_lines(L)] + [{"k": "계산", "n": screen(n)} for n in S.get("notes", [])],
                    "meta": dict(D["meta_common"], method="데이터 조회 기록과 계산 메모를 정리", unit="문장")}]},
                {"type": "details", "summary": "검색어 전체 판정", "blocks": [{
                    "type": "table", "caption": "검색어별 판정 상태",
                    "columns": [{"key": "q", "label": "검색어"}, {"key": "e", "label": "세그먼트 후보"}, {"key": "s", "label": "판정"}, {"key": "d", "label": "성·연령"},
                                {"key": "v", "label": "최근 창"}, {"key": "b", "label": "전년 동기"}, {"key": "t", "label": "포함된 목록"}, {"key": "sc", "label": "범위"}],
                    "rows": [{"q": r["keyword"], "e": r["group"], "s": screen(r["gate_status"]), "d": screen(r["demography_status"]), "v": num(r["volume_window"]),
                              "b": num(r["volume_prev_year_window"]), "t": screen(r["tabs"]), "sc": screen(r.get("scope", ""))} for r in D["K"]],
                    "meta": dict(D["meta_common"], method="계산 스크립트의 판정 상태를 화면 말로 옮김", unit="건(창 합계 · 전체)")}]}]},
        ],
        "provenance": {"calls": D["calls"], "currency": "크레딧"},
    }
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report.json — 사실 {len(facts)}개 · 메시지 {len(messages)}개 · 할 일 {len(tasks)}개 · 호출 {len(D['calls'])}건 · "
          f"독립 검토 {'통과' if passed else '기록 없음(초안 표시)' if not rv else rv['verdict']} → {a.out}")
    print(f"다음: python3 scripts/render_report.py {a.out} -o report.html")
    return 0


def main():
    utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, analysis=False):
        p.add_argument("result", help="out/segment_summary_{category}.json (segment_risers.py 출력)")
        p.add_argument("--keywords", help="기본: 결과 파일 옆 segment_keywords_*.csv")
        p.add_argument("--groups", help="기본: 결과 파일 옆 segment_groups_*.csv")
        p.add_argument("--item", help="한 장에 실을 품목(결과에 품목이 둘 이상이면 필수)")
        p.add_argument("--ledger", required=True)
        p.add_argument("--queried-at", required=True)
        if analysis:
            p.add_argument("--analysis", required=True)
        return p
    common(sub.add_parser("brief", help="해석 입력 · 사실 · 후보 · 작성 틀"))
    AG.add_review_args(sub, common)
    p = common(sub.add_parser("assemble", help="해석 검사 + report.json"), True)
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--subtitle-note", default="", help="부제 앞에 붙일 표시(예: «실측 예시») — 합성 기대 파일은 «합성 픽스처 예시(assets/fixtures) · 실제 시장 값 아님»")
    p.add_argument("--require-review", action="store_true", help="쓰지 않은 검토자의 PASS 기록이 없으면 조립하지 않는다")
    a = ap.parse_args()
    return {"brief": cmd_brief, "review-task": cmd_review_task, "review": AG.cmd_review, "review-cycle": AG.cmd_review_cycle, "assemble": cmd_assemble}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
