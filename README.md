# ChatLedger

**WhatsApp orders, udhaar (credit) and stock — tracked on your own phone or laptop. No server, no account, no monthly fee.**

Millions of small shops and online sellers around the world take orders on WhatsApp, write sales in notebooks, manage stock from memory, and chase payments from chat screenshots. Orders get lost. Prices get forgotten. Nobody is sure who still owes money.

ChatLedger fixes that with one simple, free, open-source app:

- 📦 **Orders** — record a WhatsApp/Instagram/shop order in seconds: customer, item, quantity, price, paid or udhaar
- 💸 **Udhaar tracking** — see exactly who owes you, how much, and in which currency
- 💬 **WhatsApp reminders** — one tap opens WhatsApp with a polite payment reminder already written
- 🧾 **Payments** — record part-payments until an order is fully paid
- 📊 **Dashboard** — today's sales, this month's sales, total outstanding, low-stock warnings
- 🏪 **Stock** — products with quantities that decrease automatically when you sell
- 🌍 **Multi-currency** — PKR, USD, EUR, INR and more; totals are grouped per currency, never fake-converted
- 🔒 **Private by design** — records live in a local SQLite database on *your* device. Nothing is uploaded anywhere
- 📤 **Your data is yours** — export orders/customers to CSV, back up everything to one JSON file, restore it on a new device
- 📱💻 **Mobile + laptop** — one Python codebase (Flet) runs on Android, Windows, macOS, Linux and the web, fully offline

## Screenshots

> Screenshots and a demo GIF will be added with the first release. Want to help? Run the app, take clean screenshots, and open a pull request!

## Quick start (laptop / desktop)

Requires Python 3.10+.

**Windows (easiest):** unzip, open the folder, and double-click `RUN-WINDOWS.bat`. It sets everything up the first time and opens the app. No commands needed.

```bash
git clone https://github.com/<your-username>/chatledger.git
cd chatledger
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

## Run in the browser (web demo)

```bash
flet run --web main.py
```

Then open the local address Flet prints. Note: in web mode the database is stored on the machine running the server, so for real shop use, install the mobile/desktop app so records stay on your own device.

## Build downloadable apps

ChatLedger uses [Flet](https://flet.dev) packaging:

```bash
# Android APK (needs Android SDK / Flutter toolchain)
flet build apk

# Windows app
flet build windows

# macOS app
flet build macos

# Linux app
flet build linux
```

Publish the built files under **GitHub Releases** so anyone can download and install ChatLedger without touching code.

## How it works

```
main.py            Flet user interface (Home, Orders, Customers, Stock, Settings)
chatledger/db.py   Core data layer: SQLite schema, orders, payments,
                   balances, sales, CSV export, JSON backup/restore
tests/             pytest suite for the core layer
```

The core layer has no UI code, so it is fully unit-tested and easy to reuse or extend. WhatsApp reminders use free `wa.me` links — no WhatsApp Business API account or fees needed.

## Run the tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Roadmap

- [ ] Screenshots + demo GIF, first GitHub Release (APK + Windows)
- [ ] Search and filters on Orders/Customers screens
- [ ] Edit/delete for customers, products and orders
- [ ] Optional sync through the user's own Google Drive (still no central server)
- [ ] More languages (Urdu, Hindi, Arabic, Spanish, Portuguese…)
- [ ] Sales charts and monthly PDF/CSV reports
- [ ] Barcode scanning for stock

## Contributing

Issues and pull requests are welcome — especially from shopkeepers and online sellers who can say what would make ChatLedger more useful in real daily work. Please run `pytest` before opening a PR.

## License

[MIT](LICENSE) — free to use, copy and improve.

---

Made with Python by [Shahzad Ahmad Khan](https://www.linkedin.com/in/shahzad-ahmad-khan-830505457/) for small sellers everywhere. If ChatLedger helps your business, a ⭐ on GitHub means a lot.
