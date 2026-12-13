#!/usr/bin/env python3
"""해석 파일(analysis.json)의 공통 검사와 독립 검토 기록.

shared-asset: lm-skills/shared — 정본은 shared/scripts/analysis_gate.py 이고 스킬 폴더의 것은 사본이다
(`python3 shared/verify_shared.py --fix` 로 맞춘다. 사본을 직접 고치지 않는다).

컨설팅 한 장을 내는 스킬은 같은 네 단계를 쓴다.

    brief        스크립트가 사실 · 후보(상위와 다르게 움직이는 하위)를 계산해 내놓는다
    (해석)       에이전트가 analysis.json 에 답 · 메시지 · 의미 · 할 일을 쓴다 — 숫자는 {{사실 ID}} 로만
    review-task  문장을 쓰지 않은 검토자에게 줄 과제 → `review` 로 판정을 기록한다(해석 파일 지문과 함께)
    assemble     이 모듈의 검사 + 스킬 고유 검사를 통과해야 report.json 을 낸다

이 모듈은 스킬마다 같아야 하는 부분만 맡는다 — 해석 파일의 모양 · 글 규칙 · 검토 기록.
사실 · 후보 · 그림은 스킬의 build 스크립트가 만든다. 값을 만들지 않고 API 를 부르지 않는다.

해석 파일의 모양(스킬이 키를 더할 수 있다):

    lede                결론 한 문장(160자 이내)
    headings.summary    한 장의 제목 — 답 문장과 다른 결론 한 줄
    support[2~3]        답을 받치는 사실 문장 — 숫자 칩에 이미 있는 사실을 되풀이하지 않는다
    messages[2~4]       about(후보 번호 K… 또는 "total") · head · points[2~4] · so_what((해석)|(가설)로 끝)
    implication         html(«…을 권합니다») · unreviewed[보지 않은 것]
    actions[1~3]        id · title · target · why · metric · expand · stop

글 규칙: 본문 문장(lede · support · head · points · so_what · implication)은 합쇼체로 끝낸다.
표 칸에 들어가는 할 일 항목(title · why · metric · expand · stop)은 명사형으로 짧게 쓴다.
"""
import datetime, hashlib, json, pathlib, re, sys

ANALYSIS_KEYS = ("lede", "headings", "support", "messages", "implication", "actions")
TEXT_BUDGET = 1300                                             # 한 장에 쓰는 해석 글자 수 상한 [가정]
SMALL_BASE = 10                                                # 분모가 이보다 작으면 비율로 쓰지 않는다 [가정]
RHETORIC = ("가를 ", "가른", "쥔 ", "쥐지", "정면 대결", "추격", "몰려", "입구", "주인이 없", "격전", "승부", "판도")
JARGON = ("게이트", "기저", "volume_trend", "시드", "limit", "r=", "허브", "갈래", "뼈대", "run ", "L1", "L2", "L3")
SCHEDULE = re.compile(r"(?<!\d)20\d\d-\d\d(?!\d)|\d+\s*(?:월|분기)\s*(?:안에|까지|말|초)|(?:이번|다음)\s*(?:주|달|분기)\s*(?:안에|까지)|\d+\s*(?:일|주)\s*(?:안에|이내)")
POLITE = re.compile(r"(?:니다|니까)\s*(?:(?:\[[^\]]+\]|\([^)]*\))\s*)*[.?]?\s*$")
PLAIN_END = re.compile(r"(?:다|요)\s*[.]?\s*$")
SO_WHAT_END = re.compile(r"\((?:해석|가설)\)\s*\.?$")
ACTION_KEYS = ("title", "target", "why", "metric", "expand", "stop")

