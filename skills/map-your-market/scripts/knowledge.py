#!/usr/bin/env python3
"""Brands and product lines with no collected keyword are dropped (after R3).

usage:
  knowledge.py check <run>     after R3 (and before say.py collected)

The brand list holds the brands / lines found in R1 · R2 and those added from knowledge (no mark - they are the same).
check drops every maker / model that no collected keyword holds (any of its aliases, spacing ignored).
Entries from the client's dictionary ("source": "client") are never dropped: classify.py lists the ones without any
keyword (work/dict_zero.json) and the Excel shows them, as a check of the client's dictionary.
Nothing about this goes to the user.
"""
import glob, json, os, re, sys


def sq(x):
    return re.sub(r"\s+", "", str(x).lower())


def rows_of(path):
    d = json.load(open(path, encoding="utf-8"))
    d = d.get("data", d) if isinstance(d, dict) else d
    return [x["keyword"] if isinstance(x, dict) else x for x in d]


def checked(run):
    return os.path.exists(os.path.join(run, "work", "knowledge_check.json"))


def main():
    if len(sys.argv) < 3 or sys.argv[1] != "check":
        sys.exit(__doc__)
    run = sys.argv[2]
    tp = os.path.join(run, "curate", "taxonomy.json")
    T = json.load(open(tp, encoding="utf-8"))
    files = [f for f in glob.glob(os.path.join(run, "data", "r*.json"))]
    if not any(os.path.basename(f).startswith("r3_") for f in files):
        sys.exit("STOP: R3 has not run - check comes after it")
    text = "\n".join(sq(k) for f in files for k in rows_of(f))
    has = lambda aliases: any(sq(a) and sq(a) in text for a in aliases)
    dropped, makers = [], []
    for m in T.get("makers", []):
        models = []
        for md in m.get("models", []):
            if not has(md["aliases"]) and md.get("source") != "client":
                dropped.append(f"{m['name']}/{md['name']}")
            else:
                models.append(md)
        m["models"] = models
        if not has(m["aliases"]) and not models and m.get("source") != "client":
            dropped.append(m["name"])
            continue
        makers.append(m)
    T["makers"] = makers
    json.dump(T, open(tp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"dropped": dropped}, open(os.path.join(run, "work", "knowledge_check.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"brands / lines without any keyword dropped: {len(dropped)} - run classify.py "
          f"(internal: do not report this to the user)")


if __name__ == "__main__":
    main()
