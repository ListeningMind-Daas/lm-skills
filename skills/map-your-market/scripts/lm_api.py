#!/usr/bin/env python3
"""The only place this skill talks to the network: ListeningMind DaaS REST API.

Every other script reads the files this one saves (data/*.json) and never calls the API.

    lm_api.py check   <run>                                  key and address set? (prints the host only)
    lm_api.py quote   <run> --stage r1|r2|r3|vol [--seeds N] [--keywords N]
                                                             credit estimate for the next stage -> work/quote_<stage>.json
    lm_api.py budget  <run> --stage r1|r2|r3|r4|r5|r6|vol --cap N     record the cap the user approved for that stage
    lm_api.py intent  <run> <file.json> --seeds "a|b|c"      POST /intent_finder/keyword_list -> data/<file.json>
    lm_api.py plan    <run> [--all]                          the next R3 plan entry (or every one left) through `intent`
    lm_api.py vol     <run> [--size 1000] [--all] [--monthly --from YYYY-MM --to YYYY-MM]
                                                             vol.py next -> POST /keyword_info (ads_info, default)
                                                             or /keyword_info/monthly_volume -> data/vol_NNN.json
    lm_api.py refmonth <run>                                 POST /keyword_info/status -> data/ki_status.json (no credits)
    lm_api.py promote <run> <r0_file.json> <r1_file.json>    copy the R0 response as the R1 response (no call)
    lm_api.py spent   <run>                                  credits spent in this run (sum of cost_detail.total_cost)

Rules (SKILL.md "Calls and credits")
- Address from LM_API_BASE (https only, host checked), key from LM_API_KEY. Nothing else: the key is never taken in
  the conversation, and neither the key nor any request header is written to the screen, the ledger, a response
  file, the Excel or the zip.
- One call at a time (a lock file in work/). 429 waits (Retry-After, else 15 s) and calls again; 5xx are retried
  twice. Any other error prints the status code and the reason the server gave, as given, and stops (exit 6).
- Cache: the run folder. The same endpoint + parameters already answered in this run is never bought again
  (work/cache/<hash>.json points at the saved file). A resumed run from a zip carries its cache.
- Ledger: work/ledger.jsonl, one line per call: file, endpoint, parameters (no key), sent keywords count,
  returned count, cost_detail.total_cost, status. Credits are reported only as the sum of cost_detail.total_cost
  (the account usage API mixes in other work and is never used).
- Budget: a stage (r1 = R0 + R1, r2, r3, r4~r6 = extra rounds for the coverage verdict, vol) runs only after the user approved a cap for it (`budget`).
  Before every call: spent + this call's estimate > cap -> stop (exit 4) before calling.

Exit codes: 0 ok · 2 cache hit (nothing bought) · 3 key / address missing or refused · 4 budget stop · 5 usage
            · 6 the API refused or failed (reason printed as given)

Test mode: LM_API_FIXTURES=<folder> answers from files or synthesises responses (no network, no credits).
"""
import argparse, contextlib, datetime, glob, hashlib, json, os, re, subprocess, sys, time, urllib.error, \
    urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))

# Credit formula (api-lock spec v1.0.29 · references/lm-data-contract.md §1)
IF_IN, IF_OUT = 30, 2           # intent_finder: 30 per seed sent + 2 per keyword returned
KI_ADS_INFO = 1                 # keyword_info ads_info: 1 per keyword requested (spec; confirmed on the first call)
MV_ROW = 1                      # keyword_info/monthly_volume: 1 per row returned (spelling-variant rows included)
MV_VARIANT_RATIO = 1.10         # [assumption] rows returned / keywords requested for monthly_volume
CAP = 10000                     # intent_finder per-call maximum
ENDPOINT = {"intent": "intent_finder/keyword_list", "ads_info": "keyword_info",
            "monthly": "keyword_info/monthly_volume", "status": "keyword_info/status"}
