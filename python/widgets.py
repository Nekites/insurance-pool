import tkinter as tk
from functools import lru_cache
from tkinter import font as tkfont
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageTk

import theme


class Look(NamedTuple):
    fill: str
    text: str
    border: str
    hover: str
    pressed: str


LOOKS = {
    "primary": Look(
        theme.DEEP, theme.WHITE, theme.DEEP, theme.DEEP_HOVER, theme.DEEP_PRESSED
    ),
    "plain": Look(theme.WHITE, theme.INK, theme.LINE, theme.DEEP_TINT, theme.WALL),
    "danger": Look(
        theme.WHITE, theme.RED, theme.RED_LINE, theme.RED_TINT, theme.RED_PRESSED
    ),
}
DISABLED_LOOK = Look(theme.WALL, theme.DISABLED, theme.WALL, theme.WALL, theme.WALL)


@lru_cache(maxsize=128)
def draw_corners(radius, line, fill, border):
    factor = 4
    side = radius * 2 * factor
    image = Image.new("RGB", (side, side), theme.TILE)
    ImageDraw.Draw(image).rounded_rectangle(
        (0, 0, side - 1, side - 1),
        radius * factor,
        fill=fill,
        outline=border,
        width=line * factor,
    )
    return image.resize((radius * 2, radius * 2), Image.Resampling.LANCZOS)


@lru_cache(maxsize=256)
def draw_box(width, height, radius, line, fill, border):
    image = Image.new("RGB", (width, height), border)
    image.paste(fill, (line, line, width - line, height - line))
    corners = draw_corners(radius, line, fill, border)
    for x, left in ((0, 0), (radius, width - radius)):
        for y, top in ((0, 0), (radius, height - radius)):
            image.paste(corners.crop((x, y, x + radius, y + radius)), (left, top))
    return ImageTk.PhotoImage(image)


@lru_cache(maxsize=None)
def get_font(font):
    return tkfont.Font(font=font)


def measure(text, font):
    return get_font(font).measure(text)


def line_height(font):
    return get_font(font).metrics("linespace")


class Surface(tk.Canvas):
    def __init__(self, parent, px, **options):
        super().__init__(parent, background=theme.TILE, highlightthickness=0, **options)
        self.px = px
        self.controls = []
        self.hovered = None
        self.pressed = None
        self.bind("<Motion>", self.on_motion)
        self.bind("<Leave>", lambda event: self.set_hovered(None))
        self.bind("<ButtonPress-1>", self.on_press)
        self.bind("<ButtonRelease-1>", self.on_release)

    def clear(self):
        self.delete("all")
        self.controls = []
        self.hovered = None
        self.pressed = None
        self.configure(cursor="")

    def add_text(self, x, y, text, font=theme.BODY, color=theme.INK, width=0, anchor="nw"):
        return self.create_text(
            x, y, text=text, font=font, fill=color, width=width, anchor=anchor
        )

    def bottom(self, item):
        return self.bbox(item)[3]

    def add_line(self, x, y, width):
        self.create_line(x, y, x + width, y, fill=theme.LINE)

    def control_at(self, event):
        x, y = self.canvasx(event.x), self.canvasy(event.y)
        for control in self.controls:
            if control.contains(x, y):
                return control
        return None

    def set_hovered(self, control):
        if control is self.hovered:
            return
        previous, self.hovered = self.hovered, control
        for item in (previous, control):
            if item is not None:
                item.paint()
        self.configure(cursor=control.cursor if control and control.active else "")

    def on_motion(self, event):
        self.set_hovered(self.control_at(event))

    def on_press(self, event):
        self.set_hovered(self.control_at(event))
        self.pressed = self.hovered
        if self.pressed is not None:
            self.pressed.paint()

    def on_release(self, event):
        control, self.pressed = self.pressed, None
        if control is None:
            return
        control.paint()
        if self.control_at(event) is control:
            control.invoke()


