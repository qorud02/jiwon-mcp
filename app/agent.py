"""지원금 비서 A2A 창구. 다른 회사의 AI 비서가 공개 규격(A2A 1.0, 0.3도 받음)으로 물으면 답한다.
글은 서버 안에서 규칙으로만 읽는다. 밖의 AI에 보내지 않고 저장하지 않는다. 한 번 묻고 한 번 답하며 대화를 이어 두지 않는다."""
from __future__ import annotations
import calendar, os, re
from datetime import datetime
from typing import Awaitable, Callable

os.environ.setdefault("OTEL_INSTRUMENTATION_A2A_SDK_ENABLED", "false")  # 묻는 글이 추적 기록에 남지 않게 끈다
from a2a.helpers.proto_helpers import get_data_parts, get_message_text, new_data_part, new_message, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentProvider, AgentSkill, Role
from a2a.utils.errors import UnsupportedOperationError
from starlette.requests import Request
from starlette.responses import JSONResponse

from .finder import _rows, sido
from .rules import KST, NOTICE

BASE = os.environ.get("A2A_BASE_URL", "https://jiwon-mcp-109240962161.asia-northeast3.run.app").rstrip("/")
PATH = "/a2a"
MAX_TEXT, MAX_BODY = 500, 65536

_REGION = re.compile(r"(서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충청북|충청남|전라북|전라남|경상북|경상남|충북|충남|전북|전남|경북|경남|제주)"
                     r"(특별자치시|특별자치도|특별시|광역시|시|도)?(?:에서|에|의)?(?:\s*([가-힣]{1,4}[시군구])(?![가-힣]*[청립]))?")
_EN_REGION = {"seoul": "서울", "busan": "부산", "daegu": "대구", "incheon": "인천", "gwangju": "광주", "daejeon": "대전", "ulsan": "울산", "sejong": "세종",
              "gyeonggi": "경기", "gangwon": "강원", "chungbuk": "충북", "chungnam": "충남", "jeonbuk": "전북", "jeonnam": "전남",
              "gyeongbuk": "경북", "gyeongnam": "경남", "jeju": "제주"}
# 영어 말 → 공고에 쓰는 말. 앞에 있는 것부터 본다.
_EN_WORD = [(r"rent|lease|housing|jeonse", "월세"), (r"birth|baby|newborn|pregnan|matern", "출산"), (r"child ?care|day ?care|kindergarten", "어린이집"),
            (r"elder|senior citizen|older adult", "어르신"), (r"disab", "장애인"), (r"medical|hospital|surgery", "의료비"),
            (r"unemploy|job|employment", "취업"), (r"tuition|scholarship|student", "장학금"), (r"small business|shop owner|self-employ|store", "소상공인"),
            (r"youth|young", "청년"), (r"single parent", "한부모"), (r"electric(ity)? bill|energy bill|heating", "전기요금"), (r"farm", "귀농")]
_STATUS = ["근로자", "구직자", "대학생", "임산부", "농업인", "1인가구", "한부모", "다자녀", "무주택", "예비창업자", "음식업", "제조업"]
_BIZ = re.compile(r"창업\s?(지원|패키지|기업|공고|\d)|예비\s?창업|스타트업|사업화|업력|R&D|K-?Startup|start-?up|(software|tech) company", re.I)
_DUE = re.compile(r"마감|deadline|closing|due (this|within|in)", re.I)
_FILL = re.compile(r"(정부|지자체|국가|나라)(에서|가)?\s|지원금\S*|보조금\S*|혜택\S*|찾아\S*|알려\S*|보여\S*|추천\S*|궁금\S*|받을 수|받고 싶\S*|있(는|어|나|을|습)\S*|"
                   r"뭐\S*|무엇\S*|어떤|어떻게|(저는|나는|제가|내가|저희|우리|나|저)\s|(살고|사는|거주)\S*|인데\S*|입니다\S*|이에요|예요|해\s?주세요|해\s?줘|주세요|좀\s|만\s(?=\s|$)")


