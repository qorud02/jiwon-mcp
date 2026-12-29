"""A2A 창구 시험. 실제 혜택 자료로 답하는지, 규격대로 답하는지 본다. 밖으로 나가는 호출은 없다."""
import asyncio
from datetime import datetime
from starlette.applications import Starlette
from starlette.testclient import TestClient
from app import agent as A

H = {"A2A-Version": "1.0"}


def ask(client, text, **part):
    body = {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": {"messageId": "m", "role": "ROLE_USER", "parts": [part or {"text": text}]}}}
    return client.post("/a2a", json=body, headers=H).json()


def client(benefits=None):
    from app import server as S

    async def none(**k):
        raise RuntimeError("비밀 주소 http://inside")
    return TestClient(Starlette(routes=A.routes("9.9.9", benefits or S.search_benefits, none, none)))


def test_reads_only_what_is_written():
    q = A.read("부산 남구에 사는 31살인데 월세 지원 받을 수 있어?")
    assert (q["region"], q["age"], q["keyword"]) == ("부산 남구", 31, "월세 지원")
    q = A.read("월세 지원")
    assert q["region"] is None and q["age"] is None
    q = A.read("Startup grants for a 2-year-old company in Seoul")
    assert q["kind"] == "startup" and q["business_years"] == 2 and q["age"] is None and q["region"] == "서울"
    assert A.read("이번 달 마감 공고", datetime(2026, 12, 10))["days"] == 21


def test_answers_with_real_rows():
    r = ask(client(), "부산 남구에 사는 31살인데 월세 지원 받을 수 있어?")["result"]["message"]
    text, data = r["parts"][0]["text"], r["parts"][1]["data"]
    assert r["role"] == "ROLE_AGENT" and "월세" in text and "출처" in text and 1 <= len(data["결과"]) <= 5
    assert all(x["원문"].startswith("http") for x in data["결과"])


def test_asks_when_nothing_to_search():
    r = ask(client(), "내가 받을 수 있는 지원금 찾아줘")["result"]["message"]
    assert len(r["parts"]) == 1 and "사는 곳" in r["parts"][0]["text"]


def test_inside_errors_stay_inside():
    t = ask(client(), "서울에서 7일 안에 마감하는 지원사업")["result"]["message"]["parts"][0]["text"]
    assert "잠시" in t and "inside" not in t


def test_rules():
    c = client()
    assert ask(c, "", raw="aGk=", mediaType="image/png")["error"]["code"] == -32005
    assert c.post("/a2a", content=b"x" * 70000, headers=H).status_code == 413
    old = c.post("/a2a", json={"jsonrpc": "2.0", "id": 1, "method": "message/send", "params": {"message": {"kind": "message", "messageId": "m", "role": "user", "parts": [{"kind": "text", "text": "부산 출산"}]}}}).json()
    assert old["result"]["kind"] == "message" and old["result"]["role"] == "agent"
    card = c.get("/.well-known/agent-card.json").json()
    assert [i["protocolVersion"] for i in card["supportedInterfaces"]] == ["1.0", "0.3"] and len(card["skills"]) == 3


def test_mcp_tools_are_unchanged():
    from app import server as S
    names = [t.name for t in asyncio.run(S.mcp.list_tools())]
    assert names == ["search_benefits", "get_benefit_detail", "check_benefit_eligibility", "search_startup_programs", "upcoming_deadlines", "match_companies", "service_status"]
    paths = [getattr(r, "path", "") for r in S.app.router.routes]
    assert "/mcp" in paths and "/a2a" in paths and "/.well-known/agent-card.json" in paths
