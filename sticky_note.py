# -*- coding: utf-8 -*-
"""
桌面悬浮便利贴 DesktopSticky —— 单文件，只用 tkinter，可选 Pillow 增强图片能力。

特性：
  - 无边框悬浮窗，始终置顶，不占任务栏；按住顶部色条拖动，右下角缩放
  - 内容 / 位置 / 尺寸 / 配色 / 透明度 / 缩放比 / 字号 自动保存，下次原样恢复
  - 整体等比缩放：窗口、文字、行距、图片按同一比例一起变大变小
  - 文字 + 图片混排：Ctrl+I 选图片，Ctrl+V 直接粘贴截图，双击图片看大图
  - 字号与单张图片大小独立调节，互不影响
  - 选中文字后右键高亮（黄色 / 粉色 / 绿色 / 蓝色荧光笔），高亮位置随文字移动
  - 右键菜单：换色、调透明度、插入时间、收起、多张便利贴、开机自启
  - 误删兜底：Ctrl+Z / Ctrl+Y 撤销重做，自动定时快照到 backups/
  - 标题栏双击可收起 / 展开

启动方式：双击同目录下的「启动便利贴.bat」（或 run.bat）
命令行：python sticky_note.py [--new] [--id ID] [--store 路径] [--selftest]
"""
import json
import os
import re
import sys
import uuid
import subprocess
import tkinter as tk
from tkinter import font as tkfont, messagebox, filedialog
from datetime import datetime

# 可选依赖：装了 Pillow 就能插 JPG/PNG/BMP/WebP、从剪贴板粘截图、平滑缩放
try:
    from PIL import Image, ImageTk, ImageGrab
    HAS_PIL = True
except Exception:          # 没装 Pillow 也能跑，只是图片能力受限
    Image = ImageTk = ImageGrab = None
    HAS_PIL = False

VERSION = "1.5.0"
APP_NAME = "DesktopSticky"

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = os.path.abspath(__file__)
DEFAULT_STORE = os.path.join(APP_DIR, "notes.json")
IMG_DIR = os.path.join(APP_DIR, "images")
BACKUP_DIR = os.path.join(APP_DIR, "backups")      # 自动历史备份，误删时从这里找回
BACKUP_KEEP = 60                                    # 最多保留多少份
BACKUP_EVERY = 90                                   # 至少隔多少秒存一份
IMG_MARK = re.compile(r"\[\[IMG:([^\[\]|]+)(?:\|([0-9.]+))?\]\]")   # 第二段是可选的显示比例
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff")
TEXT2_EXTS = (".png", ".gif")        # 没有 Pillow 时 tkinter 只认这两种

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "DoubaoDesktopSticky"

# 配色方案：bg 纸面底色 / bar 顶部色条 / fg 文字色 / muted 提示文字色
THEMES = {
    "柠檬黄": ("#FFF7CC", "#F5E282", "#4A3F17", "#9A8C4E"),
    "薄荷绿": ("#DFF6E6", "#A9E8C0", "#22462F", "#6D9A7E"),
    "樱花粉": ("#FDE5ED", "#F8BBD3", "#5B2B3D", "#A87B8C"),
    "天空蓝": ("#E4F1FD", "#B3D9F8", "#1F3A55", "#7095B2"),
    "象牙白": ("#F7F5EF", "#DCD7C7", "#3A3A35", "#8D8A7E"),
    "夜间黑": ("#26272B", "#15161A", "#E9E9E6", "#7E8189"),
}
DEFAULT_COLOR = "柠檬黄"
ALPHAS = ["100%", "95%", "90%", "85%", "80%", "70%", "60%", "50%"]
PREVIEW_BG = "#1f2026"          # 图片预览窗口的深色底

# 文字高亮（荧光笔）配色：底色 + 固定深色字，保证在浅色和夜间黑主题下都看得清
HL_COLORS = {
    "y": ("黄色", "#FFE680"),
    "p": ("粉色", "#FFC2D6"),
    "g": ("绿色", "#C4F0C6"),
    "b": ("蓝色", "#C6E2FA"),
}
HL_TAGS = {k: "hl_" + k for k in HL_COLORS}


