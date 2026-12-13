#!/usr/bin/env python3
# shared-asset: lm-skills/shared — 이 파일은 사본이다. 고칠 때는 정본을 고치고 재배포할 것.
"""공통 리포트 렌더러 회귀 시험 — 경계 사례는 렌더되고, 계약 위반은 거부되는가.

공유 견본(`assets/report.sample.json`)을 한 군데씩 바꿔 `render_report.py`에 넣는다.
렌더된 HTML은 태그 중첩 · 중복 id · 끊긴 목차 링크 · 미치환 문자열까지 본다.
API·크레딧·브라우저 없이 돈다. 공유 `selftest.py`가 이 파일을 함께 실행한다.

    python3 scripts/selftest_render.py        # 스킬 폴더 또는 shared/ 에서

2026-10-13 렌더링 시험에서 찾은 결함(모바일 표 글자 세로 쪼개짐 · 긴 막대 라벨 잘림 · 음수 막대 라벨 겹침 ·
인쇄 때 접힌 영역 숨김)은 화면 확인으로 찾았다 — 이 시험은 그 고친 결과가 HTML·CSS에 남아 있는지를 본다.
"""
import copy, json, pathlib, re, subprocess, sys, tempfile
from html.parser import HTMLParser

HERE = pathlib.Path(__file__).resolve().parent
RENDER = HERE / "render_report.py"
EXAMPLE = HERE.parent / "assets" / "report.sample.json"   # 공유 견본(고치지 않는다) — 스킬 자기 견본은 report.example.json
VOID = {"meta", "br", "img", "input", "link", "hr", "circle", "rect", "line", "polyline", "path"}


class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.ids = [], [], {}

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if "id" in d:
            self.ids[d["id"]] = self.ids.get(d["id"], 0) + 1
        if tag == "p" and "p" in self.stack:
            self.errors.append("<p> 중첩")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if tag not in self.stack:
            self.errors.append(f"짝 없는 </{tag}>")
            return
        while self.stack and self.stack.pop() != tag:
            self.errors.append(f"닫히지 않은 태그 (</{tag}> 앞)")


def html_problems(page: str):
    s = Structure()
    s.feed(page)
    body = re.sub(r"<style>.*?</style>|<script>.*?</script>", "", page, flags=re.S)
    probs = list(s.errors[:3])
    dup = [k for k, v in s.ids.items() if v > 1]
    if dup:
        probs.append(f"중복 id {dup[:3]}")
    bad = [x for x in ("{{", ">None<", "NaN", "undefined") if x in body]
    if bad:
        probs.append(f"미치환·오류 문자열 {bad}")
    dangling = [h for h in set(re.findall(r'href="#([^"]+)"', page)) if h not in s.ids]
    if dangling:
        probs.append(f"끊긴 링크 #{dangling[:3]}")
    return probs


def trend(r):
    return next(s for s in r["sections"] if s["kind"] == "trend")["blocks"]


def block(r, chart=None, btype=None):
    return next(b for b in trend(r) if (chart and b.get("chart") == chart) or (btype and b.get("type") == btype))


def flow_with(fn):
    f = copy.deepcopy(FLOW); fn(f["data"]); return f


TASKS = {"type": "tasks", "items": [{"id": "A1", "title": "비교 글을 쓴다", "lines": [{"label": "근거", "html": "검색량 {{F1}}"},
                                                                           {"label": "판단 기준", "html": "두 달 뒤 본다", "more": True}],
                                    "owner": "콘텐츠·SEO", "keywords": ["보습크림 추천"]}, {"id": "T2", "title": "랜딩 문구를 고친다"}]}

FLOW = {"type": "chart", "chart": "flow", "meta": {"title": "검색 순서", "takeaway": "추천으로 좁혀진다", "period": "현재 시점", "unit": "건 · 경로 수",
         "method": "경로 집계", "source": "path_finder", "limits": "받은 경로 기준"},
        "data": {"stages": ["앞 검색", "분석 키워드", "다음 검색", "그다음"], "value_label": "월", "count_label": "경로",
                 "nodes": [{"id": "s", "stage": 1, "label": "보습크림", "value": 10837, "count": 12, "tag": {"text": "방향 보류"}},
                           {"id": "p1", "stage": 0, "label": "건조한 피부", "value": 900, "count": 3, "parent": "s"},
                           {"id": "n1", "stage": 2, "label": "보습크림 추천", "value": 2400, "count": 5, "parent": "s", "group": "A1", "tag": {"pct": 15.0, "abs": 310}},
                           {"id": "n2", "stage": 2, "label": "아주 긴 이름의 보습크림 성분 비교", "value": None, "count": 1, "parent": "s", "note": "한 흐름"},
                           {"id": "m1", "stage": 3, "label": "제품 이름", "value": 300, "count": 2, "parent": "n1", "group": "A1"}],
                 "marks": [{"node": "n1", "text": "A1", "group": "A1"}]}}

