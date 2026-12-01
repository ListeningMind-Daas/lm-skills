#!/usr/bin/env python3
"""저장 계산 결과(leak_result_{category}.json) → report.json — 컨설팅 한 장 (이 스킬 고유 · 0크레딧).

숫자는 전부 결과 파일에서 사실 목록(facts)으로 옮기고 문구에는 {{ID}}로만 쓴다. 호출 기록(provenance.calls)은
결과 파일에 실린 호출 원장(calls.jsonl)에서 만든다 — 손으로 적지 않는다. 문구는 값에서 고르는 틀 문장이며
(비교 · 방향어는 값으로 정한다), 에이전트가 해석을 덧붙이려면 --notes 로 넘긴다 — 모든 메모는 «[추정]»으로
시작해야 하고 숫자는 {{ID}}로만 쓴다(렌더러가 검사).

    python3 scripts/build_leak_report.py out/leak_result_running-shoes-kr.json -o report.json [--notes notes.json]
    python3 scripts/render_report.py report.json -o report.html

한 장(meta.layout consulting · 요약 섹션): 답(결론 + 먼저 할 일) → 검색 순서 맵(flow) → 메시지 2~4 → 의미 → 권고 →
위험 · 다음. 처음 닿은 브랜드 막대 · 이음 표 · 다음 검색별 몫 표 · 판단 기준 카드 · 정의는 접힌 받침 자료다.

--notes 형식: {"D1.interpretation": "[추정] …", "A1.hypothesis": "[추정] …"}  (카드 ID.필드 → 문구 교체)
--example  견본용 — 부제에 «합성 픽스처 예시» 표시를 붙인다(assets/report.example.json 을 만들 때만)
"""
import argparse, json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from leak_lib import utf8_console  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
GROUP_KO = {"leaking": "경쟁 우세", "contested": "경합", "winning": "자사 우세", "uncaptured": "브랜드 미도달",
            "brand_reached": "브랜드 도달(자사 미지정)", "my_node": "자사 검색", "low_evidence": "근거 부족"}
CLASS_KO = {"seed": "분석 키워드", "my_brand": "자사", "competitor": "경쟁 브랜드", "brand_vs": "브랜드 비교",
            "generic": "일반", "comparison": "순위 · 비교", "community": "커뮤니티", "channel": "판매 채널", "unmatched": "사전 밖"}
EDGE_KO = {"leak": "일반 검색 → 경쟁", "switch": "자사 → 경쟁"}
# 다음 검색 종류별 «그래서» — 원인이 아니라 검토할 가설이다
SO_WHAT_BY_CLASS = {
    "comparison": "순위 · 비교 검색 뒤의 선택 근거를 경쟁 브랜드가 먼저 채우고 있을 수 있다 — 이 자리의 비교 정보가 방어 대상이다 (가설)",
    "channel": "판매 채널 검색 뒤 진열 · 추천 칸에서 경쟁 브랜드가 먼저 보일 수 있다 — 채널 안 노출이 방어 대상이다 (가설)",
    "community": "커뮤니티 검색 뒤 후기 · 추천 글에서 경쟁 브랜드가 먼저 언급될 수 있다 — 후기 접점이 방어 대상이다 (가설)",
}
SO_WHAT_DEFAULT = "이 조건 검색 뒤에 보이는 제품 정보에서 경쟁 브랜드가 먼저 잡힐 수 있다 — 이 조건에 맞춘 자사 정보가 방어 대상이다 (가설)"
GROUP_COLOR = {"my": "1 자사", "comp": "2 경쟁", "vs": "3 비교"}     # 렌더러는 group 이름 순으로 색을 준다 — 자사 · 경쟁 · 비교 순 고정
STEP_KO = {"시드 확인": "분석 키워드 확인", "노드 볼륨": "검색어 검색량"}
PURPOSE_KO = {"seed_volume": "분석 키워드가 실제 검색인지 확인", "pilot": "작은 요청으로 비용 가늠(파일럿)",
              "main": "분석 키워드 뒤 검색 경로 받기", "node_volume": "자주 지나는 검색어의 검색량"}
STAGES = ["분석 키워드", "바로 다음 검색", "두 번째 검색", "세 번째 이후"]


class Facts:
    def __init__(self, src):
        self.f, self.n, self.k, self.src = {}, 0, 0, src

    def add(self, value, unit, label, calc, src=None, signed=False):
        self.n += 1
        fid = f"F{self.n}"
        self.f[fid] = {"value": value, "unit": unit, "label": label, "source": src or self.src, "calc": calc,
                       **({"signed": True} if signed else {})}
        return fid

    def ref(self, *a, **k):
        return "{{" + self.add(*a, **k) + "}}"

    def kw(self, text):
        """검색어 표기에 숫자가 있으면(예: 모델 번호) 사실로 등록해 부른다 — 문구에 날숫자가 남지 않게."""
        if re.search(r"\d", str(text)):
            self.k += 1
            fid = f"K{self.k}"
            self.f[fid] = {"value": str(text), "unit": "", "label": "[실제 데이터]", "source": self.src,
                           "calc": "path_finder 응답의 검색어 표기"}
            return "«{{" + fid + "}}»"
        return f"«{text}»"


def pct(v):
    return None if v is None else round(v * 100, 1)


def fid(ref):
    return ref[2:-2]


def skill_version():
    md = ROOT / "SKILL.md"
    m = re.search(r'^\s*version:\s*"?([\w.]+)"?', md.read_text(encoding="utf-8"), re.M) if md.is_file() else None
    return m.group(1) if m else "미기재"


def plain_kw(text):
    """칩 · 제목처럼 사실 치환을 하지 않는 칸에 쓸 검색어 — 숫자가 있으면 그대로 두지 않는다."""
    return None if re.search(r"\d", str(text)) else str(text)


