# -*- coding: utf-8 -*-
"""
全局截图工具 (便携版)
- 全局低级键盘钩子, 默认按 F12 截图; 右键托盘可绑定任意按键/组合键
- GDI 抓取整个虚拟屏幕 (多显示器)
- 托盘切换原图 PNG / 压缩 JPEG（Pillow）
- 系统托盘: 右键菜单 / 截图后气泡提示 / 快门音
"""
import ctypes
from ctypes import wintypes as wt
import io
import math
import os
import queue
import random
import sys
import threading
import time
import wave
import tempfile
import configparser
from datetime import datetime

# 兼容不同 Python 版本的 wintypes 缺失项
for _name, _fallback in (
    ("LRESULT", ctypes.c_ssize_t),
    ("HHOOK", ctypes.c_void_p),
    ("HBITMAP", ctypes.c_void_p),
    ("HGDIOBJ", ctypes.c_void_p),
    ("HMENU", ctypes.c_void_p),
    ("HMODULE", ctypes.c_void_p),
    ("HCURSOR", ctypes.c_void_p),
    ("HBRUSH", ctypes.c_void_p),
    ("HICON", ctypes.c_void_p),
    ("HDC", ctypes.c_void_p),
    ("HWND", ctypes.c_void_p),
    ("HINSTANCE", ctypes.c_void_p),
    ("HFONT", ctypes.c_void_p),
):
    if not hasattr(wt, _name):
        setattr(wt, _name, _fallback)

# ===================== Win32 基础定义 =====================
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

WH_KEYBOARD_LL = 13
HC_ACTION = 0
VK_F12 = 0x7B
VK_SHIFT, VK_CONTROL, VK_MENU = 0x10, 0x11, 0x12
VK_LWIN, VK_RWIN = 0x5B, 0x5C
VK_ESCAPE = 0x1B
LLKHF_UP = 0x80
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

WM_USER = 0x0400
WM_TRAYICON = WM_USER + 1
WM_APP_SHOT = WM_USER + 2
WM_COMMAND = 0x0111
WM_HOTKEY = 0x0312
WM_INPUT = 0x00FF
WM_DESTROY = 0x0002
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B
WM_PAINT = 0x000F
WM_TIMER = 0x0113
WM_ERASEBKGND = 0x0014

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
WDA_EXCLUDEFROMCAPTURE = 0x11
WS_POPUP = 0x80000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
GWLP_HWNDPARENT = -8

DT_CENTER = 0x00000001
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020
DT_END_ELLIPSIS = 0x00008000
BKMODE_TRANSPARENT = 1
DEFAULT_GUI_FONT = 17
TIMER_TOAST = 1
TIMER_KEEP_TOP = 2
TIMER_BIND = 3
BIND_TIMEOUT_MS = 15000
TOAST_W, TOAST_H = 268, 186
TOAST_MARGIN = 18

NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
IDI_APPLICATION = 32512
MF_STRING = 0x0
MF_SEPARATOR = 0x00000800
TPM_RIGHTBUTTON = 0x0002
ID_SHOT, ID_OPEN, ID_DXGI, ID_EXIT = 1001, 1002, 1003, 1004
ID_BIND, ID_RESET = 1005, 1006
ID_PNG, ID_JPEG = 1007, 1008
MF_CHECKED = 0x0008

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
PS_SOLID = 0
NULL_BRUSH = 5          # GetStockObject 的空心画刷, 只描边不填充
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD), ("scanCode", wt.DWORD),
        ("flags", wt.DWORD), ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long), ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT),
        ("uFlags", wt.UINT), ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256), ("uTimeoutOrVersion", wt.UINT),
        ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
        ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wt.HICON),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(wt.LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
WNDPROC = ctypes.WINFUNCTYPE(wt.LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
        ("hCursor", wt.HCURSOR), ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR),
    ]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", wt.HDC), ("fErase", wt.BOOL), ("rcPaint", wt.RECT),
        ("fRestore", wt.BOOL), ("fIncUpdate", wt.BOOL),
        ("rgbReserved", wt.BYTE * 32),
    ]


# Raw Input: 直接接收键盘设备事件, 不受前台窗口权限 / 低级钩子拦截影响
RID_INPUT = 0x10000003
RIM_TYPEKEYBOARD = 1
RIDEV_INPUTSINK = 0x00000100


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("dwType", wt.DWORD),
        ("hDevice", wt.HANDLE), ("wParam", wt.WPARAM),
    ]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [
        ("MakeCode", wt.USHORT), ("Flags", wt.USHORT),
        ("Reserved", wt.USHORT), ("VKey", wt.USHORT),
        ("Message", wt.UINT), ("ExtraInformation", wt.ULONG),
    ]


class RAWINPUTKEY(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("keyboard", RAWKEYBOARD)]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wt.USHORT), ("usUsage", wt.USHORT),
        ("dwFlags", wt.DWORD), ("hwndTarget", wt.HWND),
    ]


