"""CLI 入口。"""
import argparse
import json

import collector
import runner
import signals
from config import BULLETS


def cmd_collect(args):
    collector.run(args.db, loop=args.loop, interval=args.interval)


def cmd_signals(args):
    rows = signals.run(args.db, list(BULLETS.keys()), window_hours=args.window)
    rows.sort(key=lambda r: -(r["taxed_return"] or -99))
    for r in rows:
        print(
            f"{r['item']:22s} 现价{r['price']:>6} P25={r['p25'] if r['p25'] else 0:>6} "
            f"毛利{(r['gross_margin'] or 0)*100:>+5.1f}% 税后{(r['taxed_return'] or 0)*100:>+5.1f}% "
            f"时段{'补货' if r['in_restock'] else '普通'}{r['hour']:02d}点 信号[{r['signal']}]"
        )


def cmd_report(args):
    rows = signals.run(args.db, list(BULLETS.keys()), window_hours=args.window)
    print(json.dumps(rows, ensure_ascii=False, indent=1, default=str))


def cmd_dryrun(args):
    """只读干跑：对一张截图（或实时屏幕）OCR 并打印关键 UI 元素与坐标，不点击。"""
    import time as _time
    import cv2
    import numpy as np

    from execution import input_ctrl
    from execution.detect import ScreenDetector

    input_ctrl.DRY_RUN = True
    if args.img:
        img = cv2.imread(args.img)
        if img is None:
            print(f"读取失败: {args.img}")
            return 1
        print(f"[dryrun] 离线模式 {args.img}  {img.shape[1]}x{img.shape[0]}")
    else:
        import pyautogui

        img = np.array(pyautogui.screenshot())
        print(f"[dryrun] 实时模式  {img.shape[1]}x{img.shape[0]}")
        stamp = _time.strftime("%Y%m%d_%H%M%S")
        cv2.imwrite(f"dryrun_screen_{stamp}.png", img)
        cv2.imwrite("dryrun_screen.png", img)
        print(f"[dryrun] 已保存 dryrun_screen_{stamp}.png（当前屏幕截图）")

    det = ScreenDetector()
    d = det.detect(img)
    w, h = d["size"] or (1, 1)

    labels = {
        "nav_trade": "顶部导航·交易行",
        "nav_storage": "顶部导航·仓库",
        "tab_buy": "选项卡·购买",
        "tab_sell": "选项卡·出售",
        "search_box": "搜索框",
        "cat_ammo": "分类·弹药",
        "detail_lowest": "待售列表·在售最低价",
        "buy_confirm": "待售列表·兑换",
        "sell_dialog_marker": "上架弹窗·军需处回收价",
        "sell_panel_marker": "上架面板·上架物品",
        "expected_income": "上架面板·预计总收益",
        "sell_btn": "按钮·出售",
        "split_btn": "按钮·拆分",
        "back_btn": "按钮·返回",
    }
    lines = []
    for key, label in labels.items():
        hit = d.get(key)
        if hit:
            lines.append(f"  {label}: 「{hit[3]}」 rel=({hit[0]:.3f},{hit[1]:.3f}) px=({hit[0]*w:.0f},{hit[1]*h:.0f}) conf={hit[2]:.2f}")
        else:
            lines.append(f"  {label}: 未检测到")
    pv = d.get("detail_price_value")
    lines.append(f"  在售最低价数值: {pv[0] if pv else '未识别'} @ ({pv[1] if pv else 0:.3f},{pv[2] if pv else 0:.3f})")
    spv = d.get("sell_price_value")
    lines.append(f"  上架面板最低价数值: {spv[0] if spv else '未识别'}")
    lines.append(f"  数量信息: {d.get('qty_text')}")
    ladd = d.get("ladder_numbers", [])
    lines.append(f"  档位数字({len(ladd)}): " + " ".join(f"{n[0]}@({n[1]:.2f},{n[2]:.2f})" for n in ladd[:12]))
    report = "\n".join(lines)
    print(report)
    if not args.img:
        with open("dryrun_log.txt", "a", encoding="utf-8") as f:
            f.write(f"\n===== {_time.strftime('%Y-%m-%d %H:%M:%S')} {img.shape[1]}x{img.shape[0]} =====\n")
            f.write(report + "\n")
    return 0


def cmd_run(args):
    force = args.until != "done" or (args.mode == "dry" and args.item and args.side)
    if args.plan:
        runner.run_once(args.db, mode="plan", item=args.item, side=args.side, window=args.window,
                        until=args.until, force=force, refresh=not args.no_refresh)
        return 0
    if args.loop:
        runner.run_loop(args.db, mode=args.mode, item=args.item, side=args.side,
                        window=args.window, interval=args.interval, until=args.until, force=force,
                        refresh=not args.no_refresh)
    else:
        runner.run_once(args.db, mode=args.mode, item=args.item, side=args.side, window=args.window,
                        until=args.until, force=force, refresh=not args.no_refresh)
    return 0


