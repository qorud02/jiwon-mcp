"""일상 말 검색 시험. 검색어는 밖으로 나가지 않는다."""
import pathlib
from app import finder as F


def names(q, region=None, n=5):
    d = {r[0]: r[1] for r in F._rows()}
    return [d[i] for i in F.benefit_ids(q, region)[:n]]


def test_everyday_words():
    assert any("출산" in x or "출생" in x for x in names("애기 낳으면 주는 돈"))
    assert any("통신" in x for x in names("핸드폰 요금"))
    assert any("한부모" in x for x in names("싱글맘"))
    assert any("전기요금" in x for x in names("전기세 할인"))


def test_region_only_national_or_same_sido():
    d = {r[0]: r for r in F._rows()}
    ids = F.benefit_ids("월세", "부산광역시 남구")
    assert ids and all(d[i][5] or "부산" in d[i][6] for i in ids)
    assert F.sido("충청북도 청주시") == "충북"


def test_empty_and_no_network():
    assert F.benefit_ids("") == [] and F.benefit_ids("!!!") == []
    src = pathlib.Path(F.__file__).read_text(encoding="utf-8")
    assert "httpx" not in src and "http" not in src.replace("https", "http").split("DATA")[1]


def test_other_districts_are_left_out():
    d = {r[0]: r for r in F._rows()}
    orgs = [d[i][4] for i in F.benefit_ids("출산", "부산광역시 남구")]
    assert orgs and not any("해운대구" in o or "사하구" in o for o in orgs)
    assert any("해운대구" in d[i][4] for i in F.benefit_ids("출산", "부산"))


def test_senior_has_no_father_leave():
    assert not any("육아휴직" in x for x in names("어르신", "부산", 20))