def flow_chart(R, marks_for, takeaway):
    """journey_leaks.py 의 flow(처음 닿은 브랜드까지 접은 나무) → 공통 렌더러 chart: flow."""
    root = R["flow"]["root"]
    nodes = []
    depth_max = [0]

    def add(n, parent, depth):
        i = f"n{len(nodes)}"
        nd = {"id": i, "stage": depth, "label": n["label"], "value": n.get("volume_lo"), "count": n["count"]}
        if parent:
            nd["parent"] = parent
        notes = []
        if n.get("outcome") in GROUP_COLOR:
            nd["group"] = GROUP_COLOR[n["outcome"]]
            notes.append({"my": "자사", "comp": "경쟁", "vs": "비교"}[n["outcome"]])
        elif n.get("outcome") == "none":
            notes.append("브랜드 없음")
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
    for key, text, group in marks_for:
        at = max((x for x in walk(root) if x.get("key") == key and x is not root), key=lambda x: x["count"], default=None)
        if at:
            marks.append({"node": at["_id"], "text": text, "group": group})
    for x in walk(root):
        x.pop("_id", None)
    tps = ", ".join(R["time_points"])
    return {"type": "chart", "chart": "flow",
            "meta": {"title": "분석 키워드 뒤 검색 순서 — 어디서 어느 브랜드에 먼저 닿나",
                     "takeaway": takeaway,
                     "period": f"경로 time_point {tps} 스냅샷 · 조회일 {R['queried_at'] or '미기재'} · 검색량 최근 3개월 평균",
                     "unit": "선 굵기 = 경로 수(개) · 상자 = 월 검색량(건 · 표기 묶음 하한)",
                     "method": "분석 키워드 뒤 경로를 처음 닿은 브랜드에서 끊어 앞부분이 같은 경로끼리 합쳤다. 브랜드에 닿지 않은 경로는 «브랜드 없이 끝남». "
                               f"세 걸음이 넘는 경로는 가운데를 접고(중간 생략), 단계마다 상위 {R['flow'].get('keep', 4)}개만 그린다(나머지는 «그 밖 검색»)",
                     "source": "path_finder · keyword_info 원본 응답",
                     "limits": "받은 경로 기준 · 같은 세션 안 이웃 검색의 집계이며 한 사람의 여정 · 구매가 아니다 · 색은 처음 닿은 브랜드(자사 · 경쟁 · 비교), 회색은 브랜드 아님"},
            "data": {"stages": STAGES[: depth_max[0] + 1], "value_label": "월", "value_unit": "건", "count_label": "경로",
                     "nodes": nodes, "marks": marks}}


