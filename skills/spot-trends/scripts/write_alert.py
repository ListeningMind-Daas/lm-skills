#!/usr/bin/env python3
"""trend_alert_{category}.md 작성 — 스크립트 출력(CSV·issue_meta.json)에서만 값을 옮긴다(수기 수치 없음). SKILL.md STEP 8.

    python3 write_alert.py trend_signals.csv --category "KR 선스틱" --queried-at 2026-09-28 \\
        --gate 3000 --refmonth-check check_refmonth.txt [--include-last-month] [--note "가정: …"] \\
        -o trend_alert_sunstick.md [--issue-only trend_signals_issue_only.csv --issue-meta issue_meta.json]

절 구성 — ① 헤더(기준월·조회일·지연·게이트·등급 기준·작은 풀 경고·확산 폭 강도) ② 수집 사실(issue_meta: 호출·넓힘·
limit 절단·띄어쓴 시드·크레딧 대조·범위 밖·스크린·병합) ③ 판정 행 전체(등급 유무와 관계없이 전부 · 수치 병기)
④ 신생·저기저 급등 후보(기저가 게이트 미만이거나 전년 0 — 측정된 현재·전년 볼륨, 성장률은 참고) ⑤ 이슈 신호만 ·
검색량 미확인(사유별 — 스크린 탈락은 volume_avg 병기) ⑥ 라벨·한계.

신호 CSV에 이슈 근거(issue_*)가 붙어 있는데 --issue-only·--issue-meta가 없으면 멈춘다(미판정 후보·수집 사실이 조용히 빠지는 것을 막는다).
기준월은 CSV의 data_ref_month(= 응답 monthly_volume 최신 월)에서 읽고, 지연은 조회일과의 차로 계산한다.
«잠정»은 trend_signals.py가 두 모드(마지막 달 제외·포함)를 비교해 붙인 표시를 그대로 옮기고, 근거로 다른 모드의
등급·성장률(growth_other_mode)을 비고에 함께 적는다. 마지막 달 완결성 의심 건수는 check_refmonth.py 출력
(--refmonth-check · 사람용 텍스트 또는 --json)에서 읽어 헤더에 싣는다(SKILL.md STEP 4). 같은 표기 그룹 안의 성장률
부호 갈림(group_growth_split)은 헤더 경고와 비고에 싣는다.
"""
import argparse, csv, json, re, sys

SMALL_POOL_ABS, SMALL_POOL_SHARE = 20, 0.25   # trend_signals.py와 같은 [가정]
WEAK_SPREAD = 50                               # [가정] 후보가 이보다 적으면 확산 폭은 약한 근거


def lag(ref, queried):
    return (int(queried[:4]) - int(ref[:4])) * 12 + int(queried[5:7]) - int(ref[5:7])


def num(v, fmt="{:,}"):
    try:
        return fmt.format(int(float(v)))
    except (TypeError, ValueError):
        return "-"


def pct(v):
    return f"{float(v):+.0%}" if v not in ("", None) else "-"


def pp(r):
    return f"{float(r['accel']) * 100:+.0f}" if r["accel"] else (f"계산 불가({r['accel_note']})" if r["accel_note"] else "계산 불가")


def issue_cell(r):
    return f"{r['issue_score']} · {r['issue_n_dates']}일" if r.get("issue_score") else "-"


def read_refmonth(path):
    """check_refmonth.py 출력 → (검사 행 수, 의심 행 수, 의심 목록 문자열들). --json 출력과 사람용 텍스트 모두 받는다."""
    txt = open(path, encoding="utf-8").read()
    if txt.lstrip().startswith("{"):
        o = json.loads(txt)
        fl = [f"{k}: {p:,} → {c:,}" for k, _, p, c in o.get("flagged", [])]
        return o.get("checked"), o.get("last_month_suspect"), fl
    m1 = re.search(r"\((\d+)행 검사\)", txt)
    m2 = re.search(r"이상 의심: (\d+)행", txt)
    if not (m1 and m2):
        sys.exit(f"{path}에서 마지막 달 완결성 결과를 읽지 못했다 — check_refmonth.py 출력(또는 --json)을 줄 것")
    fl = [ln.strip() for ln in txt.splitlines() if re.match(r"\s{4}\S.*: [\d,]+ → [\d,]+", ln)]
    return int(m1.group(1)), int(m2.group(1)), fl