def cmd_livetest(args):
    """菜单驱动的实机演练：编号 → 弹种/方向/停止步骤。"""
    items = list(BULLETS.keys())
    nums = [int(x) for x in str(args.num).split(",") if x.strip().isdigit()]
    picked = [items[n - 1] for n in nums if 1 <= n <= len(items)]
    if not picked:
        print(f"弹种编号无效: {args.num}（可选 1-{len(items)}，可逗号分隔多选）")
        return 1
    side = {1: "buy", 2: "sell"}.get(args.side)
    if not side:
        print("方向无效: 1=买入 2=卖出")
        return 1
    until_map = {1: "detail", 2: "qty"} if side == "buy" else {1: "sell_panel", 2: "ladder"}
    until = until_map.get(args.until, "done")
    for item in picked:
        print(f"[livetest] {item} / {side} / until={until}")
        runner.run_once(args.db, mode="live", item=item, side=side,
                        window=args.window, until=until, force=True, refresh=not args.no_refresh)
    return 0


def cmd_chain(args):
    """实验：串联买入→卖出。每组买入 200 发，间隔 interval 秒后按最低价上架卖出。
    真实成交，风险自负；风险记账按 kkrb 价格近似。"""
    import time as _time

    from execution.buy_bot import BuyBot
    from execution import input_ctrl
    from execution.finder import Finder
    from execution.lobby import ensure_lobby
    from execution.sell_bot import SellBot
    from risk import RiskManager

    items = list(BULLETS.keys())
    nums = [int(x) for x in str(args.num).split(",") if x.strip().isdigit()]
    picked = [items[n - 1] for n in nums if 1 <= n <= len(items)]
    if not picked:
        print(f"弹种编号无效: {args.num}（可选 1-{len(items)}）")
        return 1
    if not args.no_refresh:
        try:
            n = collector.collect_once(args.db)
            print(f"[chain] 已拉取最新价入库 {n} 条", flush=True)
        except Exception as e:
            print(f"[chain] 拉取失败，使用本地库: {e}", flush=True)
    risk = RiskManager("risk_state.json")
    for idx, item in enumerate(picked, 1):
        print(f"\n[chain] === 第 {idx}/{len(picked)} 组: 买入 {item} 200 发 ===", flush=True)
        rows = signals.run(args.db, [item], window_hours=args.window)
        row = next((r for r in rows if r["item"] == item), None)
        expected = row["price"] if row else None
        BuyBot().run(item, expected_price=expected, until="done")
        risk.open_position(item, 200, expected or 0)
        print(f"[chain] 已买入 {item}，等待 {args.interval}s 后卖出...", flush=True)
        _time.sleep(args.interval)
        # 从大厅开始：买入后先确保回到大厅主界面（交易行详情页没有顶部导航，
        # 直接点「仓库导航」无效），再进入卖出流程
        print("[chain] 退出交易行，回到大厅...", flush=True)
        ensure_lobby(Finder(), allow_storage=False)
        print(f"[chain] === 卖出 {item}（最低价上架）===", flush=True)
        # 只卖本组买入的数量（200 发），不卖整组堆叠（仓库里可能还有之前的存量）
        SellBot().run(item, until="done", qty=200)
        rows2 = signals.run(args.db, [item], window_hours=args.window)
        row2 = next((r for r in rows2 if r["item"] == item), None)
        if row2:
            risk.close_position(item, 200, row2["price"])
            print(f"[chain] 已记账平仓 {item} @ {row2['price']}", flush=True)
        else:
            print(f"[chain] 警告：卖出 {item} 后未能取价记账", flush=True)
    print("\n[chain] 串联实验结束", flush=True)
    return 0