def consulting(r, mutate=None):
    """견본을 컨설팅 한 장으로 — 메시지 둘 · 의미 · 권고 · 위험 · 다음."""
    r["meta"]["layout"] = "consulting"
    r["support"] = ["가을 검색량은 {{F1}}이다"]
    cut = [{"type": "message", "id": "M1", "head": "가을 수요는 해마다 반복된다", "points": ["올해 가을 {{F1}}", "작년과 같은 달에 정점"],
            "so_what": "가을 직전 콘텐츠가 같은 자리를 다시 받는다 (해석)", "strength": "중간"},
           {"type": "message", "id": "M2", "head": "여름 관심은 줄었다", "points": ["여름 검색이 작년보다 낮다", "고민 검색도 낮다"],
            "so_what": "여름 판촉 비중을 줄일 수 있다 (가설)"},
           {"type": "implication", "html": "가을 콘텐츠를 먼저 정비하는 쪽을 권합니다", "unreviewed": ["비용"]},
           {"type": "tasks", "items": [{"id": "A1", "title": "가을 비교 글을 정비한다", "owner": "콘텐츠", "why": "가을 반복",
                                        "kpi": {"metric": "가을 유입", "rule": "늘면 확대, 아니면 중단"}}]},
           {"type": "risks", "items": ["검색은 판매가 아니다", "표본 기준이다"]},
           {"type": "next", "steps": ["A1 정비 → 유입 판정"], "questions": [{"q": "가을 정점이 올해도 같은가", "how": "월별 검색량", "cost": "작다",
                                                                         "branches": [{"if": "같으면", "then": "A1 유지"}, {"if": "앞당겨지면", "then": "정비 순서를 앞으로"}]}]}]
    r["sections"][0]["blocks"] = cut + r["sections"][0]["blocks"]
    if mutate:
        mutate(r)


