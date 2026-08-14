"""OCR 动态定位：在屏幕上找文字 → 返回相对坐标，替代固定坐标。"""
import os

import cv2
import numpy as np

from config import OCR_MODEL_DIR
from execution import win_ocr
os.environ.setdefault("EASYOCR_MODULE_PATH", OCR_MODEL_DIR)


def _load_easyocr():
    """延迟加载 easyocr：torch DLL 加载失败时给出可读错误，避免拖垮整个机器人。"""
    import easyocr  # 必须在 EASYOCR_MODULE_PATH 设置之后导入

    return easyocr.Reader(["ch_sim"], gpu=False, verbose=False)


class Finder:
    def __init__(self, engine="auto"):
        """engine: auto=优先 Windows OCR（快），没有则 easyocr；win/easy 强制指定。"""
        self.engine = engine
        self.reader = None
        print(f"[ocr] 引擎选择: engine={engine} -> auto 探测 winocr: {win_ocr.available()}", flush=True)
        if engine == "win" and not win_ocr.available():
            raise RuntimeError("winocr 未安装：pip install winocr")
        if engine in ("auto", "easy"):
            if engine == "auto" and win_ocr.available():
                self.engine = "win"
            else:
                self.engine = "easy"
                try:
                    self.reader = _load_easyocr()
                except Exception as e:
                    self.reader = None
                    raise RuntimeError(
                        f"easyocr 加载失败（{e}）。请用 `pip install winocr` 启用 Windows OCR，"
                        "或在命令行用 --ocr win 强制走 winocr。"
                    ) from e
        elif engine == "win":
            self.engine = "win"
        self.last = []

    def scan(self, img=None):
        """扫描屏幕（或传入 BGR 图），记录全部文字及中心相对坐标 (0~1)。"""
        if img is None:
            import pyautogui
            img = np.array(pyautogui.screenshot())
        h, w = img.shape[:2]
        self.last_w, self.last_h = w, h
        if self.engine == "win":
            self.last = win_ocr.scan(img)
            return self.last
        res = self.reader.readtext(img, detail=1, paragraph=False)
        self.last = []
        for bbox, text, conf in res:
            if conf < 0.35 or not text.strip():
                continue
            xs = [p[0] for p in bbox]
            ys = [p[1] for p in bbox]
            cx = sum(xs) / 4 / w
            cy = sum(ys) / 4 / h
            self.last.append((text, cx, cy, conf))
        return self.last

    def find(self, keyword, contains=True):
        """返回 (rel_x, rel_y, conf, matched_text)，未找到返回 None。"""
        for text, cx, cy, conf in self.last:
            if contains and keyword in text:
                return (cx, cy, conf, text)
            if not contains and text == keyword:
                return (cx, cy, conf, text)
        return None

    def find_all(self, keyword, contains=True):
        out = []
        for text, cx, cy, conf in self.last:
            if contains and keyword in text:
                out.append((cx, cy, conf, text))
            elif not contains and text == keyword:
                out.append((cx, cy, conf, text))
        return out
