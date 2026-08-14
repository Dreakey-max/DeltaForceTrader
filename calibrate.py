"""屏幕校准：截取当前屏幕并 OCR 全部文字+坐标，供人工核对 config.COORDS。
用法（游戏打开、停在目标界面时运行）：
    python calibrate.py              # Windows OCR（快，约 0.5s）
    python calibrate.py --engine easy  # easyocr（慢 10-60s，但更全）
结果保存到 calib.txt / calib_screen.png。
"""
import argparse
import os


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=["win", "easy"], default="win",
                    help="识别引擎：win=Windows 原生 OCR（快），easy=easyocr（慢但更全）")
    args = ap.parse_args()
    try:
        import pyautogui
        img = pyautogui.screenshot()
    except Exception as e:
        print(f"截图失败: {e}")
        return
    img.save("calib_screen.png")

    lines = []
    if args.engine == "win":
        import numpy as np
        from execution import win_ocr
        scan = win_ocr.scan(np.array(img)[..., ::-1])
        for text, cx, cy, conf in scan:
            x, y = int(cx * img.width), int(cy * img.height)
            line = f"({x:4d},{y:4d}) {conf:.2f} {text}"
            lines.append(line)
            print(line)
    else:
        from config import OCR_MODEL_DIR
        os.environ.setdefault("EASYOCR_MODULE_PATH", OCR_MODEL_DIR)
        import easyocr
        reader = easyocr.Reader(["ch_sim"], gpu=False, verbose=False)
        res = reader.readtext(img, detail=1, paragraph=False)
        res = [r for r in res if r[2] >= 0.35]
        res.sort(key=lambda r: (round(r[0][0][1] / 25), r[0][0][0]))
        for bbox, text, conf in res:
            x, y = int(bbox[0][0]), int(bbox[0][1])
            line = f"({x:4d},{y:4d}) {conf:.2f} {text}"
            lines.append(line)
            print(line)

    with open("calib.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\n已保存 calib_screen.png 和 calib.txt（共 {len(lines)} 条，engine={args.engine}）")


if __name__ == "__main__":
    main()
