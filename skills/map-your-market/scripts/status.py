#!/usr/bin/env python3
"""Where is this run, and what is the next step? Run it first when resuming from a zip.

usage: status.py <run>
Reads only files in the run folder (and whether LM_API_BASE / LM_API_KEY are set - never their values); makes no calls.
Order: budget R1 -> R0 -> R1 -> subcategories (+ client dictionary) -> budget R2 -> R2 -> brand list confirmed
       -> R3 plan -> budget R3 -> R3 -> classify -> reference month -> budget volume -> 48-month volumes
       -> brand gaps (final) -> excel   (brand gaps also run before the brand list stop)
"""
import glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from aliases import applied, reviewed
from knowledge import checked as knowledge_checked
import brand_gaps
from seedlib import r1_seeds, ctx_seeds, head_words
import dict_merge

run = sys.argv[1]
D, W, Cu = (os.path.join(run, x) for x in ("data", "work", "curate"))
g = lambda p: sorted(glob.glob(os.path.join(D, p)))
meta = json.load(open(os.path.join(run, "run.json"), encoding="utf-8")) if os.path.exists(os.path.join(run, "run.json")) else {}
T = json.load(open(os.path.join(Cu, "taxonomy.json"), encoding="utf-8")) if os.path.exists(os.path.join(Cu, "taxonomy.json")) else None
print(f"run: {run} | input: {meta.get('input', '-')} | seed: {meta.get('seed', T.get('seed') if T else '-')} | gl: {meta.get('gl', T.get('market') if T else '-')} | lang: {meta.get('lang', '-')}")


def nxt(msg):
    print(f"\nNEXT: {msg}")
    sys.exit(0)


B = json.load(open(os.path.join(W, "budget.json"), encoding="utf-8")) if os.path.exists(os.path.join(W, "budget.json")) else {}
if os.path.exists(os.path.join(W, "ledger.jsonl")):
    _sp = sum(json.loads(l).get("cost") or 0 for l in open(os.path.join(W, "ledger.jsonl"), encoding="utf-8") if l.strip())
    print(f"credits spent (sum of cost_detail.total_cost): {_sp:,} | cap: {B.get('cap') if B.get('cap') is not None else '-'}")


def need_budget(stage, quote_hint):
    """A stage runs only after the user approved a cap for it (lm_api.py refuses otherwise)."""
    if stage in (B.get("stages") or {}):
        return
    if f"budget_{stage}" in meta.get("said", []):
        nxt(f"the budget stop for {stage.upper()} was shown: when the user answers, lm_api.py budget <run> --stage {stage} "
            f"--cap <the number they gave or chose>; then go on")
    nxt(f"STOP NOW - budget before {stage.upper()}: lm_api.py quote <run> --stage {stage} {quote_hint}, then say.py budget <run> "
        f"--stage {stage} --lang kr and write only its REPLY TEXT; wait for the cap")


def need_dict():
    """With a client dictionary: merged into the current taxonomy, conflicts asked once."""
    needs, conf, asked = dict_merge.status(run)
    if needs:
        nxt("dict_merge.py merge <run> (the client dictionary goes into the taxonomy; the LLM draft never overrides it)")
    if conf and not asked:
        nxt("STOP NOW - say.py dict_conflicts <run> --lang kr and write only its REPLY TEXT; wait; then "
            "dict_merge.py resolve <run> --keep client|union [--name ...]")


if "opened" not in meta.get("said", []):
    nxt("FIRST: write the fixed opening of SKILL.md (0. 最初に) as reply text, then say.py opened <run>")
print(f"R0 files: {len(g('r0_*.json'))} | R1 files: {len(g('r1_*.json'))}")
if not g("r1_*.json") and g("r0_*.json") and meta.get("seed") and not (T and head_words(T)) and \
        str(meta.get("input", "")).strip().lower() == str(meta["seed"]).strip().lower():
    nxt(f"R0 = R1 (the input is the broad keyword): lm_api.py promote <run> <the r0 file> r1_{meta['seed']}.json (0 credits), then go on")