def _districts() -> set[str]:
    return {w for r in _rows() for w in str(r[4] or "").split()[1:2] if re.search(r"[시군구]$", w)}


def _num(pat: str, text: str, top: float) -> float | None:
    m = re.search(pat, text, re.I)
    v = float(m[1]) if m else None
    return v if v is not None and 0 <= v <= top else None


def read(text: str, now: datetime | None = None) -> dict:
    """글에서 지역·나이·찾는 말을 읽는다. 적히지 않은 것은 None으로 두고 짐작하지 않는다."""
    t = re.sub(r"\s+", " ", text)[:MAX_TEXT].strip()
    en = not re.search(r"[가-힣]", t)
    out: dict = {"lang": "en" if en else "ko", "kind": "benefits", "region": None, "age": None, "gender": None, "statuses": None, "keyword": None}
    rest = " " + t + " "
    if en:
        low = t.lower()
        out["region"] = next((ko for name, ko in _EN_REGION.items() if name in low), None)
        out["age"] = _num(r"(\d{1,3})[- ]?(?:years?[- ]old|yo\b)(?! (?:\w+ )?(?:company|business|start-?up|firm))", low, 120) or _num(r"\bage[d]?\s*(\d{1,3})", low, 120)
        out["keyword"] = next((ko for pat, ko in _EN_WORD if re.search(pat, low)), None)
    else:
        for m in _REGION.finditer(rest):
            gu = m[3] if m[3] and m[3] in _districts() else None
            out["region"] = sido(m[1]) + (" " + gu if gu else "")
            rest = rest[:m.start()] + " " + rest[m.end() if gu or not m[3] else m.start(3):]
            break
        out["age"] = _num(r"(?:만\s*)?(\d{1,3})\s*(?:세|살)", rest, 120)
        rest = re.sub(r"(만\s*)?\d{1,3}\s*(세|살)(인|이고|이며|의)?", " ", rest)
        if m := re.search(r"(여성|여자|남성|남자)(?!용)", rest):
            out["gender"] = "여" if m[1][0] == "여" else "남"
        out["statuses"] = [s for s in _STATUS if s in rest.replace(" ", "")] or None
    if out["age"] is not None:
        out["age"] = int(out["age"])
    if _DUE.search(t):
        now = now or datetime.now(KST)
        days = _num(r"(\d{1,2})\s*(?:일|days?)", t, 60)
        left = calendar.monthrange(now.year, now.month)[1] - now.day
        out.update(kind="deadlines", age=None, gender=None, statuses=None, days=int(days) if days else 7 if re.search(r"이번\s?주|this week", t, re.I) else max(left, 1) if re.search(r"이번\s?달|this month", t, re.I) else 14)
        return out
    if _BIZ.search(t):
        yrs = _num(r"(?:창업|업력|사업|개업)\S*\s*(?:한\s?지\s*)?(\d{1,2}(?:\.\d)?)\s*년", t, 60)
        yrs = yrs if yrs is not None else _num(r"(\d{1,2})[- ]years?[- ]old (?:\w+ )?(?:company|business|start-?up|firm)", t, 60)
        if yrs is None and re.search(r"one[- ]year[- ]old", t, re.I):
            yrs = 1.0
        out.update(kind="startup", gender=None, statuses=None, business_years=yrs, is_pre_founder=True if re.search(r"예비\s?창업|사업자\s?등록 전|pre-?founder", t, re.I) else None)
        return out
    if not en:
        prev = None
        while prev != rest:
            prev, rest = rest, _FILL.sub(" ", rest)
        rest = re.sub(r"(여성|여자|남성|남자)(인|이고)?\s", " ", rest)
        words = re.sub(r"[^0-9A-Za-z가-힣]", " ", rest).split()
        out["keyword"] = " ".join(w for w in words if len(w) > 1 or w in ("암", "돈", "애", "빚", "집"))[:80] or None
    return out