# ---------------------------------------------------------------- 工具函数
def enable_dpi_aware():
    """让窗口在高分屏下清晰（必须在创建 Tk 之前调用）"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def darken(hex_color, ratio=0.12):
    """把颜色按比例调暗，用于悬停/分隔线"""
    c = hex_color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    r = int(r * (1 - ratio))
    g = int(g * (1 - ratio))
    b = int(b * (1 - ratio))
    return "#%02x%02x%02x" % (max(r, 0), max(g, 0), max(b, 0))


def date_label():
    return datetime.now().strftime("%m月%d日") + " 周" + "一二三四五六日"[datetime.now().weekday()]


def load_store(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("notes"), list):
            return data
    except Exception:
        pass
    return {"notes": []}


def save_store(path, data):
    data["notes"] = [n for n in data["notes"] if isinstance(n, dict) and n.get("id")]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def new_note(store, note_id=None):
    note = {
        "id": note_id or uuid.uuid4().hex[:12],
        "text": "",
        "x": None, "y": None,
        "w": 320, "h": 340,
        "color": DEFAULT_COLOR,
        "alpha": 0.95,
        "topmost": True,
        "collapsed": False,
    }
    store["notes"].append(note)
    return note


# ---------------------------------------------------------------- 主窗口
class StickyNote(tk.Tk):
    MIN_W = 230
    MIN_H = 140
    BAR_H = 34

    def __init__(self, note_id=None, is_new=False, store_path=DEFAULT_STORE, selftest=False):
        super().__init__()
        self.selftest = selftest
        self.store_path = store_path
        self.store = load_store(store_path)

        # ---- 取/建当前这张便利贴
        notes = self.store["notes"]
        note = None
        if note_id:
            note = next((n for n in notes if n.get("id") == note_id), None)
        if note is None:
            if not notes or is_new:
                note = new_note(self.store, note_id or None)
            else:
                note = notes[0]
        self.note = note

        # ---- DPI 缩放系数
        self.update_idletasks()
        dpi_scale = max(1.0, self.winfo_fpixels("1i") / 96.0)
        self.tk.call("tk", "scaling", self.winfo_fpixels("1i") / 72.0)
        self.s = dpi_scale
        self.pad = int(12 * self.s)
        self.mins = (int(self.MIN_W * self.s), int(self.MIN_H * self.s))
        self.bar_h = int(self.BAR_H * self.s)

        # ---- 字体
        fams = set(tkfont.families(self))
        self.family = ("Microsoft YaHei UI" if "Microsoft YaHei UI" in fams
                       else "Microsoft YaHei" if "Microsoft YaHei" in fams
                       else "Segoe UI")
        self.f_title = (self.family, 9, "bold")
        self.f_text = (self.family, 11)
        self.f_icon = (self.family, 11)
        self.zoom = max(0.4, min(4.0, float(note.get("zoom") or 1.0)))   # 整体缩放系数
        self.font_pt = max(7.0, min(30.0, float(note.get("font") or 11)))  # 正文字号（磅）

        self._save_job = None
        self._drag = None
        self._rs = None
        self._last_size = (0, 0)
        self._expand_h = int(note.get("h") or 340)
        self.collapsed = bool(note.get("collapsed"))
        self._photos = {}        # tk 图片名 -> PhotoImage 对象（必须持引用，否则被回收）
        self._photo_files = {}   # tk 图片名 -> 磁盘文件名
        self._photo_scale = {}   # tk 图片名 -> 单独的显示比例（1.0 = 铺满纸面宽度）
        self._loading = True     # 加载期禁止落盘，避免把半成品内容和未布局的尺寸写进存档
        self._reflow_job = None
        self._last_reflow_w = 0
        self._hl_sel = None      # 右键时记住的高亮目标
        self._hl_target = None
        global IMG_DIR            # 图片目录跟着数据文件走，换 --store 也找得到图
        IMG_DIR = os.path.join(os.path.dirname(os.path.abspath(store_path)), "images")
        try:
            os.makedirs(IMG_DIR, exist_ok=True)
        except Exception:
            pass

        self._build_window()
        self._build_widgets()
        self._apply_fonts()
        self._apply_theme(note.get("color", DEFAULT_COLOR))
        self._restore_geometry()
        self._load_text()
        self._loading = False
        self._bind_events()
        self.update_idletasks()
        self._last_reflow_w = self.winfo_width()

        if self.collapsed:
            self.set_collapsed(True)

        if selftest:
            self.after(900, self._finish_selftest)

    # ------------------------------------------------------------ 建窗
    def _build_window(self):
        self.overrideredirect(True)          # 去掉边框和标题栏
        try:
            self.attributes("-topmost", bool(self.note.get("topmost", True)))
        except Exception:
            pass
        try:
            self.attributes("-alpha", float(self.note.get("alpha", 0.95)))
        except Exception:
            pass
        self.configure(bg=THEMES[DEFAULT_COLOR][1])

    def _build_widgets(self):
        # 顶部色条（可拖动）
        self.bar = tk.Frame(self, height=self.bar_h, cursor="fleur")
        self.bar.pack(side="top", fill="x")
        self.bar.pack_propagate(False)

        self.lbl_title = tk.Label(self.bar, text=date_label(), font=self.f_title,
                              cursor="fleur", anchor="w")
        self.lbl_title.pack(side="left", padx=(self.pad, 0))

        self.btn_close = tk.Label(self.bar, text="\u2715", font=self.f_icon, width=3,
                                  cursor="hand2")
        self.btn_close.pack(side="right", fill="y")
        self.btn_fold = tk.Label(self.bar, text="\u2500", font=self.f_icon, width=3,
                                 cursor="hand2")
        self.btn_fold.pack(side="right", fill="y")

        # 纸面
        self.body = tk.Frame(self, bd=0, highlightthickness=0)
        self.body.pack(side="top", fill="both", expand=True)

        self.text = tk.Text(self.body, bd=0, highlightthickness=0, wrap="char",
                            undo=True, maxundo=200, font=self.f_text,
                            insertwidth=max(1, int(2 * self.s)),
                            padx=self.pad, pady=int(self.pad * 0.8),
                            spacing1=max(1, int(2 * self.s)),
                            spacing3=max(1, int(4 * self.s)))
        self.text.pack(side="top", fill="both", expand=True)
        # 荧光笔高亮：浅底 + 深字，浅色主题和夜间黑主题下都读得清
        for key, tag in HL_TAGS.items():
            self.text.tag_config(tag, background=HL_COLORS[key][1], foreground="#2B2B2B")

        # 空内容提示
        self.hint = tk.Label(self.body, text="点这里开始记录…", font=self.f_text,
                             bd=0, cursor="xterm")
        self.hint.place(x=self.pad + int(2 * self.s), y=int(self.pad * 0.8) + 1)

        # 右下角缩放把手
        self.grip = tk.Canvas(self.body, width=int(14 * self.s), height=int(14 * self.s),
                              bd=0, highlightthickness=0, cursor="size_nw_se")
        self.grip.place(relx=1.0, rely=1.0, anchor="se")

    # ------------------------------------------------------------ 配色
    def _apply_theme(self, name):
        if name not in THEMES:
            name = DEFAULT_COLOR
        bg, bar, fg, muted = THEMES[name]
        self.note["color"] = name
        self.configure(bg=bar)
        self.bar.configure(bg=bar)
        self.body.configure(bg=bg)
        self.text.configure(bg=bg, fg=fg, insertbackground=fg,
                            selectbackground=darken(bg, 0.22), selectforeground=fg)
        self.hint.configure(bg=bg, fg=muted)
        self.grip.configure(bg=bg)
        self.lbl_title.configure(bg=bar, fg=darken(fg, 0.0))
        for b in (self.btn_fold, self.btn_close):
            b.configure(bg=bar, fg=darken(fg, 0.05))
        # 缩放把手的三道斜线
        self.grip.delete("all")
        n = int(14 * self.s)
        for i, off in enumerate((int(5 * self.s), int(8.5 * self.s), int(12 * self.s))):
            self.grip.create_line(n - off, n - 1, n - 1, n - off,
                                  fill=darken(bg, 0.45), width=max(1, int(1 * self.s)))
        self._apply_region()

    # ------------------------------------------------------------ 几何
    def _restore_geometry(self):
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = int((self.note.get("w") or 320) * self.s)
        h = int((self.note.get("h") or 340) * self.s)
        w = max(self.mins[0], w)
        h = max(self.mins[1], h)
        x = self.note.get("x")
        y = self.note.get("y")
        if x is None or y is None:
            x, y = sw - w - int(48 * self.s), int(80 * self.s)
        # 防止上次位置落在屏幕外：整窗拉回可见区域
        x = min(max(x, 0), max(0, sw - w))
        y = min(max(y, 0), max(0, sh - h))
        self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self._expand_h = h

    def _apply_region(self):
        """圆角：用 Windows 的 SetWindowRgn 裁出圆角"""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            w, h = self.winfo_width(), self.winfo_height()
            if w < 8 or h < 8:
                return
            r = int(12 * self.s)
            rgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, r, r)
            ctypes.windll.user32.SetWindowRgn(self.winfo_id(), rgn, True)
        except Exception:
            pass

    def _on_configure(self, event):
        if event.widget is not self:
            return
        size = (event.width, event.height)
        if size != self._last_size:
            self._last_size = size
            self.after_idle(self._apply_region)
            # 窗口宽度明显变化（拖把手 / 恢复几何）后，图片按新纸面尺寸重排一次
            if abs(event.width - getattr(self, "_last_reflow_w", 0)) > max(24, int(24 * self.s)):
                self._last_reflow_w = event.width
                if getattr(self, "_reflow_job", None):
                    try:
                        self.after_cancel(self._reflow_job)
                    except Exception:
                        pass
                self._reflow_job = self.after(260, self._reflow_images)

    def _reflow_images(self):
        """只重排图片尺寸，不改内容"""
        self._reflow_job = None
        if self._loading or self.collapsed or not self._photo_files:
            return
        content = self._serialize()
        self._loading = True
        try:
            self._load_text(content)
        finally:
            self._loading = False

    # ------------------------------------------------------------ 文本 + 图片
    def _load_text(self, content=None):
        if content is None:
            content = self.note.get("text") or ""
        self.text.delete("1.0", "end")
        # 旧的重建会把上一轮的 PhotoImage 换掉，这里清空引用避免越重排越占内存
        if hasattr(self, "_photos"):
            self._photos.clear()
            self._photo_files.clear()
            self._photo_scale.clear()
        pos = 0
        for m in IMG_MARK.finditer(content):
            text = content[pos:m.start()]
            if text:
                self.text.insert("end-1c", text)
            try:
                scale = float(m.group(2)) if m.group(2) else 1.0
            except ValueError:
                scale = 1.0
            # 下一段文字自己以换行开头时就不再补换行，避免每次重启多出空行
            self._embed_image(m.group(1).strip(), at_end=True,
                              trailing_newline=not content[m.end():].startswith("\n"),
                              scale=scale)
            pos = m.end()
        tail = content[pos:]
        if tail:
            self.text.insert("end-1c", tail)
        self.text.mark_set("insert", "end-1c")
        self.text.edit_modified(False)
        # 重建后清空撤销栈：否则按 Ctrl+Z 撤销的是「这次重建」，会把内容清空
        try:
            self.text.edit_reset()
        except tk.TclError:
            pass
        # 把存盘里的高亮范围重新刷回文字上
        try:
            self._apply_marks(self._serialize_map()[1])
        except Exception:
            pass
        self._sync_hint()

    def _serialize(self):
        """把 Text 里的文字和嵌入图片还原成可直接存盘的字符串"""
        return self._serialize_map()[0]

    def _serialize_map(self):
        """同 _serialize，另外返回索引映射，供高亮位置换算用。

        返回 (content, segs)：
          content  存盘用的字符串（图片变成 [[IMG:文件名]] 标记）
          segs     [(tk起, tk止, 字起, 字止), ...] 只覆盖文字段
                   tk 按 Tk 索引单位计（一张图算 1），字 按去掉图片后的纯字数计
        """
        out = []
        segs = []
        tk = 0
        off = 0
        for key, value, _index in self.text.dump("1.0", "end-1c", text=True, image=True):
            if key == "text":
                segs.append((tk, tk + len(value), off, off + len(value)))
                out.append(value)
                tk += len(value)
                off += len(value)
            elif key == "image":
                fname = self._photo_files.get(value)
                if fname:
                    scale = self._photo_scale.get(value, 1.0)
                    if abs(scale - 1.0) > 0.01:      # 单独调过大小的图才记比例
                        out.append("[[IMG:%s|%.2f]]" % (fname, scale))
                    else:
                        out.append("[[IMG:%s]]" % fname)
                tk += 1
        return "".join(out), segs

    # ------------------------------------------------------------ 文字高亮
    def _tk_to_off(self, segs, n):
        """Tk 索引单位 -> 纯文字偏移"""
        last = 0
        for tk1, tk2, o1, o2 in segs:
            if n < tk1:
                return o1
            if tk1 <= n <= tk2:
                return o1 + (n - tk1)
            last = o2
        return last

    def _idx_from_off(self, segs, off):
        """纯文字偏移 -> Tk 索引字符串"""
        n = None
        for tk1, tk2, o1, o2 in segs:
            if o1 <= off <= o2:
                n = tk1 + (off - o1)
                break
        if n is None:
            n = segs[-1][1] if segs else 0
        return self.text.index("1.0 + %d indices" % n)

    def _tk_units(self, idx):
        """Tk 索引 -> 整数索引单位（一张图算 1）。count 在部分版本返回元组，这里统一处理"""
        c = self.text.count("1.0", idx, "indices")
        return c[0] if isinstance(c, (tuple, list)) else int(c)

    def _marks_from_tags(self, segs):
        """把 Text 里的高亮 tag 换算成可存盘的 [[字起, 字止, 颜色], ...]"""
        marks = []
        for key, tag in HL_TAGS.items():
            rng = self.text.tag_ranges(tag)
            for i in range(0, len(rng), 2):
                a = self._tk_to_off(segs, self._tk_units(str(rng[i])))
                b = self._tk_to_off(segs, self._tk_units(str(rng[i + 1])))
                if b > a:
                    marks.append([a, b, key])
        return marks

    def _apply_marks(self, segs):
        """从存档把高亮还原到 Text 上"""
        for tag in HL_TAGS.values():
            self.text.tag_remove(tag, "1.0", "end")
        for item in (self.note.get("hl") or []):
            try:
                a, b = int(item[0]), int(item[1])
                key = item[2] if len(item) > 2 else "y"
            except (TypeError, ValueError, IndexError):
                continue
            tag = HL_TAGS.get(key)
            if not tag or b <= a:
                continue
            for tk1, tk2, o1, o2 in segs:
                s = max(a, o1)
                e = min(b, o2)
                if e <= s:
                    continue
                self.text.tag_add(tag, "1.0 + %d indices" % (tk1 + (s - o1)),
                                  "1.0 + %d indices" % (tk1 + (e - o1)))

    def _target_range(self):
        """当前要标亮的目标范围：优先正在选中的，其次右键时刻记下的"""
        rng = self.text.tag_ranges("sel")
        if rng:
            return (str(rng[0]), str(rng[1]))
        for attr in ("_hl_target", "_hl_sel"):
            s = getattr(self, attr, None)
            if s:
                return s
        return None

    def highlight_selection(self, key="y"):
        """给当前选中的文字刷上荧光笔颜色"""
        tag = HL_TAGS.get(key)
        if not tag:
            return
        rng = self._target_range()
        if not rng:
            self._flash_hint("先选中要标亮的文字，再右键高亮")
            return
        self.text.tag_add(tag, rng[0], rng[1])
        self.text.tag_remove("sel", "1.0", "end")   # 去掉选择，才能看清高亮效果
        try:
            self.text.update_idletasks()            # 立刻重绘，免得蓝色选区盖着黄色
        except tk.TclError:
            pass
        self._hl_sel = None
        self._hl_target = None
        self._on_text_change()

    def clear_highlight(self, only_selection=False):
        """取消高亮：默认清整张纸，only_selection=True 只清选中的那段"""
        rng = self._target_range() if only_selection else ()
        for tag in HL_TAGS.values():
            if rng:
                self.text.tag_remove(tag, rng[0], rng[1])
            else:
                self.text.tag_remove(tag, "1.0", "end")
        self._hl_target = None
        self._on_text_change()

    def _sync_hint(self):
        empty = (self.text.index("end-1c") == "1.0")
        if empty and not self.collapsed:
            self.hint.lift()
            self.hint.place(x=self.pad + int(2 * self.s), y=int(self.pad * 0.8) + 1)
        else:
            self.hint.place_forget()

    def _on_text_change(self, event=None):
        self._sync_hint()
        if self._save_job:
            try:
                self.after_cancel(self._save_job)
            except Exception:
                pass
        self._save_job = self.after(800, lambda: self.save(quiet=True))

    # ------------------------------------------------------------ 缩放
    def _px(self, pt):
        """磅值 -> 实际像素（跟着系统 DPI 走）"""
        return int(round(pt * 96.0 / 72.0 * self.s))

    def _apply_fonts(self):
        """按 zoom 重算字号：正文、提示、标题一起变，图片在同一轮 _load_text 里重排"""
        z = self.zoom
        px = max(7, self._px(self.font_pt * z))
        self.f_text = (self.family, -px)          # 负值 = 像素字号，缩放更细腻
        self.text.configure(font=self.f_text,
                            insertwidth=max(1, int(2 * self.s * z)),
                            spacing1=max(1, int(2 * self.s * z)),
                            spacing3=max(1, int(4 * self.s * z)))
        self.hint.configure(font=self.f_text)
        tpx = max(7, self._px((self.font_pt * 0.8 + 1.5) * z))
        self.f_title = (self.family, -tpx, "bold")
        self.lbl_title.configure(font=self.f_title)

    def set_font_size(self, pt):
        """只改文字大小：图片和窗口都不动"""
        pt = max(7.0, min(30.0, float(pt)))
        if abs(pt - self.font_pt) < 1e-3:
            return
        self.font_pt = pt
        self._apply_fonts()
        self.note["font"] = self.font_pt
        self.save(quiet=True)

    def apply_zoom(self, z, rebuild=True):
        """设定缩放系数；rebuild=True 时按新字号重建正文（图片跟着重排）"""
        z = max(0.4, min(4.0, float(z)))
        if abs(z - self.zoom) < 1e-3 and not rebuild:
            return
        self.zoom = z
        self._apply_fonts()
        if rebuild:
            content = self._serialize()
            self.update_idletasks()
            self._loading = True
            try:
                self._load_text(content)
            finally:
                self._loading = False
        self._sync_hint()
        self.save(quiet=True)

    def set_zoom(self, new):
        """菜单直接定档：窗口按同一比例缩放，再把内容一起缩放"""
        new = max(0.4, min(4.0, float(new)))
        ratio = new / self.zoom
        w = max(self.mins[0], int(self.winfo_width() * ratio))
        h = max(self.mins[1], int(self.winfo_height() * ratio))
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = min(max(self.winfo_x(), 0), max(0, sw - w))
        y = min(max(self.winfo_y(), 0), max(0, sh - h))
        self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.update_idletasks()
        self.apply_zoom(new)
        if not self.collapsed:
            self._expand_h = h

    # ------------------------------------------------------------ 图片
    def _img_room(self):
        """当前纸面能放下的图片最大宽度 / 高度（像素），跟着窗口大小实时变"""
        try:
            w = self.text.winfo_width()
        except Exception:
            w = 0
        if w <= 1:      # 还没布局：按存档里的宽度估算，别一上来就把图缩得过小
            w = int((self.note.get("w") or 320) * self.s * self.zoom)
        w = w - self.pad * 2 - int(10 * self.s)
        if w < int(60 * self.s):
            w = int(260 * self.s)
        try:
            h = self.text.winfo_height()
        except Exception:
            h = 0
        if h <= 1:
            h = int((self.note.get("h") or 340) * self.s * self.zoom)
        h = h - int(self.pad * 1.6)
        if h < int(60 * self.s):
            h = int(200 * self.s)
        return w, h

    def insert_image_dialog(self):
        """从磁盘选图片插入"""
        path = filedialog.askopenfilename(
            title="选择要插入的图片",
            filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff"),
                       ("所有文件", "*.*")])
        if not path:
            return
        self.insert_image_file(path)

    def insert_image_file(self, path):
        if not path or not os.path.exists(path):
            return
        if HAS_PIL:
            try:
                img = Image.open(path)
                img.load()
            except Exception as exc:
                messagebox.showerror("打不开这张图片", "%s\n\n%s" % (path, exc))
                return
            self._add_pil_image(img)
            return
        # 没有 Pillow：只能用 tkinter 原生支持的 PNG / GIF
        if os.path.splitext(path)[1].lower() not in TEXT2_EXTS:
            messagebox.showwarning(
                "格式不支持",
                "当前环境没有安装 Pillow，只能插入 PNG / GIF 图片。\n"
                "要让 JPG 等照片也能插入，请在命令行执行：\n\n"
                "    pip install pillow")
            return
        fname = "%s-%s%s" % (self.note["id"], uuid.uuid4().hex[:8],
                             os.path.splitext(path)[1].lower())
        dst = os.path.join(IMG_DIR, fname)
        try:
            with open(path, "rb") as src, open(dst, "wb") as out:
                out.write(src.read())
        except Exception as exc:
            messagebox.showerror("复制图片失败", str(exc))
            return
        self._embed_image(fname)
        self.save(quiet=True)

    def _add_pil_image(self, img):
        """把图片存进 images/ —— 存原始分辨率，显示时再按纸面缩放，
        这样把便利贴拉大时图片能跟着放大，不会糊成一团"""
        if img.width <= 0 or img.height <= 0:
            return
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        # 极端尺寸兜底：超过 6000 像素才压一下，避免内存和文件爆掉
        longest = max(img.size)
        if longest > 6000:
            r = 6000.0 / longest
            img = img.resize((max(1, int(img.width * r)), max(1, int(img.height * r))),
                             Image.LANCZOS)
        # 有透明通道就存 PNG；纯照片存 JPEG，体积小很多
        use_png = img.mode == "RGBA" and img.getchannel("A").getextrema()[0] < 250
        ext = ".png" if use_png else ".jpg"
        fname = "%s-%s%s" % (self.note["id"], uuid.uuid4().hex[:8], ext)
        dst = os.path.join(IMG_DIR, fname)
        try:
            os.makedirs(IMG_DIR, exist_ok=True)
            if use_png:
                img.save(dst, "PNG")
            else:
                img.convert("RGB").save(dst, "JPEG", quality=90, optimize=True)
        except Exception as exc:
            messagebox.showerror("保存图片失败", str(exc))
            return
        self._embed_image(fname)
        self.save(quiet=True)

    def _make_photo(self, fname, scale=1.0):
        """按 纸面宽度×scale 生成显示用图片：比纸面大就缩，比纸面小就放大"""
        path = os.path.join(IMG_DIR, fname)
        if not os.path.exists(path):
            return None
        room_w, room_h = self._img_room()
        max_w = max(32, int(room_w * scale))
        max_h = max(32, int(room_h * scale))
        try:
            if HAS_PIL:
                im = Image.open(path)
                # 比纸面小的时候按纸面尺寸放大（上限 6 倍，太小的小图会糊，但至少跟着窗口一起变）
                ratio = min(max_w / float(im.width), max_h / float(im.height))
                if ratio < 1.0 or 1.0 < ratio <= 6.0:
                    im = im.resize((max(1, int(im.width * ratio)),
                                    max(1, int(im.height * ratio))), Image.LANCZOS)
                return ImageTk.PhotoImage(im)
            photo = tk.PhotoImage(file=path)
            while photo.width() > max_w or photo.height() > max_h:
                w, h = photo.width(), photo.height()
                photo = photo.subsample(2, 2) if (w > max_w or h > max_h) else photo
                if photo.width() == w:      # 缩不动了，避免死循环
                    break
            return photo
        except Exception:
            return None

    def _embed_image(self, fname, at_end=False, trailing_newline=True, scale=1.0):
        """把 images/ 里的图片插到光标处（或末尾），保证它自己占一行"""
        photo = self._make_photo(fname, scale)
        if photo is None:
            return
        tkname = str(photo)
        self._photos[tkname] = photo          # 防被 GC 回收
        self._photo_files[tkname] = fname
        self._photo_scale[tkname] = scale

        idx = self.text.index("end-1c" if at_end else "insert")
        # 图片前不是换行就先补一个，让它单独起一行
        if idx != "1.0":
            prev = self.text.index(idx + " -1c")
            if self.text.get(prev, idx) != "\n":
                self.text.insert(idx, "\n")
                idx = self.text.index(idx + " + 1c")
        self.text.image_create(idx, image=photo,
                               padx=int(3 * self.s), pady=int(3 * self.s), align="center")
        if trailing_newline:
            self.text.insert(idx + " + 1c", "\n")
        self.text.mark_set("insert", self.text.index("end-1c"))
        self._sync_hint()

    # ---- 单独调某张图片的大小
    def _img_tkname_at(self, index="insert"):
        """光标处（或紧邻左边）是不是一张图片，是就返回它的 tk 名字"""
        try:
            name = self.text.image_cget(index, "image")
        except Exception:
            name = None
        if name and name in self._photo_files:
            return name
        return None

    def _img_index(self, tkname):
        for key, value, index in self.text.dump("1.0", "end-1c", image=True):
            if key == "image" and value == tkname:
                return index
        return None

    def cursor_image(self):
        """当前光标所在的图片：先看光标处，再看光标前一格"""
        tkname = self._img_tkname_at("insert")
        if tkname:
            return tkname
        try:
            return self._img_tkname_at("insert-1c")
        except Exception:
            return None

    def change_image_size(self, factor):
        """把光标处那张图片放大/缩小 factor 倍（文字和窗口都不动）"""
        tkname = self.cursor_image()
        if not tkname:
            messagebox.showinfo("调图片大小",
                                "请先用鼠标点一下要调的那张图片（把光标放到图片上），\n"
                                "再放大 / 缩小。也可以按住 Ctrl 在图片上滚鼠标滚轮。")
            return False
        idx = self._img_index(tkname)
        if not idx:
            return False
        fname = self._photo_files.get(tkname)
        if not fname:
            return False
        # 上限就是铺满纸面宽度：再大就会超出纸面被裁掉，没有意义
        new_scale = max(0.15, min(1.0, self._photo_scale.get(tkname, 1.0) * float(factor)))
        photo = self._make_photo(fname, new_scale)
        if photo is None:
            return False
        newname = str(photo)
        self._photos[newname] = photo
        self._photo_files[newname] = fname
        self._photo_scale[newname] = new_scale
        self.text.delete(idx)
        self.text.image_create(idx, image=photo,
                               padx=int(3 * self.s), pady=int(3 * self.s), align="center")
        self.text.mark_set("insert", self.text.index(idx + " + 1c"))
        # 旧图释放
        self._photos.pop(tkname, None)
        self._photo_files.pop(tkname, None)
        self._photo_scale.pop(tkname, None)
        self.lbl_title.configure(text="图片 %d%%" % int(round(new_scale * 100)))
        self.after(1200, lambda: self.lbl_title.configure(text=date_label()))
        self.save(quiet=True)
        return True

    def reset_image_size(self):
        """把光标处那张图恢复成铺满纸面宽度"""
        tkname = self.cursor_image()
        if not tkname:
            messagebox.showinfo("调图片大小", "请先点一下要调整的那张图片。")
            return False
        cur = self._photo_scale.get(tkname, 1.0)
        return self.change_image_size(1.0 / cur) if cur else False

    def _on_ctrl_wheel(self, event):
        """Ctrl + 滚轮：图片上滚就放大，往下滚就缩小"""
        try:
            idx = self.text.index("@%d,%d" % (event.x, event.y))
        except Exception:
            return "break"
        name = self._img_tkname_at(idx)
        if not name:
            return "break"          # 不在图片上就不处理，避免误缩放
        self.change_image_size(1.12 if event.delta > 0 else 1.0 / 1.12)
        return "break"

    # ---- 双击图片预览
    def _on_double_click(self, event):
        """双击纸面上的图片 → 打开预览窗口；双击文字照常选词"""
        try:
            idx = self.text.index("@%d,%d" % (event.x, event.y))
        except Exception:
            return None
        name = self._img_tkname_at(idx)
        if not name:
            return None
        self.preview_image(self._photo_files.get(name))
        return "break"

    def preview_cursor_image(self):
        """菜单入口：预览光标所在的那张图片"""
        name = self.cursor_image()
        if not name:
            messagebox.showinfo("预览图片",
                                "请先把光标点到要看的图片上（或者直接双击图片）。")
            return
        self.preview_image(self._photo_files.get(name))

    def preview_image(self, fname):
        """独立的预览窗口：滚轮缩放、拖动平移、双击复原、Esc 关闭"""
        path = os.path.join(IMG_DIR, fname or "")
        if not fname or not os.path.exists(path):
            messagebox.showinfo("预览图片", "这张图片的文件已经不在了。")
            return
        old = getattr(self, "_preview", None)
        if old is not None:
            try:
                old.destroy()
            except Exception:
                pass
            self._preview = None

        # ---- 读原图
        src = None
        if HAS_PIL:
            try:
                src = Image.open(path)
                src.load()
            except Exception as exc:
                messagebox.showerror("打不开图片", "%s\n\n%s" % (path, exc))
                return
            iw, ih = src.size
        else:
            try:
                probe = tk.PhotoImage(file=path)
            except Exception as exc:
                messagebox.showerror("打不开图片", "%s\n\n%s" % (path, exc))
                return
            iw, ih = probe.width(), probe.height()

        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        fit = min(sw * 0.8 / float(iw), sh * 0.78 / float(ih), 1.0)
        cw, ch = max(80, int(iw * fit)), max(60, int(ih * fit))

        win = tk.Toplevel(self)
        self._preview = win
        win.title("图片预览  %d × %d 像素" % (iw, ih))
        win.configure(bg=PREVIEW_BG)
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass

        canvas = tk.Canvas(win, width=cw, height=ch, bg=PREVIEW_BG,
                           highlightthickness=0, cursor="hand2")
        canvas.pack(side="top", fill="both", expand=True)
        tk.Label(win, text="滚轮缩放 · 拖动平移 · 双击复原 · Esc 关闭",
                 bg=PREVIEW_BG, fg="#8d919b",
                 font=(self.family, 8), pady=4).pack(side="bottom", fill="x")
        win.geometry("%dx%d+%d+%d" % (cw, ch + 28,
                                     max(0, (sw - cw) // 2),
                                     max(0, (sh - ch - 28) // 2)))

        st = {"zoom": 1.0, "photo": None, "item": None, "ox": 0, "oy": 0, "drag": None}

        def render():
            w = max(8, int(cw * st["zoom"]))
            h = max(8, int(ch * st["zoom"]))
            if HAS_PIL:
                st["photo"] = ImageTk.PhotoImage(src.resize((w, h), Image.LANCZOS))
            else:
                # 没有 Pillow：只能按整数倍抽点缩小
                base = tk.PhotoImage(file=path)
                k = 1
                while base.width() / k > w and k < 8:
                    k += 1
                st["photo"] = base.subsample(k, k) if k > 1 else base
            canvas.delete("img")
            st["item"] = canvas.create_image(cw // 2 + st["ox"], ch // 2 + st["oy"],
                                             image=st["photo"], anchor="center", tags="img")
            win.title("图片预览  %d × %d 像素   %d%%" % (iw, ih, int(round(st["zoom"] * 100))))

        def on_wheel(event):
            z = st["zoom"] * (1.18 if event.delta > 0 else 1.0 / 1.18)
            z = max(0.25, min(4.0, z))
            if abs(z - st["zoom"]) < 1e-3:
                return "break"
            st["zoom"] = z
            if z <= 1.0:                 # 缩回一整张时归位
                st["ox"] = st["oy"] = 0
            render()
            return "break"

        def on_press(event):
            st["drag"] = (event.x, event.y, st["ox"], st["oy"])
            canvas.configure(cursor="fleur")

        def on_move(event):
            if not st["drag"] or not st["item"]:
                return
            x0, y0, ox, oy = st["drag"]
            st["ox"], st["oy"] = ox + (event.x - x0), oy + (event.y - y0)
            canvas.coords(st["item"], cw // 2 + st["ox"], ch // 2 + st["oy"])

        def on_release(event):
            st["drag"] = None
            canvas.configure(cursor="hand2")

        def on_dbl(event):
            st["zoom"], st["ox"], st["oy"] = 1.0, 0, 0
            render()

        canvas.bind("<MouseWheel>", on_wheel)
        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_move)
        canvas.bind("<ButtonRelease-1>", on_release)
        canvas.bind("<Double-Button-1>", on_dbl)
        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<Destroy>", lambda e: setattr(self, "_preview", None)
                 if e.widget is win else None)
        win.protocol("WM_DELETE_WINDOW", win.destroy)

        render()
        win.after(80, win.focus_force)


    def _paste_image(self):
        """剪贴板里是图片就粘贴进来，返回是否处理了"""
        if not HAS_PIL:
            return False
        try:
            cb = ImageGrab.grabclipboard()
        except Exception:
            return False
        if isinstance(cb, Image.Image):
            self._add_pil_image(cb)
            return True
        if isinstance(cb, list):
            for item in cb:
                if isinstance(item, str) and item.lower().endswith(IMAGE_EXTS):
                    self.insert_image_file(item)
                    return True
        return False

    def _on_paste(self, event=None):
        if self._paste_image():
            return "break"
        try:
            data = self.clipboard_get()
        except Exception:
            data = ""
        if data:
            self.text.insert("insert", data)
        self._on_text_change()
        return "break"

    def _paste_from_menu(self):
        if self._paste_image():
            return
        # 剪贴板里是文件路径文字（比如从资源管理器复制图片）：直接当图片插
        try:
            txt = self.clipboard_get().strip().strip('"')
        except Exception:
            txt = ""
        if txt and os.path.exists(txt) and txt.lower().endswith(IMAGE_EXTS):
            self.insert_image_file(txt)
            return
        if not HAS_PIL:
            messagebox.showinfo("粘贴图片",
                                "当前环境没有安装 Pillow，无法从剪贴板读取图片。\n"
                                "可先装：pip install pillow")
        else:
            messagebox.showinfo("粘贴图片",
                                "剪贴板里没有图片。\n请先截图或复制一张图片，再点这里；"
                                "也可以用 Ctrl+I 从文件夹选图片。")

    # ------------------------------------------------------------ 保存
    def save(self, quiet=False):
        if self._loading:
            return
        self._save_job = None
        try:
            content, segs = self._serialize_map()
            self.note["text"] = content
            marks = self._marks_from_tags(segs)
            if marks:
                self.note["hl"] = marks
            else:
                self.note.pop("hl", None)
            self.note["x"], self.note["y"] = self.winfo_x(), self.winfo_y()
            if not self.collapsed:
                self.note["w"] = int(self.winfo_width() / self.s)
                self.note["h"] = int(self.winfo_height() / self.s)
            self.note["collapsed"] = self.collapsed
            self.note["zoom"] = round(self.zoom, 3)
            self.note["font"] = round(self.font_pt, 1)
        except Exception:
            return
        # 重新读取再合并，尽量减少多张便利贴同时写入时的覆盖
        try:
            self._backup_store()
            disk = load_store(self.store_path)
            merged = {n["id"]: n for n in disk["notes"] if n.get("id")}
            merged[self.note["id"]] = self.note
            disk["notes"] = list(merged.values())
            save_store(self.store_path, disk)
        except Exception:
            pass
        if not quiet:
            self._flash_saved()

    def _backup_store(self):
        """保存前先把磁盘上的旧存档复制进 backups/，误删内容可以回退到几分钟前"""
        import time as _t
        try:
            if not os.path.exists(self.store_path):
                return
            now = _t.time()
            if now - getattr(self, "_last_backup_at", 0) < BACKUP_EVERY:
                return
            cur = load_store(self.store_path)
            sig = json.dumps(cur, ensure_ascii=False, sort_keys=True)
            if sig == getattr(self, "_last_backup_sig", None):
                return
            os.makedirs(BACKUP_DIR, exist_ok=True)
            bdir = os.path.join(os.path.dirname(os.path.abspath(self.store_path)), "backups")
            os.makedirs(bdir, exist_ok=True)
            dst = os.path.join(bdir,
                               "notes-%s.json" % _t.strftime("%Y%m%d-%H%M%S",
                                                             _t.localtime(now)))
            with open(dst, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(cur, ensure_ascii=False, indent=2))
            self._last_backup_at = now
            self._last_backup_sig = sig
            olds = sorted(f for f in os.listdir(bdir) if f.startswith("notes-"))
            while len(olds) > BACKUP_KEEP:
                try:
                    os.remove(os.path.join(bdir, olds.pop(0)))
                except Exception:
                    break
        except Exception:
            pass

    def _flash_saved(self):
        self.lbl_title.configure(text=date_label() + "  · 已保存")
        self.after(1200, lambda: self.lbl_title.configure(text=date_label()))

    # ------------------------------------------------------------ 交互
    def _bind_events(self):
        # 拖动
        for w in (self.bar, self.lbl_title):
            w.bind("<ButtonPress-1>", self._drag_press)
            w.bind("<B1-Motion>", self._drag_motion)
            w.bind("<ButtonRelease-1>", self._drag_release)
        self.bar.bind("<Double-Button-1>", lambda e: self.set_collapsed(not self.collapsed))

        # 缩放
        self.grip.bind("<ButtonPress-1>", self._grip_press)
        self.grip.bind("<B1-Motion>", self._grip_motion)
        self.grip.bind("<ButtonRelease-1>", self._grip_release)

        # 按钮
        self.btn_close.bind("<Button-1>", lambda e: self.on_close())
        self.btn_fold.bind("<Button-1>", lambda e: self.set_collapsed(not self.collapsed))
        self._hover(self.btn_fold)
        self._hover(self.btn_close)
        self.grip.bind("<Enter>", lambda e: self.grip.configure(
            bg=THEMES[self.note["color"]][0]))
        self.lbl_title.bind("<Double-Button-1>", lambda e: self.set_collapsed(not self.collapsed))

        # 内容变化
        self.text.bind("<KeyRelease>", self._on_text_change)
        self.text.bind("<Double-Button-1>", self._on_double_click)   # 双击图片 = 预览
        self.text.bind("<<Paste>>", self._on_paste)     # 剪贴板是图片就直接插图
        self.text.bind("<<Cut>>", lambda e: self.after(10, self._on_text_change))
        self.text.bind("<FocusIn>", lambda e: self.hint.place_forget())
        self.hint.bind("<Button-1>", lambda e: self.text.focus_set())

        # 右键菜单
        for w in (self.bar, self.lbl_title, self.text, self.hint):
            w.bind("<Button-3>", self._popup)
        self.text.bind("<Button-3>", self._on_text_right)

        # 快捷键
        self.bind("<Control-s>", lambda e: self.save())
        self.bind("<Control-n>", lambda e: self.spawn_note())
        self.bind("<Control-q>", lambda e: self.on_close())
        self.bind("<Control-i>", lambda e: self.insert_image_dialog())
        self.bind("<Control-equal>", lambda e: self.set_font_size(self.font_pt + 1))
        self.bind("<Control-plus>", lambda e: self.set_font_size(self.font_pt + 1))
        self.bind("<Control-minus>", lambda e: self.set_font_size(self.font_pt - 1))
        self.text.bind("<Control-MouseWheel>", self._on_ctrl_wheel)
        self.bind("<Control-h>", lambda e: self.highlight_selection("y"))
        self.bind("<Control-H>", lambda e: self.highlight_selection("y"))

        # 撤销 / 重做：误删内容按 Ctrl+Z 就能回来
        self.text.bind("<Control-z>", lambda e: self._undo())
        self.text.bind("<Control-Z>", lambda e: self._undo())
        self.text.bind("<Control-y>", lambda e: self._redo())
        self.text.bind("<Control-Y>", lambda e: self._redo())

        self.bind("<Configure>", self._on_configure)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _undo(self):
        try:
            self.text.edit_undo()
        except tk.TclError:
            self._flash_hint("没有可撤销的操作")
            return "break"
        self._on_text_change()
        return "break"

    def _redo(self):
        try:
            self.text.edit_redo()
        except tk.TclError:
            self._flash_hint("没有可重做的操作")
            return "break"
        self._on_text_change()
        return "break"

    def _flash_hint(self, msg):
        self.lbl_title.configure(text=msg)
        self.after(1200, lambda: self.lbl_title.configure(text=date_label()))

    def _hover(self, widget):
        normal = THEMES[self.note["color"]][1]
        hover = darken(normal, 0.18)
        widget.bind("<Enter>", lambda e: widget.configure(bg=hover))
        widget.bind("<Leave>", lambda e: widget.configure(bg=normal))

    def _drag_press(self, event):
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _drag_motion(self, event):
        if not self._drag:
            return
        dx, dy = self._drag
        self.geometry("+%d+%d" % (event.x_root - dx, event.y_root - dy))

    def _drag_release(self, event):
        self._drag = None
        self.save(quiet=True)

    def _grip_press(self, event):
        self._rs = (event.x_root, event.y_root, self.winfo_width(), self.winfo_height(),
                    self.zoom)

    def _grip_motion(self, event):
        if not self._rs:
            return
        x0, y0, w0, h0, z0 = self._rs
        dx, dy = event.x_root - x0, event.y_root - y0
        if event.state & 0x0001:              # 按住 Shift：自由改宽高（内容按宽度缩放）
            w = max(self.mins[0], w0 + dx)
            h = max(self.mins[1], h0 + dy)
            factor = w / float(w0)
        else:                                 # 默认：整张贴纸等比缩放，宽高比不变
            fx, fy = (w0 + dx) / float(w0), (h0 + dy) / float(h0)
            factor = max(fx, fy)
            factor = max(0.4 / z0, min(4.0 / z0, factor))   # 缩放系数不越界
            w = max(self.mins[0], int(w0 * factor))
            h = max(self.mins[1], int(h0 * factor))
        self.geometry("%dx%d" % (w, h))
        # 拖动过程中先在标题上给出比例反馈，松手再重排内容
        self.lbl_title.configure(text="缩放 %d%%" % int(round(self.zoom * (w / float(w0)) * 100)))

    def _grip_release(self, event):
        if not self._rs:
            return
        x0, y0, w0, h0, z0 = self._rs
        self._rs = None
        w = self.winfo_width()
        self.lbl_title.configure(text=date_label())
        if not self.collapsed:
            self._expand_h = self.winfo_height()
        self.update_idletasks()
        self.apply_zoom(z0 * (w / float(w0)))     # 字号 + 图片一起等比缩放

    def set_collapsed(self, flag):
        if flag == self.collapsed:
            return
        if flag:
            self._expand_h = max(self.mins[1], self.winfo_height())
            self.text.pack_forget()
            self.hint.place_forget()
            self.grip.place_forget()
            self.collapsed = True
            self.update_idletasks()
            self.geometry("%dx%d" % (self.winfo_width(), self.bar.winfo_height()))
        else:
            self.collapsed = False
            self.text.pack(side="top", fill="both", expand=True)
            self.grip.place(relx=1.0, rely=1.0, anchor="se")
            self._sync_hint()
            self.geometry("%dx%d" % (self.winfo_width(), self._expand_h))
            self.update_idletasks()
        # 几何真的生效之后再落盘，避免把收起/展开中间的临时尺寸存进去
        self.save(quiet=True)

    # ------------------------------------------------------------ 菜单
    def _on_text_right(self, event):
        """在纸面上右键：先记住选区（右键可能把选择冲掉），再弹菜单"""
        self._hl_sel = None
        try:
            idx = self.text.index("@%d,%d" % (event.x, event.y))
            rng = self.text.tag_ranges("sel")
            if rng and self.text.compare(rng[0], "<=", idx) \
                    and self.text.compare(idx, "<", rng[1]):
                self._hl_sel = (str(rng[0]), str(rng[1]))
        except tk.TclError:
            pass
        self._popup(event)
        return "break"

    def _popup(self, event):
        m = tk.Menu(self, tearoff=0, font=(self.family, 9))

        cm = tk.Menu(m, tearoff=0, font=(self.family, 9))
        for name in THEMES:
            cm.add_command(label=("● " if name == self.note["color"] else "○ ") + name,
                           command=lambda n=name: self._set_color(n))
        m.add_cascade(label="配色", menu=cm)

        am = tk.Menu(m, tearoff=0, font=(self.family, 9))
        cur = int(round(float(self.note.get("alpha", 0.95)) * 100))
        for a in ALPHAS:
            v = int(a.rstrip("%"))
            am.add_command(label=("[√] " if v == cur else "[  ] ") + a,
                           command=lambda x=v: self._set_alpha(x))
        m.add_cascade(label="透明度", menu=am)

        zm = tk.Menu(m, tearoff=0, font=(self.family, 9))
        curz = int(round(self.zoom * 100))
        for p in (60, 80, 100, 120, 150, 200):
            zm.add_command(label=("[√] " if abs(curz - p) <= 2 else "[  ] ") + "%d%%" % p,
                           command=lambda v=p: self.set_zoom(v / 100.0))
        m.add_cascade(label="缩放", menu=zm)

        # 文字高亮（荧光笔）：先选中文字，再从这里点颜色
        if event.widget is not self.text:
            self._hl_sel = None
        rng = self._target_range()
        self._hl_target = rng          # 菜单弹出时把目标定死，点菜单项时就不会丢
        sel = bool(rng)
        hm = tk.Menu(m, tearoff=0, font=(self.family, 9))
        for key, (name, _color) in HL_COLORS.items():
            hm.add_command(label="%s荧光笔" % name,
                           state=("normal" if sel else "disabled"),
                           command=lambda k=key: self.highlight_selection(k))
        hm.add_separator()
        hm.add_command(label="取消选中的高亮",
                       state=("normal" if sel else "disabled"),
                       command=lambda: self.clear_highlight(only_selection=True))
        hm.add_command(label="清除全部高亮", command=self.clear_highlight)
        m.add_cascade(label=("高亮选中文字" if sel else "高亮文字（先选中）"), menu=hm)
        if sel:
            m.add_command(label="用黄色高亮选中的文字  Ctrl+H",
                          command=lambda: self.highlight_selection("y"))

        fm = tk.Menu(m, tearoff=0, font=(self.family, 9))
        fm.add_command(label="小一点  Ctrl+-", command=lambda: self.set_font_size(self.font_pt - 1))
        fm.add_command(label="大一点  Ctrl+=", command=lambda: self.set_font_size(self.font_pt + 1))
        fm.add_separator()
        cur_f = int(round(self.font_pt))
        for p in (8, 9, 10, 11, 12, 14, 16, 18, 20, 24):
            fm.add_command(label=("[√] " if abs(cur_f - p) <= 0 else "[  ] ") + "%d 磅" % p,
                           command=lambda v=p: self.set_font_size(v))
        m.add_cascade(label="文字大小", menu=fm)

        pm = tk.Menu(m, tearoff=0, font=(self.family, 9))
        pm.add_command(label="预览图片（双击图片）", command=self.preview_cursor_image)
        pm.add_separator()
        pm.add_command(label="图片放大 12%", command=lambda: self.change_image_size(1.12))
        pm.add_command(label="图片缩小 12%", command=lambda: self.change_image_size(1.0 / 1.12))
        pm.add_command(label="铺满纸面宽度", command=self.reset_image_size)
        m.add_cascade(label="图片大小（Ctrl+滚轮）", menu=pm)

        m.add_separator()
        m.add_command(label=("取消置顶" if self.note.get("topmost", True) else "始终置顶"),
                      command=self._toggle_topmost)
        m.add_command(label=("展开" if self.collapsed else "收起"),
                      command=lambda: self.set_collapsed(not self.collapsed))
        m.add_command(label="插入时间  Ctrl+T", command=self._insert_time)
        m.add_separator()
        m.add_command(label="插入图片…  Ctrl+I", command=self.insert_image_dialog)
        m.add_command(label="粘贴剪贴板图片  Ctrl+V", command=self._paste_from_menu)
        m.add_separator()
        m.add_command(label="新建另一张便利贴  Ctrl+N", command=self.spawn_note)
        m.add_command(label="打开全部便利贴", command=self.open_all)
        m.add_command(label=("关闭开机自启" if self._autostart_on() else "开机自动启动"),
                      command=self._toggle_autostart)
        m.add_separator()
        m.add_command(label="保存  Ctrl+S", command=lambda: self.save())
        m.add_command(label="清空这张便利贴", command=self._clear_text)
        m.add_command(label="删除这张便利贴", command=self.delete_note)
        m.add_command(label="退出", command=self.on_close)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def _set_color(self, name):
        self._apply_theme(name)
        self.save(quiet=True)

    def _set_alpha(self, percent):
        self.note["alpha"] = percent / 100.0
        try:
            self.attributes("-alpha", percent / 100.0)
        except Exception:
            pass
        self.save(quiet=True)

    def _toggle_topmost(self):
        top = not self.note.get("topmost", True)
        self.note["topmost"] = top
        try:
            self.attributes("-topmost", top)
        except Exception:
            pass
        self.save(quiet=True)

    def _insert_time(self):
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M  ")
        self.text.insert("insert", stamp)
        self._on_text_change()
        self.text.focus_set()

    def _clear_text(self):
        if messagebox.askyesno("清空", "确定清空这张便利贴的全部内容？"):
            self.text.delete("1.0", "end")
            self._on_text_change()
            self.save()

    # ------------------------------------------------------------ 多张 / 开机自启
    def spawn_note(self):
        self.save(quiet=True)
        try:
            subprocess.Popen([sys.executable, SCRIPT_PATH, "--new", "--store", self.store_path],
                             creationflags=0x00000008 if sys.platform == "win32" else 0)
        except Exception as exc:
            messagebox.showerror("新建失败", str(exc))

    def open_all(self):
        self.save(quiet=True)
        try:
            ids = [n["id"] for n in load_store(self.store_path)["notes"]]
            for nid in ids:
                subprocess.Popen([sys.executable, SCRIPT_PATH, "--id", nid,
                                  "--store", self.store_path],
                                 creationflags=0x00000008 if sys.platform == "win32" else 0)
        except Exception as exc:
            messagebox.showerror("打开失败", str(exc))

    def _autostart_on(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, RUN_VALUE)
            return True
        except Exception:
            return False

    def _toggle_autostart(self):
        try:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                if self._autostart_on():
                    try:
                        winreg.DeleteValue(k, RUN_VALUE)
                    except Exception:
                        pass
                else:
                    winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ,
                                      '"%s" "%s"' % (sys.executable, SCRIPT_PATH))
        except Exception as exc:
            messagebox.showerror("设置失败", str(exc))

    # ------------------------------------------------------------ 关闭
    def delete_note(self):
        if not messagebox.askyesno("删除", "确定删除这张便利贴？删除后内容不可恢复。"):
            return
        try:
            disk = load_store(self.store_path)
            disk["notes"] = [n for n in disk["notes"] if n.get("id") != self.note["id"]]
            save_store(self.store_path, disk)
        except Exception:
            pass
        self.note["id"] = None
        self.destroy()

    def destroy(self):
        """关窗前先取消排队中的重排任务，避免销毁后回调报错"""
        job = getattr(self, "_reflow_job", None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass
            self._reflow_job = None
        tk.Tk.destroy(self)

    def on_close(self):
        self.save(quiet=True)
        self.destroy()

    def _finish_selftest(self):
        self.save(quiet=True)
        print("SELFTEST OK geometry=%sx%s text_len=%d" % (
            self.winfo_width(), self.winfo_height(),
            len(self.text.get("1.0", "end-1c"))))
        self.destroy()


# ---------------------------------------------------------------- 入口
USAGE = """%s %s —— 桌面悬浮便利贴