# (이름, 견본을 바꾸는 함수, 기대 exit) — 0 = 렌더돼야 한다 · 1 = 거부돼야 한다
CASES = [
    ("견본", lambda r: None, 0),
    ("계열 전체 결측", lambda r: block(r, "line")["data"]["series"][1].__setitem__("values", [None] * len(block(r, "line")["data"]["x"])), 0),
    ("점 하나짜리 선", lambda r: block(r, "line")["data"].update({"x": ["2026-08"], "series": [{"name": "a", "values": [1]}]}), 0),
    ("음수만 있는 막대", lambda r: block(r, "bar")["data"].update({"values": [-3.0, -9.5], "abs": [-10, -1900]}), 0),
    ("결측 막대", lambda r: block(r, "bar")["data"].update({"values": [22.0, None], "abs": [310, None]}), 0),
    ("기준값 0 행", lambda r: block(r, btype="table")["rows"].append(
        {"q": "신규어", "b": 0, "c": 120, "d": 120, "p": None, "note": "기준 0 — 증감률 계산 불가"}), 0),
    ("히트맵 결측 칸", lambda r: (block(r, "heatmap")["data"]["values"][0].__setitem__(3, None),
                             block(r, "heatmap")["data"]["raw"][0].__setitem__(3, None)), 0),
    ("점 하나 산점도", lambda r: block(r, "scatter")["data"].__setitem__("points", [{"label": "x", "x": 1.2, "y": -3, "size": 50}]), 0),
    ("크기 0인 점", lambda r: block(r, "scatter")["data"]["points"].append({"label": "z", "x": 1.0, "y": 0, "size": 0}), 0),
    ("긴 막대 라벨", lambda r: block(r, "bar")["data"].__setitem__(
        "labels", ["아주 긴 묶음 이름이 들어가서 축 라벨이 넘칠 수 있는 경우를 확인한다", "제품"]), 0),
    ("제목 이스케이프", lambda r: r["meta"].__setitem__("title", "<script>alert(1)</script> 제목"), 0),
    ("접기 영역", lambda r: r["sections"].insert(2, {"kind": "structure", "title": "관심 구조", "blocks": [
        {"type": "details", "summary": "원수치", "blocks": [{"type": "paragraph", "html": "접힌 영역 {{F1}}"}]}]}), 0),
    ("트렌드 섹션 둘", lambda r: r["sections"].insert(2, {"kind": "trend", "title": "계절성", "blocks": []}), 0),
    ("정규화 + 원수치 표", lambda r: block(r, "line")["data"].update({"normalized": True, "raw": {
        "columns": [{"key": "m", "label": "월"}, {"key": "v", "label": "건", "num": True}], "rows": [{"m": "2026-08", "v": 4650}]}}), 0),
    ("배수 · 배송처럼 단위 뒤에 글자", lambda r: r["sections"][-1]["blocks"].append(
        {"type": "paragraph", "html": "2023~2025 배수 범위와 3 배송 묶음은 사실 목록 밖이어도 된다"}), 0),
    ("재사용 호출 비용 0", lambda r: r["provenance"]["calls"].append(
        {"id": "C9", "tool": "keyword_info", "params": "C3 재사용", "cost": 0, "raw": "raw/x.json", "status": "ok", "reused_from": "C3"}), 0),
    ("대시보드 레이아웃", lambda r: (r["meta"].__setitem__("layout", "dashboard"), r.__setitem__("kpis", [{"fact": "F1", "label": "월 검색량"}]),
                                  r["sections"][0]["blocks"].append(TASKS), r["sections"][1].__setitem__("fold", True)), 0),
    ("할 일 목록(문서형)", lambda r: r["sections"][0]["blocks"].append(TASKS), 0),
    ("검색 순서 맵", lambda r: r["sections"][0]["blocks"].append(copy.deepcopy(FLOW)), 0),
    ("문서형의 내부 용어는 경고만", lambda r: r["sections"][0]["blocks"].append({"type": "paragraph", "html": "갈래가 셋이다"}), 0),
    ("컨설팅 한 장", lambda r: consulting(r), 0),
    ("기대는 것 채움", lambda r: consulting(r, lambda r: r.__setitem__("basis", {"context": {"state": "예시", "note": "자사 · 경쟁 · 품목 경계"},
        "rules": {"assumed": ["증감 기준", "최소 검색량 기준"], "company": []}, "may_change": ["순위", "강조 대상"]})), 0),
    ("실행 과제 없는 스킬", lambda r: consulting(r, lambda r: (r["meta"].__setitem__("no_tasks", True), r["sections"][0]["blocks"].pop(3))), 0),
    ("실행 과제 없는 스킬에 과제", lambda r: consulting(r, lambda r: r["meta"].__setitem__("no_tasks", True)), 0),
    ("이어 쓸 스킬", lambda r: consulting(r, lambda r: r["sections"][0]["blocks"][5]["questions"][0].update(
        {"skill": "read-search-context", "pass": [{"label": "주요 경로", "file": "journey_edges.csv"}]})), 0),
    ("모르는 스킬 이름", lambda r: consulting(r, lambda r: r["sections"][0]["blocks"][5]["questions"][0].update({"skill": "no-such-skill"})), 0),
    ("실행 조건 속 사실 ID", lambda r: next(b for s in r["sections"] for b in s["blocks"] if b.get("type") == "action")["criteria"].__setitem__("stop", "유입이 {{F1}} 아래로 내려감"), 0),
    ("긴 막대 값 라벨", lambda r: block(r, "bar")["data"].update({"values": [22.0, -9.5], "abs": [12345678, -1900], "value_unit": "%"}), 0),
    ("끝 라벨이 겹치는 선", lambda r: block(r, "line")["data"].update({"series": [{"name": "예측 아주 긴 이름의 계열", "values": [100] * len(block(r, "line")["data"]["x"])},
                                                                         {"name": "전년 같은 달", "values": [101] * len(block(r, "line")["data"]["x"])}]}), 0),
    ("겹치는 점 라벨", lambda r: block(r, "scatter")["data"].__setitem__("points", [{"label": "선크림", "x": 1.0, "y": 10, "size": 50},
                                                                             {"label": "선크림 추천", "x": 1.01, "y": 10.2, "size": 40}]), 0),
    ("예측 구간이 있는 선", lambda r: block(r, "line")["data"].__setitem__("forecast_from", block(r, "line")["data"]["x"][-2]), 0),
    # ── 거부
    ("x 에 없는 예측 시작", lambda r: block(r, "line")["data"].__setitem__("forecast_from", "2099-01"), 1),
    ("컨설팅 의미 없음", lambda r: consulting(r, lambda r: r["sections"][0]["blocks"].pop(2)), 1),
    ("컨설팅 메시지 하나", lambda r: consulting(r, lambda r: r["sections"][0]["blocks"].pop(1)), 1),
    ("so-what 라벨 없음", lambda r: consulting(r, lambda r: r["sections"][0]["blocks"][0].__setitem__("so_what", "가을이 중요하다")), 1),
    ("확인이 할 일", lambda r: consulting(r, lambda r: r["sections"][0]["blocks"][3]["items"][0].__setitem__("title", "가을 정점을 다시 확인한다")), 1),
    ("분기 없는 다음 질문", lambda r: consulting(r, lambda r: r["sections"][0]["blocks"][5]["questions"][0].pop("branches")), 1),
    ("대시보드의 내부 용어", lambda r: (r["meta"].__setitem__("layout", "dashboard"), r["sections"][0]["blocks"].append({"type": "paragraph", "html": "허브 검색어가 크다"})), 1),
    ("대시보드 할 일의 실행 시기", lambda r: (r["meta"].__setitem__("layout", "dashboard"),
                                    r["sections"][0]["blocks"].append({"type": "tasks", "items": [{"id": "T1", "title": "12월 안에 비교 글을 낸다"}]})), 1),
    ("대시보드 결론의 다음 분기", lambda r: (r["meta"].__setitem__("layout", "dashboard"), r.__setitem__("lede_html", "다음 분기에 다시 본다")), 1),
    ("순서 맵 증감률만", lambda r: r["sections"][0]["blocks"].append(flow_with(lambda d: d["nodes"][2]["tag"].pop("abs"))), 1),
    ("순서 맵 뿌리 둘", lambda r: r["sections"][0]["blocks"].append(flow_with(lambda d: d["nodes"][1].pop("parent"))), 1),
    ("순서 맵 없는 부모", lambda r: r["sections"][0]["blocks"].append(flow_with(lambda d: d["nodes"][4].__setitem__("parent", "zz"))), 1),
    ("순서 맵 꼬리표 숫자", lambda r: r["sections"][0]["blocks"].append(flow_with(lambda d: d["nodes"][0].__setitem__("tag", {"text": "1,200건 감소"}))), 1),
    ("모르는 레이아웃", lambda r: r["meta"].__setitem__("layout", "slides"), 1),
    ("숫자 칩의 없는 사실", lambda r: r.__setitem__("kpis", [{"fact": "F99", "label": "월 검색량"}]), 1),
    ("숫자 칩 라벨 속 숫자", lambda r: r.__setitem__("kpis", [{"fact": "F1", "label": "검색량 1,200건 이상"}]), 1),
    ("할 일 제목 속 숫자", lambda r: r["sections"][0]["blocks"].append({"type": "tasks", "items": [{"id": "T1", "title": "검색량 1,200건 갈래에 글"}]}), 1),
    ("할 일 id 중복", lambda r: r["sections"][0]["blocks"].append({"type": "tasks", "items": [{"id": "T1", "title": "가"}, {"id": "T1", "title": "나"}]}), 1),
    ("할 일 너무 많음", lambda r: r["sections"][0]["blocks"].append({"type": "tasks", "items": [{"id": f"T{i}", "title": "가"} for i in range(9)]}), 1),
    ("호출 기록 없음", lambda r: r.pop("provenance"), 1),
    ("호출 필드 누락", lambda r: r["provenance"]["calls"][0].pop("raw"), 1),
    ("호출 ID 중복", lambda r: r["provenance"]["calls"][1].__setitem__("id", "C1"), 1),
    ("음수 비용", lambda r: r["provenance"]["calls"][0].__setitem__("cost", -5), 1),
    ("없는 호출을 출처로", lambda r: r["facts"]["F1"].__setitem__("source", "C99"), 1),
    ("실행 조건 속 숫자", lambda r: next(b for s in r["sections"] for b in s["blocks"] if b.get("type") == "action")["criteria"].__setitem__("stop", "유입 1,200건 미만"), 1),
    ("차트 한계 속 숫자", lambda r: block(r, "line")["meta"].__setitem__("limits", "최근 3개월 12.5% 과소"), 1),
    ("요약 섹션 없음", lambda r: r["sections"].pop(0), 1),
    ("scope 를 섹션으로", lambda r: r["sections"].insert(1, {"kind": "scope", "title": "x", "blocks": []}), 1),
    ("실행을 트렌드 앞에", lambda r: r["sections"].insert(1, {"kind": "action", "title": "초안", "blocks": []}), 1),
    ("뼈대 역순", lambda r: r["sections"].reverse(), 1),
    ("경계 문장 없음", lambda r: r.pop("boundary"), 1),
    ("비교 기간 누락", lambda r: r["scope"].pop("windows"), 1),
    ("출처 없는 사실", lambda r: r["facts"]["F1"].pop("source"), 1),
    ("없는 사실 ID", lambda r: r.__setitem__("lede_html", "요약 {{F99}}"), 1),
    ("제목 속 숫자", lambda r: r["sections"][0].__setitem__("title", "보습크림 10,837건"), 1),
    ("해석 문장 속 숫자", lambda r: block(r, "line")["meta"].__setitem__("takeaway", "가을에 2.11배"), 1),
    ("문단 속 숫자", lambda r: r["sections"][0]["blocks"].append({"type": "paragraph", "html": "최근 여름 16.0% 감소"}), 1),
    ("문단 안 <p>", lambda r: r["sections"][-1]["blocks"].append({"type": "paragraph", "html": "<p>중첩</p>"}), 1),
    ("차트 메타 누락", lambda r: block(r, "line")["meta"].pop("source"), 1),
    ("모르는 차트 유형", lambda r: block(r, "line").__setitem__("chart", "pie"), 1),
    ("계열 길이 불일치", lambda r: block(r, "line")["data"]["series"][0]["values"].pop(), 1),
    ("증감률만 있는 표", lambda r: [c.pop("role") for c in block(r, btype="table")["columns"] if c.get("role") in ("base", "abs_change")], 1),
    ("히트맵 원수치 없음", lambda r: block(r, "heatmap")["data"].pop("raw"), 1),
    ("산점도 크기 범례 없음", lambda r: block(r, "scatter")["data"].pop("size_label"), 1),
    ("증감률 막대 절대량 없음", lambda r: block(r, "bar")["data"].pop("abs"), 1),
    ("발견 카드 필드 누락", lambda r: r["sections"][0]["blocks"][0].pop("alternatives"), 1),
    ("없는 근거 ID", lambda r: r["sections"][0]["blocks"][0]["evidence"].append("F9"), 1),
    ("없는 실행 카드", lambda r: r["sections"][0]["blocks"][0]["actions"].append("A9"), 1),
    ("실행 카드 조건 누락", lambda r: next(b for s in r["sections"] for b in s["blocks"] if b.get("type") == "action")["criteria"].pop("stop"), 1),
]

