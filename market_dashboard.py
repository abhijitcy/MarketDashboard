"""
Global Markets Terminal (Streamlit)

Install: pip install "streamlit>=1.52" "yfinance>=0.2.66" plotly pandas
Run:     streamlit run market_dashboard.py

Data: Yahoo Finance (yfinance, unofficial) and Google News RSS.
Quotes may be delayed or missing. Check provider terms before public hosting.
"""

import html
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Global Markets Terminal", page_icon="📈", layout="wide")

IST = ZoneInfo("Asia/Kolkata")
OUNCE_G = 31.1034768

# name: (Yahoo symbol, unit, group, exchange)
ASSETS = {
    "Sensex": ("^BSESN", "pts", "India", "IN"),
    "Nifty 50": ("^NSEI", "pts", "India", "IN"),
    "S&P 500": ("^GSPC", "pts", "US", "US"),
    "Nasdaq": ("^IXIC", "pts", "US", "US"),
    "Nikkei 225 (Tokyo)": ("^N225", "pts", "Asia & Europe", "JP"),
    "KOSPI (Korea)": ("^KS11", "pts", "Asia & Europe", "KR"),
    "SSE Composite": ("000001.SS", "pts", "Asia & Europe", "CN"),
    "Euro Stoxx 50": ("^STOXX50E", "pts", "Asia & Europe", "EU"),
    "NVIDIA": ("NVDA", "USD", "Tech & AI", "US"),
    "Anthropic": ("ANT", "USD", "Tech & AI", "US"),
    "Alphabet (Google)": ("GOOGL", "USD", "Tech & AI", "US"),
    "Microsoft": ("MSFT", "USD", "Tech & AI", "US"),
    "ASML": ("ASML", "USD", "Tech & AI", "US"),
    "Bitcoin": ("BTC-USD", "USD", "Crypto & Commodities", "24/7"),
    "Gold": ("GC=F", "USD/oz", "Crypto & Commodities", "FUT"),
    "Silver": ("SI=F", "USD/oz", "Crypto & Commodities", "FUT"),
    "Brent Crude": ("BZ=F", "USD/bbl", "Crypto & Commodities", "FUT"),
}

# exchange: (time zone, trading sessions). Holidays are not handled.
HOURS = {
    "IN": ("Asia/Kolkata", [(time(9, 15), time(15, 30))]),
    "US": ("America/New_York", [(time(9, 30), time(16, 0))]),
    "JP": ("Asia/Tokyo", [(time(9, 0), time(11, 30)), (time(12, 30), time(15, 30))]),
    "KR": ("Asia/Seoul", [(time(9, 0), time(15, 30))]),
    "CN": ("Asia/Shanghai", [(time(9, 30), time(11, 30)), (time(13, 0), time(15, 0))]),
    "EU": ("Europe/Berlin", [(time(9, 0), time(17, 30))]),
}

