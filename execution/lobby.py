"""回到大厅：用 OCR 判定当前页面，ESC 逐级退出到大厅主界面。

背景：串联买入→卖出时，买入后游戏可能还停在交易行「待售列表」详情页，
此时点顶部「仓库」导航无效（详情页没有顶部导航）。所以卖出（以及买入）
流程都以“先回到大厅”为起点：已经在大厅或仓库则直接通过，在交易行内部页
则按 ESC 直到大厅特征出现。
"""
import time

from execution import input_ctrl


# 大厅主界面的强特征（「开始游戏」仅大厅主界面出现；顶部导航 y<0.12）
LOBBY_MARKERS = ["开始游戏", "行前备战", "显示装备"]
TOP_NAV_MARKERS = ("仓库", "交易行")
TOP_NAV_Y = 0.12

# 交易行内部页特征（需要 ESC 退出）
TRADE_MARKERS = [
    "待售列表", "在售最低价", "购买数量", "兑换", "挂单",
    "上架物品", "军需处回收价", "预计总收益",
]

# 仓库界面特征（卖出流程停在仓库也视为“大厅层级”，可直接用）
STORAGE_MARKERS = ["装备价值", "胸挂"]


def at_lobby(finder):
    """是否在大厅主界面：命中大厅强特征，或顶部导航区同时出现「仓库」「交易行」。"""
    for kw in LOBBY_MARKERS:
        if finder.find(kw):
            return True
    nav = set()
    for text, cx, cy, conf in finder.last:
        t = text.strip()
        if cy < TOP_NAV_Y and t in TOP_NAV_MARKERS:
            nav.add(t)
    return "仓库" in nav and "交易行" in nav


def at_storage(finder):
    return any(finder.find(kw) for kw in STORAGE_MARKERS)


def at_trade(finder):
    return any(finder.find(kw) for kw in TRADE_MARKERS)


def find_nav(finder, label):
    """在顶部导航区（y<0.12）找精确文本（「仓库」「交易行」），返回相对坐标或 None。
    仅在大厅界面才有顶部导航，调用前应先 ensure_lobby。"""
    for text, cx, cy, conf in finder.last:
        if cy < TOP_NAV_Y and text.strip() == label:
            return (cx, cy)
    return None


def wait_nav_settle(finder, label, max_wait=6.0, stable_tol=0.006):
    """等顶部导航位置稳定（大厅入场动画停稳）后再操作。

    回到大厅时导航栏会做滑入动画：动画中「交易行」可能被 OCR 读在
    y≈0.08 甚至更低，直接点固定坐标会点空。连续两次扫描位置接近才认为稳定。
    返回稳定后的相对坐标；超时返回最后一次读到的位置（可能为 None）。
    """
    if input_ctrl.DRY_RUN:
        return find_nav(finder, label)
    deadline = time.time() + max_wait
    last = None
    while time.time() < deadline:
        finder.scan()
        nav = find_nav(finder, label)
        if nav is None:
            time.sleep(0.5)
            continue
        if last is not None:
            dx = abs(nav[0] - last[0])
            dy = abs(nav[1] - last[1])
            if dx < stable_tol and dy < stable_tol:
                print(f"[lobby] 导航「{label}」位置稳定 @ ({nav[0]:.3f},{nav[1]:.3f})", flush=True)
                return nav
        last = nav
        time.sleep(0.8)
    print(f"[lobby] 等待导航稳定超时，用最后一次位置 {last}", flush=True)
    return last


def ensure_lobby(finder, allow_storage=True, max_esc=6, esc_interval=1.0):
    """确保游戏回到大厅层级（大厅主界面，或允许时停在仓库）。

    策略：每轮扫描判定一次——
      已在大厅/仓库 → 返回；
      在交易行内部页 → 按一次 ESC，等界面稳定后重扫；
      其它未知界面 → 同样 ESC（可能只是加载中/弹窗），但最多 max_esc 次。
    ESC 本身是安全的“返回”键；一旦大厅特征出现立即停止，不会多按。
    """
    if input_ctrl.DRY_RUN:
        print("[lobby] dry 模式：假设当前在大厅，跳过返回大厅步骤", flush=True)
        return
    for i in range(max_esc + 1):
        finder.scan()
        if at_lobby(finder):
            print("[lobby] 已在大厅主界面", flush=True)
            return
        if allow_storage and at_storage(finder):
            print("[lobby] 已在仓库界面（大厅层级）", flush=True)
            return
        if i >= max_esc:
            break
        if at_trade(finder):
            print(f"[lobby] 检测到交易行界面，ESC 返回大厅（第 {i + 1}/{max_esc} 次）", flush=True)
        else:
            print(f"[lobby] 未识别到大厅/仓库特征，ESC 尝试返回（第 {i + 1}/{max_esc} 次）", flush=True)
        input_ctrl.press("esc")
        time.sleep(esc_interval)
    raise RuntimeError(
        f"未能回到大厅：按 ESC {max_esc} 次后仍未检测到大厅界面。"
        "请人工确认游戏当前页面后重试。"
    )
