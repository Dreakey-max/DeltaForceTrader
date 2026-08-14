"""模拟输入：随机化延迟，降低行为特征。"""
import ctypes
import os
import random
import time
from ctypes import wintypes

import pyautogui

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0

DRY_RUN = False
GUARD = None  # focus.GameWindow：窗口守卫，防止误操作其他程序
IME_FORCE_ENGLISH = True  # 输入前把输入法切成英文模式
USE_UNICODE_INPUT = False  # 三角洲不吃 Unicode 注入，用 VK 按键输入

KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUT(ctypes.Structure):
    class _I(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT)]

    _anonymous_ = ("i",)
    _fields_ = [("type", wintypes.DWORD), ("i", _I)]


def _panic_check():
    if os.path.exists("panic.txt"):
        raise RuntimeError("紧急停止：检测到 panic.txt，请删除该文件后重新运行")


def _guard_check():
    _panic_check()
    # 游戏不在前台：尝试激活一次，之后安静等待，绝不反复抢焦点（避免与操作打架）
    if GUARD is not None and not GUARD.is_foreground():
        print("[guard] 游戏不在前台，尝试自动激活...", flush=True)
        try:
            GUARD.activate()
        except Exception:
            pass
        deadline = time.time() + 60
        while time.time() < deadline:
            if GUARD.is_foreground():
                print("[guard] 游戏已回前台，继续", flush=True)
                # 全屏游戏刚回到前台可能有切换/重建画面过程，等它稳定再操作，
                # 否则第一下点击常被吞掉
                time.sleep(0.8)
                return
            time.sleep(1.0)
        raise RuntimeError("游戏窗口 60 秒未回到前台，已停止")


def _send_unicode(ch):
    for up in (False, True):
        inp = _INPUT()
        inp.type = INPUT_KEYBOARD
        inp.ki.wVk = 0
        inp.ki.wScan = ord(ch)
        inp.ki.dwFlags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if up else 0)
        ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))


def release_modifiers():
    """补发 Alt/Shift/Ctrl/Win 的抬起事件，防止游戏漏收 key-up 导致按键粘滞。
    只发送 key-up，不会触发任何动作，可在 dry 演练结束时安全调用。"""
    for vk in (0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0x11, 0x5B, 0x5C):
        try:
            ctypes.windll.user32.keybd_event(vk, 0, 0x0002, 0)
        except Exception:
            pass
    time.sleep(0.05)


def popup_error(title, msg):
    """弹出 Windows 错误提示框，用于演练/实盘失败时提醒用户。
    只在有图形界面时生效；失败静默，不影响日志。"""
    try:
        ctypes.windll.user32.MessageBoxW(0, msg, title, 0x10)  # 0x10 = 错误图标
    except Exception:
        pass


def clipboard_set(text):
    """把 text 写入系统剪贴板（Unicode）。"""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.restype = wintypes.BOOL
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    data = (text + "\0").encode("utf-16-le")
    if not user32.OpenClipboard(0):
        raise RuntimeError("OpenClipboard 失败")
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(data))
        if not h:
            raise RuntimeError("GlobalAlloc 失败")
        p = kernel32.GlobalLock(h)
        if not p:
            raise RuntimeError("GlobalLock 失败")
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        if not user32.SetClipboardData(CF_UNICODETEXT, h):
            raise RuntimeError("SetClipboardData 失败")
    finally:
        user32.CloseClipboard()


def _human_wait(a=0.3, b=1.2):
    if not DRY_RUN:
        time.sleep(random.uniform(a, b))


def _to_px(rel_xy, window_rect=None):
    rx, ry = rel_xy
    if window_rect:
        x, y, w, h = window_rect
        return x + rx * w, y + ry * h
    sw, sh = pyautogui.size()
    return rx * sw, ry * sh


def _ensure_click_reaches_game(px, py, retries=3):
    """点击前确认目标点属于游戏窗口（或游戏子窗口）。

    背景：WPS/微信/编辑器等窗口若盖在游戏上方，会把鼠标点击吞掉——
    坐标在游戏 rect 内但实际点到了别的窗口（实测导航点击打到 WPS 表格里）。
    发现遮挡就重新激活游戏并重试，仍不行则报错，绝不盲点。
    """
    if GUARD is None:
        return
    for attempt in range(retries + 1):
        if not GUARD.is_foreground():
            print("[guard] 游戏不在前台，点击前重新激活...", flush=True)
            GUARD.activate()
            time.sleep(1.0)
        hwnd = ctypes.windll.user32.WindowFromPoint(
            ctypes.wintypes.POINT(int(px), int(py)))
        if hwnd == GUARD.hwnd or ctypes.windll.user32.IsChild(GUARD.hwnd, hwnd):
            return
        print(f"[guard] 点击位置被其他窗口遮挡 (hwnd={hwnd})，"
              f"第 {attempt + 1}/{retries} 次重新激活游戏...", flush=True)
        GUARD.activate()
        time.sleep(1.0)
    raise RuntimeError(
        f"点击位置 ({px:.0f},{py:.0f}) 被其他窗口遮挡，"
        "请最小化/关闭遮挡窗口（WPS、微信、编辑器等）后重试"
    )


def move_neutral(rel_xy=(0.32, 0.62)):
    """把鼠标移到不触发任何 UI 的空白处，收起悬停提示（如 '?' 图标的 tooltip）。
    上架面板的「?」帮助图标悬停会弹提示盖住数量条，操作前先挪开鼠标。"""
    _guard_check()
    if DRY_RUN:
        print(f"[dryrun] move neutral -> {rel_xy}", flush=True)
        return
    px, py = _to_px(rel_xy, GUARD.rect if GUARD else None)
    pyautogui.moveTo(px, py, duration=random.uniform(0.15, 0.35))
    time.sleep(0.3)  # 等 tooltip 消失


