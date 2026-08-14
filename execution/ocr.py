"""价格区域 OCR：截取指定区域 → easyocr 识别数字。"""
import os

import cv2
import numpy as np

from config import OCR_MODEL_DIR
os.environ.setdefault("EASYOCR_MODULE_PATH", OCR_MODEL_DIR)
import easyocr  # noqa: E402  必须在环境变量设置之后导入


class PriceOCR:
    def __init__(self):
        self.reader = easyocr.Reader(["ch_sim"], gpu=False, verbose=False)

    def read_region(self, img, x0, y0, x1, y1):
        """img: BGR numpy 数组；坐标相对窗口（0~1）需先转像素。"""
        h, w = img.shape[:2]
        crop = img[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        if crop.size == 0:
            return None
        # 放大 2x 提高数字识别率
        crop = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        res = self.reader.readtext(crop, detail=1, paragraph=False)
        best = None
        for bbox, text, conf in res:
            if conf < 0.4:
                continue
            digits = "".join(ch for ch in text if ch.isdigit())
            if digits:
                return int(digits)
        return best

    @staticmethod
    def normalize_price(text):
        return int("".join(ch for ch in text if ch.isdigit()) or 0)
