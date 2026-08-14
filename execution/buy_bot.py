"""买入状态机：交易行 → 弹药 → 搜索弹种 → 待售列表 → 数量200 → 购买。

坐标基准 1917×1078（2026-08-10 截图实测）；每个关键步骤先 OCR 确认再点击。
"""
import re
import time

from config import BUY_PRICE_TOLERANCE, COORDS, IN_GAME
from execution import input_ctrl
from execution import focus
from execution import win_ocr
from execution.detect import ScreenDetector
from execution.finder import Finder
from execution.lobby import ensure_lobby, wait_nav_settle


# 待售列表（商品详情）：购买数量滑块（2026-08-12 实机截图标定，1920x1080）
_BUY_QTY_X0 = 0.787        # 滑块轨道左端
_BUY_QTY_X1 = 0.909        # 滑块轨道右端（拉满=上限 200）
_BUY_QTY_PLUS_X = 0.931    # 数量加号按钮 x
_BUY_QTY_SLIDER_DY = 0.035  # 滑块 y = 数量文字 y + 偏移（详情面板纵向布局随弹种偏移）


class BuyBot:
    def __init__(self, window_rect=None):
        self.window_rect = window_rect
        self.finder = Finder()
        self.det = ScreenDetector(self.finder)

    def _wait_text(self, keywords, timeout=8.0, step=""):
        if input_ctrl.DRY_RUN:
            print(f"[dry] 等待界面文字 {keywords}（模拟命中；dry 不点击，界面不会变化）", flush=True)
            return (0.5, 0.5, 1.0, keywords[0])
        # OCR 每次扫描约 10-15s，超时用“次数”而非时钟：至少扫 3 次
        for _ in range(3):
            self.finder.scan()
            for kw in keywords:
                hit = self.finder.find(kw)
                if hit:
                    return hit
            time.sleep(0.8)
        return None

    def _debug_shot(self, tag):
        try:
            import pyautogui
            pyautogui.screenshot().save(f"bot_{tag}.png")
            print(f"[debug] 已保存 bot_{tag}.png", flush=True)
        except Exception as e:
            print(f"[debug] 截图失败: {e}", flush=True)

    def open_trading_house(self):
        print(f"[step] 点击交易行导航 @ {COORDS['nav_trade']}", flush=True)
        print(f"[focus] 游戏窗口: {input_ctrl.GUARD.title if input_ctrl.GUARD else '未锁定'}", flush=True)
        if not input_ctrl.DRY_RUN:
            # 从大厅开始：多子弹连跑时可能还停在商品详情/仓库等页面，
            # 先把界面退到大厅主界面再点交易行导航
            ensure_lobby(self.finder, allow_storage=False)
            if self.finder.find("请输入想要查找的商品") or self.finder.find("购买", contains=False):
                print("[buy] 已在交易行主界面，跳过导航点击", flush=True)
                self._debug_shot("1_after_nav")
                return
        if input_ctrl.DRY_RUN:
            input_ctrl.click(COORDS["nav_trade"], self.window_rect)
            self._debug_shot("1_after_nav")
            return
        # 用大厅标定的固定坐标（710/1917, 52/1078）点交易行按钮：
        # 先等大厅入场动画停稳（动画中 OCR 会把导航读在偏下位置，点固定坐标会点空）。
        wait_nav_settle(self.finder, "交易行")
        for attempt in range(1, 4):
            print(f"[buy] 点击交易行导航（固定坐标 {COORDS['nav_trade']}，第 {attempt}/3 次）", flush=True)
            input_ctrl.click(COORDS["nav_trade"], self.window_rect)
            self._debug_shot("1_after_nav")
            # 验证进入交易行主界面（搜索框占位符，或精确「购买」选项卡；避免把“购买数量”误判）
            opened = False
            for _ in range(3):
                self.finder.scan()
                if self.finder.find("请输入想要查找的商品") or self.finder.find("购买", contains=False):
                    opened = True
                    break
                time.sleep(0.8)
            if opened:
                return
            print("[buy] 交易行未打开，ESC 返回大厅后重试", flush=True)
            input_ctrl.press("esc")
            ensure_lobby(self.finder, allow_storage=False)
            wait_nav_settle(self.finder, "交易行")
        raise RuntimeError("交易行未打开：未检测到搜索框/购买选项卡")

    def select_ammo(self):
        print("[step] 选择弹药分类", flush=True)
        hit = next((h for h in self.finder.find_all("购买") if h[3].strip() == "购买"), None)
        if hit:  # 默认就在购买页时跳过
            input_ctrl.click((hit[0], hit[1]), self.window_rect)
            time.sleep(0.6)
        input_ctrl.click(COORDS["cat_ammo"], self.window_rect)
        time.sleep(0.8)

    def search(self, item_name, expected_price=None):
        """清空搜索框后逐个候选词搜索，直到结果列表出现含校验词的行。"""
        print(f"[step] 搜索 {item_name}", flush=True)
        terms = IN_GAME.get(item_name, {}).get("search", [item_name])
        if isinstance(terms, str):
            terms = [terms]
        verify = IN_GAME.get(item_name, {}).get("verify", [])
        last_term = terms[0]
        self._click_target = None
        if input_ctrl.DRY_RUN:
            print(f"[dry] 模拟输入搜索词 {terms[0]!r} 并回车", flush=True)
            print("[dry] 模拟：搜索结果列表命中目标行", flush=True)
            self._click_target = (0.5, 0.45)
            return terms[0]
        input_ctrl.click(COORDS["search_box"], self.window_rect)
        time.sleep(0.5)
        for term in terms:
            print(f"[search] 尝试搜索词: {term!r}", flush=True)
            for method in ("paste", "type"):
                # 清空搜索框（含验证，保证上一款子弹的搜索词被清掉）
                self.clear_search_box()
                if method == "paste":
                    try:
                        input_ctrl.clipboard_set(term)
                        input_ctrl.paste()
                    except Exception as e:
                        print(f"[search] 粘贴失败({e})，改用按键", flush=True)
                        continue
                    # 验证搜索框真的收到文字；没收到就重试一次，再不行转按键
                    if not self._box_has_text():
                        print("[search] 粘贴后搜索框无文字，重试粘贴一次", flush=True)
                        self.clear_search_box()
                        input_ctrl.clipboard_set(term)
                        input_ctrl.paste()
                    if not self._box_has_text():
                        print("[search] 粘贴仍未生效，改用按键输入", flush=True)
                        continue
                    print("[search] 输入方式: 剪贴板粘贴", flush=True)
                else:
                    print("[search] 输入方式: 按键输入", flush=True)
                    input_ctrl.type_text(term)
                input_ctrl.press("enter")
                time.sleep(1.8)
                self._debug_shot(f"search_result_{method}")
                self.finder.scan()
                seen = [t for t, cx, cy, c in self.finder.last if cy > 0.2 and cy < 0.9]
                print(f"[search] 屏幕文字样本: {seen[:8]}", flush=True)
                # 按价格定位结果行：列表区出现 ≈ 期望价的数字（行名 OCR 不可靠）
                price_target = None
                if expected_price:
                    for t, cx, cy, c in self.finder.last:
                        digits = "".join(ch for ch in t if ch.isdigit())
                        if len(digits) >= 2:
                            v = int(digits)
                            if (abs(v - expected_price) <= max(3, expected_price * 0.15)
                                    and 0.25 <= cy <= 0.60 and 0.25 <= cx <= 0.95):
                                price_target = (cx, cy)
                                break
                # 1) 型号后缀文字优先：PAB-7/RN/PS/BP/FMJ/SP5/AP-20 是强信号
                hit = next(
                    (t for t, cx, cy, c in self.finder.last
                     if cy > 0.2 and cy < 0.9
                     and any(v.lower() in t.lower() for v in verify)),
                    None
                )
                if hit:
                    print(f"[search] 按型号找到结果行（文字 {hit!r}），使用词: {term!r}", flush=True)
                    hit2 = next(
                        ((cx, cy) for t, cx, cy, c in self.finder.last
                         if t == hit), None
                    )
                    self._click_target = hit2 or (0.088, 0.40)
                    return term
                # 2) 价格定位（避免点中同口径其他变体，如 7.62x39 的 T45M/LP）
                if price_target:
                    print(f"[search] 按价格定位到结果行 @ ({price_target[0]:.3f},{price_target[1]:.3f})", flush=True)
                    self._click_target = price_target
                    return term
            last_term = term
        return last_term

    def _box_has_text(self):
        """搜索框区域是否已有文字（数字>=2位，区别于中文占位符）。"""
        self.finder.scan()
        for t, cx, cy, c in self.finder.last:
            if 0.04 <= cx <= 0.32 and 0.13 <= cy <= 0.20:
                if sum(1 for ch in t if ch.isdigit()) >= 2:
                    return True
        return False

    def clear_search_box(self):
        """清空交易行搜索框并验证为空。
        游戏对 ctrl+a 支持不稳定：先试 ctrl+a+delete，不行就用退格逐个删
        （搜索词都很短，25 次足够），保证下一款子弹从空框开始搜索。"""
        # 快速路径：ctrl+a + delete（尝试两次）
        for _ in range(2):
            input_ctrl.click(COORDS["search_box"], self.window_rect)
            time.sleep(0.35)
            input_ctrl.hotkey("ctrl", "a")
            input_ctrl.press("delete")
            time.sleep(0.4)
            if not self._box_has_text():
                print("[search] 搜索框已清空", flush=True)
                return
        # 兜底：退格逐个删除
        print("[search] ctrl+a 未生效，退格逐个删除", flush=True)
        input_ctrl.click(COORDS["search_box"], self.window_rect)
        time.sleep(0.35)
        input_ctrl.press_fast("backspace", 25)
        time.sleep(0.4)
        if not self._box_has_text():
            print("[search] 搜索框已清空（退格删除）", flush=True)
        else:
            print("[search] 搜索框仍有文字，可能未聚焦", flush=True)

    def open_first_result(self, item_name):
        """在搜索结果列表点击目标行：按 PS/BP/RN/FMJ 等后缀匹配，找不到则报错。"""
        print(f"[step] 点击结果行（校验词 {IN_GAME.get(item_name, {}).get('verify')}）", flush=True)
        if input_ctrl.DRY_RUN:
            print("[dry] 模拟点击搜索结果行", flush=True)
            return True
        if getattr(self, "_click_target", None):
            input_ctrl.click(self._click_target, self.window_rect)
            time.sleep(1.0)
            return True
        meta = IN_GAME.get(item_name, {})
        search_term = meta.get("search", item_name)
        if isinstance(search_term, list):
            search_term = search_term[0]
        verify = meta.get("verify", [])
        self.finder.scan()
        for text, cx, cy, conf in self.finder.last:
            if cy < 0.2 or cy > 0.9:
                continue
            low = text.lower()
            if any(v.lower() in low for v in verify) or search_term.lower() in low:
                input_ctrl.click((cx, cy), self.window_rect)
                time.sleep(1.0)
                return True
        raise RuntimeError(
            f"搜索结果中未找到目标行（校验词 {verify}），请检查搜索词是否被游戏接受"
        )

    def verify_detail(self, expected_price=None):
        """等待待售列表打开，读「在售最低价」并与 kkrb 最新价比对。"""
        if input_ctrl.DRY_RUN:
            print(f"[dry] 模拟：待售列表已打开，在售最低价≈{expected_price or '?'}", flush=True)
            return expected_price or 1
        hit = self._wait_text(["在售最低价"], step="detail")
        if not hit:
            raise RuntimeError("未进入待售列表（未检测到「在售最低价」）")
        det = self.det.detect()
        price = det.get("detail_price_value")
        if expected_price and price:
            tol = max(1, int(expected_price * BUY_PRICE_TOLERANCE))
            if abs(price[0] - expected_price) > tol:
                raise RuntimeError(
                    f"价格校验失败：OCR {price[0]} vs kkrb {expected_price}（偏差>{BUY_PRICE_TOLERANCE:.0%}）"
                )
        elif not price:
            raise RuntimeError("未读到「在售最低价」数值")
        # 详情面板标题校验：确认打开的是目标型号（避免同口径近价变体买错，如 9x39 PAB-7 vs SP5）
        verify = IN_GAME.get(getattr(self, "_item_name", ""), {}).get("verify", [])
        if verify:
            self.finder.scan()
            header_texts = [t for t, cx, cy, c in self.finder.last
                            if cx > 0.70 and cy < 0.28]
            if header_texts:
                if not any(self._verify_in_text(t, v) for t in header_texts for v in verify):
                    raise RuntimeError(
                        f"详情面板标题未确认目标型号 {verify}（识别到: {header_texts[:3]}），已停止"
                    )
        return price[0] if price else None

    @staticmethod
    def _verify_in_text(text, verify):
        """容忍 OCR 误读的型号匹配：P5↔PS、B8↔BP、PAB7↔PAB-7 等。"""
        t = re.sub(r"[\s\-_]", "", text.lower())
        v = re.sub(r"[\s\-_]", "", verify.lower())
        if v in t:
            return True
        for a, b in (("5", "s"), ("8", "b"), ("0", "o"), ("1", "l"),
                     ("1", "i"), ("9", "g"), ("9", "q"), ("2", "z")):
            if v.replace(a, b) in t or v.replace(b, a) in t:
                return True
        return False

    def _find_qty(self):
        """在购买详情面板动态找数量文字（X/Y）。
        不同弹种的详情面板纵向布局会偏移（如 45-70 在 y≈0.73、9x39 在 y≈0.68），
        必须扫描较宽区域并返回数量行 y。返回 (cur, cap, qty_y, text) 或 None。"""
        import numpy as np
        import pyautogui
        import cv2
        img = np.array(pyautogui.screenshot())[..., ::-1].copy()
        h, w = img.shape[:2]
        crop = img[int(0.56 * h):int(0.88 * h), int(0.74 * w):int(0.99 * w)]
        big = cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        for t, rcx, rcy, c in win_ocr.scan(big):
            m = re.search(r"(\d+)\s*/\s*(\d+)", t)
            if m:
                return int(m.group(1)), int(m.group(2)), 0.56 + rcy * 0.32, t
        return None

    def set_qty_max(self):
        """待售列表：把购买数量调到上限（200）。
        先动态定位数量行（不同弹种详情页纵向布局不同），滑块 y = 数量 y + 偏移；
        依次尝试点轨道右端/拖动/连点加号，每步 OCR 复核，读不到就停止。"""
        if input_ctrl.DRY_RUN:
            print("[dry] 模拟：把购买数量滑块拖到最大（不点击）", flush=True)
            input_ctrl.drag(((_BUY_QTY_X0 + _BUY_QTY_X1) / 2, 0.72),
                            (_BUY_QTY_X1, 0.72), duration=0.4)
            return

        def done(after):
            return after is not None and after[0] >= after[1]

        time.sleep(0.8)
        info = None
        for _ in range(3):
            info = self._find_qty()
            if info:
                break
            time.sleep(0.5)
        if info is None:
            raise RuntimeError("未识别购买数量，为避免误点已停止（请确认游戏在前台、详情面板已打开）")
        cur, cap, qty_y, text = info
        slider_y = qty_y + _BUY_QTY_SLIDER_DY
        print(f"[buy] 购买数量: {text} @ y={qty_y:.3f} -> 滑块y={slider_y:.3f}", flush=True)
        if cur >= cap:
            print(f"[buy] 数量已在上限 {text}", flush=True)
            return

        # 1) 点击轨道右端
        input_ctrl.click((_BUY_QTY_X1, slider_y), self.window_rect)
        time.sleep(0.6)
        after = self._find_qty()
        if done(after):
            print(f"[buy] 点击轨道右端后数量已达上限 {after[3]}", flush=True)
            return
        if after is None:
            raise RuntimeError("点击轨道后无法复核数量，已停止（请确认游戏在前台）")

        # 2) 从圆钮位置拖到右端（+0.008 补偿轨道内边距，确保抓住圆钮）
        knob_x = _BUY_QTY_X0 + 0.008
        if cap:
            frac = min(1.0, max(0.0, cur / cap))
            knob_x = min(_BUY_QTY_X1,
                         _BUY_QTY_X0 + (_BUY_QTY_X1 - _BUY_QTY_X0) * frac + 0.008)
        print(f"[buy] 拖动数量滑块 {text} -> 最大 ({knob_x:.3f},{slider_y:.3f}) -> ({_BUY_QTY_X1:.3f},{slider_y:.3f})",
              flush=True)
        input_ctrl.drag((knob_x, slider_y), (_BUY_QTY_X1, slider_y), duration=0.5)
        time.sleep(0.6)
        after = self._find_qty()
        if done(after):
            print(f"[buy] 拖动后数量已达上限 {after[3]}", flush=True)
            return
        if after is None:
            raise RuntimeError("拖动后无法复核数量，已停止（请确认游戏在前台）")

        # 3) 连点加号按钮（主方案）
        print("[buy] 连点加号按钮调整数量...", flush=True)
        fail_count = 0
        for i in range(220):
            input_ctrl.click((_BUY_QTY_PLUS_X, slider_y), self.window_rect)
            time.sleep(0.12)
            if i % 6 == 5:
                after = self._find_qty()
                if after:
                    fail_count = 0
                    print(f"[buy] 数量进度: {after[3]}", flush=True)
                    if done(after):
                        print(f"[buy] 加号后数量已达上限 {after[3]}", flush=True)
                        return
                else:
                    fail_count += 1
                    if fail_count >= 3:
                        raise RuntimeError("加号连点中连续 3 次无法复核数量，已停止（请确认游戏在前台）")
        after = self._find_qty()
        print(f"[buy] 最终数量: {after[3] if after else '未识别'}", flush=True)

    def confirm_buy(self):
        """点击购买按钮（新 UI：哈夫币图标 + 成交价/总价按钮）。

        旧 UI 的购买键是「兑换」，但现在兑换变成了另一个按钮（货币兑换），
        不能再按「兑换」文字点击。购买键位于右侧面板「平均单价」标签正下方
        （硬币图标 + 总价，2026-08-12 实测约 y=0.81）；用平均单价标签做锚点，
        点击其下方固定偏移位置，找不到标签时退回标定固定坐标。
        """
        label = next((h for h in self.finder.find_all("平均单价") if h[0] > 0.6), None)
        if label:
            target = (label[0], min(0.95, label[1] + 0.045))
            print(f"[buy] 锚定「平均单价」下方购买按钮 @ ({target[0]:.3f},{target[1]:.3f})", flush=True)
        else:
            target = COORDS["buy_confirm"]
            print(f"[buy] 未识别到「平均单价」，用固定坐标 {COORDS['buy_confirm']}", flush=True)
        input_ctrl.click(target, self.window_rect)
        time.sleep(0.8)

    def run(self, item_name, expected_price=None, until="done"):
        """完整买入流程。expected_price 为 kkrb 最新价（用于防错买）。
        until: trade/ammo/list/detail/qty/done —— 真实点击到该步骤前停止（演练用）。
        """
        guard = focus.GameWindow()
        if not guard.detect():
            raise RuntimeError("未找到游戏窗口，拒绝操作")
        focus.ensure_privilege(guard)
        try:
            self._item_name = item_name
            print(f"[focus] 锁定窗口: {guard.title!r} rect={guard.rect}", flush=True)
            guard.activate()
            time.sleep(0.5)
            input_ctrl.GUARD = guard
            self.window_rect = guard.rect
            self._debug_shot("0_before_nav")
            self.open_trading_house()
            if until == "trade":
                return
            self.select_ammo()
            self._debug_shot("2_after_ammo")
            if until == "ammo":
                return
            self.search(item_name, expected_price=expected_price)
            self._debug_shot("3_after_search")
            if until == "list":
                return
            self.open_first_result(item_name)
            self._debug_shot("4_after_result")
            self.verify_detail(expected_price)
            if until == "detail":
                return
            self.set_qty_max()
            if until == "qty":
                return
            self.confirm_buy()
        except Exception as e:
            if "fail-safe" in str(e).lower() or "failsafe" in str(e).lower():
                input_ctrl.popup_error(
                    "df_trader 买入失败",
                    "检测到鼠标停在屏幕角落（PyAutoGUI fail-safe 触发）。\n"
                    "请把鼠标移回屏幕中间后重新运行。"
                )
            else:
                input_ctrl.popup_error("df_trader 买入失败", str(e))
            raise
        finally:
            input_ctrl.release_modifiers()
