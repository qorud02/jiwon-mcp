"""지원금 비서 MCP 서버 (주식회사 유니컵컴퍼니). 공식 공개 데이터만 쓰고, 이용자 입력은 저장하지 않는다."""
from __future__ import annotations
import asyncio, hashlib, json, os
from typing import Annotated
from pathlib import Path
from pydantic import Field
from mcp.extensions.skills.server import Skills
from mcp.server.mcpserver import MCPServer
from mcp_types.version import SUPPORTED_PROTOCOL_VERSIONS
from mcp_types import ToolAnnotations
from . import sources as S
from . import web as W
from . import finder as F
from . import agent as A2A
from .rules import NOTICE, check_benefit, check_startup, dday, last_day, now_kst, parse_day, with_period

__version__ = "1.2.0"  # 레지스트리·마켓에 등록한 버전과 같게 서버 정보에 표시
SKILLS_DIR = Path(__file__).parent / "skills"
mcp = MCPServer("지원금 비서", version=__version__,
                instructions=("대한민국 정부·지자체의 혜택과 창업·중소기업 지원사업을 공식 공개 데이터로 찾고, 이용자 조건과 요건을 항목별로 대조합니다. "
                              "모든 결과에 출처와 기준 시각을 붙입니다. 자격을 확정하지 않으며, 모르는 조건은 '확인 필요'로 남깁니다. "
                              "나이·지역·업력 같은 조건을 모르면 추측하지 말고 이용자에게 물어보세요."),
                extensions=[Skills(SKILLS_DIR)])  # 연결한 AI가 쓰는 법을 함께 읽는다


