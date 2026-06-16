#!/usr/bin/env python3
import math
import subprocess
import tkinter as tk

DEFAULT_WORK_MINUTES = 25
DEFAULT_BREAK_MINUTES = 5
DEFAULT_LONG_BREAK_MINUTES = 15
LONG_BREAK_EVERY = 4

WORK_ACCENT = "#FF7E67"
BREAK_ACCENT = "#5FB49C"
LONG_BREAK_ACCENT = "#6C7BC9"
HIGHLIGHT = "#FFD56B"
CARD_BG = "#FFFFFF"
TRACK_BG = "#ECEFF1"
TEXT_DARK = "#34495E"
TEXT_MUTED = "#95A5A6"

W, H = 320, 380
HEADER_H = 46
CARD = (10, HEADER_H, W - 10, H - 10)


def tint(hex_color, amount):
    hex_color = hex_color.lstrip("#")
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    r = int(r + (255 - r) * amount)
    g = int(g + (255 - g) * amount)
    b = int(b + (255 - b) * amount)
    return f"#{r:02x}{g:02x}{b:02x}"


def rounded_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    steps = 8
    points = []
    corners = [
        (x2 - radius, y1 + radius, -90, 0),
        (x2 - radius, y2 - radius, 0, 90),
        (x1 + radius, y2 - radius, 90, 180),
        (x1 + radius, y1 + radius, 180, 270),
    ]
    for cx, cy, start, end in corners:
        span = end - start
        for i in range(steps + 1):
            angle = math.radians(start + span * i / steps)
            points.append(cx + radius * math.cos(angle))
            points.append(cy + radius * math.sin(angle))
    return canvas.create_polygon(points, smooth=False, **kwargs)


