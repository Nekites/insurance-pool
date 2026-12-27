import math
import random

STEP = 1 / 120
GRAVITY = 900

COLUMNS = 64
WAVE_SPEED = 210
WAVE_STIFFNESS = 5
WAVE_DAMPING = 0.75
WAVE_SMOOTHING = 170
MAX_WAVE = 42
SWELL = ((2.4, 0.026, 1.5), (1.5, 0.047, -2.1), (0.7, 0.09, 3.1))

BUOYANCY = 2.7
WATER_DRAG = 5
FAST_DRAG = 0.012
RING_PUSH = 7
WEIGHT_OFFSET = 0.07
BOUNCE = 0.5
FRICTION = 0.45
GRIP = 320
GRIP_DAMPING = 22
MAX_SPEED = 1500

STREAM_X = 0.17
STREAM_SPEED = 420
STREAM_OPENING = 3.5
STREAM_CLOSING = 1.8
MAX_DROPS = 70
MAX_BUBBLES = 40


class Water:
    def __init__(self):
        self.heights = [0.0] * COLUMNS
        self.speeds = [0.0] * COLUMNS
        self.time = 0.0
        self.width = 1.0
        self.depth = 1.0
        self.level = 0.0
        self.update_surface()

    @property
    def surface(self):
        return self.depth * (1 - self.level)

    @property
    def spacing(self):
        return self.width / (COLUMNS - 1)

    def settle(self):
        self.heights = [0.0] * COLUMNS
        self.speeds = [0.0] * COLUMNS
        self.update_surface()

    def update_surface(self):
        calm = min(self.depth * self.level / 40, 1.0)
        self.waves = []
        for i, height in enumerate(self.heights):
            x = self.spacing * i
            swell = sum(
                size * math.sin(x * length + self.time * speed)
                for size, length, speed in SWELL
            )
            self.waves.append((height + swell) * calm)

    def value_at(self, values, x):
        position = min(max(x / self.width, 0), 1) * (COLUMNS - 1)
        index = min(int(position), COLUMNS - 2)
        part = position - index
        return values[index] * (1 - part) + values[index + 1] * part

    def surface_at(self, x):
        return self.surface - self.value_at(self.waves, x)

    def slope_at(self, x):
        return (self.surface_at(x + 12) - self.surface_at(x - 12)) / 24

    def push(self, x, strength, spread=20):
        for i in range(COLUMNS):
            distance = (self.spacing * i - x) / spread
            if abs(distance) < 3:
                self.speeds[i] += strength * math.exp(-distance * distance)

    def step(self, dt):
        self.time += dt
        heights, speeds = self.heights, self.speeds
        tension = (WAVE_SPEED / self.spacing) ** 2
        smoothing = WAVE_SMOOTHING / self.spacing**2
        last = COLUMNS - 1
        changed = []
        for i in range(COLUMNS):
            left, right = max(i - 1, 0), min(i + 1, last)
            force = tension * (heights[left] + heights[right] - 2 * heights[i])
            force += smoothing * (speeds[left] + speeds[right] - 2 * speeds[i])
            force -= WAVE_STIFFNESS * heights[i] + WAVE_DAMPING * speeds[i]
            changed.append(speeds[i] + force * dt)
        self.speeds = changed
        moved = [height + speed * dt for height, speed in zip(heights, changed)]
        average = sum(moved) / COLUMNS
        self.heights = [
            min(max(height - average, -MAX_WAVE), MAX_WAVE) for height in moved
        ]
        self.update_surface()


