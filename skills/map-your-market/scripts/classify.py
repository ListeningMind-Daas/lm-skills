#!/usr/bin/env python3
"""Classify every keyword with the run's taxonomy (code applies, LLM only writes the taxonomy).

usage: classify.py <run>
reads  <run>/work/keywords.json, <run>/curate/taxonomy.json, <run>/work/volumes.json (optional)
writes <run>/work/classified.json and prints coverage

Per keyword, one value per column (1 keyword = 1 class per column):
  excluded   first matching exclude rule (reason); also keywords that came only from R3 and contain no
             maker/model name, subcategory word or seed spelling (seed_aliases, any spacing) (seed letters matched inside another word:
             gle -> google). Excluded rows go to the exclusion sheet only - never dropped.
  (scope)    with taxonomy `scope`: a kept keyword that holds no scope spelling (seed_aliases /
             scope.category_patterns), no brand / line / company, no subcategory word and no context signal
             (scope.context_patterns, the values of scope.context_facets, the judging words of scope.context_needs)
             is excluded with scope.reason - the head word was searched in another sense (metal, chemistry ...).
  maker/model  longest matching model alias wins; maker from the model, else a maker alias. A 1-3 kana alias inside
               a longer kana word counts only at the word's start or after words seen on their own (デル in モデル: no)
  company      the maker's "company" (line -> brand -> company); without a maker, a company name in the keyword
  brand_type   brand (one maker) / compare (2+ makers) / category (none)
  subcategory  explicit subcategory word (taxonomy order) > the model's subcategory > fallback; with
               `subcategory_multi`, a keyword matching 2+ axis values gets that value instead (not an overlap)
  need         need -> group -> item: first matching leaf in taxonomy order, looked for after removing the
               subcategory word and brand/model names; need_term = the matched text; else fallback
Stops without writing if the number of classified keywords differs from the number collected.
"""
import json, os, re, sys
from collections import Counter

run = sys.argv[1]
T = json.load(open(os.path.join(run, "curate", "taxonomy.json"), encoding="utf-8"))
K = json.load(open(os.path.join(run, "work", "keywords.json"), encoding="utf-8"))
vp = os.path.join(run, "work", "volumes.json")
V = json.load(open(vp, encoding="utf-8")) if os.path.exists(vp) else {"months": [], "vol": {}, "not_in_db": []}


def norm(t):
    # a separator between a letter and the digit after it is spelling noise: cx-5 = cx 5 = cx_5 = cxー5 -> cx5
    # (only letter->digit: "brand x1 automatic" and "x5 m60i" keep their spaces)
    return re.sub(r"(?<=[a-z])[\s_\-ーｰ]+(?=[0-9])", "", t.lower())


SEP_CH = r"[\s\-_.・·]"
SEP = SEP_CH + "*"


def seed_res(T):
    """The broad keyword's spellings sent in R1 (seed_aliases), matched with any separators in between:
    ノートパソコン also matches ノート パソコン. Substring match, no word boundary (suv also counts in suvs)."""
    spell = T.get("seed_aliases") or [T.get("seed", "")]
    out = []
    for a in spell:
        bare = re.sub(SEP_CH, "", norm(a))
        if bare:
            out.append(re.compile(SEP.join(re.escape(ch) for ch in bare)))
    return out


def short(a):
    return re.fullmatch(r"[a-z0-9]{1,3}", a) is not None


def alias_re(a, glue=()):
    a = norm(a)
    if short(a):  # short code: whole token (x1, gx, glc, 2008 is 4 -> handled below)
        before = r"(?<![a-z])" if a[0].isalpha() else r"(?<![a-z0-9])"
        after = r"(?![a-z0-9])" if a[-1].isdigit() else r"(?![a-z])"  # glc43 is GLC, x10 is not X1
        alts = [before + re.escape(a) + after] + [re.escape(norm(g).replace(" ", "")) + re.escape(a) + after for g in glue]  # brandx1
        return "|".join(alts)
    if re.fullmatch(r"[0-9]{4}", a):  # bare number (2008): whole token
        return r"(?<![0-9])" + a + r"(?![0-9])"
    bare = re.sub(SEP_CH, "", a)
    if bare != a and short(bare):  # c-hr: a short code once the separators are gone keeps its word boundary
        before = r"(?<![a-z])" if bare[0].isalpha() else r"(?<![a-z0-9])"
        after = r"(?![a-z0-9])" if bare[-1].isdigit() else r"(?![a-z])"
        return before + SEP.join(re.escape(ch) for ch in bare) + after  # c-hr = c hr = chr
    # separator variants between any two characters: rangerover, イ ヴォーク, sk-ii = sk ii = skii
    return SEP.join(re.escape(ch) for ch in bare)


