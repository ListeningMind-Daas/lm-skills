#!/usr/bin/env python3
"""Every word said to the user while the skill runs: the fixed text for each stop, from labels/keyword-dataset.messages.json.

usage: say.py <stop> <run|-> [--lang kr] [--input X] [--seed Y] [--options "a|b|c"] [--file F] [--reason R]

The greeting and the process overview are not here: they are the fixed opening in SKILL.md, written at the top of the
first reply before any tool call.

The user never sees this command's output. Write the part between "=== REPLY TEXT" and "=== END OF REPLY TEXT ==="
into the reply, word for word, as visible text. Then, if a "=== CHOICES" part follows, call the tappable-choice tool
once: each QUESTION line is one question (its text word for word), the OPTION lines under it are its choices.
When the output starts with NOT A STOP or ALREADY SAID, this is not a stop: say nothing and keep working.

stops (in run order; the conditions are checked here, so a stop cannot happen anywhere else). A stop that has
nothing to ask prints NOT A STOP and the run goes on.
  ask_input      no input keyword given                                                        -
  opened         right after the fixed opening (SKILL.md "0.") was written as reply text: records it, says
                 nothing. setup and intro refuse until it is recorded                                 once
  setup          before R0: market and / or output not given (--need market,output): choices only    -
  intro          after R0, before R1: the starting keyword                                      once
                 (--input X --options "recommended|other|..." from probe.py, recommended first).
                 When the recommended keyword is the input itself, it only says so (no wait): write the
                 input as seed and start R1. Otherwise a choice whose question carries the reason.
  subcats        subcategories set from R1, before R2 (+ Query Finder block when R1 returned 10,000) once
  brands         maker / line list to confirm (+ Query Finder lines for R1 / R2 calls of 10,000) once; again only when a
                 Query Finder file brought new brands / lines after it (the list changed)
  collected      R3 done, volumes not started, R3 calls of 10,000 not asked yet                once, only then
  qf_which       an uploaded file without its line number                                      after Query Finder lines, before volumes
  qf_column      qf_more.py import found no keyword column                                     after Query Finder lines, before volumes
  pause          this reply is near its tool-call limit and the work is not done: says which step  -
                 the run is at and asks for "continue" (the step comes from the run folder)
  context_end    the conversation cannot hold more                                             -
  vol_ask        collection and classification done, keywords without volume left, no keyword_info call yet:
                 present the Excel built without those volumes in the same reply; says the volume
                 lookup follows (no wait) - go straight on to vol.py next                          once
  deliver        with the Excel file (output excel | both)                                     once, after all volumes
  deliver_report with the CSV + coverage report (output report)                                once, after export_universe.py
  coverage       coverage verdict «한 라운드 더» · «부분 도달»: why one more round, right before its budget stop  once per round
  budget         before R1 (with R0), R2, R3 and the volume lookup: the credit quote               once per stage
                 (lm_api.py quote) and the cap to approve (--stage r1|r2|r3|vol; --over when a stage
                 stopped at the cap and needs a new one)
  dict_conflicts a client dictionary entry and the LLM draft disagree on the same name          once
  no_connector   LM_API_BASE / LM_API_KEY not set (never ask for the key in the conversation)   -
  tool_error     a call failed (--code HTTP status, --reason exactly as the API gave)          -
"""
import glob, importlib.util, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from seedlib import model_seeds, brand_seeds  # the brand table shows exactly what R3 will send
from aliases import applied, reviewed
from knowledge import checked as knowledge_checked
arg = lambda k, d=None: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
stop, run = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "-"
# language codes are kr | jp | us everywhere (market gl and sheet lang alike)
lang = "kr"  # 키트 화면은 한국어만 — --lang 은 받되 kr 로 고정한다(일본어 · 영어 문구는 미룸)
LBL = {"kr": "label_kr", "us": "label_us"}.get(lang)  # brand / company names in the conversation language
DSP = lang                                             # taxonomy display table for that language
M = json.load(open(os.path.join(HERE, "..", "assets", "labels", "keyword-dataset.messages.json"), encoding="utf-8"))[lang]


def company_on(T):
    """Company column: "on" / "off" as the user said at the brand stop, else auto = some company owns 2+ brands."""
    mode = T.get("company_column", "auto")
    if mode in ("on", "off"):
        return mode == "on"
    from collections import Counter
    n = Counter(m["company"] for m in T.get("makers", []) if m.get("company") and m.get("confirmed", True))
    return any(c >= 2 for c in n.values())


