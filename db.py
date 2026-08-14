"""SQLite 价格库。"""
import sqlite3
import os
from datetime import datetime, timedelta


def connect(path: str):
    conn = sqlite3.connect(path)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS prices (
            item    TEXT NOT NULL,
            ts      TEXT NOT NULL,
            price   INTEGER NOT NULL,
            source  TEXT NOT NULL DEFAULT 'kkrb',
            PRIMARY KEY (item, ts)
        )"""
    )
    conn.commit()
    return conn


def upsert_prices(conn, rows):
    """rows: list of (item, ts, price, source)"""
    conn.executemany(
        "INSERT OR REPLACE INTO prices(item, ts, price, source) VALUES (?,?,?,?)",
        rows,
    )
    conn.commit()


def history(conn, item, hours=24):
    """按真实时间窗口取最近 hours 小时的价格序列（升序）。"""
    cutoff = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
    cur = conn.execute(
        "SELECT ts, price FROM prices WHERE item=? AND ts >= ? ORDER BY ts ASC",
        (item, cutoff),
    )
    return list(cur.fetchall())


def latest(conn, item):
    cur = conn.execute(
        "SELECT ts, price FROM prices WHERE item=? ORDER BY ts DESC LIMIT 1", (item,)
    )
    return cur.fetchone()


def newest_ts(conn):
    """库里最新一条价格的时间戳（用于判断数据新鲜度）。"""
    cur = conn.execute("SELECT MAX(ts) FROM prices")
    row = cur.fetchone()
    return row[0] if row else None


def all_items(conn):
    cur = conn.execute("SELECT DISTINCT item FROM prices")
    return [r[0] for r in cur.fetchall()]