def comp(pats):
    return [re.compile(p, re.I) for p in pats]


subcats = [(s["name"], comp(s["patterns"])) for s in T["subcategories"]]
ADJ = {s["name"] for s in T["subcategories"] if s.get("adjacent")}  # neighbouring product groups, outside the axis
# facets: other classification axes, each its own column (target user, need / concern, price band ...).
# One value per facet per keyword: the first value in taxonomy order whose pattern matches, else "".
facets = [(f["name"], [(v["name"], comp(v["patterns"])) for v in f["values"]]) for f in T.get("facets", [])]
from collections import Counter as _C
mece_pairs, mece_multi, mece_ex = _C(), 0, {}
# needs: need -> groups -> items. Each leaf = (need, group, item, compiled patterns), in priority order.
needs = []
for n in T["needs"]:
    if "groups" not in n:
        needs.append((n["name"], "", "", comp(n["patterns"])))
        continue
    for g in n["groups"]:
        if "items" in g:
            for it in g["items"]:
                needs.append((n["name"], g["name"], it["name"], comp(it["patterns"])))
        else:
            needs.append((n["name"], g["name"], "", comp(g["patterns"])))
excl = [(e["reason"], comp(e["patterns"])) for e in T.get("exclude", [])]
KANA = r"[ぁ-ゖァ-ヺー]"
KANA_CH = re.compile(KANA)
short_kana = lambda a: re.fullmatch(KANA + "{1,3}", a) is not None
makers = []
for m in T["makers"]:
    mre = [(re.compile(alias_re(a)), short_kana(a)) for a in m["aliases"]]
    latin = [a for a in m["aliases"] if re.fullmatch(r"[a-z ]+", a.lower())]
    models = []
    for md in m.get("models", []):
        models.append({
            "name": md["name"], "sub": md.get("subcategory"),
            "al": [(len(a), re.compile(alias_re(a, latin)), short_kana(a)) for a in md["aliases"]],
            "need_maker": md.get("need_maker", False),
            "not": comp(md.get("not", [])),
        })
    makers.append({"name": m["name"], "re": mre, "models": models, "confirmed": m.get("confirmed", True),
                   "company": m.get("company")})
maker_by = {m["name"]: m for m in makers}
# companies: each maker's "company" (found through its brand or line) plus "companies" with their own spellings,
# so a keyword with only the company name (<company> 化粧水) still gets its company
companies = {c["name"]: c.get("aliases") or [c["name"]] for c in T.get("companies", [])}
for m in makers:
    if m["company"]:
        companies.setdefault(m["company"], [m["company"]])
company_re = [(name, [(re.compile(alias_re(a)), False) for a in al]) for name, al in companies.items()]


# A 1-3 kana alias can sit inside another word: デル in モデル, オン in チャンピオン. Japanese is often typed without
# spaces, so the word around it is judged from the data: the alias counts when it starts the kana word
# (a kana brand written inside a longer kana word) or when what comes before it splits into words people also type on their own
# (メンズ+<brand>, スニーカー+<brand>). Otherwise (モ+デル, チャンピ+オン) it is not the brand.
runs = Counter(w for x in K for w in re.findall(KANA + "+", norm(x["kw"])))
PARTICLES = set("のとはがをにでもや")
# Before that, a Japanese dictionary (Sudachi, long units) settles words both pieces of which are real words:
# an alias inside a common noun the dictionary knows (オン in オンライン / スリップオン) is not the brand. Words the
# dictionary does not know and proper nouns fall through to the rule above.
try:
    from sudachipy import dictionary as _sd, tokenizer as _st
    _MODE = _st.Tokenizer.SplitMode.C
    _D = _sd.Dictionary(dict="core")
    _TOK = _D.tokenizer() if hasattr(_D, "tokenizer") else _D.create()  # create() is deprecated in newer sudachipy
