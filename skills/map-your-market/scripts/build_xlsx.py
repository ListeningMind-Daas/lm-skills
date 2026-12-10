#!/usr/bin/env python3
"""Build the keyword-classification workbook. Keyword lists only: no summary tables, no rankings, no picks.
Every collected keyword is written: the build stops (no file) if any sheet holds fewer keywords than it should.

usage: build_xlsx.py <run> [--lang kr] --out <폴더 또는 file.xlsx>
reads  <run>/work/classified.json, <run>/curate/taxonomy.json, labels/<lang>.json

Sheets
  TOC                         links to every sheet + how to read
  non-brand                   one sheet: subcategory -> need -> group -> keywords            (collapsible outline)
  brand                       one sheet: subcategory -> brand -> need -> group -> keywords   (collapsible outline)
  <subcategory>|by need       need group -> group -> brand group -> keywords                 (collapsible outline)
  excluded keywords           with reason
  classification rules        the taxonomy the code applied
  all keywords                flat list with autofilter
Order: groups and keywords by 48-month volume (desc); without volume, by collection order
(intent_finder returns keywords sorted by search volume).
Links: internal links only (<hyperlink location=...> with no relationship), pointing at the sheet titles the
workbook really has. Every sheet gets a link back to the TOC. The build stops if a link names a missing sheet.
Run fix_outline.py after recalc.py: LibreOffice rewrites internal links into links to the file name on disk.
"""
import argparse, datetime, json, os, re


def company_on(T):
    """Company column: "on" / "off" as the user said at the brand stop, else auto = some company owns 2+ brands."""
    mode = T.get("company_column", "auto")
    if mode in ("on", "off"):
        return mode == "on"
    from collections import Counter
    n = Counter(m["company"] for m in T.get("makers", []) if m.get("company") and m.get("confirmed", True))
    return any(c >= 2 for c in n.values())

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink

ap = argparse.ArgumentParser()
ap.add_argument("run")
ap.add_argument("--lang", default="kr", choices=["kr"])  # 키트 화면은 한국어만(일본어 · 영어 라벨은 미룸 — CHANGELOG 2.0.0)
ap.add_argument("--out", help="folder (or a path whose folder is used); the file name is always set here")
a = ap.parse_args()
HERE = os.path.dirname(os.path.abspath(__file__))
import sys; sys.path.insert(0, HERE)
L = json.load(open(os.path.join(HERE, "..", "assets", "labels", f"keyword-dataset.{a.lang}.json"), encoding="utf-8"))
T = json.load(open(os.path.join(a.run, "curate", "taxonomy.json"), encoding="utf-8"))
# once every keyword has been sent to keyword_info and every response is saved, the volume always goes in first:
# the final file can never be built without it (vol.py parse -> classify.py run here, whatever was done before)
import glob as _g, subprocess as _sp, sys as _sys
_W = os.path.join(a.run, "work")
_kw = json.load(open(os.path.join(_W, "keywords.json"), encoding="utf-8")) if os.path.exists(os.path.join(_W, "keywords.json")) else []
if _kw and os.path.exists(os.path.join(_W, "classified.json")):  # excluded keywords get no volume
    _ex = {r["kw"] for r in json.load(open(os.path.join(_W, "classified.json"), encoding="utf-8"))["rows"] if r.get("excluded")}
    _kw = [x for x in _kw if x["kw"] not in _ex]
_req = set()
for _f in _g.glob(os.path.join(_W, "batch_*.json")):
    _req |= set(json.load(open(_f, encoding="utf-8")))
_nb, _nv = len(_g.glob(os.path.join(_W, "batch_*.json"))), len(_g.glob(os.path.join(a.run, "data", "vol_*.json")))
import unicodedata as _ud
_n = lambda k: re.sub(r"\s+", " ", _ud.normalize("NFKC", str(k or "")).lower()).strip()
_qf = set()  # keywords whose monthly volume came with a Query Finder file (not sent to keyword_info)
for _f in _g.glob(os.path.join(a.run, "data", "qfvol_*.json")):
    _qf |= {_n(k) for k in json.load(open(_f, encoding="utf-8")).get("vol", {})}
