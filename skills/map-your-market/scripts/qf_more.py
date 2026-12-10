#!/usr/bin/env python3
"""More keywords from the ListeningMind service: Query Finder downloads the user provides.

One intent_finder call returns at most 10,000 keywords. Where a call came back with 10,000 and the skill
cannot split it further (R1, R2, a one-line R3 call), the ListeningMind service's Query Finder can download
the full result for the same seeds. This script finds those calls (all the seed spellings of each, one line per call; say.py prints
them in the fixed message) and merges the files the user uploads.

usage:
  qf_more.py list    <run>                the suggestion lines with their source files (for checking).
                                          The message itself comes from say.py collected (the "collected" stop).
  qf_more.py volplan <run> [--per 25]     seeds for the Query Finder web to download the volume of the kept keywords that
                                          still have none (not covered by a file): greedy cover over the words of
                                          those keywords, generic words left out. Prints blocks of seeds (one search
                                          and one download each) and writes work/qf_vol_plan.json. Review the seeds
                                          (drop ones whose search would be huge and unrelated) before showing them.
  qf_more.py volumes <run> <file> [--col NAME]
                                          volume-only import of such a download: keeps the monthly volume of the
                                          dataset's own keywords (data/qfvol_vN.json), adds no keyword, copies the file
                                          to data/qf_src/. Keywords blank in the file get 0.
  qf_more.py blank_zero <run>             (runs imported before blank rows became 0 at import) keywords that were in an
                                          imported Query Finder file but had blank volume
                                          (every volume column blank in the export, listed after the rows of 0: no volume held) get 0 for every
                                          month (data/qfvol_blank.json) instead of a keyword_info lookup (in a measured run few
                                          such keywords had any volume in keyword_info).
  qf_more.py import  <run> <file> [--block ID] [--col NAME]
                                          the file answers one shown block (say.py shows seeds as code blocks);
                                          without --block, the block whose seeds appear in the file (WHICH when
                                          unclear). Volume columns in the file are not used: every keyword's
                                          volume comes from keyword_info at the end.
                                          add the uploaded download for line N of the message
                                          as data/<round>_qf_<N>.json, then run merge.py and classify.py

Line numbers are fixed per run (they do not shift when a line is imported). The round prefix follows the
call (r1 / r2 / r3), so the R3 partial-match rule in classify.py applies to line downloads as to R3 calls.
"""
import csv, glob, io, json, os, re, shutil, sys

CAP = 10000
KEY_COLS = ("keyword", "keywords", "query", "키워드", "검색어", "쿼리", "キーワード", "検索キーワード", "クエリ")


def slug(t):
    return re.sub(r"[^0-9A-Za-zぁ-んァ-ヶー一-龥가-힣]", "", t)[:40] or "kw"


def r3_seeds(m, md):
    """The same seed spellings seeds_r3.py sends for one line."""
    if md.get("seed_terms"):
        return list(dict.fromkeys(t.lower() for t in md["seed_terms"]))
    pres = [x.lower() for x in m["aliases"][:2]]
    out = []
    for a in md["aliases"]:
        a = a.lower()
        if re.fullmatch(r"[a-z0-9\-]{1,2}|[0-9]+", a) or md.get("need_maker"):
            out += [f"{p} {a}" for p in pres]
        else:
            out.append(a)
    return list(dict.fromkeys(out))