# hosts the key may be sent to; LM_API_ALLOW_HOST=<exact host> adds one (e.g. a partner deployment)
ALLOWED_HOST = re.compile(r"(^|\.)(listeningmind\.com|ascentlab\.io)$")
# r4 · r5 · r6 = 커버리지 판정 뒤의 확장 라운드(seeds_next.py) — 리포트 결과물일 때만, 라운드마다 따로 승인한다
EXPAND = ("r4", "r5", "r6")
STAGES = ("r1", "r2", "r3") + EXPAND + ("vol",)
# [assumption] expected keywords returned per intent_finder call before this run has its own measurements
DEFAULT_RETURN = {"r1": 10000, "r2": 2000, "r3": 1500}


def utf8_console():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def die(code, msg):
    print(msg, file=sys.stderr)
    sys.exit(code)


def jload(p, default=None):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def jdump(p, obj, indent=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)


def W(run, *p):
    return os.path.join(run, "work", *p)


def stage_of(name):
    """Which approved stage a data file belongs to."""
    if name.startswith(("r0_", "r1_")):
        return "r1"
    if name.startswith("r2_"):
        return "r2"
    if name.startswith("r3_"):
        return "r3"
    for st in EXPAND:
        if name.startswith(st + "_"):
            return st
    if name.startswith("vol_"):
        return "vol"
    return None


# ───────── address and key ─────────

def creds():
    """(base, key, host) from the environment only, or exit 3 with what is missing (never the values)."""
    base = os.environ.get("LM_API_BASE", "").strip().rstrip("/")
    key = os.environ.get("LM_API_KEY", "").strip()
    miss = [n for n, v in (("LM_API_BASE", base), ("LM_API_KEY", key)) if not v]
    if miss:
        die(3, "NO KEY: " + " · ".join(miss) + " not set - run say.py no_connector and stop. "
               "Never ask for the key in the conversation.")
    u = urllib.parse.urlparse(base)
    if u.scheme != "https" or not u.hostname:
        die(3, "REFUSED: LM_API_BASE must be an https address - the key is sent to it. Nothing called.")
    host = u.hostname.lower()
    extra = os.environ.get("LM_API_ALLOW_HOST", "").strip().lower()
    if not ALLOWED_HOST.search(host) and host != extra:
        die(3, f"REFUSED: host {host} is not a ListeningMind API host - the key is not sent there. "
               f"If this host is right, the user sets LM_API_ALLOW_HOST={host} themselves.")
    return base, key, host


def pin_host(run, host):
    """A run talks to one host. A different host later (another environment, another key) stops the call."""
    rp = os.path.join(run, "run.json")
    meta = jload(rp, {})
    if meta.get("api_host") and meta["api_host"] != host:
        die(3, f"REFUSED: this run was collected from {meta['api_host']}, LM_API_BASE now points at {host}. "
               f"Mixing environments mixes data and credits - set LM_API_BASE back, or start a new run.")
    if not meta.get("api_host"):
        meta["api_host"] = host
        jdump(rp, meta, indent=1)


def scrub(text, key):
    return text.replace(key, "***") if key else text


# ───────── ledger, cache, lock ─────────

def ledger(run):
    p = W(run, "ledger.jsonl")
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def spent(run):
    return sum(r.get("cost") or 0 for r in ledger(run))


