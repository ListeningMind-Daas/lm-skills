#!/usr/bin/env python3
# shared-asset: lm-skills/shared — 이 파일은 사본이다. 고칠 때는 정본을 고치고 재배포할 것.
"""지표 정의서 — 리포트의 숫자마다 «API 값 그대로인가 · 어떻게 가공했나»를 공개한다.

스킬마다 references/metrics.json 한 장에 지표를 적는다. 지표마다 구분 · 출처(커넥터와 응답 필드) · 산술식 · 단위를 두고,
리포트 사실 ID 의 모양(facts)으로 어느 숫자가 이 지표인지 잇는다. 렌더러는 이 파일이 있으면 사실마다 지표를 붙이고,
어느 지표에도 맞지 않는 사실이 있으면 렌더하지 않는다. 형식은 references/metrics-schema.md.

    python3 scripts/metrics_check.py check references/metrics.json --report assets/report.example.json
    python3 scripts/metrics_check.py table references/metrics.json          # 문서용 마크다운 표
    python3 scripts/metrics_check.py attach report.json --metrics references/metrics.json -o report.json
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

SCHEMA = "lm-metrics/v1"
KINDS = {
    "원값": "API 응답 값을 그대로 옮긴다",
    "집계": "원값을 더하거나 센다",
    "파생": "집계 값으로 비율 · 증감 · 비중 · 예측을 계산한다",
    "판정": "기준값과 견줘 갈래를 정한다",
    "기준값": "판정에 쓰는 고정 값 · 설정 값",
}
NEEDS_SOURCE = {"원값", "집계"}          # 커넥터 · 응답 필드를 적어야 한다
NEEDS_INPUTS = {"파생", "판정"}          # 어느 지표에서 왔는지 적어야 한다
FIELDS = {"id", "name", "kind", "source", "inputs", "formula", "unit", "facts", "threshold", "note"}


def pattern(p: str) -> re.Pattern:
    """사실 ID 모양 — '#' 는 숫자 하나 이상, '*' 는 아무 글자. 나머지는 글자 그대로."""
    out = ""
    for ch in p:
        out += r"\d+" if ch == "#" else ".*?" if ch == "*" else re.escape(ch)
    return re.compile(out)


def load(path) -> dict:
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def check_sheet(sheet: dict) -> list[str]:
    errs = []
    if sheet.get("schema") != SCHEMA:
        errs.append(f"schema 는 {SCHEMA}")
    ms = sheet.get("metrics")
    if not isinstance(ms, list) or not ms:
        return errs + ["metrics 목록이 비었다"]
    ids = [m.get("id") for m in ms]
    for d in sorted({i for i in ids if ids.count(i) > 1}):
        errs.append(f"지표 id 중복: {d}")
    known = set(ids)
    used_as_input = {i for m in ms for i in (m.get("inputs") or []) if isinstance(m.get("inputs"), list)}
    for m in ms:
        mid = m.get("id") or "?"
        for k in ("id", "name", "kind", "formula", "unit"):
            if not str(m.get(k) or "").strip():
                errs.append(f"{mid}: {k} 가 비었다")
        extra = set(m) - FIELDS
        if extra:
            errs.append(f"{mid}: 모르는 칸 {sorted(extra)}")
        if m.get("kind") not in KINDS:
            errs.append(f"{mid}: kind 는 {' · '.join(KINDS)} 중 하나")
        if m.get("kind") in NEEDS_SOURCE and not str(m.get("source") or "").strip():
            errs.append(f"{mid}: {m.get('kind')} 지표는 source(커넥터 → 응답 필드)를 적는다")
        if m.get("kind") in NEEDS_INPUTS:
            ins = m.get("inputs")
            if not isinstance(ins, list) or not ins:
                errs.append(f"{mid}: {m.get('kind')} 지표는 inputs(쓰는 지표 id)를 적는다")
            else:
                for i in ins:
                    if i not in known:
                        errs.append(f"{mid}: inputs 의 {i} 가 지표 목록에 없다")
        fs = m.get("facts", [])
        if not isinstance(fs, list) or not all(isinstance(x, str) and x for x in fs):
            errs.append(f"{mid}: facts 는 사실 ID 모양 목록")
        elif not fs and mid not in used_as_input:
            errs.append(f"{mid}: facts(사실 ID 모양)가 비었다 — 다른 지표의 입력으로만 쓰이는 지표만 비울 수 있다")
    return errs


def match(sheet: dict, fact_ids) -> tuple[dict, list[str]]:
    """사실 ID → 지표 id. 맞는 지표가 없거나 둘 이상이면 오류."""
    pats = [(m["id"], pattern(p)) for m in sheet.get("metrics") or [] for p in m.get("facts") or []]
    out, errs = {}, []
    for f in fact_ids:
        hit = sorted({mid for mid, rx in pats if rx.fullmatch(f)})
        if not hit:
            errs.append(f"사실 {f}: 맞는 지표가 없다")
        elif len(hit) > 1:
            errs.append(f"사실 {f}: 지표가 둘 이상 맞는다 {hit}")
        else:
            out[f] = hit[0]
    return out, errs


def attach(report: dict, sheet: dict) -> list[str]:
    """사실마다 metric 을 붙이고, 쓰인 지표만 report['metrics'] 에 싣는다."""
    errs = check_sheet(sheet)
    if errs:
        return [f"지표 정의서: {e}" for e in errs]
    facts = report.get("facts") or {}
    got, errs = match(sheet, list(facts))
    if errs:
        return errs
    for f, mid in got.items():
        facts[f]["metric"] = mid
    used = set(got.values())
    by = {m["id"]: m for m in sheet["metrics"]}
    # 쓰인 지표가 기대는 입력 지표도 함께 싣는다(식을 끝까지 따라갈 수 있게)
    todo = list(used)
    while todo:
        for i in by[todo.pop()].get("inputs") or []:
            if i not in used:
                used.add(i); todo.append(i)
    report["metrics"] = [{k: v for k, v in m.items() if k != "facts"} for m in sheet["metrics"] if m["id"] in used]
    return []


def table(sheet: dict) -> str:
    rows = ["| 지표 | 구분 | 출처 · 입력 | 산술식 | 단위 |", "|---|---|---|---|---|"]
    names = {m["id"]: m["name"] for m in sheet["metrics"]}
    for m in sheet["metrics"]:
        src = m.get("source") or " · ".join(names.get(i, i) for i in m.get("inputs") or [])
        f = m["formula"] + (f" (기준 {m['threshold']})" if m.get("threshold") not in (None, "") else "")
        rows.append(f"| {m['name']} | {m['kind']} | {src} | {f} | {m['unit']} |".replace("\n", " "))
    return "\n".join(rows)


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    x = sub.add_parser("check"); x.add_argument("metrics"); x.add_argument("--report", action="append", default=[])
    x = sub.add_parser("table"); x.add_argument("metrics")
    x = sub.add_parser("attach"); x.add_argument("report"); x.add_argument("--metrics", required=True); x.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    try:
        sheet = load(a.metrics)
    except (OSError, ValueError) as e:
        print(f"✗ 지표 정의서를 읽지 못했다: {e}", file=sys.stderr); return 2
    if a.cmd == "table":
        errs = check_sheet(sheet)
        if errs:
            print("✗ " + "\n✗ ".join(errs), file=sys.stderr); return 2
        print(table(sheet)); return 0
    if a.cmd == "check":
        errs = check_sheet(sheet)
        used = set()
        for rp in a.report:
            facts = load(rp).get("facts") or {}
            got, e = match(sheet, list(facts))
            errs += [f"{pathlib.Path(rp).name} · {x}" for x in e]
            used |= set(got.values())
        if errs:
            print("✗ " + "\n✗ ".join(errs)); return 1
        unused = [m["id"] for m in sheet["metrics"] if a.report and m["id"] not in used]
        print(f"✓ 지표 {len(sheet['metrics'])}개" + (f" · 견본에 안 쓰인 지표 {', '.join(unused)}" if unused else ""))
        return 0
    r = load(a.report)
    errs = attach(r, sheet)
    if errs:
        print("✗ " + "\n✗ ".join(errs)); return 1
    pathlib.Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"✓ 사실 {len(r.get('facts') or {})}개에 지표를 붙였다 · 지표 {len(r['metrics'])}개 → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