def _proto():
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, wt.HINSTANCE, wt.DWORD]
    user32.SetWindowsHookExW.restype = wt.HHOOK
    user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
    user32.CallNextHookEx.restype = wt.LRESULT
    user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
    user32.UnhookWindowsHookEx.restype = wt.BOOL
    user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.PostMessageW.restype = wt.BOOL
    user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.SendMessageW.restype = wt.LRESULT
    user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
    user32.GetMessageW.restype = ctypes.c_int
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
    user32.TranslateMessage.restype = wt.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
    user32.DispatchMessageW.restype = wt.LRESULT
    user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.DefWindowProcW.restype = wt.LRESULT
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wt.ATOM
    user32.CreateWindowExW.argtypes = [
        wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
    ]
    user32.CreateWindowExW.restype = wt.HWND
    user32.DestroyWindow.argtypes = [wt.HWND]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.GetDC.argtypes = [wt.HWND]
    user32.GetDC.restype = wt.HDC
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.LoadIconW.argtypes = [wt.HINSTANCE, wt.LPCWSTR]
    user32.LoadIconW.restype = wt.HICON
    user32.CreatePopupMenu.restype = wt.HMENU
    user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, wt.UINT, wt.LPCWSTR]
    user32.AppendMenuW.restype = wt.BOOL
    user32.TrackPopupMenu.argtypes = [
        wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wt.HWND, wt.LPVOID,
    ]
    user32.TrackPopupMenu.restype = wt.BOOL
    user32.DestroyMenu.argtypes = [wt.HMENU]
    user32.DestroyMenu.restype = wt.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
    user32.GetCursorPos.restype = wt.BOOL
    user32.GetKeyState.argtypes = [ctypes.c_int]
    user32.GetKeyState.restype = ctypes.c_short
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
    user32.RegisterHotKey.restype = wt.BOOL
    user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wt.BOOL
    user32.RegisterRawInputDevices.argtypes = [
        ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT,
    ]
    user32.RegisterRawInputDevices.restype = wt.BOOL
    user32.GetRawInputData.argtypes = [
        wt.HANDLE, wt.UINT, ctypes.c_void_p,
        ctypes.POINTER(wt.UINT), wt.UINT,
    ]
    user32.GetRawInputData.restype = wt.UINT
    user32.SetForegroundWindow.argtypes = [wt.HWND]
    user32.SetForegroundWindow.restype = wt.BOOL
    user32.SetProcessDPIAware.restype = wt.BOOL
    user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wt.BOOL
    user32.SetWindowPos.argtypes = [
        wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wt.UINT,
    ]
    user32.SetWindowPos.restype = wt.BOOL
    user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
    user32.SetWindowDisplayAffinity.restype = wt.BOOL
    # 前台程序识别
    user32.GetForegroundWindow.restype = wt.HWND
    user32.GetWindowTextLengthW.argtypes = [wt.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [
        wt.HWND, ctypes.POINTER(wt.DWORD),
    ]
    user32.GetWindowThreadProcessId.restype = wt.DWORD
    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.CloseHandle.restype = wt.BOOL
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
    user32.DrawIconEx.argtypes = [
        wt.HDC, ctypes.c_int, ctypes.c_int, wt.HICON,
        ctypes.c_int, ctypes.c_int, wt.UINT, ctypes.c_void_p, wt.UINT,
    ]
    user32.DrawIconEx.restype = wt.BOOL
    user32.SetTimer.argtypes = [wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p]
    user32.SetTimer.restype = ctypes.c_size_t
    user32.KillTimer.argtypes = [wt.HWND, ctypes.c_size_t]
    user32.KillTimer.restype = wt.BOOL
    user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    user32.GetClientRect.restype = wt.BOOL
    user32.BeginPaint.argtypes = [wt.HWND, ctypes.POINTER(PAINTSTRUCT)]
    user32.BeginPaint.restype = wt.HDC
    user32.EndPaint.argtypes = [wt.HWND, ctypes.POINTER(PAINTSTRUCT)]
    user32.EndPaint.restype = wt.BOOL
    user32.InvalidateRect.argtypes = [wt.HWND, ctypes.c_void_p, wt.BOOL]
    user32.InvalidateRect.restype = wt.BOOL
    gdi32.CreateSolidBrush.argtypes = [wt.COLORREF]
    gdi32.CreateSolidBrush.restype = wt.HBRUSH
    gdi32.CreateFontW.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD,
        ctypes.c_int, ctypes.c_int, wt.LPCWSTR,
    ]
    gdi32.CreateFontW.restype = wt.HFONT
    user32.FillRect.argtypes = [wt.HDC, ctypes.POINTER(wt.RECT), wt.HBRUSH]
    user32.FillRect.restype = ctypes.c_int
    gdi32.Rectangle.argtypes = [
        wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ]
    gdi32.Rectangle.restype = wt.BOOL
    gdi32.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, wt.DWORD]
    gdi32.CreatePen.restype = wt.HPEN
    gdi32.GetStockObject.argtypes = [ctypes.c_int]
    gdi32.GetStockObject.restype = wt.HGDIOBJ
    gdi32.SetTextColor.argtypes = [wt.HDC, wt.COLORREF]
    gdi32.SetTextColor.restype = wt.COLORREF
    gdi32.SetBkMode.argtypes = [wt.HDC, ctypes.c_int]
    gdi32.SetBkMode.restype = ctypes.c_int
    user32.DrawTextW.argtypes = [
        wt.HDC, wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(wt.RECT), wt.UINT,
    ]
    user32.DrawTextW.restype = ctypes.c_int
    gdi32.StretchDIBits.argtypes = [
        wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wt.LPVOID, ctypes.POINTER(BITMAPINFO), wt.UINT, wt.DWORD,
    ]
    gdi32.StretchDIBits.restype = ctypes.c_int
    gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    gdi32.CreateCompatibleDC.restype = wt.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
    gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    gdi32.SelectObject.restype = wt.HGDIOBJ
    gdi32.BitBlt.argtypes = [
        wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD,
    ]
    gdi32.BitBlt.restype = wt.BOOL
    gdi32.GetDIBits.argtypes = [
        wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, wt.LPVOID,
        ctypes.POINTER(BITMAPINFO), wt.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    gdi32.DeleteObject.restype = wt.BOOL
    gdi32.DeleteDC.argtypes = [wt.HDC]
    gdi32.DeleteDC.restype = wt.BOOL
    shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wt.BOOL
    shell32.ExtractIconExW.argtypes = [
        wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(wt.HICON),
        ctypes.POINTER(wt.HICON), wt.UINT,
    ]
    shell32.ExtractIconExW.restype = wt.UINT
    user32.DestroyIcon.argtypes = [wt.HICON]
    user32.DestroyIcon.restype = wt.BOOL
    kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wt.HMODULE


_proto()

# ===================== 全局状态 =====================
hwnd_main = None
hook_handle = None
last_shot = 0.0
_shot_app = None  # 本次截图要归属的前台程序名
_hwnd_lock = threading.Lock()


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


SHOT_DIR = os.path.join(app_dir(), "截图")

# 截图输出参数: 质量 90 + 4:4:4 无子采样。
# 游戏截图里 HUD / 文字 / 细线条很多, 4:2:0 子采样会让彩色边缘发糊,
# 所以这里用 subsampling=0 保住细节, 再靠 optimize + progressive 压体积。
JPEG_QUALITY = 90
JPEG_SUBSAMPLING = 0
output_ext = '.jpg'  # 无旧配置时沿用 JPEG 90

# ===================== 自定义截图按键 =====================
# 热键写在 exe 同目录的 hotkey.ini 里, 重启后仍然生效;
# 把 exe 单独拷到别的机器时若没有该文件, 自动回落到 F12。
HOTKEY_FILE = os.path.join(app_dir(), "hotkey.ini")
DEFAULT_HOTKEY_VK = VK_F12
MOD_CTRL, MOD_SHIFT, MOD_ALT, MOD_WIN = 1, 2, 4, 8
_MOD_ORDER = ((MOD_CTRL, "Ctrl"), (MOD_SHIFT, "Shift"),
              (MOD_ALT, "Alt"), (MOD_WIN, "Win"))
# 单独的修饰键不能当截图键, 否则会把 Shift/Ctrl 永久吞掉
_MODIFIER_VKS = {
    VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN,
    0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,
}

_KEY_NAMES = {
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter",
    0x13: "Pause", 0x14: "CapsLock", VK_ESCAPE: "Esc", 0x20: "空格",
    0x21: "PageUp", 0x22: "PageDown", 0x23: "End", 0x24: "Home",
    0x25: "←", 0x26: "↑", 0x27: "→", 0x28: "↓",
    0x2C: "PrintScreen", 0x2D: "Insert", 0x2E: "Delete",
    0x5B: "Win", 0x5C: "Win", 0x90: "NumLock", 0x91: "ScrollLock",
    0xA0: "左Shift", 0xA1: "右Shift", 0xA2: "左Ctrl",
    0xA3: "右Ctrl", 0xA4: "左Alt", 0xA5: "右Alt",
}
for _i in range(1, 25):
    _KEY_NAMES[0x6F + _i] = "F%d" % _i       # VK_F1=0x70 .. VK_F24=0x87
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    _KEY_NAMES[ord(_c)] = _c
for _d in range(10):
    _KEY_NAMES[0x30 + _d] = str(_d)          # 主键盘数字
    _KEY_NAMES[0x60 + _d] = "小键盘%d" % _d

hotkey_vk = DEFAULT_HOTKEY_VK
hotkey_mods = 0
_binding = False
_swallowed_vks = set()   # 已吞掉的按键, 配套吞掉它的抬键事件


def hotkey_name(vk=None, mods=None):
    """人类可读的热键名, 如 F12 / Ctrl+Shift+P。"""
    vk = hotkey_vk if vk is None else vk
    mods = hotkey_mods if mods is None else mods
    parts = [label for bit, label in _MOD_ORDER if mods & bit]
    parts.append(_KEY_NAMES.get(vk, "按键(0x%02X)" % vk))
    return "+".join(parts)


def current_mods():
    """读取当前按住的修饰键, 位定义与 _MOD_ORDER 一致。"""
    bits = 0
    if user32.GetKeyState(VK_CONTROL) & 0x8000:
        bits |= MOD_CTRL
    if user32.GetKeyState(VK_SHIFT) & 0x8000:
        bits |= MOD_SHIFT
    if user32.GetKeyState(VK_MENU) & 0x8000:
        bits |= MOD_ALT
    if (user32.GetKeyState(VK_LWIN) & 0x8000) or (user32.GetKeyState(VK_RWIN) & 0x8000):
        bits |= MOD_WIN
    return bits


def load_hotkey_config():
    """读取 hotkey.ini; 文件缺失/损坏时静默回落到 F12。"""
    global hotkey_vk, hotkey_mods, output_ext
    hotkey_vk, hotkey_mods = DEFAULT_HOTKEY_VK, 0
    output_ext = '.jpg'
    try:
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(HOTKEY_FILE, encoding="utf-8")
        if cp.get('Output', 'quality', fallback='compressed').lower() == 'original':
            output_ext = '.png'
        if cp.has_section("Hotkey"):
            vk = cp.getint("Hotkey", "vk", fallback=None)
            mods = cp.getint("Hotkey", "mods", fallback=0)
            if vk is not None and 1 <= vk <= 254 and vk not in _MODIFIER_VKS:
                hotkey_vk = vk
                hotkey_mods = mods & 0x0F
    except Exception:
        pass


def save_hotkey_config():
    """写入配置。U 盘只读等情况返回 False, 但本次运行仍然生效。"""
    tmp = None
    try:
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read(HOTKEY_FILE, encoding='utf-8')
        except (configparser.Error, UnicodeError):
            cp.clear()
        for section in ('Hotkey', 'Output'):
            if not cp.has_section(section):
                cp.add_section(section)
        cp['Hotkey'].update(vk=str(hotkey_vk), mods=str(hotkey_mods), name=hotkey_name())
        cp['Output']['quality'] = 'original' if output_ext == '.png' else 'compressed'
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', delete=False,
                                         dir=os.path.dirname(HOTKEY_FILE)) as f:
            tmp = f.name
            cp.write(f)
        os.replace(tmp, HOTKEY_FILE)
        return True
    except OSError:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return False


# --- 兼容以管理员权限运行的游戏 (如绝区零) ---
# Windows 的 UIPI 会阻止普通权限进程的低级键盘钩子收到管理员窗口的按键。
# 另开一条 GetAsyncKeyState 轮询链路作为兜底; 两条链路共用 250ms 去抖,
# 不会重复截图。轮询链路无法吞掉游戏里的同键功能, 建议选游戏不用的键。
_hotkey_post_lock = threading.Lock()
_last_hotkey_post = 0.0


