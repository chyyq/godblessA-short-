#!/usr/bin/env python3
"""
Generate daily US short-term trading signals for a static GitHub Pages site.

Data sources:
- Yahoo Finance chart endpoint for daily OHLCV.
- Yahoo Finance ticker RSS and CNBC market RSS for market/news context.

The script intentionally uses only the Python standard library so GitHub Actions
can run it without dependency installation.
"""

from __future__ import annotations

import json
import math
import os
import re
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "data" / "signals.json"
TICKERS = ["NVDA", "SOXL", "TQQQ", "TSLA"]
MARKET_TICKER = "QQQ"
CAPITAL = 780
MAX_TRADE = 300
MIN_TRADE = 150
MAX_POSITIONS = 2
DATA_SOURCES: dict[str, dict[str, str]] = {}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
)

NEGATIVE_NEWS_RE = re.compile(
    r"\b(recall|probe|investigation|lawsuit|fraud|downgrade|miss|plunge|crash|"
    r"ban|cut guidance|sec|doj|criminal|bankruptcy|delivery miss)\b",
    re.IGNORECASE,
)


@dataclass
class Bar:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: int


def fetch_json(url: str, timeout: int = 20) -> Any:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch JSON: {url} ({last_error})")


def fetch_text(url: str, timeout: int = 20) -> str:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            with urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except (HTTPError, URLError, TimeoutError) as exc:
            last_error = exc
            time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch text: {url} ({last_error})")


def as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def fetch_bars(ticker: str) -> list[Bar]:
    try:
        bars = fetch_yahoo_bars(ticker)
        DATA_SOURCES[ticker] = {
            "name": "Yahoo Finance daily OHLCV",
            "url": f"https://finance.yahoo.com/quote/{ticker}",
        }
        return bars
    except Exception as yahoo_error:
        print(f"Yahoo Finance chart fallback for {ticker}: {yahoo_error}", file=sys.stderr)
        bars = fetch_nasdaq_bars(ticker)
        DATA_SOURCES[ticker] = {
            "name": "Nasdaq historical OHLCV fallback",
            "url": f"https://www.nasdaq.com/market-activity/{nasdaq_path(ticker)}",
        }
        return bars


def fetch_yahoo_bars(ticker: str) -> list[Bar]:
    symbol = quote(ticker)
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
        "?range=6mo&interval=1d&includePrePost=false&events=history"
    )
    payload = fetch_json(url)
    result = payload.get("chart", {}).get("result", [])
    if not result:
        raise RuntimeError(f"No chart data returned for {ticker}")

    data = result[0]
    timestamps = data.get("timestamp") or []
    quote_data = (data.get("indicators", {}).get("quote") or [{}])[0]
    opens = quote_data.get("open") or []
    highs = quote_data.get("high") or []
    lows = quote_data.get("low") or []
    closes = quote_data.get("close") or []
    volumes = quote_data.get("volume") or []

    bars: list[Bar] = []
    for idx, ts in enumerate(timestamps):
        close = as_float(closes[idx] if idx < len(closes) else None)
        open_ = as_float(opens[idx] if idx < len(opens) else None)
        high = as_float(highs[idx] if idx < len(highs) else None)
        low = as_float(lows[idx] if idx < len(lows) else None)
        if close is None or open_ is None or high is None or low is None:
            continue
        volume = volumes[idx] if idx < len(volumes) and volumes[idx] else 0
        bars.append(
            Bar(
                date=datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d"),
                open=round(open_, 4),
                high=round(high, 4),
                low=round(low, 4),
                close=round(close, 4),
                volume=int(volume),
            )
        )
    if len(bars) < 25:
        raise RuntimeError(f"Not enough daily bars for {ticker}: {len(bars)}")
    return bars


def nasdaq_asset_class(ticker: str) -> str:
    return "etf" if ticker in {"QQQ", "SOXL", "TQQQ"} else "stocks"


def nasdaq_path(ticker: str) -> str:
    asset = "etf" if nasdaq_asset_class(ticker) == "etf" else "stocks"
    return f"{asset}/{ticker.lower()}"


