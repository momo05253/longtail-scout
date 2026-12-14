#!/usr/bin/env python3
"""LongTail Scout — a grounded research agent for Solana long-tail pools.

Pipeline: ingest CoinGecko onchain pool data (Solana network) -> filter to the
long tail -> score liquidity / volume trend / volatility / risk -> explain
every pick with the exact numbers behind it -> export a memo.

No trading, no wallet, no financial advice. Every figure in the output is
copied from the input payload; the agent never invents a number.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SAMPLE_PATH = ROOT / "data" / "sample_pools.json"

MAJOR_SYMBOLS = {"SOL", "WSOL", "USDC", "USDT", "BTC", "WBTC", "ETH", "WETH"}


def _f(value, default=0.0):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass
class Pool:
    pool_address: str
    name: str
    base_symbol: str
    base_address: str
    dex: str
    price_usd: float
    reserve_usd: float          # pool liquidity
    fdv_usd: float
    market_cap_usd: float | None
    volume: dict                # window -> usd
    price_change: dict          # window -> %
    txns_h24: dict              # buys/sells/buyers/sellers
    pool_created_at: str | None
    score: float = 0.0
    components: dict = field(default_factory=dict)
    flags: list = field(default_factory=list)
    evidence: list = field(default_factory=list)

    @property
    def age_hours(self):
        if not self.pool_created_at:
            return None
        try:
            created = datetime.fromisoformat(self.pool_created_at.replace("Z", "+00:00"))
        except ValueError:
            return None
        return max(0.0, (datetime.now(timezone.utc) - created).total_seconds() / 3600)


def normalize(payload: dict) -> list[Pool]:
    """Normalize a CoinGecko onchain pools payload (JSON:API shape)."""
    included = {}
    for item in payload.get("included", []) or []:
        included[(item.get("type"), item.get("id"))] = item.get("attributes", {}) or {}

    pools = []
    for item in payload.get("data", []) or []:
        a = item.get("attributes", {}) or {}
        rel = item.get("relationships", {}) or {}

        def rel_attrs(key):
            ref = (rel.get(key, {}) or {}).get("data", {}) or {}
            return included.get((ref.get("type"), ref.get("id")), {}), ref.get("id", "")

        base_attrs, base_id = rel_attrs("base_token")
        dex_attrs, _ = rel_attrs("dex")
        name = a.get("name", "Unknown pool")
        symbol = (base_attrs.get("symbol") or name.split("/")[0]).strip().upper()
        # base_token id looks like "solana_<mint>"
        base_address = base_attrs.get("address") or base_id.split("_", 1)[-1]
        txns = ((a.get("transactions") or {}).get("h24") or {})
        pools.append(Pool(
            pool_address=a.get("address", ""),
            name=name,
            base_symbol=symbol,
            base_address=base_address,
            dex=dex_attrs.get("name") or "unknown DEX",
            price_usd=_f(a.get("base_token_price_usd")),
            reserve_usd=_f(a.get("reserve_in_usd")),
            fdv_usd=_f(a.get("fdv_usd")),
            market_cap_usd=(None if a.get("market_cap_usd") is None else _f(a.get("market_cap_usd"))),
            volume={k: _f(v) for k, v in (a.get("volume_usd") or {}).items()},
            price_change={k: _f(v) for k, v in (a.get("price_change_percentage") or {}).items()},
            txns_h24={k: int(_f(v)) for k, v in txns.items()},
            pool_created_at=a.get("pool_created_at"),
        ))
    return pools


def is_long_tail(pool: Pool, min_reserve: float, max_fdv: float) -> bool:
    if pool.base_symbol in MAJOR_SYMBOLS:
        return False
    if pool.reserve_usd < min_reserve:
        return False
    if max_fdv and pool.fdv_usd > max_fdv:
        return False
    return True


def score_pool(pool: Pool) -> Pool:
    """Transparent 0-100 score. Each component is reported, not hidden."""
    vol24 = pool.volume.get("h24", 0.0)
    vol6 = pool.volume.get("h6", 0.0)
    vol1 = pool.volume.get("h1", 0.0)
    chg24 = pool.price_change.get("h24", 0.0)
    turnover = vol24 / pool.reserve_usd if pool.reserve_usd else 0.0

    # Liquidity depth: log scale, $10k -> ~40, $100k -> ~60, $1M -> ~80, $10M -> 100
    liquidity = min(100.0, max(0.0, (math.log10(max(pool.reserve_usd, 1)) - 2) / 5 * 100))

    # Volume trend: is recent volume accelerating vs the 24h baseline?
    hourly_baseline = vol24 / 24 if vol24 else 0.0
    accel = (vol1 / hourly_baseline) if hourly_baseline else 0.0
    trend = min(100.0, accel * 40) if accel else 0.0
    if vol6 and vol24 and (vol6 / 6) > hourly_baseline:
        trend = min(100.0, trend + 15)

    # Turnover health: too low = dead, too high = churn/wash-trade suspicion.
    if turnover < 0.05:
        turnover_score = turnover / 0.05 * 40
    elif turnover <= 1.5:
        turnover_score = 40 + (turnover - 0.05) / 1.45 * 60
    elif turnover <= 4:
        turnover_score = 100 - (turnover - 1.5) / 2.5 * 50
    else:
        turnover_score = max(0.0, 50 - (turnover - 4) * 10)

    # Volatility: dispersion of window price changes; calmer scores higher.
    changes = [pool.price_change.get(k, 0.0) for k in ("m30", "h1", "h6", "h24")]
    dispersion = statistics.pstdev(changes) if len(changes) > 1 else abs(chg24)
    volatility_score = max(0.0, 100 - dispersion * 1.6 - max(0.0, abs(chg24) - 50) * 0.5)

    # Participation: unique-ish activity from 24h transactions.
    tx_total = pool.txns_h24.get("buys", 0) + pool.txns_h24.get("sells", 0)
    participation = min(100.0, math.log10(tx_total + 1) / 3 * 100) if tx_total else 0.0

    pool.components = {
        "liquidity": round(liquidity, 1),
        "volume_trend": round(trend, 1),
        "turnover_health": round(turnover_score, 1),
        "volatility": round(volatility_score, 1),
        "participation": round(participation, 1),
    }
    pool.score = round(
        0.30 * liquidity + 0.20 * trend + 0.20 * turnover_score
        + 0.15 * volatility_score + 0.15 * participation, 1)

    # --- Risk flags (each cites the number that triggered it) ---
    flags = []
    if pool.reserve_usd < 25_000:
        flags.append(f"Thin liquidity: ${pool.reserve_usd:,.0f} reserve — small trades move price a lot")
    age = pool.age_hours
    if age is not None and age < 24:
        flags.append(f"Brand-new pool: created {age:.1f}h ago — no track record")
    if abs(chg24) > 100:
        flags.append(f"Extreme 24h move: {chg24:+.1f}% — momentum can reverse violently")
    buys, sells = pool.txns_h24.get("buys", 0), pool.txns_h24.get("sells", 0)
    if buys + sells >= 50 and sells > buys * 1.5:
        flags.append(f"Sell pressure: {sells} sells vs {buys} buys in 24h")
    if tx_total and tx_total < 30:
        flags.append(f"Low participation: only {tx_total} transactions in 24h")
    if pool.reserve_usd and pool.fdv_usd / pool.reserve_usd > 50:
        flags.append(f"FDV/liquidity = {pool.fdv_usd / pool.reserve_usd:.0f}x — valuation far ahead of real depth")
    if turnover > 4:
        flags.append(f"Turnover {turnover:.1f}x liquidity in 24h — possible wash trading / churn")
    if pool.market_cap_usd is None:
        flags.append("Market cap not reported by CoinGecko for this pool")
    pool.flags = flags

    # --- Evidence trail: every claim links back to a payload field ---
    pool.evidence = [
        f"Liquidity (reserve_in_usd): ${pool.reserve_usd:,.0f}",
        f"24h volume (volume_usd.h24): ${vol24:,.0f}; turnover {turnover:.2f}x reserve",
        f"Volume acceleration: last 1h ${vol1:,.0f} vs 24h hourly average ${hourly_baseline:,.0f} ({accel:.2f}x)",
        f"Price change: 1h {pool.price_change.get('h1', 0):+.2f}%, 6h {pool.price_change.get('h6', 0):+.2f}%, 24h {chg24:+.2f}%",
        f"Transactions 24h: {buys} buys / {sells} sells",
        f"FDV: ${pool.fdv_usd:,.0f}" + (f"; market cap ${pool.market_cap_usd:,.0f}" if pool.market_cap_usd else "; market cap n/a"),
        f"Pool created: {pool.pool_created_at or 'unknown'} on {pool.dex}",
    ]
    return pool


def run_agent(pools, min_reserve=10_000, max_fdv=50_000_000, top_n=10, max_flags=99):
    kept = [p for p in pools if is_long_tail(p, min_reserve, max_fdv)]
    scored = [score_pool(p) for p in kept]
    scored = [p for p in scored if len(p.flags) <= max_flags]
    scored.sort(key=lambda p: p.score, reverse=True)
    return scored[:top_n], len(pools), len(kept)


def pool_to_dict(p: Pool, live: bool) -> dict:
    return {
        "symbol": p.base_symbol, "name": p.name, "dex": p.dex,
        "pool_address": p.pool_address, "base_address": p.base_address,
        "price_usd": p.price_usd, "reserve_usd": p.reserve_usd,
        "fdv_usd": p.fdv_usd, "market_cap_usd": p.market_cap_usd,
        "volume_h24": p.volume.get("h24", 0), "change_h24": p.price_change.get("h24", 0),
        "change_h1": p.price_change.get("h1", 0),
        "score": p.score, "components": p.components,
        "flags": p.flags, "evidence": p.evidence,
        "geckoterminal_url": f"https://www.geckoterminal.com/solana/pools/{p.pool_address}" if live else None,
        "solscan_url": f"https://solscan.io/token/{p.base_address}" if live else None,
    }


def build_report(ranked, scanned, kept, mode, params) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# LongTail Scout — Solana long-tail research memo",
        "",
        f"Generated {now} · mode: **{mode}** · scanned {scanned} pools, "
        f"{kept} passed long-tail filters, {len(ranked)} ranked below.",
        f"Filters: min liquidity ${params['min_reserve']:,.0f}, max FDV ${params['max_fdv']:,.0f}.",
        "",
        "> Research aid only — not financial advice. Scores rank data quality and",
        "> market structure, not future returns. Verify on-chain before any decision.",
        "",
    ]
    for i, p in enumerate(ranked, 1):
        lines += [f"## {i}. {p.base_symbol} — score {p.score}/100 ({p.name}, {p.dex})", ""]
        lines += [f"- {e}" for e in p.evidence]
        lines.append("- Score components: " + ", ".join(f"{k} {v}" for k, v in p.components.items()))
        if p.flags:
            lines.append("- ⚠️ Risk flags:")
            lines += [f"  - {f}" for f in p.flags]
        else:
            lines.append("- ✅ No risk flags triggered by current rules")
        lines.append("")
    lines += ["---", "Data by CoinGecko API (Solana onchain pools) in live mode; "
              "sample mode uses a synthetic, clearly-labelled demo dataset."]
    return "\n".join(lines)


# ---------------- data sources ----------------

def load_sample() -> dict:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


def fetch_live(api_key: str, plan: str = "demo") -> dict:
    """Fetch Solana trending + new pools from CoinGecko onchain API."""
    if not api_key:
        raise RuntimeError("No CoinGecko API key. Set COINGECKO_API_KEY in .env (see .env.example).")
    if plan == "pro":
        base, header = "https://pro-api.coingecko.com/api/v3", "x-cg-pro-api-key"
    else:
        base, header = "https://api.coingecko.com/api/v3", "x-cg-demo-api-key"
    merged, seen = [], set()
    included = []
    for feed in ("trending_pools", "new_pools"):
        url = f"{base}/onchain/networks/solana/{feed}?include=base_token,dex&page=1"
        req = urllib.request.Request(url, headers={header: api_key, "accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        for item in payload.get("data", []) or []:
            addr = (item.get("attributes") or {}).get("address")
            if addr and addr not in seen:
                seen.add(addr)
                merged.append(item)
        included += payload.get("included", []) or []
    return {"data": merged, "included": included}


def load_env(path: Path = ROOT / ".env") -> dict:
    env = dict(os.environ)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def main(argv=None):
    ap = argparse.ArgumentParser(description="LongTail Scout agent (CLI)")
    ap.add_argument("--live", action="store_true", help="use CoinGecko API (needs COINGECKO_API_KEY)")
    ap.add_argument("--min-liquidity", type=float, default=10_000)
    ap.add_argument("--max-fdv", type=float, default=50_000_000)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--out", help="write Markdown memo to this path")
    args = ap.parse_args(argv)

    if args.live:
        env = load_env()
        payload = fetch_live(env.get("COINGECKO_API_KEY", ""), env.get("COINGECKO_API_PLAN", "demo"))
        mode = "live (CoinGecko API, Solana onchain)"
    else:
        payload, mode = load_sample(), "sample (synthetic demo data)"
    ranked, scanned, kept = run_agent(
        normalize(payload), args.min_liquidity, args.max_fdv, args.top)
    report = build_report(ranked, scanned, kept, mode,
                          {"min_reserve": args.min_liquidity, "max_fdv": args.max_fdv})
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print(f"Wrote {args.out} ({len(ranked)} ranked of {scanned} scanned)")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