# 화면 확인으로 찾아 고친 결함 — 고친 결과가 출력에 남아 있는가 (2026-10-13)
LAYOUT = [
    ("모바일 표 글자 세로 쪼개짐", "tbody th,tbody td:first-child{white-space:nowrap}"),
    ("인쇄 때 접힌 영역 숨김", "details::details-content{content-visibility:visible;display:block}"),
    ("표 머리 반복 인쇄", "thead{display:table-header-group}"),
    ("차트 글자 축소 대신 내부 스크롤", ".chart{width:100%;min-width:640px"),
]


def read_xlsx(path):
    """표준 라이브러리로 .xlsx 를 읽는다 → {시트 이름: [[값, …], …]} (숫자는 float/int, 글자는 str)."""
    import zipfile, html as H
    out = {}
    with zipfile.ZipFile(path) as z:
        wb = z.read("xl/workbook.xml").decode("utf-8")
        names = [H.unescape(n) for n in re.findall(r'<sheet name="([^"]*)"', wb)]
        for i, n in enumerate(names, 1):
            x = z.read(f"xl/worksheets/sheet{i}.xml").decode("utf-8")
            rows = []
            for rx in re.findall(r"<row [^>]*>(.*?)</row>", x, re.S):
                row = {}
                for ref, attrs, body in re.findall(r'<c r="([A-Z]+)\d+"([^>]*)>(.*?)</c>', rx, re.S):
                    col = 0
                    for ch in ref:
                        col = col * 26 + ord(ch) - 64
                    if 'inlineStr' in attrs:
                        row[col] = H.unescape(re.search(r"<t[^>]*>(.*?)</t>", body, re.S).group(1))
                    else:
                        v = re.search(r"<v>(.*?)</v>", body).group(1)
                        row[col] = int(v) if re.fullmatch(r"-?\d+", v) else float(v)
                rows.append([row.get(j) for j in range(1, max(row, default=0) + 1)])
            out[n] = rows
    return out