class PomodoroWidget(tk.Tk):
    def __init__(self):
        super().__init__()

        self.work_minutes = DEFAULT_WORK_MINUTES
        self.break_minutes = DEFAULT_BREAK_MINUTES
        self.long_break_minutes = DEFAULT_LONG_BREAK_MINUTES

        self.is_work_mode = True
        self.remaining = self.work_minutes * 60
        self.total = self.remaining
        self.running = False
        self.cycle_count = 0
        self.after_id = None
        self.accent = WORK_ACCENT
        self.fill_item = None

        self.title("番茄钟")
        try:
            self.tk.call("::tk::unsupported::MacWindowStyle", "style", self._w, "utility", "closeBox")
        except tk.TclError:
            self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.geometry(f"{W}x{H}+40+40")
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self.canvas = tk.Canvas(self, width=W, height=H, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

        # 拖动（仅header区域）
        self.canvas.bind("<ButtonPress-1>", self._maybe_start_move)
        self.canvas.bind("<B1-Motion>", self._maybe_do_move)

        self._build_static_items()
        self._update_display()

    # ---------- 静态布局 ----------
    def _build_static_items(self):
        c = self.canvas

        # 标题
        self.title_text = c.create_text(W / 2, HEADER_H / 2, text="🍅  番茄钟", anchor="center",
                                          fill="white", font=("Helvetica Neue", 13, "bold"))

        # 卡片
        self.card_rect = rounded_rect(c, *CARD, 22, fill=CARD_BG, outline="")

        # 时间 + 模式
        self.time_text = c.create_text(W / 2, 108, text="", font=("Helvetica Neue", 52, "bold"))
        self.mode_text = c.create_text(W / 2, 152, text="", fill=TEXT_MUTED,
                                        font=("Helvetica Neue", 13))

        # 进度条
        self.track_rect = rounded_rect(c, 30, 172, 290, 184, 6, fill=TRACK_BG, outline="")

        # 主按钮区
        self.toggle_rect, self.toggle_text = self._make_button(30, 204, 106, 242, "开始",
                                                                  font=("Helvetica Neue", 13, "bold"))
        self.reset_rect, self.reset_text = self._make_button(114, 204, 198, 242, "重置")
        self.skip_rect, self.skip_text = self._make_button(206, 204, 290, 242, "跳过")
        self.toggle_rect_tags = (self.toggle_rect, self.toggle_text)

        c.tag_bind(self.toggle_rect, "<Button-1>", lambda e: self.toggle())
        c.tag_bind(self.toggle_text, "<Button-1>", lambda e: self.toggle())
        c.tag_bind(self.reset_rect, "<Button-1>", lambda e: self.reset())
        c.tag_bind(self.reset_text, "<Button-1>", lambda e: self.reset())
        c.tag_bind(self.skip_rect, "<Button-1>", lambda e: self.skip())
        c.tag_bind(self.skip_text, "<Button-1>", lambda e: self.skip())

        # 时长设置
        c.create_text(30, 272, text="专注", anchor="w", fill=TEXT_DARK,
                       font=("Helvetica Neue", 12))
        self.work_minus = self._make_circle(76, 272, lambda: self.adjust_work(-1), "–")
        self.work_value = c.create_text(108, 272, text="", fill=TEXT_DARK,
                                         font=("Helvetica Neue", 12, "bold"))
        self.work_plus = self._make_circle(140, 272, lambda: self.adjust_work(1), "+")

        c.create_text(162, 272, text="休息", anchor="w", fill=TEXT_DARK,
                       font=("Helvetica Neue", 12))
        self.break_minus = self._make_circle(212, 272, lambda: self.adjust_break(-1), "–")
        self.break_value = c.create_text(244, 272, text="", fill=TEXT_DARK,
                                          font=("Helvetica Neue", 12, "bold"))
        self.break_plus = self._make_circle(276, 272, lambda: self.adjust_break(1), "+")

        # 番茄数徽章
        self.badge_rect = rounded_rect(c, 60, 310, 260, 348, 19, fill=HIGHLIGHT, outline="")
        self.badge_text = c.create_text(160, 329, text="", fill=TEXT_DARK,
                                         font=("Helvetica Neue", 12, "bold"))

    def _make_button(self, x1, y1, x2, y2, label, font=("Helvetica Neue", 12)):
        rect = rounded_rect(self.canvas, x1, y1, x2, y2, 12, fill=TRACK_BG, outline="")
        text = self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=label,
                                        fill=TEXT_DARK, font=font)
        return rect, text

    def _make_circle(self, cx, cy, command, label):
        c = self.canvas
        rect = c.create_oval(cx - 14, cy - 14, cx + 14, cy + 14, fill=TRACK_BG, outline="")
        text = c.create_text(cx, cy, text=label, fill=TEXT_DARK,
                              font=("Helvetica Neue", 13, "bold"))
        c.tag_bind(rect, "<Button-1>", lambda e: command())
        c.tag_bind(text, "<Button-1>", lambda e: command())
        return rect, text

    # ---------- 拖动 ----------
    def _maybe_start_move(self, event):
        if event.y <= HEADER_H:
            self._drag_x = event.x_root - self.winfo_x()
            self._drag_y = event.y_root - self.winfo_y()
            self._dragging = True
        else:
            self._dragging = False

    def _maybe_do_move(self, event):
        if getattr(self, "_dragging", False):
            self.geometry(f"+{event.x_root - self._drag_x}+{event.y_root - self._drag_y}")

    # ---------- 数值调整 ----------
    def adjust_work(self, step):
        self.work_minutes = max(5, self.work_minutes + 5 * step)
        if self.is_work_mode and not self.running:
            self.remaining = self.work_minutes * 60
            self.total = self.remaining
        self._update_display()

    def adjust_break(self, step):
        self.break_minutes = max(1, self.break_minutes + step)
        if not self.is_work_mode and not self.running:
            self.remaining = self.break_minutes * 60
            self.total = self.remaining
        self._update_display()

    # ---------- 显示更新 ----------
    def _update_display(self):
        c = self.canvas
        mins, secs = divmod(self.remaining, 60)
        c.itemconfig(self.time_text, text=f"{mins:02d}:{secs:02d}", fill=self.accent)

        if self.is_work_mode:
            mode_text = "专注时间"
        elif self.total == self.long_break_minutes * 60:
            mode_text = "长休息时间"
        else:
            mode_text = "休息时间"
        c.itemconfig(self.mode_text, text=mode_text)

        # 背景色（窗口外圈 = header 区域颜色）
        c.configure(bg=self.accent)
        c.itemconfig(self.title_text, fill="white")

        # 主按钮
        c.itemconfig(self.toggle_rect, fill=self.accent)
        c.itemconfig(self.toggle_text, fill="white", text="暂停" if self.running else "开始")

        # 次按钮 / 步进器 用浅色调
        secondary_fill = tint(self.accent, 0.88)
        for rect in (self.reset_rect, self.skip_rect,
                     self.work_minus[0], self.work_plus[0],
                     self.break_minus[0], self.break_plus[0]):
            c.itemconfig(rect, fill=secondary_fill)
        for text in (self.reset_text, self.skip_text,
                      self.work_minus[1], self.work_plus[1],
                      self.break_minus[1], self.break_plus[1]):
            c.itemconfig(text, fill=self.accent)

        # 进度条
        if self.fill_item is not None:
            c.delete(self.fill_item)
            self.fill_item = None
        progress = 0 if self.total == 0 else (self.total - self.remaining) / self.total
        fill_width = max(12, 260 * progress)
        if progress > 0:
            self.fill_item = rounded_rect(c, 30, 172, 30 + fill_width, 184, 6,
                                           fill=self.accent, outline="")
            c.tag_lower(self.fill_item, self.track_rect)
            c.tag_raise(self.fill_item, self.track_rect)

        c.itemconfig(self.work_value, text=f"{self.work_minutes} 分")
        c.itemconfig(self.break_value, text=f"{self.break_minutes} 分")
        c.itemconfig(self.badge_text, text=f"🍅 已完成 {self.cycle_count} 个番茄")

    # ---------- 控制逻辑 ----------
    def toggle(self):
        self.running = not self.running
        if self.running:
            self._tick()
        else:
            if self.after_id is not None:
                self.after_cancel(self.after_id)
                self.after_id = None
        self._update_display()

    def reset(self):
        self.running = False
        if self.after_id is not None:
            self.after_cancel(self.after_id)
            self.after_id = None
        self.is_work_mode = True
        self.accent = WORK_ACCENT
        self.remaining = self.work_minutes * 60
        self.total = self.remaining
        self._update_display()

    def skip(self):
        self._switch_mode()
        self._update_display()

    def _tick(self):
        if self.remaining > 0:
            self.remaining -= 1
            self._update_display()
            self.after_id = self.after(1000, self._tick)
        else:
            self._switch_mode()
            self._notify()
            self._update_display()
            self.after_id = self.after(1000, self._tick)

    def _switch_mode(self):
        if self.is_work_mode:
            self.cycle_count += 1
            if self.cycle_count % LONG_BREAK_EVERY == 0:
                self.remaining = self.long_break_minutes * 60
                self.accent = LONG_BREAK_ACCENT
            else:
                self.remaining = self.break_minutes * 60
                self.accent = BREAK_ACCENT
        else:
            self.remaining = self.work_minutes * 60
            self.accent = WORK_ACCENT
        self.is_work_mode = not self.is_work_mode
        self.total = self.remaining

    def _notify(self):
        subprocess.Popen(
            ["afplay", "/System/Library/Sounds/Glass.aiff"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        message = "开始专注吧！" if self.is_work_mode else "休息一下吧！"
        subprocess.Popen(
            ["osascript", "-e", f'display notification "{message}" with title "番茄钟"'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


if __name__ == "__main__":
    PomodoroWidget().mainloop()