if _kw and (_nb or _qf) and _nv >= _nb and all(x["kw"] in _req or _n(x["kw"]) in _qf for x in _kw):
    for _cmd in (["vol.py", "parse", a.run], ["classify.py", a.run]):
        _r = _sp.run([_sys.executable, os.path.join(HERE, _cmd[0])] + _cmd[1:], capture_output=True, text=True)
        if _r.returncode:
            raise SystemExit(f"STOP: {_cmd[0]} failed before building the final file:\n{_r.stdout}{_r.stderr}")
C = json.load(open(os.path.join(a.run, "work", "classified.json"), encoding="utf-8"))
if C.get("months"):  # final file: no brand may be left on the non-brand sheet (brand_gaps.py · computed now)
    from brand_gaps import unresolved as _gaps, stop_text as _gap_text
    _left = _gaps(a.run, "final")
    if _left:
        raise SystemExit("NOT YET: " + _gap_text(a.run, "final", _left))
months, rows = C["months"], C["rows"]
if not months:
    months = []
NM = len(months)
_jl = lambda n, d=None: json.load(open(os.path.join(_W, n), encoding="utf-8")) if os.path.exists(os.path.join(_W, n)) else d
# v2 row facts from enrich.py (final file only): reference month, same-search groups, year on year
REF = _jl("refmonth.json", {}) if NM else {}
DUP = _jl("dedup.json", {}) if NM else {}
YOY = (_jl("yoy.json", {}) or {}) if NM else {}
ZERO = _jl("dict_zero.json")                       # client dictionary entries with no keyword (None = no dictionary)
_led = os.path.join(_W, "ledger.jsonl")
SPENT = sum(json.loads(l).get("cost") or 0 for l in open(_led, encoding="utf-8") if l.strip()) if os.path.exists(_led) else None
MONTH_LABELS = list(months)
if NM and REF.get("last_month_incomplete") and months[-1] == REF.get("data_ref_month"):
    MONTH_LABELS[-1] = months[-1] + L["incomplete_mark"]
SRC = lambda x: L["source_names"].get((x or {}).get("source") or "llm", "")

FONT = "Arial"
F_BASE = Font(name=FONT, size=10)
F_HEAD = Font(name=FONT, size=10, bold=True, color="FFFFFF")
F_G0 = Font(name=FONT, size=11, bold=True, color="1F2A44")
F_G1 = Font(name=FONT, size=10, bold=True, color="0F7B6C")
F_TITLE = Font(name=FONT, size=16, bold=True, color="1F2A44")
F_LINK = Font(name=FONT, size=10, color="0F7B6C", underline="single")
FILL_HEAD = PatternFill("solid", fgColor="1F2A44")
FILL_G0 = PatternFill("solid", fgColor="DCEFEA")
FILL_G1 = PatternFill("solid", fgColor="F2F4F7")

# brand / company names in the sheet language: label_kr / label_us when written, else the name itself
LBL = {"kr": "label_kr", "us": "label_us"}.get(a.lang)
maker_kr = {m["name"]: (m.get(LBL) if LBL else None) or m["name"] for m in T["makers"]}
company_kr = {c["name"]: (c.get(LBL) if LBL else None) or c["name"] for c in T.get("companies", [])}
CO = lambda x: " / ".join(company_kr.get(y, y) for y in x.split(" / ")) if x else ""
# display names: taxonomy names are written once (any language); "display": {"jp": {name: shown}} renames them per sheet language
DISP = {"シード部分一致（無関係）": L["partial_match"], "別名ではない（文脈が違う）": L["alias_reject"], **T.get("display", {}).get(a.lang, {})}
D = lambda x: DISP.get(x, x) if x else x
for r in rows:
    if r.get("brand_type") == "compare" and r.get("maker"):
        r["maker"] = " / ".join(maker_kr.get(x, x) for x in r["maker"].split(" / "))
    for k in ("need", "need_group", "need_item", "excluded", "subcategory", "model"):
        if r.get(k):
            r[k] = D(r[k])


def brand_label(r):
    if r["brand_type"] == "compare":
        return L["compare_group"]
    if not r["maker"]:
        return L["no_brand"]
    m = r["maker"]
    return maker_kr.get(m, m)


RECENT = 12  # 합계 열과 정렬 기준은 최근 12개월(데이터 기준월까지) — 48개월 전체 합은 오래된 수요가 섞인다
R0 = max(0, NM - RECENT)  # months[R0:] = 최근 12개월 (48개월보다 짧으면 받은 달 전부)


