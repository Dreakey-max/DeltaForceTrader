"""卖出状态机：仓库 → 找子弹 → 出售 → 上架弹窗 → 最低档 → 上架确认。"""
import re
import time
import ctypes

from config import COORDS, IN_GAME, SELL_LADDER_INDEX
from execution import input_ctrl
from execution import focus
from execution import win_ocr
from execution.detect import ScreenDetector
from execution.finder import Finder
from execution.lobby import at_storage, ensure_lobby, wait_nav_settle


# 卖出开始时游戏可能还在启动（实测 16:43 曾在窗口出现前就触发卖出）：
# 等真正的游戏窗口（UnrealWindow/三角洲标题）出现，绝不退回“面积最大窗口”。
GAME_WINDOW_WAIT = 180.0
GAME_WINDOW_POLL = 5.0


# winocr 在仓库小格子里常见的数字/字母误读（如 7.62x39mm → 7乇2x3gmmPS）
_OCR_CONFUSIONS = {
    "乇": "6", "巳": "8", "囗": "0", "〇": "0",
    "g": "9", "q": "9", "o": "0", "l": "1", "i": "1",
    "s": "5", "z": "2", "×": "x", "乂": "x", "＊": "*",
}

# 仓库右侧网格几何（1920x1080 实测）：固定 9 列；每格内名称在上、数量在下，
# 数量行 y 每行间隔约 0.0595，名称行在数量行上方约 0.043。
_GRID_X0 = 0.620
_GRID_X1 = 0.985
_GRID_COLS = 9
_GRID_ROW_SPACING = 0.0595
_GRID_FIRST_COUNT_Y = 0.174

# 上架物品面板：出售数量滑块（2026-08-13 实测校准，1920x1080）
# 轨道 x≈0.605~0.756, y≈0.516；左侧减号 (0.581,0.516)，右侧加号 (0.785,0.516)
_SELL_QTY_X0 = 0.605   # 滑块轨道左端
_SELL_QTY_X1 = 0.756   # 滑块轨道右端
_SELL_QTY_Y = 0.516    # 滑块轨道 y
_SELL_QTY_MINUS = (0.581, 0.516)  # 数量减号按钮
_SELL_QTY_PLUS = (0.785, 0.516)   # 数量加号按钮
# 数量值文字 "X/78" 的固定区域（轨道上方），win_ocr 实测稳定
_SELL_QTY_TEXT = (0.55, 0.72, 0.44, 0.52)  # x0, x1, y0, y1
# 「预期收入」旁问号图标（用户绿4标注 (1399,700)→(0.730,0.649)），悬停提示会盖住附近区域
_SELL_HELP_ICON = (0.730, 0.649)
_SELL_HELP_RADIUS = 0.030
# 上架物品面板：价格滑块（2026-08-13 实测）：轨道 x≈0.604~0.763, y≈0.596；
# 减号每点一次 -6，最低钳制在「在售最低价」；加号 (0.778,0.596)
_SELL_PRICE_MINUS = (0.589, 0.596)
# 售价输入框区域（用于 OCR 校验）
_SELL_PRICE_BOX = (0.58, 0.78, 0.56, 0.63)  # x0, x1, y0, y1


def _alias_matches(text, alias):
    """宽松别名匹配：精确子串 → OCR 误读归一后子串 → 去空格子串 → 口径数字串顺序匹配。"""
    a = alias.lower()
    t = text.lower()
    if a in t:
        return True
    t2 = "".join(_OCR_CONFUSIONS.get(ch, ch) for ch in t)
    if a in t2:
        return True
    t3 = "".join(t2.split())  # 去掉空格：winocr 常把 "RN" 读成 "R N—"
    if a in t3:
        return True
    digits = "".join(ch for ch in a if ch.isdigit())
    if len(digits) >= 3:
        pattern = r"\D*".join(re.escape(ch) for ch in digits)
        if re.search(pattern, t3):
            return True
    return False


def _popup_not_found(item_name):
    """最后仍未找到目标弹药时，弹出系统提示框给用户。"""
    msg = f"未识别存在目标弹药：{item_name}\n仓库右侧网格内未找到（请确认子弹在仓库可见区域内）。"
    try:
        ctypes.windll.user32.MessageBoxW(0, msg, "df_trader - 未找到目标弹药", 0x40)
    except Exception as e:
        print(f"[popup] 弹窗失败: {e}", flush=True)


