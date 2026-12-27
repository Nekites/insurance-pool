ZOOM_TIME = 0.8
MIN_FILL_TIME = 1.4
MAX_FILL_TIME = 2.8


def ease(progress):
    progress = min(max(progress, 0.0), 1.0)
    return progress**3 * (progress * (progress * 6 - 15) + 10)


class Gauge:
    def __init__(self, amount, capacity):
        self.amount = self.start_amount = self.target_amount = amount
        self.capacity = self.start_capacity = self.target_capacity = capacity
        self.time = 0.0
        self.zoom_time = 0.0
        self.fill_time = 0.0

    @property
    def level(self):
        return min(self.amount / self.capacity, 1.0)

    @property
    def moving(self):
        return self.time < self.zoom_time + self.fill_time

    @property
    def filling(self):
        start = self.zoom_time * 0.5
        end = self.zoom_time + self.fill_time * 0.7
        return self.target_amount > self.start_amount and start <= self.time < end

    def jump_scale(self, capacity):
        level = self.level
        self.__init__(level * capacity, capacity)

    def move_to(self, amount, capacity):
        if (amount, capacity) == (self.target_amount, self.target_capacity):
            return
        self.start_amount, self.target_amount = self.amount, amount
        self.start_capacity, self.target_capacity = self.capacity, capacity
        change = abs(amount - self.amount) / capacity
        self.time = 0.0
        self.zoom_time = ZOOM_TIME if capacity != self.capacity else 0.0
        self.fill_time = min(MIN_FILL_TIME + change * 2.5, MAX_FILL_TIME)

    def finish(self):
        self.time = self.zoom_time + self.fill_time
        self.amount = self.target_amount
        self.capacity = self.target_capacity

    def advance(self, elapsed):
        if not self.moving:
            return
        self.time += elapsed
        if not self.moving:
            self.finish()
            return
        if self.zoom_time:
            ratio = self.target_capacity / self.start_capacity
            self.capacity = self.start_capacity * ratio ** ease(self.time / self.zoom_time)
        progress = ease((self.time - self.zoom_time) / self.fill_time)
        self.amount = self.start_amount + (self.target_amount - self.start_amount) * progress