def cmd_sell(args):
    """单独卖出：仓库 → 找子弹 → 按最低价上架（默认卖总数的 1/4，真实成交）。
    卖出流程本身会验证数量与上架结果，成功后按 kkrb 价记账平仓。"""
    from execution.sell_bot import SellBot
    from risk import RiskManager

    logf = open("sell_out.txt", "w", encoding="utf-8")

    def log(*parts, flush=True):
        line = " ".join(str(p) for p in parts)
        print(line, flush=flush)
        logf.write(line + "\n")
        logf.flush()

    items = list(BULLETS.keys())
    nums = [int(x) for x in str(args.num).split(",") if x.strip().isdigit()]
    picked = [items[n - 1] for n in nums if 1 <= n <= len(items)]
    if not picked:
        log(f"弹种编号无效: {args.num}（可选 1-{len(items)}）")
        logf.close()
        return 1
    if not args.no_refresh:
        try:
            n = collector.collect_once(args.db)
            log(f"[sell] 已拉取最新价入库 {n} 条")
        except Exception as e:
            log(f"[sell] 拉取失败，使用本地库: {e}")
    risk = RiskManager("risk_state.json")
    for item in picked:
        qty_desc = f"总数的 {args.fraction:.0%}" if args.qty is None else f"{args.qty} 发"
        log(f"\n[sell] === 卖出 {item} {qty_desc}（最低价上架）===")
        rows = signals.run(args.db, [item], window_hours=args.window)
        row = next((r for r in rows if r["item"] == item), None)
        price = row["price"] if row else None
        try:
            SellBot().run(item, until="done", qty=args.qty,
                          fraction=(args.fraction if args.qty is None else None))
        except Exception as e:
            log(f"[sell] 卖出失败: {e}")
            log(f"[sell] 详细日志已写入 sell_out.txt")
            logf.close()
            raise
        if args.qty is None:
            # 比例模式卖的是“总数×比例”，可能混入用户原有库存，账本无法精确对应，
            # 不自动平仓，避免记错
            log(f"[sell] 比例模式未自动记账（实际卖出 = 总数×{args.fraction:.0%}，请人工核对库存）")
        elif price:
            risk.close_position(item, args.qty, price)
            log(f"[sell] 已记账平仓 {item} {args.qty} 发 @ {price}")
        else:
            log(f"[sell] 警告：卖出 {item} 后未能取价记账")
    log("\n[sell] 卖出完成")
    logf.close()
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="prices.db")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp_collect = sub.add_parser("collect")
    sp_collect.add_argument("--loop", action="store_true", help="循环采集（默认 1 小时一次）")
    sp_collect.add_argument("--interval", type=int, default=3600)
    sp_collect.set_defaults(fn=cmd_collect)
    sp = sub.add_parser("signals")
    sp.add_argument("--window", type=int, default=24)
    sp.set_defaults(fn=cmd_signals)
    sp2 = sub.add_parser("report")
    sp2.add_argument("--window", type=int, default=24)
    sp2.set_defaults(fn=cmd_report)
    sp3 = sub.add_parser("dryrun", help="只读干跑：截图+OCR 输出，不点击")
    sp3.add_argument("--img", default=None, help="离线模式：指定截图文件（省略则实时截屏）")
    sp3.set_defaults(fn=cmd_dryrun)
    sp4 = sub.add_parser("run", help="信号→风控→执行")
    sp4.add_argument("--mode", choices=["plan", "dry", "live"], default="plan")
    sp4.add_argument("--item", default=None, help="指定弹种（缺省=全部）")
    sp4.add_argument("--side", choices=["buy", "sell", "auto"], default="auto")
    sp4.add_argument("--window", type=int, default=24)
    sp4.add_argument("--loop", action="store_true")
    sp4.add_argument("--interval", type=int, default=3600)
    sp4.add_argument("--plan", action="store_true", help="只输出决策，不碰屏幕")
    sp4.add_argument("--until", default="done",
                     help="演练截止步骤：买入 trade/ammo/list/detail/qty；卖出 storage/bullet/sell_panel/sell_dialog/ladder")
    sp4.add_argument("--no-refresh", action="store_true", help="不拉取 kkrb 最新价，直接用本地库")
    sp4.set_defaults(fn=cmd_run)
    sp5 = sub.add_parser("livetest", help="菜单驱动的实机演练（编号选择）")
    sp5.add_argument("--num", required=True, help="弹种编号 1-8，可逗号分隔多选（如 3,5）")
    sp5.add_argument("--side", type=int, required=True, help="1=买入 2=卖出")
    sp5.add_argument("--until", type=int, required=True, help="停止步骤编号")
    sp5.add_argument("--window", type=int, default=24)
    sp5.add_argument("--no-refresh", action="store_true", help="不拉取 kkrb 最新价")
    sp5.set_defaults(fn=cmd_livetest)
    sp6 = sub.add_parser("chain", help="实验：串联买入→卖出（每组 200 发，间隔可设）")
    sp6.add_argument("--num", required=True, help="弹种编号 1-8，可逗号分隔多选（如 1,3,5）")
    sp6.add_argument("--interval", type=int, default=30, help="买入→卖出间隔秒数（默认 30）")
    sp6.add_argument("--window", type=int, default=24)
    sp6.add_argument("--no-refresh", action="store_true", help="不拉取 kkrb 最新价")
    sp6.set_defaults(fn=cmd_chain)
    sp7 = sub.add_parser("sell", help="单独卖出：仓库找子弹按最低价上架（默认卖总数的 1/4）")
    sp7.add_argument("--num", required=True, help="弹种编号 1-8，可逗号分隔多选（如 3,5）")
    sp7.add_argument("--fraction", type=float, default=0.25, help="卖出占总数的比例（默认 0.25=1/4）")
    sp7.add_argument("--qty", type=int, default=None, help="指定绝对数量（给出后忽略 --fraction）")
    sp7.add_argument("--window", type=int, default=24)
    sp7.add_argument("--no-refresh", action="store_true", help="不拉取 kkrb 最新价")
    sp7.set_defaults(fn=cmd_sell)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
