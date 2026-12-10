#!/usr/bin/env python3
"""Brand names left in the non-brand keywords: find them before the brand table and before the final Excel.

usage:
  brand_gaps.py scan  <run> --stage brand|final [--min-share 0.002]   list the candidates (no file is changed)
  brand_gaps.py check <run> --stage brand|final [--min-share 0.002]   exit 0 when every candidate is resolved, else 1

Why: classify.py calls a keyword «brand» only when a name in taxonomy `makers` is in it. A brand the list does not
know (or a spelling it does not hold) puts all of that brand's keywords on the non-brand sheet, and nothing else
catches it. This script takes each non-brand keyword, removes the words the taxonomy already explains (starting
keyword spellings, head words, subcategory / need / facet patterns, `nonbrand_terms`), and keeps the words that come
first in what is left (in «<name> <product word>» that is «<name>»). A word is a candidate when what it leads is at least
--min-share of the non-brand keywords (stage brand: share of keywords, at least 3) or of their search volume
(stage final: share of recent-12-month volume). The default 0.2% is [assumption]; the tail below it is not checked.

Resolve every candidate, then run check again (after classify.py):
  - a brand, a product line or a company name -> taxonomy `makers` (spelling variants in its aliases; a line under its
    brand, a parent company as its own maker whose line holds the company spellings with `not` = its brands)
  - a store / channel / platform -> a need word (where to buy), not a brand and not nonbrand_terms
  - anything else that is not a brand (place, person who is not a product, use, skin type, any descriptive word)
    -> taxonomy `nonbrand_terms` (plain strings)
When unsure, look at the examples the scan prints, or ask the user; never guess a brand from the word alone.

Stages: brand = after R2 and alias apply, before say.py brands (status.py asks for it) ·
        final = after vol.py parse + classify.py, before build_xlsx.py (build_xlsx.py refuses the final file without it).
Nothing is cached: status.py and build_xlsx.py compute the list again each time. The cutoff can be set per run with
taxonomy `brand_gap_min_share`. Makes no calls (0 credits).
"""
import json, os, re, sys, unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from seedlib import head_words

RECENT = 12
SEP_CH = r"[\s\-_.・·]"


def nk(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(s or "")).lower()).strip()


def sq(s):
    return re.sub(SEP_CH, "", nk(s))


def _pats(T):
    """Every pattern the taxonomy already uses to explain a word (not brands)."""
    out = []
    for s in T.get("subcategories", []):
        out += s.get("patterns", [])
    for n in T.get("needs", []):
        out += n.get("patterns", [])
        for g in n.get("groups", []):
            out += g.get("patterns", [])
            for it in g.get("items", []):
                out += it.get("patterns", [])
    for f in T.get("facets", []):
        for v in f.get("values", []):
            out += v.get("patterns", [])
    res = []
    for p in out:
        try:
            res.append(re.compile(p, re.I))
        except re.error:
            pass
    return res


def _plain(T):
    """Plain words: starting keyword spellings, head words, nonbrand_terms (any separators in between)."""
    words = [T.get("seed", "")] + list(T.get("seed_aliases") or []) + list(head_words(T) or []) + list(T.get("nonbrand_terms") or [])
    res = []
    for w in sorted({sq(w) for w in words if sq(w)}, key=len, reverse=True):
        res.append(re.compile((SEP_CH + "*").join(re.escape(ch) for ch in w)))
    return res


def leading(kw, plain, pats):
    """Word level: a word is explained when pattern matches cover at least half of it (선스틱 by 스틱 · 지우는법 by
    지우). A short pattern inside a longer word does not explain it (a one-syllable pattern inside a longer name). The candidate is the run of unexplained words before the first explained word (at most 3 words);
    when the keyword starts with an explained word, the first unexplained word. None when nothing is explained."""
    s = nk(kw)
    toks = [(m.start(), m.end()) for m in re.finditer(r"\S+", s)]
    spans = [(m.start(), m.end()) for r in plain + pats for m in r.finditer(s) if m.end() > m.start()]
    if not spans or not toks:
        return None
    expl = []
    for a, b in toks:
        cov = [0] * (b - a)
        for x, y in spans:
            if x < b and y > a:
                for k in range(max(x, a), min(y, b)):
                    cov[k - a] = 1
        expl.append(sum(cov) * 2 >= len(cov))
    if not any(expl):
        return None
    k0 = expl.index(True)
    if k0 > 0:
        words = [s[a:b] for a, b in toks[:k0]]
    else:
        rest = [s[a:b] for (a, b), e in zip(toks, expl) if not e]
        words = rest[:1]
    cand = re.sub(r"^[\W_]+|[\W_]+$", "", " ".join(words))
    if len(cand) < 2 or cand.isdigit() or len(words) > 3:
        return None
    return cand