def post_hotkey_shot():
    """投递截图请求; 0.25 秒内只投递一次, 返回是否真的投递。"""
    global _last_hotkey_post
    with _hotkey_post_lock:
        now = time.monotonic()
        if now - _last_hotkey_post < 0.25:
            return False
        _last_hotkey_post = now
    with _hwnd_lock:
        target = hwnd_main
    if target:
        user32.PostMessageW(target, WM_APP_SHOT, 0, 0)
    return True


def async_mods():
    """轮询线程用全局按键状态读修饰键 (GetKeyState 依赖本线程消息队列)。"""
    bits = 0
    if user32.GetAsyncKeyState(VK_CONTROL) & 0x8000:
        bits |= MOD_CTRL
    if user32.GetAsyncKeyState(VK_SHIFT) & 0x8000:
        bits |= MOD_SHIFT
    if user32.GetAsyncKeyState(VK_MENU) & 0x8000:
        bits |= MOD_ALT
    if (user32.GetAsyncKeyState(VK_LWIN) & 0x8000) or (
            user32.GetAsyncKeyState(VK_RWIN) & 0x8000):
        bits |= MOD_WIN
    return bits


def hotkey_poll_loop():
    """兜底链路: 每 12ms 检查截图键的按下沿。"""
    prev_down = False
    while True:
        try:
            time.sleep(0.012)
            if _binding:
                # 绑定按键期间完全交给钩子处理, 避免抢先绑定
                prev_down = False
                continue
            down = bool(user32.GetAsyncKeyState(hotkey_vk) & 0x8000)
            if down and not prev_down and async_mods() == hotkey_mods:
                post_hotkey_shot()
            prev_down = down
        except Exception:
            prev_down = False


# 系统级热键: 由 Windows 直接投递 WM_HOTKEY, 管理员游戏 / 反作弊钩子都挡不住。
# MOD_CTRL/SHIFT/ALT/WIN 的位值与 Win32 RegisterHotKey 完全一致。
HOTKEY_ID = 1


def register_system_hotkey():
    """注册/更新系统热键; 绑定键变化后重新调用。"""
    with _hwnd_lock:
        target = hwnd_main
    if not target:
        return False
    try:
        user32.UnregisterHotKey(target, HOTKEY_ID)
    except Exception:
        pass
    try:
        return bool(user32.RegisterHotKey(target, HOTKEY_ID, hotkey_mods, hotkey_vk))
    except Exception:
        return False


def unregister_system_hotkey():
    with _hwnd_lock:
        target = hwnd_main
    if target:
        try:
            user32.UnregisterHotKey(target, HOTKEY_ID)
        except Exception:
            pass


# Raw Input 兜底: 直接从设备层拿按键, 管理员游戏 / 反作弊钩子都绕不开。
_RAW_MOD_VKS = {
    VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN,
    0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,
}
_raw_mod_state = set()


def register_raw_input(hwnd):
    """注册键盘 Raw Input 接收器 (INPUTSINK: 窗口不前台也能收到)。"""
    try:
        dev = RAWINPUTDEVICE()
        dev.usUsagePage = 1      # Generic Desktop
        dev.usUsage = 6          # Keyboard
        dev.dwFlags = RIDEV_INPUTSINK
        dev.hwndTarget = hwnd
        return bool(user32.RegisterRawInputDevices(
            ctypes.byref(dev), 1, ctypes.sizeof(dev)))
    except Exception:
        return False


def handle_raw_input(lparam):
    """解析 WM_INPUT, 匹配截图键后投递截图请求。"""
    hraw = wt.HANDLE(lparam)
    size = wt.UINT(0)
    user32.GetRawInputData(hraw, RID_INPUT, None, ctypes.byref(size),
                           ctypes.sizeof(RAWINPUTHEADER))
    if not size.value:
        return
    buf = ctypes.create_string_buffer(size.value)
    got = user32.GetRawInputData(hraw, RID_INPUT, buf, ctypes.byref(size),
                                 ctypes.sizeof(RAWINPUTHEADER))
    if got != size.value:
        return
    ri = ctypes.cast(buf, ctypes.POINTER(RAWINPUTKEY)).contents
    if ri.header.dwType != RIM_TYPEKEYBOARD:
        return
    kb = ri.keyboard
    vk = kb.VKey
    down = kb.Message in (WM_KEYDOWN, WM_SYSKEYDOWN)
    up = kb.Message in (WM_KEYUP, WM_SYSKEYUP)
    if vk in _RAW_MOD_VKS:
        if down:
            _raw_mod_state.add(vk)
        elif up:
            _raw_mod_state.discard(vk)
    if not down or _binding or vk != hotkey_vk:
        return
    bits = 0
    if _raw_mod_state & {VK_CONTROL, 0xA2, 0xA3}:
        bits |= MOD_CTRL
    if _raw_mod_state & {VK_SHIFT, 0xA0, 0xA1}:
        bits |= MOD_SHIFT
    if _raw_mod_state & {VK_MENU, 0xA4, 0xA5}:
        bits |= MOD_ALT
    if _raw_mod_state & {VK_LWIN, VK_RWIN}:
        bits |= MOD_WIN
    if bits == hotkey_mods:
        post_hotkey_shot()


def tray_tip():
    mode = '原图 PNG' if output_ext == '.png' else '压缩 JPEG'
    return 'F12 截图工具 · %s · 按 %s 截图，右键切换画质' % (mode, hotkey_name())


def update_tray_tip():
    with _hwnd_lock:
        target = hwnd_main
    if not target:
        return
    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.hWnd = target
    nid.uID = 1
    nid.uFlags = NIF_TIP
    nid.szTip = tray_tip()
    shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))


def start_bind():
    """进入绑定模式: 下一个按下的键(可带 Ctrl/Shift/Alt/Win)成为截图键。"""
    global _binding
    _binding = True
    # 绑定期间先注销系统热键, 否则按下旧键会同时触发截图和绑定
    unregister_system_hotkey()
    toast_bind("请按下新的截图按键", "按任意键绑定 · Esc 取消 · 15 秒后自动取消",
               BIND_TIMEOUT_MS, timeout=True)


def cancel_bind(reason=""):
    global _binding
    if not _binding:
        return
    _binding = False
    register_system_hotkey()
    toast_hide()
    if reason:
        toast_bind("绑定已取消", reason, 2500)


def finish_bind(vk, mods):
    global _binding, hotkey_vk, hotkey_mods
    _binding = False
    hotkey_vk, hotkey_mods = vk, mods
    saved = save_hotkey_config()
    register_system_hotkey()
    update_tray_tip()
    toast_hide()
    if saved:
        toast_bind("截图按键已绑定", "新按键：%s · 右键托盘可重新绑定" % hotkey_name(),
                   3200, key=hotkey_name())
    else:
        toast_bind("截图按键已绑定",
                   "新按键：%s · 配置写入失败，重启后恢复 F12" % hotkey_name(),
                   4200, key=hotkey_name())


def reset_hotkey():
    global hotkey_vk, hotkey_mods
    hotkey_vk, hotkey_mods = DEFAULT_HOTKEY_VK, 0
    saved = save_hotkey_config()
    register_system_hotkey()
    update_tray_tip()
    toast_hide()
    toast_bind("已恢复默认按键",
               "截图键：F12%s" % ("" if saved else " · 配置写入失败"), 2600)


def migrate_legacy_shots():
    """把上一版 截图/原图/ 与 截图/压缩/ 下的截图合并回 截图/<程序名>/。

    只迁移不删除, 保证老截图不丢; 迁移过一次后再次调用瞬间返回。
    """
    try:
        if not os.path.isdir(SHOT_DIR):
            return
        for sub in ("压缩", "原图"):  # 先迁压缩图, 再迁原图
            parent = os.path.join(SHOT_DIR, sub)
            if not os.path.isdir(parent):
                continue
            for entry in os.listdir(parent):
                src_dir = os.path.join(parent, entry)
                if not os.path.isdir(src_dir):
                    continue
                dst_dir = os.path.join(SHOT_DIR, entry)
                os.makedirs(dst_dir, exist_ok=True)
                for fn in os.listdir(src_dir):
                    src = os.path.join(src_dir, fn)
                    dst = os.path.join(dst_dir, fn)
                    if os.path.isfile(src) and not os.path.exists(dst):
                        os.rename(src, dst)
            # 迁空后删掉旧目录壳: 先删空的程序名子目录, 再删父目录
            try:
                for entry in list(os.listdir(parent)):
                    child = os.path.join(parent, entry)
                    if os.path.isdir(child) and not os.listdir(child):
                        os.rmdir(child)
                if not os.listdir(parent):
                    os.rmdir(parent)
            except Exception:
                pass
    except Exception:
        pass


