# -*- coding: utf-8 -*-
"""
HMI 变量批量填写器 v2 (HMI Variable Batch Filler)
- 多配置并存，每个独立保存：变量清单 / 动作序列 / 目标窗口 / 起始点
- 动作序列可编辑：支持按键、粘贴、点击、等待、直接打字
- 新建 / 重命名 / 复制 / 删除
- 每行变量名执行一遍动作序列
"""
import ctypes, ctypes.wintypes as wt
import json, os, sys, time, threading, queue
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

# ---- DPI 感知 ----
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

u = ctypes.windll.user32
k = ctypes.windll.kernel32
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
VK_CTRL, VK_V, VK_ENTER, VK_DOWN = 0x11, 0x56, 0x0D, 0x28

k.GlobalAlloc.restype = ctypes.c_void_p; k.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
k.GlobalLock.restype = ctypes.c_void_p;  k.GlobalLock.argtypes = [ctypes.c_void_p]
k.GlobalUnlock.argtypes = [ctypes.c_void_p]
u.SetClipboardData.restype = ctypes.c_void_p
u.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
u.OpenClipboard.argtypes = [ctypes.c_void_p]
u.EmptyClipboard.argtypes = []
u.CloseClipboard.argtypes = []
u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]

VK_MAP = {
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "del": 0x2E, "delete": 0x2E,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74,
    "f6": 0x75, "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79,
    "f11": 0x7A, "f12": 0x7B,
}


VK_F8, VK_F9 = 0x77, 0x78
VK_CTRL, VK_ALT = 0x11, 0x12
VK_P, VK_Q = 0x50, 0x51


DEFAULT_PAUSE_KEY = VK_F8
DEFAULT_STOP_KEY = VK_F9
SETTINGS_FILE = None  # 运行时指向 profiles/_settings.json


# ---------------- 主题 ----------------
THEMES = {
    "light": {
        "bg": "#f2f3f5", "surface": "#ffffff", "fg": "#1b1d21", "muted": "#666b73",
        "border": "#c9cdd4", "ok": "#0a8f3c", "warn": "#c26a00", "accent": "#0078d4",
        "hint": "#4d6a00",
        "btn": "#e8eaed", "btn_active": "#dcdfe4", "sel": "#cfe4ff",
    },
    "dark": {
        "bg": "#1e2126", "surface": "#262a31", "fg": "#e6e8eb", "muted": "#98a1ad",
        "border": "#3a4048", "ok": "#4ec97a", "warn": "#e8a33d", "accent": "#4aa3ff",
        "hint": "#c8e06a",
        "btn": "#2f343c", "btn_active": "#3a4048", "sel": "#34506f",
    },
}

# 旧代码里硬编码的语义色，按主题映射
FG_MAP = {
    "#0a0": "ok", "#080": "ok", "#0a8f3c": "ok", "#4ec97a": "ok",
    "#c60": "warn", "#c26a00": "warn", "#e8a33d": "warn",
    "#666": "muted", "#888": "muted", "#98a1ad": "muted",
}


def detect_system_theme():
    """读 Windows 应用主题：1=浅色，0=深色"""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
        winreg.CloseKey(k)
        return "light" if int(v) == 1 else "dark"
    except Exception:
        return "light"


def load_settings():
    global SETTINGS_FILE
    if SETTINGS_FILE is None:
        SETTINGS_FILE = os.path.join(PROFILE_DIR, "_settings.json")
    d = {"pause_key": DEFAULT_PAUSE_KEY, "stop_key": DEFAULT_STOP_KEY, "theme": "system"}
    try:
        if os.path.exists(SETTINGS_FILE):
            d.update(json.load(open(SETTINGS_FILE, encoding="utf-8")))
    except Exception:
        pass
    return d


def save_settings(d):
    global SETTINGS_FILE
    if SETTINGS_FILE is None:
        SETTINGS_FILE = os.path.join(PROFILE_DIR, "_settings.json")
    try:
        json.dump(d, open(SETTINGS_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    except Exception:
        pass


def vk_name(vk):
    """虚拟码 -> 好认的名字"""
    if vk is None:
        return "未设置"
    special = {
        0x77: "F8", 0x78: "F9", 0x70: "F1", 0x71: "F2", 0x72: "F3", 0x73: "F4",
        0x74: "F5", 0x75: "F6", 0x76: "F7", 0x79: "F10", 0x7A: "F11", 0x7B: "F12",
        0x13: "Pause/Break", 0x91: "ScrollLock", 0x2C: "PrintScreen",
        0x2D: "Insert", 0x24: "Home", 0x23: "End", 0x21: "PageUp", 0x22: "PageDown",
        0x20: "空格", 0x0D: "回车", 0x09: "Tab", 0x1B: "Esc",
    }
    if vk in special:
        return special[vk]
    if 0x30 <= vk <= 0x39:            # 0-9
        return chr(vk)
    if 0x41 <= vk <= 0x5A:            # A-Z
        return chr(vk)
    if 0x60 <= vk <= 0x69:            # 小键盘 0-9
        return "小键盘" + str(vk - 0x60)
    try:
        name = u.GetKeyNameTextW(ctypes.c_int(vk << 16), 64)
        if name:
            return name
    except Exception:
        pass
    return f"VK_{vk}"


class Ctrl:
    """运行期控制：暂停/继续、中止。热键可在界面上自选（默认 F8 / F9）。
    任何前台程序下都响应；不注册系统热键，不与目标软件抢键。"""
    def __init__(self, pause_key=None, stop_key=None):
        st = load_settings()
        self.pause_key = st.get("pause_key", DEFAULT_PAUSE_KEY) if pause_key is None else pause_key
        self.stop_key = st.get("stop_key", DEFAULT_STOP_KEY) if stop_key is None else stop_key
        self.paused = False
        self.aborted = False
        self._prev_pause = False
        self._prev_stop = False

    def _down(self, vk):
        return bool(u.GetAsyncKeyState(vk) & 0x8001)

    def poll(self):
        """轮询热键，返回 True 表示状态有变化"""
        changed = False
        # 主热键（可自定义）始终有效
        k_pause = self._down(self.pause_key)
        k_stop = self._down(self.stop_key)
        # 备用组合键 Ctrl+Alt+P / Ctrl+Alt+Q 始终可用（防 F 键被 Fn 挡住）
        if not k_pause:
            k_pause = self._down(VK_CTRL) and self._down(VK_ALT) and self._down(VK_P)
        if not k_stop:
            k_stop = self._down(VK_CTRL) and self._down(VK_ALT) and self._down(VK_Q)

        if k_pause and not self._prev_pause:
            self.paused = not self.paused
            changed = True
        if k_stop and not self._prev_stop:
            self.aborted = True
            changed = True
        self._prev_pause, self._prev_stop = k_pause, k_stop
        return changed

    def wait_if_paused(self):
        """暂停时在此死等，直到继续或中止；返回 False 表示已中止"""
        while self.paused and not self.aborted:
            self.poll()
            time.sleep(0.05)
        return not self.aborted

    def sleep(self, sec):
        """可中断的 sleep：暂停/中止立即生效"""
        end = time.time() + max(0.0, sec)
        while time.time() < end:
            self.poll()
            if self.aborted:
                return False
            if self.paused:
                if not self.wait_if_paused():
                    return False
                end = time.time() + 0.05
            time.sleep(min(0.02, max(0.001, end - time.time())))
        return not self.aborted


def set_clip(t):
    if not u.OpenClipboard(0):
        return False
    try:
        u.EmptyClipboard()
        d = (t + "\x00").encode("utf-16-le")
        h = k.GlobalAlloc(GMEM_MOVEABLE, len(d))
        p = k.GlobalLock(h)
        ctypes.memmove(p, d, len(d))
        k.GlobalUnlock(h)
        u.SetClipboardData(CF_UNICODETEXT, h)
        return True
    finally:
        u.CloseClipboard()


def key(vk, up=False):
    u.keybd_event(vk, 0, 2 if up else 0, 0)


def tap(vk, hold=0.03):
    key(vk); time.sleep(hold); key(vk, True)


def ctrl_v():
    key(VK_CTRL); key(VK_V); time.sleep(0.05); key(VK_V, True); key(VK_CTRL, True)


def click_at(x, y, double=False):
    u.SetCursorPos(int(x), int(y)); time.sleep(0.12)
    n = 2 if double else 1
    for _ in range(n):
        u.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.03); u.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.05)


