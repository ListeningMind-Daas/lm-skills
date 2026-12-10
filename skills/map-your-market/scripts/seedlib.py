"""Seed spellings shared by status.py, seeds_r3.py (the plan) and say.py (the tables show exactly what will be sent).

Scope vs. collection: `seed` / `seed_aliases` is the SCOPE the user asked for (마그네슘 영양제). People rarely type
the category noun, so collection may go wider: `head` holds the core word(s) people actually search with
(마그네슘 · magnesium). When `head` is set, R1 also sends the head spellings, R1 context call sends
`scope.context_seeds` (head + need / concern words), and R3 sends "<brand> <head>" instead of "<brand> <seed>".
Whether a widely collected keyword belongs to the scope is decided by classify.py (`scope`), not by the seed.
"""
import re


def head_words(T):
    """The core words used in queries (lower case). Empty when the run has no `head` (seed-only collection)."""
    return [h.lower() for h in (T.get("head") or []) if str(h).strip()]


def r1_seeds(T):
    """R1 = every spelling of the scope (seed_aliases) + every spelling of the head word (max 100)."""
    al = [a.lower() for a in (T.get("seed_aliases") or [T.get("seed", "")]) if str(a).strip()]
    return list(dict.fromkeys(al + head_words(T)))[:100]


def ctx_seeds(T):
    """R1 context call: head + need / concern words written by the model in scope.context_seeds (max 100)."""
    return list(dict.fromkeys(s.lower() for s in (T.get("scope") or {}).get("context_seeds", []) if str(s).strip()))[:100]


def model_seeds(m, md):
    """Seeds for one product line: its seed_terms, else its aliases; 1-2 character codes, bare numbers and need_maker
    lines get the brand's first two spellings in front (brand x1, ブランド x1)."""
    pres = [x.lower() for x in m["aliases"][:2]]
    seeds = [t.lower() for t in md.get("seed_terms", [])]
    for a in ([] if seeds else md["aliases"]):
        a = a.lower()
        if re.fullmatch(r"[a-z0-9\-]{1,2}|[0-9]+", a) or md.get("need_maker"):
            seeds += [f"{p} {a}" for p in pres]
        else:
            seeds.append(a)
    return list(dict.fromkeys(seeds))


def brand_seeds(m, T):
    """Seeds for one brand: its `seed_terms` when written, else "<brand> <category word>" for its first three
    spellings (キュレル 化粧水, curel 化粧水).
    With `head`, the category word is each head word (나우푸드 마그네슘, now foods magnesium); latin brand spellings
    also get the latin head words. Without `head`, it is the seed."""
    if m.get("seed_terms"):   # written by the model when "<brand> <category word>" is not how people search it
        return list(dict.fromkeys(t.lower() for t in m["seed_terms"] if str(t).strip()))
    words = head_words(T) or [T.get("seed", "").lower()]
    out = []
    picks = m["aliases"][:3]
    if words != [T.get("seed", "").lower()] and not any(re.search(r"[a-z]", x.lower()) for x in picks):
        picks += [x for x in m["aliases"] if re.search(r"[a-z]", x.lower())][:1]  # one latin spelling for the latin head
    for a in picks:
        a = a.lower().replace("\\b", "")
        latin = re.search(r"[a-z]", a) is not None
        for w in words:
            if latin or not re.fullmatch(r"[a-z0-9 \-]+", w):  # hangul / kana brand: only non-latin head words
                out.append(f"{a} {w}")
    return list(dict.fromkeys(out))


_SEP = re.compile(r"[\s\-_.・·ー]+")


def mech_norm(s):
    """The same search typed differently: case, full / half width and separators do not change it."""
    import unicodedata
    return _SEP.sub("", unicodedata.normalize("NFKC", str(s)).lower())


def collected_text(run):
    """Every keyword collected so far in this run, one per line (for 'was this spelling ever searched?')."""
    import glob, json, os
    out = []
    for f in glob.glob(os.path.join(run, "data", "r*.json")):
        d = json.load(open(f, encoding="utf-8"))
        d = d.get("data", d) if isinstance(d, dict) else d
        out += [x if isinstance(x, str) else (x or {}).get("keyword", "") for x in (d or [])]
    return "\n".join(str(x).lower() for x in out)


def mechanical_dupes(run, seeds, text=None):
    """Seeds that are a separator / width / case form of an earlier seed in the same list AND appear nowhere in the
    data collected so far. Each seed costs 30 credits (SKILL.md 'Credits'); the classifier already matches these forms,
    so they buy nothing unless people really type them. Before any data exists nothing is flagged."""
    text = collected_text(run) if text is None else text
    if not text:
        return []
    seen, out = {}, []
    for s in seeds:
        k = mech_norm(s)
        if k in seen and s.lower() not in text:
            out.append(s)
        seen.setdefault(k, s)
    return out


def keep_searched_forms(seeds, text):
    """Of seeds that are the same search typed differently, keep the forms people type (seen in the data) and the
    first form; drop the other unseen mechanical forms. Order is kept."""
    groups = {}
    for s in seeds:
        groups.setdefault(mech_norm(s), []).append(s)
    keep = set()
    for k, ss in groups.items():
        seen_forms = [s for s in ss if s.lower() in text] if text else []
        keep.update(seen_forms or ss[:1])
    return [s for s in seeds if s in keep]
