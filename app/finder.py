"""일상 말로 혜택을 찾는 검색. 서버 안에서만 돌고, 검색어를 밖으로 보내거나 저장하지 않는다.
benefits.json.gz(목록과 요건)는 매주 공식 API에서 새로 만든다. 결과에는 그 자료를 만든 시각을 적는다."""
from __future__ import annotations
import gzip, json, re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).with_name("benefits.json.gz")
# 일상 말 → 공고에 쓰는 말 (문장째로 바꾸는 것)
SAY = [(r"(엄마|아빠|어머니|아버지).{0,4}(간병|요양|치매|병원)", "어르신 돌봄"), (r"(애기|아기|애|아이).{0,3}(낳|태어)|낳|출생|태어", "출산"), (r"군대|입대|군\s?복무|제대", "장병 병역"),
       (r"농사.*(처음|시작)|귀농", "귀농"), (r"가게.*(폐업|접|닫)|폐업", "폐업"), (r"집.*(고치|수리)|보일러", "집수리"),
       (r"빚.*(갚|많|힘)|빚", "채무"), (r"이혼.*(애|아이|혼자)|싱글맘|미혼모|혼자.*(애|아이).*키", "한부모"),
       (r"퇴사|백수|실직|쉬는 중", "구직"), (r"결혼|신혼", "신혼부부"), (r"(외국인|베트남|필리핀).*(아내|부인|며느리|신부)", "다문화")]
GROUPS = [["전기세", "전기료", "전기요금"], ["가스비", "가스요금", "도시가스"], ["수도세", "수도요금", "상하수도"], ["난방비", "난방", "에너지바우처"],
          ["할인", "감면", "경감"], ["출산", "출생", "산모", "임신"], ["가게", "점포", "소상공인", "자영업"], ["알바", "아르바이트", "일자리"],
          ["구하기", "취업", "구직"], ["할머니", "할아버지", "부모님", "어르신", "노인", "고령"], ["간병", "요양", "돌봄"],
          ["전기차", "전기자동차"], ["에어컨", "냉방"], ["교체", "바꾸기", "교환"], ["핸드폰", "휴대폰", "인터넷", "통신"],
          ["병원비", "수술비", "치료비", "의료비", "진료비"], ["이빨", "치아", "틀니", "임플란트"], ["강아지", "고양이", "반려견", "반려동물"],
          ["혼자", "1인가구", "독거", "홀로", "홀몸"], ["등록금", "학자금", "장학금"], ["장례비", "장례", "장제비"], ["장병", "병역", "군인", "군복무"],
          ["생리대", "보건위생", "여성용품"], ["전세", "임차보증금"], ["월세", "월 임차료"], ["임대료", "임차료"], ["유치원", "어린이집", "보육"],
          ["집수리", "주거환경", "주택개량"], ["채무", "부채", "신용회복"], ["쌍둥이", "다태아"], ["예방접종", "독감", "주사", "백신"], ["버스비", "교통비"], ["안경", "시력", "안과", "안검진"], ["관리비", "공동주택"], ["보조금", "지원"], ["이사비", "이사"], ["암", "암환자"]]
STOP = {"지원", "지원금", "돈", "주는", "받는", "받을", "있는", "하면", "때", "좀", "수", "비용", "힘들", "사는", "사줄", "혜택", "보조금", "간", "아들", "딸", "빠진", "검사비", "아이", "애"}
_SIDO = {"충청북": "충북", "충청남": "충남", "전라북": "전북", "전라남": "전남", "경상북": "경북", "경상남": "경남"}


def sido(region: str | None) -> str | None:
    r = (region or "").strip()
    return _SIDO.get(r[:3], r[:2]) if r else None