def ensure_foreground_at(x, y):
    """确保鼠标坐标处的顶层窗口在前台；若不在，先激活（避免首次点击只激活窗口、不选中格子）"""
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
    u.WindowFromPoint.restype = ctypes.c_void_p
    u.WindowFromPoint.argtypes = [POINT]
    u.GetAncestor.restype = ctypes.c_void_p
    u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    u.GetForegroundWindow.restype = ctypes.c_void_p
    u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    pt = POINT(int(x), int(y))
    hwnd = u.WindowFromPoint(pt)
    if not hwnd:
        return
    # 向上找顶层窗口
    top = u.GetAncestor(hwnd, 2)  # GA_ROOT
    if top:
        hwnd = top
    if u.GetForegroundWindow() != hwnd:
        u.SetForegroundWindow(hwnd)
        time.sleep(0.35)


def window_title_at(x, y):
    """取屏幕坐标 (x,y) 处顶层窗口的标题"""
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
    u.WindowFromPoint.restype = ctypes.c_void_p
    u.WindowFromPoint.argtypes = [POINT]
    u.GetAncestor.restype = ctypes.c_void_p
    u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    hwnd = u.WindowFromPoint(POINT(int(x), int(y)))
    if not hwnd:
        return ""
    top = u.GetAncestor(hwnd, 2)
    if top:
        hwnd = top
    n = u.GetWindowTextLengthW(ctypes.c_void_p(hwnd))
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(ctypes.c_void_p(hwnd), buf, n + 1)
    return buf.value


def focus_by_title(keyword):
    if not keyword:
        return True
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def enum_proc(hwnd, lparam):
        if not u.IsWindowVisible(hwnd):
            return True
        length = u.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        u.GetWindowTextW(hwnd, buf, length + 1)
        if keyword in buf.value:
            found.append(hwnd)
            return False
        return True

    u.EnumWindows(enum_proc, 0)
    if not found:
        return False
    h = found[0]
    if u.IsIconic(h):
        u.ShowWindow(h, 9)
    u.SetForegroundWindow(h)
    time.sleep(0.4)
    return True


DEFAULT_ACTIONS = """key:enter
paste
key:enter
key:down"""


def parse_actions(text):
    """解析动作序列 -> [(action, arg, delay), ...]"""
    steps = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        delay = 0.20
        if "@" in line:
            body, _, dpart = line.partition("@")
            line = body.strip()
            try:
                delay = float(dpart.strip())
            except ValueError:
                pass
        if ":" in line:
            act, _, arg = line.partition(":")
            act = act.strip().lower(); arg = arg.strip()
        else:
            act = line.lower(); arg = ""
        steps.append((act, arg, delay))
    return steps


def run_steps(steps, name, ctl=None):
    ctl = ctl or Ctrl()
    for act, arg, delay in steps:
        if ctl.aborted:
            return False
        if ctl.paused and not ctl.wait_if_paused():
            return False
        if act in ("key", "press"):
            code = VK_MAP.get(arg.lower())
            if code is not None:
                tap(code)
            elif len(arg) == 1:
                vk = u.VkKeyScanW(ord(arg))
                if vk != -1:
                    tap(vk & 0xFF)
        elif act == "paste":
            set_clip(name); ctrl_v()
        elif act == "clip":
            set_clip(name)
        elif act == "click":
            try:
                xs, _, ys = arg.partition(",")
                click_at(int(xs), int(ys), double=False)
            except Exception:
                pass
        elif act == "dclick":
            try:
                xs, _, ys = arg.partition(",")
                click_at(int(xs), int(ys), double=True)
            except Exception:
                pass
        elif act == "type":
            set_clip(arg); ctrl_v()
        elif act == "wait":
            try:
                time.sleep(float(arg))
            except ValueError:
                pass
            continue
        if not ctl.sleep(delay):
            return False
    return True


# ---------------- 版本信息 ----------------
APP_NAME = "HMI 变量批量填写器"
APP_VERSION = "2.1.5"
BUILD_DATE = "2026-12-06"
AUTHOR_EMAIL = "sanzhongchukou@gmail.com"


HELP_TEXT = """【快速开始】
1. 左栏选一个配置（或点「新建」）
2. 在「变量名清单」里填变量名，一行一个（也可点「导入 Excel/txt」）
3. 在右栏「每行执行的动作序列」里写动作，一行一个动作
4. 点「保存配置」
5. 到目标软件里，把鼠标指针指到要开始的第 1 个格子
6. 回来点「▶ 开始填写」→ 确认 → 倒计时结束后自动填

【起点规则】
点「开始填写」那一刻，程序读取鼠标指针所在位置：
  · 倒计时结束 → 单击那里（选中那一列/那一格）→ 开始按序列填
  · 不想让它点，就取消勾选「倒计时结束后先单击鼠标位置」
  · 启动前会校验鼠标下的窗口，不是目标窗口就直接中止，绝不打到别的程序

【动作序列语法】
key:enter        按键。支持 enter/tab/esc/space/backspace/del
                 up/down/left/right/home/end/pgup/pgdn/f1~f12
key:a            按单个字符键
paste            粘贴「当前这一行」的变量名
clip             只把变量名放进剪贴板，不粘贴
click:x,y        在屏幕坐标 (x,y) 单击
dclick:x,y       在 (x,y) 双击
type:固定文字    粘贴一段固定文字（不随行变化）
wait:0.5         纯等待 0.5 秒
动作 @0.3        行尾加 @秒数 = 这一步之后等多少秒（默认 0.2）
# 注释           以 # 开头的整行会被忽略

【默认序列】
key:enter        回车进入编辑
paste            粘贴变量名
key:enter        回车提交
key:down         向下移一行

【适配不同软件】
· 要双击进编辑：把第一行换成 dclick:800,400（坐标自己量）
· 要按 F2 进编辑：key:f2
· 软件反应慢：每行末尾加 @0.5，例如 paste @0.5
· 前面有弹窗要先关：开头加一行 key:enter

【运行中控制】
暂停/继续：默认 F8，或 Ctrl+Alt+P
中止：    默认 F9，或 Ctrl+Alt+Q
· 热键可自选：点「改暂停键」/「改中止键」，按一下你要用的键即可
· 运行期右上角有小窗，上面有【暂停】【停止】按钮，鼠标点也行
· 笔记本 F 键要按 Fn 时：直接用 Ctrl+Alt+P / Ctrl+Alt+Q，
  或改键为 ScrollLock/Pause，或改 BIOS：F10 → Advanced →
  Built-In Device Options → Action Keys Mode = Disabled
  （HP 机型可按住 Fn + 左 Shift 切换 Fn lock）

暂停 vs 中止
· 暂停 = 停住不动，继续后从「当前这一行」接着填
· 中止 = 整次结束，回主界面；下次「开始填写」从第 1 行重来
· 中止后已经填好的行会保留在目标软件里，不会回退

【界面说明】
左栏
  · 配置列表：新建 / 重命名 / 复制 / 删除
  · 主题：跟随系统 / 浅色 / 深色（立即生效，自动记住）
  · 关于本软件：版本、构建日期、作者邮箱（点邮箱可复制）
  · 帮助（F1）：本窗口

中栏
  · 变量名清单：左侧有行号，一行一个变量名，顺序就是填写顺序
  · 导入 Excel/txt：Excel 读第 2 列；txt 一行一个
  · 导出 txt：把当前清单存成文本文件
  · 清空：一键清掉清单

右栏
  · 每行执行的动作序列：每个变量名都会从头跑一遍
  · 顶部黄绿色文字是语法说明，可以选中并用 Ctrl+C 复制
  · 恢复默认序列：改坏了点它还原

下方
  · 运行热键：暂停/继续、中止，可自选
  · 目标窗口：填标题关键字（如「海为」），会自动切到该窗口
  · 倒计时(秒)：默认 5 秒，会在屏幕右上角显示小提示
  · 保存配置 / ▶ 开始填写

【数据存放】
配置都在 exe 同目录的 profiles 文件夹里，每个配置一个 .json，
包含变量清单、动作序列、目标窗口、热键和主题设置。
整个文件夹拷到别的电脑，配置照样能用。

【常见问题】
Q: 只能填 40 个吗？
A: 没有上限，40 只是你那个配置里的条数。1000 行也能填。

Q: 填的时候界面卡住 / 点不动？
A: 执行已放在后台线程，窗口始终可响应。若还卡，多半是被热键暂停了，
   点小窗上的【继续】或按暂停热键。

Q: 双击没反应 / 出现两个窗口？
A: 程序做了单实例保护，已经开着时再启动只会激活原窗口并自动退出。

Q: 一行都没填进去？
A: 检查三点：① 动作序列第一步是否合适（key:enter 要先单击选中目标格）
   ② 目标软件的编辑方式是否被序列覆盖 ③ 延时是否太短，加 @0.5 再试。

Q: 填串行 / 错位了？
A: 多半是延时不够导致目标软件没跟上，把每步 @ 值调大；也可加 wait:0.3。

Q: 中途想停但按 F8/F9 没反应？
A: 直接点右上角小窗的【暂停】或【停止】按钮，不依赖热键。

【作者】
sanzhongchukou@gmail.com
"""