except Exception:  # not installed: the rule above alone (SKILL.md 前提条件)
    _TOK = None
    print("NOTE: sudachipy not installed - kana words such as オンライン are judged without the dictionary")


def common_noun_around(t, i, j, memo={}):
    """The dictionary common noun that holds t[i:j] and is longer than it, or None."""
    if _TOK is None:
        return None
    if t not in memo:
        memo[t] = [(m.begin(), m.end(), m.surface()) for m in _TOK.tokenize(t, _MODE)
                   if not m.is_oov() and m.part_of_speech()[1] == "普通名詞"]
    for b, e, w in memo[t]:
        if b <= i and j <= e and (b, e) != (i, j):
            return w
    return None


def words(piece, memo={}):
    """piece splits into words people also type on their own (ビールミュージアム = ビール + ミュージアム)."""
    if piece not in memo:
        memo[piece] = piece in PARTICLES or runs.get(piece, 0) >= 2 or any(
            (piece[:i] in PARTICLES or (i >= 2 and runs.get(piece[:i], 0) >= 2)) and words(piece[i:])
            for i in range(1, len(piece)))
    return memo[piece]


def hits(r, short, t, dropped=None):
    """Spans where alias regex r counts in t (see above for 1-3 kana aliases)."""
    out = []
    for mt in r.finditer(t):
        i, j = mt.span()
        if short and common_noun_around(t, i, j):
            if dropped is not None:
                dropped.append(mt.group(0))
            continue
        if short:
            left = i
            while left > 0 and KANA_CH.match(t[left - 1]):
                left -= 1
            if left < i and not words(t[left:i]):
                if dropped is not None:
                    dropped.append(mt.group(0))
                continue
        out.append((i, j))
    return out


def blank(t, pairs):
    """Blank what the (regex, short) pairs count in t; the string keeps its length."""
    for r, short in pairs:
        for i, j in hits(r, short, t):
            t = t[:i] + " " * (j - i) + t[j:]
    return t


def first(pairs, s):
    for name, res in pairs:
        for r in res:
            mt = r.search(s)
            if mt:
                return name, mt.group(0)
    return None, None


