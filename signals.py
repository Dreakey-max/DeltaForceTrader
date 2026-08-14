"""信号引擎：滚动分位数 + 买卖窗口 + 税后收益率。"""
import statistics
from datetime import datetime

import db
from config import BUY_PERCENTILE, SELL_PERCENTILE, FEE_RATE, MIN_GROSS_MARGIN


def percentile(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def analyze_item(conn, item, window_hours=24):
    """返回该弹种的信号字典。"""
    hist = db.history(conn, item, window_hours)
    prices = [int(p) for _, p in hist]
    latest_row = db.latest(conn, item)
    if not latest_row:
        return None
    ts, price = latest_row
    price = int(price)
    p25 = percentile(prices, BUY_PERCENTILE)
    p80 = percentile(prices, SELL_PERCENTILE)
    hour = datetime.now().hour
    in_restock = any(a <= hour < b for a, b in [(0, 2), (5, 6), (17, 19)])
    # 税后收益：若以 P25 买入、以当前价（或挂单价≈最低价-1档）卖出
    sell_price = price  # 近似：当前最低价
    gross = sell_price / p25 - 1 if p25 else None
    taxed = (sell_price * (1 - FEE_RATE)) / p25 - 1 if p25 else None
    signal = "HOLD"
    if p25 and price <= p25 * (1 + 0.02) and in_restock:
        signal = "BUY"
    if gross is not None and gross >= MIN_GROSS_MARGIN:
        signal = "SELL" if signal != "BUY" else "BUY+SELL"
    return {
        "item": item,
        "ts": ts,
        "price": price,
        "p25": p25,
        "p80": p80,
        "n": len(prices),
        "hour": hour,
        "in_restock": in_restock,
        "gross_margin": gross,
        "taxed_return": taxed,
        "signal": signal,
    }


def run(db_path, bullets, window_hours=24):
    conn = db.connect(db_path)
    out = []
    for item in bullets:
        r = analyze_item(conn, item, window_hours)
        if r:
            out.append(r)
    conn.close()
    return out
