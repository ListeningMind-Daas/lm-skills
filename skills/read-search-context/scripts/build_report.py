#!/usr/bin/env python3
"""리포트 조립 (이 스킬 고유 스크립트) — 저장 계산 결과 + 에이전트가 쓴 해석 → report.json. API 호출 없음.

숫자는 여기서 만든 사실 목록(facts)에서만 나온다. 에이전트는 `brief` 가 낸 입력을 읽고 해석(analysis.json)만 쓰고,
`assemble` 이 그 해석을 검사한 뒤 공통 렌더러 입력으로 조립한다. 호출 기록은 수집 원장(calls.jsonl)에서 만든다.

    python3 scripts/build_report.py brief    --run <실행 폴더>
    python3 scripts/build_report.py assemble --run <실행 폴더> --analysis <실행 폴더>/analysis.json -o <실행 폴더>/report.json
    python3 scripts/render_report.py <실행 폴더>/report.json -o <실행 폴더>/report.html
"""
import argparse, csv, json, pathlib, re, sys
from urllib.parse import urlparse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from render_report import prose_numbers, KIT_SKILLS         # 실행 과제 제목도 문단과 같은 숫자 규칙
from render_report import plain as shown                    # 화면에 찍히는 글자(사실 자리는 값으로) — 문안 길이는 이것으로 잰다

ROLES = ("콘텐츠", "퍼포먼스", "브랜드", "상품기획", "SEO", "마케팅")
OVERCLAIM = ("전환율", "이탈률", "한 사람이", "구매로 이어", "시장 점유율", "시장 규모는")
ANALYSIS_KEYS = ["lede", "support", "messages", "implication", "summary", "branches", "paths", "actions", "thesis", "exec_summary"]
# 문안 길이(consulting-voice.md §3) — 화면에 찍히는 글자 수로 잰다
LIMIT = {"question": 32, "thesis": 60, "point": 70, "head": 45, "so_what": 80, "exec": 80, "slide_title": 46, "tag": 30}
# 핵심 판단 · 인사이트 머리에 넣지 않는 단서 · 방법 설명(단서는 tag · note 로)
HEDGE = ("가설이지만", "기준이지만", "기준의", "조회 표본", "받은 경로", "표본 기준", "요청한 수", "(가설)", "(해석)", "[추정]", "일 수 있", "다만", "추정")
# 화면 어휘(consulting-voice.md §1 · §2) — 해석 문장에 쓰면 조립이 멈춘다
VOICE_BAD = {"석 달": "3개월", "열두 달": "12개월", "여섯 달": "6개월", "받은 경로": "조회 표본", "시험": "파일럿",
             "늘리기": "확대 조건", "넓히기": "확대 조건", "멈추기": "중단 조건", "그래서": "따라서", "다음 질문": "후속 검증 과제",
             "확인 방법": "검증 방법", "기록 없음": "미반영", "견줄 상대": "벤치마크 경쟁사", "다시 세": "재집계", "참고만": "참고 지표로 활용",
             "—": "줄표 대신 « · »", "우리": "자사 · 사내", "차감": "누적", "즉시": "시기 표현 대신 «… 경우 현행으로 원복»",
             "요청 수": "조회 한도", "닿는": "도달 · 맞는", "닿은": "도달", "몫": "비율", "이음": "연결"}
POLITE_END = re.compile(r"(?:니다|어요|아요|해요|세요|이에요|예요)\s*\.?\s*$")       # 개조식 칸(경영진 요약)에 합쇼체 끝이 오면 멈춘다
FETCH_WORDS = ("받아", "받으면", "받은 뒤", "호출", "요청 수", "다시 받", "더 받", "조회해")  # 후속 검증 질문에는 데이터 받는 방식을 쓰지 않는다(how 로)
REQUIRED_HEADINGS = ("summary", "purpose")              # 결론을 말하는 문장 — 이름표(«요약») 대신
MAP_SLOT = '<span data-slot="context-map">경로 맵은 이 리포트와 같은 폴더의 context_map.html 파일로 함께 나옵니다.</span>'


def kw_key(t):
    return re.sub(r"\s+", "", str(t or "")).lower()


def kw_index(nodes):
    """검색어 표기(대표 · 묶인 표기) → 묶음 키. 할 일의 검색어가 조회 표본에 있는지 대조한다."""
    idx = {}
    for n in nodes:
        for t in [n.get("example"), n.get("canonical")] + str(n.get("variants") or "").split(" | "):
            if str(t or "").strip():
                idx.setdefault(kw_key(t), n["canonical"])
    return idx


def skill_version():
    """판 번호의 정본은 SKILL.md frontmatter 다."""
    f = pathlib.Path(__file__).resolve().parent.parent / "SKILL.md"
    m = re.search(r'^\s*version:\s*"?([\w.]+)"?', f.read_text(encoding="utf-8"), re.M) if f.is_file() else None
    return m.group(1) if m else "0"


def read_csv(f):
    return list(csv.DictReader(open(f, encoding="utf-8-sig"))) if pathlib.Path(f).is_file() else []


