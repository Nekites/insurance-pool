import queue
import threading
import tkinter as tk

from PIL import ImageTk

import theme
from blockchain import (
    PAID,
    PENDING,
    BlockchainError,
    InsuranceClient,
    InvalidKeyError,
    describe_error,
    format_ether,
    parse_ether,
)
from pages import MAX_DESCRIPTION, Pages
from pool_view import HEADER_HEIGHT, PoolView, draw_ring
from windows import (
    IS_WINDOWS,
    enable_high_dpi,
    enable_shortcuts_in_any_layout,
    keep_taskbar_visible,
    remove_title_bar,
    start_moving,
)

DEFAULT_URL = "http://127.0.0.1:8545"


class InsuranceApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.withdraw()
        self.title("Страховий пул")
        self.scale = self.winfo_fpixels("1i") / 96
        self.place_window(1040, 720)
        self.minsize(self.px(940), self.px(680))
        self.configure(background=theme.TILE)
        self.icon = ImageTk.PhotoImage(draw_ring(64), master=self)
        self.iconphoto(True, self.icon)
        enable_shortcuts_in_any_layout(self)

        self.client = None
        self.data = None
        self.busy = False
        self.results = queue.Queue()

        self.pool_view = PoolView(self, self.px, self.scale, 380)
        self.pool_view.pack(side="left", fill="y")
        self.pages = Pages(self, self.px, DEFAULT_URL)
        self.pages.pack(side="left", fill="both", expand=True)
        self.bind("<Escape>", lambda event: self.on_escape())
        self.bind("<F5>", lambda event: self.on_refresh_key())
        self.bind("<MouseWheel>", self.on_wheel)

        self.update_idletasks()
        if IS_WINDOWS:
            remove_title_bar(self, theme.TILE)
            keep_taskbar_visible(self)
            self.pool_view.bind("<ButtonPress-1>", self.on_pool_press, add=True)
            self.pool_view.bind("<Double-Button-1>", self.on_pool_double_press, add=True)
        self.pool_view.show(None)
        self.deiconify()
        self.after(15, self.process_results)

    def px(self, value):
        return round(value * self.scale)

    def place_window(self, width, height):
        width = min(self.px(width), self.winfo_screenwidth())
        height = min(self.px(height), self.winfo_screenheight() - self.px(80))
        x = (self.winfo_screenwidth() - width) // 2
        y = max((self.winfo_screenheight() - self.px(80) - height) // 2, 0)
        self.geometry(f"{width}x{height}+{x}+{y}")

    @property
    def is_maximized(self):
        return self.state() == "zoomed"

    def toggle_maximized(self):
        self.state("normal" if self.is_maximized else "zoomed")

    def on_pool_press(self, event):
        if event.y < self.px(HEADER_HEIGHT):
            start_moving(self)

    def on_pool_double_press(self, event):
        if event.y < self.px(HEADER_HEIGHT):
            self.toggle_maximized()
        else:
            self.pool_view.on_press(event)

    def on_wheel(self, event):
        self.pages.claims_list.scroll(-event.delta // 40)

    def on_escape(self):
        if self.pages.confirming and not self.busy:
            self.pages.confirm(None)

    def on_refresh_key(self):
        if self.client is not None:
            self.refresh()

    def copy_address(self):
        self.clipboard_clear()
        self.clipboard_append(self.data.address)
        self.pages.copy_link.flash("Скопійовано")

    def set_busy(self, busy):
        self.busy = busy
        self.pages.set_busy(busy)

    def run_task(self, text, task, on_success, on_error=None):
        if self.busy:
            return
        self.set_busy(True)
        self.pages.say(text)

        def worker():
            try:
                self.results.put((on_success, task()))
            except Exception as error:
                self.results.put((on_error or self.show_error, error))

        threading.Thread(target=worker, daemon=True).start()

    def process_results(self):
        try:
            callback, result = self.results.get_nowait()
        except queue.Empty:
            pass
        else:
            self.set_busy(False)
            callback(result)
        self.after(15, self.process_results)

    def show_error(self, error):
        self.pages.fail(describe_error(error))

    def show_data(self, data):
        self.data = data
        self.pages.confirming = None
        self.pages.draw()
        self.pool_view.show(data)

    def connect(self):
        if self.busy:
            return
        url = self.pages.url.get().strip()
        private_key = self.pages.private_key.get().strip()
        if not private_key:
            self.pages.fail("Вставте приватний ключ, щоб увійти.", self.pages.key_field)
            return

        def task():
            client = InsuranceClient(url, private_key)
            return client, client.get_state()

        def on_success(result):
            self.client, data = result
            self.pages.private_key.set("")
            self.pages.tab = "claims" if data.is_owner else "premium"
            self.pages.say("")
            self.show_data(data)

        def on_error(error):
            field = self.pages.key_field if isinstance(error, InvalidKeyError) else self.pages.url_field
            self.pages.fail(describe_error(error), field)

        self.run_task("Підключаємося…", task, on_success, on_error)

    def disconnect(self):
        self.client = None
        self.pages.premium.set("")
        self.pages.claim_amount.set("")
        self.pages.description_field.clear()
        self.pages.say("")
        self.show_data(None)

    def refresh(self):
        def on_success(data):
            self.show_data(data)
            self.pages.say("Дані оновлено.")

        self.run_task("Оновлюємо…", self.client.get_state, on_success)

    def check_claim(self):
        claim_id = self.data.own_pending_claim.id
        messages = {
            PENDING: ("Рішення ще немає.", theme.MUTED),
            PAID: ("Заявку схвалено, гроші вже на вашому рахунку.", theme.GREEN),
        }

        def on_success(data):
            self.show_data(data)
            status = data.claims[claim_id].status
            self.pages.say(*messages.get(status, ("Власник пулу відмовив у виплаті.", theme.RED)))

        self.run_task("Перевіряємо…", self.client.get_state, on_success)

    def send(self, action, message, on_sent=None, field=None):
        client = self.client

        def task():
            action(client)
            return client.get_state()

        def on_success(data):
            if on_sent:
                on_sent()
            self.show_data(data)
            self.pages.say(message, theme.GREEN)

        def on_error(error):
            self.pages.fail(describe_error(error), field)

        self.run_task("Записуємо в блокчейн…", task, on_success, on_error)

    def pay_premium(self):
        try:
            amount = parse_ether(self.pages.premium.get())
        except BlockchainError as error:
            self.pages.fail(str(error), self.pages.premium_field)
            return
        accepted = min(amount, self.data.max_premium)
        message = f"Внесок {format_ether(accepted)} у пулі. Дякуємо!"
        if amount > accepted:
            message += f" Решту {format_ether(amount - accepted)} повернуто."
        self.send(
            lambda client: client.pay_premium(amount),
            message,
            lambda: self.pages.premium.set(""),
            self.pages.premium_field,
        )

    def submit_claim(self):
        description = self.pages.description_field.value
        if not description:
            self.pages.fail("Напишіть, що сталося.", self.pages.description_field)
            return
        if len(description) > MAX_DESCRIPTION:
            self.pages.fail(
                f"Опис задовгий. Скоротіть його до {MAX_DESCRIPTION} символів.",
                self.pages.description_field,
            )
            return
        try:
            amount = parse_ether(self.pages.claim_amount.get())
        except BlockchainError as error:
            self.pages.fail(str(error), self.pages.amount_field)
            return

        def on_sent():
            self.pages.claim_amount.set("")
            self.pages.description_field.clear()

        self.send(
            lambda client: client.submit_claim(amount, description),
            "Заявку подано.",
            on_sent,
            self.pages.amount_field,
        )

    def review(self, claim, approve):
        if approve:
            self.send(
                lambda client: client.approve_claim(claim.id),
                f"Виплачено {format_ether(claim.amount)} за заявкою №{claim.id + 1}.",
            )
        else:
            self.send(
                lambda client: client.reject_claim(claim.id),
                f"У заявці №{claim.id + 1} відмовлено.",
            )


if __name__ == "__main__":
    enable_high_dpi()
    InsuranceApp().mainloop()
