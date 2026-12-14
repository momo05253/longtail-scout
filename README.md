# 🔭 LongTail Scout — Solana long-tail research agent

An autonomous research agent for the long tail of Solana markets. It ingests
CoinGecko onchain pool data, filters out majors and illiquid noise, scores
each pool on liquidity, volume trend, turnover health, volatility and
participation, flags concrete risks, and exports a memo in which **every
figure is traceable to the data behind it**. No trading, no wallet connection,
no financial advice.

Built for the Superteam Earn track **“Long Tail: AI Agents with CoinGecko
Data”** (deadline 2026-12-16 07:59 Asia/Shanghai). New project, built during
the hackathon window.

> ⚠️ Sample mode uses a **synthetic, clearly-labelled demo dataset**
> (`data/sample_pools.json`, invented `DEMO…` tokens) so judges can run it
> offline with zero setup. Live mode uses real CoinGecko API data with your
> own key. Nothing in sample mode is real market data.

## Quick start (30 seconds, no installs)

Requires Python 3.10+. Standard library only — nothing to `pip install`.

```bash
python3 app.py
# open http://127.0.0.1:8765  →  press “Run agent”
```

CLI version (same agent, prints / writes the memo):

```bash
python3 agent.py                 # sample mode memo to stdout
python3 agent.py --out memo.md   # write memo file
python3 -m unittest discover -s tests -v   # 8 tests
```

## Live mode (real CoinGecko data)

