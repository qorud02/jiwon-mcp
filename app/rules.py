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
BLANK = "공개 데이터의 조건 항목이 비어 있음. 지원대상 원문 확인 필요"
# 조건 항목은 '제한 없음'인데 지원대상 원문에 제한이 적힌 경우를 잡는 낱말. 잡히면 '충족'으로 두지 않고 '확인 필요'로 낮춘다.
HINTS = {"연령": r"\d{1,3}\s*세|청년|청소년|아동|어린이|영유아|노인|어르신|중장년|고령", "성별": r"여성|남성|임산부|임신|산모",
         "소득": r"중위소득|저소득|수급|차상위|소득", "개인 특성": r"장애|학생|농업|어업|축산|임업|유공자|보훈|환자|구직|실업|근로자|재직",
         "가구 특성": r"다문화|한부모|조손|북한이탈|다자녀|1인\s*가구|무주택|전입",
         "사업 단계": r"창업|소상공인|자영업|사업자|업력|폐업|기업", "업종": r"업종|제조업|음식점|외식업"}
# 데이터에 칸이 없어 대조할 수 없는 요건. 원문에 보이면 '확인 필요' 줄을 더한다.
EXTRA = {"거주지": r"거주|주민등록|주소|[시군구도]민|주민", "그 밖의 요건": r"\d+\s*년|이내|이상|이하|미만|초과|가입|보유|종사|회원|경력|선수|매출|피해|소유|요건|선정|추천"}
ANYONE = re.compile(r"누구나|전\s*국민|모든\s*(?:국민|사람|분)|일반인|원하는\s*(?:국민|사람)|희망하는\s*(?:국민|사람)")
AGE_RANGE = re.compile(r"(\d{1,3})\s*세?\s*(?:이상)?\s*[~～∼\-–]\s*(?:만\s*)?(\d{1,3})\s*세")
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
                  income_band: int | None = None, statuses: list[str] | None = None, text: str = "") -> dict:
    """공공서비스 지원조건 한 건을 이용자 조건과 항목별로 대조한다.

    원본 데이터는 제한이 없으면 해당 코드를 모두 Y로 채우고, 기업·단체 대상 혜택처럼 조사하지 않은 항목은 비워 둔다.
    그래서 빈칸은 '제한 없음'이 아니라 '확인 필요'다. text에는 지원대상·선정기준 원문을 넣는다."""
    statuses = [s.strip() for s in (statuses or []) if s and s.strip()]
    rows = []
    lo, hi = _num(c.get("JA0110")), _num(c.get("JA0111"))
    if lo in (0, None) and hi in (0, None):
        rows.append(("연령", ASK, BLANK))
    elif lo in (0, None) and hi >= 100:
        rows.append(("연령", FREE, "연령 제한 없음"))
    elif age is None:
        rows.append(("연령", ASK, f"만 {lo or 0}~{hi or '제한없음'}세 대상. 나이를 알려 주세요"))
    else:
        ok = (lo or 0) <= age <= (hi if hi else 200)
        rows.append(("연령", OK if ok else NO, f"만 {lo or 0}~{hi or '제한없음'}세 대상, 입력 만 {age}세"))
    m, f = _y(c, "JA0101"), _y(c, "JA0102")
    if not m and not f:
        rows.append(("성별", ASK, BLANK))
    elif m and f:
        rows.append(("성별", FREE, "성별 제한 없음"))
    elif not gender:
        rows.append(("성별", ASK, f"{'남성' if m else '여성'} 대상"))
    else:
        g = "남" if gender.strip()[:1] in ("남", "M", "m") else "여"
        rows.append(("성별", OK if (g == "남") == m else NO, f"{'남성' if m else '여성'} 대상, 입력 {g}성"))
    inc = [k for k in INCOME if _y(c, k)]
    if not inc:
        rows.append(("소득", ASK, BLANK))
    elif len(inc) == len(INCOME):
        rows.append(("소득", FREE, "소득 구간 제한 없음"))
    elif income_band is None:
        rows.append(("소득", ASK, "대상 구간: " + ", ".join(INCOME[k] for k in inc)))
    else:
        key = list(INCOME)[max(1, min(5, income_band)) - 1]
        rows.append(("소득", OK if key in inc else NO, f"대상 구간: {', '.join(INCOME[k] for k in inc)} / 입력: {INCOME[key]}"))
    # 개인 조건이 채워진 혜택은 사업 조건이 비어 있는 것이 정상(개인 대상). 둘 다 비면 기업·단체 대상이라 원문 확인이 필요하다.
    personal = m or f or bool(inc) or _y(c, "JA0322") or _y(c, "JA0410") or any(_y(c, k) for k in (*PERSON, *HOUSE))
    for title, table, none_key in GROUPS:
        need = [table[k] for k in table if _y(c, k)]
        if not need and not (none_key and _y(c, none_key)) and (none_key or not personal):
            rows.append((title, ASK, BLANK))
            continue
        if not need or len(need) == len(table) or (none_key and _y(c, none_key)):
            rows.append((title, FREE, "해당 특성 제한 없음"))
            continue
        mine = [s for s in statuses if any(_match(lbl, [s]) for lbl in table.values())]
        if not mine:
            rows.append((title, ASK, "대상: " + ", ".join(need)))
        else:
            hit = [lbl for lbl in need if _match(lbl, mine)]
            rows.append((title, OK if hit else NO, f"대상: {', '.join(need)} / 입력: {', '.join(mine)}"))
    for i, (title, result, _) in enumerate(rows):
        found = re.search(HINTS[title], text or "") if result == FREE else None
        if found:
            rows[i] = (title, ASK, f"지원대상 원문에 '{found.group(0).strip()}' 표기가 있어 원문 확인 필요")
    spans = [(int(a), int(b)) for a, b in AGE_RANGE.findall(text or "")]
    if rows[0][1] == OK and spans and not any(a <= age <= b for a, b in spans):
        rows[0] = ("연령", ASK, f"지원대상 원문의 연령({spans[0][0]}~{spans[0][1]}세)이 조건 항목과 달라 원문 확인 필요")
    for title, pattern in EXTRA.items():
        found = re.search(pattern, text or "")
        if found:
            rows.append((title, ASK, f"지원대상 원문에 '{found.group(0).strip()}' 표기가 있음. 대조할 수 없는 요건이라 원문 확인 필요"))
    # 나이·성별·소득 말고 실제로 대조한 특성이 없고 원문이 '누구나'도 아니면, 원문의 대상(예: 전역예정장병)을 확인해야 한다.
    matched = any(r[1] == OK for r in rows[3:])
    if text and all(r[1] in (OK, FREE) for r in rows) and not matched and not ANYONE.search(text):
        rows.append(("그 밖의 요건", ASK, "지원대상 원문에 적힌 대상에 해당하는지 확인 필요"))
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