class SellBot:
    def __init__(self, window_rect=None):
        self.window_rect = window_rect
        self.finder = Finder()
        self.det = ScreenDetector(self.finder)

    def _wait_text(self, keywords, timeout=8.0, step=None):
        if input_ctrl.DRY_RUN:
            print(f"[dry] 等待界面文字 {keywords}（模拟命中；dry 不点击，界面不会变化）", flush=True)
            return (0.5, 0.5, 1.0, keywords[0])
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

    def _debug_mark(self, tag, rel_xy):
        """截屏并在目标位置画红圈，用于 dry 演练核对坐标。"""
        import numpy as np
        import pyautogui
        import cv2

        # pyautogui 截图为 RGB，转成 BGR 以匹配 win_ocr/cv2 的通道约定
        img = np.array(pyautogui.screenshot())[..., ::-1].copy()
        h, w = img.shape[:2]
        px, py = int(rel_xy[0] * w), int(rel_xy[1] * h)
        cv2.circle(img, (px, py), 22, (0, 0, 255), 4)
        cv2.circle(img, (px, py), 5, (0, 0, 255), -1)
        cv2.imwrite(f"bot_{tag}.png", img)
        print(f"[debug] 已保存 bot_{tag}.png（红圈=目标位置）", flush=True)

    def _debug_dump_ocr(self, path):
        """把当前 finder.last 的全部 OCR 行（文本 + 相对坐标）存成 UTF-8 文本，供面板校准。"""
        try:
            with open(path, "w", encoding="utf-8") as f:
                for t, cx, cy, c in getattr(self.finder, "last", []):
                    f.write(f"{cx:.3f} {cy:.3f} {c:.2f} {t}\n")
            print(f"[debug] OCR 文本已保存 {path}（{len(self.finder.last)} 行）", flush=True)
        except Exception as e:
            print(f"[debug] OCR 保存失败: {e}", flush=True)

    def _scan_right_grid(self):
        """对右侧仓库网格逐格放大识别。

        整区 3x OCR 会把第 1 行 9 个 7.62x39 合并成一行，第 2/3 行的
        “RN”“9x39” 等小字直接漏掉；改为：
          1) 整区 3x OCR 找每行底部的数量数字（60/20，识别很稳定）当行锚点；
          2) 按固定 9 列网格逐格裁剪、放大 5 倍后单独 OCR 名称文字；
          3) 坐标统一换算回全屏相对坐标（0~1）。
        easyocr 引擎太慢，保持原来的整区一次扫描兜底。
        """
        import numpy as np
        import pyautogui
        import cv2

        # pyautogui 截图为 RGB，转成 BGR 以匹配 win_ocr/cv2 的通道约定
        img = np.array(pyautogui.screenshot())[..., ::-1].copy()
        h, w = img.shape[:2]
        x0, x1 = int(w * 0.55), int(w * 1.00)
        y0, y1 = int(h * 0.07), int(h * 0.97)
        crop = img[y0:y1, x0:x1]
        crop_big = cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        self.finder.scan(crop_big)
        whole = []
        for text, cx, cy, conf in self.finder.last:
            whole.append((text, x0 / w + cx * (x1 - x0) / w,
                          y0 / h + cy * (y1 - y0) / h, conf))
        if self.finder.engine == "win":
            rows = self._grid_row_anchors(whole)
            out = self._scan_cells_win(img, rows)
        else:
            # easyocr 兜底：没有格信息，点击位置退回文字位置
            out = [(t, cx, cy, conf, cx, cy) for t, cx, cy, conf in whole]
        self.finder.last = out
        self.finder.last_w, self.finder.last_h = w, h
        return out

    @staticmethod
    def _grid_row_anchors(texts, min_count=2):
        """从整区 OCR 结果里提取“数量行”y 坐标（60/20 等 1~3 位纯数字），作为行锚点。"""
        ys = []
        for text, cx, cy, conf in texts:
            t = text.strip()
            if t.isdigit() and 1 <= len(t) <= 4 and 0.10 <= cy <= 0.95:
                ys.append(cy)
        ys.sort()
        clusters = []
        for y in ys:
            if clusters and y - clusters[-1][-1] <= 0.010:
                clusters[-1].append(y)
            else:
                clusters.append([y])
        anchors = [sum(c) / len(c) for c in clusters if len(c) >= min_count]
        if not anchors:
            anchors = [_GRID_FIRST_COUNT_Y + i * _GRID_ROW_SPACING for i in range(8)]
        # 每个锚点上下各补一行，防个别行的数量字没被整区 OCR 读到
        rows = set()
        for a in anchors:
            for k in (-1, 0, 1):
                y = a + k * _GRID_ROW_SPACING
                if 0.08 <= y <= 0.97:
                    rows.add(round(y, 4))
        # 合并 0.01 内的重复行
        rows = sorted(rows)
        merged = []
        for y in rows:
            if merged and y - merged[-1] <= 0.010:
                continue
            merged.append(y)
        return merged

    @staticmethod
    def _scan_cells_win(img, row_ys):
        """按固定 9 列 + 行锚点逐格裁剪，放大 5 倍识别名称文字。

        名称文字（如 7.62x39）比格子还宽，直接按格裁会截断；
        所以按“格中心 + 1.6 倍格宽”的窗口裁剪，让文字完整进入画面，
        相邻格重叠造成的重复文本对匹配无影响。
        返回 (text, cx, cy, conf, click_x, click_y)：click_* 是该格中心，
        供 live 模式点击，避免 OCR 文字位置落在格子边界上。
        """
        import cv2
        h, w = img.shape[:2]
        dx = (_GRID_X1 - _GRID_X0) / _GRID_COLS
        out = []
        for count_y in row_ys:
            name_y0 = count_y - 0.070
            name_y1 = count_y - 0.012
            if name_y0 < 0.04 or name_y1 > 0.98:
                continue
            y0px, y1px = int(name_y0 * h), int(name_y1 * h)
            for c in range(_GRID_COLS):
                center = _GRID_X0 + (c + 0.5) * dx
                click_x = center
                click_y = count_y - 0.020  # 名称行与数量行之间的图标中心
                half = dx * 1.6 / 2
                cx0 = max(0.0, center - half)
                cx1 = min(1.0, center + half)
                cell = img[y0px:y1px, int(cx0 * w):int(cx1 * w)]
                if cell.size == 0:
                    continue
                cell_big = cv2.resize(cell, None, fx=5, fy=5,
                                      interpolation=cv2.INTER_CUBIC)
                for text, rcx, rcy, conf in win_ocr.scan(cell_big):
                    out.append((text,
                                cx0 + rcx * (cx1 - cx0),
                                name_y0 + rcy * (name_y1 - name_y0),
                                conf, click_x, click_y))
        return out

    def open_storage(self):
        print("[step] 点击仓库导航", flush=True)
        print(f"[focus] 游戏窗口: {input_ctrl.GUARD.title if input_ctrl.GUARD else '未锁定'}", flush=True)
        # 从大厅开始：多子弹连跑/链式买卖后可能停在仓库、上架界面或交易行详情页，
        # 详情页没有顶部导航，必须先用 ESC 退到大厅（仓库本身就是大厅层级，直接放行）
        ensure_lobby(self.finder, allow_storage=True)
        if at_storage(self.finder):
            print("[sell] 已在仓库界面，跳过导航点击", flush=True)
            self._debug_shot("s1_after_storage")
            return
        if input_ctrl.DRY_RUN:
            input_ctrl.click(COORDS["nav_storage"], self.window_rect)
            self._debug_shot("s1_after_storage")
            return
        # 用大厅标定的固定坐标（323/1917, 52/1078）点仓库按钮：
        # 先等大厅入场动画停稳，避免点空。
        wait_nav_settle(self.finder, "仓库")
        for attempt in range(1, 4):
            print(f"[sell] 点击仓库导航（固定坐标 {COORDS['nav_storage']}，第 {attempt}/3 次）", flush=True)
            input_ctrl.click(COORDS["nav_storage"], self.window_rect)
            self._debug_shot("s1_after_storage")
            if self._wait_text(["装备价值", "胸挂"], step="storage"):
                return
            print("[sell] 仓库未立即打开，回大厅后重试导航点击", flush=True)
            input_ctrl.press("esc")
            ensure_lobby(self.finder, allow_storage=True)
            wait_nav_settle(self.finder, "仓库")
        raise RuntimeError("仓库未打开")

    def find_bullet(self, item_name):
        """直接在仓库右侧网格里找目标子弹（不点弹药箱、不拖滚动条）：
        放大扫右侧网格 → 口径别名匹配 → 点击 → 详情面板「型号校验」确认。
        部分弹种在仓库里只显示型号缩写（如 45-70 RN 只显示 RN），
        所以候选按 口径+型号 > 仅型号 > 仅口径 排序；
        网格小字常读不到型号后缀（PS/BP 等），同口径多弹种时靠面板确认区分；
        点击后面板未出现目标型号则 ESC 换下一个候选。"""
        aliases = IN_GAME.get(item_name, {}).get("grid", [item_name])
        verify = IN_GAME.get(item_name, {}).get("verify", [])
        candidates = []
        # winocr 对小字（如 RN）偶发漏读，同一界面最多重扫 2 次再判定未找到
        for attempt in range(2):
            candidates = []
            for text, cx, cy, conf, click_x, click_y in self._scan_right_grid():
                if not (0.10 <= cy <= 0.95) or cx > 0.98:
                    continue
                hit_alias = any(_alias_matches(text, a) for a in aliases)
                hit_verify = any(_alias_matches(text, v) for v in verify)
                if not (hit_alias or hit_verify):
                    continue
                # 3=口径+型号都命中；2=仅型号（如 RN 缩写，型号是强信号）；1=仅口径（兜底，点击后靠面板校验）
                score = (2 if hit_verify else 0) + (1 if hit_alias else 0)
                candidates.append((score, text, cx, cy, click_x, click_y))
            if candidates:
                break
            if attempt < 2:
                print(f"[sell] 网格扫描第 {attempt + 1} 次未命中 {item_name}，重扫一次", flush=True)
        if not candidates:
            _popup_not_found(item_name)
            raise RuntimeError(
                f"仓库右侧网格未找到 {item_name}（别名 {aliases}），请确认子弹在仓库可见区域内"
            )
        # 重叠扫描窗口会产出同一格子的重复候选，按点击坐标去重（保留分数最高的）
        seen = {}
        for cand in candidates:
            key = (round(cand[4], 3), round(cand[5], 3))
            if key not in seen or cand[0] > seen[key][0]:
                seen[key] = cand
        candidates = list(seen.values())
        candidates.sort(key=lambda c: -c[0])
        detail = ", ".join(
            f"{t}@{cx:.2f},{cy:.2f}->({tx:.2f},{ty:.2f})({ {3: '口径+型号', 2: '仅型号', 1: '仅口径'}[s] })"
            for s, t, cx, cy, tx, ty in candidates[:5]
        )
        print(f"[sell] 仓库网格候选 {len(candidates)} 个: {detail}", flush=True)
        for i, (score, text, cx, cy, click_x, click_y) in enumerate(candidates, 1):
            if input_ctrl.DRY_RUN:
                print(f"[dry] 仓库网格命中目标: {text!r} @ ({click_x:.3f},{click_y:.3f})（红圈标记，不点击）",
                      flush=True)
                self._debug_mark(f"dry_bullet_{item_name.replace('/', '_')}", (click_x, click_y))
                return True
            print(f"[sell] 仓库网格命中: {text!r} @ ({click_x:.3f},{click_y:.3f})", flush=True)
            input_ctrl.click((click_x, click_y), self.window_rect)
            time.sleep(0.8)
            self._debug_shot(f"s2_click_{i}")
            self.finder.scan()
            self._debug_dump_ocr(f"_panel_after_click_{i}.txt")
            if self._panel_confirmed(aliases, verify):
                return True
            print("[warn] 点击后详情面板未出现目标型号，ESC 换下一个候选", flush=True)
            input_ctrl.press("esc")
            time.sleep(0.8)
        _popup_not_found(item_name)
        raise RuntimeError(
            f"仓库右侧网格候选均已点击但详情面板未确认型号 {item_name}，请人工检查"
        )

    def _panel_confirmed(self, aliases, verify):
        """点击后详情面板确认目标子弹：
        存在 verify（型号，如 PS/BP）时必须命中 verify，避免同口径不同型号点错；
        无 verify 时退回口径别名匹配。"""
        keywords = verify or aliases
        self.finder.scan()
        for kw in keywords:
            for text, cx, cy, conf in self.finder.last:
                if _alias_matches(text, kw) and cx > 0.55 and cy < 0.30:
                    return True
        return False

    def open_sell_panel(self):
        """点击右侧面板「出售」。出售按钮位置随物品类型变化且 OCR 不稳定，
        采用候选方案依次尝试，直到上架弹窗/面板出现：
        1) OCR 完整「出售」文字（右半屏 y>0.3）
        2) OCR 单个「出」字（常被读成半个字）
        3) 锚定「拆分」按钮，点击其正上方一栏（两套实测布局中出售都在拆分上方 37px）
        4) 固定坐标 item_sell_btn (1252,624)
        """
        if input_ctrl.DRY_RUN:
            print("[dry] 右侧面板「出售」：移动鼠标过去（不点击）", flush=True)
            input_ctrl.click(COORDS["item_sell_btn"], self.window_rect)
            self._debug_mark("dry_sell", COORDS["item_sell_btn"])
            return True
        self.finder.scan()
        candidates = []
        for h in self.finder.find_all("出售"):
            if h[2] > 0.30 and h[3].strip() != "出售总价" and h[1] > 0.3:
                candidates.append(((h[0], h[1]), f"OCR出售[{h[3]}]"))
        for h in self.finder.find_all("出", contains=False):
            if h[2] > 0.40 and h[3].strip() == "出" and h[1] > 0.5:
                candidates.append(((h[0], h[1]), "OCR单字出"))
        split = next((h for h in self.finder.find_all("拆分") if h[1] > 0.3 and h[0] > 0.55), None)
        if split:
            candidates.append(((split[0], split[1] - 0.035), "拆分上方推导"))
        candidates.append((COORDS["item_sell_btn"], "固定坐标"))
        for (cx, cy), src in candidates:
            print(f"[sell] 尝试出售按钮: {src} ({cx:.3f},{cy:.3f})")
            input_ctrl.click((cx, cy), self.window_rect)
            time.sleep(1.0)
            self.finder.scan()
            if (self.finder.find("军需处回收价") or self.finder.find("上架物品")
                    or self.finder.find("预期收入")):
                return True
            print("[warn] 点击后未出现上架界面，ESC 后换下一个候选", flush=True)
            input_ctrl.press("esc")
            time.sleep(0.6)
        return False

    def confirm_first_dialog(self):
        """上架弹窗（军需处回收价对比）：点「上架」。
        部分情况下点「出售」后直接进入上架物品面板，此时跳过本步。
        """
        if input_ctrl.DRY_RUN:
            print("[dry] 模拟：上架弹窗出现并点击「上架」", flush=True)
            return
        deadline = time.time() + 8.0
        while time.time() < deadline:
            self.finder.scan()
            if self.finder.find("军需处回收价"):
                btn = [h for h in self.finder.find_all("上架") if h[1] > 0.40]
                if btn:
                    input_ctrl.click((btn[0][0], btn[0][1]), self.window_rect)
                else:
                    input_ctrl.click(COORDS["sell_dialog"], self.window_rect)
                time.sleep(1.0)
                return
            if (self.finder.find("上架物品") or self.finder.find("预计总收益")
                    or self.finder.find("预期收入")):
                print("[skip] 已直接进入上架物品面板，跳过上架弹窗")
                return
            time.sleep(0.8)
        raise RuntimeError("未出现上架弹窗（未检测到「军需处回收价」或「上架物品」）")

    def set_sell_qty_max(self, target_qty=None, fraction=None):
        """上架物品面板：把出售数量设为目标值。
        fraction 优先：按总数比例（如 0.25 = 卖出总数的 1/4，滑块 25% 处）；
        否则 target_qty 指定绝对值；都没有则卖整组（最大）。
        2026-08-13 新面板：数量由滑块控制（无键盘输入框），点击轨道目标比例即生效，
        数量值文字 X/Y 在轨道上方固定区域，OCR 稳定；加减号每点一次 ±1。
        策略：点击轨道 → OCR 读回 → 按偏差修正 → 少量偏差用加减号微调。
        """
        if input_ctrl.DRY_RUN:
            print("[dry] 模拟：把出售数量滑块拖到目标（不点击）", flush=True)
            input_ctrl.drag(((_SELL_QTY_X0 + _SELL_QTY_X1) / 2, _SELL_QTY_Y),
                            (_SELL_QTY_X1, _SELL_QTY_Y), duration=0.4)
            return

        def read_qty(scan=True):
            if scan:
                self.finder.scan()
            # 数量值 "60/805" 固定区域（x 0.55~0.72, y 0.44~0.52）；
            # 排除右侧「使用售位: 1/5」（x≈0.75+）。
            # 全屏 OCR 对小字易误读（"805"→"8C5"），要求 X/Y 端锚定 + 上限合理性，
            # 读不到再走精确裁剪放大 OCR。
            tx0, tx1, ty0, ty1 = _SELL_QTY_TEXT
            for t, cx, cy, c in self.finder.last:
                if not (tx0 <= cx <= tx1 and ty0 <= cy <= ty1):
                    continue
                t2 = "".join(t.split()).replace(",", "")
                m = re.search(r"(\d+)\s*/\s*(\d+)\s*$", t2)
                if m and 1 <= int(m.group(2)) <= 100000 \
                        and int(m.group(2)) >= int(m.group(1)):
                    return int(m.group(1)), int(m.group(2)), t
            # 精确裁剪放大 12x 重读（win_ocr 对放大后的小字稳定）
            import numpy as np
            import pyautogui
            import cv2

            img = np.array(pyautogui.screenshot())[..., ::-1].copy()
            h, w = img.shape[:2]
            crop = img[int(ty0 * h):int(ty1 * h), int(tx0 * w):int(tx1 * w)]
            big = cv2.resize(crop, None, fx=12, fy=12, interpolation=cv2.INTER_CUBIC)
            for t, cx, cy, c in win_ocr.scan(big):
                t2 = "".join(t.split()).replace(",", "")
                m = re.search(r"(\d+)\s*/\s*(\d+)\s*$", t2)
                if m and 1 <= int(m.group(2)) <= 100000 \
                        and int(m.group(2)) >= int(m.group(1)):
                    return int(m.group(1)), int(m.group(2)), t
            # 兜底：面板上半区任意 X/Y
            for t, cx, cy, c in self.finder.last:
                t2 = "".join(t.split()).replace(",", "")
                m = re.search(r"(\d+)\s*/\s*(\d+)\s*$", t2)
                if m and 0.45 <= cx <= 0.75 and 0.42 <= cy <= 0.60 \
                        and 1 <= int(m.group(2)) <= 100000 \
                        and int(m.group(2)) >= int(m.group(1)):
                    return int(m.group(1)), int(m.group(2)), t
            return None

        def close_enough(after, target, tol):
            return after is not None and abs(after[0] - target) <= tol

        # 先把鼠标从「?」等图标上挪开，收起悬停提示，避免提示盖住数量条
        input_ctrl.move_neutral()
        time.sleep(0.8)  # 等面板稳定，避免刚打开时 OCR 读不到数量
        self.finder.scan()
        self._debug_shot("sell_qty_panel")
        self._debug_dump_ocr("_sell_qty_ocr.txt")
        before = read_qty(scan=False)
        for _ in range(2):
            if before:
                break
            time.sleep(0.6)
            before = read_qty()
        cap = before[1] if before else None
        tol = max(1, int(round(cap * 0.01))) if cap else 1
        if fraction is not None:
            target = max(1, int(round(cap * fraction))) if cap else None
            target_desc = f"{fraction:.0%}（{target}/{cap}）" if target else "未识别上限"
        else:
            target = target_qty if target_qty is not None else cap
            if cap is not None and target is not None:
                target = min(target, cap)
            target_desc = str(target)
        if target is None:
            raise RuntimeError("未识别到出售数量上限，无法确定目标数量，已停止")
        print(f"[sell] 出售数量: {before[2] if before else '未识别'}（目标 {target_desc}）", flush=True)
        if before is not None and before[0] == target:
            print(f"[sell] 数量已是目标 {before[2]}", flush=True)
            return

        track = _SELL_QTY_X1 - _SELL_QTY_X0
        want_frac = min(1.0, max(0.0, target / cap)) if cap else 1.0
        # 轨道点击有像素级非线性（实测 20% 处可偏 4%），
        # 偏差 ≤1% 上限时交给加减号精确微调；最终以 ±1 校验，避免少挂/多挂。
        fine_th = max(1, int(round(cap * 0.01))) if cap else 1
        track_x = _SELL_QTY_X0 + track * want_frac
        for attempt in range(1, 4):
            print(f"[sell] 点击数量轨道 {want_frac:.0%}（第 {attempt}/3 次，x={track_x:.3f}）", flush=True)
            input_ctrl.click((track_x, _SELL_QTY_Y), self.window_rect)
            time.sleep(0.7)
            after = read_qty()
            if after is None or not cap:
                print("[sell] 点击后读不到数量，重试", flush=True)
                continue
            diff = target - after[0]
            if diff == 0:
                print(f"[sell] 点击轨道后数量已达目标 {after[2]}", flush=True)
                return
            if abs(diff) <= fine_th:
                print(f"[sell] 数量 {after[0]}/{after[1]}，偏差 {diff} 进入加减号微调", flush=True)
                break
            # 按偏差半量修正，防过冲
            delta_frac = (target / cap - after[0] / cap) * 0.5
            track_x = _SELL_QTY_X0 + track * min(1.0, max(0.0, target / cap + delta_frac))
            print(f"[sell] 数量 {after[0]}/{after[1]}，修正轨道 x→{track_x:.3f}", flush=True)
        # 2) 加减号精确微调（每点一次 ±1，最多 12 次）
        for _ in range(12):
            after = read_qty()
            if after is None:
                break
            diff = target - after[0]
            if diff == 0:
                break
            if abs(diff) > 10:
                break  # 偏差过大，交给最终校验报错
            btn = _SELL_QTY_PLUS if diff > 0 else _SELL_QTY_MINUS
            input_ctrl.click(btn, self.window_rect)
            time.sleep(0.3)
        after = read_qty()
        print(f"[sell] 最终数量: {after[2] if after else '未识别'}", flush=True)
        if not close_enough(after, target, 1):
            raise RuntimeError(
                f"未能把出售数量设到目标值 {target}±1（最后读到 {after[2] if after else '未识别'}），"
                "为避免误上架已停止，请人工检查上架面板"
            )

    def _read_sell_price(self):
        """OCR 售价输入框内的数字（输入框实测 x 0.621~0.762, y 0.570~0.618）。"""
        self.finder.scan()
        x0, x1, y0, y1 = 0.60, 0.78, 0.575, 0.625
        for t, cx, cy, c in self.finder.last:
            if x0 <= cx <= x1 and y0 <= cy <= y1 and t.strip().isdigit():
                return int(t.strip())
        return None

    def _read_sell_income(self):
        """OCR「预期收入/预计总收益」右侧的到账数字。"""
        self.finder.scan()
        labels = [h for h in self.finder.find_all("收入")]
        if not labels:
            labels = [h for h in self.finder.find_all("总收")]
        for h in sorted(labels, key=lambda p: (p[1], p[0])):
            lx, ly = h[0], h[1]
            for t, cx, cy, c in self.finder.last:
                digits = t.replace(",", "").replace(".", "")
                if digits.isdigit() and len(digits) >= 3:
                    if lx - 0.02 <= cx <= lx + 0.28 and abs(cy - ly) <= 0.035:
                        return int(digits)
        return None

    def _find_price_gold_bar(self):
        """在价格柱状图中找金色柱（当前价格所在档位的指示条），返回其中心相对坐标。
        2026-08-13 实测：柱状图在面板左下，金色横条随价格移动——
        价格在最低档时金柱在第一根（x≈0.23~0.28, y≈0.675），
        价格升高后金柱移到第二根及以后（x≈0.30+）。点击金柱可把价格吸附到该档位。"""
        import numpy as np
        import pyautogui

        img = np.array(pyautogui.screenshot())[..., ::-1].copy()
        h, w = img.shape[:2]
        x0, x1 = int(0.15 * w), int(0.62 * w)
        y0, y1 = int(0.65 * h), int(0.71 * h)
        bgr = img[y0:y1, x0:x1].astype(np.int16)
        r, g, b = bgr[..., 2], bgr[..., 1], bgr[..., 0]
        gold = (r > 120) & (g > 90) & (b < 150) & (r > b + 30)
        ys, xs = np.where(gold)
        if len(xs) < 30:
            return None
        # 按 x 聚类（间隔 >10px 视为新簇），取像素最多的最左簇
        order = np.argsort(xs)
        xs_s, ys_s = xs[order], ys[order]
        clusters = [[xs_s[0], xs_s[0], ys_s[0], ys_s[0], 1]]
        for xv, yv in zip(xs_s[1:], ys_s[1:]):
            c = clusters[-1]
            if xv - c[1] <= 10:
                c[1] = xv
                c[3] = max(c[3], yv)
                c[4] += 1
            else:
                clusters.append([xv, xv, yv, yv, 1])
        best = max(clusters, key=lambda c: c[4])
        cx = x0 + (best[0] + best[1]) // 2
        cy = y0 + (best[2] + best[3]) // 2
        return (cx / w, cy / h)

    def set_low_price(self):
        """上架面板：把售价设为「在售最低价」（第一根金色柱）。
        2026-08-13 实测：金色柱 = 当前价格所在档位；点减号让价格下降，
        当金色柱移到第一根（最左，最低价档）时点击它锁定价格，
        避免减号钳到低于市价的非档位价（如 495）。
        找不到/未移到第一根时退回点减号钳制。
        """
        input_ctrl.move_neutral()
        hit = self._wait_text(["预期收入", "上架物品"], step="sell_panel")
        if not hit:
            raise RuntimeError("未出现上架物品面板")
        clicked = False
        for i in range(15):
            input_ctrl.move_neutral()  # 收起减号按钮悬停提示，避免盖住柱状图
            time.sleep(0.4)
            bar = self._find_price_gold_bar()
            if bar is not None and bar[0] < 0.28:
                # 金柱已到第一根（最低价档），点击锁定
                print(f"[sell] 点击第一根最低价柱 {tuple(round(float(v), 3) for v in bar)}", flush=True)
                input_ctrl.click(bar, self.window_rect)
                time.sleep(0.8)
                clicked = True
                # 锁定最低档后再点两次减号，把价格压到最低价之下（用户要求，避免挂单排不上）
                print("[sell] 连点两次减号，价格压到最低价之下", flush=True)
                for _ in range(2):
                    input_ctrl.click(_SELL_PRICE_MINUS, self.window_rect)
                    time.sleep(0.45)
                break
            # 还没到最低档，继续点减号（实测每次 -6）
            input_ctrl.click(_SELL_PRICE_MINUS, self.window_rect)
            time.sleep(0.45)
        if not clicked:
            # 兜底：点减号直到价格不再下降
            print("[sell] 未找到金色最低价柱，退回点减号钳制", flush=True)
            prev = None
            for i in range(5):
                price = self._read_sell_price()
                if price is not None and price == prev:
                    break
                prev = price
                input_ctrl.click(_SELL_PRICE_MINUS, self.window_rect)
                time.sleep(0.45)
        price_after = self._read_sell_price()
        income = self._read_sell_income()
        print(f"[sell] 最低档售价: {price_after or '未识别'}（应等于最低价柱）", flush=True)
        print(f"[sell] 预期收入: {income or '未识别'}", flush=True)

    def confirm(self):
        """上架面板确认：找 y>0.5 的「上架」按钮（标题「上架物品」在 y≈0.24）。
        点击后必须验证面板关闭（「上架物品/预计总收益」消失），否则视为未上架成功并报错。"""
        input_ctrl.move_neutral()
        self.finder.scan()
        # 按钮在面板下方（y≈0.69），标题「上架物品」在 y≈0.23，按 y 过滤
        btn = [h for h in self.finder.find_all("上架") if h[1] > 0.50]
        btn.sort(key=lambda h: -h[1])
        # 从下方绕行点击，避免鼠标路径经过「?」图标触发悬停提示
        via = (0.68, 0.80)
        if btn:
            input_ctrl.click((btn[0][0], btn[0][1]), self.window_rect, via=via)
        else:
            input_ctrl.click(COORDS["sell_confirm"], self.window_rect, via=via)
        time.sleep(1.2)
        for _ in range(3):
            self.finder.scan()
            if not (self.finder.find("上架物品") or self.finder.find("预计总收益")
                    or self.finder.find("预期收入")):
                print("[sell] 上架面板已关闭，确认上架成功", flush=True)
                return
            time.sleep(0.8)
        raise RuntimeError("点击「上架」后面板未关闭，上架未确认成功，请人工检查")

    def run(self, item_name, until="done", qty=None, fraction=None):
        """until: storage/bullet/sell_panel/ladder/done —— 真实点击到该步骤前停止（演练用）。"""
        guard = focus.GameWindow()
        if not focus.game_window_exists():
            print(f"[focus] 未检测到三角洲游戏窗口，等待出现（最多 {int(GAME_WINDOW_WAIT)}s）...",
                  flush=True)
            deadline = time.time() + GAME_WINDOW_WAIT
            waited = 0.0
            while time.time() < deadline and not focus.game_window_exists():
                time.sleep(GAME_WINDOW_POLL)
                waited += GAME_WINDOW_POLL
                print(f"[focus] 等待游戏窗口... {int(waited)}s/{int(GAME_WINDOW_WAIT)}s", flush=True)
            if not focus.game_window_exists():
                raise RuntimeError(
                    f"{int(GAME_WINDOW_WAIT)} 秒内未检测到三角洲游戏窗口。"
                    "请确认游戏已启动并进入大厅后重试。"
                )
        if not guard.detect():
            raise RuntimeError("未找到游戏窗口，拒绝操作")
        if not guard.game_matched:
            raise RuntimeError(
                f"未检测到三角洲游戏窗口（当前仅找到 {guard.title!r}），拒绝操作。"
                "请确认游戏已启动并进入大厅后重试。"
            )
        focus.ensure_privilege(guard)
        try:
            print(f"[focus] 锁定窗口: {guard.title!r} rect={guard.rect}", flush=True)
            guard.activate()
            time.sleep(0.5)
            input_ctrl.GUARD = guard
            self.window_rect = guard.rect
            self._debug_shot("s0_before_storage")
            self.open_storage()
            if until == "storage":
                return
            if not self.find_bullet(item_name):
                raise RuntimeError(f"仓库网格中未找到 {item_name}（别名 {IN_GAME.get(item_name, {}).get('grid')}）")
            if until == "bullet":
                return
            if not self.open_sell_panel():
                raise RuntimeError("未打开上架弹窗/面板（出售按钮未命中）")
            self.finder.scan()
            self._debug_shot("sell_panel")
            self._debug_dump_ocr("_sell_panel_ocr.txt")
            if until == "sell_panel":
                return
            self.confirm_first_dialog()
            if until == "sell_dialog":
                return
            self.set_sell_qty_max(target_qty=qty, fraction=fraction)
            if until == "qty":
                return
            self.set_low_price()
            if until == "ladder":
                return
            self.confirm()
        except Exception as e:
            if "fail-safe" in str(e).lower() or "failsafe" in str(e).lower():
                input_ctrl.popup_error(
                    "df_trader 卖出失败",
                    "检测到鼠标停在屏幕角落（PyAutoGUI fail-safe 触发）。\n"
                    "请把鼠标移回屏幕中间后重新运行。"
                )
            else:
                input_ctrl.popup_error("df_trader 卖出失败", str(e))
            raise
        finally:
            # 无论成功还是异常，都补发修饰键抬起，防止游戏漏收 key-up 导致按键粘滞
            input_ctrl.release_modifiers()
