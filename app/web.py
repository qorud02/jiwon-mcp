"""AI 앱 없이 쓰는 웹 화면(/)과 그 화면이 부르는 조회 주소(/api/benefits). 입력값은 저장하지 않는다."""
from __future__ import annotations
import calendar
import re
from datetime import date, datetime
from pathlib import Path

from .rules import KST, now_kst

PAGE = Path(__file__).with_name("page.html")
REGIONS = ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주")
# 화면의 상황 → 공공서비스 목록에서 찾을 낱말
TOPICS = {"young": "청년", "baby": "출산", "senior": "어르신", "shop": "소상공인", "medical": "의료비", "job": "취업"}
# 일부 사람만 해당하는 혜택. 맨 앞에 섞이면 대부분에게는 쓸모없는 줄이 되므로 따로 모아 보여 준다.
SPECIAL = [("군 복무·전역", r"전역|군인|장병|제대"), ("국가유공자·보훈", r"보훈|유공자"), ("북한이탈주민", r"북한이탈"),
           ("장애인", r"장애"), ("외국인·동포", r"외국인|동포|다문화"), ("폭력·학대 피해", r"폭력|학대"), ("자립준비청년", r"자립준비|보호종료"),
           ("농어업인", r"농업인|어업|어촌|영농"), ("반려동물", r"반려동물"), ("특정 질환", r"희귀질환|정신건강|암환자|아토피|응급의료비"),
           ("100세·95세", r"100세|95세"), ("직업계고·대학생", r"고교 |장학금"), ("간호사", r"간호사"), ("전세 피해", r"전세피해"),
           ("위기 임신", r"위기임신"), ("입양", r"입양"), ("지난 손실보상", r"손실보상금")]
_MONEY = re.compile(r"\d[\d,]*\s*(?:만|천|백만|억)?\s*원|\d+\s*%")
_AGE = re.compile(r"만 (\d+)~(\d+)세 대상")
_RANGE = re.compile(r"(20\d\d)\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s*[~∼～-]\s*(?:(20\d\d)\s*\.\s*)?(\d{1,2})\s*\.\s*(\d{1,2})")


def _clean(text: str | None, limit: int) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"[○◯❍◦□■▢※ㅇ▴ㆍ·•]+\s*", " ", str(text or ""))).strip(" -*")
    t = re.sub(r"^(지원대상|대상|지원내용)\s*[:：]\s*", "", t)
    if len(t) <= limit:
        return t
    cut = t[:limit]
    return cut[:cut.rfind(" ")].rstrip(" ,-(") + "…" if " " in cut[limit // 2:] else cut + "…"


def _end_day(when: str) -> date | None:
    """신청기한 글에서 끝나는 날을 읽는다. 읽을 수 없으면 None."""
    if m := re.search(r"20\d{6}\s*[~～-]\s*(20\d\d)(\d\d)(\d\d)", when):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif m := _RANGE.search(when):
        y, mo, d = int(m[4] or m[1]), int(m[5]), int(m[6])
    elif m := re.search(r"(20\d\d)\s*[.년]\s*(?:\d{1,2}\s*월\s*[~～-]\s*)?(\d{1,2})\s*월", when):
        y, mo, d = int(m[1]), int(m[2]), 0
    elif m := re.search(r"(20\d\d)\s*년?\s*상반기", when):
        y, mo, d = int(m[1]), 6, 0
    else:
        return None
    try:
        return date(y, mo, d or calendar.monthrange(y, mo)[1])
    except ValueError:
        return None


def closed(when: str | None, today: date | None = None) -> bool:
    """접수 기간이 지났으면 True. 날짜를 못 읽으면 False(끝났다고 단정하지 않는다)."""
    when = str(when or "")
    if "마감완료" in when.replace(" ", ""):
        return True
    end = _end_day(when)
    return bool(end) and end < (today or datetime.now(KST).date())


def to_card(row: dict, today: date | None = None) -> dict:
    ages = next((m for q in row.get("요건 대조", []) if q["요건"] == "연령" and (m := _AGE.search(q["근거"]))), None)
    name, who, kind = row.get("서비스명") or "", row.get("지원대상") or "", str(row.get("지원유형") or "")
    asks = [q["근거"].replace("대상: ", "") for q in row.get("요건 대조", []) if q["결과"] == "확인 필요" and q["근거"].startswith("대상")]
    what, brief = _clean(row.get("지원내용") or row.get("요약"), 130), _clean(row.get("요약"), 90)
    if not _MONEY.search(brief) and _MONEY.search(what):  # 요약에 금액이 없고 본문에 있으면 본문을 보여 준다
        brief = what
    return {"id": row.get("서비스ID"), "name": re.sub(r"^\(.+?\)\s*", "", name).strip(), "org": row.get("소관기관"),
            "cash": "현금" in kind or "이용권" in kind, "loan": "융자" in kind,
            "what": what, "sum": brief, "money": bool(_MONEY.search(brief)), "who": _clean(who, 130),
            "when": _clean(row.get("신청기한"), 60) or "공고 확인", "how": str(row.get("신청방법") or "").replace("||", ", ").replace("직접입력", "안내 확인"),
            "closed": closed(row.get("신청기한"), today), "ask": asks[:3], "url": row.get("원문"),
            "lo": int(ages[1]) if ages else None, "hi": int(ages[2]) if ages else None,
            "special": next((label for label, pat in SPECIAL if re.search(pat, name + " " + who[:60])), None)}


def cards(rows: list[dict], today: date | None = None) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        c = to_card(r, today)
        if c["id"] in seen:
            continue
        seen.add(c["id"])
        out.append(c)
    out.sort(key=lambda c: (c["closed"], c["special"] is not None, c["loan"], not c["cash"], not c["money"]))
    return out


def payload(rows: list[dict]) -> dict:
    return {"asOf": now_kst(), "items": cards(rows)}
