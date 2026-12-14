#!/usr/bin/env python3
"""리포트 예시 문안 검사 — 렌더된 화면 글자에 금지 어휘가 남았는지 본다(consulting-voice.md 어휘 표).

렌더러는 멈추지 않는다(경고만). 대신 이 검사가 스킬 예시마다 렌더 결과를 읽어, 금지 어휘가 화면에 남으면 실패한다.
세 문서(리포트 · 브리프 · 부록)의 화면 글자만 본다 — 엑셀 보기의 원자료 행(검색어 원문)은 보지 않는다.

  python3 check_voice_examples.py                 # 리포트 스킬 예시 전부
  python3 check_voice_examples.py <skill> ...     # 고른 스킬만
API · 네트워크 없음.
"""
from __future__ import annotations

import html
import pathlib
import re
import subprocess
import sys
import tempfile

KIT = pathlib.Path(__file__).resolve().parents[2]

# (금지 어휘, 바꿀 말) — consulting-voice.md 어휘 표와 맞춘다. 검색어 원문 인용(«…») 안은 보지 않는다.
BANNED = [
    ("몫", "비율 · 첫 브랜드 기준 집계"), ("이음", "연결"), ("닿은", "도달 · 선점"), ("닿았", "도달 · 선점"), ("닿는", "도달 · 선점"),
    ("주인으로", "귀속 · 기준 집계"), ("받은 경로", "조회 표본"), ("요청 수", "조회 한도"), ("요청한 수만큼", "조회 한도 도달"),
    ("진행 경로", "분석 경로"), ("해석 단계", "분석가 해석"), ("석 달", "3개월"), ("열두 달", "12개월"), ("여섯 달", "6개월"),
    ("넓히기", "확대 조건"), ("늘리기", "확대 조건"), ("멈추기", "중단 조건"), ("무엇으로 잴까", "측정 지표"),
    ("기록 없음", "미반영"), ("시험 제작", "파일럿"), ("시험 게재", "파일럿"), ("시험으로", "파일럿으로"), ("한 편 시험", "파일럿"),
    ("작년", "전년 동기"), ("몰림", "쏠림 · 집중"), ("그 밖", "기타"), ("하한 합", "합계(하한)"), ("상한 합", "합계(상한)"),
    ("돌려준", "반환된 · 조회된"), ("받은 검색", "조회한 검색"), ("받은 키워드", "조회한 키워드"), ("주인으로", "기준으로 집계"),
    ("API", "조회 · 데이터"), ("monthly_volume", "월별 검색량"), ("cost_detail", "호출 비용"), ("ads_metrics", "검색량"),
    ("data_type=", "조회 지표"), ("keyword_info", "검색량 조회"), ("intent_finder", "연관 검색어 조회"), ("path_finder", "검색 경로 조회"),
    ("cluster_finder", "검색어 군집 조회"), ("trend_finder", "급상승 이슈 조회"),
    ("원장", "수치 산출 근거 · 조회 기록"), ("Fact Base", "수치 산출 근거"),
    ("다음 검색 자리", "지점"), ("즉시", "시기 표현 금지"), ("자리 후보", "지점 후보"), ("—", "줄표 금지"), ("우리 ", "자사 · 사내"), ("차감", "누적 정산"),
]
DOC_IDS = ("report", "brief", "appx")


def visible_docs(page: str) -> str:
    out = []
    for d in DOC_IDS:
        m = re.search(rf'<section[^>]*\bid="{d}"[^>]*>(.*?)</section>\s*(?=<section[^>]*\bid="|</main>|<footer|$)', page, re.S)
        if not m:
            m = re.search(rf'id="{d}"(.*?)(?=id="(?:{"|".join(x for x in DOC_IDS + ("xlsx-view", "pptx-view") if x != d)})"|$)', page, re.S)
        if m:
            out.append(m.group(1))
    body = "\n".join(out) or page
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", body, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", "\n", body))


def check_text(text: str) -> list:
    hits = []
    for line in (x.strip() for x in text.split("\n")):
        if not line:
            continue
        bare = re.sub(r"«[^»]*»", "«»", line)               # 검색어 원문 인용은 제외
        for w, rp in BANNED:
            if w in bare:
                hits.append((w, rp, line[:90]))
    return hits


def render(skill: pathlib.Path, out: pathlib.Path) -> str:
    ex = skill / "assets/report.example.json"
    subprocess.run([sys.executable, str(skill / "scripts/render_report.py"), str(ex), "-o", str(out), "--no-pptx"],
                   check=True, capture_output=True, text=True)
    return out.read_text(encoding="utf-8")


def main(argv) -> int:
    for st in (sys.stdout, sys.stderr):           # Windows 한국어 콘솔(cp949)에서 «»·✓ 출력으로 죽지 않게
        if hasattr(st, "reconfigure"):
            st.reconfigure(encoding="utf-8")
    if any(a in ("-h", "--help") for a in argv):
        print("사용법: python3 shared/scripts/check_voice_examples.py [스킬 이름 ...]\n"
              "각 스킬의 assets/report.example.json 을 렌더해 리포트 · 브리프 · 부록 화면 글자에서 금지 어휘를 찾는다(«…» 인용 검색어 제외 · API 호출 없음).")
        return 0
    unknown = [a for a in argv if not (KIT / "skills" / a / "assets/report.example.json").is_file()]
    if unknown:
        print(f"예시가 없는 스킬: {', '.join(unknown)}", file=sys.stderr)
        return 2
    skills = [KIT / "skills" / a for a in argv] if argv else sorted(
        p.parent.parent for p in (KIT / "skills").glob("*/assets/report.example.json") if (p.parent.parent / "scripts/render_report.py").exists())
    bad = 0
    with tempfile.TemporaryDirectory() as td:
        for sk in skills:
            page = render(sk, pathlib.Path(td) / f"{sk.name}.html")
            hits = check_text(visible_docs(page))
            if hits:
                bad += 1
                print(f"✗ {sk.name}: 금지 어휘 {len(hits)}건")
                for w, rp, ln in hits[:12]:
                    print(f"    «{w}» → {rp} · {ln}")
            else:
                print(f"✓ {sk.name}")
    print("통과" if not bad else f"실패 — 스킬 {bad}개")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
