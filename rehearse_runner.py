"""dry 演练执行器：读取 _rehearse_args.json，逐项在游戏内跑完整流程（不点击）。"""
import json

import runner
from config import BULLETS


def main():
    with open("_rehearse_args.json", encoding="utf-8") as f:
        args = json.load(f)
    side = {1: "buy", 2: "sell"}.get(args.get("side"))
    if not side:
        print("参数错误：方向无效")
        return 1
    until_map = {1: "detail", 2: "qty"} if side == "buy" else {1: "sell_panel", 2: "ladder"}
    until = until_map.get(args.get("until"), "done")
    items = args.get("items", [])
    if not items:
        print("参数错误：未选择弹种")
        return 1
    for item in items:
        if item not in BULLETS:
            print(f"[rehearse] 跳过未知弹种: {item}")
            continue
        print(f"[rehearse] === {item} / {side} / until={until}（dry 全流程演练，不点击）===", flush=True)
        try:
            runner.run_once("prices.db", mode="dry", item=item, side=side,
                            window=24, until=until, force=True, refresh=False)
        except Exception as e:
            print(f"[rehearse] {item} 演练失败: {e}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