if not g("r1_*.json"):
    if not meta.get("gl") or meta.get("output") not in ("excel", "report", "both"):
        nxt("say.py setup - --need market,output (only what the user has not said), write gl and output "
            "(excel | report | both) in run.json; lang is always kr")
    if not (os.environ.get("LM_API_BASE") and os.environ.get("LM_API_KEY")):
        nxt("STOP NOW - LM_API_BASE / LM_API_KEY are not set: say.py no_connector <run> --lang kr, write only its "
            "REPLY TEXT and stop. Never ask for the key in the conversation")
    need_budget("r1", "--seeds <number of R1 seeds> [--r0 when the input is narrower than the broad keyword]")
    if "intro" not in meta.get("said", []):
        nxt("R0 (SKILL.md: lm_api.py intent <run> r0_<input>.json --seeds ...) + probe.py, then say.py intro <run> --input ... --options \"recommended|...\" and wait; write the chosen seed in run.json")
    al = [a for a in (T.get("seed_aliases") or []) if str(a).strip()] if T else []
    if not applied(run, "seed"):
        nxt("BEFORE R1: aliases.py suggest <run> seed, keep only names people really use for the starting keyword "
            "(abbreviations, nicknames, other languages), curate/alias_seed.json, aliases.py apply <run> seed")
    if T and not head_words(T) and T.get("input_type") in ("ingredient", "scoped"):
        nxt("BEFORE R1: the scope keyword is rarely typed as a whole - write taxonomy `head` (the core word(s) people search with, "
            "all spellings) and `scope` (taxonomy-guide 'scope'), then R1")
    al = r1_seeds(T) if T else al
    nxt(f"R1 - lm_api.py intent <run> r1_<seed>.json --seeds \"{'|'.join(al)}\" (seed_aliases + head)")
if T and ctx_seeds(T) and not g("r1_ctx_*.json"):
    cs = ctx_seeds(T)
    nxt(f"R1 context call - lm_api.py intent <run> r1_ctx_<seed>.json --seeds \"{'|'.join(cs)}\" "
        f"(scope.context_seeds, {len(cs)})")
if g("r1_*.json") and not reviewed(run, "seed"):
    nxt("AFTER R1: aliases.py review <run> seed, put off-topic names under \"rejected\", aliases.py reject <run> seed")
if T and T.get("subcategories") and not applied(run, "sub"):
    nxt("BEFORE the subcategory stop: aliases.py suggest <run> sub, keep only names people really use (+ nicknames, "
        "other languages), curate/alias_sub.json, aliases.py apply <run> sub")
if not T or not T.get("subcategories"):
    nxt("write curate/taxonomy.json subcategories from R1 tails (taxonomy-guide)" +
        ("; a client dictionary is loaded - dict_merge.py merge <run> after writing them" if os.path.exists(os.path.join(Cu, "client_dict.json")) else ""))
need_dict()
r2 = g("r2_*.json")
if not r2 and "subcats" not in meta.get("said", []):
    nxt("STOP NOW - run say.py subcats <run> --lang kr and write only its REPLY TEXT as your reply (never build "
        "the subcategory table yourself); wait for the user; apply the answer (no second showing), then R2")
print(f"subcategories: {len(T['subcategories'])} | R2 files: {len(r2)}")
if len(r2) < len(T["subcategories"]):
    need_budget("r2", "")
    nxt(f"R2 - {len(T['subcategories']) - len(r2)} subcategories not yet called: lm_api.py intent <run> r2_NN_<label>.json "
        f"--seeds \"<every spelling of that subcategory>\" (one call each)")
if len(r2) >= len(T["subcategories"]) and not reviewed(run, "sub"):
    nxt("AFTER R2: aliases.py review <run> sub, put off-topic names under \"rejected\", aliases.py reject <run> sub")
if not applied(run, "brand"):
    nxt("BEFORE the brand stop: aliases.py suggest <run> brand, keep only names people really use (+ nicknames, "
        "other languages), curate/alias_brand.json, aliases.py apply <run> brand")