def load(run):
    run = pathlib.Path(run)
    j = lambda p, d=None: json.loads((run / p).read_text(encoding="utf-8")) if (run / p).is_file() else d
    calls = [json.loads(x) for x in (run / "calls.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()] \
        if (run / "calls.jsonl").is_file() else []
    return {"run": run, "req": j("request.json", {}), "sum": j("out/context_summary.json", {}), "tree": j("out/context_tree.json", {}),
            "ev": j("out/evidence.json", []), "calls": calls, "edges": read_csv(run / "out/context_edges.csv"),
            "nodes": read_csv(run / "out/context_nodes.csv"), "reps": read_csv(run / "out/representative_paths.csv"),
            "targets": read_csv(run / "out/serp_targets.csv"), "trend_targets": read_csv(run / "out/trend_targets.csv"),
            "trend_rows": read_csv(run / "out/trend.csv"), "refmonth": j("out/refmonth.json", None), "monthly": j("raw/monthly.json", None)}


CHILD_FACTS = 2           # 다음 검색마다 그 바로 뒤 연결 몇 개를 사실로 싣나
GATE_DEFAULT = 3000       # [가정] trend_yoy.py --gate 기본값과 같게 둔다 — 전년 동기 3개월 합이 이보다 작으면 순위 문장의 주어로 쓰지 않는다


def shift(month, n):
    y, m = int(month[:4]), int(month[5:7])
    k = y * 12 + (m - 1) - n
    return f"{k // 12}-{k % 12 + 1:02d}"


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def trend_of(d, gate):
    """월별 검색량 단계 결과 → 대상별 전년 비교 행. 월별 검색량을 받지 않았으면 None."""
    rm, rows = d.get("refmonth"), {r["keyword"]: r for r in d.get("trend_rows") or []}
    if not rm or not d.get("trend_targets"):
        return None
    ref = rm["data_ref_month"]
    out = []
    for t in d["trend_targets"]:
        r = rows.get(t["keyword"])
        if not r:
            out.append({**t, "row": None}); continue
        b, c = num(r.get("sum_3m_prev_year")), num(r.get("sum_3m_cur"))
        yoy, yx = fnum(r.get("yoy")), fnum(r.get("yoy_ex_last_month"))
        out.append({**t, "row": r, "base": b, "cur": c, "abs": (c - b) if (b is not None and c is not None and yoy is not None) else None,
                    "pct": round(yoy * 100, 1) if yoy is not None else None, "pct_x": round(yx * 100, 1) if yx is not None else None,
                    "pct_y": round(fnum(r.get("yoy_12m")) * 100, 1) if fnum(r.get("yoy_12m")) is not None else None,
                    "below_gate": b is not None and yoy is not None and b < gate,
                    # 공유 규칙(최신 달이 전월보다 크게 떨어짐)에 걸려도, 최신 달을 넣은 전년비가 뺀 것보다 높으면 미완결 근거가 약하다
                    "flag": bool(r.get("last_month_flag")) and yoy is not None and yx is not None and yoy < yx,
                    "weak_flag": bool(r.get("last_month_flag")) and not (yoy is not None and yx is not None and yoy < yx),
                    "flip": yoy is not None and yx is not None and yoy * yx < 0,
                    "missing": num(r.get("missing_months_in_window")) or 0})
    series = {}
    for r in (d.get("monthly") or {}).get("data") or []:
        if isinstance(r, dict) and r.get("keyword") == d["trend_targets"][0]["keyword"]:
            series = {m["month"]: m.get("total") for m in r.get("monthly_volume") or [] if isinstance(m, dict)}
    return {"ref": ref, "lag": rm.get("lag_months"), "queried": rm.get("queried_at"), "rows": out, "gate": gate,
            "cur": [shift(ref, i) for i in (2, 1, 0)], "prev": [shift(ref, i) for i in (14, 13, 12)], "seed_series": series}


def num(v):
    return int(v) if str(v).strip().lstrip("-").isdigit() else None


def pct_text(v, signed=False):
    """비율 표기를 한 가지로 맞춘다 — 소수 한 자리, 증감이면 부호. 공통 렌더러는 글자 값을 그대로 찍는다."""
    if v is None:
        return None
    v = round(float(v), 1)
    if v == 0:
        return "0.0%"
    return f"{v:+.1f}%" if signed else f"{v:.1f}%"


def plain(t):
    """호출 기록의 단계 · 목적을 화면 말로 — 앞선 판으로 쌓은 원장도 같은 말로 보인다(원장 파일은 고치지 않는다)."""
    if not isinstance(t, str):
        return t
    t = t.replace("세션 인접 경로", "검색 경로").replace("시드", "분석 키워드").replace("seed=", "검색어 ").replace(" · curr", " · 현재 시점").replace("ads_metrics", "최근 3개월 평균 검색량").replace("석 달", "3개월").replace("열두 달", "12개월").replace("받은 경로", "조회 표본")
    t = re.sub(r"\bnum (\d+)", r"상위 \1개", t)
    return re.sub(r"\blimit (\d+)", r"요청 경로 \1개", t)


def entry_lines(d, k):
    """앞 검색 k 로 들어오는 «진입 줄» — 분석 키워드에 닿는 마지막 두 걸음(k 바로 앞 검색어 → k)이 같은 경로를 한 줄로 묶는다.
    흐름 수는 경로의 맨 앞 검색어 하나만 달라도 따로 세므로, 앞 검색에서는 이 값으로 «한 줄에 몰렸는지»를 본다. → (줄 수, 가장 큰 줄의 경로 수)"""
    into = [num(e["path_count"]) or 0 for e in d["edges"] if e["position"] == "pre_seed" and num(e["depth"]) == 2 and e["to_canonical"] == k]
    total = next((num(e["path_count"]) or 0 for e in d["edges"] if e["position"] == "pre_seed" and num(e["depth"]) == 1 and e["from_canonical"] == k), 0)
    rest = total - sum(into)                               # k 가 경로의 맨 앞인 경로들은 한 줄로 센다
    lines = into + ([rest] if rest > 0 else [])
    return (len(lines), max(lines)) if lines else (0, 0)


def seed_label(d):
    """화면에 쓰는 분석 키워드 표기 — 응답에 나온 대표 표기 하나로 맞춘다(요청 표기와 다르면 데이터 범위에 함께 적는다)."""
    return d["tree"].get("seed") or d["sum"].get("seed")


def site_domain(url):
    """주소의 사이트 도메인(예: gall.dcinside.com → dcinside.com). 같은 사이트가 응답에서 다른 이름으로 올 때 표에 함께 적는다."""
    host = urlparse(str(url or "")).hostname or ""
    parts = host.split(".")
    keep = 3 if len(parts) >= 3 and parts[-1] in ("kr", "jp", "uk") and parts[-2] in ("co", "or", "go", "ne", "ac", "re", "pe") else 2
    return ".".join(parts[-keep:]) if len(parts) >= keep else host


def weakest_link(d, r):
    """대표 경로에서 경로 수가 가장 적은 연결 — (앞 검색어, 뒤 검색어, 경로 수, 흐름 수). 못 찾으면 None."""
    idx = kw_index(d["nodes"])
    steps = [x.strip() for x in str(r.get("path") or "").split(" > ") if x.strip()]
    keys = [idx.get(kw_key(x)) for x in steps]
    seed_c = d["sum"].get("seed_canonical")
    if seed_c not in keys or None in keys:
        return None
    si = keys.index(seed_c)
    em = {(e["position"], num(e["depth"]), e["from_canonical"], e["to_canonical"]): e for e in d["edges"]}
    best = None
    for i in range(len(keys) - 1):
        pos, dep = ("post_seed", i + 1 - si) if i >= si else ("pre_seed", si - i)
        e = em.get((pos, dep, keys[i], keys[i + 1]))
        if not e:
            return None
        cand = (num(e["path_count"]), num(e["stem_count"]), steps[i], steps[i + 1])
        if best is None or cand[0] < best[0]:
            best = cand
    return best and (best[2], best[3], best[0], best[1])


def facts_of(d, gate=GATE_DEFAULT):
    s, calls = d["sum"], d["calls"]
    vol = {n["canonical"]: n for n in d["nodes"]}
    cid = lambda tool, step=None: next((c["id"] for c in calls if c["tool"] == tool and (not step or c.get("step") == step)), "raw")
    pc = cid("path_finder")
    ok = [e for e in d["ev"] if e["status"] == "ok"]
    F = {}

    def add(k, value, unit, label, source, calc, signed=False):
        if unit == "%":                                      # 비율은 소수 한 자리 글자로 싣는다(계산에 쓸 수는 num)
            F[k] = {"value": pct_text(value, signed), "num": value, "unit": unit, "label": label, "source": source, "calc": calc}
            return
        F[k] = {"value": value, "unit": unit, "label": label, "source": source, "calc": calc}
        if signed:                                           # 증감은 + 부호를 붙여 보인다
            F[k]["signed"] = True
    mv = "월 검색량(응답이 주는 최근 3개월 평균" + (" · 구글+네이버 합산" if d["req"].get("gl") == "kr" else "")
    add("F1", s.get("requested_limit") or d["req"].get("limit"), "개", "[가정]", "request.json", "경로 조회 한도")
    add("F2", s.get("returned_paths"), "개", "[실제 데이터]", pc, "조회 표본 경로 수")
    add("F3", s.get("seed_paths"), "개", "[실제 데이터]", pc, "조회 표본 중 검색어가 둘 이상이고 분석 키워드를 지나는 경로 수")
    add("F4", s.get("unique_keywords"), "개", "[실제 데이터]", pc, "조회 표본에 나온 서로 다른 검색어 수")
    add("F5", s.get("unique_groups"), "개", "[추정]", pc, "표기를 맞춰 묶은 뒤의 검색어 묶음 수")
    add("F6", s.get("variant_loops"), "건", "[추정]", pc, "분석 키워드를 지나는 경로에서 같은 검색어 묶음이 연달아 나온 검색을 하나로 합친 수")
    if num(s.get("seed_volume")) is not None:
        add("F7", num(s["seed_volume"]), "건", "[실제 데이터]", cid("keyword_info", "검색량"), f"분석 키워드의 {mv} · 표기 묶음이면 가장 큰 값)")
    sg = fnum((vol.get(s.get("seed_canonical")) or {}).get("google_share"))
    if sg is not None:
        add("F18", sg, "%", "[실제 데이터]", cid("keyword_info", "검색량"), "분석 키워드의 구글 비중 = 구글 검색량 ÷ (구글 검색량 + 네이버 검색량) × 100 · 표기 묶음이면 검색량이 가장 큰 표기의 값")
    add("F8", len(d["ev"]), "개", "[가정]", "out/serp_targets.csv", "검색 결과 화면을 보기로 한 검색어 수")
    add("F9", len(ok), "개", "[실제 데이터]", "out/evidence.json", "저장된 검색 결과 화면이 있던 검색어 수")
    add("F10", sum(1 for e in ok if e["aio"]), "개", "[실제 데이터]", "out/evidence.json", "AI 개요 본문이 있던 검색어 수")
    add("F11", len(d["ev"]) - len(ok), "개", "[데이터 공백]", "out/evidence.json", "검색 결과 화면을 보기로 한 검색어 중 저장본이 없거나, 부르지 않았거나, 응답 오류였던 수(대상에 넣지 않은 검색어는 세지 않음)")
    add("F12", sum(c.get("cost") or 0 for c in calls), "크레딧", "[실제 데이터]", "calls.jsonl", "호출 비용의 합")
    add("F13", s.get("volume_missing"), "개", "[데이터 공백]", cid("keyword_info", "검색량"), "분석 키워드를 지나는 경로에 나온 묶음 중 검색량이 돌아오지 않은 묶음 수")
    for side, tag in (("post", "B"), ("pre", "A")):
        where = "뒤" if side == "post" else "앞"
        for i, n in enumerate((d["tree"].get(side) or [])[:5], 1):
            add(f"{tag}{i}N", n["n"], "개", "[실제 데이터]", pc, f"분석 키워드 바로 {where}에 «{n['label']}» 검색이 온 경로 수")
            add(f"{tag}{i}S", n["s"], "개", "[추정]", pc, f"그 경로들의 서로 다른 흐름 수(경로의 앞 {s.get('stem_len')}걸음이 서로 다른 가짓수)"
                + (f" · 맨 앞 검색어 하나만 달라도 따로 세므로 진입 줄 수({tag}{i}E)와 함께 봄" if side == "pre" else ""))
            if side == "pre":
                el = entry_lines(d, n["k"])
                if el[0]:
                    add(f"{tag}{i}E", el[0], "개", "[추정]", pc, f"«{n['label']}»에서 분석 키워드로 들어오는 서로 다른 진입 줄 수(분석 키워드 직전 두 걸음이 같은 경로를 한 줄로 묶어 센 값)")
                    add(f"{tag}{i}EN", el[1], "개", "[실제 데이터]", pc, f"«{n['label']}»의 진입 줄 가운데 가장 큰 줄의 경로 수")
            v = num((vol.get(n["k"]) or {}).get("volume_avg"))
            if v is not None:
                lab = (vol.get(n["k"]) or {}).get("volume_label") or "[실제 데이터]"
                add(f"{tag}{i}V", v, "건", lab, cid("keyword_info", "검색량"), f"검색어 «{n['label']}»의 {mv} · 표기 묶음이면 가장 큰 값)")
            gs = fnum((vol.get(n["k"]) or {}).get("google_share"))
            if gs is not None:
                add(f"{tag}{i}G", gs, "%", "[실제 데이터]", cid("keyword_info", "검색량"), f"검색어 «{n['label']}»의 구글 비중 = 구글 검색량 ÷ (구글 검색량 + 네이버 검색량) × 100 · 표기 묶음이면 검색량이 가장 큰 표기의 값"
                    + (" · 구글에서만 검색량이 잡힌 검색어(네이버 검색량 0)" if num((vol.get(n["k"]) or {}).get("naver_avg")) == 0 else ""))
            if side == "post":                               # 다음 검색 바로 뒤의 연결 — 흐름 수를 함께 실어 순위로 잘못 읽지 않게 한다
                for m, c in enumerate((n.get("c") or [])[:CHILD_FACTS], 1):
                    add(f"{tag}{i}C{m}N", c["n"], "개", "[실제 데이터]", pc, f"«{n['label']}» 바로 다음에 «{c['label']}» 검색이 온 경로 수")
                    add(f"{tag}{i}C{m}S", c["s"], "개", "[추정]", pc, f"그 경로들의 서로 다른 흐름 수(«{n['label']}» → «{c['label']}»)")
    top5 = (d["tree"].get("post") or [])[:5]
    if top5:
        add("F19", sum(1 for n in top5 if n["s"] == 1), "개", "[추정]", pc, f"경로 수 상위 다음 검색 {len(top5)}개 가운데 흐름이 하나뿐인 것의 수")
    add("F20", len(d["tree"].get("post") or []), "개", "[실제 데이터]", pc, "분석 키워드 바로 뒤에 온 서로 다른 검색어(표기 묶음) 수")
    add("F21", len(d["tree"].get("pre") or []), "개", "[실제 데이터]", pc, "분석 키워드 바로 앞에 온 서로 다른 검색어(표기 묶음) 수")
    for r in d["reps"]:
        w = weakest_link(d, r)
        if w:
            add(f"{r['path_id']}Z", w[2], "개", "[실제 데이터]", pc, f"대표 경로 {r['path_id']}에서 경로 수가 가장 적은 연결(«{w[0]}» → «{w[1]}»)의 경로 수")
            add(f"{r['path_id']}ZS", w[3], "개", "[추정]", pc, f"그 연결(«{w[0]}» → «{w[1]}»)의 서로 다른 흐름 수")
    tr = trend_of(d, gate)
    if tr:
        mc = cid("keyword_info_monthly")
        add("F14", tr["lag"], "개월", "[실제 데이터]", mc, f"조회일 {tr['queried']} 기준으로 월별 검색량 기준월 {tr['ref']}까지의 지연")
        add("F15", sum(1 for x in tr["rows"] if x.get("flag")), "개", "[추정]", mc, "최신 달이 전월보다 줄었고 그 전월 대비 변화율이 전년 동월보다 30%p 넘게 낮으며, 최신 달을 넣은 전년비가 뺀 전년비보다 낮아 미완결이 의심되는 검색어 수")
        add("F17", sum(1 for x in tr["rows"] if x.get("flip")), "개", "[실제 데이터]", mc, "최신 달을 빼고 3개월을 한 달 앞당기면 전년비의 방향(늘었다 · 줄었다)이 바뀌는 검색어 수")
        add("F16", gate, "건", "[가정]", "request.json", "순위 기준: 전년 동기 3개월 합이 이 값보다 작으면 순위 문장의 주어로 쓰지 않음")
        w = f"{tr['cur'][0]}~{tr['cur'][-1]}", f"{tr['prev'][0]}~{tr['prev'][-1]}"
        for x in tr["rows"]:
            if not x.get("row"):
                continue
            k, g = x["code"], " · 순위 기준 미만이라 순위 문장의 주어로 쓰지 않음" if x["below_gate"] else ""
            add(f"{k}B", x["base"], "건", "[실제 데이터]", mc, f"«{x['keyword']}» 전년 동기 3개월({w[1]})의 월별 검색량 합(값이 없는 달은 빼고 더함){g}")
            add(f"{k}C", x["cur"], "건", "[실제 데이터]", mc, f"«{x['keyword']}» 최근 3개월({w[0]})의 월별 검색량 합(값이 없는 달은 빼고 더함)")
            if x["pct"] is not None:
                add(f"{k}D", x["abs"], "건", "[실제 데이터]", mc, f"«{x['keyword']}» 최근 3개월 합 − 전년 동기 3개월 합{g}", signed=True)
                add(f"{k}P", x["pct"], "%", "[실제 데이터]", mc, f"«{x['keyword']}» 전년 동기 3개월 대비 증감률{g}", signed=True)
            if x["pct_x"] is not None:
                add(f"{k}X", x["pct_x"], "%", "[실제 데이터]", mc, f"«{x['keyword']}» 최신 달을 빼고 한 달 앞당긴 3개월의 전년 대비 증감률(최신 달 미완결 · 방향 교차 확인용){g}", signed=True)
            if x.get("pct_y") is not None:
                add(f"{k}Y", x["pct_y"], "%", "[실제 데이터]", mc, f"«{x['keyword']}» 최근 12개월 합의 그 전 12개월 합 대비 증감률", signed=True)
    return F



def ev_index(ev):
    """근거 번호 → 내용. E2-AI · E2-1 형식."""
    idx = {}
    for e in ev:
        if e["status"] != "ok":
            continue
        if e["aio"]:
            idx[f"{e['code']}-AI"] = " ".join(x.strip() for x in e["aio"])
        for o in e["top"]:
            idx[f"{e['code']}-{o['position']}"] = f"[{o['site']}] {o['title']}: {o['snippet']}"
    return idx


def cmd_brief(a):
    d = load(a.run)
    F, s = facts_of(d, a.gate), d["sum"]
    vol = {n["canonical"]: n for n in d["nodes"]}
    L = [f"# 해석 입력: 분석 키워드 «{seed_label(d)}» · {d['req'].get('gl')} · 현재 시점 · 조회일 {d['req'].get('queried_at')}", "",
         "아래 데이터만 근거로 `analysis.json` 을 씁니다. 숫자는 사실 ID(`{{F3}}`)로만 씁니다. 문장에 숫자를 직접 적으면 렌더러가 멈춥니다.",
         "**사실 ID 는 단위까지 붙어 나옵니다**(`{{F3}}` → «100개» · 비율 «8.1%» · 증감률 «+12.9%»). 뒤에 단위(개 · 건 · 크레딧 · %)를 다시 쓰지 않습니다. 쓰면 조립이 멈춥니다.",
         "증감과 증감률은 부호가 붙어 나옵니다. «+19.1% 많고»처럼 부호와 방향어가 겹치지 않게 문장을 짭니다.",
         "검색어 · 제목처럼 숫자가 든 원문은 문장에 옮기지 않고 근거 번호(`E2-1`)나 경로 번호(`P1`)로 가리킵니다.",
         "경로는 집계된 검색 순서입니다. «한 사람이 A 다음 B 를 검색했다»로 쓰지 않습니다. 원인을 단정하지 않습니다.",
         "**경로 수와 검색량을 함께 봅니다.** 경로 수가 큰 다음 검색도 검색량(`B1V` …)이 작으면 수요가 작습니다. 실행 카드의 우선순위는 둘을 견줘 정하고, 다르면 그 차이를 적습니다.",
         "**앞 검색의 흐름 수는 맨 앞 검색어 하나만 달라도 따로 셉니다.** 앞 검색이 여러 줄에서 들어오는지는 진입 줄 수(`A1E`)와 가장 큰 줄의 경로 수(`A1EN`)로 말합니다.",
         "**흐름이 하나인 연결은 순위로 쓰지 않습니다.** 다음 검색 바로 뒤의 연결(`B1C1N` …)과 대표 경로의 가장 약한 연결(`P1Z` …)은 흐름 수(`B1C1S` · `P1ZS`)와 함께 씁니다.",
         "AI 개요 · 검색 결과 문구 속 제품 설명 · 효과 · 수치는 옮긴 말입니다. 사실처럼 단정하지 않습니다.",
         "**실행 시기를 쓰지 않습니다.** «12월 안에» · «1분기» · «이번 달» · «30일 안» 같은 말 대신 할 일의 순서(A1 → A2 → A3)로만 말합니다. 쓰면 조립이 멈춥니다.",
         "**컨설팅 리포트**로 나갑니다. 전략적 핵심 판단(`thesis`) · 경영진 요약(`exec_summary`) → 답(`lede` · `support`) → 검색 순서 맵 → 인사이트 2~4(`messages` · 겹치지 않게: 수요 · 검색 목적 · 제품 이름 노출) → 전략적 시사점(`implication` · «따라서 … 접근이 타당합니다») → 실행 과제 표 → 리스크 · 후속 검증 과제. **검증은 실행 과제가 아닙니다.** 결과마다 어느 과제가 어떻게 바뀌는지 정한 후속 검증 과제(`next_questions`)로 씁니다.",
         "**문체 · 어휘는 `references/consulting-voice.md`** 를 따릅니다. 핵심 판단은 60자 이하 합쇼체 한 문장(무엇을 · 어디에, 단서는 `tag`), 경영진 요약은 개조식 명사형(«~입니다.» 금지), 인사이트 머리는 45자 이하 결론(숫자 하나 · 단서 없이), 근거는 2~3줄(70자 이하), 전략적 함의는 80자 이하로 실행 과제 ID 와 잇습니다(«… A1 파일럿 1순위 대상입니다 (가설)»). 단서는 `note` 로 보냅니다.",
         "**과제 이름은 «대상 + 조치 + 파일럿» 명사형**입니다(«…를 만든다» 금지). 조건은 «… 경우 단계적 확대» · «… 경우 현행으로 원복». 석 달 · 열두 달 · 받은 경로 · 시험 · 그래서 대신 3개월 · 12개월 · 조회 표본 · 파일럿 · 따라서를 씁니다. 쓰면 조립이 멈춥니다.",
         "**후속 검증 질문은 관련 질문 칩처럼** 씁니다 — 물음표로 끝나는 32자 이하 한 질문, 판단 핵심어를 `**굵게**`(«표본을 늘려도 **이탈 상위 지점이 유지**됩니까?»). 데이터를 받는 방식은 `how` 로, 다른 스킬이 하는 검증이면 `skill`(폴더 이름) · `pass`(인계 항목)를 답니다. 이 리포트는 검색 앞뒤 여정(trace-search-journey)이 찾은 경로의 «왜»를 읽는 후반부입니다.",
         "**맨 위 결론**(`lede`)은 한 문장입니다. 이 검색이 지금 무엇을 하려는 검색인지 씁니다. 먼저 할 일은 `actions` 첫 번째 카드에서 붙으니 **실행 카드는 먼저 할 일부터** 적고 `rank_reason`에 순서 이유를 씁니다.",
         "**다음 검색 유형별 요약**(`branches`)은 분석 키워드 뒤 다음 검색마다 «무엇을 하려는 검색인가» 한 문장입니다(섹션에 [추정] 표시가 붙으니 문장에 다시 쓰지 않습니다). 검색어 원문은 칩으로 붙으니 문장에 옮기지 않습니다. 헤딩 `summary` · `purpose`는 결론을 말하는 문장으로 반드시 씁니다.",
         "**구글 비중**(`B1G` …)은 콘텐츠 · 광고를 어디에 둘지(구글 · 유튜브 쪽인지 네이버 쪽인지) 정할 때 씁니다. 검색량 자체는 구글+네이버 합산으로 씁니다.", "",
         "## 사실 목록", "| ID | 값 | 라벨 | 뜻 |", "|---|---|---|---|"]
    L += [f"| {k} | {v['value'] if v['unit'] == '%' else str(v['value']) + ' ' + v['unit']} | {v['label']} | {v['calc']} |" for k, v in F.items()]
    if s.get("truncated"):
        L += ["", "**조회 표본이 전체가 아닙니다**: 조회 표본 경로 수가 요청 수와 같습니다. «전체 경로»라고 쓰지 않습니다."]
    for side, name, step in (("post", "바로 뒤", "다음"), ("pre", "바로 앞", "더 앞")):
        L += ["", f"## 분석 키워드 {name} 검색 (경로 수 · 흐름 수 · 검색량)"]
        for j, n in enumerate((d["tree"].get(side) or [])[:10], 1):
            v = (vol.get(n["k"]) or {}).get("volume_avg") or "없음"
            gsh = (vol.get(n["k"]) or {}).get("google_share")
            L.append(f"- {n['label']}: 경로 {n['n']} · 흐름 {n['s']} · 검색량 {v}" + (f" · 구글 비중 {pct_text(fnum(gsh))}" if fnum(gsh) is not None else "") + (" · **한 흐름: 순위로 쓰지 않습니다**" if n["s"] == 1 and n["n"] > 1 else "")
                     + (" · 구글에서만 검색량이 잡힘" if num((vol.get(n["k"]) or {}).get("naver_avg")) == 0 and fnum(gsh) is not None else "")
                     + ((lambda el: f" · 진입 줄 {el[0]}(가장 큰 줄의 경로 {el[1]}) A{j}E · A{j}EN" + (" · **진입 줄이 하나: 여러 흐름으로 쓰지 않습니다**" if el[0] == 1 and n["n"] > 1 else ""))(entry_lines(d, n["k"])) if side == "pre" and j <= 5 else ""))
            for m, c in enumerate((n.get("c") or [])[:4], 1):
                ids = f" (B{j}C{m}N · B{j}C{m}S)" if side == "post" and f"B{j}C{m}N" in F else ""
                L.append(f"  - {step}: {c['label']} · 경로 {c['n']} · 흐름 {c['s']}{ids}")
    tr = trend_of(d, a.gate)
    if tr:
        L += ["", f"## 전년 동기와 비교 (월별 검색량 · 기준월 {tr['ref']} · 조회일 {tr['queried']} · 지연 F14)",
              f"최근 3개월 {tr['cur'][0]}~{tr['cur'][-1]}과 전년 동기 3개월 {tr['prev'][0]}~{tr['prev'][-1]}을 견줍니다. 비교하는 것은 **검색량뿐**입니다. 경로는 현재 시점 하나입니다.",
              f"전년 합이 순위 기준({tr['gate']:,}건) 미만인 검색어는 «가장 크게 늘었다» 같은 순위 문장의 주어로 쓰지 않습니다. 최신 달 미완결 의심이면 «최신 달 제외»(…X) 값으로 교차 확인합니다.",
              "증감률만 쓰지 않습니다. 전년 · 최근 합과 증감(…B · …C · …D)을 함께 씁니다. 3개월 비교 하나로 «늘고 있다 · 줄고 있다»를 넓혀 말하지 않고, 12개월 전년비(…Y)와 방향이 같은지 함께 봅니다. `volume_trend` 필드는 쓰지 않습니다."]
        for x in tr["rows"]:
            if not x.get("row"):
                L.append(f"- {x['code']} «{x['keyword']}»: 월별 검색량이 돌아오지 않음 [데이터 공백]"); continue
            if x["pct"] is None:
                L.append(f"- {x['code']} «{x['keyword']}»: 계산 불가(비교하는 3개월에 값이 없는 달 {x['missing']}개 또는 전년 합 0) [데이터 공백]"); continue
            tags = (" · **순위 기준 미만**" if x["below_gate"] else "") + (" · **최신 달 미완결 의심**" if x["flag"] else "") \
                + (" · 최신 달이 전월보다 크게 떨어졌지만 전년 동월보다 강해 미완결로 보지 않음" if x.get("weak_flag") else "") \
                + (" · **비교하는 3개월을 한 달 앞당기면 방향이 바뀜: 늘었다 · 줄었다를 단정하지 않습니다**" if x.get("flip") else "")
            L.append(f"- {x['code']} «{x['keyword']}»: 전년 {x['code']}B {x['base']} → 최근 {x['code']}C {x['cur']} · 증감 {x['code']}D · 전년비 {x['code']}P"
                     + (f" · 최신 달 제외 {x['code']}X" if x["pct_x"] is not None else "")
                     + (f" · 12개월 전년비 {x['code']}Y" if x.get("pct_y") is not None else "") + tags)
    L += ["", "## 대표 경로"]
    for r in d["reps"]:
        w = weakest_link(d, r)
        weak = f" · 가장 약한 연결 «{w[0]}» → «{w[1]}» 경로 {r['path_id']}Z · 흐름 {r['path_id']}ZS" if w else ""
        L.append(f"- {r['path_id']} · {r['path']} (다음 검색 경로 {r['branch_path_count'] or '없음'} · 흐름 {r['branch_stem_count'] or '없음'} · {r['reason']}{weak})")
    L += ["", "## 검색 결과 화면 근거"]
    for e in d["ev"]:
        if e["status"] != "ok":
            L.append(f"- {e['code']} «{e['keyword']}»: 근거 없음({e['status']}) [데이터 공백]")
            continue
        L.append(f"- {e['code']} «{e['keyword']}» (화면 저장일 {str(e.get('collected_at') or '')[:10]})")
        L.append(f"  - {e['code']}-AI: " + (" ".join(x.strip() for x in e["aio"])[:1200] if e["aio"] else "AI 개요 없음"))
        L += [f"  - {e['code']}-{o['position']}: [{o['site']}] {o['title']}: {o['snippet'][:300]}" for o in e["top"]]
    out = d["run"] / "out"
    (out / "brief.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(F, ensure_ascii=False, indent=1), encoding="utf-8")
    post = (d["tree"].get("post") or [])[:5]
    seed = seed_label(d)
    tpl = {"thesis": {"text": f"전략적 핵심 판단 한 문장(60자 이하 · 합쇼체) — 무엇을 · 어디에 하는지만(««{seed}» 추천 검색 대응 선택 기준 콘텐츠부터 파일럿합니다.»)",
                      "tag": "(선택) 단서 꼬리표 — 가설 기반 파일럿 · 조회 표본 기준", "points": ["(선택) 근거 수치 한 줄 셋까지 — 없으면 support 앞 셋"]},
           "exec_summary": {"situation": [f"현황 1~3줄 · 개조식 명사형 — 대상 + 수치 + 판정 명사(«{seed}» 다음 검색 최대 수요 «…» 월 {{{{B1V}}}} (추정))"],
                            "action": ["(선택) 비우면 actions 첫 과제로 스크립트가 쓴다 — A1 + 과제 이름 / 우선순위 · 담당 / 확대 기준"],
                            "risks": ["(선택) 비우면 공통 한계로 스크립트가 쓴다 — 한계 명사구(조회 표본 기준, 표본 외 경로 미확인)"]},
           "slide_title": "(선택) PPT 한 장 제목 한 줄(46자 이하) — 비우면 핵심 판단",
           "support": ["답을 받치는 사실 문장 2~4개 — 숫자는 {{B1N}} 처럼"],
           "messages": [{"head": "① 수요 — 결론 한 문장 45자 이하 · 숫자 하나까지 · 단서 없이", "points": ["근거 2~3줄 · 한 줄 70자 이하 · 수치 + 비교 기준만(전년 {{T2B}} → 최근 {{T2C}}, {{T2P}})"],
                         "so_what": "전략적 함의 한 문장 80자 이하 · 실행 과제와 잇는다(… A1 파일럿 1순위 대상입니다 (가설))", "strength": "높음 | 중간 | 낮음", "note": "근거 강도 이유 · 단서(조회 표본 기준 등)"},
                        {"head": "② 검색 목적 — 다음 검색이 무엇으로 나뉘나", "points": ["…"], "so_what": "… A2 … (가설)"},
                        {"head": "③ 제품 이름 · 브랜드 노출 — 검색 결과 화면이 무엇을 보여 주나", "points": ["…"], "so_what": "… A3 … (가설)"}],
           "implication": {"html": "전략적 시사점 — 따라서 …부터 대응하는 접근이 타당합니다.", "unreviewed": ["비용", "자사 노출 현황"]},
           "risks": ["(선택) 이 분석만의 리스크 · 미검토 영역 — 공통 리스크는 스크립트가 붙인다"],
           "next_questions": [{"q": "(선택) 후속 검증 과제 — 관련 질문 칩처럼 «?»로 끝나는 32자 이하 한 질문 · 핵심어를 **굵게**(«표본을 늘려도 **이탈 상위 지점이 유지**됩니까?»)", "how": "검증 방법 — 데이터를 받는 방식은 여기에", "cost": "추가 비용",
                               "branches": [{"if": "결과 1", "then": "A1 실행 순서 유지"}, {"if": "결과 2", "then": "A1 파일럿 대상을 …로 교체"}],
                               "skill": "(선택) 다른 스킬이 하는 검증이면 스킬 폴더 이름(trace-search-journey 등)", "pass": [{"label": "인계 항목", "value": "넘길 값"}]}],
           "lede": "결론 한 문장 — 이 검색은 지금 무엇을 하려는 검색인가(맨 위에 나간다 · 먼저 할 일은 actions 첫 번째에서 자동으로 붙는다)",
           "branches": {f"B{j}": f"«{n['label']}» 다음 검색은 무엇을 하려는 검색인가 — 한 문장" for j, n in enumerate(post, 1)},
           "summary": {"findings": ["핵심 발견 1~3개"], "support": "지지 근거", "counter": "반대 근거 — 흐름이 하나인 연결 · 저장본 없음 · 조회 표본이 전체가 아님 등",
                       "decisions": "담당(콘텐츠 · 퍼포먼스 · 브랜드/상품기획)별로 가능한 결정"},
           "paths": [{"path_id": r["path_id"], "observed": "경로와 검색 결과 화면에서 본 것", "interpretation": "무엇을 하려는 검색인가 · 지금 검색 결과가 그 목적을 채우는가 [추정]",
                      "alternatives": "다르게 읽을 수 있는 경우", "limits": "판단 한계", "evidence": ["E1-AI", "E2-1"], "actions": ["A1"]} for r in d["reps"]],
           "headings": {"summary": "필수 — 요약 헤딩. 결론을 말하는 문장(이름표 금지)", "purpose": "필수 — 다음 검색 유형별 요약 헤딩. 다음 검색들이 무엇으로 갈리는지 말하는 문장",
                        "trend": "(선택)", "map": "(선택)", "around": "(선택)", "branches": "(선택)", "action": "(선택)"},
           "stage_labels": {"post2": "(선택) 순서 맵의 열 이름 — 예: 종류 · 순위로 좁히기", "post3": "(선택) 예: 제품 · 매장 이름"},
           "takeaways": {"post": "(선택) 막대 차트 한 줄 해석", "trend": "(선택) 전년 비교 표 한 줄 해석", "seasonal": "(선택) 월별 선 차트 한 줄 해석"},
           "actions": [{"id": "A1", "title": "과제 이름 30자 이하 — 대상 + 조치 + 파일럿 명사형(추천 검색 대응 선택 기준 글 파일럿)", "keywords": ["조회 표본의 검색어 1~3개"],
                        "rank_reason": "이 순서인 이유 한 줄 — 다음 검색 검색량(B1V) · 경로 수(B1N)를 견줘서. 목록은 우선 실행 과제부터 적는다",
                        "paths": ["P1"], "hypothesis": "검증할 가설", "deliverable": "결과물(글 · 광고 키워드 · 랜딩 페이지 · 메시지)",
                        "owner_role": "콘텐츠·SEO | 퍼포먼스 마케터 | 브랜드·상품기획", "internal_data": "측정 지표(KPI) 이름",
                        "criteria": {"expand": "… 경우 단계적 확대", "revise": "… 경우 … 조정", "stop": "… 경우 현행으로 원복"}}]}
    (out / "analysis.template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"해석 입력 → {out / 'brief.md'} · 사실 {len(F)}개 → facts.json · 작성 틀 → analysis.template.json")
    return 0


JOSA = {"이라": ("이라", "라"), "라": ("이라", "라"), "으로": ("으로", "로"), "로": ("으로", "로"), "은": ("은", "는"), "는": ("은", "는"), "을": ("을", "를"), "를": ("을", "를"),
        "과": ("과", "와"), "와": ("과", "와"), "가": ("이", "가")}


def josa_for(unit, j):
    """단위의 마지막 글자 받침으로 맞는 조사를 고른다 — 사실 ID 는 «값+단위»로 렌더된다(«443건»)."""
    if not unit:
        return None
    ch = unit[-1]
    if ch == "%":
        ch = "트"                                   # «퍼센트»로 읽는다
    if not ("가" <= ch <= "힣"):
        return None
    jong = (ord(ch) - 0xAC00) % 28
    with_b, without_b = JOSA[j]
    if j in ("으로", "로") and jong == 8:          # ㄹ 받침은 «로»
        return "로"
    return with_b if jong else without_b


def check_analysis(an, d, idx):
    errs, warns = [], []
    need = lambda cond, msg: errs.append(msg) if not cond else None
    for k in ANALYSIS_KEYS:
        need(an.get(k), f"`{k}` 가 비었다")
    when = re.compile(r"\d+\s*월\s*(?:안|중|까지|말|초)|\d+\s*분기|(?:이번|다음)\s*(?:달|주|분기)|\d+\s*(?:일|주)\s*(?:안|이내|뒤)")
    timed = [f"{x.get('id')}.{k}" for x in an.get("actions") or [] for k in ("title", "rank_reason", "deliverable") if when.search(str(x.get(k) or ""))]
    timed += ["lede"] if when.search(str(an.get("lede") or "")) else []
    timed += ["thesis"] if when.search(json.dumps(an.get("thesis"), ensure_ascii=False)) else []
    timed += ["exec_summary"] if when.search(json.dumps(an.get("exec_summary"), ensure_ascii=False)) else []
    need(not timed, f"실행 과제 · 결론에 실행 시기를 쓰지 않는다(순서로만 말한다): {timed[:4]}")
    jargon = sorted({w for w in ("갈래", "줄기") if w in json.dumps(an, ensure_ascii=False)})
    need(not jargon, f"해석에 내부 용어 {jargon} — 화면 말로 바꾼다(갈래 → 다음 검색 · 검색 의도, 줄기 → 흐름)")
    lede = re.sub(r"<[^>]+>", "", str(an.get("lede") or ""))
    need(len(lede) <= 160 and len(re.findall(r"[.?!](?:\s|$)", lede)) <= 1, "lede 는 결론 한 문장(160자 이내) — 데이터 설명은 요약 본문에 쓴다")
    sup = an.get("support") or []
    need(isinstance(sup, list) and 2 <= len(sup) <= 4, "support 는 답을 받치는 사실 문장 2~4개(숫자는 사실 ID)")
    msgs = an.get("messages") or []
    need(isinstance(msgs, list) and 2 <= len(msgs) <= 4, f"messages 는 겹치지 않는 메시지 2~4개 — 받은 {len(msgs) if isinstance(msgs, list) else msgs}")
    facts = facts_of(d)
    L_ = lambda t: len(shown(t, facts))                     # 화면에 찍히는 글자 수(사실 자리는 값으로)
    act_ids = [x.get("id") for x in an.get("actions") or []]
    for k, m in enumerate(msgs if isinstance(msgs, list) else [], 1):
        h = str(m.get("head") or "").strip()
        need(h, f"messages[{k}].head 가 비었다 — 결론 한 문장")
        need(L_(h) <= LIMIT["head"], f"messages[{k}].head 는 결론 한 문장 {LIMIT['head']}자 이하 — 받은 {L_(h)}자(근거는 points 로)")
        need(len(re.findall(r"\{\{", h)) <= 1, f"messages[{k}].head 에 숫자는 하나까지")
        need(not [w for w in HEDGE if w in h], f"messages[{k}].head 에 단서 · 방법 설명 {[w for w in HEDGE if w in h][:3]} — note 로 옮긴다")
        pts = m.get("points") or []
        need(2 <= len(pts) <= 3, f"messages[{k}].points 는 근거 2~3개(한 줄씩)")
        long_ = [L_(x) for x in pts if L_(x) > LIMIT["point"]]
        need(not long_, f"messages[{k}].points 는 한 줄 {LIMIT['point']}자 이하 · 수치 + 비교 기준만 — 넘는 줄 {long_[:3]}자(단서는 note 로)")
        sw = str(m.get("so_what") or "")
        need(re.search(r"\((?:해석|가설)\)\s*\.?$", sw), f"messages[{k}].so_what 은 전략적 함의 — (해석) 또는 (가설)로 끝낸다")
        need(L_(sw) <= LIMIT["so_what"], f"messages[{k}].so_what 은 한 문장 {LIMIT['so_what']}자 이하 — 받은 {L_(sw)}자")
        need(any(re.search(rf"\b{re.escape(str(a))}\b", sw) for a in act_ids if a), f"messages[{k}].so_what 은 실행 과제와 잇는다(«… A1 파일럿 1순위 대상입니다 (가설)»)")
        need(m.get("strength") in (None, "높음", "중간", "낮음"), f"messages[{k}].strength 는 높음 · 중간 · 낮음")
    im = an.get("implication") or {}
    ih = re.sub(r"<[^>]+>", "", str(im.get("html") or "")).strip() if isinstance(im, dict) else ""
    need(re.search(r"(?:권합니다|타당합니다)\.?$", ih), "implication.html 은 전략적 시사점 — «따라서 … 접근이 타당합니다» 또는 «…을 권합니다»로 끝낸다")
    th = an.get("thesis")
    th = {"text": th} if isinstance(th, str) else (th if isinstance(th, dict) else {})
    tt = str(th.get("text") or "").strip()
    need(tt and L_(tt) <= LIMIT["thesis"], f"thesis.text 는 전략적 핵심 판단 한 문장 {LIMIT['thesis']}자 이하 — 받은 {L_(tt)}자")
    need(re.search(r"니다\.$", tt) and len(re.findall(r"[.?!](?:\s|$)", tt)) == 1, "thesis.text 는 합쇼체 한 문장(«…부터 파일럿합니다.»)")
    need(not [w for w in HEDGE if w in tt], f"thesis.text 에 단서 {[w for w in HEDGE if w in tt][:3]} — 단서는 thesis.tag 로")
    need(not prose_numbers(tt), f"thesis.text 에 사실 목록을 거치지 않은 숫자 {prose_numbers(tt)[:3]}")
    need(len(str(th.get("tag") or "")) <= LIMIT["tag"], f"thesis.tag 는 짧은 꼬리표({LIMIT['tag']}자 이하 · «가설 기반 파일럿 · 조회 표본 기준»)")
    tp = th.get("points") or []
    need(isinstance(tp, list) and len(tp) <= 3 and all(L_(x) <= LIMIT["point"] for x in tp), f"thesis.points 는 근거 수치 한 줄씩 셋까지({LIMIT['point']}자 이하)")
    ex = an.get("exec_summary") or {}
    need(isinstance(ex, dict) and 1 <= len(ex.get("situation") or []) <= 3, "exec_summary.situation 은 현황 1~3줄(대상 + 수치 + 판정 명사)")
    for part in ("situation", "action", "risks"):
        xs = (ex.get(part) or []) if isinstance(ex, dict) else []
        need(len(xs) <= 3, f"exec_summary.{part} 는 셋까지")
        bad = [x for x in xs if POLITE_END.search(str(x)) or str(x).rstrip().endswith(".")]
        need(not bad, f"exec_summary.{part} 는 개조식 명사형 — «~입니다.»로 끝내지 않는다: {bad[:2]}")
        long_ = [L_(x) for x in xs if L_(x) > LIMIT["exec"]]
        need(not long_, f"exec_summary.{part} 는 한 줄 {LIMIT['exec']}자 이하 — 넘는 줄 {long_[:3]}자")
    st_ = str(an.get("slide_title") or "")
    need(not st_ or L_(st_) <= LIMIT["slide_title"], f"slide_title 은 PPT 한 줄 제목 {LIMIT['slide_title']}자 이하 — 받은 {L_(st_)}자")
    for i, q in enumerate(an.get("next_questions") or []):
        qq = str(q.get("q") or "")
        need(not [w for w in FETCH_WORDS if w in qq], f"next_questions[{i}].q 는 무엇을 판단하는지 쓴다(«표본을 늘려도 **…**이 유지됩니까?») — 받는 방식은 how 로")
        need(qq.rstrip().endswith("?") and "**" in qq and L_(qq.replace("**", "")) <= LIMIT["question"],
             f"next_questions[{i}].q 는 관련 질문 칩 — 물음표로 끝나는 {LIMIT['question']}자 이하 한 질문 · 판단 핵심어를 **굵게** (받은 {L_(qq.replace('**', ''))}자)")
        sk = q.get("skill")
        need(not sk or sk in KIT_SKILLS, f"next_questions[{i}].skill {sk!r} 는 공개 키트의 스킬 폴더 이름")
        need(not q.get("pass") or (sk and all(isinstance(x, dict) and str(x.get("label") or "").strip() for x in q["pass"])),
             f"next_questions[{i}].pass 는 연계 스킬(skill)과 함께 {{label, value}} 목록")
    blob_ = json.dumps(an, ensure_ascii=False)
    for a_ in an.get("actions") or []:                     # 내부 지표 이름은 주장이 아니다
        blob_ = blob_.replace(json.dumps(str(a_.get("internal_data") or ""), ensure_ascii=False)[1:-1], "")
    vb = sorted(f"«{w}» → «{v}»" for w, v in VOICE_BAD.items() if w in blob_)
    need(not vb, f"화면 어휘(consulting-voice.md): {vb[:5]}")
    hd_ = an.get("headings") or {}
    for k in REQUIRED_HEADINGS:
        h = str(hd_.get(k) or "").strip()
        need(h and not h.startswith(("(선택)", "필수")), f"headings.{k} 가 비었다 — 결론을 말하는 문장으로 쓴다(이름표 금지)")
    for k, v in (an.get("stage_labels") or {}).items():
        need(k in STAGE_DEFAULT, f"stage_labels.{k} 는 {sorted(STAGE_DEFAULT)} 중 하나")
        if not str(v).startswith("(선택)"):
            need(len(str(v)) <= 16 and not prose_numbers(str(v)), f"stage_labels.{k} 는 16자 이내 · 숫자 없이")
    post_ids = [f"B{j}" for j, _ in enumerate((d["tree"].get("post") or [])[:5], 1)]
    br = an.get("branches") or {}
    need(isinstance(br, dict) and set(br) == set(post_ids), f"branches 는 시드 뒤 다음 검색마다 한 문장 — 필요 {post_ids} · 받은 {sorted(br) if isinstance(br, dict) else br}")
    for k, v in (br.items() if isinstance(br, dict) else []):
        need(str(v or "").strip() and len(str(v)) <= 90, f"branches.{k} 는 90자 이내 한 문장")
    sm = an.get("summary") or {}
    need(1 <= len(sm.get("findings") or []) <= 3, "summary.findings 는 1~3개")
    for k in ("support", "counter", "decisions"):
        need(str(sm.get(k) or "").strip(), f"summary.{k} 가 비었다 — 반대 근거 없이 요약하지 않는다")
    rep_ids = [r["path_id"] for r in d["reps"]]
    got = {p.get("path_id"): p for p in an.get("paths") or []}
    need(set(got) == set(rep_ids), f"paths 는 대표 경로마다 하나씩 — 필요 {rep_ids} · 받은 {sorted(map(str, got))}")
    act_ids = [x.get("id") for x in an.get("actions") or []]
    for pid, p in got.items():
        for k in ("observed", "interpretation", "alternatives", "limits"):
            need(str(p.get(k) or "").strip(), f"{pid}.{k} 가 비었다")
        bad = [c for c in p.get("evidence") or [] if c not in idx]
        need(not bad, f"{pid} 의 근거 번호가 저장된 근거에 없다: {bad}")
        if not p.get("evidence"):
            need("데이터 공백" in str(p.get("limits")), f"{pid} 는 근거 번호가 없다 — limits 에 «데이터 공백»을 밝힌다")
        need(not [x for x in p.get("actions") or [] if x not in act_ids], f"{pid} 가 없는 실행 카드를 가리킨다")
    need(3 <= len(act_ids) <= 5, f"실행 카드는 3~5개 — 받은 {len(act_ids)}개")
    need(len(set(act_ids)) == len(act_ids) and all(act_ids), "실행 카드 ID 가 비었거나 겹친다")
    kidx = kw_index(d["nodes"])
    for x in an.get("actions") or []:
        t = str(x.get("title") or "").strip()
        need(t, f"{x.get('id')}.title 가 비었다 — 요약 아래 «할 일» 목록에 나가는 한 줄")
        need(len(t) <= 30, f"{x.get('id')}.title 은 30자 이내 과제 이름(실행 과제 카드 한 줄)")
        need(not re.search(r"다\.?$", t), f"{x.get('id')}.title 은 과제 이름 — «대상 + 조치 + 파일럿» 명사형으로 끝낸다(«…다»로 끝내지 않는다): {t!r}")
        for ck in ("expand", "stop"):
            cv = str((x.get("criteria") or {}).get(ck) or "")
            need(not POLITE_END.search(cv), f"{x.get('id')}.criteria.{ck} 는 «… 경우 단계적 확대» · «… 경우 현행으로 원복»처럼 명사형으로 끝낸다")
        need(not prose_numbers(t), f"{x.get('id')}.title 에 사실 목록을 거치지 않은 숫자 {prose_numbers(t)[:3]} — 제목에는 숫자를 쓰지 않는다")
        need(not re.search(r"\{\{", t), f"{x.get('id')}.title 에 사실 ID 를 쓰지 않는다 — 숫자는 실행 카드 본문에 쓴다")
        ks = x.get("keywords") or []
        need(1 <= len(ks) <= 3, f"{x.get('id')}.keywords 는 조회 표본의 검색어 1~3개")
        miss = [k for k in ks if kw_key(k) not in kidx]
        need(not miss, f"{x.get('id')}.keywords 가 조회 표본에 없다: {miss[:3]} — 경로 맵에서 고를 수 있는 검색어만 쓴다")
        for k in ("hypothesis", "deliverable", "owner_role", "internal_data", "rank_reason"):
            need(str(x.get(k) or "").strip(), f"{x.get('id')}.{k} 가 비었다")
        need(all(str((x.get("criteria") or {}).get(k) or "").strip() for k in ("expand", "revise", "stop")), f"{x.get('id')} 의 확대 · 수정 · 중단 조건이 비었다")
        need(any(r in str(x.get("owner_role")) for r in ROLES), f"{x.get('id')}.owner_role 에 담당 역할이 없다")
        need(not [p for p in x.get("paths") or [] if p not in rep_ids], f"{x.get('id')} 가 없는 경로를 가리킨다")
    text = json.dumps(an, ensure_ascii=False)
    bad_josa = []
    for fid, j in re.findall(r"\{\{\s*(\w+)\s*\}\}(이라|라|으로|로|은|는|을|를|과|와|가)(?=[\s,.·:;)\]」»'\"<]|$)", text):
        want = josa_for(str((facts.get(fid) or {}).get("unit") or ""), j)
        if want and want != j:
            bad_josa.append(f"{{{{{fid}}}}}{j} → {{{{{fid}}}}}{want}")
    need(not bad_josa, f"사실 ID 뒤 조사가 단위와 맞지 않는다(예: «443건로» → «443건으로»): {sorted(set(bad_josa))[:4]}")
    dup = sorted(set(re.findall(r"\{\{\s*\w+\s*\}\}\s*(?:개월|개|건|크레딧|%)", text)))
    need(not dup, f"사실 ID 뒤에 단위를 또 썼다 — 렌더하면 «100개 개» · «8.1% %»가 된다: {dup[:4]}")
    prose = json.loads(text)
    for x in prose.get("actions") or []:
        x.pop("internal_data", None)                       # 내부 지표 이름(예: 랜딩 이탈률)은 주장이 아니다
    blob = json.dumps(prose, ensure_ascii=False)
    warns += [f"과한 표현 후보 «{w}» — 세션 인접 검색으로는 말할 수 없다. «답할 수 없다»고 알리는 문장이면 그대로 둔다" for w in OVERCLAIM if w in blob]
    return errs, warns


def table(caption, cols, rows, meta=None):
    b = {"type": "table", "caption": caption, "columns": [{"key": k, "label": lab} for k, lab in cols], "rows": rows}
    if meta:
        b["meta"] = meta
    return b


STAGE_DEFAULT = {"pre2": "더 앞", "pre1": "앞 검색", "seed": "분석 키워드", "post1": "다음 검색 · 검색 의도", "post2": "그다음", "post3": "그다음"}
FLOW_KEEP = {1: 5, 2: 2, 3: 2}                              # 뒤: 단계마다 부모당 상위 몇 개를 그리나
FLOW_KEEP_PRE = {1: 4, 2: 1}


def flow_chart(d, F, tr, an, tk):
    """첫 화면의 검색 순서 맵(공통 렌더러 chart: flow) — 앞 두 걸음 · 뒤 세 걸음, 할 일 배지와 색."""
    vol = {n["canonical"]: n for n in d["nodes"]}
    trow = {x.get("canonical") or x["keyword"]: x for x in (tr or {}).get("rows") or []}
    def tag(k):
        x = trow.get(k)
        if not x or x.get("pct") is None or x.get("below_gate"):
            return None
        if x.get("flag") or x.get("flip"):
            return {"text": "방향 보류"}
        return {"pct": x["pct"], "abs": x["abs"]}
    owner = {}
    for a in an["actions"]:
        for key in todo_keys(d, a):
            owner.setdefault(key, a["id"])
    seed_k = d["sum"].get("seed_canonical")
    pre_d = 2 if any(c.get("c") for c in d["tree"].get("pre") or []) else 1
    post_d = max([1] + [3 if any(g.get("c") for g in (c.get("c") or [])) else 2 if c.get("c") else 1 for c in d["tree"].get("post") or []])
    labels = {**STAGE_DEFAULT, **{k: v for k, v in (an.get("stage_labels") or {}).items() if str(v or "").strip() and not str(v).startswith("(선택)")}}
    stages = [labels[f"pre{i}"] for i in range(pre_d, 0, -1)] + [labels["seed"]] + [labels[f"post{i}"] for i in range(1, post_d + 1)]
    root_stage = pre_d
    nodes = [{"id": "n0", "stage": root_stage, "label": seed_label(d), "value": num(d["sum"].get("seed_volume")),
              "count": d["sum"].get("seed_paths"), **({"tag": tag(seed_k)} if tag(seed_k) else {})}]
    def add(lst, parent, depth, sgn, keep):
        for n in (lst or [])[:keep.get(depth, 0)]:
            i = f"n{len(nodes)}"
            k = n["k"]
            nd = {"id": i, "stage": root_stage + sgn * depth, "label": n["label"], "value": num((vol.get(k) or {}).get("volume_avg")),
                  "count": n["n"], "parent": parent}
            if n["s"] == 1 and n["n"] > 1:
                nd["note"] = "한 흐름"
            if tag(k):
                nd["tag"] = tag(k)
            if owner.get(k):
                nd["group"] = owner[k]
            nodes.append(nd)
            if depth < (post_d if sgn > 0 else pre_d):
                add(n.get("c"), i, depth + 1, sgn, keep)
    add(d["tree"].get("pre"), "n0", 1, -1, FLOW_KEEP_PRE)
    add(d["tree"].get("post"), "n0", 1, 1, FLOW_KEEP)
    marks = []
    for a in an["actions"]:
        at = next((n["id"] for key in todo_keys(d, a) for n in nodes if n.get("group") == a["id"] and kw_index(d["nodes"]).get(kw_key(n["label"])) == key), None)
        if at:
            marks.append({"node": at, "text": a["id"], "group": a["id"]})
    return {"type": "chart", "chart": "flow",
            "meta": {"title": f"«{seed_label(d)}» 앞뒤 검색 경로", "takeaway": tk.get("flow") or "선 굵기는 경로 수, 상자는 월 검색량, 꼬리표는 전년 동기 3개월 대비 증감률입니다. 실행 과제는 해당하는 검색어에 표시했습니다.",
                     "period": "경로 현재 시점 · 검색량 최근 3개월 평균 · 꼬리표 전년 동기 3개월 대비", "unit": "경로 수(개) · 월 검색량(건) · 증감률(%)",
                     "method": "조회 표본을 분석 키워드 앞 두 걸음 · 뒤 세 걸음까지 집계 · 단계별로 앞 검색어마다 경로 수 상위 검색어만 표시 · 전체 연결은 부록 표",
                     "source": "path_finder · keyword_info · keyword_info/monthly_volume 원본 응답",
                     "limits": "조회 표본 기준 · 개인 여정이 아닌 집계 순서 · 순위 기준 미만 검색어는 꼬리표 제외 · 최신 달 미완결 의심 또는 구간 이동 시 방향 반전이면 «방향 보류»"},
            "data": {"stages": stages, "value_label": "월", "value_unit": "건", "count_label": "경로", "nodes": nodes, "marks": marks}}


def todo_keys(d, a):
    idx = kw_index(d["nodes"])
    return [idx[kw_key(k)] for k in a.get("keywords") or [] if kw_key(k) in idx]


def kpis_of(F, tr, post5):
    """첫 화면 숫자 칩 — 업무 용어 라벨만(분모 · 계산식은 사실 목록 · 지표 정의로). 운영 지표(크레딧 · 근거 수)는 부록."""
    k = [("F7", "분석 키워드 월 검색량")]
    t = (tr or {}).get("rows", [{}])[0] if tr else {}
    if t.get("pct") is not None and not (t.get("below_gate") or t.get("flag") or t.get("flip")):
        k += [(f"{t['code']}D", "전년 동기 대비 검색량 증감"), (f"{t['code']}P", "전년 동기 대비 증감률")]   # 증감률은 절대 증감과 붙여서만(계약 §3-1)
    vs = [(F[f"B{j}V"]["value"], j, n["label"]) for j, n in enumerate(post5, 1) if f"B{j}V" in F]
    if vs:
        _, j, lab = max(vs)
        name = f"최대 다음 검색 «{lab}» 월 검색량"
        k.append((f"B{j}V", name if not prose_numbers(name) and len(lab) <= 14 else "최대 다음 검색 월 검색량"))
    k.append(("F20", "다음 검색 유형 수"))
    k.append(("F18", "분석 키워드 구글 검색 비중"))
    return [{"fact": f, "label": lab} for f, lab in k if F.get(f, {}).get("value") is not None][:6]


def cmd_assemble(a):
    d = load(a.run)
    an = json.loads(pathlib.Path(a.analysis).read_text(encoding="utf-8"))
    idx = ev_index(d["ev"])
    errs, warns = check_analysis(an, d, idx)
    for w in warns:
        print(f"⚠ {w}")
    if errs:
        print("✗ 해석(analysis.json)을 고친 뒤 다시 조립한다:\n" + "\n".join(f"  - {e}" for e in errs), file=sys.stderr)
        return 1
    F, s, req = facts_of(d, a.gate), d["sum"], d["req"]
    pick = lambda m: {k: v for k, v in (m or {}).items() if str(v or "").strip() and not str(v).startswith("(선택)")}
    hd, tk = pick(an.get("headings")), pick(an.get("takeaways"))      # 작성 틀의 «(선택)» 자리는 비운 것으로 본다
    tr = trend_of(d, a.gate)
    vol = {n["canonical"]: n for n in d["nodes"]}
    v_of = lambda k: num((vol.get(k) or {}).get("volume_avg"))
    period = f"현재 시점 · 조회일 {req.get('queried_at')}"
    base_meta = {"period": period, "source": "path_finder 원본 응답", "limits": "조회 표본 기준 · 집계된 검색 순서이며 사람 수가 아님"}
    ctx = pathlib.Path(__file__).resolve().parent.parent / "assets" / "context.json"
    boundary = (f"«{seed_label(d)}» 앞뒤 검색 경로를 현재 시점으로 조회했습니다. 경로 수는 조회 표본 {{{{F2}}}} 기준이며 사람 수가 아닙니다."
                + (" 조회 한도에 도달해 표본 밖 경로는 확인하지 않았습니다." if s.get("truncated") else "")
                + (f" 검색량 비교는 {tr['ref']} 기준월의 월별 검색량입니다." if tr else "") + " 구매 · 전환 여부는 이 자료로 알 수 없습니다.")

    def side_rows(side):
        return [{"q": n["label"], "n": n["n"], "s": n["s"], "v": v_of(n["k"]), "g": pct_text(fnum((vol.get(n["k"]) or {}).get("google_share"))),
                 "l": (vol.get(n["k"]) or {}).get("volume_label", ""),
                 "note": " · ".join(x for x in ("한 흐름: 순위로 읽지 않음" if n["s"] == 1 and n["n"] > 1 else "",
                                                 f"진입 줄 {{{{A{j}E}}}} · 가장 큰 줄의 경로 {{{{A{j}EN}}}}" if side == "pre" and f"A{j}E" in F else "",
                                                 "구글에서만 검색량이 잡힌 검색어" if num((vol.get(n["k"]) or {}).get("naver_avg")) == 0 else "") if x)} for j, n in enumerate((d["tree"].get(side) or [])[:10], 1)]
    vhead = "월 검색량(건 · 구글+네이버)" if req.get("gl") == "kr" else "월 검색량(건)"
    side_cols = [("q", "검색어"), ("n", "경로 수"), ("s", "흐름 수"), ("v", vhead)] + ([("g", "구글 비중")] if req.get("gl") == "kr" else []) + [("l", "검색량 라벨")]
    post = (d["tree"].get("post") or [])[:8]
    sm = an["summary"]
    post5 = (d["tree"].get("post") or [])[:5]
    bfact = lambda j, t: f"{{{{B{j}{t}}}}}" if f"B{j}{t}" in F else None
    branch_of = {r["path_id"]: next((j for j, n in enumerate(post5, 1) if n["label"] == r["branch"]), None) for r in d["reps"]}
    pre5 = (d["tree"].get("pre") or [])[:5]
    afact = lambda tag, j, t: f"{{{{{tag}{j}{t}}}}}" if f"{tag}{j}{t}" in F else None
    def demand(x):
        """할 일이 겨냥한 앞뒤 검색의 크기 — 대표 경로가 가리키는 다음 검색과, 할 일의 검색어가 상위 앞뒤 검색이면 그것도."""
        keys = set(todo_keys(d, x))
        js = sorted(({branch_of.get(pid) for pid in x.get("paths") or []} | {j for j, n in enumerate(post5, 1) if n["k"] in keys}) - {None})
        size = lambda tag, j: " · ".join(v for v in (f"검색량 {afact(tag, j, 'V')}" if afact(tag, j, "V") else "검색량 값 없음", f"경로 {afact(tag, j, 'N')}",
                                                     f"흐름 {afact(tag, j, 'S')}", f"구글 비중 {afact(tag, j, 'G')}" if afact(tag, j, "G") else "") if v)
        parts = [f"다음 검색 B{j} " + size("B", j) for j in js] + [f"앞 검색 A{j} " + size("A", j) for j, n in enumerate(pre5, 1) if n["k"] in keys]
        return " / ".join(parts) or "해당하는 앞뒤 검색 없음(경로 수 상위 다섯 밖)"
    crit_line = lambda x: " · ".join(f"{lab}: {x['criteria'][k]}" for k, lab in (("expand", "확대"), ("revise", "수정"), ("stop", "중단")))
    scale_stop = lambda x: f"확대: {x['criteria']['expand']} · 중단: {x['criteria']['stop']}"     # 렌더러가 확대 조건 (Scale) · 중단 조건 (Stop) 칸으로 나눈다
    task_items = [{"id": x["id"], "title": x["title"], "owner": f"{i}순위 · {x['owner_role']}", "keywords": x["keywords"],
                   "lines": [{"label": "수요", "html": demand(x)}, {"label": "왜", "html": x["hypothesis"], "more": True},
                             {"label": "무엇을", "html": x["deliverable"], "more": True}, {"label": "순서 이유", "html": x["rank_reason"], "more": True},
                             {"label": "판단 기준", "html": crit_line(x), "more": True}, {"label": "조정 조건", "html": x["criteria"]["revise"], "more": True}]}
                  for i, x in enumerate(an["actions"], 1)]
    first = an["actions"][0]
    lede_html = f"{an['lede']}<br><b>먼저 할 일</b> {first['id']} · {first['title']}"
    reps_by_b = {}
    for r in d["reps"]:
        if branch_of.get(r["path_id"]):
            reps_by_b.setdefault(branch_of[r["path_id"]], []).append(r["path_id"])
    got_p = {p["path_id"]: p for p in an["paths"]}
    branch_items = []
    kidx_b = kw_index(d["nodes"])
    for j, n in enumerate(post5, 1):
        size = " · ".join(v for v in (f"검색량 {bfact(j, 'V')}" if bfact(j, "V") else "검색량 값 없음 [데이터 공백]",
                                      f"경로 {bfact(j, 'N')}", f"흐름 {bfact(j, 'S')}", f"구글 비중 {bfact(j, 'G')}" if bfact(j, "G") else "") if v)
        lines = [{"label": "규모", "html": size + (" · 한 흐름이라 순위로 읽지 않음" if n["s"] == 1 and n["n"] > 1 else "")}]
        pids = reps_by_b.get(j) or []
        if pids:
            ev = sorted({e for pid in pids for e in (got_p.get(pid, {}).get("evidence") or [])})
            lines.append({"label": "근거", "html": "대표 경로 " + " · ".join(pids) + (" · 검색 결과 화면 " + " · ".join(ev) if ev else " · 검색 결과 화면 근거 없음"), "more": True})
        else:
            own = [c for e in d["ev"] if e["status"] == "ok" and kidx_b.get(kw_key(e["keyword"])) == n["k"]
                   for c in ([f"{e['code']}-AI"] if e["aio"] else []) + [f"{e['code']}-{o['position']}" for o in e["top"]]]
            lines.append({"label": "근거", "html": "대표 경로 없음 · " + ("이 검색어의 검색 결과 화면 " + " · ".join(own) if own else "앞뒤 검색어로만 읽음"), "more": True})
        branch_items.append({"id": f"B{j}", "title": an["branches"][f"B{j}"], "keywords": [n["label"]], "lines": lines})
    for it in task_items:                                  # 첫 화면은 제목 · 담당 · 검색어 칩만 — 나머지는 «자세히»
        for ln in it["lines"]:
            ln["more"] = True
    for it, x in zip(task_items, an["actions"]):          # 권고 표 칸 — 근거 · 무엇으로 잴까 · 기준값(사내) · 판단 기준
        it["why"] = x["rank_reason"]
        it["kpi"] = {"metric": x["internal_data"], "rule": scale_stop(x)}
    t1 = (tr or {}).get("rows", [{}])[0] if tr else {}
    risks = ["검색은 판매가 아닙니다. 구매 · 전환은 이 자료로 확인할 수 없습니다.",
             "조회 표본 {{F2}} 기준입니다." + (" 조회 한도에 도달해 표본 밖 경로는 미확인입니다." if s.get("truncated") else "") + " 경로 수는 사람 수가 아닙니다.",
             "검색 목적은 경로와 검색 결과 화면으로 읽은 해석(추정)입니다. 검색 결과 화면은 저장본이라 지금과 다를 수 있습니다."
             + (" 검색 결과 화면을 저장한 날은 검색어마다 다릅니다(근거 표의 화면 저장일 열)." if len({str(e.get("collected_at") or "")[:10] for e in d["ev"] if e["status"] == "ok"}) > 1 else "")]
    if t1.get("flip"):                                     # 보류 사유를 갈라 쓴다 — 방향이 바뀌는 경우와 최신 달이 덜 찬 경우는 다르다
        risks.append("분석 키워드의 전년 대비 방향은 비교하는 3개월을 한 달 앞당기면 바뀝니다. 증가 · 감소를 단정하지 않습니다.")
    if t1.get("flag"):
        risks.append("분석 키워드의 최신 달 검색량은 아직 덜 집계된 것으로 보입니다. 전년 대비 방향을 단정하지 않습니다.")
    risks += [x for x in an.get("risks") or [] if str(x).strip()]
    steps = [" → ".join(f"{x['id']} {x['title']}" for x in an["actions"])]
    if not ctx.is_file():
        steps.append("자사 · 경쟁 브랜드 목록 반영 후 자사 노출 재검토")
    questions = [q for q in an.get("next_questions") or [] if str(q.get("q") or "").strip() and not str(q.get("q")).startswith("(선택)")]
    for q in questions:                                    # 작성 틀의 «(선택)» 자리는 비운 것으로 본다
        if str(q.get("skill") or "").startswith("(선택)"):
            q.pop("skill", None); q.pop("pass", None)
    a1 = an["actions"][0]["id"]
    if t1.get("flag") or t1.get("flip"):
        how = ("월별 검색량을 재조회해 최근 3개월과 한 달 앞당긴 3개월의 전년 동기 대비 방향을 대조합니다." if t1.get("flip")
               else "월별 검색량을 재조회해 최신 달 값과 전년 동기 대비 방향을 대조합니다.")
        questions.insert(0, {"q": "**전년 대비 방향**이 비교 구간을 바꿔도 유지됩니까?", "how": how,
                             "cost": "월별 검색량은 돌아온 검색어 한 줄마다 크레딧이 누적됩니다.",
                             "branches": [{"if": "두 비교 모두 감소한 경우", "then": f"{a1} 실행 순서 유지 · 확대 조건 기준값을 최근 수준으로 재설정"},
                                          {"if": "두 비교 모두 증가한 경우", "then": f"{a1} 실행 순서와 확대 조건 유지"},
                                          {"if": "두 비교의 방향이 계속 엇갈리는 경우", "then": f"방향을 전제로 두지 않고 {a1} 실행 순서 유지"}]})
    if s.get("truncated") and not any(q.get("skill") == "trace-search-journey" for q in questions):
        top = (d["tree"].get("post") or [{}])[0].get("label")    # 경로를 찾는 일은 앞 단계 스킬(검색 앞뒤 여정)이 한다
        questions.append({"q": "표본을 늘려도 **다음 검색 상위 구성**이 유지됩니까?",
                          "how": f"검색 앞뒤 여정 스킬로 «{seed_label(d)}» 조회 한도를 늘려 경로를 재조회하고, 다음 검색 상위 다섯의 구성과 순서를 대조합니다.",
                          "cost": "검색 경로는 경로 안 고유 검색어마다 크레딧이 누적됩니다.",
                          "branches": [{"if": "상위 구성이 같은 경우", "then": f"{a1} 실행 순서 유지"},
                                       {"if": "상위 다음 검색이 바뀐 경우", "then": f"{a1} 파일럿 대상을 새 상위 다음 검색으로 교체"}],
                          "skill": "trace-search-journey",
                          "pass": [{"label": "분석 키워드", "value": seed_label(d)}, {"label": "현재 최다 경로 다음 검색", "value": top or "없음"},
                                   {"label": "조정 항목", "value": "경로 조회 한도 확대"}]})
    S = [{"kind": "summary", "title": hd["summary"],
          "blocks": [flow_chart(d, F, tr, an, tk)]
          + [{"type": "message", **m, "id": m.get("id") or f"M{k}"} for k, m in enumerate(an["messages"], 1)]
          + [{"type": "implication", "html": an["implication"]["html"], "unreviewed": an["implication"].get("unreviewed") or []},
             {"type": "tasks", "items": task_items},
             {"type": "risks", "items": risks},
             {"type": "next", "steps": steps, "questions": questions},
             {"type": "details", "summary": "핵심 발견 · 근거 · 주의할 점 · 담당별로 정할 것", "blocks":
                  [{"type": "paragraph", "html": x} for x in sm["findings"]] + [
                  {"type": "paragraph", "html": f"<b>근거</b> {sm['support']}"},
                  {"type": "paragraph", "html": f"<b>주의할 점</b> {sm['counter']}"},
                  {"type": "paragraph", "html": f"<b>담당별로 정할 것</b> {sm['decisions']}"}]}]}]
    if tr:
        rows_t = [x for x in tr["rows"]]
        tb = [{"q": x["keyword"], "b": x.get("base"), "c": x.get("cur"), "ab": x.get("abs"), "p": pct_text(x.get("pct"), True) or None,
               "x": pct_text(x.get("pct_x"), True), "y": pct_text(x.get("pct_y"), True),
               "note": "월별 검색량 없음 [데이터 공백]" if not x.get("row") else
                       "계산 불가: 비교하는 3개월에 값이 없는 달이 있거나 전년 합 0 [데이터 공백]" if x.get("pct") is None else
                       " · ".join(n for n in ("순위 기준 미만(전년 동기 3개월 합이 기준보다 작음)이라 순위로 읽지 않음" if x["below_gate"] else "",
                                              "최신 달 미완결 의심: 최신 달 제외 값으로 교차 확인" if x["flag"] else "",
                                              "최신 달이 전월보다 크게 떨어졌지만 전년 동월보다는 강해 미완결 근거가 약함" if x.get("weak_flag") else "",
                                              "3개월을 한 달 앞당기면 방향이 바뀌어 방향을 단정하지 않음" if x.get("flip") else "") if n)} for x in rows_t]
        win = f"최근 {tr['cur'][0]}~{tr['cur'][-1]} · 전년 {tr['prev'][0]}~{tr['prev'][-1]}"
        tm = {"period": win, "unit": "건 · %", "source": "keyword_info/monthly_volume 원본 응답",
              "method": "월별 검색량(구글+네이버 합)을 3개월씩 더해 비교 · 값이 빈 달이 있으면 계산 제외(0으로 채우지 않음) · «최신 달 제외»는 3개월을 한 달 앞당긴 비교 · 12개월 전년비는 최근 12개월 합과 그 전 12개월 합의 비교",
              "limits": "검색량 기준 · 월 단위 · 최신 달은 아직 집계 중일 수 있음 · 경로는 비교하지 않음(현재 시점 하나)",
              "takeaway": tk.get("trend") or "전년 동기 3개월과 최근 3개월의 검색량 합을 나란히 둡니다. 순위 기준 미만인 검색어는 순위로 읽지 않습니다."}
        B = [table("비교 기준", [("k", "항목"), ("v", "기준")], [
            {"k": "기준월", "v": f"{tr['ref']} (조회일 {tr['queried']})"},
            {"k": "비교 구간", "v": win},
            {"k": "비교 대상", "v": "검색량만 비교 · 검색 경로는 현재 시점 하나"},
            {"k": "순위 기준 (가정)", "v": "전년 동기 3개월 합이 기준 미만인 검색어는 순위 판단 제외"}]),
             {"type": "paragraph", "html": "기준월까지의 지연은 {{F14}}입니다. 순위 기준은 전년 동기 3개월 합 {{F16}}입니다."}]
        if F.get("F17", {}).get("value"):
            B.append({"type": "paragraph", "html": "비교 구간을 한 달 앞당기면 전년비 방향이 바뀌는 검색어가 {{F17}} 있습니다. 비교 구간 끝에 검색량이 많거나 적은 달이 걸린 경우일 수 있습니다. 그 검색어는 증가 · 감소를 단정하지 않습니다."})
        if F.get("F15", {}).get("value"):
            B.append({"type": "paragraph", "html": "최신 달이 아직 덜 집계된 것으로 보이는 검색어가 {{F15}} 있습니다. «최신 달 제외 전년비» 열로 교차 확인합니다."})
        if tk.get("trend"):                                # 표의 한 줄 해석은 표 위 문단으로 보인다
            B.append({"type": "paragraph", "html": tk["trend"]})
        B.append({**table("전년 동기 3개월과 최근 3개월", [("q", "검색어"), ("b", "전년 동기 3개월(건)"), ("c", "최근 3개월(건)"), ("ab", "증감(건)"),
                                                     ("p", "전년비"), ("x", "최신 달 제외 전년비"), ("y", "12개월 전년비")], tb, {**tm, "title": "전년 동기 3개월과 최근 3개월"}),
                  "columns": [{"key": "q", "label": "검색어"}, {"key": "b", "label": "전년 동기 3개월(건)", "role": "base"},
                              {"key": "c", "label": "최근 3개월(건)", "role": "compare"}, {"key": "ab", "label": "증감(건)", "role": "abs_change"},
                              {"key": "p", "label": "전년비", "role": "pct_change"}, {"key": "x", "label": "최신 달 제외 전년비", "num": True},
                              {"key": "y", "label": "12개월 전년비", "num": True}]})
        ss = tr["seed_series"]
        last12 = [shift(tr["ref"], i) for i in range(11, -1, -1)]
        if sum(1 for m in last12 if ss.get(m) is not None) >= 2:
            B.append({"type": "chart", "chart": "line", "meta": {"title": f"«{tr['rows'][0]['keyword']}» 월별 검색량: 최근 12개월과 그 전 12개월",
                      "takeaway": tk.get("seasonal") or "같은 달끼리 견줍니다. 값이 없는 달은 끊어 그립니다.",
                      "period": f"{shift(tr['ref'], 23)}~{tr['ref']}", "unit": "건", "method": "월별 검색량(구글+네이버 합) · 그 전 12개월 선은 12개월 앞 같은 달의 값",
                      "source": "keyword_info/monthly_volume 원본 응답", "limits": "월 단위 · 최신 달 미완결 가능 · 값이 없는 달은 0 이 아님"},
                      "data": {"x": last12, "series": [{"name": "최근 12개월", "values": [ss.get(m) for m in last12]},
                                                        {"name": "그 전 12개월", "values": [ss.get(shift(m, 12)) for m in last12]}],
                               "normalized": False}})
        S.append({"kind": "trend", "title": hd.get("trend") or "전년 동기와 비교 (Q5)", "fold": True, "blocks": B})
    b1 = []
    if post:
        b1.append({"type": "chart", "chart": "bar", "meta": {**base_meta, "title": "분석 키워드 바로 뒤 검색 상위",
                   "takeaway": tk.get("post") or "막대는 그 검색어가 분석 키워드 바로 뒤에 온 경로 수입니다. 흐름 수가 한 개인 항목은 순위로 읽지 않습니다.",
                   "unit": "경로 수(개)", "method": "분석 키워드 바로 뒤에 온 검색어를 표기 묶음 기준으로 집계 · 표기만 바뀐 연속 검색은 제외"},
                   "data": {"labels": [n["label"] for n in post], "values": [n["n"] for n in post], "value_unit": "개"}})
    b1.append(table("분석 키워드 바로 뒤 검색", side_cols, side_rows("post")))
    b1.append(table("분석 키워드 바로 앞 검색", side_cols, side_rows("pre")))
    lead = lambda k: [{"type": "paragraph", "html": hd[k]}] if hd.get(k) else []      # 부록 항목 이름은 짧은 명사형 · 결론 문장 헤딩은 첫 문단으로
    S.append({"kind": "structure", "title": "다음 검색 유형별 분류", "fold": True, "blocks": lead("purpose") + [
        {"type": "paragraph", "html": "카드 제목은 검색 목적의 추정입니다 [추정]. 경로 수는 사람 수가 아닙니다. 검색어 칩을 누르면 경로 맵에서 그 검색어가 선택됩니다."},
        {"type": "tasks", "items": branch_items}]})
    map_s = ({"kind": "appendix", "title": "경로 맵 사용 안내", "fold": True, "blocks": lead("map") + [      # 자료가 아닌 안내 · 부록 표 목록에 넣지 않는다
        {"type": "paragraph", "html": "왼쪽은 앞 검색, 오른쪽은 뒤 검색입니다. «질문 만들기»는 AI 를 부르지 않고 경로 데이터와 질문을 복사합니다."},
        {"type": "paragraph", "html": MAP_SLOT}]})
    S.append({"kind": "structure", "title": "분석 키워드 앞뒤 검색", "fold": True, "blocks": lead("around") + b1})
    S.append({"kind": "structure", "title": "다음 검색별 그다음 검색", "fold": True, "blocks": lead("branches") + [
        table("다음 검색별 그다음 검색", [("q", "다음 검색"), ("next", "그다음 검색(경로 수 · 흐름 수)"), ("n", "경로 수"), ("s", "흐름 수"), ("v", vhead)]
              + ([("g", "구글 비중")] if req.get("gl") == "kr" else []),
              [{"q": n["label"], "next": " · ".join(f"{c['label']}({c['n']} · {c['s']})" for c in (n.get("c") or [])[:4]) or "없음", "n": n["n"], "s": n["s"], "v": v_of(n["k"]),
                "g": pct_text(fnum((vol.get(n["k"]) or {}).get("google_share")))}
               for n in (d["tree"].get("post") or [])[:5]]),
        {"type": "paragraph", "html": "다음 검색은 위 경로 맵에서 펼쳐 봅니다. 맵은 분석 키워드에서 네 걸음까지, 단계마다 경로 수가 많은 세 개를 먼저 보여 줍니다 [가정]."}]})
    got = {p["path_id"]: p for p in an["paths"]}
    b3 = [table("대표 경로", [("id", "번호"), ("path", "경로"), ("n", "다음 검색 경로 수"), ("s", "다음 검색 흐름 수"), ("why", "고른 이유")],
                [{"id": r["path_id"], "path": r["path"].replace(" > ", " → "), "n": num(r["branch_path_count"]), "s": num(r["branch_stem_count"]), "why": r["reason"]} for r in d["reps"]])]
    for i, r in enumerate(d["reps"], 1):
        p = got[r["path_id"]]
        fact = next((f"B{j}N" for j, n in enumerate((d["tree"].get("post") or [])[:5], 1) if n["label"] == r["branch"]), "F3")
        codes = " · ".join(p.get("evidence") or []) or "근거 번호 없음"
        F[f"D{i}N"] = {"value": f"다음 검색 경로 {F[fact]['value']:,}개", "num": F[fact]["value"], "unit": "", "label": F[fact]["label"], "source": F[fact]["source"], "calc": F[fact]["calc"] + f"({fact}와 같은 값)"}
        F[f"D{i}V"] = {"value": f"화면이 저장된 검색어 {F['F9']['value']:,}개", "num": F["F9"]["value"], "unit": "", "label": F["F9"]["label"], "source": F["F9"]["source"], "calc": F["F9"]["calc"] + "(F9와 같은 값)"}
        b3.append({"type": "finding", "id": f"D{i}", "evidence": [f"D{i}N", f"D{i}V"], "observed": f"{r['path_id']}: {p['observed']} (근거 {codes})",
                   "interpretation": p["interpretation"], "alternatives": p["alternatives"], "limits": p["limits"], "actions": p.get("actions") or []})
    ev_rows = []
    names = {}
    for e in d["ev"]:
        for o in e.get("top") or []:
            names.setdefault(site_domain(o.get("url")), set()).add(o.get("site") or "")
    site = lambda o: (f"{o['site']}({site_domain(o.get('url'))})" if o.get("site") and site_domain(o.get("url")) and len(names.get(site_domain(o.get("url")), ())) > 1 else o.get("site") or "")
    for e in d["ev"]:
        day = str(e.get("collected_at") or "")[:10] or None
        if e["status"] != "ok":
            ev_rows.append({"code": e["code"], "q": e["keyword"], "day": day, "kind": "근거 없음", "site": "", "text": {"no_snapshot": "저장본 없음", "not_called": "부르지 않음"}.get(e["status"], "오류") + " [데이터 공백]"})
            continue
        ev_rows.append({"code": f"{e['code']}-AI", "q": e["keyword"], "day": day, "kind": "AI 개요", "site": "", "text": " ".join(x.strip() for x in e["aio"]).replace(" — ", " · ").replace("—", "·")[:600] if e["aio"] else "AI 개요 없음"})
        ev_rows += [{"code": f"{e['code']}-{o['position']}", "q": e["keyword"], "day": day, "kind": f"{o['position']}위", "site": site(o), "text": f"{o['title']}: {o['snippet']}".replace(" — ", " · ").replace("—", "·")[:400]} for o in e["top"]]
    b3.append({"type": "details", "summary": "근거: 검색 결과 화면(AI 개요 · 1~3위)", "blocks": [
        {"type": "paragraph", "html": "아래 AI 개요 · 검색 결과 문구는 저장된 화면에서 옮겼습니다. 그 안의 제품 설명 · 효과 · 수치는 검증하지 않았습니다. 외부에 쓰기 전에 사실 확인을 거칩니다."},
        table("검색 결과 화면 근거", [("code", "근거 번호"), ("q", "검색어"), ("day", "화면 저장일"), ("kind", "구분"), ("site", "사이트"), ("text", "내용")], ev_rows)]})
    S.append({"kind": "structure", "title": "대표 경로와 근거", "fold": True, "blocks": b3})
    acts = []
    for x in an["actions"]:
        f = [next((f"B{j}N" for j, n in enumerate((d["tree"].get("post") or [])[:5], 1)
                   if n["label"] == next((r["branch"] for r in d["reps"] if r["path_id"] == pid), None)), "F3") for pid in x.get("paths") or []] or ["F3"]
        acts.append({"type": "action", "id": x["id"], "evidence": sorted(set(f)), "hypothesis": x["hypothesis"], "deliverable": x["deliverable"],
                     "owner_role": x["owner_role"], "internal_data": x["internal_data"], "criteria": x["criteria"]})
    S.append({"kind": "action", "title": hd.get("action") or "실행 과제별 적용 대상과 확대 · 조정 · 중단 조건 (Q4)", "fold": True, "blocks": acts})
    has_ev = lambda r: any(e["status"] == "ok" for e in d["ev"] if e["keyword"] in r["path"].split(" > "))
    q3 = sum(1 for r in d["reps"] if has_ev(r))
    status = [{"id": "Q1", "q": "분석 키워드 바로 앞과 뒤에 무엇을 검색하나", "st": "답함" if d["edges"] else "미해결"},
              {"id": "Q2", "q": "뒤로 갈수록 어떤 조건이 붙어 다음 검색이 나뉘나", "st": "답함" if any(n.get("c") for n in d["tree"].get("post") or []) else "일부"},
              {"id": "Q3", "q": "다음 검색마다 무엇을 하려는 검색인가", "st": "답함" if d["reps"] and q3 == len(d["reps"]) else ("일부" if q3 else "미해결")},
              {"id": "Q4", "q": "어떤 검색어에 어떤 실행 과제를 둘 것인가", "st": "답함(검증 전 가설)"},
              {"id": "Q5", "q": "전년 동기와 비교하면 검색량이 어떻게 달라졌나",
               "st": "조회하지 않음" if not tr else ("답함(검색량만 · 경로는 현재 시점)" if any(x.get("pct") is not None for x in tr["rows"]) else "미해결(계산 불가)")}]
    S.append(map_s)
    S.append({"kind": "appendix", "title": "수치 산출 근거 · 조회 기록 · 비용", "blocks": [
        table("질문별 상태", [("id", "질문"), ("q", "내용"), ("st", "상태")], status),
        table("앞뒤 연결 전체(네 걸음까지)", [("pos", "위치"), ("d", "걸음"), ("f", "앞 검색어"), ("t", "뒤 검색어"), ("n", "경로 수"), ("s", "흐름 수")],
              [{"pos": {"pre_seed": "분석 키워드 앞", "post_seed": "분석 키워드 뒤"}[e["position"]], "d": num(e["depth"]), "f": e["from_example"], "t": e["to_example"], "n": num(e["path_count"]), "s": num(e["stem_count"])} for e in d["edges"]]),
        table("검색어와 검색량", [("q", "검색어"), ("var", "묶인 표기"), ("v", "월 검색량 하한(건)"), ("vu", "상한(건)")]
              + ([("gg", "구글(건)"), ("nv", "네이버(건)"), ("g", "구글 비중")] if req.get("gl") == "kr" else []) + [("l", "라벨"), ("p", "나온 경로 수")],
              [{"q": n["example"], "var": n["variants"], "v": num(n["volume_avg"]), "vu": num(n["volume_avg_upper"]),
                "gg": num(n.get("google_avg")), "nv": num(n.get("naver_avg")), "g": pct_text(fnum(n.get("google_share"))),
                "l": n["volume_label"], "p": num(n["paths_with_keyword"])} for n in d["nodes"]]),
        table("계산 정의", [("k", "항목"), ("v", "기준")], [
            {"k": "경로 수", "v": "두 검색어가 그 순서로 이어진 서로 다른 경로의 수"},
            {"k": "흐름 수 (가정)", "v": "그 경로들의 앞 세 걸음이 서로 다른 가짓수"},
            {"k": "진입 줄 수", "v": "분석 키워드 직전 두 걸음이 같은 경로를 한 줄로 묶은 수 · 앞 검색의 흐름 수와 함께 봄"},
            {"k": "표기 묶음 (추정)", "v": "대소문자 · 띄어쓰기 · 치환 규칙을 맞춘 같은 검색어 · 검색량은 하한(최댓값)과 상한(합)을 함께 표시"},
            {"k": "월 검색량", "v": "응답이 주는 최근 3개월 평균" + (" · 구글과 네이버 검색량의 합" if req.get("gl") == "kr" else "")},
            {"k": "구글 비중", "v": "구글 검색량 ÷ (구글 검색량 + 네이버 검색량)"},
            {"k": "검색 목적 · 실행 과제 (추정)", "v": "경로와 검색 결과 화면을 읽은 해석"}])]})
    th = an["thesis"] if isinstance(an["thesis"], dict) else {"text": an["thesis"]}
    th = {k: v for k, v in th.items() if k in ("text", "tag", "points") and v and not str(v).startswith("(선택)")}
    if isinstance(th.get("points"), list):
        th["points"] = [x for x in th["points"] if not str(x).startswith("(선택)")] or None
    th = {k: v for k, v in th.items() if v}
    ex_in = an.get("exec_summary") or {}
    clean = lambda xs: [x for x in xs or [] if str(x).strip() and not str(x).startswith("(선택)")]
    a0 = an["actions"][0]
    exec_summary = {"situation": clean(ex_in.get("situation")),
                    "action": clean(ex_in.get("action")) or [f"{a0['id']} {a0['title']}", f"1순위 · 담당 {a0['owner_role']} (제안)",
                                                             f"확대 기준: {a0['criteria']['expand']}"],
                    "risks": clean(ex_in.get("risks")) or [
                        "조회 표본 {{F2}} 기준" + (", 표본 외 경로 미확인" if s.get("truncated") else "") + ", 경로 수는 사람 수 아님",
                        "검색 목적은 경로 · 검색 결과 화면 기반 해석(추정), 구매 · 전환 미확인",
                        ("분석 키워드 전년 대비 방향 미확정(비교 구간 이동 시 반전)" if t1.get("flip") else
                         "분석 키워드 최신 달 미집계 가능성, 전년 대비 방향 보류" if t1.get("flag") else
                         "검색 결과 화면은 저장본 기준, 현재 화면과 차이 가능")]}
    shown_t = lambda t: shown(t, F)
    st_ = str(an.get("slide_title") or "").strip()
    st_ = "" if st_.startswith("(선택)") else st_
    slide_title = st_ or (th["text"] if len(shown_t(th["text"])) <= LIMIT["slide_title"] else f"«{seed_label(d)}» 검색 경로의 검색 목적과 실행 과제")
    focus = [k_ for k_ in a0.get("keywords") or [] if k_ != seed_label(d)][:2]       # 우선 실행 과제가 겨냥한 검색어를 강조한다
    report = {"meta": {"title": f"{'검색 맥락' if req.get('lang', 'kr') == 'kr' else 'Search Context'}: {seed_label(d)}", "subtitle": " · ".join(x for x in (str(req.get("gl")), "현재 시점", a.subtitle_note, f"조회일 {req.get('queried_at')}") if x), "skill": "read-search-context",
                       "version": a.version, "layout": "consulting", "slide_title": slide_title, **({"focus": focus} if focus else {})},
              "thesis": th, "exec_summary": exec_summary, "kpis": kpis_of(F, tr, post5),
              "support": an.get("support") or [],
              "boundary": boundary, "lede_html": lede_html,
              "scope": {"collected_at": f"{req.get('queried_at')} (검색 결과 화면 저장일은 근거 표에 별도 표기)", "latest_month": tr["ref"] if tr else "확인 불가(월별 검색량 미조회 · 최근 3개월 평균만 사용)", "gl": req.get("gl"),
                        "selection": f"«{seed_label(d)}» 1개" + (f"(입력 표기 «{s.get('seed')}»)" if s.get("seed") and s.get("seed") != seed_label(d) else "")
                                     + " · 검색 경로 현재 시점 · " + ("회사 맥락 적용" if ctx.is_file() else "회사 맥락 미설정(범용 분석)"),
                        "missing": f"검색량 없는 검색어 묶음 {s.get('volume_missing')}개 · 검색 결과 화면 없는 검색어 {F['F11']['value']}개",
                        "excluded": f"표기만 다른 연속 검색 {s.get('variant_loops')}건 · 분석 키워드를 거치지 않는 경로 {s.get('off_seed_paths')}개",
                        "windows": ({"전년 동기 3개월": f"{tr['prev'][0]}~{tr['prev'][-1]}", "최근 3개월": f"{tr['cur'][0]}~{tr['cur'][-1]}", "검색 경로": "현재 시점"}
                                    if tr else {"검색 경로": "현재 시점", "비교": "없음"})},
              "facts": F,
              "provenance": {"calls": [{k: (plain(c.get(k)) if k in ("step", "purpose", "params") else c.get(k)) for k in ("id", "step", "at", "tool", "params", "purpose", "returned", "cost", "raw", "status")} for c in d["calls"]],
                             "estimate": req.get("estimate"), "currency": "크레딧",
                             **({"monthly_used": m} if (m := next((c.get("monthly_used") for c in reversed(d["calls"]) if c.get("monthly_used")), None)) else {})},
              "sections": S}
    kidx = kw_index(d["nodes"])
    todo = [{"id": x["id"], "title": x["title"], "owner_role": x["owner_role"], "keywords": x["keywords"],
             "keys": [kidx[kw_key(k)] for k in x["keywords"]]} for x in an["actions"]]
    (d["run"] / "out" / "todo.json").write_text(json.dumps(todo, ensure_ascii=False, indent=1), encoding="utf-8")
    out = pathlib.Path(a.out)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report.json → {out} · 사실 {len(F)}개 · 발견 카드 {len(d['reps'])}개 · 실행 카드 {len(acts)}개 · 호출 {len(d['calls'])}건")
    print(f"다음: python3 scripts/render_report.py {out} -o {out.with_suffix('.html')}")
    print(f"그다음: python3 scripts/build_map.py --run {a.run} -o {d['run'] / 'context_map.html'} --embed {out.with_suffix('.html')}")
    return 0


def main():
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    s = ap.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("brief"); x.add_argument("--run", required=True); x.add_argument("--gate", type=int, default=GATE_DEFAULT)
    x = s.add_parser("assemble"); x.add_argument("--run", required=True); x.add_argument("--analysis", required=True)
    x.add_argument("-o", "--out", required=True); x.add_argument("--version", default=skill_version())
    x.add_argument("--gate", type=int, default=GATE_DEFAULT, help="trend_yoy.py --gate 와 같은 값")
    x.add_argument("--subtitle-note", default="", help="부제에 넣을 표시(예: 실측 예시)")
    a = ap.parse_args()
    return cmd_brief(a) if a.cmd == "brief" else cmd_assemble(a)


if __name__ == "__main__":
    sys.exit(main())
