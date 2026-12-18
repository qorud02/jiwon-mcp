"""자격 요건 대조 규칙. 네트워크 없이 동작하며 단위 시험 대상이다."""
from __future__ import annotations
import re
from datetime import date, datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))
OK, NO, ASK, FREE = "충족", "미충족", "확인 필요", "제한 없음"
NOTICE = "자격을 확정하는 판정이 아닙니다. 최종 자격과 금액은 소관기관 공고와 담당자 확인이 기준입니다."

# 행정안전부 공공서비스(혜택) 지원조건 코드
PERSON = {"JA0301": "예비부부/난임", "JA0302": "임산부", "JA0303": "출산/입양", "JA0313": "농업인",
          "JA0314": "어업인", "JA0315": "축산업인", "JA0316": "임업인", "JA0317": "초등학생",
          "JA0318": "중학생", "JA0319": "고등학생", "JA0320": "대학생/대학원생", "JA0326": "근로자/직장인",
          "JA0327": "구직자/실업자", "JA0328": "장애인", "JA0329": "국가보훈대상자", "JA0330": "질병/질환자"}
HOUSE = {"JA0401": "다문화가족", "JA0402": "북한이탈주민", "JA0403": "한부모가정/조손가정", "JA0404": "1인가구",
         "JA0411": "다자녀가구", "JA0412": "무주택세대", "JA0413": "신규전입", "JA0414": "확대가족"}
BIZ_STAGE = {"JA1101": "예비창업자", "JA1102": "영업중", "JA1103": "생계곤란/폐업예정자"}
BIZ_TYPE = {"JA1201": "음식업", "JA1202": "제조업", "JA1299": "기타업종"}
INCOME = {"JA0201": "중위소득 50% 이하", "JA0202": "51~75%", "JA0203": "76~100%", "JA0204": "101~200%", "JA0205": "200% 초과"}
GROUPS = [("개인 특성", PERSON, "JA0322"), ("가구 특성", HOUSE, "JA0410"), ("사업 단계", BIZ_STAGE, None), ("업종", BIZ_TYPE, None)]


def now_kst() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")


def _y(c: dict, k: str) -> bool:
    return str(c.get(k) or "").strip().upper() == "Y"


def _num(v) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _match(label: str, statuses: list[str]) -> bool:
    parts = [p for p in re.split(r"[/\s]", label) if p]
    return any(s and (s in label or any(p in s or s in p for p in parts)) for s in statuses)


def check_benefit(c: dict, age: int | None = None, gender: str | None = None,
                  income_band: int | None = None, statuses: list[str] | None = None) -> dict:
    """공공서비스 지원조건 한 건을 이용자 조건과 항목별로 대조한다."""
    statuses = [s.strip() for s in (statuses or []) if s and s.strip()]
    rows = []
    lo, hi = _num(c.get("JA0110")), _num(c.get("JA0111"))
    if lo is None and hi is None or (lo in (0, None) and hi in (0, None, 999)):
        rows.append(("연령", FREE, "연령 제한 표기 없음"))
    elif age is None:
        rows.append(("연령", ASK, f"만 {lo or 0}~{hi or '제한없음'}세 대상. 나이를 알려 주세요"))
    else:
        ok = (lo or 0) <= age <= (hi if hi else 200)
        rows.append(("연령", OK if ok else NO, f"만 {lo or 0}~{hi or '제한없음'}세 대상, 입력 만 {age}세"))
    m, f = _y(c, "JA0101"), _y(c, "JA0102")
    if m == f:
        rows.append(("성별", FREE, "성별 제한 없음"))
    elif not gender:
        rows.append(("성별", ASK, f"{'남성' if m else '여성'} 대상"))
    else:
        g = "남" if gender.strip()[:1] in ("남", "M", "m") else "여"
        rows.append(("성별", OK if (g == "남") == m else NO, f"{'남성' if m else '여성'} 대상, 입력 {g}성"))
    inc = [k for k in INCOME if _y(c, k)]
    if len(inc) in (0, len(INCOME)):
        rows.append(("소득", FREE, "소득 구간 제한 표기 없음"))
    elif income_band is None:
        rows.append(("소득", ASK, "대상 구간: " + ", ".join(INCOME[k] for k in inc)))
    else:
        key = list(INCOME)[max(1, min(5, income_band)) - 1]
        rows.append(("소득", OK if key in inc else NO, f"대상 구간: {', '.join(INCOME[k] for k in inc)} / 입력: {INCOME[key]}"))
    for title, table, none_key in GROUPS:
        need = [table[k] for k in table if _y(c, k)]
        if not need or len(need) == len(table) or (none_key and _y(c, none_key)):
            rows.append((title, FREE, "해당 특성 제한 없음"))
            continue
        mine = [s for s in statuses if any(_match(lbl, [s]) for lbl in table.values())]
        if not mine:
            rows.append((title, ASK, "대상: " + ", ".join(need)))
        else:
            hit = [lbl for lbl in need if _match(lbl, mine)]
            rows.append((title, OK if hit else NO, f"대상: {', '.join(need)} / 입력: {', '.join(mine)}"))
    return summarize(rows)