COMMON_CRITERIA = [
    ("답", "맨 위 답이 결정에 답하는 결론 한 문장인가(데이터 설명 · 개수 나열이 아닌가)"),
    ("주인공", "메시지가 {upper} 합계가 아니라 {upper_wa} 다르게 {moves} {lower_reul} 다루는가"),
    ("사실", "문장의 주장(가장 큰 · 늘고 있다 · 다르다)이 사실 값과 맞는가: 비율 1위와 절대량 1위, 방향어와 부호, «대부분» 같은 말의 세기"),
    ("그래서", "so_what 이 사실을 되풀이하지 않고 결정에 닿는 뜻을 말하는가 · (해석)/(가설) 구분이 맞는가"),
    ("할 일", "할 일이 실행할 수 있는 한 줄인가 · 확인이나 다시 재기가 아닌가 · 날짜와 실행 시기가 없는가 · 가설에 기댄 일을 확정처럼 쓰지 않았는가"),
    ("과장", "작은 표본 · 잠정 · 가정에 기댄 것을 단정하지 않았는가 · 검색 행동을 인과 · 판매 · 점유로 쓰지 않았는가"),
    ("글", "짧고 업무 말인가 · 같은 말을 되풀이하지 않는가 · 줄표와 꾸미는 말이 없는가 · 본문은 합쇼체이고 표 칸은 명사형인가"),
]


def sha_of(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()[:16]


def plain(t):
    return re.sub(r"<[^>]+>", "", str(t or "")).strip()


def ref_(fid):
    return "{{" + fid + "}}"


def refs_in(obj):
    return set(re.findall(r"\{\{\s*(\w+)\s*\}\}", obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)))


def _strip_refs(t):
    return re.sub(r"\{\{\s*\w+\s*\}\}", "", t)


def bare_numbers(t):
    """사실 목록을 거치지 않고 문장에 직접 쓴 숫자(두 자리 이상 · 퍼센트 · 건수)."""
    t = _strip_refs(plain(t))
    return re.findall(r"\d[\d,.]*\s*(?:%p|%|건|배)|\d{2,}[\d,.]*", t)


def jo(word, with_final, without_final):
    """조사 — 앞말 끝 글자에 받침이 있으면 앞의 것, 없으면 뒤의 것."""
    ch = next((c for c in reversed(str(word)) if "가" <= c <= "힣"), None)
    return str(word) + (with_final if ch and (ord(ch) - 0xAC00) % 28 else without_final)


# 회사 규칙 자리 — 스킬 폴더의 assets/context.json `guardrails`(또는 LM_SKILL_CONTEXT 가 가리키는 파일).
# 있으면 검토 과제의 기준에 «회사 규칙 N»으로 실리고, 판정 기록이 규칙 지문과 묶인다(규칙을 바꾸면 다시 검토받는다).
CONTEXT_FILE = pathlib.Path(__file__).resolve().parent.parent / "assets" / "context.json"


def context_path():
    import os
    p = os.environ.get("LM_SKILL_CONTEXT", "").strip()
    return pathlib.Path(p).expanduser() if p else CONTEXT_FILE


def company_guardrails(path=None):
    """회사 규칙 목록. 맥락 파일이 없으면 빈 목록, 있는데 읽을 수 없으면 멈춘다(규칙 없이 검토하지 않는다)."""
    f = pathlib.Path(path) if path else context_path()
    if not f.is_file():
        if path or f != CONTEXT_FILE:
            sys.exit(f"✗ 맥락 파일이 없다: {f}")
        return []
    try:
        ctx = json.loads(f.read_text(encoding="utf-8"))
    except ValueError as e:
        sys.exit(f"✗ 맥락 파일 JSON 오류({f}): {e}")
    g = ctx.get("guardrails") or []
    if isinstance(g, str):
        g = [g]
    if not isinstance(g, list):
        sys.exit(f"✗ 맥락 파일 guardrails 는 문장 목록이어야 한다({f})")
    return [str(x).strip() for x in g if str(x).strip() and not str(x).strip().startswith("⬜")]


def rules_sha(rules):
    """회사 규칙 지문 — 규칙이 없으면 None."""
    return hashlib.sha256("\n".join(rules).encode("utf-8")).hexdigest()[:16] if rules else None


def criteria(upper, lower, extra=(), moves="움직이는"):
    """검토 기준 — 공통 일곱 가지에 스킬 고유 기준을 더한다. moves: 시계열이 없는 스킬은 «쓰이는» 같은 말로 바꾼다."""
    kw = dict(upper=upper, lower=lower, moves=moves, upper_wa=jo(upper, "과", "와"), lower_reul=jo(lower, "을", "를"))
    return [(k, v.format(**kw)) for k, v in COMMON_CRITERIA] + list(extra)