ASK = {"ko": "어떤 지원금을 찾는지 알려 주세요. 사는 곳, 나이, 상황을 한 문장에 함께 적으면 됩니다. 앞의 질문은 저장하지 않으니 매번 모두 적어 주세요. "
             "예: 부산 남구에 사는 31살이고 월세 지원을 찾아요.",
       "en": "Please say which support you need, with region, age and situation in one sentence. Nothing is remembered between messages. "
             "Example: rent support for a 31-year-old living in Busan."}


def _lines(q: dict, res: dict) -> str:
    en, rows = q["lang"] == "en", res["결과"][:5]
    place = next((n.title() for n, ko in _EN_REGION.items() if ko == q.get("region")), None) if en else q.get("region")
    yrs = q.get("business_years")
    asked = ", ".join(str(v) for v in (place, (f"age {q['age']}" if en else f"{q['age']}세") if q.get("age") is not None else None,
                                       (f"company age {yrs:g}" if en else f"창업 {yrs:g}년") if yrs is not None else None,
                                       (f"within {q['days']} days" if en else f"{q['days']}일 안 마감") if q.get("days") else None, q.get("keyword")) if v)
    if not rows:
        return (f"No match for: {asked or 'your question'}. Try another word or region." if en
                else f"찾은 결과가 없습니다({asked or '조건 없음'}). 낱말이나 지역을 바꿔 다시 물어봐 주세요.")
    head = (f"Top {len(rows)} for: {asked or 'all'}. Program names are in Korean." if en else f"{asked or '전체'} 기준으로 먼저 볼 {len(rows)}건입니다.")
    out = [head]
    for i, r in enumerate(rows, 1):
        name, org = r.get("서비스명") or r.get("공고명"), r.get("소관기관") or r.get("주관")
        when = r.get("신청기한") or r.get("마감") or ("not stated" if en else "원문 확인")
        verdict = r.get("판정")
        if en:
            verdict = {"충족": "conditions met", "확인 필요": "needs checking", "미충족": "not met"}.get(verdict, verdict)
        out.append(f"{i}. {name} ({org})" + (f" | {verdict}" if verdict else "") + f" | {'apply by' if en else '기한'}: {re.sub(chr(10), ' ', str(when))[:80]} | {r.get('원문') or ''}")
    out.append((f"Source: {res['출처']}. As of {res['기준 시각']}. This is not an official eligibility decision; confirm on the original page." if en
                else f"출처: {res['출처']}. 기준 시각: {res['기준 시각']}. {NOTICE}"))
    return "\n".join(out)


class Biseo(AgentExecutor):
    def __init__(self, benefits: Callable[..., Awaitable[dict]], startup: Callable[..., Awaitable[dict]], deadlines: Callable[..., Awaitable[dict]]):
        self.tools = {"benefits": benefits, "startup": startup, "deadlines": deadlines}

    async def answer(self, text: str) -> tuple[str, dict | None]:
        q = read(text)
        given = {k: q[k] for k in ("region", "keyword") if q.get(k)}
        if q["kind"] == "benefits":
            if not q["keyword"]:
                return ASK[q["lang"]], None
            args = {**given, "age": q["age"], "gender": q["gender"], "statuses": q["statuses"], "limit": 5}
        elif q["kind"] == "startup":
            args = {"region": (q["region"] or "").split(" ")[0] or None, "business_years": q["business_years"], "is_pre_founder": q["is_pre_founder"], "founder_age": q["age"], "limit": 5}
        else:
            args = {"region": (q["region"] or "").split(" ")[0] or None, "days": q["days"]}
        try:
            res = await self.tools[q["kind"]](**args)
        except Exception:  # noqa: BLE001  정부 서버가 답하지 않는 경우. 안쪽 오류 글은 밖으로 내지 않는다.
            return ("The government data source is not responding. Please try again shortly." if q["lang"] == "en"
                    else "정부 데이터가 잠시 응답하지 않습니다. 조금 뒤에 다시 물어봐 주세요."), None
        res = {**res, "결과": res["결과"][:5]}
        res["건수"] = len(res["결과"])
        return _lines(q, res), {"읽은 조건": {k: v for k, v in q.items() if v is not None and k != "lang"}, **res}

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        msg = context.message
        text = get_message_text(msg) if msg else ""
        for d in get_data_parts(msg.parts) if msg else []:  # {"text": "..."}처럼 자료로 보내는 AI도 받는다
            if isinstance(d, dict):
                text += " " + " ".join(str(v) for v in d.values() if isinstance(v, (str, int)))
        say, data = await self.answer(text)
        parts = [new_text_part(say, media_type="text/plain")] + ([new_data_part(data, media_type="application/json")] if data else [])
        await event_queue.enqueue_event(new_message(parts, role=Role.ROLE_AGENT, context_id=context.context_id))

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise UnsupportedOperationError


