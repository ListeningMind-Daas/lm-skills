#!/usr/bin/env python3
"""Merge raw intent_finder responses into one keyword list.

usage: merge.py <run_dir>
reads  <run>/data/r*.json   raw intent_finder lists (file name = round + seed label, e.g. r2_03_compact.json)
writes <run>/work/keywords.json   [{"kw", "src": [files], "order"}]

Exact strings are kept as returned: keyword_info matches exact strings only.
A file with 10,000 rows reached the per-call limit: split its seeds, and where it cannot be split
(R1, R2, a one-line R3 call) qf_more.py suggests a Query Finder download to the user.
"""
import json, glob, os, sys

run = sys.argv[1]
files = sorted(glob.glob(os.path.join(run, "data", "r*.json")))
if not files:
    sys.exit("no data/r*.json files")
seen, out = {}, []
for f in files:
    data = json.load(open(f, encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("data", [])
    name = os.path.basename(f)[:-5]
    added = 0
    for k in data:
        if not isinstance(k, str):
            k = k.get("keyword")
        if k in seen:
            out[seen[k]]["src"].append(name)
        else:
            seen[k] = len(out)
            out.append({"kw": k, "src": [name], "order": len(out)})
            added += 1
    cap = "  << 10,000 (per-call limit): split the seeds, or qf_more.py" if len(data) >= 10000 else ""
    print(f"{name}: {len(data)} rows, {added} new{cap}")
os.makedirs(os.path.join(run, "work"), exist_ok=True)
json.dump(out, open(os.path.join(run, "work", "keywords.json"), "w", encoding="utf-8"), ensure_ascii=False)
print(f"unique keywords: {len(out)}")
