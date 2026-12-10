#!/usr/bin/env python3
"""The client's classification dictionary, merged into the LLM draft (curate/taxonomy.json). No calls.

usage:
  dict_merge.py template <out.xlsx>          write the empty template the client fills (not bundled: the skill ships text files only)
  dict_merge.py import   <run> <file>        xlsx · csv · json -> curate/client_dict.json (normalised) and the
                                             original file as is in data/client_src/ (it goes into the run zip)
  dict_merge.py merge    <run>               client entries into the taxonomy. Run after the LLM writes or changes
                                             subcategories (before say.py subcats) and makers (before say.py brands)
  dict_merge.py conflicts <run>              the open conflicts (say.py dict_conflicts shows them to the user)
  dict_merge.py resolve  <run> --keep client|union [--name NAME ...]
                                             the user's answer: keep the client's patterns only, or add the LLM's too
  dict_merge.py status   <run>               merged? open conflicts? (status.py reads it)

Rules
- The client's dictionary wins over the LLM draft. An entry with the same name keeps the client's patterns.
- Same name, and the LLM draft has patterns the client's entry does not: a conflict. Until the user answers, the
  client's patterns are used (merge never waits); `say.py dict_conflicts` asks once, `resolve` applies the answer.
- Every subcategory, brand, product line and exclusion carries "source": client | llm | knowledge
  (knowledge = the LLM added it from what it knows, not from the data; the LLM writes that mark itself).
- Client entries go straight into R2 (subcategory patterns are its seeds) and R3 (brands and lines are in the plan).
  At the subcategory and brand stops the user is asked only about entries from outside the dictionary.
- Client entries are never dropped for having no keyword (knowledge.py skips them); classify.py lists them in
  work/dict_zero.json and the Excel shows that list (a check of the client's dictionary).
- Without a client dictionary nothing here runs and the skill works as before.

client_dict.json (normalised, the json input takes the same shape):
  {"subcategories": [{"name", "patterns": [...], "display": "", "adjacent": false}],
   "brands": [{"name", "company": "", "aliases": [...], "lines": [{"name", "aliases": [...], "subcategory": ""}]}],
   "aliases": [{"target": "<subcategory | brand | brand/line>", "terms": [...]}],
   "exclude": [{"reason", "patterns": [...]}]}
"""
import argparse, csv, datetime, hashlib, json, os, re, shutil, sys

SHEETS = {  # template sheet -> (kind, columns). Headers are read in kr / jp / en.
    "subcategories": ["name", "patterns", "display", "adjacent"],
    "brands": ["name", "company", "aliases"],
    "lines": ["brand", "name", "aliases", "subcategory"],
    "aliases": ["target", "terms"],
    "exclude": ["reason", "patterns"],
}
SHEET_NAMES = {"subcategories": ("세부카테고리", "서브카테고리", "subcategories", "サブカテゴリ", "細分類"),
               "brands": ("브랜드", "brands", "ブランド"),
               "lines": ("제품라인", "제품 라인", "lines", "product lines", "製品ライン"),
               "aliases": ("별칭", "aliases", "別名"),
               "exclude": ("제외어", "exclude", "除外語")}
HEAD = {"name": ("name", "이름", "名前", "세부카테고리", "브랜드", "제품라인", "line", "brand name"),
        "patterns": ("patterns", "판정어", "키워드", "keywords", "判定語"),
        "display": ("display", "표시명", "表示名"),
        "adjacent": ("adjacent", "인접", "隣接"),
        "company": ("company", "회사", "会社"),
        "aliases": ("aliases", "별칭", "표기", "別名", "spellings"),
        "brand": ("brand", "브랜드", "ブランド"),
        "subcategory": ("subcategory", "세부카테고리", "サブカテゴリ"),
        "target": ("target", "대상", "対象"),
        "terms": ("terms", "별칭", "別名"),
        "reason": ("reason", "사유", "理由"),
        "kind": ("kind", "종류", "種類")}
SPLIT = re.compile(r"\s*[|/,、;\n]\s*")


def utf8_console():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def jl(p, d=None):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else d