def candidates(run, stage, min_share):
    T = json.load(open(os.path.join(run, "curate", "taxonomy.json"), encoding="utf-8"))
    C = json.load(open(os.path.join(run, "work", "classified.json"), encoding="utf-8"))
    rows = [r for r in C["rows"] if not r.get("excluded") and r.get("brand_type") == "category"]
    plain, pats = _plain(T), _pats(T)
    known = {sq(w) for w in (T.get("nonbrand_terms") or [])}
    score, n, ex = Counter(), Counter(), defaultdict(list)
    for r in rows:
        c = leading(r["kw"], plain, pats)
        if not c or sq(c) in known:
            continue
        v = [x for x in (r.get("vol") or [])[-RECENT:] if x is not None]
        n[c] += 1
        score[c] += sum(v) if stage == "final" else 1
        if len(ex[c]) < 3:
            ex[c].append(r["kw"])
    if stage == "final":
        tot = sum(sum(x for x in (r.get("vol") or [])[-RECENT:] if x is not None) for r in rows)
        cut = max(1, tot * min_share)
    else:
        cut = max(3, len(rows) * min_share)
    ranked = sorted((c for c in score if score[c] >= cut), key=lambda c: (-score[c], -n[c], c))
    return [{"word": c, "keywords": n[c], "score": score[c], "examples": ex[c]} for c in ranked], len(rows), cut


def min_share(run, given=None):
    if given is not None:
        return given
    T = json.load(open(os.path.join(run, "curate", "taxonomy.json"), encoding="utf-8"))
    return float(T.get("brand_gap_min_share", 0.002))


def unresolved(run, stage):
    """Words still to resolve (computed now, nothing cached): status.py and build_xlsx.py stop while this is not empty."""
    return candidates(run, stage, min_share(run))[0]


def stop_text(run, stage, cands):
    head = ", ".join(c["word"] for c in cands[:12]) + (" ..." if len(cands) > 12 else "")
    return (f"brand-like words left in the non-brand keywords ({len(cands)}): {head} - brand_gaps.py scan {run} "
            f"--stage {stage}, put each in taxonomy makers (a brand / line / company), a need word (a store / channel) or nonbrand_terms (anything else that is not a brand), "
            "classify.py, brand_gaps.py check")


def main():
    a = sys.argv[1:]
    if len(a) < 2 or a[0] not in ("scan", "check") or "--stage" not in a:
        sys.exit(__doc__)
    cmd, run = a[0], a[1]
    opt = lambda k: a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else sys.exit(f"{k} needs a value\n\n" + __doc__)
    stage = opt("--stage")
    if stage not in ("brand", "final"):
        sys.exit("--stage brand | final")
    ms = min_share(run, float(opt("--min-share")) if "--min-share" in a else None)
    cp = os.path.join(run, "work", "classified.json")
    if not os.path.exists(cp):
        sys.exit("STOP: no classification yet - merge.py <run> && classify.py <run> first")
    cands, nrows, cut = candidates(run, stage, ms)
    unit = "recent-12-month volume" if stage == "final" else "keywords led"
    print(f"non-brand keywords: {nrows} | candidates ({unit} >= {cut:,.0f}, {ms:.1%}): {len(cands)}")
    for c in cands[:80]:
        print(f"  {c['word']}\t{c['score']:,}\t{c['keywords']} kw\t{' | '.join(c['examples'])}")
    if cmd == "scan":
        print("\nResolve each word above: a brand / line / company -> taxonomy makers; a store / channel -> a need word; "
              "anything else -> taxonomy nonbrand_terms. Then classify.py and brand_gaps.py check <run> --stage " + stage)
        return
    if cands:
        sys.exit(f"\nNOT YET: {len(cands)} words unresolved - put each in taxonomy makers, a need word (store / channel) or nonbrand_terms, "
                 "classify.py, then check again")
    print("OK: no unresolved brand-like word above the cutoff")


if __name__ == "__main__":
    main()