def record(run, **row):
    os.makedirs(W(run), exist_ok=True)
    row = {"at": datetime.datetime.now().isoformat(timespec="seconds"), **row}
    with open(W(run, "ledger.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def cache_key(endpoint, params):
    clean = {k: v for k, v in params.items() if k != "user_query"}
    return hashlib.sha256(json.dumps([endpoint, clean], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]


@contextlib.contextmanager
def one_at_a_time(run):
    """Calls go out one at a time: parallel calls fail with 429 and buy nothing faster."""
    import fcntl
    os.makedirs(W(run), exist_ok=True)
    f = open(W(run, ".lm_api.lock"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        die(5, "BUSY: another lm_api.py call is running for this run - wait for it, never call in parallel")
    try:
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()


# ───────── budget ─────────

def budget(run):
    return jload(W(run, "budget.json"), {"cap": None, "stages": {}})


def expected_return(run, stage):
    """Keywords one intent_finder call of this stage is expected to return: this run's own measured mean for the
    stage when it has one, else the previous stage's, else the default [assumption]."""
    rows = [r for r in ledger(run) if r.get("endpoint") == ENDPOINT["intent"] and r.get("status") == "ok"]
    for st in (stage, {"r3": "r2", "r2": "r1", "r4": "r2", "r5": "r4", "r6": "r5"}.get(stage)):
        got = [r["returned"] for r in rows if r.get("stage") == st and r.get("returned") is not None]
        if got:
            return min(CAP, round(sum(got) / len(got))), f"measured mean of {len(got)} {st.upper()} call(s)"
    return DEFAULT_RETURN.get(stage, 2000), "[assumption] default"


def call_estimate(run, stage, n_seeds=0, n_keywords=0, monthly=False):
    if stage == "vol":
        unit = budget(run).get("ads_info_unit") or KI_ADS_INFO
        return round(n_keywords * (MV_ROW * MV_VARIANT_RATIO if monthly else unit))
    exp, _ = expected_return(run, stage)
    return IF_IN * n_seeds + IF_OUT * exp


def guard(run, stage, estimate, what):
    b = budget(run)
    st = b["stages"].get(stage)
    if not st or b.get("cap") is None:
        die(4, f"BUDGET STOP: stage {stage.upper()} has no approved cap - lm_api.py quote {run} --stage {stage}, "
               f"then say.py budget {run} --stage {stage} and wait for the user's cap. Nothing called.")
    s = spent(run)
    if s + estimate > b["cap"]:
        die(4, f"BUDGET STOP before {what}: spent {s:,} + this call's estimate {estimate:,} > cap {b['cap']:,}. "
               f"Nothing called. lm_api.py quote {run} --stage {stage}, then say.py budget {run} --stage {stage} "
               f"--over and wait for a new cap.")


# ───────── HTTP ─────────

def fixture(endpoint, payload):
    """Test mode: a saved file <fixtures>/<endpoint with / -> __>.json, else a synthetic response."""
    fx = os.environ["LM_API_FIXTURES"]
    p = os.path.join(fx, endpoint.replace("/", "__") + ".json")
    if os.path.exists(p):
        body = jload(p)
        if body.get("_http"):
            return body["_http"], body
        return 200, body
    kws = payload.get("keywords") or []
    if endpoint == ENDPOINT["intent"]:
        n = int(os.environ.get("LM_API_FIXTURE_RETURN", "40"))
        live = [k for k in kws if not k.startswith(("없는", "zz"))]   # seeds nobody searches: nothing comes back
        data = list(dict.fromkeys(f"{s} {t}" for s in live for t in
                                  [f"w{i}" for i in range(n // max(len(kws), 1) + 1)]))[:min(n, payload.get("limit", 100))]
        data = live + [d for d in data if d not in live]
        data = data[:payload.get("limit", 100)]
        # measured: a call that returns nothing costs 0; otherwise every seed sent is charged
        return 200, {"result": "OK", "data": data,
                     "cost_detail": {"input_count": len(kws) if data else 0, "output_count": len(data),
                                     "total_cost": (IF_IN * len(kws) + IF_OUT * len(data)) if data else 0}}
    if endpoint in (ENDPOINT["ads_info"], ENDPOINT["monthly"]):
        months = [f"{y}-{m:02d}" for y in range(2022, 2027) for m in range(1, 13)]
        months = months[months.index("2022-11"):months.index("2026-10") + 1]
        rows = []
        for i, k in enumerate(kws):
            h = int(hashlib.md5(k.encode()).hexdigest()[:4], 16)
            if h % 11 == 0:
                continue   # no row for some keywords: they get 0
            base = 10 + h % 900
            mv = [{"month": m, "gg": base, "nv": base * 2, "total": base * 3 + (j % 12) * 7} for j, m in enumerate(months)]
            rows.append({"keyword": k, "monthly_volume": mv})
        cost = len(kws) * KI_ADS_INFO if endpoint == ENDPOINT["ads_info"] else len(rows) * MV_ROW
        return 200, {"result": "OK", "data": rows, "cost_detail": {"input_count": len(kws), "total_cost": cost}}
    if endpoint == ENDPOINT["status"]:
        return 200, {"result": "OK", "data": {"google_month": "2026-10", "naver_month": "2026-11"},
                     "cost_detail": {"total_cost": 0}}   # measured response shape
    return 404, {"result": "FAILED", "reason": "unknown endpoint"}


def http(endpoint, payload, key, base):
    """-> (status code, parsed body, reason text). Retries 429 (waits) and 5xx (twice); nothing else."""
    if os.environ.get("LM_API_FIXTURES"):
        code, body = fixture(endpoint, payload)
        return code, body, (body.get("reason") or body.get("detail") or "") if isinstance(body, dict) else ""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    tries_429, tries_5xx = 0, 0
    while True:
        req = urllib.request.Request(f"{base}/{endpoint}", data=data, method="POST",
                                     headers={"LM-API-KEY": key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.status, json.loads(r.read().decode("utf-8")), ""
        except urllib.error.HTTPError as e:
            raw = scrub(e.read().decode("utf-8", "replace"), key)
            if e.code == 429 and tries_429 < 8:
                tries_429 += 1
                wait = e.headers.get("Retry-After")
                wait = int(wait) if wait and wait.isdigit() else 15
                print(f"429 Too Many Requests - waiting {wait} s, then the same call again ({tries_429}/8)")
                time.sleep(wait)
                continue
            if e.code >= 500 and tries_5xx < 2:
                tries_5xx += 1
                time.sleep(5 * tries_5xx)
                continue
            try:
                body = json.loads(raw)
            except ValueError:
                body = {"raw": raw[:2000]}
            reason = body.get("reason") or body.get("detail") or body.get("message") or body.get("raw") or ""
            return e.code, body, reason if isinstance(reason, str) else json.dumps(reason, ensure_ascii=False)
        except (urllib.error.URLError, TimeoutError) as e:
            if tries_5xx < 2:
                tries_5xx += 1
                time.sleep(5 * tries_5xx)
                continue
            return 0, {}, scrub(str(e), key)


def do_call(run, endpoint, payload, out_name, stage, estimate, seeds=None):
    """Cache -> budget -> call -> save -> ledger. Returns the saved body, or exits."""
    base, key, host = creds()
    pin_host(run, host)
    ck = cache_key(endpoint, payload)
    cp = W(run, "cache", ck + ".json")
    out = os.path.join(run, "data", out_name)
    hit = jload(cp)
    if hit and os.path.exists(os.path.join(run, "data", hit["file"])):
        src = os.path.join(run, "data", hit["file"])
        if hit["file"] != out_name:
            import shutil
            shutil.copyfile(src, out)
            for sub in ("meta", ):
                sp = os.path.join(run, "data", sub, hit["file"])
                if os.path.exists(sp):
                    shutil.copyfile(sp, os.path.join(run, "data", sub, out_name))
            if seeds:
                jdump(W(run, "seeds", out_name), seeds)
        record(run, file=out_name, endpoint=endpoint, stage=stage, status="cache", cost=0, cached_from=hit["file"])
        print(f"CACHE {out_name}: same call already answered in this run ({hit['file']}) - 0 credits")
        sys.exit(2)
    if os.path.exists(out):
        die(5, f"STOP: data/{out_name} exists from a different call - choose another file name "
               f"(r3_add_NN_<label>.json for an extra call). Nothing called.")
    if stage:
        guard(run, stage, estimate, out_name)
    with one_at_a_time(run):
        time.sleep(float(os.environ.get("LM_API_GAP", "0" if os.environ.get("LM_API_FIXTURES") else "1.5")))
        code, body, reason = http(endpoint, payload, key, base)
    ok = code == 200 and isinstance(body, dict) and str(body.get("result", "OK")).upper() in ("OK", "SUCCESS")
    cd = body.get("cost_detail") if isinstance(body, dict) else None
    cost = cd.get("total_cost") if isinstance(cd, dict) and isinstance(cd.get("total_cost"), (int, float)) else 0
    params = {k: v for k, v in payload.items() if k != "keywords"}
    if not ok:
        record(run, file=out_name, endpoint=endpoint, stage=stage, status=f"error {code}", cost=cost,
               params=params, sent=len(payload.get("keywords") or []), reason=reason[:500])
        die(6, f"API ERROR {code} on {out_name}: {reason or '(no reason given)'}\n"
               f"-> say.py tool_error {run} --code {code} --reason \"<the reason above, verbatim>\" and stop. "
               f"Never guess a cause the response does not state.")
    data = body.get("data")
    n = len(data) if isinstance(data, (list, dict)) else 0
    # the response as received, minus nothing: data in data/<file>, the rest of the envelope in data/meta/<file>
    jdump(out, data if data is not None else [])
    jdump(os.path.join(run, "data", "meta", out_name), {k: v for k, v in body.items() if k not in ("data", "used_credits")})   # account-wide monthly total: not this run's, not kept
    if seeds is not None:
        jdump(W(run, "seeds", out_name), seeds)
    jdump(cp, {"file": out_name, "endpoint": endpoint})
    row = record(run, file=out_name, endpoint=endpoint, stage=stage, status="ok" if n else "empty", cost=cost,
                 params=params, sent=len(payload.get("keywords") or []), returned=n)
    capped = "  << 10,000 (per-call maximum)" if endpoint == ENDPOINT["intent"] and n >= CAP else ""
    print(f"OK {out_name}: {n} items · {cost:,} credits · run total {spent(run):,}{capped}")
    return body, row


# ───────── commands ─────────

def cmd_check(a):
    _, _, host = creds()
    print(f"OK: LM_API_BASE host {host} (https) · LM_API_KEY set. The key is never printed or saved.")


def r3_left(run):
    plan = jload(W(run, "r3_plan.json"), [])
    done = {os.path.basename(f) for f in glob.glob(os.path.join(run, "data", "r3_*.json"))}
    return [p for p in plan if p["file"] not in done]


def vol_left(run):
    r = subprocess.run([sys.executable, os.path.join(HERE, "vol.py"), "count", run], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


def cmd_quote(a):
    run, st = a.run, a.stage
    b = budget(run)
    s = spent(run)
    exp, basis = expected_return(run, st) if st != "vol" else (None, "")
    if st == "r1":
        n = a.seeds or 0
        calls = 2 if a.r0 else 1
        est = IF_IN * n * calls + IF_OUT * min(exp, CAP) * calls
        mx = IF_IN * n * calls + IF_OUT * CAP * calls
        detail = f"시작 키워드 호출 최대 {calls}회 · 호출마다 키워드 {n}개"
    elif st == "r2":
        T = jload(os.path.join(run, "curate", "taxonomy.json"), {})
        subs = T.get("subcategories", [])
        n = a.seeds if a.seeds is not None else sum(len(x.get("seeds") or [x["name"]]) for x in subs)
        calls = a.calls or len(subs)
        est = IF_IN * n + IF_OUT * exp * calls
        mx = IF_IN * n + IF_OUT * CAP * calls
        detail = f"호출 {calls}회 · 보내는 키워드 {n}개"
    elif st == "r3":
        if not os.path.exists(W(run, "r3_plan.json")):
            die(5, f"STOP: no R3 plan - merge.py + classify.py, then seeds_r3.py {run} first (the quote needs the plan)")
        left = r3_left(run)
        n = a.seeds if a.seeds is not None else sum(len(p["seeds"]) for p in left)
        calls = len(left)
        exp_sum = sum(p.get("expected", exp) for p in left)
        est = IF_IN * n + IF_OUT * exp_sum
        mx = IF_IN * n + IF_OUT * CAP * calls
        detail = f"호출 {calls}회 · 보내는 키워드 {n}개"
    elif st in EXPAND:
        plan = jload(W(run, f"{st}_plan.json"))
        if not plan:
            die(5, f"STOP: no {st} plan - coverage.py, then seeds_next.py {run} first")
        n = len(plan["seeds"])
        # 확장 라운드는 수집 + 새 검색어의 검색량까지 한 단계로 본다(새 검색어 수 = 예상 반환 [가정: 이 실행의 R2 평균])
        unit = b.get("ads_info_unit") or KI_ADS_INFO
        est = IF_IN * n + IF_OUT * exp + round(unit * exp)
        mx = IF_IN * n + IF_OUT * CAP + round(unit * CAP)
        calls = 1
        detail = f"확장 호출 1회 · 보내는 키워드 {n}개 · 새로 나온 검색어의 검색량 포함"
    else:
        n = a.keywords if a.keywords is not None else (vol_left(run) or 0)
        unit = b.get("ads_info_unit") or KI_ADS_INFO
        est = round(n * (MV_ROW * MV_VARIANT_RATIO if a.monthly else unit))
        mx = est if not a.monthly else round(n * MV_ROW * 2)
        calls = -(-n // 1000)
        detail = f"검색어 {n:,}개 · 호출 {calls}회 · " + ("돌아온 행마다 1" if a.monthly else f"검색어마다 {unit}")
        basis = "keyword count"
    q = {"stage": st, "estimate": est, "max": mx, "spent": s, "cap": b.get("cap"), "detail": detail,
         "basis": basis, "expected_return_per_call": exp, "at": datetime.date.today().isoformat()}
    jdump(W(run, f"quote_{st}.json"), q, indent=1)
    print(json.dumps(q, ensure_ascii=False))


def cmd_budget(a):
    b = budget(a.run)
    q = jload(W(a.run, f"quote_{a.stage}.json"))
    if not q:
        die(5, f"STOP: no quote for {a.stage} - lm_api.py quote {a.run} --stage {a.stage} first")
    if a.cap < spent(a.run):
        die(5, f"STOP: cap {a.cap:,} is below what this run already spent ({spent(a.run):,})")
    b["cap"] = a.cap
    b["stages"][a.stage] = {"cap": a.cap, "quote": q["estimate"], "max": q["max"],
                            "at": datetime.datetime.now().isoformat(timespec="seconds")}
    jdump(W(a.run, "budget.json"), b, indent=1)
    warn = "" if a.cap >= q["spent"] + q["estimate"] else " - below spent + estimate: the stage may stop part way"
    print(f"OK budget: cap {a.cap:,} credits for the run (stage {a.stage.upper()} approved){warn}")


def intent_payload(run, seeds):
    meta = jload(os.path.join(run, "run.json"), {})
    gl = meta.get("gl") or (jload(os.path.join(run, "curate", "taxonomy.json"), {}) or {}).get("market")
    if not gl:
        die(5, "STOP: run.json has no gl (market) - say.py setup first")
    return {"keywords": seeds, "gl": gl, "limit": CAP, "volume_threshold": 0, "sort": "volume_avg"}


def mechanical_note(run, seeds):
    """Seeds that are the same search typed differently (case, width, separators) and not seen in the data so far:
    each costs 30 credits and the classifier already matches them (SKILL.md 'Spelling variants')."""
    sys.path.insert(0, HERE)
    from seedlib import mechanical_dupes
    dup = mechanical_dupes(run, seeds)
    if dup:
        print(f"NOTE: {len(dup)} seeds are separator / width / case forms of another seed and appear nowhere in the "
              f"data collected so far ({', '.join(dup[:8])}{' ...' if len(dup) > 8 else ''}) - "
              f"{IF_IN * len(dup)} credits. Next time leave such forms out of the seeds (keep them in aliases).")


def cmd_intent(a):
    seeds = list(dict.fromkeys(x.strip().lower() for x in a.seeds.split("|") if x.strip()))
    if not seeds:
        die(5, "STOP: --seeds \"kw1|kw2|...\" = every keyword to send in this call")
    if len(seeds) > 100:
        die(5, f"STOP: {len(seeds)} seeds - intent_finder takes at most 100 per call. Split them.")
    if not re.fullmatch(r"r[0-6]_[^/\\]+\.json", a.file):
        die(5, "STOP: file name is r0_<label>.json · r1_<seed>.json · r1_ctx_<seed>.json · r2_NN_<label>.json · "
               "r3_NN_<label>.json · r3_add_NN_<label>.json · r4_01_<mode>.json (r4~r6: seeds_next.py)")
    stage = stage_of(a.file)
    mechanical_note(a.run, seeds)
    est = call_estimate(a.run, stage, n_seeds=len(seeds))
    do_call(a.run, ENDPOINT["intent"], intent_payload(a.run, seeds), a.file, stage, est, seeds=seeds)
    if a.file.startswith("r1_"):
        T = jload(os.path.join(a.run, "curate", "taxonomy.json"), {})
        al = [x.lower() for x in (T.get("seed_aliases") or [])]
        if al and not a.file.startswith("r1_ctx_") and set(al) - set(seeds):
            print("NOTE: the keywords sent differ from taxonomy seed_aliases - make seed_aliases the list sent")
    if a.file[:3] in ("r0_", "r1_") and len(seeds) == 1:
        print("NOTE: only one seed was sent - the broad keyword call should carry all its spellings (SKILL.md R1)")


def cmd_plan(a):
    left = r3_left(a.run)
    if not left:
        print("R3 PLAN DONE")
        return
    for p in (left if a.all else left[:1]):
        mechanical_note(a.run, p["seeds"])
        est = IF_IN * len(p["seeds"]) + IF_OUT * p.get("expected", expected_return(a.run, "r3")[0])
        try:
            do_call(a.run, ENDPOINT["intent"], intent_payload(a.run, p["seeds"]), p["file"], "r3", est, seeds=p["seeds"])
        except SystemExit as e:
            if e.code != 2:
                raise
    print(f"R3: {len(r3_left(a.run))} planned calls left")


def cmd_vol(a):
    meta = jload(os.path.join(a.run, "run.json"), {})
    gl = meta.get("gl")
    while True:
        r = subprocess.run([sys.executable, os.path.join(HERE, "vol.py"), "next", a.run, str(a.size)],
                           capture_output=True, text=True)
        if r.returncode:
            die(5, r.stdout + r.stderr)
        first = r.stdout.strip().splitlines()[0]
        if first.startswith("ALL REQUESTED"):
            print("ALL REQUESTED - vol.py parse comes next (build_xlsx.py runs it)")
            return
        bpath = first.split(":")[0]
        kws = jload(bpath)
        n = re.search(r"batch_(\d+)\.json", bpath).group(1)
        name = f"vol_{n}.json"
        if a.monthly:
            payload = {"keywords": kws, "gl": gl}
            if a.date_from:
                payload["date_from"] = a.date_from
            if a.date_to:
                payload["date_to"] = a.date_to
            ep = ENDPOINT["monthly"]
        else:
            payload = {"keywords": kws, "gl": gl, "data_type": "ads_info"}
            ep = ENDPOINT["ads_info"]
        est = call_estimate(a.run, "vol", n_keywords=len(kws), monthly=a.monthly)
        try:
            body, row = do_call(a.run, ep, payload, name, "vol", est)
        except SystemExit as e:
            if e.code == 2:   # cache hit: the batch is answered, go on
                continue
            os.remove(bpath)  # not called: the batch is free again
            raise
        b = budget(a.run)
        if not a.monthly and not b.get("ads_info_unit") and kws:
            unit = round(row["cost"] / len(kws), 3)
            b["ads_info_unit"] = unit
            jdump(W(a.run, "budget.json"), b, indent=1)
            print(f"ads_info price confirmed on this host: {unit} credits per keyword (cost_detail ÷ keywords)")
            if unit > KI_ADS_INFO:
                die(4, f"BUDGET STOP: ads_info costs {unit} per keyword here, the quote used {KI_ADS_INFO}. "
                       f"lm_api.py quote {a.run} --stage vol, then say.py budget {a.run} --stage vol --over")
        if not a.all:
            return


def cmd_refmonth(a):
    body, _ = do_call(a.run, ENDPOINT["status"], {}, "ki_status.json", None, 0)
    d = body.get("data") if isinstance(body, dict) else body
    eng = {k[:-6]: v for k, v in (d.items() if isinstance(d, dict) else []) if k.endswith("_month") and v}
    if eng:
        print("keyword_info status: latest month per engine " + " · ".join(f"{k} {v}" for k, v in sorted(eng.items())))
        return
    months = sorted(set(re.findall(r"\b(20\d\d-[01]\d)", json.dumps(d, ensure_ascii=False))))
    print(f"keyword_info status: latest month in the index {months[-1] if months else '(not found in the response)'}")


def cmd_promote(a):
    import shutil
    src, dst = os.path.join(a.run, "data", a.r0), os.path.join(a.run, "data", a.r1)
    if not os.path.exists(src):
        die(5, f"STOP: data/{a.r0} missing")
    shutil.copyfile(src, dst)
    for sub in ("meta",):
        if os.path.exists(os.path.join(a.run, "data", sub, a.r0)):
            shutil.copyfile(os.path.join(a.run, "data", sub, a.r0), os.path.join(a.run, "data", sub, a.r1))
    if os.path.exists(W(a.run, "seeds", a.r0)):
        shutil.copyfile(W(a.run, "seeds", a.r0), W(a.run, "seeds", a.r1))
    record(a.run, file=a.r1, endpoint=ENDPOINT["intent"], stage="r1", status="copy", cost=0, cached_from=a.r0)
    print(f"OK {a.r1}: the R0 response is the R1 response (0 credits)")


def cmd_spent(a):
    rows = ledger(a.run)
    by = {}
    for r in rows:
        by.setdefault(r.get("stage") or "-", 0)
        by[r.get("stage") or "-"] += r.get("cost") or 0
    b = budget(a.run)
    print(json.dumps({"spent": spent(a.run), "by_stage": by, "calls": sum(r.get("status") in ("ok", "empty") for r in rows),
                      "cap": b.get("cap")}, ensure_ascii=False))


def main():
    utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("check"); p.add_argument("run", nargs="?", default="-")
    p = sp.add_parser("quote"); p.add_argument("run"); p.add_argument("--stage", choices=STAGES, required=True)
    p.add_argument("--seeds", type=int); p.add_argument("--calls", type=int); p.add_argument("--keywords", type=int)
    p.add_argument("--r0", action="store_true", help="r1 stage: R0 is a separate call (input narrower than the seed)")
    p.add_argument("--monthly", action="store_true")
    p = sp.add_parser("budget"); p.add_argument("run"); p.add_argument("--stage", choices=STAGES, required=True)
    p.add_argument("--cap", type=int, required=True)
    p = sp.add_parser("intent"); p.add_argument("run"); p.add_argument("file"); p.add_argument("--seeds", required=True)
    p = sp.add_parser("plan"); p.add_argument("run"); p.add_argument("--all", action="store_true")
    p = sp.add_parser("vol"); p.add_argument("run"); p.add_argument("--size", type=int, default=1000)
    p.add_argument("--all", action="store_true"); p.add_argument("--monthly", action="store_true")
    p.add_argument("--from", dest="date_from"); p.add_argument("--to", dest="date_to")
    p = sp.add_parser("refmonth"); p.add_argument("run")
    p = sp.add_parser("promote"); p.add_argument("run"); p.add_argument("r0"); p.add_argument("r1")
    p = sp.add_parser("spent"); p.add_argument("run")
    a = ap.parse_args()
    {"check": cmd_check, "quote": cmd_quote, "budget": cmd_budget, "intent": cmd_intent, "plan": cmd_plan,
     "vol": cmd_vol, "refmonth": cmd_refmonth, "promote": cmd_promote, "spent": cmd_spent}[a.cmd](a)


if __name__ == "__main__":
    main()
