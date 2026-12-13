#!/usr/bin/env python3
"""리포트 md 문장 금지 어휘 검사 — consulting-voice.md 어휘 표(selftest 전용 · API 없음).

키트 저장소 안에서는 공유 검사기(shared/scripts/check_voice_examples.py)의 BANNED · check_text 를 그대로 쓴다.
스킬만 따로 설치돼 공유 검사기가 없으면 아래 사본으로 검사한다(공유 목록이 바뀌면 이 사본도 맞춘다).
검색어 원문 인용(«…») 안은 보지 않는다.
"""
import pathlib
import re
import sys

_SHARED = pathlib.Path(__file__).resolve().parents[3] / "shared" / "scripts"
try:
    sys.path.insert(0, str(_SHARED))
    from check_voice_examples import BANNED  # noqa: E402
except Exception:  # 스킬 단독 설치
    BANNED = [
        ('몫', ""), ('이음', ""), ('닿은', ""), ('닿았', ""), ('닿는', ""), ('주인으로', ""), ('받은 경로', ""), ('요청 수', ""),
        ('요청한 수만큼', ""), ('진행 경로', ""), ('해석 단계', ""), ('석 달', ""), ('열두 달', ""), ('여섯 달', ""), ('넓히기', ""), ('늘리기', ""),
        ('멈추기', ""), ('무엇으로 잴까', ""), ('기록 없음', ""), ('시험 제작', ""), ('시험 게재', ""), ('시험으로', ""), ('한 편 시험', ""), ('작년', ""),
        ('몰림', ""), ('그 밖', ""), ('하한 합', ""), ('상한 합', ""), ('돌려준', ""), ('받은 검색', ""), ('받은 키워드', ""), ('주인으로', ""),
        ('API', ""), ('monthly_volume', ""), ('cost_detail', ""), ('ads_metrics', ""), ('data_type=', ""), ('keyword_info', ""), ('intent_finder', ""), ('path_finder', ""),
        ('cluster_finder', ""), ('trend_finder', ""), ('원장', ""), ('Fact Base', ""), ('다음 검색 자리', ""), ('즉시', ""), ('Strategic Thesis', ""), ('자리 후보', ""),
        ('—', ""), ('우리 ', ""), ('차감', ""),
    ]


def check_md(text: str) -> list:
    """(금지 어휘, 줄) 목록. 비면 통과."""
    hits = []
    for line in (x.strip() for x in text.split("\n")):
        if not line:
            continue
        bare = re.sub(r"«[^»]*»", "«»", line)
        hits += [(w, line[:100]) for w, _ in BANNED if w in bare]
    return hits


if __name__ == "__main__":
    bad = 0
    for p in sys.argv[1:]:
        for w, ln in check_md(pathlib.Path(p).read_text(encoding="utf-8")):
            bad += 1
            print(f"✗ {p}: «{w}» · {ln}")
    print("통과" if not bad else f"금지 어휘 {bad}건")
    sys.exit(1 if bad else 0)
