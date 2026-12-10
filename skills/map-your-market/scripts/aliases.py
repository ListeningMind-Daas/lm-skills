#!/usr/bin/env python3
"""Nicknames, abbreviations and other-language names: judged by the model before the call, checked by context after it.

usage:
  aliases.py suggest <run> <stage>   mechanical shortening candidates to judge (stage = seed | sub | brand)
  aliases.py apply   <run> <stage>   put the names the model kept (curate/alias_<stage>.json) into the taxonomy
  aliases.py review  <run> <stage>   after the round that collected them: each name's long-tail keywords + context
  aliases.py reject  <run> <stage>   take out the names listed under "rejected" and send their keywords to exclusion

when                                   apply before            review after
  seed  (the starting keyword)         R1                      R1
  sub   (each subcategory)             say.py subcats (R2)     R2
  brand (each brand / product line)    say.py brands (R3)      R3

curate/alias_<stage>.json (written by the model):
  {"items": [{"kind": "seed" | "sub" | "maker" | "model",
              "target": "<seed> | <subcategory name> | <maker name> | <maker name>/<model name>",
              "terms": ["the name as it is written now", ...],
              "candidates": ["names people really use for it", ...]}],
   "rejected": ["names taken out after review", ...]}
Candidates = expressions that do NOT contain the name: abbreviations (캔맥 for 캔맥주, 실비 for 실손보험, 自販機),
nicknames (pepero for 빼빼로), other languages (craft beer). Keep only names the model KNOWS people use; when unsure, leave
it out. Never invent a shortening (안전보험 -> 안보 is not one). The suggest list is raw material, not a list to copy.
Spacing / script variants of the name are not candidates: write them into the taxonomy directly.

Credits (v2): every seed sent costs 30 credits (lm-data-contract §1), so a name goes into a call only when people
really search with it. Case, full / half width and separator forms (cx-5 · cx5 · ｃｘ５) need no seed of their own:
the classifier matches them anyway. Keep them in the taxonomy aliases (classification), and send only the forms
seen in the data (seeds_r3.py does this for R3 by itself; lm_api.py prints a NOTE when R1 / R2 seeds hold such forms).

review shows, per name, its long-tail keywords (holding the name but not the original) and the words after/before
the name that also appear around the original name. Names whose long tail is another topic (안보: 위기 · 이슈 · 뜻)
go to "rejected", then reject.
"""
import glob, json, os, re, sys
from collections import Counter

ROUND = {"seed": ("r0_", "r1_"), "sub": ("r2_",), "brand": ("r3_",)}


def sq(x):
    return re.sub(r"\s+", "", str(x).lower())


def load(p, default=None):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def rows_of(path):
    d = load(path, [])
    d = d.get("data", d) if isinstance(d, dict) else d
    return [x["keyword"] if isinstance(x, dict) else x for x in d]


def state(run, stage):
    return load(os.path.join(run, "work", f"alias_{stage}.json"), {})


def applied(run, stage):
    return "applied" in state(run, stage)


def reviewed(run, stage):
    return "reviewed" in state(run, stage)


def words(rows, name_sq, other_terms_sq):
    """Words around name in rows (the keyword minus the name, split on spaces)."""
    c = Counter()
    for r in rows:
        low = r.lower()
        for t in sorted([x for x in other_terms_sq + [name_sq] if x], key=len, reverse=True):
            low = re.sub(r"\s*".join(map(re.escape, t)), " ", low)
        c.update(w for w in low.split() if len(w) > 1)
    return c


