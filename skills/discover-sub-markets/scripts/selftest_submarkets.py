#!/usr/bin/env python3
"""이 스킬 고유 스크립트(submarkets.py) 계약 검증 — SKILL.md의 흐름을 합성 픽스처로 돌린다.

공유 `selftest.py`는 공유 스크립트만 안다. 이 스킬의 판정은 `submarkets.py`에 있으므로
여기서 따로 검사한다. 먼저 공유 selftest를 돌리고, 이어서 아래를 확인한다.

  - SKILL.md «산출물»의 컬럼 목록 = 스크립트 실제 출력 (양방향, 다섯 파일)
  - budget 결정식 · --cap 초과면 종료 코드 1
  - 꼬리 규칙: 시드에 대한 질문 · 행위(디시 · 접는법)는 관심 주제, 추천은 구매 단계 — 하위 시장이 아니다
    (v1.x 결함: 화제 검색어 한 개의 인접 목록이 «시드 코어»의 대표로 올라갔다)
  - 후보 낱말 = 비교 꼬리 ∪ 한정어 검색량 상위 ∪ 시드 낱말 없는 검색어의 검색량 상위 · 분류 과제에 정의 · 후보 · 예시가 담긴다
  - check-labels: 후보 누락 · 정해진 밖의 라벨 · type_name 없는 유형은 종료 코드 2
  - 시드 낱말 없이 검색되는 유형은 «숨은 하위 시장» · 시드 낱말로 검색되는 유형은 «하위 시장»
  - 브랜드 낱말이 든 검색어는 논브랜드에서 빠진다 (T8) · 브랜드가 절반이 넘으면 «브랜드 시드 의심»
  - 표기변형 하한(최댓값) · 상한(합)과 같은 검색의 중복(dup_of) 한 번만 (T5) · 상한에서 뒤집히면 verdict_flip
  - 연관 검색어 반환 수 = limit 이면 절단 경고 (T7) · 빈 응답 · 빈 시드 · 시드 없는 풀은 종료 코드 2
  - 기준월 원천이 없으면 종료 코드 3 (T1) · 결측 창은 계산 불가로 센다 (T6)
  - STEP 7(--trend)은 2단 대상을 덮어쓰지 않고 크레딧을 재안내하지 않는다
  - merge-all 이 시드 all 과 2단 all 을 키워드당 한 행으로 합친다
  - SKILL.md가 | tee로 종료 코드를 잃지 않는 방법(set -o pipefail)을 안내한다
  - 리포트 md(--report-out)에 결론과 실행 과제 · 후속 검증 과제가 있고 금지 어휘가 없다(consulting-voice.md)

합성 픽스처만 쓰므로 API 호출도 크레딧도 필요 없다.

    python3 scripts/selftest_submarkets.py        # 스킬 폴더에서 실행
"""
import csv, json, os, pathlib, re, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL_MD = HERE.parent / "SKILL.md"
S = str(HERE)
SM = f"{S}/submarkets.py"

SEED = "캠핑의자"
VOL = {
    "캠핑의자": 90000, "캠핑 의자": 30000,                       # 시드
    "캠핑의자 추천": 15000,                                      # 구매 단계
    "캠핑의자 디시": 3000, "캠핑의자 접는법": 5000,               # 관심 주제
    "릴렉스 캠핑의자": 40000, "릴렉스캠핑의자": 4000,              # 유형(시드 낱말 있음) · 표기변형 하한/상한
    "릴렉스체어": 39000, "릴렉스 체어": 39000,                    # 같은 검색의 중복(지표 동일) → 한 번만
    "릴렉스체어 vs 캠핑의자": 2000,                              # 비교
    "흔들의자": 20000, "흔들의자 추천": 13000,                    # 숨은 하위 시장(시드 낱말 없음)
    "흔들의자 캠핑의자 차이": 1000,                               # 비교
    "경량 캠핑의자": 6000,                                       # 속성
    "헬리녹스 캠핑의자": 50000, "헬리녹스 체어원": 20000,          # 브랜드
    "야전침대": 5000,                                           # 연관 제품
    "코베아 흔들의자": 8000,                                     # 시드 낱말 없는 검색어 속 브랜드 → «시드 밖» 후보
}
MISSING = ["캠핑 흔들의자"]          # 풀에는 있고 지표가 없다 → 미반환
LABELS = {"릴렉스": ("유형", "릴렉스체어"), "릴렉스체어": ("유형", "릴렉스체어"),
          "흔들의자": ("유형", "흔들의자"), "경량": ("속성", None), "헬리녹스": ("브랜드", None),
          "체어원": ("브랜드", None), "야전침대": ("연관 제품", None), "코베아": ("브랜드", None)}