def RO(title: str) -> ToolAnnotations:
    return ToolAnnotations(title=title, read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
Age = Annotated[int | None, Field(description="만 나이", ge=0, le=120)]
Statuses = Annotated[list[str] | None, Field(description="해당하는 특성. 예: 근로자, 구직자, 대학생, 임산부, 농업인, 1인가구, 한부모, 다자녀, 무주택, 예비창업자, 영업중, 음식업, 제조업")]


def _wrap(src: str, items, **extra) -> dict:
    return {"출처": S.SRC[src], "기준 시각": now_kst(), "건수": len(items), **extra, "결과": items, "안내": NOTICE}


def _benefit_row(s: dict) -> dict:
    return {"서비스ID": s.get("서비스ID"), "서비스명": s.get("서비스명"), "소관기관": s.get("소관기관명"), "지원유형": s.get("지원유형"),
            "요약": (s.get("서비스목적요약") or "")[:160], "지원대상": (s.get("지원대상") or "")[:220], "지원내용": (s.get("지원내용") or "")[:220],
            "신청기한": s.get("신청기한"), "신청방법": (s.get("신청방법") or "")[:120], "원문": s.get("상세조회URL")}


def _source_text(s: dict) -> str:
    return " ".join(str(s.get(k) or "") for k in ("서비스명", "지원대상", "선정기준"))


@mcp.tool(title="정부 혜택 찾기 (Find government benefits)", annotations=RO("정부 혜택 찾기 (Find government benefits)"))
async def search_benefits(
    keyword: Annotated[str | None, Field(description="찾는 혜택 낱말. 예: 청년, 월세, 출산, 소상공인, 창업")] = None,
    region: Annotated[str | None, Field(description="거주 시도 또는 시군구. 예: 부산, 부산광역시 남구")] = None,
    age: Age = None,
    gender: Annotated[str | None, Field(description="남 또는 여")] = None,
    income_band: Annotated[int | None, Field(description="기준 중위소득 구간. 1: 50% 이하, 2: 51~75%, 3: 76~100%, 4: 101~200%, 5: 200% 초과", ge=1, le=5)] = None,
    statuses: Statuses = None,
    limit: Annotated[int, Field(ge=1, le=20)] = 8,
) -> dict:
    """지원금 비서의 혜택 검색 도구. 정부·지자체 혜택(보조금24 수록 약 1만 건)을 찾아, 이용자 조건과 요건을 항목별(충족/미충족/확인 필요)로 대조해 돌려준다.
    받을 수 있는 지원금·수당·바우처를 물을 때 쓴다. 지역을 주면 중앙부처 혜택과 그 지역 혜택만 남긴다."""
    ids = F.benefit_ids(keyword, region) if keyword else F.popular(region)
    rows = [F.row(i) for i in ids] if ids else []
    if not ids or not rows:
        ids = None
        cond = {"서비스명::LIKE": keyword} if keyword else {}
        data = await S.gov24("serviceList", cond, per_page=120 if keyword else 200)
        rows = data.get("data") or []
    if keyword and not ids and len(rows) < 15:
        more = await S.gov24("serviceList", {"지원대상::LIKE": keyword}, per_page=80)
        seen = {r.get("서비스ID") for r in rows}
        rows += [r for r in (more.get("data") or []) if r.get("서비스ID") not in seen]
    if region and not ids:
        r2 = region.strip()[:2]
        rows = [r for r in rows if r.get("소관기관유형") in ("중앙행정기관", "공공기관") or r2 in (r.get("소관기관명") or "")]
    if not ids:
        rows.sort(key=lambda r: -(int(r.get("조회수") or 0)))
    rows = rows[:40]
    conds = [F.conditions(i) for i in ids] if ids else await asyncio.gather(*(S.gov24_conditions(r["서비스ID"]) for r in rows), return_exceptions=True)
    out = []
    for r, c in zip(rows, conds):
        v = check_benefit(c if isinstance(c, dict) else {}, age, gender, income_band, statuses, _source_text(r))
        v = with_period(v, r.get("신청기한"))
        out.append({**_benefit_row(r), "판정": v["판정"], "요건 대조": v["항목별"]})
    order = {"충족": 0, "확인 필요": 1, "미충족": 2}
    out.sort(key=lambda x: (order[x["판정"]], 0 if ids else sum(q["결과"] == "확인 필요" for q in x["요건 대조"])))
    res = _wrap("gov24", out[:limit], 검색어=keyword, 지역=region, 후보수=len(rows))
    if ids:
        res["기준 시각"] = F.as_of()
    return res


@mcp.tool(title="혜택 상세 보기 (Benefit details)", annotations=RO("혜택 상세 보기 (Benefit details)"))
async def get_benefit_detail(service_id: Annotated[str, Field(description="search_benefits가 준 서비스ID")]) -> dict:
    """지원금 비서의 혜택 상세 도구. 혜택 한 건의 상세: 지원 내용, 대상, 선정 기준, 신청 방법과 기한, 구비 서류, 문의처, 온라인 신청 주소, 근거 법령."""
    d = await S.gov24("serviceDetail", {"서비스ID::EQ": service_id}, per_page=1, ttl=21600)
    rows = d.get("data") or []
    if not rows:
        return _wrap("gov24", [], 메시지="해당 서비스ID가 없습니다. search_benefits로 다시 찾아 주세요.")
    keep = ["서비스ID", "서비스명", "소관기관명", "지원유형", "서비스목적", "지원대상", "선정기준", "지원내용", "신청기한", "신청방법",
            "구비서류", "본인확인필요구비서류", "공무원확인구비서류", "접수기관명", "문의처", "온라인신청사이트URL", "법령", "수정일시"]
    return _wrap("gov24", [{k: rows[0].get(k) for k in keep if rows[0].get(k)}])


@mcp.tool(title="혜택 자격 대조 (Check benefit eligibility)", annotations=RO("혜택 자격 대조 (Check benefit eligibility)"))
async def check_benefit_eligibility(service_id: Annotated[str, Field(description="서비스ID")], age: Age = None,
                                    gender: Annotated[str | None, Field(description="남 또는 여")] = None,
                                    income_band: Annotated[int | None, Field(ge=1, le=5, description="중위소득 구간 1~5")] = None,
                                    statuses: Statuses = None) -> dict:
    """지원금 비서의 자격 대조 도구. 혜택 한 건의 요건을 이용자 조건과 한 줄씩 대조한다. 정보가 없는 항목은 '확인 필요'로 두고 무엇을 물어야 하는지 알려 준다."""
    c = await S.gov24_conditions(service_id)
    if not c:
        return _wrap("gov24", [], 메시지="이 서비스는 구조화된 지원조건이 없습니다. get_benefit_detail의 지원대상·선정기준 원문을 확인해 주세요.")
    try:
        d = ((await S.gov24("serviceDetail", {"서비스ID::EQ": service_id}, per_page=1, ttl=21600)).get("data") or [{}])[0]
    except Exception:  # noqa: BLE001
        d = {}
    if not d:  # 원문을 못 읽으면 '제한 없음'을 확인할 수 없으므로 충족으로 단정하지 않는다
        v = check_benefit(c, age, gender, income_band, statuses)
        v["판정"] = "확인 필요" if v["판정"] == "충족" else v["판정"]
        return _wrap("gov24", [{"서비스ID": service_id, "서비스명": c.get("서비스명"), **v, "주의": "지원대상 원문을 불러오지 못했습니다. 원문을 확인해 주세요."}])
    v = check_benefit(c, age, gender, income_band, statuses, _source_text(d))
    v = with_period(v, d.get("신청기한"))
    origin = {k + " 원문": str(d[k])[:600] for k in ("지원대상", "선정기준") if d.get(k)}
    return _wrap("gov24", [{"서비스ID": service_id, "서비스명": c.get("서비스명"), **origin, **v}])


def _notice_row(n: dict) -> dict:
    end = parse_day(n.get("pbanc_rcpt_end_dt"))
    return {"공고명": n.get("biz_pbanc_nm"), "주관": n.get("pbanc_ntrp_nm") or n.get("sprv_inst"), "분야": n.get("supt_biz_clsfc"),
            "지역": n.get("supt_regin"), "대상": n.get("aply_trgt"), "업력 조건": n.get("biz_enyy"), "연령 조건": n.get("biz_trgt_age"),
            "접수 시작": str(parse_day(n.get("pbanc_rcpt_bgng_dt")) or ""), "마감": str(end or ""), "D-day": dday(end),
            "요약": (n.get("pbanc_ctnt") or "")[:200], "원문": n.get("detl_pg_url")}


SIDO = ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주")


def _sido(tags) -> str:
    """기업마당 해시태그에는 분야와 기관 이름이 섞여 있어 시도 이름만 남긴다."""
    found = [s for s in SIDO if s in str(tags or "")]
    return "전국" if len(found) == len(SIDO) or (len(found) >= 16 and "전남광주" in str(tags)) else ",".join(found)


async def _notices(keyword: str | None):
    items, mode = await S.kstartup({"biz_pbanc_nm::LIKE": keyword} if keyword else None)
    if mode == "rss" and keyword:
        items = [i for i in items if keyword in (i.get("biz_pbanc_nm") or "")]
    return items, mode


@mcp.tool(title="창업 지원사업 찾기 (Find startup programs)", annotations=RO("창업 지원사업 찾기 (Find startup programs)"))
async def search_startup_programs(
    keyword: Annotated[str | None, Field(description="공고명 낱말. 예: 창업패키지, 사업화, 글로벌, R&D")] = None,
    region: Annotated[str | None, Field(description="기업 소재 시도. 예: 부산")] = None,
    business_years: Annotated[float | None, Field(description="창업 후 지난 햇수. 예: 1.5", ge=0, le=60)] = None,
    is_pre_founder: Annotated[bool | None, Field(description="아직 사업자등록 전(예비창업자)이면 true")] = None,
    founder_age: Age = None,
    limit: Annotated[int, Field(ge=1, le=20)] = 8,
) -> dict:
    """지원금 비서의 창업 지원사업 검색 도구. 지금 모집 중인 창업지원사업 공고(K-Startup)를 찾아 업력·대표자 연령·지역·접수 기간을 항목별로 대조한다. 마감이 가까운 순으로 준다."""
    items, mode = await _notices(keyword)
    out = []
    for n in items:
        v = check_startup(n, business_years, is_pre_founder, founder_age, region) if mode == "api" else None
        out.append({**_notice_row(n), **({"판정": v["판정"], "요건 대조": v["항목별"]} if v else {"판정": "확인 필요"})})
    order = {"충족": 0, "확인 필요": 1, "미충족": 2}
    out.sort(key=lambda x: (order[x["판정"]], x["D-day"] if x["D-day"] is not None else 9999))
    extra = {"주의": "K-Startup 상세 API 응답이 없어 공식 RSS 목록으로 대신했습니다. 자격 항목은 원문에서 확인해 주세요."} if mode == "rss" else {}
    return _wrap("kstartup", out[:limit], 검색어=keyword, 전체=len(items), **extra)


@mcp.tool(title="마감 임박 공고 (Upcoming deadlines)", annotations=RO("마감 임박 공고 (Upcoming deadlines)"))
async def upcoming_deadlines(days: Annotated[int, Field(description="오늘부터 며칠 안에 마감하는 공고를 볼지", ge=1, le=60)] = 14,
                             keyword: Annotated[str | None, Field(description="공고명 낱말")] = None,
                             region: Annotated[str | None, Field(description="시도. 예: 부산")] = None) -> dict:
    """지원금 비서의 마감 알림 도구. 마감이 임박한 지원사업 공고를 D-day 순으로 모은다(K-Startup + 기업마당). 놓치면 안 되는 마감을 챙길 때 쓴다."""
    ks, mode = await _notices(keyword)
    out = [{**_notice_row(n), "출처": "K-Startup"} for n in ks]
    try:
        for b in await S.bizinfo():
            name = b.get("pblancNm") or ""
            if keyword and keyword not in name:
                continue
            end = last_day(b.get("reqstBeginEndDe"))
            out.append({"공고명": name, "주관": b.get("jrsdInsttNm"), "분야": b.get("pldirSportRealmLclasCodeNm"), "지역": _sido(b.get("hashtags")),
                        "대상": b.get("trgetNm"), "마감": str(end or b.get("reqstBeginEndDe") or ""), "D-day": dday(end),
                        "원문": ("https://www.bizinfo.go.kr" + b["pblancUrl"]) if str(b.get("pblancUrl", "")).startswith("/") else b.get("pblancUrl"), "출처": "기업마당"})
    except Exception:  # noqa: BLE001
        pass
    if region:
        r2 = region.strip()[:2]
        out = [o for o in out if not o.get("지역") or "전국" in str(o["지역"]) or r2 in str(o["지역"])]
    out = sorted([o for o in out if o["D-day"] is not None and 0 <= o["D-day"] <= days], key=lambda o: o["D-day"])
    shown = out[:30]
    more = {"안내_더있음": f"{len(out)}건 중 마감이 빠른 {len(shown)}건만 보여 줍니다(마감 {shown[-1]['마감']}까지). keyword나 region으로 좁히면 나머지를 볼 수 있습니다."} if len(out) > len(shown) else {}
    res = _wrap("kstartup", shown, 전체=len(out), **more, 기간=f"오늘부터 {days}일", 포함_출처=["K-Startup"] + (["기업마당"] if S._key("BIZINFO_KEY") else []))
    if any(o["출처"] == "기업마당" for o in shown):
        res["출처"] = f"{S.SRC['kstartup']}, {S.SRC['bizinfo']}"
    return res


@mcp.tool(title="기업 일괄 대조 (Batch-match companies)", annotations=RO("기업 일괄 대조 (Batch-match companies)"))
async def match_companies(
    companies: Annotated[list[dict], Field(description="기업 목록(최대 30곳). 각 항목: name(기업명), region(시도), business_years(업력 햇수) 또는 is_pre_founder, founder_age(대표자 만 나이)", max_length=30)],
    keyword: Annotated[str | None, Field(description="공고명 낱말로 좁히기")] = None,
    per_company: Annotated[int, Field(ge=1, le=10)] = 5,
) -> dict:
    """지원금 비서의 기업 일괄 대조 도구. 여러 기업을 모집 중 창업지원 공고와 한 번에 대조해 매칭표를 만든다. 창업보육센터·지자체 담당자가 입주기업 전체를 챙길 때 쓴다.
    기업마다 요건을 충족한 공고와 '확인 필요' 공고를 마감 순으로 준다."""
    items, mode = await _notices(keyword)
    if mode != "api":
        return _wrap("kstartup", [], 메시지="지금은 K-Startup 상세 API 응답이 없어 일괄 대조를 할 수 없습니다. 잠시 뒤 다시 시도해 주세요.")
    table = []
    for c in companies[:30]:
        ok, ask = [], []
        for n in items:
            v = check_startup(n, c.get("business_years"), c.get("is_pre_founder"), c.get("founder_age"), c.get("region"))
            row = {"공고명": n.get("biz_pbanc_nm"), "마감": str(parse_day(n.get("pbanc_rcpt_end_dt")) or ""), "D-day": dday(parse_day(n.get("pbanc_rcpt_end_dt"))),
                   "원문": n.get("detl_pg_url"), "확인할 것": [r["근거"] for r in v["항목별"] if r["결과"] == "확인 필요"]}
            (ok if v["판정"] == "충족" else ask if v["판정"] == "확인 필요" else []).append(row)
        key = lambda r: r["D-day"] if r["D-day"] is not None else 9999
        table.append({"기업": c.get("name"), "충족 공고 수": len(ok), "확인 필요 공고 수": len(ask),
                      "충족": sorted(ok, key=key)[:per_company], "확인 필요": sorted(ask, key=key)[:per_company]})
    return _wrap("kstartup", table, 대조한_공고수=len(items))


@mcp.tool(title="데이터 연결 상태 (Service status)", annotations=RO("데이터 연결 상태 (Service status)"))
async def service_status() -> dict:
    """지원금 비서의 데이터 연결 상태 도구. 데이터 출처별 연결 상태와 마지막 확인 시각. 결과가 비었거나 이상할 때 먼저 확인한다."""
    return {"기준 시각": now_kst(), "출처": S.SRC, "상태": S.health or "아직 호출 기록 없음",
            "기업마당 연결": bool(S._key("BIZINFO_KEY")), "운영": "주식회사 유니컵컴퍼니 (문의 ceo@unicupcompany.com)", "개인정보": "입력 조건은 응답 생성에만 쓰고 저장하지 않습니다."}


# OpenAI 앱 도메인 확인: 대시보드가 준 토큰을 환경변수 OPENAI_APPS_CHALLENGE 로 넣으면 그대로 돌려준다.
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

@mcp.custom_route("/", methods=["GET"])
async def web_page(request: Request) -> HTMLResponse:
    """AI 앱 없이 쓰는 웹 화면."""
    return HTMLResponse(W.PAGE.read_text(encoding="utf-8"), headers={"Cache-Control": "public, max-age=600"})


# 회사 홈페이지의 지원금 찾기 화면(unicupcompany.com/grants/)에서 부르는 것만 허용한다.
WEB_ORIGINS = ("https://unicupcompany.com", "https://www.unicupcompany.com")


def _cors(request: Request) -> dict[str, str]:
    origin = request.headers.get("origin", "")
    return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"} if origin in WEB_ORIGINS else {"Vary": "Origin"}


@mcp.custom_route("/api/benefits", methods=["OPTIONS"])
async def web_benefits_preflight(request: Request) -> Response:
    return Response(status_code=204, headers={**_cors(request), "Access-Control-Allow-Methods": "POST",
                                              "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Max-Age": "86400"})


@mcp.custom_route("/api/benefits", methods=["POST"])
async def web_benefits(request: Request) -> JSONResponse:
    """웹 화면용 조회. 지역과 상황만 받는다. 나이는 화면에서만 견주고 서버로 보내지 않는다.
    주소에 붙이면 서버 접속 기록에 남으므로 본문으로 받는다."""
    try:
        body = await request.json()
        region, topic = str(body.get("region", "")), str(body.get("topic", ""))
    except Exception:  # noqa: BLE001
        region = topic = ""
    if region not in W.REGIONS or topic not in W.TOPICS:
        return JSONResponse({"error": "지역이나 상황 값이 올바르지 않습니다."}, status_code=400, headers=_cors(request))
    try:
        found = await search_benefits(keyword=W.TOPICS[topic], region=region, limit=40)
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "정부 데이터가 잠시 응답하지 않습니다. 조금 뒤에 다시 눌러 주세요."}, status_code=503, headers=_cors(request))
    return JSONResponse({**W.payload(found["결과"]), **({"asOf": found["기준 시각"]} if found.get("기준 시각") else {})}, headers=_cors(request))