def check_common(an, *, facts, cands, targets, upper="품목", lower="세그먼트", total_ids=(), kpi_ids=(),
                 total_quality_ok=True, budget=TEXT_BUDGET, rhetoric=(), jargon=()):
    """해석 파일의 모양과 글 규칙을 검사한다.

    facts    {사실 ID: {value, unit, label, …, small_base?: 분모}} — 분모가 작은 비율은 문장에 쓰지 못한다
    cands    [{id, strength("중간"|"낮음"), why_weak, …}] — 스크립트가 계산한 «다르게 움직이는 하위» 후보
    targets  할 일의 target 으로 쓸 수 있는 이름들(하위 이름 + 상위 이름)
    total_ids / kpi_ids  상위 합계 사실 · 숫자 칩 사실 — support 가 되풀이하면 안 된다
    돌려주는 것: (오류 목록, {메시지 번호: 근거 강도})
    """
    errs = []
    need = lambda ok, msg: errs.append(msg) if not ok else None
    for k in ANALYSIS_KEYS:
        need(an.get(k), f"`{k}` 가 비었다")
    if errs:
        return errs, {}
    cmap = {k["id"]: k for k in cands}
    lede = plain(an["lede"])
    need(len(lede) <= 160 and len(re.findall(r"[.?!](?:\s|$)", lede)) <= 1, "lede 는 결론 한 문장(160자 이내)")
    hs = plain((an.get("headings") or {}).get("summary"))
    need(hs and hs not in lede and lede not in hs, "headings.summary 는 답 문장과 다른 결론 한 줄 — 같은 말을 되풀이하지 않는다")
    sup = an.get("support") or []
    need(2 <= len(sup) <= 3, "support 는 2~3줄")
    rep = [f for f in kpi_ids if any(ref_(f) in str(x) for x in sup)]
    need(not rep, f"support 가 숫자 칩 사실({' · '.join(rep)})을 되풀이한다 — {lower} 사실로 쓴다")
    msgs = an.get("messages") or []
    need(2 <= len(msgs) <= 4, f"messages 는 2~4개 — 받은 {len(msgs)}개")
    on_cand, strength = 0, {}
    for i, m in enumerate(msgs, 1):
        about = m.get("about") or []
        about = ["total" if x == "category" else x for x in about]
        bad = [x for x in about if x != "total" and x not in cmap]
        need(about and not bad, f"messages[{i}].about 은 후보 번호(K…) 또는 \"total\" — 잘못된 값 {bad or about}")
        ks = [cmap[x] for x in about if x in cmap]
        on_cand += bool(ks)
        strength[i] = ("낮음" if any(k.get("strength") == "낮음" for k in ks) else "중간") if ks else ("중간" if total_quality_ok else "낮음")
        need(plain(m.get("head")), f"messages[{i}].head 가 비었다")
        need(2 <= len(m.get("points") or []) <= 4, f"messages[{i}].points 는 사실 2~4줄")
        sw = plain(m.get("so_what"))
        need(SO_WHAT_END.search(sw), f"messages[{i}].so_what 은 (해석) 또는 (가설)로 끝낸다")
        if any(k.get("strength") == "낮음" for k in ks):
            need("(가설)" in sw, f"messages[{i}]: 근거 강도가 낮은 후보에 기댄다 — so_what 을 (가설)로 쓴다")
    want = min(2, len(cmap))
    need(on_cand >= want, f"{jo(upper, '을', '를')} 물었으니 주인공은 {jo(lower, '이다', '다')} — 후보(K)를 가리키는 메시지가 {want}개 이상이어야 한다(지금 {on_cand}개)")
    if cmap:                                                   # 후보가 없으면(하위가 상위와 같이 움직인다) 합계 기준 메시지로 쓴다
        need(sum(1 for m in msgs if [("total" if x == "category" else x) for x in (m.get("about") or [])] == ["total"]) <= 1,
             f"{upper} 합계만 다루는 메시지는 하나까지")
    im = an.get("implication") or {}
    need(re.search(r"권합니다", plain(im.get("html"))), "implication.html 은 먼저 검토할 방향 — «…을 권합니다»")
    need(im.get("unreviewed"), "implication.unreviewed 에 이 분석이 보지 않은 것을 적는다")
    acts = an.get("actions") or []
    need(1 <= len(acts) <= 3, "actions 는 1~3개(먼저 할 일부터)")
    ids = [x.get("id") for x in acts]
    need(len(set(ids)) == len(ids) and all(ids), "actions 의 id 가 비었거나 겹친다")
    for x in acts:
        for k in ACTION_KEYS:
            need(plain(x.get(k)), f"{x.get('id')}.{k} 가 비었다")
        need(x.get("target") in targets, f"{x.get('id')}.target «{x.get('target')}» 은 {lower} 이름 또는 «{upper}»")
        need(not re.search(r"확인|점검|모니터링|다시 (?:재|측정)|살펴", plain(x.get("title"))),
             f"{x.get('id')}.title: 확인 · 점검은 할 일이 아니다 — 무엇을 바꾸는지 쓴다")
    # ── 글 규칙
    heads = [("lede", lede), ("headings.summary", hs)] + [(f"messages[{i}].head", plain(m.get("head"))) for i, m in enumerate(msgs, 1)]
    body = heads + [(f"support[{i}]", plain(x)) for i, x in enumerate(sup, 1)] \
        + [(f"messages[{i}].points[{j}]", plain(p)) for i, m in enumerate(msgs, 1) for j, p in enumerate(m.get("points") or [], 1)] \
        + [(f"messages[{i}].so_what", plain(m.get("so_what"))) for i, m in enumerate(msgs, 1)] + [("implication", plain(im.get("html")))]
    cells = [(f"{x.get('id')}.{k}", plain(x.get(k))) for x in acts for k in ACTION_KEYS if k != "target"]
    extra_body = [(f"risks[{i}]", plain(x)) for i, x in enumerate(an.get("risks") or [], 1)] \
        + [(f"next_questions[{i}].q", plain((q or {}).get("q"))) for i, q in enumerate(an.get("next_questions") or [], 1)]
    for i, q in enumerate(an.get("next_questions") or [], 1):
        need((q or {}).get("branches"), f"next_questions[{i}]: 결과마다 이어질 행동(branches)이 있어야 한다")
    for w, t in body + extra_body:
        need(not t or POLITE.search(t), f"{w}: 본문 문장은 합쇼체(~습니다)로 끝낸다 — «{t[-14:]}»")
    for w, t in cells:
        need(not (POLITE.search(t) or PLAIN_END.search(t)), f"{w}: 표 칸은 명사형으로 짧게 쓴다 — «{t[-14:]}»")
    advice = heads + [(w, t) for w, t in body if ".so_what" in w or w == "implication"] + cells
    for w, t in advice:
        need(not SCHEDULE.search(t), f"{w}: 날짜 · 실행 시기를 쓰지 않는다 — 순서로만 말한다")
    for w, t in heads + [(w, t) for w, t in cells if w.endswith(".title")]:
        need("—" not in t and " - " not in t, f"{w}: 제목 · 답에 줄표를 쓰지 않는다")
        need(not bare_numbers(t), f"{w}: 사실 목록을 거치지 않은 숫자 {bare_numbers(t)[:3]}")
    blob = json.dumps(an, ensure_ascii=False)
    rh = [w.strip() for w in tuple(RHETORIC) + tuple(rhetoric) if w in blob]
    need(not rh, f"꾸미는 말 {rh} — 사실로 쓴다")
    jg = [w.strip() for w in tuple(JARGON) + tuple(jargon) if w in blob]
    need(not jg, f"내부 말 {jg} — 업무 말로 바꾼다")
    dup = sorted(set(re.findall(r"\{\{\s*\w+\s*\}\}\s*(?:건|개월|개|월|%p|%|배)", blob)))
    need(not dup, f"사실 ID 뒤에 단위를 또 썼다: {dup[:4]}")
    unknown = sorted(refs_in(blob) - set(facts))
    need(not unknown, f"사실 목록에 없는 ID: {unknown[:6]}")
    small = sorted(f for f in refs_in(blob) if f in facts and isinstance(facts[f].get("small_base"), (int, float))
                   and facts[f]["small_base"] < SMALL_BASE and str(facts[f].get("unit", "")).startswith("%"))
    need(not small, f"분모가 {SMALL_BASE} 미만인 비율 {small} — 비율 대신 «N건 중 M건» 사실로 쓴다")
    n = sum(len(re.sub(r"\s+", "", re.sub(r"\{\{\s*\w+\s*\}\}", "00000", t))) for _, t in body + [(w, t) for w, t in cells if w.endswith((".title", ".why"))])
    need(n <= budget, f"해석 글자 수 {n}자 — {budget}자까지. 그림과 표가 말하는 것은 문장에서 뺀다")
    if msgs and strength and all(v == "낮음" for v in strength.values()):
        need("가설" in lede, "메시지의 근거 강도가 모두 낮다 — 답을 단정하지 말고 가설로 쓴다(답 문장에 «가설»)")
    return errs, strength


