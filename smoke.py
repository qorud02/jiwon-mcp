import asyncio, json
from app import server as s
async def main():
    r = await s.search_benefits(keyword="청년", region="부산", age=31, statuses=["근로자"], limit=4)
    print("BENEFITS", r["건수"], "후보", r["후보수"])
    for x in r["결과"]:
        print("  -", x["판정"], "|", x["서비스명"], "|", x["소관기관"], "|", [(q["요건"], q["결과"]) for q in x["요건 대조"] if q["결과"] != "제한 없음"])
    sid = r["결과"][0]["서비스ID"]
    d = await s.get_benefit_detail(sid); print("DETAIL keys", list(d["결과"][0].keys())[:8])
    e = await s.check_benefit_eligibility(sid, age=31); print("ELIG", e["결과"][0]["판정"])
    k = await s.search_startup_programs(region="부산", business_years=1.3, founder_age=31, limit=3)
    print("KSTARTUP", k["건수"], k.get("주의", "api ok")[:40])
    for x in k["결과"]:
        print("  -", x["판정"], "|", (x["공고명"] or "")[:40], "|", x["마감"], x["D-day"])
    u = await s.upcoming_deadlines(days=14); print("DEADLINES", u["건수"])
    m = await s.match_companies([{"name": "A사", "region": "부산", "business_years": 1.3, "founder_age": 31}])
    print("MATCH", m.get("메시지") or m["결과"][0]["충족 공고 수"])
    print("STATUS", json.dumps((await s.service_status())["상태"], ensure_ascii=False))
asyncio.run(main())
