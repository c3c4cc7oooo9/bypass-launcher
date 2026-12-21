# -*- coding: utf-8 -*-
r"""
绕过启动器（带界面；双击自动请求管理员权限）

原理（2026-12-17 实测）：
  新版的官方启动器是 bin\updater.exe（网页壳）。
  直接运行 bin\netcraft.exe 会弹「请从updater程序启动」并退出；
  但只要命令行带参数 updater=1、工作目录设为游戏根目录，本体就放行 ——
  这正是启动器日志(launcher.log)里它自己拉起本体用的参数，等于跳过启动器直接进游戏。
  旧版(<=8.10) 的 updater.exe 只有 2MB 左右，直接无参启动即可。

用法：
  1) 双击 绕过启动器.exe（打包版，内嵌管理员清单，弹一次 UAC 后进入界面）；
     或用 Python 运行 绕过启动器.py（脚本会自己提权）。
  2) 点【选择文件…】选 bin\netcraft.exe，或点【选文件夹…】选游戏根目录。
  3) 点【绕过启动器启动游戏】。

命令行自检（不开界面、不需要管理员）：
  python 绕过启动器.py --resolve "X:\Game"
  python 绕过启动器.py --selftest
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox
except Exception:          # 极少数 Python 没带 tkinter：CLI 自检仍可用
    tk = None
    filedialog = None
    messagebox = None

APP_TITLE = "绕过启动器"
FROZEN = bool(getattr(sys, "frozen", False))      # PyInstaller 打包后为 True
SCRIPT = os.path.abspath(__file__)
HERE = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
CFG_FILE = os.path.join(HERE, "绕过启动器设置.json")
LOG_FILE = os.path.join(HERE, "绕过启动器.log")


def _resource(name):
    """找随包资源：打包后先在 _MEIPASS 里找，再找 exe 同目录。"""
    bases = []
    if getattr(sys, "_MEIPASS", None):
        bases.append(sys._MEIPASS)
    bases.append(HERE)
    bases.append(os.path.dirname(SCRIPT))
    for b in bases:
        p = os.path.join(b, name)
        if os.path.isfile(p):
            return p
    return os.path.join(HERE, name)
GAME_ARGS = ["updater=1"]      # 绕过启动器的关键参数（不带会弹「请从updater程序启动」）

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception:
    pass

# ---- 界面配色 / 字体 ----
BG = "#f3f4f6"
CARD = "#ffffff"
INK = "#111827"
MUTED = "#6b7280"
ACCENT = "#f59e0b"
ACCENT_D = "#d97706"
HEAD_BG = "#111827"
OK_C = "#059669"
WARN_C = "#b45309"
ERR_C = "#dc2626"
UI_FONT = ("Microsoft YaHei UI", 10)
UI_FONT_B = ("Microsoft YaHei UI", 10, "bold")
UI_FONT_S = ("Microsoft YaHei UI", 9)
UI_FONT_T = ("Microsoft YaHei UI", 15, "bold")
MONO_FONT = ("Consolas", 9)


# ---------------------------------------------------------------- 管理员
def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _msgbox(text, flags=0x10):
    """不依赖 tkinter 的系统弹框（提权失败发生在界面起来之前）。flags: 0x10 错误 / 0x40 信息"""
    try:
        ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE, flags)
    except Exception:
        pass


def _pick_py_for_elevation():
    """提权时用哪个解释器：python.exe 换成同目录 pythonw.exe，避免提权后留一个黑框。"""
    exe = (sys.executable or "").strip()
    if exe and os.path.isfile(exe):
        if os.path.basename(exe).lower() == "python.exe":
            w = os.path.join(os.path.dirname(exe), "pythonw.exe")
            if os.path.isfile(w):
                return w
        return exe
    return "pythonw.exe"


def ensure_admin():
    """是管理员 -> True；否则弹 UAC 拉起自己并返回 False（当前进程退出）。
    带 --elevated 仍不是管理员（用户点了「否」）就只弹一次框，绝不无限重启。
    """
    if is_admin():
        return True
    if "--elevated" in sys.argv:
        _msgbox("提权失败：当前仍不是管理员。\n\n请右键本程序 -> 以管理员身份运行，或在 UAC 弹窗里点【是】。")
        return False
    rest = [a for a in sys.argv[1:] if a != "--elevated"]
    if FROZEN:
        py = sys.executable
        params = subprocess.list2cmdline(rest + ["--elevated"])
    else:
        py = _pick_py_for_elevation()
        params = subprocess.list2cmdline([SCRIPT] + rest + ["--elevated"])
    try:
        shell32 = ctypes.windll.shell32
        shell32.ShellExecuteW.argtypes = [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_int]
        shell32.ShellExecuteW.restype = ctypes.c_void_p
        r = shell32.ShellExecuteW(None, "runas", py, params, HERE, 1)
        rc = int(r or 0)
    except Exception as e:
        _msgbox("提权失败：%r\n\n请右键本程序 -> 以管理员身份运行。" % (e,))
        return False
    if rc <= 32:
        # 5 = 用户在 UAC 点了「否」
        _msgbox("没有拿到管理员权限（错误码 %s），已取消启动。\n\n请在 UAC 弹窗里点【是】。" % rc)
        return False
    return False


# ---------------------------------------------------------------- 配置 / 日志
def load_cfg():
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_cfg(d):
    try:
        with open(CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def log_line(msg):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass

# ---------------------------------------------------------------- 识别游戏位置
def _game_root(bin_dir):
    """bin 文件夹的上一级就是游戏根目录（启动器拉起本体时的工作目录）。"""
    d = os.path.normpath(bin_dir)
    if os.path.basename(d).lower() == "bin":
        return os.path.dirname(d)
    return d


def _info_from_bin(bin_dir):
    """给一个 bin 目录，返回直启方案；不是游戏的 bin 返回 None。"""
    bin_dir = os.path.normpath(bin_dir)
    nc = os.path.join(bin_dir, "netcraft.exe")
    if os.path.isfile(nc):
        return {
            "exe": nc,
            "args": list(GAME_ARGS),
            "cwd": _game_root(bin_dir),
            "kind": "netcraft",
            "note": "将直启 netcraft.exe（带 updater=1），跳过官方启动器",
        }
    up = os.path.join(bin_dir, "updater.exe")
    # updater.exe 只认游戏自己的 bin 文件夹里的：同名文件别的软件也有（如 Bandizip 根目录的 Updater.exe）
    if os.path.basename(bin_dir).lower() == "bin" and os.path.isfile(up):
        try:
            size = os.path.getsize(up)
        except OSError:
            size = 0
        if size > 10 * 1024 * 1024:
            # 新版的 updater.exe 本身就是 34MB 的网页壳启动器
            return {
                "exe": up,
                "args": [],
                "cwd": _game_root(bin_dir),
                "kind": "launcher",
                "note": "没找到 netcraft.exe：这里的 updater.exe 是新版官方启动器，无法绕过，只能打开官方启动器",
            }
        return {
            "exe": up,
            "args": [],
            "cwd": _game_root(bin_dir),
            "kind": "old-updater",
            "note": "没找到 netcraft.exe：按旧版客户端方式直接启动 updater.exe（无参数）",
        }
    return None


def _candidate_bins(p):
    """p 是文件或目录 -> 可能藏着 netcraft.exe 的 bin 目录列表。"""
    p = os.path.normpath(p)
    base = os.path.dirname(p) if os.path.isfile(p) else p
    out = []

    def add(x):
        x = os.path.normpath(x)
        if x and x not in out:
            out.append(x)

    add(base)
    add(os.path.join(base, "bin"))
    par = os.path.dirname(base)
    add(par)
    add(os.path.join(par, "bin"))
    return out


def _shallow_find_bin(root, max_depth=3, max_dirs=500):
    """在 root 下浅搜 bin（最多 3 层、500 个目录），找到就返回那个目录。"""
    root = os.path.normpath(root)
    if os.path.isfile(root):
        root = os.path.dirname(root)
    if not os.path.isdir(root):
        return None
    updater_dir = None
    n = 0
    try:
        for cur, dirs, files in os.walk(root):
            n += 1
            if n > max_dirs:
                break
            rel = os.path.relpath(cur, root)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            low = {f.lower() for f in files}
            if "netcraft.exe" in low:
                return cur
            if "updater.exe" in low and updater_dir is None:
                updater_dir = cur
            if depth >= max_depth:
                dirs[:] = []
    except Exception:
        pass
    return updater_dir


def resolve_target(path):
    """把用户选的路径（netcraft.exe / updater.exe / 游戏根目录 / bin 目录 / 子目录 / 上层目录）
    解析成直启方案。返回 (info 或 None, 说明或错误文本)。"""
    raw = (path or "").strip().strip('"').strip("'")
    if not raw:
        return None, "还没有选择游戏文件或文件夹"
    try:
        p = os.path.abspath(os.path.expandvars(os.path.expanduser(raw)))
    except Exception as e:
        return None, "路径写法不对：%r" % (e,)
    if not os.path.exists(p):
        return None, "路径不存在：%s" % p

    # 1) 它自己 / 它的 bin / 上一级
    for b in _candidate_bins(p):
        info = _info_from_bin(b)
        if info:
            info["selected"] = p
            return info, info["note"]

    # 2) 再往上找 4 层（比如用户选到了 mpq、logs 之类子目录里）
    base = os.path.dirname(p) if os.path.isfile(p) else p
    cur = base
    for _ in range(4):
        nxt = os.path.dirname(cur)
        if not nxt or nxt == cur:
            break
        cur = nxt
        for b in (cur, os.path.join(cur, "bin")):
            info = _info_from_bin(b)
            if info:
                info["selected"] = p
                return info, info["note"]

    # 3) 往下浅搜（用户选的是装着游戏的上一层文件夹）
    found = _shallow_find_bin(base)
    if found:
        info = _info_from_bin(found)
        if info:
            info["selected"] = p
            return info, info["note"]

    return None, "没找到游戏客户端：所选位置下没有 bin\\netcraft.exe（或 updater.exe）\n%s" % p


# ---------------------------------------------------------------- 自动查找
def _fixed_drives():
    """本机固定硬盘根目录（跳过光驱/网络盘/软驱，避免自动查找时卡顿）。"""
    out = []
    try:
        k = ctypes.windll.kernel32
        k.GetDriveTypeW.argtypes = [wt.LPCWSTR]
        k.GetDriveTypeW.restype = wt.UINT
        for drv in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            root = drv + ":\\"
            try:
                if k.GetDriveTypeW(root) == 3:      # DRIVE_FIXED
                    out.append(root)
            except Exception:
                pass
    except Exception:
        out = [drv + ":\\" for drv in "CDEFGH"]
    return out


def _hint_dirs():
    """常见位置提示：各本机硬盘根目录、Program Files 下一层里，带 bin\\netcraft.exe（或 bin\\updater.exe）的目录。"""
    roots = _fixed_drives()
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        p = os.environ.get(env)
        if p:
            roots.append(p)
    out = []
    for root in roots:
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for nm in names:
            d = os.path.join(root, nm)
            try:
                if not os.path.isdir(d):
                    continue
                b = os.path.join(d, "bin")
                if (os.path.isfile(os.path.join(b, "netcraft.exe"))
                        or os.path.isfile(os.path.join(b, "updater.exe"))):
                    out.append(d)
            except OSError:
                continue
    return out


def _reg_paths():
    """从卸载信息里找游戏安装目录（InstallLocation / DisplayIcon 等），只保留真有游戏 bin 的目录。"""
    out = []
    try:
        import winreg
    except Exception:
        return out
    views = [0, getattr(winreg, "KEY_WOW64_32KEY", 0), getattr(winreg, "KEY_WOW64_64KEY", 0)]
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in views:
            key = None
            try:
                key = winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                                     0, winreg.KEY_READ | view)
                n = winreg.QueryInfoKey(key)[0]
            except OSError:
                continue
            try:
                for i in range(n):
                    sk = None
                    try:
                        sub = winreg.EnumKey(key, i)
                        sk = winreg.OpenKey(key, sub)
                        vals = {}
                        for j in range(winreg.QueryInfoKey(sk)[1]):
                            nm, v, _ = winreg.EnumValue(sk, j)
                            vals[str(nm).lower()] = v
                    except OSError:
                        continue
                    finally:
                        if sk is not None:
                            try:
                                winreg.CloseKey(sk)
                            except Exception:
                                pass
                    for k in ("installlocation", "installdir", "displayicon"):
                        v = str(vals.get(k) or "").strip().strip('"')
                        if not v:
                            continue
                        v = v.split(",")[0].strip().strip('"')
                        d = v if os.path.isdir(v) else os.path.dirname(v)
                        if not d:
                            continue
                        for b in (d, os.path.join(d, "bin")):
                            if _info_from_bin(b):
                                if d not in out:
                                    out.append(d)
                                break
            finally:
                try:
                    winreg.CloseKey(key)
                except Exception:
                    pass
    return out


def _auto_candidates():
    seen = set()
    seq = []
    c = load_cfg()
    if c.get("last_path"):
        seq.append(str(c["last_path"]))

    def _backup_like(p):
        low = str(p).lower()
        return 1 if any(k in low for k in ("备份", "backup", "副本", "_bak", "copy")) else 0

    hints = _hint_dirs()
    hints.sort(key=_backup_like)          # 备份/副本目录排后面，优先真安装目录
    seq.extend(_reg_paths())
    seq.extend(hints)
    for c in seq:
        c = str(c or "").strip().strip('"')
        k = c.lower()
        if not c or k in seen:
            continue
        seen.add(k)
        yield c

# ---------------------------------------------------------------- 界面
class App:
    def __init__(self, root, initial_path=""):
        self.root = root
        self.info = None
        self._after_id = None
        self._build()
        p = (initial_path or "").strip().strip('"')
        if p:
            self.var_path.set(p)
        self.refresh(log_result=bool(p))
        if not self.info:
            # 没有保存过 / 保存的路径已经没了 -> 自动找一下
            found = self._auto_find(silent=True)
            if found:
                self.var_path.set(found)
                self.refresh(log_result=True)
        if not self.info:
            self._log("请选择游戏文件（bin\\netcraft.exe）或游戏文件夹，然后点下面的按钮启动。")

    # ---------- 搭界面 ----------
    def _build(self):
        root = self.root
        root.title(APP_TITLE)
        # 窗口/任务栏图标用可达鸭，替掉 Tk 默认的羽毛
        try:
            ico = _resource("绕过启动器.ico")
            if os.path.isfile(ico):
                root.iconbitmap(ico)
        except Exception:
            pass
        root.configure(bg=BG)

        # 所有像素尺寸按系统 DPI 缩放；窗口再夹进工作区，小屏/高缩放也放得下
        s = _dpi_scale()
        def P(v):
            return max(1, int(round(v * s)))
        wl, wt_, wr, wb = _work_area()
        ww, wh = max(320, wr - wl), max(240, wb - wt_)
        w = min(P(760), ww - P(16))
        h = min(P(560), wh - P(16))
        root.minsize(min(P(640), ww), min(P(430), wh))
        x = wl + max(0, (ww - w) // 2)
        y = wt_ + max(0, (wh - h) // 3)
        try:
            root.geometry("%dx%d+%d+%d" % (w, h, x, y))
        except Exception:
            root.geometry("%dx%d" % (w, h))

        # 顶栏
        hdr = tk.Frame(root, bg=HEAD_BG)
        hdr.pack(fill="x")
        hl = tk.Frame(hdr, bg=HEAD_BG)
        hl.pack(side="left", padx=P(18), pady=P(12))
        tk.Label(hl, text="绕过启动器", bg=HEAD_BG, fg="#ffffff", font=UI_FONT_T).pack(anchor="w")
        tk.Label(hl, text=r"直接启动 bin\netcraft.exe（参数 updater=1），跳过官方启动器",
                 bg=HEAD_BG, fg="#9ca3af", font=UI_FONT_S).pack(anchor="w", pady=(P(2), 0))
        admin = is_admin()
        tk.Label(hdr, text="管理员 ✓" if admin else "未提权",
                 bg="#065f46" if admin else "#7f1d1d", fg="#ffffff",
                 font=("Microsoft YaHei UI", 9, "bold"), padx=P(10), pady=P(4)).pack(side="right", padx=P(18))

        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=P(16), pady=P(12))

        # 路径行
        row1 = tk.Frame(body, bg=BG)
        row1.pack(fill="x")
        tk.Label(row1, text="游戏位置", bg=BG, fg=INK, font=UI_FONT_B).pack(side="left")
        self.var_path = tk.StringVar()
        self.ent = tk.Entry(row1, textvariable=self.var_path, font=UI_FONT, relief="solid", bd=1,
                            highlightthickness=1, highlightbackground="#d1d5db", highlightcolor=ACCENT)
        self.ent.pack(side="left", fill="x", expand=True, padx=(P(10), P(8)), ipady=P(4))
        self.ent.bind("<Return>", lambda e: (self.refresh(log_result=True), self._save_last()))
        self.ent.bind("<FocusOut>", lambda e: self.refresh(log_result=False))
        self.ent.bind("<KeyRelease>", self._on_key)
        for txt, cmd in (("选择文件…", self.pick_file), ("选文件夹…", self.pick_dir), ("自动查找", self.do_auto)):
            tk.Button(row1, text=txt, command=cmd, bg="#e5e7eb", activebackground="#d1d5db", fg=INK,
                      font=UI_FONT_S, relief="flat", padx=P(10), pady=P(4), cursor="hand2").pack(side="left", padx=(0, P(6)))

        # 信息卡片
        card = tk.Frame(body, bg=CARD, highlightthickness=1, highlightbackground="#e5e7eb")
        card.pack(fill="x", pady=(P(12), P(10)))
        grid = tk.Frame(card, bg=CARD)
        grid.pack(fill="x", padx=P(14), pady=P(10))
        grid.columnconfigure(1, weight=1)
        self.vals = {}
        for i, (label, key) in enumerate((("目标程序", "exe"), ("启动参数", "args"), ("工作目录", "cwd"))):
            tk.Label(grid, text=label, bg=CARD, fg=MUTED, font=UI_FONT_S, anchor="w").grid(
                row=i, column=0, sticky="w", pady=P(2), padx=(0, P(10)))
            v = tk.Label(grid, text="—", bg=CARD, fg=INK, font=UI_FONT_S, anchor="w", justify="left")
            v.grid(row=i, column=1, sticky="we", pady=P(2))
            self.vals[key] = v
        tk.Label(grid, text="状态", bg=CARD, fg=MUTED, font=UI_FONT_S, anchor="w").grid(
            row=3, column=0, sticky="nw", pady=(P(6), 0), padx=(0, P(10)))
        self.vals["state"] = tk.Label(grid, text="请选择游戏文件或文件夹", bg=CARD, fg=MUTED,
                                      font=UI_FONT_S, anchor="w", justify="left", wraplength=P(560))
        self.vals["state"].grid(row=3, column=1, sticky="we", pady=(P(6), 0))
        # 窗口变窄时状态文字跟着折行，别被裁掉
        try:
            grid.bind("<Configure>", lambda e: self.vals["state"].configure(
                wraplength=max(P(180), e.width - P(110))))
        except Exception:
            pass

        # 主按钮
        self.btn_go = tk.Button(body, text="▶  绕过启动器启动游戏", command=self.launch, bg=ACCENT,
                                activebackground=ACCENT_D, activeforeground=INK, fg=INK,
                                font=("Microsoft YaHei UI", 13, "bold"), relief="flat", cursor="hand2",
                                pady=P(9), state="disabled", disabledforeground=MUTED)
        self.btn_go.pack(fill="x", pady=(P(2), P(10)))

        # 日志
        lf = tk.Frame(body, bg=BG)
        lf.pack(fill="both", expand=True)
        self.txt = tk.Text(lf, height=7, bg="#0f172a", fg="#e2e8f0", insertbackground="#e2e8f0",
                           font=MONO_FONT, relief="flat", wrap="char", state="disabled", padx=P(8), pady=P(6))
        sb = tk.Scrollbar(lf, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True)

        tk.Label(body, text="启动时会请求管理员权限（UAC 点「是」）；设置记在本程序同目录的「绕过启动器设置.json」。",
                 bg=BG, fg=MUTED, font=UI_FONT_S).pack(anchor="w", pady=(P(8), 0))
    # ---------- 小工具 ----------
    def _log(self, msg):
        line = "[%s] %s\n" % (time.strftime("%H:%M:%S"), msg)
        try:
            self.txt.configure(state="normal")
            self.txt.insert("end", line)
            self.txt.see("end")
            self.txt.configure(state="disabled")
        except Exception:
            pass
        log_line(msg)

    def _set_go(self, ok):
        try:
            if ok:
                self.btn_go.configure(state="normal", bg=ACCENT)
            else:
                self.btn_go.configure(state="disabled", bg="#d1d5db")
        except Exception:
            pass

    def _on_key(self, _e=None):
        if self._after_id:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
        self._after_id = self.root.after(400, lambda: self.refresh(log_result=False))

    def refresh(self, log_result=False):
        path = self.var_path.get().strip()
        info, note = resolve_target(path)
        self.info = info
        if info:
            self.vals["exe"].configure(text=info["exe"], fg=INK)
            self.vals["args"].configure(text=" ".join(info["args"]) if info["args"] else "（无）", fg=INK)
            self.vals["cwd"].configure(text=info["cwd"], fg=INK)
            ok_kind = info["kind"] == "netcraft"
            self.vals["state"].configure(text=note, fg=OK_C if ok_kind else WARN_C)
            self._set_go(True)
            if log_result:
                tag = "游戏客户端" if ok_kind else ("官方启动器" if info["kind"] == "launcher" else "旧版客户端")
                self._log("已识别(%s)：%s %s" % (tag, info["exe"], " ".join(info["args"])))
        else:
            for k in ("exe", "args", "cwd"):
                self.vals[k].configure(text="—", fg=MUTED)
            self.vals["state"].configure(text=note, fg=ERR_C if path else MUTED)
            self._set_go(False)
            if log_result and path:
                self._log("未识别：" + note.replace("\n", " "))
        return info

    def _initial_dir(self):
        cur = self.var_path.get().strip().strip('"')
        if cur:
            if os.path.isdir(cur):
                return cur
            d = os.path.dirname(cur)
            if os.path.isdir(d):
                return d
        return HERE

    def _save_last(self):
        p = self.var_path.get().strip()
        if not p or not self.info:
            return
        c = load_cfg()
        c["last_path"] = p
        save_cfg(c)

    # ---------- 按钮 ----------
    def pick_file(self):
        p = filedialog.askopenfilename(
            parent=self.root,
            title="选择游戏程序（在游戏的 bin 文件夹里，选 netcraft.exe）",
            initialdir=self._initial_dir(),
            filetypes=[("游戏程序 (netcraft.exe / updater.exe)", "netcraft.exe updater.exe"),
                       ("可执行文件 (*.exe)", "*.exe"),
                       ("所有文件 (*.*)", "*.*")])
        if not p:
            return
        self.var_path.set(p)
        info = self.refresh(log_result=True)
        if not info:
            messagebox.showwarning(APP_TITLE, "这个文件里没认出游戏：\n%s\n\n请选 游戏目录\\bin\\netcraft.exe，或点【选文件夹…】选游戏根目录。" % p, parent=self.root)
        else:
            self._save_last()

    def pick_dir(self):
        d = filedialog.askdirectory(
            parent=self.root,
            title="选择游戏文件夹（里面有 bin 文件夹）",
            initialdir=self._initial_dir())
        if not d:
            return
        self.var_path.set(d)
        info = self.refresh(log_result=True)
        if not info:
            messagebox.showwarning(APP_TITLE, "这个文件夹里没找到 bin\\netcraft.exe：\n%s\n\n请选游戏根目录或 bin 文件夹。" % d, parent=self.root)
        else:
            self._save_last()

    def _auto_find(self, silent=False):
        for cand in _auto_candidates():
            info, _note = resolve_target(cand)
            if info:
                if not silent:
                    self._log("自动找到游戏：%s" % cand)
                return cand
        if not silent:
            messagebox.showinfo(APP_TITLE, "没有自动找到游戏客户端。\n\n请点【选择文件…】手动选 bin\\netcraft.exe，或点【选文件夹…】选游戏根目录。", parent=self.root)
        return ""

    def do_auto(self):
        self._log("开始自动查找游戏客户端…")
        found = self._auto_find(silent=False)
        if found:
            self.var_path.set(found)
            self.refresh(log_result=True)
            self._save_last()

    def launch(self):
        if not self.info:
            self.refresh(log_result=False)
        if not self.info:
            messagebox.showwarning(APP_TITLE, "还没有认出游戏客户端。\n\n请先点【选择文件…】选 bin\\netcraft.exe，或点【选文件夹…】选游戏根目录。", parent=self.root)
            return
        if not is_admin():
            # 正常情况下启动时已经提权；极端情况（被降权）再提一次，提权后由新进程接手
            ensure_admin()
            return
        info = self.info
        args = list(info["args"])
        try:
            p = subprocess.Popen([info["exe"]] + args, cwd=info["cwd"])
        except OSError as e:
            self._log("启动失败：%r（目标 %s，工作目录 %s）" % (e, info["exe"], info["cwd"]))
            messagebox.showerror(
                APP_TITLE,
                "启动失败：\n%r\n\n目标程序：%s\n工作目录：%s\n\n如果提示找不到路径，请重新选择游戏文件。" % (e, info["exe"], info["cwd"]),
                parent=self.root)
            return
        self._log("已启动：%s %s（PID %s）" % (info["exe"], " ".join(args), p.pid))
        if info["kind"] == "netcraft":
            self._log("已绕过启动器（updater=1）；游戏窗口一般 5~20 秒出现。本窗口可以留着，随时再启动。")
        else:
            self._log(info.get("note") or "已启动 updater.exe。")
        self._save_last()
        self.root.after(2000, self._check_child_exit, p)

    def _check_child_exit(self, p):
        """2 秒后在主线程看一次退出码（不用后台线程碰 Tk，避免跨线程调用）。"""
        try:
            rc = p.poll()
        except Exception:
            return
        if rc is not None and rc != 0:
            self._log("提示：游戏进程 2 秒内就退出了（返回码 %s）。可能是路径/参数不被接受，或客户端文件不完整。" % rc)


def _dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _dpi_scale():
    """系统缩放倍率（96 DPI = 1.0）。必须在 _dpi_aware() 之后调用才拿得到真实值。"""
    try:
        dpi = int(ctypes.windll.user32.GetDpiForSystem())
        if dpi >= 48:
            return dpi / 96.0
    except Exception:
        pass
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        dpi = int(ctypes.windll.gdi32.GetDeviceCaps(hdc, 88))   # LOGPIXELSX
        ctypes.windll.user32.ReleaseDC(0, hdc)
        if dpi >= 48:
            return dpi / 96.0
    except Exception:
        pass
    return 1.0


def _work_area():
    """主屏可用工作区 (左, 上, 右, 下)，已扣掉任务栏。失败回退到整屏。"""
    try:
        u = ctypes.windll.user32
        u.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT]
        u.SystemParametersInfoW.restype = wt.BOOL
        rc = wt.RECT()
        if u.SystemParametersInfoW(0x0030, 0, ctypes.byref(rc), 0):   # SPI_GETWORKAREA
            if rc.right > rc.left and rc.bottom > rc.top:
                return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
    except Exception:
        pass
    try:
        u = ctypes.windll.user32
        return 0, 0, int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1))
    except Exception:
        return 0, 0, 1024, 768


def run_gui(initial_path=""):
    if tk is None:
        _msgbox("当前 Python 没有 tkinter，无法显示界面。\n\n请安装带 tkinter 的 Python，或使用打包好的 绕过启动器.exe。")
        return
    root = tk.Tk()
    App(root, initial_path)
    root.mainloop()

# ---------------------------------------------------------------- 自检
def run_selftest():
    # 放系统临时目录，跑完删掉，不在程序目录留垃圾
    base = tempfile.mkdtemp(prefix="nkbpass_selftest_")
    fails = []

    def check(name, cond, extra=""):
        print(("PASS  " if cond else "FAIL  ") + name + (("   " + repr(extra)) if (extra and not cond) else ""))
        if not cond:
            fails.append(name)

    try:
        # 1) 新版客户端（netcraft.exe + 34MB updater.exe 都在）
        new = os.path.join(base, "new", "游戏")
        os.makedirs(os.path.join(new, "bin"))
        with open(os.path.join(new, "bin", "netcraft.exe"), "wb") as f:
            f.write(b"MZ" + b"\0" * 200)
        with open(os.path.join(new, "bin", "updater.exe"), "wb") as f:
            f.truncate(11 * 1024 * 1024)
        # 2) 老客户端（只有小 updater.exe）
        old = os.path.join(base, "old")
        os.makedirs(os.path.join(old, "bin"))
        with open(os.path.join(old, "bin", "updater.exe"), "wb") as f:
            f.write(b"MZ" + b"\0" * 1000)
        # 3) 只有新版启动器（大 updater.exe，没有 netcraft.exe）
        lo = os.path.join(base, "launcher_only")
        os.makedirs(os.path.join(lo, "bin"))
        with open(os.path.join(lo, "bin", "updater.exe"), "wb") as f:
            f.truncate(11 * 1024 * 1024)
        # 4) 别的软件目录根下也有 Updater.exe（如 Bandizip），不能被当成游戏
        other = os.path.join(base, "other_app")
        os.makedirs(other)
        with open(os.path.join(other, "Updater.exe"), "wb") as f:
            f.write(b"MZ" + b"\0" * 1000)

        info, _ = resolve_target(new)
        check("目录 -> netcraft.exe + updater=1 + cwd=根目录",
              bool(info) and info["exe"] == os.path.join(new, "bin", "netcraft.exe")
              and info["args"] == ["updater=1"] and info["cwd"] == new, info)
        info, _ = resolve_target(os.path.join(new, "bin", "netcraft.exe"))
        check("选 netcraft.exe 文件", bool(info) and info["kind"] == "netcraft" and info["cwd"] == new, info)
        info, _ = resolve_target(os.path.join(new, "bin", "updater.exe"))
        check("选 updater.exe 文件 -> 仍优先 netcraft.exe", bool(info) and info["kind"] == "netcraft", info)
        info, _ = resolve_target(os.path.join(new, "bin"))
        check("选 bin 目录", bool(info) and info["kind"] == "netcraft" and info["cwd"] == new, info)
        deep = os.path.join(new, "mpq", "x", "y")
        os.makedirs(deep)
        with open(os.path.join(deep, "readme.txt"), "w") as f:
            f.write("x")
        info, _ = resolve_target(deep)
        check("选到子目录里 -> 往上找到", bool(info) and info["kind"] == "netcraft" and info["cwd"] == new, info)
        info, _ = resolve_target(os.path.join(base, "new"))
        check("选到上一层 -> 往下浅搜到", bool(info) and info["kind"] == "netcraft" and info["cwd"] == new, info)

        info, _ = resolve_target(old)
        check("老客户端 -> updater.exe 无参数",
              bool(info) and info["kind"] == "old-updater" and info["exe"].endswith("updater.exe")
              and info["args"] == [] and info["cwd"] == old, info)
        info, _ = resolve_target(os.path.join(old, "bin", "updater.exe"))
        check("老客户端选文件", bool(info) and info["kind"] == "old-updater", info)
        info, _ = resolve_target(other)
        check("别的软件根目录 Updater.exe -> 不误认", info is None, info)

        info, _ = resolve_target(lo)
        check("只有新版启动器 -> 给出无法绕过提示",
              bool(info) and info["kind"] == "launcher" and "无法绕过" in info.get("note", ""), info)

        info, note = resolve_target(os.path.join(base, "不存在"))
        check("不存在的路径", info is None and "不存在" in note, note)
        info, note = resolve_target("")
        check("空路径", info is None, note)
        empty = os.path.join(base, "empty_dir")
        os.makedirs(empty)
        info, note = resolve_target(empty)
        check("空目录 -> 找不到", info is None and "没找到" in note, note)
    finally:
        shutil.rmtree(base, ignore_errors=True)

    print("")
    print("全部通过" if not fails else ("失败 %d 项：%s" % (len(fails), ", ".join(fails))))
    return 0 if not fails else 1


# ---------------------------------------------------------------- 入口
def main():
    argv = sys.argv[1:]

    # 1) 命令行工具（不开界面、不提权）
    if "--resolve" in argv:
        i = argv.index("--resolve")
        p = argv[i + 1] if i + 1 < len(argv) else ""
        info, note = resolve_target(p)
        print(json.dumps({"ok": bool(info), "info": info, "note": note}, ensure_ascii=False, indent=2))
        return 0 if info else 2
    if "--selftest" in argv:
        if sys.stdout is None:      # 无控制台的 exe 里跑自检：改写到临时文件
            try:
                sys.stdout = open(os.path.join(tempfile.gettempdir(), "绕过启动器_selftest.txt"),
                                  "w", encoding="utf-8")
            except Exception:
                pass
        return run_selftest()

    _dpi_aware()

    # 2) 不是管理员就弹 UAC 拉起自己（带 --elevated 防无限重启）
    if not ensure_admin():
        return 0

    # 3) 起始路径：命令行给的（拖到程序上 / 右键打开方式）> 上次记住的
    initial = ""
    for a in argv:
        if a == "--elevated" or a.startswith("-"):
            continue
        a2 = a.strip('"')
        if os.path.exists(a2):
            initial = a2
            break
    if not initial:
        initial = str(load_cfg().get("last_path") or "")

    run_gui(initial)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        tb = traceback.format_exc()
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(tb + "\n")
        except Exception:
            pass
        _msgbox("程序出错：\n\n" + tb[-1200:])
        sys.exit(1)