class Ring:
    def __init__(self, radius):
        self.radius = radius
        self.inertia = radius * radius * 0.6
        self.x = self.y = 0.0
        self.speed_x = self.speed_y = 0.0
        self.angle = 0.0
        self.spin = 0.0
        self.sunk = 0.0
        self.grip = None
        self.pointer = None
        self.points = [
            (radius * size * math.cos(turn), radius * size * math.sin(turn))
            for size, count in ((0.92, 16), (0.6, 10))
            for turn in (math.tau * i / count for i in range(count))
        ]

    def contains(self, x, y):
        return math.hypot(x - self.x, y - self.y) <= self.radius

    def grab(self, x, y):
        dx, dy = x - self.x, y - self.y
        cos, sin = math.cos(self.angle), math.sin(self.angle)
        self.grip = (dx * cos + dy * sin, dy * cos - dx * sin)
        self.pointer = (x, y)

    def release(self):
        self.grip = self.pointer = None

    def step(self, water, dt):
        force_x, force_y, torque = self.float_on(water)
        force_y += GRAVITY
        torque -= GRAVITY * WEIGHT_OFFSET * self.radius * math.sin(self.angle)
        if self.pointer is not None:
            pull_x, pull_y, pull_torque = self.follow_pointer()
            force_x += pull_x
            force_y += pull_y
            torque += pull_torque
        self.speed_x = min(max(self.speed_x + force_x * dt, -MAX_SPEED), MAX_SPEED)
        self.speed_y = min(max(self.speed_y + force_y * dt, -MAX_SPEED), MAX_SPEED)
        self.spin = min(max(self.spin + torque / self.inertia * dt, -25), 25)
        self.x += self.speed_x * dt
        self.y += self.speed_y * dt
        self.angle = (self.angle + self.spin * dt) % math.tau
        self.hit_walls(water, dt)

    def float_on(self, water):
        self.sunk = 0.0
        if water.level < 0.002 or self.y + self.radius < water.surface - MAX_WAVE * 1.2:
            return 0.0, 0.0, 0.0
        force_x = force_y = torque = 0.0
        share = 1 / len(self.points)
        slope = water.slope_at(self.x)
        for dx, dy in self.points:
            x = self.x + dx
            deep = self.y + dy - water.surface_at(x)
            wet = min(max(deep / 8 + 0.5, 0.0), 1.0) * share
            if not wet:
                continue
            self.sunk += wet
            fade = math.exp(-max(deep, 0) / 60)
            flow_x = self.speed_x - self.spin * dy
            flow_y = self.speed_y + self.spin * dx + water.value_at(water.speeds, x) * fade
            drag = WATER_DRAG + FAST_DRAG * math.hypot(flow_x, flow_y)
            push_x, push_y = -flow_x * drag * wet, -flow_y * drag * wet
            force_x += push_x
            force_y += push_y
            torque += dx * push_y - dy * push_x
        lift = GRAVITY * BUOYANCY * self.sunk
        return force_x + 0.7 * lift * slope * fade_when_deep(self.sunk), force_y - lift, torque

    def follow_pointer(self):
        cos, sin = math.cos(self.angle), math.sin(self.angle)
        dx = self.grip[0] * cos - self.grip[1] * sin
        dy = self.grip[0] * sin + self.grip[1] * cos
        speed_x = self.speed_x - self.spin * dy
        speed_y = self.speed_y + self.spin * dx
        pull_x = (self.pointer[0] - self.x - dx) * GRIP - speed_x * GRIP_DAMPING
        pull_y = (self.pointer[1] - self.y - dy) * GRIP - speed_y * GRIP_DAMPING
        return pull_x, pull_y, dx * pull_y - dy * pull_x

    def hit_walls(self, water, dt):
        radius = self.radius
        if self.x < radius:
            self.x = radius
            self.bounce(1, 0)
        elif self.x > water.width - radius:
            self.x = water.width - radius
            self.bounce(-1, 0)
        if self.y < radius:
            self.y = radius
            self.bounce(0, 1)
        elif self.y > water.depth - radius:
            self.y = water.depth - radius
            self.bounce(0, -1)
            self.spin *= math.exp(-0.7 * dt)
            self.speed_x *= math.exp(-0.7 * dt)

    def bounce(self, normal_x, normal_y):
        hit = -(self.speed_x * normal_x + self.speed_y * normal_y)
        if hit <= 0:
            return
        impulse = hit * (1 + (BOUNCE if hit > 45 else 0))
        side_x, side_y = -normal_y, normal_x
        slide = self.speed_x * side_x + self.speed_y * side_y - self.spin * self.radius
        stop = slide / (1 + self.radius**2 / self.inertia)
        rub = min(max(stop, -FRICTION * impulse), FRICTION * impulse)
        self.speed_x += impulse * normal_x - rub * side_x
        self.speed_y += impulse * normal_y - rub * side_y
        self.spin += rub * self.radius / self.inertia


def fade_when_deep(sunk):
    return min(max((1 - sunk) * 2, 0.0), 1.0)


class Stream:
    def __init__(self):
        self.end = 0.0
        self.speed = STREAM_SPEED
        self.flow = 0.1
        self.landed = False

    def step(self, pouring, surface, dt):
        self.speed += GRAVITY * dt
        self.end = min(self.end + self.speed * dt, surface + 6)
        self.landed = self.landed or self.end >= surface
        change = STREAM_OPENING if pouring else -STREAM_CLOSING
        self.flow = min(self.flow + change * dt, 1.0)