# ===================== 截图编码 =====================
def atomic_save_image(path, width, height, rgb_rows):
    """原子写盘: 先写同目录的 .tmp, 落盘后再改名替换。

    直接写目标文件的话, 中途失败(U 盘拔出 / 空间不足 / 进程被强杀)
    会留下一个打不开的半截图片。os.replace 在同一分区内是原子操作,
    所以要么是完整的新文件, 要么什么都没有。
    """
    from PIL import Image
    tmp = path + ".tmp"
    image = Image.frombytes("RGB", (width, height), b"".join(rgb_rows))
    try:
        with open(tmp, "wb") as f:
            # 根据触发时分配的文件名编码，不读取可能已切换的全局设置。
            if path.endswith('.png'):
                image.save(f, 'PNG', compress_level=3)
            elif path.endswith('.jpg'):
                image.save(f, 'JPEG', quality=JPEG_QUALITY, subsampling=JPEG_SUBSAMPLING,
                           optimize=True, progressive=True)
            else:
                raise ValueError('未知的截图格式')
            f.flush()
            try:
                os.fsync(f.fileno())   # 强制落盘, 慢盘上会多花点时间但更安全
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        image.close()
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass


# ===================== 前台程序识别 =====================
_INVALID_FILENAME = '\\/:*?"<>|'
# 常见程序别名: 让文件夹名更简洁友好 (键为小写特征子串)
_APP_ALIASES = (
    ("league of legends", "英雄联盟"),
    ("英雄联盟", "英雄联盟"),
    ("valorant", "无畏契约"),
    ("cs2", "CS2"),
    ("counter-strike", "CS"),
    ("dota 2", "DOTA2"),
    ("minecraft", "我的世界"),
    ("steam", "Steam"),
    ("chrome", "Chrome"),
    ("microsoft edge", "Edge"),
    ("workbuddy", "WorkBuddy"),
)


def _safe_folder(name):
    """把程序名清理成合法的 Windows 文件夹名, 并套用友好别名。"""
    name = (name or "").strip()
    low = name.lower()
    for key, alias in _APP_ALIASES:
        if key in low:
            return alias
    name = "".join(c for c in name if c not in _INVALID_FILENAME).strip()
    name = name.rstrip(". ")
    return name[:60] if name else "其他程序"


def foreground_app_name():
    """返回当前前台窗口对应的程序名: 优先窗口标题, 回退进程 exe 名。"""
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "其他程序"
        # 优先用窗口标题 (更可读, 如 "League of Legends (TM) Client")
        n = user32.GetWindowTextLengthW(hwnd)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            title = buf.value.strip()
            if title:
                return _safe_folder(title)
        # 回退: 进程 exe 名
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            hproc = kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value
            )
            if hproc:
                try:
                    path_buf = ctypes.create_unicode_buffer(4096)
                    size = wt.DWORD(4096)
                    if kernel32.QueryFullProcessImageNameW(
                        hproc, 0, path_buf, ctypes.byref(size)
                    ):
                        exe = os.path.basename(path_buf.value)
                        if exe.lower().endswith(".exe"):
                            exe = exe[:-4]
                        if exe:
                            return _safe_folder(exe)
                finally:
                    kernel32.CloseHandle(hproc)
    except Exception:
        pass
    return "其他程序"


