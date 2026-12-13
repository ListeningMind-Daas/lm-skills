#!/usr/bin/env python3
"""저장 계산 결과(leak_result_{category}.json) + 해석(analysis.json) → report.json — 컨설팅 한 장 (이 스킬 고유 · 0크레딧).

    python3 scripts/build_leak_report.py brief       out/leak_result_running-shoes-kr.json
    python3 scripts/build_leak_report.py review-task out/leak_result_running-shoes-kr.json --analysis analysis.json
    python3 scripts/build_leak_report.py review      out/leak_result_running-shoes-kr.json --analysis analysis.json --verdict PASS --by "검토자"
    python3 scripts/build_leak_report.py assemble    out/leak_result_running-shoes-kr.json --analysis analysis.json -o report.json
    python3 scripts/render_report.py report.json -o report.html

누가 무엇을 하나 (분석 계층 규칙 — 한 단계 아래가 주인공이다):
- 이 스크립트: 숫자(사실 목록) · 그림 · 표 · **검색 여정 전체와 다르게 움직이는 «다음 검색 자리» 후보**까지 만든다. 문장을 지어내지 않는다.
- 해석 단계(에이전트): `brief` 가 낸 입력만 읽고 `analysis.json` 에 답 · 메시지 · 의미 · 할 일을 쓴다. 숫자는 사실 ID 로만.
- 쓰지 않은 검토자: `review-task` 가 낸 과제로 PASS · REVISE 를 판정하고 `review` 로 기록한다(해석 파일 지문에 묶인다).
- `assemble`: 공통 검사(analysis_gate.check_common) + 이 스킬 고유 검사를 통과해야 report.json 을 낸다. 검토 PASS 가 없으면 «검토 전 초안»이 찍힌다.

입력은 검색 여정(분석 키워드 뒤 경로 전체)이고 주인공은 그 아래 «다음 검색 자리»다 — 여정 전체의 첫 브랜드 몫은 숫자 칩(맥락)으로만 둔다.
호출 기록(provenance.calls)은 결과 파일에 실린 호출 원장(calls.jsonl)에서 만든다. 후보 기준은 [가정]이다.
"""
import argparse, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from leak_lib import utf8_console  # noqa: E402
import analysis_gate as G          # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
LBL_REAL, LBL_EST, LBL_ASM, LBL_GAP = "[실제 데이터]", "[추정]", "[가정]", "[데이터 공백]"
UPPER, LOWER, DIRECT = "검색 여정 전체", "다음 검색 자리", "분석 키워드 바로 다음"
# 여정 전체와 다르게 움직인다고 보는 기준 [가정] — 후보일 뿐이고, 메시지로 쓸지는 해석 단계가 정한다
LEAK_PP, HOLD_PP, NOBRAND_PP, NOBRAND_MIN, DIRECT_SHARE = 15.0, 15.0, 15.0, 2, 0.3
SMALL = G.SMALL_BASE                    # 경유 경로가 이보다 작은 자리는 비율로 쓰지 않는다 · 근거 강도 낮음
TOTAL_OK = 30                           # 진행 경로가 이보다 작으면 여정 전체 메시지도 근거 강도 낮음 [가정]
MAX_POINTS = 15
OWNER = "검색 콘텐츠 담당 · 브랜드 마케터"
KIND_LABEL = {"leak": "경쟁 브랜드 선점 비율이 여정 전체보다 큼", "hold": "자사 선점 비율이 여정 전체보다 큼",
              "after_mine": "자사 검색 뒤 경쟁 브랜드로 이탈", "no_brand": "브랜드 미도달 비율이 여정 전체보다 큼",
              "direct": "분석 키워드 직후 경쟁 브랜드로 이탈"}
GROUP_KO = {"leaking": "경쟁 우세", "contested": "경합", "winning": "자사 우세", "uncaptured": "브랜드 미도달 위주",
            "brand_reached": "브랜드 도달(자사 미지정)", "my_node": "자사 검색", "low_evidence": "근거 부족"}
CLASS_KO = {"seed": "분석 키워드", "my_brand": "자사", "competitor": "경쟁 브랜드", "brand_vs": "브랜드 비교",
            "generic": "일반", "comparison": "순위 · 비교", "community": "커뮤니티", "channel": "판매 채널", "unmatched": "사전 밖"}
EDGE_KO = {"leak": "브랜드 아닌 검색 → 경쟁", "switch": "자사 → 경쟁"}
GROUP_COLOR = {"my": "1 자사", "comp": "2 경쟁", "vs": "3 비교"}     # 렌더러는 group 이름 순으로 색을 준다 — 자사 · 경쟁 · 비교 순 고정
MARK_GROUP = "4 할 일"                                                # 할 일 번호 배지는 브랜드 색과 겹치지 않는 넷째 색 하나로
OUTCOME_KO = {"my": "자사", "comp": "경쟁", "vs": "비교"}             # 색 있는 상자에 같은 말을 글자로 적는다(색 = 글자)
STEP_KO = {"시드 확인": "분석 키워드 확인", "노드 볼륨": "검색어 검색량", "노드 검색량": "검색어 검색량", "파일럿": "작은 조회 한도로 비용 가늠"}


def params_ko(c, gl):
    """호출 기록의 조건 칸 — 요청 항목 이름 대신 업무 말로 적는다."""
    if c.get("tool") == "path_finder":
        return f"분석 키워드 {c.get('seed') or '미기재'} · 국가 {gl} · 조회 한도 {c.get('limit') if c.get('limit') is not None else '미기재'} · 경로 시점 {TP_KO.get(c.get('time_point'), c.get('time_point') or '미기재')}"
    if c.get("tool") == "keyword_info":
        return f"검색어 {c.get('requested') if c.get('requested') is not None else '미기재'}개 · 국가 {gl} · 검색량 지표"
    return c.get("params") or ""


def step_ko(c):
    """호출 기록의 단계 이름 — 화면에는 업무 말로(시드 → 분석 키워드 · 노드 → 검색어)."""
    st = c.get("step") or c.get("role") or ""
    return STEP_KO.get(st) or PURPOSE_KO.get(st) or str(st).replace("시드", "분석 키워드").replace("노드", "검색어").replace("볼륨", "검색량")
PURPOSE_KO = {"seed_volume": "분석 키워드가 실제 검색인지 확인", "pilot": "작은 조회 한도로 비용 가늠",
              "main": "분석 키워드 뒤 검색 경로 조회", "node_volume": "자주 지나는 검색어의 검색량"}
TP_KO = {"curr": "최근 월 기준", "3m": "3개월 전", "6m": "6개월 전", "9m": "9개월 전", "12m": "12개월 전"}


def tps_ko(R):
    """경로 시점 값을 화면 말로(curr → 최근 월 기준)."""
    return ", ".join(TP_KO.get(t, str(t)) for t in R["time_points"])


STAGES = ["분석 키워드", "바로 다음 검색", "두 번째 검색", "세 번째 이후"]
# 이 스킬 고유 글 규칙
JARGON = ("노드", "줄기", "엣지", "누수", "canonical", "no_brand", "brand_vs", "off_seed", "switch", "세션 인접")
RHETORIC = ("빼앗", "뺏", "새는 ", "새고 ", "새어 ", "놓치", "잠식")
SALES_WORDS = re.compile(r"점유율|이탈률|전환율|구매율|구매자|고객 수|\d+\s*명|\}\}\s*명")
ABSENT_WORDS = re.compile(r"닿지 않|넘어가지 않|가지 않습니다|모두 봤|전부 봤|다 봤")
BROAD_WORDS = ("대부분", "대다수", "흔히", "대체로", "항상", "과반")