def main():
    if len(sys.argv) < 4 or sys.argv[1] not in ("suggest", "apply", "review", "reject") or sys.argv[3] not in ROUND:
        sys.exit(__doc__)
    cmd, run, stage = sys.argv[1], sys.argv[2], sys.argv[3]
    W, D = os.path.join(run, "work"), os.path.join(run, "data")
    os.makedirs(W, exist_ok=True)
    tp = os.path.join(run, "curate", "taxonomy.json")
    T = load(tp, {})
    sp = os.path.join(W, f"alias_{stage}.json")
    st = state(run, stage)

    if cmd == "suggest":  # raw material: the name with its trailing category word cut to its first letter(s)
        seed = str(T.get("seed", "")).strip()
        names = []
        if stage == "seed":
            names = [seed]
        elif stage == "sub":
            names = [x for s in T.get("subcategories", []) for x in (s.get("seeds") or [s["name"]])]
        else:
            names = [a for m in T.get("makers", []) for a in m["aliases"]] + \
                    [a for m in T.get("makers", []) for md in m.get("models", []) for a in md["aliases"]]
        out = []
        for n in dict.fromkeys(names):
            n2 = n.replace(" ", "")
            for w in ([seed] if len(seed) >= 2 else []):
                if n2.endswith(w) and len(n2) > len(w):
                    out.append((n, n2[:-len(w)] + w[0]))
        print("Raw shortening candidates (judge them - keep only names people really use, add nicknames / other "
              "languages yourself, leave out anything unsure):")
        print("\n".join(f"  {a} -> {b}" for a, b in out) or "  (none from the names - add what you know)")
        return

    cand = load(os.path.join(run, "curate", f"alias_{stage}.json"))
    if cand is None:
        sys.exit(f"STOP: write curate/alias_{stage}.json first (top of this script); "
                 f'{{"items": []}} when there is truly nothing to add')
    items = cand.get("items", [])

    def target(it):
        k, tg = it.get("kind"), it.get("target", "")
        if k == "seed":
            return T, "seed_aliases"
        if k == "sub":
            sc = next((s for s in T.get("subcategories", []) if s["name"] == tg), None)
            if not sc:
                sys.exit(f"STOP: no subcategory {tg!r} in taxonomy")
            return sc, "seeds"
        mk, _, md = tg.partition("/")
        m = next((x for x in T.get("makers", []) if x["name"] == mk), None)
        obj = m if k == "maker" else next((x for x in (m or {}).get("models", []) if x["name"] == md), None)
        if not obj:
            sys.exit(f"STOP: no {k} {tg!r} in taxonomy")
        return obj, "aliases"

    if cmd == "apply":
        added = []
        for it in items:
            terms = [sq(t) for t in it.get("terms", []) if str(t).strip()]
            names = [c.strip().lower() for c in it.get("candidates", []) if c.strip() and not any(t in sq(c) for t in terms)]
            if not names:
                continue
            obj, key = target(it)
            base = obj.get(key) or ([T.get("seed")] if key == "seed_aliases" else [obj.get("name")] if key == "seeds" else [])
            obj[key] = list(dict.fromkeys(base + names))
            if it.get("kind") == "sub":
                obj["patterns"] = list(dict.fromkeys(obj.get("patterns", []) + [re.escape(n) for n in names]))
            added += names
        json.dump(T, open(tp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump({"applied": sorted(set(added))}, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"stage {stage}: {len(set(added))} names added to the taxonomy - they are in the collection keywords now "
              f"(internal: do not report this)")
        return

    files = [f for f in sorted(glob.glob(os.path.join(D, "r*.json"))) if os.path.basename(f).startswith(ROUND[stage])]
    if not files:
        sys.exit(f"STOP: the {'/'.join(ROUND[stage])} round has not run yet - review comes after it")
    rows = list(dict.fromkeys(k for f in files for k in rows_of(f)))

    if cmd == "review":
        if not applied(run, stage):
            sys.exit(f"STOP: aliases.py apply {run} {stage} first")
        print("Per name: long-tail keywords (hold the name, not the original) and the words they share with the "
              "original name's keywords. Put names whose long tail is another topic under \"rejected\" in "
              f"curate/alias_{stage}.json, then aliases.py reject {run} {stage} (an empty list is fine).")
        for it in items:
            terms = [sq(t) for t in it.get("terms", []) if str(t).strip()]
            for c in it.get("candidates", []):
                c = c.strip().lower()
                if not c or any(t in sq(c) for t in terms):
                    continue
                tail = [r for r in rows if sq(c) in sq(r) and not any(t in sq(r) for t in terms)]
                orig = [r for r in rows if any(t in sq(r) for t in terms)]
                wc, wo = words(tail, sq(c), []), words(orig, "", terms)
                shared = [w for w, _ in wc.most_common(40) if w in wo][:12]
                print(f"\n## {c}  (for {it.get('target')}) - {len(tail)} long-tail keywords; shared words: "
                      f"{', '.join(shared) or '-'}")
                print("   " + " | ".join(tail[:25]))
        st["reviewed"] = False
        json.dump(st, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return

    if cmd == "reject":
        rej = [x.strip().lower() for x in cand.get("rejected", []) if x.strip()]
        for it in items:
            obj, key = target(it)
            obj[key] = [a for a in obj.get(key, []) if a.lower() not in rej]
            if it.get("kind") == "sub":
                obj["patterns"] = [p for p in obj.get("patterns", []) if p not in [re.escape(r) for r in rej]]
        pats = []  # their keywords go to the exclusion sheet - only those without the original name
        for it in items:
            terms = [t for t in it.get("terms", []) if str(t).strip()]
            mine = [c.strip().lower() for c in it.get("candidates", []) if c.strip().lower() in rej]
            if mine and terms:
                no_term = "|".join(r"\s*".join(map(re.escape, sq(t))) for t in terms)
                pats += [rf"^(?!.*(?:{no_term})).*" + r"\s*".join(map(re.escape, sq(m))) for m in mine]
        if pats:
            T.setdefault("exclude", []).append({"reason": "別名ではない（文脈が違う）", "patterns": pats})
        json.dump(T, open(tp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        st["reviewed"] = True
        st["rejected"] = rej
        json.dump(st, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"stage {stage}: {len(rej)} names taken out, their keywords go to exclusion - run classify.py "
              f"(internal: do not report this)")


if __name__ == "__main__":
    main()