def total(r):
    """최근 12개월 합. 그 기간에 값이 있는 달이 하나도 없으면 빈칸(None) — 0 으로 쓰지 않는다(계약 T6)."""
    v = [x for x in (r["vol"] or [])[R0:] if x is not None]
    return sum(v) if v else None


def key_rows(rs):
    return sorted(rs, key=lambda r: (-(total(r) or -1), r["order"]))


def group_key(rs):
    vs = [total(r) for r in rs if total(r) is not None]
    return (-(sum(vs) if vs else -1), min(r["order"] for r in rs))


CO_ON = company_on(T)
FACETS = [f["name"] for f in T.get("facets", []) if f.get("column")]  # only axes the USER asked to see as columns
_C = L["cols"]  # 검색어 · 세부 카테고리 · 회사 · 브랜드 · 제품·라인 · 브랜드 구분 · 유형 · 세부 그룹 · 세부 항목 · 판정어 · 최근 12개월 합계
TOTAL_LABEL = _C[-1]
COLDEF = {
    "kw": (_C[0], lambda r: r["kw"], 34),
    "sub": (_C[1], lambda r: r["subcategory"], 18),
    "company": (_C[2], lambda r: CO(r.get("company")), 18),
    "brand": (_C[3], lambda r: brand_label(r) if r["maker"] or r["brand_type"] == "compare" else "", 22),
    "model": (_C[4], lambda r: r["model"] or "", 18),
    "need": (_C[6], lambda r: r["need"], 16),
    "group": (_C[7], lambda r: r.get("need_group") or "", 16),
}
if YOY.get("values"):
    COLDEF["yoy"] = (L["yoy_col"], lambda r: YOY["values"].get(r["kw"]), 12)
if DUP:
    COLDEF["dup"] = (L["dup_col"], lambda r: (DUP.get(r["kw"]) or {}).get("rep") or "", 22)
for _f in FACETS:
    COLDEF["facet:" + _f] = (D(_f), (lambda f: lambda r: D((r.get("facets") or {}).get(f, "")) if (r.get("facets") or {}).get(f) else "")(_f), 16)


def spec(*keys):
    """Columns of one sheet. Grouped sheets show their classification through the group rows, so they carry only
    what the grouping does not show; the flat all-keywords sheet carries the classification for filters / pivots."""
    return [COLDEF[k] for k in keys if k in COLDEF]


EXTRA = ["facet:" + f for f in FACETS]
SPEC_GROUPED = spec("kw", *EXTRA, "yoy")                            # non-brand · by-type sheets: keyword + volume
SPEC_BRAND = spec("kw", "sub", *EXTRA, "yoy")                       # brand sheet: + the subcategory (not in its groups)
SPEC_ALL = spec("kw", "sub", *EXTRA, *(["company"] if CO_ON else []), "brand", "model", "need", "group", "dup", "yoy")
SPEC_EXCL = spec("kw")


def ncls(sp):
    return len(sp) + (1 if NM else 0)  # classification columns + the recent-12-month total (final file only)


def ncol(sp):
    return ncls(sp) + NM


def safe_title(s):
    s = re.sub(r"[\[\]\*\?/\\:]", "", s)
    return s[:31]


def header(ws, row, sp, extra=None):
    cols = [c[0] for c in sp] + ([TOTAL_LABEL] if NM else []) + MONTH_LABELS + ([extra] if extra else [])
    for i, h in enumerate(cols, 1):
        c = ws.cell(row=row, column=i, value=h)
        c.font, c.fill = F_HEAD, FILL_HEAD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 30


def put_row(ws, row, r, level, sp, extra=None):
    for i, (h, get, _) in enumerate(sp, 1):
        c = ws.cell(row=row, column=i, value=get(r))
        c.font = F_BASE
        if h == L["yoy_col"]:
            c.number_format = "+0.0%;-0.0%;0.0%"
    first_m = ncls(sp) + 1
    if r["vol"] and NM:
        for j, v in enumerate(r["vol"]):
            c = ws.cell(row=row, column=first_m + j, value=v)
            c.font, c.number_format = F_BASE, "#,##0"
        c = ws.cell(row=row, column=ncls(sp), value=total(r))  # a number, not a formula · 값이 없으면 빈칸
        c.font, c.number_format = F_BASE, "#,##0"
    if extra is not None:
        ws.cell(row=row, column=ncol(sp) + 1, value=extra).font = F_BASE
    if level:
        ws.row_dimensions[row].outline_level = level


