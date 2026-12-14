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
SCOPE_LABEL = {"collected_at": "데이터 조회일", "latest_month": "데이터 기준월", "gl": "국가", "selection": "분석 대상 검색어",
               "missing": "데이터 공백", "excluded": "제외 대상", "windows": "분석 기간", "dictionary": "분류 사전"}
SCOPE_OPTIONAL = ["dictionary"]                       # 있으면 데이터 범위에 줄을 더한다(회사 사전 · client_dict.py stamp)
# 다음 질문의 «이어 쓸 스킬» — 공개 키트의 분석 스킬 이름(계약 §5 v1.5). 모르는 이름은 경고만 한다
KIT_SKILLS = ("benchmark-competitors", "compare-markets-across-countries", "decode-search-intent", "discover-sub-markets",
              "draft-search-campaigns", "find-customer-needs", "find-journey-leaks", "find-taste-words", "forecast-season-demand",
              "map-entry-situations", "map-your-market", "rank-category-brands", "read-search-context", "search-intent-shift",
              "separate-buyers-from-browsers", "spot-segment-risers", "spot-trends", "trace-search-journey", "track-search-share",
              "validate-product-ideas")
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
CONTRACT_VERSION = "1.6"                                           # references/report-contract.md 의 version 과 같아야 한다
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
   "cost": "비용", "branches": [{"if": "결과", "then": "이어질 행동"}],
   "skill": "이어 쓸 스킬(선택 · v1.5)", "pass": [{"label": "넘겨줄 것", "file": "이 실행의 파일" 또는 "values": [...]}]}]}                       ← 다음 단계 · 다음 질문
  layout "consulting" — 한 장은 요약 섹션에서 만든다: 답(lede · support · kpis) → 핵심 그림(요약에서 메시지 앞에 둔 차트 · 둘까지) → 메시지 2~4 → 의미 → 권고 표(tasks) → 위험 · 다음.
     다른 섹션과 요약의 나머지 블록은 근거 자료(접힘)
  "support": ["답을 받치는 사실 문장 {{F1}}"](선택 · 4개까지)
  "basis"(선택 · v1.5): 이 결과가 기대는 것 — {"context": {"state": "회사"|"예시", "note": "자사 · 경쟁 · 품목 경계"},
     "rules": {"assumed": ["가정으로 둔 판정 기준"], "company": ["회사가 정한 기준"]}, "may_change": ["보강하면 달라질 수 있는 것"]}
     분류 사전 상태는 scope.dictionary 에서 읽는다. 칸이 비어도 렌더는 멈추지 않고 «기록 없음»으로 그린다
  meta.no_tasks(선택 · v1.5): 실행을 권하지 않게 설계된 스킬 — 컨설팅 한 장에서 권고 표(tasks)를 빼고 그린다
  "thesis"(선택 · v1.6): 전략적 핵심 판단 — "한 문장(60자 이하 · 결론만)" 또는 {"text": …, "tag": "가설 기반 파일럿 · 사내 지표 검증", "points": ["근거 수치 한 줄", … 셋까지]}
     없으면 답의 첫 문장으로 그리고 경고한다. PPT 제목도 이것을 먼저 쓴다(46자 이하일 때)
  "exec_summary"(선택 · v1.6): 경영진 요약 세 칸 — {"situation": [...], "action": [...], "risks": [...]} 각 셋까지 · 개조식 명사형(«…선점 34/35 경로» · «…미확인»)
     없으면 핵심 판단 근거 · 과제 · 위험의 첫 문장을 개조식으로 바꿔 쓴다
  meta.slide_title(선택 · v1.6): PPT 한 장의 제목 — 한 줄(46자 이하) 답 문장. 없으면 답의 첫 문장, 그것도 길면 리포트 제목
  meta.focus(선택 · v1.6): 강조할 이름 목록 — 자사가 없는 스킬은 빌더가 «주목할 변화»(품목과 다르게 움직이는 1위 등)를 적는다. 그림 · PPT 에서 코랄 한 곳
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


OWN_TAG = re.compile(r"(?:^|[·(\[]\s*)자사(?:\s*(?:$|[·)\]]))")


def is_own(name) -> bool:
    """강조할 이름 — 회사 설정의 highlight · meta.focus 에 든 이름, 또는 라벨에 «· 자사» 표시가 붙은 항목."""
    raw = str(name or "")
    if OWN_TAG.search(raw):
        return True
    n = raw.casefold().replace(" ", "")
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


# 응답 필드 경로 · 저장 파일 경로 → 화면 말(부록 출처 칸). 원래 경로는 CSV 호출 기록과 저장 파일에 남는다
FIELD_WORDS = [
    (r"\s*\((?:data_type=)?(?:all|ads_metrics|ads_info)\)", ""),
    (r"\bnv_volume_avg\b", "네이버 월평균 검색량"), (r"\bgg_volume_avg\b", "구글 월평균 검색량"),
    (r"monthly_volume\[\]\.total", "월별 검색량(합산)"), (r"monthly_volume\[\]\.month", "월"),
    (r"data\[\]\.ads_metrics(?:\.[a-z_]+)?|ads_metrics\.volume_total", "검색량(합산)"),
    (r"demography\([^)]*\)", "성 · 연령 비중"), (r"cost_detail\.total_cost", "호출 비용"),
    (r"request(?:_detail)?\.keyword|data\[\]\.keyword", "조회 검색어"),
    (r"\bads_metrics\b", "검색량 지표"), (r"\bads_info\b", "광고 지표"),
    (r"\b(?:raw|out)/[\w.\-]+\.(?:json|jsonl|csv)\b|\b(?:calls\.jsonl|request\.json)\b", "저장 파일"),
]


def screen_words(text, gl=None):
    """출처 · 호출 조건 · 부제 같은 딸린 글의 도구 이름 · 응답 필드 · 국가 코드를 화면 말로 바꾼다. 입력 데이터는 그대로 둔다."""
    t = "" if text is None else str(text)
    for pat, rep in FIELD_WORDS:
        t = re.sub(pat, rep, t)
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


def check_basis(c: Check, r: dict):
    """이 결과가 기대는 것(basis) — 비어도 렌더는 멈추지 않는다. «기록 없음»으로 그리고 경고만 남긴다(계약 §2 v1.5)."""
    bs = r.get("basis") or {}
    if not bs:                                   # 빌더가 아직 채우지 않음 — 화면은 «기록 없음», 렌더 끝 알림 한 줄(경고로 세지 않는다)
        return
    for k, name in (("context", "사업 맥락"), ("rules", "판정 규칙"), ("may_change", "달라질 수 있는 것")):
        if not bs.get(k):
            c.warn(f"basis.{k}", f"{name} 기록이 없다 — 화면에 «기록 없음»으로 보인다")
    ctx = bs.get("context") or {}
    if ctx and ctx.get("state") not in ("회사", "예시"):
        c.warn("basis.context.state", "상태는 «회사» 또는 «예시» — 그 밖은 «기록 없음»으로 보인다")
    for w in [ctx.get("note")] + list((bs.get("rules") or {}).get("assumed") or []) + list((bs.get("rules") or {}).get("company") or []) + list(bs.get("may_change") or []):
        hit = [j for j in JARGON if j in re.sub(r"<[^>]+>", " ", str(w or ""))]
        if hit:
            c.warn("basis", f"내부 용어 {hit} — 업무 말로 바꾼다")


def basis_rows(r: dict):
    """[(칸, 상태, 문장)] — 분류 사전 · 사업 맥락 · 판정 규칙 · 달라질 수 있는 것. 상태는 실행 기록에서만 읽는다."""
    bs, sc = r.get("basis") or {}, r.get("scope") or {}
    rows = []
    if sc.get("dictionary"):
        rows.append(("분류 사전", "사내", f"사내 분류 사전을 반영했습니다. {sc['dictionary']}"))
    else:
        rows.append(("분류 사전", "스킬 기본", "스킬 기본 사전을 적용했습니다. 사내 분류 사전을 반영하면 분류와 순위가 달라질 수 있습니다."))
    ctx = bs.get("context") or {}
    note = f" ({ctx['note']})" if ctx.get("note") else ""
    if ctx.get("state") == "회사":
        rows.append(("비즈니스 맥락", "사내", f"사내 맥락 파일을 반영했습니다{note}."))
    elif ctx.get("state") == "예시":
        rows.append(("비즈니스 맥락", "예시", f"예시 설정을 적용했습니다{note}." + ("" if (r.get("meta") or {}).get("no_tasks") else " 실행 과제의 담당과 기준값은 제안입니다.")))
    else:
        rows.append(("비즈니스 맥락", "미반영", "비즈니스 맥락을 반영하지 않았습니다. 자사 · 경쟁 · 품목 경계가 사내 기준과 다를 수 있습니다."))
    ru = bs.get("rules")
    if not isinstance(ru, dict):
        rows.append(("판정 규칙", "미반영", "사내 판정 규칙을 반영하지 않았습니다. 사내 기준을 적용하면 판정이 달라질 수 있습니다."))
    else:
        asm, com = list(ru.get("assumed") or []), list(ru.get("company") or [])
        parts = []
        if asm:
            parts.append(f"가정 기준 {len(asm)}개: {' · '.join(map(str, asm))}. 사내 기준을 적용하면 판정이 달라질 수 있습니다.")
        if com:
            parts.append(f"사내 기준 {len(com)}개: {' · '.join(map(str, com))}.")
        rows.append(("판정 규칙", f"가정 {len(asm)}개" if asm else ("사내" if com else "가정 없음"), " ".join(parts) or "가정 기준이 없습니다."))
    mc = list(bs.get("may_change") or [])
    rows.append(("보강 시 변동 가능 항목", "목록" if mc else "미반영", " · ".join(map(str, mc)) if mc else "미반영"))
    return rows


def basis_line(r: dict) -> str:
    rows = {k: (st, tx) for k, st, tx in basis_rows(r)}
    mc = list((r.get("basis") or {}).get("may_change") or [])
    head = f'분류 사전: {rows["분류 사전"][0]} · 비즈니스 맥락: {rows["비즈니스 맥락"][0]} · 판정 규칙: {rows["판정 규칙"][0]}.'
    tail = (f" 사내 기준 보강 시 변동 가능 항목: {' · '.join(map(str, mc))}." if mc
            else " 사내 분류 사전 · 비즈니스 맥락 · 판정 규칙을 보강하면 결과가 달라질 수 있습니다.")
    return esc(head + tail)


def basis_html(r: dict) -> str:
    trs = "".join(f"<tr><th>{esc(k)}</th><td>{esc(st)}</td><td>{esc(tx)}</td></tr>" for k, st, tx in basis_rows(r))
    return (f'<div class="tbl wide basis"><table><caption>분석 전제 (Assumptions) · 사내 기준 보강 시 결과가 달라질 수 있습니다</caption>'
            f'<thead><tr><th>항목</th><th>적용 상태</th><th>내용</th></tr></thead><tbody>{trs}</tbody></table></div>')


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
        elif kind == "radar":
            axes = d.get("axes") or []
            if len(axes) < 3:
                c.err(where, f"레이더 축은 3개 이상 — 받은 {len(axes)}개")
            for s in d.get("series") or []:
                if len(s.get("values") or []) != len(axes):
                    c.err(where, f"레이더 계열 «{s.get('name')}» 값 수가 축 수와 다르다")
            if not d.get("value_unit"):
                c.err(where, "레이더에 value_unit(값 단위)이 없다")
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
            sk = q.get("skill")
            if sk and sk not in KIT_SKILLS:
                c.warn(f"{where} · questions[{i}].skill", f"공개 키트에 없는 스킬 이름 {sk!r} — 그대로 보인다")
            if q.get("pass") and not sk:
                c.warn(f"{where} · questions[{i}].pass", "넘겨줄 것(pass)이 있는데 이어 쓸 스킬(skill)이 없다 — 넘김 파일을 쓰지 않는다")
            for j, x in enumerate(q.get("pass") or []):
                if not isinstance(x, dict) or not str(x.get("label") or "").strip():
                    c.warn(f"{where} · questions[{i}].pass[{j}]", "넘겨줄 것은 {label, file 또는 values} — 이름(label)이 비었다")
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
        th = r.get("thesis")
        tt = plain((th.get("text") if isinstance(th, dict) else th) or "", r.get("facts") or {})
        if tt and len(tt) > 60:                           # 없으면 답의 첫 문장으로 그린다 — 경고 없이 렌더 출력에만 알린다
            c.warn("consulting", f"thesis 는 한 문장 60자 이하 · 받은 {len(tt)}자 — 결론만 남기고 근거는 points 로")
        st = plain((r.get("meta") or {}).get("slide_title"), r.get("facts") or {})
        if len(st) > 46:                                  # PPT 제목은 한 줄 — 넘으면 말줄임으로 잘린다(멈추지 않는다)
            c.warn("consulting", f"meta.slide_title 은 한 줄(46자 이하) · 받은 {len(st)}자 — PPT 에서 끝이 잘린다")
        no_tasks = bool((r.get("meta") or {}).get("no_tasks"))   # 실행을 권하지 않게 설계된 스킬 — 권고 표를 두지 않는다(계약 §5 v1.5)
        for t, name in (("implication", "의미"), ("tasks", "권고(할 일)"), ("risks", "위험과 모르는 것"), ("next", "다음 단계")):
            if t == "tasks" and no_tasks:
                if cnt(t):
                    c.warn("consulting", "meta.no_tasks 인데 권고(tasks) 블록이 있다 — 그리지 않는다")
                continue
            if cnt(t) != 1:
                c.err("consulting", f"요약 섹션의 {name}({t}) 블록은 하나 — 받은 {cnt(t)}개")
    check_basis(c, r)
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
    marked_ids = {m.get("node") for m in d.get("marks") or []}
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
        if i in marked_ids or (i != root and is_own(n.get("label"))):
            cls += " own"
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


def svg_radar(d):
    """레이더 — axes(축 이름) · series[{name, values, dash?}] · value_unit. 첫 계열의 최댓값을 바깥 고리로 둔 선형 눈금.
    첫 계열이 0 인 축은 «검색 신호 없음»으로 적고 다각형에 넣지 않는다(없는 값을 0 으로 그려 오해하지 않게)."""
    axes, ser = d.get("axes") or [], [s for s in d.get("series") or [] if s.get("values")]
    if len(axes) < 3 or not ser:
        return '<p class="note">축 3개 미만 · 차트 생략</p>'
    n, size = len(axes), 560
    cx, cy, R = size / 2, size / 2 + 4, size * 0.31
    base = ser[0]["values"]
    mx = max([v or 0 for s in ser for v in s["values"]]) or 1
    pt = lambda i, v: (cx + R * (v or 0) / mx * math.sin(2 * math.pi * i / n), cy - R * (v or 0) / mx * math.cos(2 * math.pi * i / n))
    unit = d.get("value_unit") or ""
    out = []
    for g in (0.25, 0.5, 0.75, 1):
        out.append('<polygon points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, mx * g) for i in range(n))) + '" class="rd-grid"/>')
    for i in range(n):
        x, y = pt(i, mx)
        out.append(f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" class="rd-grid{"" if base[i] else " off"}"/>')
    x, y = pt(0, mx)
    out.append(f'<text x="{x + 6:.1f}" y="{y - 6:.1f}" class="tick">{fmt(mx)}{esc(unit)}</text>')
    for k, s in enumerate(ser):
        vals = s["values"]
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, v) for i, v in enumerate(vals) if base[i]))
        cls = "rd-s0" if k == 0 else "rd-s1"
        out.append(f'<polygon points="{pts}" class="{cls}"{" stroke-dasharray=\"6 4\"" if k else ""}/>')
        out += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" class="{cls} dot"/>' for x, y in (pt(i, v) for i, v in enumerate(vals) if v)]
    for i, a in enumerate(axes):
        x, y = pt(i, mx * 1.16)
        anc = "middle" if abs(x - cx) < 8 else ("start" if x > cx else "end")
        sub = f"{fmt(base[i])}{unit}" if base[i] else "검색 신호 없음"
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anc}" class="lab{"" if base[i] else " off"}">{esc(a)}</text>'
                   f'<text x="{x:.1f}" y="{y + 15:.1f}" text-anchor="{anc}" class="tick">{esc(sub)}</text>')
    lg = "".join(f'<line x1="{20 + k * 190}" x2="{48 + k * 190}" y1="{size + 22}" y2="{size + 22}" class="{"rd-s0" if k == 0 else "rd-s1"} leg"{" stroke-dasharray=\"6 4\"" if k else ""}/>'
                 f'<text x="{54 + k * 190}" y="{size + 26}" class="tick">{esc(s.get("name"))}</text>' for k, s in enumerate(ser[:2]))
    return f'<svg viewBox="-60 0 {size + 120} {size + 40}" class="chart radar" role="img">{"".join(out)}{lg}</svg>'


def chart_html(b, facts):
    m, d, kind = b.get("meta") or {}, b.get("data") or {}, b.get("chart")
    body = {"line": svg_line, "bar": svg_bar, "heatmap": heatmap, "scatter": svg_scatter, "flow": svg_flow, "radar": svg_radar}.get(kind, lambda _: "")(d)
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
            + row("internal_data", "측정 지표 (사내 KPI)") + f"<div><dt>판단 기준</dt><dd><ul>{crit}</ul></dd></div></dl></article>")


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


def ex_line(b) -> str:
    """메시지의 대표 검색어(examples) 한 줄 — 없으면 빈 문자열. 화면 · PPT 가 같은 줄을 쓴다."""
    xs = [str(x) for x in (b.get("examples") or []) if str(x).strip()][:3]
    return ("대표 검색어 " + " · ".join(f"«{x}»" for x in xs)) if xs else ""


def ex_p(b) -> str:
    ex = ex_line(b)
    return f'<p class="note msg-ex">{esc(ex)}</p>' if ex else ""


def message_html(b, facts):
    ex = ex_p(b)
    pts = "".join(f"<li>{sub_facts(x, facts)}</li>" for x in b.get("points") or [])
    ch = chart_html(b["chart"], facts) if b.get("chart") else ""
    st = (f'<div class="conf">근거 강도 <b>{esc(b["strength"])}</b>{" · " + sub_facts(esc(b.get("note")), facts) if b.get("note") else ""}</div>'
          if b.get("strength") else "")
    return (f'<article class="msg" id="{esc(b.get("id"))}"><h3>{sub_facts(esc(b.get("head")), facts)}</h3>{ex}<ul>{pts}</ul>{ch}'
            f'<p class="sowhat"><b>전략적 함의</b> {sub_facts(b.get("so_what"), facts)}</p>{st}</article>')