REPLY_HEAD = ("=== REPLY TEXT: the user cannot see this command's output. Write everything between the two === lines "
              "into your reply, word for word, as visible text ===")
REPLY_END = "=== END OF REPLY TEXT ==="
CHOICE_HEAD = ("=== CHOICES: call the tappable-choice tool once (after the reply text, if there is any). Each QUESTION line is "
               "one question - put its text in word for word - and the OPTION lines under it are its choices ===")


def out(text):
    if text.startswith(("NOT A STOP", "ALREADY SAID")):
        print(text)
        sys.exit(0)
    if text.startswith("QUESTION "):
        text = "\n" + text
    body, sep, choices = text.partition("\nQUESTION ")
    if body.strip():
        print(REPLY_HEAD + "\n" + body.strip() + "\n" + REPLY_END)
    if sep:
        print(CHOICE_HEAD + "\nQUESTION " + choices.strip())
    sys.exit(0)


def no(reason):
    out(f"NOT A STOP: {reason} - write nothing to the user: never make this stop's message, table or summary "
        f"yourself. Do what this line asks (if anything), then run this stop again; otherwise keep working")


D, W = os.path.join(run, "data"), os.path.join(run, "work")
rp = os.path.join(run, "run.json")
meta = json.load(open(rp, encoding="utf-8")) if os.path.exists(rp) else {}
said = meta.setdefault("said", [])
tp = os.path.join(run, "curate", "taxonomy.json")
T = json.load(open(tp, encoding="utf-8")) if os.path.exists(tp) else {}
g = lambda p: sorted(glob.glob(os.path.join(D, p)))
load = lambda p: json.load(open(p, encoding="utf-8"))


def record(key):
    said.append(key)
    save_meta()


def save_meta():
    if os.path.isdir(run):
        json.dump(meta, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)



if stop == "how_it_works":
    # the opening message · said before the run folder exists, so no run / meta is needed.
    # --ask adds the closing question, used only when the user gave no keyword.
    text = M["how_it_works"]
    if "--ask" in sys.argv:
        text += "\n\n" + M["how_it_works_ask"]
    out(text)
if stop == "opened":
    if run == "-" or not os.path.isdir(run):
        print("STOP: make the run folder first (mkdir -p <run>/data <run>/curate <run>/work), then say.py opened <run>")
        sys.exit(1)
    if "opened" not in said:
        said.append("opened")
        save_meta()
    print("OK - opening recorded. Say nothing more about it; go on (setup if market / language are missing, else R0)")
    sys.exit(0)
if stop in ("setup", "intro") and "opened" not in said:
    print("NOT A STOP YET: the opening has not been written. Run say.py how_it_works (add --ask when the user gave "
          "no keyword) and write its REPLY TEXT word for word, run say.py opened <run>, then run this stop again")
    sys.exit(0)
if stop in ("ask_input", "no_connector"):
    out(M[stop])  # no_connector: where to set LM_API_BASE / LM_API_KEY - the key is never taken in the conversation
if stop == "setup":
    need = [x for x in arg("--need", "market,output").split(",") if x]
    parts = []
    if "market" in need:
        parts.append(f"QUESTION {M['setup_market']}\n" + "\n".join(f"OPTION {o}" for o in M["market_options"]))
    if "output" in need:  # 결과물: 분류 엑셀 · CSV 와 커버리지 리포트 · 둘 다 → run.json "output": excel | report | both
        parts.append(f"QUESTION {M['setup_output']}\n" + "\n".join(f"OPTION {o}" for o in M["output_options"].values()))
    out("\n".join(parts).strip())
if stop == "tool_error":
    code = arg("--code", "")
    hint = M["tool_error_hint"].get(code) or (M["tool_error_hint"]["5xx"] if code.startswith("5") else "")
    out(M["tool_error"].format(code=code or "-", reason=arg("--reason", "")) + (("\n\n" + hint) if hint else ""))


def once(key):
    if key in said:
        no(f"ALREADY SAID: {key}")


def r3_complete():
    pp = os.path.join(W, "r3_plan.json")
    return os.path.exists(pp) and all(os.path.exists(os.path.join(D, p["file"])) for p in load(pp))





def volumes_started():
    return bool(glob.glob(os.path.join(W, "batch_*.json")))