class ScrollSurface(Surface):
    def __init__(self, parent, px, bar_space):
        super().__init__(parent, px, yscrollincrement=px(20))
        self.bar_space = bar_space
        self.bar = None
        self.grab_offset = None
        self.configure(yscrollcommand=lambda first, last: self.draw_bar())

    @property
    def content_width(self):
        return self.winfo_width() - self.bar_space

    @property
    def position(self):
        return self.canvasy(0)

    def set_content_height(self, height):
        height = max(height, self.winfo_height())
        self.content_height = height
        self.configure(scrollregion=(0, 0, 1, height))
        self.draw_bar()

    def move_to(self, position):
        self.yview_moveto(position / self.content_height)

    def reveal(self, top, bottom):
        visible = self.winfo_height()
        if bottom > self.position + visible:
            self.move_to(bottom - visible + self.px(20))
        elif top < self.position:
            self.move_to(top)

    def scroll(self, steps):
        self.yview_scroll(steps, "units")

    def draw_bar(self):
        if self.bar is not None:
            self.delete(self.bar)
            self.bar = None
        first, last = self.yview()
        if last - first >= 1:
            return
        x = self.winfo_width() - self.px(8)
        half = self.px(3)
        height = self.winfo_height()
        self.bar = self.create_line(
            x,
            self.position + first * height + half,
            x,
            self.position + last * height - half,
            width=half * 2,
            capstyle="round",
            fill=theme.LINE,
        )

    def on_motion(self, event):
        if self.grab_offset is None:
            super().on_motion(event)
        else:
            self.yview_moveto(event.y / self.winfo_height() - self.grab_offset)

    def on_press(self, event):
        if self.bar is None or event.x < self.content_width:
            super().on_press(event)
            return
        first, last = self.yview()
        point = event.y / self.winfo_height()
        self.grab_offset = point - first if first <= point <= last else (last - first) / 2
        self.on_motion(event)

    def on_release(self, event):
        if self.grab_offset is None:
            super().on_release(event)
        self.grab_offset = None


class Control:
    cursor = "hand2"

    def __init__(self, surface, x, y, width, height, command):
        self.surface = surface
        self.px = surface.px
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self.command = command
        self.enabled = True
        self.busy = False
        self.focused = False
        surface.controls.append(self)

    @property
    def right(self):
        return self.x + self.width

    @property
    def bottom(self):
        return self.y + self.height

    @property
    def active(self):
        return self.enabled and not self.busy

    @property
    def hovered(self):
        return self.active and self.surface.hovered is self

    @property
    def pressed(self):
        return self.active and self.surface.pressed is self

    def contains(self, x, y):
        return self.x <= x < self.right and self.y <= y < self.bottom

    def invoke(self):
        if self.active:
            self.command()

    def update_look(self, **changes):
        for name, value in changes.items():
            setattr(self, name, value)
        self.paint()

    def focus(self):
        self.surface.focus_set()
        if isinstance(self.surface, ScrollSurface):
            self.surface.reveal(self.y, self.bottom)
        self.update_look(focused=True)

    def paint(self):
        raise NotImplementedError


class Button(Control):
    def __init__(self, surface, x, y, text, command, kind="primary", compact=False):
        px = surface.px
        font = theme.SMALL if compact else theme.STRONG
        width = measure(text, font) + px(28 if compact else 44)
        height = line_height(font) + px(12 if compact else 20)
        super().__init__(surface, x, y, width, height, command)
        self.text = text
        self.look = LOOKS[kind]
        self.selected = False
        self.box = surface.create_image(x, y, anchor="nw")
        self.label = surface.add_text(
            x + width // 2, y + height // 2, text, font, anchor="center"
        )
        self.paint()

    def paint(self):
        look = self.look if self.active else DISABLED_LOOK
        fill, border = look.fill, look.border
        if self.selected and self.active:
            fill, border = theme.DEEP_TINT, theme.DEEP
        if self.pressed:
            fill = look.pressed
        elif self.hovered:
            fill = look.hover
        if self.focused and self.active:
            border = theme.INK
        image = draw_box(
            self.width, self.height, self.px(theme.RADIUS), self.px(2), fill, border
        )
        self.surface.itemconfigure(self.box, image=image)
        self.surface.itemconfigure(self.label, fill=look.text)


class Link(Control):
    def __init__(self, surface, right, y, text, command):
        width = measure(text, theme.SMALL)
        super().__init__(
            surface, right - width, y, width, line_height(theme.SMALL), command
        )
        self.text = text
        self.label = surface.add_text(right, y, text, theme.SMALL, anchor="ne")
        self.paint()

    def paint(self):
        underlined = self.hovered or (self.active and self.focused)
        color = theme.DEEP_PRESSED if self.pressed else theme.DEEP
        self.surface.itemconfigure(
            self.label,
            font=(*theme.SMALL, "underline") if underlined else theme.SMALL,
            fill=color if self.active else theme.DISABLED,
        )

    def flash(self, text):
        self.surface.itemconfigure(self.label, text=text)
        self.surface.after(
            1600, lambda: self.surface.itemconfigure(self.label, text=self.text)
        )


