"""屏幕元素检测：对一张截图（或实时屏幕）OCR 并提取关键 UI 元素。
用于：dryrun 只读验证、买入/卖出状态机的状态确认。
"""
import re

from config import COORDS
from execution.finder import Finder


class ScreenDetector:
    def __init__(self, finder=None):
        self.finder = finder or Finder()
        self.size = None

    def detect(self, img=None):
        """img 为 BGR numpy 或 None（实时截图）。返回 dict。"""
        scan = self.finder.scan(img)
        self.size = (self.finder.last_w, self.finder.last_h)
        out = {
            "size": self.size,
            "texts": scan,
            "nav_trade": self._exact("交易行"),
            "nav_storage": self._exact("仓库"),
            "tab_buy": self._exact("购买"),
            "tab_sell": self._exact("出售"),
            "search_box": self.finder.find("请输入想要查找的商品"),
            "cat_ammo": self.finder.find("弹药"),
            "detail_lowest": self.finder.find("在售最低价"),
            "buy_confirm": self.finder.find("兑换"),
            "sell_dialog_marker": self.finder.find("军需处回收价"),
            "sell_panel_marker": self.finder.find("上架物品"),
            "expected_income": self.finder.find("预计总收益"),
            "sell_btn": self.finder.find("出售"),
            "split_btn": self.finder.find("拆分"),
            "back_btn": self.finder.find("返回"),
        }
        # 在售最低价数值：紧邻 "在售最低价" 右侧的数字
        out["detail_price_value"] = self._price_near(scan, "在售最低价", dx0=0.02, dx1=0.16, ytol=0.015)
        # 上架面板在售最低价数值
        out["sell_price_value"] = self._price_near(scan, "在售最低价", dx0=0.02, dx1=0.20, ytol=0.02)
        # 数量信息（如 1/200）
        out["qty_text"] = self._find_qty(scan)
        # 档位条：屏幕下半部横向排开的数字
        out["ladder_numbers"] = self._find_ladder(scan)
        return out

    def _exact(self, label):
        """精确匹配（避免「交易行税后价」「购买数」等误报）。"""
        return next((h for h in self.finder.find_all(label, contains=False) if h[3].strip() == label), None)

    @staticmethod
    def _price_near(scan, label, dx0, dx1, ytol):
        cands = [t for t in scan if label in t[0]]
        if not cands:
            return None
        lx, ly = cands[0][1], cands[0][2]
        nums = []
        for text, cx, cy, conf in scan:
            digits = text.replace(",", "").replace(".", "")
            if not digits.isdigit() or not digits:
                continue
            if abs(cy - ly) <= ytol and dx0 <= (cx - lx) <= dx1:
                nums.append((int(text.replace(",", "")), cx, cy, conf, text))
        if not nums:
            # 标签与数值被 OCR 合并成一行（如「在售最低价:,456」）时，从标签文本提取末尾数字
            m = re.search(r"(\d[\d,\.]*)$", cands[0][0])
            if m:
                val = int(m.group(1).replace(",", "").split(".")[0])
                return (val, lx, ly, 1.0, cands[0][0])
        if not nums:
            return None
        nums.sort(key=lambda p: abs(p[1] - lx))
        return nums[0]

    @staticmethod
    def _find_qty(scan):
        for text, cx, cy, conf in scan:
            if "/" in text and text.replace("/", "").isdigit():
                return (text, cx, cy, conf)
        return None

    @staticmethod
    def _find_ladder(scan):
        out = []
        for text, cx, cy, conf in scan:
            digits = text.replace(",", "")
            if digits.isdigit() and len(digits) >= 3 and cy > 0.55:
                out.append((int(digits), cx, cy, conf, text))
        out.sort(key=lambda p: (p[2], p[1]))
        return out