NEWS_TOPICS = {
    "Global markets": "stock market today",
    "India": "Sensex Nifty today",
    "AI & chips": "Nvidia OR Anthropic OR OpenAI OR ASML stock",
    "Central banks": "Federal Reserve OR RBI interest rates",
    "Oil, gold, crypto": "crude oil OR gold price OR bitcoin",
}

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Inter:wght@400;600;800&display=swap');
html, body, .stApp { font-family: 'Inter', sans-serif; }
.stApp { background: radial-gradient(circle at 10% 0%, #15254a 0, #070b14 45%); color: #e8eefc; }
[data-testid="stHeader"] { background: transparent; }
.hero { font-size: 2.4rem; font-weight: 800; letter-spacing: -.04em;
  background: linear-gradient(90deg,#5eead4,#60a5fa,#c084fc);
  -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.sub { color: #8b9bbd; font-size: .85rem; }
.tape { overflow: hidden; white-space: nowrap; border-block: 1px solid #ffffff14; padding: 9px 0; margin: 12px 0; }
.tape div { display: inline-block; animation: scroll 60s linear infinite; }
.tape span { margin-right: 34px; font-family: 'JetBrains Mono', monospace; font-size: .82rem; }
@keyframes scroll { from { transform: translateX(0) } to { transform: translateX(-50%) } }
.group { margin: 20px 0 10px; font-size: .75rem; letter-spacing: .18em; color: #7dd3fc; font-weight: 800; text-transform: uppercase; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 14px; }
.card { background: #ffffff0a; border: 1px solid #ffffff17; border-radius: 16px; padding: 16px;
  backdrop-filter: blur(12px); transition: .2s; }
.card:hover { transform: translateY(-3px); border-color: #60a5fa88; box-shadow: 0 10px 30px #0008; }
.row { display: flex; justify-content: space-between; gap: 8px; align-items: center; }
.name { font-weight: 600; font-size: .9rem; }
.badge { font-size: .62rem; padding: 2px 8px; border-radius: 20px; background: #ffffff12; color: #9fb0d0; }
.open { background: #10b98126; color: #34d399; }
.price { font-family: 'JetBrains Mono', monospace; font-size: 1.45rem; font-weight: 700; margin-top: 8px; }
.up { color: #34d399; } .down { color: #fb7185; }
.meta { color: #7f8fb0; font-size: .7rem; }
.news { display: block; text-decoration: none !important; margin-bottom: 10px; }
.news .name { color: #e8eefc; }
</style>
""", unsafe_allow_html=True)


# ---------------- Data ----------------
@st.cache_data(ttl=60, show_spinner=False)
def fetch_quote(symbol):
    try:
        ticker = yf.Ticker(symbol)
        intra = ticker.history(period="5d", interval="5m")["Close"].dropna()
        daily = ticker.history(period="1mo", interval="1d")["Close"].dropna()
        last = intra.index[-1]
        day = last.date()
        session = intra[[i.date() == day for i in intra.index]]
        prior = daily[[i.date() < day for i in daily.index]]
        price = float(intra.iloc[-1])
        pct = (price / float(prior.iloc[-1]) - 1) * 100 if not prior.empty else None
        return {"price": price, "pct": pct, "high": float(session.max()),
                "low": float(session.min()), "spark": session.tolist(), "time": last}
    except Exception:
        return None


def fetch_all():
    symbols = [a[0] for a in ASSETS.values()] + ["INR=X"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(zip(symbols, pool.map(fetch_quote, symbols)))


@st.cache_data(ttl=300, show_spinner=False)
def fetch_history(symbol, period):
    try:
        return yf.Ticker(symbol).history(period=period, interval="1d").dropna(subset=["Close"])
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=300, show_spinner=False)
def fetch_news(query):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f"{query} when:1d", "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as res:
            root = ET.fromstring(res.read())
        items = [{"title": i.findtext("title", ""), "link": i.findtext("link", ""),
                  "source": i.findtext("source", ""),
                  "time": parsedate_to_datetime(i.findtext("pubDate")).astimezone(IST)}
                 for i in root.findall("./channel/item")]
        return sorted(items, key=lambda x: x["time"], reverse=True)[:12]
    except Exception:
        return []


# ---------------- UI helpers ----------------
def safe(text):
    return html.escape(text).replace("$", "&#36;")


def status(exchange):
    if exchange == "24/7":
        return "24/7", True
    if exchange == "FUT":
        return "FUTURES", False
    zone, sessions = HOURS[exchange]
    now = datetime.now(ZoneInfo(zone))
    is_open = now.weekday() < 5 and any(a <= now.time() < b for a, b in sessions)
    return ("● OPEN", True) if is_open else ("CLOSED", False)


def sparkline(values, color):
    if len(values) < 2:
        return ""
    lo, span = min(values), (max(values) - min(values)) or 1
    pts = " ".join(f"{i / (len(values) - 1) * 200:.1f},{42 - (v - lo) / span * 38:.1f}"
                   for i, v in enumerate(values))
    return (f'<svg viewBox="0 0 200 46" width="100%" height="46" preserveAspectRatio="none">'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"/></svg>')


def card(name, q):
    symbol, unit, _, exchange = ASSETS[name]
    label, is_open = status(exchange)
    head = (f'<div class="row"><span class="name">{safe(name)}</span>'
            f'<span class="badge {"open" if is_open else ""}">{label}</span></div>')
    if q is None:
        return f'<div class="card">{head}<div class="price">N/A</div><div class="meta">No data from provider</div></div>'
    pct = q["pct"]
    up = pct is None or pct >= 0
    change = "—" if pct is None else f'{"▲" if up else "▼"} {abs(pct):.2f}%'
    ts = q["time"].tz_convert(IST)
    return (f'<div class="card">{head}<div class="price">{q["price"]:,.2f}</div>'
            f'<div class="row"><span class="{"up" if up else "down"}">{change}</span><span class="meta">{unit}</span></div>'
            f'{sparkline(q["spark"], "#34d399" if up else "#fb7185")}'
            f'<div class="row meta"><span>L {q["low"]:,.2f}</span><span>H {q["high"]:,.2f}</span></div>'
            f'<div class="meta">{symbol} · {ts:%d %b %H:%M} IST</div></div>')


OPENAI_CARD = ('<div class="card"><div class="row"><span class="name">OpenAI</span>'
               '<span class="badge">PRIVATE</span></div><div class="price">Not listed</div>'
               '<div class="meta">No public share price. See AI news in the News tab.</div></div>')


# ---------------- Page ----------------
st.markdown('<div class="hero">Global Markets Terminal</div>'
            '<div class="sub">Indices · AI & Tech · Crypto · Commodities · News</div>',
            unsafe_allow_html=True)

with st.sidebar:
    st.header("Settings")
    refresh = st.select_slider("Refresh (seconds)", [30, 60, 120, 300], value=60)
    st.caption("Data may be delayed. Not investment advice.")


@st.fragment(run_every=refresh)
def dashboard():
    quotes = fetch_all()
    live = {n: quotes[a[0]] for n, a in ASSETS.items()
            if quotes[a[0]] and quotes[a[0]]["pct"] is not None}

    tape = "".join(
        f'<span>{safe(n)} {q["price"]:,.2f} <b class="{"up" if q["pct"] >= 0 else "down"}">{q["pct"]:+.2f}%</b></span>'
        for n, q in live.items())
    st.markdown(f'<div class="tape"><div>{tape}{tape}</div></div>', unsafe_allow_html=True)
    st.caption(f"Updated {datetime.now(IST):%d %b %Y, %H:%M:%S} IST")

    if live:
        best = max(live, key=lambda n: live[n]["pct"])
        worst = min(live, key=lambda n: live[n]["pct"])
        advancing = sum(q["pct"] >= 0 for q in live.values())
        a, b, c = st.columns(3)
        a.metric("Top gainer", best, f'{live[best]["pct"]:+.2f}%')
        b.metric("Top loser", worst, f'{live[worst]["pct"]:+.2f}%')
        c.metric("Advancing", f"{advancing} / {len(live)}")

    overview, charts, news, table = st.tabs(["📊 Overview", "📈 Charts", "📰 News", "📋 Table"])

    with overview:
        for group in dict.fromkeys(a[2] for a in ASSETS.values()):
            cards = "".join(card(n, quotes[a[0]]) for n, a in ASSETS.items() if a[2] == group)
            if group == "Tech & AI":
                cards += OPENAI_CARD
            st.markdown(f'<div class="group">{group}</div><div class="grid">{cards}</div>',
                        unsafe_allow_html=True)
        gold, silver, fx = quotes["GC=F"], quotes["SI=F"], quotes["INR=X"]
        if gold and silver and fx:
            st.markdown('<div class="group">Indicative INR (excludes duty, GST, premiums)</div>',
                        unsafe_allow_html=True)
            a, b, c = st.columns(3)
            a.metric("USD / INR", f'₹{fx["price"]:,.2f}')
            b.metric("Gold, 10 g", f'₹{gold["price"] * fx["price"] / OUNCE_G * 10:,.0f}')
            c.metric("Silver, 1 kg", f'₹{silver["price"] * fx["price"] / OUNCE_G * 1000:,.0f}')

    with charts:
        left, right = st.columns([2, 1])
        name = left.selectbox("Instrument", list(ASSETS))
        period = right.selectbox("Period", ["1mo", "3mo", "6mo", "1y", "2y"], index=2)
        data = fetch_history(ASSETS[name][0], period)
        if data.empty:
            st.info("Chart data unavailable.")
        else:
            fig = go.Figure(go.Candlestick(
                x=data.index, open=data["Open"], high=data["High"], low=data["Low"], close=data["Close"],
                increasing_line_color="#34d399", decreasing_line_color="#fb7185", name=name))
            for days, color in ((20, "#60a5fa"), (50, "#c084fc")):
                if len(data) >= days:
                    fig.add_scatter(x=data.index, y=data["Close"].rolling(days).mean(),
                                    line=dict(color=color, width=1.5), name=f"MA {days}")
            fig.update_layout(height=460, template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)",
                              plot_bgcolor="rgba(0,0,0,0)", xaxis_rangeslider_visible=False,
                              margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h"))
            st.plotly_chart(fig, width="stretch")

    with news:
        topic = st.radio("Topic", list(NEWS_TOPICS), horizontal=True)
        items = fetch_news(NEWS_TOPICS[topic])
        if not items:
            st.info("News unavailable right now.")
        for item in items:
            st.markdown(
                f'<a class="news card" href="{html.escape(item["link"])}" target="_blank">'
                f'<div class="name">{safe(item["title"])}</div>'
                f'<div class="meta">{safe(item["source"])} · {item["time"]:%d %b %H:%M} IST</div></a>',
                unsafe_allow_html=True)

    with table:
        rows = [{"Instrument": n, "Last": q["price"], "Change %": q["pct"],
                 "Low": q["low"], "High": q["high"], "Unit": ASSETS[n][1]}
                for n, a in ASSETS.items() if (q := quotes[a[0]])]
        if rows:
            fmt = st.column_config.NumberColumn(format="%.2f")
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True,
                         column_config={"Last": fmt, "Low": fmt, "High": fmt,
                                        "Change %": st.column_config.NumberColumn(format="%+.2f%%")})


dashboard()