def vol_counts():
    kws = [x["kw"] for x in load(os.path.join(W, "keywords.json"))] if os.path.exists(os.path.join(W, "keywords.json")) else []
    if kws and os.path.exists(os.path.join(W, "classified.json")):  # excluded keywords get no volume
        ex = {r["kw"] for r in load(os.path.join(W, "classified.json"))["rows"] if r.get("excluded")}
        kws = [k for k in kws if k not in ex]
    req = set()
    for f in glob.glob(os.path.join(W, "batch_*.json")):
        req |= set(load(f))
    done = len(g("vol_*.json"))
    import unicodedata
    n = lambda k: re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(k or "")).lower()).strip()
    qf = set()  # keywords whose monthly volume came with a Query Finder file
    for f in g("qfvol_*.json"):
        qf |= {n(k) for k in load(f).get("vol", {})}
    left = len([k for k in kws if k not in req and n(k) not in qf])
    return done, done + -(-left // 1000), left


def collected_keywords():
    """Keywords collected so far (R1~R3 files), most searched first within each file."""
    out = []
    for f in g("r*.json"):
        d = load(f)
        d = d.get("data", d) if isinstance(d, dict) else d
        out += [x["keyword"] if isinstance(x, dict) else x for x in d]
    return list(dict.fromkeys(out))


def qf_lines(rounds):
    """Query Finder lines of these rounds not shown yet and not imported: [(N, round, seeds, src)]."""
    spec = importlib.util.spec_from_file_location("qf_more", os.path.join(HERE, "qf_more.py"))
    qf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qf)
    shown = set(meta.get("qf_shown", [])) | set(meta.get("qf_imported_lines", []))
    return [x for x in qf.groups(run) if x[1] in rounds and x[0] not in shown]


def qf_block(lines, lead):
    """The Query Finder add-on: one lead sentence, then the seeds as comma-separated code blocks to copy into Query
    Finder (it takes up to 100 keywords per search, so one block = one search = one file). Blocks are recorded in
    run.json "qf_blocks" so qf_more.py can tell which block an uploaded file answers."""
    meta["qf_shown"] = sorted(set(meta.get("qf_shown", [])) | {x[0] for x in lines})
    blocks, cur = [], []
    for N, rnd, seeds, _ in lines:
        if cur and sum(len(x[2]) for x in cur) + len(seeds) > 100:
            blocks.append(cur)
            cur = []
        cur.append((N, rnd, seeds))
    if cur:
        blocks.append(cur)
    texts = []
    for b in blocks:
        seeds = list(dict.fromkeys(sd for _, _, ss in b for sd in ss))[:100]
        meta.setdefault("qf_blocks", []).append({"id": len(meta.get("qf_blocks", [])) + 1, "lines": [x[0] for x in b],
                                                  "rounds": sorted({x[1] for x in b}), "seeds": seeds})
        texts.append("```\n" + ", ".join(seeds) + "\n```")
    return M[lead] + (" " + M["qf_multi"] if len(texts) > 1 else "") + "\n\n" + "\n\n".join(texts)


def fmt(n):
    return f"{n:,}" if isinstance(n, (int, float)) else "-"


def money(n):
    """Credits in money only when the user gave a price (run.json credit_price · credit_currency)."""
    p = meta.get("credit_price")
    return M["budget_money"].format(amount=f"{n * p:,.0f}", cur=meta.get("credit_currency", "")) if p and isinstance(n, (int, float)) else ""