def main():
    utf8_console()
    ap = argparse.ArgumentParser(description="누수 결과 → report.json · 컨설팅 한 장 (0크레딧)")
    ap.add_argument("result", help="journey_leaks.py 가 쓴 leak_result_{category}.json")
    ap.add_argument("-o", "--out", default="report.json")
    ap.add_argument("--notes", help="에이전트 해석 메모 JSON — 값은 «[추정]»으로 시작")
    ap.add_argument("--estimate", type=float, default=None, help="호출 전 견적(leak_plan.csv 누적 계획)")
    ap.add_argument("--example", action="store_true", help="견본용 — 부제에 합성 픽스처 표시")
    a = ap.parse_args()

    R = json.loads(pathlib.Path(a.result).read_text(encoding="utf-8"))
    if "flow" not in R:
        sys.exit("결과 JSON 에 flow(검색 순서 맵 재료)가 없다 — 이 판의 journey_leaks.py 로 다시 집계한다(0크레딧)")
    tot = R["totals"]
    used_ids = R.get("analysis_call_ids") or [c["id"] for c in R["calls"] if c.get("tool") == "path_finder"]
    src = "·".join(used_ids) or "C1"
    F = Facts(src)
    hold = R.get("verdict_hold")
    my = R.get("my_brand")
    allrows = [s for s in R["share"] if s["seed"] == "전체"]
    comp_rows = [s for s in allrows if s["outcome"] == "competitor"]
    comp_paths = sum(s["paths"] for s in comp_rows)
    my_row = next((s for s in allrows if s["outcome"] == "my_brand"), None)
    my_paths = my_row["paths"] if my_row else 0
    nb = next(s for s in allrows if s["outcome"] == "no_brand")
    vs_paths = sum(s["paths"] for s in allrows if s["outcome"] == "brand_vs")
    base, branded = nb["base_paths"], nb["branded_paths"]
    seeds_txt = " · ".join(F.kw(s) for s in R["seeds"])
    got = "받은 경로 기준(요청한 수만큼 돌아온 호출이 있어 그 밖 경로는 보지 못했다)" if hold else "받은 경로 기준"

    # ── 사실 목록 (값은 결과 JSON 에서만)
    f_base = F.ref(base, "개", "[실제 데이터]", "진행 경로 — 분석 키워드 뒤에 한 걸음 이상 이어진 경로 (분석 키워드가 없거나 끝인 경로 제외)")
    f_comp = F.ref(comp_paths, "개", "[추정]", "분석 키워드 다음 처음 닿은 브랜드가 경쟁 브랜드인 경로 (규칙 분류)")
    f_comp_all = F.ref(pct(comp_paths / base) if base else None, "%", "[추정]", "경쟁 먼저 ÷ 진행 경로 (브랜드 없이 끝난 경로 포함 분모)")
    f_comp_br = F.ref(pct(comp_paths / branded) if branded else None, "%", "[추정]", "경쟁 먼저 ÷ 브랜드에 닿은 경로")
    f_nb = F.ref(nb["paths"], "개", "[추정]", "받은 경로 안에서 어떤 등록 브랜드에도 닿지 않은 진행 경로")
    f_nb_all = F.ref(pct(nb["share_all_paths"]), "%", "[추정]", "브랜드 없이 끝난 경로 ÷ 진행 경로")
    f_vs = F.ref(vs_paths, "개", "[추정]", "처음 닿은 검색이 두 브랜드 이상을 함께 쓴 비교 검색인 경로 — 어느 쪽에도 넣지 않음")
    if my_row:
        f_my = F.ref(my_paths, "개", "[추정]", "분석 키워드 다음 처음 닿은 브랜드가 자사인 경로")
        f_my_all = F.ref(pct(my_row["share_all_paths"]), "%", "[추정]", "자사 먼저 ÷ 진행 경로")
        f_my_br = F.ref(pct(my_row["share_branded_paths"]), "%", "[추정]", "자사 먼저 ÷ 브랜드에 닿은 경로")
    top_n = max((s["paths"] for s in comp_rows), default=0)
    top_names = [s["brand"] for s in comp_rows if s["paths"] == top_n and top_n > 0]
    f_top = F.ref(top_n, "개", "[추정]", "경쟁 브랜드 하나로 보면 가장 많이 먼저 닿은 경로 수")
    f_used = F.ref(tot["used_paths"], "개", "[실제 데이터]", "분석에 쓴 호출의 2걸음 이상 경로")
    f_trunc = F.ref(tot["truncated_calls"], "건", "[실제 데이터]", "돌아온 경로 수가 요청한 수에 닿은 분석 호출")
    f_off = F.ref(tot["off_seed"], "개", "[데이터 공백]", "분석 키워드가 없는 경로 — 분모 제외")
    f_term = F.ref(tot["seed_terminal"], "개", "[데이터 공백]", "분석 키워드가 경로 끝 — 뒤 검색 없음 · 분모 제외")
    f_loop = F.ref(tot["variant_loops"], "건", "[실제 데이터]", "표기만 다른 같은 검색이 붙은 이음 — 이음 집계에서 제외")
    f_unm = F.ref(pct(tot["unmatched_share_of_appearances"]), "%", "[추정]", "진행 경로에 나온 검색 중 사전에 걸리지 않은 비중")
    f_cand = F.ref(len(R["candidates"]), "개", "[추정]", "브랜드가 아닌 검색에서 반복되는 미등록 말 (브랜드 후보)")
    f_cost = F.ref(R["cost_total"], "크레딧", "[실제 데이터]", "원장 cost 합 = cost_detail.total_cost 합", src="·".join(c["id"] for c in R["calls"]))
    f_minp = F.ref(R["min_paths"], "개", "[가정]", "다음 검색 몫을 판정하는 최소 경로 수 (--min-paths)", src="leak_dict · 실행 인자")
    f_g1 = F.ref(10.0, "%", "[가정]", "브랜드 미도달 임계 — (자사 + 경쟁) ÷ 그 검색을 지난 경로", src="journey_leaks.py 규칙")
    f_g2 = F.ref(70.0, "%", "[가정]", "우세 임계 — 한쪽 ÷ 브랜드에 닿은 경로", src="journey_leaks.py 규칙")

    # 가장 많이 경쟁으로 넘어간 다음 검색 (분석 키워드 · 브랜드 검색 제외 · 최소 경로 이상) — 기준은 경쟁 먼저 경로 수
    cand_hubs = [h for h in R["hubs"] if h["group"] not in ("my_node", "low_evidence") and h["competitor_paths"] > 0]
    hub_max = max((h["competitor_paths"] for h in cand_hubs), default=0)
    # 근거 부족(최소 경로 미만)으로 뺀 검색이 더 많이 넘어갔으면 «가장 많다»의 범위를 밝힌다
    scoped = any(h["group"] == "low_evidence" and h["competitor_paths"] > hub_max for h in R["hubs"])
    tied = [h for h in cand_hubs if h["competitor_paths"] == hub_max]
    hub = tied[0] if tied else None
    switch = [e for e in R["edges"] if e["edge_type"] == "switch"]
    leak_edges = [e for e in R["edges"] if e["edge_type"] in ("leak", "switch")]
    if hub:
        hk = F.kw(hub["example"])
        tied_txt = " · ".join(F.kw(h["example"]) for h in tied)
        h_paths = F.ref(hub["paths_through"], "개", "[실제 데이터]", f"«{hub['example']}» 검색을 지난 진행 경로")
        h_comp = F.ref(hub["competitor_paths"], "개", "[추정]", "그 검색 다음 처음 닿은 브랜드가 경쟁인 경로")
        h_share = F.ref(pct(hub["competitor_share_all"]), "%", "[추정]", "그 검색 다음 경쟁 먼저 ÷ 그 검색을 지난 경로 (브랜드 없음 포함)")
        h_my = F.ref(hub["my_paths"], "개", "[추정]", "그 검색 다음 처음 닿은 브랜드가 자사인 경로")
        h_my_s = F.ref(pct(hub["my_share_all"]), "%", "[추정]", "그 검색 다음 자사 먼저 ÷ 그 검색을 지난 경로")
        h_vs = F.ref(hub["vs_paths"], "개", "[추정]", "그 검색 다음 처음 닿은 검색이 브랜드 비교 검색인 경로")
        h_nb = F.ref(hub["no_brand_paths"], "개", "[추정]", "그 검색 다음 브랜드 없이 끝난 경로")
        h_stem = F.ref(hub["stems_through"], "개", "[실제 데이터]", "그 검색을 지난 경로의 서로 다른 흐름 수(앞 세 걸음 기준)")
        by = hub.get("competitor_by_brand") or ({hub["top_competitor"]: hub["top_competitor_paths"]} if hub["top_competitor"] else {})
        bmax = max(by.values(), default=0)
        btops = [b for b, v in by.items() if v == bmax]
        h_top = F.ref(bmax, "개", "[추정]", "그 검색 다음 경쟁 브랜드별 먼저 닿은 경로 중 가장 큰 값")
        h_lo = h_hi = None
        if hub.get("volume_lo") is not None:
            h_lo = F.ref(hub["volume_lo"], "건", "[추정]", "keyword_info volume_avg — 표기 묶음 하한(가장 큰 값)")
            h_hi = F.ref(hub["volume_hi"], "건", "[추정]", "같은 묶음 상한(같은 검색 중복을 뺀 합)")
    if switch:
        sw = sum(e["path_count"] for e in switch)
        f_sw = F.ref(sw, "개", "[실제 데이터]", "자사 검색 바로 다음이 경쟁 브랜드 검색인 이음(경로 수 합)")
        e0 = switch[0]

    # ── 첫 브랜드 비교 문장 — 값에서 고른다
    if my:
        if comp_paths > my_paths:
            first_head = "분석 키워드 뒤 첫 브랜드는 경쟁 브랜드 쪽이 자사보다 많다"
            if top_n < my_paths:
                first_head += " — 다만 브랜드 하나로는 자사가 가장 많다"
                first_sw = "첫 자리를 여러 경쟁 브랜드가 나눠 잡아 합이 자사보다 크다 — 한 경쟁사가 아니라 여러 경쟁사에 첫 접점을 내주는 모양이다 (해석)"
            else:
                first_sw = "카테고리 검색 직후 첫 브랜드 자리를 경쟁 브랜드가 자사보다 자주 먼저 잡는다 — 첫 자리가 방어 대상이다 (해석)"
            lede_first = f"분석 키워드 뒤 첫 브랜드는 경쟁 쪽이 더 많고(진행 경로 대비 경쟁 {f_comp_all} · 자사 {f_my_all})"
        elif comp_paths < my_paths:
            first_head = "분석 키워드 뒤 첫 브랜드는 자사가 경쟁 브랜드 합보다 많다"
            first_sw = "첫 접점은 자사가 앞선다 — 몫을 잃는 곳은 첫 자리가 아니라 그 뒤 특정 검색일 수 있다 (해석)"
            lede_first = f"분석 키워드 뒤 첫 브랜드는 자사가 더 많지만(진행 경로 대비 자사 {f_my_all} · 경쟁 {f_comp_all})"
        else:
            first_head = "분석 키워드 뒤 첫 브랜드는 자사와 경쟁 브랜드 합이 같다"
            first_sw = "첫 접점은 자사와 경쟁이 맞서 있다 — 어느 검색 뒤에서 갈리는지가 판단의 중심이다 (해석)"
            lede_first = f"분석 키워드 뒤 첫 브랜드는 자사와 경쟁이 같고(진행 경로 대비 각 {f_my_all})"
    else:
        names = " · ".join(f"«{n}»" for n in top_names) or "경쟁 브랜드"
        first_head = f"분석 키워드 뒤 첫 브랜드로 가장 많이 닿은 곳은 {names}" + (" — 같은 수" if len(top_names) > 1 else "")
        first_sw = "첫 브랜드 자리를 누가 먼저 잡는지가 진입 · 공략 지점을 고르는 출발점이다 (해석)"
        lede_first = f"분석 키워드 뒤 첫 브랜드로 가장 많이 닿은 곳은 {names}이고(경쟁 먼저 합 {f_comp_all} · 브랜드 없음 {f_nb_all})"

    hub_head = None
    if hub:
        among = "분석 키워드가 아닌 다음 검색 가운데" + (f"(지난 경로 {f_minp} 이상)" if scoped else "")
        hub_head = (f"{among} {tied_txt} 뒤에서 경쟁 브랜드로 넘어간 경로가 가장 많다" + (" — 같은 수" if len(tied) > 1 else ""))
        lede = f"{lede_first}, {among} {tied_txt} 뒤에서 경쟁 브랜드로 넘어간 경로가 가장 많다."
    else:
        lede = f"{lede_first}, 경쟁으로 넘어가는 자리가 특정 다음 검색에 몰리지 않았다(지난 경로 {f_minp} 이상인 검색 기준)."

    # ── 할 일 (먼저 할 일부터)
    tasks, actions = [], []
    if hub:
        what = "자사 기준 비교 · 선택 가이드와 검색 광고를 낸다" if my else "진입용 비교 · 선택 가이드와 검색 광고를 낸다"
        t1 = f"«{hub['example']}» 검색 뒤에 보일 {what}" if plain_kw(hub["example"]) else f"경쟁으로 가장 많이 넘어간 다음 검색 뒤에 보일 {what}"
        t1_rich = f"{hk} 검색 뒤에 보일 {what}"
        why1 = f"이 검색을 지난 경로 {h_paths} 가운데 {h_comp}({h_share})가 경쟁 브랜드로 먼저 갔다"
        rule1 = f"같은 조건으로 다시 받은 경로에서 이 자리의 경쟁 먼저 비중이 이번 {h_share}보다 내려가면 다음 자리로 넓히고, 그대로면 비교 축을 바꾼다"
        ev1 = [fid(h_paths), fid(h_comp), fid(h_share)]
        target = hk
    else:
        t1 = "분석 키워드 검색 결과에 " + ("자사 기준 비교 · 선택 가이드와 검색 광고를 낸다" if my else "진입용 비교 · 선택 가이드와 검색 광고를 낸다")
        t1_rich = t1
        why1 = f"진행 경로 {f_base} 가운데 {f_comp}({f_comp_all})가 경쟁 브랜드에 먼저 닿았다"
        rule1 = f"같은 조건으로 다시 받은 경로에서 경쟁 먼저 비중이 이번 {f_comp_all}보다 내려가면 넓히고, 그대로면 비교 축을 바꾼다"
        ev1 = [fid(f_base), fid(f_comp), fid(f_comp_all)]
        target = seeds_txt
    tasks.append({"id": "A1", "title": t1, "owner": "검색 콘텐츠 담당 · 브랜드 마케터", "why": why1,
                  "keywords": [k for k in ([hub["example"]] if hub else R["seeds"]) if plain_kw(k)],
                  "kpi": {"metric": "이 검색어 유입 · 랜딩 체류 · 장바구니 전환(사내 지표)", "baseline": "", "rule": rule1}})
    actions.append({"type": "action", "id": "A1", "evidence": ev1,
                    "hypothesis": f"[추정] {target} 검색 다음 화면(검색 결과 · 콘텐츠)에 "
                                  f"{('«' + my + '»') if my else '선택 근거'}가 없어 경쟁 브랜드 검색으로 먼저 넘어간다",
                    "deliverable": f"{target} 의도에 맞춘 비교 · 선택 가이드 콘텐츠와 검색 광고 · 랜딩 초안 1건",
                    "owner_role": "검색 콘텐츠 담당 · 브랜드 마케터",
                    "internal_data": "해당 검색어 유입 · 랜딩 체류 · 장바구니 전환(내부 지표 이름만 — 값은 이 리포트에 없다)",
                    "criteria": {"expand": "같은 분석 키워드 · 같은 요청 수로 다시 받은 경로에서 이 자리의 경쟁 먼저 비중이 이번 값보다 내려가면 다음 자리로 넓힌다",
                                 "revise": "비중이 그대로이고 사내 유입만 늘면 콘텐츠의 비교 축을 바꾼다",
                                 "stop": "다시 받은 경로에서 이 자리를 지나는 경로가 최소 경로 기준 아래로 줄면 멈춘다 — 표본이 판단을 못 버틴다"}})
    if switch:
        tasks.append({"id": "A2", "title": "자사 제품 페이지 · 검색 결과에 경쟁 제품 비교표를 싣는다",
                      "owner": "브랜드 마케터 · 상품 콘텐츠 담당",
                      "why": f"자사 검색 바로 다음이 경쟁 브랜드 검색인 이음이 {f_sw} 있다",
                      "keywords": [k for k in [e0["from_example"]] if plain_kw(k)],
                      "kpi": {"metric": "제품 페이지 이탈 · 비교 콘텐츠 클릭(사내 지표)", "baseline": "",
                              "rule": f"다시 받은 경로에서 자사 → 경쟁 이음이 이번 {f_sw}보다 줄면 다른 자사 제품으로 넓히고, 그대로면 비교 항목을 바꾼다"}})
        actions.append({"type": "action", "id": "A2", "evidence": [fid(f_sw)],
                        "hypothesis": "[추정] 자사 제품 검색자가 같은 세션에서 경쟁 제품과 견준다 — 비교 정보가 자사 쪽에 없다",
                        "deliverable": "자사 제품 페이지 · 검색 결과에 경쟁 비교표(사양 · 용도) 초안",
                        "owner_role": "브랜드 마케터 · 상품 콘텐츠 담당",
                        "internal_data": "제품 페이지 이탈 · 비교 콘텐츠 클릭(내부 지표 이름만)",
                        "criteria": {"expand": "다시 받은 경로에서 자사 → 경쟁 이음이 줄면 다른 자사 제품으로 넓힌다",
                                     "revise": "이음이 줄지 않고 경쟁 → 자사로 돌아오는 이음도 없으면 비교 항목을 바꾼다",
                                     "stop": "자사 → 경쟁 이음이 받은 경로에서 사라지면 멈춘다(요청 수만큼 돌아온 호출이면 사라짐 판정 보류)"}})
    rich = {"A1": t1_rich}
    lede_html = f"{lede}<br><b>먼저 할 일</b> A1 · {t1_rich}"

    # ── 메시지 (겹치지 않게: 첫 브랜드 몫 · 넘어가는 자리 · 자사 뒤 비교 · 가려진 브랜드)
    msgs = []
    pts1 = [f"경쟁 브랜드에 먼저 닿은 경로 {f_comp} — 진행 경로 대비 {f_comp_all} · 브랜드에 닿은 경로 대비 {f_comp_br} · 브랜드 없이 끝난 경로 {f_nb_all}"]
    if my:
        pts1.append(f"자사에 먼저 닿은 경로 {f_my} — 진행 경로 대비 {f_my_all} · 브랜드에 닿은 경로 대비 {f_my_br}")
    if top_names:
        pts1.append(f"경쟁 브랜드 하나로 가장 많은 곳: {' · '.join('«' + n + '»' for n in top_names)} — {f_top}경로" + ("씩(같은 수)" if len(top_names) > 1 else ""))
    if vs_paths:
        pts1.append(f"두 브랜드를 함께 쓴 비교 검색으로 먼저 간 경로 {f_vs}는 어느 쪽에도 넣지 않았다")
    weak1 = base < 30 or hold
    msgs.append({"type": "message", "id": "M1", "head": first_head, "points": pts1[:5], "so_what": first_sw,
                 "strength": "낮음" if weak1 else "중간",
                 "note": f"규칙 분류 위의 집계 · 진행 경로 {f_base}" + (" · 요청 수만큼 돌아온 호출이 있어 받은 경로 기준" if hold else "")})
    if hub:
        pts2 = [f"{hk} 검색을 지난 경로 {h_paths} 가운데 다음 첫 브랜드가 경쟁인 경로 {h_comp}({h_share})",
                (f"같은 자리에서 자사로 간 경로 {h_my}({h_my_s}) · " if my else "같은 자리에서 ") + f"브랜드 비교 검색으로 간 경로 {h_vs} · 브랜드 없이 끝난 경로 {h_nb}"]
        if btops:
            pts2.append(f"이 자리 뒤 가장 많은 경쟁 브랜드: {' · '.join('«' + b + '»' for b in btops)} — {h_top}경로" + ("씩(같은 수)" if len(btops) > 1 else ""))
        if h_lo:
            pts2.append(f"{hk} 월 검색량 {h_lo}~{h_hi}(표기 묶음 하한~상한)")
        msgs.append({"type": "message", "id": "M2", "head": hub_head, "points": pts2,
                     "so_what": SO_WHAT_BY_CLASS.get(hub["node_class"], SO_WHAT_DEFAULT),
                     "strength": "낮음" if (hub["paths_through"] < 2 * R["min_paths"] or hold) else "중간",
                     "note": f"이 자리를 지난 경로 {h_paths} · 서로 다른 흐름 {h_stem} · 견준 범위: 지난 경로 {f_minp} 이상인 브랜드 아닌 다음 검색"
                             + (" · 받은 경로 기준" if hold else "")})
    if switch:
        msgs.append({"type": "message", "id": "M3", "head": "자사 검색 바로 뒤에 경쟁 브랜드 검색이 붙는 흐름이 있다",
                     "points": [f"자사 검색 바로 다음이 경쟁 브랜드 검색인 이음 {f_sw}",
                                f"예: {F.kw(e0['from_example'])} → {F.kw(e0['to_example'])}"],
                     "so_what": "자사에 닿은 뒤에도 같은 세션에서 경쟁 제품과 견주는 흐름이다 — 자사 쪽 비교 정보가 비어 있을 수 있다 (가설)",
                     "strength": "낮음" if sw < R["min_paths"] or hold else "중간",
                     "note": "자사 검색은 처음 닿은 브랜드 몫에서 자사로 세었다 — 그 뒤 비교는 이 이음으로만 보인다"})
    am = R.get("alias_misses") or []
    cand_ex = " · ".join(F.kw(c["token"]) for c in R["candidates"][:3])
    pts4 = [f"브랜드 없이 끝난 경로 {f_nb} — 진행 경로 대비 {f_nb_all}",
            f"사전에 없는 브랜드 후보 {f_cand}" + (f" — 예: {cand_ex}" if cand_ex else ""),
            f"진행 경로에 나온 검색 중 사전에 걸리지 않은 비중 {f_unm}"]
    if am:
        f_am = F.ref(len(am), "개", "[추정]", "선언 브랜드 별칭이 글자로 들어 있는데 그 브랜드로 분류되지 않은 검색 (별칭 누락 의심)")
        pts4.append(f"별칭 누락 의심 검색 {f_am} — 브랜드 별칭이 글자로 들어 있는데 그 브랜드로 분류되지 않았다")
    if R["candidates"] or am:
        head4 = "브랜드 없이 끝난 경로에 사전에 없는 브랜드가 섞여 있을 수 있다"
        sw4 = "후보가 브랜드라면 경쟁 몫은 지금 값보다 크다 — 지금의 경쟁 몫은 아래쪽 값으로 읽는다 (해석)"
    else:
        head4 = "브랜드 없이 끝난 경로에서 사전 밖 브랜드 후보는 나오지 않았다"
        sw4 = "브랜드 없는 몫은 일반 검색으로 끝난 경로로 읽는다 — 경쟁 몫을 키울 단서는 이 자료에 없다 (해석)"
    msgs.append({"type": "message", "id": f"M{len(msgs) + 1}", "head": head4, "points": pts4, "so_what": sw4,
                 "strength": "중간", "note": "후보는 반복되는 말을 뽑은 것이라 사람이 브랜드인지 본다"})

    # ── 받침 — 발견 카드 (요약 섹션 안 · 접힌다)
    findings = []
    obs1 = f"진행 경로 {f_base} 가운데 경쟁 브랜드에 먼저 닿은 경로 {f_comp}(진행 경로 대비 {f_comp_all} · 브랜드에 닿은 경로 대비 {f_comp_br})"
    if my:
        obs1 += f", 자사 {f_my}({f_my_all} · {f_my_br})"
    obs1 += f", 어떤 등록 브랜드에도 닿지 않은 경로 {f_nb}({f_nb_all})"
    findings.append({"type": "finding", "id": "D1", "evidence": [fid(x) for x in (f_base, f_comp, f_comp_all, f_comp_br, f_nb, f_nb_all)],
                     "observed": obs1, "interpretation": first_sw.rsplit(" (", 1)[0],
                     "alternatives": f"브랜드 없이 끝난 경로에 사전 밖 브랜드가 섞이면(후보 {f_cand}) 경쟁 몫은 더 크다. 브랜드에 닿은 경로만 분모로 잡으면 몫이 커 보인다",
                     "limits": f"{got} · 검색은 구매가 아니고 같은 세션 안 이웃 검색은 한 사람의 여정이 아니다", "actions": ["A1"]})
    if hub:
        findings.append({"type": "finding", "id": "D2", "evidence": [fid(h_paths), fid(h_comp), fid(h_share)],
                         "observed": f"{hk}({CLASS_KO.get(hub['node_class'])}) 검색을 지난 경로 {h_paths}(흐름 {h_stem}) 가운데 "
                                     f"다음 첫 브랜드가 경쟁인 경로 {h_comp}({h_share})" + (f" · 월 검색량 {h_lo}~{h_hi}" if h_lo else ""),
                         "interpretation": SO_WHAT_BY_CLASS.get(hub["node_class"], SO_WHAT_DEFAULT).rsplit(" (", 1)[0],
                         "alternatives": "같은 흐름에서 끝만 갈라진 경로가 겹쳐 세어졌을 수 있다(흐름 수와 견준다). 검색어 자체가 특정 브랜드 상품을 가리킬 수 있다",
                         "limits": (hub["verdict_note"].replace("반환분 기준(절단)", "받은 경로 기준").replace("«내 브랜드 미도달» 판정 보류", "«자사 미도달» 판정 보류")
                                    or "받은 경로 기준") + " · 최소 경로 기준은 [가정]",
                         "actions": ["A1"]})
    if switch:
        findings.append({"type": "finding", "id": "D3", "evidence": [fid(f_sw)],
                         "observed": f"자사 검색 바로 다음 경쟁 브랜드 검색이 붙은 이음 {f_sw} · 예: {F.kw(e0['from_example'])} → {F.kw(e0['to_example'])}",
                         "interpretation": "자사에 닿은 뒤에도 같은 세션에서 경쟁 제품과 견주는 흐름이 있다",
                         "alternatives": "비교 뒤 자사로 돌아오는 경로가 받은 경로 밖에 있을 수 있다",
                         "limits": got, "actions": ["A2"]})

    # 메모 덮어쓰기 — [추정]만 받는다
    if a.notes:
        notes = json.loads(pathlib.Path(a.notes).read_text(encoding="utf-8"))
        cards = {c["id"]: c for c in findings + actions}
        for key, text in notes.items():
            cid, _, field = key.partition(".")
            if not str(text).startswith("[추정]"):
                sys.exit(f"메모 {key} 가 «[추정]»으로 시작하지 않는다 — 에이전트 해석은 추정으로 표시한다")
            if cid not in cards or not field:
                sys.exit(f"메모 {key} — 없는 카드 · 필드")
            # 해석 칸은 렌더러가 «해석 [추정]»으로 라벨을 붙인다 — 접두어를 겹치지 않게 뗀다
            cards[cid][field] = text[len("[추정]"):].strip() if field == "interpretation" else text

    # ── 핵심 그림 — 검색 순서 맵
    marks = []
    if hub:
        marks.append((hub["canonical"], "A1", GROUP_COLOR["comp"]))
    if switch:
        marks.append((e0["from_canonical"], "A2", GROUP_COLOR["my"]))
    take = ("선 굵기는 경로 수, 색은 처음 닿은 브랜드(자사 · 경쟁 · 비교)다. "
            + (f"{among} {hk} 뒤에서 경쟁으로 넘어간 경로 {h_comp}가 가장 많아 A1 을 붙였다." if hub and len(tied) == 1 else
               f"{tied_txt} 뒤에서 경쟁으로 넘어간 경로가 같은 수로 가장 많다 — A1 은 첫 자리에 붙였다." if hub else
               "경쟁으로 넘어가는 자리가 한 다음 검색에 몰리지 않았다."))
    flow = flow_chart(R, marks, take)

    # ── 받침 — 차트 · 표
    labels, values = [], []
    for s in allrows:
        labels.append({"my_brand": f"{s['brand']}(자사)", "competitor": s["brand"], "brand_vs": f"{s['brand']}(비교)",
                       "no_brand": "브랜드 없음"}[s["outcome"]] + f" ({s['paths']})")
        values.append(pct(s["share_all_paths"]))
    bar = {"type": "chart", "chart": "bar",
           "meta": {"title": "분석 키워드 다음 처음 닿은 브랜드 — 진행 경로 대비",
                    "takeaway": f"경쟁 브랜드 먼저 합 {f_comp_all} · 브랜드 없음 {f_nb_all} — 브랜드에 닿은 경로만 분모로 하면 경쟁 몫은 {f_comp_br}",
                    "period": f"time_point {', '.join(R['time_points'])} 스냅샷 · 조회일 {R['queried_at'] or '미기재'}",
                    "unit": "진행 경로 대비 % (막대 이름 괄호 = 경로 수)",
                    "method": "진행 경로마다 분석 키워드 다음 처음 닿은 브랜드 검색의 주인 · 분모 = 진행 경로(브랜드 없음 포함)",
                    "source": f"path_finder {src}", "limits": f"{got} · 규칙 분류 · 같은 세션 안 이웃 검색 집계"},
           "data": {"labels": labels, "values": values, "value_unit": ""}}
    tmeta = lambda t, m: {"period": f"time_point {', '.join(R['time_points'])}", "unit": "경로 수 · %", "method": m,
                          "source": f"path_finder {src}", "limits": got, "takeaway": t}
    edge_tbl = {"type": "table", "caption": "경쟁 브랜드로 바로 넘어간 이음 상위",
                "columns": [{"key": "t", "label": "이음"}, {"key": "a", "label": "앞 검색"}, {"key": "ac", "label": "앞 검색 종류"},
                            {"key": "b", "label": "다음 검색"}, {"key": "br", "label": "경쟁 브랜드"},
                            {"key": "n", "label": "경로"}, {"key": "s", "label": "흐름 수"}],
                "rows": [{"t": EDGE_KO[e["edge_type"]], "a": e["from_example"], "ac": CLASS_KO.get(e["from_class"]), "b": e["to_example"],
                          "br": e["to_brand"], "n": e["path_count"], "s": e["stem_count"]} for e in leak_edges[:12]],
                "meta": tmeta("일반 검색 → 경쟁은 브랜드가 아닌 검색 바로 뒤, 자사 → 경쟁은 자사 검색 바로 뒤에 경쟁 브랜드가 온 이음이다",
                              "진행 경로 안 이웃한 두 검색 · 경로마다 한 번 · 표기만 다른 이음 제외")}
    hub_tbl = {"type": "table", "caption": "다음 검색별 첫 브랜드 몫 — 그 검색 다음 처음 닿은 브랜드",
               "columns": [{"key": "g", "label": "몫 판정"}, {"key": "k", "label": "검색"}, {"key": "c", "label": "종류"},
                           {"key": "n", "label": "지난 경로"}, {"key": "my", "label": "자사 %"}, {"key": "cp", "label": "경쟁 %"},
                           {"key": "nb", "label": "브랜드 없음 %"}, {"key": "tc", "label": "가장 많은 경쟁"},
                           {"key": "lo", "label": "월 검색량 하한"}, {"key": "hi", "label": "월 검색량 상한"}],
               "rows": [{"g": GROUP_KO[h["group"]], "k": h["example"], "c": CLASS_KO.get(h["node_class"]), "n": h["paths_through"],
                         "my": pct(h["my_share_all"]), "cp": pct(h["competitor_share_all"]), "nb": pct(h["no_brand_share"]),
                         "tc": " · ".join(b for b, v in (h.get("competitor_by_brand") or {}).items()
                                          if v == max((h.get("competitor_by_brand") or {}).values(), default=0)) or h["top_competitor"],
                         "lo": h["volume_lo"], "hi": h["volume_hi"],
                         **({"note": "받은 경로 기준 — 부재 판정 보류"} if "보류" in (h["verdict_note"] or "") else {})}
                        for h in R["hubs"][:15]],
               "meta": tmeta("여기 %는 그 검색을 지난 경로 전체 대비 — 브랜드 없이 끝난 경로를 분모에 둔다",
                             "몫 판정 임계 · 최소 경로는 [가정](값은 부록 정의) · 검색량은 표기 묶음 하한/상한 [추정]")}
    cand_tbl = {"type": "table", "caption": "사전에 없는 브랜드 후보 — 사전 보강용",
                "columns": [{"key": "t", "label": "말"}, {"key": "n", "label": "나온 검색 수"}, {"key": "l", "label": "맨 앞에 온 수"},
                            {"key": "e", "label": "예"}],
                "rows": [{"t": c["token"], "n": c["nodes"], "l": c["leading_nodes"], "e": c["examples"]} for c in R["candidates"][:15]],
                "meta": tmeta("브랜드면 경쟁 목록에 넣고 0크레딧으로 다시 집계한다", "브랜드가 아닌 검색의 낱말 중 두 검색 이상 · 한 번 이상 맨 앞")}
    cls_tbl = {"type": "table", "caption": "검색 종류 분포 — 진행 경로에 나온 횟수",
               "columns": [{"key": "c", "label": "종류"}, {"key": "n", "label": "나온 횟수"}],
               "rows": [{"c": CLASS_KO.get(k, k), "n": v} for k, v in sorted(R["class_distribution"].items(), key=lambda x: -x[1])],
               "meta": tmeta("사전 밖이 크면 카테고리어를 보강한다", "규칙 사전 — 브랜드 → 채널 → 커뮤니티 → 비교 → 일반 순")}

    # 구조 섹션 헤딩 — 경쟁으로 바로 넘어간 이음이 가장 많은 앞 검색 종류 (값에서)
    by_cls = {}
    for e in R["edges"]:
        if e["edge_type"] == "leak":
            by_cls[e["from_class"]] = by_cls.get(e["from_class"], 0) + e["path_count"]
    if by_cls:
        mx = max(by_cls.values())
        tops = [CLASS_KO.get(k, k) for k, v in sorted(by_cls.items()) if v == mx]
        struct_title = f"경쟁 브랜드로 바로 넘어간 이음은 «{' · '.join(tops)}» 검색 뒤가 가장 많다" + (" — 같은 수" if len(tops) > 1 else "")
    else:
        struct_title = "브랜드가 아닌 검색 바로 뒤에 경쟁 브랜드가 온 이음은 받은 경로에 없다"

    # ── 위험 · 다음
    risks = ["검색은 판매가 아니다 — 처음 닿은 브랜드는 검색 순서이지 선택 · 구매가 아니며, 경로 수는 사람 수가 아니다",
             "같은 세션 안 이웃 검색만 본다 — 며칠에 걸친 비교 · 구매, 한 사람의 여정은 이 자료에 없다",
             f"표본이다 — 받은 경로 {f_used} 기준" + (f" · 요청한 수만큼 돌아온 호출 {f_trunc}: 그 밖 경로는 보지 못해 «닿지 않는다 · 새지 않는다»를 판정하지 않는다" if hold else ""),
             f"현재 시점 하나({', '.join(R['time_points'])}) — 시점에 따른 변화는 모른다",
             f"브랜드는 규칙 사전으로 나눴다 — 사전 밖 비중 {f_unm} · 브랜드 후보 {f_cand} · 비교 검색 {f_vs}(어느 쪽에도 넣지 않음)이 몫을 흔든다"]
    if am:
        ex_am = ", ".join(f"{F.kw(m['example'])} ⊃ {F.kw(m['alias'])}({m['brand']})" for m in am[:5])
        risks.append(f"별칭 누락 의심 검색 {f_am}({ex_am}{' 외' if len(am) > 5 else ''}) — "
                     "브랜드 검색이면 경쟁 몫이 낮게 나왔고 «브랜드 미도달» 판정이 틀렸을 수 있다")
    if R.get("brand_seed"):
        risks.append("브랜드 출발 표본이다 — 카테고리 진입 경로가 아니다")
    steps = [" → ".join(f"{t['id']} {rich.get(t['id'], t['title'])}" for t in tasks)]
    questions = []
    if hold:
        questions.append({"q": "받은 경로 밖에서도 이 자리가 경쟁 브랜드로 넘어가나",
                          "how": "같은 분석 키워드 · 더 큰 요청 수로 경로를 다시 받는다(견적을 먼저 내고 승인받는다)",
                          "cost": "경로 안 검색어 수에 비례 — 호출 전 확정되지 않는다",
                          "branches": [{"if": "경쟁 먼저 비중이 이번과 비슷하면", "then": "A1 을 그대로 간다"},
                                       {"if": "비중이 크게 내려가면", "then": "A1 범위를 이 자리 하나로 좁히고 다른 자리를 다시 고른다"}]})
    if R["candidates"] or am:
        questions.append({"q": "사전에 없는 브랜드 후보가 실제 브랜드인가",
                          "how": "후보 목록을 보고 브랜드면 경쟁 목록에 넣어 다시 집계한다",
                          "cost": "0크레딧(저장된 경로로 다시 센다)",
                          "branches": [{"if": "브랜드면", "then": "경쟁 몫을 다시 쓰고 A1 대상 자리를 다시 고른다"},
                                       {"if": "브랜드가 아니면", "then": "지금 몫과 할 일 순서를 그대로 둔다"}]})
    questions.append({"q": "이 자리의 검색이 자사 유입 · 전환으로 이어지나",
                      "how": "사내 유입 · 전환 지표에서 같은 검색어 행을 찾아 견준다",
                      "cost": "사내 자료 — 크레딧 없음",
                      "branches": [{"if": "유입은 있는데 전환이 낮으면", "then": "A1 콘텐츠를 비교 · 선택 정보 중심으로 짠다"},
                                   {"if": "유입이 거의 없으면", "then": "A1 을 검색 광고부터 시작한다"}]})

    if my:
        impl = (f"{hk if hub else '분석 키워드'} 검색 다음에 보이는 비교 · 선택 정보와 검색 광고를 자사 기준으로 먼저 채우는 방향을 권함 — "
                "경쟁 브랜드가 첫 자리를 잡는 곳부터 방어한다")
    else:
        impl = (f"{hk if hub else '분석 키워드'} 검색 다음 자리를 진입 · 공략 지점 후보로 먼저 검토하기를 권함 — "
                "경쟁 브랜드가 먼저 잡는 자리와 브랜드 없이 끝나는 자리를 함께 본다")
    support = [f"진행 경로 {f_base} 가운데 경쟁 브랜드에 먼저 닿은 경로 {f_comp}(진행 경로 대비 {f_comp_all}) · 브랜드 없이 끝난 경로 {f_nb_all}"]
    if my:
        support.append(f"자사에 먼저 닿은 경로 {f_my}(진행 경로 대비 {f_my_all} · 브랜드에 닿은 경로 대비 {f_my_br})")
    if hub:
        support.append(f"{hk} 검색을 지난 경로 {h_paths} 가운데 {h_comp}({h_share})가 다음에 경쟁 브랜드로 먼저 갔다"
                       + (f" · 이 검색 월 검색량 {h_lo}~{h_hi}" if h_lo else ""))
    if switch:
        support.append(f"자사 검색 바로 다음이 경쟁 브랜드 검색인 이음 {f_sw}")

    kpis = [{"fact": fid(f_comp_all), "label": "경쟁 먼저 — 진행 경로 대비"}]
    if my:
        kpis.append({"fact": fid(f_my_all), "label": "자사 먼저 — 진행 경로 대비"})
    kpis.append({"fact": fid(f_nb_all), "label": "브랜드 없이 끝남"})
    if hub:
        kpis.append({"fact": fid(h_share), "label": "최다 이동 자리 뒤 경쟁 먼저"})
        if h_lo:
            kpis.append({"fact": fid(h_lo), "label": "최다 이동 자리 월 검색량(하한)"})
    kpis.append({"fact": fid(f_base), "label": "진행 경로(표본)"})

    summary_title = hub_head or first_head
    sections = [
        {"kind": "summary", "title": summary_title,
         "blocks": [flow] + msgs + [
             {"type": "implication", "html": impl, "unreviewed": ["콘텐츠 · 광고 비용", "사내 유입 · 전환", "경쟁사 콘텐츠의 품질"]},
             {"type": "tasks", "items": tasks},
             {"type": "risks", "items": risks},
             {"type": "next", "steps": steps, "questions": questions}] + findings},
        {"kind": "structure", "title": struct_title, "fold": True, "blocks": [bar, edge_tbl, hub_tbl]},
        {"kind": "action", "title": "판단 기준 — 같은 조건으로 다시 받은 경로에서 경쟁 먼저 비중이 내려가면 넓히고 그대로면 각도를 바꾼다",
         "fold": True, "blocks": actions},
        {"kind": "appendix", "title": "숫자가 어디서 왔나 — 정의 · 검색 종류 · 사전 후보 · 호출 기록", "fold": True,
         "blocks": [{"type": "paragraph", "html": (
             "정의 — 진행 경로: 분석 키워드가 처음 나온 자리부터 뒤(앞은 유입이라 넣지 않음). 몫: 분석 키워드 다음 처음 닿은 브랜드 검색의 주인. "
             f"분모에서 뺀 경로: 분석 키워드가 없는 경로 {f_off} · 분석 키워드로 끝난 경로 {f_term}. 표기만 다른 이음 {f_loop}은 이음 집계에서 뺐다. "
             f"다음 검색 몫 판정 [가정] — 최소 경로 {f_minp}, 브랜드에 닿은 비중이 {f_g1} 미만이면 «브랜드 미도달», "
             f"브랜드에 닿은 경로 중 한쪽이 {f_g2} 이상이면 «우세», 아니면 «경합». 이번 분석 소진 {f_cost}.")}, cls_tbl, cand_tbl]},
    ]
    vol_calls = [c for c in R["calls"] if c.get("tool") == "keyword_info"]
    missing = sum(c.get("missing") or 0 for c in vol_calls)
    boundary = (f"분석 키워드 {seeds_txt} 뒤 같은 세션 안 이웃 검색 경로 {f_used}(받은 경로)에서 처음 닿은 브랜드를 셌다 — "
                "한 사람의 여정 · 구매 · 며칠 뒤 행동 · 받지 못한 경로 · 시점 변화는 모른다")
    if R.get("brand_seed"):
        boundary += " · 브랜드 출발 표본(카테고리 진입 경로 아님)"
    sub = f"{'자사 ' + my if my else '경쟁 지형'} · 경쟁 {', '.join(R['competitors'])}"
    if a.example:
        sub = "합성 픽스처 예시(assets/fixtures) — 실제 시장 값이 아니다 · " + sub
    report = {
        "meta": {"title": f"검색 경로에서 경쟁 브랜드로 넘어가는 자리 — {R['category']}", "subtitle": sub,
                 "skill": "find-journey-leaks", "version": skill_version(), "layout": "consulting"},
        "kpis": kpis[:6],
        "support": support[:4],
        "boundary": boundary,
        "lede_html": lede_html,
        "scope": {"collected_at": R["queried_at"] or "미기재", "latest_month": f"월 미표기 — path_finder time_point {', '.join(R['time_points'])} 스냅샷",
                  "gl": R["gl"], "selection": f"분석 키워드 {', '.join(R['seeds'])} · path_finder 요청 수 {', '.join(map(str, tot['limits']))} 의 받은 경로 표본",
                  "missing": f"분석 키워드가 없거나 끝인 경로는 분모 제외 · 검색량이 돌아오지 않은 검색어 {missing}개(데이터 공백)",
                  "excluded": "표기만 다른 같은 검색이 붙은 이음 · 더 큰 요청으로 대체된 파일럿 호출",
                  "windows": {"경로 시점": ", ".join(R["time_points"]), "비교": "없음 — 시점 비교는 이 판 범위 밖"}},
        "facts": F.f,
        "provenance": {"calls": [{"id": c["id"], "step": STEP_KO.get(c.get("step"), c.get("step") or c.get("role")), "at": c.get("at"), "tool": c["tool"],
                                  "params": c.get("params") or "", "purpose": c.get("purpose") or PURPOSE_KO.get(c.get("role"), c.get("role")),
                                  "returned": c.get("returned"), "cost": c.get("cost") or 0, "raw": c.get("raw") or "-",
                                  "data_through": None, "status": c.get("status") or "ok",
                                  **({"reused_from": c["reused_from"]} if c.get("reused_from") else {})} for c in R["calls"]],
                       "currency": "크레딧", **({"estimate": a.estimate} if a.estimate is not None else {})},
        "sections": sections,
    }
    pathlib.Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report.json → {a.out} · 사실 {len(F.f)} · 메시지 {len(msgs)} · 할 일 {len(tasks)} · 발견 {len(findings)} · 호출 {len(R['calls'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