# ===================== 截图 =====================
def capture_screen():
    x = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    y = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    w = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    h = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    if w <= 0 or h <= 0:
        raise RuntimeError("无法获取屏幕尺寸")

    hdc = user32.GetDC(0)
    if not hdc:
        raise RuntimeError("GetDC 失败")
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(memdc, bmp)
    ok = gdi32.BitBlt(memdc, 0, 0, w, h, hdc, x, y, SRCCOPY)

    bi = BITMAPINFO()
    bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.bmiHeader.biWidth = w
    bi.bmiHeader.biHeight = h
    bi.bmiHeader.biPlanes = 1
    bi.bmiHeader.biBitCount = 32
    bi.bmiHeader.biCompression = 0

    stride = ((w * 32 + 31) // 32) * 4
    buf = ctypes.create_string_buffer(stride * h)
    got = 0
    if ok:
        got = gdi32.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bi), DIB_RGB_COLORS)

    gdi32.SelectObject(memdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(0, hdc)

    if not ok or got != h:
        raise RuntimeError("屏幕抓取失败 (全屏独占游戏请改用无边框窗口模式)")
    return w, h, stride, buf.raw


def raw_to_rgb_rows(w, h, stride, raw):
    # Windows 32 位 DIB 的字节序是 BGRA(小端), 必须交换 R/B 才是标准 RGB。
    # 之前直接按顺序写导致红蓝对调, 画面整体偏棕红。
    row_size = w * 4
    rows = []
    for yy in range(h):
        src = (h - 1 - yy) * stride
        row = raw[src:src + row_size]
        rgb = bytearray(w * 3)
        rgb[0::3] = row[2::4]  # R <- DIB 的第 2 字节
        rgb[1::3] = row[1::4]  # G
        rgb[2::3] = row[0::4]  # B <- DIB 的第 0 字节
        rows.append(bytes(rgb))
    return rows


# ===================== DXGI 桌面复制备用链路 =====================
# 全屏独占 DirectX 游戏会让 GDI BitBlt 抓到黑屏,
# 但 DXGI Desktop Duplication 读的是 DWM 合成后的桌面, 能拿到真实画面。
_dxgi_lock = threading.Lock()
_dxgi_camera = None
_dxgi_available = True
_tray_icon = None


def dxgi_capture():
    """返回 (w, h, rgb_rows); 不可用或失败返回 None。"""
    global _dxgi_camera, _dxgi_available
    if not _dxgi_available:
        return None
    with _dxgi_lock:
        try:
            if _dxgi_camera is None:
                import dxcam
                _dxgi_camera = dxcam.create(
                    output_color="RGB", processor_backend="numpy"
                )
            frame = None
            for _ in range(3):
                frame = _dxgi_camera.grab()
                if frame is not None:
                    break
                time.sleep(0.12)
            if frame is None:
                return None
            h, w = int(frame.shape[0]), int(frame.shape[1])
            data = frame.tobytes()
            rows = [data[y * w * 3:(y + 1) * w * 3] for y in range(h)]
            return w, h, rows
        except Exception:
            _dxgi_available = False
            return None


def is_mostly_black(rows, threshold=7, ratio=0.985):
    """采样检测是否几乎全黑 (全屏独占游戏黑屏特征)。"""
    samples = dark = 0
    row_step = max(1, len(rows) // 48)
    for row in rows[::row_step]:
        n = len(row)
        px_step = max(3, (n // 320) * 3)
        for i in range(0, n - 2, px_step):
            samples += 1
            if row[i] <= threshold and row[i + 1] <= threshold and row[i + 2] <= threshold:
                dark += 1
    if samples < 50:
        return False
    return (dark / samples) >= ratio


_shutter_wav_path = None   # 解析后的音效文件路径 (缓存)
_shutter_lock = threading.Lock()
# 依次尝试的文件名: 打包资源用 ASCII 名最稳妥, 其余是手动放置的兜底
SHUTTER_WAV_NAMES = ("shutter.wav", "快门音.wav", "快门音_试听.wav")


def _resolve_shutter_wav():
    """定位快门音文件: 优先打包内资源 (_MEIPASS), 其次 exe/脚本同目录。"""
    global _shutter_wav_path
    with _shutter_lock:
        if _shutter_wav_path and os.path.isfile(_shutter_wav_path):
            return _shutter_wav_path
        roots = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(meipass)
        roots.append(app_dir())
        for root in roots:
            for name in SHUTTER_WAV_NAMES:
                cand = os.path.join(root, name)
                if os.path.isfile(cand):
                    _shutter_wav_path = cand
                    return cand
        return None


def play_shutter():
    """播放 Steam 原声快门音, 异步, 不阻塞截图。

    关键坑: SND_MEMORY (内存里播放) 在部分声卡/驱动上会"假成功"——
    PlaySound 返回成功但完全没有声音。实测本机就是这种情况。
    改用 SND_FILENAME 播放磁盘上的真实 WAV 文件才可靠。
    """
    try:
        import winsound
        path = _resolve_shutter_wav()
        if path:
            winsound.PlaySound(
                path,
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
            return
        # 找不到文件时退回系统提示音
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass


# ===================== Steam 风格截图提示弹窗 =====================
# 右下角显示缩略图 + "已截图", 几秒后自动消失。
# 两道措施确保它不会被下一张截图拍进去:
#   1) WDA_EXCLUDEFROMCAPTURE: 系统级捕获 (GDI/DXGI) 自动排除该窗口
#   2) 截图前主动 ShowWindow(SW_HIDE), 截图完成后再显示
hwnd_toast = None
_toast_rows = None       # 原始截图 RGB 行 (仅留作调试/兜底)
_toast_w = 0
_toast_h = 0
_toast_dib = None        # 预生成的 24bpp DIB 缩略图 (BGR + 4字节对齐)
_toast_dib_w = 0
_toast_dib_h = 0
_toast_name = ""
_toast_path = ""         # 当前提示对应的截图完整路径, 点弹窗时打开其所在文件夹
_toast_source = ""
_toast_startup = False   # True = 显示"启动成功"提示
_toast_bind = False      # True = 显示绑定相关提示
_toast_bind_title = ""
_toast_bind_label = ""
_toast_bind_key = ""     # 非空时在弹窗中央画一个大按键名
_startup_icon = None
_toast_lock = threading.Lock()


def _rgb_to_dib(rgb, tw, th, stride):
    """把紧密排列的 RGB 数据转成 24bpp DIB 格式 (BGR + 每行 4 字节对齐)。

    DIB 每像素 3 字节, 顺序是 B,G,R; 源数据是 R,G,B, 所以要首尾互换。
    """
    row_bytes = tw * 3
    out = bytearray(stride * th)
    for y in range(th):
        s = y * row_bytes
        d = y * stride
        out[d:d + row_bytes:3] = rgb[s + 2:s + row_bytes:3]       # B <- 源的 B
        out[d + 1:d + row_bytes:3] = rgb[s + 1:s + row_bytes:3]   # G
        out[d + 2:d + row_bytes:3] = rgb[s:s + row_bytes:3]       # R <- 源的 R
    return bytes(out)


def _make_thumb(rows, w, h, box_w, box_h):
    """等比缩略图, 返回 (dib_bytes, tw, th) 供 StretchDIBits 使用。

    返回的数据必须满足 24bpp DIB 的两条硬性要求, 否则画面会坏:
      1) 每行按 4 字节对齐: DIB 的 stride 恒为 4 的倍数。若按紧密排列
         (tw*3) 提供, 每行会差 1~3 字节, StretchDIBits 按对齐后的 stride
         逐行读取, 错位不断累积 -> 画面斜向撕裂。典型: 16:9 分辨率算出的
         缩略图是 227 宽, 227*3=681 而 DIB 要求 684, 每行差 3 字节。
      2) 字节序是 BGR 而非 RGB: 直接传 RGB 会红蓝颠倒, 草地变红、
         人物皮肤发蓝。
    """
    scale = min(box_w / float(w), box_h / float(h))
    tw = max(1, int(w * scale))
    th = max(1, int(h * scale))
    stride = (tw * 3 + 3) & ~3          # 向上对齐到 4 的倍数
    row_bytes = tw * 3

    # 优先用 Pillow 做 LANCZOS 缩放: 2560x1440 缩到 227x128 是 1/11,
    # 最近邻采样会丢掉绝大部分细节并产生锯齿。Pillow 是 C 实现, 更快也更清晰。
    try:
        from PIL import Image
        resample = getattr(Image, "Resampling", Image).LANCZOS
        src = Image.frombytes("RGB", (w, h), b"".join(rows))
        try:
            small = src.resize((tw, th), resample)
            rgb = small.tobytes()
            small.close()
        finally:
            src.close()
        if len(rgb) == row_bytes * th:
            return _rgb_to_dib(rgb, tw, th, stride), tw, th
    except Exception:
        pass

    # 兜底: 最近邻采样 (Pillow 不可用时)
    rgb = bytearray(row_bytes * th)
    for y in range(th):
        src_row = rows[min(h - 1, int(y * h / th))]
        d = y * row_bytes
        for x in range(tw):
            sx = min(w - 1, int(x * w / tw)) * 3
            rgb[d] = src_row[sx]
            rgb[d + 1] = src_row[sx + 1]
            rgb[d + 2] = src_row[sx + 2]
            d += 3
    return _rgb_to_dib(rgb, tw, th, stride), tw, th


@WNDPROC
def toast_proc(hwnd, msg, wparam, lparam):
    if msg == WM_ERASEBKGND:
        return 1
    if msg == WM_PAINT:
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        try:
            gdi32.SetBkMode(hdc, BKMODE_TRANSPARENT)
            # 深色背景
            brush = gdi32.CreateSolidBrush(0x1B1B22)  # COLORREF 是 0x00BBGGRR
            rect = wt.RECT()
            user32.GetClientRect(hwnd, ctypes.byref(rect))
            user32.FillRect(hdc, ctypes.byref(rect), brush)
            gdi32.DeleteObject(brush)
            # 边框: Rectangle() 会先用"当前画刷"填充内部再描边, 而 DC 默认
            # 画刷是白色实心刷 —— 直接调用会把刚填好的深色背景整个盖成白色,
            # 白字标题(已截图)画在白底上就完全看不见了。
            # 必须先选入 NULL_BRUSH 让它只描边不着色。
            pen = gdi32.CreatePen(0, 1, 0x4A4A58)       # PS_SOLID
            null_brush = gdi32.GetStockObject(NULL_BRUSH)
            old_pen = gdi32.SelectObject(hdc, pen)
            old_brush = gdi32.SelectObject(hdc, null_brush)
            gdi32.Rectangle(hdc, 0, 0, rect.right, rect.bottom)
            gdi32.SelectObject(hdc, old_brush)
            gdi32.SelectObject(hdc, old_pen)
            gdi32.DeleteObject(pen)

            with _toast_lock:
                dib = _toast_dib
                dwt, dth = _toast_dib_w, _toast_dib_h
                name = _toast_name
                source = _toast_source
                startup = _toast_startup
                bind = _toast_bind
                bind_title = _toast_bind_title
                bind_label = _toast_bind_label
                bind_key = _toast_bind_key

            if startup:
                # 启动提示: 居中显示程序图标
                icon = _get_startup_icon()
                if icon:
                    user32.DrawIconEx(
                        hdc, (TOAST_W - 64) // 2, 24, icon, 64, 64, 0, None, 0x0003
                    )
            elif bind:
                # 绑定提示: 中间画一个"按键牌", 一眼能看到当前/待绑定按键
                box = wt.RECT(34, 22, TOAST_W - 34, 106)
                pen2 = gdi32.CreatePen(0, 1, 0x4A4A58)
                old_pen2 = gdi32.SelectObject(hdc, pen2)
                old_brush2 = gdi32.SelectObject(hdc, gdi32.GetStockObject(NULL_BRUSH))
                gdi32.Rectangle(hdc, box.left, box.top, box.right, box.bottom)
                gdi32.SelectObject(hdc, old_brush2)
                gdi32.SelectObject(hdc, old_pen2)
                gdi32.DeleteObject(pen2)
                key_font = gdi32.CreateFontW(
                    -30 if len(bind_key) <= 8 else -22, 0, 0, 0, 700, 0, 0, 0, 0, 0, 0, 0,
                    "Microsoft YaHei"
                )
                old_kf = gdi32.SelectObject(hdc, key_font)
                gdi32.SetTextColor(hdc, 0xFFFFFF)
                user32.DrawTextW(hdc, bind_key or "等待按键…", -1,
                                 ctypes.byref(box), DT_CENTER | DT_VCENTER | DT_SINGLELINE)
                gdi32.SelectObject(hdc, old_kf)
                gdi32.DeleteObject(key_font)
            elif dib is not None and dwt and dth:
                # 直接用预生成的 DIB 缓存: 缩放很贵 (约 35ms), 不能放在
                # WM_PAINT 里做, 否则窗口每次重绘都会重新算一遍。
                x0 = (TOAST_W - dwt) // 2
                y0 = 8
                bi = BITMAPINFO()
                bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bi.bmiHeader.biWidth = dwt
                bi.bmiHeader.biHeight = -dth  # top-down
                bi.bmiHeader.biPlanes = 1
                bi.bmiHeader.biBitCount = 24
                gdi32.StretchDIBits(
                    hdc, x0, y0, dwt, dth, 0, 0, dwt, dth,
                    dib, ctypes.byref(bi), DIB_RGB_COLORS, SRCCOPY,
                )

            # 标题
            font = gdi32.CreateFontW(
                -22 if startup else -20, 0, 0, 0, 700, 0, 0, 0, 0, 0, 0, 0,
                "Microsoft YaHei"
            )
            old_font = gdi32.SelectObject(hdc, font)
            gdi32.SetTextColor(hdc, 0x44D18B if (startup or bind) else 0xFFFFFF)
            tr = wt.RECT(8, TOAST_H - 56, TOAST_W - 8, TOAST_H - 28)
            title = ("启动成功" if startup else
                     (bind_title if bind else "已截图"))
            user32.DrawTextW(hdc, title, -1,
                            ctypes.byref(tr), DT_CENTER | DT_VCENTER | DT_SINGLELINE)
            gdi32.SelectObject(hdc, old_font)
            gdi32.DeleteObject(font)

            # 文件名 + 来源标注
            font2 = gdi32.CreateFontW(
                -14, 0, 0, 0, 400, 0, 0, 0, 0, 0, 0, 0, "Microsoft YaHei"
            )
            old2 = gdi32.SelectObject(hdc, font2)
            gdi32.SetTextColor(hdc, 0xB0B4C0)
            if startup:
                label = "按 %s 截图 · 右键托盘切换画质" % hotkey_name()
            elif bind:
                label = bind_label
            else:
                label = name + (("  · " + source) if source else "")
            tr2 = wt.RECT(8, TOAST_H - 28, TOAST_W - 8, TOAST_H - 4)
            user32.DrawTextW(hdc, label, -1, ctypes.byref(tr2),
                            DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS)
            gdi32.SelectObject(hdc, old2)
            gdi32.DeleteObject(font2)
        finally:
            user32.EndPaint(hwnd, ctypes.byref(ps))
        return 0
    if msg == WM_TIMER and wparam == TIMER_KEEP_TOP:
        # 周期性抢占顶层: 对抗游戏窗口把提示压到后面
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0,
                            0x0001 | 0x0002 | 0x0010)  # NOSIZE|NOMOVE|NOACTIVATE
        return 0
    if msg == WM_TIMER and wparam == TIMER_BIND:
        cancel_bind("15 秒内未按键，未更改截图键")
        return 0
    if msg == WM_TIMER and wparam == TIMER_TOAST:
        user32.KillTimer(hwnd, TIMER_TOAST)
        user32.KillTimer(hwnd, TIMER_KEEP_TOP)
        user32.KillTimer(hwnd, TIMER_BIND)
        user32.ShowWindow(hwnd, SW_HIDE)
        return 0
    if msg == WM_LBUTTONUP:
        if _binding:
            cancel_bind()   # 绑定中点提示窗 = 取消, 不打开文件夹
        else:
            open_toast_folder()
            user32.ShowWindow(hwnd, SW_HIDE)
        return 0
    if msg == WM_DESTROY:
        user32.KillTimer(hwnd, TIMER_TOAST)
        user32.KillTimer(hwnd, TIMER_BIND)
        return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def _get_startup_icon():
    """提取 exe 里的大图标用于启动弹窗, 失败返回 None。"""
    global _startup_icon
    if _startup_icon is not None:
        return _startup_icon
    try:
        large, small = wt.HICON(), wt.HICON()
        n = shell32.ExtractIconExW(
            os.path.abspath(sys.executable), 0,
            ctypes.byref(large), ctypes.byref(small), 1,
        )
        if n and large.value:
            _startup_icon = large
            return large
        if n and small.value:
            _startup_icon = small
            return small
    except Exception:
        pass
    return None


def create_toast():
    global hwnd_toast
    hinst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSW()
    wc.style = 0
    wc.lpfnWndProc = toast_proc
    wc.hInstance = hinst
    wc.hIcon = load_app_icon()
    wc.lpszClassName = "F12ShotToastWnd"
    if not user32.RegisterClassW(ctypes.byref(wc)) and ctypes.get_last_error() != 1410:
        return None
    hwnd = user32.CreateWindowExW(
        WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE,
        "F12ShotToastWnd", "已截图", WS_POPUP,
        0, 0, TOAST_W, TOAST_H, None, None, hinst, None,
    )
    if not hwnd:
        return None
    # 系统级截图/录屏排除
    try:
        user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass
    user32.ShowWindow(hwnd, SW_HIDE)
    hwnd_toast = hwnd
    return hwnd


def toast_hide():
    """截图前调用: 立即隐藏弹窗, 避免被截进去。"""
    with _hwnd_lock:
        target = hwnd_toast
    if target:
        user32.KillTimer(target, TIMER_TOAST)
        user32.KillTimer(target, TIMER_KEEP_TOP)
        user32.KillTimer(target, TIMER_BIND)
        user32.ShowWindow(target, SW_HIDE)


def _show_toast(target, duration):
    """把提示窗放到右下角并显示 duration 毫秒。"""
    sx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    sy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    sw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    sh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    x = sx + sw - TOAST_W - TOAST_MARGIN
    y = sy + sh - TOAST_H - TOAST_MARGIN - 40
    # 关键: 不能带 SWP_NOZORDER(0x0004), 否则 HWND_TOPMOST(-1) 被忽略,
    # 游戏窗口一抢前台就把提示压到后面。用 SWP_NOACTIVATE 避免抢占键盘焦点。
    user32.SetWindowPos(target, -1, x, y, TOAST_W, TOAST_H,
                        0x0001 | 0x0010)  # SWP_NOSIZE|SWP_NOACTIVATE
    user32.InvalidateRect(target, None, 1)
    user32.ShowWindow(target, SW_SHOWNOACTIVATE)
    # 反复置顶: 有些游戏会周期性把自己设为顶层, 单次置顶会被重新压下去
    user32.SetTimer(target, TIMER_KEEP_TOP, 120, None)
    user32.SetTimer(target, TIMER_TOAST, duration, None)


def toast_show(rows, w, h, name, source, path=None):
    """截图后调用: 更新缩略图并在右下角显示 3.5 秒。"""
    with _hwnd_lock:
        target = hwnd_toast
    if not target:
        return
    # 缩略图在这里一次性生成好。缩放 2560x1440 -> 227x128 约 35ms,
    # 如果放到 WM_PAINT 里, 窗口每重绘一次就要重算一遍, 会明显卡顿。
    try:
        dib, tw, th = _make_thumb(rows, w, h, TOAST_W - 16, TOAST_H - 58)
    except Exception:
        dib, tw, th = None, 0, 0
    with _toast_lock:
        globals()["_toast_rows"] = rows
        globals()["_toast_w"] = w
        globals()["_toast_h"] = h
        globals()["_toast_dib"] = dib
        globals()["_toast_dib_w"] = tw
        globals()["_toast_dib_h"] = th
        globals()["_toast_name"] = name
        globals()["_toast_path"] = path or ""
        globals()["_toast_source"] = source
        globals()["_toast_startup"] = False
        globals()["_toast_bind"] = False
    _show_toast(target, 3500)


def toast_startup():
    """程序启动后调用: 右下角显示 4 秒的"启动成功"提示。"""
    with _hwnd_lock:
        target = hwnd_toast
    if not target:
        return
    with _toast_lock:
        globals()["_toast_startup"] = True
        globals()["_toast_bind"] = False
        globals()["_toast_path"] = ""
        globals()["_toast_rows"] = None
        globals()["_toast_dib"] = None
        globals()["_toast_dib_w"] = 0
        globals()["_toast_dib_h"] = 0
    _show_toast(target, 4000)


def toast_bind(title, label, duration, timeout=False, key=""):
    """显示绑定流程的提示窗。timeout=True 时额外启动绑定超时计时器。"""
    with _hwnd_lock:
        target = hwnd_toast
    if not target:
        return
    with _toast_lock:
        globals()["_toast_bind"] = True
        globals()["_toast_bind_title"] = title
        globals()["_toast_bind_label"] = label
        globals()["_toast_bind_key"] = key
        globals()["_toast_startup"] = False
        globals()["_toast_path"] = ""
        globals()["_toast_rows"] = None
        globals()["_toast_dib"] = None
        globals()["_toast_dib_w"] = 0
        globals()["_toast_dib_h"] = 0
    # 绑定提示要比超时计时器多活一会儿, 否则超时的取消提示会被立刻盖掉
    _show_toast(target, duration + 3000 if timeout else duration)
    if timeout:
        user32.SetTimer(target, TIMER_BIND, duration, None)


def balloon(title, text):
    with _hwnd_lock:
        target = hwnd_main
    if not target:
        return

    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.hWnd = target
    nid.uID = 1
    nid.uFlags = NIF_INFO
    nid.szInfoTitle = title
    nid.szInfo = text
    nid.uTimeoutOrVersion = 0x4  # NOTIFYICON_VERSION_4
    nid.dwInfoFlags = 0
    shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))


# ===================== 截图流水线 =====================
# 两级队列, 把"用户感知的反馈"和"磁盘写入"彻底解耦:
#
#   按下 F12 --> [抓屏队列] --> 抓屏线程: 抓屏 + 缩略图 + 音效 + 弹窗 (约 80ms)
#                                     |
#                                     +--> [写盘队列] --> 写盘线程: 串行原子写
#
# 为什么这样设计:
#   - 原来音效和弹窗排在写盘之后, 磁盘慢就被拖慢。实测 U 盘 0.1MB/s,
#     一张 2560x1440 要 2.8~8.3 秒才写完, 用户要等好几秒才看到提示。
#     现在缩略图在内存里, 不必等文件落盘, 按下立刻有反馈。
#   - 原来每次截图都新开一个线程直接写盘。U 盘上并发随机写性能会崩:
#     实测 4 张并发写总共 16 秒, 第 2~4 张都超过 12 秒, 还各自占 10MB 内存。
#     现在写盘线程只有一个, 严格串行。
_capture_q = queue.Queue(maxsize=3)     # 待抓屏请求 (满了说明抓屏都跟不上)
_save_q = queue.Queue(maxsize=6)        # 待写盘任务 (满了说明磁盘太慢)
_pipeline_lock = threading.Lock()
_pipeline_started = False
# 已分配但可能还没落盘的文件名。抓屏和写盘解耦后, 只靠 os.path.exists
# 判断重名是不够的 —— 同一秒内连拍的几张图都还没写进磁盘, 会全部拿到
# 同一个名字, 后写的把先写的覆盖掉(实测 4 按只剩 2 个文件)。
_alloc_lock = threading.Lock()
_alloc_names = set()


def _alloc_shot_path(app, ext):
    """给这一张截图分配唯一文件名 (含内存中已分配但未落盘的名字)。"""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    target_dir = os.path.join(SHOT_DIR, app)
    with _alloc_lock:
        n = 2
        name = "%s_截图_%s%s" % (app, ts, ext)
        path = os.path.join(target_dir, name)
        while name in _alloc_names or os.path.exists(path):
            name = "%s_截图_%s_%d%s" % (app, ts, n, ext)
            path = os.path.join(target_dir, name)
            n += 1
        _alloc_names.add(name)
    return name, path


def _release_shot_name(path):
    """写盘结束(成功或失败)后释放名字, 避免集合无限增长。"""
    base = os.path.basename(path)
    with _alloc_lock:
        _alloc_names.discard(base)


def _pipeline_start():
    """懒启动两级流水线线程, 幂等。"""
    global _pipeline_started
    with _pipeline_lock:
        if _pipeline_started:
            return
        _pipeline_started = True
    threading.Thread(target=_capture_worker, name="f12-capture", daemon=True).start()
    threading.Thread(target=_save_worker, name="f12-save", daemon=True).start()


def _capture_worker():
    """抓屏 + 立即反馈 + 投递写盘任务。抓屏很快, 不等磁盘。"""
    while True:
        job = _capture_q.get()
        if job is None:
            break
        force_dxgi, app, ext = job
        try:
            # 关键: 先隐藏弹窗, 防止它被这次截图拍进去
            toast_hide()
            source = "GDI"
            if force_dxgi:
                alt = dxgi_capture()
                if alt is None:
                    raise RuntimeError("桌面复制不可用 (DXGI)")
                w, h, rows = alt
                source = "DXGI"
            else:
                w, h, stride, raw = capture_screen()
                rows = raw_to_rgb_rows(w, h, stride, raw)
                # 黑屏时自动切换到 DXGI 桌面复制
                if is_mostly_black(rows):
                    alt = dxgi_capture()
                    if alt is not None:
                        w, h, rows = alt
                        source = "DXGI"

            target_dir = os.path.join(SHOT_DIR, app)
            try:
                os.makedirs(target_dir, exist_ok=True)
            except Exception:
                pass

            name, path = _alloc_shot_path(app, ext)

            # 先给反馈: 缩略图就在内存里, 不需要等文件写进磁盘
            play_shutter()
            tag = "桌面复制" if source == "DXGI" else ""
            toast_show(rows, w, h, name, tag, path)

            # 再排队写盘。满了说明磁盘跟不上, 跳过这一张并明确告知
            try:
                _save_q.put_nowait((path, w, h, rows))
            except queue.Full:
                _release_shot_name(path)
                balloon("磁盘写入跟不上",
                        "待保存的截图已排满 6 张, 这次未保存。建议换到本地硬盘。")
        except Exception as exc:
            try:
                balloon("截图失败", str(exc)[:180])
            except Exception:
                pass
        finally:
            _capture_q.task_done()


def _save_worker():
    """串行写盘。慢盘上并发写只会互相拖慢, 所以固定单线程。"""
    while True:
        job = _save_q.get()
        if job is None:
            break
        path, w, h, rows = job
        try:
            atomic_save_image(path, w, h, rows)
        except Exception as exc:
            try:
                balloon("截图保存失败",
                        "%s\n%s" % (os.path.basename(path), str(exc)[:140]))
            except Exception:
                pass
        finally:
            _release_shot_name(path)
            _save_q.task_done()


def drain_save_queue(timeout=8.0):
    """退出前尽量把待写盘的截图写完, 避免队列里的图丢失。"""
    end = time.time() + timeout
    while (_capture_q.unfinished_tasks or _save_q.unfinished_tasks) and time.time() < end:
        time.sleep(0.05)


def shot_worker(force_dxgi=False):
    """同步执行一次完整截图 (抓屏 + 等写盘), 仅 --test 和调试使用。"""
    source = "GDI"
    toast_hide()
    app = _shot_app or foreground_app_name() or "其他程序"
    target_dir = os.path.join(SHOT_DIR, app)
    os.makedirs(target_dir, exist_ok=True)

    if force_dxgi:
        alt = dxgi_capture()
        if alt is None:
            raise RuntimeError("桌面复制不可用 (DXGI)")
        w, h, rows = alt
        source = "DXGI"
    else:
        w, h, stride, raw = capture_screen()
        rows = raw_to_rgb_rows(w, h, stride, raw)
        if is_mostly_black(rows):
            alt = dxgi_capture()
            if alt is not None:
                w, h, rows = alt
                source = "DXGI"

    name, path = _alloc_shot_path(app, output_ext)
    try:
        atomic_save_image(path, w, h, rows)
    finally:
        _release_shot_name(path)
    play_shutter()
    toast_show(rows, w, h, name, "桌面复制" if source == "DXGI" else "")
    return path


def request_shot(force_dxgi=False):
    global last_shot
    if _binding:
        # 绑定期间点了"立即截图": 视为放弃绑定, 不触发截图
        cancel_bind("已取消绑定，本次未截图")
        return
    now = time.perf_counter()
    if now - last_shot < 0.45 and not force_dxgi:
        return
    last_shot = now
    # 在触发瞬间(主线程)捕获前台程序名: 异步线程执行时前台可能已切换
    app = foreground_app_name() or "其他程序"
    _pipeline_start()
    try:
        _capture_q.put_nowait((force_dxgi, app, output_ext))
    except queue.Full:
        try:
            balloon("截图过于频繁", "上一张还在抓屏, 这一次已跳过")
        except Exception:
            pass


# ===================== 键盘钩子 =====================
@HOOKPROC
def keyboard_proc(nCode, wParam, lParam):
    try:
        if nCode >= HC_ACTION:
            kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            vk = kb.vkCode
            down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN) and not (kb.flags & LLKHF_UP)

            if _binding:
                # 绑定中: 所有键盘事件都吞掉, 避免按键漏进游戏/输入框
                if down:
                    _swallowed_vks.add(vk)
                    if vk == VK_ESCAPE:
                        cancel_bind()
                    elif vk not in _MODIFIER_VKS:
                        finish_bind(vk, current_mods())
                elif vk in _swallowed_vks:
                    _swallowed_vks.discard(vk)
                return 1

            if vk == hotkey_vk:
                if down and current_mods() == hotkey_mods:
                    _swallowed_vks.add(vk)
                    post_hotkey_shot()
                    # 吞掉截图键, 避免游戏内同按键功能被重复触发
                    return 1
                if not down and vk in _swallowed_vks:
                    # 修饰键可能先松开, 抬键事件仍要配套吞掉
                    _swallowed_vks.discard(vk)
                    return 1
    except Exception:
        pass
    return user32.CallNextHookEx(hook_handle, nCode, wParam, lParam)


# ===================== 窗口与托盘 =====================
@WNDPROC
def wnd_proc(hwnd, msg, wparam, lparam):
    global output_ext
    if msg == WM_APP_SHOT:
        request_shot()
        return 0
    if msg == WM_HOTKEY:
        # 系统级热键: 管理员游戏里也能收到
        post_hotkey_shot()
        return 0
    if msg == WM_INPUT:
        try:
            handle_raw_input(lparam)
        except Exception:
            pass
        return 0
    if msg == WM_TRAYICON:
        ev = lparam & 0xFFFFFFFF
        if ev in (WM_RBUTTONUP, WM_CONTEXTMENU):
            show_menu(hwnd)
        elif ev in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
            request_shot()
        return 0
    if msg == WM_COMMAND:
        cmd = wparam & 0xFFFF
        if cmd == ID_SHOT:
            request_shot()
        elif cmd == ID_OPEN:
            open_folder()
        elif cmd == ID_DXGI:
            request_shot(force_dxgi=True)
        elif cmd == ID_BIND:
            start_bind()
        elif cmd == ID_RESET:
            reset_hotkey()
        elif cmd in (ID_PNG, ID_JPEG):
            output_ext = '.png' if cmd == ID_PNG else '.jpg'
            update_tray_tip()
            if not save_hotkey_config():
                balloon('输出质量已切换', '配置写入失败，仅本次运行有效。')
        elif cmd == ID_EXIT:
            user32.DestroyWindow(hwnd)
        return 0
    if msg == WM_DESTROY:
        cleanup()
        user32.PostQuitMessage(0)
        return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def create_tray_menu():
    menu = user32.CreatePopupMenu()
    user32.AppendMenuW(menu, MF_STRING, ID_SHOT, "立即截图 (%s)" % hotkey_name())
    user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
    for cmd, ext, label in ((ID_PNG, '.png', '原图 PNG（无损）'),
                            (ID_JPEG, '.jpg', '压缩 JPEG（质量 %d）' % JPEG_QUALITY)):
        flags = MF_STRING | (MF_CHECKED if output_ext == ext else 0)
        user32.AppendMenuW(menu, flags, cmd, '截图画质：' + label)
    user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
    user32.AppendMenuW(menu, MF_STRING, ID_BIND,
                       "绑定截图按键… (当前 %s)" % hotkey_name())
    user32.AppendMenuW(menu, MF_STRING, ID_RESET, "恢复默认 F12")
    user32.AppendMenuW(menu, MF_STRING, ID_DXGI, "用桌面复制截图 (全屏游戏)")
    user32.AppendMenuW(menu, MF_STRING, ID_OPEN, "打开截图文件夹")
    user32.AppendMenuW(menu, MF_STRING, ID_EXIT, "退出")
    return menu


def show_menu(hwnd):
    menu = create_tray_menu()
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    user32.SetForegroundWindow(hwnd)
    user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON, pt.x, pt.y, 0, hwnd, None)
    user32.DestroyMenu(menu)