def group_row(ws, row, text, level, sp):
    c = ws.cell(row=row, column=1, value=text)
    c.font = F_G0 if level == 0 else F_G1
    fill = FILL_G0 if level == 0 else FILL_G1
    for i in range(1, ncol(sp) + 1):
        ws.cell(row=row, column=i).fill = fill
    if level:
        ws.row_dimensions[row].outline_level = level


def widths(ws, sp, extra=False):
    w = [c[2] for c in sp] + ([12] if NM else []) + [9] * NM + ([24] if extra else [])
    for i, x in enumerate(w, 1):
        ws.column_dimensions[get_column_letter(i)].width = x


LINKS = []  # (cell, target sheet title) - checked against the real sheet titles before saving


def link(cell, title):
    """Internal link: location only, no external target, so it works whatever the file is called."""
    cell.hyperlink = Hyperlink(ref=cell.coordinate, location="'" + title.replace("'", "''") + "'!A1")
    cell.font = F_LINK
    LINKS.append((cell, title))


def back_to_toc(ws):
    link(ws.cell(row=1, column=3, value=L["back_to_toc"]), toc.title)


def nested_sheet(wb, name, rs, levels, orders=None, sp=None):
    sp = sp or SPEC_GROUPED
    """levels = [key_fn, ...]: outer -> inner groups, then keyword rows. Returns (keywords written, sheet title).
    orders = {depth: key_fn(group label)} for a fixed group order (subcategories: taxonomy order); other depths go
    largest first. A group's title row gets the sums of its keywords as numbers - only in the final file (with volume)."""
    ws = wb.create_sheet(safe_title(name))
    ws.sheet_properties.outlinePr.summaryBelow = False
    ws.cell(row=1, column=1, value=name).font = F_TITLE
    back_to_toc(ws)
    header(ws, 2, sp)
    ws.freeze_panes = "B3"
    widths(ws, sp)
    state = {"row": 3, "n": 0}

    def walk(items, depth):
        if depth == len(levels):
            for r in key_rows(items):
                put_row(ws, state["row"], r, depth, sp)
                state["row"] += 1
                state["n"] += 1
            return
        groups = {}
        for r in items:
            groups.setdefault(levels[depth](r), []).append(r)
        # largest first; the multi-brand comparison group always comes last
        fixed = (orders or {}).get(depth)
        sk = (lambda kv: fixed(kv[0])) if fixed else \
             (lambda kv: (kv[0].strip() == L["compare_group"], group_key(kv[1])))
        for gk, grs in sorted(groups.items(), key=sk):
            top = state["row"]
            group_row(ws, top, "    " * depth + gk, depth, sp)
            state["row"] += 1
            walk(grs, depth + 1)
            if NM and grs:  # the group's totals, written as numbers (every viewer shows them, no recalculation needed)
                # the same search spelled two ways (identical 48-month series) is counted once: its representative
                inside = {r["kw"] for r in grs}
                cnt = [r for r in grs if (DUP.get(r["kw"]) or {}).get("rep") not in inside]
                # 값이 있는 검색어만 더한다. 그 달에 값이 있는 검색어가 하나도 없으면 빈칸(계약 T6)
                col = [[r["vol"][j] for r in cnt if r["vol"] and r["vol"][j] is not None] for j in range(NM)]
                months_sum = [sum(c) if c else None for c in col]
                known = [x for x in months_sum[R0:] if x is not None]  # 합계 열 = 최근 12개월
                vals = [sum(known) if known else None] + months_sum
                for k, v in enumerate(vals):
                    c = ws.cell(row=top, column=ncls(sp) + k, value=v)
                    c.font, c.number_format = (F_G0 if depth == 0 else F_G1), "#,##0"

    walk(rs, 0)
    if state["n"] != len(rs):
        raise SystemExit(f"COMPLETENESS FAILED in {name}: {len(rs)} keywords, {state['n']} written")
    return state["n"], ws.title


kept = [r for r in rows if not r["excluded"]]
excl = [r for r in rows if r["excluded"]]
sub_order = [D(s["name"]) for s in T["subcategories"]] + ([D(T["subcategory_multi"])] if T.get("subcategory_multi") else []) + [D(T["fallback_subcategory"])]
present = [s for s in sub_order if any(r["subcategory"] == s for r in kept)]

