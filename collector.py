"""定时采集：kkrb API → SQLite。"""
import argparse
import logging
import time

import config
import db
from data_source import KKRB, ammo_pl_to_rows

logging.basicConfig(
    filename="collector.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    encoding="utf-8",
)


def _norm(s):
    """归一化弹种名（小写 + 去空白/标点），用于目录比对。"""
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def collect_once(db_path):
    client = KKRB()
    pl = client.fetch("ammo_pl")
    rows = ammo_pl_to_rows(pl)
    conn = db.connect(db_path)
    # 新弹种检测：本次拉到、历史库里没有、且不在 config.BULLETS 目录
    names = sorted({r[0] for r in rows})
    old_names = set(db.all_items(conn))
    catalog_norms = {_norm(k) for k in config.BULLETS}
    new_items = [n for n in names if n not in old_names and _norm(n) not in catalog_norms]
    if new_items:
        msg = f"检测到 kkrb 新弹种（不在目录/历史库）: {new_items}"
        print(msg, flush=True)
        logging.info(msg)
    db.upsert_prices(conn, rows)
    conn.close()
    return len(rows)


def run(db_path, loop=False, interval=3600):
    while True:
        try:
            n = collect_once(db_path)
            msg = f"入库 {n} 条"
            print(msg)
            logging.info(msg)
        except Exception as e:
            msg = f"采集失败: {e}"
            print(msg)
            logging.error(msg)
        if not loop:
            break
        time.sleep(interval)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="prices.db")
    ap.add_argument("--loop", action="store_true", help="循环采集（默认 1 小时一次）")
    ap.add_argument("--interval", type=int, default=3600)
    args = ap.parse_args()
    run(args.db, args.loop, args.interval)


if __name__ == "__main__":
    main()