if stop == "budget":
    st = arg("--stage", "")
    if st not in ("r1", "r2", "r3", "r4", "r5", "r6", "vol"):
        no("budget needs --stage r1|r2|r3|r4|r5|r6|vol")
    over = "--over" in sys.argv
    key = f"budget_{st}" + ("_over" if over else "")
    qp = os.path.join(W, f"quote_{st}.json")
    if not os.path.exists(qp):
        no(f"no quote for {st} - lm_api.py quote <run> --stage {st} first")
    if load(qp).get("estimate", 0) <= 0 and st != "vol":
        # 2026-12-09 실측: R3 계획 전에 견적을 내면 0이 나오고, 그 0을 보인 것으로 기록돼 진짜 견적을 못 보였다
        no(f"the {st} quote is 0 - the plan is missing; make it, quote again, then run this stop (nothing recorded)")
    bp = os.path.join(W, "budget.json")
    bj = load(bp) if os.path.exists(bp) else {"stages": {}}
    if st in bj.get("stages", {}) and not over:
        no(f"stage {st} already has an approved cap - go on")
    if key in said and not over:
        no("ALREADY SAID: the budget question for this stage is open - apply the user's answer with lm_api.py budget")
    q = load(qp)
    if os.path.getmtime(qp) < max([os.path.getmtime(f) for f in g("*.json")] + [0]) and st != "r1":
        no(f"the quote is older than the data - lm_api.py quote <run> --stage {st} again")
    sug = q["spent"] + q["estimate"]
    sug = int(-(-sug * 1.2 // 1000) * 1000)  # 20% headroom, rounded up to 1,000
    mx = int(-(-(q["spent"] + q["max"]) // 1000) * 1000)
    text = M["budget_over" if over else "budget"].format(
        stage=M["budget_stage"][st], detail=q["detail"], est=fmt(q["estimate"]), max=fmt(q["max"]),
        spent=fmt(q["spent"]), cap=fmt(q.get("cap")), est_money=money(q["estimate"]), spent_money=money(q["spent"]),
        host=meta.get("api_host") or "-")
    text += "\n\n" + M["budget_formula"]
    opts = list(dict.fromkeys([f"{sug:,}", f"{mx:,}"]))
    text += f"\nQUESTION {M['budget_q']}\n" + "\n".join(f"OPTION {o}" for o in opts) + f"\nOPTION {M['budget_stop']}"
    record(key)
    out(text)

if stop == "dict_conflicts":
    sp_ = os.path.join(W, "dict_merge.json")
    st_ = load(sp_) if os.path.exists(sp_) else {}
    conf = st_.get("conflicts") or []
    if not conf:
        no("no open dictionary conflicts - go on")
    if st_.get("asked"):
        no("ALREADY SAID: the conflicts were asked - apply the answer with dict_merge.py resolve")
    kind = M["dict_kind"]
    rows = [f"| {kind.get(c['kind'], c['kind'])} | {c['name']} | {', '.join(c['client'][:8])} | {', '.join(c['llm_only'][:8])} |"
            for c in conf]
    h = M["dict_conflicts_head"]
    text = (M["dict_conflicts"].format(n=len(conf)) + f"\n\n| {' | '.join(h)} |\n|" + "---|" * len(h) + "\n" + "\n".join(rows)
            + f"\nQUESTION {M['dict_conflicts_q']}\n" + "\n".join(f"OPTION {o}" for o in M["dict_conflicts_options"]))
    st_["asked"] = True
    json.dump(st_, open(sp_, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    out(text)


def client_note(kind):
    """With a client dictionary the stops ask only about entries from outside it; one line says the rest is used as is."""
    if not os.path.exists(os.path.join(run, "curate", "client_dict.json")):
        return ""
    if kind == "subcats":
        n = sum(1 for s_ in T.get("subcategories", []) if s_.get("source") == "client")
    else:
        n = sum(1 for m in T.get("makers", []) if m.get("source") == "client") + \
            sum(1 for m in T.get("makers", []) for md in m.get("models", []) if md.get("source") == "client")
    return ("\n\n" + M["dict_note"].format(n=n)) if n else ""


def brand_snapshot():
    return sorted([m["name"] for m in T.get("makers", [])] + [f'{m["name"]}/{md["name"]}' for m in T.get("makers", []) for md in m.get("models", [])])


def newest_qf_import():
    fs = glob.glob(os.path.join(D, "r*_qf_*.json"))
    return max((os.path.getmtime(f) for f in fs), default=0)


if stop == "subcats":
    once("subcats")
    if not g("r1_*.json"):
        no("R1 has not run")
    if "brands" in said:
        no("the brand list was already shown")
    if not reviewed(run, "seed"):
        no("the starting keyword's names were not reviewed after R1 - aliases.py review <run> seed, then reject")
    if not applied(run, "sub"):
        no("subcategory names are not added yet - aliases.py suggest <run> sub, judge them, write "
           "curate/alias_sub.json, aliases.py apply <run> sub, then this stop again")
    if not T.get("subcategories"):
        no("curate/taxonomy.json has no subcategories yet")
    if not T.get("subcategory_axis"):
        no("taxonomy has no subcategory_axis - choose ONE axis that divides the product itself (SKILL.md "
           "'Building subcategories'), make every non-adjacent subcategory a value of it, leave other axes out")
    mp = os.path.join(W, "mece.json")
    if not os.path.exists(mp) or os.path.getmtime(mp) < os.path.getmtime(tp):
        no("run merge.py + classify.py after the last taxonomy change - the MECE check reads work/mece.json")
    mc = load(mp)
    if mc.get("overlap_rate", 0) > 0.03:
        no(f"{mc['overlap_rate']:.1%} of keywords match 2+ subcategories of the axis - axes are mixed or values overlap. "
           f"Top pairs: " + "; ".join(f"{p} ({n})" for p, n, _ in mc.get("pairs", [])[:5]) +
           ". Fix the axis (drop the words of the other axis from the patterns, or merge overlapping values), classify again")
    alts = T.get("axis_alternatives") or []
    if not alts or len(alts) > 3 or any(not all(str(a.get(k, "")).strip() for k in ("axis", "values", "fit")) for a in alts):
        no("taxonomy needs axis_alternatives: 1-3 other axes the market could be split on, each {axis, values, fit} "
           "written in the CONVERSATION language, fit = what splitting this way lets the user see, phrased as a proposal (taxonomy-guide 'axis_alternatives'); the stop shows them "
           "after the table as an optional note")
    kws = collected_keywords()
    rows = []
    for sc in T["subcategories"]:
        if sc.get("source") == "client":
            continue  # the client's dictionary decided it: not asked again
        name = sc["name"]
        if DSP and T.get("display", {}).get(DSP, {}).get(name):
            name = f'{name} ({T["display"][DSP][name]})'
        if sc.get("adjacent"):
            name = f'{name} {M["subcats_adjacent"]}'
        rows.append(f'| {name} | {", ".join(sc.get("seeds") or [sc["name"]])} |')
    h = M["subcats_table_head"]
    axis = T["subcategory_axis"]
    if DSP and T.get("display", {}).get(DSP, {}).get(axis):
        axis = T["display"][DSP][axis]
    fac = [f["name"] for f in T.get("facets", [])]
    text = (M["subcats"].format(seed=meta.get("seed") or T.get("seed", ""), n=f"{len(kws):,}", k=len(T["subcategories"]))
            + "\n\n" + M["subcats_axis"].format(axis=axis)
            + ((f"\n\n| {h[0]} | {h[1]} |\n|---|---|\n" + "\n".join(rows)) if rows else "") + client_note("subcats"))
    lines = qf_lines({"r1"})  # R1 returned 10,000: ask now - the subcategories (and R2) are built on R1
    if lines:
        text += "\n\n" + qf_block(lines, "qf_more_brands")
    text += "\n\n" + M["subcats_alt_head"] + "\n" + "\n".join(
        M["subcats_alt_line"].format(**{k: str(a[k]).strip() for k in ("axis", "values", "fit")}) for a in alts)
    text += "\n\n" + M["subcats_end"]
    record("subcats")
    out(text)

if stop == "intro":
    once("intro")
    if g("r1_*.json"):
        no("R1 has already run")
    inp = arg("--input") or meta.get("input", "")
    opts = [o.strip() for o in arg("--options", "").split("|") if o.strip()][:4]
    gl, sheet = meta.get("gl"), meta.get("lang")
    if gl not in ("jp", "kr", "us") or sheet not in ("jp", "kr", "us"):
        no("run.json needs gl (jp | kr | us) and lang (jp | kr | us) first - say.py setup")
    if not inp or not opts:
        no("intro needs --input and --options (recommended starting keyword first) from probe.py")
    same = opts[0].strip().lower() == inp.strip().lower()
    if not same and len(opts) < 2:
        no("a recommended keyword other than the input needs 2-4 --options to choose from")
    record("intro")
    if same:  # nothing to choose: say it and go
        out(M["intro_go"].format(seed=opts[0]))
    out(f"QUESTION {M['intro_q'].format(seed=opts[0], input=inp)}\n" + "\n".join(f"OPTION {o}" for o in opts))

def review_block(label, name, item, aliases, is_model, kws):
    """A review item in the fixed form. The LLM writes about / if_in / if_out; the counts, examples, the extra
    collection and how to answer come from here, so they cannot be wrong."""
    r = item["review"]
    if not isinstance(r, dict) or not all(str(r.get(k, "")).strip() for k in ("about", "if_in", "if_out")):
        no(f'review of {label} must be {{"about": ..., "if_in": ..., "if_out": ...}} (SKILL.md) - fix taxonomy, then say.py brands again')
    sq = lambda x: x.lower().replace(" ", "")
    al = [sq(a) for a in aliases if a]
    hit = [k for k in kws if any(a in sq(k) for a in al)]
    data = (M["review_data_line"].format(total=f"{len(kws):,}", n=f"{len(hit):,}", ex=", ".join(f"`{k}`" for k in hit[:3]))
            if hit else M["review_data_none"].format(total=f"{len(kws):,}"))
    extra = M["review_in_model"].format(name=name) if is_model else M["review_in_maker"]
    return (f"**{label}**\n"
            f"- {M['review_about']}: {r['about'].strip()}\n"
            f"- {M['review_data']}: {data}\n"
            f"- {M['review_in']}: {extra} {r['if_in'].strip()}\n"
            f"- {M['review_out']}: {M['review_out_fixed']} {r['if_out'].strip()}\n"
            f"- {M['review_answer']}: {M['review_answer_line'].format(name=name)}")


if stop == "brands":
    if meta.get("brands_confirmed"):
        no("the brand list is already confirmed")
    if not T.get("makers"):
        no("curate/taxonomy.json has no makers yet")
    if not reviewed(run, "sub"):
        no("the subcategory names were not reviewed after R2 - aliases.py review <run> sub, then reject")
    if not applied(run, "brand"):
        no("brand / line names are not added yet - aliases.py suggest <run> brand, judge them, write "
           "curate/alias_brand.json, aliases.py apply <run> brand, then this stop again")
    if "subcats" not in said:
        no("the subcategories have not been confirmed - say.py subcats first (the user confirms them before R2 and "
           "before any brand list)")
    if not g("r2_*.json"):
        no("R2 has not run - the brand list comes from R1 and R2")
    if "brands" in said:
        if not (newest_qf_import() > meta.get("brands_at", 0) and brand_snapshot() != meta.get("brands_snapshot")):
            no("the list was already shown: apply the user's answer, set brands_confirmed and go on "
               "(show it again only when a Query Finder file brought new brands or lines)")
        old = set(meta.get("brands_snapshot", []))
        new = [x for x in brand_snapshot() if x not in old]
        head = M["brands_from_files"].format(b=sum("/" not in x for x in new), l=sum("/" in x for x in new))
    else:
        mk = [m for m in T["makers"] if m.get("confirmed", True)]
        head = M["brands"].format(seed=meta.get("seed") or T.get("seed", ""), n=f"{len(collected_keywords()):,}",
                                  k=len(T.get("subcategories", [])), b=len(mk), l=sum(len(m.get("models", [])) for m in mk))
    disp = lambda m: (m.get(LBL) if LBL else None) or m["name"]
    co_on = company_on(T)
    rows = []
    review = []
    kws = collected_keywords()
    for m in T["makers"]:
        if not m.get("confirmed", True):
            continue
        if m.get("source") == "client" and all(md.get("source") == "client" for md in m.get("models", [])):
            continue  # all from the client's dictionary: not asked again
        mds = [md for md in m.get("models", []) if md.get("source") != "client"]
        send = list(dict.fromkeys((brand_seeds(m, T) if m.get("source") != "client" else []) +
                                  [k for md in mds if md.get("seed") is not False for k in model_seeds(m, md)]))
        comp_ = m.get("company") or "-"
        if LBL:
            comp_ = next(((c.get(LBL) or c["name"]) for c in T.get("companies", []) if c["name"] == m.get("company")), comp_)
        rows.append((f"| {comp_} " if co_on else "") + f"| {disp(m)} | {', '.join(send)} |")
        if m.get("review"):
            review.append(review_block(disp(m), m["name"], m, m["aliases"], False, kws))
        for md in m.get("models", []):
            if md.get("review"):
                review.append(review_block(f"{disp(m)} {md['name']}", md["name"], md, md["aliases"], True, kws))
    h = M["brands_table_head"]
    hh = h if co_on else h[1:]
    text = head + (("\n\n| " + " | ".join(hh) + " |\n|" + "---|" * len(hh) + "\n" + "\n".join(rows)) if rows else "") \
        + client_note("brands")
    if review:
        text += f"\n\n{M['brands_review_head']}\n\n" + "\n\n".join(review)
    lines = qf_lines({"r1", "r2"})  # R2 calls of 10,000 (and R1, if it was not asked at the subcategory stop)
    if lines:
        text += "\n\n" + qf_block(lines, "qf_more_brands")
    text += "\n\n" + M["brands_end"]
    import time
    meta["brands_at"] = time.time()
    meta["brands_snapshot"] = brand_snapshot()
    record("brands")
    out(text)

if stop == "collected":
    once("collected")
    if not r3_complete():
        no("R3 is not finished")
    if not reviewed(run, "brand"):
        no("the brand / line names were not reviewed after R3 - aliases.py review <run> brand, then reject")
    if not knowledge_checked(run):
        no("brands / lines without keywords were not checked after R3 - knowledge.py check <run>, then classify.py")
    if volumes_started():
        no("volumes have already started")
    lines = qf_lines({"r1", "r2", "r3"})
    if not lines:
        record("collected")  # passed: nothing to ask
        no("no new Query Finder lines - go on")
    text = (M["collected"].format(n=f"{len(collected_keywords()):,}") + "\n\n" + qf_block(lines, "qf_more_keywords")
            + "\n\n" + M["go_line"])
    meta["qf_suggested"] = True
    record("collected")
    out(text)

if stop in ("qf_which", "qf_column"):
    if not meta.get("qf_shown"):
        no("no Query Finder lines were shown")
    if volumes_started():
        no("volumes have already started")
    text = M[stop].format(file=os.path.basename(arg("--file", "")))
    if stop == "qf_which":  # choices = the blocks not imported yet, by their first keywords
        left = [b for b in meta.get("qf_blocks", []) if b["id"] not in meta.get("qf_imported_blocks", [])]
        text += f"\nQUESTION {M['qf_which_q']}\n" + "\n".join(
            f"OPTION {', '.join(b['seeds'][:3])}" + (M["qf_which_more"].format(n=len(b["seeds"]) - 3) if len(b["seeds"]) > 3 else "")
            for b in left)
    out(text)

if stop == "vol_ask":
    once("vol_ask")
    if not r3_complete():
        no("R3 is not finished")
    if volumes_started():
        no("keyword_info calls have already started")
    done, total, left = vol_counts()
    if not left:
        no("every keyword already has its volume (Query Finder files) - build the Excel and say.py deliver")
    record("vol_ask")
    out(M["vol_ask"].format(n=f"{left:,}", calls=f"{-(-left // 1000):,}"))

def stage_index():
    """The step the work is at (pause) or will resume from (context_end)."""
    subs = T.get("subcategories", [])
    if not g("r1_*.json"):
        return 0
    if len(g("r2_*.json")) < len(subs) or not subs:
        return 2 if "subcats" in said else 1
    if not meta.get("brands_confirmed"):
        return 3
    if not r3_complete():
        return 4
    if not volumes_started() and "vol_ask" not in said:
        return 5
    return 6


if stop == "pause":
    out(M["pause"].format(stage=M["stages"][stage_index()]))

if stop == "context_end":
    # Pack the whole run folder (data incl. the user's Query Finder files, curate, work) so a new conversation can
    # pick it up: the user uploads the zip and types "/map-your-market 이어서".
    import zipfile
    out_dir = arg("--out-dir", os.path.join(os.path.dirname(os.path.abspath(run)), "out"))
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.basename(os.path.normpath(run))
    zp = os.path.join(out_dir, base + ".zip")
    parent = os.path.dirname(os.path.abspath(run))
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(os.path.abspath(run)):
            for f in files:
                full = os.path.join(root, f)
                z.write(full, os.path.relpath(full, parent))
    print(f"FILE: call present_files with {zp} in this same reply, then write the reply text below and stop")
    if stage_index() == 6 and vol_counts()[2] > 0:
        # at the volume step: offer the Query Finder web route with the reviewed seed blocks, or N more conversations
        import math, unicodedata
        n = lambda k: re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(k or "")).lower()).strip()
        sq = lambda x: re.sub(r"[\s\-]", "", n(x))
        rows = load(os.path.join(W, "classified.json"))["rows"]
        req = set()
        for f in glob.glob(os.path.join(W, "batch_*.json")):
            req |= set(load(f))
        qf = set()
        for f in g("qfvol_*.json"):
            qf |= {n(k) for k in load(f).get("vol", {})}
        left = [r["kw"] for r in rows if not r["excluded"] and r["kw"] not in req and n(r["kw"]) not in qf]
        bp = os.path.join(run, "curate", "qf_vol_blocks.json")
        if not os.path.exists(bp):
            os.remove(zp)
            no("at the volume step the stop offers Query Finder seed blocks: qf_more.py volplan <run>, review the seeds "
               "(drop generic fragments, keep product / line / brand words, one topic per block, spaced and unspaced "
               "variants), write curate/qf_vol_blocks.json as {\"blocks\": [{\"name\": ..., \"seeds\": [...]}]} "
               "(max 100 seeds a block), then context_end again")
        blocks = load(bp)["blocks"]
        flat = [(k, sq(k)) for k in left]
        cov = set()
        for b in blocks:
            ss = [sq(x) for x in b["seeds"]]
            cov |= {k for k, f in flat if any(x and x in f for x in ss)}
        calls = -(-len(left) // 1000)
        rest_calls = -(-(len(left) - len(cov)) // 1000)
        txt = "\n\n".join(M["vol_block"].format(i=i, name=b["name"]) + "\n```\n" + ", ".join(b["seeds"]) + "\n```"
                           for i, b in enumerate(blocks, 1))
        unit = (load(os.path.join(W, "budget.json")) if os.path.exists(os.path.join(W, "budget.json")) else {}).get("ads_info_unit") or 1
        out(M["context_end_vol"].format(zip=base + ".zip", left=f"{len(left):,}", covered=f"{len(cov):,}",
                                        rest=f"{len(left) - len(cov):,}", rest_calls=rest_calls, blocks=txt, nb=len(blocks),
                                        credits=f"{round(len(left) * unit):,}", rest_credits=f"{round((len(left) - len(cov)) * unit):,}",
                                        calls=calls, s_lo=max(1, math.ceil(calls / 5)), s_hi=max(1, math.ceil(calls / 2))))
    out(M["context_end"].format(zip=base + ".zip", stage=M["stages"][stage_index()]))

if stop == "deliver":
    once("deliver")
    done, total, left = vol_counts()
    if left:
        no(f"{left} keywords still have no volume request")
    # the final file only: every analysed keyword carries its 48 monthly numbers (vol.py parse -> classify.py ran)
    cp = os.path.join(W, "classified.json")
    C = load(cp) if os.path.exists(cp) else {"months": [], "rows": []}
    kept = [r for r in C["rows"] if not r["excluded"]]
    bad = [r["kw"] for r in kept if r.get("vol_status") not in ("measured", "not_in_db") or not r.get("vol")
           or len(r["vol"]) != len(C["months"])]
    if not C["months"] or bad:
        no(f"the volume is not in the data yet ({len(bad)} keywords without it) - vol.py parse, classify.py, then "
           f"build the Excel again (build_xlsx -> recalc -> fix_outline --run); never deliver a file without volume")
    record("deliver")
    if meta.get("output") == "both":
        if not os.path.exists(os.path.join(W, "universe", "summary.json")):
            no("output is both: export_universe.py and coverage_report.md first, then deliver")
        out(M["deliver"] + "\n\n" + M["deliver_both"])
    out(M["deliver"])  # fixed text (also written in SKILL.md): no summary of the results in chat

if stop == "deliver_report":
    once("deliver_report")
    if meta.get("output") != "report":
        no("deliver_report is for output=report; with excel or both use deliver")
    if not os.path.exists(os.path.join(W, "universe", "summary.json")):
        no("export_universe.py first, then write coverage_report.md")
    record("deliver_report")
    out(M["deliver_report"])

if stop == "coverage":
    # 커버리지 판정이 «한 라운드 더» · «부분 도달»일 때, 다음 확장 라운드의 견적(budget) 바로 앞에서 한 번 — 왜 더 모으는지 한 줄
    cp_ = os.path.join(W, "coverage.json")
    if not os.path.exists(cp_):
        no("coverage.py first")
    cv = load(cp_)
    if cv["verdict"] not in ("한 라운드 더", "부분 도달"):
        no(f"coverage verdict is {cv['verdict']} - no extra round")
    plans = sorted(glob.glob(os.path.join(W, "r[4-6]_plan.json")))
    if not plans:
        no("seeds_next.py first")
    plan = load(plans[-1])
    once(f"coverage_r{plan['round']}")
    record(f"coverage_r{plan['round']}")
    pct = lambda x: f"{x:.0%}" if isinstance(x, (int, float)) else "-"
    key = "coverage_more_nonbrand" if plan["mode"] == "nonbrand" else "coverage_more"
    share = cv["nonbrand_share"] if plan["mode"] == "nonbrand" else cv["share"]
    out(M[key].format(share=pct(share), threshold=pct(cv["threshold"]), n=len(plan["seeds"])))

sys.exit(__doc__)