wb = Workbook()
toc = wb.active
toc.title = safe_title(L["toc"])
links = []
bkey = lambda r: brand_label(r)
grp = lambda r: r.get("need_group") or L["no_group"]
# non-brand keywords: one sheet, right after the TOC - subcategory -> type -> group
nb_rows = [r for r in kept if r["brand_type"] == "category"]
sub_rank = lambda name: sub_order.index(name) if name in sub_order else len(sub_order)  # taxonomy order, "… 全般" last
written_nb, nb_title = nested_sheet(wb, L["nonbrand"], nb_rows,
                                    [lambda r: r["subcategory"], lambda r: r["need"], grp],
                                    {0: sub_rank}) if nb_rows else (0, None)
# brand keywords (one brand or a multi-brand comparison): one sheet - brand -> product line -> type -> group
# (the subcategory stays a column for filtering)
br_rows = [r for r in kept if r["brand_type"] != "category"]
lkey = lambda r: r["model"] or L["no_line"]
written_br, br_title = nested_sheet(wb, L["brand_sheet"], br_rows,
                                    [bkey, lkey, lambda r: r["need"], grp], sp=SPEC_BRAND) if br_rows else (0, None)
written_need = 0
for s in present:
    rs = [r for r in kept if r["subcategory"] == s]
    n, title = nested_sheet(wb, f"{s}｜{L['by_need']}", rs, [lambda r: r["need"], grp, bkey])
    written_need += n
    links.append((s, title, n))

# excluded
ws = wb.create_sheet(safe_title(L["excluded"]))
ws.cell(row=1, column=1, value=L["excluded"]).font = F_TITLE
back_to_toc(ws)
# no volume for excluded keywords: keyword and reason only
for i, h in enumerate([c[0] for c in SPEC_EXCL] + [L["excl_col"]], 1):
    c = ws.cell(row=2, column=i, value=h)
    c.font, c.fill = F_HEAD, FILL_HEAD
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
ws.row_dimensions[2].height = 30
for i, x in enumerate([c[2] for c in SPEC_EXCL] + [30], 1):
    ws.column_dimensions[get_column_letter(i)].width = x
ws.freeze_panes = "B3"
for i, r in enumerate(sorted(excl, key=lambda r: r["order"]), 3):
    for j, (_, get, _) in enumerate(SPEC_EXCL, 1):
        ws.cell(row=i, column=j, value=get(r)).font = F_BASE
    ws.cell(row=i, column=len(SPEC_EXCL) + 1, value=r["excluded"]).font = F_BASE

# rules
ws = wb.create_sheet(safe_title(L["rules"]))
ws.cell(row=1, column=1, value=L["rules"]).font = F_TITLE
back_to_toc(ws)
row = 3
ws.cell(row=row, column=1, value=L["rules_order_title"]).font = F_G0; row += 1
for t in L["rules_order"][:2] + ([L["rules_company"]] if CO_ON else []) + L["rules_order"][2:]:
    ws.cell(row=row, column=1, value=t.format(fallback_sub=D(T["fallback_subcategory"]), fallback_need=D(T["fallback_need"]))).font = F_BASE; row += 1
row += 1


def table(hdr, data):
    global row
    for i, h in enumerate(hdr, 1):
        c = ws.cell(row=row, column=i, value=h); c.font, c.fill = F_HEAD, FILL_HEAD
    row += 1
    for d in data:
        for i, v in enumerate(d, 1):
            ws.cell(row=row, column=i, value=v).font = F_BASE
        row += 1
    row += 1


if T.get("subcategory_axis"):
    ws.cell(row=row, column=1, value=L.get("rules_axis", "Subcategory axis") + ": " + D(T["subcategory_axis"])).font = F_BASE; row += 1
table(L["rules_sub"] + [L["source_col"]], [(D(s["name"]) + (" " + L.get("adjacent_mark", "(adjacent)") if s.get("adjacent") else ""), " / ".join(s["patterns"]), SRC(s)) for s in T["subcategories"]] + ([(D(T["subcategory_multi"]), "2+", "")] if T.get("subcategory_multi") else []) + [(D(T["fallback_subcategory"]), "-", "")])
for f in [f for f in T.get("facets", []) if f.get("column")]:
    table([D(f["name"]), L["rules_sub"][1]], [(D(v["name"]), " / ".join(v["patterns"])) for v in f["values"]])