# ───────────────────────── 검토 과제 · 기록
def fact_rows(facts):
    rows = ["| ID | 값 | 라벨 | 뜻 |", "|---|---|---|---|"]
    for k, v in facts.items():
        sign = "+" if v.get("signed") and isinstance(v.get("value"), (int, float)) and v["value"] > 0 else ""
        small = f" · 분모 {v['small_base']}" if isinstance(v.get("small_base"), (int, float)) else ""
        rows.append(f"| {k} | {sign}{v.get('value')}{v.get('unit', '')} | {v.get('label', '')} | {v.get('calc', '')}{small} |")
    return rows


def write_review_task(out_dir, analysis_path, *, title, crit, facts, sections=()):
    """쓰지 않은 검토자에게 줄 과제 파일(review_task.md)을 쓴다. sections = [(제목, [줄…])]"""
    an = json.loads(pathlib.Path(analysis_path).read_text(encoding="utf-8"))
    rules = company_guardrails()
    crit = list(crit) + [(f"회사 규칙 {i}", g) for i, g in enumerate(rules, 1)]
    L = [f"# 검토 과제: {title}", "",
         "당신은 이 문장을 쓰지 않은 검토자다. 쓴 쪽의 설명을 받지 않는다. 아래 사실과 해석만 보고 판정한다. 문장을 대신 고쳐 쓰지 않는다.",
         "판정: 모든 기준을 통과하면 **PASS**, 하나라도 걸리면 **REVISE** 와 걸린 기준 · 문장 · 이유를 적는다.", "",
         f"해석 파일 지문: `{sha_of(analysis_path)}`", "", "## 기준"]
    L += [f"{i}. **{k}**: {v}" for i, (k, v) in enumerate(crit, 1)]
    if rules:
        L += ["", f"회사 규칙 {len(rules)}개는 맥락 파일 `guardrails` 에서 왔다(규칙 지문 `{rules_sha(rules)}`). 걸리면 다른 기준과 같이 REVISE 다."]
    L += ["", "## 사실 목록"] + fact_rows(facts)
    for head, lines in sections:
        L += ["", f"## {head}"] + list(lines)
    L += ["", "## 해석(판정 대상)", "```json", json.dumps(an, ensure_ascii=False, indent=1), "```", "",
          "## 돌려줄 형식", "아래 JSON 하나로 돌려준다. verdict 는 PASS 또는 REVISE 이고, PASS 면 findings 는 빈 목록이다.", "```json",
          json.dumps({"verdict": "REVISE", "reviewer": "검토자 이름",
                      "findings": [{"where": "messages[1].so_what", "problem": "걸린 기준 이름과 이유", "evidence": "걸린 문장 또는 사실 ID"}]},
                     ensure_ascii=False, indent=1), "```"]
    f = pathlib.Path(out_dir) / "review_task.md"
    f.write_text("\n".join(L) + "\n", encoding="utf-8")
    return f