def meta_lines(meta):
    """수집 사실 — issue_candidates.py가 기록한 값만 옮긴다(P2)."""
    L = ["", "## 수집 사실 (급상승 이슈 조회 · 검색량 스크린)", ""]
    for c in meta.get("calls", []):
        L.append(f"- «{c['seed']}» {c['period']}일: 반환 {c['returned']}건 · 범위 안 {c['in_scope']}건 · 매칭 total "
                 f"{c['total'] if c['total'] is not None else '-'} · limit {c['limit']} · 호출 비용 {c['cost']} [실제 데이터]")
    for n in meta.get("notes", []):
        if "반환" in n and "범위 안" in n and "절단" not in n:
            continue          # 호출 줄과 같은 내용
        L.append(f"- {n}")
    L.append(f"- {meta['credit']['line']}")
    ex = meta.get("excluded") or []
    if ex:
        L.append(f"- 범위 밖 제외 {len(ex)}개 (STEP 2 · --exclude · 검색량 미조회): "
                 + ", ".join(ex[:12]) + (f" 외 {len(ex) - 12}개" if len(ex) > 12 else ""))
    if meta.get("seed_candidates"):
        L.append(f"- 시드 자체를 후보에 포함: {', '.join(meta['seed_candidates'])} (--no-seed로 뺄 수 있습니다)")
    sc = meta.get("screen")
    if sc:
        L.append(f"- {sc['summary']} · 검색량 스크린 호출 비용 {sc.get('ads_metrics_cost', '-')} · "
                 f"시계열 조회 결정식 {sc['all_credits_formula']}")
        L += [f"  - {m}" for m in sc.get("merges", [])]
    return L


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--category", required=True)
    ap.add_argument("--queried-at", required=True, help="조회일 YYYY-MM-DD")
    ap.add_argument("--gate", type=int, default=3000, help="trend_signals.py에 준 --gate 값")
    ap.add_argument("--include-last-month", action="store_true", help="trend_signals.py를 이 옵션으로 돌렸으면 함께 준다")
    ap.add_argument("--note", default="", help="가정·범위 제외 등 한 줄")
    ap.add_argument("--refmonth-check", help="check_refmonth.py 출력 파일(텍스트 또는 --json) — 마지막 달 완결성 의심 건수를 "
                                             "헤더에 싣는다(STEP 4 필수 · 없으면 멈춘다)")
    ap.add_argument("--no-refmonth-check", action="store_true",
                    help="완결성 점검 없이 쓴다 — 헤더에 «미점검 [데이터 공백]»이 적힌다")
    ap.add_argument("--issue-only", help="trend_signals.py --evidence가 쓴 «이슈 신호만 · 검색량 미확인» CSV")
    ap.add_argument("--issue-meta", help="issue_candidates.py가 쓴 issue_meta.json — 수집 사실 절")
    ap.add_argument("--gl", default="", help="분석 국가(kr · us · jp) — 후속 검증 과제의 인계 파일(next/<스킬>.json)에 적는다")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()

    R = list(csv.DictReader(open(a.csv, encoding="utf-8-sig")))
    if not R:
        sys.exit("CSV가 비었다")
    ref, end = R[0]["data_ref_month"], R[0]["window_end"]
    if a.include_last_month != (ref == end):
        sys.exit(f"--include-last-month 표시가 CSV와 어긋난다 (기준월 {ref} · 창 종료월 {end})")
    has_issue = any(r.get("issue_score") for r in R)
    if has_issue and not (a.issue_only and a.issue_meta):
        sys.exit("신호 CSV에 이슈 근거가 있다 — --issue-only <..._issue_only.csv>와 --issue-meta <issue_meta.json>을 함께 줘야 "
                 "미판정 이슈 후보와 수집 사실(절단·넓힘·크레딧)이 빠지지 않는다")
    if not a.refmonth_check and not a.no_refmonth_check:
        sys.exit("--refmonth-check <check_refmonth.py 출력>을 줘야 한다 — 마지막 달 완결성 의심 건수는 알림에 들어가야 한다"
                 "(STEP 4). 점검 없이 쓰려면 --no-refmonth-check")
    meta = json.load(open(a.issue_meta, encoding="utf-8")) if a.issue_meta else None
    n_gate = sum(1 for r in R if r["gated_out"] == "게이트 미달")
    n_unc = sum(1 for r in R if r["gated_out"] == "계산 불가")
    n_dup = sum(1 for r in R if r["gated_out"] == "같은 검색의 중복")
    live = [r for r in R if not r["gated_out"]]
    groups = {}
    for r in R:
        if not r["dup_of"]:
            groups.setdefault(r["canonical"], []).append(r)
    multi = {c: rs for c, rs in groups.items() if len(rs) > 1}
    graded = [r for r in R if r["grade"]]
    basis = next((r.get("grade_basis") for r in live if r.get("grade_basis")), "")
    mode = "마지막 달 포함(요청) · 미완결 가능성 있음" if a.include_last_month else "마지막 달 제외(기본)"
    n_cand = len(meta["screen"]["rows"]) if meta and meta.get("screen") else len(R)
    n_diff = sum(1 for r in live if r["diffusion"] != "")

    L = [f"# 트렌드 신호 알림 · {a.category}", "",
         f"데이터 기준월 **{ref}** / 조회일 **{a.queried_at}** / 지연 **{lag(ref, a.queried_at)}개월** [실제 데이터]", "",
         f"- 계산 창 종료월 {end} · {mode}",
         f"- 기저 게이트 전년 동기 창 ≥ {a.gate:,}건 (가속도의 직전 창에도 적용) [가정] · 등급 절대 하한 성장률 > 0 [가정]",
         "- 등급 기준: " + (f"**{basis}** · 백분위 대신 절대 기준 [가정]: S 성장률 ≥ 50%·지속 ≥ 6개월·가속도 ≥ 0 / "
                          "A ≥ 30%·≥ 3개월·가속도 > −20%p(또는 계산 불가) / B ≥ 15%·≥ 2개월"
                          if basis.startswith("절대") else "백분위 점수 S≥0.85 A≥0.70 B≥0.55 [가정]"),
         f"- 행 {len(R)} · 판정 {len(live)} · 게이트 미달 {n_gate} · 계산 불가 {n_unc} · 같은 검색의 중복 {n_dup} [데이터 공백·추정]",
         f"- canonical {len(groups)}그룹 · 표기변형 묶음: "
         + (", ".join(f"{' / '.join(r['keyword'] for r in rs)} (전년 동기 창 하한 {int(rs[0]['group_prev_year_lo']):,} ~ "
                      f"상한 {int(rs[0]['group_prev_year_hi']):,}건 [추정])" for rs in multi.values()) or "없음"),
         f"- 두 모드 비교: 등급 보유 {sum(1 for r in R if r['grade'] or r['grade_other_mode'])}행 중 "
         f"«잠정» {sum(1 for r in R if r['provisional'])}행 (등급·성장률 부호가 모드에 따라 달라짐 · 근거는 판정 표 비고의 "
         f"«{'마지막 달 제외' if a.include_last_month else '마지막 달 포함'} 모드» 값)"]
    if a.refmonth_check:
        chk, sus, fl = read_refmonth(a.refmonth_check)
        L.append(f"- 마지막 달({ref}) 완결성: {chk}행 검사 중 의심 {sus}행 [실제 데이터 · check_refmonth]"
                 + (" · " + " · ".join(fl[:5]) if fl else "")
                 + (" · 판정은 마지막 달 제외 모드라 직접 영향 없음" if sus and not a.include_last_month else "")
                 + (" · ⚠️ 마지막 달 포함 모드로 판정했습니다. 의심 행의 등급은 잠정으로 읽습니다" if sus and a.include_last_month else ""))
    else:
        L.append(f"- 마지막 달({ref}) 완결성: 미점검 [데이터 공백] (--no-refmonth-check)")
    splits = {r["canonical"]: r["group_growth_split"] for r in R if r.get("group_growth_split")}
    if splits:
        L.append(f"- ⚠️ 같은 표기 그룹 안에서 성장률 부호가 갈리는 그룹 {len(splits)}개 [추정]: "
                 + " · ".join(splits.values()))
        L.append("  - 그룹(카테고리) 전체의 상승이 아니라 표기 이동일 수 있습니다 (해석).")
        L.append("  - 등급은 행 단위이므로 «○○가 뜬다»로 일반화하지 않습니다.")
    small = len(live) < max(SMALL_POOL_ABS, SMALL_POOL_SHARE * len(R))
    if small:
        L.append(f"- ⚠️ 판정 풀이 작습니다: {len(live)}/{len(R)}행 [가정 기준 {SMALL_POOL_ABS}행 또는 {SMALL_POOL_SHARE:.0%}].")
        L.append("  - 등급은 이 몇 행 안의 판단입니다.")
        L.append("  - 비수기 계절 품목이면 trend_signals.py --window 12로 재집계합니다(0크레딧).")
        L.append(f"- ⚠️ 확산 폭은 이번에 의미가 없습니다: 판정 {len(live)}행 안에서 토큰을 공유하는 몇 행의 비율이라 "
                 "0·0.5·1 같은 값만 나옵니다 [가정].")
        L.append("  - 확산 폭은 등급 해석 · 순위에 쓰지 않습니다.")
    elif n_cand < WEAK_SPREAD or n_diff < len(live):
        L.append(f"- 확산 폭은 약한 근거: 후보 {n_cand}개(기준 {WEAK_SPREAD}개 [가정]) · 확산 계산된 판정 행 {n_diff}/{len(live)}"
                 ". 확산은 후보군 안에서만 측정합니다.")
    if a.note:
        L.append(f"- {a.note}")
    if meta:
        L += meta_lines(meta)
    L += write_tables(a, R, live, graded)
    ans, nexts = answer_step(a, R, live, graded, meta, small, basis)
    L += ans
    open(a.out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    written = write_next(a, nexts, ref)
    print(f"→ {a.out} (판정 {len(live)}행 · 등급 {len(graded)}행 · 잠정 {sum(1 for r in R if r['provisional'])}행)"
          + (f" · 인계 파일 {', '.join(written)}" if written else ""))


GRADE_ORDER = {"S": 0, "A": 1, "B": 2}


def is_fresh(r):
    """신생·저기저 — 기저가 게이트 미만이거나 전년 동기 창이 0인데, 최근 창 볼륨은 측정됐다."""
    if r["dup_of"] or not r.get("volume_window") or float(r["volume_window"]) <= 0:
        return ""
    if r["gated_out"] == "게이트 미달":
        return "기저 게이트 미달"
    if r["gated_out"] == "계산 불가" and float(r["volume_prev_year_window"] or 0) == 0:
        return "전년 동기 0 · 신생" + (f" (결측 {r['missing_in_window']}개월 포함)" if r["missing_in_window"] not in ("", "0") else "")
    return ""


def write_tables(a, R, live, graded):
    L = ["", f"## 판정 행 전체 ({len(live)}행 · 등급 유무와 관계없이)", "",
         "| 등급 [추정] | 키워드 | 성장률 YoY | 가속도(%p) | 지속(개월) | 확산 | 최근 창 | 전년 동기 창 | 이슈 점수 · 인덱스일 수 | 비고 |",
         "|---|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    other = "마지막 달 제외" if a.include_last_month else "마지막 달 포함"
    for r in sorted(live, key=lambda r: (GRADE_ORDER.get(r["grade"], 9), -float(r["growth"] or 0))):
        prov = r["provisional"]
        if prov:
            og = r.get("growth_other_mode")
            prov += (f" ({other} 모드: 등급 {r['grade_other_mode'] or '없음'} · 성장률 "
                     + (f"{float(og):+.1%}" if og not in ("", None) else "계산 불가") + ")")
        split = f"그룹 내 부호 갈림({r['group_growth_split']})" if r.get("group_growth_split") else ""
        note = " · ".join(x for x in (r["grade_floor"], "" if r["grade"] or r["grade_floor"] else "기준 미달",
                                      prov, split, r.get("grade_basis", "")) if x)
        L.append(f"| {r['grade'] or '-'} | {r['keyword']} | {pct(r['growth'])} | {pp(r)} | {r['persistence_months']} | "
                 f"{r['diffusion'] or '-'} | {num(r.get('volume_window'))} | {num(r['volume_prev_year_window'])} | "
                 f"{issue_cell(r)} | {note} |")
    if not live:
        L.append("| - | 판정 행 없음 | | | | | | | | |")
    if not graded:
        L += ["", "- 등급을 받은 신호가 없으며, 판정 행의 수치는 위 표와 같습니다."]
    ev = [r for r in graded if r.get("issue_score")]
    if ev:
        L += ["", "**등급 신호의 이슈 근거** (구글 기반 이슈 인덱스 · 이슈는 검색량이 아님)"]
        for r in ev:
            L.append(f"- {r['keyword']}: 요약 {r['issue_summary_ai'] or '-'} [추정 · AI 생성 요약]"
                     + (f" · 출처 확인 문장: {r['issue_source_checked']} [실제 데이터]" if r.get("issue_source_checked") else "")
                     + (f" · 출처 {r['issue_sources'].split(' | ')[0]}" if r.get("issue_sources") else ""))

    fresh = [(r, is_fresh(r)) for r in R if is_fresh(r)]
    L += ["", f"## 신생·저기저 급등 후보 ({len(fresh)}건 · 기저가 게이트 미만 · 성장률은 참고)", "",
          "- 검색량은 **측정됐습니다** [실제 데이터].",
          f"- 전년 동기 창이 게이트({a.gate:,}건) 미만이거나 0이라 성장률이 기저 효과로 부풀어 **등급을 매기지 않습니다**.",
          "- «신생 키워드 감지»는 이 절의 규모(최근 창 · 최신 월)와 검색 시작 월로 판단합니다.", "",
          "| 키워드 | 구분 [데이터 공백] | 최근 창 | 전년 동기 창 | 최신 월 볼륨 | 검색 시작 월 | 성장률 (참고) | 이슈 점수 · 인덱스일 수 |",
          "|---|---|---:|---:|---:|---|---:|---:|"]
    for r, why in sorted(fresh, key=lambda x: -float(x[0]["volume_window"])):
        L.append(f"| {r['keyword']} | {why} | {num(r['volume_window'])} | {num(r['volume_prev_year_window'])} | "
                 f"{num(r.get('volume_latest'))} ({r['data_ref_month']}) | {r.get('first_active_month') or '-'} | "
                 f"{pct(r['growth']) if r['growth'] else '정의 불가'} | {issue_cell(r)} |")
    if not fresh:
        L.append("| - | 없음 | | | | | | |")
    if a.issue_only:
        L += issue_only_section(a, R, {r["canonical"] for r, _ in fresh})
    L += ["",
          "라벨: 성장률·가속도·지속성·확산·볼륨 = [실제 데이터]에서 직접 계산 · 점수·등급·표기변형 그룹 볼륨·병합 = [추정] · "
          "게이트·하한·절대 기준·마지막 달 처리 = [가정] · 미달·결측·미반환 = [데이터 공백] · 이슈 요약(AI 생성) = [추정] · "
          "출처로 확인한 문장 = [실제 데이터]",
          "한계: 월 그레인·기준월은 응답에서 읽음(«몇 개월 빠른 신호»는 지연을 빼고 말함) · 원인은 이슈 요약·출처로 가설만 제시(인과 단정 금지) · "
          "이슈 인덱스는 구글 기반(네이버 비중이 큰 시장에서 «국내 이슈 전체» 아님)이고 이슈는 검색량이 아님 · "
          "확산 폭은 후보군 내부 · 검색은 관심 신호이지 구매가 아님 · volume_trend 필드는 판정에 쓰지 않음"]
    return L


def issue_only_section(a, R, fresh_canon):
    O = list(csv.DictReader(open(a.issue_only, encoding="utf-8-sig")))
    ex = [o for o in O if o["reason"] == "범위 밖 제외"]
    moved = [o for o in O if o["reason"] != "범위 밖 제외" and o["canonical"] in fresh_canon]
    T = [o for o in O if o not in ex and o not in moved]
    by = {}
    for o in T:
        key = o["reason"].split(" → ")[0]
        by[key] = by.get(key, 0) + 1
    ref = R[0]["data_ref_month"]
    n_after = sum(1 for o in T if o["after_ref_month"])
    L = ["", f"## 이슈 신호만 · 검색량 미확인 ({len(T)}건)", "",
         "- 이슈 목록에는 있지만 검색량으로 판정하지 못한 후보이며 **등급을 매기지 않습니다**.",
         "- «미확인»은 «상승하지 않음»이 아니라 «아직 판단할 근거가 없음»입니다.",
         "- 이슈 인덱스는 구글 기반이라 «국내 이슈 전체»가 아닙니다.", "",
         "- 사유별: " + (" · ".join(f"{k} {v}" for k, v in by.items()) or "없음")
         + (f" · 신생·저기저 절로 옮김 {len(moved)}" if moved else "")
         + (f" · 범위 밖 제외 {len(ex)}(아래 표에 없음)" if ex else "") + " [데이터 공백]",
         f"- «기준월 이후»는 마지막 인덱스일이 데이터 기준월 {ref}보다 늦은 이슈이며, 그 기간의 검색량은 아직 월간 집계에 없습니다.",
         f"  - 조회 기간이 짧을수록(14일) 거의 모든 이슈가 «예»입니다(이번 {n_after}/{len(T)}).",
         "  - 재판정 날짜가 아니며, 이슈 문자열이 검색어가 아닐 수 있어(사건명 · 인물명 등) 다음 기준월 판정을 보장하지 않습니다.",
         *(["- «스크린 탈락»은 볼륨이 **측정됐지만**(volume_avg = 최신 3개월 평균) 스크린 기준 미만이라 시계열을 조회하지 않은 후보입니다.",
            "- «검색량 미반환»은 응답에 행이 없던 후보입니다."] if by.get("스크린 탈락") else []),
         "", "| 키워드 | 미확인 사유 [데이터 공백] | volume_avg (스크린) | 이슈 점수 | 인덱스일 수 | 최근 인덱스일 | 기준월 이후 | 요약 [추정] | 출처 확인 문장 [실제 데이터] |",
         "|---|---|---:|---:|---:|---|---|---|---|"]
    for o in T:
        L.append(f"| {o['keyword']} | {o['reason']} | {num(o.get('volume_avg'))} | {o['issue_score'] or '- (이슈 근거 없음)'} | "
                 f"{o['issue_n_dates'] or '-'} | {o['index_date_last'] or '-'} | {o['after_ref_month'] or '-'} | "
                 f"{o['summary_ai'] or '-'} | {o['source_checked'] or '- (미확인)'} |")
    if not T:
        L.append("| - | 없음 | | | | | | | |")
    return L


# ───────────────────────── 핵심 판단 · 경영진 요약 · 실행 과제 · 후속 검증 과제 (consulting-voice.md · 2026-12-13)
# 숫자는 위 표와 같은 CSV 값만 쓴다. 자사가 없으므로 강조는 «주목할 변화» 하나(등급 1위 → 없으면 신생 1위).
THESIS_MAX, ACTION_MAX, CHIP_MAX = 60, 30, 32
LINKED = {"map-entry-situations", "track-search-share"}


def fresh_rows(R):
    return sorted(((r, is_fresh(r)) for r in R if is_fresh(r)), key=lambda x: -float(x[0]["volume_window"]))


def issue_only_count(a, fresh_canon):
    if not a.issue_only:
        return None
    O = list(csv.DictReader(open(a.issue_only, encoding="utf-8-sig")))
    return sum(1 for o in O if o["reason"] != "범위 밖 제외" and o["canonical"] not in fresh_canon)


def josa(word, pair):
    """받침에 맞는 조사 — pair 는 «을를» · «은는» · «이가» · «과와» · «으로로»(받침 ㄹ 은 «로»)."""
    ch = next((c for c in reversed(str(word)) if "가" <= c <= "힣"), "")
    jong = (ord(ch) - 0xAC00) % 28 if ch else 0
    if pair == "으로로":
        return "로" if jong in (0, 8) else "으로"
    return pair[0] if jong else pair[1]


def fit(cands, n):
    """후보 문장 중 길이 n 이하인 첫 것 — 키워드가 길면 키워드를 뺀 문장으로 물러선다."""
    return next((c for c in cands if len(c.replace("**", "")) <= n), cands[-1])


def decide(a, R, live, graded, meta, small, basis):
    """핵심 판단 · 실행 과제 · 후속 검증 과제를 정한다 — 알림(md)과 리포트(to_report.py)가 같은 결정을 쓴다.
    주목할 변화는 같은 표기 묶음 안에서 부호가 갈리지 않는 등급 신호를 먼저 고른다(갈리면 표기 이동일 수 있다)."""
    ref = R[0]["data_ref_month"]
    seed = ((meta or {}).get("seeds") or [a.category])[0]
    fresh = fresh_rows(R)
    n_io = issue_only_count(a, {r["canonical"] for r, _ in fresh})
    top = sorted(graded, key=lambda r: (bool(r.get("group_growth_split")), GRADE_ORDER.get(r["grade"], 9), -float(r["growth"] or 0)))
    focus = top[0] if top else None
    fr = fresh[0][0] if fresh else None
    rising = [r["keyword"] for r in top[:5]]
    tasks, qs = [], []
    kpi = "자사 채널 유입 · 클릭 (기준값은 자사 지표)"
    if focus:
        kw = focus["keyword"]
        thesis = fit([f"«{kw}» 상승 신호에 맞춘 콘텐츠 파일럿부터 진행합니다.",
                      "등급 1위 상승 신호에 맞춘 콘텐츠 파일럿부터 진행합니다."], THESIS_MAX)
        tag = "가설 기반 파일럿 · 자사 지표 검증"
        tasks.append(("A1", "상승 신호 대응 콘텐츠 파일럿", f"«{kw}» 검색", kpi,
                      "다음 기준월에도 전년 동기 대비 상승이 유지되고 자사 채널 유입이 기준값 이상인 경우 단계적 확대",
                      "다음 기준월 증감률이 0 이하로 바뀌거나 자사 채널 유입이 기준값 미달인 경우 현행으로 원복"))
    elif fr:
        kw = fr["keyword"]
        thesis = fit([f"«{kw}» 신생 검색어는 확대 대신 모니터링부터 진행합니다.",
                      "신생 검색어 1위는 확대 대신 모니터링부터 진행합니다."], THESIS_MAX)
        tag = "등급 없음 · 모니터링"
    else:
        kw = seed
        thesis = "등급을 받은 상승 신호가 없어 확대 대신 모니터링을 유지합니다."
        tag = "등급 없음 · 모니터링"
    if fr:
        tasks.append((f"A{len(tasks) + 1}", "신생 검색어 모니터링 파일럿", f"«{fr['keyword']}» 검색",
                      "최근 창 검색량 · 자사 채널 유입 (기준값은 자사 지표)",
                      f"전년 동기 창이 게이트({a.gate:,}건) 이상이 되어 등급 판정이 가능한 경우 단계적 확대",
                      "다음 기준월 최근 창 검색량이 줄어드는 경우 현행으로 원복"))

    now = []
    if focus:
        now.append(f"«{focus['keyword']}» 전년 동기 대비 {pct(focus['growth'])} · 가속도 {pp(focus)}%p · "
                   f"지속 {focus['persistence_months']}개월 (등급 {focus['grade']} · {focus.get('grade_basis') or basis or '백분위'})")
    now.append(f"판정 {len(live)}행 중 등급 {len(graded)}행 · 잠정 {sum(1 for r in R if r['provisional'])}행")
    now.append(f"신생·저기저 급등 후보 {len(fresh)}건" + (f" · 검색량 미확인 이슈 {n_io}건" if n_io is not None else ""))
    risks = [f"데이터 기준월 {ref} 기준, 조회일 대비 지연 {lag(ref, a.queried_at)}개월"]
    if focus and focus["provisional"]:
        risks.append("등급 1위가 마지막 달 처리 방식에 따라 달라지는 잠정 신호")
    elif small:
        risks.append(f"판정 {len(live)}행 기준 등급, 후보군 내 상대 순위 아님")
    risks.append("상승 원인 미검토, 이슈 요약은 추정")

    q_cep = {"q": "이 상승은 **어떤 구매 상황**에서 생깁니까?",
             "how": f"«{seed}»{josa(seed, '을를')} 분석 키워드로 진입 상황 분석(map-entry-situations)을 실행해 상승 검색어가 속한 구매 상황을 확인합니다 (크레딧 소요 · 견적 승인 후).",
             "branches": [("특정 상황에 상승이 집중되는 경우", "A1 콘텐츠를 그 상황 중심으로 재설정"),
                          ("여러 상황에 고르게 퍼지는 경우", "A1 적용 대상 유지")],
             "skill": "map-entry-situations",
             "pass": [{"label": "카테고리 키워드", "values": [seed]}, {"label": "국가", "values": [a.gl or "확인 필요"]},
                      {"label": "상승 검색어", "values": rising or [kw]}]}
    q_sov = {"q": "상승이 **브랜드 간 검색 점유**를 바꿉니까?",
             "how": "상승 검색어 중 브랜드 · 제품명을 브랜드 사전으로 정리한 뒤 브랜드 검색 점유 분석(track-search-share)으로 전년 동기 대비 점유 변화를 확인합니다 (크레딧 소요 · 견적 승인 후).",
             "branches": [("특정 브랜드 점유가 늘어나는 경우", "벤치마크 경쟁사 모니터링 대상에 추가"),
                          ("점유 변화가 없는 경우", "A1 실행 순서 유지")],
             "skill": "track-search-share",
             "pass": [{"label": "카테고리 키워드", "values": [seed]}, {"label": "국가", "values": [a.gl or "확인 필요"]},
                      {"label": "상승 검색어 (브랜드 · 제품명 후보 · 사람 확인 필요)", "values": rising or [kw]}]}
    q_keep = {"q": "다음 기준월에도 **상승이 유지**됩니까?",
              "how": "다음 기준월 데이터로 같은 후보의 월별 검색량을 다시 조회해 재집계합니다 (크레딧 소요 · 월별 검색량 조회는 검색어마다 누적).",
              "branches": [("전년 동기 대비 상승이 유지되는 경우", "A1 단계적 확대"),
                           ("증감률이 0 이하로 바뀌는 경우", "A1 현행으로 원복")],
              "skill": "", "pass": []}
    qs = [q_cep, q_sov, q_keep] if focus else [q_cep, q_keep]
    return {"ref": ref, "seed": seed, "thesis": thesis, "tag": tag, "kw": kw, "focus": focus, "fresh": fr,
            "rising": rising, "tasks": tasks, "now": now, "risks": risks, "qs": qs, "n_issue_only": n_io}


def answer_step(a, R, live, graded, meta, small, basis):
    D = decide(a, R, live, graded, meta, small, basis)
    thesis, tag, kw, focus, fr = D["thesis"], D["tag"], D["kw"], D["focus"], D["fresh"]
    tasks, now, risks, qs = D["tasks"], D["now"], D["risks"], D["qs"]
    L = ["", "## 핵심 판단과 실행 과제", "",
         "### 전략적 핵심 판단", "", f"**{thesis}**", "", f"- 꼬리표: {tag}",
         f"- 주목할 변화: {('«' + kw + '»') if (focus or fr) else '없음'}", "",
         "### 경영진 요약", "", "**현황**", ""] + [f"- {x}" for x in now[:3]] +         ["", "**우선 실행 과제**", ""] + ([f"- {t[0]} {t[2]} {t[1].replace(' 파일럿', '')} 파일럿" for t in tasks[:3]] or ["- 모니터링 유지 (실행 과제 없음)"]) +         ["", "**핵심 리스크**", ""] + [f"- {x}" for x in risks[:3]] + ["", "### 실행 과제", ""]
    if tasks:
        L += ["| ID | 실행 과제 | 적용 대상 (Scope) | 측정 지표 (KPI) | 확대 조건 (Scale) | 중단 조건 (Stop) |",
              "|---|---|---|---|---|---|"] + [f"| {' | '.join(t)} |" for t in tasks]
    else:
        L.append("- 등급 · 신생 신호가 없어 실행 과제를 두지 않습니다.")
    L += ["", "### 후속 검증 과제", ""]
    for i, q in enumerate(qs, 1):
        L.append(f"- **Q{i}.** {q['q']}")
        L.append(f"  - 검증 방법: {q['how']}")
        L.append("  - 판단 기준: " + " · ".join(f"{c} → {t}" for c, t in q["branches"]))
        if q["skill"]:
            L.append(f"  - 연계 스킬: `{q['skill']}` · 인계 항목: "
                     + " · ".join(f"{p['label']} {', '.join(p['values'])}" for p in q["pass"])
                     + f" · 인계 파일: `next/{q['skill']}.json`")
        else:
            L.append("  - 연계 스킬: 이 스킬 재실행 (spot-trends)")
    return L, qs


def write_next(a, qs, ref):
    """후속 검증 과제의 연계 스킬 · 인계 항목을 <출력 폴더>/next/<스킬>.json 으로(계약 §5 v1.5 · lm-skill-next/v1)."""
    import pathlib
    out = pathlib.Path(a.out)
    names = []
    for q in qs:
        if q["skill"] not in LINKED:
            continue
        d = out.parent / "next"
        d.mkdir(exist_ok=True)
        f = d / f"{q['skill']}.json"
        f.write_text(json.dumps({"schema": "lm-skill-next/v1", "to_skill": q["skill"], "from_skill": "spot-trends",
                                 "from_report": out.name, "gl": a.gl or None, "latest_month": ref,
                                 "questions": [{"question": q["q"].replace("**", ""),
                                                "branches": [{"if": c, "then": t} for c, t in q["branches"]],
                                                "pass": q["pass"]}]}, ensure_ascii=False, indent=1), encoding="utf-8")
        names.append(f"next/{f.name}")
    return names


if __name__ == "__main__":
    main()