def groups(run):
    """[(N, round, [seed spellings], source file)] for every final call that returned 10,000. N is stable."""
    D, W = os.path.join(run, "data"), os.path.join(run, "work")
    T = json.load(open(os.path.join(run, "curate", "taxonomy.json"), encoding="utf-8"))
    n = lambda f: len((lambda d: d.get("data", []) if isinstance(d, dict) else d)(json.load(open(f, encoding="utf-8"))))
    files = lambda pat: [f for f in sorted(glob.glob(os.path.join(D, pat))) if "_qf_" not in f and "_add_" not in f]
    def sent(f):
        """The keywords actually sent in the call that produced data file f (work/seeds/<file>, written by lm_api.py).
        An r1 file copied from the R0 file falls back to the R0 record."""
        b = os.path.basename(f)
        cands = [b] + ([os.path.basename(x) for x in files("r0_*.json")] if b.startswith("r1_") else [])
        for c in cands:
            sp = os.path.join(run, "work", "seeds", c)
            if os.path.exists(sp):
                return json.load(open(sp, encoding="utf-8"))
        return None

    out = []
    r1 = files("r1_*.json")
    if not r1:  # the input was already the broad keyword: its R0 call is the R1 call (SKILL.md R0)
        rp = os.path.join(run, "run.json")
        meta = json.load(open(rp, encoding="utf-8")) if os.path.exists(rp) else {}
        if str(meta.get("input", "")).strip().lower() == str(meta.get("seed", T.get("seed", ""))).strip().lower():
            r1 = files("r0_*.json")
    for f in r1:
        if n(f) >= CAP:
            out.append(("r1", list(dict.fromkeys((sent(f) or []) + (T.get("seed_aliases") or [T["seed"]]))), os.path.basename(f)))
    subs = {slug(x["name"]): x for x in T.get("subcategories", [])}
    for f in files("r2_*.json"):
        if n(f) >= CAP:
            sub = subs.get(re.sub(r"^r2_\d+[a-z]?_", "", os.path.basename(f)[:-5]))
            if "_alias_" in f:  # the call that collected adopted nicknames (aliases.py): its own keywords
                out.append(("r2", sent(f) or [], os.path.basename(f)))
                continue
            out.append(("r2", list(dict.fromkeys((sent(f) or []) + ((sub.get("seeds") or [sub["name"]]) if sub else [os.path.basename(f)[6:-5]]))), os.path.basename(f)))
    lines = {md["name"]: (m, md) for m in T["makers"] for md in m.get("models", [])}
    pp = os.path.join(W, "r3_plan.json")
    plan = {p["file"]: p for p in json.load(open(pp, encoding="utf-8"))} if os.path.exists(pp) else {}
    for f in files("r3_*.json"):
        b = os.path.basename(f)
        if n(f) < CAP:
            continue
        if b in plan:  # a planned call is final only when it held one line (several lines are split instead)
            if len(plan[b]["models"]) == 1:
                out.append(("r3", sent(f) or plan[b]["seeds"], b))
            continue
        if "_alias_" in b and sent(f):  # the call that collected adopted nicknames (aliases.py)
            out.append(("r3", sent(f), b))
            continue
        label = re.sub(r"^r3_\d+[a-z]+_", "", b[:-5])  # a split call named after its one line
        hit = next((v for k, v in lines.items() if slug(k) == label), None)
        if hit:
            out.append(("r3", r3_seeds(*hit), b))
    res, seen = [], set()
    for rnd, seeds, src in out:
        key = tuple(seeds)
        if key not in seen:
            seen.add(key)
            res.append((len(res) + 1, rnd, list(seeds)[:100], src))
    return res


def read_rows(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        d = json.load(open(path, encoding="utf-8"))
        d = d.get("data", d) if isinstance(d, dict) else d
        if d and isinstance(d[0], str):
            return [["keyword"]] + [[x] for x in d]
        cols = list(d[0].keys())
        return [cols] + [[r.get(c) for c in cols] for r in d]
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:  # the first sheet that has a keyword header
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            if header_at(rows) is not None:
                return rows
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp949", "shift_jis", "utf-16"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        sys.exit("cannot read the file's text encoding")
    return list(csv.reader(io.StringIO(text), delimiter="\t" if text.count("\t") > text.count(",") else ","))


def header_at(rows, col=None):
    names = (col.strip().lower(),) if col else KEY_COLS
    for i, r in enumerate(rows[:20]):
        for j, c in enumerate(r):
            if str(c or "").strip().lower() in names:
                return i, j
    return None


def _n(k):
    import unicodedata
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(k or "")).lower()).strip()


