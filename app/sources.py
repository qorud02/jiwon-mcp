"""공식 공개 API 클라이언트: 행정안전부 공공서비스(혜택), 창업진흥원 K-Startup, 기업마당."""
from __future__ import annotations
import asyncio, html, logging, os, time
import xml.etree.ElementTree as ET
import httpx
from .rules import now_kst

GOV24 = "https://api.odcloud.kr/api/gov24/v3"
# 2026-11-25 창업진흥원이 02 버전으로 이전(01은 신규 키를 받지 않음)
KSTARTUP = "https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02"
KSTARTUP_RSS = "https://www.k-startup.go.kr/web/contents/rss/bizpbanc-ongoing.do"
BIZINFO = "https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do"
SRC = {"gov24": "행정안전부 대한민국 공공서비스(혜택) 정보 (공공데이터포털)",
       "kstartup": "창업진흥원 K-Startup 사업공고 (공공데이터포털)", "bizinfo": "기업마당 지원사업정보 API"}

logging.getLogger("httpx").setLevel(logging.WARNING)  # 요청 주소(인증키 포함)가 로그에 남지 않게 한다
_cache: dict[str, tuple[float, object]] = {}
_down: dict[str, float] = {}
_sem = asyncio.Semaphore(8)
_client: httpx.AsyncClient | None = None
health: dict[str, dict] = {}


def _key(name: str) -> str:
    return os.environ.get(name, "").strip()


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0), headers={"User-Agent": "unicup-jiwon-mcp/1.0"})
    return _client


async def _get(src: str, url: str, params: dict, ttl: int, as_json: bool = True):
    ck = url + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()) if "ey" not in k.lower()[-3:])
    hit = _cache.get(ck)
    if hit and hit[0] > time.time():
        return hit[1]
    last = None
    for attempt in range(3):
        try:
            async with _sem:
                r = await client().get(url, params=params)
            if r.status_code >= 500:
                raise httpx.HTTPStatusError(f"{r.status_code}", request=r.request, response=r)
            r.raise_for_status()
            data = r.json() if as_json else r.text
            _cache[ck] = (time.time() + ttl, data)
            if len(_cache) > 3000:
                for k in sorted(_cache, key=lambda k: _cache[k][0])[:500]:
                    _cache.pop(k, None)
            health[src] = {"상태": "정상", "확인 시각": now_kst()}
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            code = getattr(getattr(e, "response", None), "status_code", None)
            if code and code < 500:
                break
            await asyncio.sleep(0.4 * (attempt + 1))
    _down[src] = time.time() + 300
    health[src] = {"상태": "오류", "확인 시각": now_kst(), "사유": type(last).__name__ + (f" {getattr(getattr(last, 'response', None), 'status_code', '')}")}
    if hit:
        return hit[1]
    raise RuntimeError(f"{SRC.get(src, src)} 응답 실패")


async def gov24(path: str, cond: dict | None = None, page: int = 1, per_page: int = 50, ttl: int = 1800) -> dict:
    p = {"page": page, "perPage": per_page, "serviceKey": _key("DATA_GO_KR_KEY")}
    for k, v in (cond or {}).items():
        p[f"cond[{k}]"] = v
    return await _get("gov24", f"{GOV24}/{path}", p, ttl)


async def gov24_conditions(service_id: str) -> dict:
    d = await gov24("supportConditions", {"서비스ID::EQ": service_id}, per_page=1, ttl=21600)
    return (d.get("data") or [{}])[0]


async def kstartup(cond: dict | None = None, per_page: int = 300) -> tuple[list[dict], str]:
    """모집 중 창업지원 공고. API가 막히면 공식 RSS로 내려간다(자격 필드 없음)."""
    p = {"page": 1, "perPage": per_page, "returnType": "json", "serviceKey": _key("DATA_GO_KR_KEY"), "cond[rcrt_prgs_yn::EQ]": "Y"}
    for k, v in (cond or {}).items():
        p[f"cond[{k}]"] = v
    try:
        if _down.get("kstartup", 0) > time.time() and not any(k.startswith(KSTARTUP) for k in _cache):
            raise RuntimeError("최근 실패로 잠시 건너뜀")
        d = await _get("kstartup", KSTARTUP, p, 1200)
        return list(d.get("data") or []), "api"
    except Exception:  # noqa: BLE001
        xml = await _get("kstartup_rss", KSTARTUP_RSS, {}, 1200, as_json=False)
        out = []
        for it in ET.fromstring(xml).iter("item"):
            out.append({"biz_pbanc_nm": html.unescape(it.findtext("title") or "").strip(), "detl_pg_url": (it.findtext("link") or "").strip(),
                        "pbanc_ctnt": html.unescape(it.findtext("description") or "").strip()[:300]})
        return out, "rss"


async def bizinfo(hashtags: str = "", count: int = 100) -> list[dict]:
    k = _key("BIZINFO_KEY")
    if not k:
        return []
    p = {"crtfcKey": k, "dataType": "json", "searchCnt": count}
    if hashtags:
        p["hashtags"] = hashtags
    d = await _get("bizinfo", BIZINFO, p, 1200)
    return list(d.get("jsonArray") or []) if isinstance(d, dict) else []