class Tab(Control):
    def __init__(self, surface, x, y, text, command, selected):
        px = surface.px
        text_height = line_height(theme.TAB)
        super().__init__(
            surface, x, y, measure(text, theme.TAB), text_height + px(12), command
        )
        self.text = text
        self.selected = selected
        self.label = surface.add_text(x, y, text, theme.TAB)
        self.underline = surface.create_rectangle(
            x, self.bottom - px(4), self.right, self.bottom, width=0
        )
        self.paint()

    def paint(self):
        if self.focused:
            line = theme.INK
        elif self.selected:
            line = theme.DEEP
        elif self.hovered:
            line = theme.LINE
        else:
            line = theme.TILE
        strong = self.selected or self.hovered
        self.surface.itemconfigure(self.underline, fill=line)
        self.surface.itemconfigure(self.label, fill=theme.INK if strong else theme.MUTED)


class WindowButton(Control):
    cursor = ""

    def __init__(self, surface, right, icon, command, danger=False):
        px = surface.px
        width, height = px(46), px(34)
        super().__init__(surface, right - width, 0, width, height, command)
        self.text = icon
        self.danger = danger
        self.box = surface.create_rectangle(self.x, 0, right, height, width=0)
        self.label = surface.add_text(
            self.x + width // 2, height // 2, icon, theme.ICON, anchor="center"
        )
        self.paint()

    def paint(self):
        fill, color = theme.TILE, theme.INK
        if self.hovered:
            fill = theme.RED if self.danger else theme.WALL
            color = theme.WHITE if self.danger else theme.INK
        self.surface.itemconfigure(self.box, fill=fill)
        self.surface.itemconfigure(self.label, fill=color)


class Input:
    active = True

    def __init__(self, surface, widget, height):
        self.surface = surface
        self.px = surface.px
        self.widget = widget
        self.height = height
        self.width = 0
        self.box = None
        self.focused = False
        self.invalid = False
        widget.configure(
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            background=theme.WHITE,
            foreground=theme.INK,
            insertbackground=theme.INK,
            insertwidth=self.px(2),
            selectbackground=theme.WATER,
            selectforeground=theme.INK,
        )
        widget.bind("<FocusIn>", lambda event: self.set_state(focused=True))
        widget.bind("<FocusOut>", lambda event: self.set_state(focused=False))

    def place(self, x, y, width, reserved=0):
        surface = self.surface
        self.width = width
        self.box = surface.create_image(x, y, anchor="nw")
        surface.tag_bind(self.box, "<Button-1>", lambda event: self.focus())
        pad = self.px(14)
        surface.create_window(
            x + pad,
            y + self.height // 2,
            window=self.widget,
            anchor="w",
            width=width - pad * 2 - reserved,
            height=self.height - self.px(16),
        )
        self.paint()
        return y + self.height

    def focus(self):
        self.widget.focus_set()
        if isinstance(self.widget, tk.Entry):
            self.widget.icursor("end")

    def set_state(self, **changes):
        for name, value in changes.items():
            setattr(self, name, value)
        self.paint()

    def paint(self):
        if self.box is None:
            return
        if self.invalid:
            border = theme.RED
        elif self.focused:
            border = theme.DEEP
        else:
            border = theme.LINE
        image = draw_box(
            self.width,
            self.height,
            self.px(theme.RADIUS),
            self.px(2),
            theme.WHITE,
            border,
        )
        self.surface.itemconfigure(self.box, image=image)


class Field(Input):
    def __init__(self, surface, variable, font=theme.BODY, suffix="", show=""):
        self.font = font
        self.suffix = suffix
        entry = tk.Entry(surface, textvariable=variable, font=font, show=show)
        super().__init__(surface, entry, line_height(font) + surface.px(22))

    def place(self, x, y, width, reserved=0):
        if self.suffix:
            reserved = measure(self.suffix, self.font) + self.px(12)
        bottom = super().place(x, y, width, reserved)
        if self.suffix:
            self.surface.add_text(
                x + width - self.px(14),
                y + self.height // 2,
                self.suffix,
                self.font,
                theme.MUTED,
                anchor="e",
            )
        return bottom


class TextArea(Input):
    def __init__(self, surface, lines, on_change):
        self.on_change = on_change
        text = tk.Text(surface, wrap="word", undo=True, font=theme.BODY, padx=0, pady=0)
        super().__init__(surface, text, line_height(theme.BODY) * lines + surface.px(20))
        text.bind("<<Modified>>", self.on_modified)

    @property
    def value(self):
        return self.widget.get("1.0", "end").strip()

    def clear(self):
        self.widget.delete("1.0", "end")
        self.widget.edit_reset()
        self.widget.edit_modified(False)

    def on_modified(self, event):
        if self.widget.edit_modified():
            self.widget.edit_modified(False)
            self.on_change()