def _kept(run):
    W = os.path.join(run, "work")
    rows = json.load(open(os.path.join(W, "classified.json"), encoding="utf-8"))["rows"]
    return [r["kw"] for r in rows if not r["excluded"]]


def _covered(run):
    req, qf = set(), set()
    for f in glob.glob(os.path.join(run, "work", "batch_*.json")):
        req |= set(json.load(open(f, encoding="utf-8")))
    for f in glob.glob(os.path.join(run, "data", "qfvol_*.json")):
        qf |= {_n(k) for k in json.load(open(f, encoding="utf-8")).get("vol", {})}
    return req, qf


GENERIC = set("""추천 가격 효과 효능 부작용 후기 디시 종류 차이 먹는 먹는법 복용법 같이 순위 비교 성분 시간 최저가 구매 할인 더쿠
갤러리 좋은 정품 가짜 공식 홈페이지 주문 사이트 구입 판매 판매처 파는곳 리뷰 용량 하루 복용 섭취 먹으면 먹어도 어떤 언제 방법 정리
쿠팡 코스트코 아이허브 올리브영 다이소 약국 직구 미국 일본 독일 호주 캐나다 남자 여자 남성 여성 아이 어린이 노인 부모님 선물 세트
おすすめ 値段 価格 効果 口コミ 比較 ランキング 人気 安い 最安値 通販 違い 種類 選び方 メンズ レディース
best for the of and in to with a is what are how does do vs review reviews benefits side effects price buy amazon
uk usa australia canada women men top cheap near me online can use pro good one two all form work take safe food
fat loss pre anti health nutrition daily diet acid red ist do does it my your best? you need should which when why
supplement supplements supplement? supplements?""".split())


