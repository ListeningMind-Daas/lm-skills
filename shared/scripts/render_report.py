#!/usr/bin/env python3
# shared-asset: lm-skills/shared — 이 파일은 사본이다. 고칠 때는 정본을 고치고 재배포할 것.
"""공통 리포트 렌더러 — report.json → 단독 HTML. 렌더링 계약(references/report-contract.md)을 검사한다.

스킬은 «무엇을 넣을지»를 report.json 으로 정하고, 이 스크립트는 «어떻게 보여줄지»와 계약 위반을 맡는다.
값은 만들지 않는다 — 차트·표·문구의 숫자는 모두 입력(스킬 스크립트의 저장 계산 결과)에서 온다.

    python3 scripts/render_report.py report.json -o report.html   # + report.calls.csv · report.cost.json
    python3 scripts/render_report.py report.json --check        # 검사만 (HTML 안 씀)
    python3 scripts/render_report.py --schema                    # 입력 형식

exit 0 = 렌더 · 1 = 계약 위반(목록 출력) · 2 = 입력 오류. stdlib 전용 · 외부 스크립트·폰트 없음.
"""
from __future__ import annotations

import argparse, html, json, math, pathlib, re, sys

SPINE = ["summary", "scope", "trend", "structure", "action", "appendix"]
REQUIRED_KINDS = {"summary", "appendix"}              # scope 는 입력 `scope` 로 렌더러가 만든다
KIND_LABEL = {"summary": "분석 요약", "scope": "데이터 범위", "trend": "트렌드 분석",
              "structure": "관심 구조", "action": "기회와 실행", "appendix": "근거 부록"}
SCOPE_FIELDS = ["collected_at", "latest_month", "gl", "selection", "missing", "excluded", "windows"]
SCOPE_LABEL = {"collected_at": "수집일", "latest_month": "최신 관측 월", "gl": "국가", "selection": "검색어 선정",
               "missing": "누락", "excluded": "제외", "windows": "비교 기간", "dictionary": "분류 사전"}
SCOPE_OPTIONAL = ["dictionary"]                       # 있으면 데이터 범위에 줄을 더한다(회사 사전 · client_dict.py stamp)
CHART_META = ["title", "takeaway", "period", "unit", "method", "source", "limits"]
META_LABEL = {"period": "기간", "unit": "단위", "method": "계산법", "source": "출처", "limits": "한계"}
FINDING = ["id", "evidence", "observed", "interpretation", "alternatives", "limits"]
ACTION = ["id", "evidence", "hypothesis", "deliverable", "owner_role", "internal_data", "criteria"]
CRITERIA = {"expand": "확대", "revise": "수정", "stop": "중단"}
BLOCK_TAGS = re.compile(r"<\s*(p|div|table|section|ul|ol|h[1-6]|figure|details)\b", re.I)
# 문구 숫자 — 콤마·소수·%·배가 붙었거나 100 이상이면 사실 목록을 거쳐야 한다. 연도·월·작은 정수는 허용.
NUM = re.compile(r"(?<![\w.{])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+)(\s*(?:%p|%|배|건|개|명|원)(?![가-힣]))?")
ALLOWED_INT = re.compile(r"^(?:19|20)\d\d$")
CALL_FIELDS = ["id", "tool", "params", "cost", "raw", "status"]
CALL_COLS = [("id", "ID"), ("step", "단계"), ("at", "시각"), ("tool", "도구"), ("params", "호출 조건"),
             ("returned", "반환 수"), ("cost", "비용"), ("data_through", "데이터 마지막 달"), ("raw", "원본 파일"), ("status", "상태")]
SCREEN_CALL_COLS = [(k, "저장 파일" if k == "raw" else lab) for k, lab in CALL_COLS if k != "raw"]   # 화면 표 · 파일 경로 칸은 CSV 에만 둔다
TOOL_LABEL = {"keyword_info": "검색량 조회", "keyword_info_monthly": "월별 검색량 조회", "intent_finder": "연관 검색어 조회",
              "path_finder": "검색 경로 조회", "cluster_finder": "검색어 묶음 조회", "trend_finder": "급상승 이슈 조회",
              "serp": "검색 결과 화면 조회", "serp_live": "실시간 검색 결과 조회"}
GL_LABEL = {"kr": "한국", "us": "미국", "jp": "일본"}
CONTRACT_VERSION = "1.4"                                           # references/report-contract.md 의 version 과 같아야 한다
LAYOUTS = ("report", "dashboard", "consulting")                    # meta.layout — report(기본 · 목차 문서형) · dashboard(한 열 · 숫자 칩 · 할 일 카드 · 접는 섹션)
# 화면 말 — 내부 · 연구 용어와 실행 시기. 경고로 알리고, dashboard 레이아웃(새 기준 리포트)에서는 렌더를 막는다(계약 §3-9)
JARGON = ["갈래", "줄기", "허브", "노드", "canonical", "off_seed", "stem_count", "path_count", "volume_avg"]
SCHEDULE = re.compile(r"\d+\s*월\s*(?:안|중|까지|말|초)|\d+\s*분기|(?:이번|다음)\s*(?:달|주|분기)|\d+\s*(?:일|주)\s*(?:안|이내|뒤)|\b30\s*/\s*60\s*/\s*90\b")
SO_WHAT = re.compile(r"\((?:해석|가설)\)\s*\.?$")
CHECK_TASK = re.compile(r"(?:확인|살펴|점검|재확인|지켜보|모니터링|다시\s*(?:잰|재|본|보))[가-힣]*\s*\.?$")
LABEL_TITLES = {"요약", "분석 요약", "결론", "부록", "근거 부록", "트렌드", "트렌드 분석", "관심 구조", "기회와 실행", "라벨", "핵심 수치"}
WARN_PHRASES = ["통계적으로 유의", "유의미한 차이", "시장 규모는", "시장 점유율", "구매 요인 1위", "성장 등급"]

SCHEMA = """report.json
{
  "meta": {"title": "…", "subtitle": "…", "skill": "스킬 이름", "version": "0.1", "layout": "report|dashboard"},   ← layout 선택 · 기본 report
  "kpis": [{"fact": "F1", "label": "시드 월 검색량"}],                              ← 선택 · 첫 화면 숫자 칩(값은 사실 목록에서만 · 6개까지)
  "boundary": "과거 가을 패턴과 최근 여름 변화이며 올해 가을은 미관측",          ← 필수 · 첫 화면
  "lede_html": "짧은 요약 (인라인 HTML)",                                          ← 필수
  "scope": {"collected_at": "2026-10-12", "latest_month": "2026-08", "gl": "kr",
            "selection": "…", "missing": "…", "excluded": "…",
            "windows": {"base": "2025-06~08", "compare": "2026-06~08"}},           ← 필수 7필드
  "facts": {"F1": {"value": 10837, "unit": "건", "label": "[실제 데이터]", "source": "raw/…", "calc": "…", "signed": false, "digits": 1}},   ← signed: 증감이면 + 부호를 붙인다 · digits(선택): 소수 자리수(%·%p 는 주지 않으면 한 자리)
  "provenance": {"calls": [{"id": "C1", "step": "확장", "at": "2026-10-12 14:03", "tool": "intent_finder",
                  "params": "seed=보습크림 · limit 50", "purpose": "연관 검색어로 후보 넓히기", "returned": 27,
                  "cost": 84, "raw": "raw/intent_보습크림.json", "data_through": null, "status": "ok"}],
                 "estimate": 500, "monthly_used": 12345, "currency": "크레딧"},          ← 필수 · 호출 순서 · 로그 · 비용 보고서
     저장본만 썼으면 호출마다 "cost": 0 · "reused_from": "원래 호출 ID 또는 파일" · 사실의 source 는 "C1" 처럼 호출 ID 로 쓸 수 있다
  "sections": [ {"kind": "summary|trend|structure|action|appendix", "title": "결론을 말하는 헤딩", "fold": false, "blocks": [ … ]} ]
     fold — dashboard 에서 접어 둘 섹션(report 에서는 무시 · 데이터 범위는 dashboard 에서 늘 접힌다 · 부록은 fold 를 안 주면 접힌다)
}
블록 — 문단의 숫자는 {{F1}} 로만 쓴다
  {"type": "paragraph", "html": "인라인 HTML · {{F1}}"}
  {"type": "table", "caption": "…", "columns": [{"key": "q", "label": "검색어", "role": "base|compare|abs_change|pct_change|"}],
   "rows": [{"q": "…", "b": 1, "note": "작은 기준값"}], "meta": {period, unit, method, source, limits}}
  {"type": "chart", "chart": "line|bar|heatmap|scatter|flow", "meta": {title, takeaway, period, unit, method, source, limits}, "data": {…}}
     line    {"x": [...], "series": [{"name": "…", "values": [... null 허용]}], "normalized": false, "raw": 표(선택),
              "forecast_from": "x 값"(선택 — 그 달부터는 예측: 세로 점선과 «예측» 표시 · 그 뒤 선은 점선)}
     bar     {"labels": [...], "values": [...], "abs": [...](증감률 막대면 필수), "value_unit": "%"}
     heatmap {"rows": [...], "cols": [...], "values": [[지수]], "raw": [[절대량]]}
     scatter {"points": [{"label", "x", "y", "size"}], "x_label", "y_label", "size_label"}
     flow    {"stages": ["앞 검색", "분석 키워드", "다음 검색"], "value_label": "월", "count_label": "경로",
              "nodes": [{"id", "stage": 열 번호, "label", "value": 수(없으면 null), "count": 선 굵기 수, "parent": 이어지는 노드 id(뿌리는 없음),
                         "note": "짧은 말", "tag": {"pct": 15.0, "abs": 8580} 또는 {"text": "방향 보류"}, "group": "A1"}],
              "marks": [{"node": "id", "text": "A1", "group": "A1"}]}      ← 검색 순서 맵 · 뿌리 하나 · 선 굵기 = count · 같은 group 은 같은 색
  {"type": "finding", "id": "D1", "evidence": ["F1"], "observed", "interpretation", "alternatives", "limits", "actions": ["A1"]}
  {"type": "action", "id": "A1", "evidence": ["F1"], "hypothesis", "deliverable", "owner_role", "internal_data",
   "criteria": {"expand", "revise", "stop"}}
  {"type": "details", "summary": "…", "blocks": [ … ]}
  {"type": "message", "id": "M1", "head": "개조식 결론 한 줄", "points": ["사실 문장 {{F1}}", "…"](2~5),
   "so_what": "그래서 무엇을 뜻하나 … (해석) 또는 (가설)", "strength": "높음|중간|낮음"(선택), "note": "근거 강도 이유"(선택), "chart": 차트 블록(선택)}
  {"type": "implication", "html": "먼저 검토할 방향 … 을 권합니다", "unreviewed": ["비용", "…"]}      ← 고객사에 주는 의미
  {"type": "risks", "items": ["검색은 판매가 아니다 …", "…"]}                                      ← 위험과 모르는 것
  {"type": "next", "steps": ["A1 → A2 → A3 순서 …"], "questions": [{"q": "다음에 답할 질문", "how": "확인 방법",
   "cost": "비용", "branches": [{"if": "결과", "then": "이어질 행동"}]}]}                       ← 다음 단계 · 다음 질문
  layout "consulting" — 한 장은 요약 섹션에서 만든다: 답(lede · support · kpis) → 핵심 그림(요약에서 메시지 앞에 둔 차트 · 둘까지) → 메시지 2~4 → 의미 → 권고 표(tasks) → 위험 · 다음.
     다른 섹션과 요약의 나머지 블록은 근거 자료(접힘)
  "support": ["답을 받치는 사실 문장 {{F1}}"](선택 · 4개까지)
  {"type": "tasks", "items": [{"id": "A1", "title": "할 일 한 줄", "lines": [{"label": "근거", "html": "인라인 HTML · {{F1}}", "more": false}],
   "owner": "담당", "keywords": ["검색어"]}]}                                      ← 할 일 목록(1~8개) · 같은 id 의 실행 카드가 있으면 링크
     more: true 인 줄은 카드 안 «자세히»에 접힌다(첫 화면 글자를 줄일 때)
     kpi(선택): {"metric": "무엇으로 잴까", "baseline": "지금 값 · {{F1}} 또는 비움(사내 지표 입력)", "rule": "늘면 확대, 아니면 중단"} · why(선택): 근거 한 줄
     할 일 제목이 «확인한다 · 살펴본다 · 다시 잰다»로 끝나면 할 일이 아니다 — next 의 질문으로(dashboard · consulting 은 렌더를 막는다)
     keywords 는 칩으로 나온다 — 페이지에 data-kw-target 영역(예: 넣은 맵)이 있으면 누를 때 그 영역의 iframe 에 {type:"rr-keyword", kw} 를 보낸다
"""


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


# 회사 차트 설정 — 맥락 파일 report.charts (계약 §4-1). 보이는 방식만 바꾸고 숫자 · 계산 · 고정 규칙은 바꾸지 않는다.
CHART_OPT = {"highlight": [], "percent_digits": 1, "month_label": "YYYY-MM"}
MONTH_LABELS = ("YYYY-MM", "YY.MM", "YYYY년 M월", "M월")


def xlab(v):
    """달 라벨(YYYY-MM)을 회사 설정 모양으로. 달이 아니면 그대로."""
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(v))
    style = CHART_OPT.get("month_label")
    if not m or style == "YYYY-MM":
        return str(v)
    y, mo = m.group(1), int(m.group(2))
    return {"YY.MM": f"{y[2:]}.{mo:02d}", "YYYY년 M월": f"{y}년 {mo}월", "M월": f"{mo}월"}[style]


def is_own(name) -> bool:
    n = str(name or "").casefold().replace(" ", "")
    return any(h and h in n for h in (str(x).casefold().replace(" ", "") for x in CHART_OPT.get("highlight") or []))


