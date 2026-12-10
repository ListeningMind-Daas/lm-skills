#!/usr/bin/env python3
"""Plan R3 (one intent_finder call per entry) from the confirmed taxonomy - fixed rule, no picking.

usage: seeds_r3.py <run> [--target 6000] [--ratio R]        cost-aware packing (default)
       seeds_r3.py <run> <solo> <batch>                     the v1 rule: top <solo> items alone, the rest <batch> per call
reads  <run>/curate/taxonomy.json, <run>/work/classified.json (sizes), data/r1_*, r2_* and the ledger (measured returns)
writes <run>/work/r3_plan.json  [{"file": "r3_01_<label>.json", "models", "brands", "seeds", "expected"}, ...]

Seeds
- Product line spellings, and every brand as "<brand> <category keyword>" (キュレル 化粧水 · curel 化粧水 · トヨタ suv);
  never a brand alone (it pulls in other categories). 1-2 character codes and bare numbers get the brand in front.
- Lines with "seed": false are labels only. "seed_terms" replaces the aliases when the bare name means something else.
- Spellings that are the same search typed differently (case, width, separators) and that no keyword collected so far
  contains are left out of the seeds (each seed costs 30 credits; the classifier still matches them through the aliases).

Packing (DaaS credits: 30 per seed + 2 per keyword returned, references/lm-data-contract.md §1)
- The number of calls does not change the price; seeds and returned keywords do. Putting several items in one call
  saves the keywords they share (returned once). But a call that comes back with 10,000 must be split and called
  again - every seed and up to 10,000 returns bought twice. So:
- expected return of an item = ratio × its keywords in R1 (ratio = what one R2 call returned per R1 keyword of its
  subcategory, measured in this run; [assumption] 20 when R2 has no measurement), at least 30, at most 10,000.
- an item whose expected return is >= --target goes alone; the others are packed largest first while the call's
  expected total stays <= --target and its seeds <= 100. --target 6000 leaves room for the estimate being low.
- The plan prints the estimate; lm_api.py quote --stage r3 shows it to the user before R3.
If a response still comes back with 10,000: keep it, split that entry's items in halves (r3_NNa_*, r3_NNb_*) and call
again, down to one item per call. A single item that still returns 10,000 is kept - qf_more.py offers Query Finder.
Re-plan only before the calls start, or keep the names of the files already called.
"""
import glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from seedlib import model_seeds, brand_seeds, collected_text, keep_searched_forms
from collections import Counter