seed_rx = seed_res(T)
SC = T.get("scope") or {}
scope_on = bool(SC)
scope_cat = comp(SC.get("category_patterns", []))
scope_ctx = comp(SC.get("context_patterns", []))
scope_fac = [res for fn, vals in facets if fn in set(SC.get("context_facets", [])) for _, res in vals]
scope_need = [res for nn, _, _, res in needs if nn in set(SC.get("context_needs", []))]
scope_reason = SC.get("reason", "범위 밖 (카테고리 맥락 없음)")
scope_left = Counter()
MULTI = T.get("subcategory_multi")
multi_n = 0
out, cnt = [], {"excluded": 0, "brand": 0, "compare": 0, "category": 0}
for x in K:
    s = norm(x["kw"])
    reason, _ = first(excl, s)
    hit_makers, best, dropped = [], None, []  # best = (alias length, maker, model)
    for m in makers:
        mk_hit = any(hits(r, sh, s, dropped) for r, sh in m["re"])
        for md in m["models"]:
            if md["need_maker"] and not mk_hit:
                continue
            if any(r.search(s) for r in md["not"]):
                continue
            for ln, r, sh in md["al"]:
                if hits(r, sh, s, dropped) and (best is None or ln > best[0]):
                    best = (ln, m, md)
        if mk_hit:
            hit_makers.append(m["name"])
    maker = model = None
    if best:
        maker, model = best[1]["name"], best[2]["name"]
        if maker not in hit_makers:
            hit_makers.insert(0, maker)
    elif hit_makers:
        maker = hit_makers[0]
    makers_all = list(dict.fromkeys(hit_makers))
    btype = "compare" if len(makers_all) >= 2 else ("brand" if maker else "category")
    # company: from the brand(s) found (line -> brand -> company), else from a company name in the keyword
    if makers_all:
        company = " / ".join(dict.fromkeys(maker_by[x]["company"] for x in makers_all if maker_by[x]["company"])) or None
    else:
        company = " / ".join(n for n, res in company_re if any(hits(r_, sh, s) for r_, sh in res)) or None
    # R3 seeds are brand / model names; intent_finder also returns keywords that merely contain the seed's
    # letters (gle -> google). A keyword that came only from R3 and contains no maker/model name,
    # no subcategory word and not the seed word is unrelated. A keyword whose short kana alias was set aside
    # as part of another word (モデル) is kept, never excluded: at worst it stays without a brand.
    if not reason and not maker and not company and not dropped and all(src.startswith(("r3", "r4")) for src in x["src"]):
        if not any(r_.search(s) for _, res in subcats for r_ in res) and not any(r_.search(s) for r_ in seed_rx):
            reason = T.get("partial_match_reason", "シード部分一致（無関係）")
    # scope: collection went wider than the scope (head word alone); keep only keywords that sit in the
    # category's meaning. Adjacent subcategories count as in scope (they are labelled on purpose).
    if scope_on and not reason and not maker and not company and not model:
        anyrx = lambda rs: any(r_.search(s) for r_ in rs)
        inside = anyrx(seed_rx) or anyrx(scope_cat) or any(anyrx(res) for _, res in subcats) or anyrx(scope_ctx) \
            or any(anyrx(res) for res in scope_fac) or any(anyrx(res) for res in scope_need)
        if not inside:
            reason = scope_reason
            scope_left.update(t for t in s.split() if len(t) > 1)
    sub, sub_span = None, None
    for name, res in subcats:
        for r_ in res:
            mt = r_.search(s)
            if mt:
                sub, sub_span = name, mt.span()
                break
        if sub:
            break
    if not reason:  # MECE check: how many subcategories of the axis does this keyword match?
        on_axis = [name for name, res in subcats if name not in ADJ and any(r_.search(s) for r_ in res)]
        if not any(name in ADJ and any(r_.search(s) for r_ in res) for name, res in subcats) and len(on_axis) >= 2 and MULTI:
            sub = MULTI  # e.g. "복합 고민" / "형태 비교": resolved on purpose, not an overlap
            multi_n += 1
        elif not any(name in ADJ and any(r_.search(s) for r_ in res) for name, res in subcats) and len(on_axis) >= 2:
            mece_multi += 1
            pair = " + ".join(on_axis[:2])
            mece_pairs[pair] += 1
            mece_ex.setdefault(pair, []).append(x["kw"]) if len(mece_ex.get(pair, [])) < 5 else None
    fac = {fn: next((vn for vn, res in vals if any(r_.search(s) for r_ in res)), "") for fn, vals in facets}
    if not sub:
        sub = (best[2]["sub"] if best and best[2]["sub"] else None) or T["fallback_subcategory"]
    # need words are looked for only in what is left after removing the subcategory word and the
    # brand/model names, so "ミドルサイズ" (subcategory) is not read again as "サイズ" (size need)
    rest = s
    if sub_span:
        rest = rest[:sub_span[0]] + " " * (sub_span[1] - sub_span[0]) + rest[sub_span[1]:]
    if best:
        rest = blank(rest, [(r_, sh) for _, r_, sh in best[2]["al"]])
    for m in makers:
        if m["name"] in makers_all:
            rest = blank(rest, m["re"])
    for _, res in company_re:
        rest = blank(rest, res)
    need = group = item = term = ""
    for nn, gg, ii, res in needs:
        for r_ in res:
            mt = r_.search(rest)
            if mt:
                need, group, item, term = nn, gg, ii, mt.group(0)
                break
        if need:
            break
    if not need:
        need = T["fallback_need"]
    row = {
        "kw": x["kw"], "order": x["order"], "src": x["src"],
        "excluded": reason, "subcategory": sub, "facets": fac,
        "company": company, "maker": " / ".join(makers_all) if btype == "compare" else maker,
        "model": model, "brand_type": btype, "need": need, "need_group": group, "need_item": item, "need_term": term,
        "vol": V["vol"].get(x["kw"]),
        "vol_status": ("not_in_db" if x["kw"] in V["not_in_db"] else "measured") if x["kw"] in V["vol"] else "not_requested",
    }
    out.append(row)
    cnt["excluded" if reason else btype] += 1

if len(out) != len(K) or len({r["kw"] for r in out}) != len(K):
    sys.exit(f"COMPLETENESS FAILED: {len(K)} collected, {len(out)} classified - nothing written")