CHANGELOG_TEXT = """【v2.1.5】2026-12-06
新增
· 内置使用说明（F1 或左栏「帮助 (F1)」按钮打开），含快速开始、
  起点规则、动作语法、适配不同软件、运行控制、界面说明、FAQ
· 帮助窗口内「更新日志」页，逐版本记录新增与修复
· 说明正文支持选中复制，「复制本页」一键拷到剪贴板
· Esc 关闭帮助窗口

【v2.1.4】2026-12-06
修复
· 行号栏与变量名清单逐行错位（第 10 行后偏移近一整行）
· 原因：行号用 Consolas、正文用微软雅黑，两者行高 38px vs 43px
· 处理：两处统一字体、字号、内边距、边框，逐行 y 坐标完全一致

【v2.1.3】2026-12-06
新增
· 变量名清单左侧行号栏，随内容实时更新、随滚动同步、不跳号
· 行号宽度自动按位数（3 位/4 位）
修复
· 窗口尺寸未按 DPI 缩放，250% 缩放下界面被压瘪
· 清单框高度仅 124px（只能看 3 行），修复后约 1065px（约 30 行）
· 多处标签被窗口边缘截断（如「中止…」「如"海…」）

【v2.1.2】2026-12-06
修复
· 重复启动会开出多个窗口
· 处理：加 Windows 命名互斥量单实例锁，已运行时只激活原窗口并退出
· 填写过程中界面卡死、窗口变「未响应」
· 原因：执行循环占用主线程，tkinter 无法刷新
· 处理：执行移入后台线程，主线程只做界面刷新（实测 UI 心跳 27/30）
新增
· 运行期状态小窗加【暂停】【停止】按钮，不依赖热键也能控制
· 解决热键失效时程序停在「已暂停」死等的问题

【v2.1.1】2026-12-06
修复
· 「关于」对话框在高 DPI 下文字显示不全
· 原因：窗口尺寸写死 470x400，250% 缩放下内容需要 664x644
· 处理：改为按内容实际尺寸自适应，实测 704x664 全部装下

【v2.1.0】2026-12-06
首个版本
· 动作序列可编辑：key / paste / clip / click / dclick / type / wait，
  行尾 @秒数 单独指定该步延迟，# 开头为注释
· 多配置管理：新建 / 重命名 / 复制 / 删除
· 起点为「点开始填写那一刻鼠标指针所在位置」，倒计时后单击选中该格
· 启动前校验鼠标下窗口，不是目标窗口直接中止，防止打到别的程序
· 运行热键可自选，另带 Ctrl+Alt+P / Ctrl+Alt+Q 备用组合
· 倒计时小提示窗，按 DPI 自适应，右上角显示不挡目标
· 深浅主题：跟随系统 / 浅色 / 深色
· 关于对话框：版本、构建日期、作者邮箱（点邮箱可复制）
· 单文件 exe，配置存放在 exe 同目录 profiles 下
"""