MONTHS = [f"{y}-{m:02d}" for y in (2023, 2024, 2025, 2026) for m in range(1, 13)]
LAST = "2026-07"


def series(base, growth, missing=()):
    out = []
    for m in MONTHS[: MONTHS.index(LAST) + 1]:
        if m in missing:
            out.append({"month": m, "gg": 10, "nv_code": 1})
            continue
        v = int(base * (growth if m >= "2025-08" else 1.0))
        out.append({"month": m, "gg": v // 3, "nv": v - v // 3, "total": v})
    return out


def metrics_row(k, v, mv=None):
    d = {"keyword": k, "ads_metrics": {"volume_total": v, "volume_avg": v // 12, "volume_trend": 0.1,
                                        "cpc": 0.3, "competition": "LOW", "competition_index": 10,
                                        "gg_volume_total": v // 3, "nv_volume_total": v - v // 3}}
    if mv:
        d["monthly_volume"] = mv
    return d


def fixture(tmp):
    w = lambda n, o: (tmp / n).write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
    pool = list(VOL) + MISSING
    w("pool.json", {"result": "OK", "cost_detail": {"total_cost": 30 + 2 * len(pool)},
                    "request_detail": {"limit": 1000}, "data": pool})
    w("pool_cut.json", {"result": "OK", "request_detail": {"limit": len(pool)}, "data": pool})
    w("pool_empty.json", {"result": "OK", "data": []})
    w("pool_noseed.json", {"result": "OK", "data": ["흔들의자", "야전침대"]})
    w("metrics_noseed.json", {"data": [metrics_row(k, VOL[k]) for k in ("흔들의자", "야전침대")]})
    w("metrics.json", {"data": [metrics_row(k, v) for k, v in VOL.items()]})
    growth = {"릴렉스 캠핑의자": 1.4, "릴렉스체어": 1.3, "흔들의자": 1.5, "흔들의자 추천": 1.2}
    rows = [metrics_row(k, VOL[k], series(max(VOL[k] // 12, 1200), g, ("2026-05",) if k == "흔들의자 추천" else ()))
            for k, g in growth.items()]
    w("all.json", {"data": rows})
    # STEP 1 시드 all — 응답 표기가 요청과 다르다(캠핑의자 → 캠핑 의자)
    w("seed_all.json", {"data": [metrics_row("캠핑 의자", VOL["캠핑 의자"], series(2500, 1.0))]})


def write_labels(tmp, mapping, name="labels.json", drop=None):
    task = json.loads((tmp / "classify_task.json").read_text(encoding="utf-8"))
    out = []
    for c in task["candidates"]:
        t = c["token"]
        if t == drop:
            continue
        lb, tn = mapping.get(t, ("불명", None))
        row = {"token": t, "label": lb, "reason": "합성 픽스처"}
        if lb == "유형":
            row["type_name"] = tn
        if lb == "속성":
            row["attr_kind"] = "기능"
        out.append(row)
    (tmp / name).write_text(json.dumps({"labels": out}, ensure_ascii=False), encoding="utf-8")
    return [c["token"] for c in task["candidates"]]


def run(cmd, tmp):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", LM_SELFTEST_NESTED="1")   # 공유 selftest 가 이 파일을 다시 부르지 않게
    p = subprocess.run([sys.executable] + cmd, cwd=tmp, capture_output=True, text=True, env=env)
    return p.returncode, p.stdout + p.stderr


def read_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def doc_columns(marker):
    """SKILL.md 산출물 블록에서 marker 파일의 컬럼 목록을 읽는다."""
    lines = SKILL_MD.read_text(encoding="utf-8").splitlines()
    for i, ln in enumerate(lines):
        if ln.strip() == marker:
            cols = []
            for nxt in lines[i + 1:]:
                if not nxt.startswith("  ") or not re.match(r"^\s+[a-z_]", nxt):
                    break
                cols += [c.strip() for c in nxt.split(",") if c.strip()]
            return cols
    return None


def main():
    fails = []
    bad = lambda name, why, detail="": fails.append((name, why, detail))
    rc, out = run([f"{S}/selftest.py"], HERE.parent)
    print(out.strip().splitlines()[-1] if out.strip() else "(공유 selftest 출력 없음)")
    if rc:
        bad("selftest.py", "공유 스크립트 검증 실패", out[-300:])

    doc = SKILL_MD.read_text(encoding="utf-8")
    if "pipefail" not in doc:
        bad("SKILL.md", "종료 코드를 | tee로 잃지 않게 하는 안내(set -o pipefail)가 없다")
    if "connectors=intent_finder,keyword_info" not in doc:
        bad("SKILL.md", "메타 주석의 커넥터가 intent_finder,keyword_info 가 아니다")

    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        fixture(tmp)
        common = ["--pool", "pool.json", "--metrics", "metrics.json", "--seed", SEED, "--alias", "캠핑 의자",
                  "--lang", "kr"]

        # 예산
        rc, out = run([SM, "budget", "--pool-limit", "1000", "--cap", "6000"], tmp)
        if rc or "3,040" not in out or "296" not in out:
            bad("budget", "10 + (30 + 2×1000) + 1000 = 3,040 · 상한 안 S ≤ 296 출력 이상", out[-300:])
        rc, out = run([SM, "budget", "--pool-limit", "1000", "--types", "2", "--cap", "3000"], tmp)
        if rc != 1:
            bad("budget --cap", "상한 초과인데 종료 코드 1이 아니다", f"rc={rc}")

        # 입력 거부
        for args, why in [(["--pool", "pool_empty.json", "--metrics", "metrics.json", "--seed", SEED, "--lang", "kr"],
                           "빈 연관 검색어"),
                          (["--pool", "pool.json", "--metrics", "metrics.json", "--seed", " ", "--lang", "kr"], "빈 시드"),
                          (["--pool", "pool_noseed.json", "--metrics", "metrics_noseed.json", "--seed", SEED, "--lang", "kr"],
                           "시드 낱말이 든 검색어 없음")]:
            rc, out = run([SM, "qualifiers"] + args + ["-o", "q_x.csv", "--task", "t_x.json"], tmp)
            if rc != 2:
                bad("qualifiers", f"{why}인데 종료 코드 2가 아니다", f"rc={rc} {out[-200:]}")

        # 절단 (T7)
        rc, out = run([SM, "qualifiers", "--pool", "pool_cut.json"] + common[2:] +
                      ["-o", "q_cut.csv", "--task", "t_cut.json"], tmp)
        if rc or "⚠️ 절단" not in out:
            bad("qualifiers", "반환 수 = limit 인데 절단 경고가 없다 (T7)", out[-300:])

        # STEP 3
        rc, out = run([SM, "qualifiers"] + common + ["-o", "qualifiers.csv", "--task", "classify_task.json"], tmp)
        if rc:
            bad("qualifiers", "비정상 종료", out[-300:])
            return report(fails)
        if "지표 미반환 1개" not in out or "캠핑 흔들의자" not in out:
            bad("qualifiers", "지표 미반환 키워드를 [데이터 공백]으로 적지 않는다", out[-300:])
        if "절단" in out:
            bad("qualifiers", "반환 수 < limit 인데 절단 경고가 나온다", out[-300:])
        task = json.loads((tmp / "classify_task.json").read_text(encoding="utf-8"))
        toks = {c["token"]: c for c in task["candidates"]}
        for need in ("릴렉스체어", "흔들의자", "릴렉스", "헬리녹스"):
            if need not in toks:
                bad("qualifiers", f"후보 낱말에 «{need}»가 없다 (비교 꼬리 ∪ 검색량 상위)", list(toks)[:20])
        if "시드 밖" not in toks.get("코베아", {}).get("source", ""):
            bad("qualifiers", "시드 낱말 없는 검색어 속 브랜드가 «시드 밖» 후보로 오지 않는다", toks.get("코베아"))
        if toks.get("흔들의자", {}).get("cmp_n", 0) < 1:
            bad("qualifiers", "비교 검색(흔들의자 캠핑의자 차이)을 cmp_n 으로 세지 않는다", toks.get("흔들의자"))
        if not all(k in task for k in ("instruction", "labels", "attr_kinds", "output_format", "candidates")):
            bad("classify_task", "과제 파일에 정의 · 형식 · 후보가 다 담기지 않았다", list(task))
        if any(not c.get("examples") for c in task["candidates"]):
            bad("classify_task", "예시 검색어가 빈 후보가 있다")
        qcols, _ = read_csv(tmp / "qualifiers.csv")

        # STEP 4 — 분류 검사
        names = write_labels(tmp, LABELS)
        rc, out = run([SM, "check-labels", "--task", "classify_task.json", "--labels", "labels.json"], tmp)
        if rc or "분류 통과" not in out:
            bad("check-labels", "올바른 분류를 거부한다", out[-300:])
        write_labels(tmp, LABELS, "lb_drop.json", drop=names[0])
        write_labels(tmp, {**LABELS, "경량": ("크기", None)}, "lb_bad.json")
        write_labels(tmp, {**LABELS, "흔들의자": ("유형", "")}, "lb_noname.json")
        for f, why in [("lb_drop.json", "후보 누락"), ("lb_bad.json", "정해진 밖의 라벨"),
                       ("lb_noname.json", "type_name 없는 유형")]:
            rc, out = run([SM, "check-labels", "--task", "classify_task.json", "--labels", f], tmp)
            if rc != 2:
                bad("check-labels", f"{why}인데 종료 코드 2가 아니다", out[-200:])
            rc, out = run([SM, "types"] + common + ["--task", "classify_task.json", "--labels", f,
                                                    "--seed-all", "seed_all.json", "-o", "x.csv"], tmp)
            if rc != 2:
                bad("types", f"{why} 분류로 판정을 진행한다", out[-200:])

        # STEP 5 — 기준월 없음 (T1)
        base = [SM, "types"] + common + ["--task", "classify_task.json", "--labels", "labels.json",
                                         "-o", "submarkets.csv", "--keywords-out", "submarket_keywords.csv",
                                         "--attributes-out", "attributes.csv", "--mix-out", "mix.csv"]
        rc, out = run(base + ["--pick-out", "stage2_keywords.json"], tmp)
        if rc != 3 or "데이터 기준월 없음" not in out:
            bad("types", "기준월 원천이 없는데 종료 코드 3 · 경고가 없다 (T1)", f"rc={rc} {out[-200:]}")

        # STEP 5 — 정상
        step5 = base + ["--seed-all", "seed_all.json", "--pick-out", "stage2_keywords.json"]
        rc, out = run(step5, tmp)
        if rc:
            bad("types", "비정상 종료", out[-300:])
            return report(fails)
        cols, rows = read_csv(tmp / "submarkets.csv")
        by = {r["type_name"]: r for r in rows}
        h, rl = by.get("흔들의자", {}), by.get("릴렉스체어", {})
        if h.get("submarket_type") != "숨은 하위 시장":
            bad("types", "시드 낱말 없이 검색되는 유형이 «숨은 하위 시장»이 아니다", h)
        if rl.get("submarket_type") != "하위 시장":
            bad("types", "시드 낱말로 검색되는 유형이 «하위 시장»이 아니다", rl)
        if rl.get("data_ref_month") != LAST:
            bad("types", "--seed-all 의 기준월이 행에 붙지 않았다", rl.get("data_ref_month"))
        # 하한 = 40000(릴렉스 캠핑의자 그룹 최댓값) + 39000(중복 한 번) + 2000 · 상한 = 하한 + 4000
        if (rl.get("volume_lo"), rl.get("volume_hi")) != ("81000", "85000"):
            bad("types", "표기변형 하한 · 상한 또는 같은 검색의 중복 처리가 틀렸다 (T5)",
                (rl.get("volume_lo"), rl.get("volume_hi")))
        kc, krows = read_csv(tmp / "submarket_keywords.csv")
        kind = {r["keyword"]: r for r in krows}
        if not (kind.get("릴렉스 체어", {}).get("dup_of") or kind.get("릴렉스체어", {}).get("dup_of")):
            bad("types", "지표가 같은 표기변형을 dup_of 로 표시하지 않았다 (T5)")
        for k, want in [("캠핑의자 디시", "관심 주제"), ("캠핑의자 접는법", "관심 주제"), ("캠핑의자 추천", "구매 단계"),
                        ("흔들의자 캠핑의자 차이", "비교"), ("흔들의자", "시드 낱말 없음")]:
            if kind.get(k, {}).get("kind") != want:
                bad("types", f"«{k}»의 갈래가 {want}가 아니다", kind.get(k, {}).get("kind"))
        if any("디시" in r["top_keywords"] or "접는법" in r["top_keywords"] for r in rows):
            bad("types", "시드에 대한 질문 · 행위 검색이 하위 시장에 들어갔다 (v1.x 결함)")
        if not kind.get("헬리녹스 캠핑의자", {}).get("brandish"):
            bad("types", "브랜드 낱말이 든 검색어를 brandish 로 표시하지 않았다 (T8)", kind.get("헬리녹스 캠핑의자"))
        if not kind.get("코베아 흔들의자", {}).get("brandish"):
            bad("types", "확장 검색어 속 브랜드가 논브랜드에서 빠지지 않는다 (T8)", kind.get("코베아 흔들의자"))
        if "헬리녹스" in by:
            bad("types", "브랜드가 유형으로 나왔다")
        ac, arows = read_csv(tmp / "attributes.csv")
        if not any(r["token"] == "경량" and r["attr_kind"] == "기능" for r in arows):
            bad("types", "속성 낱말이 attributes.csv 에 없다", arows[:3])
        mc, mrows = read_csv(tmp / "mix.csv")
        groups = {r["group"] for r in mrows}
        for g in ("시드", "관심 주제", "구매 단계"):
            if g not in groups:
                bad("types", f"구성 표에 «{g}» 묶음이 없다", sorted(groups))
        if h.get("expand_advice") != "예" or "확장 조회 권고" not in out:
            bad("types", "시드 낱말 없는 검색어가 적은 유형에 확장 권고가 없다", h.get("seedless_n"))
        stage2 = json.loads((tmp / "stage2_keywords.json").read_text(encoding="utf-8"))
        if "흔들의자 캠핑의자 차이" in stage2:
            bad("types", "최신 3개월 합 < yoy_gate 인 키워드를 2단 대상에 담았다", stage2)
        if "흔들의자" not in stage2 or "10 × " not in out:
            bad("types", "2단 대상 · 크레딧 안내가 없다", stage2)

        # 판정 뒤집힘 — 하한 81,000 < 게이트 84,000 ≤ 상한 85,000
        rc, out = run(base + ["--seed-all", "seed_all.json", "--size-gate", "84000", "-o", "flip.csv",
                              "--pick-out", "flip_stage2.json"], tmp)
        _, frows = read_csv(tmp / "flip.csv")
        fr = {r["type_name"]: r for r in frows}.get("릴렉스체어", {})
        if fr.get("submarket_type") != "규모 미달" or fr.get("verdict_flip") != "예" or "판정 뒤집힘" not in out:
            bad("types", "상한 기준이면 판정이 바뀌는데 verdict_flip 이 없다 (T5)", fr)

        # 브랜드 시드 의심 (T8)
        write_labels(tmp, {**LABELS, "릴렉스": ("브랜드", None), "릴렉스체어": ("브랜드", None),
                           "흔들의자": ("브랜드", None), "경량": ("브랜드", None)}, "lb_brand.json")
        rc, out = run([SM, "types"] + common + ["--task", "classify_task.json", "--labels", "lb_brand.json",
                                                "--seed-all", "seed_all.json", "-o", "b.csv",
                                                "--pick-out", "b_stage2.json"], tmp)
        if "브랜드 시드 의심" not in out:
            bad("types", "검색어 절반 이상이 브랜드인데 «브랜드 시드 의심»이 없다 (T8)", out[-300:])

        # STEP 6 — 병합 · 추세
        rc, out = run([SM, "merge-all", "seed_all.json", "all.json", "-o", "all_plus_seed.json"], tmp)
        merged = json.loads((tmp / "all_plus_seed.json").read_text(encoding="utf-8")) if not rc else {}
        if rc or len(merged.get("data", [])) != 5:
            bad("merge-all", "시드 all 과 2단 all 을 키워드당 한 행으로 합치지 못했다", out[-200:])
        # 계약 v1.6 — 행마다 마지막 달이 다르면 모든 행이 가진 달(가장 이른 마지막 달)이 그 파일의 기준월
        mv = lambda last: [{"month": m, "volume": 100} for m in ("2026-08", "2026-09", "2026-10", "2026-11") if m <= last]
        (tmp / "seed_uneven.json").write_text(json.dumps({"data": [{"keyword": "가", "monthly_volume": mv("2026-10")},
                                                                  {"keyword": "나", "monthly_volume": mv("2026-11")}]}), encoding="utf-8")
        (tmp / "all_even.json").write_text(json.dumps({"data": [{"keyword": "다", "monthly_volume": mv("2026-10")}]}), encoding="utf-8")
        rc, out = run([SM, "merge-all", "seed_uneven.json", "all_even.json", "-o", "uneven_merged.json"], tmp)
        if rc or "seed_uneven.json: 기준월 2026-10" not in out or "기준월이 다르다" in out:
            bad("merge-all", "행마다 마지막 달이 다를 때 가장 이른 마지막 달을 기준월로 잡지 않는다 (계약 v1.6)", out[-300:])
        rc, out = run([f"{S}/trend_yoy.py", "all_plus_seed.json", "-o", "trend.csv", "--gate", "3000"], tmp)
        if rc:
            bad("trend_yoy", "병합 파일을 읽지 못한다", out[-300:])

        # STEP 7
        before = (tmp / "stage2_keywords.json").read_text(encoding="utf-8")
        rc, out = run(base + ["--seed-all", "seed_all.json", "--trend", "trend.csv", "--series", "all_plus_seed.json"], tmp)
        if rc:
            bad("types --trend", "비정상 종료", out[-300:])
        elif (tmp / "stage2_keywords.json").read_text(encoding="utf-8") != before or "10 × " in out:
            bad("types --trend", "STEP 7이 2단 대상을 다시 쓰거나 크레딧을 재안내한다", out[-300:])
        else:
            _, rows = read_csv(tmp / "submarkets.csv")
            h = {r["type_name"]: r for r in rows}.get("흔들의자", {})
            if h.get("trend_status") != "판정" or h.get("yoy_ex_last_median", "") == "":
                bad("types --trend", "추세가 유형에 붙지 않았다", h)
            if h.get("yoy_uncomputable_n") != "1":
                bad("types --trend", "결측 창 키워드를 계산 불가로 세지 않았다 (T6)", h.get("yoy_uncomputable_n"))
            # 유형 추세(기본) = 12개월 합 대비 — 손 계산과 대조 · 결측 창 검색어(흔들의자 추천)는 빼고 센다
            ser = {m["month"]: m.get("total") for m in series(max(VOL["흔들의자"] // 12, 1200), 1.5)}
            ms = MONTHS[: MONTHS.index(LAST) + 1]
            want = round(sum(ser[m] for m in ms[-12:]) / sum(ser[m] for m in ms[-24:-12]) - 1, 4)
            got = h.get("yoy_12m", "")
            if got == "" or abs(float(got) - want) > 1e-4 or h.get("yoy_12m_n") != "1" or h.get("yoy_12m_missing_n") != "1":
                bad("types --series", "유형 12개월 증감이 손 계산(최근 12개월 합 ÷ 그 전 12개월 합 − 1)과 다르거나 결측 창 검색어를 빼지 않았다",
                    {k: h.get(k) for k in ("yoy_12m", "yoy_12m_n", "yoy_12m_missing_n")} | {"want": want})
        # STEP 8 리포트 md — 결론과 실행 과제 · 후속 검증 과제 · 금지 어휘(consulting-voice.md)
        rc, out = run(base + ["--seed-all", "seed_all.json", "--trend", "trend.csv", "--series", "all_plus_seed.json",
                              "-o", "r.csv", "--report-out", "report.md", "--queried-at", "2026-12-11"], tmp)
        md = (tmp / "report.md").read_text(encoding="utf-8") if (tmp / "report.md").is_file() else ""
        if rc or not md:
            bad("types --report-out", "리포트 md 를 쓰지 않았다", out[-300:])
        else:
            for need in ("데이터 기준월: **2026-07**", "지연: **5개월**", "## 하위 시장 표", "## 결론과 실행 과제",
                         "**주목할 변화**: «흔들의자»", "### 전략적 핵심 판단", "**현황**",
                         "**우선 실행 과제**", "**핵심 리스크**", "| A1 |", "확대 조건 (Scale)", "중단 조건 (Stop)",
                         "### 후속 검증 과제", "연계 스킬: spot-segment-risers", "연계 스킬: track-search-share"):
                if need not in md:
                    bad("types --report-out", f"리포트에 «{need}»가 없다")
            bad_words = voice_hits(md)
            if bad_words:
                bad("types --report-out", "리포트에 금지 어휘가 있다(consulting-voice.md)", bad_words[:5])
            fails.extend(answer_shape(md, "types --report-out"))

        # 상태값 — 게이트 미달(× 4) · --series 만 준 경로 · 원천에 없는 유형(추세 미조회)
        rc, out = run(base + ["--seed-all", "seed_all.json", "--series", "all_plus_seed.json", "--yoy-gate", "100000",
                              "-o", "g.csv"], tmp)
        if rc or (tmp / "stage2_keywords.json").read_text(encoding="utf-8") != before:
            bad("types --series", "--series 만 줬을 때 비정상 종료하거나 2단 대상을 다시 쓴다", out[-300:])
        else:
            _, rows = read_csv(tmp / "g.csv")
            st = {r["type_name"]: r["trend_status"] for r in rows}
            if st.get("흔들의자") != "게이트 미달" or {r["type_name"]: r["yoy_12m"] for r in rows}.get("흔들의자") != "":
                bad("types --series", "전 12개월 합이 --yoy-gate × 4 미만인데 «게이트 미달»로 두지 않았다", st)
        rc, out = run(base + ["--seed-all", "seed_all.json", "--series", "seed_all.json", "-o", "n.csv"], tmp)
        _, rows = read_csv(tmp / "n.csv") if not rc else (None, [])
        if rc or {r["type_name"]: r["trend_status"] for r in rows}.get("흔들의자") != "추세 미조회":
            bad("types --series", "월별 원천에 그 유형 검색어가 없는데 «추세 미조회»로 두지 않았다", out[-300:])

        # 산출물 컬럼 = 문서 (양방향)
        for marker, got in [("submarkets_{seed}.csv", cols), ("submarket_keywords_{seed}.csv", kc),
                            ("attributes_{seed}.csv", ac), ("mix_{seed}.csv", mc), ("qualifiers_{seed}.csv", qcols)]:
            want = doc_columns(marker)
            got = list(got or [])
            if want is None:
                bad("SKILL.md", f"산출물 블록에 {marker} 가 없다")
            elif want != got:
                bad("SKILL.md", f"{marker} 컬럼이 스크립트 출력과 다르다",
                    f"문서에만 {sorted(set(want) - set(got))} · 스크립트에만 {sorted(set(got) - set(want))}"
                    f"{' · 순서 다름' if set(want) == set(got) else ''}")
    return report(fails)


# ── 리포트 문체 검사 (consulting-voice.md) ─────────────────────────────────
# 금지 어휘는 키트의 shared/scripts/check_voice_examples.py 정본을 먼저 읽고, 스킬만 따로 설치된 경우 아래 사본을 쓴다.
_VOICE_FALLBACK = ["몫", "이음", "닿은", "닿았", "닿는", "주인으로", "받은 경로", "요청 수", "요청한 수만큼", "진행 경로",
                   "해석 단계", "석 달", "열두 달", "여섯 달", "넓히기", "늘리기", "멈추기", "무엇으로 잴까", "기록 없음",
                   "시험 제작", "시험 게재", "시험으로", "한 편 시험", "작년", "몰림", "그 밖", "하한 합", "상한 합", "돌려준",
                   "받은 검색", "받은 키워드", "API", "monthly_volume", "cost_detail", "ads_metrics", "data_type=",
                   "keyword_info", "intent_finder", "path_finder", "cluster_finder", "trend_finder", "다음 검색 자리",
                   "자리 후보", "—", "우리 ", "차감"]


def voice_hits(text):
    try:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "shared" / "scripts"))
        from check_voice_examples import check_text   # noqa: E402
        return check_text(text)
    except ImportError:
        out = []
        for line in (x.strip() for x in text.split("\n")):
            bare = re.sub(r"«[^»]*»", "«»", line)
            out += [(w, line[:90]) for w in _VOICE_FALLBACK if w in bare]
        return out


def answer_shape(md, name):
    """결론 단계의 길이 · 모양 — 핵심 판단 60자 · 경영진 요약 칸마다 셋 · 과제 이름 30자 · 후속 검증 칩 32자 «?» · 굵게."""
    f = []
    vis = lambda s: s.replace("**", "")
    sec = md.split("## 결론과 실행 과제", 1)[-1]
    th = [x for x in sec.split("### 전략적 핵심 판단", 1)[-1].split("\n") if x.strip()]
    if not th or len(vis(th[0])) > 60 or th[0].rstrip().endswith("다.") is False:
        f.append((name, "핵심 판단이 60자 이하 한 문장(합쇼체)이 아니다", th[:1]))
    for cell in ("**현황**", "**우선 실행 과제**", "**핵심 리스크**"):
        body = sec.split(cell, 1)[-1].split("**", 1)[0] if cell in sec else ""
        items = [x for x in body.split("\n") if x.startswith("- ")]
        if not items or len(items) > 3 or any(x.rstrip().endswith("다.") for x in items):
            f.append((name, f"경영진 요약 {cell} 가 1~3개 명사형 항목이 아니다", items))
    if "### 실행 과제" in sec:
        rows = [x for x in sec.split("### 실행 과제", 1)[-1].split("###", 1)[0].split("\n") if re.match(r"^\| A\d", x)]
        for r in rows:
            nm = r.split("|")[2].strip()
            if len(vis(nm)) > 30 or "파일럿" not in nm:
                f.append((name, "실행 과제 이름이 30자 이하 «… 파일럿»이 아니다", nm))
    chips = re.findall(r"^\d+\. (.+)$", sec.split("### 후속 검증 과제", 1)[-1], re.M)
    if not chips:
        f.append((name, "후속 검증 과제가 없다", ""))
    for q in chips:
        if len(vis(q)) > 32 or not q.endswith("?") or "**" not in q:
            f.append((name, "후속 검증 칩이 32자 이하 «?» 질문 · 핵심어 굵게가 아니다", q))
    return f


def report(fails):
    if fails:
        print(f"실패 {len(fails)}건\n")
        for name, why, detail in fails:
            print(f"  ✗ {name}: {why}")
            if detail:
                print(f"      {str(detail).strip()[:200]}")
        print("\n문서의 예시와 스크립트가 어긋나 있다. 배포 전에 고칠 것.")
        return 1
    print("통과 — submarkets.py 계약 검증 완료 (API 호출 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
