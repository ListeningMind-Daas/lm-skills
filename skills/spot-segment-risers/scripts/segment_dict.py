#!/usr/bin/env python3
"""세그먼트 사전(themes.json) → 검색어마다 품목 · 세그먼트 후보 (이 스킬 고유). SKILL.md STEP 3 · 4 · 6.

분석 계층 규칙(품목 → 세그먼트 → 토픽)에서 이 스킬의 주인공은 품목 아래의 **세그먼트 후보**다. 세그먼트 후보는
품목에 붙는 한정어(톤업 · 무기자차 · 선스틱 · 수부지 …)로 나뉜 묶음이고, 사람이 정한 사전으로 묶는다. 브랜드 · 제품명만 붙은
검색어와 품목 이름 자체는 세그먼트 후보가 아니라 «분류 밖» 묶음이다(합계에는 들고 한 장의 주어는 되지 않는다).

사전 모양 — references/segment-dictionary.md (themes-schema.md 의 themes.json 에 이 스킬이 키를 더한다):

  {
    "rules": {"변형치환": {"썬": "선"}},
    "items": [{"name": "선크림", "pattern": "선크림|선스틱|선쿠션"}, {"name": "쿠션", "pattern": "쿠션"}],   # 품목 (없으면 품목 하나)
    "themes": [
      {"name": "톤업", "pattern": "톤업"},
      {"name": "제형", "pattern": "선스틱|스틱|선쿠션", "items": ["선크림"]},   # 이 품목에만 적용
      {"name": "구매처", "pattern": "다이소|올리브영", "not_segment": true}        # 묶지만 세그먼트 후보가 아니다
    ],
    "brands": ["조선미녀", "헤라"],
    "no_match": {"with_brand": "브랜드·제품명", "without_brand": "일반어"}
  }

규칙(결정적 · [가정]): 검색어는 canonical(NFKC · 소문자 · 사전 변형치환 + --rules · 공백 제거)로 바꾸고, 패턴은 공백만 지워 대소문자 무시로 맞춘다(패턴은 canonical 모양으로 쓴다).
  품목 = items 배열에서 처음 걸린 품목(하나도 안 걸리면 «품목 미상» · items 가 없으면 모두 한 품목).
  세그먼트 후보 = 그 품목에 적용되는 themes 중 처음 걸린 테마. 걸린 테마 전부는 facets 에 남는다.
  하나도 안 걸리면 브랜드가 있으면 no_match.with_brand, 없으면 no_match.without_brand — 둘 다 «분류 밖».
"""
import json, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from series_dedup import canon  # noqa: E402

KIND_SEG, KIND_OUT = "세그먼트 후보", "분류 밖"
ITEM_UNKNOWN = "품목 미상"
DEFAULT_NO_MATCH = {"with_brand": "브랜드·제품명", "without_brand": "일반어"}


def load_themes(path, single_item=""):
    """themes.json 을 읽어 정규식을 컴파일한다. 사전이 없으면 멈춘다 — 낱말 규칙으로 대신 묶지 않는다."""
    p = pathlib.Path(path) if path else None
    if not p or not p.is_file():
        sys.exit("세그먼트 사전(--themes themes.json)이 필요하다 — 품목 아래 한정어(세그먼트 후보)를 사람이 정한다. "
                 "견본 assets/themes.json · 형식 references/segment-dictionary.md")
    o = json.loads(p.read_text(encoding="utf-8"))
    rules = (o.get("rules") or {}).get("변형치환") or {}
    # 패턴은 canonical 모양(공백 없음 · 표기 맞춤 뒤)으로 쓴다. 패턴의 공백만 지우고 대소문자는 무시한다 — 정규식 자체를 소문자로 바꾸지 않는다(\D · \S 보존).
    comp = lambda s: re.compile(re.sub(r"\s+", "", s), re.I) if s else None
    items = [{"name": it["name"], "re": comp(it["pattern"])} for it in o.get("items") or [] if it.get("name") and it.get("pattern")]
    themes = []
    for th in o.get("themes") or []:
        if not th.get("name") or not th.get("pattern"):
            continue
        themes.append({"name": th["name"], "re": comp(th["pattern"]), "items": set(th.get("items") or []),
                       "kind": KIND_OUT if th.get("not_segment") else KIND_SEG})
    brands = [canon(b, rules) for b in o.get("brands") or [] if b]
    nm = dict(DEFAULT_NO_MATCH, **{k: v for k, v in (o.get("no_match") or {}).items() if not k.startswith("_")})
    n_seg = len({t["name"] for t in themes if t["kind"] == KIND_SEG})
    return {"path": str(p), "rules": rules, "items": items, "themes": themes, "brands": brands, "no_match": nm,
            "single_item": single_item or "품목", "n_segments": n_seg,
            "item_names": [i["name"] for i in items] or [single_item or "품목"]}


def classify(kw, T, rules=None):
    """검색어 → {item, group, kind, facets, brand}. 같은 사전 · 같은 검색어면 언제나 같은 답(결정적).
    표기 맞춤은 사전의 rules.변형치환에 --rules 를 더한 것(같은 쌍은 --rules 가 이긴다) — 사전 쪽 규칙이 빠지지 않게."""
    c = canon(kw, {**T["rules"], **(rules or {})})
    if T["items"]:
        item = next((i["name"] for i in T["items"] if i["re"].search(c)), ITEM_UNKNOWN)
    else:
        item = T["single_item"]
    hits = [t for t in T["themes"] if (not t["items"] or item in t["items"]) and t["re"].search(c)]
    brand = next((b for b in T["brands"] if b and b in c), "")
    if hits:
        group, kind = hits[0]["name"], hits[0]["kind"]
    else:
        group, kind = (T["no_match"]["with_brand"] if brand else T["no_match"]["without_brand"]), KIND_OUT
    if item == ITEM_UNKNOWN:
        kind = KIND_OUT
    return {"item": item, "group": group, "kind": kind, "facets": " · ".join(dict.fromkeys(t["name"] for t in hits)), "brand": brand}