def implication_html(b, facts):
    un = " · ".join(esc(x) for x in b.get("unreviewed") or [])
    un = f"미검토 영역: {un}" if un else ""
    return f'<p class="impl"><b>전략적 시사점</b> {sub_facts(b.get("html"), facts)}{f" <small>{un}</small>" if un else ""}</p>'


SKILL_CATALOG = "https://lm-skill-catalog.vercel.app/skills/"   # 연계 스킬 링크 — 공개 스킬 라이브러리의 스킬 페이지
SKILL_TITLES = {                                      # 스킬 라이브러리의 스킬 이름(한국어). 라이브러리에 없는 스킬은 링크 없이 이름만
    "benchmark-competitors": "경쟁 브랜드 월간 벤치마크", "compare-markets-across-countries": "나라별 시장 비교하기",
    "decode-search-intent": "검색하는 이유 해독하기", "discover-sub-markets": "주변 하위 시장 찾기",
    "find-customer-needs": "고객 불편 · 니즈 찾기", "find-journey-leaks": "검색 여정이 경쟁 브랜드로 이탈하는 지점 찾기",
    "find-taste-words": "문구에 쓸 취향 낱말 찾기", "forecast-season-demand": "시즌 수요와 준비 시점 가늠하기",
    "map-entry-situations": "카테고리에 들어오는 상황 지도 그리기", "map-your-market": "카테고리 검색어 지도 그리기",
    "rank-category-brands": "분야별 브랜드 검색 순위 보기", "read-search-context": "검색 맥락 읽기",
    "separate-buyers-from-browsers": "살 사람과 둘러보는 사람 나누기", "spot-segment-risers": "떠오르는 고객층 세그먼트 찾기",
    "spot-trends": "초기 트렌드 신호 잡기", "trace-search-journey": "검색 앞뒤 여정 따라가기",
    "track-search-share": "브랜드 검색 점유율 추적하기", "validate-product-ideas": "상품 아이디어 수요 검증하기",
}
SKILL_UNLISTED = {"search-intent-shift": "검색 목적 이동 읽기", "draft-search-campaigns": "검색 캠페인 초안 만들기"}


def skill_link_html(q, facts) -> str:
    """연계 스킬 — 스킬 라이브러리 링크 + 펼치는 칸(역할 · 인계 항목 · 인계 파일 · 실행 방법 · 비용은 카드 본문). 스킬이 없으면 빈 글자."""
    sk = q.get("skill")
    if not sk:
        return ""
    name = SKILL_TITLES.get(sk) or SKILL_UNLISTED.get(sk) or sk
    link = (f'<a class="sk-link" href="{SKILL_CATALOG}{esc(sk)}/" target="_blank" rel="noopener">스킬 라이브러리에서 보기 ↗</a>' if sk in SKILL_TITLES
            else '<span class="sk-link off">스킬 라이브러리 미등재</span>')
    ps = [x for x in q.get("pass") or [] if isinstance(x, dict) and x.get("label")]
    rows = [("연계 스킬", f"{esc(name)} <code>{esc(sk)}</code>"),
            ("인계 항목", " · ".join(esc(x["label"]) + (f' <span class="note">{esc(x.get("value") if isinstance(x.get("value"), str) else "")}</span>' if isinstance(x.get("value"), str) else "") for x in ps) or "미반영"),
            ("인계 파일", f"<code>next/{esc(sk)}.json</code> (리포트와 같은 폴더)"),
            ("실행 방법", f"Claude에서 <code>/{esc(sk)}</code> 스킬을 부르고 인계 파일을 함께 넘깁니다.")]   # 비용은 카드 본문에만(같은 글자 두 번 · 2026-12-14 검토 지적)
    return (f'<details class="sk-tg"><summary><span class="sk">연계 스킬 · {esc(name)}</span>{link}</summary>'
            f'<table class="sk-kv">{"".join(f"<tr><th>{a}</th><td>{v}</td></tr>" for a, v in rows)}</table></details>')


PAA_ICON = ('<svg class="paa-ic" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><circle cx="10" cy="10" r="6.2" fill="none" stroke="currentColor" stroke-width="2.2"/>'
            '<path d="M14.6 14.6 20 20" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>')


def split_sentences(text) -> list:
    """문단을 문장으로 — 마침표 · 물음표 뒤 공백에서 자른다(소수점 · 괄호 안은 자르지 않는다)."""
    s, out, buf, depth = str(text or "").strip(), [], "", 0
    for i, ch in enumerate(s):
        buf += ch
        depth += ch in "(«[" ; depth -= ch in ")»]"
        if ch in ".?" and depth <= 0 and (i + 1 == len(s) or s[i + 1] == " "):
            out.append(buf.strip()); buf = ""
    if buf.strip():
        out.append(buf.strip())
    return [x for x in out if x]


def paa_text(q, facts) -> str:
    """질문 문안 — **굵게** 표시가 있으면 그 부분을, 없으면 «검색어» 를 굵게(관련 질문 칩처럼 핵심어만 진하게)."""
    s = sub_facts(esc(q), facts)
    if "**" in s:
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    return re.sub(r"«([^»]+)»", r"«<b>\1</b>»", s)


def paa_html(questions, facts, steps=False) -> str:
    """후속 검증 과제 — 관련 질문 칩(돋보기 · 둥근 칸 · 핵심어 굵게). 누르면 검증 방법 · 판단 갈래 · 연계 스킬 · 비용이 펼쳐진다."""
    out = []
    for k, q in enumerate(questions or [], 1):
        free = q.get("free") if q.get("free") is not None else bool(re.search(r"크레딧\s*없음|비용\s*없음|0\s*크레딧|저장된 결과|추가 조회 없음", str(q.get("cost") or "")))   # 저장된 결과로 확인하는 과제는 비용 없음
        tag = (f'<span class="paa-st">STEP {k}</span>' if q.get("cost") else f'<span class="paa-st">STEP {k} · {"비용 없음" if free else "크레딧 소요"}</span>') if steps else ""   # 비용 줄이 있으면 배지에 되풀이하지 않는다(2026-12-14 검토 지적)
        br = "".join(f'<li><b>{sub_facts(esc(x.get("if")), facts)}</b> → {sub_facts(esc(x.get("then")), facts)}</li>' for x in q.get("branches") or [])
        rows = ([f'<p><span class="paa-lb">검증 방법</span>{sub_facts(esc(q["how"]), facts)}</p>'] if q.get("how") else []) \
            + ([f'<div><span class="paa-lb">판단 기준</span><ul>{br}</ul></div>'] if br else []) \
            + ([f'<p><span class="paa-lb">비용</span>{sub_facts(esc(q["cost"]), facts)}</p>'] if q.get("cost") else [])
        out.append(f'<details class="paa"><summary>{PAA_ICON}<span class="paa-q">{paa_text(q.get("q"), facts)}</span>{tag}</summary>'
                   f'<div class="paa-bd">{"".join(rows)}{skill_link_html(q, facts)}</div></details>')
    return f'<div class="paa-list">{"".join(out)}</div>'


def step_cards(steps, facts) -> str:
    """실행 순서 — «A1 … → A2 …» 를 과제 카드와 화살표로. 과제 ID 가 앞에 있으면 배지로 뗀다."""
    rows = []
    for s in steps or []:
        cards = []
        for part in [x.strip() for x in re.split(r"\s*→\s*", str(s)) if x.strip()]:
            m = re.match(r"([A-Z]\d+)\s+(.*)", part)
            pid, body = (m.group(1), m.group(2)) if m else ("", part)
            cards.append(f'<div class="stc">{f"<span class=stc-id>{esc(pid)}</span>" if pid else ""}<div class="stc-t">{sub_facts(body, facts)}</div></div>')
        rows.append('<div class="stc-row">' + '<span class="stc-ar" aria-hidden="true">→</span>'.join(cards) + "</div>")
    return f'<div class="stc-wrap"><div class="stc-h">실행 순서</div>{"".join(rows)}</div>' if rows else ""


def next_html(b, facts):
    return f'<div class="next"><h3>후속 검증 과제</h3>{step_cards(b.get("steps"), facts)}{paa_html(b.get("questions"), facts)}</div>'