def open_folder():
    try:
        if not os.path.isdir(SHOT_DIR):
            os.makedirs(SHOT_DIR, exist_ok=True)
        os.startfile(SHOT_DIR)
    except Exception:
        pass


def open_toast_folder():
    """点击截图弹窗: 打开这张截图所在的程序文件夹, 并选中该文件。"""
    with _toast_lock:
        path = _toast_path
        name = _toast_name
    if path and os.path.isfile(path):
        try:
            shell32.ShellExecuteW(
                None, "open", "explorer.exe",
                '/select,"%s"' % path, None, 1,
            )
            return
        except Exception:
            pass
    folder = os.path.dirname(path) if path else ""
    if folder and os.path.isdir(folder):
        try:
            os.startfile(folder)
            return
        except Exception:
            pass
    open_folder()


def load_app_icon():
    """从 exe 自身资源里提取图标; 失败则回退系统默认图标。"""
    global _tray_icon
    try:
        large, small = wt.HICON(), wt.HICON()
        exe = os.path.abspath(sys.executable)
        n = shell32.ExtractIconExW(exe, 0, ctypes.byref(large), ctypes.byref(small), 1)
        if n and small.value:
            _tray_icon = small
            return small
        if n and large.value:
            _tray_icon = large
            return large
    except Exception:
        pass
    return user32.LoadIconW(None, ctypes.cast(IDI_APPLICATION, wt.LPCWSTR))