def app_dir():
    """程序所在目录：打包成 exe 后用 exe 所在目录，否则用脚本目录"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


BASE = app_dir()
PROFILE_DIR = os.path.join(BASE, "profiles")
os.makedirs(PROFILE_DIR, exist_ok=True)

DEFAULT = {
    "names": [], "actions": DEFAULT_ACTIONS, "countdown": 10,
    "click_first": True, "window_keyword": "",
}


def profile_path(name):
    safe = "".join(c for c in name if c not in '\\/:*?"<>|').strip()
    return os.path.join(PROFILE_DIR, safe + ".json")


def list_profiles():
    # 忽略以 _ 开头的内部文件（如 _settings.json）
    return [f[:-5] for f in sorted(os.listdir(PROFILE_DIR))
            if f.lower().endswith(".json") and not f.startswith("_")]


def load_profile(name):
    data = dict(DEFAULT)
    p = profile_path(name)
    if os.path.exists(p):
        try:
            data.update(json.load(open(p, encoding="utf-8")))
        except Exception:
            pass
    return data


def save_profile(name, data):
    json.dump(data, open(profile_path(name), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME}  v{APP_VERSION}")
        # 窗口尺寸按 DPI 缩放，否则 250% 缩放下界面被压瘪、文字被裁
        _sc = max(1.0, self.winfo_fpixels("1i") / 96.0)
        if _sc > 1.2:
            self.geometry(f"{int(980 * _sc)}x{int(720 * _sc)}")
            self.minsize(int(880 * _sc), int(640 * _sc))
        else:
            self.geometry("1180x860")
            self.minsize(1080, 800)
        self.current = None
        self.dirty = False
        self._theme_mode = load_settings().get("theme", "system")
        self._build()
        self._refresh_list()
        self._refresh_gutter()
        self.after(50, self.apply_theme)
        # F1 打开帮助（bind_all 保证任何焦点下都生效）
        self.bind_all("<F1>", self.show_help)

    def show_help(self, event=None):
        """内置说明窗口：可滚动、可复制、跟随主题"""
        pal = self._palette()
        win = tk.Toplevel(self)
        win.title(f"使用说明 — {APP_NAME} v{APP_VERSION}")
        win.transient(self)
        win.configure(bg=pal["bg"])

        sc = max(1.0, self.winfo_fpixels("1i") / 96.0)
        W, H = int(760 * sc), int(700 * sc)
        win.geometry(f"{W}x{H}")

        # 顶部标题条
        head = tk.Frame(win, bg=pal["bg"])
        head.pack(side="top", fill="x", padx=int(10 * sc), pady=(int(8 * sc), int(4 * sc)))
        tk.Label(head, text="使用说明", bg=pal["bg"], fg=pal["fg"],
                 font=("Microsoft YaHei UI", 13, "bold")).pack(side="left")
        tk.Label(head, text=f"  v{APP_VERSION} · {BUILD_DATE}", bg=pal["bg"], fg=pal["muted"],
                 font=("Microsoft YaHei UI", 9)).pack(side="left")
        tk.Label(head, text="F1 打开 / Esc 关闭", bg=pal["bg"], fg=pal["muted"],
                 font=("Microsoft YaHei UI", 9)).pack(side="right")

        # 正文：可滚动只读文本
        body = tk.Frame(win, bg=pal["bg"])
        body.pack(side="top", fill="both", expand=True,
                  padx=int(10 * sc), pady=(0, int(4 * sc)))
        txt = tk.Text(body, wrap="word", bd=0, highlightthickness=0,
                      padx=int(12 * sc), pady=int(10 * sc),
                      bg=pal["surface"], fg=pal["fg"], insertbackground=pal["fg"],
                      selectbackground=pal["sel"], selectforeground=pal["fg"],
                      font=("Microsoft YaHei UI", 10), spacing1=int(2 * sc),
                      spacing3=int(2 * sc), cursor="arrow")
        sb = ttk.Scrollbar(body, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        def load_page(which):
            """which: 'help' 或 'log'"""
            content = HELP_TEXT if which == "help" else CHANGELOG_TEXT
            txt.config(state="normal")
            txt.delete("1.0", "end")
            txt.insert("1.0", content)
            for i, line in enumerate(content.split("\n"), start=1):
                if line.startswith("【"):
                    txt.tag_add("h", f"{i}.0", f"{i}.end")
                elif line.strip().startswith("·"):
                    txt.tag_add("dot", f"{i}.0", f"{i}.end")
            txt.tag_configure("h", foreground=pal["accent"],
                              font=("Microsoft YaHei UI", 11, "bold"),
                              spacing1=int(8 * sc), spacing3=int(3 * sc))
            txt.tag_configure("dot", foreground=pal["fg"])
            txt.config(state="disabled")   # 只读但可选中复制
            txt.yview_moveto(0)
            # ttk 按钮不支持 relief，用禁用态标示当前页
            btn_help.config(state="disabled" if which == "help" else "normal")
            btn_log.config(state="normal" if which == "help" else "disabled")
            win._page = which

        btn_help = ttk.Button(head, text="使用说明", width=10,
                              command=lambda: load_page("help"))
        btn_help.pack(side="left", padx=(int(10 * sc), 2))
        btn_log = ttk.Button(head, text="更新日志", width=10,
                             command=lambda: load_page("log"))
        btn_log.pack(side="left")

        load_page(getattr(self, "_help_page", "help"))

        # 底部按钮
        foot = tk.Frame(win, bg=pal["bg"])
        foot.pack(side="bottom", fill="x", padx=int(10 * sc), pady=(0, int(10 * sc)))
        ttk.Button(foot, text="关闭 (Esc)", command=win.destroy).pack(side="right")
        ttk.Button(foot, text="复制本页",
                   command=lambda: (set_clip(CHANGELOG_TEXT if getattr(win, "_page", "help") == "log" else HELP_TEXT),
                                    self.status.config(text="已复制到剪贴板",
                                                       foreground="#080"))).pack(side="right",
                                                                               padx=(0, int(6 * sc)))

        # disabled 状态下仍可选中复制
        txt.bind("<Button-1>", lambda e: txt.focus_set())
        txt.bind("<Control-c>", lambda e: None)
        txt.bind("<Control-a>",
                 lambda e: (txt.tag_add("sel", "1.0", "end-1c"), "break")[1])

        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - W) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - H) // 3)
        win.geometry(f"{W}x{H}+{x}+{y}")
        win.grab_set()
        win.focus_force()

    def show_about(self):
        pal = self._palette()
        win = tk.Toplevel(self)
        win.title("关于")
        win.resizable(False, False)
        win.transient(self)
        win.configure(bg=pal["bg"])

        box = tk.Frame(win, bg=pal["bg"], padx=24, pady=20)
        box.pack(fill="both", expand=True)

        tk.Label(box, text=APP_NAME, bg=pal["bg"], fg=pal["fg"],
                 font=("Microsoft YaHei UI", 15, "bold"), anchor="w").pack(fill="x")
        tk.Label(box, text=f"版本 v{APP_VERSION}", bg=pal["bg"], fg=pal["accent"],
                 font=("Consolas", 11, "bold"), anchor="w").pack(fill="x", pady=(2, 10))

        # 键值行：固定宽度，不撑窗
        rows = tk.Frame(box, bg=pal["bg"])
        rows.pack(fill="x")
        def kv(k, v, vcolor=None, mono=False, link=False):
            r = tk.Frame(rows, bg=pal["bg"]); r.pack(fill="x", pady=2)
            tk.Label(r, text=k, bg=pal["bg"], fg=pal["muted"], width=9, anchor="e",
                     font=("Microsoft YaHei UI", 9)).pack(side="left")
            val = tk.Label(r, text=v, bg=pal["bg"], fg=vcolor or pal["fg"], anchor="w",
                           font=(("Consolas" if mono else "Microsoft YaHei UI"), 10,
                                 "underline" if link else "normal"),
                           cursor="hand2" if link else "")
            val.pack(side="left", padx=(10, 0))
            return val

        kv("构建日期", BUILD_DATE)
        kv("作者邮箱", AUTHOR_EMAIL, pal["accent"], mono=True, link=True).bind(
            "<Button-1>", lambda e: (set_clip(AUTHOR_EMAIL),
                                     self.status.config(text="邮箱已复制", foreground="#080")))
        kv("运行环境", f"Python {sys.version.split()[0]} / Tk {tk.TkVersion}", pal["muted"])

        tk.Label(box, text="功能说明", bg=pal["bg"], fg=pal["muted"],
                 font=("Microsoft YaHei UI", 9), anchor="w").pack(fill="x", pady=(14, 2))
        tk.Label(box, text="按可编辑的动作序列批量填写变量名。\n"
                           "支持多配置管理、Excel/txt 导入、\n"
                           "热键暂停/中止、深浅主题切换。",
                 bg=pal["bg"], fg=pal["fg"], font=("Microsoft YaHei UI", 9),
                 anchor="w", justify="left").pack(fill="x")

        tk.Label(box, text="点邮箱地址可复制", bg=pal["bg"], fg=pal["muted"],
                 font=("Microsoft YaHei UI", 8), anchor="w").pack(fill="x", pady=(8, 0))

        ttk.Button(box, text="关闭", command=win.destroy).pack(side="bottom", fill="x", pady=(12, 0))

        # 尺寸由内容决定（高 DPI 下硬编码会裁字）
        win.update_idletasks()
        pad = max(8, int(8 * (self.winfo_fpixels("1i") / 96.0)))
        W = box.winfo_reqwidth() + pad * 2
        H = box.winfo_reqheight() + pad
        win.geometry(f"{W}x{H}")
        win.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - W) // 2
        y = self.winfo_rooty() + (max(0, self.winfo_height() - H)) // 3
        win.geometry(f"{W}x{H}+{max(0,x)}+{max(0,y)}")
        win.grab_set()

    def _on_theme_change(self, e=None):
        m = {"跟随系统": "system", "浅色": "light", "深色": "dark"}.get(self.theme_var.get(), "system")
        self.apply_theme(m)
        self.status.config(text=f"主题：{self.theme_var.get()}", foreground="#080")

    def _palette(self):
        mode = self._theme_mode
        if mode == "system":
            mode = detect_system_theme()
        return THEMES.get(mode, THEMES["light"])

    def apply_theme(self, mode=None):
        """应用主题：system / light / dark"""
        if mode:
            self._theme_mode = mode
            st = load_settings(); st["theme"] = mode; save_settings(st)
        pal = self._palette()

        style = ttk.Style(self)
        try:
            style.theme_use("clam")     # clam 才能自由配色
        except Exception:
            pass
        style.configure(".", background=pal["bg"], foreground=pal["fg"],
                        fieldbackground=pal["surface"], bordercolor=pal["border"],
                        lightcolor=pal["border"], darkcolor=pal["border"])
        style.configure("TFrame", background=pal["bg"])
        style.configure("TLabel", background=pal["bg"], foreground=pal["fg"])
        style.configure("TLabelframe", background=pal["bg"], bordercolor=pal["border"])
        style.configure("TLabelframe.Label", background=pal["bg"], foreground=pal["fg"])
        style.configure("TButton", background=pal["btn"], foreground=pal["fg"],
                        bordercolor=pal["border"], focuscolor=pal["accent"])
        style.map("TButton",
                  background=[("active", pal["btn_active"]), ("pressed", pal["btn_active"])],
                  foreground=[("disabled", pal["muted"])])
        style.configure("TCheckbutton", background=pal["bg"], foreground=pal["fg"])
        style.map("TCheckbutton", background=[("active", pal["bg"])])
        style.configure("TEntry", fieldbackground=pal["surface"], foreground=pal["fg"],
                        insertcolor=pal["fg"], bordercolor=pal["border"])
        style.configure("TSpinbox", fieldbackground=pal["surface"], foreground=pal["fg"],
                        arrowcolor=pal["fg"], bordercolor=pal["border"])
        style.configure("TCombobox", fieldbackground=pal["surface"], foreground=pal["fg"],
                        background=pal["btn"], arrowcolor=pal["fg"])
        style.map("TCombobox", fieldbackground=[("readonly", pal["surface"])],
                  foreground=[("readonly", pal["fg"])])
        style.configure("Vertical.TScrollbar", background=pal["btn"],
                        troughcolor=pal["bg"], arrowcolor=pal["fg"],
                        bordercolor=pal["border"])
        style.configure("TRadiobutton", background=pal["bg"], foreground=pal["fg"])
        style.map("TRadiobutton", background=[("active", pal["bg"])])

        try:
            self.configure(bg=pal["bg"])
        except Exception:
            pass

        # 原生 tk 控件需要逐个染色
        self._paint(self, pal)

    def _paint(self, w, pal):
        import tkinter as _tk
        for ch in w.winfo_children():
            try:
                cls = ch.winfo_class()
                if cls in ("Text",):
                    if getattr(ch, "_role", None) == "gutter":
                        ch.configure(bg=pal["btn"], fg=pal["muted"],
                                     selectbackground=pal["btn"],
                                     selectforeground=pal["muted"],
                                     inactiveselectbackground=pal["btn"])
                    elif getattr(ch, "_role", None) == "hint":
                        ch.configure(bg=pal["bg"], fg=pal["hint"],
                                     selectbackground=pal["sel"],
                                     selectforeground=pal["fg"],
                                     inactiveselectbackground=pal["sel"])
                    else:
                        ch.configure(bg=pal["surface"], fg=pal["fg"],
                                     insertbackground=pal["fg"],
                                     selectbackground=pal["sel"], selectforeground=pal["fg"],
                                     highlightbackground=pal["border"],
                                     highlightcolor=pal["accent"])
                elif cls == "Listbox":
                    ch.configure(bg=pal["surface"], fg=pal["fg"],
                                 selectbackground=pal["sel"], selectforeground=pal["fg"],
                                 highlightbackground=pal["border"])
                elif cls == "Frame":
                    ch.configure(bg=pal["bg"])
                elif cls == "Label":
                    old_fg = str(ch.cget("fg")).lower()
                    key = FG_MAP.get(old_fg)
                    ch.configure(bg=pal["bg"],
                                 fg=pal[key] if key else pal["fg"])
                elif cls == "Checkbutton":
                    ch.configure(bg=pal["bg"], fg=pal["fg"],
                                 selectcolor=pal["surface"],
                                 activebackground=pal["bg"], activeforeground=pal["fg"])
                elif cls == "TLabel":
                    # ttk 标签可能带语义色
                    try:
                        old_fg = str(ch.cget("foreground")).lower()
                        key = FG_MAP.get(old_fg)
                        if key:
                            ch.configure(foreground=pal[key])
                    except Exception:
                        pass
            except Exception:
                pass
            self._paint(ch, pal)

    def _build(self):
        left = ttk.Frame(self, padding=6)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="配置列表", font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        self.lb = tk.Listbox(left, width=24, exportselection=False,
                             font=("Microsoft YaHei UI", 10))
        self.lb.pack(fill="y", expand=True, pady=4)
        self.lb.bind("<<ListboxSelect>>", self._on_select)

        btns = ttk.Frame(left); btns.pack(fill="x")
        ttk.Button(btns, text="新建", width=6, command=self.new_profile).grid(row=0, column=0, padx=1, pady=1)
        ttk.Button(btns, text="重命名", width=7, command=self.rename_profile).grid(row=0, column=1, padx=1, pady=1)
        ttk.Button(btns, text="复制", width=6, command=self.copy_profile).grid(row=1, column=0, padx=1, pady=1)
        ttk.Button(btns, text="删除", width=7, command=self.del_profile).grid(row=1, column=1, padx=1, pady=1)

        # 主题选择
        tf = ttk.LabelFrame(left, text="主题", padding=4)
        tf.pack(fill="x", pady=(8, 0))
        self.theme_var = tk.StringVar(value={"system": "跟随系统", "light": "浅色", "dark": "深色"}
                                    .get(self._theme_mode, "跟随系统"))
        cbx = ttk.Combobox(tf, textvariable=self.theme_var, state="readonly", width=16,
                           values=["跟随系统", "浅色", "深色"])
        cbx.pack(fill="x")
        cbx.bind("<<ComboboxSelected>>", self._on_theme_change)
        hrow = ttk.Frame(tf); hrow.pack(fill="x", pady=(4, 0))
        ttk.Button(hrow, text="帮助 (F1)", command=self.show_help).pack(side="left", fill="x", expand=True)
        ttk.Button(hrow, text="关于", command=self.show_about).pack(side="left", fill="x", expand=True, padx=(4, 0))

        right = ttk.Frame(self, padding=6)
        right.pack(side="right", fill="both", expand=True)

        bf = ttk.Frame(right); bf.pack(side="bottom", fill="x", pady=(4, 0))
        ttk.Button(bf, text="保存配置", command=self.save_current).pack(side="left")
        ttk.Button(bf, text="▶ 开始填写", command=self.run_fill).pack(side="right")
        self.status = ttk.Label(bf, text="就绪", foreground="#080")
        self.status.pack(side="right", padx=10)

        wf = ttk.LabelFrame(right, text="目标窗口（可选）", padding=6)
        wf.pack(side="bottom", fill="x", pady=4)
        self.win_kw = tk.StringVar()
        ttk.Label(wf, text="标题关键字:").grid(row=0, column=0, sticky="e")
        ttk.Entry(wf, textvariable=self.win_kw, width=24).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(wf, text="(如“海为”，留空=不激活)", foreground="#666").grid(row=0, column=2, sticky="w")
        cb = ttk.Frame(wf); cb.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Label(cb, text="起点＝点【开始填写】那一刻鼠标指针所在位置（先把鼠标指到第1格）",
                  foreground="#0a0").pack(side="left")
        cd = ttk.Frame(wf); cd.grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 0))
        self.p_cd = tk.IntVar(value=5)
        ttk.Label(cd, text="倒计时(秒):").pack(side="left")
        ttk.Spinbox(cd, from_=1, to=60, textvariable=self.p_cd, width=4).pack(side="left", padx=2)
        ttk.Label(cd, text="开始前显示在屏幕右上角的小提示",
                  foreground="#888").pack(side="left", padx=6)
        ck = ttk.Frame(wf); ck.grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 0))
        self.p_click = tk.BooleanVar(value=True)
        ttk.Checkbutton(ck, text="倒计时结束后先单击鼠标位置（选中那一列/那一格）",
                        variable=self.p_click).pack(side="left")

        top = ttk.Frame(right); top.pack(side="top", fill="both", expand=True)

        namef = ttk.Frame(top); namef.pack(side="top", fill="x")
        self.name_var = tk.StringVar()
        ttk.Label(namef, text="配置名称:").pack(side="left")
        ttk.Entry(namef, textvariable=self.name_var, state="readonly", width=28).pack(side="left", padx=4)

        pane = ttk.Frame(top); pane.pack(side="top", fill="both", expand=True, pady=4)
        pane.columnconfigure(0, weight=1, uniform="col")
        pane.columnconfigure(1, weight=1, uniform="col")
        pane.rowconfigure(0, weight=1)

        lf = ttk.LabelFrame(pane, text="变量名清单（一行一个，顺序=填写顺序）", padding=4)
        lf.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        ib = ttk.Frame(lf); ib.pack(side="bottom", fill="x", pady=(4, 0))
        ttk.Button(ib, text="导入 Excel/txt", command=self.import_file).pack(side="left")
        ttk.Button(ib, text="导出 txt", command=self.export_txt).pack(side="left", padx=3)
        ttk.Button(ib, text="清空", command=lambda: (self.txt.delete("1.0", "end"), self._refresh_gutter(), self._update_count())).pack(side="left")
        self.cnt_lbl = ttk.Label(ib, text="0 个"); self.cnt_lbl.pack(side="right")
        tf = ttk.Frame(lf); tf.pack(side="top", fill="both", expand=True)
        # 行号栏（只读、不可选中）
        # 行号字体必须与正文完全一致，否则行高不同会逐行错位
        self.gutter = tk.Text(tf, height=12, width=5, takefocus=0, bd=0,
                              highlightthickness=0, padx=2, pady=2,
                              font=("Microsoft YaHei UI", 10), cursor="arrow",
                              state="disabled", wrap="none")
        self.gutter._role = "gutter"
        self.gutter.pack(side="left", fill="y")
        self.txt = tk.Text(tf, height=12, font=("Microsoft YaHei UI", 10), undo=True, width=20,
                           bd=0, highlightthickness=0, padx=2, pady=2)
        sb = ttk.Scrollbar(tf, command=self._yview_both)
        self.txt.configure(yscrollcommand=lambda a, b: self._on_txt_scroll(a, b, sb))
        self.txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        # 任何改动都刷新行号
        self.txt.bind("<KeyRelease>", lambda e: (self._refresh_gutter(), self._update_count()))
        self.txt.bind("<<Paste>>", lambda e: self.after(30, self._refresh_gutter))
        self.txt.bind("<ButtonRelease-1>", lambda e: self.after(10, self._refresh_gutter))

        af = ttk.LabelFrame(pane, text="每行执行的动作序列（可编辑）", padding=4)
        af.grid(row=0, column=1, sticky="nsew")
        # 语法说明：黄绿色、可用鼠标选中并 Ctrl+C 复制
        HINT_TEXT = ("key:enter  key:tab  key:f2  key:down  key:esc\n"
                     "paste(=粘贴变量名)  clip(只放剪贴板)\n"
                     "click:x,y  dclick:x,y(双击)  type:固定文字  wait:0.5\n"
                     "行尾加 @0.3 指定该步后等待秒数；# 开头为注释")
        hwrap = tk.Frame(af)
        hwrap.pack(side="top", fill="x", pady=(0, 3))
        self.act_hint = tk.Text(hwrap, height=4, wrap="word", bd=0,
                                font=("Microsoft YaHei UI", 9), cursor="arrow")
        self.act_hint._role = "hint"          # 主题染色时按 hint 处理
        self.act_hint.insert("1.0", HINT_TEXT)
        self.act_hint.config(state="disabled")   # 只读，但仍可选中复制
        hsb = ttk.Scrollbar(hwrap, command=self.act_hint.yview)
        self.act_hint.configure(yscrollcommand=hsb.set)
        self.act_hint.pack(side="left", fill="x", expand=True)
        hsb.pack(side="right", fill="y")
        # disabled 状态下鼠标仍可选择；补上 Ctrl+C / Ctrl+A 体验
        def _copy_hint(e=None):
            try:
                sel = self.act_hint.get("sel.first", "sel.last")
            except Exception:
                return "break"
            if set_clip(sel):                       # 用 Win32 写系统剪贴板，持久有效
                self.status.config(text=f"已复制 {len(sel)} 个字符", foreground="#080")
            return "break"
        def _sel_all_hint(e=None):
            self.act_hint.tag_add("sel", "1.0", "end-1c")
            return "break"
        self.act_hint.bind("<Control-c>", _copy_hint)
        self.act_hint.bind("<Control-C>", _copy_hint)
        self.act_hint.bind("<Control-a>", _sel_all_hint)
        self.act_hint.bind("<Control-A>", _sel_all_hint)
        self.act_hint.bind("<Button-1>", lambda e: self.act_hint.focus_set())
        tf2 = ttk.Frame(af); tf2.pack(side="top", fill="both", expand=True)
        self.act = tk.Text(tf2, height=12, font=("Consolas", 10), undo=True, width=24)
        sb2 = ttk.Scrollbar(tf2, command=self.act.yview)
        self.act.configure(yscrollcommand=sb2.set)
        self.act.pack(side="left", fill="both", expand=True)
        sb2.pack(side="right", fill="y")
        self.act.bind("<KeyRelease>", lambda e: setattr(self, "dirty", True))
        ab = ttk.Frame(af); ab.pack(side="bottom", fill="x", pady=(3, 0))
        ttk.Button(ab, text="恢复默认序列", command=self.reset_actions).pack(side="left")

        # ---- 热键设置 ----
        hk = ttk.LabelFrame(right, text="运行热键（可自选，F 键需 Fn 时就换别的键）", padding=6)
        hk.pack(side="bottom", fill="x", pady=(0, 2), before=top)
        st = load_settings()
        self.pause_key = st.get("pause_key", DEFAULT_PAUSE_KEY)
        self.stop_key = st.get("stop_key", DEFAULT_STOP_KEY)
        r1 = ttk.Frame(hk); r1.pack(fill="x")
        self.lbl_pk = ttk.Label(r1, text=f"暂停/继续：{vk_name(self.pause_key)}", width=22)
        self.lbl_pk.pack(side="left")
        ttk.Button(r1, text="改暂停键", width=10,
                   command=lambda: self.set_hotkey("pause")).pack(side="left", padx=2)
        self.lbl_sk = ttk.Label(r1, text=f"中止：{vk_name(self.stop_key)}", width=16)
        self.lbl_sk.pack(side="left", padx=(10, 0))
        ttk.Button(r1, text="改中止键", width=10,
                   command=lambda: self.set_hotkey("stop")).pack(side="left", padx=2)
        ttk.Label(hk, text="备用组合键 Ctrl+Alt+P（暂停） / Ctrl+Alt+Q（中止）始终可用，不用管 Fn",
                  foreground="#888").pack(anchor="w", pady=(2, 0))

    def _refresh_list(self, select=None):
        self.lb.delete(0, "end")
        names = list_profiles()
        for n in names:
            self.lb.insert("end", n)
        if select:
            for i, n in enumerate(names):
                if n == select:
                    self.lb.selection_set(i); self.lb.see(i); self._load(n)
                    break

    def _on_select(self, e=None):
        sel = self.lb.curselection()
        if not sel:
            return
        name = self.lb.get(sel[0])
        if name == self.current:
            return
        if self.dirty and not messagebox.askyesno("未保存", "当前配置有未保存修改，切换将丢失。继续？"):
            return
        self._load(name)

    def _load(self, name):
        d = load_profile(name)
        self.current = name
        self.name_var.set(name)
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", "\n".join(d.get("names", [])))
        self.act.delete("1.0", "end")
        self.act.insert("1.0", d.get("actions", DEFAULT_ACTIONS))
        self.p_cd.set(d.get("countdown", 10))
        self.p_click.set(d.get("click_first", True))
        self.win_kw.set(d.get("window_keyword", ""))
        self._refresh_gutter()
        self._update_count()
        self.dirty = False
        self.status.config(text=f"已加载: {name}", foreground="#080")

    def _collect(self):
        names = [l.strip() for l in self.txt.get("1.0", "end").splitlines() if l.strip()]
        return {
            "names": names,
            "actions": self.act.get("1.0", "end").rstrip("\n"),
            "countdown": int(self.p_cd.get()),
            "click_first": bool(self.p_click.get()),
            "window_keyword": self.win_kw.get().strip(),
        }

    def save_current(self):
        if not self.current:
            messagebox.showinfo("提示", "请先新建或选择一个配置"); return
        d = self._collect()
        if not d["names"]:
            messagebox.showwarning("提示", "变量名清单是空的"); return
        if not parse_actions(d["actions"]):
            messagebox.showwarning("提示", "动作序列是空的，无法填写"); return
        save_profile(self.current, d)
        self.dirty = False
        self._refresh_list(select=self.current)
        self.status.config(text=f"已保存: {self.current} ({len(d['names'])} 个)", foreground="#080")

    def new_profile(self):
        name = simpledialog.askstring("新建配置", "给这个配置起个名字（如：赛科EA101）:")
        if not name:
            return
        if os.path.exists(profile_path(name)):
            messagebox.showwarning("已存在", "同名配置已存在"); return
        save_profile(name, dict(DEFAULT))
        self.dirty = False
        self._refresh_list(select=name)

    def rename_profile(self):
        if not self.current:
            messagebox.showinfo("提示", "请先选择一个配置"); return
        new = simpledialog.askstring("重命名", "新名称:", initialvalue=self.current)
        if not new or new == self.current:
            return
        if os.path.exists(profile_path(new)):
            messagebox.showwarning("已存在", "同名配置已存在"); return
        save_profile(new, self._collect())
        try:
            os.remove(profile_path(self.current))
        except Exception:
            pass
        self.current = new
        self._refresh_list(select=new)

    def copy_profile(self):
        if not self.current:
            messagebox.showinfo("提示", "请先选择一个配置"); return
        new = simpledialog.askstring("复制配置", "副本名称:", initialvalue=self.current + "_副本")
        if not new:
            return
        if os.path.exists(profile_path(new)):
            messagebox.showwarning("已存在", "同名配置已存在"); return
        save_profile(new, self._collect())
        self._refresh_list(select=new)

    def del_profile(self):
        if not self.current:
            return
        if not messagebox.askyesno("删除", f"确定删除配置「{self.current}」？"):
            return
        try:
            os.remove(profile_path(self.current))
        except Exception:
            pass
        self.current = None; self.dirty = False
        self.txt.delete("1.0", "end"); self.act.delete("1.0", "end"); self.name_var.set("")
        self._refresh_list()

    def reset_actions(self):
        self.act.delete("1.0", "end")
        self.act.insert("1.0", DEFAULT_ACTIONS)
        self.dirty = True

    def set_hotkey(self, which):
        """弹小窗：请按下要用的键（只按一个键）"""
        win = tk.Toplevel(self)
        win.title("设置热键")
        win.geometry("320x120")
        win.transient(self); win.grab_set()
        ttk.Label(win, text="请按一下你要用作热键的那个键…",
                  font=("Microsoft YaHei UI", 11)).pack(pady=14)
        lbl = ttk.Label(win, text="等待按键", foreground="#c60")
        lbl.pack()
        state = {"vk": None, "done": False}

        def scan():
            if state["done"]:
                return
            # 扫描可打印键 + 常用功能键
            cands = list(range(0x08, 0xFE))
            for vk in cands:
                if vk in (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5):
                    continue   # 忽略单独的修饰键
                if u.GetAsyncKeyState(vk) & 0x8001:
                    state["vk"] = vk
                    lbl.config(text=f"已捕获：{vk_name(vk)}", foreground="#080")
                    win.after(400, finish)
                    return
            win.after(30, scan)

        def finish():
            state["done"] = True
            st = load_settings()
            if which == "pause":
                st["pause_key"] = state["vk"]
                self.pause_key = state["vk"]
                self.lbl_pk.config(text=f"暂停/继续：{vk_name(state['vk'])}")
            else:
                st["stop_key"] = state["vk"]
                self.stop_key = state["vk"]
                self.lbl_sk.config(text=f"中止：{vk_name(state['vk'])}")
            save_settings(st)
            win.destroy()

        win.after(200, scan)
        win.after(8000, lambda: (not state["done"]) and win.destroy())

    def import_file(self):
        p = filedialog.askopenfilename(
            title="选择变量名清单",
            filetypes=[("Excel/TXT", "*.xlsx *.xls *.txt *.csv"), ("所有文件", "*.*")])
        if not p:
            return
        names = []
        try:
            low = p.lower()
            if low.endswith((".xlsx", ".xlsm")):
                import openpyxl
                wb = openpyxl.load_workbook(p, data_only=True)
                ws = wb.active
                col = 2 if ws.max_column >= 2 else 1
                for r in range(1, ws.max_row + 1):
                    v = ws.cell(r, col).value
                    if v in (None, ""):
                        continue
                    s = str(v).strip()
                    if s in ("变量名", "名称", "变量名称"):
                        continue
                    if s:
                        names.append(s)
            elif low.endswith(".csv"):
                import csv
                with open(p, encoding="utf-8-sig") as f:
                    rows = list(csv.reader(f))
                if rows:
                    col = 1 if len(rows[0]) >= 2 else 0
                    start = 1 if rows[0][col] in ("变量名", "名称") else 0
                    for row in rows[start:]:
                        if len(row) > col and row[col].strip():
                            names.append(row[col].strip())
            else:
                for line in open(p, encoding="utf-8-sig", errors="ignore"):
                    s = line.strip()
                    if s:
                        names.append(s)
        except Exception as e:
            messagebox.showerror("导入失败", str(e)); return
        if not names:
            messagebox.showwarning("提示", "没读到任何变量名"); return
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", "\n".join(names))
        self.dirty = True
        self._refresh_gutter()
        self._update_count()
        self.status.config(text=f"已导入 {len(names)} 个", foreground="#080")

    def export_txt(self):
        names = [l.strip() for l in self.txt.get("1.0", "end").splitlines() if l.strip()]
        if not names:
            messagebox.showinfo("提示", "清单是空的"); return
        p = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("文本", "*.txt")],
                                         initialfile=(self.current or "names") + ".txt")
        if not p:
            return
        open(p, "w", encoding="utf-8").write("\n".join(names))
        self.status.config(text="已导出: " + p, foreground="#080")

    def _refresh_gutter(self):
        """按清单实际行数重画行号栏"""
        try:
            content = self.txt.get("1.0", "end-1c")
            total = content.count("\n") + 1
            if content == "":
                total = 1
            # 只给有内容的行编号，但行号与文本行对齐
            nums = "\n".join(str(i) for i in range(1, total + 1))
            self.gutter.config(state="normal")
            self.gutter.delete("1.0", "end")
            self.gutter.insert("1.0", nums)
            self.gutter.config(state="disabled")
            # 宽度随位数走（3 位数给 4 格）
            self.gutter.config(width=max(3, len(str(total)) + 1))
            self._sync_gutter_scroll()
        except Exception:
            pass

    def _yview_both(self, *args):
        """滚动条同时驱动两个 Text"""
        self.txt.yview(*args)
        self.gutter.yview(*args)

    def _on_txt_scroll(self, a, b, sb):
        sb.set(a, b)
        try:
            self.gutter.yview_moveto(a)
        except Exception:
            pass

    def _sync_gutter_scroll(self):
        try:
            self.gutter.yview_moveto(self.txt.yview()[0])
        except Exception:
            pass

    def _update_count(self):
        n = len([l for l in self.txt.get("1.0", "end").splitlines() if l.strip()])
        self.cnt_lbl.config(text=f"{n} 个")
        self.dirty = True

    def _hud_toggle_pause(self, ctl, lbl_state):
        """HUD 上的暂停/继续按钮（不依赖热键，笔记本 F 键被 Fn 挡也能用）"""
        ctl.paused = not ctl.paused
        try:
            if ctl.paused:
                lbl_state.config(text="已暂停（点按钮或按热键继续）", fg="#fc6")
            else:
                lbl_state.config(text="运行中", fg="#7f7")
        except Exception:
            pass

    def _hud_stop(self, ctl):
        """HUD 上的停止按钮"""
        ctl.aborted = True
        ctl.paused = False

    def run_fill(self):
        if not self.current:
            messagebox.showinfo("提示", "请先选择/新建一个配置"); return
        d = self._collect()
        names = d["names"]
        if not names:
            messagebox.showwarning("提示", "变量名清单是空的"); return
        steps = parse_actions(d["actions"])
        if not steps:
            messagebox.showwarning("提示", "动作序列是空的"); return

        preview = "\n".join(f"  {a}" + (f":{g}" if g else "") for a, g, _ in steps[:12])
        msg = (f"将填写 {len(names)} 行，每行执行 {len(steps)} 个动作：\n{preview}\n\n"
               f"开始前请把光标点到目标软件的第1个单元格（脚本从当前光标处开始，不点鼠标）。\n"
               f"点“确定”后 {d['countdown']} 秒倒计时，右下角有小提示。\n\n现在开始？")
        if not messagebox.askokcancel("开始填写", msg):
            return

        self.iconify(); self.update(); time.sleep(0.3)

        if d["window_keyword"]:
            if not focus_by_title(d["window_keyword"]):
                self.deiconify()
                messagebox.showwarning("未找到窗口",
                                       f"没找到标题含「{d['window_keyword']}」的窗口。\n请手动切到目标窗口，或改关键字。")
                return

        # 角落小提示窗：不挡目标窗口，只显示剩余秒数
        cd_win = tk.Toplevel(self)
        cd_win.overrideredirect(True)          # 无标题栏
        cd_win.attributes("-topmost", True)
        try:
            cd_win.attributes("-alpha", 0.93)
        except Exception:
            pass
        sw = cd_win.winfo_screenwidth()
        sh = cd_win.winfo_screenheight()
        # 按 DPI 比例推算字号，避免高 DPI 下字撑破小窗
        scale = max(1.0, self.winfo_fpixels("1i") / 96.0)
        fnum = max(14, int(22 * scale))
        ftip = max(8, int(9 * scale))
        w, h = int(150 * scale), int(64 * scale)
        # 右上角摆放，避开任务栏和右下角的时钟
        cd_win.geometry(f"{w}x{h}+{sw - w - int(24*scale)}+{int(24*scale)}")
        frm = tk.Frame(cd_win, bg="#1f2430",
                       highlightthickness=int(max(1, scale)),
                       highlightbackground="#3aa")
        frm.pack(fill="both", expand=True)
        lbl_num = tk.Label(frm, text="", font=("Consolas", fnum, "bold"),
                           fg="#7ef", bg="#1f2430")
        lbl_num.pack(side="top", pady=(int(2*scale), 0))
        lbl_tip = tk.Label(frm, text="秒后开始", font=("Microsoft YaHei UI", ftip, "bold"),
                           fg="#dfe9f5", bg="#1f2430")
        lbl_tip.pack(side="top")
        ctl = Ctrl(self.pause_key, self.stop_key)
        aborted_in_countdown = False
        for i in range(d["countdown"], 0, -1):
            lbl_num.config(text=str(i))
            cd_win.update()
            # 倒计时期间也响应 F9 中止 / F8 暂停
            t_end = time.time() + 1.0
            while time.time() < t_end:
                ctl.poll()
                if ctl.aborted:
                    aborted_in_countdown = True
                    break
                if ctl.paused and not ctl.wait_if_paused():
                    aborted_in_countdown = True
                    break
                cd_win.update()
                time.sleep(0.03)
            if aborted_in_countdown:
                break
        cd_win.destroy()
        if aborted_in_countdown:
            self.deiconify()
            self.status.config(text="已取消（倒计时中止）", foreground="#c60")
            return

        # 起点：倒计时结束那一刻鼠标指针所在位置（即用户指的那一列/那一格）
        if d.get("click_first", True):
            class _PT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
            _pt = _PT()
            u.GetCursorPos(ctypes.byref(_pt))
            # 安全校验：鼠标下的窗口必须是目标窗口，否则中止，避免打到别的程序
            tgt_kw = d.get("window_keyword", "").strip()
            tgt_title = window_title_at(_pt.x, _pt.y)
            if not tgt_title:
                self.deiconify()
                messagebox.showwarning("已中止", "鼠标指针不在任何窗口内。\n请把鼠标指到目标软件的第1格再开始。")
                return
            if tgt_kw and tgt_kw not in tgt_title:
                self.deiconify()
                messagebox.showwarning(
                    "已中止（防止打错窗口）",
                    f"鼠标指针处的窗口是：\n「{tgt_title}」\n\n"
                    f"不等于目标关键字「{tgt_kw}」。\n请把鼠标指到目标窗口的第1格，然后重来。")
                return
            if "HMI 变量批量填写器" in tgt_title:
                self.deiconify()
                messagebox.showwarning("已中止", "鼠标指针停在本软件窗口上。\n请把鼠标指到目标软件的第1格。")
                return
            ensure_foreground_at(_pt.x, _pt.y)   # 激活鼠标下的窗口
            click_at(_pt.x, _pt.y)               # 单击选中该格
            time.sleep(0.35)

        # ---- 运行期状态小窗（进度 + 可点击暂停/停止，不依赖热键） ----
        hud = tk.Toplevel(self)
        hud.overrideredirect(True)
        hud.attributes("-topmost", True)
        try:
            hud.attributes("-alpha", 0.94)
        except Exception:
            pass
        hw, hh = int(320 * scale), int(132 * scale)
        hud.geometry(f"{hw}x{hh}+{sw - hw - int(24*scale)}+{int(24*scale)}")
        hfrm = tk.Frame(hud, bg="#1f2430", highlightthickness=int(max(1, scale)),
                        highlightbackground="#3aa")
        hfrm.pack(fill="both", expand=True)
        lbl_prog = tk.Label(hfrm, text="准备中…", font=("Consolas", max(11, int(12*scale)), "bold"),
                            fg="#7ef", bg="#1f2430")
        lbl_prog.pack(side="top", anchor="w", padx=int(6*scale), pady=(int(3*scale), 0))
        lbl_state = tk.Label(hfrm, text="运行中", font=("Microsoft YaHei UI", max(9, int(10*scale)), "bold"),
                             fg="#7f7", bg="#1f2430")
        lbl_state.pack(side="top", anchor="w", padx=int(6*scale))

        btn_row = tk.Frame(hfrm, bg="#1f2430")
        btn_row.pack(side="top", fill="x", padx=int(6*scale), pady=(int(3*scale), int(2*scale)))
        btn_pause = tk.Button(btn_row, text="暂停", relief="flat",
                              bg="#2f3b47", fg="#dfe9f5", activebackground="#3a4a59",
                              font=("Microsoft YaHei UI", max(9, int(9*scale))),
                              command=lambda: self._hud_toggle_pause(ctl, lbl_state))
        btn_pause.pack(side="left")
        btn_stop = tk.Button(btn_row, text="停止", relief="flat",
                             bg="#5a2f33", fg="#ffd9d9", activebackground="#7a3d43",
                             font=("Microsoft YaHei UI", max(9, int(9*scale))),
                             command=lambda: self._hud_stop(ctl))
        btn_stop.pack(side="left", padx=(int(6*scale), 0))

        tk.Label(hfrm, text=f"热键：{vk_name(ctl.pause_key)} 暂停 / {vk_name(ctl.stop_key)} 中止",
                 font=("Microsoft YaHei UI", max(8, int(8*scale))),
                 fg="#8fa0b0", bg="#1f2430").pack(side="top", anchor="w", padx=int(6*scale),
                                                  pady=(0, int(3*scale)))

        # 后台线程跑填写，主线程只做界面刷新 → 窗口永不卡死
        q = queue.Queue()
        result = {"done": 0, "aborted": False, "error": None}

        def worker():
            done = 0
            aborted = False
            try:
                for i, nm in enumerate(names):
                    ctl.poll()
                    if ctl.aborted:
                        aborted = True
                        break
                    if ctl.paused and not ctl.wait_if_paused():
                        aborted = True
                        break
                    q.put(("prog", i + 1, len(names), nm))
                    if not run_steps(steps, nm, ctl):
                        aborted = True
                        break
                    done += 1
            except Exception as e:
                result["error"] = e
            result["done"] = done
            result["aborted"] = aborted
            q.put(("end", done, aborted))

        th = threading.Thread(target=worker, daemon=True)
        th.start()

        def poll_ui():
            # 从队列取最新进度刷界面；主线程从不 sleep，窗口始终响应
            try:
                while True:
                    msg = q.get_nowait()
                    if msg[0] == "prog":
                        _, cur, total, nm = msg
                        lbl_prog.config(text=f"{cur}/{total}  {str(nm)[:14]}")
                    elif msg[0] == "end":
                        lbl_prog.config(text=f"完成 {msg[1]}/{len(names)}")
                        hud.destroy()
                        self.deiconify()
                        if msg[2]:
                            self.status.config(text=f"已中止: 完成 {msg[1]}/{len(names)} 行",
                                               foreground="#c60")
                            messagebox.showinfo(
                                "已中止",
                                f"已填写 {msg[1]} / {len(names)} 行就中止了。\n\n"
                                f"目标软件里已填的内容保留。\n"
                                f"可以直接修改清单/参数后再点「开始填写」做下一次。")
                        else:
                            self.status.config(text=f"完成: 已填 {msg[1]} 行", foreground="#080")
                            messagebox.showinfo("完成",
                                                f"已填写 {msg[1]} 行。\n请检查是否逐行对齐、无覆盖。")
                        return
            except queue.Empty:
                pass
            if not result["error"] is None and th.is_alive() is False and hud.winfo_exists():
                hud.destroy(); self.deiconify()
                messagebox.showerror("执行出错", str(result["error"]))
                return
            if hud.winfo_exists():
                self.after(80, poll_ui)

        # 暂停状态同步到 HUD（每 120ms 看一眼 ctl）
        def watch_state():
            if not hud.winfo_exists():
                return
            try:
                if ctl.aborted:
                    lbl_state.config(text="正在停止…", fg="#f77")
                elif ctl.paused:
                    lbl_state.config(text="已暂停（点按钮或按热键继续）", fg="#fc6")
                    btn_pause.config(text="继续")
                else:
                    lbl_state.config(text="运行中", fg="#7f7")
                    btn_pause.config(text="暂停")
            except Exception:
                pass
            if hud.winfo_exists():
                self.after(120, watch_state)

        self.after(80, poll_ui)
        self.after(120, watch_state)


def ensure_single_instance():
    """同名互斥量：已经有一个在跑就激活它并退出，避免开出第二个窗口"""
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        handle = k32.CreateMutexW(None, False, r"Global\HMIVarFiller_SingleInstance")
        if k32.GetLastError() == 183:          # ERROR_ALREADY_EXISTS
            hwnd = find_window_by_title(APP_NAME)
            if hwnd:
                u.ShowWindow(ctypes.c_void_p(hwnd), 9)      # SW_RESTORE
                u.SetForegroundWindow(ctypes.c_void_p(hwnd))
            return False                        # 已有实例，本进程退出
        globals()["_MUTEX_HANDLE"] = handle     # 持有到进程结束
        return True
    except Exception:
        return True                             # 出错就放行，不让用户开不了


def find_window_by_title(kw):
    """按标题前缀找顶层窗口"""
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def enum_proc(hwnd, lparam):
        if not u.IsWindowVisible(hwnd):
            return True
        n = u.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(hwnd, buf, n + 1)
        if buf.value.startswith(kw):
            found.append(hwnd)
            return False
        return True

    u.EnumWindows(enum_proc, 0)
    return found[0] if found else None


if __name__ == "__main__":
    if not ensure_single_instance():
        sys.exit(0)
    App().mainloop()
