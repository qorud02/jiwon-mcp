"""연결한 AI가 읽는 사용법 스킬: 옛 방식과 2026-07-28 방식을 함께 확인한다."""
import hashlib

from starlette.testclient import TestClient

from app import server

NEW = "2026-07-28"
META = {"io.modelcontextprotocol/protocolVersion": NEW, "io.modelcontextprotocol/clientInfo": {"name": "t", "version": "1"},
        "io.modelcontextprotocol/clientCapabilities": {}}
URI = "skill://korea-grants-finder/SKILL.md"


def call(client, method, params=None, name=None, version=NEW):
    headers = {"accept": "application/json, text/event-stream", "mcp-protocol-version": version, "host": "jiwon.example.run.app"}
    if version == NEW:
        params = {**(params or {}), "_meta": META}
        headers |= {"mcp-method": method} | ({"mcp-name": name} if name else {})
    return client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).json()


def test_skill_is_served_and_matches_its_digest():
    with TestClient(server.http_app()) as client:
        found = call(client, "server/discover")["result"]
        assert "io.modelcontextprotocol/skills" in found["capabilities"]["extensions"]
        skill = call(client, "skills/list")["result"]["skills"][0]
        assert skill["uri"] == URI
        assert call(client, "skills/get", {"uri": URI}, URI)["result"]["skill"] == skill
        for file in skill["resources"]:
            text = call(client, "resources/read", {"uri": file["uri"]}, file["uri"])["result"]["contents"][0]["text"].encode()
            assert len(text) == file["size"] and "sha256:" + hashlib.sha256(text).hexdigest() == file["digest"]


def test_older_clients_still_connect():
    with TestClient(server.http_app()) as client:
        for version in ("2025-03-26", "2025-06-18", "2025-11-25"):
            started = call(client, "initialize", {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}, version=version)
            assert started["result"]["protocolVersion"] == version
            assert len(call(client, "tools/list", version=version)["result"]["tools"]) == 7


def test_skill_names_only_real_tools():
    text = (server.SKILLS_DIR / "korea-grants-finder" / "SKILL.md").read_text(encoding="utf-8")
    import re
    assert set(re.findall(r"`([a-z]+(?:_[a-z]+)+)`", text)) <= set(server.mcp._tool_manager._tools)