ndata = []
for n in T["needs"]:
    if "groups" not in n:
        ndata.append((D(n["name"]), "", "", " / ".join(n["patterns"])))
        continue
    for g in n["groups"]:
        for it in g.get("items", [{"name": "", "patterns": g.get("patterns", [])}]):
            ndata.append((D(n["name"]), D(g["name"]), D(it["name"]), " / ".join(it["patterns"])))
table(L["rules_need"], ndata + [(D(T["fallback_need"]), "", "", "-")])
bdata = []
for m in T["makers"]:
    lab = maker_kr.get(m["name"], m["name"])
    flag = L["yes"] if m.get("confirmed", True) else L["no"]
    co = (CO(m.get("company")),) if CO_ON else ()
    if not m.get("models"):
        bdata.append(co + (lab, " / ".join(m["aliases"]), "", "", "", flag, SRC(m)))
    for j, md in enumerate(m.get("models", [])):
        bdata.append(((co[0] if j == 0 else "",) if CO_ON else ()) + (lab if j == 0 else "", " / ".join(m["aliases"]) if j == 0 else "", D(md["name"]),
                      " / ".join(md["aliases"]), D(md.get("subcategory") or T["fallback_subcategory"]), flag if j == 0 else "", SRC(md)))
table((L["rules_brand"] if CO_ON else [h for h in L["rules_brand"] if h != L["company_col"]]) + [L["source_col"]], bdata)
_sc = T.get("scope") or {}
_scope_row = [(D(_sc.get("reason", "범위 밖 (카테고리 맥락 없음)")), "NOT ( " + " / ".join(
    (_sc.get("category_patterns") or []) + (_sc.get("context_patterns") or []) +
    [D(x) for x in (_sc.get("context_facets") or []) + (_sc.get("context_needs") or [])]) + " )")] if _sc else []
table(L["rules_excl"] + [L["source_col"]], [(D(e["reason"]), " / ".join(e["patterns"]), SRC(e)) for e in T.get("exclude", [])] + _scope_row)
if ZERO is not None:  # a check of the client's dictionary: its entries that no collected keyword holds
    ws.cell(row=row, column=1, value=L["dict_zero_title"]).font = F_G0; row += 1
    table(L["dict_zero_head"], [(L["dict_kind"].get(z["kind"], z["kind"]), D(z["name"])) for z in ZERO] or [(L["dict_zero_none"], "")])
for i, w in enumerate([22, 22, 40, 22, 60, 22, 22], 1):
    ws.column_dimensions[get_column_letter(i)].width = w

# all keywords
ws = wb.create_sheet(safe_title(L["all"]))
ws.cell(row=1, column=1, value=L["all"]).font = F_TITLE
back_to_toc(ws)
header(ws, 2, SPEC_ALL); widths(ws, SPEC_ALL); ws.freeze_panes = "B3"
srt = sorted(kept, key=lambda r: (sub_order.index(r["subcategory"]), -(total(r) or -1), r["order"]))
for i, r in enumerate(srt, 3):
    put_row(ws, i, r, 0, SPEC_ALL)
ws.auto_filter.ref = f"A2:{get_column_letter(ncol(SPEC_ALL))}{len(srt) + 2}"

# completeness: every collected keyword is in exactly one place, nothing dropped
total = len(rows)
if (len(srt) != len(kept) or written_br + written_nb != len(kept) or written_need != len(kept)
        or len(kept) + len(excl) != total):
    raise SystemExit(f"COMPLETENESS FAILED: collected {total}, brand sheet {written_br} + non-brand {written_nb}, "
                     f"type sheets {written_need}, all {len(srt)}, excluded {len(excl)}")
kw_path = os.path.join(a.run, "work", "keywords.json")
if os.path.exists(kw_path) and len(json.load(open(kw_path, encoding="utf-8"))) != total:
    raise SystemExit("COMPLETENESS FAILED: classified.json is older than keywords.json - run classify.py again")

# TOC
toc.cell(row=1, column=1, value=L["toc_title"].format(seed=T.get("seed", ""))).font = F_TITLE
meta = ([(L["meta_input"], T["input"])] if T.get("input") and T.get("input") != T.get("seed") else []) + \
       [(L["meta_seed"], T.get("seed", "")), (L["meta_market"], T.get("market", "")),
        (L["meta_period"], f"{months[0]} ~ {months[-1]}" if months else "-"),
        *([(L["meta_refmonth"], L["refmonth_line"].format(ref=REF["data_ref_month"]) + (L["refmonth_incomplete"] if REF.get("last_month_incomplete") else ""))] if REF.get("data_ref_month") else []),
        (L["meta_made"], datetime.date.today().isoformat()), (L["meta_source"], L["source_text"].format(engine=L["engine"].get(T.get("market", ""), ""))
                             + (L.get("source_qf", "") if _g.glob(os.path.join(a.run, "data", "qfvol_*.json")) else ""))] + \
       ([(L["meta_dict"], (T.get("client_dict") or {}).get("file") or "-")] if ZERO is not None else []) + \
       ([(L["meta_credits"], f"{SPENT:,}")] if SPENT is not None else [])
