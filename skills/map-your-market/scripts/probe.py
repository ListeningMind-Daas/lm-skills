#!/usr/bin/env python3
"""R0: what kind of input is this, and which broad keyword sits above it?

usage: probe.py <run> "<input keyword>"
reads  <run>/data/r0_*.json   (intent_finder response for the user's input)

Prints the words that sit next to the input in its related queries, split into
  before  - words typed in front of the input  (often a maker: トヨタ ランクル)
  after   - words typed after the input        (often the category or a need: ランクル suv, ランクル 燃費)
plus the share of queries where the input is the last word (the "thing searched for").

How to read it (the LLM decides, see SKILL.md "R0"):
  - category words that repeat after/before the input (suv, ミニバン, 化粧水 ...) = broad keyword candidates
  - many different category words = the input spans several categories (a brand) -> ask the user
  - one category word dominating = that is the broad keyword
"""
import glob, json, os, re, sys
from collections import Counter

run, inp = sys.argv[1], sys.argv[2].lower().strip()
files = sorted(glob.glob(os.path.join(run, "data", "r0_*.json")))
if not files:
    sys.exit("no data/r0_*.json - call intent_finder on the input first")
kws = []
for f in files:
    d = json.load(open(f, encoding="utf-8"))
    kws += d.get("data", []) if isinstance(d, dict) else d
kws = [k if isinstance(k, str) else k.get("keyword") for k in kws]
kws = list(dict.fromkeys(kws))
pat = re.compile(re.escape(inp).replace(r"\ ", r"\s*"))
before, after, last, n = Counter(), Counter(), 0, 0
for k in kws:
    s = k.lower()
    m = pat.search(s)
    if not m:
        continue
    n += 1
    b, a = s[:m.start()].split(), s[m.end():].split()
    if b:
        before[b[-1]] += 1
    if a:
        after[a[0]] += 1
    else:
        last += 1
print(f"input: {inp} | related queries: {len(kws)} | containing the input: {n}")
print(f"input is the last word: {last / max(n, 1):.0%}  (high = people search FOR it; low = it is a qualifier/brand)")
print("before: " + "  ".join(f"{w}:{c}" for w, c in before.most_common(40)))
print("after:  " + "  ".join(f"{w}:{c}" for w, c in after.most_common(60)))
if len(kws) < 100:
    print("WARNING: fewer than 100 related queries - the input is rarely searched; the broad keyword matters even more")