def clean_nasdaq_number(value: str) -> float:
    return float(value.replace("$", "").replace(",", "").strip())


def fetch_nasdaq_bars(ticker: str) -> list[Bar]:
    end = datetime.now(timezone.utc).date()
    start = end.replace(year=end.year - 1)
    url = (
        f"https://api.nasdaq.com/api/quote/{quote(ticker)}/historical"
        f"?assetclass={nasdaq_asset_class(ticker)}"
        f"&fromdate={start.isoformat()}&todate={end.isoformat()}&limit=999"
    )
    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Referer": "https://www.nasdaq.com/",
        },
    )
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(req, timeout=20) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            rows = payload.get("data", {}).get("tradesTable", {}).get("rows") or []
            bars: list[Bar] = []
            for row in reversed(rows):
                raw_values = [row.get(key, "") for key in ("open", "high", "low", "close", "volume")]
                if any(str(value).strip().upper() in {"", "N/A", "N/D"} for value in raw_values):
                    continue
                date = datetime.strptime(row["date"], "%m/%d/%Y").strftime("%Y-%m-%d")
                bars.append(
                    Bar(
                        date=date,
                        open=round(clean_nasdaq_number(row["open"]), 4),
                        high=round(clean_nasdaq_number(row["high"]), 4),
                        low=round(clean_nasdaq_number(row["low"]), 4),
                        close=round(clean_nasdaq_number(row["close"]), 4),
                        volume=int(clean_nasdaq_number(row["volume"])),
                    )
                )
            if len(bars) >= 25:
                return bars[-140:]
            raise RuntimeError(f"Not enough Nasdaq daily bars for {ticker}: {len(bars)}")
        except Exception as exc:
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch Nasdaq historical data for {ticker}: {last_error}")


def sma(values: list[float], window: int) -> float:
    if len(values) < window:
        return statistics.fmean(values)
    return statistics.fmean(values[-window:])


def rsi(values: list[float], period: int = 14) -> float:
    if len(values) <= period:
        return 50.0
    deltas = [values[i] - values[i - 1] for i in range(1, len(values))]
    recent = deltas[-period:]
    gains = [max(delta, 0) for delta in recent]
    losses = [abs(min(delta, 0)) for delta in recent]
    avg_gain = statistics.fmean(gains)
    avg_loss = statistics.fmean(losses)
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def pct_change(current: float, previous: float) -> float:
    if previous == 0:
        return 0
    return (current - previous) / previous * 100


def get_metrics(bars: list[Bar]) -> dict[str, Any]:
    closes = [bar.close for bar in bars]
    volumes = [bar.volume for bar in bars]
    latest = bars[-1]
    previous = bars[-2]
    return {
        "date": latest.date,
        "open": latest.open,
        "high": latest.high,
        "low": latest.low,
        "close": latest.close,
        "previous_close": previous.close,
        "daily_return": pct_change(latest.close, previous.close),
        "ma5": sma(closes, 5),
        "ma20": sma(closes, 20),
        "rsi14": rsi(closes, 14),
        "volume": latest.volume,
        "volume_ma20": sma(volumes, 20),
    }


def money(value: float) -> float:
    return round(value + 1e-9, 2)


def pct(value: float) -> float:
    return round(value + 1e-9, 2)


def fetch_rss_items(url: str, source: str, limit: int = 8) -> list[dict[str, Any]]:
    try:
        text = fetch_text(url)
        root = ET.fromstring(text)
    except Exception:
        return []

    items: list[dict[str, Any]] = []
    for item in root.findall(".//item")[:limit]:
        title = unescape((item.findtext("title") or "").strip())
        link = (item.findtext("link") or "").strip()
        published_raw = (item.findtext("pubDate") or "").strip()
        published = published_raw
        if published_raw:
            try:
                published = parsedate_to_datetime(published_raw).astimezone(timezone.utc).isoformat()
            except Exception:
                pass
        if title:
            items.append(
                {
                    "title": title,
                    "source": source,
                    "url": link,
                    "published_at": published,
                    "negative_flag": bool(NEGATIVE_NEWS_RE.search(title)),
                }
            )
    return items


