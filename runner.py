"""运行器：信号 → 风控 → 执行。

模式：
  plan  只输出决策（不碰屏幕）
  dry   在游戏内完整走一遍流程，只打印不点击（实机演练）
  live  真实点击下单（封号风险自负）
"""
import time
from datetime import datetime

import db
import collector
import signals as signals_mod
from config import BULLETS, FEE_RATE
from execution import input_ctrl
from execution.buy_bot import BuyBot
from execution.sell_bot import SellBot
from risk import RiskManager


BUY_QTY = 200          # 每次买入数量（游戏上限）
SELL_QTY = 200         # 每次卖出数量


def _decision(rows, side):
    """根据信号生成动作列表。"""
    actions = []
    for r in rows:
        sig = r["signal"]
        if side == "buy" and "BUY" in sig:
            actions.append(("buy", r))
        elif side == "sell" and "SELL" in sig:
            actions.append(("sell", r))
        elif side in (None, "auto"):
            if "BUY" in sig:
                actions.append(("buy", r))
            if "SELL" in sig:
                actions.append(("sell", r))
    return actions


def run_once(db_path, mode="plan", item=None, side=None, window=24, until="done", force=False, refresh=True):
    if refresh:
        try:
            conn = db.connect(db_path)
            newest = db.newest_ts(conn)
            conn.close()
            fresh = False
            if newest:
                try:
                    age = (datetime.now() - datetime.fromisoformat(newest)).total_seconds()
                    fresh = age < 30 * 60
                except ValueError:
                    fresh = False
            if fresh:
                print(f"[refresh] 数据已是最新（{newest}），<30 分钟，跳过拉取", flush=True)
            else:
                n = collector.collect_once(db_path)
                print(f"[refresh] 已拉取 kkrb 最新价入库 {n} 条", flush=True)
        except Exception as e:
            print(f"[refresh] 拉取失败，使用本地库: {e}", flush=True)
    rows = signals_mod.run(db_path, list(BULLETS.keys()), window_hours=window)
    if item:
        rows = [r for r in rows if r["item"] == item]
    risk = RiskManager("risk_state.json")
    rehearsal = until != "done"
    if force and item and side in ("buy", "sell") and rows:
        actions = [(side, rows[0])]
        print(f"[runner] 演练模式：忽略信号，强制执行 {side} {item}", flush=True)
    else:
        actions = _decision(rows, side or "auto")
    print(f"[runner] mode={mode} window={window}h actions={len(actions)}", flush=True)
    input_ctrl.DRY_RUN = mode != "live"

    for kind, r in actions:
        item_name = r["item"]
        price = r["price"]
        if kind == "buy":
            if not rehearsal:
                ok, why = risk.can_buy(item_name, BUY_QTY, price, BULLETS[item_name]["max_capital"])
                if not ok:
                    print(f"  [skip] 买入 {item_name}：{why}")
                    continue
            print(f"  [BUY]  {item_name} 现价{price} P25={r['p25']} 毛利{r['gross_margin']*100:.1f}%", flush=True)
            if mode != "plan":
                BuyBot().run(item_name, expected_price=price, until=until)
                if until == "done":
                    risk.open_position(item_name, BUY_QTY, price)
                    print(f"  [done] 买入 {item_name} {BUY_QTY} 发 @ {price}")
                else:
                    print(f"  [rehearsal] 演练截至 {until}，未点击最终确认，不记录持仓")
        else:
            pos = risk.state["positions"].get(item_name, {})
            if rehearsal:
                qty = SELL_QTY
            else:
                qty = min(SELL_QTY, pos.get("qty", 0))
                if qty <= 0:
                    print(f"  [skip] 卖出 {item_name}：无持仓")
                    continue
                gross = r["gross_margin"]
                if gross is None or gross < 0.15:
                    print(f"  [skip] 卖出 {item_name}：毛利 {gross*100 if gross else 0:.1f}% < 15% 盈亏线")
                    continue
            print(f"  [SELL] {item_name} 现价{price} 卖出{qty}发（演练={rehearsal}）", flush=True)
            if mode != "plan":
                SellBot().run(item_name, until=until, qty=qty)
                if until == "done":
                    risk.close_position(item_name, qty, price)
                    print(f"  [done] 卖出 {item_name} {qty} 发 @ {price}")
                else:
                    print(f"  [rehearsal] 演练截至 {until}，未点击最终确认，不记录成交")
    risk.save()
    return len(actions)


def run_loop(db_path, mode="plan", item=None, side=None, window=24, interval=3600, until="done", force=False, refresh=True):
    while True:
        try:
            run_once(db_path, mode=mode, item=item, side=side, window=window, until=until, force=force, refresh=refresh)
        except Exception as e:
            print(f"[runner] 本轮失败: {e}")
        print(f"[runner] {interval}s 后下一轮...")
        time.sleep(interval)