def click(rel_xy, window_rect=None, via=None):
    """rel_xy: 相对坐标 (0~1)。window_rect=(x,y,w,h) 游戏窗口；缺省用全屏。
    via: 可选中间路点，先移动到该点再前往目标，用于绕开悬停提示区（如「?」图标）。"""
    _guard_check()
    rx, ry = rel_xy
    if DRY_RUN:
        px, py = _to_px(rel_xy, window_rect)
        print(f"[dryrun] click rel=({rx:.3f},{ry:.3f}) -> 仅移动鼠标到 ({px:.0f},{py:.0f})，不点击")
        pyautogui.moveTo(px, py, duration=0.25)
        _human_wait(0.2, 0.5)
        return
    px, py = _to_px(rel_xy, window_rect)
    # 轻微随机偏移（±3px），避免像素级重复
    px += random.uniform(-3, 3)
    py += random.uniform(-3, 3)
    if GUARD is not None and not GUARD.contains(px, py):
        raise RuntimeError(f"点击目标 ({px:.0f},{py:.0f}) 超出游戏窗口范围，已停止")
    _ensure_click_reaches_game(px, py)
    if via:
        vx, vy = _to_px(via, window_rect)
        pyautogui.moveTo(vx, vy, duration=random.uniform(0.12, 0.30))
        time.sleep(0.15)
    pyautogui.moveTo(px, py, duration=random.uniform(0.1, 0.35))
    _human_wait(0.1, 0.4)
    pyautogui.click()
    _human_wait()


def type_text(text):
    _guard_check()
    if DRY_RUN:
        print(f"[dryrun] type: {text}")
        return
    _human_wait(0.4, 0.9)
    if USE_UNICODE_INPUT:
        for ch in text:
            _send_unicode(ch)
            time.sleep(random.uniform(0.03, 0.09))
    else:
        pyautogui.typewrite(text, interval=random.uniform(0.03, 0.09))
    _human_wait(0.2, 0.6)


def press(key):
    _guard_check()
    if DRY_RUN:
        print(f"[dryrun] press: {key}")
        return
    _human_wait()
    pyautogui.press(key)
    _human_wait(0.2, 0.5)


def press_fast(key, times=1, interval=0.05):
    """快速连发按键（用于清空输入框等机械操作，不做人类化延迟）。"""
    for _ in range(times):
        pyautogui.press(key)
        time.sleep(interval)


def hotkey(*keys):
    _guard_check()
    if DRY_RUN:
        print(f"[dryrun] hotkey: {keys}")
        return
    _human_wait(0.3, 0.6)
    pyautogui.hotkey(*keys, interval=random.uniform(0.05, 0.12))
    _human_wait(0.3, 0.6)


def paste():
    """Ctrl+V 粘贴（绕过游戏内置拼音输入法）。"""
    _guard_check()
    if DRY_RUN:
        print("[dryrun] paste (ctrl+v)")
        return
    _human_wait(0.3, 0.6)
    pyautogui.hotkey("ctrl", "v", interval=random.uniform(0.05, 0.12))
    _human_wait(0.3, 0.6)


def scroll(amount, at=None):
    """鼠标滚轮滚动（amount>0 向上，<0 向下）。
    at=(rel_x, rel_y) 可指定先把鼠标移到该处再滚（滚轮只作用于鼠标悬停的窗口）。
    """
    _guard_check()
    if DRY_RUN:
        print(f"[dryrun] scroll {amount} at={at}（仅移动鼠标到该处，不滚轮）")
        if at:
            px, py = _to_px(at, GUARD.rect if GUARD else None)
            pyautogui.moveTo(px, py, duration=0.25)
            _human_wait(0.2, 0.4)
        return
    if at:
        px, py = _to_px(at, GUARD.rect if GUARD else None)
        pyautogui.moveTo(px, py, duration=random.uniform(0.1, 0.3))
        _human_wait(0.15, 0.35)
    pyautogui.scroll(amount)
    _human_wait(0.4, 0.8)


def drag(from_rel, to_rel, duration=0.5):
    """从 from_rel 拖到 to_rel（相对坐标），用于拖动滚动条。"""
    _guard_check()
    if DRY_RUN:
        print(f"[dryrun] drag {from_rel} -> {to_rel}（仅移动鼠标演示轨迹，不拖拽）")
        x0, y0 = _to_px(from_rel, GUARD.rect if GUARD else None)
        x1, y1 = _to_px(to_rel, GUARD.rect if GUARD else None)
        pyautogui.moveTo(x0, y0, duration=0.25)
        time.sleep(0.15)
        pyautogui.moveTo(x1, y1, duration=duration)
        time.sleep(0.2)
        return
    x0, y0 = _to_px(from_rel, GUARD.rect if GUARD else None)
    x1, y1 = _to_px(to_rel, GUARD.rect if GUARD else None)
    pyautogui.moveTo(x0, y0, duration=random.uniform(0.1, 0.3))
    _human_wait(0.15, 0.3)
    pyautogui.mouseDown()
    _human_wait(0.15, 0.3)
    pyautogui.moveTo(x1, y1, duration=duration)
    _human_wait(0.15, 0.3)
    pyautogui.mouseUp()
    _human_wait(0.4, 0.8)


def screenshot(region=None):
    return pyautogui.screenshot(region=region)