_D = r"(20\d{2})\s*[-./]?\s*(\d{1,2})\s*[-./]?\s*(\d{1,2})\s*\.?"
_T = r"\s*(?:\([월화수목금토일]\))?\s*(?:\d{1,2}:\d{2})?\s*"
_PERIOD = re.compile("^" + _D + _T + r"[~∼～–-]\s*(?:(20\d{2})\s*[-./]?\s*)?(\d{1,2})\s*[-./]?\s*(\d{1,2})\s*\.?" + _T + r"(?:까지)?$")


def apply_period(s) -> tuple[date, date] | None:
    """혜택 신청기한이 '시작일 ~ 마감일' 한 구간일 때만 날짜로 읽는다. 차수·예산 소진·상시처럼 다른 말이 섞이면 단정하지 않는다."""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if h := re.fullmatch(r"(20\d{2})년?\s*(상|하)반기", s):
        y = int(h[1])
        return (date(y, 1, 1), date(y, 6, 30)) if h[2] == "상" else (date(y, 7, 1), date(y, 12, 31))
    m = _PERIOD.match(s)
    if not m:
        return None
    y1, m1, d1, y2, m2, d2 = m.groups()
    try:
        a, b = date(int(y1), int(m1), int(d1)), date(int(y2 or y1), int(m2), int(d2))
    except ValueError:
        return None
    return (a, b) if a <= b else None


def with_period(v: dict, text, today: date | None = None) -> dict:
    """요건 대조 결과에 접수 기간 줄을 더한다. 끝난 접수는 미충족, 아직 열리지 않은 접수는 확인 필요로 둔다."""
    p = apply_period(text)
    if not p:
        return v
    t = today or datetime.now(KST).date()
    if t > p[1]:
        row = ("접수 기간", NO, f"접수가 {p[1].isoformat()}에 끝남. 다음 모집은 소관기관에 확인")
    elif t < p[0]:
        row = ("접수 기간", ASK, f"아직 접수 전. {p[0].isoformat()}부터 {p[1].isoformat()}까지")
    else:
        row = ("접수 기간", OK, f"접수 중. 마감 {p[1].isoformat()} (D-{(p[1] - t).days})")
    return {**v, **summarize([(r["요건"], r["결과"], r["근거"]) for r in v["항목별"]] + [row])}


_BIG = re.compile(r"대.?중견기업[^.\n]{0,12}(추천|관심과 참여|참여 바랍니다)")


def for_big_company(n: dict) -> bool:
    """신청하는 쪽이 대·중견기업인 공고(협업 상대로만 나오는 공고는 빼고)."""
    return bool(_BIG.search(f"{n.get('biz_pbanc_nm') or ''}\n{n.get('pbanc_ctnt') or ''}"))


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
        rows.append(("대표자 연령", ASK, "공고에 연령 조건 표기가 없어 원문 확인 필요"))
    elif founder_age is None:
        rows.append(("대표자 연령", ASK, f"대상: {ag}"))
    else:
        a = re.sub(r"\s", "", ag)
        ok = (founder_age < 20 and "20세미만" in a) or (20 <= founder_age <= 39 and "39세이하" in a) or (founder_age >= 40 and "40세이상" in a)
        rows.append(("대표자 연령", OK if ok else NO, f"대상: {ag} / 입력: 만 {founder_age}세"))
    rg = str(n.get("supt_regin") or "")
    if not rg.strip():
        rows.append(("지역", ASK, "공고에 지역 조건 표기가 없어 원문 확인 필요"))
    elif "전국" in rg:
        rows.append(("지역", FREE, "전국 대상"))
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
    if for_big_company(n):
        rows.append(("신청 주체", ASK, "대·중견기업이 신청하는 공고로 보임. 원문 확인 필요"))
    return summarize(rows)