def summarize(rows: list[tuple[str, str, str]]) -> dict:
    v = [r[1] for r in rows]
    verdict = NO if NO in v else (ASK if ASK in v else OK)
    return {"판정": verdict, "충족": v.count(OK), "미충족": v.count(NO), "확인필요": v.count(ASK),
            "항목별": [{"요건": a, "결과": b, "근거": c} for a, b, c in rows], "안내": NOTICE}


def parse_day(s) -> date | None:
    m = re.search(r"(20\d{2})[-./]?\s*(\d{1,2})[-./]?\s*(\d{1,2})", str(s or ""))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def last_day(s) -> date | None:
    """'20261201 ~ 20261231' 같은 기간 문자열에서 마감일을 뽑는다."""
    found = re.findall(r"20\d{2}[-./]?\s*\d{1,2}[-./]?\s*\d{1,2}", str(s or ""))
    return parse_day(found[-1]) if found else None


def dday(end: date | None, today: date | None = None) -> int | None:
    return None if end is None else (end - (today or datetime.now(KST).date())).days


_YEARS = [("1년미만", 1), ("2년미만", 2), ("3년미만", 3), ("5년미만", 5), ("7년미만", 7), ("10년미만", 10)]


def check_startup(n: dict, business_years: float | None = None, is_pre_founder: bool | None = None,
                  founder_age: int | None = None, region: str | None = None) -> dict:
    """K-Startup 공고 한 건을 창업기업 조건과 항목별로 대조한다."""
    rows = []
    en = re.sub(r"\s", "", str(n.get("biz_enyy") or ""))
    if not en:
        rows.append(("업력", ASK, "공고에 업력 조건 표기가 없어 원문 확인 필요"))
    elif is_pre_founder:
        rows.append(("업력", OK if "예비창업자" in en else NO, f"대상: {en} / 입력: 예비창업자"))
    elif business_years is None:
        rows.append(("업력", ASK, f"대상: {en}. 업력을 알려 주세요"))
    else:
        ok = any(t in en and business_years < y for t, y in _YEARS)
        rows.append(("업력", OK if ok else NO, f"대상: {en} / 입력: {business_years:g}년"))
    ag = str(n.get("biz_trgt_age") or "")
    if not ag.strip():
        rows.append(("대표자 연령", FREE, "연령 조건 표기 없음"))
    elif founder_age is None:
        rows.append(("대표자 연령", ASK, f"대상: {ag}"))
    else:
        a = re.sub(r"\s", "", ag)
        ok = (founder_age < 20 and "20세미만" in a) or (20 <= founder_age <= 39 and "39세이하" in a) or (founder_age >= 40 and "40세이상" in a)
        rows.append(("대표자 연령", OK if ok else NO, f"대상: {ag} / 입력: 만 {founder_age}세"))
    rg = str(n.get("supt_regin") or "")
    if not rg.strip() or "전국" in rg:
        rows.append(("지역", FREE, "전국 대상" if rg else "지역 조건 표기 없음"))
    elif not region:
        rows.append(("지역", ASK, f"대상 지역: {rg}"))
    else:
        r2 = region.strip()[:2]
        rows.append(("지역", OK if r2 in rg else NO, f"대상 지역: {rg} / 입력: {region}"))
    end = parse_day(n.get("pbanc_rcpt_end_dt"))
    d = dday(end)
    if d is None:
        rows.append(("접수 기간", ASK, "마감일 표기 없음. 원문 확인 필요"))
    else:
        rows.append(("접수 기간", OK if d >= 0 else NO, f"마감 {end.isoformat()} (D{'-' if d >= 0 else '+'}{abs(d)})"))
    return summarize(rows)