class PoolPhysics:
    def __init__(self, width, depth, radius):
        self.water = Water()
        self.ring = Ring(radius)
        self.drops = []
        self.bubbles = []
        self.stream = None
        self.pouring = False
        self.resize(width, depth)
        self.ring.x = width * 0.66
        self.settle()

    def resize(self, width, depth):
        water, ring = self.water, self.ring
        old_surface = water.surface
        water.width, water.depth = width, depth
        ring.y += water.surface - old_surface
        ring.x = min(max(ring.x, ring.radius), width - ring.radius)
        ring.y = min(max(ring.y, ring.radius), depth - ring.radius)
        water.update_surface()

    def settle(self):
        water, ring = self.water, self.ring
        water.settle()
        ring.speed_x = ring.speed_y = ring.spin = ring.angle = 0.0
        ring.y = min(water.surface - ring.radius * 0.31, water.depth - ring.radius)
        self.drops, self.bubbles = [], []
        self.stream = None

    @property
    def lively(self):
        ring = self.ring
        return bool(
            self.stream
            or self.drops
            or self.bubbles
            or ring.pointer
            or math.hypot(ring.speed_x, ring.speed_y) > 40
            or max(map(abs, self.water.speeds)) > 40
        )

    def set_level(self, level):
        water, ring = self.water, self.ring
        rise = water.depth * (water.level - level)
        water.level = level
        if ring.sunk and ring.pointer is None:
            ring.y += rise * min(ring.sunk * BUOYANCY, 1.0)
            ring.y = min(ring.y, water.depth - ring.radius)

    def advance(self, elapsed):
        steps = max(math.ceil(elapsed / STEP), 1)
        for _ in range(steps):
            self.step(elapsed / steps)

    def step(self, dt):
        water, ring = self.water, self.ring
        was_sunk, fall = ring.sunk, ring.speed_y
        self.move_stream(dt)
        water.step(dt)
        ring.step(water, dt)
        self.push_water(dt)
        if was_sunk == 0 and ring.sunk > 0 and fall > 130:
            self.splash_ring(fall)
        self.move_drops(dt)
        self.move_bubbles(dt)

    def push_water(self, dt):
        water, ring = self.water, self.ring
        height = water.surface_at(ring.x) - ring.y
        if water.level < 0.002 or abs(height) >= ring.radius:
            return
        half = math.sqrt(ring.radius**2 - height**2)
        for i in range(COLUMNS):
            side = (water.spacing * i - ring.x) / half
            if abs(side) < 1.5:
                weight = math.exp(-side * side * 1.5)
                target = -ring.speed_y * 0.8 + ring.speed_x * side * 0.7
                water.speeds[i] += (target - water.speeds[i]) * weight * RING_PUSH * dt

    def splash_ring(self, speed):
        water, ring = self.water, self.ring
        power = min(speed, 900)
        for side in (-1, 1):
            x = ring.x + side * ring.radius * 0.8
            water.push(x, power * 0.45, 16)
            for _ in range(int(power / 60)):
                self.add_drop(
                    x,
                    side * random.uniform(20, 170) * power / 600,
                    -random.uniform(0.25, 0.75) * power,
                )
        water.push(ring.x, -power * 0.5, 26)
        for _ in range(int(power / 90)):
            self.add_bubble(ring.x + random.uniform(-1, 1) * ring.radius, power * 0.12)

    def splash_at(self, x):
        self.water.push(x, -330, 18)
        self.water.push(x - 34, 130, 14)
        self.water.push(x + 34, 130, 14)
        for _ in range(9):
            self.add_drop(x, random.uniform(-110, 110), -random.uniform(160, 380))
        for _ in range(5):
            self.add_bubble(x, 60)

    def add_drop(self, x, speed_x, speed_y):
        if len(self.drops) < MAX_DROPS:
            y = self.water.surface_at(x) - 2
            self.drops.append([x, y, speed_x, speed_y, random.choice((4, 5, 6, 8))])

    def add_bubble(self, x, depth):
        if len(self.bubbles) < MAX_BUBBLES:
            y = self.water.surface_at(x) + random.uniform(0.3, 1.0) * depth + 8
            if y < self.water.depth - 6:
                self.bubbles.append([x, y, random.uniform(0, 6), random.choice((4, 5, 7, 9))])

    def move_stream(self, dt):
        water = self.water
        x = water.width * STREAM_X
        if self.pouring and self.stream is None:
            self.stream = Stream()
        if self.stream is None:
            return
        stream = self.stream
        surface = water.surface_at(x)
        stream.step(self.pouring, surface, dt)
        if stream.flow <= 0:
            self.stream = None
            return
        if stream.landed:
            flow = stream.flow
            water.push(x, -random.uniform(300, 1000) * flow * dt, 10)
            water.push(x + random.choice((-24, 24)), random.uniform(200, 1000) * flow * dt, 9)
            if random.random() < 48 * flow * dt:
                self.add_drop(x, random.uniform(-90, 110), -random.uniform(90, 260))
            if random.random() < 24 * flow * dt:
                self.add_bubble(x + random.uniform(-14, 22), 75)

    def move_drops(self, dt):
        water = self.water
        flying = []
        for drop in self.drops:
            drop[3] += GRAVITY * dt
            drop[0] += drop[2] * dt
            drop[1] += drop[3] * dt
            if not 0 < drop[0] < water.width:
                continue
            if drop[3] > 0 and drop[1] > water.surface_at(drop[0]):
                water.push(drop[0], -drop[4] * 5, 8)
            else:
                flying.append(drop)
        self.drops = flying

    def move_bubbles(self, dt):
        rising = []
        for bubble in self.bubbles:
            bubble[2] += dt * 6
            bubble[1] -= (45 + bubble[3] * 7) * dt
            bubble[0] += math.sin(bubble[2]) * 16 * dt
            if bubble[1] - bubble[3] > self.water.surface_at(bubble[0]):
                rising.append(bubble)
        self.bubbles = rising