def pct(v):
    """백분율 · 소수 첫째 자리까지 사사오입(0.1 단위 반올림 · 짝수 맞춤 아님)."""
    from decimal import Decimal, ROUND_HALF_UP
    return None if v is None else float(Decimal(repr(v * 100)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def ref_(fid):
    return "{{" + fid + "}}"


def load(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def skill_version():
    md = ROOT / "SKILL.md"
    m = re.search(r'^\s*version:\s*"?([\w.]+)"?', md.read_text(encoding="utf-8"), re.M) if md.is_file() else None
    return m.group(1) if m else "미기재"


_DIGIT_FINAL = {"0": 21, "1": 8, "3": 16, "6": 1, "7": 8, "8": 8}     # 숫자를 읽을 때의 받침(영 · 일 · 삼 · 육 · 칠 · 팔)


def cond(t):
    """조건 문장 끝을 «… 경우»로 — 이미 «경우»로 끝나면 그대로."""
    t = str(t).strip().rstrip(".")
    return t if t.endswith("경우") else f"{t}일 경우"


def COUNT_WHY(P):
    """지점별 그림 · 표를 개수로 쓰는 이유 — 작은 지점이 실제로 있을 때만 그렇게 말한다."""
    small = sum(1 for p in P if p["n"] < SMALL)
    return (f"경유 경로가 {SMALL}개 미만인 지점이 {small}개 있어 모든 지점을 비율 대신 같은 기준의 개수로 적었습니다." if small
            else "지점끼리 같은 기준으로 견주도록 비율 대신 개수로 적었습니다.")


def flow_label(t):
    """저장된 결과의 옛 맵 라벨(«그 밖 검색»)을 화면 말로."""
    return "기타 검색" if t == "그 밖 검색" else t


def jo(word, with_final, without_final):
    """이름 뒤 조사 — 마지막 글자(한글 · 숫자)에 받침이 있으면 앞의 것, 없으면 뒤의 것. 조사만 돌려준다."""
    for c in reversed(str(word)):
        if "가" <= c <= "힣":
            return with_final if (ord(c) - 0xAC00) % 28 else without_final
        if c.isdigit():
            return with_final if c in _DIGIT_FINAL else without_final
    return without_final


def has_digit(text):
    return bool(re.search(r"\d", str(text)))


def flow_chart(R, marks_for):
    """journey_leaks.py 의 flow(처음 검색된 브랜드까지 접은 나무) → 공통 렌더러 chart: flow.

    색은 «처음 닿은 브랜드» 한 가지 뜻으로만 쓴다(자사 · 경쟁 · 비교) — 같은 말을 상자 안 글자로도 적는다.
    할 일 번호 배지는 브랜드 색과 다른 색 하나로만 그린다(브랜드 색을 배지에 다시 쓰지 않는다 — 색의 뜻이 둘이 되지 않게).
    """
    root = R["flow"]["root"]
    nodes = []
    depth_max = [0]

    def add(n, parent, depth):
        i = f"n{len(nodes)}"
        nd = {"id": i, "stage": depth, "label": flow_label(n["label"]), "value": n.get("volume_lo"), "count": n["count"]}
        if parent:
            nd["parent"] = parent
        notes = []
        if n.get("outcome") in GROUP_COLOR:
            nd["group"] = GROUP_COLOR[n["outcome"]]
            notes.append(OUTCOME_KO[n["outcome"]])
        elif n.get("outcome") == "none":
            notes.append("브랜드 미도달")
        elif parent and n.get("node_class") == "seed":
            notes.append("분석 키워드")
        elif n.get("node_class") == "unmatched":
            notes.append("사전 밖")
        elif n.get("node_class") == "other":
            notes.append("묶음")
        if n.get("skipped"):
            notes.append("중간 생략")
        if notes:
            nd["note"] = " · ".join(notes)
        nodes.append(nd)
        depth_max[0] = max(depth_max[0], depth)
        n["_id"] = i
        for c in n.get("children") or []:
            add(c, i, depth + 1)
    add(root, None, 0)

    def walk(n):
        yield n
        for c in n.get("children") or []:
            yield from walk(c)
    marks = []
    for key, text in marks_for:
        at = max((x for x in walk(root) if x.get("key") == key and x is not root), key=lambda x: x["count"], default=None)
        if at:
            marks.append({"node": at["_id"], "text": text, "group": MARK_GROUP})
    for x in walk(root):
        x.pop("_id", None)
    tps = tps_ko(R)
    return {"type": "chart", "chart": "flow",
            "meta": {"title": "분석 키워드 뒤 검색 순서와 선점 브랜드",
                     "takeaway": "선 굵기는 경로 수이고 색 있는 상자는 선점 브랜드 검색입니다. 색의 뜻(자사 · 경쟁 · 비교)은 상자 안 글자로도 적었고, 색 없는 상자는 브랜드가 아닌 검색이며 둥근 번호 배지는 실행 과제 번호입니다.",
                     "period": f"경로 시점 {tps}(월 단위 스냅샷) · 조회일 {R['queried_at'] or '미기재'} · 검색량 최근 3개월 평균",
                     "unit": "선 굵기 = 경로 수(개) · 상자 = 월 검색량(건 · 표기 묶음 하한) · «검색량 없음» = 검색량 미조회 또는 미반환(0건 아님)",
                     "method": "분석 키워드 뒤 경로를 선점 브랜드에서 끊어 앞부분이 같은 경로끼리 합산 · 브랜드에 도달하지 않은 경로는 «브랜드 미도달» · "
                               f"세 걸음이 넘는 경로는 가운데 접기(중간 생략) · 단계마다 상위 {R['flow'].get('keep', 4)}개(나머지 «기타 검색»)",
                     "source": "경로 조회 · 검색량 조회 원본 응답",
                     "limits": "조회 표본 기준 · 같은 세션 안 이웃 검색의 집계(한 사람의 여정 · 구매 아님) · 색 = 선점 브랜드(자사 · 경쟁 · 비교) · 색 없음 = 브랜드 아닌 검색 · 둥근 배지 = 실행 과제 번호(브랜드 색과 다른 색)"},
            "data": {"stages": STAGES[: depth_max[0] + 1], "value_label": "월", "value_unit": "건", "count_label": "경로",
                     "nodes": nodes, "marks": marks}}


def flow_lines(R):
    """검색 순서 맵을 글로 편 것 — 검토자가 «어느 검색을 지나 어디로 갔나»를 대조한다."""
    out = []

    def walk(n, trail):
        for c in n.get("children") or []:
            t = trail + [flow_label(c["label"])]
            if c.get("children"):
                walk(c, t)
            else:
                out.append(f"- {' → '.join(t)} · 경로 {c['count']}")
    walk(R["flow"]["root"], [])
    return out or ["- 없음"]


def prepare(R):
    """결과 파일에서 사실 · 지점 · 후보 · 그림 · 표를 만든다. brief 와 assemble 이 같은 함수를 쓰므로 사실 ID 가 같다."""
    if "flow" not in R:
        sys.exit("결과 JSON 에 flow(검색 순서 맵 재료)가 없다 — 이 판의 journey_leaks.py 로 다시 집계한다(0크레딧)")
    tot = R["totals"]
    used_ids = R.get("analysis_call_ids") or [c["id"] for c in R["calls"] if c.get("tool") == "path_finder"]
    src = "·".join(used_ids) or "C1"
    hold, my = bool(R.get("verdict_hold")), R.get("my_brand")
    facts = {}

    def F(fid, value, unit, label, calc, source=None, small_base=None):
        if value is None:
            return None
        facts[fid] = {"value": value, "unit": unit, "label": label, "source": source or src, "calc": calc,
                      **({"small_base": small_base} if small_base is not None else {})}
        return fid

    def of(n, m):
        return f"{n}개 중 {m}개"

    allrows = [s for s in R["share"] if s["seed"] == "전체"]
    comp_rows = [s for s in allrows if s["outcome"] == "competitor"]
    comp_paths = sum(s["paths"] for s in comp_rows)
    my_row = next((s for s in allrows if s["outcome"] == "my_brand"), None)
    my_paths = my_row["paths"] if my_row else 0
    nb = next(s for s in allrows if s["outcome"] == "no_brand")
    vs_paths = sum(s["paths"] for s in allrows if s["outcome"] == "brand_vs")
    base, branded = nb["base_paths"], nb["branded_paths"]
    c_share = comp_paths / base if base else 0
    m_share = my_paths / base if base else 0
    n_share = nb["paths"] / base if base else 0

    # ── 여정 전체(맥락 — 숫자 칩으로 나간다)
    F("T_BASE", base, "개", LBL_REAL, "분석 경로 · 분석 키워드 뒤에 한 걸음 이상 이어진 경로(분석 키워드가 없거나 끝인 경로 제외)")
    F("T_USED", tot["used_paths"], "개", LBL_REAL, "분석에 쓴 호출의 조회 표본 가운데 표기만 다른 같은 검색을 하나로 접은 뒤 검색이 둘 이상인 경로")
    F("T_COMP", comp_paths, "개", LBL_EST, "분석 키워드 다음 선점 브랜드가 경쟁 브랜드인 경로(규칙 분류)")
    F("T_COMP_PCT", pct(c_share) if base else None, "%", LBL_EST, "경쟁 선점 ÷ 분석 경로(브랜드 미도달 경로 포함 분모) × 100", small_base=base)
    F("T_COMP_BR", pct(comp_paths / branded) if branded else None, "%", LBL_EST, "경쟁 선점 ÷ 브랜드 도달 경로(분석 경로 − 브랜드 미도달 경로 · 브랜드 비교 검색 경로 포함) × 100", small_base=branded)
    if my_row:
        F("T_MY", my_paths, "개", LBL_EST, "분석 키워드 다음 선점 브랜드가 자사인 경로")
        F("T_MY_PCT", pct(my_row["share_all_paths"]), "%", LBL_EST, "자사 선점 ÷ 분석 경로 × 100", small_base=base)
        F("T_MY_BR", pct(my_row["share_branded_paths"]), "%", LBL_EST, "자사 선점 ÷ 브랜드 도달 경로(분석 경로 − 브랜드 미도달 경로 · 브랜드 비교 검색 경로 포함) × 100", small_base=branded)
    F("T_NB", nb["paths"], "개", LBL_EST, "조회 표본 안에서 어떤 등록 브랜드에도 도달하지 않은 분석 경로")
    F("T_NB_PCT", pct(nb["share_all_paths"]), "%", LBL_EST, "브랜드 미도달 경로 ÷ 분석 경로 × 100", small_base=base)
    F("T_VS", vs_paths, "개", LBL_EST, "분석 키워드 다음 선점 브랜드 검색이 두 브랜드 이상을 함께 쓴 비교 검색인 경로 · 경쟁 · 자사 어느 쪽에도 넣지 않음")
    brands = []
    for j, s in enumerate(sorted(comp_rows, key=lambda s: -s["paths"]), 1):
        F(f"B{j}_N", s["paths"], "개", LBL_EST, f"선점 브랜드가 {s['brand']}인 경로")
        brands.append({"code": f"B{j}", "name": s["brand"], "paths": s["paths"]})
    F("T_TRUNC", tot["truncated_calls"], "건", LBL_REAL, "분석에 쓴 호출(분석 키워드마다 조회 한도가 가장 큰 호출 하나) 가운데 돌아온 경로 수가 조회 한도 이상인 호출(조회 한도 도달)")
    F("T_OFF", tot["off_seed"], "개", LBL_GAP, "분석 키워드가 없는 경로 · 분모 제외")
    F("T_TERM", tot["seed_terminal"], "개", LBL_GAP, "분석 키워드가 경로 끝 · 뒤 검색 없음 · 분모 제외")
    F("T_LOOP", tot["variant_loops"], "건", LBL_REAL, "표기만 다른 같은 검색이 붙은 연결 · 연결 집계에서 제외")
    F("T_UNM", pct(tot["unmatched_share_of_appearances"]), "%", LBL_EST, "분석 경로마다 분석 키워드 뒤에 나온 검색을 한 번씩 센 등장 수 가운데 사전에 걸리지 않은 검색의 비중 × 100")
    F("T_CAND", len(R["candidates"]), "개", LBL_EST, "일반 · 순위 비교 · 커뮤니티 · 사전 밖 검색의 낱말 가운데 두 검색 이상에 나오고 한 번 이상 맨 앞에 온 낱말 수(두 글자 이상 · 숫자와 분석 키워드 · 카테고리어 · 단계어 · 등록 별칭에 걸리는 낱말 제외 · 많이 나온 순 30개까지)")
    am = R.get("alias_misses") or []
    if am:
        F("T_ALIAS", len(am), "개", LBL_EST, "조회 표본의 검색 가운데 선언 브랜드 별칭이 글자로 들어 있는데 그 브랜드로 분류되지 않은 경우의 수(검색과 브랜드 한 쌍마다 하나 · 별칭 누락 의심)")
    F("T_COST", R["cost_total"], "크레딧", LBL_REAL, "호출 기록의 호출별 비용 합(분석에 쓰지 않은 호출과 검색량 호출 포함 · 응답에 비용이 없으면 경로 호출은 단가 식, 검색량 호출은 요청 키워드 수 · 저장 응답을 다시 쓴 호출은 0)", "·".join(c["id"] for c in R["calls"]))
    F("T_MINP", R["min_paths"], "개", LBL_ASM, "다음 검색 지점을 판정하는 최소 경로 수", "분류 사전 · 실행 설정")
    F("TH_G1", 10.0, "%", LBL_ASM, "«브랜드 미도달 위주» 임계 · (자사 선점 + 경쟁 선점) ÷ 그 검색을 경유한 경로가 이 값 미만", "스킬 기본 판정 기준")
    F("TH_G2", 70.0, "%", LBL_ASM, "우세 임계 · 자사 선점 또는 경쟁 선점 ÷ (자사 선점 + 경쟁 선점)가 이 값 이상(브랜드 비교 검색 경로 제외)", "스킬 기본 판정 기준")
    F("TH_LEAK", LEAK_PP, "%p", LBL_ASM, "후보 기준 · 지점 뒤 경쟁 선점 경로가 1개 이상이고 그 비율이 여정 전체보다 이만큼 이상 크면 «경쟁 브랜드 선점»", "스킬 기본 판정 기준")
    F("TH_HOLD", HOLD_PP, "%p", LBL_ASM, "후보 기준 · 지점 뒤 자사 선점 경로가 1개 이상이고 그 비율이 여정 전체보다 이만큼 이상 크면 «자사 선점»", "스킬 기본 판정 기준")
    F("TH_NB", NOBRAND_PP, "%p", LBL_ASM, "후보 기준 · 지점 뒤 브랜드 미도달 비율이 여정 전체보다 이만큼 이상 크면 «브랜드 미도달»", "스킬 기본 판정 기준")
    F("TH_NBMIN", NOBRAND_MIN, "개", LBL_ASM, "후보 기준 · «브랜드 미도달» 후보의 최소 경로 수", "스킬 기본 판정 기준")
    F("TH_DIRECT", round(DIRECT_SHARE * 100, 1), "%", LBL_ASM, "후보 기준 · 경쟁 브랜드로 바로 이탈한 연결 가운데 분석 키워드 바로 다음 비율이 이 값 이상이면 후보", "스킬 기본 판정 기준")
    F("TH_SMALL", SMALL, "개", LBL_ASM, "경유 경로가 이보다 작은 지점은 비율로 쓰지 않고 근거 강도를 낮음으로 둠", "스킬 공통 판정 기준")

    # ── 연결(이웃한 두 검색)
    leak_edges = [e for e in R["edges"] if e["edge_type"] in ("leak", "switch")]
    switch = [e for e in R["edges"] if e["edge_type"] == "switch"]
    l_all = sum(e["path_count"] for e in R["edges"] if e["edge_type"] == "leak")
    d_comp = sum(e["path_count"] for e in R["edges"] if e["edge_type"] == "leak" and e["from_class"] == "seed")
    d_my = sum(e["path_count"] for e in R["edges"] if e["edge_type"] == "capture" and e["from_class"] == "seed")
    F("L_ALL", l_all, "개", LBL_REAL, "브랜드가 아닌 검색(분석 키워드 포함) 바로 다음이 경쟁 브랜드 검색인 연결(경로 수 합 · 모든 연결 가운데 경로 수 상위 40개 안에서 더함)")
    F("D_COMP", d_comp, "개", LBL_REAL, "분석 키워드 바로 다음이 경쟁 브랜드 검색인 연결(경로 수 합 · 모든 연결 가운데 경로 수 상위 40개 안에서 더함)")
    F("D_COMP_OF", of(l_all, d_comp) if l_all else None, "", LBL_REAL, "경쟁 브랜드로 바로 이탈한 연결 가운데 분석 키워드 바로 다음인 것(모든 연결 가운데 경로 수 상위 40개 안)")
    if my:
        F("D_MY", d_my, "개", LBL_REAL, "분석 키워드 바로 다음이 자사 검색인 연결(경로 수 합 · 모든 연결 가운데 경로 수 상위 40개 안에서 더함)")
        F("SW_N", sum(e["path_count"] for e in switch), "개", LBL_REAL, "자사 검색 바로 다음이 경쟁 브랜드 검색인 연결(경로 수 합 · 모든 연결 가운데 경로 수 상위 40개 안에서 더함)")

    # ── 다음 검색 지점(주인공)
    P = []
    for i, h in enumerate(sorted(R["hubs"], key=lambda h: -h["paths_through"])[:MAX_POINTS], 1):
        k, n, name = f"P{i}", h["paths_through"], h["example"]
        mine = h["node_class"] == "my_brand"
        after = "자사 검색 " if mine else ""
        if has_digit(name):
            F(f"{k}_NAME", name, "", LBL_REAL, "경로 응답의 검색어 표기 그대로(같은 검색의 표기 가운데 가장 많이 나온 것)")
        F(f"{k}_N", n, "개", LBL_REAL, f"«{name}» 검색이 분석 키워드 뒤에 나온 분석 경로(경로마다 한 번)")
        F(f"{k}_COMP", h["competitor_paths"], "개", LBL_EST, f"«{name}» {after}다음 선점 브랜드가 경쟁인 경로")
        F(f"{k}_COMP_OF", of(n, h["competitor_paths"]), "", LBL_EST, f"«{name}»{jo(name, '을', '를')} 경유한 경로 가운데 다음 선점 브랜드가 경쟁인 경로")
        F(f"{k}_COMP_PCT", pct(h["competitor_share_all"]), "%", LBL_EST, f"«{name}» 다음 경쟁 선점 ÷ 경유 경로(브랜드 미도달 경로 포함) × 100", small_base=n)
        if my and not mine:
            F(f"{k}_MY", h["my_paths"], "개", LBL_EST, f"«{name}» 다음 선점 브랜드가 자사인 경로")
            F(f"{k}_MY_OF", of(n, h["my_paths"]), "", LBL_EST, f"«{name}»{jo(name, '을', '를')} 경유한 경로 가운데 다음 선점 브랜드가 자사인 경로")
        F(f"{k}_VS", h["vs_paths"] or None, "개", LBL_EST, f"«{name}» 다음 선점한 검색이 브랜드 비교 검색인 경로")
        F(f"{k}_NB", h["no_brand_paths"], "개", LBL_EST, f"«{name}» 다음 브랜드 미도달 경로")
        F(f"{k}_NB_OF", of(n, h["no_brand_paths"]), "", LBL_EST, f"«{name}»{jo(name, '을', '를')} 경유한 경로 가운데 브랜드 미도달 경로")
        if h.get("volume_lo") is not None:
            F(f"{k}_VOL_LO", h["volume_lo"], "건", LBL_EST, f"«{name}» 월 검색량 · 표기 묶음 하한(가장 큰 값)")
            F(f"{k}_VOL_HI", h["volume_hi"], "건", LBL_EST, f"«{name}» 월 검색량 · 표기 묶음 상한(같은 검색 중복을 뺀 합)")
        why = [x for x in (f"경유 경로 {n}개(기준 미만)" if n < SMALL else "",
                           "조회 한도에 도달한 호출이 있어 조회 표본 밖 미확인" if hold and "기준" in (h.get("verdict_note") or "") else "") if x]
        P.append({"code": k, "name": name, "raw": h, "mine": mine, "n": n, "strength": "낮음" if why else "중간", "why_weak": " · ".join(why),
                  "label": ref_(f"{k}_NAME") if has_digit(name) else f"«{name}»"})
    F("T_PTS", len(P), "개", LBL_EST, "브랜드가 아닌 다음 검색과 자사 검색 가운데 분석한 이탈 지점 수(판정 갈래 순으로 남긴 60개 안에서 경유 경로가 많은 15개까지)")
    F("T_SMALLPTS", sum(1 for p in P if p["n"] < SMALL), "개", LBL_EST, "경유 경로가 비율 기준 미만인 지점 수")

    # ── 여정 전체와 다르게 움직이는 지점 후보
    cands = []

    def cand(kind, p, text, fids):
        cands.append({"id": f"K{len(cands) + 1}", "kind": kind, "name": p["name"], "code": p["code"], "text": text,
                      "facts": [f for f in fids if f in facts], "strength": p["strength"], "why_weak": p["why_weak"]})
    for p in P:
        h, k = p["raw"], p["code"]
        if p["mine"]:
            if h["competitor_paths"] >= 1:
                cand("after_mine", p, f"자사 검색 {p['label']}{jo(p['name'], '을', '를')} 경유한 경로 {ref_(k + '_COMP_OF')}가 경쟁 브랜드로 이탈한다", [f"{k}_N", f"{k}_COMP", f"{k}_COMP_OF", "SW_N"])
            continue
        if h["competitor_paths"] >= 1 and (h["competitor_share_all"] - c_share) * 100 >= LEAK_PP:
            cand("leak", p, f"{p['label']}{jo(p['name'], '을', '를')} 경유한 경로 {ref_(k + '_COMP_OF')}를 경쟁 브랜드가 선점한다 · 여정 전체는 {ref_('T_BASE')} 가운데 {ref_('T_COMP')}",
                 [f"{k}_N", f"{k}_COMP", f"{k}_COMP_OF", "T_BASE", "T_COMP"])
        if my and h["my_paths"] >= 1 and (h["my_share_all"] - m_share) * 100 >= HOLD_PP:
            cand("hold", p, f"{p['label']}{jo(p['name'], '을', '를')} 경유한 경로 {ref_(k + '_MY_OF')}를 자사가 선점한다 · 여정 전체는 {ref_('T_BASE')} 가운데 {ref_('T_MY')}",
                 [f"{k}_N", f"{k}_MY", f"{k}_MY_OF", "T_BASE", "T_MY"])
        if h["no_brand_paths"] >= NOBRAND_MIN and (h["no_brand_share"] - n_share) * 100 >= NOBRAND_PP:
            extra = " · 사전에 없는 말이라 브랜드 후보일 수 있다" if h["node_class"] == "unmatched" else ""
            cand("no_brand", p, f"{p['label']}{jo(p['name'], '을', '를')} 경유한 경로 {ref_(k + '_NB_OF')}가 브랜드 미도달로 끝난다 · 여정 전체는 {ref_('T_BASE')} 가운데 {ref_('T_NB')}{extra}",
                 [f"{k}_N", f"{k}_NB", f"{k}_NB_OF", "T_BASE", "T_NB"])
    if l_all and d_comp >= 1 and d_comp / l_all >= DIRECT_SHARE:
        why = [x for x in (f"연결 {l_all}개(기준 미만)" if l_all < SMALL else "", "조회 한도에 도달한 호출이 있어 조회 표본 밖 미확인" if hold else "") if x]
        cand("direct", {"name": DIRECT, "code": "D", "strength": "낮음" if why else "중간", "why_weak": " · ".join(why)},
             f"경쟁 브랜드로 바로 이탈한 연결 {ref_('D_COMP_OF')}가 다른 검색을 거치지 않고 분석 키워드 직후에 나온다", ["L_ALL", "D_COMP", "D_COMP_OF", "D_MY"])

    # ── 핵심 그림 ② 지점 전체를 같은 축으로 — 지점별 경쟁 브랜드 선점 경로 수(비율이 아니라 개수)
    tps = tps_ko(R)
    got = "조회 표본 기준(조회 한도에 도달한 호출이 있어 표본 밖 경로는 미확인)" if hold else "조회 표본 기준"
    pbar = {"type": "chart", "chart": "bar",
            "meta": {"title": "다음 검색 지점별 경쟁 브랜드 선점 경로 수",
                     "takeaway": "막대 하나가 다음 검색 지점 하나이고 이름 옆 숫자는 그 지점을 경유한 경로 수입니다. " + COUNT_WHY(P),
                     "period": f"경로 시점 {tps}(월 단위 스냅샷) · 조회일 {R['queried_at'] or '미기재'}", "unit": "경로 수(개)",
                     "method": "지점(브랜드가 아닌 다음 검색 · 자사 검색)마다 그 검색 다음 선점 브랜드가 경쟁인 경로 수 · 경유 경로가 많은 순",
                     "source": f"경로 조회 응답(호출 기록 {src})", "limits": f"{got} · 규칙 분류 · 경로 수는 사람 수가 아님"},
            "data": {"labels": [f"{p['name']}{' (자사 검색)' if p['mine'] else ''} · 경유 {p['n']}" for p in P],
                     "values": [p["raw"]["competitor_paths"] for p in P], "value_unit": "개"}}

    # ── 받침 차트 · 표
    use_pct = base >= SMALL
    labels, values = [], []
    for s in allrows:
        labels.append({"my_brand": f"{s['brand']}(자사)", "competitor": s["brand"], "brand_vs": f"{s['brand']}(비교)",
                       "no_brand": "브랜드 미도달"}[s["outcome"]] + (f" ({s['paths']})" if use_pct else ""))
        values.append(pct(s["share_all_paths"]) if use_pct else s["paths"])
    bar = {"type": "chart", "chart": "bar",
           "meta": {"title": "분석 키워드 다음 선점 브랜드",
                    "takeaway": "여정 전체에서 선점 브랜드 비율입니다. 브랜드 미도달 경로를 분모에 넣었습니다.",
                    "period": f"경로 시점 {tps}(월 단위 스냅샷) · 조회일 {R['queried_at'] or '미기재'}",
                    "unit": "분석 경로 대비 % (막대 이름 괄호 = 경로 수)" if use_pct else "경로 수(개)",
                    "method": "분석 경로마다 분석 키워드 다음 선점 브랜드 검색에 귀속 · 분모 = 분석 경로(브랜드 미도달 경로 포함)",
                    "source": f"경로 조회 응답(호출 기록 {src})", "limits": f"{got} · 규칙 분류 · 같은 세션 안 이웃 검색 집계"},
           "data": {"labels": labels, "values": values, "value_unit": "" if use_pct else "개"}}
    tmeta = lambda t, m, u="경로 수(개)": {"period": f"경로 시점 {tps}", "unit": u, "method": m, "source": f"경로 조회 응답(호출 기록 {src})", "limits": got, "takeaway": t}
    point_tbl = {"type": "table", "caption": "지점별 선점 브랜드",
                 "columns": [{"key": "k", "label": "검색"}, {"key": "c", "label": "종류"}, {"key": "n", "label": "경유 경로"},
                             {"key": "my", "label": "자사 선점"}, {"key": "cp", "label": "경쟁 선점"}, {"key": "vs", "label": "비교 검색"},
                             {"key": "nb", "label": "이후 브랜드 검색 없이 종료"}, {"key": "tc", "label": "가장 많은 경쟁"}, {"key": "g", "label": "지점 판정(자사 선점 + 경쟁 선점 기준 · 브랜드 비교 검색 제외)"},
                             {"key": "lo", "label": "월 검색량 하한"}, {"key": "hi", "label": "월 검색량 상한"}],
                 "rows": [{"k": p["name"], "c": CLASS_KO.get(p["raw"]["node_class"]), "n": p["n"],
                           "my": None if p["mine"] else p["raw"]["my_paths"], "cp": p["raw"]["competitor_paths"], "vs": p["raw"]["vs_paths"],
                           "nb": p["raw"]["no_brand_paths"],
                           "tc": " · ".join(b for b, v in (p["raw"].get("competitor_by_brand") or {}).items()
                                            if v == max((p["raw"].get("competitor_by_brand") or {}).values(), default=0)) or p["raw"]["top_competitor"],
                           "g": GROUP_KO[p["raw"]["group"]], "lo": p["raw"]["volume_lo"], "hi": p["raw"]["volume_hi"],
                           **({"note": "조회 표본 기준 · 부재 판정 보류"} if "보류" in (p["raw"]["verdict_note"] or "") else {})} for p in P],
                 "meta": tmeta(COUNT_WHY(P) + " 자사 검색 행의 «이후 브랜드 검색 없이 종료»는 자사 도달 뒤 다른 브랜드 검색 없이 끝난 경로이며, 브랜드 미도달 비율에 들어가지 않습니다.",
                               "지점 판정 임계 · 최소 경로는 [가정](값은 부록 정의) · 검색량은 표기 묶음 하한/상한 [추정]")}
    edge_tbl = {"type": "table", "caption": "경쟁 브랜드 직행 연결",
                "columns": [{"key": "t", "label": "연결"}, {"key": "a", "label": "앞 검색"}, {"key": "ac", "label": "앞 검색 종류"},
                            {"key": "b", "label": "다음 검색"}, {"key": "br", "label": "경쟁 브랜드"},
                            {"key": "n", "label": "경로"}, {"key": "s", "label": "흐름 수"}],
                "rows": [{"t": EDGE_KO[e["edge_type"]], "a": e["from_example"], "ac": CLASS_KO.get(e["from_class"]), "b": e["to_example"],
                          "br": e["to_brand"], "n": e["path_count"], "s": e["stem_count"]} for e in leak_edges[:12]],
                "meta": tmeta("브랜드가 아닌 검색 바로 뒤와 자사 검색 바로 뒤에 경쟁 브랜드 검색이 온 연결의 상위 목록입니다. "
                              f"흐름 수는 분석 키워드를 포함한 처음 {R.get('stem_len', 3)}개 검색이 같은 경로를 하나로 묶어 센 수입니다.",
                              "분석 경로 안 이웃한 두 검색 · 경로마다 한 번 · 표기만 다른 연결 제외")}
    k_tbl = {"type": "table", "caption": "주목 지점 후보",
             "meta": tmeta("여정 전체와 다르게 움직이는 다음 검색 지점 후보이며, 스크립트가 계산했습니다.", "후보 기준 1~5(분석 기준 표) · 근거 강도는 경유 경로 수와 조회 한도 도달 여부로 판정", "후보 지점(행)"),
             "columns": [{"key": "id", "label": "번호"}, {"key": "p", "label": "지점"}, {"key": "kind", "label": "무엇이 다른가"}, {"key": "st", "label": "근거 강도"}],
             "rows": [{"id": k["id"], "p": k["name"], "kind": KIND_LABEL[k["kind"]], "st": k["strength"], "note": k["why_weak"] or None} for k in cands]}
    cand_tbl = {"type": "table", "caption": "사전 밖 브랜드 후보",
                "columns": [{"key": "t", "label": "말"}, {"key": "n", "label": "나온 검색 수"}, {"key": "l", "label": "맨 앞에 온 수"}, {"key": "e", "label": "예"}],
                "rows": [{"t": c["token"], "n": c["nodes"], "l": c["leading_nodes"], "e": c["examples"]} for c in R["candidates"][:15]],
                "meta": tmeta("사전 보강용 목록입니다. 브랜드로 판단되면 경쟁 목록에 넣고 크레딧 없이 다시 집계합니다.", "브랜드가 아닌 검색의 낱말 중 두 검색 이상 · 한 번 이상 맨 앞", "검색 수(개)")}
    cls_tbl = {"type": "table", "caption": "검색 종류 분포",
               "columns": [{"key": "c", "label": "종류"}, {"key": "n", "label": "나온 횟수"}],
               "rows": [{"c": CLASS_KO.get(k, k), "n": v} for k, v in sorted(R["class_distribution"].items(), key=lambda x: -x[1])],
               "meta": tmeta("분석 경로에 나온 횟수 기준입니다. 사전 밖이 크면 카테고리어를 보강합니다.", "규칙 사전 · 브랜드 → 채널 → 커뮤니티 → 비교 → 일반 순", "검색 등장 횟수(회)")}

    # ── 공통 위험(스크립트가 붙인다 — 값에 따라 달라지는 사실 문장만) · 후속 검증 과제는 조립 때(실행 과제 번호가 필요하다)
    risks = ["검색은 판매가 아닙니다. 선점 브랜드는 검색 순서이며 선택이나 구매가 아닙니다.", "경로 수는 사람 수가 아닙니다.",
             "같은 세션 안에서 이웃한 검색만 봅니다. 며칠에 걸친 비교와 구매, 한 사람의 여정은 이 자료에 없습니다.",
             f"조회 표본 {ref_('T_USED')} 기준입니다." + (f" 조회 한도에 도달한 호출이 {ref_('T_TRUNC')} 있어 표본 밖 경로는 미확인입니다. 브랜드 미도달 비율은 조회 표본 안의 값이며, 표본 밖에서도 브랜드에 도달하지 않는다는 판정은 하지 않습니다." if hold else ""),
             f"분석한 이탈 지점 {ref_('T_PTS')} 가운데 {ref_('T_SMALLPTS')}는 경유 경로가 {ref_('TH_SMALL')} 미만입니다. 이 지점들은 비율이 아니라 «몇 개 중 몇 개»로만 읽습니다.",
             f"시점은 하나({tps})입니다. 시점에 따른 변화는 알 수 없습니다.",
             f"브랜드는 규칙 사전으로 분류했습니다. 사전 밖 비중 {ref_('T_UNM')}, 브랜드 후보 {ref_('T_CAND')}, 어느 쪽에도 넣지 않은 비교 검색 {ref_('T_VS')}에 따라 선점 비율이 달라질 수 있습니다(사전 구성에 따른 민감도)."]
    if am:
        risks.append(f"브랜드 별칭이 글자로 들어 있는데 그 브랜드로 분류되지 않은 검색이 {ref_('T_ALIAS')} 있습니다(별칭 누락 의심). 브랜드 검색이라면 경쟁 브랜드 선점 비율은 지금 값보다 커집니다.")
    if R.get("brand_seed"):
        risks.append("브랜드에서 출발한 표본입니다. 카테고리 진입 경로가 아닙니다.")
    return {"R": R, "facts": facts, "P": P, "cands": cands, "brands": brands, "hold": hold, "my": my, "base": base, "src": src, "got": got,
            "comp_paths": comp_paths, "my_paths": my_paths, "pbar": pbar, "bar": bar, "point_tbl": point_tbl, "edge_tbl": edge_tbl, "k_tbl": k_tbl,
            "cand_tbl": cand_tbl, "cls_tbl": cls_tbl, "risks": risks, "am": am, "leak_edges": leak_edges, "use_pct": use_pct,
            "targets": {p["name"] for p in P} | {UPPER, DIRECT},
            "kpi_ids": [f for f in (("T_COMP_PCT", "T_MY_PCT", "T_NB_PCT") if use_pct else ("T_COMP", "T_MY", "T_NB")) if f in facts] + ["T_BASE"]}


def gate_args(D):
    return dict(facts=D["facts"], cands=D["cands"], targets=D["targets"], upper=UPPER, lower=LOWER, kpi_ids=D["kpi_ids"],
                total_quality_ok=D["base"] >= TOTAL_OK and not D["hold"], rhetoric=RHETORIC, jargon=JARGON)


EXTRA_CRITERIA = [
    ("두 분모", "경쟁 · 자사의 몫을 말할 때 브랜드에 닿은 경로만 분모로 쓴 값을 홀로 쓰지 않았는가 · 브랜드 없이 끝난 몫을 가리지 않았는가"),
    ("받은 경로", "요청한 수만큼 돌아온 호출이 있을 때 «닿지 않는다 · 넘어가지 않는다 · 다 봤다»를 말하지 않았는가 · 경유 경로가 작은 자리를 비율이나 «대부분»으로 쓰지 않았는가"),
    ("검색 순서", "«A 다음 B»를 사람이 A를 거쳐 B를 산다는 뜻으로 쓰지 않았는가 · 경로 수를 사람 수로, 경로의 끝을 이탈로 쓰지 않았는가"),
]


TITLE_MAX = 30
TITLE_BAN = re.compile(r"시험|한 편|(?:제작|게재)$")


def check_leaks(an, D):
    """이 스킬 고유 검사 — 검색 순서를 판매 · 점유로 쓰지 않기 · 받은 경로 기준의 부재 단정 · 두 분모 · 순위 말과 값."""
    errs = []
    need = lambda ok, msg: errs.append(msg) if not ok else None
    msgs = an.get("messages") or []
    im = an.get("implication") or {}
    body = [("lede", an.get("lede")), ("headings.summary", (an.get("headings") or {}).get("summary")), ("implication", im.get("html"))] \
        + [(f"support[{i}]", x) for i, x in enumerate(an.get("support") or [], 1)]
    for i, m in enumerate(msgs, 1):
        body += [(f"messages[{i}].head", m.get("head")), (f"messages[{i}].so_what", m.get("so_what"))] \
            + [(f"messages[{i}].points[{j}]", p) for j, p in enumerate(m.get("points") or [], 1)]
    for x in an.get("actions") or []:
        body += [(f"{x.get('id')}.{k}", x.get(k)) for k in ("title", "why", "expand", "stop")]
    for x in an.get("actions") or []:              # 실행 과제 이름 — 화면 카드 · 순서 카드에 그대로 나간다
        t = G.plain(x.get("title") or "")
        need(bool(t.strip()), f"{x.get('id')}.title: 실행 과제 이름이 비었다")
        need(len(t) <= TITLE_MAX, f"{x.get('id')}.title: {len(t)}자 · {TITLE_MAX}자 이하 행동 명사형으로 쓴다(대상 · 조치 · 파일럿, 예: «남성 러닝화 안내 페이지 파일럿»)")
        hit = TITLE_BAN.search(t)
        need(not hit, f"{x.get('id')}.title: «{hit.group(0) if hit else ''}» · 시험 → 파일럿, «한 편 · 제작 · 게재» 없이 명사로 끝낸다")
    body += [(f"risks[{i}]", x) for i, x in enumerate(an.get("risks") or [], 1)]
    body = [(w, G.plain(t)) for w, t in body if t]
    small_world = D["base"] < TOTAL_OK or D["hold"]
    for w, t in body:
        hit = SALES_WORDS.search(t)
        need(not hit, f"{w}: «{hit.group(0) if hit else ''}» · 검색 순서를 판매 · 점유 · 사람 수로 쓰지 않는다(처음 닿은 브랜드 · 경로 수로 쓴다)")
        if D["hold"]:
            hit = ABSENT_WORDS.search(t)
            need(not hit, f"{w}: «{hit.group(0) if hit else ''}» · 요청한 수만큼 돌아온 호출이 있다 — 받은 경로 기준으로만 말하고 «닿지 않는다 · 다 봤다»를 쓰지 않는다")
        if small_world:
            broad = [b for b in BROAD_WORDS if b in t]
            need(not broad, f"{w}: {broad} · 표본이 작다 — «몇 개 중 몇 개»로 쓴다")
        used = G.refs_in(t)
        for br, alls in (("T_COMP_BR", {"T_COMP_PCT", "T_COMP", "T_BASE"}), ("T_MY_BR", {"T_MY_PCT", "T_MY", "T_BASE"})):
            need(not (br in used and not used & alls), f"{w}: {{{{{br}}}}} 는 브랜드에 닿은 경로만 분모다 — 같은 문장에 진행 경로 기준 값을 함께 쓴다(두 분모)")
        if D["my"] and used & {"T_COMP", "T_COMP_PCT", "T_MY", "T_MY_PCT"} and not any(re.match(r"P\d", u) for u in used):   # 여정 전체를 말하는 문장만
            cp, mp = D["comp_paths"], D["my_paths"]
            if re.search(r"경쟁[^.]{0,20}자사보다\s*(?:많|큽|크)", t):
                need(cp > mp, f"{w}: 방향어가 값과 다르다 — 경쟁 먼저 {cp} · 자사 먼저 {mp}")
            if re.search(r"자사[^.]{0,20}경쟁[^.]{0,12}보다\s*(?:많|큽|크)", t):
                need(mp > cp, f"{w}: 방향어가 값과 다르다 — 자사 먼저 {mp} · 경쟁 먼저 {cp}(경쟁 브랜드 합 기준)")
    # 순위 말 — «가장 많»을 쓴 메시지는 가리키는 자리가 그 기준의 최댓값이어야 한다
    pmap = {p["code"]: p for p in D["P"]}
    cmap = {k["id"]: k for k in D["cands"]}
    key = {"leak": "competitor_paths", "hold": "my_paths", "no_brand": "no_brand_paths", "after_mine": "competitor_paths"}
    for i, m in enumerate(msgs, 1):
        if "가장 많" not in G.plain(m.get("head")):
            continue
        for kid in m.get("about") or []:
            k = cmap.get(kid)
            if not k or k["kind"] not in key or k["code"] not in pmap:
                continue
            pool = [p for p in D["P"] if p["mine"] == pmap[k["code"]]["mine"]]
            top = max(p["raw"][key[k["kind"]]] for p in pool)
            need(pmap[k["code"]]["raw"][key[k["kind"]]] == top,
                 f"messages[{i}].head: «가장 많»이라고 썼지만 {k['name']}은(는) 그 기준({KIND_LABEL[k['kind']]})의 최댓값이 아니다")
    for x in an.get("risks") or []:
        need(not x or G.POLITE.search(G.plain(x)), f"risks: 본문 문장은 합쇼체로 끝낸다 — «{G.plain(x)[-14:]}»")
    for q in an.get("next_questions") or []:
        need(q.get("branches"), "next_questions: 질문마다 결과별 행동(branches)을 둔다")
        need(not q.get("q") or G.POLITE.search(G.plain(q.get("q"))), f"next_questions: 질문은 합쇼체로 끝낸다 — «{G.plain(q.get('q'))[-14:]}»")
    return errs


def check_all(an, D):
    errs, strength = G.check_common(an, **gate_args(D))
    if not errs or an.get("messages"):
        errs += [e for e in check_leaks(an, D) if e not in errs]
    return errs, strength


def item_name(a, R):
    """제목에 쓰는 품목 이름 — 사람이 읽는 말(--label). 없으면 파일 식별자(category)를 그대로 쓴다."""
    return (getattr(a, "label", "") or "").strip() or R["category"]


# ───────────────────────── 컨설팅 문안 (references/consulting-voice.md)
# 화면 문안(핵심 판단 · 경영진 요약 · 인사이트 · 답 · 실행 과제 이름 · 후속 검증 과제)은 빌더가 후보 사실에서 쓴다 — 숫자는 사실 ID 로만.
# 해석 파일은 무엇을 메시지로 올릴지(about) · 실행 과제의 대상 · 측정 지표 · 확대/중단 조건 · 가설 표시를 정한다(검토자 판정이 묶인다).
# 해석 파일 문장을 화면에 옮길 때는 아래 1:1 어휘 대응만 적용한다(«» 안 검색어와 {{사실}}은 바꾸지 않는다).
VOICE = [("를 지난 경로", "를 경유한 경로"), ("을 지난 경로", "을 경유한 경로"), ("지난 경로", "경유 경로"),
         ("받은 경로가", "조회 표본이"), ("받은 경로는", "조회 표본은"), ("받은 경로를", "조회 표본을"), ("받은 경로와", "조회 표본과"),
         ("받은 경로 밖", "조회 표본 밖"), ("받은 경로", "조회 표본"),
         ("요청한 수만큼 경로가 돌아와", "조회 한도에 도달해"), ("요청한 수만큼 돌아와", "조회 한도에 도달해"), ("요청한 수만큼 돌아온", "조회 한도에 도달한"),
         ("경쟁 먼저가", "경쟁 브랜드 선점이"), ("경쟁 먼저는", "경쟁 브랜드 선점은"), ("자사 먼저가", "자사 선점이"), ("자사 먼저는", "자사 선점은"),
         ("경쟁 먼저", "경쟁 브랜드 선점"), ("자사 먼저", "자사 선점"),
         ("브랜드 없이 끝난 경로", "브랜드 미도달 경로"), ("브랜드 없이 끝남", "브랜드 미도달"), ("진행 경로", "분석 경로"),
         ("검색용 ", "검색 대응 "), ("한 편 시험 제작", "파일럿 제작"), ("시험 제작", "파일럿 제작"), ("시험 게재", "파일럿 게재"),
         ("시험 전 값", "파일럿 전 값"), ("시험", "파일럿"), ("견줄 ", "비교할 "), ("한 흐름에 기댄 가설", "단일 흐름 기반 가설"),
         ("다시 집계", "재집계"), ("할 일은", "실행 과제는"), ("할 일의", "실행 과제의"), ("할 일을", "실행 과제를"), ("할 일", "실행 과제"),
         ("넓힐지는", "확대 여부는"), ("이어졌습니다", "이어집니다"), ("관측됐습니다", "관측됩니다"), ("달랐습니다", "다릅니다")]
VOICE += [('받은 경로가', '조회 표본이'),
          ('받은 경로를', '조회 표본을'),
          ('받은 경로는', '조회 표본은'),
          ('받은 경로와', '조회 표본과'),
          ('받은 경로로', '조회 표본으로'),
          ('받은 경로', '조회 표본'),
          ('이음으로', '연결로'),
          ('이음', '연결'),
          ('몫으로', '비율로'),
          ('몫', '비율'),
          ('처음 닿은', '처음 검색된'),
          ('닿지 않', '도달하지 않'),
          ('닿은', '도달한'),
          ('닿는', '도달하는'),
          ('닿았', '도달했'),
          ('닿고', '도달하고'),
          ('닿다', '도달하다'),
          ('닿을', '도달할'),
          ('닿으', '도달하'),
          ('닿', '도달'),
          ('자리', '지점'),
          ('진행 경로', '분석 경로'),
          ('해석 단계', '분석가 해석')]
NUM_KO = {1: "한", 2: "두", 3: "세", 4: "네"}
LIMIT = {"thesis": 60, "head": 45, "point": 70, "so_what": 80, "slide": 46, "title": 30}


def voice(text):
    """해석 파일 문장의 어휘를 컨설팅 용어로(1:1 대응) — «검색어» · {{사실}} 은 그대로."""
    if not isinstance(text, str):
        return text
    parts = re.split(r"(«[^»]*»|\{\{[^}]*\}\})", text)
    for i in range(0, len(parts), 2):
        for a, b in VOICE:
            parts[i] = parts[i].replace(a, b)
    return "".join(parts)


def shown(text, facts):
    """화면 글자 수를 재기 위해 {{사실}} 을 화면 표기로 바꾼다(값 + 단위 · 근사)."""
    def one(m):
        f = facts.get(m.group(1)) or {}
        v = f.get("value")
        return f"{v:,}{f.get('unit') or ''}" if isinstance(v, (int, float)) else str(v if v is not None else "")
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", one, G.plain(text))


def fits(text, facts, n):
    return bool(text) and len(shown(text, facts)) <= n


def _brand_order(by, after=False, label=""):
    items = sorted(((b, v) for b, v in (by or {}).items() if v and not has_digit(b)), key=lambda x: -x[1])
    if not items:
        return None
    pre = "이탈 경로의 경쟁 브랜드는" if after else (f"{label} 뒤 경쟁 브랜드는" if label else "경쟁 브랜드는")
    if len(items) == 1:
        return f"{'이탈 경로의 경쟁 브랜드는' if after else (label + ' 뒤 선점 경쟁 브랜드는' if label else '선점한 경쟁 브랜드는')} {items[0][0]}입니다."
    top = [b for b, v in items if v == items[0][1]]
    if len(top) > 1:
        return f"{pre} {' · '.join(top)}{jo(top[-1], '으로', '로')} 나뉩니다."
    if after:
        return f"{pre} {top[0]} 경로가 가장 많습니다."
    rest = [x for x in items if x[1] < items[0][1]]
    sec = [b for b, v in rest if v == rest[0][1]]
    return f"{pre} {top[0]} 경로가 가장 많고 {' · '.join(sec)}{jo(sec[-1], '이', '가')} 뒤를 잇습니다."


def _top_edge(edges, etype):
    """분석 키워드 바로 다음 연결 가운데 경로 수가 홀로 가장 큰 것 — 같은 수가 둘이면 순위 말을 쓰지 않는다."""
    es = sorted((e for e in edges if e["edge_type"] == etype and e["from_class"] == "seed"), key=lambda e: -e["path_count"])
    if not es or (len(es) > 1 and es[1]["path_count"] == es[0]["path_count"]):
        return None
    e = es[0]
    return None if has_digit(e["from_example"] + e["to_example"]) else e


def kcopy(k, D):
    """후보 하나의 문안 조각 — 머리 · 근거 · 답 받침 · 현황 · 답 · 핵심 판단 · PPT 제목 · 근거 줄 · 실행 과제 이름."""
    f, R, guide = D["facts"], D["R"], "자사 안내" if D["my"] else "진입 안내"
    p = next((x for x in D["P"] if x["code"] == k["code"]), None)
    c, L, nm, kind = k["code"], (p or {}).get("label", ""), k["name"], k["kind"]
    o = lambda suf: ref_(c + suf)
    vol = f"{L} 월 검색량 하한은 {o('_VOL_LO')}입니다 [추정]." if f"{c}_VOL_LO" in f else None
    by = (p or {}).get("raw", {}).get("competitor_by_brand")
    if kind == "leak":
        return dict(key=o("_COMP_OF"), target=f"{L} 검색", target_jo=jo("검색", "이", "가"),
                    head=f"{L} 뒤 경로 {o('_COMP_OF')}를 경쟁 브랜드가 선점합니다",
                    point=f"{L} 경로 {o('_COMP_OF')}가 경쟁 브랜드 검색에 먼저 도달합니다 [추정].",
                    sup=f"{L} 뒤 경로 {o('_COMP_OF')}를 경쟁 브랜드가 선점합니다 [추정].",
                    sit=f"{L} 검색 경로 {o('_COMP_OF')} 경쟁 브랜드 선점 (추정)",
                    lede=f"{L} 검색 경로 {o('_COMP_OF')}를 경쟁 브랜드가 선점합니다(여정 전체 {ref_('T_BASE')} 중 {ref_('T_COMP')}) [추정].",
                    thesis=f"{L} 검색 뒤 경쟁 브랜드 이탈을 막는 {guide}부터 파일럿합니다.",
                    slide=f"{L} 뒤 경쟁 브랜드 이탈 대응 파일럿",
                    why=f"조회 표본 기준 {L} 뒤 경쟁 브랜드 선점 {o('_COMP_OF')} [추정]",
                    title=f"{L} 검색 대응 {guide} 파일럿",
                    extras=[_brand_order(by, label=L), vol])
    if kind == "hold":
        return dict(key=o("_MY_OF"), target=f"{L} 검색", target_jo="이",
                    head=f"{L} 뒤 경로 {o('_MY_OF')}를 자사가 선점합니다",
                    point=f"{L} 경로 {o('_MY_OF')}가 자사 검색에 먼저 도달합니다 [추정].",
                    sup=f"{L} 뒤 경로 {o('_MY_OF')}를 자사가 선점합니다 [추정].",
                    sit=f"{L} 검색 경로 {o('_MY_OF')} 자사 선점 (추정)",
                    lede=f"{L} 검색 경로 {o('_MY_OF')}를 자사가 선점합니다(여정 전체 {ref_('T_BASE')} 중 {ref_('T_MY')}) [추정].",
                    thesis=f"자사가 선점한 {L} 검색 뒤 {guide}부터 파일럿합니다.",
                    slide=f"{L} 자사 선점 지점 강화 파일럿",
                    why=f"조회 표본 기준 {L} 뒤 자사 선점 {o('_MY_OF')} [추정]",
                    title=f"{L} 검색 자사 안내 강화 파일럿",
                    extras=[f"같은 지점의 경쟁 브랜드 선점은 {o('_COMP')}, 브랜드 미도달은 {o('_NB')}입니다 [추정]." if f"{c}_COMP" in f and f"{c}_NB" in f else None, vol])
    if kind == "after_mine":
        return dict(key=o("_COMP_OF"), target=f"자사 검색 {L}", target_jo=jo(nm, "이", "가"),
                    head=f"자사 검색 {L} 뒤 {o('_COMP_OF')}가 경쟁 브랜드로 이탈합니다",
                    point=f"자사 검색 {L} 경로 {o('_COMP_OF')}가 경쟁 브랜드 검색으로 이어집니다 [추정].",
                    sup=f"자사 검색 {L} 뒤 경로 {o('_COMP_OF')}가 경쟁 브랜드로 이탈합니다 [추정].",
                    sit=f"자사 검색 {L} 뒤 경로 {o('_COMP_OF')} 경쟁 브랜드 이탈 (추정)",
                    lede=f"자사 검색 {L} 뒤 경로 {o('_COMP_OF')}가 경쟁 브랜드로 이탈합니다 [추정].",
                    thesis=f"자사 검색 {L} 뒤 경쟁 브랜드 이탈에 대응하는 비교 정보부터 파일럿합니다.",
                    slide=f"자사 검색 {L} 뒤 경쟁 브랜드 이탈 대응 파일럿",
                    why=f"조회 표본 기준 자사 검색 {L} 뒤 경쟁 브랜드 이탈 {o('_COMP_OF')} [추정]",
                    title="자사 안내 페이지 브랜드 비교표 파일럿",
                    extras=[_brand_order(by, after=True), f"다른 브랜드 검색 없이 종료된 경로는 {o('_NB')}입니다 [추정]." if f"{c}_NB" in f else None, vol])
    if kind == "no_brand":
        unm = (p or {}).get("raw", {}).get("node_class") == "unmatched"
        return dict(key=o("_NB_OF"), target=f"{L} 검색", target_jo="이",
                    head=f"{L} 뒤 경로 {o('_NB_OF')}는 브랜드 검색 없이 끝납니다",
                    point=f"{L} 경로 {o('_NB_OF')}가 브랜드 검색 없이 종료됩니다 [추정].",
                    sup=f"조회 표본에서 {L} 뒤 경로 {o('_NB_OF')}는 브랜드 검색 없이 끝납니다 [추정].",
                    sit=f"{L} 검색 경로 {o('_NB_OF')} 브랜드 검색 없이 종료 (추정 · 조회 표본 기준)",
                    lede=f"{L} 검색 경로 {o('_NB_OF')}가 브랜드 검색 없이 종료됩니다(여정 전체 {ref_('T_BASE')} 중 {ref_('T_NB')}) [추정].",
                    thesis=f"{L} 검색 뒤 브랜드 미도달 경로를 겨냥한 {guide}부터 파일럿합니다.",
                    slide=f"{L} 뒤 브랜드 미도달 경로 대응 파일럿",
                    why=f"조회 표본 기준 {L} 뒤 브랜드 미도달 {o('_NB_OF')} [추정]",
                    title=f"{L} 검색 대응 {guide} 파일럿",
                    extras=[f"{L}{jo(nm, '은', '는')} 사전에 없는 말로 브랜드 후보일 수 있습니다." if unm else None, vol], unmatched=unm)
    # direct — 분석 키워드 바로 다음
    lk, cp = _top_edge(R["edges"], "leak"), _top_edge(R["edges"], "capture")
    ex = [f"가장 큰 직행 연결은 «{lk['from_example']}» → «{lk['to_example']}»입니다." if lk else None]
    if "D_MY" in f and f["D_MY"]["value"]:
        ex.append(f"분석 키워드 직후의 자사 검색 연결은 {ref_('D_MY')}이며 «{cp['to_example']}»{jo(cp['to_example'], '이', '가')} 중심입니다." if cp
                  else f"분석 키워드 직후의 자사 검색 연결은 {ref_('D_MY')}입니다.")
    return dict(key=ref_("D_COMP_OF"), target="분석 키워드 직후 지점", target_jo="이",
                head=f"경쟁 브랜드 직행 연결 {ref_('D_COMP_OF')}는 분석 키워드 직후에 나옵니다",
                point=f"경쟁 브랜드 직행 연결 {ref_('D_COMP_OF')}는 분석 키워드 직후에 나옵니다.",
                sup=f"경쟁 브랜드 직행 연결 {ref_('D_COMP_OF')}는 분석 키워드 직후에 나옵니다.",
                sit=f"경쟁 브랜드 직행 연결 {ref_('D_COMP_OF')} 분석 키워드 직후 발생",
                lede=f"경쟁 브랜드 직행 연결 {ref_('D_COMP_OF')}는 분석 키워드 직후에 나옵니다.",
                thesis=f"분석 키워드 직후 경쟁 브랜드 이탈을 막는 {guide}부터 파일럿합니다.",
                slide="분석 키워드 직후 경쟁 브랜드 이탈 대응 파일럿",
                why=f"조회 표본 기준 경쟁 브랜드 직행 연결 중 분석 키워드 직후 {ref_('D_COMP_OF')}",
                title=f"분석 키워드 직후 {guide} 파일럿", extras=ex, mixed=bool(f.get("D_MY", {}).get("value")))


TOTAL_COPY = lambda D: dict(key=ref_("T_COMP"), target="검색 여정 전체", target_jo="가",
                            lede=f"검색 여정 전체에서 경쟁 브랜드 선점 경로는 {ref_('T_COMP')}입니다(분석 경로 {ref_('T_BASE')} 기준) [추정].",
                            thesis=f"검색 여정 전체의 경쟁 브랜드 이탈을 막는 {'자사 안내' if D['my'] else '진입 안내'}부터 파일럿합니다.",
                            slide="검색 여정 전체 경쟁 브랜드 이탈 대응 파일럿", why=None,
                            title=f"검색 여정 전체 {'자사 안내' if D['my'] else '진입 안내'} 파일럿")
KIND_ORDER = ("leak", "after_mine", "no_brand", "hold", "direct")
SAME_KIND_HEAD = {"leak": "경쟁 브랜드 선점", "no_brand": "브랜드 미도달", "hold": "자사 선점"}


ONE_FLOW_POINT = "경로 수는 검색 횟수가 아니라 한 검색 흐름에서 갈라진 끝의 수입니다."
ONE_FLOW = "한 흐름"                       # 해석 파일이 «한 흐름에서 갈라진 경로»라고 적은 메시지 · 과제 — 화면에도 단서를 남긴다
REASON = {"leak": "경쟁 브랜드 선점 비율이 여정 전체보다 큰 지점이어서",
          "after_mine": "자사 검색 뒤에도 경쟁 브랜드 검색이 이어지는 지점이어서",
          "no_brand": "브랜드 검색 없이 끝나는 비율이 큰 지점이어서",
          "hold": "자사 선점 비율이 여정 전체보다 큰 지점이어서"}


def flow_parent(R, name, n):
    """검색 순서 맵에서 «name» 의 앞 검색이 하나뿐이고 그 경로 수 합이 지점의 경로 수와 같으면 그 앞 검색(분석 키워드 묶음은 제외)."""
    root, seen = R["flow"]["root"], []
    def walk(node):
        for c in node.get("children") or []:
            if c.get("label") == name and node is not root:
                seen.append((node.get("label"), c.get("count") or 0))
            walk(c)
    walk(root)
    pas = {x for x, _ in seen}
    return next(iter(pas)) if len(pas) == 1 and n and sum(c for _, c in seen) == n else None


def note_of(ks, D):
    why = sorted({w.strip() for k in ks for w in (k["why_weak"] or "").split(" · ") if w.strip()})
    why = ["조회 표본 기준 · 표본 밖 미확인" if "조회 한도에 도달한" in w else "기준 미만 표본 포함" if "기준 미만" in w else w for w in why]
    return " · ".join(dict.fromkeys(why)) or "조회 표본 기준 · 규칙 분류 집계"


def consulting_copy(an, D, strength):
    """해석 파일 + 후보 사실 → 화면 문안 한 벌(consulting-voice.md 의 길이 · 어휘 · 문장 틀)."""
    f, R, hold = D["facts"], D["R"], D["hold"]
    cmap = {k["id"]: k for k in D["cands"]}
    acts = an["actions"]
    ids = [x["id"] for x in acts]
    hyp = hold or all(v == "낮음" for v in strength.values()) or not strength
    lab_of = lambda t: "(해석)" if str(t or "").rstrip(" .").endswith("(해석)") else "(가설)"
    kc = {}

    def K(k):
        if k["id"] not in kc:
            kc[k["id"]] = kcopy(k, D)
        return kc[k["id"]]

    def cands_for(target):
        ks = [k for k in D["cands"] if k["name"] == target]
        return sorted(ks, key=lambda k: KIND_ORDER.index(k["kind"]))

    def act_copy(x):
        ks = cands_for(x["target"])
        return K(ks[0]) if ks else (TOTAL_COPY(D) if x["target"] == UPPER else None)

    # 실행 과제 이름 — 해석 파일의 이름(행동 명사형 · 30자 이하 · 게이트가 검사)을 그대로 쓴다. 이름이 없을 때만 후보의 틀
    def task_title(x):
        t = voice(str(x.get("title") or "")).strip()
        cc = act_copy(x)
        return t if t or not cc else cc["title"]
    titles = {x["id"]: task_title(x) for x in acts}

    # 인사이트 블록
    messages = []
    for i, m in enumerate(an["messages"], 1):
        ks = [cmap[x] for x in m["about"] if x in cmap]
        lab = lab_of(m.get("so_what"))
        if not ks:                                   # 여정 전체 메시지 — 해석 파일 문장에 어휘 대응만
            messages.append({"type": "message", "id": f"M{i}", "head": voice(m["head"]), "points": [voice(x) for x in m["points"]][:3],
                             "so_what": voice(m["so_what"]), "strength": strength[i],
                             "note": f"여정 전체 기준 · 분석 경로 {ref_('T_BASE')}" + (" · 조회 표본 기준" if hold else "")})
            continue
        cs = [K(k) for k in ks]
        kinds = [k["kind"] for k in ks]
        head = cs[0]["head"]
        if "leak" in kinds and "hold" in kinds:
            lc, hc = cs[kinds.index("leak")], cs[kinds.index("hold")]
            pl = next(x for x in D["P"] if x["code"] == ks[kinds.index("leak")]["code"])["label"]
            ph = next(x for x in D["P"] if x["code"] == ks[kinds.index("hold")]["code"])["label"]
            head = f"{pl} 뒤는 경쟁, {ph} 뒤는 자사로 먼저 이어집니다"
        elif len(ks) > 1 and set(kinds) == {"after_mine"} and "SW_N" in f:
            head = f"자사 검색 뒤 경쟁 브랜드 이탈 연결은 {ref_('SW_N')}입니다"
        elif len(ks) > 1 and len(set(kinds)) == 1 and kinds[0] in SAME_KIND_HEAD:
            names = " · ".join(next(x for x in D["P"] if x["code"] == k["code"])["label"] for k in ks)
            head = f"{names} 뒤 {SAME_KIND_HEAD[kinds[0]]} 비율이 여정 전체보다 큽니다"
        if not fits(head, f, LIMIT["head"]):
            head = cs[0]["head"]
        pts = [c["point"] for c in cs if c["key"] not in head] + [x for c in cs for x in c["extras"] if x]
        pts = [x for x in dict.fromkeys(pts) if fits(x, f, LIMIT["point"])][:3]
        for pad in [c["point"] for c in cs] + ["조회 표본 기준의 규칙 분류 집계입니다."]:
            if len(pts) >= 2:
                break
            if pad not in pts and fits(pad, f, LIMIT["point"]):
                pts.append(pad)
        one_flow = any(ONE_FLOW in str(x) for x in [m.get("head"), m.get("so_what")] + list(m.get("points") or []))
        shared = None                                # 한 흐름 — 이 지점의 경로가 모두 다른 메시지의 지점 다음에 나오는가(검색 순서 맵)
        if one_flow and len(ks) == 1:
            pa = flow_parent(R, ks[0]["name"], next((x["n"] for x in D["P"] if x["code"] == ks[0]["code"]), None))
            j = next((jj for jj, mm in enumerate(an["messages"], 1) if jj != i and any(cmap[x]["name"] == pa for x in mm["about"] if x in cmap)), None)
            if pa and j and f"{ks[0]['code']}_N" in f:
                L0 = next(x["label"] for x in D["P"] if x["code"] == ks[0]["code"])
                shared = (j, f"{L0} 경로 {ref_(ks[0]['code'] + '_N')}는 모두 «{pa}» 다음에 나와 인사이트 {j:02d}의 경로와 겹칩니다.")
        if one_flow:                                 # 해석 파일의 «한 흐름» 단서 — 근거 줄에 남긴다
            if shared and fits(shared[1], f, LIMIT["point"]):   # 겹침이 계산되면 사실 문장으로, 아니면 단서 칸(note)에만
                pts = [shared[1]] + (pts[:2] if len(pts) >= 3 else pts)
        names = {k["name"] for k in ks}
        link = next((j for j, x in enumerate(acts) if x["target"] in names), None)
        if link is not None:
            c = act_copy(acts[link])
            tg, tj = c["target"], c["target_jo"]
            so = (f"따라서 {tg}{tj} {ids[0]} 파일럿의 1순위 대상입니다 {lab}" if link == 0
                  else f"따라서 {tg} 대응({ids[link]})은 {ids[link - 1]} 다음 순서로 둡니다 {lab}")
            why_k = ((f"인사이트 {shared[0]:02d}{jo(str(shared[0]), '과', '와')} 겹치는 흐름이라 독립 근거는 아니지만" if shared else "독립 근거는 아니지만")
                     if one_flow else REASON.get(ks[0]["kind"])) if link else None
            if why_k:
                alt = f"{why_k}, {tg} 대응({ids[link]})을 {ids[link - 1]} 다음 파일럿으로 둡니다 {lab}"
                so = alt if fits(alt, f, LIMIT["so_what"]) else so
        elif any(c.get("mixed") for c in cs):
            so = f"자사 · 경쟁 연결이 혼재해 이번 파일럿 대상에서는 제외합니다 {lab}"
        elif any(c.get("unmatched") for c in cs):
            so = f"브랜드 후보 분류 전이라 이번 파일럿 대상에서는 제외합니다 {lab}"
        else:
            so = f"이번 파일럿 대상에서는 제외하고 후속 검증 결과로 재판단합니다 {lab}"
        note = note_of(ks, D)
        if one_flow:
            note += " · 한 검색 흐름에서 갈라진 경로(경로 수는 검색 횟수 아님 · 독립 근거 아님)"
        messages.append({"type": "message", "id": f"M{i}", "head": head, "points": pts, "so_what": so,
                         "strength": strength[i], "note": note})

    # 답을 받치는 사실 · 경영진 요약 현황 — 메시지에 올린 후보 순서대로
    seen = []
    for m in an["messages"]:
        for x in m["about"]:
            if x in cmap and x not in seen:
                seen.append(x)
    sup = [K(cmap[x])["sup"] for x in seen][:2]
    sit = [K(cmap[x])["sit"] for x in seen][:2]
    if hold:
        sup.append("조회 한도에 도달해 표본 밖 경로는 미확인입니다.")
        sit.append("조회 한도 도달로 표본 외 경로 미확인")
    if len(sup) < 2:
        sup = [voice(x) for x in an["support"]]

    first = acts[0]
    fc = act_copy(first) or TOTAL_COPY(D)
    lab = "(가설)" if hyp else "(해석)"
    named = lambda i: f"{i} {titles[i]}"              # 순서 문장은 과제 이름을 함께 적는다(PPT 한 장만 읽어도 무엇인지 보이게)
    order = (f"따라서 {named(ids[0])}부터 시작하고 {' · '.join(named(i) for i in ids[1:])}{jo(titles[ids[-1]], '은', '는')} 그다음 순서로 둡니다 {lab}."
             if len(ids) > 1 else f"따라서 {named(ids[0])}부터 시작하는 접근이 타당합니다 {lab}.")
    lede = f"{fc['lede']} {order}" + (" 조회 한도 도달로 표본 밖 경로는 미확인입니다." if hold else "")
    th = fc["thesis"] if fits(fc["thesis"], f, LIMIT["thesis"]) else f"{fc['target']} 대응 파일럿부터 시작합니다."
    slide = fc["slide"] if fits(fc["slide"], f, LIMIT["slide"]) else None
    owner = lambda j, x: f"{j}순위 · {x.get('owner') or OWNER}"
    tasks = []
    for j, x in enumerate(acts, 1):
        c = act_copy(x)
        why = (c or {}).get("why") or voice(x["why"])
        tasks.append({"id": x["id"], "title": titles[x["id"]], "owner": owner(j, x), "why": why + ((" · 한 흐름에 기댄 가설" if ONE_FLOW in str(x.get("why")) else " · 가설 기반") if hyp and c and c.get("why") else ""),
                      "metric": voice(x["metric"]), "rule": f"확대: {cond(voice(x['expand']))} 단계적 확대 · 중단: {cond(voice(x['stop']))} 현행으로 원복"})
    exec_summary = {
        "situation": sit[:3],
        "action": [f"{first['id']} {titles[first['id']]}", owner(1, first), f"확대 기준: {voice(first['expand'])}"],
        "risks": ["검색 순서 기준 분석으로 구매 · 선택과 별개", "동일 세션 내 연속 검색만 반영, 며칠에 걸친 비교 여정 미포함",
                  f"조회 표본 {ref_('T_USED')} 기준" + (", 표본 외 경로 미확인" if hold else "")]}
    n = len(acts)
    impl = (f"{NUM_KO.get(n, '')} 실행 과제는 ".lstrip() if n > 1 else "실행 과제는 ") + \
        ("조회 표본 기준의 가설에 근거한 파일럿입니다. " if hyp else "조회 표본 기준의 파일럿입니다. ") + \
        "한 지점에서 작게 시작하고, 확대 여부는 사내 유입 · 반응 지표로 판단하는 순서를 권합니다."

    # 후속 검증 과제 — 관련 질문 칩(32자 이하 · 물음표 · 판단 핵심어 굵게) · 방법 · 기준 · 연계 스킬은 펼친 칸
    qs = []
    second_branch = None                             # A2 대상 — 같은 범위(자사 검색 지점 또는 A1 대상을 뺀 지점) 안의 경쟁 선점 경로 수 1위인지로 판단
    if len(acts) > 1:
        p2 = next((x for x in D["P"] if x["name"] == acts[1]["target"]), None)
        if p2:
            scope = "자사 검색 지점" if p2["mine"] else "A1 대상을 뺀 지점"
            second_branch = {"if": f"{scope} 가운데 경쟁 선점 경로 수 1위가 {p2['label']}에서 바뀌면",
                             "then": f"{ids[1]} 파일럿 대상을 새 1위 {'자사 검색 ' if p2['mine'] else ''}지점으로 교체(동률이면 경유 경로가 많은 지점)"}
    if hold:
        e = next((e for e in sorted(D["leak_edges"], key=lambda e: -e["path_count"]) if e["from_example"] == first["target"]), None) \
            or (D["leak_edges"][0] if D["leak_edges"] else None)
        qs.append({"q": "표본을 늘려도 **이탈 상위 지점이 유지**됩니까?",
                   "how": "같은 분석 키워드로 조회 한도를 늘려 재조회 · 순위는 지점 뒤 경쟁 선점 경로 수 기준(비용 확인 · 승인 후)",
                   "cost": "경로 안 검색어 수에 비례 · 호출 전 미확정",
                   "branches": [{"if": "경쟁 선점 경로 수 기준 상위 순위가 이번과 같으면", "then": f"{' · '.join(ids)} 실행 순서 유지"},
                                {"if": "경쟁 선점 경로 수 기준 1위 지점이 바뀌면", "then": f"{ids[0]} 파일럿 대상을 새 1위 지점으로 교체"}]
                   + ([second_branch] if second_branch else []),
                   "skill": "read-search-context",
                   "pass": ([{"label": "주요 경로", "value": f"{e['from_example']} → {e['to_example']}"}] if e else [])
                   + [{"label": "분석 키워드", "value": R["seeds"][0]}]})
    if R["candidates"] or D["am"]:
        qs.append({"q": "**사전에 없는 브랜드 후보**는 실제 브랜드입니까?",
                   "how": "후보 목록을 사람이 보고 브랜드면 경쟁 목록에 추가해 재집계",
                   "cost": "크레딧 없음(저장된 경로로 재집계)",
                   "branches": [{"if": "브랜드이고 재집계 뒤 1위 이탈 지점이 바뀌면", "then": f"{ids[0]} 대상을 새 1위 이탈 지점으로 교체"},
                                {"if": "브랜드이고 1위 이탈 지점이 같으면", "then": "현재 실행 순서 유지"},
                                {"if": "브랜드가 아니면", "then": "현재 비율과 실행 순서 유지"}],
                   "skill": "rank-category-brands", "pass": [{"label": "자사 · 경쟁 브랜드"}]})
    tq = next((x["label"] for x in D["P"] if x["name"] == first["target"]), None)
    mb = re.search(r"기존 [^·]*?값", voice(first.get("expand") or ""))     # A1 확대 조건이 정한 기준값을 그대로 쓴다
    base_ko = mb.group(0) if mb else "기존 페이지 값"
    q3 = f"{tq} 검색이 **자사 유입과 전환**으로 이어집니까?" if tq else "A1 대상 검색이 **자사 유입과 전환**으로 이어집니까?"
    if len(q3.replace("**", "")) > 32:
        q3 = "A1 대상 검색이 **자사 유입과 전환**으로 이어집니까?"
    qs.append({"q": q3,
               "how": "사내 유입 · 전환 지표에서 같은 검색어 행을 찾아 대조",
               "cost": "사내 자료 · 크레딧 없음",
               "branches": [{"if": f"유입과 전환이 모두 {base_ko} 이상이면", "then": f"{ids[0]} 확대 조건 적용"},
                            {"if": f"유입은 {base_ko} 이상이고 전환이 {base_ko} 미만이면", "then": f"{ids[0]} 페이지 내용 수정 후 같은 지표로 재측정"},
                            {"if": f"유입이 {base_ko} 미만이면", "then": f"{ids[0]} 파일럿 대상을 유입이 있는 검색으로 교체"}],
               "skill": "search-intent-shift", "pass": [{"label": "검색 목적 묶음"}]})
    for q in an.get("next_questions") or []:
        qs.append({**q, "q": voice(q.get("q")), "how": voice(q.get("how")), "cost": voice(q.get("cost")),
                   "branches": [{"if": voice(b.get("if")), "then": voice(b.get("then"))} for b in q.get("branches") or []]})
    return {"messages": messages, "support": sup, "lede": lede, "thesis": {"text": th, "tag": "가설 기반 파일럿 · 조회 표본 기준" if hyp else "조회 표본 기준"},
            "slide": slide, "exec": exec_summary, "tasks": tasks, "impl": impl, "questions": qs,
            "steps": [" → ".join(f"{x['id']} {titles[x['id']]}" for x in acts)],
            "focus": [first["target"]] if not D["my"] and first["target"] in {p["name"] for p in D["P"]} else []}


# ───────────────────────── brief
def cmd_brief(a):
    R = load(a.result)
    D = prepare(R)
    out = pathlib.Path(a.result).resolve().parent
    f, P = D["facts"], D["P"]
    v = lambda k: f[k]["value"] if k in f else "—"
    L = [f"# 해석 입력 — {item_name(a, R)} 검색 여정 · 분석 키워드 {', '.join(R['seeds'])} · {'자사 ' + D['my'] if D['my'] else '경쟁 지형(자사 없음)'} · 조회일 {R['queried_at'] or '미기재'}", "",
         "아래 데이터만 근거로 `analysis.json` 을 쓴다(모양은 `analysis.template.json`).",
         f"- **검색 여정 전체를 물었으니 주인공은 {LOWER}다.** 여정 전체의 첫 브랜드 몫은 숫자 칩으로 따로 나가니, 메시지는 «여정 전체와 다르게 움직이는 자리» 후보(K 번호)에서 고른다. 후보가 둘 이상이면 메시지 둘 이상이 후보를 가리켜야 한다.",
         "- 숫자는 사실 ID(`{{P1_COMP_OF}}`)로만 쓴다. 사실 ID 는 단위까지 붙어 나온다(`{{P1_N}}` → «3개») — 뒤에 단위를 다시 쓰지 않는다.",
         f"- **경유 경로가 {SMALL}개 미만인 자리는 비율(`…_PCT`)을 쓰지 못한다**(조립이 막는다). «몇 개 중 몇 개»(`…_OF`)로 쓴다. «대부분 · 흔히» 같은 말로 넓히지 않는다.",
         "- 경쟁 · 자사의 몫을 말할 때 브랜드에 닿은 경로만 분모로 쓴 값(`T_COMP_BR` · `T_MY_BR`)을 홀로 쓰지 않는다 — 진행 경로 기준 값과 함께, 브랜드 없이 끝난 몫도 같이 본다.",
         "- 순위 말(«가장 많이»)은 값으로 확인한다. 기준은 경로 수다(검색량이 아니다). 같은 수면 함께 적는다.",
         "- 메시지의 `so_what` 은 «그래서 무엇을 뜻하나»를 쓰고 (해석) 또는 (가설)로 끝낸다. 근거 강도는 스크립트가 후보에서 붙인다 — 근거 강도가 모두 낮으면 답을 가설로 쓴다.",
         "- «A 다음 B»는 같은 세션 안 이웃 검색의 집계다. 사람이 A를 거쳐 B를 산다고 쓰지 않는다. 점유율 · 전환율 · 이탈률 · 사람 수로 쓰지 않는다. 경로의 끝은 이탈이 아니다.",
         "- **확인은 할 일이 아니다.** «확인한다 · 다시 받는다»는 `next_questions`(결과마다 무엇을 할지)로 쓴다. 실행 시기 · 날짜도 쓰지 않는다 — 할 일은 순서로만.",
         "- 본문 문장(답 · support · 메시지 · 의미 · 위험)은 합쇼체(~습니다)로, 할 일 항목(title · why · metric · expand · stop)은 명사형으로 짧게 쓴다. 줄표(—)와 꾸미는 말(뺏긴다 · 새는)을 쓰지 않는다.",
         "- 할 일의 확대(expand) · 중단(stop) 조건은 잴 사내 지표를 파일럿 전 값과 견준 수준으로 쓴다. 한 건으로 갈리는 «발생 · 미발생»으로 쓰지 않는다. 파일럿 전 값은 이 자료에 없어 권고 표의 기준값 칸은 «사내 지표 입력»으로 비워 나간다.",
         "- **화면 문안은 조립이 쓴다**(references/consulting-voice.md). 핵심 판단 · 경영진 요약 · 인사이트 머리 · 근거 · 함의 · 실행 과제 이름 · 후속 검증 과제는 고른 후보(about)와 할 일의 대상(target)에서 만든다. 해석 문장은 검토 기록이고, 후보가 없는 메시지(total)와 측정 지표 · 확대 · 중단 조건만 어휘를 바꿔 화면에 나간다.",
         f"- 해석 글자 수 합은 {G.TEXT_BUDGET}자까지다. 할 일의 `target` 은 자리 이름 그대로 또는 «{UPPER}» · «{DIRECT}».", ""]
    if D["hold"]:
        L.insert(-1, "- **요청한 수만큼 돌아온 호출이 있다.** 모든 값은 받은 경로 기준이다 — «닿지 않는다 · 넘어가지 않는다 · 다 봤다»를 쓰지 않는다.")
    L += ["## 여정 전체(맥락 — 숫자 칩으로 나간다)",
          f"- 진행 경로 T_BASE {v('T_BASE')} · 경쟁 먼저 T_COMP {v('T_COMP')}(T_COMP_PCT {v('T_COMP_PCT')}% · 브랜드에 닿은 경로 대비 T_COMP_BR {v('T_COMP_BR')}%)"
          + (f" · 자사 먼저 T_MY {v('T_MY')}(T_MY_PCT {v('T_MY_PCT')}% · T_MY_BR {v('T_MY_BR')}%)" if D["my"] else ""),
          f"- 브랜드 없이 끝남 T_NB {v('T_NB')}(T_NB_PCT {v('T_NB_PCT')}%) · 브랜드 비교 검색 T_VS {v('T_VS')} · 사전 밖 비중 T_UNM {v('T_UNM')}% · 브랜드 후보 T_CAND {v('T_CAND')}",
          "- 경쟁 브랜드별 처음 닿은 경로: " + (" · ".join(f"{b['name']} {b['code']}_N {b['paths']}" for b in D["brands"]) or "없음"),
          f"- 이음: 경쟁으로 바로 넘어간 이음 L_ALL {v('L_ALL')} · 그중 분석 키워드 바로 다음 D_COMP {v('D_COMP')}"
          + (f" · 분석 키워드 바로 다음 자사 D_MY {v('D_MY')} · 자사 검색 바로 다음 경쟁 SW_N {v('SW_N')}" if D["my"] else ""),
          "", f"## {LOWER}(주인공)", "| 코드 | 검색 | 종류 | 경유 경로 | 자사 먼저 | 경쟁 먼저 | 비교 | 브랜드 없이 끝남 | 가장 많은 경쟁 | 월 검색량 | 근거 강도 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for p in P:
        h = p["raw"]
        by = h.get("competitor_by_brand") or {}
        L.append(f"| {p['code']} | {p['name']} | {CLASS_KO.get(h['node_class'])} | {p['n']} | {'—' if p['mine'] else h['my_paths']} | {h['competitor_paths']} | {h['vs_paths']} | {h['no_brand_paths']} | "
                 f"{' · '.join(f'{b} {n}' for b, n in by.items()) or '—'} | {'—' if h['volume_lo'] is None else f'{h['volume_lo']:,}~{h['volume_hi']:,}'} | "
                 f"{p['strength']}{' (' + p['why_weak'] + ')' if p['why_weak'] else ''} |")
    L += ["", "자리마다 쓸 수 있는 사실 ID: `P1_N` · `P1_COMP` · `P1_COMP_OF` · `P1_MY` · `P1_MY_OF` · `P1_NB` · `P1_NB_OF` · `P1_VS` · `P1_VOL_LO` · `P1_VOL_HI` (있는 것만 — `facts.json`). "
          "검색어에 숫자가 있으면 이름도 사실로 부른다(`…_NAME`). `…_COMP_PCT` 는 경유 경로가 작으면 문장에 쓰지 못한다.",
          "", f"## 여정 전체와 다르게 움직이는 자리 후보 [가정: 경쟁 먼저 몫 {LEAK_PP:g}%p 이상 큼 · 자사 먼저 몫 {HOLD_PP:g}%p 이상 큼 · 브랜드 없이 끝난 몫 {NOBRAND_PP:g}%p 이상 크고 {NOBRAND_MIN}개 이상 · "
          f"자사 검색 뒤 경쟁 검색 1개 이상 · 경쟁으로 바로 넘어간 이음의 {DIRECT_SHARE:.0%} 이상이 분석 키워드 바로 다음]"]
    L += [f"- **{k['id']}** {k['name']} — {KIND_LABEL[k['kind']]}: {k['text']} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "") for k in D["cands"]] \
        or ["- 후보 없음 — 자리들이 여정 전체와 같이 움직인다. 메시지는 여정 전체 기준으로 쓰고 그 사실을 적는다."]
    L += ["", "## 경쟁 브랜드로 바로 넘어간 이음(받침)"]
    L += [f"- {EDGE_KO[e['edge_type']]}: {e['from_example']} → {e['to_example']}({e['to_brand']}) · 경로 {e['path_count']}" for e in D["leak_edges"][:12]] or ["- 없음"]
    if R["candidates"]:
        L += ["", "## 사전에 없는 브랜드 후보(사람이 브랜드인지 본다)"] + [f"- {c['token']} · 예: {c['examples']}" for c in R["candidates"][:10]]
    (out / "brief.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "candidates.json").write_text(json.dumps(D["cands"], ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = {"lede": "결론 한 문장 · 어느 자리에서 경쟁 브랜드에 먼저 닿고 어디부터 손대야 합니까(근거 강도가 모두 낮으면 가설로)",
           "headings": {"summary": "핵심 그림이 말하는 결론 한 줄(답 문장과 다르게 · 줄표 없이)"},
           "support": ["답을 받치는 사실 2~3줄 · 숫자 칩(여정 전체 몫)과 겹치지 않게 자리 사실로 · 합쇼체"],
           "messages": [{"about": ["K1"], "head": "결론 한 줄(합쇼체)", "points": ["사실 2~4줄 · {{P1_COMP_OF}} 처럼 · 합쇼체"], "so_what": "그래서 무엇을 뜻합니까 (가설)"},
                        {"about": ["total"], "head": "(후보가 없을 때만) 여정 전체 기준 메시지", "points": ["…", "…"], "so_what": "… (해석)"}],
           "implication": {"html": "먼저 검토할 방향 · …을 권합니다", "unreviewed": ["콘텐츠 · 광고 비용", "사내 유입 · 전환"]},
           "actions": [{"id": "A1", "title": "할 일 한 줄(명사형 · 무엇을 바꾸는지 · 날짜 없이 · 먼저 할 일부터)", "target": f"자리 이름 또는 {UPPER} 또는 {DIRECT}", "why": "근거 한 줄(명사형)",
                        "metric": "무엇으로 잴까(사내 지표 이름)", "expand": "확대 조건(사내 지표가 파일럿 전 값과 견줘 어느 수준이면)", "stop": "중단 조건(같은 지표 기준)"}],
           "risks": ["(선택) 이 분석만의 위험 · 공통 위험은 스크립트가 붙인다 · 합쇼체"],
           "next_questions": [{"q": "(선택) 결론을 바꿀 판단 질문 하나(32자 이하 · 물음표 · 핵심어 **굵게** · 합쇼체)", "how": "알아보는 방법", "cost": "추가 비용",
                               "branches": [{"if": "결과 1", "then": "이어질 행동"}, {"if": "결과 2", "then": "이어질 행동"}]}]}
    (out / "analysis.template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"해석 입력 → {out / 'brief.md'} · 사실 {len(f)}개 · 자리 {len(P)}개 · 다르게 움직이는 자리 후보 {len(D['cands'])}개 → candidates.json · 작성 틀 → analysis.template.json")
    return 0



def screen_lines(an, D):
    """검토 과제에 싣는 화면 문안 — assemble 과 같은 함수(consulting_copy)로 만든 문장을 사실 값으로 채워 그대로 보인다."""
    import render_report as RR
    errs, strength = check_all(an, D)
    if errs:
        return [f"- (해석 파일이 게이트를 통과하지 않아 화면 문안을 만들지 못했다 · {len(errs)}건)"]
    cc = consulting_copy(an, D, strength)
    t = lambda x: RR.plain(str(x), D["facts"])
    L = [f"- 핵심 판단: {t(cc['thesis']['text'])} [{cc['thesis']['tag']}]"]
    if cc["slide"]:
        L.append(f"- 슬라이드 제목: {t(cc['slide'])}")
    for k, lab in (("situation", "현황"), ("action", "우선 실행 과제"), ("risks", "핵심 리스크")):
        L += [f"- 경영진 요약 · {lab}: {t(x)}" for x in cc["exec"][k]]
    L.append(f"- 첫 결론: {t(cc['lede'])}")
    L += [f"- 받치는 사실: {t(x)}" for x in cc["support"]]
    for m in cc["messages"]:
        L.append(f"- {m['id']} 머리: {t(m['head'])}")
        L += [f"  - 근거: {t(x)}" for x in m["points"]]
        L.append(f"  - 함의: {t(m['so_what'])}" + (f" · 단서: {t(m['note'])}" if m.get("note") else ""))
    L.append(f"- 시사점: {t(cc['impl'])}")
    for x in cc["tasks"]:
        L.append(f"- 과제 {x['id']} {t(x['title'])} · {x['owner']} · 이유: {t(x['why'])} · 지표: {t(x['metric'])} · {t(x['rule'])}")
    L += [f"- 실행 순서: {t(x)}" for x in cc["steps"]]
    for q in cc["questions"]:
        L.append(f"- 후속 질문: {q['q']} · 방법: {t(q.get('how') or '')} · " + " / ".join(f"{b['if']} → {b['then']}" for b in q.get("branches") or []))
    return L


# ───────────────────────── 검토 과제
def cmd_review_task(a):
    R = load(a.result)
    D = prepare(R)
    out = pathlib.Path(a.result).resolve().parent
    sections = [
        ("여정 전체와 다르게 움직이는 자리 후보(스크립트 계산)",
         [f"- {k['id']} {k['name']}: {KIND_LABEL[k['kind']]} · 근거 강도 {k['strength']}" + (f" ({k['why_weak']})" if k["why_weak"] else "") for k in D["cands"]] or ["- 없음"]),
        ("자료의 조건",
         [f"- 진행 경로 {D['base']}개 · {'요청한 수만큼 돌아온 호출이 있다(받은 경로 밖은 미관측 · 부재 판정 보류)' if D['hold'] else '요청한 수보다 적게 돌아왔다'}",
          f"- 경유 경로가 {SMALL}개 미만인 자리는 비율로 쓰지 않는다(«몇 개 중 몇 개»로만)",
          "- 같은 세션 안 이웃 검색의 집계다. 한 사람의 여정 · 구매 · 시점 변화는 이 자료에 없다",
          f"- 자사: {D['my'] or '없음(경쟁 지형)'} · 경쟁: {', '.join(R['competitors'])} · 사전에 없는 브랜드 후보: {', '.join(c['token'] for c in R['candidates']) or '없음'}"]),
        (f"{LOWER}별 경로 수(자리 · 종류 · 경유 경로 · 자사 먼저 · 경쟁 먼저 · 비교 검색 · 브랜드 없이 끝남 · 경쟁 브랜드별)",
         [f"- {p['code']} {p['name']} · {CLASS_KO.get(p['raw']['node_class'])} · {p['n']} · {'해당 없음' if p['mine'] else p['raw']['my_paths']} · {p['raw']['competitor_paths']} · "
          f"{p['raw']['vs_paths']} · {p['raw']['no_brand_paths']} · {' · '.join(f'{b} {n}' for b, n in (p['raw'].get('competitor_by_brand') or {}).items()) or '없음'}" for p in D["P"]]),
        ("경쟁 브랜드로 바로 넘어간 이음(앞 검색 → 다음 검색 · 경로 수)",
         [f"- {EDGE_KO[e['edge_type']]}: {e['from_example']} → {e['to_example']}({e['to_brand']}) · {e['path_count']}" for e in D["leak_edges"][:12]] or ["- 없음"]),
        ("검색 순서 맵의 가지(분석 키워드 뒤 · 처음 닿은 브랜드에서 끊음)", flow_lines(R))]
    sections.append(("화면에 나갈 문안(assemble 이 해석 파일에서 만든 문장 · 숫자는 사실 값으로 채움 · 이 문장도 판정 대상)",
                     screen_lines(load(a.analysis), D)))
    f = G.write_review_task(out, a.analysis, title=f"{item_name(a, R)} 검색 여정에서 경쟁 브랜드로 이탈하는 지점 한 장의 해석",
                            crit=G.criteria(UPPER, LOWER, EXTRA_CRITERIA), facts=D["facts"], sections=sections)
    print(f"검토 과제 → {f} · 쓰지 않은 검토자에게 넘긴다. 판정은 `build_leak_report.py review … --verdict PASS|REVISE --by <검토자>` 로 기록")
    return 0


# ───────────────────────── assemble
def cmd_assemble(a):
    R = load(a.result)
    D = prepare(R)
    an = load(a.analysis)
    errs, strength = check_all(an, D)
    if errs:
        print("✗ 해석(analysis.json)을 고친 뒤 다시 조립한다:\n" + "\n".join(f"  - {e}" for e in errs), file=sys.stderr)
        return 1
    out_dir = pathlib.Path(a.result).resolve().parent
    rv = G.review_state(out_dir, a.analysis)
    passed = bool(rv and rv["verdict"] == "PASS")
    if a.require_review and not passed:
        print("✗ 쓰지 않은 검토자의 PASS 기록이 없다(해석을 고쳤으면 다시 검토받는다) — `review-task` → 검토 → `review`", file=sys.stderr)
        return 1
    facts, P, hold, my = D["facts"], D["P"], D["hold"], D["my"]
    # 리포트 사실 목록에는 작은 지점의 비율을 싣지 않는다(«몇 개 중 몇 개»만 · 게이트용 사실은 facts.json 에 남는다)
    shown_facts = {k: v for k, v in facts.items()
                   if not (re.fullmatch(r"P\d+_COMP_PCT", k) and (v.get("small_base") or SMALL) < SMALL)}
    pname = {p["name"]: p for p in P}
    cc = consulting_copy(an, D, strength)
    messages = cc["messages"]
    tasks, marks = [], []
    for x, t in zip(an["actions"], cc["tasks"]):
        p = pname.get(x["target"])
        if p:
            marks.append((p["raw"]["canonical"], x["id"]))
        tasks.append({"id": t["id"], "title": t["title"], "owner": t["owner"], "why": t["why"],
                      "keywords": [p["name"]] if p and not has_digit(p["name"]) else [],
                      "kpi": {"metric": t["metric"], "rule": t["rule"]}})
    first = tasks[0]
    flow = flow_chart(R, marks)
    tps = tps_ko(R)
    tot = R["totals"]
    seeds_txt = " · ".join(f"«{s}»" for s in R["seeds"])
    boundary = (f"분석 키워드 {seeds_txt} 이후 같은 세션에서 이어진 검색 경로 {ref_('T_USED')}를 조회했습니다. "
                "각 경로는 처음 검색된 브랜드 기준으로 집계했습니다. "
                f"비율의 분모는 분석 키워드 이후 검색이 한 번 이상 이어진 경로 {ref_('T_BASE')}입니다. "
                "개인 단위 여정, 구매, 이후 행동, 조회 표본 밖 경로, 시점 변화는 이 데이터로 확인할 수 없습니다.")
    if R.get("brand_seed"):
        boundary += " 브랜드에서 출발한 표본이며 카테고리 진입 경로가 아닙니다."
    boundary += G.draft_note(rv)
    sub = f"{'자사 ' + my if my else '경쟁 지형'} · 경쟁 {', '.join(R['competitors'])}"
    if a.subtitle_note:
        sub = f"{a.subtitle_note} · {sub}"
    kpi_label = {"T_COMP_PCT": "경쟁 브랜드 선점 비율", "T_MY_PCT": "자사 선점 비율", "T_NB_PCT": "브랜드 미도달 비율",
                 "T_COMP": "경쟁 브랜드 선점 경로", "T_MY": "자사 선점 경로", "T_NB": "브랜드 미도달 경로", "T_BASE": "분석 경로 수"}
    vol_calls = [c for c in R["calls"] if c.get("tool") == "keyword_info"]
    missing = sum(c.get("missing") or 0 for c in vol_calls)
    summary = [flow, D["pbar"]] + messages + [
        {"type": "implication", "html": cc["impl"], "unreviewed": [voice(x) for x in an["implication"].get("unreviewed") or []]},
        {"type": "tasks", "items": tasks},
        {"type": "risks", "items": D["risks"] + [voice(x) for x in an.get("risks") or [] if str(x).strip()]},
        {"type": "next", "steps": cc["steps"], "questions": cc["questions"]}]
    import render_report as RR                       # 표 칸은 사실 지점을 바꾸지 않는다 — 같은 표기로 채워 넣는다
    cell = lambda t: RR.plain(t, facts)
    rules = [("분석 범위", "분석 키워드가 처음 나온 검색부터 이후 검색까지 분석했습니다. 그 이전 검색은 유입 단계로 보고 제외했습니다."),
             ("집계 기준 (첫 브랜드 기준)", "각 검색 경로는 분석 키워드 다음에 처음 검색된 브랜드 기준으로 집계했습니다(첫 브랜드 기준 집계)."),
             ("제외 경로", f"분석 키워드가 없는 경로 {ref_('T_OFF')}와 분석 키워드에서 끝난 경로 {ref_('T_TERM')}는 비율 계산에서 제외했습니다. "
                          f"표기만 다른 연결 {ref_('T_LOOP')}은 연결 집계에서 제외했습니다."),
             ("지점 판정 기준 (가정)", f"경로 {ref_('T_MINP')} 이상인 지점만 판정합니다. "
                                     f"자사 선점과 경쟁 선점을 더한 경로가 경유 경로의 {ref_('TH_G1')} 미만이면 «브랜드 미도달 위주»입니다. "
                                     f"이 기준 이상인 지점은 자사 선점 또는 경쟁 선점 한쪽이 둘을 더한 경로의 {ref_('TH_G2')} 이상이면 «우세»입니다(브랜드 비교 검색 경로 제외). "
                                     "나머지는 «경합»입니다."),
             ("이탈 지점 후보 기준 (가정)", "아래 다섯 가지 중 하나에 해당하면 후보로 올립니다."),
             ("후보 기준 1", f"경쟁 브랜드 선점 비율이 전체보다 {ref_('TH_LEAK')} 이상 높습니다."),
             ("후보 기준 2", f"자사 선점 비율이 전체보다 {ref_('TH_HOLD')} 이상 높습니다."),
             ("후보 기준 3", f"브랜드 미도달 비율이 전체보다 {ref_('TH_NB')} 이상 높고 브랜드 미도달 경로가 {ref_('TH_NBMIN')} 이상입니다."),
             ("후보 기준 4", "자사 검색 직후 경쟁 브랜드 검색이 나옵니다."),
             ("후보 기준 5", f"경쟁 브랜드 직행 연결의 {ref_('TH_DIRECT')} 이상이 분석 키워드 직후에 나옵니다."),
             ("근거 강도", f"경로가 {ref_('TH_SMALL')} 미만인 지점은 근거 강도를 «낮음»으로 두고 비율을 표기하지 않습니다."),
             ("작성 분담", "후보 선정과 인사이트 문안은 스크립트가 계산했고, 메시지 대상과 실행 과제는 분석가가 해석해 정했습니다."),
             ("사용 크레딧", f"이번 분석에 {ref_('T_COST')}을 사용했습니다.")]
    rule_tbl = {"type": "table", "caption": "분석 기준",
                "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "기준"}],
                "rows": [{"k": k, "v": cell(v)} for k, v in rules]}
    review_tbl = G.review_table(rv)                  # 검토 기록 메모도 화면 어휘로(1:1 대응 · 판정 · 지문은 그대로)
    review_tbl["rows"] = [{**r_, "v": voice(r_["v"]) if r_.get("k") == "메모" else r_["v"]} for r_ in review_tbl["rows"]]
    report = {
        "meta": {"title": f"{item_name(a, R)} 검색 경로에서 경쟁 브랜드로 이탈하는 지점", "subtitle": sub,
                 "skill": "find-journey-leaks", "version": skill_version(), "layout": "consulting",
                 "unit": "검색 여정", "exhibit_level": LOWER, "review": rv["verdict"] if rv else "none",
                 **({"slide_title": cc["slide"]} if cc["slide"] else {}), **({"focus": cc["focus"]} if cc["focus"] else {})},
        "thesis": cc["thesis"],
        "exec_summary": cc["exec"],
        "kpis": [{"fact": k, "label": kpi_label[k]} for k in D["kpi_ids"]] + [{"fact": "T_PTS", "label": "분석한 이탈 지점 수"}],
        "support": cc["support"],
        "boundary": boundary,
        "lede_html": f"{cc['lede']}<br><b>먼저 할 일</b> {first['id']} · {first['title']}",
        "scope": {"collected_at": R["queried_at"] or "미기재", "latest_month": "조회 시점의 최근 월(월 단위 집계 · 기준월 미표기)",
                  "gl": R["gl"], "selection": f"분석 키워드 {seeds_txt} · 키워드별 조회 한도 {'개 · '.join(map(str, tot['limits']))}개"
                  if len(set(tot["limits"])) > 1 else f"분석 키워드 {seeds_txt} · 키워드별 조회 한도 {tot['limits'][0] if tot['limits'] else '미기재'}개",
                  "missing": f"검색량 미반환 검색어 {missing}개 · 검색량은 자주 경유하는 검색어만 조회(흐름도 «검색량 없음»은 미조회 포함)",
                  "excluded": "분석 키워드가 없거나 분석 키워드에서 끝난 경로(비율 계산 제외) · 표기만 다른 중복 연결 · 더 큰 조회로 대체된 이전 조회",
                  "windows": {"비교": "없음(단일 시점 분석)"}},
        "facts": shown_facts,
        "provenance": {"calls": [{"id": c["id"], "step": step_ko(c), "at": c.get("at"), "tool": c["tool"],
                                  "params": params_ko(c, R["gl"]), "purpose": c.get("purpose") or PURPOSE_KO.get(c.get("role"), c.get("role")),
                                  "returned": c.get("returned"), "cost": c.get("cost") or 0, "raw": c.get("raw") or "-",
                                  "data_through": None, "status": c.get("status") or "ok",
                                  **({"reused_from": c["reused_from"]} if c.get("reused_from") else {})} for c in R["calls"]],
                       "currency": "크레딧", **({"estimate": a.estimate} if a.estimate is not None else {})},
        "sections": [
            {"kind": "summary", "title": voice(an["headings"]["summary"]), "blocks": summary},
            {"kind": "structure", "title": "선점 브랜드 · 지점별 표 · 경쟁 브랜드 직행 연결", "fold": True,
             "blocks": [D["bar"], D["point_tbl"], D["edge_tbl"]] + ([D["k_tbl"]] if D["cands"] else [])},
            {"kind": "appendix", "title": "분석 기준 · 검토 기록 · 검색 종류 · 사전 후보 · 호출 기록", "fold": True,
             "blocks": [rule_tbl, review_tbl, D["cls_tbl"], D["cand_tbl"]]},
        ],
    }
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report.json → {a.out} · 사실 {len(facts)} · 메시지 {len(messages)} · 할 일 {len(tasks)} · 호출 {len(R['calls'])} · "
          f"독립 검토 {'통과' if passed else '기록 없음(초안 표시)' if not rv else rv['verdict']}")
    print(f"다음: python3 scripts/render_report.py {a.out} -o report.html")
    return 0


def main():
    utf8_console()
    ap = argparse.ArgumentParser(description="누수 결과 + 해석 → report.json · 컨설팅 한 장 (0크레딧)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, analysis=False):
        p.add_argument("result", help="journey_leaks.py 가 쓴 leak_result_{category}.json")
        p.add_argument("--label", default="", help="제목에 쓸 품목 이름(사람이 읽는 말 · 예: 러닝화) — 없으면 파일 식별자(category)가 제목에 나온다")
        if analysis:
            p.add_argument("--analysis", required=True)
        return p
    common(sub.add_parser("brief", help="해석 입력 · 사실 · 후보 · 작성 틀"))
    G.add_review_args(sub, common)
    p = common(sub.add_parser("assemble", help="해석 검사 + report.json"), True)
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--estimate", type=float, default=None, help="호출 전 견적(leak_plan.csv 누적 계획)")
    p.add_argument("--subtitle-note", default="", help="부제 앞에 붙일 표시(예: «실측 예시 · 조회일 2026-12-08 · 자사 · 경쟁 설정은 예시»)")
    p.add_argument("--require-review", action="store_true", help="쓰지 않은 검토자의 PASS 기록이 없으면 조립하지 않는다")
    a = ap.parse_args()
    return {"brief": cmd_brief, "review-task": cmd_review_task, "review": G.cmd_review, "review-cycle": G.cmd_review_cycle,
            "assemble": cmd_assemble}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
