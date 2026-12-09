#!/usr/bin/env python3
# shared-asset: lm-skills/shared — 이 파일은 사본이다. 고칠 때는 정본을 고치고 재배포할 것.
"""회사 분류 사전 자리(client_dict.py) 회귀 — 가져오기(csv · xlsx) · 오류 · 합치기 · 데이터 범위 표기. API 없음."""
import json, pathlib, subprocess, sys, tempfile, zipfile

HERE = pathlib.Path(__file__).resolve().parent
CD = HERE / "client_dict.py"
RENDER = HERE / "render_report.py"
EXAMPLE = HERE.parent / "assets" / "report.example.json"

CSV = "구분,이름,별칭,메모\n자사,아식스,asics;아식스 젤,\n경쟁,나이키,nike,\n브랜드 아님,오픈마켓,,\n테마,쿠셔닝,쿠션;푹신,\n표기 변형,런닝,러닝,\n"
BAD = "구분,이름,별칭\n자사,아,\n경쟁,나이키,nike\n경쟁,나이키2,nike\n테마,빈,\n뭔가,x,\n"
THEMES = {"rules": {"변형치환": {"썬": "선"}}, "themes": [{"name": "쿠셔닝", "pattern": "쿠션"}, {"name": "가격", "pattern": "가격"}],
          "brands": ["나이키", "오픈마켓"], "brand_aliases": {"_설명": "", "나이키": ["nk"]},
          "brand_sets": {"my": {"name": "x", "aliases": []}, "competitors": [{"name": "나이키", "aliases": ["nk"]}]},
          "no_match": {"with_brand": "브랜드", "without_brand": "일반"}}
CONTEXT = {"schema": "lm-skill-context/v1", "brands": {"ours": ["⬜ 우리"], "competitors": ["뉴발란스"], "not_brands": []}}