def fetch_news(tickers: list[str]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    news: list[dict[str, Any]] = []
    for ticker in tickers:
        url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
        for item in fetch_rss_items(url, f"Yahoo Finance - {ticker}", 5):
            key = item["title"].lower()
            if key not in seen:
                item["tickers"] = [ticker]
                news.append(item)
                seen.add(key)

    cnbc_url = "https://www.cnbc.com/id/100003114/device/rss/rss.html"
    for item in fetch_rss_items(cnbc_url, "CNBC Markets", 8):
        key = item["title"].lower()
        if key not in seen:
            item["tickers"] = []
            news.append(item)
            seen.add(key)
    return news[:24]


def negative_news_for(ticker: str, news: list[dict[str, Any]]) -> bool:
    for item in news:
        title = item.get("title", "")
        tickers = item.get("tickers", [])
        if ticker in tickers and NEGATIVE_NEWS_RE.search(title):
            return True
    return False


def position_size(score: int, rsi_value: float, disabled: bool) -> int:
    if disabled or score < 65:
        return 0
    if score >= 90 or rsi_value < 40:
        return MAX_TRADE
    if score >= 75:
        return 200
    return MIN_TRADE


def build_signal(
    ticker: str,
    metrics: dict[str, Any],
    qqq: dict[str, Any],
    nvda: dict[str, Any],
    news: list[dict[str, Any]],
) -> dict[str, Any]:
    close = metrics["close"]
    ma5 = metrics["ma5"]
    ma20 = metrics["ma20"]
    rsi_value = metrics["rsi14"]
    daily_return = metrics["daily_return"]
    qqq_up = qqq["close"] > qqq["ma20"]
    qqq_down = not qqq_up
    trend = "UP" if close > ma20 else "DOWN"
    disabled_by_market = ticker in {"SOXL", "TQQQ"} and qqq_down

    signal = "HOLD"
    score = 50
    reasons: list[str] = []
    risk_notes: list[str] = []
    stop_loss = close * 0.95
    take_profit = [close * 1.08, close * 1.15]
    entry = close
    holding_days = "1-15 trading days"

    if ticker == "NVDA":
        conditions = [
            close <= ma5,
            40 <= rsi_value <= 60,
            qqq_up,
        ]
        score = 45 + sum(conditions) * 18
        entry = min(close, ma5)
        stop_loss = ma20 * 0.97
        take_profit = [close * 1.08, close * 1.15]
        reasons = [
            "Close is near or below MA5 pullback zone" if conditions[0] else "Close is not yet at MA5 pullback zone",
            "RSI14 is in the 40-60 trend-pullback band" if conditions[1] else "RSI14 is outside the 40-60 band",
            "QQQ trend filter is UP" if conditions[2] else "QQQ trend filter is DOWN",
        ]
        if all(conditions):
            signal = "BUY"
        if rsi_value > 75 or close > ma5 * 1.08:
            signal = "SELL"
            score = max(score, 82)
            risk_notes.append("NVDA is extended by RSI or MA5 distance.")
        if close < ma20 * 0.97:
            signal = "STOP"
            score = max(score, 90)

    elif ticker == "SOXL":
        nvda_ok = nvda["close"] >= nvda["ma20"] * 0.97
        spike_down = daily_return <= -3 or qqq["daily_return"] <= -3
        conditions = [spike_down, rsi_value < 35, nvda_ok, not disabled_by_market]
        score = 35 + sum(conditions) * 17
        entry = close
        stop_loss = close * 0.95
        take_profit = [close * 1.08, close * 1.12]
        reasons = [
            "SOXL/QQQ has a one-day volatility drop over 3%" if spike_down else "No >3% one-day volatility drop",
            "RSI14 is below 35" if rsi_value < 35 else "RSI14 is not below 35",
            "NVDA is not breaking below MA20" if nvda_ok else "NVDA is breaking below MA20 filter",
            "QQQ market filter allows SOXL" if not disabled_by_market else "QQQ downtrend disables SOXL",
        ]
        if all(conditions):
            signal = "BUY"
        if rsi_value > 70:
            signal = "SELL"
            score = max(score, 82)

    elif ticker == "TQQQ":
        qqq_rsi = qqq["rsi14"]
        conditions = [qqq_up, qqq_rsi > 50, not disabled_by_market]
        score = 40 + sum(conditions) * 20
        entry = close
        stop_loss = close * 0.95
        take_profit = [close * 1.08, close * 1.13]
        reasons = [
            "QQQ close is above MA20" if qqq_up else "QQQ close is below MA20",
            "QQQ RSI14 is above 50" if qqq_rsi > 50 else "QQQ RSI14 is not above 50",
            "QQQ market filter allows TQQQ" if not disabled_by_market else "QQQ downtrend disables TQQQ",
        ]
        if all(conditions):
            signal = "BUY"
        if qqq_down or qqq_rsi > 80:
            signal = "SELL"
            score = max(score, 84)

    elif ticker == "TSLA":
        bad_news = negative_news_for("TSLA", news)
        conditions = [daily_return <= -5, not bad_news, rsi_value < 40]
        score = 42 + sum(conditions) * 18
        entry = close
        stop_loss = close * 0.95
        take_profit = [close * 1.10, close * 1.15]
        reasons = [
            "Daily drop is at least 5%" if daily_return <= -5 else "Daily drop is less than 5%",
            "No fundamental negative news flag detected" if not bad_news else "Negative fundamental news flag detected",
            "RSI14 is below 40" if rsi_value < 40 else "RSI14 is not below 40",
        ]
        if all(conditions):
            signal = "BUY"
        if rsi_value > 70:
            signal = "SELL"
            score = max(score, 82)

    if disabled_by_market:
        signal = "HOLD"
        risk_notes.append("QQQ is below MA20, so leveraged ETF trades are disabled.")

    if rsi_value > 70:
        risk_notes.append("RSI14 is overbought.")
    if rsi_value < 30:
        risk_notes.append("RSI14 is oversold; only valid with a trend/reversal setup.")
    if metrics["volume"] > metrics["volume_ma20"] * 1.5:
        risk_notes.append("Volume is above 1.5x the 20-day average.")

    normalized_score = max(0, min(99, round(score)))
    return {
        "ticker": ticker,
        "date": metrics["date"],
        "price": money(close),
        "open": money(metrics["open"]),
        "high": money(metrics["high"]),
        "low": money(metrics["low"]),
        "daily_return_pct": pct(daily_return),
        "ma5": money(ma5),
        "ma20": money(ma20),
        "rsi": pct(rsi_value),
        "volume": metrics["volume"],
        "volume_ma20": round(metrics["volume_ma20"]),
        "trend": trend,
        "signal": signal,
        "score": normalized_score,
        "entry_price": money(entry),
        "entry_time_estimate": "Next regular session open or intraday retest of entry zone",
        "take_profit": [money(value) for value in take_profit],
        "take_profit_time_estimate": "1-5 trading days for first target, 5-15 trading days for stretch target",
        "stop_loss": money(stop_loss),
        "stop_loss_time_estimate": "Any daily close below the stop-loss level",
        "position_suggestion_usd": position_size(normalized_score, rsi_value, disabled_by_market)
        if signal == "BUY"
        else 0,
        "holding_window": holding_days,
        "reasons": reasons,
        "risk_notes": risk_notes,
        "source_name": metrics.get("source_name", "Yahoo Finance daily OHLCV"),
        "source_url": metrics.get("source_url", f"https://finance.yahoo.com/quote/{ticker}"),
    }


def default_payload(error: str) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "generated_at": now,
        "market_date": now[:10],
        "status": "fallback",
        "error": error,
        "capital": CAPITAL,
        "max_trade_usd": MAX_TRADE,
        "max_positions": MAX_POSITIONS,
        "market": {
            "ticker": MARKET_TICKER,
            "trend": "UNKNOWN",
            "price": None,
            "ma20": None,
            "rsi": None,
            "source_url": "https://finance.yahoo.com/quote/QQQ",
        },
        "best_strategy": None,
        "signals": [],
        "news": [],
        "sources": [
            {"name": "Yahoo Finance", "url": "https://finance.yahoo.com/"},
            {"name": "Nasdaq", "url": "https://www.nasdaq.com/market-activity"},
            {"name": "CNBC Markets", "url": "https://www.cnbc.com/markets/"},
        ],
        "rules": rules_payload(),
    }