def jd(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(o, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def lst(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x for x in SPLIT.split(str(v).strip()) if x]


def low(xs):
    return list(dict.fromkeys(x.lower() for x in xs))


# ───────── template ─────────

def cmd_template(a):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "안내 Guide"
    guide = [
        "고객사 분류 사전 / Client classification dictionary",
        "",
        "• 시트마다 한 줄에 한 항목을 적습니다. 여러 값은 | 로 나눕니다 (예: 캔맥주|캔 맥주|캔맥).",
        "  One entry per row. Several values are separated with | (e.g. can beer|canned beer).",
        "• 세부카테고리: 판정어(patterns)는 이 카테고리로 분류할 검색어에 들어가는 말입니다. 수집에도 그대로 씁니다.",
        "  subcategories: patterns are the words that put a keyword in it; they are also sent as collection seeds.",
        "• 브랜드 · 제품라인: 별칭(aliases)에 모든 표기(한글 · 영문 · 약칭 · 띄어쓰기)를 넣습니다.",
        "  brands · lines: aliases hold every spelling (scripts, English, abbreviations, spacing).",
        "• 별칭: 기존 항목(세부카테고리 · 브랜드 · 브랜드/라인)에 표기만 더할 때 씁니다.",
        "  aliases: extra spellings for an entry above (subcategory · brand · brand/line).",
        "• 제외어: 데이터셋에서 뺄 검색어의 판정어와 사유. 빠진 검색어도 엑셀 「제외 검색어」 시트에 남습니다.",
        "  exclude: words whose keywords leave the dataset, with the reason (they stay in the excluded sheet).",
        "• 비워 둔 시트는 쓰지 않습니다. 고객사 사전이 LLM 초안보다 우선합니다.",
        "  Empty sheets are skipped. The client dictionary wins over the LLM draft.",
    ]
    for i, t in enumerate(guide, 1):
        ws.cell(row=i, column=1, value=t).font = Font(bold=(i == 1), size=12 if i == 1 else 10)
    ws.column_dimensions["A"].width = 110
    heads = {
        "subcategories": ["세부카테고리 name", "판정어 patterns", "표시명 display", "인접 adjacent (Y/N)"],
        "brands": ["브랜드 name", "회사 company", "별칭 aliases"],
        "lines": ["브랜드 brand", "제품라인 name", "별칭 aliases", "세부카테고리 subcategory"],
        "aliases": ["대상 target", "별칭 terms"],
        "exclude": ["사유 reason", "판정어 patterns"],
    }
    examples = {
        "subcategories": ["캔맥주", "캔맥주|캔 맥주|캔맥", "", "N"],
        "brands": ["카스", "오비맥주", "카스|cass"],
        "lines": ["카스", "카스 라이트", "카스라이트|카스 라이트|cass light", "라이트 맥주"],
        "aliases": ["카스", "카쓰"],
        "exclude": ["다른 뜻 (음료 아님)", "맥주효모 탈모"],
    }
    names = {"subcategories": "세부카테고리", "brands": "브랜드", "lines": "제품라인", "aliases": "별칭", "exclude": "제외어"}
    for k, h in heads.items():
        s = wb.create_sheet(names[k])
        for j, t in enumerate(h, 1):
            c = s.cell(row=1, column=j, value=t)
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F2A44")
            s.column_dimensions[chr(64 + j)].width = 34
        for j, t in enumerate(examples[k], 1):
            s.cell(row=2, column=j, value=t).font = Font(italic=True, color="888888")
        s.cell(row=3, column=1, value="(2행은 예시 - 지우고 쓰세요 / row 2 is an example - delete it)").font = Font(color="888888", size=9)
    wb.save(a.out)
    print(f"OK template -> {a.out}")


# ───────── import ─────────

def col_map(header):
    out = {}
    for i, h in enumerate(header):
        t = str(h or "").strip().lower()
        for key, names in HEAD.items():
            if key not in out and any(n.lower() == t or t.startswith(n.lower() + " ") or t.endswith(" " + n.lower())
                                      for n in names):
                out[key] = i
                break
    return out


def rows_to(kind, rows):
    if not rows:
        return []
    cm = col_map(rows[0])
    out = []
    for r in rows[1:]:
        g = lambda k: (r[cm[k]] if k in cm and cm[k] < len(r) else None)
        if all(v in (None, "") for v in r) or str(r[0] or "").startswith("("):
            continue
        out.append({k: g(k) for k in SHEETS[kind] + ["kind"] if k in cm})
    return out


def normalise(parts):
    d = {"subcategories": [], "brands": [], "aliases": [], "exclude": []}
    for s in parts.get("subcategories", []):
        if s.get("name"):
            d["subcategories"].append({"name": str(s["name"]).strip(), "patterns": low(lst(s.get("patterns")) or [str(s["name"])]),
                                       "display": str(s.get("display") or "").strip(),
                                       "adjacent": str(s.get("adjacent") or "").strip().lower() in ("y", "yes", "true", "1", "o")})
    by = {}
    for b in parts.get("brands", []):
        if b.get("name"):
            n = str(b["name"]).strip()
            by[n] = {"name": n, "company": str(b.get("company") or "").strip(),
                     "aliases": low(lst(b.get("aliases")) or [n]), "lines": [low_line(x) for x in b.get("lines", []) if x.get("name")]}
    for ln in parts.get("lines", []):
        if ln.get("name") and ln.get("brand"):
            bn = str(ln["brand"]).strip()
            by.setdefault(bn, {"name": bn, "company": "", "aliases": low([bn]), "lines": []})["lines"].append(low_line(ln))
    d["brands"] = list(by.values())
    for x in parts.get("aliases", []):
        if x.get("target") and lst(x.get("terms")):
            d["aliases"].append({"target": str(x["target"]).strip(), "terms": low(lst(x["terms"]))})
    for e in parts.get("exclude", []):
        if lst(e.get("patterns")):
            d["exclude"].append({"reason": str(e.get("reason") or "고객사 제외어").strip(), "patterns": low(lst(e["patterns"]))})
    return d


def low_line(x):
    n = str(x["name"]).strip()
    return {"name": n, "aliases": low(lst(x.get("aliases")) or [n]), "subcategory": str(x.get("subcategory") or "").strip()}


def kit_table(path):
    """키트 공통 회사 사전(구분 · 이름 · 별칭 · 메모 표 한 장 — client_dict.py)이면 그 행을, 아니면 None.
    한 사전을 키트의 다른 스킬과 이 스킬에 같이 쓸 수 있게 한다."""
    import client_dict as kd
    try:
        rows = kd.read_rows(path)
    except SystemExit:
        return None
    if isinstance(rows, dict):
        return rows if rows.get("schema") == kd.SCHEMA else None
    head = [str(c or "").strip() for c in (rows[0] if rows else [])]
    if not ({"구분", "kind"} & set(head) and {"이름", "name"} & set(head)):
        return None
    return kd.normalize(rows, os.path.basename(path), "")


def from_kit(k):
    """키트 회사 사전 → 이 스킬의 사전. 테마 → 세부 카테고리(낱말 = 패턴) · 자사 · 경쟁 · 브랜드 → 브랜드(별칭).
    «브랜드 아님»은 not_brands 로 둔다(merge 가 그 이름의 브랜드 초안을 뺀다). «표기 변형»은 이 스킬에서 쓰지 않는다 —
    분류기가 대소문자 · 띄어쓰기 · 전각/반각을 이미 같게 보고, 낱말이 다른 변형은 브랜드 · 세부 카테고리 별칭 칸에 적는다."""
    parts = {kk: [] for kk in SHEETS}
    for t in k.get("themes", []):
        parts["subcategories"].append({"name": t["name"], "patterns": ";".join(t.get("terms") or [t["name"]])})
    for kind in ("ours", "competitors", "brands"):
        for b in k.get(kind, []):
            parts["brands"].append({"name": b["name"], "aliases": ";".join([b["name"]] + b.get("aliases", []))})
    return parts, list(k.get("not_brands", [])), len(k.get("variants", {}))


def cmd_import(a):
    ext = os.path.splitext(a.file)[1].lower()
    parts = {k: [] for k in SHEETS}
    kit = kit_table(a.file)
    not_brands, n_var = [], 0
    if kit is not None:
        parts, not_brands, n_var = from_kit(kit)
    elif ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(a.file, read_only=True, data_only=True)
        for ws in wb.worksheets:
            t = ws.title.strip().lower()
            kind = next((k for k, ns in SHEET_NAMES.items() if any(n.lower() in t for n in ns)), None)
            if kind:
                parts[kind] += rows_to(kind, [list(r) for r in ws.iter_rows(values_only=True)])
    elif ext == ".csv":
        rows = list(csv.reader(open(a.file, encoding="utf-8-sig")))
        cm = col_map(rows[0]) if rows else {}
        if "kind" not in cm:
            sys.exit("STOP: a csv dictionary needs a kind column (subcategory · brand · line · alias · exclude)")
        kinds = {"subcategory": "subcategories", "brand": "brands", "line": "lines", "alias": "aliases", "exclude": "exclude",
                 "세부카테고리": "subcategories", "브랜드": "brands", "제품라인": "lines", "별칭": "aliases", "제외어": "exclude"}
        allcols = {k: i for k, i in cm.items()}
        for r in rows[1:]:
            if not any(r):
                continue
            g = lambda k: r[allcols[k]] if k in allcols and allcols[k] < len(r) else None
            kind = kinds.get(str(g("kind") or "").strip().lower())
            if not kind:
                continue
            item = {k: g(k) for k in HEAD if k in allcols}
            if kind == "aliases" and not item.get("terms"):
                item["terms"] = item.get("aliases")
            if kind == "exclude" and not item.get("reason"):
                item["reason"] = item.get("name")
            if kind == "lines" and not item.get("brand"):
                item["brand"] = item.get("company")
            parts[kind].append(item)
    elif ext == ".json":
        j = json.load(open(a.file, encoding="utf-8"))
        parts.update({k: j.get(k, []) for k in ("subcategories", "brands", "aliases", "exclude")})
        parts["lines"] = j.get("lines", [])
    else:
        sys.exit("STOP: the dictionary is xlsx, csv or json")
    d = normalise(parts)
    d["not_brands"] = low(not_brands)
    if kit is not None:
        print(f"키트 공통 회사 사전으로 읽었다 — 테마 {len(parts['subcategories'])} · 브랜드 {len(parts['brands'])} · "
              f"브랜드 아님 {len(not_brands)}" + (f" · 표기 변형 {n_var}개는 쓰지 않음(분류기가 표기를 맞춘다)" if n_var else ""))
    d["source_file"] = os.path.basename(a.file)
    d["sha256"] = hashlib.sha256(open(a.file, "rb").read()).hexdigest()[:16]
    d["imported_at"] = datetime.date.today().isoformat()
    jd(os.path.join(a.run, "curate", "client_dict.json"), d)
    os.makedirs(os.path.join(a.run, "data", "client_src"), exist_ok=True)
    shutil.copyfile(a.file, os.path.join(a.run, "data", "client_src", os.path.basename(a.file)))
    nl = sum(len(b["lines"]) for b in d["brands"])
    print(f"OK client dictionary: subcategories {len(d['subcategories'])} · brands {len(d['brands'])} · lines {nl} · "
          f"aliases {len(d['aliases'])} · exclusions {len(d['exclude'])} -> curate/client_dict.json")
    if not any(d[k] for k in ("subcategories", "brands", "aliases", "exclude")):
        print("WARNING: nothing was read - check the sheet names and headers against the template")


# ───────── merge ─────────

def tax_path(run):
    return os.path.join(run, "curate", "taxonomy.json")


def state_path(run):
    return os.path.join(run, "work", "dict_merge.json")


def conflict(kind, name, client, llm):
    extra = [p for p in llm if p.lower() not in {c.lower() for c in client}]
    return {"kind": kind, "name": name, "client": client, "llm_only": extra} if extra else None


def merge(run):
    C = jl(os.path.join(run, "curate", "client_dict.json"))
    if not C:
        sys.exit("STOP: no curate/client_dict.json - dict_merge.py import <run> <file> first")
    T = jl(tax_path(run), {})
    st = jl(state_path(run), {"answers": {}})
    ans = st.get("answers", {})
    conflicts = []

    seen_llm = st.setdefault("llm_only", {})   # the LLM's own patterns, kept so `resolve union` can add them later

    def pick(kind, name, client, llm):
        key = f"{kind}:{name}"
        cl = {c.lower() for c in client}
        extra = list(dict.fromkeys(seen_llm.get(key, []) + [p for p in llm if p.lower() not in cl]))
        if extra:
            seen_llm[key] = extra
        if not extra or ans.get(key) == "client":
            return client
        if ans.get(key) == "union":
            return list(dict.fromkeys(client + extra))
        conflicts.append({"kind": kind, "name": name, "client": client, "llm_only": extra})
        return client

    # subcategories: client first (taxonomy order = client order, then the LLM's other values)
    subs = T.setdefault("subcategories", [])
    by = {s["name"]: s for s in subs}
    for cs in C["subcategories"]:
        s = by.get(cs["name"])
        if s:
            s["patterns"] = pick("subcategory", cs["name"], cs["patterns"], s.get("patterns", []))
        else:
            s = {"name": cs["name"], "patterns": list(cs["patterns"])}
            subs.append(s)
            by[cs["name"]] = s
        s["source"] = "client"
        s["seeds"] = list(dict.fromkeys((s.get("seeds") or []) + cs["patterns"]))[:100]
        if cs.get("adjacent"):
            s["adjacent"] = True
        if cs.get("display"):
            for lang in ("kr", "jp", "us"):
                T.setdefault("display", {}).setdefault(lang, {}).setdefault(cs["name"], cs["display"])
    cnames = [c["name"] for c in C["subcategories"]]
    T["subcategories"] = [by[n] for n in cnames] + [s for s in subs if s["name"] not in cnames]
    for s in T["subcategories"]:
        s.setdefault("source", "llm")

    # brands and lines
    makers = T.setdefault("makers", [])
    mby = {m["name"]: m for m in makers}
    for cb in C["brands"]:
        m = mby.get(cb["name"])
        if m:
            m["aliases"] = pick("brand", cb["name"], cb["aliases"], m.get("aliases", []))
        else:
            m = {"name": cb["name"], "aliases": list(cb["aliases"]), "models": []}
            makers.append(m)
            mby[cb["name"]] = m
        m["source"], m["confirmed"] = "client", True
        if cb.get("company"):
            m["company"] = cb["company"]
        lby = {x["name"]: x for x in m.setdefault("models", [])}
        for cl in cb["lines"]:
            md = lby.get(cl["name"])
            if md:
                md["aliases"] = pick("line", f"{cb['name']}/{cl['name']}", cl["aliases"], md.get("aliases", []))
            else:
                md = {"name": cl["name"], "aliases": list(cl["aliases"])}
                m["models"].append(md)
                lby[cl["name"]] = md
            md["source"] = "client"
            if cl.get("subcategory"):
                md["subcategory"] = cl["subcategory"]
    # 키트 회사 사전의 «브랜드 아님» — 그 이름(또는 별칭)의 브랜드 초안은 뺀다. 고객 사전이 직접 적은 브랜드는 남긴다
    nb = {x.lower() for x in C.get("not_brands", [])}
    if nb:
        drop = [m["name"] for m in makers if m.get("source") != "client"
                and ({m["name"].lower()} | {a.lower() for a in m.get("aliases", [])}) & nb]
        T["makers"] = makers = [m for m in makers if m["name"] not in drop]
        if drop:
            print(f"브랜드 아님으로 뺀 브랜드 초안: {', '.join(drop)}")
    for m in makers:
        m.setdefault("source", "llm")
        for md in m.get("models", []):
            md.setdefault("source", "knowledge" if m["source"] == "knowledge" else "llm")

    # extra spellings for an entry
    for al in C["aliases"]:
        t = al["target"]
        if "/" in t and t.split("/", 1)[0] in mby:
            b, l = t.split("/", 1)
            md = next((x for x in mby[b].get("models", []) if x["name"] == l), None)
            if md:
                md["aliases"] = list(dict.fromkeys(md["aliases"] + al["terms"]))
                continue
        if t in mby:
            mby[t]["aliases"] = list(dict.fromkeys(mby[t]["aliases"] + al["terms"]))
        elif t in by:
            by[t]["patterns"] = list(dict.fromkeys(by[t]["patterns"] + al["terms"]))
            by[t]["seeds"] = list(dict.fromkeys(by[t].get("seeds", []) + al["terms"]))[:100]
        elif t.lower() == str(T.get("seed", "")).lower():
            T["seed_aliases"] = list(dict.fromkeys((T.get("seed_aliases") or [T["seed"]]) + al["terms"]))
        else:
            print(f"NOTE: alias target «{t}» is not in the dictionary or the taxonomy yet - merge again after it is")

    # exclusions
    ex = T.setdefault("exclude", [])
    eby = {e["reason"]: e for e in ex}
    for ce in C["exclude"]:
        e = eby.get(ce["reason"])
        if e:
            e["patterns"] = pick("exclude", ce["reason"], ce["patterns"], e.get("patterns", []))
        else:
            e = {"reason": ce["reason"], "patterns": list(ce["patterns"])}
            ex.append(e)
        e["source"] = "client"
    for e in ex:
        e.setdefault("source", "llm")

    T["client_dict"] = {"file": C.get("source_file"), "sha256": C.get("sha256")}
    json.dump(T, open(tax_path(run), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    st.update({"merged_at": datetime.datetime.now().isoformat(timespec="seconds"), "conflicts": conflicts,
               "dict_sha": C.get("sha256"), "taxonomy_sha": sha(tax_path(run))})
    jd(state_path(run), st)
    return conflicts


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()[:16] if os.path.exists(p) else None


def missing_client_entries(run):
    """Client entries the taxonomy no longer holds (the LLM rewrote it after the merge)."""
    C, T = jl(os.path.join(run, "curate", "client_dict.json")), jl(tax_path(run), {})
    if not C:
        return []
    subs = {s["name"] for s in T.get("subcategories", [])}
    mk = {m["name"]: {x["name"] for x in m.get("models", [])} for m in T.get("makers", [])}
    miss = [f"subcategory {s['name']}" for s in C["subcategories"] if s["name"] not in subs]
    if T.get("makers"):
        for b in C["brands"]:
            if b["name"] not in mk:
                miss.append(f"brand {b['name']}")
            else:
                miss += [f"line {b['name']}/{l['name']}" for l in b["lines"] if l["name"] not in mk[b["name"]]]
    return miss


def cmd_merge(a):
    c = merge(a.run)
    print(f"OK merged the client dictionary into curate/taxonomy.json · open conflicts {len(c)}")
    if c:
        print(f"-> say.py dict_conflicts {a.run} --lang kr (ask once), then dict_merge.py resolve")


def cmd_conflicts(a):
    st = jl(state_path(a.run), {})
    print(json.dumps(st.get("conflicts", []), ensure_ascii=False, indent=1))


def cmd_resolve(a):
    st = jl(state_path(a.run), {"answers": {}})
    open_ = st.get("conflicts", [])
    names = set(a.name or [])
    for c in open_:
        if not names or c["name"] in names:
            st.setdefault("answers", {})[f"{c['kind']}:{c['name']}"] = a.keep
    jd(state_path(a.run), st)
    left = merge(a.run)
    print(f"OK resolved ({a.keep}) · open conflicts {len(left)}")


def status(run):
    """-> (needs_merge: bool, open conflicts: list, asked: bool). No client dictionary -> (False, [], True)."""
    if not os.path.exists(os.path.join(run, "curate", "client_dict.json")):
        return False, [], True
    st = jl(state_path(run), {})
    C = jl(os.path.join(run, "curate", "client_dict.json"))
    needs = not st.get("merged_at") or st.get("dict_sha") != C.get("sha256") or bool(missing_client_entries(run))
    return needs, st.get("conflicts", []), bool(st.get("asked"))


def cmd_status(a):
    n, c, asked = status(a.run)
    print(json.dumps({"needs_merge": n, "open_conflicts": len(c), "asked": asked,
                      "missing": missing_client_entries(a.run)}, ensure_ascii=False))


def main():
    utf8_console()
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("template"); p.add_argument("out")
    p = sp.add_parser("import"); p.add_argument("run"); p.add_argument("file")
    p = sp.add_parser("merge"); p.add_argument("run")
    p = sp.add_parser("conflicts"); p.add_argument("run")
    p = sp.add_parser("resolve"); p.add_argument("run"); p.add_argument("--keep", choices=["client", "union"], required=True)
    p.add_argument("--name", action="append")
    p = sp.add_parser("status"); p.add_argument("run")
    a = ap.parse_args()
    {"template": cmd_template, "import": cmd_import, "merge": cmd_merge, "conflicts": cmd_conflicts,
     "resolve": cmd_resolve, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    main()
