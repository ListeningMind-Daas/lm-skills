#!/usr/bin/env python3
"""Per-keyword facts read from the 48-month series, after vol.py parse (it runs this). No calls.

usage: enrich.py <run> [--suspect-pct 20]
reads  work/volumes.json · data/vol_*.json (rows as returned) · data/qfvol_*.json · data/ki_status.json (optional)
writes work/vol_rows.json   the requested keywords' rows only (spelling-variant rows nobody asked for left out)
       work/refmonth.json   data reference month, lag, last-month completeness (check_refmonth.py)
       work/dedup.json      keywords whose 48-month series is identical to another kept keyword: the same search
                            (series_dedup.py rule 1). Rows stay; group totals in the Excel count the representative once
       work/yoy.json        year-on-year per keyword: last 3 months vs the same 3 months a year before
                            (trend_yoy.py windows). When the last month looks incomplete (share of suspect rows
                            >= --suspect-pct), the window ends one month earlier and the Excel says so.

These are row facts, not interpretation: nothing here ranks, picks or summarises (SKILL.md Principles).
"""
import argparse, glob, json, os, re, subprocess, sys, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from series_dedup import dedup_map, collapse_identical  # noqa: E402  (contract T5)
from trend_yoy import acc, shift, window  # noqa: E402  (contract T3 · T6)

ap = argparse.ArgumentParser()
ap.add_argument("run")
ap.add_argument("--suspect-pct", type=float, default=20.0, help="[assumption] share of suspect rows that marks the last month incomplete")
a = ap.parse_args()
run, Wd = a.run, os.path.join(a.run, "work")
norm = lambda k: re.sub(r"[\s\-_.·・]+", "", unicodedata.normalize("NFKC", str(k or "")).lower())  # same as vol.py
V = json.load(open(os.path.join(Wd, "volumes.json"), encoding="utf-8"))
months, vol = V["months"], V["vol"]
if not months:
    sys.exit("STOP: volumes.json has no months - vol.py parse first")


def mkey(x):
    t = re.sub(r"[^0-9]", "", str(x))
    return f"{t[:4]}-{t[4:6]}" if len(t) >= 6 else str(x)


# rows as returned, for the requested keywords only (contract: requested-only, variant rows are not ours)
want = {norm(k): k for k in vol}
got = {}
for f in sorted(glob.glob(os.path.join(run, "data", "vol_*.json"))):
    d = json.load(open(f, encoding="utf-8"))
    d = d.get("data", []) if isinstance(d, dict) else d
    for r in d or []:
        k = want.get(norm(r.get("keyword")))
        if k and k not in got and r.get("monthly_volume"):
            mv = [{**m, "month": mkey(m["month"])} for m in r["monthly_volume"]]
            am = dict(r.get("ads_metrics") or {})
            if am.get("volume_total") is None:   # 응답에 없으면 최근 12개월 합(값이 있는 달만)
                last = [x.get("total") for x in sorted(mv, key=lambda x: x["month"])[-12:] if x.get("total") is not None]
                am["volume_total"] = sum(last) if last else None
            got[k] = {"keyword": k, "monthly_volume": mv, "ads_metrics": am}
for f in sorted(glob.glob(os.path.join(run, "data", "qfvol_*.json"))):
    d = json.load(open(f, encoding="utf-8"))
    for kw, vals in d.get("vol", {}).items():
        k = want.get(norm(kw))
        if k and k not in got:
            mv = [{"month": mkey(m), "total": v} for m, v in zip(d.get("months", []), vals) if v is not None]
            got[k] = {"keyword": k, "monthly_volume": mv,
                      "ads_metrics": {"volume_total": sum(x["total"] or 0 for x in sorted(mv, key=lambda x: x["month"])[-12:])}}
rows = [got[k] for k in vol if k in got]
rows, _, _ = collapse_identical(rows)
json.dump({"data": rows}, open(os.path.join(Wd, "vol_rows.json"), "w", encoding="utf-8"), ensure_ascii=False)

# reference month + last-month completeness
ref = {"data_ref_month": months[-1], "lag_months": None, "last_month_suspect_pct": None, "index_latest_month": None}
if rows:
    r = subprocess.run([sys.executable, os.path.join(HERE, "check_refmonth.py"), os.path.join(Wd, "vol_rows.json"), "--json"],
                       capture_output=True, text=True)
    if r.returncode == 0:
        ref.update(json.loads(r.stdout))
    if ref["data_ref_month"] != months[-1]:
        # the rows reach past the Excel's 48-month window (kr: Naver-only rows a month ahead of Google). The
        # reference month is the window's last month; the completeness check above was about the later month.
        ref["rows_latest_month"], ref["data_ref_month"] = ref["data_ref_month"], months[-1]
        ref["last_month_suspect_pct"] = None
st = os.path.join(run, "data", "ki_status.json")
if os.path.exists(st):
    sd = json.load(open(st, encoding="utf-8"))
    # measured response shape: {"google_month": "2026-10", "naver_month": "2026-11", "*_fetch_time": ...}
    eng = {k[:-6]: v for k, v in (sd.items() if isinstance(sd, dict) else []) if k.endswith("_month") and v}
    if eng:
        ref["index_month_by_engine"] = eng
        ref["index_latest_month"] = min(eng.values())   # the month every engine has (kr sums Google + Naver)
    else:
        ms = sorted(set(re.findall(r"\b(20\d\d-[01]\d)", json.dumps(sd))))
        ref["index_latest_month"] = ms[-1] if ms else None
ref["last_month_incomplete"] = bool(ref.get("last_month_suspect_pct") is not None
                                    and ref["last_month_suspect_pct"] >= a.suspect_pct)
ref.pop("flagged", None)
json.dump(ref, open(os.path.join(Wd, "refmonth.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# same search: identical 48-month series (rows are kept; the Excel marks them and counts the group once)
dm = dedup_map(rows)
dedup = {k: v for k, v in dm.items() if v.get("rep") and v["rep"] != k}
json.dump(dedup, open(os.path.join(Wd, "dedup.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# year on year: 3 months ending at the reference month (one earlier when the last month is incomplete)
end = ref["data_ref_month"] if not ref["last_month_incomplete"] else shift(ref["data_ref_month"], 1)
cur = window(end, 3)
prev = [shift(m, 12) for m in cur]
yoy = {}
for row in rows:
    s = {m["month"]: m for m in row["monthly_volume"]}
    c, m1 = acc(s, cur)
    p, m2 = acc(s, prev)
    yoy[row["keyword"]] = round(c / p - 1, 4) if (p and not m1 + m2) else None
json.dump({"window": cur, "prev_window": prev, "values": yoy}, open(os.path.join(Wd, "yoy.json"), "w", encoding="utf-8"),
          ensure_ascii=False)
print(f"reference month {ref['data_ref_month']}" + (" (last month looks incomplete)" if ref["last_month_incomplete"] else "")
      + f" | same-search rows {len(dedup)} | year-on-year computed {sum(v is not None for v in yoy.values())}/{len(vol)}")