@mcp.custom_route("/.well-known/openai-apps-challenge", methods=["GET"])
async def openai_apps_challenge(request: Request) -> PlainTextResponse:
    token = os.environ.get("OPENAI_APPS_CHALLENGE", "").strip()
    return PlainTextResponse(token, status_code=200 if token else 404)


# Glama 소유 확인: 비밀값이 아닌 공개 확인 글자다. 지우면 소유 확인이 풀린다.
GLAMA_CLAIM = {"$schema": "https://glama.ai/mcp/schemas/connector.json", "claim": "glama_claim_m50dIJPofUkbRR_gvVZ3hPkZc7ewOkhv"}


@mcp.custom_route("/mcp/.well-known/glama.json", methods=["GET"])
async def glama_claim(request: Request) -> JSONResponse:
    return JSONResponse(GLAMA_CLAIM)


# MCP 명함(SEP-2127): 연결하기 전에 무엇을 하는 서버인지 읽는 공개 문서. 버전은 위 __version__ 하나만 고치면 함께 바뀐다.
SERVER_CARD = {
    "$schema": "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
    "name": "com.unicupcompany/jiwon-biseo",
    "version": __version__,
    "title": "Korea Grants & Benefits (지원금 비서)",
    "description": "Find Korean government grants and benefits; check eligibility from official data",
    "websiteUrl": "https://unicupcompany.com/services/jiwon-biseo",
    "repository": {"url": "https://github.com/qorud02/jiwon-mcp", "source": "github"},
    "icons": [{"src": "https://unicupcompany.com/icons/jiwon-biseo-512.png", "mimeType": "image/png", "sizes": ["512x512"]}],
    "remotes": [{"type": "streamable-http", "url": "https://jiwon-mcp-109240962161.asia-northeast3.run.app/mcp",
                 "supportedProtocolVersions": list(SUPPORTED_PROTOCOL_VERSIONS)}],
}
_CARD_BODY = json.dumps(SERVER_CARD, ensure_ascii=False).encode("utf-8")
_CARD_HEADERS = {"ETag": '"' + hashlib.sha256(_CARD_BODY).hexdigest()[:16] + '"', "Cache-Control": "public, max-age=3600",
                 "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET",
                 "Access-Control-Allow-Headers": "Content-Type, If-None-Match", "Access-Control-Expose-Headers": "ETag"}


