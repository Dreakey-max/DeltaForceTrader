"""用本地已有的 kkrb 数据快照（JSON/CSV）初始化价格库，供离线测试/演示。"""
import argparse
import csv
import io
import json
import os
import time

import db
from data_source import ammo_pl_to_rows


def seed_from_json(conn, path):
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    rows = ammo_pl_to_rows(payload)
    db.upsert_prices(conn, rows)
    return len(rows)


def seed_from_csv(conn, path):
    """官网导出的子弹盈亏 CSV：当前价 + 昨低/昨高作为样本。"""
    text = open(path, encoding="utf-8-sig").read()
    reader = csv.reader(io.StringIO(text))
    next(reader, None)
    rows = []
    today = time.strftime("%Y-%m-%d")
    yesterday = "2026-08-09"  # CSV 导出日的前一天，粗略用当前快照时间
    for r in reader:
        if len(r) < 9 or not r[1]:
            continue
        name = r[1]

        def num(s):
            try:
                return int(s.replace(",", "").strip())
            except Exception:
                return None

        cur, low, high = num(r[2]), num(r[3]), num(r[4])
        if cur:
            rows.append((name, today + "T" + time.strftime("%H:%M:%S"), cur, "csv"))
        if low:
            rows.append((name, yesterday + "T00:00:00", low, "csv"))
        if high:
            rows.append((name, yesterday + "T23:59:00", high, "csv"))
    db.upsert_prices(conn, rows)
    return len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="prices.db")
    ap.add_argument("--json", default=r"C:\Users\27716\Documents\Codex\2026-08-08\w-y\work\kkrb_ammo_pl.json")
    ap.add_argument("--csv", default=r"C:\Users\27716\Documents\Codex\2026-08-08\w-y\work\ammo_pl_user.csv")
    args = ap.parse_args()
    conn = db.connect(args.db)
    n = 0
    if os.path.exists(args.json):
        n += seed_from_json(conn, args.json)
    if os.path.exists(args.csv):
        n += seed_from_csv(conn, args.csv)
    conn.close()
    print(f"seed 完成，共写入 {n} 条价格记录")


if __name__ == "__main__":
    main()
