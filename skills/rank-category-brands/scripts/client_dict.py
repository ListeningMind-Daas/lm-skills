#!/usr/bin/env python3
# shared-asset: lm-skills/shared — 이 파일은 사본이다. 고칠 때는 정본을 고치고 재배포할 것.
"""회사 분류 사전 자리 — 회사가 가진 사전(엑셀 · CSV · JSON)을 스킬의 분류 사전에 넣는다.

    import  회사 사전 파일 → client_dict.json (정규화 · 검사)
    apply   client_dict.json → 스킬 사전에 합친다. 같은 항목은 회사 사전을 따르고, 항목마다 출처(회사 · 스킬)를 남긴다
    stamp   report.json 의 데이터 범위에 «분류 사전» 줄을 적는다(어느 회사 사전 · 회사 항목 수 · 스킬 기본 항목 수)

    python3 scripts/client_dict.py import 회사사전.xlsx -o client_dict.json
    python3 scripts/client_dict.py apply client_dict.json --into themes.json -o themes.json
    python3 scripts/client_dict.py apply client_dict.json --into context.json --target context -o context.json
    python3 scripts/client_dict.py apply client_dict.json --target rules -o rules.json
    python3 scripts/client_dict.py stamp report.json --client client_dict.json --applied themes.json

회사 사전의 모양 — 표 한 장, 머리 줄은 «구분 · 이름 · 별칭 · 메모»(영문 kind · name · aliases · note 도 받는다).
여러 값은 «;»로 나눈다. 구분은 아래 여섯 가지다.

    자사 · 경쟁 · 브랜드   이름 = 브랜드, 별칭 = 검색어에 쓰이는 다른 표기(asics;아식스코리아)
    브랜드 아님            이름 = 판매 채널 · 커뮤니티 · 비교 플랫폼(브랜드 점유에서 뺀다)
    테마                   이름 = 테마 이름, 별칭 = 그 테마로 셀 낱말(보습;촉촉)
    표기 변형              이름 = 흔들리는 표기, 별칭 = 맞출 표기 하나(런닝 → 러닝)

stdlib 전용 · API 를 부르지 않는다(0크레딧). 사전을 고치지 않는 스크립트(분류 · 집계)는 합친 파일을 그대로 읽는다.
"""
from __future__ import annotations

import argparse, csv, hashlib, io, json, pathlib, re, sys, unicodedata, zipfile
import xml.etree.ElementTree as ET

SCHEMA = "lm-client-dict/v1"
KINDS = {"자사": "ours", "경쟁": "competitors", "브랜드": "brands", "브랜드 아님": "not_brands", "테마": "themes", "표기 변형": "variants",
         "ours": "ours", "competitor": "competitors", "competitors": "competitors", "brand": "brands", "not_brand": "not_brands",
         "theme": "themes", "variant": "variants"}
HEAD = {"구분": "kind", "이름": "name", "별칭": "aliases", "메모": "note",
        "kind": "kind", "name": "name", "aliases": "aliases", "note": "note"}
SRC = "_출처"


def fail(msg, code=2):
    print(f"✗ {msg}", file=sys.stderr)
    sys.exit(code)


def split(v):
    return [x.strip() for x in re.split(r"[;\n]", str(v or "")) if x.strip()]


try:                                                     # 같은 폴더의 정본 구현(series_dedup.canon)을 쓴다
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from series_dedup import canon as _canon                # noqa: E402
except ImportError:                                      # 없으면 같은 순서의 간이 구현
    _canon = None


def canon(s, rules=None):
    """NFKC · 소문자 · 변형치환(공백 유지) · 공백 제거 — themes-schema 의 canonical 과 같다."""
    rules = {a: b for a, b in (rules or {}).items() if a and not a.startswith("_")}
    if _canon:
        return _canon(str(s), rules)
    s = unicodedata.normalize("NFKC", str(s)).lower()
    for a, b in rules.items():
        s = s.replace(a, b)
    return re.sub(r"\s+", "", s)