json.dump({"months": V["months"], "rows": out}, open(os.path.join(run, "work", "classified.json"), "w", encoding="utf-8"), ensure_ascii=False)
kept = [r for r in out if not r["excluded"]]
print(f"keywords {len(out)} | kept {len(kept)} | excluded {cnt['excluded']}")
print(f"brand {cnt['brand']} | compare {cnt['compare']} | category {cnt['category']}")
fb_sub = sum(r["subcategory"] == T["fallback_subcategory"] for r in kept)
fb_need = sum(r["need"] == T["fallback_need"] for r in kept)
print(f"subcategory = fallback: {fb_sub} ({fb_sub / max(len(kept), 1):.0%}) | need = fallback: {fb_need} ({fb_need / max(len(kept), 1):.0%})")
_kept_n = max(len(kept), 1)
_mece = {"axis": T.get("subcategory_axis", ""), "kept": len(kept), "overlap": mece_multi,
         "overlap_rate": round(mece_multi / _kept_n, 4), "fallback": fb_sub, "fallback_rate": round(fb_sub / _kept_n, 4),
         "pairs": [[p, n, mece_ex.get(p, [])] for p, n in mece_pairs.most_common(15)]}
json.dump(_mece, open(os.path.join(run, "work", "mece.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"MECE axis: {_mece['axis'] or '(none - write subcategory_axis)'} | keywords matching 2+ axis subcategories: "
      f"{mece_multi} ({_mece['overlap_rate']:.1%})" + (" << mixed axes? see work/mece.json" if _mece["overlap_rate"] > 0.03 else ""))
for p, n, ex in _mece["pairs"][:8]:
    print(f"  overlap {p}: {n}  e.g. {' / '.join(ex[:3])}")
if MULTI:
    print(f"subcategory_multi '{MULTI}': {multi_n} keywords matched 2+ axis values (assigned there, not counted as overlap)")
if scope_on:
    print(f"scope: {sum(r['excluded'] == scope_reason for r in out)} excluded as '{scope_reason}' - check these words; any that "
          f"place the keyword in the category belong in scope.context_patterns (then re-run):")
    print("  " + "  ".join(f"{w}:{c}" for w, c in scope_left.most_common(60)))
for fn, _ in facets:
    print(f"facet {fn}: filled {sum(bool(r['facets'].get(fn)) for r in kept)}")
# client dictionary entries that no kept keyword holds: listed for the client to check (never dropped)
if os.path.exists(os.path.join(run, "curate", "client_dict.json")):
    sub_n = Counter(r["subcategory"] for r in kept)
    mk_n = Counter(x for r in kept for x in str(r["maker"] or "").split(" / ") if x)
    md_n = Counter(r["model"] for r in kept if r["model"])
    zero = [{"kind": "subcategory", "name": s_["name"]} for s_ in T["subcategories"]
            if s_.get("source") == "client" and not sub_n.get(s_["name"])]
    for m in T["makers"]:
        if m.get("source") == "client" and not mk_n.get(m["name"]):
            zero.append({"kind": "brand", "name": m["name"]})
        zero += [{"kind": "line", "name": f"{m['name']}/{md['name']}"} for md in m.get("models", [])
                 if md.get("source") == "client" and not md_n.get(md["name"])]
    json.dump(zero, open(os.path.join(run, "work", "dict_zero.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"client dictionary entries with 0 keywords: {len(zero)} (work/dict_zero.json - listed in the Excel)")
print("volumes: " + ", ".join(f"{k} {sum(r['vol_status'] == k for r in kept)}" for k in ("measured", "not_in_db", "not_requested")))

# words left in keywords that got no need: candidates for new need groups (fix the taxonomy, re-run)
res_cnt = Counter()
for r in kept:
    if r["need"] != T["fallback_need"]:
        continue
    s = norm(r["kw"])
    for r_ in seed_rx:
        s = r_.sub(" ", s)
    for _, res in subcats:
        for r_ in res:
            s = r_.sub(" ", s)
    for m in makers:
        s = blank(s, m["re"] + [(r_, sh) for md in m["models"] for _, r_, sh in md["al"]])
    for _, res in company_re:
        s = blank(s, res)
    for tok in s.split():
        if len(tok) > 1:
            res_cnt[tok] += 1
print("words in no-need keywords (add to needs if they express a need; brand/model names go to makers):")
print("  " + "  ".join(f"{w}:{c}" for w, c in res_cnt.most_common(60)))