# 에이전트용 안내판: 이 주소를 먼저 두드리는 로봇이 있어 회사 홈페이지의 것과 같은 항목을 이 서버 몫만 돌려준다.
AI_CATALOG = {
    "specVersion": "0.9",
    "host": {"displayName": "Unicup Company (주식회사 유니컵컴퍼니)", "identifier": "unicupcompany.com",
             "documentationUrl": "https://unicupcompany.com/services/jiwon-biseo"},
    "entries": [{
        "@context": "https://agenticresourcediscovery.org/context/v1",
        "identifier": "urn:air:unicupcompany.com:jiwon-biseo:mcp",
        "displayName": "Jiwon Biseo: Korea grants and benefits (지원금 비서)",
        "type": "application/mcp-server-card+json",
        "url": SERVER_CARD["remotes"][0]["url"] + "/server-card",
        "version": __version__,
        "description": ("Read-only MCP server for Korean government grants, startup programs and personal benefits. Finds programs by region, "
                        "age and situation, checks each requirement, and lists closing dates from official public data. No sign-in."),
        "tags": ["korea", "government-grants", "benefits", "startup-support", "정부지원금", "지원사업", "보조금"],
        "capabilities": ["search_benefits", "get_benefit_detail", "check_benefit_eligibility", "search_startup_programs",
                         "upcoming_deadlines", "match_companies", "service_status"],
        "representativeQueries": ["Which Korean government grants can a one-year-old software company in Busan apply for this month?",
                                  "Find rent support for a 31-year-old living alone in Busan", "내가 받을 수 있는 정부 지원금 찾아줘",
                                  "이번 달에 마감하는 창업 지원사업 알려줘", "Check whether I meet each requirement of a Korean benefit program"],
    }, {
        "@context": "https://agenticresourcediscovery.org/context/v1",
        "identifier": "urn:air:unicupcompany.com:jiwon-biseo:a2a",
        "displayName": "Jiwon Biseo A2A agent (지원금 비서)",
        "type": "application/a2a-agent-card+json",
        "url": A2A.BASE + "/.well-known/agent-card.json",
        "version": __version__,
        "description": "Ask in Korean or English for Korean government benefits, startup programs and closing dates. A2A 1.0 and 0.3 over JSON-RPC. No sign-in.",
        "tags": ["korea", "government-grants", "a2a", "정부지원금"],
        "representativeQueries": ["Rent support for a 31-year-old living in Busan", "부산에서 창업 1년 된 회사가 낼 수 있는 창업 지원사업 찾아줘"],
    }],
}


