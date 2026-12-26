from datetime import date
from app.rules import check_benefit, check_startup, last_day, parse_day, dday, OK, NO, ASK

YOUTH = {"JA0101": "Y", "JA0102": "Y", "JA0110": "18", "JA0111": "39", "JA0201": "Y", "JA0202": "Y", "JA0203": "Y",
         "JA0204": "Y", "JA0205": "Y", "JA0314": "Y", "JA0401": "Y", "JA0402": "Y", "JA0403": "Y", "JA0404": "Y",
         "JA0410": "Y", "JA0411": "Y", "JA0412": "Y", "JA0413": "Y", "JA0414": "Y"}

def row(res, name):
    return next(r for r in res["항목별"] if r["요건"] == name)

def test_age_in_and_out():
    assert row(check_benefit(YOUTH, age=31), "연령")["결과"] == OK
    assert row(check_benefit(YOUTH, age=45), "연령")["결과"] == NO
    assert check_benefit(YOUTH, age=45)["판정"] == NO
    assert row(check_benefit(YOUTH), "연령")["결과"] == ASK

def test_person_group_needs_fisher():
    assert row(check_benefit(YOUTH, age=31), "개인 특성")["결과"] == ASK
    assert row(check_benefit(YOUTH, age=31, statuses=["어업인"]), "개인 특성")["결과"] == OK
    assert row(check_benefit(YOUTH, age=31, statuses=["대학생"]), "개인 특성")["결과"] == NO
    assert check_benefit(YOUTH, age=31, statuses=["어업인"])["판정"] == OK

def test_gender_and_income():
    c = {"JA0102": "Y", "JA0201": "Y", "JA0202": "Y"}
    assert row(check_benefit(c, gender="남"), "성별")["결과"] == NO
    assert row(check_benefit(c, gender="여성"), "성별")["결과"] == OK
    assert row(check_benefit(c, income_band=1), "소득")["결과"] == OK
    assert row(check_benefit(c, income_band=4), "소득")["결과"] == NO
    assert row(check_benefit(c), "소득")["결과"] == ASK

def test_no_missing_info_becomes_pass():
    res = check_benefit({"JA0110": "19", "JA0111": "34", "JA0326": "Y"})
    assert res["판정"] == ASK and res["미충족"] == 0

def test_dates():
    assert parse_day("20261231") == date(2026, 12, 31)
    assert last_day("20261201 ~ 20261231") == date(2026, 12, 31)
    assert last_day("예산 소진시까지") is None
    assert dday(date(2026, 12, 31), date(2026, 12, 18)) == 13

def test_startup():
    n = {"biz_enyy": "예비창업자,1년미만,2년미만,3년미만", "biz_trgt_age": "만 20세 이상 ~ 만 39세 이하",
         "supt_regin": "부산", "pbanc_rcpt_end_dt": "20991231"}
    assert check_startup(n, business_years=1.3, founder_age=31, region="부산광역시")["판정"] == OK
    assert row(check_startup(n, business_years=4, founder_age=31, region="부산"), "업력")["결과"] == NO
    assert row(check_startup(n, is_pre_founder=True), "업력")["결과"] == OK
    assert row(check_startup(n, business_years=1, founder_age=45), "대표자 연령")["결과"] == NO
    assert row(check_startup(n, business_years=1, region="서울"), "지역")["결과"] == NO
    assert check_startup(n)["판정"] == ASK
    assert row(check_startup({**n, "pbanc_rcpt_end_dt": "20200101"}), "접수 기간")["결과"] == NO

ALL = {"JA0101": "Y", "JA0102": "Y", "JA0110": 0, "JA0111": 120, "JA0201": "Y", "JA0202": "Y", "JA0203": "Y", "JA0204": "Y",
       "JA0205": "Y", "JA0322": "Y", "JA0410": "Y"}

def test_blank_is_not_unrestricted():
    # 2026-12-26: '여성 창업 지원'(기업 대상, 개인 항목 빈칸)에 남성을 넣어도 '충족'이 나오던 오류
    c = {"JA2101": "Y", "JA2201": "Y", "JA2299": "Y"}
    res = check_benefit(c, age=40, gender="남", statuses=["영업중"], text="여성 창업 지원 ○ 여성(예비)창업자")
    assert res["판정"] == ASK and res["확인필요"] == 7
    assert check_benefit(c)["판정"] == ASK
    assert check_benefit({"JA1101": "Y", "JA1102": "Y"}, age=40, gender="남", statuses=["영업중"])["판정"] == ASK

def test_unrestricted_stays_ok():
    assert check_benefit(ALL, age=40, gender="남")["판정"] == OK
    assert check_benefit(ALL, age=40, text="○ 전 국민")["판정"] == OK

def test_text_hint_lowers_unrestricted():
    res = check_benefit(ALL, age=40, gender="남", text="○ 만 39세 이하 장애인 예비창업자")
    assert res["판정"] == ASK
    for name in ("연령", "개인 특성", "사업 단계"):
        assert row(res, name)["결과"] == ASK
    assert row(res, "성별")["결과"] == "제한 없음"

def test_text_hint_never_overrides_mismatch():
    assert check_benefit(YOUTH, age=45, text="청년")["판정"] == NO

def test_startup_blank_region_and_age():
    n = {"biz_enyy": "3년미만", "pbanc_rcpt_end_dt": "20991231"}
    res = check_startup(n, business_years=1, founder_age=31, region="부산")
    assert row(res, "지역")["결과"] == ASK and row(res, "대표자 연령")["결과"] == ASK and res["판정"] == ASK

def test_requirements_only_in_text():
    res = check_benefit(ALL, age=40, text="춘천시에 주민등록을 둔 시민")
    assert res["판정"] == ASK and row(res, "거주지")["결과"] == ASK
    res = check_benefit({**ALL, "JA1101": "Y", "JA1102": "Y"}, statuses=["영업중"], text="창업 7년 이하의 (예비)창업자")
    assert res["판정"] == ASK and row(res, "그 밖의 요건")["결과"] == ASK

def test_age_range_in_text_conflicts():
    c = {**ALL, "JA0110": 19, "JA0111": 64}
    assert row(check_benefit(c, age=40, text="19～34세 청년"), "연령")["결과"] == ASK
    assert row(check_benefit(c, age=30, text="19～34세 청년"), "연령")["결과"] == OK
    assert row(check_benefit(c, age=40, text="만 18세 이상 ~ 49세 이하"), "연령")["결과"] == OK

def test_special_target_needs_check():
    assert check_benefit(ALL, age=24, gender="남", text="○ 전역예정장병")["판정"] == ASK
    assert check_benefit(ALL, age=24, gender="남", text="검사를 원하는 사람은 누구나 가능")["판정"] == OK