1. Get a CoinGecko API key:
   - Hackathon builders: complimentary Analyst access via the access form on
     the [Superteam Earn listing](https://superteam.fun/earn/listing/long-tail-ai-agents-with-coingecko-data/)
     (the form deadline was 12 Dec 23:59 UTC — if you missed it, ask the
     organisers, or use a free Demo key from
     <https://www.coingecko.com/en/api>).
2. Copy `.env.example` to `.env` and insert **your own** key locally:
   `COINGECKO_API_KEY=...` and `COINGECKO_API_PLAN=demo` (free Demo key) or
   `pro` (Analyst/Pro key). **Never commit `.env`** — it is git-ignored, and
   leaked keys disqualify the entry.
3. `python3 app.py`, switch Data source to **Live**, press Run.
   Or CLI: `python3 agent.py --live --out memo.md`

## How CoinGecko API is used

CoinGecko onchain data is the core of the product — the agent has nothing to
rank without it:

- `GET /onchain/networks/solana/trending_pools?include=base_token,dex`
- `GET /onchain/networks/solana/new_pools?include=base_token,dex`

Fields driving the agent: `reserve_in_usd` (liquidity), `volume_usd`
(h1/h6/h24 trend + turnover), `price_change_percentage` (volatility),
`transactions.h24` (participation, buy/sell pressure), `fdv_usd` /
`market_cap_usd` (valuation vs depth), `pool_created_at` (pool age risk).
Demo keys call `api.coingecko.com` with `x-cg-demo-api-key`; Analyst/Pro keys
call `pro-api.coingecko.com` with `x-cg-pro-api-key`. Data is attributed in
the UI footer and in every exported memo (“Data by CoinGecko API”).

## How Solana is used

The agent works exclusively on **Solana onchain data**: it screens Solana DEX
pools (Raydium, Orca, Meteora, Pump.fun…) via CoinGecko's `solana` network
ID, and in live mode every pick links out to its pool on GeckoTerminal
(`geckoterminal.com/solana/pools/<address>`) and its token mint on Solscan,
so a human can verify on-chain in one click. Deliberately no wallet
connection and no trading — the track FAQ explicitly welcomes research /
monitoring / reporting agents.

## How the agent works

```
ingest ──► normalize ──► long-tail filter ──► score ──► risk flags ──► memo
(CoinGecko  (JSON:API     (drop majors,      (5 transparent  (each flag   (UI cards +
 trending+   pools)        min liquidity,     components,     cites its    Markdown
 new pools)                max FDV)           0–100)          number)      export)
```

Score = 30% liquidity depth (log scale) + 20% volume trend (1h vs 24h hourly
baseline) + 20% turnover health (dead ↔ wash-trading band) + 15% volatility
(calm scores higher) + 15% participation (24h transactions). Risk flags:
thin liquidity, brand-new pool, extreme 24h move, sell pressure, low
participation, FDV/liquidity > 50×, turnover > 4×, missing market cap.
Every component and flag is shown in the UI — no black box.

## Architecture

| File | Role |
|---|---|
| `agent.py` | Agent core: ingest, normalize, filter, score, explain, memo; also CLI |
| `app.py` | Stdlib HTTP server: `/`, `/api/report`, `/api/health` |
| `static/index.html` | Single-page UI (controls, ranked cards, evidence trail, export) |
| `data/sample_pools.json` | Synthetic demo dataset in CoinGecko response shape |
| `tests/test_agent.py` | 8 unit tests (normalization, filters, flags, report) |
| `.env.example` | Key template — real keys only in local `.env` |

## How this meets the judging criteria

- **Usefulness:** a researcher screening new Solana pools gets a ranked,
  risk-flagged shortlist in seconds instead of eyeballing raw trending lists.
- **CoinGecko data at work:** every score, flag and sentence is computed from
  CoinGecko onchain fields; remove the API and the product is empty.
- **Execution:** zero-dependency, runs from this README in 30 seconds, tests
  included, works offline in sample mode and live with a key.
- **Solana integration:** Solana onchain pools end-to-end, with GeckoTerminal
  / Solscan verification links per pick.
- **Design & demo:** one screen, ranked cards, component meters, evidence
  trail, one-click memo export; 2-minute script below.
- **Track lens (reliable + grounded):** deterministic scoring, no invented
  numbers, errors surfaced instead of fake fallbacks, synthetic data labelled.

## Screenshots

Sample-mode screenshots (synthetic demo data, labelled in-app):

![Ranked cards](screenshots/01-ranked-cards.png)
![Evidence trail expanded](screenshots/02-evidence-trail.png)
![Risk flags on a flagged pool](screenshots/03-risk-flags.png)
![Exported Markdown memo](screenshots/04-memo-export.png)

## Submission text draft (paste into Superteam Earn, edit freely)

> **LongTail Scout** is a grounded research agent for the Solana long tail.
> It pulls CoinGecko onchain trending + new pools for the Solana network,
> filters out majors and illiquid noise, then ranks what remains with a
> transparent 0–100 score across liquidity depth, volume trend, turnover
> health, volatility and participation. Every pick ships with an evidence
> trail (the exact CoinGecko fields behind the score), concrete risk flags
> (thin liquidity, sell pressure, FDV/liquidity blowouts, wash-trading
> turnover…), and one-click verification links to GeckoTerminal and Solscan.
> One click exports a Markdown research memo. No trading, no wallet, no
> invented numbers — if the API fails, it says so instead of faking data.
> Zero dependencies: `python3 app.py` and it runs; sample mode works offline
> with a clearly-labelled synthetic dataset, live mode uses your CoinGecko
> key. Built during the hackathon for the AI Agents track.

## 2-minute demo video script

- **0:00–0:15 Hook:** “Solana launches thousands of long-tail pools. Trending
  lists tell you what's loud, not what's sound. LongTail Scout is a research
  agent that ranks them — with receipts.”
- **0:15–0:40 Run:** open app, Live mode, press Run. “It ingests CoinGecko
  onchain trending and new Solana pools, drops majors and thin pools…”
- **0:40–1:10 Read a card:** top pick, component meters. “Score is five
  transparent parts — liquidity, volume trend, turnover health, volatility,
  participation. Expand the evidence trail: every number names its CoinGecko
  field.”
- **1:10–1:35 Risk flags:** scroll to a flagged pool. “Thin liquidity, sell
  pressure, FDV fifty times its depth — flagged with the numbers, before you
  ever touch it. Verify on GeckoTerminal / Solscan in one click.”
- **1:35–1:55 Export:** click Export memo, show Markdown. “One click, a
  shareable research memo. No trading, no wallet, no financial advice.”
- **1:55–2:00 Close:** “LongTail Scout: grounded answers for the long tail,
  powered by CoinGecko API on Solana.”

## Pre-submission checklist (owner must do these)

- [ ] Register on Superteam Earn; confirm eligibility (listing: worldwide,
      subject to Superteam terms + CoinGecko regional rules; China is **not**
      on CoinGecko's excluded-countries list as of 2026-12-14 — re-check).
- [ ] Get your own CoinGecko API key (hackathon Analyst form if still
      possible, else free Demo key); put it in local `.env` only.
- [ ] Run live mode once; confirm real pools rank and links open.
- [ ] Create a **public** GitHub repo, push this folder (verify `.env` is
      NOT included), paste repo link into the submission.
- [ ] Deploy a live demo link if possible (any static/python host), or link
      the repo as the demo per listing rules.
- [ ] Capture 2–4 screenshots, replace the Screenshots TODO above.
- [ ] Record ≤3-minute demo video (script above), upload YouTube/Loom/X,
      link viewable by anyone.
- [ ] Submit on the listing page before **2026-12-16 07:59 Asia/Shanghai**.
- [ ] If you win: create your own Solana wallet (never share seed/private
      key), complete any Superteam KYC/payout steps yourself; prizes are
      3,000 / 2,000 / 1,250 USDC for 1st–3rd plus a CoinGecko API plan.

## Disclaimer

Research aid only — not financial advice, not a recommendation to buy or sell
anything. Scores describe market structure and data quality, not future
returns. Sample-mode data is synthetic. Verify everything on-chain.