def rules_payload() -> dict[str, Any]:
    return {
        "tickers": TICKERS,
        "market_filter": "QQQ Close > MA20 enables trend and leveraged ETF trades; QQQ below MA20 disables SOXL/TQQQ.",
        "capital": CAPITAL,
        "max_trade_usd": MAX_TRADE,
        "max_positions": MAX_POSITIONS,
        "loss_rule": "Stop trading after 3 consecutive losses.",
        "take_profit": "Take profit at +8% to +15% according to ticker setup.",
        "source_note": "Signals are generated from daily OHLCV data and public market news; they are decision support, not investment advice.",
    }


def main() -> int:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        tickers = [MARKET_TICKER] + TICKERS
        bars_by_ticker = {ticker: fetch_bars(ticker) for ticker in tickers}
        metrics_by_ticker = {ticker: get_metrics(bars) for ticker, bars in bars_by_ticker.items()}
        for ticker, metrics in metrics_by_ticker.items():
            source = DATA_SOURCES.get(ticker, {})
            metrics["source_name"] = source.get("name", "Yahoo Finance daily OHLCV")
            metrics["source_url"] = source.get("url", f"https://finance.yahoo.com/quote/{ticker}")
        news = fetch_news(TICKERS)

        qqq = metrics_by_ticker[MARKET_TICKER]
        nvda = metrics_by_ticker["NVDA"]
        qqq_trend = "UP" if qqq["close"] > qqq["ma20"] else "DOWN"

        signals = [
            build_signal(ticker, metrics_by_ticker[ticker], qqq, nvda, news)
            for ticker in TICKERS
        ]
        buy_candidates = [item for item in signals if item["signal"] == "BUY"]
        best_strategy = max(buy_candidates, key=lambda item: item["score"], default=None)

        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "market_date": max(item["date"] for item in signals),
            "status": "ok",
            "capital": CAPITAL,
            "max_trade_usd": MAX_TRADE,
            "max_positions": MAX_POSITIONS,
            "market": {
                "ticker": MARKET_TICKER,
                "trend": qqq_trend,
                "price": money(qqq["close"]),
                "daily_return_pct": pct(qqq["daily_return"]),
                "ma20": money(qqq["ma20"]),
                "rsi": pct(qqq["rsi14"]),
                "source_name": qqq.get("source_name", "Yahoo Finance daily OHLCV"),
                "source_url": qqq.get("source_url", "https://finance.yahoo.com/quote/QQQ"),
            },
            "best_strategy": best_strategy,
            "signals": signals,
            "news": news,
            "sources": [
                {"name": "Yahoo Finance daily OHLCV", "url": "https://finance.yahoo.com/"},
                {"name": "Nasdaq historical OHLCV fallback", "url": "https://www.nasdaq.com/market-activity"},
                {"name": "Yahoo Finance RSS", "url": "https://feeds.finance.yahoo.com/"},
                {"name": "CNBC Markets RSS", "url": "https://www.cnbc.com/markets/"},
            ],
            "rules": rules_payload(),
        }
    except Exception as exc:
        existing = None
        if OUTPUT_PATH.exists():
            try:
                existing = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
            except Exception:
                existing = None
        payload = existing or default_payload(str(exc))
        payload["status"] = "fallback"
        payload["error"] = str(exc)
        payload["generated_at"] = datetime.now(timezone.utc).isoformat()
        print(f"WARNING: {exc}", file=sys.stderr)

    OUTPUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