用法:
  python sticky_note.py [选项]

选项:
  --new           新建一张便利贴（忽略已保存的内容）
  --id ID         指定要打开 / 新建的便利贴 id
  --store 路径     使用指定的存档文件（默认与本程序同目录的 notes.json）
  --selftest      自检模式：建窗、存盘、打印窗口尺寸后自动退出
  -h, --help      显示本帮助
  -v, --version   显示版本号
""" % (APP_NAME, VERSION)


def main():
    args = sys.argv[1:]
    note_id = None
    is_new = False
    store_path = DEFAULT_STORE
    selftest = False
    unknown = []

    i = 0
    while i < len(args):
        a = args[i]
        if a == "--new":
            is_new = True
        elif a == "--id" and i + 1 < len(args):
            note_id = args[i + 1]
            i += 1
        elif a == "--store" and i + 1 < len(args):
            store_path = args[i + 1]
            i += 1
        elif a == "--selftest":
            selftest = True
        elif a in ("-h", "--help"):
            print(USAGE)
            return
        elif a in ("-v", "--version"):
            print("%s %s" % (APP_NAME, VERSION))
            return
        else:
            unknown.append(a)
        i += 1

    if unknown:
        sys.stderr.write("忽略无法识别的参数: %s\n\n%s" % (" ".join(unknown), USAGE))

    enable_dpi_aware()
    app = StickyNote(note_id=note_id, is_new=is_new, store_path=store_path,
                     selftest=selftest)
    app.mainloop()


if __name__ == "__main__":
    main()
