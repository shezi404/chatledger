"""ChatLedger app (Python + Flet).

One codebase for Android, Windows, macOS, Linux and the web.
All records live in a local SQLite file on the user's own device.
"""

import os
from pathlib import Path

import flet as ft

from chatledger.db import ChatLedgerDB, reminder_message, whatsapp_reminder_url

CURRENCIES = ["PKR", "USD", "EUR", "GBP", "INR", "AED", "SAR", "BDT", "NGN", "KES"]


def data_dir() -> Path:
    """Folder where the local database and exports are kept."""
    storage = os.environ.get("FLET_APP_STORAGE_DATA")
    folder = Path(storage) if storage else Path.home() / ".chatledger"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def money(currency: str, amount: float) -> str:
    return f"{currency} {amount:,.2f}"


def main(page: ft.Page):
    page.title = "ChatLedger"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 16
    page.scroll = ft.ScrollMode.AUTO

    db = ChatLedgerDB(data_dir() / "chatledger.db")
    content = ft.Column(spacing=12)

    def snack(text: str):
        page.open(ft.SnackBar(ft.Text(text)))

    def field(label, value="", keyboard=None, expand=False):
        return ft.TextField(
            label=label, value=value, keyboard_type=keyboard, expand=expand,
            border_radius=10,
        )

    def number_field(label, value=""):
        return field(label, value, ft.KeyboardType.NUMBER)

    def parse_number(control, label, allow_zero=True):
        try:
            value = float(control.value or 0)
        except ValueError:
            raise ValueError(f"{label} must be a number")
        if value < 0 or (value == 0 and not allow_zero):
            raise ValueError(f"{label} must be more than zero")
        return value

    def card(title, body_controls, icon=None):
        return ft.Card(
            content=ft.Container(
                padding=16,
                content=ft.Column(
                    [ft.Row([ft.Icon(icon)] if icon else [] +
                            [ft.Text(title, size=17, weight=ft.FontWeight.BOLD)])]
                    + body_controls,
                    spacing=8,
                ),
            )
        )

    def dialog(title, controls, on_save, save_text="Save"):
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text(title),
            content=ft.Column(controls, tight=True, spacing=10,
                              scroll=ft.ScrollMode.AUTO, width=340),
            actions=[
                ft.TextButton("Cancel", on_click=lambda e: page.close(dlg)),
                ft.FilledButton(save_text, on_click=lambda e: save()),
            ],
        )

        def save():
            try:
                on_save()
            except ValueError as err:
                snack(str(err))
                return
            page.close(dlg)
            refresh()

        page.open(dlg)

    # ---------------- Dashboard ----------------
    def dashboard_view():
        today = db.sales_today()
        month = db.sales_this_month()
        outstanding = db.total_outstanding()
        low = db.low_stock_products()
        balances = db.customer_balances()

        def sales_lines(sales):
            if not sales:
                return [ft.Text("No sales yet.")]
            return [
                ft.Text(
                    f"{cur}: {s['orders']} order(s), sold {money(cur, s['total'])}, "
                    f"collected {money(cur, s['collected'])}"
                )
                for cur, s in sales.items()
            ]

        controls = [
            ft.Text(db.get_setting("shop_name") or "My Shop",
                    size=24, weight=ft.FontWeight.BOLD),
            ft.Text("WhatsApp orders, udhaar and stock — on your device only."),
            card("Today's sales", sales_lines(today), ft.Icons.TODAY),
            card("This month", sales_lines(month), ft.Icons.CALENDAR_MONTH),
            card(
                "Total outstanding (udhaar)",
                [ft.Text(money(c, a), size=16) for c, a in outstanding.items()]
                or [ft.Text("Nothing outstanding. Great!")],
                ft.Icons.ACCOUNT_BALANCE_WALLET,
            ),
            card(
                "Low stock",
                [ft.Text(f"{p['name']}: {p['stock']} left") for p in low]
                or [ft.Text("Stock looks fine.")],
                ft.Icons.INVENTORY_2,
            ),
            card(
                "Customers who owe money",
                [
                    ft.Text(f"{b['name']}: {money(b['currency'], b['balance'])}")
                    for b in balances[:10]
                ] or [ft.Text("No one owes money right now.")],
                ft.Icons.PEOPLE,
            ),
        ]
        return controls

    # ---------------- Orders ----------------
    def add_order_dialog():
        customers = db.list_customers()
        if not customers:
            snack("Add a customer first, then create the order.")
            return
        products = db.list_products()
        customer_dd = ft.Dropdown(
            label="Customer",
            options=[ft.dropdown.Option(str(c["id"]), c["name"]) for c in customers],
            value=str(customers[0]["id"]),
        )
        product_dd = ft.Dropdown(
            label="Product from stock (optional)",
            options=[ft.dropdown.Option("", "None / type item manually")] +
                    [ft.dropdown.Option(str(p["id"]),
                                        f"{p['name']} ({p['stock']} in stock)")
                     for p in products],
            value="",
        )
        item = field("Item name")
        qty = number_field("Quantity", "1")
        price = number_field("Price per item")
        paid = number_field("Amount paid now", "0")
        currency = ft.Dropdown(
            label="Currency",
            options=[ft.dropdown.Option(c) for c in CURRENCIES],
            value=db.default_currency,
        )
        source = ft.Dropdown(
            label="Order came from",
            options=[ft.dropdown.Option(s) for s in
                     ["WhatsApp", "Instagram", "Facebook", "Shop visit", "Phone", "Other"]],
            value="WhatsApp",
        )
        note = field("Note (optional)")

        def fill_from_product(e):
            if product_dd.value:
                product = next(p for p in products if str(p["id"]) == product_dd.value)
                item.value = product["name"]
                price.value = str(product["price"])
                currency.value = product["currency"]
                page.update()

        product_dd.on_change = fill_from_product

        def save():
            db.create_order(
                customer_id=int(customer_dd.value),
                item=item.value,
                quantity=int(parse_number(qty, "Quantity", allow_zero=False)),
                unit_price=parse_number(price, "Price"),
                currency=currency.value,
                amount_paid=parse_number(paid, "Amount paid"),
                product_id=int(product_dd.value) if product_dd.value else None,
                source=source.value,
                note=note.value,
            )
            snack("Order saved.")

        dialog("New order",
               [customer_dd, product_dd, item, qty, price, paid,
                currency, source, note], save)

    def payment_dialog(order):
        amount = number_field(
            f"Amount (remaining {money(order['currency'], order['balance'])})",
            str(order["balance"]),
        )
        method = ft.Dropdown(
            label="Method",
            options=[ft.dropdown.Option(m) for m in
                     ["Cash", "Bank transfer", "JazzCash", "EasyPaisa", "Card", "Other"]],
            value="Cash",
        )

        def save():
            db.record_payment(order["id"], parse_number(amount, "Amount", False),
                              method=method.value)
            snack("Payment recorded.")

        dialog(f"Payment from {order['customer_name']}", [amount, method], save,
               save_text="Record payment")

    def orders_view():
        controls = [
            ft.Row([
                ft.Text("Orders", size=22, weight=ft.FontWeight.BOLD, expand=True),
                ft.FilledButton("New order", icon=ft.Icons.ADD,
                                on_click=lambda e: add_order_dialog()),
            ])
        ]
        orders = db.list_orders()
        if not orders:
            controls.append(ft.Text("No orders yet. Tap New order to add your first."))
        status_colors = {"paid": ft.Colors.GREEN, "partial": ft.Colors.ORANGE,
                         "unpaid": ft.Colors.RED}
        for o in orders:
            lines = [
                ft.Text(
                    f"{o['item']} x{o['quantity']} — {money(o['currency'], o['total'])}",
                    weight=ft.FontWeight.BOLD,
                ),
                ft.Text(f"{o['customer_name']} • {o['order_date']} • via {o['source']}"),
                ft.Text(
                    f"Paid {money(o['currency'], o['amount_paid'])} • "
                    f"Remaining {money(o['currency'], o['balance'])}",
                    color=status_colors[o["status"]],
                ),
            ]
            if o["note"]:
                lines.append(ft.Text(o["note"], italic=True))
            if o["balance"] > 0:
                lines.append(ft.OutlinedButton(
                    "Record payment", icon=ft.Icons.PAYMENTS,
                    on_click=lambda e, order=o: payment_dialog(order),
                ))
            controls.append(card(o["status"].title(), lines, ft.Icons.RECEIPT_LONG))
        return controls

    # ---------------- Customers ----------------
    def add_customer_dialog():
        name = field("Customer name")
        phone = field("WhatsApp number (with country code)", keyboard=ft.KeyboardType.PHONE)
        note = field("Note (optional)")

        def save():
            db.add_customer(name.value, phone.value, note.value)
            snack("Customer saved.")

        dialog("New customer", [name, phone, note], save)

    def remind(customer_balances):
        first = customer_balances[0]
        try:
            message = reminder_message(
                db.get_setting("shop_name") or "My Shop",
                first["name"], customer_balances,
            )
            page.launch_url(whatsapp_reminder_url(first["phone"], message))
        except ValueError as err:
            snack(str(err))

    def customers_view():
        controls = [
            ft.Row([
                ft.Text("Customers", size=22, weight=ft.FontWeight.BOLD, expand=True),
                ft.FilledButton("New customer", icon=ft.Icons.PERSON_ADD,
                                on_click=lambda e: add_customer_dialog()),
            ])
        ]
        balances_by_customer = {}
        for b in db.customer_balances():
            balances_by_customer.setdefault(b["customer_id"], []).append(b)

        customers = db.list_customers()
        if not customers:
            controls.append(ft.Text("No customers yet. Tap New customer to add one."))
        for c in customers:
            balances = balances_by_customer.get(c["id"], [])
            lines = []
            if c["phone"]:
                lines.append(ft.Text(c["phone"]))
            if balances:
                lines.append(ft.Text(
                    "Owes " + ", ".join(money(b["currency"], b["balance"])
                                         for b in balances),
                    color=ft.Colors.RED, weight=ft.FontWeight.BOLD,
                ))
                lines.append(ft.OutlinedButton(
                    "WhatsApp reminder", icon=ft.Icons.CHAT,
                    on_click=lambda e, bs=balances: remind(bs),
                ))
            else:
                lines.append(ft.Text("No balance due.", color=ft.Colors.GREEN))
            controls.append(card(c["name"], lines, ft.Icons.PERSON))
        return controls

    # ---------------- Stock ----------------
    def add_product_dialog():
        name = field("Product name")
        price = number_field("Price", "0")
        stock = number_field("Stock quantity", "0")
        low_at = number_field("Warn when stock is at or below", "5")

        def save():
            db.add_product(
                name.value,
                price=parse_number(price, "Price"),
                stock=int(parse_number(stock, "Stock")),
                low_stock_at=int(parse_number(low_at, "Low stock level")),
            )
            snack("Product saved.")

        dialog("New product", [name, price, stock, low_at], save)

    def adjust_dialog(product):
        change = number_field("Change (+10 to add, -2 to remove)")

        def save():
            try:
                value = int(float(change.value))
            except (TypeError, ValueError):
                raise ValueError("Enter a whole number like 10 or -2")
            db.adjust_stock(product["id"], value)
            snack("Stock updated.")

        dialog(f"Adjust stock: {product['name']}", [change], save)

    def stock_view():
        controls = [
            ft.Row([
                ft.Text("Stock", size=22, weight=ft.FontWeight.BOLD, expand=True),
                ft.FilledButton("New product", icon=ft.Icons.ADD,
                                on_click=lambda e: add_product_dialog()),
            ])
        ]
        products = db.list_products()
        if not products:
            controls.append(ft.Text("No products yet. Add what you sell."))
        for p in products:
            low = p["stock"] <= p["low_stock_at"]
            controls.append(card(p["name"], [
                ft.Text(f"Price {money(p['currency'], p['price'])}"),
                ft.Text(f"{p['stock']} in stock" + (" — low!" if low else ""),
                        color=ft.Colors.RED if low else None,
                        weight=ft.FontWeight.BOLD if low else None),
                ft.OutlinedButton("Adjust stock", icon=ft.Icons.TUNE,
                                  on_click=lambda e, prod=p: adjust_dialog(prod)),
            ], ft.Icons.INVENTORY_2))
        return controls

    # ---------------- Settings / backup ----------------
    def settings_view():
        shop = field("Shop / business name", db.get_setting("shop_name") or "")
        currency = ft.Dropdown(
            label="Default currency",
            options=[ft.dropdown.Option(c) for c in CURRENCIES],
            value=db.default_currency,
        )

        def save_settings(e):
            db.set_setting("shop_name", shop.value.strip() or "My Shop")
            db.set_setting("default_currency", currency.value)
            snack("Settings saved.")
            refresh()

        def export(kind):
            folder = data_dir() / "exports"
            folder.mkdir(exist_ok=True)
            if kind == "orders":
                path = db.export_orders_csv(folder / "chatledger-orders.csv")
            elif kind == "customers":
                path = db.export_customers_csv(folder / "chatledger-customers.csv")
            else:
                path = db.backup_json(folder / "chatledger-backup.json")
            snack(f"Saved to {path}")

        picker = ft.FilePicker(
            on_result=lambda e: restore(e.files[0].path) if e.files else None
        )
        page.overlay.append(picker)

        def restore(path):
            try:
                db.restore_json(path)
            except Exception as err:  # show a friendly message, keep data safe
                snack(f"Restore failed: {err}")
                return
            snack("Backup restored.")
            refresh()

        return [
            ft.Text("Settings & backup", size=22, weight=ft.FontWeight.BOLD),
            card("Your business", [
                shop, currency,
                ft.FilledButton("Save settings", on_click=save_settings),
            ], ft.Icons.STORE),
            card("Export & backup", [
                ft.Text("Your records stay on this device. Keep a backup file "
                        "somewhere safe, and restore it on a new phone or laptop."),
                ft.OutlinedButton("Export orders (CSV)", icon=ft.Icons.TABLE_VIEW,
                                  on_click=lambda e: export("orders")),
                ft.OutlinedButton("Export customers (CSV)", icon=ft.Icons.PEOPLE,
                                  on_click=lambda e: export("customers")),
                ft.OutlinedButton("Download full backup (JSON)", icon=ft.Icons.BACKUP,
                                  on_click=lambda e: export("backup")),
                ft.OutlinedButton("Restore from backup file", icon=ft.Icons.RESTORE,
                                  on_click=lambda e: picker.pick_files(
                                      allowed_extensions=["json"])),
            ], ft.Icons.SECURITY),
            card("About", [
                ft.Text("ChatLedger 1.0 — free and open source (MIT). "
                        "Made for small shops and online sellers everywhere."),
            ], ft.Icons.INFO),
        ]

    views = [dashboard_view, orders_view, customers_view, stock_view, settings_view]

    def refresh():
        content.controls = views[page.navigation_bar.selected_index]()
        page.update()

    def on_nav(e):
        refresh()

    page.navigation_bar = ft.NavigationBar(
        selected_index=0,
        on_change=on_nav,
        destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.DASHBOARD, label="Home"),
            ft.NavigationBarDestination(icon=ft.Icons.RECEIPT_LONG, label="Orders"),
            ft.NavigationBarDestination(icon=ft.Icons.PEOPLE, label="Customers"),
            ft.NavigationBarDestination(icon=ft.Icons.INVENTORY_2, label="Stock"),
            ft.NavigationBarDestination(icon=ft.Icons.SETTINGS, label="Settings"),
        ],
    )
    page.add(content)
    refresh()


if __name__ == "__main__":
    ft.app(target=main)