IF_IN, IF_OUT, CAP = 30, 2, 10000
run = sys.argv[1]
legacy = len(sys.argv) > 3 and sys.argv[2].isdigit() and sys.argv[3].isdigit()
arg = lambda k, d: float(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
TARGET = int(arg("--target", 6000))
T = json.load(open(os.path.join(run, "curate", "taxonomy.json"), encoding="utf-8"))
cp = os.path.join(run, "work", "classified.json")
rows = json.load(open(cp, encoding="utf-8"))["rows"] if os.path.exists(cp) else []
size = Counter(r["model"] for r in rows if r["model"])
bsize = Counter(r["maker"] for r in rows if r["maker"])
r1size = Counter(r["model"] for r in rows if r["model"] and any(s.startswith(("r0", "r1")) for s in r["src"]))
r1bsize = Counter(r["maker"] for r in rows if r["maker"] and any(s.startswith(("r0", "r1")) for s in r["src"]))


def measured_ratio():
    """R2 keywords returned per R1 keyword of the same subcategory (this run)."""
    lp = os.path.join(run, "work", "ledger.jsonl")
    led = [json.loads(l) for l in open(lp, encoding="utf-8") if l.strip()] if os.path.exists(lp) else []
    r2 = {x["file"]: x.get("returned") or 0 for x in led if x.get("stage") == "r2" and x.get("status") in ("ok", "empty")}
    if not r2 or not rows:
        return None
    sub_r1 = Counter(r["subcategory"] for r in rows if any(s.startswith(("r0", "r1")) for s in r["src"]))
    lab = lambda n: re.sub(r"[^0-9A-Za-zぁ-んァ-ヶー一-龥가-힣]", "", n)
    num = den = 0
    for s in T["subcategories"]:
        f = next((f for f in r2 if re.sub(r"^r2_\d+[a-z]?_", "", f[:-5]) == lab(s["name"])), None)
        if f and sub_r1.get(s["name"]):
            num += r2[f]
            den += sub_r1[s["name"]]
    return round(num / den, 2) if den else None


RATIO = arg("--ratio", None) or measured_ratio()
ratio_basis = "given" if "--ratio" in sys.argv else ("measured in R2" if RATIO else "[assumption] default")
RATIO = RATIO or 20.0
text = collected_text(run)
brand_names, items = set(), []
for m in T["makers"]:
    if not m.get("confirmed", True):
        continue
    for md in m.get("models", []):
        if md.get("seed") is False:
            continue
        items.append((md["name"], keep_searched_forms(model_seeds(m, md), text), size.get(md["name"], 0), r1size.get(md["name"], 0)))
    items.append((m["name"], keep_searched_forms(brand_seeds(m, T), text), bsize.get(m["name"], 0), r1bsize.get(m["name"], 0)))
    brand_names.add(m["name"])
label = lambda name: re.sub(r"[^0-9A-Za-zぁ-んァ-ヶー一-龥가-힣]", "", name)
exp_of = lambda hits: int(min(CAP, max(30, RATIO * hits)))

plan, n = [], 0
if legacy:
    SOLO, B = int(sys.argv[2]), int(sys.argv[3])
    items.sort(key=lambda x: -x[2])
    for name, seeds, _, h in items[:SOLO]:
        n += 1
        plan.append({"file": f"r3_{n:02d}_{label(name)}.json", "models": [name], "brands": [name] if name in brand_names else [],
                     "seeds": seeds[:100], "expected": exp_of(h)})
    rest = items[SOLO:]
    for i in range(0, len(rest), B):
        n += 1
        chunk = rest[i:i + B]
        plan.append({"file": f"r3_{n:02d}_batch.json", "models": [c[0] for c in chunk],
                     "brands": [c[0] for c in chunk if c[0] in brand_names],
                     "seeds": [s for _, ss, _, _ in chunk for s in ss][:100], "expected": min(CAP, sum(exp_of(c[3]) for c in chunk))})
else:
    items.sort(key=lambda x: (-exp_of(x[3]), -x[2]))
    packs = []
    for name, seeds, _, h in items:
        e = exp_of(h)
        if e >= TARGET:
            n += 1
            plan.append({"file": f"r3_{n:02d}_{label(name)}.json", "models": [name],
                         "brands": [name] if name in brand_names else [], "seeds": seeds[:100], "expected": e})
            continue
        for p in packs:
            if p["expected"] + e <= TARGET and len(p["seeds"]) + len(seeds) <= 100:
                p["models"].append(name)
                p["brands"] += [name] if name in brand_names else []
                p["seeds"] += seeds
                p["expected"] += e
                break
        else:
            packs.append({"models": [name], "brands": [name] if name in brand_names else [], "seeds": list(seeds[:100]), "expected": e})
    for p in packs:
        n += 1
        one = len(p["models"]) == 1
        plan.append({"file": f"r3_{n:02d}_{label(p['models'][0]) if one else 'batch'}.json", **p})
json.dump(plan, open(os.path.join(run, "work", "r3_plan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
seeds_n = sum(len(p["seeds"]) for p in plan)
exp_n = sum(p["expected"] for p in plan)
print(f"lines {len(items) - len(brand_names)} + brands {len(brand_names)} | intent_finder calls {len(plan)} | seeds {seeds_n}")
print(f"estimate {IF_IN * seeds_n + IF_OUT * exp_n:,} credits = 30 x {seeds_n} seeds + 2 x {exp_n:,} expected keywords "
      f"(ratio {RATIO} per R1 keyword, {ratio_basis}; shared keywords are counted per call, so this is on the high side)")
print(f"if every call came back at 10,000: {IF_IN * seeds_n + IF_OUT * CAP * len(plan):,} credits")
