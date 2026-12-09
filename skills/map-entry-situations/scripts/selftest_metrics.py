#!/usr/bin/env python3
# shared-asset: lm-skills/shared — 이 파일은 사본이다. 고칠 때는 정본을 고치고 재배포할 것.
"""지표 정의서 시험 — 형식 검사 · 사실 ID 잇기 · 렌더러 부록(API 없음).

스킬 폴더에서 돌리면 그 스킬의 references/metrics.json 이 리포트 견본의 사실을 빠짐없이 덮는지도 본다.
    python3 scripts/selftest_metrics.py
"""
import copy
import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(HERE))
import metrics_check as mc  # noqa: E402

for _s in (sys.stdout, sys.stderr):                      # Windows 콘솔(cp949)에서도 ✗ · ✓ 를 찍는다
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
    print(__doc__); sys.exit(0)

fails = []


def ok(cond, msg):
    if not cond:
        fails.append(msg)


BASE = {"schema": mc.SCHEMA, "metrics": [
    {"id": "vol", "name": "월 검색량", "kind": "원값", "source": "keyword_info/monthly_volume → volume",
     "formula": "응답 값 그대로", "unit": "건", "facts": ["K#_VOL"]},
    {"id": "sum3", "name": "석 달 합", "kind": "집계", "source": "keyword_info/monthly_volume → volume",
     "formula": "최근 석 달 월 검색량의 합", "unit": "건", "facts": ["G#_SUM"]},
    {"id": "yoy", "name": "전년 대비", "kind": "파생", "inputs": ["sum3"],
     "formula": "(올해 석 달 합 − 전년 석 달 합) ÷ 전년 석 달 합 × 100", "unit": "%", "facts": ["G#_YOY"]},
    {"id": "th", "name": "빠른 증가 기준", "kind": "기준값", "formula": "고정 값", "unit": "%", "threshold": 30, "facts": ["TH_FAST"]},
]}

# 1. 형식
ok(mc.check_sheet(BASE) == [], f"정상 정의서가 걸렸다: {mc.check_sheet(BASE)}")
bad = copy.deepcopy(BASE); bad["metrics"][0].pop("source")
ok(any("source" in e for e in mc.check_sheet(bad)), "원값에 source 가 없어도 통과했다")
bad = copy.deepcopy(BASE); bad["metrics"][2]["inputs"] = ["없는지표"]
ok(any("inputs" in e for e in mc.check_sheet(bad)), "없는 입력 지표를 잡지 못했다")
bad = copy.deepcopy(BASE); bad["metrics"][2]["kind"] = "계산"
ok(any("kind" in e for e in mc.check_sheet(bad)), "모르는 구분을 잡지 못했다")
bad = copy.deepcopy(BASE); bad["metrics"].append(dict(bad["metrics"][0]))
ok(any("중복" in e for e in mc.check_sheet(bad)), "id 중복을 잡지 못했다")

# 2. 잇기
got, errs = mc.match(BASE, ["K1_VOL", "G12_SUM", "G3_YOY", "TH_FAST"])
ok(not errs and got["G12_SUM"] == "sum3", f"사실 잇기 실패: {errs}")
_, errs = mc.match(BASE, ["G1_NEW"])
ok(errs and "없다" in errs[0], "맞는 지표가 없는 사실을 잡지 못했다")
two = copy.deepcopy(BASE); two["metrics"][2]["facts"].append("G#_*")
_, errs = mc.match(two, ["G1_SUM"])
ok(errs and "둘 이상" in errs[0], "두 지표에 맞는 사실을 잡지 못했다")
r = {"facts": {"G1_YOY": {"value": 5}}}
ok(mc.attach(r, BASE) == [] and [m["id"] for m in r["metrics"]] == ["sum3", "yoy"], "입력 지표를 함께 싣지 않았다")
ok("| 전년 대비 | 파생 | 석 달 합 |" in mc.table(BASE), "문서용 표에 입력 지표 이름이 없다")

# 3. 이 스킬의 정의서와 리포트 견본
sheet_f = SKILL / "references" / "metrics.json"
ex = SKILL / "assets" / "report.example.json"
render = HERE / "render_report.py"
in_skill = (SKILL / "SKILL.md").is_file()   # shared/ 에서 돌리면 스킬 정의서 확인은 건너뛴다
ok(sheet_f.is_file() or not in_skill, "references/metrics.json 이 없다 — 리포트 숫자의 지표 · 산술식을 공개하는 정의서")
if sheet_f.is_file():
    sheet = mc.load(sheet_f)
    ok(mc.check_sheet(sheet) == [], f"정의서 형식: {mc.check_sheet(sheet)[:5]}")
    if ex.is_file():
        _, errs = mc.match(sheet, list((mc.load(ex).get("facts") or {})))
        ok(not errs, f"견본 사실이 정의서에 다 이어지지 않는다: {errs[:5]}")
        if render.is_file() and not errs:
            with tempfile.TemporaryDirectory() as t:
                out = pathlib.Path(t) / "r.html"
                p = subprocess.run([sys.executable, str(render), str(ex), "-o", str(out), "--no-style"], capture_output=True, text=True)
                html = out.read_text(encoding="utf-8") if out.is_file() else ""
                ok(p.returncode == 0 and "지표와 계산식" in html and 'href="#metric-' in html,
                   f"렌더 부록에 지표가 없다: {p.stdout[-300:]}{p.stderr[-300:]}")
                cut = copy.deepcopy(sheet); cut["metrics"] = cut["metrics"][1:]
                (pathlib.Path(t) / "cut.json").write_text(json.dumps(cut, ensure_ascii=False), encoding="utf-8")
                p = subprocess.run([sys.executable, str(render), str(ex), "-o", str(out), "--no-style",
                                    "--metrics", str(pathlib.Path(t) / "cut.json")], capture_output=True, text=True)
                ok(p.returncode != 0 and "지표 정의서 위반" in p.stdout, "지표가 빠진 정의서로도 렌더했다")

if fails:
    print("실패 " + str(len(fails)) + "건")
    for f in fails:
        print("  ✗ " + f)
    sys.exit(1)
print("통과 — 지표 정의서 형식 · 사실 잇기 · 렌더 부록 (API 없음)")