def tasks_table(b, facts, acts):
    rows = []
    for it in b.get("items") or []:
        k = it.get("kpi") or {}
        base = sub_facts(k.get("baseline"), facts) if k.get("baseline") else '<span class="ph">사내 지표 기준값 입력</span>'
        why = it.get("why") or next((ln.get("html") for ln in it.get("lines") or [] if ln.get("label") in ("근거", "순서 이유", "왜")), "")
        kws = "".join(f'<button type="button" class="kw" data-kw="{esc(x)}">{esc(x)}</button>' for x in it.get("keywords") or [])
        rows.append(f'<tr id="task-{esc(it.get("id"))}"><td><span class="no">{esc(it.get("id"))}</span></td><td><b>{sub_facts(esc(it.get("title")), facts)}</b>'
                    f'{f"<div class=kws>{kws}</div>" if kws else ""}</td><td>{sub_facts(why, facts)}</td><td>{esc(it.get("owner"))}</td>'
                    f'<td>{sub_facts(esc(k.get("metric")), facts) if k.get("metric") else "미반영"}</td><td>{base}</td><td>{sub_facts(esc(k.get("rule")), facts) if k.get("rule") else "미반영"}</td></tr>')
    return ('<div class="tbl wide"><table class="recs"><thead><tr><th>과제 ID</th><th>실행 과제</th><th>근거 (Rationale)</th><th>담당(제안)</th><th>측정 지표 (KPI)</th>'
            f'<th>기준값</th><th>확대 · 중단 조건</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def block_html(b, facts, acts=frozenset()):
    t = b.get("type")
    if t == "paragraph":                                  # 두 문장 이상이면 한 문장씩 불릿(본문 문체 ③)
        parts = split_sentences(b.get("html"))
        if len(parts) > 1:
            return '<ul class="prose prose-pts">' + "".join(f"<li>{sub_facts(x, facts)}</li>" for x in parts) + "</ul>"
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
        return '<div class="risks"><h3>리스크 및 미검토 영역</h3><ul>' + "".join(f"<li>{sub_facts(x, facts)}</li>" for x in b.get("items") or []) + "</ul></div>"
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
    return ('<h3>핵심 사실 목록</h3><div class="tbl wide"><table><thead><tr><th scope="col">ID</th><th scope="col" class="num">값</th>' + mhead +
            f'<th scope="col">라벨</th><th scope="col">계산 근거</th><th scope="col">출처</th></tr></thead><tbody>{rows}</tbody></table></div>')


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
    return ('<h3>지표와 계산식 명세</h3><ul class="prose prose-pts"><li>원자료 값은 조회 결과를 그대로 옮겼습니다.</li><li>집계 · 파생 · 판정 값은 아래 계산식으로 산출했습니다.</li></ul>'
            '<div class="tbl wide"><table><thead><tr><th scope="col">지표명</th><th scope="col">구분</th><th scope="col">출처 · 입력</th>'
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


def appx_parts(s: dict) -> list:
    """관심 구조 섹션 하나를 부록 항목으로 나눈다 — 표 · 그림이 둘 이상이면 하나씩, 항목 이름은 표 제목(caption) · 그림 제목.
    앞에 놓인 설명은 첫 항목에, 뒤에 놓인 설명은 바로 앞 항목에 붙는다. 표 · 그림이 하나 이하면 섹션 그대로 한 항목."""
    flat = []
    for b in s.get("blocks") or []:
        flat.extend(b.get("blocks") or [] if b.get("type") == "details" else [b])
    if sum(b.get("type") in ("table", "chart") for b in flat) <= 1:
        return [(s.get("title"), s.get("blocks") or [])]
    parts, pre = [], []
    for b in flat:
        if b.get("type") in ("table", "chart"):
            parts.append((b.get("caption") or (b.get("meta") or {}).get("title") or s.get("title"), pre + [b])); pre = []
        elif parts:
            parts[-1][1].append(b)
        else:
            pre.append(b)
    return parts


def _calls_sub(pv) -> str:
    """부록 호출 로그의 부제 — «데이터 조회 이력 (C1~C5) 및 크레딧 정산»(디자인 시안)."""
    ids = [str(c.get("id")) for c in pv.get("calls") or [] if c.get("id")]
    span = f" ({ids[0]}~{ids[-1]})" if len(ids) > 1 else (f" ({ids[0]})" if ids else "")
    return f"데이터 조회 이력{span} 및 크레딧 정산"


CALL_STATUS = {"ok": "정상", "error": "오류", "partial": "일부", "skipped": "건너뜀"}


def call_val(cl, k, blank="없음"):
    """호출 기록 칸 — 상태는 한국어로, 응답에 데이터 마지막 달이 없으면 그렇게 적는다(빈칸이 «데이터 없음»으로 읽히지 않게)."""
    v = cl.get(k)
    if k == "status" and v is not None:
        return CALL_STATUS.get(str(v), v)
    if k == "data_through" and v is None:
        return "응답에 표시 없음"
    return v if v is not None else blank


def provenance_html(pv, gl=None):
    calls = pv.get("calls") or []
    cs = cost_summary(pv)
    unit = esc(cs["unit"])
    seq = "".join(
        f'<li id="call-{esc(cl.get("id"))}"><b>{esc(cl.get("id"))}</b> · {esc(cl.get("step") or "단계 없음")} · {"" if tool_label(cl.get("tool")) == cl.get("step") else esc(tool_label(cl.get("tool"))) + " · "}'
        f'{esc(screen_words(cl.get("purpose") or cl.get("params"), gl))}'
        f'<span class="note"> → 반환 {fmt(cl.get("returned"))} · {fmt(cl.get("cost"))} {unit}'
        f'{" · 재사용: " + esc(cl.get("reused_from")) if cl.get("reused_from") else ""}</span></li>' for cl in calls)
    head = "".join(f'<th scope="col"{" class=num" if k in ("returned", "cost") else ""}>{lab}</th>' for k, lab in SCREEN_CALL_COLS)
    cell = lambda cl, k: (tool_label(cl.get(k)) if k == "tool" else screen_words(cl.get(k), gl) if k == "params" and cl.get(k) is not None
                          else call_val(cl, k))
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
    kv = [("이번 분석 소진", f'{fmt(cs["total"])} {unit} · 호출 {cs["calls"]}건의 비용 합(응답에 적힌 호출별 비용)'),
          ("재사용 호출", f'{cs["reused"]}건 (비용 0)'),
          ("견적 대비", f'견적 {fmt(est)} {unit} · 차이 {"+" if cs["total"] - est > 0 else ""}{fmt(cs["total"] - est)} {unit}' if isinstance(est, (int, float)) else "견적 미반영"),
          ("월간 누적", f'{fmt(cs["monthly_used"])} {unit} · 이번 달 계정 전체 사용량(잔여량 아님)' if cs["monthly_used"] is not None else "미반영")]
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
.chart .bar{fill:var(--pos)}.chart .bar.neg{fill:var(--neg)}.chart .ln.own{stroke-width:4}.chart .bar.own{stroke:var(--fg);stroke-width:2}.chart .own{font-weight:800}.chart .pt{fill:color-mix(in srgb,var(--pri) 35%,transparent);stroke:var(--pri)}.chart .rd-grid{fill:none;stroke:var(--line,#e3e1e8);stroke-width:1}.chart .rd-grid.off{stroke-dasharray:3 5;opacity:.6}.chart .rd-s0{fill:color-mix(in srgb,var(--focus,#ff5b60) 16%,transparent);stroke:var(--focus,#ff5b60);stroke-width:2.4}.chart .rd-s1{fill:color-mix(in srgb,var(--fg) 6%,transparent);stroke:var(--mute,#6b6878);stroke-width:2}.chart .rd-s0.dot{fill:var(--focus,#ff5b60)}.chart .rd-s1.dot{fill:var(--mute,#6b6878)}.chart .leg{fill:none}.chart .lab.off{fill:var(--mute,#6b6878);font-weight:500}.chart.radar{max-width:640px;margin:0 auto;display:block}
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
.risks ul,.next ol,.next ul{margin:4px 0 0;padding-left:18px;font-size:13px;color:var(--body)}.nq{margin-top:8px}.nq.sep{margin-top:10px;padding-top:10px;border-top:1px solid var(--line)}.nq p{margin:0;font-size:13px}.nq p.note{margin-top:4px}.nq p.to{margin-top:6px;font-size:12.5px}.nq .sk{display:inline-block;border:1px solid var(--line);border-radius:2px;padding:1px 7px;font-weight:600}.nq .ps{color:var(--mute)}.basis caption{text-align:left;font-weight:600;padding:0 0 6px}.basis th{white-space:nowrap}p.basis-line{font-size:12.5px;color:var(--mute);margin:8px 0 0}
h2.bk{font-size:13px;color:var(--mute);margin:8px 0 0}
@media print{html.dash .dwrap{max-width:none;padding:0}nav.tabs{display:none}details.fold>summary::after{content:none}}
"""

JS = r"""
(function(){var r=document.documentElement,b=document.querySelector('button.theme');
function lab(){b.textContent=(r.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'))==='dark'?'밝게':'어둡게'}
if(b){b.addEventListener('click',function(){var d=(r.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'))==='dark';r.setAttribute('data-theme',d?'light':'dark');lab()});lab();}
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
    inner = (scope_html(r.get("scope") or {}) + basis_html(r)) if s.get("_scope") else "".join(block_html(b, facts, acts) for b in s.get("blocks") or [])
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
<h1>{title}</h1><p class="boundary" role="note">{sub_facts(esc(r.get("boundary")), facts)}</p><p class="basis-line" role="note">{basis_line(r)}</p>
{kpis_html(r, facts)}<p class="lede">{sub_facts(r.get("lede_html"), facts)}</p>
<nav class="tabs" aria-label="섹션">{"".join(tabs)}</nav></header>
{"".join(body)}
<footer class="note">{esc(meta.get("skill"))} {esc(meta.get("version"))}</footer>
</div><script>{JS}</script></body></html>"""


# 통합 분석 리포트(total-report) 서식 — 스킬 폴더 assets/report-theme.css(공유 자산). 있으면 consulting 을 이 서식으로 그린다.
THEME_FILE = pathlib.Path(__file__).resolve().parent.parent / "assets" / "report-theme.css"
THEME_BRIDGE = r"""
/* 밝은 서식만 — 시스템이 어둡게여도 옛 렌더러의 어두운 값(--pos · --neg · 계열색)이 흰 바탕에 섞이지 않게 고정한다(선택자 우선순위 0,3,0) */
:root.tot:not([data-theme=_]){--bg:var(--white);--fg:var(--gray-900);--body:var(--gray-700);--mute:var(--gray-500);--line:var(--gray-200);--panel:var(--gray-100);
--card:var(--white);--pri:var(--brand-purple-main);--neg:#b42318;--pos:#1f6f43;--warn-bg:#fff4e0;--warn:#8a4b00;
--s0:var(--brand-purple-main);--s1:#c2410c;--s2:#0f766e;--s3:#1d4ed8;--s4:#475569;--s5:#b45309;--sans:var(--font-family);color-scheme:light}
html.tot body{font-size:15px;line-height:1.65;word-break:keep-all;overflow-wrap:anywhere}
html.tot .tot-cover .answer{font-size:17px;font-weight:700;line-height:1.55;margin:0;color:var(--gray-900)}
html.tot .tot-cover .sup{margin:8px 0 0;padding-left:18px;color:var(--gray-700)}html.tot .tot-cover .sup li{margin:2px 0}
html.tot .ti-mod__body ul.pts{margin:0 0 8px;padding-left:18px;color:var(--gray-700)}html.tot .ti-mod__body ul.pts li{margin:3px 0}
html.tot .ti-mod__body .fig{border:0;padding:0;margin:8px 0}html.tot .ti-mod__body .tbl{margin:8px 0}
html.tot .sowhat{margin:8px 0 0}html.tot .conf{font-size:12.5px;color:var(--gray-500);margin-top:6px}
html.tot .risks h3,html.tot .next h3{font-size:15px;margin:0 0 6px}html.tot .two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:var(--spacing-lg)}
/* 핑크 톤 배제(2026-12-13 사용자): 코랄 · 마젠타 · 코랄 오류색을 바이올렛 · 퍼플 · 빨강으로 */
html.tot{--brand-purple-lightest:var(--brand-violet-lightest);--brand-purple-lighter:var(--brand-violet-lightest);--brand-purple-main:var(--brand-violet-main);--brand-purple-darker:var(--brand-violet-darker);--brand-coral-lightest:var(--brand-violet-lightest);--brand-coral-main:var(--brand-violet-main);--brand-coral-darker:var(--brand-violet-darker);--brand-magenta-lightest:var(--brand-violet-lightest);--brand-magenta-main:var(--brand-violet-main);--brand-magenta-darker:var(--brand-violet-darker);--brand-gradient:linear-gradient(135deg,#7F18FF 0%,#AA18CC 100%);--error-lightest:#FEF3F2;--error-lighter:#FEE4E2;--error-light:#FDA29B;--error-main:#D92D20;--error-dark:#B42318;--error-darker:#912018;--ti-how:var(--brand-violet-main);--ti-how-wash:var(--brand-violet-lightest)}
@media print{html.tot body .view-dash{display:block !important}html.tot .ti-mod__body{display:block !important}}
html.tot .ti-honest.lim{background:var(--warning-lighter);border-color:color-mix(in srgb,var(--warning-main) 35%,var(--gray-200))}html.tot .ti-honest.lim .ti-honest__lb{color:var(--warning-dark)}
html.tot .ti-mod__chev{color:var(--gray-600);font-size:13px;white-space:nowrap}html.tot .ti-mod__chev::before{content:"펼치기 ▸"}html.tot .ti-mod[open] .ti-mod__chev{transform:none}html.tot .ti-mod[open] .ti-mod__chev::before{content:"접기 ▾"}html.tot .ti-mod__ttl h2{font-size:17px;margin:0;line-height:1.45}
html.tot .ti-foot{font-size:12px;color:var(--gray-500);margin:var(--spacing-lg) 0 0}
@media print{html.tot details.ti-mod>*{display:block}}
"""


def theme_css():
    return THEME_FILE.read_text(encoding="utf-8") if THEME_FILE.is_file() else None


def tot_mod(mn, head, der, body, open_=True, flat=False, mid=""):
    idattr = f' id="{mid}"' if mid else ""
    top = (f'<span class="ti-mod__mn">{mn}</span><div class="ti-mod__ttl"><h2>{head}</h2>'
           f'{f"<div class=ti-mod__der>{der}</div>" if der else ""}</div>')
    if flat:
        return f'<section class="ti-mod ti-mod--flat"{idattr}><div class="ti-mod__hd">{top}</div><div class="ti-mod__body">{body}</div></section>'
    return (f'<details class="ti-mod"{idattr}{" open" if open_ else ""}><summary class="ti-mod__sum">{top}<span class="ti-mod__chev" aria-hidden="true"></span></summary>'
            f'<div class="ti-mod__body">{body}</div></details>')


def render_consulting_total(r, facts, meta, secs, acts, title, theme) -> str:
    """consulting 한 장을 통합 분석 리포트 서식으로 — 표지(답) → 숫자 칸 → 읽는 범위 → 핵심 그림 → 메시지 → 의미 → 권고 → 위험 · 다음 → 근거 자료(접힘)."""
    take = {"message": [], "implication": [], "tasks": [], "risks": [], "next": []}
    exhibit, rest = [], []
    for n, s in enumerate(secs, 1):
        keep = []
        for b in ([] if s.get("_scope") else s.get("blocks") or []):
            if s.get("kind") == "summary" and b.get("type") in take:
                take[b["type"]].append(b)
            elif s.get("kind") == "summary" and b.get("type") == "chart" and not take["message"] and len(exhibit) < 2:
                exhibit.append((s, b))
            else:
                keep.append(b)
        rest.append((n, s, keep))
    gl = (r.get("scope") or {}).get("gl")
    sup = "".join(f"<li>{sub_facts(x, facts)}</li>" for x in r.get("support") or [])
    kp = "".join(f'<div class="ti-kpi"><div class="ti-kpi__n">{sub_facts("{{" + k["fact"] + "}}", facts)}</div><div class="ti-kpi__l">{esc(k.get("label"))}</div></div>'
                 for k in r.get("kpis") or [])
    mods, no = [], 0

    def num():
        nonlocal no
        no += 1
        return f"{no:02d}"
    if exhibit:
        mods.append(tot_mod("그림", sub_facts(exhibit[0][0].get("title"), facts), "핵심 그림", "".join(chart_html(b, facts) for _, b in exhibit), flat=True))
    for b in take["message"]:
        pts = "".join(f"<li>{sub_facts(x, facts)}</li>" for x in b.get("points") or [])
        ch = chart_html(b["chart"], facts) if b.get("chart") else ""
        der = f'근거 강도 {esc(b["strength"])}{" · " + sub_facts(esc(b.get("note")), facts) if b.get("note") else ""}' if b.get("strength") else ""
        body = (f'{ex_p(b)}<ul class="pts">{pts}</ul>{ch}<div class="ti-plain sowhat"><strong>전략적 함의</strong> {sub_facts(b.get("so_what"), facts)}</div>')
        mods.append(tot_mod(num(), sub_facts(esc(b.get("head")), facts), der, body, mid=esc(b.get("id"))))
    if take["implication"]:
        mods.append(tot_mod("의미", "이 한 장이 뜻하는 것", "", "".join(f'<div class="ti-plain">{implication_html(b, facts).replace("<b>의미</b> ", "", 1)}</div>' for b in take["implication"]), flat=True))
    if take["tasks"]:
        mods.append(tot_mod("권고", "먼저 할 일부터", "", "".join(tasks_table(b, facts, acts) for b in take["tasks"]), flat=True))
    if take["risks"] or take["next"]:
        two = (f'<div class="two"><div>{"".join(block_html(b, facts) for b in take["risks"])}</div>'
               f'<div>{"".join(next_html(b, facts) for b in take["next"])}</div></div>')
        mods.append(tot_mod("다음", "위험과 다음 단계", "", two, flat=True))
    for n, s, keep in rest:
        inner = (scope_html(r.get("scope") or {}) + basis_html(r)) if s.get("_scope") else "".join(block_html(b, facts, acts) for b in keep)
        if s.get("kind") == "appendix" and n == len(secs):
            inner += facts_html(facts, r.get("metrics")) + metrics_html(r.get("metrics")) + provenance_html(r.get("provenance") or {}, gl)
        if inner.strip():
            head = "한 장의 근거: 핵심 발견 · 주의할 점" if s.get("kind") == "summary" else sub_facts(s.get("title"), facts)
            mods.append(tot_mod("근거", head, "", inner, open_=False, mid=f"s{n}"))
    return f"""<!doctype html><html lang="ko" class="tot"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>{CSS}</style><style>{theme}</style><style>{THEME_BRIDGE}</style></head><body class="view-mode-dash">
<div class="view-dash"><div class="dash-scroll">
<div class="tot-cover"><div class="tot-cover__eyebrow">{esc(screen_words(meta.get("subtitle"), gl))}</div>
<h1 class="tot-cover__title">{title}</h1>
<div class="tot-cover__summary"><div class="tot-cover__summary-t">답</div><p class="answer">{sub_facts(r.get("lede_html"), facts)}</p>{f"<ul class=sup>{sup}</ul>" if sup else ""}</div><div class="ti-honest lim" role="note"><span class="ti-honest__lb">분석 범위</span> {sub_facts(esc(r.get("boundary")), facts)}</div><div class="ti-honest basis-note" role="note"><span class="ti-honest__lb">분석 전제</span> {basis_line(r)}</div></div>
<section class="tot-panel tot-panel--t is-active">
{f'<div class="ti-kpis">{kp}</div>' if kp else ""}
<div class="ti-modules">{"".join(mods)}</div>
<p class="ti-foot">{esc(meta.get("skill"))} {esc(meta.get("version"))}</p>
</section></div></div><script>{JS}</script></body></html>"""


DOWNLOADS = {"xlsx": None, "pptx": None}            # main 이 렌더 전에 채운다 — 같은 폴더의 파일 이름(버튼이 가리킨다)
VIEWS_ONLY = False                                    # --views-only: 보기 탭(엑셀 · PPT 한 장)은 그리고 파일 · 받기 버튼은 싣지 않는다(공개 예시 · 2026-12-14)
NO_FILE_NOTE = "예시 화면에는 파일을 싣지 않았습니다. 스킬을 실행하면 같은 파일이 함께 나옵니다."

DOCS_CSS = r"""
/* 세 문서(리스닝마인드 분석 리포트 · 전략 브리프 · 부록) — 회색 바탕 · 코랄(카드 이미지와 같은 #ff5b60 · 2026-12-13 사용자)은 답 선과 강조 한 곳에만 */
html.tot{--brand-violet-lightest:#f4f3f6;--brand-violet-main:#4a4653;--brand-violet-darker:#2b2830;--brand-purple-lightest:#f4f3f6;--brand-purple-lighter:#f4f3f6;
--brand-purple-main:#4a4653;--brand-purple-darker:#2b2830;--brand-magenta-lightest:#f4f3f6;--brand-magenta-main:#4a4653;--brand-magenta-darker:#2b2830;
--brand-coral-lightest:#f4f3f6;--brand-coral-main:#4a4653;--brand-coral-darker:#2b2830;--success-light:#f4f3f6;--success-main:#4a4653;--success-dark:#2b2830;
--ti-how:#4a4653;--ti-how-wash:#f4f3f6;--ti-hub:#4a4653;--ti-hub-dark:#2b2830;--ti-hub-wash:#f4f3f6;--focus:#ff5b60;--focus-wash:#fff0f0}
:root.tot:not([data-theme=_]){--pri:#4a4653;--pos:#4a4653;--neg:#a19dab;--s0:#4a4653;--s1:#a19dab;--s2:#2b2830;--s3:#c9c6d0;--s4:#6e6a78;--s5:#e3e1e7}
html.tot body{background:#f4f3f6;margin:0}
.d3-bar{position:sticky;top:0;z-index:30;background:#fff;border-bottom:1px solid #e3e1e7}
.d3-bar>div{max-width:1110px;margin:0 auto;padding:10px 16px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.d3-bar .t{font-weight:600;color:#2b2830;font-size:14px;margin-right:auto}.d3-bar .t small{font-weight:400;color:#6e6a78;margin-left:8px;font-size:12.5px}
.d3-bar a.tab,.d3-bar a.dl{font-size:13px;padding:6px 12px;border:1px solid #e3e1e7;border-radius:2px;color:#4a4653;text-decoration:none;background:#fff}
.d3-bar a.tab.on{border-color:#2b2830;color:#2b2830;font-weight:600;box-shadow:inset 0 -2px 0 var(--focus)}
.d3-bar a.dl:hover,.d3-bar a.tab:hover{border-color:#a19dab}.d3-bar .sp{width:1px;height:22px;background:#e3e1e7;margin:0 4px}
.d3-bar button.pr{font:inherit;font-size:13px;padding:6px 12px;border:0;border-radius:2px;background:#2b2830;color:#fff;cursor:pointer}
.d3-doc{display:grid;grid-template-columns:220px minmax(0,840px);gap:24px;justify-content:center;align-items:start;padding:24px 16px}
html.js .d3-doc{display:none}html.js .d3-doc.on{display:grid}
.d3-nav{position:sticky;top:64px;background:#fff;border:1px solid #e3e1e7;border-top:2px solid #2b2830;border-radius:2px;padding:14px;font-size:12.5px;line-height:1.45}
.d3-nav .k{font-size:11.5px;color:#6e6a78;font-weight:600}.d3-nav .n{font-weight:600;color:#2b2830;margin:2px 0 10px;padding-bottom:8px;border-bottom:1px solid #ebe9ee}
.d3-nav a{display:block;color:#4a4653;text-decoration:none;padding:4px 6px;border-radius:2px}.d3-nav a:hover{background:#f4f3f6;color:#2b2830}
.d3-nav a.on{color:#2b2830;font-weight:600;box-shadow:inset 2px 0 0 var(--focus);background:#f8f7f9}
.d3-nav .ft{margin-top:10px;padding-top:8px;border-top:1px solid #ebe9ee;color:#6e6a78;font-size:12px}.d3-nav .ft b{display:block;color:#2b2830;font-weight:600}
.d3-sheets{display:flex;flex-direction:column;gap:24px;min-width:0}
.d3-sheet{background:#fff;border:1px solid #e3e1e7;border-radius:2px;padding:32px 36px;scroll-margin-top:72px}
.d3-h{border-bottom:1px solid #e3e1e7;padding-bottom:10px;margin-bottom:18px}.d3-sheet.first .d3-h{border-bottom:2px solid #2b2830}
.d3-h span{display:block;font-size:12px;color:#6e6a78;font-weight:600}.d3-h strong{display:block;font-size:21px;line-height:1.4;color:#2b2830;margin-top:2px}
.d3-h p{margin:6px 0 0;color:#6e6a78;font-size:13px}
.d3-sheet .ti-mod{border:0 !important;border-top:1px solid #ebe9ee !important;border-radius:0 !important;box-shadow:none !important;padding-left:0 !important;padding-right:0 !important;margin:0 !important;background:transparent !important}
.d3-sheet .ti-mod:first-of-type{border-top:0 !important}
.d3-sheet .ti-kpis{margin:16px 0}.d3-sheet .ti-kpis>*{border-radius:2px !important;border:1px solid #ebe9ee !important;background:#fff !important;box-shadow:none !important}
.d3-sheet .tot-cover{background:#fff !important;box-shadow:none !important;border:0 !important;border-radius:0 !important;padding:0 !important;margin:0 !important}
.d3-sheet .tot-cover__eyebrow{color:#6e6a78 !important}
.d3-sheet .tot-cover__summary{background:#fff !important;box-shadow:none !important;border:0 !important;border-left:3px solid var(--focus) !important;border-radius:0 !important}
.d3-sheet .ti-honest{background:#f8f7f9 !important;border-color:#ebe9ee !important;border-radius:2px !important}.d3-sheet .ti-honest *{color:inherit}
.d3-sheet .ti-mod__mn{background:#fff !important;color:#4a4653 !important;border:1px solid #c9c6d0 !important}
.d3-sheet .tbl,.d3-sheet .fig{border-radius:2px}
.d3-sub{font-size:15px;color:#2b2830;margin:22px 0 6px;padding-top:14px;border-top:1px solid #ebe9ee}.d3-sub:first-of-type{border-top:0;padding-top:0;margin-top:0}
.d3-ans{border-left:3px solid var(--focus);padding:2px 0 2px 14px;margin:0 0 14px;font-weight:600;font-size:15px;line-height:1.6;color:#2b2830}
.d3-3col{display:grid;grid-template-columns:repeat(3,1fr);border:1px solid #e3e1e7;border-radius:2px}
.d3-3col>div{padding:14px 16px;font-size:13px;line-height:1.6}.d3-3col>div+div{border-left:1px solid #e3e1e7}
.d3-3col h4{margin:0 0 8px;font-size:12.5px;color:#2b2830;padding-bottom:6px;border-bottom:1px solid #ebe9ee}.d3-3col ul{margin:0;padding-left:16px}.d3-3col li{margin:3px 0}
p.basis-line{font-size:12.5px;color:#6e6a78;margin:12px 0 0}p.basis-line b{color:#4a4653}
.d3-card{border:1px solid #e3e1e7;border-radius:2px;padding:14px 16px;margin:0 0 12px;break-inside:avoid}
.d3-card .hd{display:flex;gap:10px;align-items:baseline;border-bottom:1px solid #ebe9ee;padding-bottom:8px;margin-bottom:8px}
.d3-card .d3-no{font-size:11.5px;color:#4a4653;border:1px solid #c9c6d0;border-radius:2px;padding:1px 6px;white-space:nowrap}
.d3-card h4{margin:0;font-size:14px;color:#2b2830;line-height:1.45}.d3-card .der{font-size:12px;color:#6e6a78;margin-top:2px}
.d3-card ul{margin:0 0 6px;padding-left:18px;font-size:13px}.d3-card .sowhat{font-size:13px}
.d3-kv{width:100%;border-collapse:collapse;font-size:13px;margin:0 0 14px}.d3-kv th,.d3-kv td{border-bottom:1px solid #ebe9ee;padding:9px 10px;text-align:left;vertical-align:top}
.d3-kv th{width:150px;background:#f8f7f9;color:#2b2830;font-weight:600}.d3-kv caption{text-align:left;font-weight:600;padding:0 0 6px;color:#2b2830}
.d3-steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.d3-steps>div{border:1px solid #e3e1e7;border-top:2px solid #2b2830;border-radius:2px;padding:12px 14px;font-size:12.5px;line-height:1.55}
.d3-steps .s{font-size:11.5px;color:#6e6a78;font-weight:600}.d3-steps b.q{display:block;color:#2b2830;font-size:13px;margin:4px 0 6px}.d3-steps ul{padding-left:16px;margin:0 0 6px}
.d3-steps .sk{display:inline-block;border:1px solid #c9c6d0;border-radius:2px;padding:1px 7px;font-weight:600;color:#2b2830;margin:2px 0}
.d3-kick{margin:0 0 18px;padding-bottom:10px;border-bottom:1px solid #ebe9ee}.d3-kick span{display:block;font-size:11px;letter-spacing:.12em;color:var(--focus);font-weight:700}
.d3-kick b{display:block;font-size:13.5px;color:#4a4653;margin-top:2px}
.d3-thesis{border:1px solid #e3e1e7;border-radius:2px;padding:14px 16px;margin:0 0 12px}.d3-thesis .lb{font-size:12.5px;font-weight:700;color:#2b2830;margin-bottom:8px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.d3-tag{display:inline-block;margin-left:10px;padding:1px 8px;border:1px solid #c9c6d0;font-size:11.5px;font-weight:500;color:#4a4653;vertical-align:middle;letter-spacing:0}
.d3-thesis .th-pts{margin:8px 0 0;padding-left:18px;font-size:13px;color:#4a4653}.d3-thesis .th-pts li{margin:2px 0}
.d3-thesis .tg{font-size:11.5px;font-weight:600;color:#4a4653;border:1px solid #c9c6d0;border-radius:2px;padding:1px 7px}.d3-thesis .d3-ans{margin:0}
.d3-play thead th{background:#2b2830;color:#fff}.d3-play tbody th{width:170px}.d3-steps p.how{margin:0 0 6px;color:#4a4653}
.sk-tg{margin:8px 0 4px;border:1px solid #e3e1e7;border-radius:2px;background:#fff}
.stc-wrap{margin:6px 0 14px}.stc-h{font-size:11.5px;font-weight:600;color:#6e6a78;margin-bottom:6px}
.stc-row{display:flex;align-items:stretch;gap:8px;flex-wrap:wrap}
.stc{flex:1 1 200px;border:1px solid #e3e1e7;border-top:2px solid #2b2830;border-radius:2px;padding:10px 12px;background:#fff}
.stc:first-child{border-top-color:#ff5b60}
.stc-id{display:inline-block;font-size:11px;font-weight:700;color:#fff;background:#2b2830;padding:1px 7px;border-radius:2px;margin-bottom:6px}
.stc:first-child .stc-id{background:#ff5b60}
.stc-t{font-size:13px;line-height:1.55;color:#2b2830}.stc-ar{align-self:center;color:#8d8996;font-size:16px}
.prose-pts{margin:6px 0 10px;padding-left:20px}.prose-pts li{margin:3px 0}
.paa-list{display:flex;flex-direction:column;align-items:flex-start;gap:10px;margin:8px 0 4px}
.paa{background:#f4f3f6;border-radius:28px;max-width:100%;transition:border-radius .15s}
.paa[open]{border-radius:14px;background:#f7f6f9;width:100%}
.paa>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:14px;padding:13px 26px 13px 20px;font-size:15px;color:#2b2830;line-height:1.45}
.paa>summary::-webkit-details-marker{display:none}
.paa-ic{flex:none;color:#8d8996}.paa-q b{font-weight:700;color:#1f1c24}.paa-q{font-weight:400}
.paa-st{flex:none;margin-left:auto;padding-left:12px;font-size:11.5px;font-weight:600;color:#6e6a78}
.paa:hover>summary .paa-ic,.paa[open]>summary .paa-ic{color:#ff5b60}
.paa-bd{padding:0 22px 14px 52px;font-size:13px;line-height:1.6;color:#4a4653}.paa-bd p{margin:4px 0}.paa-bd ul{margin:2px 0 4px;padding-left:18px}
.paa-lb{display:inline-block;min-width:64px;margin-right:8px;font-size:11.5px;font-weight:600;color:#6e6a78}
@media print{.paa{break-inside:avoid}}
.sk-tg summary{cursor:pointer;list-style:none;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:2px 10px;padding:7px 10px;font-size:12.5px}
.sk-tg summary::-webkit-details-marker{display:none}.sk-tg summary::before{content:"▸";color:#6e6a78;margin-right:2px}.sk-tg[open] summary::before{content:"▾"}
.sk-tg summary .sk{flex:1 1 12em;min-width:0;font-weight:600;color:#2b2830;border:0;padding:0;margin:0;display:inline}
.sk-link{font-size:12px;color:var(--focus);text-decoration:none;white-space:nowrap;font-weight:600}.sk-link:hover{text-decoration:underline}.sk-link.off{color:#a19dab;font-weight:400}
.sk-kv{width:100%;border-collapse:collapse;font-size:12.5px;border-top:1px solid #ebe9ee}.sk-kv th,.sk-kv td{padding:6px 10px;border-bottom:1px solid #f4f3f6;text-align:left;vertical-align:top}
.sk-kv th{width:84px;color:#6e6a78;font-weight:600}.sk-kv code{font-size:11.5px;background:#f4f3f6;padding:0 4px;border-radius:2px}
@media print{.sk-tg{border:0}.sk-tg summary::before{content:""}.sk-link{display:none}}
.d3-note{border-top:1px solid #e3e1e7;margin-top:18px;padding-top:12px;color:#6e6a78;font-size:12.5px}.d3-note b{display:block;color:#4a4653;margin-bottom:4px}.d3-note ul{margin:0;padding-left:16px}
html.tot .chart .bar{fill:#4a4653}html.tot .chart .bar.neg{fill:#a19dab}html.tot .chart .bar.own{fill:var(--focus);stroke:none}
html.tot .chart .ln.own{stroke:var(--focus)}html.tot .chart .lab.own,html.tot .chart .tick.own{fill:var(--focus)}
html.tot .chart .pt.own{fill:var(--focus-wash);stroke:var(--focus);stroke-width:2}
html.tot .flow .fn.own rect{fill:var(--focus-wash);stroke:var(--focus);stroke-width:2}html.tot .flow .fl.own{stroke:var(--focus)}
html.tot table.heat th.own{color:var(--focus)}
html.tot .ti-foot{max-width:1110px;margin:0 auto;padding:0 16px 32px}
.d3-doc.d3-view,html.js .d3-doc.d3-view.on{grid-template-columns:minmax(0,1100px)}
.d3-bar a.tab.vw{border-style:dashed}.d3-bar a.tab.vw.on{border-style:solid}
.xv-h{display:flex;justify-content:space-between;align-items:flex-end;gap:12px}.xv-h a.dl{font-size:13px;padding:7px 14px;border-radius:2px;background:#2b2830;color:#fff;text-decoration:none;white-space:nowrap}
.xv-tabs{display:flex;flex-wrap:wrap;gap:4px;margin:0 0 10px}.xv-tabs button{font:inherit;font-size:12.5px;padding:5px 10px;border:1px solid #e3e1e7;border-radius:2px;background:#fff;color:#4a4653;cursor:pointer}
.xv-tabs button.on{border-color:#2b2830;color:#2b2830;font-weight:600;box-shadow:inset 0 -2px 0 var(--focus)}
.xv-tbl{overflow:auto;max-height:70vh;border:1px solid #e3e1e7;border-radius:2px}.xv-tbl table{border-collapse:collapse;font-size:12.5px;min-width:100%}
.xv-tbl th,.xv-tbl td{border-bottom:1px solid #ebe9ee;border-right:1px solid #f4f3f6;padding:5px 8px;text-align:left;vertical-align:top;white-space:nowrap;max-width:420px;overflow:hidden;text-overflow:ellipsis}
.xv-tbl thead th{position:sticky;top:0;background:#f8f7f9;color:#2b2830}.xv-tbl td.n{text-align:right;font-variant-numeric:tabular-nums}
.slide-frame{border:1px solid #e3e1e7;border-radius:2px;box-shadow:0 1px 3px rgba(43,40,48,.08)}.slide-frame svg{display:block;width:100%;height:auto}
.slide-sv .sv{display:flex;flex-direction:column;width:100%;height:100%;box-sizing:border-box;font-family:Pretendard,"Malgun Gothic",Arial,sans-serif;line-height:1.3;overflow:hidden}
.slide-sv .sv p{margin:0 0 2px}
@media print{.d3-view{display:none !important}}
@media (max-width:980px){.d3-doc,html.js .d3-doc.on{grid-template-columns:1fr}.d3-nav{position:static}.d3-3col{grid-template-columns:1fr}.d3-3col>div+div{border-left:0;border-top:1px solid #e3e1e7}}
@media print{@page{size:A4 portrait;margin:12mm 13mm}html.tot body{background:#fff}.d3-bar,.d3-nav{display:none !important}
 .d3-doc,html.js .d3-doc.on{display:block;padding:0}html.js .d3-doc:not(.on){display:none !important}
 .d3-sheet{border:0;padding:0;break-before:page}.d3-sheet.first{break-before:auto}.d3-sheet svg,.d3-sheet tr,.d3-card,.d3-steps>div,.d3-3col{break-inside:avoid}}
"""

DOCS_JS = r"""
(function(){var R=document.documentElement;R.classList.add('js');var docs=[].slice.call(document.querySelectorAll('.d3-doc'));if(!docs.length)return;
var tabs=[].slice.call(document.querySelectorAll('.d3-bar a.tab'));
function show(k){docs.forEach(function(d){d.classList.toggle('on',d.id===k)});tabs.forEach(function(a){a.classList.toggle('on',a.getAttribute('data-doc')===k)})}
function docOf(id){var el=id&&document.getElementById(id);var d=el&&el.closest('.d3-doc');return d?d.id:null}
tabs.forEach(function(a){a.addEventListener('click',function(e){e.preventDefault();var k=a.getAttribute('data-doc');show(k);history.replaceState(null,'','#'+k);scrollTo(0,0)})});
document.addEventListener('click',function(e){var a=e.target.closest('a[href^="#"]');if(!a||a.classList.contains('tab'))return;var k=docOf(decodeURIComponent(a.getAttribute('href').slice(1)));if(k)show(k)},true);
addEventListener('hashchange',function(){var k=docOf(decodeURIComponent(location.hash.slice(1)));if(k)show(k)});
var h=decodeURIComponent(location.hash.slice(1));show(docs.some(function(d){return d.id===h})?h:(docOf(h)||'report'));
[].forEach.call(document.querySelectorAll('.xv-tabs button'),function(b){b.addEventListener('click',function(){var w=b.closest('.d3-sheet');
 [].forEach.call(w.querySelectorAll('.xv-tabs button'),function(x){x.classList.toggle('on',x===b)});[].forEach.call(w.querySelectorAll('.xv-pane'),function(x){x.hidden=x.id!==b.getAttribute('data-pane')})})});
var pb=document.querySelector('.d3-bar button.pr');if(pb)pb.addEventListener('click',function(){print()});
if('IntersectionObserver' in window){var links=[].slice.call(document.querySelectorAll('.d3-nav a'));
var ob=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting)links.forEach(function(a){a.classList.toggle('on',a.getAttribute('href')==='#'+e.target.id)})})},{rootMargin:'-15% 0px -75% 0px'});
[].forEach.call(document.querySelectorAll('.d3-sheet'),function(s){ob.observe(s)})}})();
"""


def _sheet(sid, eyebrow, head, body, sub="", first=False):
    return (f'<section class="d3-sheet{" first" if first else ""}" id="{sid}"><header class="d3-h"><span>{eyebrow}</span><strong>{head}</strong>'
            f'{f"<p>{sub}</p>" if sub else ""}</header>{body}</section>')


def _txt(h) -> str:
    return re.sub(r"<[^>]+>", "", str(h or "")).strip()


_GAEJO = [(r"아닙니다$", "아님"), (r"입니다$", ""), (r"됩니다$", "됨"), (r"합니다$", "함"), (r"([있없않])습니다$", r"\1음"),
          (r"([았었였])습니다$", r"\1음"), (r"봅니다$", "봄"), (r"줍니다$", "줌"), (r"냅니다$", "냄"), (r"둡니다$", "둠")]


def gaejo(text) -> str:
    """경영진 요약용 개조식 — 첫 문장만 남기고 합쇼체 끝을 명사형으로(«…미확인입니다.» → «…미확인»).
    바꿀 수 없는 끝은 그대로 두고 마침표만 뺀다. 빌더가 exec_summary 를 주면 이 변환은 쓰지 않는다."""
    s = re.sub(r"\.\s*$", "", first_sentence(text or "").strip())
    tail = re.search(r"((?:\s*\[[^\]]*\]|\s*\((?:해석|가설|추정)\))*)\s*$", s)
    mark = tail.group(1) if tail else ""
    s = s[: len(s) - len(mark)].rstrip() if mark else s
    s = re.sub(r"\.\s*$", "", s)
    for pat, rp in _GAEJO:
        s2 = re.sub(pat, rp, s)
        if s2 != s:
            s = s2.rstrip()
            break
    return s + mark


def first_sentence(text) -> str:
    """답 문장의 첫 문장 — «먼저 할 일 …» 앞까지. 큰 제목을 정해진 말이 아니라 결과 문장으로 쓴다."""
    s = re.split(r"\s*먼저 할 일\b", html.unescape(_txt(text)))[0].strip()
    return re.split(r"(?<=[다요])\.\s+", s)[0].rstrip(".") + "." if s else ""


XV_ROWS = 200                                         # 엑셀 보기 — 시트마다 앞 200행(전체는 받은 파일에)


def xlsx_view_html(r, fname) -> str:
    """엑셀 데이터 보기 — 받을 파일과 같은 시트 목록(workbook_sheets)을 시트 탭 + 표로. 행이 많으면 앞 200행만 보이고 그 사실을 적는다."""
    sheets = workbook_sheets(r)
    tabs, panes = [], []
    for k, (name, rows, hdr) in enumerate(sheets):
        pid = f"xv{k}"
        tabs.append(f'<button type="button" data-pane="{pid}"{" class=on" if k == 0 else ""}>{esc(name)}</button>')
        cell = lambda v: "" if v is None else (fmt(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else esc(str(v)))
        head = "".join("<tr>" + "".join(f"<th>{cell(v)}</th>" for v in row) + "</tr>" for row in rows[:hdr])
        body = "".join("<tr>" + "".join(f'<td{" class=n" if isinstance(v, (int, float)) and not isinstance(v, bool) else ""}>{cell(v)}</td>' for v in row) + "</tr>"
                       for row in rows[hdr:hdr + XV_ROWS])
        more = len(rows) - hdr - XV_ROWS
        note = f'<p class="note">앞 {XV_ROWS}행만 보입니다 · 나머지 {more:,}행은 {"받은 파일" if fname else "스킬을 실행하면 나오는 엑셀 파일"}에 있습니다</p>' if more > 0 else f'<p class="note">{max(len(rows) - hdr, 0):,}행</p>'
        panes.append(f'<div class="xv-pane" id="{pid}"{"" if k == 0 else " hidden"}><div class="xv-tbl"><table><thead>{head}</thead><tbody>{body}</tbody></table></div>{note}</div>')
    return (f'<section class="d3-sheet first"><header class="d3-h xv-h"><div><span>엑셀 데이터 보기</span><strong>시트 {len(sheets)}개</strong>'
            f'<p>리포트의 숫자 · 표 · 그림 데이터 · 호출 기록을 같은 입력에서 옮겼습니다.</p></div>'
            + (f'<a class="dl" href="{esc(fname)}" download>엑셀 받기</a>' if fname else f'<span class="note">{NO_FILE_NOTE}</span>') + '</header>'
            f'<div class="xv-tabs" role="tablist">{"".join(tabs)}</div>{"".join(panes)}</section>')


def pptx_view_html(r, fname) -> str:
    """PPT 한 장 보기 — 받을 파일과 같은 도형을 SVG 로 그린 미리 보기. 글꼴은 보는 기기에 따라 조금 다를 수 있다."""
    return (f'<section class="d3-sheet first"><header class="d3-h xv-h"><div><span>PPT 한 장 보기</span><strong>16:9 한 장</strong>'
            f'<p>{"받은 파일" if fname else "스킬을 실행하면 나오는 PPT 파일"}의 도형(막대 · 선 · 상자)은 PowerPoint 에서 고칠 수 있습니다. 글꼴은 여는 기기에 따라 조금 다를 수 있습니다.</p></div>'
            + (f'<a class="dl" href="{esc(fname)}" download>PPT 받기</a>' if fname else f'<span class="note">{NO_FILE_NOTE}</span>') + '</header>'
            f'<div class="slide-frame">{slide_svg(r)}</div></section>')


def render_consulting_docs(r, facts, meta, secs, acts, title, theme) -> str:
    """컨설팅 한 장을 세 문서로 — 리스닝마인드 분석 리포트(00~07) · 전략 브리프(01~04) · 부록. 문장 · 숫자는 같은 블록에서 옮긴다(새 문장 없음)."""
    gl = (r.get("scope") or {}).get("gl")
    no_tasks = bool(meta.get("no_tasks"))
    take = {"message": [], "implication": [], "tasks": [], "risks": [], "next": []}
    exhibit, leftovers, scope_s, ex_title = [], [], None, ""
    other, structure, appx = [], [], []
    for s in secs:
        if s.get("_scope"):
            scope_s = s; continue
        k = s.get("kind")
        if k == "summary":
            ex_title = ex_title or s.get("title")
            for b in s.get("blocks") or []:
                if b.get("type") in take:
                    take[b["type"]].append(b)
                elif b.get("type") == "chart" and not take["message"] and len(exhibit) < 2:
                    exhibit.append(b)
                else:
                    leftovers.append(b)
        elif k == "structure":
            structure.append(s)
        elif k == "appendix":
            appx.append(s)
        else:
            other.append(s)                                # 트렌드 · 기회와 실행
    tasks = [] if no_tasks else [it for b in take["tasks"] for it in b.get("items") or []]
    qs = [q for b in take["next"] for q in b.get("questions") or []]
    risks = [x for b in take["risks"] for x in b.get("items") or []]
    ex = r.get("exec_summary") or {}
    unrev = [x for b in take["implication"] for x in b.get("unreviewed") or []]
    sup = [sub_facts(x, facts) for x in r.get("support") or []]
    kp = [(sub_facts("{{" + k["fact"] + "}}", facts), esc(k.get("label"))) for k in r.get("kpis") or []]
    ans = sub_facts(r.get("lede_html"), facts)
    bl = f'<p class="basis-line" role="note"><b>분석 전제</b> {basis_line(r)}</p>'
    ul = lambda xs: f'<ul>{"".join(f"<li>{x}</li>" for x in xs)}</ul>' if xs else '<p class="note">없음</p>'
    # ── 리스닝마인드 분석 리포트
    if tasks:
        t0 = tasks[0]
        own = (t0.get("owner") or "").strip()
        mo = re.match(r"\s*(\d+\s*순위)\s*·\s*(.*)", own)
        rule = (t0.get("kpi") or {}).get("rule") or ""
        m2 = re.match(r"\s*(?:늘리기|넓히기|확대)\s*:\s*(.*?)\s*·\s*(?:멈추기|중단)\s*:\s*(.*)", rule)
        lines = [f'<b>{esc(t0.get("id"))}</b> {sub_facts(esc(t0.get("title")), facts)}']
        if own:
            lines.append(f"{esc(mo.group(1))} · 담당 {esc(mo.group(2))}(제안)" if mo else f"담당 {esc(own)}(제안)")
        if m2:
            lines += [f"확대 조건: {sub_facts(esc(m2.group(1)), facts)}", f"중단 조건: {sub_facts(esc(m2.group(2)), facts)}"]
        elif rule:
            lines.append(f"확대 · 중단 조건: {sub_facts(esc(rule), facts)}")
        if ex.get("action"):
            lines = [sub_facts(esc(x), facts) for x in ex["action"]]
        first_h, first_b = "우선 실행 과제 (Priority Action)", ul(lines)
    else:
        first_h, first_b = "우선 검증 과제 (Priority Validation)", ul([sub_facts(esc(x), facts) for x in ex.get("action") or []] or [gaejo(sub_facts(esc(q.get("q")), facts)) + (f' <span class="note">연계 스킬 {esc(q["skill"])}</span>' if q.get("skill") else "")
                                                for q in qs[:2]])
    lead = esc(first_sentence(sub_facts(r.get("lede_html"), facts)))
    th = r.get("thesis") or {}
    th = {"text": th} if isinstance(th, str) else th
    th_text = sub_facts(esc(th.get("text")), facts) if th.get("text") else lead      # 핵심 판단 — 없으면 답의 첫 문장
    tag = esc(th.get("tag") or ("가설 기반 파일럿 · 사내 지표 검증" if "가설" in _txt(r.get("lede_html")) else ""))
    th_pts = [sub_facts(x, facts) for x in (th.get("points") or sup)[:3]]
    tag_html = f'<span class="d3-tag">{tag}</span>' if tag else ""
    ex = r.get("exec_summary") or {}
    ex_sit = [sub_facts(esc(x), facts) for x in ex.get("situation") or []] or [gaejo(x) for x in th_pts]
    ex_risk = [sub_facts(esc(x), facts) for x in ex.get("risks") or []] or [gaejo(sub_facts(x, facts)) for x in risks[:3]]
    r0 = _sheet("r0", "00 · 경영진 요약 (Executive Summary)", title,
                f'<div class="d3-ans">{th_text}{tag_html}</div><div class="d3-3col"><div><h4>현황 (Situation)</h4>{ul(ex_sit)}</div>'
                f'<div><h4>{first_h}</h4>{first_b}</div><div><h4>핵심 리스크 (Key Risks)</h4>{ul(ex_risk)}</div></div>{bl}',
                sub=esc(screen_words(meta.get("subtitle"), gl)), first=True)
    kpis = "".join(f'<div class="ti-kpi"><div class="ti-kpi__n">{v}</div><div class="ti-kpi__l">{l}</div></div>' for v, l in kp)
    cover = (f'<div class="tot-cover"><div class="tot-cover__eyebrow">{esc(screen_words(meta.get("subtitle"), gl))}</div>'
             f'<div class="tot-cover__summary"><div class="tot-cover__summary-t">핵심 결론{tag_html}</div><p class="answer">{th_text}</p>{f"<ul class=sup>{chr(10).join(f"<li>{x}</li>" for x in th_pts)}</ul>" if th_pts else ""}</div>'
             f'<div class="ti-honest lim" role="note"><span class="ti-honest__lb">분석 범위</span> {(lambda ps: "<ul class=prose-pts>" + "".join(f"<li>{sub_facts(esc(x), facts)}</li>" for x in ps) + "</ul>" if len(ps) > 1 else sub_facts(esc(r.get("boundary")), facts))(split_sentences(r.get("boundary")))}</div>'
             f'<div class="ti-honest basis-note" role="note"><span class="ti-honest__lb">분석 전제</span> {basis_line(r)}</div></div>')
    rep = [("r0", "00. 경영진 요약 (Executive Summary)", r0),
           ("r1", "01. 핵심 결론 및 주요 지표", _sheet("r1", "01 · 핵심 결론 및 주요 지표", "핵심 결론 및 주요 지표", cover + (f'<div class="ti-kpis">{kpis}</div>' if kpis else "")))]
    if exhibit:
        rep.append(("r2", "02. 핵심 지표 분석", _sheet("r2", "02 · 핵심 지표 분석", sub_facts(ex_title, facts) or "핵심 지표 분석", "".join(chart_html(b, facts) for b in exhibit))))
    mods = []
    for k, b in enumerate(take["message"], 1):
        pts = "".join(f"<li>{sub_facts(x, facts)}</li>" for x in b.get("points") or [])
        ch = chart_html(b["chart"], facts) if b.get("chart") else ""
        der = f'근거 강도 {esc(b["strength"])}{" · " + sub_facts(esc(b.get("note")), facts) if b.get("note") else ""}' if b.get("strength") else ""
        mods.append(tot_mod(f"{k:02d}", sub_facts(esc(b.get("head")), facts), der,
                            f'{ex_p(b)}<ul class="pts">{pts}</ul>{ch}<div class="ti-plain sowhat"><strong>전략적 함의</strong> {sub_facts(b.get("so_what"), facts)}</div>',
                            flat=True, mid=esc(b.get("id"))))
    if mods:
        rep.append(("r3", "03. 핵심 인사이트", _sheet("r3", "03 · 핵심 인사이트", f"핵심 인사이트 {len(mods)}가지", "".join(mods))))
    impl = "".join(f'<div class="ti-plain">{implication_html(b, facts).replace("<b>의미</b> ", "", 1)}</div>' for b in take["implication"])
    impl_head = esc(first_sentence(impl))
    if tasks:
        rep.append(("r4", "04. 전략적 시사점 및 실행 과제", _sheet("r4", "04 · 전략적 시사점 및 실행 과제", impl_head or "전략적 시사점 및 실행 과제",
                    f'<h3 class="d3-sub">전략적 시사점</h3>{impl}<h3 class="d3-sub">실행 과제</h3>{"".join(tasks_table(b, facts, acts) for b in take["tasks"])}')))
    elif impl:
        rep.append(("r4", "04. 전략적 시사점", _sheet("r4", "04 · 전략적 시사점", impl_head or "전략적 시사점", impl,
                    sub="이 스킬은 실행을 권하지 않게 설계되어 실행 과제를 두지 않습니다." if no_tasks else "")))
    if take["risks"] or take["next"]:
        rep.append(("r5", "05. 리스크 및 후속 검증", _sheet("r5", "05 · 리스크 및 후속 검증", "리스크 및 후속 검증",
                    f'<div class="two"><div>{"".join(block_html(b, facts) for b in take["risks"])}</div><div>{"".join(next_html(b, facts) for b in take["next"])}</div></div>')))
    body6 = (scope_html(r.get("scope") or {}) if scope_s else "") + "".join(block_html(b, facts, acts) for b in leftovers)
    for s in other:
        body6 += f'<h3 class="d3-sub">{sub_facts(s.get("title"), facts)}</h3>' + "".join(block_html(b, facts, acts) for b in s.get("blocks") or [])
    rep.append(("r6", "06. 분석 범위 및 데이터", _sheet("r6", "06 · 분석 범위 및 데이터", "분석 범위 및 데이터", body6)))
    body7 = basis_html(r) + "".join(f'<h3 class="d3-sub">{sub_facts(s.get("title"), facts)}</h3>' + "".join(block_html(b, facts, acts) for b in s.get("blocks") or []) for s in appx)
    rep.append(("r7", "07. 분석 방법론 및 검토 기록", _sheet("r7", "07 · 분석 방법론 및 검토 기록", "분석 방법론 및 검토 기록", body7)))
    # ── 전략 브리프(STRATEGY BRIEF · 핵심 인사이트 및 실행 전략) — 디자인 시안의 컨설팅 용어를 그대로 쓴다
    cards = []
    for k, b in enumerate(take["message"], 1):
        der = f'근거 강도 {esc(b["strength"])}{" · " + sub_facts(esc(b.get("note")), facts) if b.get("note") else ""}' if b.get("strength") else ""
        cards.append(f'<article class="d3-card"><div class="hd"><span class="d3-no">INSIGHT {k:02d}</span><div><h4>{sub_facts(esc(b.get("head")), facts)}</h4>'
                     f'{f"<div class=der>{der}</div>" if der else ""}</div></div>{ex_p(b)}<ul>{"".join(f"<li>{sub_facts(x, facts)}</li>" for x in b.get("points") or [])}</ul>'
                     f'<div class="ti-plain sowhat"><strong>전략적 함의</strong> {sub_facts(b.get("so_what"), facts)}</div></article>')
    th_pts = "".join(f"<li>{x}</li>" for x in th_pts)
    thesis = (f'<div class="d3-thesis"><div class="lb">전략적 핵심 판단 (Strategic Thesis){f"<span class=tg>{tag}</span>" if tag else ""}</div>'
              f'<div class="d3-ans">{th_text}</div>{f"<ul class=th-pts>{th_pts}</ul>" if th_pts else ""}</div>')
    brief = [("b1", "01. 핵심 전략 인사이트", _sheet("b1", "01 · 핵심 전략 인사이트", "핵심 인사이트 및 실행 전략", f'{thesis}{bl}<div style="height:14px"></div>{"".join(cards)}', first=True))]
    for it in tasks:
        kk = it.get("kpi") or {}
        ln = {l_.get("label"): l_.get("html") for l_ in it.get("lines") or []}
        owner = str(it.get("owner") or "")
        mo = re.match(r"\s*(\d+\s*순위)\s*·\s*(.*)", owner)
        pid = " · ".join(x for x in (esc(it.get("id")), esc(mo.group(1)) if mo else "", f"담당: {esc(mo.group(2) if mo else owner)}" if owner else "") if x)
        kws = it.get("keywords") or []
        scope_ = (ln.get("페이지") or ln.get("규모") or ln.get("수요") or "")
        scope_ = " · ".join(x for x in (("검색어 묶음: " + ", ".join(f"«{esc(k_)}»" for k_ in kws)) if kws else "", sub_facts(scope_, facts)) if x) or "미반영"
        why = it.get("why") or ln.get("근거") or ln.get("왜") or ln.get("순서 이유") or ""
        rule = str(kk.get("rule") or "")
        m2 = re.match(r"\s*(?:늘리기|넓히기|확대)\s*:\s*(.*?)\s*·\s*(?:멈추기|중단)\s*:\s*(.*)", rule)
        base = sub_facts(esc(kk.get("baseline")), facts) if kk.get("baseline") else '<span class="ph">사내 지표 기준값 입력</span>'
        rows = [("과제 ID · 우선순위", pid or "미반영"), ("적용 대상 (Scope)", scope_),
                ("조정 방식", sub_facts(esc(it.get("title")), facts) + (f'<div class="note">{sub_facts(ln["무엇을"], facts)}</div>' if ln.get("무엇을") else "")),
                ("근거 (Rationale)", sub_facts(why, facts) or "미반영"),
                ("측정 지표 (KPI)", (sub_facts(esc(kk.get("metric")), facts) if kk.get("metric") else "미반영") + f'<div class="note">기준값 {base}</div>')]
        if m2:
            rows += [("확대 조건 (Scale)", sub_facts(esc(m2.group(1)), facts)), ("중단 조건 (Stop)", sub_facts(esc(m2.group(2)), facts))]
        else:
            rows.append(("확대 · 중단 조건", sub_facts(esc(rule), facts) or "미반영"))
        rows += [(esc(k_), sub_facts(v, facts)) for k_, v in ln.items() if k_ not in ("페이지", "규모", "수요", "근거", "왜", "순서 이유", "무엇을", "판단 기준")]
        num = len(brief) + 1
        tbl = ('<table class="d3-kv d3-play"><thead><tr><th>항목</th><th>실행 기준 및 세부 설계</th></tr></thead><tbody>'
               + "".join(f"<tr><th>{a}</th><td>{v}</td></tr>" for a, v in rows) + "</tbody></table>")
        brief.append((f"b{num}", f"{num:02d}. 실행 과제 {_txt(it.get('id'))} 플레이북",
                       _sheet(f"b{num}", f"{num:02d} · 실행 과제 {esc(it.get('id'))} 플레이북", f'{sub_facts(esc(it.get("title")), facts)} ({esc(it.get("id"))}) 실행 설계', tbl)))
        if num >= 3:                                      # 플레이북은 두 장까지 — 나머지는 리포트 04 의 실행 과제 표에 있다
            break
    if qs:
        st = paa_html(qs, facts, steps=True)
        num = len(brief) + 1
        brief.append((f"b{num}", f"{num:02d}. 단계별 후속 검증 로드맵", _sheet(f"b{num}", f"{num:02d} · 단계별 후속 검증 로드맵", "단계별 후속 검증 로드맵", st)))
    pool = [b for s in structure + other for b, _ in _walk_blocks(s.get("blocks"), "") if b.get("type") == "table"]
    key = next((b for b in pool if b.get("brief")), pool[0] if pool else None)
    num = len(brief) + 1
    kt = table_html(key, facts) if key else '<p class="note">핵심 표 없음</p>'
    cav = [esc(x) for x in unrev] + [sub_facts(x, facts) for x in risks]
    note = (f'<div class="d3-note"><b>미검토 영역 및 전략 수립 시 유의사항</b>{ul(cav)}</div>' if cav else "") + basis_html(r)
    brief.append((f"b{num}", f"{num:02d}. 핵심 데이터 및 유의사항", _sheet(f"b{num}", f"{num:02d} · 핵심 데이터 및 유의사항",
                  esc(_txt(key.get("caption") or (key.get("meta") or {}).get("title"))) if key else "핵심 데이터 및 유의사항", kt + note)))
    # ── 부록
    ap = []                                               # 상세 원자료 — 표 · 그림 하나가 부록 한 항목(디자인 시안 «01. 성별·연령대별 상세 지수»)
    for t_, bl_ in (part for s in structure for part in appx_parts(s)):
        k = len(ap) + 1
        ap.append((f"a{k}", f"{k:02d}. {_txt(sub_facts(t_, facts))}",
                   _sheet(f"a{k}", f"부록 {k:02d}", sub_facts(t_, facts), "".join(block_html(b, facts, acts) for b in bl_), first=k == 1)))
    k = len(ap)                                           # 부록 순서는 디자인 시안(2026-12-13): 핵심 사실 목록 → 지표 정의 및 산술식 → 호출 로그 및 비용 보고서
    k += 1
    ap.append((f"a{k}", f"{k:02d}. 핵심 사실 목록 (Ledger)", _sheet(f"a{k}", f"부록 {k:02d}", "핵심 사실 목록 (Ledger)", facts_html(facts, r.get("metrics")),
                                                   sub="리포트에 쓴 모든 수치의 값 · 라벨 · 계산 근거입니다. 엑셀 «사실 목록» 시트에도 같은 값이 있습니다.", first=k == 1)))
    if r.get("metrics"):
        k += 1; ap.append((f"a{k}", f"{k:02d}. 지표 정의 및 산술식", _sheet(f"a{k}", f"부록 {k:02d}", "지표 정의 및 산술식", metrics_html(r.get("metrics")))))
    k += 1
    ap.append((f"a{k}", f"{k:02d}. 호출 로그 및 비용 보고서", _sheet(f"a{k}", f"부록 {k:02d}", "호출 로그 및 비용 보고서", provenance_html(r.get("provenance") or {}, gl),
                                                   sub=_calls_sub(r.get("provenance") or {}))))
    # ── 틀
    ref = (r.get("scope") or {}).get("latest_month") or ""
    docs = [("report", "리스닝마인드 분석 리포트", rep), ("brief", "전략 브리프", brief), ("appx", "부록 데이터", ap)]
    views = []                                            # 받기 전에 보는 탭 — 엑셀 시트 · PPT 한 장. 같은 입력에서 그린다
    if DOWNLOADS.get("xlsx") or VIEWS_ONLY:
        views.append(("xlsx-view", "엑셀 데이터 보기", xlsx_view_html(r, DOWNLOADS.get("xlsx"))))
    if DOWNLOADS.get("pptx") or VIEWS_ONLY:
        try:
            views.append(("pptx-view", "PPT 한 장 보기", pptx_view_html(r, DOWNLOADS.get("pptx"))))
        except Exception:                                 # noqa: BLE001 — 미리 보기가 안 돼도 렌더는 멈추지 않는다
            pass
    dl = "".join(f'<a class="tab vw" href="#{k_}" data-doc="{k_}">{lab}</a>' for k_, lab, _ in views)
    bar = (f'<header class="d3-bar"><div><span class="t">{title}<small>{f"기준월 {esc(ref)}" if ref else ""}{" · " + esc(gl_label(gl)) if gl else ""}</small></span>'
           + "".join(f'<a class="tab" href="#{k_}" data-doc="{k_}">{n_}</a>' for k_, n_, _ in docs)
           + f'<span class="sp"></span>{dl}<button class="pr" type="button">A4 인쇄 · PDF 저장</button></div></header>')
    body = ""
    kick = {"report": "LISTENINGMIND ANALYSIS REPORT", "brief": "STRATEGY BRIEF", "appx": "APPENDIX DATA"}
    for k_, n_, ss in docs:
        nav = "".join(f'<a href="#{sid}">{esc(lab)}</a>' for sid, lab, _ in ss)
        if ss:                                            # 문서 첫 장 위에 문서 이름(시안의 STRATEGY BRIEF 머리)
            sid0, lab0, h0 = ss[0]
            ss = [(sid0, lab0, h0.replace('<header class="d3-h">', f'<div class="d3-kick"><span>{kick[k_]}</span><b>{"핵심 인사이트 및 실행 전략 · " if k_ == "brief" else ""}{title}</b></div><header class="d3-h">', 1))] + ss[1:]
        body += (f'<div class="d3-doc" id="{k_}"><nav class="d3-nav" aria-label="{n_} 목차"><div class="k">{"부록" if k_ == "appx" else n_} 목차</div><div class="n">{"상세 원자료 · 산술식" if k_ == "appx" else title}</div>{nav}'
                 f'<div class="ft">기준월<b>{esc(ref) or "없음"}</b>{esc(gl_label(gl)) if gl else ""}</div></nav><main class="d3-sheets">{"".join(h for *_, h in ss)}</main></div>')
    return f"""<!doctype html><html lang="ko" class="tot"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>{CSS}</style><style>{theme}</style><style>{THEME_BRIDGE}</style><style>{DOCS_CSS}</style></head><body class="view-mode-docs">
{bar}{body}{"".join(f'<div class="d3-doc d3-view" id="{k_}"><main class="d3-sheets">{h_}</main></div>' for k_, _, h_ in views)}<p class="ti-foot">{esc(meta.get("skill"))} {esc(meta.get("version"))}</p>
<script>{DOCS_JS}</script><script>{JS}</script></body></html>"""


def render_consulting(r, facts, meta, secs, acts, title) -> str:
    """컨설팅 한 장 — 답 → 핵심 그림 → 메시지 → 의미 → 권고 → 위험 · 다음 → 근거 자료(접힘). 칸은 블록 유형으로 모은다."""
    theme = theme_css()
    if theme:
        return render_consulting_docs(r, facts, meta, secs, acts, title, theme)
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
        inner = (scope_html(r.get("scope") or {}) + basis_html(r)) if s.get("_scope") else "".join(block_html(b, facts, acts) for b in keep)
        if s.get("kind") == "appendix" and n == len(secs):
            inner += facts_html(facts, r.get("metrics")) + metrics_html(r.get("metrics")) + provenance_html(r.get("provenance") or {}, (r.get("scope") or {}).get("gl"))
        if inner.strip():
            head = "한 장의 근거: 핵심 발견 · 주의할 점" if s.get("kind") == "summary" else sub_facts(s.get("title"), facts)
            back.append(f'<details class="box fold" id="s{n}"><summary><h2>{head}</h2></summary>{inner}</details>')
    return f"""<!doctype html><html lang="ko" class="dash cons"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>{CSS}</style></head><body>
<div class="dwrap"><header style="display:flex;flex-direction:column;gap:8px">
<div class="tools"><span class="eyebrow">{esc(screen_words(meta.get("subtitle"), (r.get("scope") or {}).get("gl")))}</span><button class="theme" type="button">어둡게</button></div>
<h1>{title}</h1><p class="boundary" role="note">{sub_facts(esc(r.get("boundary")), facts)}</p><p class="basis-line" role="note">{basis_line(r)}</p></header>
<section class="box ans"><p class="answer">{sub_facts(r.get("lede_html"), facts)}</p>{f"<ul class=sup>{sup}</ul>" if sup else ""}{kpis_html(r, facts)}</section>
{ex}
<section class="msgs">{msgs}</section>
<section class="box">{impl}</section>
<section class="box"><h2>권고 · 먼저 할 일부터</h2>{recs}</section>
<section class="two"><div class="box">{risk}</div><div class="box">{nxt}</div></section>
<h2 class="bk">근거 자료</h2>
{"".join(back)}
<footer class="note">{esc(meta.get("skill"))} {esc(meta.get("version"))}</footer>
</div><script>{JS}</script></body></html>"""


def render(r: dict) -> str:
    facts = r.get("facts") or {}
    meta = r.get("meta") or {}
    secs = list(r.get("sections") or [])
    if meta.get("no_tasks"):                     # 실행을 권하지 않게 설계된 스킬 — 권고 표를 그리지 않는다
        secs = [{**s, "blocks": [b for b in s.get("blocks") or [] if b.get("type") != "tasks"]} if s.get("kind") == "summary" else s for s in secs]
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
<h1>{title}</h1><p class="boundary" role="note">{sub_facts(esc(r.get("boundary")), facts)}</p><p class="basis-line" role="note">{basis_line(r)}</p>
{kpis_html(r, facts)}<p class="lede">{sub_facts(r.get("lede_html"), facts)}</p></header>
{"".join(body)}
<footer class="note">{esc(meta.get("skill"))} {esc(meta.get("version"))}</footer>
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
    if kind == "radar":
        ser = d.get("series") or []
        return [["축"] + [x.get("name") or "값" for x in ser]] + \
               [[a] + [(x.get("values") or [None] * len(d.get("axes") or []))[i] for x in ser] for i, a in enumerate(d.get("axes") or [])]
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


def _walk_blocks(blocks, where, facts=None):
    for b in blocks or []:
        yield b, where
        if b.get("type") == "details":
            yield from _walk_blocks(b.get("blocks"), f"{where} › {plain(b.get('summary'), facts)}", facts)
        if b.get("type") == "message" and isinstance(b.get("chart"), dict):
            yield {**b["chart"], "type": "chart"}, f"{where} › {plain(b.get('head'), facts)}"


def workbook_sheets(r: dict) -> list:
    """report.json → 시트 목록. HTML 과 같은 사실 · 표 · 그림 · 호출에서 만든다."""
    facts, meta = r.get("facts") or {}, r.get("meta") or {}
    sc, pv = r.get("scope") or {}, r.get("provenance") or {}
    gl = sc.get("gl")
    by = {m.get("id"): m for m in r.get("metrics") or []}
    tables, charts = [], []
    for s in r.get("sections") or []:
        where = plain(s.get("title"), facts)
        for b, w in _walk_blocks(s.get("blocks"), where, facts):
            if b.get("type") == "table":
                tables.append((b, w))
            elif b.get("type") == "chart":
                charts.append((b, w))
    win = sc.get("windows") or {}
    guide = [["항목", "내용"], ["제목", plain(meta.get("title"))], ["부제", plain(screen_words(meta.get("subtitle"), gl))],
             ["스킬", f'{meta.get("skill") or ""} {meta.get("version") or ""}'.strip()], ["분석 범위", plain(r.get("boundary"), facts)],
             ["조회일", sc.get("collected_at")], ["데이터 마지막 달", sc.get("latest_month")], ["국가", gl_label(gl) if gl else None],
             [SCOPE_LABEL["selection"], plain(screen_words(sc.get("selection"), gl))], [SCOPE_LABEL["missing"], plain(sc.get("missing"))], [SCOPE_LABEL["excluded"], plain(sc.get("excluded"))]]
    guide += [[f"분석 기간 · {k}", v] for k, v in win.items()]
    guide += [[], ["분석 전제 (Assumptions)", "사내 기준 보강 시 결과가 달라질 수 있습니다"]] + [[f"{k} · {st}", tx] for k, st, tx in basis_rows(r)]
    guide += [[], ["파일 설명", "리포트(HTML)와 같은 입력에서 만든 근거 자료입니다. 값은 숫자 그대로 두고 단위는 머리글에 적었습니다."],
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
                       else call_val(cl, k, blank=None) for k, _ in ccols]
    sheets.append(("호출 로그", [[lab for _, lab in ccols]] + [crow(cl) for cl in pv.get("calls") or []], 1))
    cs = cost_summary(pv)
    unit = cs["unit"]
    cost = [["항목", "값", "설명"], ["이번 분석 소진", cs["total"], f"{unit} · 호출 {cs['calls']}건의 비용 합"], ["재사용 호출", cs["reused"], "건 (비용 0)"],
            ["견적", cs["estimate"] if cs["estimate"] is not None else "미반영", unit], ["월간 누적", cs["monthly_used"] if cs["monthly_used"] is not None else "미반영", f"{unit} · 이번 달 계정 전체 사용량(잔여량 아님)"], [],
            ["도구", "호출", f"비용({unit})"]]
    tools = {}
    for k, v in cs["by_tool"].items():
        x = tools.setdefault(tool_label(k), {"calls": 0, "cost": 0}); x["calls"] += v["calls"]; x["cost"] += v["cost"]
    cost += [[k, v["calls"], v["cost"]] for k, v in tools.items()]
    cost += [[], ["단계", "호출", f"비용({unit})"]] + [[k, v["calls"], v["cost"]] for k, v in cs["by_step"].items()]
    sheets.append(("비용", cost, 1))
    return sheets


COPY_LIMITS = {"thesis": 60, "head": 45, "point": 70, "so_what": 80, "question": 32, "appx": 20}      # consulting-voice.md — 핵심 판단 · 인사이트 길이


def copy_notes(r: dict) -> list:
    """문안 길이 점검 — 멈추지 않고 렌더 출력에 알린다(빌더가 기준대로 쓰게 되면 경고로 올린다)."""
    facts, out = r.get("facts") or {}, []
    th = r.get("thesis")
    tt = plain((th.get("text") if isinstance(th, dict) else th) or "", facts)
    if len(tt) > COPY_LIMITS["thesis"]:
        out.append(f"핵심 판단 {len(tt)}자")
    for s in r.get("sections") or []:
        if s.get("kind") == "structure":                  # 부록 항목 이름 = 표 · 그림 제목 — 짧은 명사형(시안 «성별·연령대별 상세 지수»)
            out += [f"부록 항목 이름 {len(x)}자" for x in (plain(t_, facts) for t_, _ in appx_parts(s)) if len(x) > COPY_LIMITS["appx"]]
        for b in s.get("blocks") or []:
            if b.get("type") == "next":
                for q in b.get("questions") or []:
                    qt = plain((q.get("q") or "").replace("**", ""), facts)
                    if len(qt) > COPY_LIMITS["question"]:
                        out.append(f"후속 질문 {len(qt)}자")
            if b.get("type") != "message":
                continue
            h = plain(b.get("head"), facts)
            if len(h) > COPY_LIMITS["head"]:
                out.append(f"인사이트 머리 {len(h)}자")
            pts = b.get("points") or []
            if len(pts) > 3:
                out.append(f"근거 {len(pts)}개")
            out += [f"근거 {len(x)}자" for x in (plain(p_, facts) for p_ in pts) if len(x) > COPY_LIMITS["point"]]
            sw = plain(b.get("so_what"), facts)
            if len(sw) > COPY_LIMITS["so_what"]:
                out.append(f"전략적 함의 {len(sw)}자")
    out += [f"부호 중복 «{m}»" for m in sign_clashes(r)]
    return out


# 방향 낱말과 마이너스 부호가 겹치는 문장(«감소 -927,786건» · «-24,620건 감소») — 감소폭은 부호 없는 값으로 쓴다(2026-12-13 사용자 승인)
_DOWN = r"(?:감소|하락|축소|줄어|줄었|줄고|내림|떨어)"
_NEG = r"[-−–]\s?[\d][\d,.]*\s?(?:%p|%|건|배|개)?"
SIGN_CLASH = re.compile(rf"{_DOWN}\w{{0,3}}\s?(?:폭\s?)?{_NEG}|{_NEG}\s?(?:의\s?)?{_DOWN}")


def sign_clashes(r: dict) -> list:
    """화면에 나가는 판단 · 요약 · 인사이트 문장에서 부호 중복을 찾는다(멈추지 않는다)."""
    facts, texts = r.get("facts") or {}, []
    th = r.get("thesis")
    if isinstance(th, dict):
        texts += [th.get("text") or ""] + list(th.get("points") or [])
    elif th:
        texts.append(th)
    for v in (r.get("exec_summary") or {}).values():
        texts += v if isinstance(v, list) else [v]
    for s in r.get("sections") or []:
        for b in s.get("blocks") or []:
            if b.get("type") == "message":
                texts += [b.get("head") or "", b.get("so_what") or ""] + list(b.get("points") or [])
    hits = []
    for t_ in texts:
        if isinstance(t_, str):
            hits += [m.group(0) for m in SIGN_CLASH.finditer(plain(t_, facts))]
    return list(dict.fromkeys(hits))


def write_next(r: dict, out: pathlib.Path) -> list:
    """다음 질문의 «이어 쓸 스킬 · 넘겨줄 것»을 <출력 폴더>/next/<스킬>.json 으로 — 다음 스킬이 그대로 읽는다(계약 §5 v1.5)."""
    meta, sc = r.get("meta") or {}, r.get("scope") or {}
    by = {}
    for s in r.get("sections") or []:
        for b in s.get("blocks") or []:
            if b.get("type") != "next":
                continue
            for q in b.get("questions") or []:
                sk = q.get("skill")
                if not sk or not re.fullmatch(r"[a-z0-9-]+", str(sk)):
                    continue
                by.setdefault(sk, []).append({"question": plain(q.get("q"), r.get("facts")), "branches": [
                    {"if": plain(x.get("if"), r.get("facts")), "then": plain(x.get("then"), r.get("facts"))} for x in q.get("branches") or []],
                    "pass": [x for x in q.get("pass") or [] if isinstance(x, dict)]})
    if not by:
        return []
    d = out.parent / "next"
    d.mkdir(exist_ok=True)
    names = []
    for sk, qs in by.items():
        f = d / f"{sk}.json"
        f.write_text(json.dumps({"schema": "lm-skill-next/v1", "to_skill": sk, "from_skill": meta.get("skill"),
                                 "from_report": out.name, "gl": sc.get("gl"), "latest_month": sc.get("latest_month"),
                                 "questions": qs}, ensure_ascii=False, indent=1), encoding="utf-8")
        names.append(f"next/{f.name}")
    return names


# ───────────────────────── PPT 한 장 (report.pptx)
# 같은 report.json 에서 16:9 한 장 — 답 · 핵심 그림 하나 · 발견 세 줄 · 먼저 할 일 · 기준월 · 출처 · 크레딧.
# 그림은 PowerPoint 도형(막대 · 선 · 점 · 칸 · 흐름 상자와 연결선)으로 그려 받는 쪽이 고칠 수 있다. 회색 바탕에 강조 한 곳만 바이올렛.
# 표준 라이브러리만 쓴다(zipfile) — 스킬을 쓰는 쪽에 패키지 설치를 요구하지 않는다.
EMU = 914400
SLIDE_TITLE_MAX = 46                                  # 22pt 한 줄(폭 12.25인치)에 드는 글자 수
PPT_INK, PPT_BODY, PPT_MUTE, PPT_LINE, PPT_WASH = "2B2830", "4A4653", "6E6A78", "C9C6D0", "F4F3F6"
PPT_FOCUS, PPT_FOCUS_WASH = "FF5B60", "FFF0F0"
PPT_GREYS = ("4A4653", "A19DAB", "2B2830", "C9C6D0", "6E6A78", "E3E1E7")
PPT_NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
          'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')


class _Slide:
    def __init__(self):
        self.parts, self.n, self.svg = [], 1, []         # svg = 같은 도형의 화면 미리 보기(1인치 = 96px)

    def nid(self):
        self.n += 1
        return self.n

    @staticmethod
    def e(v):
        return int(round(v * EMU))

    def _run(self, text, size, bold=False, color=PPT_INK):
        t = XLSX_BAD.sub("", str(text))
        return (f'<a:r><a:rPr lang="ko-KR" sz="{int(size * 100)}" b="{1 if bold else 0}" dirty="0"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
                f'<a:latin typeface="Arial"/><a:ea typeface="Malgun Gothic"/></a:rPr><a:t>{html.escape(t, quote=False)}</a:t></a:r>')

    @staticmethod
    def _html_paras(paras, align="l", anchor="t", pad=0):
        ja = {"l": "left", "r": "right", "ctr": "center"}[align]
        jc = {"t": "flex-start", "ctr": "center", "b": "flex-end"}[anchor]
        ps = []
        for p in paras:
            runs = p if isinstance(p, list) else [p]
            ps.append("<p>" + "".join(f'<span style="font-size:{r_[1] * 4 / 3:.1f}px;font-weight:{700 if (len(r_) > 2 and r_[2]) else 400};'
                                      f'color:#{r_[3] if len(r_) > 3 else PPT_INK}">{esc(XLSX_BAD.sub("", str(r_[0])))}</span>' for r_ in runs) + "</p>")
        return (f'<div xmlns="http://www.w3.org/1999/xhtml" class="sv" style="justify-content:{jc};text-align:{ja};padding:0 {pad:.0f}px">'
                + "".join(ps) + "</div>")

    def _fo(self, x, y, w, h, paras, align, anchor, pad=0):
        self.svg.append(f'<foreignObject x="{x * 96:.1f}" y="{y * 96:.1f}" width="{w * 96:.1f}" height="{h * 96:.1f}">'
                        f'{self._html_paras(paras, align, anchor, pad)}</foreignObject>')

    def _paras(self, paras, align="l"):
        out = []
        for p in paras:
            runs = p if isinstance(p, list) else [p]
            out.append(f'<a:p><a:pPr algn="{align}"/>' + "".join(self._run(*r_) for r_ in runs) + "</a:p>")
        return "".join(out) or "<a:p/>"

    def text(self, x, y, w, h, paras, align="l", anchor="t", name="글"):
        i = self.nid()
        self._fo(x, y, w, h, paras, align, anchor)
        self.parts.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{name} {i}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>'
            f'<a:xfrm><a:off x="{self.e(x)}" y="{self.e(y)}"/><a:ext cx="{self.e(w)}" cy="{self.e(h)}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            f'<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="{anchor}"><a:normAutofit/></a:bodyPr><a:lstStyle/>'
            f'{self._paras(paras, align)}</p:txBody></p:sp>')

    def box(self, x, y, w, h, fill=None, line=None, lw=0.75, geom="rect", paras=None, align="l", anchor="ctr", name="도형", inset=0.06):
        i = self.nid()
        fl = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
        ln = f'<a:ln w="{int(lw * 12700)}"><a:solidFill><a:srgbClr val="{line}"/></a:solidFill></a:ln>' if line else "<a:ln><a:noFill/></a:ln>"
        av = '<a:avLst><a:gd name="adj" fmla="val 12000"/></a:avLst>' if geom == "roundRect" else "<a:avLst/>"
        sf, ss = (f"#{fill}" if fill else "none"), (f' stroke="#{line}" stroke-width="{lw * 4 / 3:.2f}"' if line else "")
        if geom == "ellipse":
            self.svg.append(f'<ellipse cx="{(x + w / 2) * 96:.1f}" cy="{(y + h / 2) * 96:.1f}" rx="{w * 48:.1f}" ry="{h * 48:.1f}" fill="{sf}"{ss}/>')
        else:
            rx = min(w, h) * 96 * 0.12 if geom == "roundRect" else 0
            self.svg.append(f'<rect x="{x * 96:.1f}" y="{y * 96:.1f}" width="{max(w, .005) * 96:.1f}" height="{max(h, .005) * 96:.1f}" rx="{rx:.1f}" fill="{sf}"{ss}/>')
        if paras is not None:
            self._fo(x, y, w, h, paras, align, anchor, pad=inset * 96)
        tx = ""
        if paras is not None:
            ins = self.e(inset)
            tx = (f'<p:txBody><a:bodyPr wrap="square" lIns="{ins}" tIns="{ins // 2}" rIns="{ins}" bIns="{ins // 2}" anchor="{anchor}"><a:normAutofit/></a:bodyPr>'
                  f'<a:lstStyle/>{self._paras(paras, align)}</p:txBody>')
        self.parts.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{name} {i}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>'
            f'<a:xfrm><a:off x="{self.e(x)}" y="{self.e(y)}"/><a:ext cx="{max(self.e(w), 1)}" cy="{max(self.e(h), 1)}"/></a:xfrm>'
            f'<a:prstGeom prst="{geom}">{av}</a:prstGeom>{fl}{ln}</p:spPr>{tx}</p:sp>')

    def line(self, x1, y1, x2, y2, color=PPT_LINE, lw=0.75, dash=None, curved=False, name="선"):
        i = self.nid()
        fh, fv = ' flipH="1"' if x2 < x1 else "", ' flipV="1"' if y2 < y1 else ""
        ds = f'<a:prstDash val="{dash}"/>' if dash else ""
        geom = "curvedConnector3" if curved and abs(y2 - y1) > 0.01 else "straightConnector1"
        da = ' stroke-dasharray="5 4"' if dash else ""
        if geom == "curvedConnector3":
            mx = (x1 + x2) / 2 * 96
            self.svg.append(f'<path d="M{x1 * 96:.1f},{y1 * 96:.1f} C{mx:.1f},{y1 * 96:.1f} {mx:.1f},{y2 * 96:.1f} {x2 * 96:.1f},{y2 * 96:.1f}" fill="none" '
                            f'stroke="#{color}" stroke-width="{lw * 4 / 3:.2f}"{da}/>')
        else:
            self.svg.append(f'<line x1="{x1 * 96:.1f}" y1="{y1 * 96:.1f}" x2="{x2 * 96:.1f}" y2="{y2 * 96:.1f}" stroke="#{color}" stroke-width="{lw * 4 / 3:.2f}"{da}/>')
        self.parts.append(
            f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{i}" name="{name} {i}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr><p:spPr>'
            f'<a:xfrm{fh}{fv}><a:off x="{self.e(min(x1, x2))}" y="{self.e(min(y1, y2))}"/><a:ext cx="{max(self.e(abs(x2 - x1)), 1)}" cy="{max(self.e(abs(y2 - y1)), 1)}"/></a:xfrm>'
            f'<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom><a:ln w="{int(lw * 12700)}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>{ds}</a:ln></p:spPr></p:cxnSp>')

    def poly(self, pts, color, lw=1.25, dash=None, name="선 그림"):
        """꺾은선 — 점 목록(인치)을 한 도형의 경로로. 받는 쪽이 점을 고칠 수 있다."""
        if len(pts) < 2:
            return
        self.svg.append(f'<polyline points="{" ".join(f"{px * 96:.1f},{py * 96:.1f}" for px, py in pts)}" fill="none" stroke="#{color}" '
                        f'stroke-width="{lw * 4 / 3:.2f}" stroke-linejoin="round"{" stroke-dasharray=\"6 4\"" if dash else ""}/>')
        i = self.nid()
        x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
        w, h = max(self.e(max(p[0] for p in pts) - x0), 1), max(self.e(max(p[1] for p in pts) - y0), 1)
        path = "".join(("<a:moveTo>" if k == 0 else "<a:lnTo>") + f'<a:pt x="{self.e(px - x0)}" y="{self.e(py - y0)}"/>' + ("</a:moveTo>" if k == 0 else "</a:lnTo>")
                       for k, (px, py) in enumerate(pts))
        ds = f'<a:prstDash val="{dash}"/>' if dash else ""
        self.parts.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{name} {i}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>'
            f'<a:xfrm><a:off x="{self.e(x0)}" y="{self.e(y0)}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
            f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/><a:pathLst><a:path w="{w}" h="{h}">{path}</a:path></a:pathLst></a:custGeom>'
            f'<a:noFill/><a:ln w="{int(lw * 12700)}" cap="rnd"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>{ds}<a:round/></a:ln></p:spPr></p:sp>')


def _short(t, n):
    t = str(t or "")
    return t if len(t) <= n else t[:n - 1] + "…"


def _ppt_bar(sl, d, x, y, w, h):
    labels, vals, absv = list(d.get("labels") or [])[:10], list(d.get("values") or [])[:10], list(d.get("abs") or [])
    unit = d.get("value_unit", "")
    nums = [v for v in vals if v is not None]
    if not nums:
        return False
    LW, VW = 2.1, 1.75
    span_w = w - LW - VW - 0.1
    rowh = min(0.42, h / max(len(labels), 1))
    m = max(abs(v) for v in nums) or 1
    both = min(nums) < 0 < max(nums)
    span = span_w / (2 if both else 1)
    zero = x + LW + (span if both else (span_w if max(nums) <= 0 else 0))
    for i, (lab, v) in enumerate(zip(labels, vals)):
        yy = y + i * rowh
        own = is_own(lab)
        sl.text(x, yy, LW - 0.12, rowh, [(_short(lab, 22), 10, own, PPT_FOCUS if own else PPT_BODY)], align="r", anchor="ctr")
        if v is None:
            sl.text(x + LW + span_w + 0.1, yy, VW, rowh, [("결측", 9.5, False, PPT_MUTE)], anchor="ctr")
            continue
        bw = abs(v) / m * span
        sl.box(zero if v >= 0 else zero - bw, yy + rowh * 0.18, max(bw, 0.02), rowh * 0.64,
               fill=PPT_FOCUS if own else (PPT_BODY if v >= 0 else "A19DAB"), name="막대")
        a = f" · {'+' if (absv[i] or 0) > 0 else ''}{fmt(absv[i])}" if i < len(absv) and absv[i] is not None else ""
        sl.text(x + LW + span_w + 0.1, yy, VW, rowh, [(f'{"+" if v > 0 and unit in ("%", "%p") else ""}{fmt(v, unit)}{a}', 9.5, own, PPT_FOCUS if own else PPT_BODY)], anchor="ctr")
    sl.line(zero, y, zero, y + len(labels) * rowh, color=PPT_LINE)
    return True


def _ppt_line(sl, d, x, y, w, h):
    xs, series = d.get("x") or [], list(d.get("series") or [])[:6]
    vals = [v for s in series for v in s.get("values") or [] if v is not None]
    if len(xs) < 2 or not vals:
        return False
    R, Lw, B = 1.6, 0.6, 0.35
    lo, hi = min(0, min(vals)), nice_max(max(vals))
    sx = lambda i: x + Lw + i * (w - Lw - R) / (len(xs) - 1)
    sy = lambda v: y + (h - B) * (1 - (v - lo) / ((hi - lo) or 1))
    for f in (0, .5, 1):
        v = lo + (hi - lo) * f
        sl.line(x + Lw, sy(v), x + w - R, sy(v), color="E3E1E7", lw=0.5)
        sl.text(x, sy(v) - 0.1, Lw - 0.08, 0.2, [(fmt(round(v, 2)), 8.5, False, PPT_MUTE)], align="r", anchor="ctr")
    for i in sorted({0, len(xs) // 2, len(xs) - 1}):
        sl.text(sx(i) - 0.5, y + h - B + 0.06, 1.0, 0.22, [(xlab(xs[i]), 8.5, False, PPT_MUTE)], align="ctr")
    fi = xs.index(d["forecast_from"]) if d.get("forecast_from") in xs else None
    if fi is not None and fi > 0:
        fx = (sx(fi - 1) + sx(fi)) / 2
        sl.line(fx, y, fx, y + h - B, color=PPT_LINE, dash="dash")
        sl.text(fx + 0.05, y, 0.8, 0.2, [("예측 →", 8.5, False, PPT_MUTE)])
    ends = []
    for k, s in enumerate(series):
        own = is_own(s.get("name"))
        col, lw = (PPT_FOCUS, 2.5) if own else (PPT_GREYS[k % len(PPT_GREYS)], 1.25)
        pts = [(i, v) for i, v in enumerate(s.get("values") or []) if v is not None]
        solid = [(sx(i), sy(v)) for i, v in pts if fi is None or i < fi]
        dash = [(sx(i), sy(v)) for i, v in pts if fi is not None and i >= fi - 1]
        sl.poly(solid, col, lw)
        if len(dash) > 1:
            sl.poly(dash, col, lw, dash="dash")
        if pts:
            ends.append((sy(pts[-1][1]), f'{_short(s.get("name"), 12)} {fmt(pts[-1][1])}', own, col))
    placed, prev = [], None
    for yy, t, own, col in sorted(ends):                  # 끝 라벨끼리 겹치지 않게 아래로 밀고, 그림 밖으로 나가면 함께 올린다
        yy = yy if prev is None or yy - prev >= 0.2 else prev + 0.2
        prev = yy
        placed.append([yy, t, own])
    over = (placed[-1][0] - (y + h - B)) if placed else 0
    for p_ in placed:
        p_[0] -= max(over, 0)
        sl.text(x + w - R + 0.08, p_[0] - 0.1, R - 0.08, 0.2, [(p_[1], 8.5, p_[2], PPT_FOCUS if p_[2] else PPT_BODY)], anchor="ctr")
    return True


def _ppt_scatter(sl, d, x, y, w, h):
    pts = [p for p in d.get("points") or [] if p.get("x") is not None and p.get("y") is not None]
    if not pts:
        return False
    L, B, M = 0.45, 0.4, 0.35
    xr = d.get("x_ref")
    xs, ys = [p["x"] for p in pts] + ([xr] if xr is not None else []), [p["y"] for p in pts]
    x0, x1, y0, y1 = min(xs + [0]), max(xs) or 1, min(ys + [0]), max(ys) or 1
    px, py = (x1 - x0) * 0.08 or 1, (y1 - y0) * 0.08 or 1
    x0, x1, y0, y1 = x0 - px, x1 + px, y0 - py, y1 + py
    sx = lambda v: x + L + M + (v - x0) / (x1 - x0) * (w - L - 2 * M)
    sy = lambda v: y + M + (1 - (v - y0) / (y1 - y0)) * (h - B - 2 * M)
    sl.line(x + L, y + h - B, x + w, y + h - B, color=PPT_LINE)
    sl.line(x + L, y, x + L, y + h - B, color=PPT_LINE)
    if y0 < 0 < y1:
        sl.line(x + L, sy(0), x + w, sy(0), color=PPT_LINE, dash="dash")
    if xr is not None:
        sl.line(sx(xr), y, sx(xr), y + h - B, color=PPT_LINE, dash="dash")
        sl.text(sx(xr) - 0.6, y + h - B + 0.03, 1.2, 0.18, [(d.get("x_ref_label") or fmt(xr), 8, False, PPT_MUTE)], align="ctr")
    sl.text(x + L, y + h - 0.2, w - L, 0.2, [(d.get("x_label") or "", 8.5, False, PPT_MUTE)], align="ctr")
    sl.text(x, y, L + 1.6, 0.2, [(d.get("y_label") or "", 8.5, False, PPT_MUTE)])
    smax = max((p.get("size") or 0) for p in pts) or 1
    rad = lambda s: 0.05 + 0.22 * math.sqrt(max(s or 0, 0) / smax)
    ranked = sorted(pts, key=lambda p: -(p.get("size") or 0))
    named = {id(p) for p in ranked[:7]} | {id(p) for p in pts if is_own(p.get("label"))}
    for p in ranked:
        own, r_ = is_own(p.get("label")), rad(p.get("size"))
        cx, cy = sx(p["x"]), sy(p["y"])
        sl.box(cx - r_, cy - r_, 2 * r_, 2 * r_, fill=PPT_FOCUS_WASH if own else "E3E1E7", line=PPT_FOCUS if own else "A19DAB",
               lw=1.25 if own else 0.75, geom="ellipse", name="점")
        if id(p) in named:
            sl.text(cx - 0.8, cy - r_ - 0.22, 1.6, 0.2, [(_short(p.get("label"), 14), 8.5, own, PPT_FOCUS if own else PPT_BODY)], align="ctr")
    return True


def _ppt_heat(sl, d, x, y, w, h):
    rows, cols, vals = list(d.get("rows") or [])[:12], list(d.get("cols") or [])[:12], d.get("values") or []
    flat = [v for r_ in vals[:len(rows)] for v in (r_ or [])[:len(cols)] if v is not None]
    if not rows or not cols or not flat:
        return False
    lo, hi = min(flat), max(flat)
    LW, TH = 1.5, 0.3
    cw, ch = (w - LW) / len(cols), min(0.36, (h - TH) / len(rows))
    mix = lambda a: "".join(f"{int(round(int(c1[k:k + 2], 16) + (int(c2[k:k + 2], 16) - int(c1[k:k + 2], 16)) * a)):02X}"
                            for k in (0, 2, 4) for c1, c2 in [(PPT_WASH, PPT_BODY)])
    dg = col_digits(flat)
    for j, c in enumerate(cols):
        sl.text(x + LW + j * cw, y, cw, TH - 0.04, [(_short(xlab(c), 8), 8, False, PPT_MUTE)], align="ctr", anchor="b")
    for i, rw in enumerate(rows):
        own = is_own(rw)
        sl.text(x, y + TH + i * ch, LW - 0.08, ch, [(_short(rw, 16), 9, own, PPT_FOCUS if own else PPT_BODY)], align="r", anchor="ctr")
        for j in range(len(cols)):
            v = vals[i][j] if i < len(vals) and j < len(vals[i] or []) else None
            a = 0 if v is None else (v - lo) / ((hi - lo) or 1)
            sl.box(x + LW + j * cw + 0.01, y + TH + i * ch + 0.01, cw - 0.02, ch - 0.02, fill=PPT_FOCUS if (own and a > 0.75) else mix(a),
                   line=PPT_FOCUS if own else None, lw=0.75, name="칸",
                   paras=[("없음" if v is None else fmt(v, "", dg), 7.5, False, "FFFFFF" if a > 0.55 else PPT_INK)], align="ctr", inset=0.01)
    return True


def _ppt_flow(sl, d, x, y, w, h):
    nodes = {n["id"]: n for n in d.get("nodes") or []}
    stages = d.get("stages") or []
    if not nodes or len(stages) < 2:
        return False
    root = next((i for i, n in nodes.items() if not n.get("parent")), None)
    if root is None:
        return False
    kids = {}
    for i, n in nodes.items():
        if n.get("parent") in nodes:
            kids.setdefault(n["parent"], []).append(i)
    marked = {m.get("node"): m.get("text") for m in d.get("marks") or [] if m.get("node") in nodes}
    keep = set()
    for i in marked:                                      # 할 일 표시가 달린 칸과 뿌리까지의 길은 잘라 내지 않는다
        while i in nodes and i not in keep:
            keep.add(i); i = nodes[i].get("parent")
    for k in kids:                                        # 한 칸에서 갈라지는 가지는 경로 수 상위 넷 — 슬라이드 한 장에 읽히게
        ranked = sorted(kids[k], key=lambda i: -(nodes[i].get("count") or 0))
        top = [i for i in ranked if i in keep]
        top += [i for i in ranked if i not in keep][:max(0, 4 - len(top))]
        kids[k] = [i for i in ranked if i in top]
    rs = nodes[root]["stage"]
    side = lambda i: 1 if nodes[i]["stage"] > rs else -1
    ys = {}

    def place(i, row):
        ch_ = kids.get(i, [])
        if not ch_:
            ys[i] = row[0]; row[0] += 1; return
        for k in ch_:
            place(k, row)
        ys[i] = (ys[ch_[0]] + ys[ch_[-1]]) / 2
    count = {}
    for sd in (1, -1):
        row = [0]
        for k in [k for k in kids.get(root, []) if side(k) == sd]:
            place(k, row)
        count[sd] = row[0]
    total = max(count.values()) or 1
    for i in list(ys):
        ys[i] += (total - count[side(i)]) / 2
    ys[root] = (total - 1) / 2
    TH = 0.28
    gap = (w - 0.05) / len(stages)
    BW = min(1.55, gap - 0.22)
    RH = min(0.62, (h - TH) / total)
    BH = min(0.5, RH - 0.08)
    X = lambda i: x + nodes[i]["stage"] * gap
    Y = lambda i: y + TH + ys[i] * RH
    focus = {i for i in ys if i in marked} or {i for i in ys if is_own(nodes[i].get("label"))}
    onpath = set()
    for i in focus:                                       # 강조 칸에서 뿌리까지 이어진 길
        while i in nodes and i not in onpath:
            onpath.add(i)
            i = nodes[i].get("parent")
    for k, st in enumerate(stages):
        sl.text(x + k * gap, y, BW, TH - 0.04, [(_short(st, 16), 8.5, True, PPT_MUTE)], align="ctr", anchor="b")
    maxc = max((nodes[i].get("count") or 0) for i in ys) or 1
    for i in ys:
        if i == root:
            continue
        p = nodes[i]["parent"]
        a, b = (p, i) if side(i) > 0 else (i, p)
        hot = i in onpath and p in onpath
        sl.line(X(a) + BW, Y(a) + BH / 2, X(b), Y(b) + BH / 2, color=PPT_FOCUS if hot else "A19DAB",
                lw=0.75 + 3.5 * (nodes[i].get("count") or 0) / maxc, curved=True, name="이음")
    cl, vu = d.get("count_label", "경로"), d.get("value_unit", "건")
    for i in ys:
        n = nodes[i]
        v = n.get("value")
        sub = (f"{fmt(v)}{vu}" if v is not None else "검색량 없음") + f" · {cl} {fmt(n.get('count'))}"
        if i == root:
            fill, line, tc = PPT_INK, None, "FFFFFF"
        elif i in focus:
            fill, line, tc = PPT_FOCUS_WASH, PPT_FOCUS, PPT_INK
        else:
            fill, line, tc = "FFFFFF", PPT_LINE, PPT_INK
        sl.box(X(i), Y(i), BW, BH, fill=fill, line=line, lw=1.25 if i in focus else 0.75, geom="roundRect", name="칸",
               paras=[(_short(n.get("label"), 16), 8.5, True, tc), (sub, 7, False, "E3E1E7" if i == root else PPT_MUTE)], inset=0.06)
        if marked.get(i):
            sl.box(X(i) - 0.36, Y(i) + BH / 2 - 0.15, 0.3, 0.3, fill=PPT_FOCUS, geom="ellipse", name="할 일 표시",
                   paras=[(marked[i], 7, True, "FFFFFF")], align="ctr", inset=0)
    return True


def _ppt_radar(sl, d, x, y, w, h):
    """레이더 — 화면(svg_radar)과 같은 규칙: 첫 계열 최댓값이 바깥 고리 · 첫 계열이 0 인 축은 «검색 신호 없음»으로 적고 다각형에서 뺀다.
    고리 · 축 · 다각형 변은 연결선, 점은 원으로 그려 PowerPoint 에서 고칠 수 있다."""
    axes, ser = list(d.get("axes") or []), [s for s in d.get("series") or [] if s.get("values")][:2]
    if len(axes) < 3 or not ser:
        return False
    n, base, unit = len(axes), ser[0]["values"], d.get("value_unit") or ""
    mx = max([v or 0 for s in ser for v in s["values"]]) or 1
    LG = 0.3                                              # 아래 범례 줄
    R = min(w * 0.30, (h - LG) * 0.36)
    cx, cy = x + w / 2, y + (h - LG) / 2
    pt = lambda i, v: (cx + R * (v or 0) / mx * math.sin(2 * math.pi * i / n), cy - R * (v or 0) / mx * math.cos(2 * math.pi * i / n))
    for g in (0.25, 0.5, 0.75, 1):
        for i in range(n):
            (x1, y1), (x2, y2) = pt(i, mx * g), pt((i + 1) % n, mx * g)
            sl.line(x1, y1, x2, y2, color=PPT_LINE if g == 1 else "E3E1E7", lw=0.5, name="고리")
    for i in range(n):
        x2, y2 = pt(i, mx)
        sl.line(cx, cy, x2, y2, color=PPT_LINE if base[i] else "E3E1E7", lw=0.5, name="축")
    for k, s in enumerate(ser):
        col = PPT_FOCUS if k == 0 else PPT_BODY
        ps = [pt(i, v) for i, v in enumerate(s["values"]) if base[i]]
        for j in range(len(ps)):
            (x1, y1), (x2, y2) = ps[j], ps[(j + 1) % len(ps)]
            sl.line(x1, y1, x2, y2, color=col, lw=1.75 if k == 0 else 1.25, dash=None if k == 0 else "dash", name=f"{s.get('name') or '계열'} 변")
        for i, v in enumerate(s["values"]):
            if v:
                px, py = pt(i, v)
                sl.box(px - 0.04, py - 0.04, 0.08, 0.08, fill=col, geom="ellipse", name="점")
    for i, a in enumerate(axes):
        px, py = pt(i, mx * 1.2)
        al = "ctr" if abs(px - cx) < 0.1 else ("l" if px > cx else "r")
        bx = px - 0.8 if al == "ctr" else (px if al == "l" else px - 1.6)
        sub = f"{fmt(base[i])}{unit}" if base[i] else "검색 신호 없음"
        c = PPT_INK if base[i] else PPT_MUTE
        sl.text(bx, py - 0.2, 1.6, 0.4, [(_short(a, 14), 9, bool(base[i]), c), (sub, 8, False, PPT_MUTE)], align=al, anchor="ctr", name="축 이름")
    for k, s in enumerate(ser):
        lx = x + w / 2 - 1.9 + k * 2.0
        sl.line(lx, y + h - LG / 2, lx + 0.35, y + h - LG / 2, color=PPT_FOCUS if k == 0 else PPT_BODY, lw=1.75 if k == 0 else 1.25,
                dash=None if k == 0 else "dash", name="범례")
        sl.text(lx + 0.42, y + h - LG, 1.5, LG, [(_short(s.get("name"), 16), 8.5, False, PPT_BODY)], anchor="ctr", name="범례 글")
    return True


PPT_DRAW = {"bar": _ppt_bar, "line": _ppt_line, "scatter": _ppt_scatter, "heatmap": _ppt_heat, "flow": _ppt_flow, "radar": _ppt_radar}


def slide_parts(r: dict) -> dict:
    """한 장에 올릴 것 — 리포트 화면과 같은 입력에서 고른다."""
    facts, meta = r.get("facts") or {}, r.get("meta") or {}
    summ = [b for s in r.get("sections") or [] if s.get("kind") == "summary" for b in s.get("blocks") or []]
    chart = None
    for b in summ:                                        # 핵심 그림 = 요약에서 메시지 앞에 둔 첫 그림
        if b.get("type") == "message":
            break
        if b.get("type") == "chart" and b.get("chart") in PPT_DRAW:
            chart = b; break
    if chart is None:
        chart = next((b["chart"] for b in summ if b.get("type") == "message" and isinstance(b.get("chart"), dict) and b["chart"].get("chart") in PPT_DRAW), None)
    if chart is None:
        chart = next((b for s in r.get("sections") or [] for b, _ in _walk_blocks(s.get("blocks"), "") if b.get("type") == "chart" and b.get("chart") in PPT_DRAW), None)
    msgs = [(plain(b.get("head"), facts), ex_line(b)) for b in summ if b.get("type") == "message"][:3]
    tasks = [it for b in summ if b.get("type") == "tasks" for it in b.get("items") or []]
    qs = [q for b in summ if b.get("type") == "next" for q in b.get("questions") or []]
    if tasks and not meta.get("no_tasks"):
        first = ("우선 실행 과제", f'{tasks[0].get("id") or ""} {plain(tasks[0].get("title"), facts)}'.strip())
    elif qs:
        first = ("우선 검증 과제", plain(qs[0].get("q"), facts) + (f' · 이어 쓸 스킬 {qs[0]["skill"]}' if qs[0].get("skill") else ""))
    else:
        first = None
    cs = cost_summary(r.get("provenance") or {})
    return {"eyebrow": plain(screen_words(meta.get("subtitle"), (r.get("scope") or {}).get("gl"))), "title": plain(meta.get("title")),
            "slide_title": plain(meta.get("slide_title"), facts),
            "thesis": plain(((r.get("thesis") or {}).get("text") if isinstance(r.get("thesis"), dict) else r.get("thesis")) or "", facts),
            "answer": plain(r.get("lede_html"), facts), "chart": chart, "msgs": msgs, "first": first,
            "basis": html.unescape(basis_line(r)), "cost": f'이번 분석 소진 {cs["total"]:,} {cs["unit"]}', "skill": f'{meta.get("skill") or ""} {meta.get("version") or ""}'.strip()}


def slide_xml(r: dict) -> str:
    return draw_slide(r).xml


def slide_svg(r: dict) -> str:
    """PPT 한 장과 같은 도형의 화면 미리 보기(SVG) — 보기 탭에 넣는다."""
    return (f'<svg viewBox="0 0 1280 720" class="slide-sv" role="img" aria-label="PPT 한 장 미리 보기">'
            f'<rect width="1280" height="720" fill="#fff"/>{"".join(draw_slide(r).svg)}</svg>')


def draw_slide(r: dict):
    sp = slide_parts(r)
    sl = _Slide()
    sl.text(0.5, 0.32, 12.3, 0.28, [(f'{sp["title"]} · {sp["eyebrow"]}', 10, False, PPT_MUTE)])
    # 슬라이드 제목은 한 줄 — meta.slide_title, 없으면 답의 첫 문장(한 줄에 들 때), 그것도 길면 리포트 제목
    ans = re.split(r"\s*먼저 할 일\b", sp["answer"])[0].strip()
    first = re.split(r"(?<=[다요])\.\s+", ans)[0].rstrip(".") + "."
    head = sp["slide_title"] or (sp["thesis"] if 0 < len(sp["thesis"]) <= SLIDE_TITLE_MAX else "") or (first if len(first) <= SLIDE_TITLE_MAX else sp["title"])
    sl.box(0.38, 0.7, 0.05, 0.5, fill=PPT_FOCUS, name="제목 선")
    sl.text(0.55, 0.68, 12.25, 0.54, [(_short(head, SLIDE_TITLE_MAX + 4), 22, True, PPT_INK)], anchor="ctr", name="제목")
    if ans and ans.rstrip(".") != head.rstrip("."):
        sl.text(0.55, 1.32, 12.25, 0.68, [(_short(ans, 200), 12.5, False, PPT_BODY)], name="답")
    sl.line(0.5, 2.12, 12.83, 2.12, color="E3E1E7")
    ch = sp["chart"]
    if ch:
        m = ch.get("meta") or {}
        sl.text(0.5, 2.25, 8.0, 0.3, [(m.get("title") or "", 12, True, PPT_INK)], name="그림 제목")
        tk = plain(m.get("takeaway"), r.get("facts"))
        if tk:
            sl.text(0.5, 2.55, 8.0, 0.28, [(_short(tk, 90), 9.5, False, PPT_MUTE)])
        if not PPT_DRAW[ch["chart"]](sl, ch.get("data") or {}, 0.5, 2.95, 8.0, 3.6):
            sl.text(0.5, 3.2, 8.0, 0.4, [("그림 자료 없음", 11, False, PPT_MUTE)])
    rx = 8.95
    sl.text(rx, 2.25, 3.9, 0.3, [("주요 발견", 12, True, PPT_INK)])
    yy = 2.62
    for k, (t, ex) in enumerate(sp["msgs"], 1):
        hh = 0.42 if len(t) <= 34 else 0.62 if len(t) <= 60 else 0.82
        sl.text(rx, yy, 3.9, hh, [[(f"{k}  ", 10.5, True, PPT_FOCUS if k == 1 else PPT_MUTE), (t, 10.5, False, PPT_INK)]])
        yy += hh
        if ex:                                            # 대표 검색어 — 발견이 무엇을 가리키는지 검색어로 보인다
            sl.text(rx + 0.25, yy - 0.04, 3.65, 0.26, [(_short(ex, 46), 8.5, False, PPT_MUTE)], name="대표 검색어")
            yy += 0.24
        yy += 0.1
    if sp["first"]:
        yy = max(yy + 0.1, 4.6)
        sl.line(rx, yy, rx + 3.9, yy, color="E3E1E7")
        sl.text(rx, yy + 0.1, 3.9, 0.28, [(sp["first"][0], 11, True, PPT_INK)])
        sl.text(rx, yy + 0.42, 3.9, 1.1, [(_short(sp["first"][1], 120), 10, False, PPT_BODY)])
    sl.line(0.5, 6.78, 12.83, 6.78, color="E3E1E7")
    sl.text(0.5, 6.85, 12.3, 0.5, [(_short(sp["basis"], 170), 8, False, PPT_MUTE),
                                   (f'출처 리스닝마인드 검색 데이터 · {sp["cost"]} · {sp["skill"]}', 8, False, PPT_MUTE)], name="각주")
    tree = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
            '<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
    sl.xml = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sld {PPT_NS}><p:cSld><p:spTree>{tree}{"".join(sl.parts)}</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')
    return sl


PPT_THEME = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="LM">'
             '<a:themeElements><a:clrScheme name="LM"><a:dk1><a:srgbClr val="2B2830"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
             '<a:dk2><a:srgbClr val="4A4653"/></a:dk2><a:lt2><a:srgbClr val="F4F3F6"/></a:lt2><a:accent1><a:srgbClr val="FF5B60"/></a:accent1>'
             '<a:accent2><a:srgbClr val="4A4653"/></a:accent2><a:accent3><a:srgbClr val="A19DAB"/></a:accent3><a:accent4><a:srgbClr val="2B2830"/></a:accent4>'
             '<a:accent5><a:srgbClr val="C9C6D0"/></a:accent5><a:accent6><a:srgbClr val="6E6A78"/></a:accent6><a:hlink><a:srgbClr val="FF5B60"/></a:hlink>'
             '<a:folHlink><a:srgbClr val="4A4653"/></a:folHlink></a:clrScheme><a:fontScheme name="LM"><a:majorFont><a:latin typeface="Arial"/><a:ea typeface="Malgun Gothic"/>'
             '<a:cs typeface=""/></a:majorFont><a:minorFont><a:latin typeface="Arial"/><a:ea typeface="Malgun Gothic"/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
             '<a:fmtScheme name="LM"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
             '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst><a:lnStyleLst><a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
             '<a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
             '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
             '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
             '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme></a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>')


def pptx_bytes(r: dict) -> bytes:
    """report.json → .pptx 한 장(바이트). 실패하면 예외 — 부르는 쪽이 렌더를 멈추지 않고 버튼만 뺀다."""
    import io
    import zipfile
    ct = "application/vnd.openxmlformats-officedocument.presentationml"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pr = "http://schemas.openxmlformats.org/package/2006/relationships"
    grp = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
           '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
    x = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    files = {
        "[Content_Types].xml": x + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/ppt/presentation.xml" ContentType="{ct}.presentation.main+xml"/>'
        f'<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="{ct}.slideMaster+xml"/>'
        f'<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="{ct}.slideLayout+xml"/>'
        f'<Override PartName="/ppt/slides/slide1.xml" ContentType="{ct}.slide+xml"/>'
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
        f'<Override PartName="/ppt/presProps.xml" ContentType="{ct}.presProps+xml"/><Override PartName="/ppt/viewProps.xml" ContentType="{ct}.viewProps+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>',
        "_rels/.rels": x + f'<Relationships xmlns="{pr}"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="ppt/presentation.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        f'<Relationship Id="rId3" Type="{rel}/extended-properties" Target="docProps/app.xml"/></Relationships>',
        "docProps/core.xml": x + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>' + html.escape(plain((r.get("meta") or {}).get("title")) or "리포트", quote=False)
        + '</dc:title></cp:coreProperties>',
        "docProps/app.xml": x + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>LM skill kit</Application><Slides>1</Slides></Properties>',
        "ppt/presentation.xml": x + f'<p:presentation {PPT_NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": x + f'<Relationships xmlns="{pr}"><Relationship Id="rId1" Type="{rel}/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
        f'<Relationship Id="rId2" Type="{rel}/slide" Target="slides/slide1.xml"/><Relationship Id="rId3" Type="{rel}/theme" Target="theme/theme1.xml"/>'
        f'<Relationship Id="rId4" Type="{rel}/presProps" Target="presProps.xml"/><Relationship Id="rId5" Type="{rel}/viewProps" Target="viewProps.xml"/></Relationships>',
        "ppt/presProps.xml": x + f'<p:presentationPr {PPT_NS}/>',
        "ppt/viewProps.xml": x + f'<p:viewPr {PPT_NS}/>',
        "ppt/theme/theme1.xml": PPT_THEME,
        "ppt/slideMasters/slideMaster1.xml": x + f'<p:sldMaster {PPT_NS}><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        f'<p:spTree>{grp}</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
        'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        '<p:txStyles><p:titleStyle/><p:bodyStyle/><p:otherStyle/></p:txStyles></p:sldMaster>',
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": x + f'<Relationships xmlns="{pr}"><Relationship Id="rId1" Type="{rel}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        f'<Relationship Id="rId2" Type="{rel}/theme" Target="../theme/theme1.xml"/></Relationships>',
        "ppt/slideLayouts/slideLayout1.xml": x + f'<p:sldLayout {PPT_NS} type="blank" preserve="1"><p:cSld name="빈 화면"><p:spTree>{grp}</p:spTree></p:cSld>'
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>',
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": x + f'<Relationships xmlns="{pr}"><Relationship Id="rId1" Type="{rel}/slideMaster" Target="../slideMasters/slideMaster1.xml"/></Relationships>',
        "ppt/slides/slide1.xml": slide_xml(r),
        "ppt/slides/_rels/slide1.xml.rels": x + f'<Relationships xmlns="{pr}"><Relationship Id="rId1" Type="{rel}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/></Relationships>',
    }
    import xml.dom.minidom
    for name, body in files.items():                      # 잘 짜인 XML 인지 — 깨진 파일을 내보내지 않는다
        xml.dom.minidom.parseString(body.encode("utf-8"))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name, body)
    return buf.getvalue()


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
    ap.add_argument("--no-pptx", action="store_true", help="PPT 한 장(<이름>.pptx)을 쓰지 않는다")
    ap.add_argument("--views-only", action="store_true", help="엑셀 · PPT 파일은 쓰지 않고 보기 탭만 그린다(공개 예시용 · --no-xlsx --no-pptx 와 함께)")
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
    focus = (r.get("meta") or {}).get("focus") or []
    if isinstance(focus, list) and focus:                 # 자사가 없는 스킬 — 빌더가 고른 «주목할 변화» 이름을 강조한다
        CHART_OPT["highlight"] = list(CHART_OPT.get("highlight") or []) + [str(x) for x in focus]
    c = validate(r)
    page = None
    out = pathlib.Path(a.out) if a.out else pathlib.Path(a.report).with_suffix(".html")
    deck = None
    global VIEWS_ONLY
    VIEWS_ONLY = bool(a.views_only)
    if not c.errors and not a.check:
        DOWNLOADS["xlsx"] = None if a.no_xlsx else out.with_suffix(".xlsx").name
        if not a.no_pptx:                                 # 한 장을 만들지 못해도 렌더는 멈추지 않는다 — 버튼만 빼고 알린다
            try:
                deck = pptx_bytes(r)
                DOWNLOADS["pptx"] = out.with_suffix(".pptx").name
            except Exception as ex:                       # noqa: BLE001
                c.warnings.append(f"PPT 한 장을 만들지 못해 버튼을 뺐다: {type(ex).__name__} {ex}")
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
    pp = None
    if deck:
        pp = out.with_suffix(".pptx")
        pp.write_bytes(deck)
    nx = write_next(r, out)
    cs = cost_summary(r.get("provenance") or {})
    print(f"렌더: {out} · 섹션 {len(r.get('sections') or []) + 1} · 사실 {len(r.get('facts') or {})}"
          f" · 호출 {cs['calls']}건 · 소진 {cs['total']:,} → {out.with_suffix('.calls.csv').name} · {out.with_suffix('.cost.json').name}"
          + (f" · {xl.name}" if xl else "") + (f" · {pp.name}" if pp else "") + (f" · 넘김 {', '.join(nx)}" if nx else "")
          + ("" if r.get("basis") else " · 분석 전제 미반영(basis)") + ("" if r.get("thesis") else " · 핵심 판단은 답의 첫 문장(thesis 없음)") + (lambda n: f" · 문안 길이 초과 {len(n)}건({', '.join(n[:4])}{' …' if len(n) > 4 else ''} · consulting-voice.md)" if n else "")(copy_notes(r))
          + (f" · 경고 {len(c.warnings)}" if c.warnings else "") + (f" · 회사 양식 {sf.name}" if css else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