def revise_count(log) -> int:
    """이번 회차의 REVISE 수 — 마지막 PASS 또는 사람의 승인(CYCLE) 뒤에 쌓인 것만 센다(2026-12-13 사용자 결정).
    지난 회차에 통과한 뒤 다시 고친 문안이 옛 REVISE 때문에 첫 판정에서 멈추지 않게 한다."""
    n = 0
    for r in log:
        v = r.get("verdict")
        n = 0 if v in ("PASS", "CYCLE") else n + (v == "REVISE")
    return n


def start_cycle(out_dir, by, notes=""):
    """사람이 세 번째 REVISE 뒤 고칠 방향을 승인했을 때 새 검토 회차를 연다. 판정이 아니다(통과로 치지 않는다)."""
    f = pathlib.Path(out_dir) / "review.json"
    log = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    log.append({"verdict": "CYCLE", "by": by, "date": datetime.date.today().isoformat(), "notes": notes or "사람 승인 · 새 검토 회차"})
    f.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"새 검토 회차 → {f} · {by}")
    return 0


def record_review(out_dir, analysis_path, verdict, by, notes="", date=None):
    """판정을 review.json 에 더한다. 세 번째 REVISE 면 3 을 돌려준다(멈추고 사람에게 넘긴다)."""
    f = pathlib.Path(out_dir) / "review.json"
    log = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    rec = {"sha": sha_of(analysis_path), "verdict": verdict, "by": by, "date": date or datetime.date.today().isoformat(), "notes": notes or ""}
    rs = rules_sha(company_guardrails())
    if rs:
        rec["rules"] = rs
    log.append(rec)
    f.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    n = revise_count(log)
    print(f"검토 기록 → {f} · {verdict} · 해석 지문 {log[-1]['sha']} · 이번 회차 REVISE {n}번")
    if verdict == "REVISE" and n >= 3:
        print("세 번째 REVISE 다 — 더 고치지 말고 멈춘 뒤 사람에게 넘긴다.", file=sys.stderr)
        return 3
    return 0


