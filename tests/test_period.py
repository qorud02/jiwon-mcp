"""접수가 끝난 혜택, 대·중견기업 공고, 잘린 목록을 이용자가 알아볼 수 있는지 본다."""
import asyncio
from datetime import date
import pytest
from app import finder as F, server, sources as S
from app.rules import apply_period, check_startup, for_big_company, with_period

T = date(2026, 12, 29)
V = {"항목별": [{"요건": "연령", "결과": "충족", "근거": "x"}]}


@pytest.mark.parametrize("s,end", [
    ("2026. 3. 3. 09:00 ~ 2026. 3. 23. 18:00", date(2026, 3, 23)), ("2026.3.9.~2026.3.27.", date(2026, 3, 27)), ("2026년 상반기", date(2026, 6, 30)),
    ("2026.1.15. ~ 2026.12.15.", date(2026, 12, 15)), ("20260316~20260331", date(2026, 3, 31)),
    ("2026. 7. 2. ~ 8. 13.", date(2026, 8, 13)), ("2026. 5. 4.(월) 10:00 ~ 5. 26.(화) 18:00", date(2026, 5, 26))])
def test_reads_one_period(s, end):
    assert apply_period(s)[1] == end
    assert with_period(V, s, T)["판정"] == "미충족"


@pytest.mark.parametrize("s", ["상시신청", None, "2026. 4. 1.~ 예산 소진 시", "2025.01.23.~", "2026.1. ~ 2026.12.", "2026. 12 ~ 2027. 1",
                               "상반기 : 2026-01-02~2026-02-13 / 하반기 : 미정", "2026. 1. 2. ~ 2. 2.  미달시 추가모집",
                               "태아 기형아 검사일로부터 6개월 이내(2026. 1. 1. 이후인 건에 한하여 지원)"])
def test_does_not_guess(s):
    assert apply_period(s) is None and with_period(V, s, T) == V


def test_open_and_not_yet_open():
    assert with_period(V, "2026.01.01~2026.12.31", T)["판정"] == "충족"
    assert with_period(V, "2027.01.04~2027.01.31", T)["판정"] == "확인 필요"
    assert with_period(V, "2026.01.01~2026.12.29", T)["판정"] == "충족"


def test_big_company_notice_is_not_a_match():
    n = {"biz_pbanc_nm": "「2027년 초격차 스타트업 프로젝트」민간검증 트랙 대ㆍ중견기업 추천공고", "biz_enyy": "2년미만", "biz_trgt_age": "만 20세 이상 ~ 만 39세 이하",
         "supt_regin": "전국", "pbanc_rcpt_end_dt": "20991231"}
    assert check_startup(n, 1.5, None, 34, "부산")["판정"] == "확인 필요"
    assert check_startup({**n, "biz_pbanc_nm": "대·중견기업과 협업할 스타트업 모집"}, 1.5, None, 34, "부산")["판정"] == "충족"
    assert not for_big_company({"biz_pbanc_nm": "2026년 스타트업-중견/대기업 비즈니스 매칭 및 홍보 지원 공고", "pbanc_ctnt": "창업기업과 투자사 및 대·중견기업 간 협업 기회"})


def test_closed_benefits_go_last_in_real_data():
    r = asyncio.run(server.search_benefits(keyword="청년", region="부산광역시 남구", age=27, statuses=["구직자"], limit=20))["결과"]
    closed = [any(q["요건"] == "접수 기간" and q["결과"] == "미충족" for q in x["요건 대조"]) for x in r]
    assert not any(closed[:5])


def test_upcoming_says_when_cut(monkeypatch):
    async def ks(*a, **k): return [], "api"
    async def bz(*a, **k): return [{"pblancNm": f"공고{i}", "hashtags": "수출,부산,2026,중소기업", "reqstBeginEndDe": "20260101 ~ 20991231"} for i in range(40)]
    monkeypatch.setattr(S, "kstartup", ks); monkeypatch.setattr(S, "bizinfo", bz); monkeypatch.setattr(server, "dday", lambda e: 3)
    r = asyncio.run(server.upcoming_deadlines(days=14))
    assert r["전체"] == 40 and r["건수"] == 30 and "40건 중" in r["안내_더있음"] and "기업마당" in r["출처"] and r["결과"][0]["지역"] == "부산"
