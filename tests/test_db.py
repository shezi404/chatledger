import csv
import json

import pytest

from chatledger.db import (
    ChatLedgerDB,
    reminder_message,
    whatsapp_reminder_url,
)


@pytest.fixture()
def db(tmp_path):
    database = ChatLedgerDB(tmp_path / "test.db")
    yield database
    database.close()


def test_add_and_search_customers(db):
    ali = db.add_customer("Ali Raza", "+92 300 1234567")
    db.add_customer("Sara Khan", "+92 321 7654321")
    assert db.get_customer(ali)["name"] == "Ali Raza"
    assert [c["name"] for c in db.list_customers("sara")] == ["Sara Khan"]
    assert len(db.list_customers()) == 2
    with pytest.raises(ValueError):
        db.add_customer("   ")


def test_order_statuses_and_balances(db):
    customer = db.add_customer("Ali")
    unpaid = db.create_order(customer, "Shoes", quantity=2, unit_price=1500)
    partial = db.create_order(customer, "Shirt", unit_price=1000, amount_paid=400)
    paid = db.create_order(customer, "Cap", unit_price=500, amount_paid=500)

    assert db.get_order(unpaid)["status"] == "unpaid"
    assert db.get_order(unpaid)["balance"] == 3000
    assert db.get_order(partial)["status"] == "partial"
    assert db.get_order(partial)["balance"] == 600
    assert db.get_order(paid)["status"] == "paid"
    assert db.total_outstanding() == {"PKR": 3600}
    balances = db.customer_balances()
    assert balances[0]["name"] == "Ali"
    assert balances[0]["balance"] == 3600


def test_record_payment_until_paid(db):
    customer = db.add_customer("Ali")
    order = db.create_order(customer, "Shoes", unit_price=1000, amount_paid=250)
    updated = db.record_payment(order, 750, method="Bank transfer")
    assert updated["status"] == "paid"
    assert updated["balance"] == 0
    assert len(db.list_payments(order)) == 2
    with pytest.raises(ValueError):
        db.record_payment(order, 1)  # nothing left to pay


def test_order_decrements_stock_and_blocks_oversell(db):
    customer = db.add_customer("Ali")
    product = db.add_product("Shoes", price=1500, stock=3, low_stock_at=1)
    db.create_order(customer, "Shoes", quantity=2, unit_price=1500,
                    product_id=product)
    assert db.list_products()[0]["stock"] == 1
    assert [p["name"] for p in db.low_stock_products()] == ["Shoes"]
    with pytest.raises(ValueError):
        db.create_order(customer, "Shoes", quantity=5, unit_price=1500,
                        product_id=product)


def test_adjust_stock(db):
    product = db.add_product("Shirt", stock=2)
    assert db.adjust_stock(product, 10) == 12
    assert db.adjust_stock(product, -3) == 9
    with pytest.raises(ValueError):
        db.adjust_stock(product, -100)


def test_multi_currency_totals_are_grouped(db):
    customer = db.add_customer("Ali")
    db.create_order(customer, "Shoes", unit_price=1000, currency="PKR")
    db.create_order(customer, "Watch", unit_price=50, currency="USD",
                    amount_paid=20)
    assert db.total_outstanding() == {"PKR": 1000, "USD": 30}
    currencies = {b["currency"] for b in db.customer_balances()}
    assert currencies == {"PKR", "USD"}


def test_sales_today_and_month(db):
    customer = db.add_customer("Ali")
    db.create_order(customer, "A", unit_price=100, amount_paid=100,
                    order_date="2026-12-19")
    db.create_order(customer, "B", unit_price=200, amount_paid=50,
                    order_date="2026-12-01")
    db.create_order(customer, "C", unit_price=999, order_date="2026-11-30")

    today = db.sales_today("2026-12-19")["PKR"]
    assert today == {"orders": 1, "total": 100, "collected": 100,
                     "outstanding": 0}
    month = db.sales_this_month("2026-12-19")["PKR"]
    assert month["orders"] == 2
    assert month["total"] == 300
    assert month["collected"] == 150
    assert month["outstanding"] == 150


def test_csv_export(db, tmp_path):
    customer = db.add_customer("Ali", "+923001234567")
    db.create_order(customer, "Shoes", quantity=2, unit_price=1500,
                    amount_paid=1000)
    orders_csv = db.export_orders_csv(tmp_path / "orders.csv")
    rows = list(csv.DictReader(orders_csv.open(encoding="utf-8")))
    assert rows[0]["customer"] == "Ali"
    assert rows[0]["total"] == "3000.0"
    assert rows[0]["status"] == "partial"

    customers_csv = db.export_customers_csv(tmp_path / "customers.csv")
    rows = list(csv.DictReader(customers_csv.open(encoding="utf-8")))
    assert rows[0]["outstanding"] == "PKR 2000.00"


def test_backup_and_restore_round_trip(db, tmp_path):
    customer = db.add_customer("Ali", "+923001234567")
    product = db.add_product("Shoes", price=1500, stock=4)
    db.create_order(customer, "Shoes", unit_price=1500, amount_paid=500,
                    product_id=product)
    backup = db.backup_json(tmp_path / "backup.json")
    data = json.loads(backup.read_text(encoding="utf-8"))
    assert data["app"] == "ChatLedger"

    other = ChatLedgerDB(tmp_path / "other.db")
    other.restore_json(backup)
    assert other.total_outstanding() == {"PKR": 1000}
    assert other.list_customers()[0]["name"] == "Ali"
    assert other.list_products()[0]["stock"] == 3
    other.close()


def test_restore_rejects_wrong_file(db, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"app": "SomethingElse"}), encoding="utf-8")
    with pytest.raises(ValueError):
        db.restore_json(bad)


def test_default_currency_setting(db):
    assert db.default_currency == "PKR"
    db.set_setting("default_currency", "USD")
    customer = db.add_customer("Ali")
    order = db.create_order(customer, "Watch", unit_price=50)
    assert db.get_order(order)["currency"] == "USD"


def test_whatsapp_reminder_url_and_message():
    url = whatsapp_reminder_url("+92 300-1234567", "Hello Ali, balance PKR 500")
    assert url.startswith("https://wa.me/923001234567?text=")
    assert "Hello%20Ali" in url
    with pytest.raises(ValueError):
        whatsapp_reminder_url("", "hi")

    message = reminder_message(
        "My Shop", "Ali", [{"currency": "PKR", "balance": 1500}]
    )
    assert "Ali" in message and "PKR 1,500.00" in message