@lru_cache(maxsize=1)
def _load() -> dict:
    with gzip.open(DATA, "rt", encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _by_id() -> dict[str, dict]:
    return {x["r"]["서비스ID"]: x for x in _load()["rows"]}


def as_of() -> str:
    return _load()["asOf"]


def row(service_id: str) -> dict:
    return _by_id()[service_id]["r"]


def conditions(service_id: str) -> dict:
    return _by_id()[service_id]["c"]


@lru_cache(maxsize=1)
def _rows() -> list[tuple]:
    out = []
    for x in _load()["rows"]:
        r = x["r"]
        t, m, w = r["서비스명"] or "", (r["서비스목적요약"] or "")[:160], (r["지원대상"] or "")[:220]
        out.append((r["서비스ID"], t.replace(" ", ""), m.replace(" ", ""), w.replace(" ", ""), r["소관기관명"], bool(x["n"]), x["d"], int(r["조회수"] or 0),
                    " " + re.sub(r"[^0-9A-Za-z가-힣]+", " ", t + " | " + m + " " + w) + " "))
    return out


def _here(row: tuple, s: str | None, gu: str | None) -> bool:
    """전국 혜택, 같은 시도 혜택만 남긴다. 시군구까지 알면 다른 시군구 혜택은 뺀다."""
    if not s or row[5]:
        return True
    if s not in row[6]:
        return False
    org = str(row[4] or "").split()
    return not gu or len(org) < 2 or not re.search(r"[시군구]$", org[1]) or org[1] == gu or gu in org


def gugun(region: str | None) -> str | None:
    w = [x for x in (region or "").split()[1:] if re.search(r"[시군구]$", x)]
    return w[0] if w else None


def terms(q: str) -> list[list[str]]:
    """찾을 말 묶음. 한 묶음 안에서는 하나만 맞으면 된다(동의어)."""
    q = re.sub(r"[^0-9A-Za-z가-힣\s]", " ", q)[:120]
    for pat, to in SAY:
        if re.search(pat, q):
            q = to + " " + re.sub(f"(?:{pat})" + r"\S*", " ", q)
            break
    words = q.split()
    keep = [w for w in words if w not in STOP] or words[:2]
    out: list[list[str]] = []
    for w in keep[:6]:
        g = next((g for g in GROUPS if any(w == x or (len(x) > 1 and w.startswith(x)) for x in g)), None)
        t = [x.replace(" ", "") for x in g] if g else [w]
        if g and w not in g and len(w) >= 2:
            t = [w] + t
        if t not in out:
            out.append(t)
    return out


def _score(row: tuple, ts: list[list[str]]) -> tuple[int, float]:
    hit, sc = 0, 0.0
    for t in ts:
        best = 0.0
        for k, x in enumerate(t):
            w = 1.0 if k == 0 else 0.9
            v = 10 * w if x in row[1] else 4 * w if x in row[2] else 2 * w if x in row[3] else 0.0
            if v and len(x) <= 2 and f" {x}" not in row[8] and f"{x} " not in row[8]:
                v = 0.0  # 두 글자 말이 낱말 한가운데 걸린 것은 다른 말이다(주사 ↔ 원주사랑)
            best = max(best, v)
        if best:
            hit += 1
            sc += best
    return hit, sc


def benefit_ids(keyword: str, region: str | None = None, n: int = 40) -> list[str]:
    ts = terms(keyword or "")
    if not ts:
        return []
    s, gu, found = sido(region), gugun(region), []
    for row in _rows():
        if not _here(row, s, gu):
            continue
        hit, sc = _score(row, ts)
        if hit:
            found.append((hit, sc + (1.5 if s and s in row[6] else 0), row[7], row[0]))
    if not found:  # '유치원비'처럼 끝에 붙은 말을 떼고 한 번 더
        cut = " ".join(re.sub(r"(비용|비|값|료|금)$", "", t[0]) if len(t[0]) >= 3 else t[0] for t in ts)
        if cut != " ".join(t[0] for t in ts):
            return benefit_ids(cut, region, n)
    top = max((f[0] for f in found), default=0)
    found = [f for f in found if f[0] >= max(1, top - (1 if top >= 3 else 0))]
    found.sort(key=lambda f: (-f[0], -f[1], -f[2]))
    return [f[3] for f in found[:n]]

def popular(region: str | None = None, n: int = 40) -> list[str]:
    s, gu = sido(region), gugun(region)
    found = [r for r in _rows() if _here(r, s, gu)]
    return [r[0] for r in sorted(found, key=lambda r: -r[7])[:n]]