def xlsx_problems(path, r):
    """근거 자료 엑셀이 HTML 과 같은 입력을 담는지 — 사실 값 · 표 행 · 호출 수 · 비용 합."""
    if not path.is_file():
        return ["근거 자료 엑셀(.xlsx)이 HTML 옆에 써지지 않았다"]
    try:
        wb = read_xlsx(path)
    except Exception as e:                                    # 깨진 파일은 무엇이든 실패로 알린다
        return [f"근거 자료 엑셀을 읽지 못했다 ({type(e).__name__}: {e})"]
    p, facts = [], r.get("facts") or {}
    for need in ("읽는 법", "사실 목록", "호출 로그", "비용"):
        if need not in wb:
            p.append(f"엑셀에 «{need}» 시트가 없다")
    if "사실 목록" in wb:
        got = {row[0]: row[1] for row in wb["사실 목록"][1:] if row}
        if set(got) != set(facts):
            p.append(f"엑셀 사실 목록 ID 가 다르다 (빠짐 {sorted(set(facts) - set(got))[:3]})")
        bad = [k for k, f in facts.items() if isinstance(f.get("value"), (int, float)) and not isinstance(f.get("value"), bool)
               and k in got and got[k] != f["value"]]
        if bad:
            p.append(f"엑셀 사실 값이 입력과 다르다: {bad[:3]}")
    tables = []
    def walk(bs):
        for b in bs or []:
            if b.get("type") == "table":
                tables.append(b)
            if b.get("type") == "details":
                walk(b.get("blocks"))
    for s in r.get("sections") or []:
        walk(s.get("blocks"))
    tsheets = [n for n in wb if re.match(r"표 \d+", n)]
    if len(tsheets) != len(tables):
        p.append(f"엑셀 표 시트 {len(tsheets)}장 ≠ 리포트 표 {len(tables)}개")
    for n, b in zip(tsheets, tables):
        rows = wb[n]
        k = next((i + 1 for i, row in enumerate(rows) if not row), None)      # 설명 줄 뒤 빈 줄 다음이 머리글
        body = [row for row in rows[k + 1:]] if k is not None else []
        if len(body) != len(b.get("rows") or []):
            p.append(f"엑셀 «{n}» 행 {len(body)} ≠ 표 행 {len(b.get('rows') or [])}")
            continue
        for row, src in zip(body, b.get("rows") or []):
            for j, c in enumerate(b.get("columns") or []):
                v = src.get(c["key"])
                if isinstance(v, (int, float)) and not isinstance(v, bool) and (j >= len(row) or row[j] != v):
                    p.append(f"엑셀 «{n}» 값 {row[j] if j < len(row) else None} ≠ 입력 {v}"); break
    calls = (r.get("provenance") or {}).get("calls") or []
    if "호출 로그" in wb and len(wb["호출 로그"]) - 1 != len(calls):
        p.append("엑셀 호출 로그 행 수가 호출 수와 다르다")
    if "비용" in wb:
        tot = next((row[1] for row in wb["비용"] if row and row[0] == "이번 산출물 소진"), None)
        if tot != sum(c.get("cost") or 0 for c in calls):
            p.append(f"엑셀 비용 합계 {tot} ≠ 호출 비용 합")
    return p


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if not RENDER.is_file() or not EXAMPLE.is_file():
        print("건너뜀 — render_report.py 또는 assets/report.sample.json 이 없다")
        return 0
    base = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    fails = []
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        for i, (name, fn, want) in enumerate(CASES):
            r = copy.deepcopy(base)
            try:
                fn(r)
            except (KeyError, IndexError, StopIteration) as e:
                fails.append(f"{name}: 견본 구조가 바뀌어 사례를 만들 수 없다 ({type(e).__name__})")
                continue
            src, out = tmp / f"c{i}.json", tmp / f"c{i}.html"
            src.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
            p = subprocess.run([sys.executable, str(RENDER), str(src), "-o", str(out), "--no-metrics", "--no-chart-settings"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if p.returncode != want:
                fails.append(f"{name}: exit {p.returncode} (기대 {want}) {p.stdout.strip().splitlines()[-1:]}")
                continue
            if want == 0:
                page = out.read_text(encoding="utf-8")
                probs = html_problems(page)
                if probs:
                    fails.append(f"{name}: HTML {probs}")
                if name == "컨설팅 한 장" and not ("분석 전제" in page and "미반영" in page and "스킬 기본 사전" in page):
                    fails.append(f"{name}: 분석 전제가 비었을 때 «미반영»으로 그리지 않았다")
                if name == "기대는 것 채움" and not ("예시 설정을 적용했습니다" in page and "가정 기준 2개" in page and "순위 · 강조 대상" in page):
                    fails.append(f"{name}: 기대는 것의 상태가 화면에 없다")
                if name.startswith("실행 과제 없는 스킬") and 'class="recs"' in page:
                    fails.append(f"{name}: 실행을 권하지 않는 스킬에 권고 표를 그렸다")
                if name == "이어 쓸 스킬":
                    nf = out.parent / "next" / "read-search-context.json"
                    if ("read-search-context" not in page or "주요 경로" not in page or "lm-skill-catalog.vercel.app/skills/read-search-context/" not in page
                            or 'class="sk-tg"' not in page):
                        fails.append(f"{name}: 후속 검증 과제에 연계 스킬 링크 · 펼치는 칸 · 인계 항목이 없다")
                    elif not nf.is_file() or json.loads(nf.read_text(encoding="utf-8")).get("questions", [{}])[0].get("pass", [{}])[0].get("label") != "주요 경로":
                        fails.append(f"{name}: next/read-search-context.json 을 쓰지 않았다")
                if name == "모르는 스킬 이름" and "공개 키트에 없는 스킬 이름" not in p.stdout:
                    fails.append(f"{name}: 모르는 스킬 이름을 경고하지 않았다")
                if name == "제목 이스케이프" and "<script>alert(1)" in page:
                    fails.append(f"{name}: 입력 문자열이 이스케이프되지 않았다")
                if name == "긴 막대 라벨" and "…</text>" not in page:
                    fails.append(f"{name}: 긴 라벨을 줄이지 않았다(잘림)")
                if name == "음수만 있는 막대" and 'class="lab" text-anchor="end"' in page:
                    fails.append(f"{name}: 음수 막대 값 라벨이 막대 왼쪽(항목 이름 쪽)에 놓였다")
                if name == "대시보드 레이아웃":
                    for what, frag in (("dashboard 표시", 'class="dash"'), ("숫자 칩", 'class="kpi"'), ("할 일 카드", 'id="task-A1"'),
                                       ("검색어 칩", 'data-kw="보습크림 추천"'), ("접힌 섹션", '<details class="box fold" id="s2">'),
                                       ("데이터 범위는 접힘", "fold"), ("부록 접힘", 'class="box fold" id="s' + str(len(r["sections"]) + 1) + '"'),
                                       ("섹션 바로가기", 'nav class="tabs"'), ("목차 없음", "")):
                        if frag and frag not in page:
                            fails.append(f"{name}: {what} — «{frag}» 없음")
                    if '<details class="tmore"><summary>자세히</summary><p><span class="lab">판단 기준' not in page:
                        fails.append(f"{name}: more 줄이 «자세히»에 접히지 않았다")
                    if 'href="#s2"' in page.split('nav class="tabs"')[1].split("</nav>")[0]:
                        fails.append(f"{name}: 접힌 섹션이 바로가기에 남았다")
                    if 'nav class="toc"' in page:
                        fails.append(f"{name}: 문서형 목차가 남았다")
                    if 'href="#T2"' in page:
                        fails.append(f"{name}: 실행 카드가 없는 할 일에 카드 링크를 달았다")
                if name == "견본":
                    for bad in ("발견 · 근거 <a", "관측 사실", "검증할 가설", "필요한 내부 데이터"):
                        if bad in page:
                            fails.append(f"카드 머리말 · 칸 이름에 연구 말이 남았다: «{bad}»")
                    if re.search(r'class="chip"[^>]*>F\d+<', page):
                        fails.append("근거 칩이 사실 값 대신 코드(F1)를 보인다")
                    if "[추정]</dt><dd>[추정]" in page or "해석 [추정]</dt><dd>[추정]" in page:
                        fails.append("해석 칸 이름과 본문 라벨이 겹친다([추정] [추정])")
                if name == "문서형의 내부 용어는 경고만" and "갈래가 셋이다" not in page:
                    fails.append(f"{name}: 렌더되지 않았다")
                if name == "실행 조건 속 사실 ID" and ("{{F1}}" in page or "유입이 <span class=\"fact\"" not in page):
                    fails.append(f"{name}: 판단 기준 속 사실 ID 가 값으로 바뀌지 않았다")
                if name == "긴 막대 값 라벨":
                    m_ = re.search(r'<svg viewBox="0 0 (\d+) \d+" class="chart" role="img" aria-label="[^"]*"><text[^>]*>[^<]*</text>', page)
                    vb = [int(x) for x in re.findall(r'<svg viewBox="0 0 (\d+) ', page)]
                    if not any(w > 860 for w in vb):
                        fails.append(f"{name}: 값 라벨 칸이 넓어지지 않아 라벨이 잘린다 {vb}")
                if name == "끝 라벨이 겹치는 선":
                    ys_ = [float(y) for y in re.findall(r'<text x="[\d.]+" y="([\d.]+)" class="lab s[01]">', page)]
                    if len(ys_) >= 2 and abs(ys_[0] - ys_[1]) < 15.9:
                        fails.append(f"{name}: 끝 라벨이 겹친다 {ys_}")
                if name == "겹치는 점 라벨":
                    ys_ = [float(y) for y in re.findall(r'<text x="[\d.]+" y="([\d.]+)" class="lab" text-anchor="middle">선크림', page)]
                    if len(ys_) == 2 and abs(ys_[0] - ys_[1]) < 12:
                        fails.append(f"{name}: 점 라벨이 겹친다 {ys_}")
                if name == "예측 구간이 있는 선" and ("예측 →" not in page or 'stroke-dasharray="6 4"' not in page):
                    fails.append(f"{name}: 예측 구간 표시(세로 점선 · 점선 계열)가 없다")
                if name == "컨설팅 한 장":
                    marks = (('class="answer"', 'class="pts"', 'class="impl"', 'class="recs"', 'class="risks"', 'class="next"', 'id="r6"')   # 통합 분석 리포트 서식(theme 있음)
                             if 'class="tot"' in page else ('class="box ans"', 'class="msgs"', 'class="impl"', 'class="recs"', 'class="risks"', 'class="next"', 'class="bk"'))
                    order = [page.find(x) for x in marks]
                    if -1 in order or order != sorted(order):
                        fails.append(f"{name}: 답 → 메시지 → 의미 → 권고 → 위험 · 다음 → 근거 자료 순서가 아니다 {order}")
                    for frag in ("사내 지표 기준값 입력", "미검토 영역: 비용", "앞당겨지면", "(해석)", "근거 강도"):
                        if frag not in page:
                            fails.append(f"{name}: «{frag}» 없음")
                if name == "검색 순서 맵":
                    for frag in ('class="chart flow"', 'class="fn root"', 'class="fl on s0"', 'class="mk s0"', '+15.0%', '절대 증감 +310건', 'class="nl two">아주 긴 이름의 보습크림<', 'class="nl two">성분 비교<', "검색량 없음"):
                        if frag not in page:
                            fails.append(f"{name}: «{frag}» 없음")
                if name == "할 일 목록(문서형)" and ('id="task-A1"' not in page or 'nav class="toc"' not in page):
                    fails.append(f"{name}: 문서형에서 할 일 목록이 나오지 않았다")
                if name == "견본":
                    for sid in ("calls-seq", "calls-log", "cost"):
                        if f'id="{sid}"' not in page:
                            fails.append(f"호출 기록 뷰 #{sid} 가 없다")
                    csv_f, cost_f = out.with_suffix(".calls.csv"), out.with_suffix(".cost.json")
                    if not csv_f.is_file() or not cost_f.is_file():
                        fails.append("호출 로그 CSV · 비용 보고서 JSON 이 HTML 옆에 써지지 않았다")
                    else:
                        cost = json.loads(cost_f.read_text(encoding="utf-8"))
                        want = sum(c.get("cost") or 0 for c in base["provenance"]["calls"])
                        if cost.get("total") != want:
                            fails.append(f"비용 보고서 합계 {cost.get('total')} ≠ 호출 비용 합 {want}")
                        if len(csv_f.read_text(encoding="utf-8-sig").strip().splitlines()) != len(base["provenance"]["calls"]) + 1:
                            fails.append("호출 로그 CSV 행 수가 호출 수와 다르다")
                    fails += xlsx_problems(out.with_suffix(".xlsx"), r)
                    for what, css in LAYOUT:
                        if css not in page:
                            fails.append(f"레이아웃 회귀 — {what}: «{css}» 없음")
    # 회사 양식 자리 — 덧붙인 CSS 가 실리고, 바깥 주소 · 태그가 든 CSS 는 거부한다
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        src = tmp / "s.json"
        src.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
        for name, css, want, must in [("회사 양식 덧붙임", "h1{letter-spacing:.01em}", 0, '<style id="company-style">h1{letter-spacing:.01em}'),
                                      ("회사 양식 바깥 주소 거부", "@font-face{src:url(https://example.com/f.woff)}", 2, None),
                                      ("회사 양식 태그 거부", "h1{}</style><script>x()</script>", 2, None)]:
            sf, out = tmp / "s.css", tmp / "s.html"
            sf.write_text(css, encoding="utf-8")
            p = subprocess.run([sys.executable, str(RENDER), str(src), "-o", str(out), "--style", str(sf), "--no-metrics", "--no-chart-settings"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if p.returncode != want:
                fails.append(f"{name}: exit {p.returncode} (기대 {want})")
            elif must and must not in out.read_text(encoding="utf-8"):
                fails.append(f"{name}: 덧붙인 스타일이 HTML 에 없다")
        p = subprocess.run([sys.executable, str(RENDER), str(src), "-o", str(tmp / "n.html"), "--style", str(tmp / "s.css"), "--no-style", "--no-metrics", "--no-chart-settings"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode != 0 or "company-style" in (tmp / "n.html").read_text(encoding="utf-8"):
            fails.append("--no-style 가 회사 양식을 끄지 않았다")
    # 회사 차트 설정 — 맥락 파일 report.charts: 강조 · % 소수 자리 · 달 표기만 바꾸고, 고정 규칙을 끄는 칸은 거부한다
    import importlib.util
    spec = importlib.util.spec_from_file_location("rr_under_test", RENDER)
    rr = importlib.util.module_from_spec(spec); spec.loader.exec_module(rr)
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)

        def settings(obj):
            f = tmp / "ctx.json"; f.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
            try:
                return rr.chart_settings(str(f), False)
            except ValueError as e:
                return e
        got = settings({"brands": {"ours": ["가나 브랜드", "⬜"]}})
        if isinstance(got, Exception) or got["highlight"] != ["가나 브랜드"]:
            fails.append(f"차트 강조가 brands.ours 를 따르지 않았다: {got}")
        for bad in ({"report": {"charts": {"abs": False}}}, {"report": {"charts": {"percent_digits": 0}}},
                    {"report": {"charts": {"month_label": "MM/YYYY"}}}):
            if not isinstance(settings(bad), ValueError):
                fails.append(f"차트 설정 {bad['report']['charts']} 을 거부하지 않았다")
        rr.CHART_OPT.update({"month_label": "YY.MM", "highlight": ["가나"], "percent_digits": 2})
        if rr.xlab("2026-03") != "26.03" or rr.xlab("3분기") != "3분기" or not rr.is_own("가나 브랜드 검색") or rr.is_own("다라"):
            fails.append("달 표기 · 강조 이름 맞추기가 틀렸다")
        if rr.fmt(1.234, "%") != "1.23%":
            fails.append("% 소수 자리 설정이 숫자 표기에 들지 않았다")
        bar = rr.svg_bar({"labels": ["가나", "다라"], "values": [1.5, -2.0], "abs": [10, -20], "value_unit": "%"})
        line = rr.svg_line({"x": ["2026-01", "2026-02"], "series": [{"name": "가나", "values": [1, 2]}, {"name": "다라", "values": [2, 1]}]})
        if bar.count(" own") < 2 or 'class="ln s0 own"' not in line or ">26.01<" not in line:
            fails.append("강조 · 달 표기가 막대 · 선 그림에 들지 않았다")
        rr.CHART_OPT.update({"month_label": "YYYY-MM", "highlight": [], "percent_digits": 1})
    if fails:
        print(f"렌더러 회귀 실패 {len(fails)}건")
        for f in fails:
            print(f"  ✗ {f}")
        return 1
    ok = sum(1 for c in CASES if c[2] == 0)
    print(f"통과 — 렌더 {ok}건 · 거부 {len(CASES) - ok}건 · 레이아웃 {len(LAYOUT)}건 (API·브라우저 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