# ───────────────────────── 읽기
def read_xlsx(path):
    """첫 시트를 행 목록으로(공유 문자열 · 인라인 문자열 · 숫자)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{ns['m']}}}t")))
        sheets = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
        if not sheets:
            fail(f"엑셀에 시트가 없다: {path}")
        rows = []
        for r in ET.fromstring(z.read(sheets[0])).iter(f"{{{ns['m']}}}row"):
            cells = {}
            for c in r.findall("m:c", ns):
                col = re.sub(r"\d", "", c.get("r", ""))
                idx = 0
                for ch in col:
                    idx = idx * 26 + (ord(ch) - 64)
                t, v = c.get("t"), c.find("m:v", ns)
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(f"{{{ns['m']}}}t"))
                else:
                    val = v.text if v is not None else ""
                cells[idx - 1] = val
            if cells:
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
        return rows


def read_rows(path):
    p = pathlib.Path(path)
    if not p.is_file():
        fail(f"회사 사전 파일이 없다: {p}")
    suf = p.suffix.lower()
    if suf in (".xlsx", ".xlsm"):
        return read_xlsx(p)
    if suf in (".csv", ".tsv", ".txt"):
        text = p.read_text(encoding="utf-8-sig")
        return list(csv.reader(io.StringIO(text), delimiter="\t" if suf == ".tsv" else ","))
    if suf == ".json":
        obj = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(obj, dict) and obj.get("schema") == SCHEMA:
            return obj
        items = obj.get("rows") if isinstance(obj, dict) else obj
        if not isinstance(items, list):
            fail("JSON 회사 사전은 행 목록([{구분, 이름, 별칭}])이어야 한다")
        return [["구분", "이름", "별칭", "메모"]] + [[it.get("구분", it.get("kind", "")), it.get("이름", it.get("name", "")),
                                                  ";".join(it["aliases"]) if isinstance(it.get("aliases"), list) else it.get("별칭", it.get("aliases", "")),
                                                  it.get("메모", it.get("note", ""))] for it in items]
    fail(f"읽을 수 없는 형식 {suf} — xlsx · csv · tsv · json 만 받는다")


def normalize(rows, src_name, sha):
    if isinstance(rows, dict):
        return rows
    rows = [[str(c or "").strip() for c in r] for r in rows if any(str(c or "").strip() for c in r)]
    if not rows:
        fail("회사 사전이 비었다")
    head = [HEAD.get(h.strip()) or HEAD.get(h.strip().lower()) for h in rows[0]]
    if "kind" not in head or "name" not in head:
        fail(f"머리 줄에 «구분» · «이름» 이 있어야 한다 (지금: {rows[0]})")
    out = {"schema": SCHEMA, "file": src_name, "sha": sha, "ours": [], "competitors": [], "brands": [], "not_brands": [],
           "themes": [], "variants": {}}
    errs, owner = [], {}
    for n, r in enumerate(rows[1:], 2):
        rec = {k: (r[i] if i < len(r) else "") for i, k in enumerate(head) if k}
        kind = KINDS.get(rec.get("kind", "").strip()) or KINDS.get(rec.get("kind", "").strip().lower())
        name, al = rec.get("name", "").strip(), split(rec.get("aliases"))
        if not kind:
            errs.append(f"{n}행: 구분 «{rec.get('kind')}» 를 모른다 (자사 · 경쟁 · 브랜드 · 브랜드 아님 · 테마 · 표기 변형)")
            continue
        if not name:
            errs.append(f"{n}행: 이름이 비었다")
            continue
        if kind in ("ours", "competitors", "brands"):
            for t in [name] + al:
                c = canon(t)
                if len(c) < 2:
                    errs.append(f"{n}행: 별칭 «{t}» 가 두 글자보다 짧다 — 다른 검색어 안에서 걸린다")
                elif c in owner and owner[c] != name:
                    errs.append(f"{n}행: 표기 «{t}» 가 «{owner[c]}» 와 «{name}» 두 브랜드에 겹친다")
                owner.setdefault(c, name)
            out[kind].append({"name": name, "aliases": [a for a in al if canon(a) != canon(name)]})
        elif kind == "not_brands":
            out[kind].extend([name] + al)
        elif kind == "themes":
            if not al:
                errs.append(f"{n}행: 테마 «{name}» 의 낱말(별칭 칸)이 비었다")
                continue
            out[kind].append({"name": name, "terms": al})
        else:
            if len(al) != 1:
                errs.append(f"{n}행: 표기 변형 «{name}» 은 맞출 표기 하나(별칭 칸)가 있어야 한다")
                continue
            out[kind][name] = al[0]
    if errs:
        fail("회사 사전 오류\n  " + "\n  ".join(errs))
    return out


def load_client(path):
    obj = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    if obj.get("schema") != SCHEMA:
        fail(f"{path} 는 client_dict.json 이 아니다 — 먼저 `import` 로 만든다")
    return obj


def all_brands(cd):
    return [(k, b) for k in ("ours", "competitors", "brands") for b in cd[k]]


# ───────────────────────── 합치기
def mark(src, kind, name, who):
    src.setdefault(kind, {})[name] = who


def apply_variants(d, cd, src):
    rules = d.setdefault("rules", {}).setdefault("변형치환", {})
    for a in [k for k in rules if not k.startswith("_")]:
        mark(src, "표기 변형", a, "스킬")
    for a, b in cd["variants"].items():
        rules[a] = b
        mark(src, "표기 변형", a, "회사")
    return rules


def apply_themes(d, cd, new_first=True):
    """themes-schema 사전(themes.json · leak_dict · 브랜드 사전)에 합친다."""
    src = {}
    rules = apply_variants(d, cd, src)
    nb = {canon(x, rules) for x in cd["not_brands"]}
    # 브랜드 — 목록 · 별칭 표(brand_aliases) · 자사/경쟁 묶음(brand_sets)
    brands = [b for b in d.get("brands") or [] if canon(b, rules) not in nb]
    for b in brands:
        mark(src, "브랜드", b, "스킬")
    have = {canon(b, rules) for b in brands}
    by_alias = isinstance(d.get("brand_aliases"), dict)   # 별칭을 따로 두는 사전(브랜드 사전)은 목록에 이름만 둔다
    for _, b in all_brands(cd):
        for t in [b["name"]] + ([] if by_alias else b["aliases"]):
            if canon(t, rules) not in have:
                brands.append(t); have.add(canon(t, rules))
        mark(src, "브랜드", b["name"], "회사")
    d["brands"] = brands
    if isinstance(d.get("brand_aliases"), dict):
        for _, b in all_brands(cd):
            d["brand_aliases"][b["name"]] = list(b["aliases"])          # 같은 브랜드면 회사 별칭을 따른다
    if isinstance(d.get("brand_sets"), dict):
        bs = d["brand_sets"]
        if cd["ours"]:
            first, rest = cd["ours"][0], cd["ours"][1:]
            bs["my"] = {"name": first["name"], "aliases": first["aliases"] + [x for r in rest for x in [r["name"]] + r["aliases"]]}
        comps = {c["name"]: c for c in bs.get("competitors") or []}
        for c in cd["competitors"]:
            comps[c["name"]] = {"name": c["name"], "aliases": list(c["aliases"])}
        bs["competitors"] = list(comps.values())
    # 브랜드 아님 — 채널 테마가 있으면 그 낱말로 더한다
    for t in d.get("themes") or []:
        if t.get("class") == "channel" and cd["not_brands"]:
            words = [w for w in (t.get("pattern") or "").split("|") if w]
            for x in cd["not_brands"]:
                c = re.escape(canon(x, rules))
                if c not in words:
                    words.append(c)
            t["pattern"] = "|".join(words)
    for x in cd["not_brands"]:
        mark(src, "브랜드 아님", x, "회사")
    # 테마 — 같은 이름이면 회사 낱말로 바꾸고, 새 테마는 앞에 둔다(먼저 선언된 테마가 주 테마가 된다 · --new-themes last 면 뒤에)
    themes = d.get("themes") if isinstance(d.get("themes"), list) else []
    by = {t.get("name"): t for t in themes}
    new = []
    for ct in cd["themes"]:
        pat = "|".join(sorted({re.escape(canon(w, rules)) for w in ct["terms"]}, key=lambda s: (-len(s), s)))
        if ct["name"] in by:
            by[ct["name"]]["pattern"] = pat
        else:
            new.append({"name": ct["name"], "pattern": pat})
        mark(src, "테마", ct["name"], "회사")
    for t in themes:
        if t.get("name") not in {c["name"] for c in cd["themes"]}:
            mark(src, "테마", t.get("name"), "스킬")
    if themes or new:
        d["themes"] = new + themes if new_first else themes + new
    return src


def apply_context(d, cd):
    """맥락 파일(context.json)의 brands 에 합친다 — 이름과 별칭을 모두 적는다."""
    src = {}
    br = d.setdefault("brands", {})
    for key in ("ours", "competitors", "not_brands"):
        cur = [x for x in br.get(key) or [] if not str(x).startswith("⬜")]
        for x in cur:
            mark(src, "브랜드" if key != "not_brands" else "브랜드 아님", x, "스킬")
        add = [t for b in cd[key] for t in [b["name"]] + b["aliases"]] if key != "not_brands" else cd["not_brands"]
        names = {canon(x) for x in add}
        br[key] = add + [x for x in cur if canon(x) not in names]
        for b in (cd[key] if key != "not_brands" else []):
            mark(src, "브랜드", b["name"], "회사")
        for x in (cd["not_brands"] if key == "not_brands" else []):
            mark(src, "브랜드 아님", x, "회사")
    return src


def cmd_import(a):
    p = pathlib.Path(a.file)
    rows = read_rows(p)
    sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    cd = normalize(rows, p.name, sha)
    out = pathlib.Path(a.out)
    out.write_text(json.dumps(cd, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"회사 사전 → {out} · 자사 {len(cd['ours'])} · 경쟁 {len(cd['competitors'])} · 브랜드 {len(cd['brands'])} · "
          f"브랜드 아님 {len(cd['not_brands'])} · 테마 {len(cd['themes'])} · 표기 변형 {len(cd['variants'])}")
    return 0


def cmd_apply(a):
    cd = load_client(a.client)
    if a.target == "rules":
        d = json.loads(pathlib.Path(a.into).read_text(encoding="utf-8")) if a.into else {}
        if "변형치환" not in (d.get("rules") or {}) and d:
            d = {"rules": {"변형치환": {k: v for k, v in d.items() if not k.startswith("_")}}}
        src = {}
        apply_variants(d, cd, src)
    else:
        if not a.into:
            fail("--into 로 합칠 스킬 사전을 준다")
        d = json.loads(pathlib.Path(a.into).read_text(encoding="utf-8"))
        src = apply_context(d, cd) if a.target == "context" else apply_themes(d, cd, a.new_themes == "first")
    d[SRC] = {"회사 사전": cd["file"], "지문": cd["sha"], "항목": src,
              "_설명": "같은 항목은 회사 사전을 따른다 · 회사 = 회사 사전에서 온 항목 · 스킬 = 스킬 사전에 있던 항목"}
    pathlib.Path(a.out).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    n = {w: sum(1 for kind in src.values() for v in kind.values() if v == w) for w in ("회사", "스킬")}
    print(f"합침 → {a.out} · 회사 항목 {n['회사']} · 스킬 항목 {n['스킬']}")
    return 0


def stamp_line(cd, applied):
    n = {"회사": 0, "스킬": 0}
    for f in applied:
        src = (json.loads(pathlib.Path(f).read_text(encoding="utf-8")).get(SRC) or {}).get("항목") or {}
        for kind in src.values():
            for v in kind.values():
                n[v] = n.get(v, 0) + 1
    parts = [f"브랜드 {len(cd['ours']) + len(cd['competitors']) + len(cd['brands'])}"] + \
            [f"{lab} {len(cd[k])}" for k, lab in (("not_brands", "브랜드 아님"), ("themes", "테마"), ("variants", "표기 변형")) if cd[k]]
    return (f"회사 사전 {cd['file']}(지문 {cd['sha']}) · {' · '.join(parts)} · 같은 항목은 회사 사전을 따름"
            + (f" · 합친 사전의 회사 항목 {n['회사']} · 스킬 기본 항목 {n['스킬']}" if applied else ""))


def cmd_stamp(a):
    cd = load_client(a.client)
    p = pathlib.Path(a.report)
    r = json.loads(p.read_text(encoding="utf-8"))
    r.setdefault("scope", {})["dictionary"] = stamp_line(cd, a.applied or [])
    p.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"데이터 범위 «분류 사전» → {p}")
    return 0


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="회사 분류 사전 → 스킬 분류 사전 (0크레딧)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    x = sub.add_parser("import", help="회사 사전 파일(xlsx · csv · tsv · json) → client_dict.json")
    x.add_argument("file"); x.add_argument("-o", "--out", default="client_dict.json")
    x = sub.add_parser("apply", help="client_dict.json 을 스킬 사전에 합친다(같은 항목은 회사 사전)")
    x.add_argument("client"); x.add_argument("--into", help="스킬 사전(themes.json · leak_dict.json · 브랜드 사전 · context.json · 규칙 파일)")
    x.add_argument("--target", choices=["themes", "context", "rules"], default="themes",
                   help="themes = themes-schema 사전(기본) · context = 맥락 파일 brands · rules = 표기 변형 규칙 파일")
    x.add_argument("--new-themes", choices=["first", "last"], default="first",
                   help="회사 사전의 새 테마를 앞(주 테마 우선 · 기본) 또는 뒤(기존 묶음 번호 유지)에 둔다")
    x.add_argument("-o", "--out", required=True)
    x = sub.add_parser("stamp", help="report.json 데이터 범위에 «분류 사전» 줄을 적는다")
    x.add_argument("report"); x.add_argument("--client", required=True); x.add_argument("--applied", nargs="*", help="apply 로 합친 사전 파일")
    a = ap.parse_args()
    return {"import": cmd_import, "apply": cmd_apply, "stamp": cmd_stamp}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
