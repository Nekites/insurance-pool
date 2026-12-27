import tkinter as tk

import theme
from blockchain import (
    PAID,
    PENDING,
    BlockchainError,
    format_amount,
    format_ether,
    parse_ether,
    short_address,
)
from widgets import (
    Button,
    Field,
    Link,
    ScrollSurface,
    Surface,
    Tab,
    TextArea,
    WindowButton,
    line_height,
)
from windows import IS_WINDOWS, start_moving

MAX_DESCRIPTION = 300
QUICK_AMOUNTS = ("0,1", "0,5", "1", "5")
WINDOW_BAR_HEIGHT = 44
ICON_MINIMIZE = "\ue921"
ICON_MAXIMIZE = "\ue922"
ICON_RESTORE = "\ue923"
ICON_CLOSE = "\ue8bb"
STATUS_LABELS = {
    PENDING: ("Чекає на рішення", theme.AMBER),
    PAID: ("Виплачено", theme.GREEN),
}
REJECTED_LABEL = ("Відмовлено", theme.RED)


def plural(count, one, few, many):
    if count % 10 == 1 and count % 100 != 11:
        return one
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return few
    return many


class Pages(Surface):
    def __init__(self, app, px, default_url):
        super().__init__(app, px)
        self.app = app
        self.tab = "premium"
        self.confirming = None
        self.message_text = ""
        self.message_color = theme.MUTED
        self.message = None
        self.preview = None
        self.claim_hint = None
        self.counter = None
        self.copy_link = None
        self.quick_buttons = {}
        self.focus_order = []
        self.focused_control = None
        self.redraw_job = None

        self.url = tk.StringVar(value=default_url)
        self.private_key = tk.StringVar()
        self.premium = tk.StringVar()
        self.claim_amount = tk.StringVar()
        self.key_field = Field(self, self.private_key, show="•")
        self.url_field = Field(self, self.url)
        self.premium_field = Field(self, self.premium, theme.AMOUNT, "ETH")
        self.amount_field = Field(self, self.claim_amount, theme.AMOUNT, "ETH")
        self.description_field = TextArea(self, 3, self.on_description_change)
        self.inputs = (
            self.key_field,
            self.url_field,
            self.premium_field,
            self.amount_field,
            self.description_field,
        )
        self.claims_list = ScrollSurface(self, px, bar_space=px(20))
        self.bind_events()

    def bind_events(self):
        for variable in (self.url, self.private_key, self.premium, self.claim_amount):
            variable.trace_add("write", lambda *args: self.say(""))
        self.premium.trace_add("write", lambda *args: self.update_preview())
        self.claim_amount.trace_add("write", lambda *args: self.update_claim_hint())
        submit = (
            (self.key_field, self.app.connect),
            (self.url_field, self.app.connect),
            (self.premium_field, self.app.pay_premium),
            (self.amount_field, self.app.submit_claim),
        )
        for field, command in submit:
            field.widget.bind("<Return>", lambda event, command=command: command())
        for item in self.inputs:
            item.widget.bind("<FocusIn>", lambda event: self.set_focused(None), add=True)
        for widget in (self, self.claims_list, *(item.widget for item in self.inputs)):
            widget.bind("<Tab>", lambda event: self.move_focus(1))
            widget.bind("<Shift-Tab>", lambda event: self.move_focus(-1))
        for widget in (self, self.claims_list):
            widget.bind("<Return>", lambda event: self.invoke_focused())
            widget.bind("<space>", lambda event: self.invoke_focused())
        self.bind("<Configure>", lambda event: self.schedule_redraw())
        self.bind("<Double-Button-1>", self.on_double_press)

    @property
    def data(self):
        return self.app.data

    @property
    def left(self):
        return self.px(40)

    @property
    def right(self):
        return self.winfo_width() - self.px(40)

    @property
    def content_width(self):
        return self.right - self.left

    def schedule_redraw(self):
        if self.redraw_job is None:
            self.redraw_job = self.after_idle(self.redraw)

    def redraw(self):
        self.redraw_job = None
        self.draw()

    def draw(self):
        if self.winfo_width() < self.px(300):
            return
        focused = self.focus_get()
        self.clear()
        self.claims_list.clear()
        for item in self.inputs:
            item.box = None
        self.message = self.preview = self.claim_hint = self.counter = None
        self.quick_buttons = {}
        self.focus_order = []
        self.focused_control = None

        if self.data is None:
            self.draw_login()
        else:
            self.draw_account()
            top = self.draw_tabs()
            {
                "premium": self.draw_premium,
                "claim": self.draw_claim,
                "claims": self.draw_claims,
            }[self.tab](top + self.px(24))
        if IS_WINDOWS:
            self.draw_window_buttons()
        self.restore_focus(focused)

    def restore_focus(self, focused):
        placed = [item for item in self.focus_order if item in self.inputs]
        for item in placed:
            if item.widget is focused:
                item.focus()
                return
        if placed:
            placed[0].focus()
        else:
            self.focus_set()

    def draw_window_buttons(self):
        right = self.winfo_width()
        icon = ICON_RESTORE if self.app.is_maximized else ICON_MAXIMIZE
        for symbol, command in (
            (ICON_CLOSE, self.app.destroy),
            (icon, self.app.toggle_maximized),
            (ICON_MINIMIZE, self.app.iconify),
        ):
            button = WindowButton(self, right, symbol, command, symbol == ICON_CLOSE)
            right = button.x

    def on_press(self, event):
        super().on_press(event)
        if IS_WINDOWS and self.pressed is None and event.y < self.px(WINDOW_BAR_HEIGHT):
            start_moving(self.app)

    def on_double_press(self, event):
        if event.y < self.px(WINDOW_BAR_HEIGHT) and self.control_at(event) is None:
            self.app.toggle_maximized()
        else:
            self.on_press(event)

    def register(self, control, enabled=True):
        control.update_look(enabled=enabled, busy=self.app.busy)
        self.focus_order.append(control)
        return control

    def add_button(self, x, y, text, command, **options):
        return self.register(Button(self, x, y, text, command, **options))

    def add_input(self, item, y):
        self.focus_order.append(item)
        return item.place(self.left, y, self.content_width)

    def add_title(self, y, title, text):
        item = self.add_text(self.left, y, title, theme.TITLE, width=self.content_width)
        item = self.add_text(
            self.left,
            self.bottom(item) + self.px(4),
            text,
            color=theme.MUTED,
            width=self.content_width,
        )
        return self.bottom(item)

    def add_message(self, y):
        self.message = self.add_text(
            self.left,
            y,
            self.message_text,
            color=self.message_color,
            width=self.content_width,
        )

    def add_action(self, y, text, command, kind="primary"):
        button = self.add_button(self.left, y, text, command, kind=kind)
        self.add_message(button.bottom + self.px(14))

    def say(self, text, color=theme.MUTED, field=None):
        self.message_text = text
        self.message_color = color
        if self.message is not None:
            self.itemconfigure(self.message, text=text, fill=color)
        for item in self.inputs:
            if item.invalid != (item is field):
                item.set_state(invalid=item is field)

    def fail(self, text, field=None):
        self.say(text, theme.RED, field)
        if field is not None:
            field.focus()

    def set_busy(self, busy):
        for item in self.focus_order:
            if item not in self.inputs:
                item.update_look(busy=busy)

    def set_focused(self, control):
        previous, self.focused_control = self.focused_control, control
        if previous is not None:
            previous.update_look(focused=False)

    def move_focus(self, step):
        items = [item for item in self.focus_order if item.active]
        if not items:
            return "break"
        current = self.focused_control
        widget = self.focus_get()
        for item in self.inputs:
            if item in items and item.widget is widget:
                current = item
        if current in items:
            target = items[(items.index(current) + step) % len(items)]
        else:
            target = items[0 if step > 0 else -1]
        self.set_focused(None if target in self.inputs else target)
        target.focus()
        return "break"

    def invoke_focused(self):
        if self.focused_control is not None:
            self.focused_control.invoke()

    def open_tab(self, name):
        if self.app.busy:
            return
        self.tab = name
        self.confirming = None
        self.say("")
        self.draw()

    def draw_login(self):
        px = self.px
        y = self.add_title(
            px(88),
            "Увійдіть своїм ключем",
            "Ключі тестових акаунтів видно у вікні, де запущено npx hardhat node. "
            "Перший акаунт керує пулом, решта користуються ним.",
        )
        y += px(24)
        self.add_text(self.left, y, "Приватний ключ", theme.STRONG)
        y = self.add_input(self.key_field, y + px(26))
        item = self.add_text(
            self.left,
            y + px(6),
            "Програма забуде ключ, щойно ви вийдете.",
            theme.SMALL,
            theme.MUTED,
        )
        y = self.bottom(item) + px(18)
        self.add_text(self.left, y, "Адреса блокчейну", theme.STRONG)
        y = self.add_input(self.url_field, y + px(26))
        self.add_action(y + px(24), "Увійти", self.app.connect)

    def draw_account(self):
        px = self.px
        role = "Ви керуєте пулом" if self.data.is_owner else "Ви учасник пулу"
        self.add_text(self.left, px(46), role, theme.STRONG)
        self.add_text(
            self.left,
            px(68),
            f"{short_address(self.data.address)}, на рахунку "
            f"{format_ether(self.data.account_balance, 2)}",
            theme.SMALL,
            theme.MUTED,
        )
        leave = Link(self, self.right, px(47), "Вийти", self.app.disconnect)
        self.copy_link = Link(
            self, leave.x - px(24), px(47), "Скопіювати адресу", self.app.copy_address
        )
        self.register(self.copy_link)
        self.register(leave)

    def draw_tabs(self):
        px = self.px
        count = self.data.pending_count
        names = {
            "premium": "Внесок",
            "claim": "Моя заявка",
            "claims": f"Усі заявки ({count})" if count else "Усі заявки",
        }
        x = self.left
        for name, text in names.items():
            tab = Tab(
                self, x, px(110), text, lambda name=name: self.open_tab(name), name == self.tab
            )
            self.register(tab)
            x = tab.right + px(28)
        self.add_line(self.left, tab.bottom, self.content_width)
        return tab.bottom

    def draw_premium(self, y):
        px = self.px
        if self.data.premiums:
            title = f"Ваше покриття {format_ether(self.data.coverage)}"
            text = (
                f"Ви внесли {format_ether(self.data.premiums)}. "
                "Якщо щось станеться, можете попросити до суми покриття."
            )
        else:
            title = "Зробіть перший внесок"
            text = (
                f"Кожен внесок дає покриття, у {self.data.coverage_multiplier} разів "
                "більше за нього. Після цього ви зможете подавати заявки."
            )
        y = self.add_title(y, title, text) + px(24)
        self.add_text(self.left, y, "Скільки вносите", theme.STRONG)
        y = self.add_input(self.premium_field, y + px(26)) + px(10)
        x = self.left
        for amount in QUICK_AMOUNTS:
            button = self.add_button(
                x,
                y,
                f"{amount} ETH",
                lambda amount=amount: self.premium.set(amount),
                kind="plain",
                compact=True,
            )
            self.quick_buttons[amount] = button
            x = button.right + px(8)
        y = button.bottom + px(18)
        self.preview = self.add_text(self.left, y, "", color=theme.MUTED)
        self.update_preview()
        y += line_height(theme.BODY) + px(18)
        self.add_action(y, "Сплатити внесок", self.app.pay_premium)

    def update_preview(self):
        if self.preview is None:
            return
        value = self.premium.get().strip()
        for amount, button in self.quick_buttons.items():
            if button.selected != (amount == value):
                button.update_look(selected=amount == value)
        try:
            amount = parse_ether(value)
        except BlockchainError:
            amount = 0
        if amount < self.data.min_premium:
            text = f"Найменший внесок {format_ether(self.data.min_premium)}."
        elif amount >= self.data.account_balance:
            text = f"На вашому рахунку лише {format_ether(self.data.account_balance)}."
        else:
            accepted = min(amount, self.data.max_premium)
            coverage = self.data.coverage + accepted * self.data.coverage_multiplier
            text = f"Після внеску ваше покриття буде {format_ether(coverage)}."
            if amount > accepted:
                text = (
                    f"Найбільший внесок {format_ether(accepted)}. "
                    f"Решту {format_ether(amount - accepted)} пул одразу поверне."
                )
        self.itemconfigure(self.preview, text=text)

    def draw_claim(self, y):
        claim = self.data.own_pending_claim
        if claim is not None:
            self.draw_pending_claim(y, claim)
        elif self.data.coverage:
            self.draw_claim_form(y)
        else:
            self.draw_no_coverage(y)

    def draw_pending_claim(self, y, claim):
        y = self.add_title(
            y,
            "Ваша заявка чекає на рішення",
            f"Ви попросили {format_ether(claim.amount)}. Коли власник пулу схвалить заявку, "
            "гроші одразу надійдуть на ваш рахунок.",
        )
        quote = self.add_text(
            self.left, y + self.px(18), f"«{claim.description}»", width=self.content_width
        )
        self.add_action(
            self.bottom(quote) + self.px(24),
            "Перевірити рішення",
            self.app.check_claim,
            "plain",
        )

    def draw_no_coverage(self, y):
        y = self.add_title(
            y,
            "Покриття вичерпано" if self.data.premiums else "Спочатку потрібен внесок",
            "Щоб попросити про виплату, треба мати покриття. Його дає внесок, "
            f"навіть невеликий: від {format_ether(self.data.min_premium)}.",
        )
        self.add_action(
            y + self.px(24), "Перейти до внеску", lambda: self.open_tab("premium")
        )

    def draw_claim_form(self, y):
        px = self.px
        y = self.add_title(
            y,
            "Розкажіть, що сталося",
            "Власник пулу прочитає заявку й вирішить, чи виплатити гроші.",
        )
        y = self.add_input(self.description_field, y + px(18)) + px(4)
        self.counter = self.add_text(self.right, y, "", theme.SMALL, anchor="ne")
        self.update_counter()
        y += px(24)
        self.add_text(self.left, y, "Скільки потрібно", theme.STRONG)
        y = self.add_input(self.amount_field, y + px(26)) + px(10)
        coverage = format_amount(self.data.coverage, 18).replace("\u00a0", "")
        button = self.add_button(
            self.left,
            y,
            "Уся сума",
            lambda: self.claim_amount.set(coverage),
            kind="plain",
            compact=True,
        )
        self.claim_hint = self.add_text(
            button.right + px(12),
            button.y + button.height // 2,
            f"Доступно до {format_ether(self.data.coverage)}",
            anchor="w",
        )
        self.update_claim_hint()
        self.add_action(button.bottom + px(20), "Подати заявку", self.app.submit_claim)

    def update_claim_hint(self):
        if self.claim_hint is None:
            return
        try:
            exceeded = parse_ether(self.claim_amount.get()) > self.data.coverage
        except BlockchainError:
            exceeded = False
        self.itemconfigure(self.claim_hint, fill=theme.RED if exceeded else theme.MUTED)

    def on_description_change(self):
        self.say("")
        self.update_counter()

    def update_counter(self):
        if self.counter is None:
            return
        count = len(self.description_field.value)
        self.itemconfigure(
            self.counter,
            text=f"{count} із {MAX_DESCRIPTION}",
            fill=theme.RED if count > MAX_DESCRIPTION else theme.MUTED,
        )

    def draw_claims(self, y):
        px = self.px
        count = self.data.pending_count
        if count:
            verb = plural(count, "заявка чекає", "заявки чекають", "заявок чекають")
            title = f"{count} {verb} на рішення"
        elif self.data.claims:
            title = "Усі заявки розглянуто"
        else:
            title = "Заявок ще немає"
        item = self.add_text(self.left, y, title, theme.TITLE)
        self.register(Link(self, self.right, y + px(9), "Оновити", self.app.refresh))
        y = self.bottom(item) + px(8)
        bottom = self.winfo_height() - px(52)
        self.add_message(bottom + px(12))
        if not self.data.claims:
            self.add_text(
                self.left,
                y,
                "Коли хтось попросить про виплату, заявка з'явиться тут.",
                color=theme.MUTED,
                width=self.content_width,
            )
            return
        self.create_window(
            self.left,
            y,
            window=self.claims_list,
            anchor="nw",
            width=self.content_width + self.claims_list.bar_space,
            height=bottom - y,
        )
        self.claims_list.configure(
            width=self.content_width + self.claims_list.bar_space, height=bottom - y
        )
        self.update_idletasks()
        self.draw_claim_rows()

    def draw_claim_rows(self):
        rows = self.claims_list
        pending = [claim for claim in self.data.claims if claim.status == PENDING]
        reviewed = [claim for claim in self.data.claims if claim.status != PENDING]
        y = 0
        confirming = None
        for claim in pending + reviewed[::-1]:
            if y:
                rows.add_line(0, y, rows.content_width)
            top = y
            y = self.draw_claim_row(claim, y + self.px(16)) + self.px(16)
            if self.confirming and self.confirming[0] == claim.id:
                confirming = (top, y)
        rows.set_content_height(y)
        if confirming:
            rows.reveal(*confirming)

    def draw_claim_row(self, claim, y):
        rows = self.claims_list
        px = self.px
        right = rows.content_width
        pending = claim.status == PENDING
        amount = rows.add_text(
            right,
            y,
            format_ether(claim.amount),
            theme.CLAIM_AMOUNT,
            theme.INK if pending else theme.MUTED,
            anchor="ne",
        )
        description = rows.add_text(
            0,
            y,
            claim.description,
            theme.STRONG,
            width=rows.bbox(amount)[0] - px(20),
        )
        y = max(rows.bottom(description), rows.bottom(amount)) + px(2)
        own = claim.claimant == self.data.address
        author = "ваша заявка" if own else f"від {short_address(claim.claimant)}"
        status, color = STATUS_LABELS.get(claim.status, REJECTED_LABEL)
        rows.add_text(0, y, f"№{claim.id + 1}, {author}", theme.SMALL, theme.MUTED)
        rows.add_text(right, y, status, theme.SMALL_STRONG, color, anchor="ne")
        y += line_height(theme.SMALL)
        if self.data.is_owner and pending:
            y = self.draw_review(claim, own, y)
        return y

    def draw_review(self, claim, own, y):
        rows = self.claims_list
        px = self.px
        shortage = claim.amount - self.data.pool_balance
        note = None
        if own:
            note = "Власну заявку схвалити не можна."
        elif shortage > 0:
            note = f"У пулі бракує {format_ether(shortage)}, тому виплатити поки не можна."
        if note:
            item = rows.add_text(0, y + px(6), note, theme.SMALL, theme.MUTED)
            y = rows.bottom(item)
        y += px(10)

        if self.confirming and self.confirming[0] == claim.id:
            approve = self.confirming[1]
            question = "Відмовити? Змінити рішення потім не вийде."
            if approve:
                question = f"Виплатити {format_ether(claim.amount, 18)}? Скасувати це не вийде."
            item = rows.add_text(0, y, question, theme.STRONG, width=rows.content_width)
            y = rows.bottom(item) + px(8)
            actions = (
                (
                    "Так, виплатити" if approve else "Так, відмовити",
                    lambda: self.app.review(claim, approve),
                    "primary" if approve else "danger",
                    True,
                ),
                ("Повернутися", lambda: self.confirm(None), "plain", True),
            )
        else:
            actions = (
                (
                    "Виплатити",
                    lambda: self.confirm((claim.id, True)),
                    "primary",
                    note is None,
                ),
                ("Відмовити", lambda: self.confirm((claim.id, False)), "danger", True),
            )
        x = 0
        for text, command, kind, enabled in actions:
            button = Button(rows, x, y, text, command, kind, compact=True)
            self.register(button, enabled)
            x = button.right + px(8)
        return button.bottom

    def confirm(self, choice):
        self.confirming = choice
        self.say("")
        self.draw()
