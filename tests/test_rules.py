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
