"""ChatLedger core data layer.

Everything is stored in a local SQLite database on the user's own device.
No server, no account, no cloud. This module has no UI code, so it can be
tested on its own and reused by any interface.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    price REAL NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'PKR',
    stock INTEGER NOT NULL DEFAULT 0,
    low_stock_at INTEGER NOT NULL DEFAULT 5,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    product_id INTEGER REFERENCES products(id),
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    unit_price REAL NOT NULL,
    currency TEXT NOT NULL,
    amount_paid REAL NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'WhatsApp',
    note TEXT NOT NULL DEFAULT '',
    order_date TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    amount REAL NOT NULL,
    method TEXT NOT NULL DEFAULT 'Cash',
    note TEXT NOT NULL DEFAULT '',
    paid_at TEXT NOT NULL
);
"""

ORDER_STATUSES = ("paid", "partial", "unpaid")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return date.today().isoformat()


class ChatLedgerDB:
    """Small, friendly wrapper around the local SQLite database."""

    def __init__(self, path: str | Path = "chatledger.db"):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        if self.get_setting("default_currency") is None:
            self.set_setting("default_currency", "PKR")
        if self.get_setting("shop_name") is None:
            self.set_setting("shop_name", "My Shop")

    def close(self) -> None:
        self.conn.close()

    # ---------- settings ----------
    def get_setting(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    @property
    def default_currency(self) -> str:
        return self.get_setting("default_currency") or "PKR"

    # ---------- customers ----------
    def add_customer(self, name: str, phone: str = "", note: str = "") -> int:
        name = name.strip()
        if not name:
            raise ValueError("Customer name is required")
        cur = self.conn.execute(
            "INSERT INTO customers(name, phone, note, created_at) VALUES(?,?,?,?)",
            (name, phone.strip(), note.strip(), _now()),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def list_customers(self, search: str = "") -> list[dict]:
        if search.strip():
            like = f"%{search.strip()}%"
            rows = self.conn.execute(
                "SELECT * FROM customers WHERE name LIKE ? OR phone LIKE ? "
                "ORDER BY name COLLATE NOCASE",
                (like, like),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM customers ORDER BY name COLLATE NOCASE"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_customer(self, customer_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM customers WHERE id = ?", (customer_id,)
        ).fetchone()
        return dict(row) if row else None

    # ---------- products / stock ----------
    def add_product(
        self,
        name: str,
        price: float = 0,
        currency: str | None = None,
        stock: int = 0,
        low_stock_at: int = 5,
    ) -> int:
        name = name.strip()
        if not name:
            raise ValueError("Product name is required")
        if price < 0 or stock < 0:
            raise ValueError("Price and stock cannot be negative")
        cur = self.conn.execute(
            "INSERT INTO products(name, price, currency, stock, low_stock_at, created_at) "
            "VALUES(?,?,?,?,?,?)",
            (name, float(price), (currency or self.default_currency).upper(),
             int(stock), int(low_stock_at), _now()),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def list_products(self, search: str = "") -> list[dict]:
        if search.strip():
            rows = self.conn.execute(
                "SELECT * FROM products WHERE name LIKE ? ORDER BY name COLLATE NOCASE",
                (f"%{search.strip()}%",),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM products ORDER BY name COLLATE NOCASE"
            ).fetchall()
        return [dict(r) for r in rows]

    def adjust_stock(self, product_id: int, change: int) -> int:
        row = self.conn.execute(
            "SELECT stock FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        if row is None:
            raise ValueError("Product not found")
        new_stock = row["stock"] + int(change)
        if new_stock < 0:
            raise ValueError("Stock cannot go below zero")
        self.conn.execute(
            "UPDATE products SET stock = ? WHERE id = ?", (new_stock, product_id)
        )
        self.conn.commit()
        return new_stock

    def low_stock_products(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM products WHERE stock <= low_stock_at "
            "ORDER BY stock ASC, name COLLATE NOCASE"
        ).fetchall()
        return [dict(r) for r in rows]

    # ---------- orders & payments ----------
    @staticmethod
    def order_total(order: dict) -> float:
        return round(order["quantity"] * order["unit_price"], 2)

    @classmethod
    def order_status(cls, order: dict) -> str:
        total = cls.order_total(order)
        paid = round(order["amount_paid"], 2)
        if paid >= total:
            return "paid"
        if paid > 0:
            return "partial"
        return "unpaid"

    @classmethod
    def order_balance(cls, order: dict) -> float:
        return round(max(cls.order_total(order) - order["amount_paid"], 0), 2)

    def create_order(
        self,
        customer_id: int,
        item: str,
        quantity: int = 1,
        unit_price: float = 0,
        currency: str | None = None,
        amount_paid: float = 0,
        product_id: int | None = None,
        source: str = "WhatsApp",
        note: str = "",
        order_date: str | None = None,
    ) -> int:
        if self.get_customer(customer_id) is None:
            raise ValueError("Customer not found")
        item = item.strip()
        if not item:
            raise ValueError("Item name is required")
        if quantity <= 0:
            raise ValueError("Quantity must be at least 1")
        if unit_price < 0 or amount_paid < 0:
            raise ValueError("Price and amount paid cannot be negative")
        total = round(quantity * unit_price, 2)
        if amount_paid > total:
            raise ValueError("Amount paid cannot be more than the order total")

        if product_id is not None:
            row = self.conn.execute(
                "SELECT stock FROM products WHERE id = ?", (product_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Product not found")
            if row["stock"] < quantity:
                raise ValueError(
                    f"Not enough stock: only {row['stock']} left"
                )

        cur = self.conn.execute(
            "INSERT INTO orders(customer_id, product_id, item, quantity, unit_price, "
            "currency, amount_paid, source, note, order_date, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                customer_id, product_id, item, int(quantity), float(unit_price),
                (currency or self.default_currency).upper(), float(amount_paid),
                source.strip() or "WhatsApp", note.strip(),
                order_date or _today(), _now(),
            ),
        )
        order_id = int(cur.lastrowid)
        if product_id is not None:
            self.conn.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ?",
                (int(quantity), product_id),
            )
        if amount_paid > 0:
            self.conn.execute(
                "INSERT INTO payments(order_id, amount, method, note, paid_at) "
                "VALUES(?,?,?,?,?)",
                (order_id, float(amount_paid), "Cash", "Paid at order time", _now()),
            )
        self.conn.commit()
        return order_id

    def list_orders(self, status: str | None = None, limit: int = 200) -> list[dict]:
        rows = self.conn.execute(
            "SELECT o.*, c.name AS customer_name, c.phone AS customer_phone "
            "FROM orders o JOIN customers c ON c.id = o.customer_id "
            "ORDER BY o.order_date DESC, o.id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        orders = []
        for r in rows:
            order = dict(r)
            order["total"] = self.order_total(order)
            order["balance"] = self.order_balance(order)
            order["status"] = self.order_status(order)
            if status is None or order["status"] == status:
                orders.append(order)
        return orders

    def get_order(self, order_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT o.*, c.name AS customer_name, c.phone AS customer_phone "
            "FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.id = ?",
            (order_id,),
        ).fetchone()
        if row is None:
            return None
        order = dict(row)
        order["total"] = self.order_total(order)
        order["balance"] = self.order_balance(order)
        order["status"] = self.order_status(order)
        return order

    def record_payment(
        self, order_id: int, amount: float, method: str = "Cash", note: str = ""
    ) -> dict:
        order = self.get_order(order_id)
        if order is None:
            raise ValueError("Order not found")
        if amount <= 0:
            raise ValueError("Payment amount must be more than zero")
        if amount > order["balance"]:
            raise ValueError(
                f"Payment is more than the remaining balance ({order['balance']})"
            )
        self.conn.execute(
            "INSERT INTO payments(order_id, amount, method, note, paid_at) "
            "VALUES(?,?,?,?,?)",
            (order_id, float(amount), method.strip() or "Cash", note.strip(), _now()),
        )
        self.conn.execute(
            "UPDATE orders SET amount_paid = amount_paid + ? WHERE id = ?",
            (float(amount), order_id),
        )
        self.conn.commit()
        return self.get_order(order_id)

    def list_payments(self, order_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM payments WHERE order_id = ? ORDER BY paid_at, id",
            (order_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ---------- balances & sales ----------
    def customer_balances(self) -> list[dict]:
        """Outstanding balance per customer, grouped by currency."""
        rows = self.conn.execute(
            "SELECT c.id AS customer_id, c.name, c.phone, o.currency, "
            "SUM(o.quantity * o.unit_price - o.amount_paid) AS balance "
            "FROM customers c JOIN orders o ON o.customer_id = c.id "
            "GROUP BY c.id, o.currency HAVING balance > 0 "
            "ORDER BY balance DESC"
        ).fetchall()
        return [
            {**dict(r), "balance": round(r["balance"], 2)} for r in rows
        ]

    def total_outstanding(self) -> dict[str, float]:
        rows = self.conn.execute(
            "SELECT currency, SUM(quantity * unit_price - amount_paid) AS balance "
            "FROM orders GROUP BY currency HAVING balance > 0"
        ).fetchall()
        return {r["currency"]: round(r["balance"], 2) for r in rows}

    def sales_between(self, start: str, end: str) -> dict[str, dict]:
        """Sales totals per currency for an inclusive date range (YYYY-MM-DD)."""
        rows = self.conn.execute(
            "SELECT currency, COUNT(*) AS orders, "
            "SUM(quantity * unit_price) AS total, SUM(amount_paid) AS collected "
            "FROM orders WHERE order_date BETWEEN ? AND ? GROUP BY currency",
            (start, end),
        ).fetchall()
        return {
            r["currency"]: {
                "orders": r["orders"],
                "total": round(r["total"] or 0, 2),
                "collected": round(r["collected"] or 0, 2),
                "outstanding": round((r["total"] or 0) - (r["collected"] or 0), 2),
            }
            for r in rows
        }

    def sales_today(self, today: str | None = None) -> dict[str, dict]:
        day = today or _today()
        return self.sales_between(day, day)

    def sales_this_month(self, today: str | None = None) -> dict[str, dict]:
        day = date.fromisoformat(today) if today else date.today()
        start = day.replace(day=1).isoformat()
        return self.sales_between(start, day.isoformat())

    # ---------- export, backup, restore ----------
    def export_orders_csv(self, path: str | Path) -> Path:
        orders = self.list_orders(limit=100000)
        path = Path(path)
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "order_id", "date", "customer", "phone", "item", "quantity",
                "unit_price", "currency", "total", "amount_paid", "balance",
                "status", "source", "note",
            ])
            for o in reversed(orders):
                writer.writerow([
                    o["id"], o["order_date"], o["customer_name"],
                    o["customer_phone"], o["item"], o["quantity"],
                    o["unit_price"], o["currency"], o["total"],
                    o["amount_paid"], o["balance"], o["status"],
                    o["source"], o["note"],
                ])
        return path

    def export_customers_csv(self, path: str | Path) -> Path:
        balances: dict[int, list[str]] = {}
        for b in self.customer_balances():
            balances.setdefault(b["customer_id"], []).append(
                f"{b['currency']} {b['balance']:.2f}"
            )
        path = Path(path)
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["customer_id", "name", "phone", "note", "outstanding"])
            for c in self.list_customers():
                writer.writerow([
                    c["id"], c["name"], c["phone"], c["note"],
                    "; ".join(balances.get(c["id"], [])),
                ])
        return path

    def backup_json(self, path: str | Path) -> Path:
        data = {
            "app": "ChatLedger",
            "version": 1,
            "exported_at": _now(),
            "settings": {
                r["key"]: r["value"]
                for r in self.conn.execute("SELECT * FROM settings")
            },
            "customers": [dict(r) for r in self.conn.execute("SELECT * FROM customers")],
            "products": [dict(r) for r in self.conn.execute("SELECT * FROM products")],
            "orders": [dict(r) for r in self.conn.execute("SELECT * FROM orders")],
            "payments": [dict(r) for r in self.conn.execute("SELECT * FROM payments")],
        }
        path = Path(path)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def restore_json(self, path: str | Path) -> None:
        """Replace all local data with a ChatLedger backup file."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("app") != "ChatLedger":
            raise ValueError("This file is not a ChatLedger backup")
        with self.conn:
            for table in ("payments", "orders", "products", "customers", "settings"):
                self.conn.execute(f"DELETE FROM {table}")
            for key, value in data.get("settings", {}).items():
                self.conn.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?)", (key, value)
                )
            for table in ("customers", "products", "orders", "payments"):
                for row in data.get(table, []):
                    cols = list(row.keys())
                    placeholders = ", ".join("?" for _ in cols)
                    self.conn.execute(
                        f"INSERT INTO {table}({', '.join(cols)}) VALUES({placeholders})",
                        [row[c] for c in cols],
                    )


def whatsapp_reminder_url(phone: str, message: str) -> str:
    """Build a free wa.me link with a prefilled reminder message."""
    from urllib.parse import quote

    digits = "".join(ch for ch in phone if ch.isdigit())
    if digits.startswith("00"):
        digits = digits[2:]
    if not digits:
        raise ValueError("Customer phone number is missing")
    return f"https://wa.me/{digits}?text={quote(message)}"


def reminder_message(shop_name: str, customer_name: str, balances: list[dict]) -> str:
    amounts = ", ".join(
        f"{b['currency']} {b['balance']:,.2f}" for b in balances
    )
    return (
        f"Assalamualaikum {customer_name}, this is {shop_name}. "
        f"A friendly reminder: your remaining balance is {amounts}. "
        "Please pay whenever it is convenient. Thank you!"
    )