def add_tray(hwnd, tip=None, info=None):
    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.hWnd = hwnd
    nid.uID = 1
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    nid.uCallbackMessage = WM_TRAYICON
    nid.hIcon = load_app_icon()
    nid.szTip = tip or tray_tip()
    if info:
        nid.uFlags |= NIF_INFO
        nid.szInfoTitle = "F12 截图工具"
        nid.szInfo = info
        nid.uTimeoutOrVersion = 0x4
    return shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))


def cleanup():
    global hook_handle, hwnd_main, hwnd_toast
    # 退出前把还没写盘的截图写完: 写盘线程是 daemon, 直接把进程干掉
    # 会让队列里的图白截一场。给最多 8 秒, 慢盘也不至于无限等。
    try:
        drain_save_queue(8.0)
    except Exception:
        pass
    with _hwnd_lock:
        t = hwnd_toast
    if t:
        try:
            user32.DestroyWindow(t)
        except Exception:
            pass
        hwnd_toast = None
    if hook_handle:
        user32.UnhookWindowsHookEx(hook_handle)
        hook_handle = None
    unregister_system_hotkey()
    with _hwnd_lock:
        target = hwnd_main
    if target:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = target
        nid.uID = 1
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
    hwnd_main = None
    global _tray_icon, _startup_icon
    if _tray_icon is not None:
        try:
            user32.DestroyIcon(_tray_icon)
        except Exception:
            pass
        _tray_icon = None
    if _startup_icon is not None:
        try:
            user32.DestroyIcon(_startup_icon)
        except Exception:
            pass
        _startup_icon = None