def card(version: str) -> AgentCard:
    modes = {"input_modes": ["text/plain", "application/json"], "output_modes": ["text/plain", "application/json"]}
    return AgentCard(
        name="Jiwon Biseo (지원금 비서)",
        description="Finds South Korean government grants, benefits and startup programs from official public data, and compares each requirement with the "
                    "conditions given. Ask in Korean or English, one full question per message. No sign-in; questions are not stored. "
                    "한국 정부·지자체 지원금과 창업 지원사업을 찾아 요건을 대조합니다.",
        version=version, provider=AgentProvider(organization="Unicup Company (주식회사 유니컵컴퍼니)", url="https://unicupcompany.com"),
        documentation_url="https://unicupcompany.com/services/jiwon-biseo", icon_url="https://unicupcompany.com/icons/jiwon-biseo-512.png",
        capabilities=AgentCapabilities(streaming=False, push_notifications=False, extended_agent_card=False),
        default_input_modes=modes["input_modes"], default_output_modes=modes["output_modes"],
        supported_interfaces=[AgentInterface(url=BASE + PATH, protocol_binding="JSONRPC", protocol_version="1.0"),
                              AgentInterface(url=BASE + PATH, protocol_binding="JSONRPC", protocol_version="0.3")],
        skills=[AgentSkill(id="find_benefits", name="Find Korean government benefits (정부 혜택 찾기)",
                           description="Input: region, age and situation in one sentence. Output: up to five matching benefits with requirement check, deadline and source link.",
                           tags=["korea", "government-benefits", "grants", "보조금", "지원금"],
                           examples=["부산 남구에 사는 31살인데 월세 지원 받을 수 있어?", "Rent support for a 31-year-old living in Busan"], **modes),
                AgentSkill(id="find_startup_programs", name="Find Korean startup programs (창업 지원사업 찾기)",
                           description="Input: region, years since founding and founder age. Output: open K-Startup notices with requirement check and closing date.",
                           tags=["korea", "startup", "government-grants", "창업", "지원사업"],
                           examples=["부산에서 창업 1년 된 회사가 낼 수 있는 창업 지원사업 찾아줘", "Startup grants for a 2-year-old company in Seoul"], **modes),
                AgentSkill(id="upcoming_deadlines", name="Closing dates (마감 임박 공고)",
                           description="Input: number of days and optionally a region. Output: support programs that close within that time, soonest first.",
                           tags=["korea", "deadline", "startup", "마감"],
                           examples=["서울에서 7일 안에 마감하는 지원사업 알려줘", "Korean support programs closing this week"], **modes)])


def routes(version: str, benefits, startup, deadlines) -> list:
    c = card(version)
    handler = DefaultRequestHandler(agent_executor=Biseo(benefits, startup, deadlines), task_store=InMemoryTaskStore(), agent_card=c, validate_input_modes=True)
    out = create_agent_card_routes(c, cache_control="public, max-age=3600") + create_jsonrpc_routes(handler, PATH, enable_v0_3_compat=True)
    inner = out[-1].endpoint

    async def limited(request: Request):
        if len(await request.body()) > MAX_BODY:
            return JSONResponse({"error": "request too large"}, status_code=413)
        return await inner(request)
    out[-1] = type(out[-1])(PATH, endpoint=limited, methods=["POST"])
    return out