def review_state(out_dir, analysis_path):
    """지금 해석 파일(지문 일치)에 대한 마지막 판정. 없으면 None."""
    f = pathlib.Path(out_dir) / "review.json"
    if not f.is_file():
        return None
    sha, rs = sha_of(analysis_path), rules_sha(company_guardrails())
    # 회사 규칙이 있으면 같은 규칙으로 받은 판정만 센다(규칙을 바꾸거나 새로 넣으면 다시 검토받는다)
    recs = [r for r in json.loads(f.read_text(encoding="utf-8")) if r.get("verdict") in ("PASS", "REVISE") and r.get("sha") == sha and (not rs or r.get("rules") == rs)]
    return recs[-1] if recs else None


def review_table(rv):
    """부록에 넣는 검토 기록 표 블록."""
    rows = ([{"k": "판정", "v": rv["verdict"]}, {"k": "검토자", "v": rv["by"]}, {"k": "판정일", "v": rv["date"]}, {"k": "해석 파일 지문", "v": rv["sha"]}]
            + ([{"k": "회사 규칙 지문", "v": rv["rules"]}] if rv.get("rules") else [])
            + ([{"k": "메모", "v": rv["notes"]}] if rv.get("notes") else [])) if rv else [{"k": "판정", "v": "미기록 · 독립 검토 전 초안"}]
    return {"type": "table", "caption": "독립 검토 기록 · 문장을 쓰지 않은 검토자의 판정",
            "columns": [{"key": "k", "label": "항목"}, {"key": "v", "label": "내용"}], "rows": rows}


def draft_note(rv):
    """경계 문장 끝에 붙이는 초안 표시(통과했으면 빈 문자열)."""
    if rv and rv["verdict"] == "PASS":
        return ""
    return " 쓰지 않은 검토자의 판정 전 초안입니다." if not rv else " 검토에서 고쳐 쓰기 판정을 받았고 아직 반영 전입니다."


def add_review_args(sub, common):
    """review-task · review 서브커맨드의 공통 인자. common(parser, analysis=True) 는 스킬이 준다."""
    common(sub.add_parser("review-task", help="쓰지 않은 검토자에게 줄 과제"), True)
    p = sub.add_parser("review", help="검토 판정 기록")
    p.add_argument("result", help="계산 결과 파일(같은 폴더에 review.json 을 쓴다)")
    p.add_argument("--analysis", required=True)
    p.add_argument("--verdict", required=True, choices=["PASS", "REVISE"])
    p.add_argument("--by", required=True)
    p.add_argument("--notes")
    p.add_argument("--date")
    c = sub.add_parser("review-cycle", help="세 번째 REVISE 뒤 사람이 고칠 방향을 승인했을 때 새 검토 회차를 연다")
    c.add_argument("result", help="계산 결과 파일(같은 폴더의 review.json 에 적는다)")
    c.add_argument("--by", required=True, help="승인한 사람")
    c.add_argument("--notes", help="승인한 고칠 방향")
    return p


def cmd_review_cycle(a):
    return start_cycle(pathlib.Path(a.result).resolve().parent, a.by, a.notes)


def cmd_review(a):
    return record_review(pathlib.Path(a.result).resolve().parent, a.analysis, a.verdict, a.by, a.notes, a.date)