def vol_cmds(cmd):
    run = sys.argv[2]
    W, D = os.path.join(run, "work"), os.path.join(run, "data")
    if cmd == "blank_zero":
        req, qf = _covered(run)
        inqf = set()
        for f in glob.glob(os.path.join(D, "r*_qf_*.json")):
            inqf |= {_n(k) for k in json.load(open(f, encoding="utf-8"))}
        months = []
        for f in glob.glob(os.path.join(D, "qfvol_*.json")):
            months = sorted(set(months) | set(json.load(open(f, encoding="utf-8")).get("months", [])))
        zero = [k for k in _kept(run) if k not in req and _n(k) not in qf and _n(k) in inqf]
        json.dump({"months": months, "vol": {k: [0] * len(months) for k in zero}},
                  open(os.path.join(D, "qfvol_blank.json"), "w", encoding="utf-8"), ensure_ascii=False)
        print(f"OK {len(zero):,} keywords blank in the Query Finder files set to 0 (data/qfvol_blank.json)")
        return
    if cmd == "volumes":
        path = sys.argv[3]
        rows = read_rows(path)
        col = sys.argv[sys.argv.index("--col") + 1] if "--col" in sys.argv else None
        h = header_at(rows, col)
        if h is None:
            sys.exit("STOP: no keyword column found. First rows:\n" + "\n".join(str(r[:8]) for r in rows[:5]))
        i, j = h
        head = [str(c or "").strip() for c in rows[i]]
        mcols = [(k, c) for k, c in enumerate(head) if re.fullmatch(r"\d{4}-\d{2}", c)]
        if not mcols:
            sys.exit("STOP: the file has no monthly volume columns (YYYY-MM)")
        want = {_n(k) for k in _kept(run)}
        vol = {}
        for r in rows[i + 1:]:
            if j < len(r) and r[j] is not None and _n(r[j]) in want and _n(r[j]) not in vol:
                vol[_n(r[j])] = [r[c] if c < len(r) and isinstance(r[c], (int, float)) else 0 for c, _ in mcols]  # blank -> 0
        n = len(glob.glob(os.path.join(D, "qfvol_v*.json"))) + 1
        json.dump({"months": [c for _, c in mcols], "vol": vol},
                  open(os.path.join(D, f"qfvol_v{n}.json"), "w", encoding="utf-8"), ensure_ascii=False)
        os.makedirs(os.path.join(D, "qf_src"), exist_ok=True)
        shutil.copy2(path, os.path.join(D, "qf_src", f"vol_{n}_{os.path.basename(path)}"))
        req, qf = _covered(run)
        left = len([k for k in _kept(run) if k not in req and _n(k) not in qf])
        print(f"OK qfvol_v{n}.json: volume for {len(vol):,} dataset keywords | {left:,} kept keywords still without volume")
        return
    # volplan
    per = int(sys.argv[sys.argv.index("--per") + 1]) if "--per" in sys.argv else 25
    req, qf = _covered(run)
    T = json.load(open(os.path.join(run, "curate", "taxonomy.json"), encoding="utf-8"))
    seedw = {_n(x) for x in T.get("seed_aliases", [])} | {_n(T.get("seed", ""))}
    todo = [_n(k) for k in _kept(run) if k not in req and _n(k) not in qf]
    sq = lambda x: re.sub(r"[\s\-]", "", x)
    def cands(k):
        ws = k.split()
        ok = lambda w: w not in GENERIC and w not in seedw and not w.isdigit() and (len(w) >= 3 if re.match("[a-z0-9]", w) else len(w) >= 2)
        c = {w for w in ws if ok(w)}
        c |= {a + " " + b for a, b in zip(ws, ws[1:]) if a not in GENERIC and b not in GENERIC and (ok(a) or ok(b))}
        return c
    from collections import Counter
    cnt = Counter(w for k in todo for w in cands(k))
    top = [w for w, c in cnt.most_common(3000) if c >= 2]
    top_set = set(top)
    kc = {k: cands(k) for k in todo}
    idx = {}
    for k, c in kc.items():  # coverage counted only where the seed is a whole word or word pair of the keyword
        for w in c:          # (a Query Finder search also finds it inside longer words: coverage is a floor)
            if w in top_set:
                idx.setdefault(w, set()).add(k)
    unc, chosen = set(todo), []
    while unc and idx:
        w = max(idx, key=lambda w: (len(idx[w] & unc), -len(w)))
        g = len(idx[w] & unc)
        if g < 2:
            break
        chosen.append((w, g))
        unc -= idx[w]
    seeds = []
    for w, _ in chosen:  # with and without spaces, both sent
        seeds += [w] + ([sq(w)] if " " in w and sq(w) not in seeds else [])
    blocks = [seeds[i:i + per] for i in range(0, len(seeds), per)]
    json.dump({"todo": len(todo), "seeds": chosen, "blocks": blocks, "left": sorted(unc)},
              open(os.path.join(W, "qf_vol_plan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(todo):,} kept keywords without volume | {len(chosen)} seeds cover {len(todo) - len(unc):,} | "
          f"{len(unc):,} left (keyword_info, or add them as seeds)")
    for w, g in chosen:
        print(f"  {w}: {g}")
    for b, blk in enumerate(blocks, 1):
        print(f"BLOCK {b}: " + ", ".join(blk))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "list":
        run = sys.argv[2]
        done = {os.path.basename(f) for f in glob.glob(os.path.join(run, "data", "r*_qf_*.json"))}
        g = groups(run)
        print("NONE" if not g else "\n".join(
            f"{N}. {', '.join(seeds)}\t({rnd}, from {src}{', imported' if f'{rnd}_qf_{N}.json' in done else ''})" for N, rnd, seeds, src in g))
    elif cmd in ("volplan", "volumes", "blank_zero"):
        vol_cmds(cmd)
    elif cmd == "import":
        run, path = sys.argv[2], sys.argv[3]
        want = int(sys.argv[sys.argv.index("--block") + 1]) if "--block" in sys.argv else None
        rp = os.path.join(run, "run.json")
        meta = json.load(open(rp, encoding="utf-8"))
        blocks = [b for b in meta.get("qf_blocks", []) if b["id"] not in meta.get("qf_imported_blocks", [])]
        if not blocks:
            sys.exit("STOP: no Query Finder block is waiting for a file")
        rows = read_rows(path)
        col = sys.argv[sys.argv.index("--col") + 1] if "--col" in sys.argv else None
        h = header_at(rows, col)
        if h is None:
            sys.exit("STOP: no keyword column found. First rows:\n" + "\n".join(str(r[:8]) for r in rows[:5]))
        i, j = h
        head = [str(c or "").strip() for c in rows[i]]
        mcols = [(k, c) for k, c in enumerate(head) if re.fullmatch(r"\d{4}-\d{2}", c)]  # monthly volume columns
        kws, vol, none = [], {}, []
        for r in rows[i + 1:]:
            if j < len(r) and r[j] is not None and str(r[j]).strip():
                k = re.sub(r"\s+", " ", str(r[j]).strip())
                k = re.sub(r"[A-Z]+", lambda m: m.group(0).lower(), k)  # intent_finder sends latin in lower case
                if k in vol or k in none:
                    continue
                kws.append(k)
                if mcols:  # a row with every volume column blank comes after the rows of 0: Query Finder holds no
                    # usable volume for it (the service may draw a stray 10 in its graph, but gives no figure) -> 0.
                    # keyword_info returns nothing for these either (a measured run: few had any row)
                    vol[k] = [r[c] if c < len(r) and isinstance(r[c], (int, float)) else 0 for c, _ in mcols]
        kws = list(dict.fromkeys(kws))
        if want:
            hit = next((b for b in blocks if b["id"] == want), None)
        else:  # the block whose seeds are in the file (a Query Finder result lists its own seeds)
            sq = lambda x: re.sub(r"\s+", "", x.lower())
            have = {sq(k) for k in kws}
            score = {b["id"]: sum(sq(sd) in have for sd in b["seeds"]) for b in blocks}
            best = [n for n, v in score.items() if v and v == max(score.values())]
            hit = next((b for b in blocks if len(best) == 1 and b["id"] == best[0]), None)
            if not hit:
                sys.exit("WHICH: the file matches " + (f"blocks {best}" if best else "no block") +
                         " - say.py qf_which --file <file>, then import again with --block <id>")
        if not hit:
            sys.exit(f"STOP: block {want} is not waiting for a file")
        rnd = "r3" if hit["rounds"] == ["r3"] else "r1"  # r3 keeps the partial-match rule of R3 calls
        out = os.path.join(run, "data", f"{rnd}_qf_{hit['id']}.json")
        json.dump(kws, open(out, "w", encoding="utf-8"), ensure_ascii=False)
        # keep the user's original file in the run folder, so the zip of the run (context_end, or a save the user
        # asks for) carries it - its monthly volume and other columns included
        if vol:  # monthly volume columns of the file -> data/qfvol_<id>.json; vol.py uses these instead of keyword_info
            json.dump({"months": [c for _, c in mcols], "vol": vol},
                      open(os.path.join(run, "data", f"qfvol_{hit['id']}.json"), "w", encoding="utf-8"), ensure_ascii=False)
            msg_vol = f" | monthly volume kept for {len(vol):,} keywords ({mcols[0][1]} ~ {mcols[-1][1]})"
        else:
            msg_vol = ""
        src_dir = os.path.join(run, "data", "qf_src")
        os.makedirs(src_dir, exist_ok=True)
        shutil.copy2(path, os.path.join(src_dir, f"{rnd}_qf_{hit['id']}_{os.path.basename(path)}"))
        msg = f"OK {os.path.basename(out)}: {len(kws):,} keywords (block {hit['id']}: {', '.join(hit['seeds'][:3])}...)"
        meta["qf_imported_blocks"] = meta.get("qf_imported_blocks", []) + [hit["id"]]
        meta["qf_imported_lines"] = sorted(set(meta.get("qf_imported_lines", [])) | set(hit["lines"]))
        json.dump(meta, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(msg + msg_vol + " -> run merge.py and classify.py")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