@mcp.custom_route("/.well-known/ai-catalog.json", methods=["GET"])
@mcp.custom_route("/.well-known/ard.json", methods=["GET"])
async def ai_catalog(request: Request) -> Response:
    return Response(json.dumps(AI_CATALOG, ensure_ascii=False), media_type="application/ai-catalog+json",
                    headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=3600"})


@mcp.custom_route("/mcp/server-card", methods=["GET", "OPTIONS"])
async def server_card(request: Request) -> Response:
    if request.method == "OPTIONS":
        return Response(status_code=204, headers=_CARD_HEADERS)
    if request.headers.get("if-none-match") == _CARD_HEADERS["ETag"]:
        return Response(status_code=304, headers=_CARD_HEADERS)
    return Response(_CARD_BODY, media_type="application/mcp-server-card+json", headers=_CARD_HEADERS)


def http_app():
    """옛 방식(세션 없음, JSON 응답)과 2026-07-28 방식을 같은 주소에서 받는다."""
    return mcp.streamable_http_app(json_response=True, stateless_http=True, host="0.0.0.0")


app = http_app()
# 다른 회사 AI 비서용 A2A 창구: 명함(/.well-known/agent-card.json)과 묻는 주소(/a2a). 위 MCP 도구를 그대로 부른다.
app.router.routes.extend(A2A.routes(__version__, search_benefits, search_startup_programs, upcoming_deadlines))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