def fmt(v, unit="", digits=None):
    """값을 화면 글자로. 단위가 % · %p 면 소수 한 자리 고정, digits 를 주면 그 자리수. 문자열은 그대로 둔다."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "없음"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)) and isinstance(digits, int) and not isinstance(digits, bool) and digits >= 0:
        s = f"{v:,.{digits}f}"
    elif isinstance(v, (int, float)) and str(unit or "").strip() in ("%", "%p"):
        s = f"{v:,.{CHART_OPT.get('percent_digits', 1)}f}"
    elif isinstance(v, int) or (isinstance(v, float) and v.is_integer() and abs(v) >= 100):
        s = f"{int(v):,}"
    elif isinstance(v, float):
        s = f"{v:,.2f}".rstrip("0").rstrip(".") if abs(v) < 10 else f"{v:,.1f}"
    else:
        return esc(v)
    return s + (unit or "")


def tool_label(tool):
    """화면에 보이는 도구 이름. 아는 이름(또는 그 이름으로 시작하는 변형)은 업무 말로, 모르면 그대로."""
    t = str(tool or "")
    for k in sorted(TOOL_LABEL, key=len, reverse=True):
        if t == k or t.startswith(k + "_"):
            return TOOL_LABEL[k]
    return t


def gl_label(v):
    return GL_LABEL.get(str(v or "").strip().lower(), str(v or "").upper())


TOOL_WORD = re.compile(r"(?<![\w/.])(" + "|".join(sorted(map(re.escape, list(TOOL_LABEL) + ["keyword_info/monthly_volume"]), key=len, reverse=True)) + r")(?:_\w+)?(?![\w/])")


def screen_words(text, gl=None):
    """출처 · 호출 조건 · 부제 같은 딸린 글의 도구 이름과 국가 코드를 화면 말로 바꾼다. 입력 데이터는 그대로 둔다."""
    t = "" if text is None else str(text)
    t = TOOL_WORD.sub(lambda m: tool_label("keyword_info_monthly" if "/" in m.group(1) else m.group(1)), t)
    g = str(gl or "").strip()
    if g and g.isascii() and g.isalpha() and len(g) <= 3:
        t = re.sub(r"(?:(?<=^)|(?<=[ ·]))" + re.escape(g) + r"(?=$|[ ·])", gl_label(g), t)
    return t


def col_digits(vals, unit=""):
    """한 열 · 한 표의 숫자가 같은 소수 자리수로 찍히게 하는 자리수. 소수가 없으면 None."""
    if str(unit or "").strip() in ("%", "%p"):
        return None
    d = 0
    for v in vals:
        if isinstance(v, float) and not isinstance(v, bool) and not math.isnan(v) and not (v.is_integer() and abs(v) >= 100):
            t = fmt(v)
            d = max(d, len(t.rsplit(".", 1)[1]) if "." in t else 0)
    return d or None


def fact_text(f):
    """사실 한 건의 화면 표기. 본문 · 근거 칩 · 사실 목록이 같은 부호 · 같은 자리수로 찍는다."""
    f = f or {}
    v = f.get("value")
    sign = "+" if f.get("signed") and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else ""
    return sign + fmt(v, f.get("unit", ""), f.get("digits"))


# ───────────────────────── 검사
class Check:
    def __init__(self):
        self.errors, self.warnings = [], []
        self.strict = False                       # dashboard 레이아웃이면 화면 말 위반을 오류로

    def err(self, where, msg):
        self.errors.append(f"{where}: {msg}")

    def warn(self, where, msg):
        self.warnings.append(f"{where}: {msg}")


def prose_numbers(text: str):
    """사실 목록을 거치지 않은 숫자 — {{F1}} 와 태그 속성은 빼고 본다."""
    t = re.sub(r"\{\{\s*\w+\s*\}\}", " ", text)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\b(?:19|20)\d\d-\d\d\b", " ", t)                      # 2026-08 같은 월 표기
    bad = []
    for m in NUM.finditer(t):
        n, suf = m.group(1), (m.group(2) or "").strip()
        plain = n.replace(",", "")
        if "," in n or "." in n or suf in ("%", "%p", "배"):
            bad.append(m.group(0).strip())
        elif ALLOWED_INT.match(plain) or int(plain) <= 12:
            continue
        elif int(plain) >= 100 or suf:
            bad.append(m.group(0).strip())
    return bad


def check_text(c: Check, where, text, facts):
    if text is None:
        return
    for ref in re.findall(r"\{\{\s*(\w+)\s*\}\}", str(text)):
        if ref not in facts:
            c.err(where, f"없는 사실 ID {{{{{ref}}}}}")
    bad = prose_numbers(str(text))
    if bad:
        c.err(where, f"사실 목록을 거치지 않은 숫자 {bad[:4]} — facts 에 등록하고 {{{{ID}}}} 로 부를 것")
    if BLOCK_TAGS.search(str(text)):
        c.err(where, "문단 안에 블록 태그(<p>·<div>·<table> 등) — 인라인 HTML만 쓴다")
    for ph in WARN_PHRASES:
        if ph in str(text):
            c.warn(where, f"금지 표현 후보 «{ph}» — 근거가 없으면 지운다(계약 §3-7)")
    check_wording(c, where, text)


def check_wording(c: Check, where, text):
    plain = re.sub(r"<[^>]+>", " ", str(text or ""))
    say = c.err if c.strict else c.warn
    hit = [w for w in JARGON if w in plain]
    if hit:
        say(where, f"내부 용어 {hit} — 업무 말로 바꾼다(계약 §3-9)")
    m = SCHEDULE.search(plain)
    if m:
        say(where, f"실행 시기 «{m.group(0)}» — 할 일은 순서로만 말한다(계약 §3-9)")


def check_meta(c: Check, where, meta, facts=None):
    meta = meta or {}
    miss = [k for k in CHART_META if not str(meta.get(k) or "").strip()]
    if miss:
        c.err(where, f"차트·표 메타 누락 {miss} (계약 §4)")
    for k in CHART_META:
        if k != "takeaway":                                  # takeaway 는 호출한 쪽이 따로 본다
            check_text(c, f"{where} · meta.{k}", meta.get(k), facts or {})


def check_block(c: Check, where, b, facts, ids):
    t = b.get("type")
    if t == "paragraph":
        check_text(c, where, b.get("html"), facts)
    elif t == "table":
        roles = {col.get("role") for col in b.get("columns", []) if col.get("role")}
        if "pct_change" in roles and not {"base", "compare", "abs_change"} <= roles:
            c.err(where, f"증감률 열만 있다 — base · compare · abs_change 열을 함께 둔다(계약 §3-1) · 있는 열 {sorted(roles)}")
        if b.get("meta"):
            check_meta(c, where, {**{"title": b.get("caption"), "takeaway": b.get("meta", {}).get("takeaway", "-")}, **b["meta"]}, facts)
        for r in b.get("rows", []):
            check_text(c, where + " · note", r.get("note"), facts)
    elif t == "chart":
        check_meta(c, where, b.get("meta"), facts)
        check_text(c, where + " · takeaway", (b.get("meta") or {}).get("takeaway"), facts)
        d, kind = b.get("data") or {}, b.get("chart")
        if kind == "line":
            n = len(d.get("x") or [])
            for s in d.get("series") or []:
                if len(s.get("values") or []) != n:
                    c.err(where, f"계열 «{s.get('name')}» 길이가 x 와 다르다 — 같은 기간으로 맞춘다")
            if d.get("forecast_from") is not None and d["forecast_from"] not in (d.get("x") or []):
                c.err(where, f"forecast_from «{d['forecast_from']}» 이 x 에 없다")
        elif kind == "bar":
            if d.get("value_unit") in ("%", "%p") and not d.get("abs"):
                c.err(where, "증감률 막대에 절대 변화량(abs)이 없다(계약 §4)")
        elif kind == "heatmap":
            if not d.get("raw"):
                c.err(where, "히트맵에 절대 검색량(raw)이 없다 — 정규화 지수만으로 판단하지 않는다(계약 §3-5)")
        elif kind == "scatter":
            if not d.get("size_label") or not d.get("x_label") or not d.get("y_label"):
                c.err(where, "산점도에 x_label · y_label · size_label(크기 범례)이 모두 있어야 한다")
        elif kind == "flow":
            nodes, stages = d.get("nodes") or [], d.get("stages") or []
            ids = [n.get("id") for n in nodes]
            if len(set(ids)) != len(ids) or not all(ids):
                c.err(where, "흐름 노드 id 가 비었거나 겹친다")
            roots = [n for n in nodes if not n.get("parent")]
            if len(roots) != 1:
                c.err(where, f"흐름 맵의 뿌리(parent 없는 노드)는 하나 — 받은 {len(roots)}개")
            for n in nodes:
                if n.get("parent") and n["parent"] not in ids:
                    c.err(where, f"노드 {n.get('id')} 의 parent {n['parent']} 가 없다")
                if not isinstance(n.get("stage"), int) or not 0 <= n["stage"] < len(stages):
                    c.err(where, f"노드 {n.get('id')} 의 stage 가 stages 범위 밖")
                t = n.get("tag") or {}
                if "pct" in t and not isinstance(t.get("abs"), (int, float)):
                    c.err(where, f"노드 {n.get('id')} 증감률 꼬리표에 절대 증감(abs)이 없다(계약 §3-1)")
                if "text" in t:
                    check_text(c, f"{where} · tag", t["text"], facts)
                check_text(c, f"{where} · note", n.get("note"), facts)
            for m in d.get("marks") or []:
                if m.get("node") not in ids:
                    c.err(where, f"표시 {m.get('text')} 의 노드 {m.get('node')} 가 없다")
        else:
            c.err(where, f"알 수 없는 차트 유형 {kind!r}")
    elif t == "finding":
        miss = [k for k in FINDING if not b.get(k)]
        if miss:
            c.err(where, f"발견 카드 필드 누락 {miss} (계약 §5)")
        for e in b.get("evidence") or []:
            if e not in facts:
                c.err(where, f"근거 사실 ID {e} 가 facts 에 없다")
        for k in ("observed", "interpretation", "alternatives", "limits"):
            check_text(c, f"{where} · {k}", b.get(k), facts)
    elif t == "action":
        miss = [k for k in ACTION if not b.get(k)]
        crit = b.get("criteria") or {}
        miss += [f"criteria.{k}" for k in CRITERIA if not crit.get(k)]
        if miss:
            c.err(where, f"실행 카드 필드 누락 {miss} (계약 §5)")
        for e in b.get("evidence") or []:
            if e not in facts:
                c.err(where, f"근거 사실 ID {e} 가 facts 에 없다")
        for k in ("hypothesis", "deliverable", "owner_role", "internal_data"):
            check_text(c, f"{where} · {k}", b.get(k), facts)
        for k in CRITERIA:
            check_text(c, f"{where} · criteria.{k}", crit.get(k), facts)
    elif t == "details":
        for i, x in enumerate(b.get("blocks") or []):
            check_block(c, f"{where} › {i}", x, facts, ids)
    elif t == "tasks":
        items = b.get("items") or []
        if not 1 <= len(items) <= 8:
            c.err(where, f"할 일 목록은 1~8개 — 받은 {len(items)}개")
        seen = set()
        for k, it in enumerate(items):
            w = f"{where} · items[{k}]"
            if not str(it.get("id") or "").strip() or not str(it.get("title") or "").strip():
                c.err(w, "할 일에 id · title 이 있어야 한다")
            if it.get("id") in seen:
                c.err(w, f"할 일 id {it.get('id')} 중복")
            seen.add(it.get("id"))
            check_text(c, f"{w} · title", it.get("title"), facts)
            check_text(c, f"{w} · owner", it.get("owner"), facts)
            for ln in it.get("lines") or []:
                if not str(ln.get("label") or "").strip():
                    c.err(w, "lines 의 label 이 비었다")
                check_text(c, f"{w} · {ln.get('label')}", ln.get("html"), facts)
            kws = it.get("keywords") or []
            if not isinstance(kws, list) or not all(isinstance(x, str) and x.strip() for x in kws):
                c.err(w, "keywords 는 빈 칸 없는 문자열 목록")
            check_text(c, f"{w} · why", it.get("why"), facts)
            for k in ("metric", "baseline", "rule"):
                check_text(c, f"{w} · kpi.{k}", (it.get("kpi") or {}).get(k), facts)
            plain = re.sub(r"<[^>]+>", "", str(it.get("title") or "")).strip()
            if CHECK_TASK.search(plain):
                (c.err if c.strict else c.warn)(w, f"«{plain}» 은 확인이지 할 일이 아니다 — 결과마다 무엇을 할지 정해 next 의 질문으로 옮긴다(계약 §5)")
    elif t == "message":
        if not str(b.get("head") or "").strip():
            c.err(where, "메시지 헤드라인(head)이 없다")
        pts = b.get("points") or []
        if not 2 <= len(pts) <= 5:
            c.err(where, f"메시지 사실(points)은 2~5개 — 받은 {len(pts)}개")
        so = re.sub(r"<[^>]+>", "", str(b.get("so_what") or "")).strip()
        if not SO_WHAT.search(so):
            c.err(where, "so_what 은 «그래서 무엇을 뜻하나»를 쓰고 (해석) 또는 (가설)로 끝낸다(계약 §5)")
        for k in ("head", "so_what", "note"):
            check_text(c, f"{where} · {k}", b.get(k), facts)
        for i, x in enumerate(pts):
            check_text(c, f"{where} · points[{i}]", x, facts)
        if b.get("strength") not in (None, "높음", "중간", "낮음"):
            c.err(where, "strength 는 높음 · 중간 · 낮음 중 하나")
        if b.get("chart"):
            check_block(c, f"{where} › chart", b["chart"], facts, ids)
    elif t == "implication":
        if not str(b.get("html") or "").strip():
            c.err(where, "의미(html)가 비었다")
        check_text(c, where, b.get("html"), facts)
        for x in b.get("unreviewed") or []:
            check_text(c, f"{where} · unreviewed", x, facts)
    elif t == "risks":
        its = b.get("items") or []
        if not its:
            c.err(where, "위험과 모르는 것(items)이 비었다")
        for i, x in enumerate(its):
            check_text(c, f"{where} · items[{i}]", x, facts)
    elif t == "next":
        if not (b.get("steps") or b.get("questions")):
            c.err(where, "다음 단계(steps) 또는 다음 질문(questions)이 있어야 한다")
        for i, x in enumerate(b.get("steps") or []):
            check_text(c, f"{where} · steps[{i}]", x, facts)
        for i, q in enumerate(b.get("questions") or []):
            if not str(q.get("q") or "").strip():
                c.err(f"{where} · questions[{i}]", "질문(q)이 비었다")
            if not q.get("branches"):
                c.err(f"{where} · questions[{i}]", "결과마다 이어질 행동(branches)이 있어야 한다 — 확인으로 끝나는 질문은 쓰지 않는다")
            for k in ("q", "how", "cost"):
                check_text(c, f"{where} · questions[{i}].{k}", q.get(k), facts)
            for br in q.get("branches") or []:
                check_text(c, f"{where} · questions[{i}].if", br.get("if"), facts)
                check_text(c, f"{where} · questions[{i}].then", br.get("then"), facts)
    else:
        c.err(where, f"알 수 없는 블록 유형 {t!r}")


def collect_ids(blocks, out):
    for b in blocks or []:
        if b.get("type") in ("finding", "action") and b.get("id"):
            out.setdefault(b["type"], set()).add(b["id"])
        if b.get("type") == "details":
            collect_ids(b.get("blocks"), out)


def validate(r: dict) -> Check:
    c = Check()
    c.strict = (r.get("meta") or {}).get("layout") in ("dashboard", "consulting")
    facts = r.get("facts") or {}
    if not str(r.get("boundary") or "").strip():
        c.err("boundary", "첫 화면 경계 문장이 없다 — 무엇을 관측했고 무엇을 아직 못 했는지(계약 §2)")
    if not str(r.get("lede_html") or "").strip():
        c.err("lede_html", "요약이 없다")
    check_text(c, "boundary", r.get("boundary"), facts)
    if r.get("metrics") is not None:                     # 지표 정의서가 붙었으면 사실마다 지표가 있어야 한다(계약 §9)
        mids = {m.get("id") for m in r.get("metrics") or []}
        for k, f in facts.items():
            if f.get("metric") not in mids:
                c.err("metrics", f"사실 {k}: 지표가 없다 — references/metrics.json 의 facts 모양에 넣는다")
    check_text(c, "lede_html", r.get("lede_html"), facts)
    lay = (r.get("meta") or {}).get("layout", "report")
    c.strict = lay in ("dashboard", "consulting")
    if lay == "consulting":                              # 컨설팅 한 장 — 칸이 비면 결정 문서가 아니다
        allb = [b for s_ in r.get("sections") or [] if s_.get("kind") == "summary" for b in s_.get("blocks") or []]   # 한 장 = 요약 섹션
        cnt = lambda t: sum(1 for b in allb if b.get("type") == t)
        if not 2 <= cnt("message") <= 4:
            c.err("consulting", f"요약 섹션의 메시지(message)는 2~4개 — 겹치지 않게(MECE) · 받은 {cnt('message')}개")
        for t, name in (("implication", "의미"), ("tasks", "권고(할 일)"), ("risks", "위험과 모르는 것"), ("next", "다음 단계")):
            if cnt(t) != 1:
                c.err("consulting", f"요약 섹션의 {name}({t}) 블록은 하나 — 받은 {cnt(t)}개")
    for i, x in enumerate(r.get("support") or []):
        check_text(c, f"support[{i}]", x, facts)
    if len(r.get("support") or []) > 4:
        c.err("support", "답을 받치는 사실은 4개까지")
    if lay not in LAYOUTS:
        c.err("meta.layout", f"알 수 없는 레이아웃 {lay!r} — {' · '.join(LAYOUTS)} 중 하나")
    kpis = r.get("kpis") or []
    if not isinstance(kpis, list) or len(kpis) > 6:
        c.err("kpis", "숫자 칩은 6개까지의 목록")
        kpis = []
    for k, kp in enumerate(kpis):
        if (kp or {}).get("fact") not in facts:
            c.err(f"kpis[{k}]", f"사실 ID {(kp or {}).get('fact')!r} 가 facts 에 없다 — 숫자 칩 값은 사실 목록에서만 온다")
        if not str((kp or {}).get("label") or "").strip():
            c.err(f"kpis[{k}]", "숫자 칩 라벨이 비었다")
        check_text(c, f"kpis[{k}].label", (kp or {}).get("label"), facts)
    sc = r.get("scope") or {}
    miss = [k for k in SCOPE_FIELDS if not sc.get(k)]
    if miss:
        c.err("scope", f"데이터 범위 필드 누락 {miss} (계약 §2)")
    for fid, f in facts.items():
        if not isinstance(f, dict) or "value" not in f or not f.get("source") or not f.get("label"):
            c.err(f"facts.{fid}", "value · label(4-Label) · source 가 있어야 한다")
    pv = r.get("provenance") or {}
    calls = pv.get("calls")
    if not isinstance(calls, list) or not calls:
        c.err("provenance", "호출 기록(provenance.calls)이 없다 — 산출물마다 호출 순서 · 로그 · 비용 보고서를 낸다(계약 §9). "
              "저장본만 썼으면 그 저장본을 만든 호출을 cost 0 · reused_from 으로 적는다")
        calls = []
    seen = set()
    for i, cl in enumerate(calls):
        miss = [k for k in CALL_FIELDS if cl.get(k) in (None, "")]
        if miss:
            c.err(f"provenance.calls[{i}]", f"필드 누락 {miss}")
        if cl.get("id") in seen:
            c.err(f"provenance.calls[{i}]", f"호출 ID {cl.get('id')} 중복")
        seen.add(cl.get("id"))
        cost = cl.get("cost")
        if cost is not None and (not isinstance(cost, (int, float)) or isinstance(cost, bool) or cost < 0):
            c.err(f"provenance.calls[{i}]", f"비용은 0 이상의 숫자 — {cost!r}")
        if cost == 0 and not cl.get("reused_from") and cl.get("status") == "ok":
            c.warn(f"provenance.calls[{i}]", "비용 0 인 호출 — 저장본 재사용이면 reused_from 을 적는다")
    for fid, f in facts.items():
        src = str((f or {}).get("source") or "")
        for ref in re.findall(r"\bC\d+\b", src):
            if calls and ref not in seen:
                c.err(f"facts.{fid}", f"출처 호출 {ref} 가 provenance.calls 에 없다")
    secs = r.get("sections") or []
    kinds = [s.get("kind") for s in secs]
    for k in kinds:
        if k not in SPINE or k == "scope":
            c.err("sections", f"쓸 수 없는 kind {k!r} — {', '.join(x for x in SPINE if x != 'scope')} 중 하나(scope 는 자동)")
    order = [SPINE.index(k) for k in kinds if k in SPINE]
    if order != sorted(order):
        c.err("sections", f"뼈대 순서 위반 {kinds} — 요약 → 범위 → 트렌드 → 관심 구조 → 기회·실행 → 부록(계약 §1)")
    for k in REQUIRED_KINDS - set(kinds):
        c.err("sections", f"필수 섹션 {KIND_LABEL[k]}({k}) 없음")
    ids = {}
    for s in secs:
        collect_ids(s.get("blocks"), ids)
    for si, s in enumerate(secs):
        check_text(c, f"sections[{si}].title", s.get("title"), facts)
        bare = re.sub(r"\s*\((?:Q\d+|[^)]{0,6})\)\s*$", "", str(s.get("title") or "")).strip()
        if bare in LABEL_TITLES or len(bare) <= 4:
            c.warn(f"sections[{si}].title", f"헤딩 «{s.get('title')}» 가 이름표다 — 결론을 말하는 문장으로(계약 §3-9)")
        for bi, b in enumerate(s.get("blocks") or []):
            check_block(c, f"sections[{si}]({s.get('kind')}).blocks[{bi}]", b, facts, ids)
            for a in (b.get("actions") or []) if b.get("type") == "finding" else []:
                if a not in ids.get("action", set()):
                    c.err(f"sections[{si}].blocks[{bi}]", f"연결된 실행 카드 {a} 가 없다")
    return c


# ───────────────────────── 렌더
def sub_facts(text, facts):
    def rep(m):
        f = facts.get(m.group(1)) or {}
        lab = esc(f.get("label", ""))
        return (f'<span class="fact" title="{lab} · {esc(f.get("source", ""))}">'
                f'{fact_text(f)}</span>')
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", rep, text or "")


def meta_html(m, facts=None):
    word = lambda k: screen_words(m.get(k)) if k in ("source", "method") else m.get(k)
    rows = "".join(f"<div><dt>{META_LABEL[k]}</dt><dd>{sub_facts(esc(word(k)), facts or {})}</dd></div>" for k in META_LABEL if m.get(k))
    return f'<dl class="meta">{rows}</dl>'


def table_html(b, facts):
    cols = b.get("columns") or []
    th = "".join(f'<th scope="col"{" class=num" if c.get("num", c.get("role")) else ""}>{esc(c.get("label", c.get("key")))}</th>' for c in cols)
    has_note = any(r.get("note") for r in b.get("rows") or [])
    if has_note:
        th += '<th scope="col">비고</th>'
    body = []
    unit_of = lambda c: "%" if c.get("role") == "pct_change" else c.get("unit", "")
    digs = {c["key"]: c["digits"] if isinstance(c.get("digits"), int) else col_digits([r.get(c["key"]) for r in b.get("rows") or []], unit_of(c)) for c in cols}
    if not b.get("rows"):   # 빈 표는 머리줄만 남기지 않고 «해당 없음»을 적는다(2026-12-13 · 견본 리뷰 지적)
        body.append(f'<tr><td class="note" colspan="{len(cols) + (1 if has_note else 0)}">{esc(b.get("empty") or "이번 분석에서 조건에 맞는 행이 없습니다.")}</td></tr>')
    for r in b.get("rows") or []:
        tds = []
        for c in cols:
            v = r.get(c["key"])
            num = c.get("num", c.get("role"))
            unit = unit_of(c)
            txt = fmt(v, unit, digs[c["key"]]) if isinstance(v, (int, float)) or v is None else esc(v)
            if c.get("role") in ("abs_change", "pct_change") and isinstance(v, (int, float)) and v > 0:
                txt = "+" + txt
            tds.append(f'<td{" class=num" if num else ""}>{txt}</td>')
        if has_note:
            tds.append(f'<td class="note">{sub_facts(r.get("note"), facts)}</td>')
        body.append("<tr>" + "".join(tds) + "</tr>")
    cap = f"<caption>{esc(b.get('caption'))}</caption>" if b.get("caption") else ""
    meta = meta_html(b["meta"], facts) if b.get("meta") else ""
    return f'<div class="tbl wide">{meta}<table>{cap}<thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def text_w(t, px=12.5):
    """SVG 글자 폭 어림 — 한글 · 전각은 글자 크기만큼, 나머지는 0.6배. 라벨이 그림 밖으로 잘리지 않게 칸을 잡는 데 쓴다."""
    return sum(px if ord(ch) > 0x1100 else px * 0.6 for ch in str(t))


def nice_max(v):
    if v <= 0:
        return 1
    mag = 10 ** math.floor(math.log10(v))
    for m in (1, 2, 2.5, 5, 10):
        if v <= m * mag:
            return m * mag
    return 10 * mag


def svg_line(d):
    x, series = d.get("x") or [], d.get("series") or []
    vals = [v for s in series for v in s.get("values") or [] if v is not None]
    if len(x) < 2 or not vals:
        return '<p class="note">계열 부족 · 차트 생략</p>'
    ends = []
    for k, s_ in enumerate(series):
        last = [(i, v) for i, v in enumerate(s_.get("values") or []) if v is not None]
        if last:
            ends.append((k, last[-1][0], last[-1][1], f'{s_.get("name")} {fmt(last[-1][1])}'))
    R = max(140, int(max((text_w(t) for *_, t in ends), default=0)) + 16)       # 끝 라벨이 잘리지 않게
    W, H, L, T, B = 720 + R, 300, 60, 16, 40
    lo = min(0, min(vals)); hi = nice_max(max(vals))
    sx = lambda i: L + i * (W - L - R) / (len(x) - 1)
    sy = lambda v: T + (H - T - B) * (1 - (v - lo) / ((hi - lo) or 1))
    out = []
    for f in (0, .25, .5, .75, 1):
        v = lo + (hi - lo) * f
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" class="grid"/>'
                   f'<text x="{L - 6}" y="{sy(v) + 4:.1f}" class="tick" text-anchor="end">{fmt(round(v, 2))}</text>')
    step = max(1, len(x) // 8)
    for i in range(0, len(x), step):
        out.append(f'<text x="{sx(i):.1f}" y="{H - B + 18}" class="tick" text-anchor="middle">{esc(xlab(x[i]))}</text>')
    fi = x.index(d["forecast_from"]) if d.get("forecast_from") in x else None
    if fi is not None:                                    # 예측 구간 — 세로 점선과 표시
        fx = (sx(fi - 1) + sx(fi)) / 2 if fi > 0 else sx(0)
        out.append(f'<line x1="{fx:.1f}" x2="{fx:.1f}" y1="{T}" y2="{H - B}" class="axis" stroke-dasharray="4 4"/>'
                   f'<text x="{fx + 5:.1f}" y="{T + 11}" class="tick">예측 →</text>')
    for k, s in enumerate(series):
        own = " own" if is_own(s.get("name")) else ""
        segs, cur = [], []
        for i, v in enumerate(s.get("values") or []):
            if v is None:
                if cur: segs.append(cur); cur = []
            else:
                cur.append((i, f"{sx(i):.1f},{sy(v):.1f}"))
        if cur: segs.append(cur)
        for sg in segs:
            solid = [pt for i, pt in sg if fi is None or i < fi]
            dash = [pt for i, pt in sg if fi is not None and i >= fi - 1]      # 실측 마지막 점에서 이어 그린다
            if len(solid) >= 1 and (fi is None or len(solid) > 1 or not dash):
                out.append(f'<polyline points="{" ".join(solid)}" class="ln s{k % 6}{own}"/>')
            if len(dash) > 1:
                out.append(f'<polyline points="{" ".join(dash)}" class="ln s{k % 6}{own}" stroke-dasharray="6 4"/>')
    ys, prev = {}, None                                   # 끝 라벨끼리 겹치지 않게 아래로 민다(16px 간격)
    for k, i, v, t in sorted(ends, key=lambda e: sy(e[2])):
        y = sy(v) + 4
        if prev is not None and y < prev + 16:
            y = prev + 16
        ys[k], prev = y, y
    for k, i, v, t in ends:
        x0 = sx(i) + 6 if sx(i) + 6 + text_w(t) <= W - 2 else W - 2 - text_w(t)
        out.append(f'<text x="{x0:.1f}" y="{ys[k]:.1f}" class="lab s{k % 6}{" own" if is_own(series[k].get("name")) else ""}">{esc(t)}</text>')
    return f'<svg viewBox="0 0 {W} {H}" class="chart" role="img">{"".join(out)}</svg>'


def svg_bar(d):
    labels, vals, absv = d.get("labels") or [], d.get("values") or [], d.get("abs") or []
    unit = d.get("value_unit", "")
    nums = [v for v in vals if v is not None]
    if not nums:
        return '<p class="note">값 없음 · 차트 생략</p>'
    labs = []
    for i, v in enumerate(vals):
        if v is None:
            labs.append("결측"); continue
        a = f" · 절대 {'+' if (absv[i] or 0) > 0 else ''}{fmt(absv[i])}" if i < len(absv) and absv[i] is not None else ""
        labs.append(f'{"+" if v > 0 and unit in ("%", "%p") else ""}{fmt(v, unit)}{a}')
    LW = max(150, int(max(text_w(t) for t in labs)) + 14)                        # 값 라벨 칸 — 잘리지 않게
    L = min(340, max(220, int(max((text_w(t) for t in labels), default=0)) + 18))  # 이름 칸 — 긴 이름만큼 넓히되 한도를 둔다
    W, rowh = 490 + L + LW, 30
    m = max(abs(v) for v in nums) or 1
    span = (W - L - LW - 10) / (2 if min(nums) < 0 < max(nums) else 1)
    zero = L + span if min(nums) < 0 < max(nums) else (L + (W - L - LW - 10) if max(nums) <= 0 else L)
    out = []
    for i, (lab, v) in enumerate(zip(labels, vals)):
        y = 10 + i * rowh
        short = str(lab)
        while len(short) > 1 and text_w(short) > L - 16:                          # 한도를 넘는 이름만 줄인다
            short = short[:-2] + "…"
        own = " own" if is_own(lab) else ""
        out.append(f'<text x="{L - 8}" y="{y + 17}" class="tick{own}" text-anchor="end"><title>{esc(lab)}</title>{esc(short)}</text>')
        if v is None:
            out.append(f'<text x="{W - LW}" y="{y + 17}" class="tick">결측</text>'); continue
        w = abs(v) / m * span
        x0 = zero if v >= 0 else zero - w
        a = f" · 절대 {'+' if (absv[i] or 0) > 0 else ''}{fmt(absv[i])}" if i < len(absv) and absv[i] is not None else ""
        out.append(f'<rect x="{x0:.1f}" y="{y + 4}" width="{max(w, 1):.1f}" height="{rowh - 10}" class="bar{" neg" if v < 0 else ""}{own}"/>'
                   f'<text x="{W - LW}" y="{y + 17}" class="lab">'
                   f'{"+" if v > 0 and unit in ("%", "%p") else ""}{esc(fmt(v, unit))}{a}</text>')
    out.append(f'<line x1="{zero:.1f}" x2="{zero:.1f}" y1="6" y2="{10 + len(labels) * rowh}" class="axis"/>')
    return f'<svg viewBox="0 0 {W} {20 + len(labels) * rowh}" class="chart" role="img">{"".join(out)}</svg>'


def heatmap(d):
    rows, cols, vals, raw = d.get("rows") or [], d.get("cols") or [], d.get("values") or [], d.get("raw") or []
    flat = [v for r in vals for v in r if v is not None]
    lo, hi = (min(flat), max(flat)) if flat else (0, 1)
    head = "".join(f'<th scope="col">{esc(xlab(c))}</th>' for c in cols)
    body = []
    dg, rdg = col_digits(flat), col_digits([v for r in raw for v in r])
    for i, r in enumerate(rows):
        tds = []
        for j, _ in enumerate(cols):
            v = vals[i][j] if i < len(vals) and j < len(vals[i]) else None
            rv = raw[i][j] if i < len(raw) and j < len(raw[i]) else None
            if v is None:
                tds.append('<td class="hm na">없음</td>'); continue
            a = (v - lo) / ((hi - lo) or 1)
            tds.append(f'<td class="hm" style="--a:{a:.2f}"><b>{fmt(v, "", dg)}</b><small>{fmt(rv, "", rdg)}</small></td>')
        body.append(f'<tr><th scope="row">{esc(r)}</th>{"".join(tds)}</tr>')
    return (f'<div class="tbl"><table class="heat"><thead><tr><th></th>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'
            f'<p class="note">칸의 큰 숫자는 지수 · 작은 숫자는 검색량 · 색은 지수 높낮이</p></div>')


def svg_scatter(d):
    pts = [p for p in d.get("points") or [] if p.get("x") is not None and p.get("y") is not None]
    if not pts:
        return '<p class="note">점 없음 · 차트 생략</p>'
    W, H, L, R, T, B = 860, 380, 70, 180, 20, 50
    xs, ys = [p["x"] for p in pts], [p["y"] for p in pts]
    xr = d.get("x_ref")                                   # 기준선(예: 비중 배수 1 = 평균) — 있으면 축 범위에 넣고 점선으로 긋는다
    x0, x1 = min(xs + [0] + ([xr] if xr is not None else [])), max(xs + ([xr] if xr is not None else [])) or 1
    y0, y1 = min(ys + [0]), max(ys) or 1
    pad = lambda a, b: ((b - a) * 0.08 or 1)
    x0, x1, y0, y1 = x0 - pad(x0, x1), x1 + pad(x0, x1), y0 - pad(y0, y1), y1 + pad(y0, y1)
    # 가장자리 점의 원과 라벨이 그림 밖으로 잘리지 않게 픽셀 여백을 둔다(원 최대 반지름 26 · 라벨 반폭)
    mx = 26 + min(max(text_w(p.get("label")) for p in pts) / 2, 70); my = 26 + 16
    sx = lambda v: L + mx + (v - x0) / (x1 - x0) * (W - L - R - 2 * mx)
    sy = lambda v: T + my + (1 - (v - y0) / (y1 - y0)) * (H - T - B - 2 * my)
    smax = max((p.get("size") or 0) for p in pts) or 1
    rad = lambda s: 4 + 22 * math.sqrt(max(s or 0, 0) / smax)          # 면적 ∝ 값
    out = [f'<line x1="{L}" x2="{W - R}" y1="{sy(0):.1f}" y2="{sy(0):.1f}" class="axis"/>' if y0 < 0 < y1 else "",
           f'<line x1="{sx(0):.1f}" x2="{sx(0):.1f}" y1="{T}" y2="{H - B}" class="axis"/>' if x0 < 0 < x1 else "",
           (f'<line x1="{sx(xr):.1f}" x2="{sx(xr):.1f}" y1="{T}" y2="{H - B}" class="axis" stroke-dasharray="4 4"/>'
            f'<text x="{sx(xr):.1f}" y="{H - B + 14}" class="tick" text-anchor="middle">{esc(d.get("x_ref_label") or fmt(xr))}</text>') if xr is not None else "",
           f'<text x="{(L + W - R) / 2}" y="{H - 10}" class="tick" text-anchor="middle">{esc(d.get("x_label"))}</text>',
           f'<text x="16" y="{(T + H - B) / 2}" class="tick" text-anchor="middle" transform="rotate(-90 16 {(T + H - B) / 2})">{esc(d.get("y_label"))}</text>']
    boxes = []                                            # 라벨끼리 겹치면 점 아래로 옮긴다
    hit = lambda bx: any(bx[0] < o[2] and o[0] < bx[2] and bx[1] < o[3] and o[1] < bx[3] for o in boxes)
    circles, labels = [], []
    for p in sorted(pts, key=lambda p: -(p.get("size") or 0)):
        cx, cy, r = sx(p["x"]), sy(p["y"]), rad(p.get("size"))
        circles.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" class="pt"/>')
        w = text_w(p.get("label"))
        for ty in (cy - r - 3, cy + r + 14, cy - r - 17, cy + r + 28):
            bx = (cx - w / 2, ty - 12, cx + w / 2, ty + 2)
            if not hit(bx):
                break
        boxes.append(bx)
        labels.append(f'<text x="{cx:.1f}" y="{ty:.1f}" class="lab" text-anchor="middle">{esc(p.get("label"))}</text>')
    out += circles + labels
    lx, ly = W - R + 30, T + 20
    out.append(f'<text x="{lx}" y="{ly}" class="tick">{esc(d.get("size_label"))}</text>')
    for k, f in enumerate((1, .25)):
        r = rad(smax * f); cy = ly + 20 + k * 55 + r
        out.append(f'<circle cx="{lx + 26}" cy="{cy:.1f}" r="{r:.1f}" class="pt legend"/>'
                   f'<text x="{lx + 56}" y="{cy + 4:.1f}" class="tick">{fmt(round(smax * f))}</text>')
    return f'<svg viewBox="0 0 {W} {H}" class="chart" role="img">{"".join(out)}</svg>'


def svg_flow(d):
    """검색 순서 맵 — 뿌리(분석 키워드)를 가운데 열에 두고, 앞 열은 왼쪽 · 뒤 열은 오른쪽 나무로 편다. 선 굵기 = count."""
    nodes = {n["id"]: n for n in d.get("nodes") or []}
    stages = d.get("stages") or []
    if not nodes or len(stages) < 2:
        return '<p class="note">항목 부족 · 맵 생략</p>'
    root = next(i for i, n in nodes.items() if not n.get("parent"))
    kids = {}
    for i, n in nodes.items():
        if n.get("parent"):
            kids.setdefault(n["parent"], []).append(i)
    W, BW, BH, RH = 1080, 150, 44, 58
    gap = (W - BW) / (len(stages) - 1)
    X = lambda i: nodes[i]["stage"] * gap
    rs = nodes[root]["stage"]
    side = lambda i: 1 if nodes[i]["stage"] > rs else -1
    ys = {}

    def place(i, row):                                # 잎은 차례로 한 줄씩, 부모는 자식들의 가운데
        ch = kids.get(i, [])
        if not ch:
            ys[i] = row[0]; row[0] += 1; return
        for k in ch:
            place(k, row)
        ys[i] = (ys[ch[0]] + ys[ch[-1]]) / 2
    count = {}
    for sd in (1, -1):
        row = [0]
        for k in [k for k in kids.get(root, []) if side(k) == sd]:
            place(k, row)
        count[sd] = row[0]
    total = max(count.values()) or 1
    for i in list(ys):                                # 양쪽 나무를 세로 가운데로
        ys[i] += (total - count[side(i)]) / 2
    ys[root] = (total - 1) / 2
    Y = lambda i: 26 + ys[i] * RH
    groups = sorted({n.get("group") for n in nodes.values() if n.get("group")} | {m.get("group") for m in d.get("marks") or [] if m.get("group")})
    gi = {g: k % 6 for k, g in enumerate(groups)}
    maxc = max((n.get("count") or 0) for n in nodes.values()) or 1
    vu, cl = esc(d.get("value_unit", "건")), esc(d.get("count_label", "경로"))
    out = []
    for i, n in nodes.items():
        if i == root:
            continue
        p = n["parent"]
        a, b = (p, i) if side(i) > 0 else (i, p)
        x1, y1, x2, y2 = X(a) + BW, Y(a) + BH / 2, X(b), Y(b) + BH / 2
        mx = (x1 + x2) / 2
        g = n.get("group")
        out.append(f'<path d="M{x1:.1f},{y1:.1f} C{mx:.1f},{y1:.1f} {mx:.1f},{y2:.1f} {x2:.1f},{y2:.1f}" class="fl{" on s%d" % gi[g] if g else ""}"'
                   f' stroke-width="{1.5 + 7 * (n.get("count") or 0) / maxc:.1f}"><title>{esc(nodes[p]["label"])} · {esc(n["label"])} · {cl} {fmt(n.get("count"))}</title></path>')
    for i, n in nodes.items():
        x, y = X(i), Y(i)
        g = n.get("group")
        cls = "fn root" if i == root else ("fn on s%d" % gi[g] if g else "fn")
        lab = str(n.get("label") or "")
        rows_ = [lab]
        if text_w(lab) > BW - 16:                     # 긴 이름은 작은 글자 두 줄로 나눈다 · 그래도 넘치면 둘째 줄 끝을 줄인다
            fit = lambda t: text_w(t, 11) <= BW - 16
            cut = max((k for k in range(1, len(lab)) if fit(lab[:k].rstrip())), default=1)
            sp = max((k for k in range(1, cut + 1) if lab[k - 1] == " " or (k < len(lab) and lab[k] == " ")), default=0)
            cut = sp if sp >= cut // 2 else cut
            a_, b_ = lab[:cut].strip(), lab[cut:].strip()
            while len(b_) > 1 and not fit(b_):
                b_ = b_[:-2] + "…"
            rows_ = [a_, b_]
        v = n.get("value")
        sub = (f'{esc(d.get("value_label", ""))} {fmt(v)}{vu}' if v is not None else "검색량 없음") + f' · {cl} {fmt(n.get("count"))}'
        if n.get("note"):
            sub += f' · {esc(n["note"])}'
        out.append(f'<g class="{cls}"><title>{esc(lab)}</title><rect x="{x:.1f}" y="{y:.1f}" width="{BW}" height="{BH}" rx="7"/>'
                   + (f'<text x="{x + 9:.1f}" y="{y + 18:.1f}" class="nl">{esc(rows_[0])}</text><text x="{x + 9:.1f}" y="{y + 35:.1f}" class="ns">{sub}</text></g>'
                      if len(rows_) == 1 else
                      f'<text x="{x + 9:.1f}" y="{y + 13:.1f}" class="nl two">{esc(rows_[0])}</text><text x="{x + 9:.1f}" y="{y + 25.5:.1f}" class="nl two">{esc(rows_[1])}</text>'
                      f'<text x="{x + 9:.1f}" y="{y + 38.5:.1f}" class="ns">{sub}</text></g>'))
        t = n.get("tag") or {}
        if t:
            if "pct" in t:
                tone = "up" if t["pct"] > 0 else ("down" if t["pct"] < 0 else "flat")
                txt = f'{"+" if t["pct"] > 0 else ""}{fmt(t["pct"], "%")}'
                tip = f'절대 증감 {"+" if t["abs"] > 0 else ""}{fmt(t["abs"])}{vu}'
            else:
                tone, txt, tip = "flat", esc(t.get("text")), esc(t.get("text"))
            tw = max(62, int(text_w(html.unescape(txt), 10.5)) + 16)             # 꼬리표 폭 — 글자가 넘치지 않게
            out.append(f'<g class="tg {tone}"><title>{tip}</title><rect x="{x + BW - tw:.1f}" y="{y - 9:.1f}" width="{tw}" height="17" rx="8"/>'
                       f'<text x="{x + BW - tw / 2:.1f}" y="{y + 3:.1f}" text-anchor="middle">{txt}</text></g>')
    for m in d.get("marks") or []:
        i = m["node"]
        cx, cy = X(i) - 13, Y(i) + BH / 2
        g = m.get("group")
        out.append(f'<g class="mk{" s%d" % gi[g] if g in gi else ""}"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="13"/>'
                   f'<text x="{cx:.1f}" y="{cy + 4:.1f}" text-anchor="middle">{esc(m.get("text"))}</text></g>')
    heads = "".join(f'<text x="{k * gap + BW / 2:.1f}" y="10" text-anchor="middle" class="sh">{esc(st)}</text>' for k, st in enumerate(stages))
    return f'<svg viewBox="-28 0 {W + 32} {26 + total * RH + 10:.0f}" class="chart flow" role="img">{heads}{"".join(out)}</svg>'


def chart_html(b, facts):
    m, d, kind = b.get("meta") or {}, b.get("data") or {}, b.get("chart")
    body = {"line": svg_line, "bar": svg_bar, "heatmap": heatmap, "scatter": svg_scatter, "flow": svg_flow}.get(kind, lambda _: "")(d)
    body = body.replace('role="img">', f'role="img" aria-label="{esc(m.get("title"))} · {esc(re.sub(r"<[^>]+>|\{\{\s*\w+\s*\}\}", "", m.get("takeaway") or ""))}">', 1)
    extra = ""
    if kind == "line" and d.get("raw"):
        extra = f'<details><summary>원수치 표</summary>{table_html(d["raw"], facts)}</details>'
    norm = '<p class="note">정규화 보기 · 원수치는 아래 표</p>' if d.get("normalized") else ""
    return (f'<figure class="fig wide"><figcaption><b>{esc(m.get("title"))}</b>'
            f'<span class="take">{sub_facts(m.get("takeaway"), facts)}</span></figcaption>{norm}'
            f'<div class="scroll">{body}</div>{meta_html(m, facts)}{extra}</figure>')


def ev_chips(ids, facts):
    """근거 칩 — 코드(F1) 대신 그 사실의 값을 보이고, 계산 설명은 마우스를 올려 본다. 누르면 사실 목록으로 간다."""
    out = []
    for e in ids or []:
        f = facts.get(e) or {}
        out.append(f'<a href="#fact-{esc(e)}" class="chip" title="{esc(f.get("calc"))} · {esc(f.get("label"))}">{fact_text(f)}</a>')
    return " ".join(out)


LABEL_TAG = re.compile(r"\[(?:실제 데이터|추정|가정|데이터 공백)\]")


def finding_html(b, facts):
    ev = ev_chips(b.get("evidence"), facts)
    acts = " ".join(f'<a href="#{esc(a)}" class="chip act">{esc(a)}</a>' for a in b.get("actions") or [])
    row = lambda k, lab: f"<div><dt>{lab}</dt><dd>{sub_facts(b.get(k), facts)}</dd></div>"
    interp = "해석" if LABEL_TAG.search(str(b.get("interpretation") or "")) else "해석 [추정]"     # 본문에 라벨이 있으면 겹치지 않게
    return (f'<article class="card finding" id="{esc(b.get("id"))}"><header><b>발견</b> · 근거 숫자 {ev}</header><dl>'
            + row("observed", "본 것") + row("interpretation", interp) + row("alternatives", "다르게 읽으면")
            + row("limits", "한계") + (f"<div><dt>이어지는 할 일</dt><dd>{acts}</dd></div>" if acts else "") + "</dl></article>")


def action_html(b, facts):
    ev = ev_chips(b.get("evidence"), facts)
    cr = b.get("criteria") or {}
    row = lambda k, lab: f"<div><dt>{lab}</dt><dd>{sub_facts(b.get(k), facts)}</dd></div>"
    crit = "".join(f"<li><b>{lab}</b> {sub_facts(esc(cr.get(k)), facts)}</li>" for k, lab in CRITERIA.items())
    return (f'<article class="card action" id="{esc(b.get("id"))}"><header><span class="cid">할 일 {esc(b.get("id"))}</span> · 근거 숫자 {ev}</header><dl>'
            + row("deliverable", "무엇을") + row("hypothesis", "왜(가설)") + row("owner_role", "담당")
            + row("internal_data", "무엇으로 잴까(사내 지표)") + f"<div><dt>판단 기준</dt><dd><ul>{crit}</ul></dd></div></dl></article>")


def tasks_html(b, facts, acts):
    out = []
    for it in b.get("items") or []:
        i = esc(it.get("id"))
        line = lambda ln: f'<p><span class="lab">{esc(ln.get("label"))}</span> {sub_facts(ln.get("html"), facts)}</p>'
        lines = "".join(line(ln) for ln in it.get("lines") or [] if not ln.get("more"))
        more = "".join(line(ln) for ln in it.get("lines") or [] if ln.get("more"))
        if more:
            lines += f'<details class="tmore"><summary>자세히</summary>{more}</details>'
        kws = "".join(f'<button type="button" class="kw" data-kw="{esc(k)}">{esc(k)}</button>' for k in it.get("keywords") or [])
        foot = " · ".join(x for x in (esc(it.get("owner")) if it.get("owner") else "",
                                      f'<a href="#{i}">카드 보기</a>' if it.get("id") in acts else "") if x)
        out.append(f'<article class="task" id="task-{i}"><header><span class="no">{i}</span><b>{sub_facts(esc(it.get("title")), facts)}</b></header>'
                   f'{lines}{f"<div class=kws>{kws}</div>" if kws else ""}{f"<footer>{foot}</footer>" if foot else ""}</article>')
    return f'<div class="tasks">{"".join(out)}</div>'


def message_html(b, facts):
    pts = "".join(f"<li>{sub_facts(x, facts)}</li>" for x in b.get("points") or [])
    ch = chart_html(b["chart"], facts) if b.get("chart") else ""
    st = (f'<div class="conf">근거 강도 <b>{esc(b["strength"])}</b>{" · " + sub_facts(esc(b.get("note")), facts) if b.get("note") else ""}</div>'
          if b.get("strength") else "")
    return (f'<article class="msg" id="{esc(b.get("id"))}"><h3>{sub_facts(esc(b.get("head")), facts)}</h3><ul>{pts}</ul>{ch}'
            f'<p class="sowhat"><b>그래서</b> {sub_facts(b.get("so_what"), facts)}</p>{st}</article>')


def implication_html(b, facts):
    un = " · ".join(esc(x) for x in b.get("unreviewed") or [])
    un = f"미검토: {un}" if un else ""
    return f'<p class="impl"><b>의미</b> {sub_facts(b.get("html"), facts)}{f" <small>{un}</small>" if un else ""}</p>'


def next_html(b, facts):
    st = "".join(f"<li>{sub_facts(x, facts)}</li>" for x in b.get("steps") or [])
    qs = ""
    many = len(b.get("questions") or []) > 1          # 둘 이상이면 번호와 구분선으로 질문을 가른다
    for n, q in enumerate(b.get("questions") or [], 1):
        br = "".join(f'<li><b>{sub_facts(esc(x.get("if")), facts)}</b> → {sub_facts(esc(x.get("then")), facts)}</li>' for x in q.get("branches") or [])
        meta = " · ".join(v for v in (f"확인 방법 {sub_facts(esc(q['how']), facts)}" if q.get("how") else "",
                                      f"비용 {sub_facts(esc(q['cost']), facts)}" if q.get("cost") else "") if v)
        qs += f'<div class="nq{" sep" if many else ""}"><p><b>다음 질문{f" {n}" if many else ""}</b> {sub_facts(esc(q.get("q")), facts)}</p><ul>{br}</ul>{f"<p class=note>{meta}</p>" if meta else ""}</div>'
    return f'<div class="next"><h3>다음 단계</h3>{f"<ol>{st}</ol>" if st else ""}{qs}</div>'


def tasks_table(b, facts, acts):
    rows = []
    for it in b.get("items") or []:
        k = it.get("kpi") or {}
        base = sub_facts(k.get("baseline"), facts) if k.get("baseline") else '<span class="ph">사내 지표 입력</span>'
        why = it.get("why") or next((ln.get("html") for ln in it.get("lines") or [] if ln.get("label") in ("근거", "순서 이유", "왜")), "")
        kws = "".join(f'<button type="button" class="kw" data-kw="{esc(x)}">{esc(x)}</button>' for x in it.get("keywords") or [])
        rows.append(f'<tr id="task-{esc(it.get("id"))}"><td><span class="no">{esc(it.get("id"))}</span></td><td><b>{sub_facts(esc(it.get("title")), facts)}</b>'
                    f'{f"<div class=kws>{kws}</div>" if kws else ""}</td><td>{sub_facts(why, facts)}</td><td>{esc(it.get("owner"))}</td>'
                    f'<td>{sub_facts(esc(k.get("metric")), facts) if k.get("metric") else "없음"}</td><td>{base}</td><td>{sub_facts(esc(k.get("rule")), facts) if k.get("rule") else "없음"}</td></tr>')
    return ('<div class="tbl wide"><table class="recs"><thead><tr><th>#</th><th>무엇을</th><th>근거</th><th>담당(제안)</th><th>무엇으로 잴까</th>'
            f'<th>기준값</th><th>판단 기준</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def block_html(b, facts, acts=frozenset()):
    t = b.get("type")
    if t == "paragraph":
        return f'<p class="prose">{sub_facts(b.get("html"), facts)}</p>'
    if t == "table":
        return table_html(b, facts)
    if t == "chart":
        return chart_html(b, facts)
    if t == "finding":
        return finding_html(b, facts)
    if t == "action":
        return action_html(b, facts)
    if t == "tasks":
        return tasks_html(b, facts, acts)
    if t == "message":
        return message_html(b, facts)
    if t == "implication":
        return implication_html(b, facts)
    if t == "risks":
        return '<div class="risks"><h3>위험과 모르는 것</h3><ul>' + "".join(f"<li>{sub_facts(x, facts)}</li>" for x in b.get("items") or []) + "</ul></div>"
    if t == "next":
        return next_html(b, facts)
    if t == "details":
        inner = "".join(block_html(x, facts, acts) for x in b.get("blocks") or [])
        return f'<details class="more"><summary>{esc(b.get("summary"))}</summary>{inner}</details>'
    return ""


def scope_html(sc):
    def val(k):
        v = sc.get(k)
        if isinstance(v, dict):
            return " · ".join(f"{esc(a)} {esc(b)}" for a, b in v.items())
        return esc(gl_label(v)) if k == "gl" else esc(screen_words(v))
    rows = "".join(f'<tr><th scope="row">{SCOPE_LABEL[k]}</th><td>{val(k)}</td></tr>' for k in SCOPE_FIELDS + [k for k in SCOPE_OPTIONAL if sc.get(k)])
    return f'<div class="tbl"><table class="kv"><tbody>{rows}</tbody></table></div>'


def facts_html(facts, metrics=None):
    if not facts:
        return ""
    by = {m.get("id"): m for m in metrics or []}

    def mcell(f):
        m = by.get(f.get("metric"))
        if not m:
            return ""
        return f'<td><a href="#metric-{esc(m["id"])}">{esc(screen_words(m.get("name")))}</a></td><td>{esc(m.get("kind"))}</td>'
    mhead = '<th scope="col">지표</th><th scope="col">구분</th>' if by else ""
    rows = "".join(f'<tr id="fact-{esc(k)}"><th scope="row">{esc(k)}</th><td class="num">{fact_text(f)}</td>' + mcell(f) +
                   f'<td>{esc(f.get("label"))}</td><td>{esc(screen_words(f.get("calc")))}</td>'
                   f'<td>{re.sub(r"\b(C\d+)\b", lambda m: f"<a href=\"#call-{m.group(1)}\">{m.group(1)}</a>", esc(screen_words(f.get("source"))))}</td></tr>'
                   for k, f in facts.items())
    return ('<h3>사실 목록</h3><div class="tbl wide"><table><thead><tr><th scope="col">ID</th><th scope="col" class="num">값</th>' + mhead +
            f'<th scope="col">라벨</th><th scope="col">계산</th><th scope="col">출처</th></tr></thead><tbody>{rows}</tbody></table></div>')


def metrics_html(metrics):
    """지표와 계산식 — 원값(API 값 그대로)과 가공한 값을 가르고, 가공한 값은 산술식과 입력을 보인다."""
    if not metrics:
        return ""
    names = {m.get("id"): m.get("name") for m in metrics}
    rows = ""
    for m in metrics:
        ins = " · ".join(f'<a href="#metric-{esc(i)}">{esc(screen_words(names.get(i, i)))}</a>' for i in m.get("inputs") or [])
        src = esc(screen_words(m.get("source"))) if m.get("source") else ""
        th = m.get("threshold")
        rows += (f'<tr id="metric-{esc(m.get("id"))}"><th scope="row">{esc(screen_words(m.get("name")))}</th><td>{esc(m.get("kind"))}</td>'
                 f'<td>{" · ".join(x for x in (src, ins) if x)}</td><td>{esc(screen_words(m.get("formula")))}'
                 + (f' (기준 {esc(screen_words(str(th)))})' if th not in (None, "") else "") +
                 f'</td><td>{esc(m.get("unit"))}</td></tr>')
    return ('<h3>지표와 계산식</h3><p>원값은 API 응답 값을 그대로 옮긴 것이고, 집계 · 파생 · 판정은 아래 식으로 가공한 값입니다.</p>'
            '<div class="tbl wide"><table><thead><tr><th scope="col">지표</th><th scope="col">구분</th><th scope="col">출처 · 입력</th>'
            f'<th scope="col">산술식</th><th scope="col">단위</th></tr></thead><tbody>{rows}</tbody></table></div>')


def cost_summary(pv):
    calls = pv.get("calls") or []
    total = sum(cl.get("cost") or 0 for cl in calls)
    by_tool, by_step = {}, {}
    for cl in calls:
        for key, bucket in ((cl.get("tool"), by_tool), (cl.get("step") or "단계 없음", by_step)):
            b = bucket.setdefault(key, {"calls": 0, "cost": 0})
            b["calls"] += 1; b["cost"] += cl.get("cost") or 0
    reused = sum(1 for cl in calls if cl.get("reused_from"))
    return {"total": total, "calls": len(calls), "reused": reused, "by_tool": by_tool, "by_step": by_step,
            "estimate": pv.get("estimate"), "monthly_used": pv.get("monthly_used"), "unit": pv.get("currency", "크레딧")}


def provenance_html(pv, gl=None):
    calls = pv.get("calls") or []
    cs = cost_summary(pv)
    unit = esc(cs["unit"])
    seq = "".join(
        f'<li id="call-{esc(cl.get("id"))}"><b>{esc(cl.get("id"))}</b> · {esc(cl.get("step") or "단계 없음")} · {esc(tool_label(cl.get("tool")))} · '
        f'{esc(screen_words(cl.get("purpose") or cl.get("params"), gl))}'
        f'<span class="note"> → 반환 {fmt(cl.get("returned"))} · {fmt(cl.get("cost"))} {unit}'
        f'{" · 재사용: " + esc(cl.get("reused_from")) if cl.get("reused_from") else ""}</span></li>' for cl in calls)
    head = "".join(f'<th scope="col"{" class=num" if k in ("returned", "cost") else ""}>{lab}</th>' for k, lab in SCREEN_CALL_COLS)
    cell = lambda cl, k: (tool_label(cl.get(k)) if k == "tool" else screen_words(cl.get(k), gl) if k == "params" and cl.get(k) is not None
                          else (cl.get(k) if cl.get(k) is not None else "없음"))
    rows = "".join("<tr>" + "".join(
        f'<td{" class=num" if k in ("returned", "cost") else ""}>{fmt(cl.get(k)) if k in ("returned", "cost") else esc(cell(cl, k))}</td>'
        for k, _ in SCREEN_CALL_COLS) + "</tr>" for cl in calls)
    def bucket(title, d0):
        d = {}                                        # 화면 이름이 같은 도구는 한 줄로 모은다
        for k, v in d0.items():
            x = d.setdefault(tool_label(k) if d0 is cs["by_tool"] else k, {"calls": 0, "cost": 0})
            x["calls"] += v["calls"]; x["cost"] += v["cost"]
        tr = "".join(f'<tr><th scope="row">{esc(k)}</th><td class="num">{v["calls"]}</td><td class="num">{fmt(v["cost"])}</td>'
                     f'<td class="num">{fmt(round(v["cost"] / cs["total"] * 100, 1) if cs["total"] else 0, "%")}</td></tr>' for k, v in d.items())
        return (f'<div class="tbl"><table><caption>{title}</caption><thead><tr><th scope="col"></th><th scope="col" class="num">호출</th>'
                f'<th scope="col" class="num">비용({unit})</th><th scope="col" class="num">비중</th></tr></thead><tbody>{tr}</tbody></table></div>')
    est = cs["estimate"]
    kv = [("이번 산출물 소진", f'{fmt(cs["total"])} {unit} · 호출 {cs["calls"]}건의 비용 합(응답에 적힌 호출별 비용)'),
          ("재사용 호출", f'{cs["reused"]}건 (비용 0)'),
          ("견적 대비", f'견적 {fmt(est)} {unit} · 차이 {"+" if cs["total"] - est > 0 else ""}{fmt(cs["total"] - est)} {unit}' if isinstance(est, (int, float)) else "견적 기록 없음"),
          ("월간 누적", f'{fmt(cs["monthly_used"])} {unit} · 이번 달 계정 전체 사용량(잔여량 아님)' if cs["monthly_used"] is not None else "기록 없음")]
    kvh = "".join(f'<tr><th scope="row">{a}</th><td>{b}</td></tr>' for a, b in kv)
    return (f'<h3 id="calls-seq">호출 순서</h3><ol class="calls">{seq}</ol>'
            f'<h3 id="calls-log">호출 로그</h3><div class="tbl wide"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
            f'<h3 id="cost">비용 보고서</h3><div class="tbl"><table class="kv"><tbody>{kvh}</tbody></table></div>'
            + bucket("도구별", cs["by_tool"]) + bucket("단계별", cs["by_step"]))


CSS = r"""
:root{--bg:#fbfbfc;--fg:#17171f;--body:#3f3f4a;--mute:#6b6b78;--line:#dcdbe5;--panel:#f0eff5;--card:#fff;
--pri:#4b2bd0;--neg:#b42318;--pos:#1f6f43;--warn-bg:#fff4e0;--warn:#8a4b00;
--s0:#4b2bd0;--s1:#c2410c;--s2:#0f766e;--s3:#a21caf;--s4:#475569;--s5:#b45309;
--sans:"Apple SD Gothic Neo","Noto Sans KR",system-ui,sans-serif;--mono:ui-monospace,Menlo,Consolas,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#121218;--fg:#ececf3;--body:#c9c9d4;--mute:#9a9aa8;--line:#34343f;
--panel:#1e1e27;--card:#191921;--pri:#a594ff;--neg:#ff8a7a;--pos:#6ee0a0;--warn-bg:#3a2a10;--warn:#ffc77a;
--s0:#a594ff;--s1:#ff9a5c;--s2:#4fd1c5;--s3:#e879f9;--s4:#a3b1c6;--s5:#fbbf24;color-scheme:dark}}
:root[data-theme=dark]{--bg:#121218;--fg:#ececf3;--body:#c9c9d4;--mute:#9a9aa8;--line:#34343f;--panel:#1e1e27;--card:#191921;
--pri:#a594ff;--neg:#ff8a7a;--pos:#6ee0a0;--warn-bg:#3a2a10;--warn:#ffc77a;--s0:#a594ff;--s1:#ff9a5c;--s2:#4fd1c5;--s3:#e879f9;--s4:#a3b1c6;--s5:#fbbf24;color-scheme:dark}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.7 var(--sans);word-break:keep-all;overflow-wrap:anywhere}
.page{display:grid;grid-template-columns:220px minmax(0,1fr);gap:40px;max-width:1240px;margin:0 auto;padding:32px 20px 80px}
nav.toc{position:sticky;top:20px;align-self:start;font-size:14px}nav.toc ol{list-style:none;padding:0;margin:8px 0;display:flex;flex-direction:column;gap:6px}
nav.toc a{color:var(--body);text-decoration:none}nav.toc ol.sub{margin:4px 0 0 14px;gap:3px;font-size:13px}nav.toc a:hover,nav.toc a:focus-visible{color:var(--pri);text-decoration:underline}
main{min-width:0;display:flex;flex-direction:column;gap:44px}
h1{font-size:clamp(26px,4vw,36px);line-height:1.25;margin:0}h2{font-size:23px;margin:0 0 14px}h3{font-size:17px;margin:20px 0 8px}
.eyebrow{font-size:13px;letter-spacing:1px;color:var(--mute);font-weight:700}
.boundary{border:2px solid var(--warn);background:var(--warn-bg);color:var(--fg);border-radius:10px;padding:12px 16px;font-weight:700}
.lede,.prose{max-width:72ch;color:var(--body);margin:0 0 12px}.lede{font-size:18px}
section>.kicker{font-size:12px;color:var(--mute);font-weight:700;letter-spacing:1px}
.fact{display:inline;margin:0;padding:0;letter-spacing:0;white-space:nowrap;font-weight:700;color:var(--fg);text-decoration:underline dotted var(--mute);text-underline-offset:3px}
.tbl{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--card);margin:10px 0}
table{border-collapse:collapse;width:100%;font-size:14.5px;font-variant-numeric:tabular-nums}
th,td{word-break:keep-all;overflow-wrap:normal}tbody th,tbody td:first-child{white-space:nowrap}td.note{min-width:16em}
th,td{padding:8px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
thead th{background:var(--panel);font-size:13px;color:var(--mute)}td.num,th.num{text-align:right;white-space:nowrap}
td.note{color:var(--mute);font-size:13.5px}caption{caption-side:top;text-align:left;padding:8px 12px;font-weight:700}
table.kv th{width:9em;color:var(--mute);font-weight:600}
table.heat td.hm{text-align:center;background:color-mix(in srgb,var(--pri) calc(var(--a)*45%),var(--card));min-width:64px}
table.heat td.hm b{display:block}table.heat td.hm small{color:var(--body)}table.heat td.na{color:var(--mute);text-align:center}
.fig{margin:14px 0;border:1px solid var(--line);border-radius:12px;background:var(--card);padding:14px 16px}
.fig figcaption{display:flex;flex-direction:column;gap:2px;margin-bottom:6px}.fig figcaption .take{color:var(--body);max-width:72ch}
.scroll{overflow-x:auto}.chart{width:100%;min-width:640px;height:auto;display:block}
.chart .grid{stroke:var(--line)}.chart .axis{stroke:var(--mute);stroke-width:1.2}.chart .tick{fill:var(--mute);font-size:12px}
.chart .lab{fill:var(--fg);font-size:12.5px;font-weight:600}.chart .ln{fill:none;stroke-width:2.4}
.chart .bar{fill:var(--pos)}.chart .bar.neg{fill:var(--neg)}.chart .ln.own{stroke-width:4}.chart .bar.own{stroke:var(--fg);stroke-width:2}.chart .own{font-weight:800}.chart .pt{fill:color-mix(in srgb,var(--pri) 35%,transparent);stroke:var(--pri)}
.chart .pt.legend{fill:none}
.chart.flow{min-width:900px}.flow .fl{fill:none;stroke:var(--line);stroke-opacity:1}.flow .fl.on{stroke-opacity:.6}
.flow .fn rect{fill:var(--card);stroke:var(--line);stroke-width:1}.flow .fn.on rect{fill:var(--card);stroke-width:2}
.flow .fn.on.s0 rect,.flow .fn.on.s1 rect,.flow .fn.on.s2 rect,.flow .fn.on.s3 rect,.flow .fn.on.s4 rect,.flow .fn.on.s5 rect{fill:var(--card)}
.flow .fn.root rect{fill:var(--pri);stroke:var(--pri)}.flow .fn.root .nl,.flow .fn.root .ns{fill:var(--card)}
.flow text{stroke:none}.flow .nl{fill:var(--fg);font-size:12.5px;font-weight:700}.flow .nl.two{font-size:11px}.flow .ns{fill:var(--mute);font-size:11px}.flow .sh{fill:var(--mute);font-size:11.5px;font-weight:700}
.flow .tg rect{fill:var(--card);stroke:var(--mute)}.flow .tg text{font-size:10.5px;font-weight:700;fill:var(--mute)}
.flow .tg.up rect{stroke:var(--pos)}.flow .tg.up text{fill:var(--pos)}.flow .tg.down rect{stroke:var(--neg)}.flow .tg.down text{fill:var(--neg)}
.flow .mk text{fill:var(--card);font-size:11.5px;font-weight:800}.flow .mk circle{stroke:none}
.flow .fl.on.s0{stroke:var(--s0)}.flow .fl.on.s1{stroke:var(--s1)}.flow .fl.on.s2{stroke:var(--s2)}.flow .fl.on.s3{stroke:var(--s3)}.flow .fl.on.s4{stroke:var(--s4)}.flow .fl.on.s5{stroke:var(--s5)}
.flow .fn.on.s0 rect{stroke:var(--s0)}.flow .fn.on.s1 rect{stroke:var(--s1)}.flow .fn.on.s2 rect{stroke:var(--s2)}.flow .fn.on.s3 rect{stroke:var(--s3)}.flow .fn.on.s4 rect{stroke:var(--s4)}.flow .fn.on.s5 rect{stroke:var(--s5)}
.s0{stroke:var(--s0);fill:var(--s0)}.s1{stroke:var(--s1);fill:var(--s1)}.s2{stroke:var(--s2);fill:var(--s2)}.s3{stroke:var(--s3);fill:var(--s3)}.s4{stroke:var(--s4);fill:var(--s4)}.s5{stroke:var(--s5);fill:var(--s5)}
.chart .ln.s0,.chart .ln.s1,.chart .ln.s2,.chart .ln.s3,.chart .ln.s4,.chart .ln.s5{fill:none}
.tbl>dl.meta{padding:8px 12px 0;margin:0}dl.meta{display:flex;flex-wrap:wrap;gap:4px 18px;margin:8px 0 0;font-size:13px;color:var(--mute)}dl.meta div{display:flex;gap:6px}dl.meta dt{font-weight:700;white-space:nowrap;flex:none}dl.meta dd{margin:0}
.card{border:1px solid var(--line);border-left:4px solid var(--pri);border-radius:10px;background:var(--card);padding:12px 16px;margin:12px 0;max-width:880px}
.card.action{border-left-color:var(--s2)}.card header{font-size:13px;color:var(--mute);margin-bottom:6px}
.card dl{margin:0;display:grid;gap:6px}.card dl div{display:grid;grid-template-columns:9em minmax(0,1fr);gap:10px}.card dt{color:var(--mute);font-size:14px}.card dd{margin:0}
.card ul{margin:0;padding-left:18px}.cid{font-family:var(--mono);font-weight:700;color:var(--fg)}
.chip{font:600 12px var(--mono);border:1px solid var(--line);border-radius:999px;padding:0 7px;color:var(--pri);text-decoration:none}.chip.act{color:var(--s2)}
details.more{border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:10px 0;background:var(--card)}details.more summary{cursor:pointer;font-weight:700}
.note{font-size:13px;color:var(--mute);margin:6px 0}
ol.calls{margin:6px 0 12px;padding-left:22px;display:flex;flex-direction:column;gap:4px;max-width:900px}ol.calls code{font:13px var(--mono)}
.tools{display:flex;justify-content:space-between;align-items:center;gap:12px}
button.theme{font:inherit;font-size:13px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:8px;padding:4px 10px;cursor:pointer}
a:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid var(--pri);outline-offset:2px}
@media (max-width:900px){.page{grid-template-columns:minmax(0,1fr);gap:20px;padding:20px 16px 60px}nav.toc{position:static}
.card dl div{grid-template-columns:minmax(0,1fr);gap:0}}
@media print{nav.toc,button.theme{display:none}.page{display:block;max-width:none;padding:0}body{background:#fff;color:#000;font-size:11pt}
.fig,.card,tr{break-inside:avoid}thead{display:table-header-group}.scroll,.tbl{overflow:visible}.chart{min-width:0}h2{break-after:avoid}
details.more>*{display:block}details::details-content{content-visibility:visible;display:block}a{color:inherit}}
.tasks{display:grid;gap:10px;margin:12px 0}.task{border:1px solid var(--line);border-radius:10px;background:var(--card);padding:10px 14px;display:flex;flex-direction:column;gap:4px}
.task header{display:flex;gap:8px;align-items:baseline}.task p{margin:0;color:var(--body);font-size:14px}.task .lab{font-weight:700;color:var(--mute);font-size:12px;margin-right:4px}
.task footer{font-size:12.5px;color:var(--mute)}details.tmore>summary{cursor:pointer;font-size:12.5px;color:var(--mute)}details.tmore[open]{display:flex;flex-direction:column;gap:4px}.task footer a{color:var(--pri)}
.no{font:700 11px var(--mono);color:var(--card);background:var(--pri);border-radius:4px;padding:1px 6px;white-space:nowrap}
.kws{display:flex;flex-wrap:wrap;gap:4px}.kw{font:12px var(--sans);border:1px solid var(--pri);color:var(--pri);background:var(--card);border-radius:12px;padding:0 8px;cursor:pointer}
.kw:hover{background:var(--pri);color:var(--card)}.kw.off{cursor:default;border-color:var(--line);color:var(--mute)}.kw.off:hover{background:var(--card);color:var(--mute)}
.kpis{display:flex;flex-wrap:wrap;gap:8px}.kpi{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 12px}
.kpi small{display:block;color:var(--mute);font-size:11.5px}.kpi b{font-size:16px;font-variant-numeric:tabular-nums}
/* ── dashboard 레이아웃 — 한 열 · 패널 상자 · 촘촘한 글자 (경로 맵과 같은 토큰) */
html.dash{--bg:#f6f7f9;--fg:#1d2330;--body:#2b3240;--mute:#5d6676;--line:#e3e6eb;--panel:#eef1f5;--card:#fff;--pri:#2f5bd3;--s0:#2f5bd3;
--sans:"Pretendard","Noto Sans KR","Apple SD Gothic Neo",system-ui,-apple-system,"Segoe UI",sans-serif;color-scheme:light}
@media (prefers-color-scheme:dark){html.dash:not([data-theme=light]){--bg:#14171c;--fg:#e6e9ee;--body:#cdd3dd;--mute:#9aa3b2;--line:#2c323c;--panel:#262b34;--card:#1c2027;--pri:#7f9cff;--s0:#7f9cff;color-scheme:dark}}
html.dash[data-theme=dark]{--bg:#14171c;--fg:#e6e9ee;--body:#cdd3dd;--mute:#9aa3b2;--line:#2c323c;--panel:#262b34;--card:#1c2027;--pri:#7f9cff;--s0:#7f9cff;color-scheme:dark}
html.dash body{font:14px/1.6 var(--sans)}
.dwrap{max-width:1280px;margin:0 auto;padding:24px 18px 48px;display:flex;flex-direction:column;gap:14px}
html.dash h1{font-size:22px;line-height:1.3}html.dash h2{font-size:15px;margin:0 0 10px}html.dash h3{font-size:13.5px;margin:14px 0 6px}
html.dash .eyebrow{font-size:12px;letter-spacing:0;font-weight:600}
html.dash .boundary{border:1px solid var(--line);border-left:4px solid var(--warn);background:var(--card);font-weight:600;font-size:13.5px;padding:10px 14px;margin:0}
html.dash .lede,html.dash .prose{max-width:none;font-size:14px}html.dash .lede{font-size:15px;margin:0}
.box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;min-width:0}
details.fold>summary{cursor:pointer;list-style:none;display:flex;justify-content:space-between;align-items:baseline;gap:12px}
details.fold>summary::-webkit-details-marker{display:none}details.fold>summary h2{margin:0}
details.fold>summary::after{content:"펼치기 ▾";font-size:12px;color:var(--mute);white-space:nowrap}details.fold[open]>summary::after{content:"접기 ▴"}
details.fold[open]>summary{margin-bottom:10px}
nav.tabs{display:flex;flex-wrap:wrap;gap:6px}nav.tabs a{font-size:12.5px;border:1px solid var(--line);background:var(--card);color:var(--body);border-radius:14px;padding:2px 10px;text-decoration:none}
nav.tabs a:hover{border-color:var(--pri);color:var(--pri)}
html.dash .tasks{grid-template-columns:repeat(auto-fit,minmax(260px,1fr))}html.dash .task{background:var(--bg)}
html.dash table{font-size:13px}html.dash th,html.dash td{padding:6px 10px}html.dash .tbl,html.dash .fig,html.dash details.more{background:var(--card)}
html.dash .card{max-width:none;padding:10px 14px}html.dash .card dt{font-size:13px}html.dash .card dl div{grid-template-columns:8em minmax(0,1fr)}
html.dash .note{font-size:12.5px}
@media (max-width:700px){.dwrap{padding:16px 16px 40px}html.dash .card dl div{grid-template-columns:minmax(0,1fr);gap:0}}
/* ── consulting 레이아웃 — 답 먼저 한 장 */
.ans .answer{font-size:18px;font-weight:700;line-height:1.55;margin:0}.ans .sup{margin:10px 0 0;padding-left:18px;color:var(--body)}.ans .sup li{margin:2px 0}
.ans .kpis{margin-top:12px}
.msgs{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px}
.msg{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;display:flex;flex-direction:column;gap:6px}
.msg h3{font-size:15px;margin:0;line-height:1.45}.msg ul{margin:0;padding-left:16px;color:var(--body);font-size:13px}.msg li{margin:2px 0}
.msg .sowhat{margin:auto 0 0;border-top:1px solid var(--line);padding-top:8px;font-size:13px}.msg .sowhat b{color:var(--pri)}
.msg .conf{font-size:11.5px;color:var(--mute)}.msg .fig{border:0;padding:0;margin:4px 0}.msg .chart{min-width:0}
.impl{margin:0;font-size:14.5px;font-weight:600}.impl small{font-weight:400;color:var(--mute)}
table.recs td{vertical-align:top}table.recs td:first-child{width:40px}.ph{border:1px dashed var(--warn);background:var(--warn-bg);border-radius:4px;padding:0 4px;font-size:12px}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px}.risks h3,.next h3{margin:0 0 6px}
.risks ul,.next ol,.next ul{margin:4px 0 0;padding-left:18px;font-size:13px;color:var(--body)}.nq{margin-top:8px}.nq.sep{margin-top:10px;padding-top:10px;border-top:1px solid var(--line)}.nq p{margin:0;font-size:13px}.nq p.note{margin-top:4px}
h2.bk{font-size:13px;color:var(--mute);margin:8px 0 0}
@media print{html.dash .dwrap{max-width:none;padding:0}nav.tabs{display:none}details.fold>summary::after{content:none}}
"""

JS = r"""
(function(){var r=document.documentElement,b=document.querySelector('button.theme');
function lab(){b.textContent=(r.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'))==='dark'?'밝게':'어둡게'}
b.addEventListener('click',function(){var d=(r.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'))==='dark';r.setAttribute('data-theme',d?'light':'dark');lab()});lab();
addEventListener('beforeprint',function(){document.querySelectorAll('details').forEach(function(d){d.dataset.o=d.open;d.open=true})});
addEventListener('afterprint',function(){document.querySelectorAll('details').forEach(function(d){d.open=d.dataset.o==='true'})});
function reveal(id){var el=id&&document.getElementById(id);for(var p=el;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true;return el}
addEventListener('hashchange',function(){var el=reveal(decodeURIComponent(location.hash.slice(1)));if(el)el.scrollIntoView()});
if(location.hash)reveal(decodeURIComponent(location.hash.slice(1)));
document.addEventListener('click',function(e){var a=e.target.closest('a[href^="#"]');if(a)reveal(decodeURIComponent(a.getAttribute('href').slice(1)))});
function hasTarget(){return document.querySelector('[data-kw-target]')}
if(!hasTarget())setTimeout(function(){if(!hasTarget())document.querySelectorAll('button.kw').forEach(function(b){b.classList.add('off');b.title='이 페이지에는 검색어를 보여 줄 맵이 없습니다'})},0);
document.addEventListener('click',function(e){var b=e.target.closest('button.kw');if(!b||b.classList.contains('off'))return;var t=hasTarget();if(!t)return;
  reveal(t.id);t.scrollIntoView({block:'start'});t.querySelectorAll('iframe').forEach(function(f){try{f.contentWindow.postMessage({type:'rr-keyword',kw:b.getAttribute('data-kw')},'*')}catch(_){}})});})();
"""


def section_inner(r, s, facts, acts, last):
    inner = scope_html(r.get("scope") or {}) if s.get("_scope") else "".join(block_html(b, facts, acts) for b in s.get("blocks") or [])
    if s.get("kind") == "appendix" and last:
        inner += facts_html(facts, r.get("metrics")) + metrics_html(r.get("metrics")) + provenance_html(r.get("provenance") or {}, (r.get("scope") or {}).get("gl"))
    return inner


def kpis_html(r, facts):
    chips = "".join(f'<div class="kpi"><small>{esc(k.get("label"))}</small><b>{sub_facts("{{" + k["fact"] + "}}", facts)}</b></div>'
                    for k in r.get("kpis") or [])
    return f'<div class="kpis">{chips}</div>' if chips else ""


def render_dashboard(r, facts, meta, secs, acts, title) -> str:
    tabs, body = [], []
    for n, s in enumerate(secs, 1):
        sid = f"s{n}"
        h = sub_facts(s.get("title"), facts)
        inner = section_inner(r, s, facts, acts, n == len(secs))
        fold = s.get("_scope") or s.get("fold", s.get("kind") == "appendix")
        if not fold:                                   # 바로가기는 펼친 섹션만 — 접힌 섹션은 페이지 아래에서 연다
            tabs.append(f'<a href="#{sid}">{esc(re.sub(r"<[^>]+>", "", h))}</a>')
        if fold:
            body.append(f'<details class="box fold" id="{sid}"><summary><h2>{h}</h2></summary>{inner}</details>')
        else:
            body.append(f'<section class="box" id="{sid}"><h2>{h}</h2>{inner}</section>')
    return f"""<!doctype html><html lang="ko" class="dash"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>{CSS}</style></head><body>
<div class="dwrap"><header style="display:flex;flex-direction:column;gap:10px">
<div class="tools"><span class="eyebrow">{esc(screen_words(meta.get("subtitle"), (r.get("scope") or {}).get("gl")))}</span><button class="theme" type="button">어둡게</button></div>
<h1>{title}</h1><p class="boundary" role="note">{sub_facts(esc(r.get("boundary")), facts)}</p>
{kpis_html(r, facts)}<p class="lede">{sub_facts(r.get("lede_html"), facts)}</p>
<nav class="tabs" aria-label="섹션">{"".join(tabs)}</nav></header>
{"".join(body)}
<footer class="note">{esc(meta.get("skill"))} {esc(meta.get("version"))} · 렌더링 계약 v{CONTRACT_VERSION}</footer>
</div><script>{JS}</script></body></html>"""


def render_consulting(r, facts, meta, secs, acts, title) -> str:
    """컨설팅 한 장 — 답 → 핵심 그림 → 메시지 → 의미 → 권고 → 위험 · 다음 → 근거 자료(접힘). 칸은 블록 유형으로 모은다."""
    take = {"message": [], "implication": [], "tasks": [], "risks": [], "next": []}
    exhibit, rest = [], []
    for n, s in enumerate(secs, 1):
        keep = []
        for b in ([] if s.get("_scope") else s.get("blocks") or []):
            if s.get("kind") == "summary" and b.get("type") in take:
                take[b["type"]].append(b)
            elif s.get("kind") == "summary" and b.get("type") == "chart" and not take["message"] and len(exhibit) < 2:
                exhibit.append((s, b))                    # 메시지 앞에 둔 차트(둘까지)가 핵심 그림이다
            else:
                keep.append(b)
        rest.append((n, s, keep))
    sup = "".join(f"<li>{sub_facts(x, facts)}</li>" for x in r.get("support") or [])
    ex = (f'<section class="box"><h2>{sub_facts(exhibit[0][0].get("title"), facts)}</h2>{"".join(chart_html(b, facts) for _, b in exhibit)}</section>'
          if exhibit else "")
    msgs = "".join(message_html(b, facts) for b in take["message"])
    impl = "".join(implication_html(b, facts) for b in take["implication"])
    recs = "".join(tasks_table(b, facts, acts) for b in take["tasks"])
    risk = "".join(block_html(b, facts) for b in take["risks"])
    nxt = "".join(next_html(b, facts) for b in take["next"])
    back = []
    for n, s, keep in rest:
        inner = scope_html(r.get("scope") or {}) if s.get("_scope") else "".join(block_html(b, facts, acts) for b in keep)
        if s.get("kind") == "appendix" and n == len(secs):
            inner += facts_html(facts, r.get("metrics")) + metrics_html(r.get("metrics")) + provenance_html(r.get("provenance") or {}, (r.get("scope") or {}).get("gl"))
        if inner.strip():
            head = "한 장의 근거: 핵심 발견 · 주의할 점" if s.get("kind") == "summary" else sub_facts(s.get("title"), facts)
            back.append(f'<details class="box fold" id="s{n}"><summary><h2>{head}</h2></summary>{inner}</details>')
    return f"""<!doctype html><html lang="ko" class="dash cons"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>{CSS}</style></head><body>
<div class="dwrap"><header style="display:flex;flex-direction:column;gap:8px">
<div class="tools"><span class="eyebrow">{esc(screen_words(meta.get("subtitle"), (r.get("scope") or {}).get("gl")))}</span><button class="theme" type="button">어둡게</button></div>
<h1>{title}</h1><p class="boundary" role="note">{sub_facts(esc(r.get("boundary")), facts)}</p></header>
<section class="box ans"><p class="answer">{sub_facts(r.get("lede_html"), facts)}</p>{f"<ul class=sup>{sup}</ul>" if sup else ""}{kpis_html(r, facts)}</section>
{ex}
<section class="msgs">{msgs}</section>
<section class="box">{impl}</section>
<section class="box"><h2>권고 · 먼저 할 일부터</h2>{recs}</section>
<section class="two"><div class="box">{risk}</div><div class="box">{nxt}</div></section>
<h2 class="bk">근거 자료</h2>
{"".join(back)}
<footer class="note">{esc(meta.get("skill"))} {esc(meta.get("version"))} · 렌더링 계약 v{CONTRACT_VERSION}</footer>
</div><script>{JS}</script></body></html>"""


def render(r: dict) -> str:
    facts = r.get("facts") or {}
    meta = r.get("meta") or {}
    secs = list(r.get("sections") or [])
    i = next((k for k, s in enumerate(secs) if SPINE.index(s.get("kind")) > SPINE.index("scope")), len(secs))
    secs.insert(i, {"kind": "scope", "title": KIND_LABEL["scope"], "_scope": True})
    ids = {}
    for s in secs:
        collect_ids(s.get("blocks"), ids)
    acts = frozenset(ids.get("action", set()))
    title = esc(meta.get("title") or "리포트")
    if meta.get("layout") == "dashboard":
        return render_dashboard(r, facts, meta, secs, acts, title)
    if meta.get("layout") == "consulting":
        return render_consulting(r, facts, meta, secs, acts, title)
    toc, body = [], []
    for n, s in enumerate(secs, 1):
        sid = f"s{n}"
        toc.append(f'<li><a href="#{sid}">{n}. {esc(re.sub(r"<[^>]+>", "", sub_facts(s.get("title"), facts)))}</a></li>')
        inner = section_inner(r, s, facts, acts, n == len(secs))
        if s.get("kind") == "appendix" and n == len(secs):
            toc[-1] = toc[-1].replace("</a></li>", '</a><ol class="sub"><li><a href="#calls-seq">호출 순서</a></li>'
                                      '<li><a href="#calls-log">호출 로그</a></li><li><a href="#cost">비용 보고서</a></li></ol></li>')
        body.append(f'<section id="{sid}"><div class="kicker">{n:02d} · {KIND_LABEL[s["kind"]]}</div>'
                    f'<h2>{sub_facts(s.get("title"), facts)}</h2>{inner}</section>')
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>{CSS}</style></head><body>
<div class="page"><nav class="toc" aria-label="목차"><b>목차</b><ol>{"".join(toc)}</ol></nav>
<main><header style="display:flex;flex-direction:column;gap:12px">
<div class="tools"><span class="eyebrow">{esc(screen_words(meta.get("subtitle"), (r.get("scope") or {}).get("gl")))}</span><button class="theme" type="button">어둡게</button></div>
<h1>{title}</h1><p class="boundary" role="note">{sub_facts(esc(r.get("boundary")), facts)}</p>
{kpis_html(r, facts)}<p class="lede">{sub_facts(r.get("lede_html"), facts)}</p></header>
{"".join(body)}
<footer class="note">{esc(meta.get("skill"))} {esc(meta.get("version"))} · 렌더링 계약 v{CONTRACT_VERSION}</footer>
</main></div><script>{JS}</script></body></html>"""


# 지표 정의서 — 스킬 폴더 references/metrics.json. 있으면 사실마다 지표(구분 · 산술식)를 붙이고 부록에 «지표와 계산식»을 낸다.
METRICS_FILE = pathlib.Path(__file__).resolve().parent.parent / "references" / "metrics.json"


def attach_metrics(r: dict, arg: str | None, off: bool) -> list[str]:
    if off or r.get("metrics") is not None:
        return []
    f = pathlib.Path(arg).expanduser() if arg else METRICS_FILE
    if not f.is_file():
        return [f"지표 정의서가 없다: {f}"] if arg else []
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import metrics_check
    return metrics_check.attach(r, json.loads(f.read_text(encoding="utf-8")))


# 회사 차트 설정 — 맥락 파일(--context → LM_SKILL_CONTEXT → 스킬 폴더 assets/context.json)의 report.charts.
CONTEXT_FILE = pathlib.Path(__file__).resolve().parent.parent / "assets" / "context.json"
CHART_KEYS = {"highlight": "강조할 이름 목록(없으면 brands.ours)", "percent_digits": "% · %p 소수 자리 1 · 2",
              "month_label": " · ".join(MONTH_LABELS)}


def chart_settings(arg: str | None, off: bool) -> dict:
    import os
    opt = {"highlight": [], "percent_digits": 1, "month_label": "YYYY-MM"}
    if off:
        return opt
    p = arg or os.environ.get("LM_SKILL_CONTEXT", "").strip()
    f = pathlib.Path(p).expanduser() if p else CONTEXT_FILE
    if not f.is_file():
        if p:
            raise ValueError(f"맥락 파일이 없다: {f}")
        return opt
    ctx = json.loads(f.read_text(encoding="utf-8"))
    blank = lambda v: v in (None, "") or "⬜" in str(v)
    ch = ((ctx.get("report") or {}).get("charts") or {}) if isinstance(ctx.get("report"), dict) else {}
    bad = sorted(set(ch) - set(CHART_KEYS) - {k for k in ch if k.startswith("_")})
    if bad:
        raise ValueError(f"맥락 파일 report.charts 에 모르는 칸 {bad} — 회사가 정하는 칸은 "
                         + " · ".join(f"{k}({v})" for k, v in CHART_KEYS.items()) + ". 차트 메타 · 절대 변화량 · 예측 점선 같은 고정 규칙은 끌 수 없다")
    ours = (ctx.get("brands") or {}).get("ours")
    hl = ch.get("highlight", ours if isinstance(ours, list) else [ours] if ours else [])
    if not isinstance(hl, list) or not all(isinstance(x, str) for x in hl):
        raise ValueError("report.charts.highlight 는 이름 목록")
    opt["highlight"] = [x for x in hl if not blank(x)]
    pd = ch.get("percent_digits", 1)
    if blank(pd):
        pd = 1
    if pd not in (1, 2) or isinstance(pd, bool):            # 0 은 작은 변화를 0% 로 보이게 해 막는다
        raise ValueError("report.charts.percent_digits 는 1 · 2 (0 은 작은 변화를 0% 로 보이게 해 쓰지 않는다)")
    opt["percent_digits"] = pd
    ml = ch.get("month_label", "YYYY-MM")
    if blank(ml):
        ml = "YYYY-MM"
    if ml not in MONTH_LABELS:
        raise ValueError(f"report.charts.month_label 은 {' · '.join(MONTH_LABELS)} 중 하나")
    opt["month_label"] = ml
    return opt


# 회사 양식 자리 — 기본 CSS 뒤에 덧붙이는 스타일 파일. 같은 report.json 을 회사 색 · 글꼴 · 간격으로 그린다.
# 찾는 순서: --style → LM_REPORT_STYLE → 스킬 폴더 assets/report-style.css. 단독 HTML 이어야 하므로 바깥 주소를 막는다.
STYLE_FILE = pathlib.Path(__file__).resolve().parent.parent / "assets" / "report-style.css"
STYLE_BAD = [(re.compile(r"</\s*style|<\s*script", re.I), "HTML 태그"),
             (re.compile(r"@import", re.I), "@import(바깥 파일)"),
             (re.compile(r"url\(\s*['\"]?\s*(?:https?:|//)", re.I), "바깥 주소 url()"),
             (re.compile(r"expression\s*\(|javascript:", re.I), "스크립트 실행")]


def style_path(arg: str | None, off: bool):
    import os
    if off:
        return None
    p = arg or os.environ.get("LM_REPORT_STYLE", "").strip()
    if p:
        f = pathlib.Path(p).expanduser()
        if not f.is_file():
            raise ValueError(f"스타일 파일이 없다: {f}")
        return f
    return STYLE_FILE if STYLE_FILE.is_file() else None


def load_style(f) -> str:
    css = pathlib.Path(f).read_text(encoding="utf-8")
    bad = [why for rx, why in STYLE_BAD if rx.search(css)]
    if bad:
        raise ValueError(f"스타일 파일에 쓸 수 없는 것: {' · '.join(bad)} ({f}) — 단독 HTML 이라 글꼴 · 그림은 data: 로 넣는다")
    return css


def apply_style(page: str, css: str) -> str:
    """기본 CSS 뒤에 회사 스타일을 덧붙인다(같은 선택자면 회사 쪽이 이긴다)."""
    return page.replace("</head>", f'<style id="company-style">{css}</style></head>', 1)


def post_check(c: Check, page: str):
    text = re.sub(r"<style>.*?</style>|<script>.*?</script>", "", page, flags=re.S)
    for bad in ("{{", "}}", ">None<", "NaN", "undefined"):
        if bad in text:
            c.err("출력", f"미치환 · 오류 문자열 {bad!r} 이 HTML 에 남았다")


# ───────────────────────── 엑셀 근거 자료 (report.xlsx)
# HTML 의 근거 자료를 표 계산기에서 다시 쓰게 같은 report.json 에서 만든다 — 사실 목록 · 지표와 계산식 · 표마다 한 장 ·
# 그림마다 데이터 한 장 · 호출 로그 · 비용. 값은 화면 글자가 아니라 숫자 그대로 둔다(단위는 머리글에).
# 표준 라이브러리만 쓴다(zipfile) — 스킬을 쓰는 쪽에 패키지 설치를 요구하지 않는다.
XLSX_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def plain(text, facts=None) -> str:
    """인라인 HTML · {{F1}} 을 표 칸 글자로 — 사실 자리는 화면과 같은 표기로 채우고 태그는 뺀다."""
    t = "" if text is None else str(text)
    if facts:
        t = re.sub(r"\{\{\s*([A-Za-z]\w*)\s*\}\}", lambda m: html.unescape(fact_text(facts.get(m.group(1)))) if m.group(1) in facts else m.group(0), t)
    t = re.sub(r"<br\s*/?>", " ", t)
    return html.unescape(re.sub(r"<[^>]+>", "", t)).strip()


def _xcell(ref, v, style=0):
    if v is None or v == "":
        return ""
    s = f' s="{style}"' if style else ""
    if isinstance(v, bool):
        v = "예" if v else "아니오"
    if isinstance(v, (int, float)) and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        if isinstance(v, int) and not style:
            s = ' s="2"'                                  # 정수는 천 단위 쉼표
        return f'<c r="{ref}"{s}><v>{v!r}</v></c>' if isinstance(v, float) else f'<c r="{ref}"{s}><v>{v}</v></c>'
    txt = html.escape(XLSX_BAD.sub("", str(v)), quote=False)
    return f'<c r="{ref}" t="inlineStr"{s}><is><t xml:space="preserve">{txt}</t></is></c>'


def _col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _sheet_xml(rows, head_row=None):
    """rows: [[값, …], …] · head_row: 굵게 칠할 머리글 줄 번호(1부터). 열 너비는 글자 수로 대강 맞춘다."""
    width = {}
    for row in rows:
        for j, v in enumerate(row, 1):
            n = len(str(v)) if v is not None else 0
            width[j] = min(max(width.get(j, 6), n * 1.6 if re.search(r"[가-힣]", str(v or "")) else n + 2), 60)
    cols = "".join(f'<col min="{j}" max="{j}" width="{w:.0f}" customWidth="1"/>' for j, w in sorted(width.items()))
    body = []
    for i, row in enumerate(rows, 1):
        st = 1 if i == head_row else 0
        cells = "".join(_xcell(f"{_col(j)}{i}", v, st) for j, v in enumerate(row, 1))
        body.append(f'<row r="{i}">{cells}</row>')
    pane = (f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{head_row}" topLeftCell="A{head_row + 1}" activePane="bottomLeft" state="frozen"/>'
            '</sheetView></sheetViews>') if head_row else ""
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'{pane}{"<cols>" + cols + "</cols>" if cols else ""}<sheetData>{"".join(body)}</sheetData></worksheet>')


def write_xlsx(path, sheets):
    """sheets: [(이름, rows, 머리글 줄)] → .xlsx. 이름은 31자 · 금지 글자 없이 · 겹치지 않게 고친다."""
    import zipfile
    names, fixed = set(), []
    for name, rows, head in sheets:
        n = re.sub(r"[\[\]:*?/\\]", " ", str(name)).strip()[:31] or "표"
        base, k = n, 2
        while n.casefold() in names:
            suf = f" ({k})"; n = base[:31 - len(suf)] + suf; k += 1
        names.add(n.casefold()); fixed.append((n, rows, head))
    ct = "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                 for i in range(1, len(fixed) + 1))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   f'{ct}</Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{html.escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, (n, _, _) in enumerate(fixed, 1))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, len(fixed) + 1))
                   + f'<Relationship Id="rId{len(fixed) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                   '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
                   '<fill><patternFill patternType="solid"><fgColor rgb="FFEEF2F6"/></patternFill></fill></fills>'
                   '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                   '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                   '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
                   '<xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
                   '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
        for i, (_, rows, head) in enumerate(fixed, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(rows, head))
    return [n for n, _, _ in fixed]


META_ROWS = (("title", "제목"), ("takeaway", "말하는 것"), ("period", "기간"), ("unit", "단위"), ("method", "방법"), ("source", "출처"), ("limits", "한계"))


def _meta_rows(b, facts, gl, where):
    m = b.get("meta") or {}
    out = [["위치", where]]
    if b.get("caption"):
        out.append(["표 제목", plain(b.get("caption"), facts)])
    out += [[lab, plain(screen_words(m.get(k), gl), facts)] for k, lab in META_ROWS if m.get(k) not in (None, "")]
    return out + [[]]


def _chart_rows(b):
    """그림 데이터 → 표. 그림이 그린 값을 그대로(지수 · 원값 둘 다 있으면 둘 다)."""
    d, kind = b.get("data") or {}, b.get("chart")
    if kind == "line":
        series = d.get("series") or []
        head = ["x"] + [s.get("name") for s in series]
        rows = [[x] + [(s.get("values") or [None] * len(d.get("x") or []))[i] if i < len(s.get("values") or []) else None for s in series]
                for i, x in enumerate(d.get("x") or [])]
        out = [head] + rows
        raw = d.get("raw")
        if isinstance(raw, dict) and raw.get("columns") and raw.get("rows"):
            out += [[], ["원값"], [c.get("label", c.get("key")) for c in raw["columns"]]] + [[r.get(c["key"]) for c in raw["columns"]] for r in raw["rows"]]
        return out
    if kind == "bar":
        absv = d.get("abs") or []
        head = ["항목", f"값({d.get('value_unit')})" if d.get("value_unit") else "값"] + (["절대량"] if absv else [])
        return [head] + [[l, (d.get("values") or [None] * 0 + [None])[i] if i < len(d.get("values") or []) else None]
                         + ([absv[i] if i < len(absv) else None] if absv else []) for i, l in enumerate(d.get("labels") or [])]
    if kind == "heatmap":
        cols, vals, raw = d.get("cols") or [], d.get("values") or [], d.get("raw") or []
        out = [[""] + cols] + [[r] + list(vals[i] if i < len(vals) else []) for i, r in enumerate(d.get("rows") or [])]
        if raw:
            out += [[], ["원값"], [""] + cols] + [[r] + list(raw[i] if i < len(raw) else []) for i, r in enumerate(d.get("rows") or [])]
        return out
    if kind == "scatter":
        return [["항목", d.get("x_label") or "x", d.get("y_label") or "y", d.get("size_label") or "크기"]] + \
               [[p.get("label"), p.get("x"), p.get("y"), p.get("size")] for p in d.get("points") or []]
    if kind == "flow":
        stages, nodes = d.get("stages") or [], d.get("nodes") or []
        lab = {n.get("id"): n.get("label") for n in nodes}
        head = ["단계", "검색어", d.get("value_label") or "값", d.get("count_label") or "수", "이어지는 앞 검색어", "증감(%)", "증감(절대)", "비고", "묶음"]
        rows = []
        for n in nodes:
            tag = n.get("tag") or {}
            st = n.get("stage")
            rows.append([stages[st] if isinstance(st, int) and 0 <= st < len(stages) else st, n.get("label"), n.get("value"), n.get("count"),
                         lab.get(n.get("parent")), tag.get("pct"), tag.get("abs"), n.get("note") or tag.get("text"), n.get("group")])
        return [head] + rows
    return [["그림 데이터"], [json.dumps(d, ensure_ascii=False)[:30000]]]


def _walk_blocks(blocks, where):
    for b in blocks or []:
        yield b, where
        if b.get("type") == "details":
            yield from _walk_blocks(b.get("blocks"), f"{where} › {plain(b.get('summary'))}")
        if b.get("type") == "message" and isinstance(b.get("chart"), dict):
            yield {**b["chart"], "type": "chart"}, f"{where} › {plain(b.get('head'))}"


def workbook_sheets(r: dict) -> list:
    """report.json → 시트 목록. HTML 과 같은 사실 · 표 · 그림 · 호출에서 만든다."""
    facts, meta = r.get("facts") or {}, r.get("meta") or {}
    sc, pv = r.get("scope") or {}, r.get("provenance") or {}
    gl = sc.get("gl")
    by = {m.get("id"): m for m in r.get("metrics") or []}
    tables, charts = [], []
    for s in r.get("sections") or []:
        where = plain(s.get("title"), facts)
        for b, w in _walk_blocks(s.get("blocks"), where):
            if b.get("type") == "table":
                tables.append((b, w))
            elif b.get("type") == "chart":
                charts.append((b, w))
    win = sc.get("windows") or {}
    guide = [["항목", "내용"], ["제목", plain(meta.get("title"))], ["부제", plain(screen_words(meta.get("subtitle"), gl))],
             ["스킬", f'{meta.get("skill") or ""} {meta.get("version") or ""}'.strip()], ["경계", plain(r.get("boundary"), facts)],
             ["조회일", sc.get("collected_at")], ["데이터 마지막 달", sc.get("latest_month")], ["국가", gl_label(gl) if gl else None],
             ["고른 기준", plain(screen_words(sc.get("selection"), gl))], ["빠진 것", plain(sc.get("missing"))], ["뺀 것", plain(sc.get("excluded"))]]
    guide += [[f"비교 창 · {k}", v] for k, v in win.items()]
    guide += [[], ["이 파일", "리포트(HTML)와 같은 입력에서 만든 근거 자료입니다. 값은 숫자 그대로 두고 단위는 머리글에 적었습니다."],
              ["시트", "사실 목록 · 지표와 계산식 · 표마다 한 장 · 그림마다 데이터 한 장 · 호출 로그 · 비용"]]
    sheets = [("읽는 법", guide, 1)]
    frows = [["ID", "값", "단위", "화면 표기"] + (["지표", "구분"] if by else []) + ["라벨", "계산", "출처"]]
    for k, f in facts.items():
        m = by.get(f.get("metric")) or {}
        frows.append([k, f.get("value"), f.get("unit"), html.unescape(fact_text(f))] + ([m.get("name"), m.get("kind")] if by else [])
                     + [f.get("label"), plain(screen_words(f.get("calc"), gl)), plain(screen_words(f.get("source"), gl))])
    sheets.append(("사실 목록", frows, 1))
    if by:
        names = {m.get("id"): m.get("name") for m in r.get("metrics") or []}
        mrows = [["지표 ID", "지표", "구분", "출처", "입력", "산술식", "기준", "단위", "사실"]]
        for m in r.get("metrics") or []:
            mrows.append([m.get("id"), m.get("name"), m.get("kind"), plain(screen_words(m.get("source"), gl)),
                          " · ".join(str(names.get(i, i)) for i in m.get("inputs") or []), plain(screen_words(m.get("formula"), gl)),
                          m.get("threshold"), m.get("unit"), ", ".join(k for k, f in facts.items() if f.get("metric") == m.get("id"))])
        sheets.append(("지표와 계산식", mrows, 1))
    for n, (b, w) in enumerate(tables, 1):
        cols = b.get("columns") or []
        unit_of = lambda c: "%" if c.get("role") == "pct_change" else c.get("unit", "")
        head = [f'{plain(c.get("label", c.get("key")))}' + (f"({unit_of(c)})" if unit_of(c) else "") for c in cols]
        has_note = any(x.get("note") for x in b.get("rows") or [])
        top = _meta_rows(b, facts, gl, w)
        rows = [[x.get(c["key"]) if isinstance(x.get(c["key"]), (int, float)) else plain(x.get(c["key"]), facts) for c in cols]
                + ([plain(x.get("note"), facts)] if has_note else []) for x in b.get("rows") or []]
        sheets.append((f"표 {n} {plain(b.get('caption') or (b.get('meta') or {}).get('title') or '')}"[:31],
                       top + [head + (["비고"] if has_note else [])] + rows, len(top) + 1))
    for n, (b, w) in enumerate(charts, 1):
        top = _meta_rows(b, facts, gl, w)
        sheets.append((f"그림 {n} {plain((b.get('meta') or {}).get('title') or '')}"[:31], top + _chart_rows(b), len(top) + 1))
    ccols = SCREEN_CALL_COLS + [("purpose", "목적"), ("reused_from", "재사용")]
    crow = lambda cl: [tool_label(cl.get(k)) if k == "tool" else screen_words(cl.get(k), gl) if k == "params" and cl.get(k) is not None
                       else cl.get(k) for k, _ in ccols]
    sheets.append(("호출 로그", [[lab for _, lab in ccols]] + [crow(cl) for cl in pv.get("calls") or []], 1))
    cs = cost_summary(pv)
    unit = cs["unit"]
    cost = [["항목", "값", "설명"], ["이번 산출물 소진", cs["total"], f"{unit} · 호출 {cs['calls']}건의 비용 합"], ["재사용 호출", cs["reused"], "건 (비용 0)"],
            ["견적", cs["estimate"], unit], ["월간 누적", cs["monthly_used"], f"{unit} · 이번 달 계정 전체 사용량(잔여량 아님)"], [],
            ["도구", "호출", f"비용({unit})"]]
    tools = {}
    for k, v in cs["by_tool"].items():
        x = tools.setdefault(tool_label(k), {"calls": 0, "cost": 0}); x["calls"] += v["calls"]; x["cost"] += v["cost"]
    cost += [[k, v["calls"], v["cost"]] for k, v in tools.items()]
    cost += [[], ["단계", "호출", f"비용({unit})"]] + [[k, v["calls"], v["cost"]] for k, v in cs["by_step"].items()]
    sheets.append(("비용", cost, 1))
    return sheets


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="공통 리포트 렌더러 — 렌더링 계약 검사 + 단독 HTML")
    ap.add_argument("report", nargs="?", help="report.json")
    ap.add_argument("-o", "--out", help="출력 HTML (기본: report.json 옆 같은 이름 .html)")
    ap.add_argument("--check", action="store_true", help="검사만 한다")
    ap.add_argument("--schema", action="store_true", help="입력 형식을 출력한다")
    ap.add_argument("--style", help="회사 양식 CSS — 기본 CSS 뒤에 덧붙인다(없으면 LM_REPORT_STYLE · assets/report-style.css 순으로 찾는다)")
    ap.add_argument("--no-style", action="store_true", help="회사 양식을 쓰지 않고 기본 양식으로 그린다")
    ap.add_argument("--context", help="회사 차트 설정을 읽을 맥락 파일(없으면 LM_SKILL_CONTEXT · assets/context.json)")
    ap.add_argument("--no-chart-settings", action="store_true", help="회사 차트 설정을 쓰지 않고 기본 표기로 그린다")
    ap.add_argument("--metrics", help="지표 정의서 JSON(없으면 스킬 폴더 references/metrics.json)")
    ap.add_argument("--no-metrics", action="store_true", help="지표 정의서를 붙이지 않는다")
    ap.add_argument("--no-xlsx", action="store_true", help="근거 자료 엑셀(<이름>.xlsx)을 쓰지 않는다")
    a = ap.parse_args()
    if a.schema:
        print(SCHEMA); return 0
    if not a.report:
        ap.error("report.json 경로가 필요하다")
    try:
        r = json.loads(pathlib.Path(a.report).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"입력 오류: {e}", file=sys.stderr); return 2
    try:
        sf = style_path(a.style, a.no_style)
        css = load_style(sf) if sf else ""
        CHART_OPT.update(chart_settings(a.context, a.no_chart_settings))
    except (OSError, ValueError) as e:
        print(f"입력 오류: {e}", file=sys.stderr); return 2
    try:
        merr = attach_metrics(r, a.metrics, a.no_metrics)
    except (OSError, ValueError) as e:
        merr = [f"지표 정의서를 읽지 못했다: {e}"]
    if merr:
        print(f"지표 정의서 위반 {len(merr)}건 — 렌더하지 않는다")
        for e in merr[:20]:
            print(f"  ✗ {e}")
        return 1
    c = validate(r)
    page = None
    if not c.errors:
        page = render(r)
        post_check(c, page)
        if css:
            page = apply_style(page, css)
    for w in c.warnings:
        print(f"  ⚠ {w}")
    if c.errors:
        print(f"계약 위반 {len(c.errors)}건 — 렌더하지 않는다")
        for e in c.errors:
            print(f"  ✗ {e}")
        return 1
    if a.check:
        print("계약 검사 통과"); return 0
    out = pathlib.Path(a.out) if a.out else pathlib.Path(a.report).with_suffix(".html")
    out.write_text(page, encoding="utf-8")
    # 산출물마다 호출 기록을 따로 볼 수 있게 — 표 계산기용 호출 로그와 비용 보고서를 HTML 옆에 쓴다
    import csv
    pv = r.get("provenance") or {}
    with out.with_suffix(".calls.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        w = csv.writer(fp)
        w.writerow([k for k, _ in CALL_COLS] + ["purpose", "reused_from"])
        for cl in pv.get("calls") or []:
            w.writerow([cl.get(k) for k, _ in CALL_COLS] + [cl.get("purpose"), cl.get("reused_from")])
    out.with_suffix(".cost.json").write_text(json.dumps(cost_summary(pv), ensure_ascii=False, indent=1), encoding="utf-8")
    # 근거 자료 엑셀 — 사실 목록 · 지표와 계산식 · 표 · 그림 데이터 · 호출 로그 · 비용을 같은 입력에서
    xl = None
    if not a.no_xlsx:
        xl = out.with_suffix(".xlsx")
        write_xlsx(xl, workbook_sheets(r))
    cs = cost_summary(r.get("provenance") or {})
    print(f"렌더: {out} · 섹션 {len(r.get('sections') or []) + 1} · 사실 {len(r.get('facts') or {})}"
          f" · 호출 {cs['calls']}건 · 소진 {cs['total']:,} → {out.with_suffix('.calls.csv').name} · {out.with_suffix('.cost.json').name}"
          + (f" · {xl.name}" if xl else "")
          + (f" · 경고 {len(c.warnings)}" if c.warnings else "") + (f" · 회사 양식 {sf.name}" if css else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
