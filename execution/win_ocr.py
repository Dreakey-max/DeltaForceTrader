"""Windows 原生 OCR（Windows.Media.Ocr）封装。
安装：pip install winocr
速度：几百毫秒/屏，远快于 easyocr；对 UI 文字识别也更准。
未安装时 available() 返回 False，调用方回退 easyocr。
"""
import asyncio
import unicodedata

try:
    import winocr
    _HAS_WINOCR = True
except Exception:
    winocr = None
    _HAS_WINOCR = False


def available():
    return _HAS_WINOCR


def _compact_cjk(text):
    """winocr 会把每个汉字识别成独立 word，行文本变成「装 备 价 值」。
    包含中文/全角字符的行去掉所有空白，恢复「装备价值」，方便关键词包含匹配；
    纯数字/英文/温度等行保持原样（空格可能是有效分隔）。
    """
    if any(ord(ch) >= 0x3000 or 0x4E00 <= ord(ch) <= 0x9FFF for ch in text):
        text = "".join(text.split()).replace("\u56d7", "\u53e3")  # 囗→口（OCR 常见误读）
        text = unicodedata.normalize("NFKC", text)  # 全角→半角：７．６２→7.62
        return text.replace("\u00d7", "x").replace("\uff0a", "*")  # ×→x，＊→*
    return text


def _to_pil(img):
    from PIL import Image
    if isinstance(img, Image.Image):
        return img
    # numpy BGR -> RGB
    import numpy as np
    rgb = img[..., ::-1]
    return Image.fromarray(np.ascontiguousarray(rgb))


def scan(img, lang="zh-Hans"):
    """img: PIL Image 或 BGR numpy。返回 [(text, rel_x, rel_y, conf), ...]。"""
    if not _HAS_WINOCR:
        raise RuntimeError("winocr 未安装：pip install winocr")
    pil = _to_pil(img)
    w, h = pil.size
    result = asyncio.run(winocr.recognize_pil(pil, lang=lang))
    out = []
    for line in _lines(result):
        text = _compact_cjk((line.get("text") or "").strip())
        if not text:
            continue
        # 取整行的包围盒（words 拼成的行没有统一 box 时用首尾词）
        words = line.get("words") or []
        if words:
            xs = [wd["boundingBox"][0] for wd in words] + [wd["boundingBox"][0] + wd["boundingBox"][2] for wd in words]
            ys = [wd["boundingBox"][1] for wd in words] + [wd["boundingBox"][1] + wd["boundingBox"][3] for wd in words]
            cx = (min(xs) + max(xs)) / 2 / w
            cy = (min(ys) + max(ys)) / 2 / h
        else:
            cx, cy = 0.5, 0.5
        conf = 1.0
        out.append((text, cx, cy, conf))
    return out


def _lines(result):
    """兼容两种 winocr 返回：
    - 新 winrt 版（winocr>=0.0.15）：OcrResult.lines -> OcrLine.text/.words，
      OcrWord.bounding_rect 为 Rect(x, y, w, h)。
    - 旧 JSON 版：dict {"lines": [{"text": ..., "words": [...]}]}。
    """
    if hasattr(result, "lines"):
        out = []
        for ln in result.lines:
            words = []
            for wd in getattr(ln, "words", None) or ():
                r = getattr(wd, "bounding_rect", None)
                if r is not None:
                    bb = [r.x, r.y, r.width, r.height]
                else:
                    bb = None
                words.append({"text": wd.text, "boundingBox": bb})
            out.append({"text": ln.text, "words": words})
        return out
    return result.get("lines", [])