row = 3
for k, v in meta:
    toc.cell(row=row, column=1, value=k).font = Font(name=FONT, size=10, bold=True)
    toc.cell(row=row, column=2, value=v).font = F_BASE
    row += 1
toc.cell(row=row, column=1, value=L["integrity"].format(total=total, kept=len(kept), excl=len(excl))).font = Font(name=FONT, size=10, bold=True, color="0F7B6C")
row += 2
toc.cell(row=row, column=1, value=L["how_title"]).font = F_G0; row += 1
_how = list(L["how"])
if NM:
    _how.append(L["total_note"].format(n=NM - R0, span=f"{months[R0]}~{months[-1]}"))
if YOY.get("window"):
    _how.append(L["yoy_note"].format(cur=f"{YOY['window'][0]}~{YOY['window'][-1]}", prev=f"{YOY['prev_window'][0]}~{YOY['prev_window'][-1]}"))
if DUP:
    _how.append(L["dup_note"])
for t in _how:
    toc.cell(row=row, column=1, value=t).font = F_BASE; row += 1
row += 1


def toc_head(heads):
    global row
    for i, h in enumerate(heads, 1):
        c = toc.cell(row=row, column=i, value=h); c.font, c.fill = F_HEAD, FILL_HEAD
    row += 1


toc_head(L["toc_head"])  # sheet · keywords
for title, n in ((nb_title, written_nb), (br_title, written_br)):
    if title:
        link(toc.cell(row=row, column=1, value=title), title)
        toc.cell(row=row, column=2, value=L["kw_count"].format(n=n)).font = F_BASE
        row += 1
row += 1
toc_head(L["toc_head_sub"])  # subcategory · type sheet · keywords
for s, title, n in links:
    toc.cell(row=row, column=1, value=s).font = F_BASE
    link(toc.cell(row=row, column=2, value=title), title)
    toc.cell(row=row, column=3, value=L["kw_count"].format(n=n)).font = F_BASE
    row += 1
row += 1
toc_head(L["toc_head_more"])  # excluded · rules · all keywords, each with what it holds
for n, cnt, desc in ((L["excluded"], len(excl), L["desc_excluded"]), (L["rules"], None, L["desc_rules"]), (L["all"], len(kept), L["desc_all"])):
    link(toc.cell(row=row, column=1, value=n), safe_title(n))
    toc.cell(row=row, column=2, value=L["kw_count"].format(n=cnt) if cnt is not None else "").font = F_BASE
    toc.cell(row=row, column=3, value=desc.format(seed=T.get("seed", ""))).font = F_BASE
    row += 1

# every link must name a sheet that exists (a truncated or renamed title would send the reader elsewhere)
bad = [(c.parent.title, c.coordinate, t) for c, t in LINKS if t not in wb.sheetnames]
if bad:
    raise SystemExit(f"LINK CHECK FAILED: {bad[:5]}")
toc.column_dimensions["A"].width = 30
toc.column_dimensions["B"].width = 34
toc.column_dimensions["C"].width = 60

# the file name is fixed (labels file_name): <seed>_<dataset name>[_before volume].xlsx - never chosen by hand
_seed = re.sub(r'[\\/:*?"<>|\s]+', "_", str(T.get("seed", "seed"))).strip("_") or "seed"
_pre = any(r.get("vol_status") == "not_requested" for r in kept)
_name = L["file_name"].format(seed=_seed, suffix=L["file_preview"] if _pre else "")
_dir = (a.out if a.out and not a.out.lower().endswith(".xlsx") else os.path.dirname(a.out or "")) or os.path.join(a.run, "out")
os.makedirs(_dir, exist_ok=True)
out = os.path.join(_dir, _name)
wb.save(out)
print(out, f"sheets {len(wb.sheetnames)} | kept {len(kept)} | excluded {len(excl)} | subcategories {len(present)}")