need_dict()
conf = meta.get("brands_confirmed", False)
print(f"brand list confirmed by user: {conf} | makers {len(T.get('makers', []))}")
if not conf:  # brand gaps need a classification of what R1 + R2 brought, with the makers written so far
    _cp, _tp = os.path.join(W, "classified.json"), os.path.join(Cu, "taxonomy.json")
    _newest = max([os.path.getmtime(f) for f in g("r[12]_*.json")] + [os.path.getmtime(_tp)])
    if not os.path.exists(_cp) or os.path.getmtime(_cp) < _newest:
        nxt("BEFORE the brand stop: merge.py <run> && classify.py <run> (0 credits), then brand_gaps.py scan <run> --stage brand")
if not conf and brand_gaps.unresolved(run, "brand"):
    nxt("BEFORE the brand stop: " + brand_gaps.stop_text(run, "brand", brand_gaps.unresolved(run, "brand")))
if not conf:
    nxt("STOP NOW - run say.py brands <run> --lang kr and write only its REPLY TEXT as your reply. Never build "
        "the brand / product line table yourself (no script of your own, no summary). Wait for the user; apply the answer "
        "(import files first), say.py brands again only if files changed the list, else set \"brands_confirmed\": true")
plan_p = os.path.join(W, "r3_plan.json")
if not os.path.exists(plan_p):
    nxt("merge.py + classify.py, then seeds_r3.py <run> to plan R3")
plan = json.load(open(plan_p, encoding="utf-8"))
done3 = {os.path.basename(f) for f in g("r3_*.json")}
left3 = [p for p in plan if p["file"] not in done3]
print(f"R3: {len(plan) - len(left3)}/{len(plan)} calls done")
capped = []
for p_ in plan:
    f = os.path.join(D, p_["file"])
    if os.path.exists(f) and len(json.load(open(f, encoding="utf-8"))) >= 10000 and len(p_["models"]) > 1:
        stem = p_["file"][:5]  # r3_NN
        if not glob.glob(os.path.join(D, stem + "[a-z]_*.json")):
            capped.append(p_["file"])
if capped:
    nxt(f"R3 - {capped[0]} returned 10,000 (per-call limit): split its models in halves (r3_NNa_*, r3_NNb_*), down to one model per call")
if left3:
    need_budget("r3", "")
    nxt(f"R3 - lm_api.py plan <run> --all ({len(left3)} planned calls left, one at a time; it stops at the cap)")
if not reviewed(run, "brand"):
    nxt("AFTER R3: aliases.py review <run> brand, put off-topic names under \"rejected\", aliases.py reject <run> brand")
if not knowledge_checked(run):
    nxt("AFTER R3: knowledge.py check <run> (drops brands / lines that no keyword holds), then classify.py")
kp, cp = os.path.join(W, "keywords.json"), os.path.join(W, "classified.json")
newest = max((os.path.getmtime(f) for f in g("r*.json")), default=0)
if not os.path.exists(cp) or not os.path.exists(kp) or newest > os.path.getmtime(kp) or os.path.getmtime(kp) > os.path.getmtime(cp):
    nxt("merge.py + classify.py (fix taxonomy with the leftover-words list)")
print("collection R0~R3 complete")
if "collected" not in meta.get("said", []):
    nxt("checks (SKILL.md 分類の検査), then say.py collected <run> (stops only for new Query Finder lines)")
kw = json.load(open(os.path.join(W, "keywords.json"), encoding="utf-8")) if os.path.exists(os.path.join(W, "keywords.json")) else []
req = set()
for f in glob.glob(os.path.join(W, "batch_*.json")):
    req |= set(json.load(open(f, encoding="utf-8")))
