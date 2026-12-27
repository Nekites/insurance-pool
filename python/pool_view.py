import math
import time
import tkinter as tk
from decimal import Decimal

from PIL import Image, ImageDraw, ImageTk

import theme
from blockchain import format_amount, format_ether
from gauge import Gauge
from physics import COLUMNS, STREAM_X, PoolPhysics
from windows import animations_enabled

WEI = 10**18
HEADER_HEIGHT = 176
RING_RADIUS = 48
FRAME_MS = 15
CALM_FRAME_MS = 30
HIDDEN_FRAME_MS = 250
STRIP_HEIGHT = 96
WELCOME_LEVEL = 0.55


def draw_ring(size):
    factor = 4
    side = size * factor
    image = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((0, 0, side - 1, side - 1), fill=theme.WHITE)
    for start in (22, 112, 202, 292):
        draw.pieslice((0, 0, side - 1, side - 1), start, start + 46, fill=theme.RING)
    edge = max(side // 40, 1)
    draw.ellipse((0, 0, side - 1, side - 1), outline=theme.INK, width=edge)
    hole = side * 0.29
    draw.ellipse(
        (hole, hole, side - hole, side - hole),
        fill=(0, 0, 0, 0),
        outline=theme.INK,
        width=edge,
    )
    return image.resize((size, size), Image.Resampling.LANCZOS)


def choose_scale(wei):
    amount = Decimal(wei) / WEI
    if amount <= 0:
        return Decimal(1), Decimal("0.2")
    unit = Decimal(10) ** (amount.adjusted())
    for lead, step in ((1, "0.2"), (2, "0.5"), (5, "1"), (10, "2")):
        if unit * lead >= amount * Decimal("1.1"):
            return unit * lead, unit * Decimal(step)
    return unit * 20, unit * 5


class PoolView(tk.Canvas):
    def __init__(self, parent, px, scale, width):
        super().__init__(parent, width=px(width), background=theme.WALL, highlightthickness=0)
        self.px = px
        self.scale_factor = scale
        self.state = None
        self.balance = 0
        self.start_balance = 0
        self.balance_text = None
        self.marks = []
        self.labels_moving = False
        self.mark_step = Decimal(1)
        self.gauge = Gauge(WELCOME_LEVEL, 1.0)
        self.physics = PoolPhysics(width, 500, RING_RADIUS)
        self.physics.set_level(self.gauge.level)
        self.physics.settle()
        self.job = None
        self.last_time = 0.0
        self.top = px(HEADER_HEIGHT)

        self.ring = draw_ring(px(RING_RADIUS * 2))
        self.ring_tint = Image.new("RGBA", self.ring.size, theme.WATER)
        self.sprites = {}
        self.strips = []
        self.last_range = None

        self.bind("<Configure>", lambda event: self.rebuild())
        self.bind("<ButtonPress-1>", self.on_press, add=True)
        self.bind("<B1-Motion>", self.on_drag, add=True)
        self.bind("<ButtonRelease-1>", self.on_release, add=True)
        self.bind("<Motion>", self.on_motion)

    def show(self, state):
        first = self.state is None or state is None
        self.start_balance = self.balance
        self.state = state
        self.balance = state.pool_balance if state else 0
        if state is None:
            self.gauge.jump_scale(1.0)
            self.gauge.move_to(WELCOME_LEVEL, 1.0)
        else:
            peak = max(self.balance, state.total_premiums)
            capacity, self.mark_step = choose_scale(peak)
            if first:
                self.start_balance = self.balance
                self.gauge.jump_scale(float(capacity))
            self.gauge.move_to(float(Decimal(self.balance) / WEI), float(capacity))
        self.draw_labels()
        self.wake()

    def wake(self):
        if not animations_enabled():
            self.gauge.finish()
            self.physics.set_level(self.gauge.level)
            self.physics.settle()
            self.draw_frame()
        elif self.job is None:
            self.last_time = time.perf_counter()
            self.job = self.after(FRAME_MS, self.animate)

    def animate(self):
        if not self.winfo_viewable():
            self.last_time = time.perf_counter()
            self.job = self.after(HIDDEN_FRAME_MS, self.animate)
            return
        now = time.perf_counter()
        elapsed = min(now - self.last_time, 0.05)
        self.last_time = now
        self.gauge.advance(elapsed)
        self.physics.pouring = self.gauge.filling and self.state is not None
        self.physics.set_level(self.gauge.level)
        self.physics.advance(elapsed)
        self.draw_frame()
        focused = self.focus_displayof() is not None
        lively = focused or self.gauge.moving or self.physics.lively
        delay = FRAME_MS if lively else CALM_FRAME_MS
        spent = (time.perf_counter() - now) * 1000
        self.job = self.after(max(delay - round(spent), 5), self.animate)

    def to_pool(self, event):
        return event.x / self.scale_factor, event.y / self.scale_factor - HEADER_HEIGHT

    def on_press(self, event):
        x, y = self.to_pool(event)
        if y < 0 or not animations_enabled():
            return
        if self.physics.ring.contains(x, y):
            self.physics.ring.grab(x, y)
            self.configure(cursor="fleur")
        elif y > self.physics.water.surface_at(x):
            self.physics.splash_at(x)

    def on_drag(self, event):
        if self.physics.ring.pointer is not None:
            self.physics.ring.pointer = self.to_pool(event)

    def on_release(self, event):
        self.physics.ring.release()
        self.on_motion(event)

    def on_motion(self, event):
        over_ring = animations_enabled() and self.physics.ring.contains(*self.to_pool(event))
        self.configure(cursor="hand2" if over_ring else "")

    def rebuild(self):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if height <= self.top:
            return
        self.physics.resize(
            width / self.scale_factor, (height - self.top) / self.scale_factor
        )
        size = (width, height - self.top)
        self.wall = self.draw_tiles(size, theme.WALL, theme.GROUT)
        self.water = self.draw_deep_water(size)
        self.strips = []
        self.last_range = None
        for y in range(0, size[1], STRIP_HEIGHT):
            box = (0, y, width, min(y + STRIP_HEIGHT, size[1]))
            image = ImageTk.PhotoImage(self.wall.crop(box).convert("RGBX"), master=self)
            self.create_image(0, self.top + y, image=image, anchor="nw")
            self.strips.append((box, image))
        self.create_rectangle(0, 0, width, self.top, fill=theme.TILE, width=0, tags="header")
        self.create_rectangle(
            0,
            self.top - self.px(8),
            width,
            self.top,
            fill=theme.DEEP,
            width=0,
            tags="header",
        )
        self.draw_labels()
        self.draw_frame()

    def draw_deep_water(self, size):
        water = self.draw_tiles(size, theme.WATER, theme.WATER_GROUT)
        shade = Image.linear_gradient("L").point(lambda value: value * 0.75).resize(size)
        water.paste(theme.WATER_DEEP, (0, 0), shade)
        return water

    def draw_tiles(self, size, color, grout):
        width, height = size
        image = Image.new("RGB", size, color)
        draw = ImageDraw.Draw(image)
        tile = self.px(28)
        for x in range(tile, width, tile):
            draw.line((x, 0, x, height), fill=grout)
        for y in range(tile, height, tile):
            draw.line((0, y, width, y), fill=grout)
        return image

    def draw_frame(self):
        if not self.strips:
            return
        self.move_labels()
        self.hide_covered_marks()
        changed = self.get_moving_range()
        if self.last_range is None:
            top, bottom = 0, self.wall.height
        else:
            top = min(changed[0], self.last_range[0])
            bottom = max(changed[1], self.last_range[1])
        self.last_range = changed
        strips = [item for item in self.strips if item[0][3] > top and item[0][1] < bottom]
        if not strips:
            return
        offset = strips[0][0][1]
        frame = self.draw_scene(offset, strips[-1][0][3])
        for (left, upper, right, lower), image in strips:
            part = frame.crop((left, upper - offset, right, lower - offset))
            image.paste(part.convert("RGBX"))

    def get_moving_range(self):
        physics = self.physics
        water, ring = physics.water, physics.ring
        margin = 12
        rows = [
            ring.y - ring.radius,
            ring.y + ring.radius,
            water.surface - max(water.waves),
            water.surface - min(water.waves),
            *(drop[1] for drop in physics.drops),
            *(bubble[1] for bubble in physics.bubbles),
        ]
        if physics.stream:
            rows.append(0)
        scale = self.scale_factor
        return math.floor((min(rows) - margin) * scale), math.ceil((max(rows) + margin) * scale)

    def draw_scene(self, top, bottom):
        physics = self.physics
        box = (0, top, self.wall.width, bottom)
        turn = -math.degrees(physics.ring.angle)
        ring = self.ring.rotate(turn, Image.Resampling.BILINEAR)
        position = self.to_frame(
            physics.ring.x - physics.ring.radius, physics.ring.y - physics.ring.radius, top
        )
        frame = self.wall.crop(box)
        wet = physics.water.level > 0.002
        if wet:
            self.pour(frame, theme.WATER_BACK, self.get_back_waves(), top)
        if physics.stream:
            self.draw_stream(frame, top)
        frame.paste(ring, position, ring)
        if wet:
            water = self.water.crop(box)
            water.paste(Image.blend(ring, self.ring_tint, 0.38), position, ring)
            for x, y, _, size in physics.bubbles:
                self.draw_sprite(water, x, y, size, theme.SURFACE, top)
            self.pour(frame, water, physics.water.waves, top, line=True)
        for x, y, _, _, size in physics.drops:
            self.draw_sprite(frame, x, y, size, theme.WATER, top)
        return frame

    def to_frame(self, x, y, top):
        return round(x * self.scale_factor), round(y * self.scale_factor) - top

    def get_back_waves(self):
        water = self.physics.water
        calm = min(water.depth * water.level / 40, 1.0)
        return [
            wave * 0.55 + (5 + 3 * math.sin(i * 0.19 - water.time * 1.3)) * calm
            for i, wave in enumerate(reversed(water.waves))
        ]

    def draw_sprite(self, frame, x, y, size, color, top):
        key = size, color
        if key not in self.sprites:
            side = self.px(size)
            mask = Image.new("L", (side * 4, side * 4))
            ImageDraw.Draw(mask).ellipse((0, 0, side * 4 - 1, side * 4 - 1), fill=235)
            self.sprites[key] = mask.reduce(4)
        mask = self.sprites[key]
        frame.paste(color, self.to_frame(x - size / 2, y - size / 2, top), mask)

    def draw_stream(self, frame, top):
        water = self.physics.water
        stream = self.physics.stream
        end = stream.end
        scale = self.scale_factor
        half = 13
        left = round((water.width * STREAM_X - half) * scale)
        lower = min(round((end + 8) * scale) - top, frame.height)
        if lower <= 0:
            return
        smooth = 2
        width = round(half * 2 * scale)
        size = (width * smooth, lower * smooth)
        for color, share in ((theme.WATER, 1.0), (theme.SURFACE, 0.35)):
            sides = [], []
            for row in range(0, size[1] + 8, 8):
                y = (row / smooth + top) / scale
                thick = 6.5 - min(y / 200, 2) + math.sin(y * 0.035 - water.time * 20) * 0.7
                tip = 1 if stream.landed else min(max(end + 8 - y, 0) / 40, 1)
                thick *= share * math.sqrt(tip * stream.flow)
                middle = half + math.sin(y * 0.018 - water.time * 11) * 1.2 - (1 - share) * 1.5
                sides[0].append(((middle - thick) * scale * smooth, row))
                sides[1].append(((middle + thick) * scale * smooth, row))
            mask = Image.new("L", size)
            ImageDraw.Draw(mask).polygon(sides[0] + sides[1][::-1], fill=255)
            frame.paste(color, (left, 0), mask.reduce(smooth))

    def pour(self, frame, water, waves, offset, line=False):
        width, height = frame.size
        scale = self.scale_factor
        surface = self.physics.water.surface * scale - offset
        thickness = self.px(3)
        top = max(math.floor(surface - max(waves) * scale) - thickness, 0)
        bottom = max(min(math.ceil(surface - min(waves) * scale) + thickness, height), 0)
        if bottom < height:
            area = (0, bottom, width, height)
            frame.paste(water if isinstance(water, str) else water.crop(area), area)
        if bottom <= top:
            return

        smooth = 2
        size = (width * smooth, (bottom - top) * smooth)
        points = [
            (size[0] * i / (COLUMNS - 1), (surface - wave * scale - top) * smooth)
            for i, wave in enumerate(waves)
        ]
        mask = Image.new("L", size)
        ImageDraw.Draw(mask).polygon([*points, size, (0, size[1])], fill=255)
        area = (0, top, width, bottom)
        frame.paste(
            water if isinstance(water, str) else water.crop(area), area, mask.reduce(smooth)
        )
        if line:
            mask = Image.new("L", size)
            ImageDraw.Draw(mask).line(points, fill=255, width=thickness * smooth, joint="curve")
            frame.paste(theme.SURFACE, area, mask.reduce(smooth))

    def draw_labels(self):
        self.delete("label")
        self.marks = []
        self.balance_text = None
        self.draw_header()
        if self.state is None or not self.strips:
            return
        mark = self.mark_step
        while mark < Decimal(self.gauge.target_capacity):
            line = self.create_line(
                0, 0, self.px(14), 0, fill=theme.INK, width=self.px(2), tags="label"
            )
            text = self.create_text(
                self.px(22),
                0,
                text=format_amount(int(mark * WEI), 6),
                anchor="w",
                font=theme.MARK,
                fill=theme.INK,
                state="normal",
                tags="label",
            )
            for item in (line, text):
                self.tag_lower(item, "header")
            self.marks.append((float(mark), line, text))
            mark += self.mark_step
        self.move_labels(True)

    def move_labels(self, force=False):
        if not (self.gauge.moving or force or self.labels_moving):
            return
        self.labels_moving = self.gauge.moving
        height = self.wall.height
        for mark, line, text in self.marks:
            y = self.top + height * (1 - mark / self.gauge.capacity)
            self.coords(line, 0, y, self.px(14), y)
            self.coords(text, self.px(22), y)
        if self.balance_text is not None:
            self.itemconfigure(self.balance_text, text=self.get_balance_label())

    def hide_covered_marks(self):
        ring = self.physics.ring
        depth = self.physics.water.depth
        for mark, line, text in self.marks:
            y = depth * (1 - mark / self.gauge.capacity)
            state = "hidden" if ring.contains(28, y) else "normal"
            if self.itemcget(text, "state") != state:
                self.itemconfigure(text, state=state)
                self.itemconfigure(line, state=state)

    def get_balance_label(self):
        gauge = self.gauge
        change = gauge.target_amount - gauge.start_amount
        if not gauge.moving or not change:
            return format_ether(self.balance)
        progress = (gauge.amount - gauge.start_amount) / change
        shown = self.start_balance + int((self.balance - self.start_balance) * progress)
        return format_ether(shown, 2)

    def draw_header(self):
        if self.state is None:
            self.add_text(36, "Страховий пул", theme.HERO, theme.INK)
            self.add_text(
                98,
                "Кожен вносить потроху, щоб у скрутну мить вистачило тому, кому треба.",
                theme.BODY,
                theme.MUTED,
            )
            return
        self.add_text(24, "Зараз у пулі", theme.BODY, theme.MUTED)
        self.balance_text = self.add_text(
            46, self.get_balance_label(), theme.HERO, theme.INK
        )
        self.add_text(
            108,
            f"Зібрали {format_ether(self.state.total_premiums)}\n"
            f"Виплатили {format_ether(self.state.total_compensations)}",
            theme.SMALL,
            theme.MUTED,
        )

    def add_text(self, y, text, font, color):
        left = self.px(24)
        return self.create_text(
            left,
            self.px(y),
            text=text,
            anchor="nw",
            font=font,
            fill=color,
            width=self.winfo_width() - left * 2,
            tags="label",
        )
