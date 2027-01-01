# Korea Grants & Benefits Finder (지원금 비서) — MCP server

<img src="https://unicupcompany.com/icons/jiwon-biseo-128.png" width="96" align="right" alt="logo">

A remote, read-only MCP server that lets any AI assistant search **South Korean government grants, startup support programs and public benefits**, and check a user's conditions against each program's requirements — using **official open data only**, with source and timestamp on every result.

- **Endpoint (Streamable HTTP):** `https://jiwon-mcp-109240962161.asia-northeast3.run.app/mcp`
- **Auth:** none · **Cost:** free · **Stores user input:** no
- **Registry name:** `com.unicupcompany/jiwon-biseo` (official MCP Registry)
- **Website:** https://unicupcompany.com/services/jiwon-biseo · [Demo video](https://unicupcompany.com/videos/jiwon-biseo-demo.mp4)

## Tools

| Tool | What it does |
| --- | --- |
| `search_benefits` | Search about 10,000 central and local government benefits (Gov24 subsidy data) by keyword, region, age, income band and status, with item-by-item eligibility |
| `get_benefit_detail` | Full requirements, amount, how to apply and the official link for one benefit |
| `check_benefit_eligibility` | Compares the user's stated conditions with each requirement: met / not met / needs checking, with the reason |
| `search_startup_programs` | Current startup and SME support announcements (K-Startup, Bizinfo) |
| `upcoming_deadlines` | Programs closing within N days (K-Startup + Bizinfo), in D-day order |
| `match_companies` | Matches up to 30 companies to open startup programs at once, sorted by deadline (for incubators and local agencies) |
| `service_status` | Data source health and last update time |

All tools are annotated `readOnlyHint: true`, `destructiveHint: false`.

## Skill

The server also ships a usage skill, `korea-grants-finder` (MCP Skills extension, beta). Clients that support it learn what to ask first, how to check requirements and how to present deadlines. Clients that don't keep using the tools as before.

## Try it

Add the endpoint as a custom connector in Claude, ChatGPT, Cursor or any MCP client, then ask:

- "Find startup grants in Busan for a 2-year-old software company with a founder under 39."
- "서울 거주 1인 가구 청년이 받을 수 있는 주거 지원을 찾아서 조건을 대조해 줘."
- "Which K-Startup programs close in the next 14 days?"

```json
{ "mcpServers": { "jiwon-biseo": { "type": "http", "url": "https://jiwon-mcp-109240962161.asia-northeast3.run.app/mcp" } } }
```

## Data sources

- Ministry of the Interior and Safety — public service (benefit) information, via data.go.kr
- Korea Institute of Startup & Entrepreneurship Development — K-Startup announcements, via data.go.kr
- Bizinfo (기업마당) — SME support programs

Results are for reference; the issuing agency's notice is final. Eligibility is never confirmed by this server — unknown conditions are returned as "needs checking".

## Legal

- [Terms of Service](https://unicupcompany.com/terms/jiwon-biseo) · [Privacy Policy](https://unicupcompany.com/privacy/jiwon-biseo)
- Operated by Unicup Company Co., Ltd. (주식회사 유니컵컴퍼니), Seoul, Korea — info@unicupcompany.com