def run():
    global hook_handle, hwnd_main
    load_hotkey_config()
    migrate_legacy_shots()
    os.makedirs(SHOT_DIR, exist_ok=True)
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

    hinst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSW()
    wc.style = 0
    wc.lpfnWndProc = wnd_proc
    wc.hInstance = hinst
    wc.hIcon = load_app_icon()
    wc.lpszClassName = "F12ShotHiddenWnd"
    atom = user32.RegisterClassW(ctypes.byref(wc))
    if not atom and ctypes.get_last_error() != 1410:  # 1410 = 类已存在
        raise RuntimeError("注册窗口类失败: %d" % ctypes.get_last_error())

    hwnd = user32.CreateWindowExW(
        0, "F12ShotHiddenWnd", "F12Shot", 0,
        0, 0, 0, 0, None, None, hinst, None,
    )
    if not hwnd:
        raise RuntimeError("创建窗口失败")
    hwnd_main = hwnd
    register_system_hotkey()
    register_raw_input(hwnd)

    hook_handle = user32.SetWindowsHookExW(
        WH_KEYBOARD_LL, ctypes.cast(keyboard_proc, ctypes.c_void_p), hinst, 0
    )
    if not hook_handle:
        cleanup()
        raise RuntimeError("安装键盘钩子失败: %d" % ctypes.get_last_error())

    # 管理员权限游戏收不到低级钩子, 轮询链路兜底
    threading.Thread(target=hotkey_poll_loop, name="hotkey-poll", daemon=True).start()

    create_toast()
    add_tray(hwnd)
    toast_startup()

    msg = wt.MSG()
    while True:
        ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
        if ret <= 0:
            break
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    cleanup()


def main():
    if '--test-output' in sys.argv:
        # 合成测试图，不抓取桌面；用实际配置与正式编码器验证便携版。
        load_hotkey_config()
        rows = [bytes(v for x in range(256) for v in (x, y, x ^ y))
                for y in range(128)]
        atomic_save_image(os.path.join(app_dir(), 'output-test' + output_ext), 256, 128, rows)
        return
    if "--test-sound" in sys.argv:
        # 自检: 报告音效定位结果并实际播放, 用于验证打包后的 exe
        global _shutter_wav_path
        _shutter_wav_path = None      # 清缓存, 强制重新解析
        print("_MEIPASS:", getattr(sys, "_MEIPASS", None))
        print("app_dir:", app_dir())
        p = _resolve_shutter_wav()
        print("解析到音效:", p)
        print("文件存在:", bool(p and os.path.isfile(p)))
        if p:
            print("文件大小:", os.path.getsize(p), "bytes")
            import wave
            try:
                with wave.open(p, "rb") as wf:
                    print(
                        "格式: %dHz %dch %dbit 时长%.3fs"
                        % (
                            wf.getframerate(),
                            wf.getnchannels(),
                            wf.getsampwidth() * 8,
                            wf.getnframes() / float(wf.getframerate()),
                        )
                    )
            except Exception as e:
                print("读取失败:", e)
        play_shutter()
        print("已调用播放 (SND_FILENAME|SND_ASYNC)")
        import time
        time.sleep(1.2)
        return
    if "--test" in sys.argv:
        load_hotkey_config()
        migrate_legacy_shots()
        os.makedirs(SHOT_DIR, exist_ok=True)
        print("截图目录:", SHOT_DIR)
        alt = dxgi_capture()
        if alt:
            w, h, rows = alt
            name = "截图_测试_DXGI" + output_ext
            print("链路: DXGI 桌面复制")
        else:
            w, h, stride, raw = capture_screen()
            rows = raw_to_rgb_rows(w, h, stride, raw)
            name = "截图_测试_GDI" + output_ext
            print("链路: GDI (黑屏检测=%s)" % is_mostly_black(rows))
        path = os.path.join(SHOT_DIR, name)
        atomic_save_image(path, w, h, rows)
        print("截图:", path, "%dx%d" % (w, h), os.path.getsize(path), "bytes")
        p = _resolve_shutter_wav()
        print("音效文件:", p)
        return
    run()


if __name__ == "__main__":
    main()
