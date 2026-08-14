"""把游戏窗口带到前台（best effort，无第三方依赖）。
策略：枚举可见窗口，取面积最大的非终端窗口——全屏游戏通常就是它。
使用 Alt 键技巧绕过 SetForegroundWindow 的前台限制；
Alt 注入必须延迟释放并补发 key-up，否则游戏会漏收抬起事件导致按键粘滞。
"""
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.CloseHandle.restype = ctypes.c_void_p

EXCLUDE_CLASS = ("ConsoleWindowClass", "Cascadia", "Progman", "WorkerW", "Shell_TrayWnd")
KEYEVENTF_KEYUP = 0x0002
# 优先当作游戏窗口的类名/标题关键字（避免锁到同尺寸的全屏覆盖层，如「Windows 输入体验」）
GAME_CLASS = "UnrealWindow"
GAME_TITLE_KEYWORDS = ("三角洲行动", "Delta Force", "delta force")

PROCESS_QUERY_INFORMATION = 0x0400


def is_admin():
    """当前进程是否管理员权限。"""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def game_process_elevated(hwnd):
    """游戏进程是否以更高完整性（管理员）运行。
    非管理员进程对管理员进程 OpenProcess 查询会被拒绝（err=5），
    据此判断，避免把点击注入到高权限游戏窗口被 Windows 静默拦截。"""
    if not hwnd:
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION, False, pid.value)
    if h:
        kernel32.CloseHandle(h)
        return False
    return kernel32.GetLastError() == 5


def ensure_privilege(guard):
    """权限不匹配时直接报错：游戏管理员、终端非管理员 → 点击会被 UIPI 拦截。"""
    if not guard or not guard.hwnd:
        return
    if game_process_elevated(guard.hwnd) and not is_admin():
        raise RuntimeError(
            "游戏以管理员权限运行，而当前终端不是管理员，Windows 会拦截注入的点击/按键。\n"
            "请用 chain.bat / live_test.bat 启动（会自动申请管理员权限），"
            "或在管理员 PowerShell 中运行本命令。"
        )


def _visible_windows():
    out = []
    CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w = max(0, rect.right - rect.left)
        h = max(0, rect.bottom - rect.top)
        if w <= 0 or h <= 0:
            return True
        cls = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, cls, 128)
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, title, 512)
        out.append((hwnd, cls.value, title.value, w, h, w * h))
        return True

    user32.EnumWindows(CB(cb), 0)
    return out


def activate_largest_window():
    """激活面积最大的非终端窗口（通常是游戏）。返回 (ok, title)。"""
    wins = [x for x in _visible_windows() if not any(c in x[1] for c in EXCLUDE_CLASS)]
    if not wins:
        return False, ""
    hwnd, cls, title, w, h, area = max(wins, key=lambda x: x[5])
    # 与 GameWindow.activate 相同的安全 Alt 手法：延迟释放 + 冗余抬起
    user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.08)
    user32.keybd_event(0x12, 0, 0, 0)   # Alt down
    time.sleep(0.10)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.12)
    user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)   # Alt up
    time.sleep(0.05)
    user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)   # 冗余 up
    return True, title


def describe():
    return [(t, w, h) for _, c, t, w, h, _ in _visible_windows()
            if not any(x in c for x in EXCLUDE_CLASS)]


def game_window_exists():
    """是否存在真正的游戏窗口（类名 UnrealWindow 或标题含游戏关键词）。
    注意不要用泛化的「三角洲」匹配，交易助手自己的窗口标题也会命中。"""
    wins = [x for x in _visible_windows() if not any(c in x[1] for c in EXCLUDE_CLASS)]
    return any(x[1] == GAME_CLASS or any(k in x[2] for k in GAME_TITLE_KEYWORDS)
               for x in wins)


class GameWindow:
    """锁定游戏窗口：操作前确认它在最前，坐标也限制在窗口内。"""

    def __init__(self):
        self.hwnd = 0
        self.title = ""
        self.rect = (0, 0, 0, 0)  # left, top, width, height
        self.game_matched = False  # True=按游戏特征锁定；False=退回面积最大窗口

    def detect(self):
        wins = [x for x in _visible_windows() if not any(c in x[1] for c in EXCLUDE_CLASS)]
        if not wins:
            return False
        # 优先锁定真正的游戏窗口：UnrealWindow 类名或标题含游戏名；
        # 否则才退回“面积最大”的窗口（可能是全屏 IME 覆盖层等）。
        pref = [x for x in wins
                if x[1] == GAME_CLASS or any(k in x[2] for k in GAME_TITLE_KEYWORDS)]
        self.game_matched = bool(pref)
        pool = pref or wins
        hwnd, cls, title, w, h, area = max(pool, key=lambda x: x[5])
        print(f"[focus] 候选窗口: " + "; ".join(
            f"{t!r}({ww}x{hh})" for _, _, t, ww, hh, _ in sorted(wins, key=lambda x: -x[5])[:5]
        ), flush=True)
        if pool is pref:
            print(f"[focus] 按游戏特征锁定窗口: {title!r} class={cls!r} rect=({w}x{h})", flush=True)
        else:
            print(f"[focus] 未匹配到游戏窗口特征，退回面积最大窗口: {title!r} class={cls!r}", flush=True)
        self.hwnd = hwnd
        self.title = title
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        self.rect = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
        return True

    def is_foreground(self):
        return bool(self.hwnd) and user32.GetForegroundWindow() == self.hwnd

    def activate(self):
        if not self.hwnd:
            return False
        # 游戏已经在前台就不折腾，避免反复 Alt 注入干扰游戏输入
        if self.is_foreground():
            return True
        # 先清一次 Alt 抬起，防上一轮残留“Alt 按住”
        user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.08)
        user32.keybd_event(0x12, 0, 0, 0)
        time.sleep(0.10)
        user32.SetForegroundWindow(self.hwnd)
        time.sleep(0.12)
        user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.05)
        user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)  # 冗余抬起
        return True

    def contains(self, x, y):
        l, t, w, h = self.rect
        return l <= x <= l + w and t <= y <= t + h