import re as _re, unicodedata as _ud
_n = lambda k: _re.sub(r"\s+", " ", _ud.normalize("NFKC", str(k or "")).lower()).strip()
qf = set()  # keywords whose monthly volume came with a Query Finder file: not sent to keyword_info
for f in glob.glob(os.path.join(run, "data", "qfvol_*.json")):
    qf |= {_n(k) for k in json.load(open(f, encoding="utf-8")).get("vol", {})}
names = [x["kw"] for x in kw] if kw and isinstance(kw[0], dict) else list(kw)
if names and os.path.exists(cp):  # excluded keywords get no volume
    _ex = {r["kw"] for r in json.load(open(cp, encoding="utf-8"))["rows"] if r.get("excluded")}
    names = [k for k in names if k not in _ex]
left = len([k for k in names if k not in req and _n(k) not in qf])
said = meta.get("said", [])
print(f"keywords: {len(kw)} | requested from keyword_info: {len(req)} | left: {left}")
if left and not os.path.exists(os.path.join(D, "ki_status.json")):
    nxt("reference month before volume: lm_api.py refmonth <run> (0 credits)")
if left and "vol_ask" not in said and meta.get("output", "excel") != "report":
    nxt("classify.py -> build_xlsx.py (no volume yet - do NOT run vol.py parse now) -> recalc.py -> fix_outline.py "
        "--run <run> --lang kr: present that file with the text it prints, then go on to vol.py next")
if left:
    need_budget("vol", f"--keywords {left}")
    nxt(f"48-month volume - lm_api.py vol <run> --all ({left} keywords left, about {-(-left // 1000)} calls; no stops until the Excel)")
OUT = meta.get("output", "excel")
if OUT in ("report", "both"):
    cj = os.path.join(W, "coverage.json")
    vrows = os.path.join(W, "vol_rows.json")
    if not os.path.exists(cj) or (os.path.exists(vrows) and os.path.getmtime(cj) < os.path.getmtime(vrows)):
        nxt("vol.py parse -> classify.py -> coverage.py <run> (judge the boundary: SKILL.md «커버리지 판정»)")
    cv = json.load(open(cj, encoding="utf-8"))
    rounds_done = {os.path.basename(f)[:2] for f in g("r[4-6]_*.json")}
    if cv["verdict"] in ("한 라운드 더", "부분 도달") and "r6" not in rounds_done:
        plan_n = max([3] + [int(x[1]) for x in rounds_done]) + 1
        if not os.path.exists(os.path.join(W, f"r{plan_n}_plan.json")):
            nxt(f"coverage {cv['verdict']}: seeds_next.py <run>" + (" --nonbrand" if cv["verdict"] == "부분 도달" else "")
                + f" -> say.py coverage <run> (one line why) -> budget r{plan_n}")
        need_budget(f"r{plan_n}", "")
        nxt(f"lm_api.py intent <run> <file in work/r{plan_n}_plan.json> --seeds ... -> merge.py -> classify.py -> "
            "lm_api.py vol <run> --all (new keywords only) -> vol.py parse -> classify.py -> coverage.py")
    if cv["verdict"] == "보류":
        nxt("coverage 보류: a call reached 10,000 - split it (lm_api.py intent <run> r3_add_NN_... or the round's file "
            "a/b), merge -> classify -> vol -> coverage.py again")
    if not os.path.exists(os.path.join(W, "universe", "summary.json")) or \
            os.path.getmtime(os.path.join(W, "universe", "summary.json")) < os.path.getmtime(cj):
        nxt("export_universe.py <run> --out <output folder> -> write coverage_report.md from "
            "assets/coverage-report.template.md with work/universe/summary.json and work/coverage.txt only")
if OUT == "report":
    nxt("present keyword_universe.csv · trend.csv · coverage_report.md with say.py deliver_report <run> - nothing else")
nxt("vol.py parse -> classify.py -> brand_gaps.py check <run> --stage final (resolve every word it lists) -> build_xlsx.py -> recalc.py -> fix_outline.py --run <run> --lang kr: "
    "present that file with the text it prints - nothing else" + (" (and the CSV + report files, say.py deliver "
    "adds one line for them)" if OUT == "both" else ""))
