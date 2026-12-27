import json
from datetime import date
from pathlib import Path
import pytest
from starlette.testclient import TestClient
from app import server, web

SERVER_JSON = Path(__file__).resolve().parents[1] / "server.json"
DAY = date(2026, 12, 26)
ROW = {"서비스ID": "1", "서비스명": "(마포구)청년 면접정장 대여사업", "소관기관": "서울특별시 마포구", "지원유형": "현금", "요약": "면접정장 무상 대여",
       "지원대상": "○ 지원대상 : 마포구 구직청년", "지원내용": "면접정장 무상 대여(2박3일)", "신청기한": "상시신청", "신청방법": "기타 온라인신청||직접입력", "원문": "https://www.gov.kr/x",
       "요건 대조": [{"요건": "연령", "결과": "확인 필요", "근거": "만 18~39세 대상. 나이를 알려 주세요"}, {"요건": "개인 특성", "결과": "확인 필요", "근거": "대상: 구직자/실업자"}]}


@pytest.mark.parametrize("when,expected", [
    ("20260201~20261215", True), ("2026.01.01~2026.12.31", False), ("2026. 3. 18. ~ 4. 30.", True), ("2026. 2월 ~ 3월 (공고문 참고)", True),
    ("2026년 상반기", True), ("상시신청", False), ("별도 안내", False), (None, False), ("※ 26년 선착순 마감완료", True), ("2022.10.04~2026.12.31", False)])
def test_closed(when, expected):
    assert web.closed(when, DAY) is expected


def test_card_reads_age_and_cleans_text():
    c = web.to_card(ROW, DAY)
    assert (c["name"], c["lo"], c["hi"], c["who"], c["how"], c["ask"]) == ("청년 면접정장 대여사업", 18, 39, "마포구 구직청년", "기타 온라인신청, 안내 확인", ["구직자/실업자"])


def test_order_puts_open_cash_first_and_special_last():
    rows = [{**ROW, "서비스ID": "a", "신청기한": "20260201~20261215"}, {**ROW, "서비스ID": "b", "서비스명": "전역예정군인 재취업 지원"},
            {**ROW, "서비스ID": "c", "지원유형": "기타(교육)"}, {**ROW, "서비스ID": "d"}, {**ROW, "서비스ID": "d"}]
    assert [c["id"] for c in web.cards(rows, DAY)] == ["d", "c", "b", "a"]


def test_routes(monkeypatch):
    async def fake(keyword=None, region=None, limit=8):
        assert (keyword, region) == ("청년", "부산")
        return {"결과": [ROW]}
    monkeypatch.setattr(server, "search_benefits", fake)
    client = TestClient(server.mcp.streamable_http_app())
    assert "지원금" in client.get("/").text
    assert client.post("/api/benefits", json={"region": "부산", "topic": "young"}).json()["items"][0]["name"] == "청년 면접정장 대여사업"
    assert client.post("/api/benefits", json={"region": "달나라", "topic": "young"}).status_code == 400
    assert client.post("/api/benefits", content=b"x").status_code == 400

    async def down(**_):
        raise RuntimeError
    monkeypatch.setattr(server, "search_benefits", down)
    assert client.post("/api/benefits", json={"region": "부산", "topic": "young"}).status_code == 503


def test_glama_claim_is_public_json():
    r = TestClient(server.app).get("/mcp/.well-known/glama.json", follow_redirects=False)
    assert r.status_code == 200 and r.json() == server.GLAMA_CLAIM


def test_server_card_matches_the_running_server():
    client = TestClient(server.app)
    r = client.get("/mcp/server-card", headers={"accept": "application/mcp-server-card+json"})
    card = r.json()
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/mcp-server-card+json")
    assert r.headers["access-control-allow-origin"] == "*"
    assert card["version"] == server.mcp._mcp_server.version == json.loads(SERVER_JSON.read_text(encoding="utf-8"))["version"]
    assert len(card["description"]) <= 100
    assert client.get("/mcp/server-card", headers={"if-none-match": r.headers["etag"]}).status_code == 304


def test_only_the_company_site_may_call_from_a_browser(monkeypatch):
    async def fake(**_):
        return {"결과": [ROW]}
    monkeypatch.setattr(server, "search_benefits", fake)
    client = TestClient(server.app)
    body = {"region": "부산", "topic": "young"}
    ok = client.post("/api/benefits", json=body, headers={"origin": "https://unicupcompany.com"})
    assert ok.headers["access-control-allow-origin"] == "https://unicupcompany.com"
    assert "access-control-allow-origin" not in client.post("/api/benefits", json=body, headers={"origin": "https://evil.example"}).headers
    assert client.options("/api/benefits", headers={"origin": "https://unicupcompany.com"}).status_code == 204


def test_ai_catalog_lists_the_running_server():
    client = TestClient(server.app)
    r = client.get("/.well-known/ai-catalog.json")
    entry = r.json()["entries"][0]
    assert r.headers["content-type"].startswith("application/ai-catalog+json")
    assert client.get("/.well-known/ard.json").json() == r.json()
    assert entry["version"] == server.__version__
    assert sorted(entry["capabilities"]) == sorted(server.mcp._tool_manager._tools)