def run(*args):
    return subprocess.run([sys.executable, str(CD), *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace")


def xlsx(path, rows):
    ss = [c for r in rows for c in r]
    sst = '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + "".join(f"<si><t>{c}</t></si>" for c in ss) + "</sst>"
    body = "".join(f'<row r="{i + 1}">' + "".join(f'<c r="{chr(65 + j)}{i + 1}" t="s"><v>{ss.index(c)}</v></c>' for j, c in enumerate(r)) + "</row>"
                   for i, r in enumerate(rows))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/sharedStrings.xml", sst)
        z.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                   + body + "</sheetData></worksheet>")


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    fails = []
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        (t / "co.csv").write_text(CSV, encoding="utf-8")
        p = run("import", t / "co.csv", "-o", t / "c.json")
        cd = json.loads((t / "c.json").read_text(encoding="utf-8")) if p.returncode == 0 else {}
        if p.returncode or len(cd.get("competitors", [])) != 1 or cd.get("variants") != {"런닝": "러닝"} or cd["ours"][0]["aliases"] != ["asics", "아식스 젤"]:
            fails.append(f"csv 가져오기: exit {p.returncode} · {p.stderr.strip()[-200:]}")
        xlsx(t / "co.xlsx", [["구분", "이름", "별칭"], ["자사", "아식스", "asics"], ["테마", "쿠셔닝", "쿠션;푹신"]])
        p = run("import", t / "co.xlsx", "-o", t / "x.json")
        if p.returncode or json.loads((t / "x.json").read_text(encoding="utf-8"))["themes"][0]["terms"] != ["쿠션", "푹신"]:
            fails.append(f"xlsx 가져오기: exit {p.returncode} · {p.stderr.strip()[-200:]}")
        (t / "bad.csv").write_text(BAD, encoding="utf-8")
        p = run("import", t / "bad.csv", "-o", t / "b.json")
        if p.returncode != 2 or not all(w in p.stderr for w in ("두 글자", "두 브랜드에 겹친다", "낱말", "모른다")):
            fails.append(f"잘못된 사전을 막지 않았다: exit {p.returncode}")
        if not cd:
            return report(fails)
        (t / "th.json").write_text(json.dumps(THEMES, ensure_ascii=False), encoding="utf-8")
        p = run("apply", t / "c.json", "--into", t / "th.json", "-o", t / "th2.json")
        d = json.loads((t / "th2.json").read_text(encoding="utf-8")) if p.returncode == 0 else {}
        if not d:
            fails.append(f"themes 합치기: {p.stderr.strip()[-200:]}")
        else:
            if d["rules"]["변형치환"] != {"썬": "선", "런닝": "러닝"}:
                fails.append("표기 변형이 합쳐지지 않았다")
            if [x["name"] for x in d["themes"]] != ["쿠셔닝", "가격"] or d["themes"][0]["pattern"] != "쿠션|푹신":
                fails.append(f"같은 이름 테마를 회사 낱말로 바꾸지 않았다: {d['themes']}")
            if "오픈마켓" in d["brands"] or not {"아식스", "asics", "아식스젤", "아식스 젤"} & set(d["brands"]):
                fails.append(f"브랜드 목록: {d['brands']}")
            if d["brand_aliases"].get("나이키") != ["nike"]:
                fails.append("같은 브랜드의 별칭이 회사 사전을 따르지 않았다")
            if d["brand_sets"]["my"]["name"] != "아식스" or d["brand_sets"]["competitors"][0]["aliases"] != ["nike"]:
                fails.append("자사 · 경쟁 묶음이 회사 사전을 따르지 않았다")
            src = d.get("_출처", {}).get("항목", {})
            if src.get("테마", {}).get("쿠셔닝") != "회사" or src.get("테마", {}).get("가격") != "스킬":
                fails.append(f"항목 출처가 남지 않았다: {src}")
        th = dict(THEMES, themes=[{"name": "가격", "pattern": "가격"}])
        (t / "th3.json").write_text(json.dumps(th, ensure_ascii=False), encoding="utf-8")
        p = run("apply", t / "c.json", "--into", t / "th3.json", "--new-themes", "last", "-o", t / "th4.json")
        if p.returncode or [x["name"] for x in json.loads((t / "th4.json").read_text(encoding="utf-8"))["themes"]] != ["가격", "쿠셔닝"]:
            fails.append("--new-themes last 가 새 테마를 뒤에 두지 않았다")
        (t / "ctx.json").write_text(json.dumps(CONTEXT, ensure_ascii=False), encoding="utf-8")
        p = run("apply", t / "c.json", "--into", t / "ctx.json", "--target", "context", "-o", t / "ctx2.json")
        if p.returncode:
            fails.append(f"context 합치기: {p.stderr.strip()[-200:]}")
        else:
            br = json.loads((t / "ctx2.json").read_text(encoding="utf-8"))["brands"]
            if br["ours"] != ["아식스", "asics", "아식스 젤"] or br["competitors"] != ["나이키", "nike", "뉴발란스"] or br["not_brands"] != ["오픈마켓"]:
                fails.append(f"context 브랜드: {br}")
        p = run("apply", t / "c.json", "--target", "rules", "-o", t / "r.json")
        if p.returncode or json.loads((t / "r.json").read_text(encoding="utf-8"))["rules"]["변형치환"] != {"런닝": "러닝"}:
            fails.append("규칙 파일을 만들지 않았다")
        if RENDER.is_file() and EXAMPLE.is_file():
            rep = t / "rep.json"
            rep.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
            p = run("stamp", rep, "--client", t / "c.json", "--applied", t / "th2.json")
            line = json.loads(rep.read_text(encoding="utf-8")).get("scope", {}).get("dictionary", "")
            if p.returncode or "co.csv" not in line or "회사 항목" not in line:
                fails.append(f"데이터 범위 표기: {line!r}")
            q = subprocess.run([sys.executable, str(RENDER), str(rep), "-o", str(t / "rep.html"), "--no-style"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if q.returncode or "분류 사전" not in (t / "rep.html").read_text(encoding="utf-8"):
                fails.append("렌더한 데이터 범위에 «분류 사전» 줄이 없다")
    return report(fails)


def report(fails):
    if fails:
        print(f"회사 분류 사전 회귀 실패 {len(fails)}건")
        for f in fails:
            print(f"  ✗ {f}")
        return 1
    print("통과 — 회사 분류 사전 가져오기 · 합치기 · 데이터 범위 표기 (API 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
