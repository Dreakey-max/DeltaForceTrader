"""输入法控制：把指定窗口的输入法锁定为英文（字母）模式。
三重手段：
  1) LoadKeyboardLayout + WM_INPUTLANGCHANGEREQUEST 让窗口切换到美式键盘
  2) AttachThreadInput + ActivateKeyboardLayout 强制激活英文布局
  3) IMM 设置转换状态为字母模式
"""
import ctypes

user32 = ctypes.windll.user32

try:
    imm32 = ctypes.windll.imm32
except Exception:  # 极少数精简系统可能没有 imm32
    imm32 = None

IME_CMODE_ALPHANUMERIC = 0x0000
IME_SMODE_NONE = 0x0000
WM_INPUTLANGCHANGEREQUEST = 0x0050
KLF_ACTIVATE = 0x00000001
US_LAYOUT = "00000409"  # 美式英语键盘布局


def _lock_layout(hwnd):
    """加载美式键盘并让游戏窗口切换到它。返回 True/False。"""
    try:
        hkl = user32.LoadKeyboardLayoutW(US_LAYOUT, KLF_ACTIVATE)
        if not hkl:
            return False
        user32.PostMessageW(hwnd, WM_INPUTLANGCHANGEREQUEST, 0, hkl)
        # 附加到游戏输入线程并强制激活美式布局
        target_tid = user32.GetWindowThreadProcessId(hwnd, None)
        cur_tid = user32.GetCurrentThreadId()
        attached = user32.AttachThreadInput(cur_tid, target_tid, True)
        if attached:
            user32.ActivateKeyboardLayout(hkl, 0)
            user32.AttachThreadInput(cur_tid, target_tid, False)
        return True
    except Exception:
        return False


def _set_conversion(hwnd):
    """IMM 设置当前输入法为字母模式。返回 True/False。"""
    if imm32 is None or not hwnd:
        return False
    try:
        himc = imm32.ImmGetContext(hwnd)
        if himc:
            ok = imm32.ImmSetConversionStatus(himc, IME_CMODE_ALPHANUMERIC, IME_SMODE_NONE)
            imm32.ImmReleaseContext(hwnd, himc)
            return bool(ok)
    except Exception:
        pass
    return False


def set_english_mode(hwnd):
    """锁定 hwnd 窗口为英文输入。返回 (是否成功, 用到的方案)。"""
    if _lock_layout(hwnd):
        _set_conversion(hwnd)
        return True, "layout+imm"
    if _set_conversion(hwnd):
        return True, "imm"
    return False, "none"
