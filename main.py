import os
import csv
import hashlib
import sqlite3
from datetime import datetime, timedelta

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.tabbedpanel import TabbedPanel, TabbedPanelItem
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.uix.popup import Popup
from kivy.utils import platform


APP_BRAND = "ALPHA NUTRITION"
APP_CREATOR = "Created by Vipin Chauhan"
APP_CONTACT = "Contact: 9761100077 | Bijnor, UP"
TRIAL_DAYS = 7
LICENSE_SALT = "ALPHA_NUTRITION_VIPIN_9761100077_SALT"


def show_message(title, msg):
    box = BoxLayout(orientation="vertical", padding=15, spacing=10)
    lbl = Label(text=msg, text_size=(420, None), halign="center", valign="middle")
    btn = Button(text="OK", size_hint_y=None, height=45)
    box.add_widget(lbl)
    box.add_widget(btn)
    pop = Popup(title=title, content=box, size_hint=(0.85, 0.45))
    btn.bind(on_press=pop.dismiss)
    pop.open()


class LicenseManager:
    def __init__(self, db_path):
        self.db_path = db_path
        self._init_table()

    def _init_table(self):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS license_info (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                machine_code TEXT,
                first_run TEXT,
                activated INTEGER DEFAULT 0,
                license_key TEXT
            )
        """)
        conn.commit()
        conn.close()

    def get_machine_code(self):
        # Android/Linux/Windows पहचान के आधार पर मशीन कोड तैयार करना
        raw_parts = [
            platform,
            os.environ.get("ANDROID_ARGUMENT", ""),
            os.environ.get("USER", ""),
            os.environ.get("COMPUTERNAME", ""),
            APP_BRAND,
        ]
        try:
            if os.path.exists("/sys/class/net/wlan0/address"):
                with open("/sys/class/net/wlan0/address", "r") as f:
                    raw_parts.append(f.read().strip())
        except Exception:
            pass

        raw_str = "|".join(raw_parts)
        digest = hashlib.sha256(raw_str.encode("utf-8")).hexdigest().upper()
        return f"AN-{digest[:4]}-{digest[4:8]}-{digest[8:12]}"

    @staticmethod
    def generate_key_for_machine(machine_code):
        clean_code = machine_code.strip().upper()
        payload = f"{clean_code}::{LICENSE_SALT}".encode("utf-8")
        h = hashlib.sha256(payload).hexdigest().upper()
        return f"KEY-{h[:4]}-{h[4:8]}-{h[8:12]}"

    def check_status(self):
        m_code = self.get_machine_code()
        now = datetime.now()
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT machine_code, first_run, activated, license_key FROM license_info WHERE id = 1")
        row = cur.fetchone()

        if not row:
            first_run_str = now.isoformat()
            cur.execute(
                "INSERT INTO license_info (id, machine_code, first_run, activated, license_key) VALUES (1, ?, ?, 0, '')",
                (m_code, first_run_str),
            )
            conn.commit()
            conn.close()
            return True, f"Trial Active (Day 1/{TRIAL_DAYS})"

        _, first_run_str, activated, _ = row
        conn.close()

        if activated == 1:
            return True, "Licensed Full Version"

        try:
            first_dt = datetime.fromisoformat(first_run_str)
        except Exception:
            first_dt = now

        expiry_dt = first_dt + timedelta(days=TRIAL_DAYS)
        remaining = (expiry_dt - now).total_seconds()
        if remaining > 0:
            days_left = max(1, int(remaining // 86400) + (1 if remaining % 86400 > 0 else 0))
            return True, f"Trial Active ({days_left} days left)"

        return False, "7-Day Trial Expired. Please activate license key."

    def activate_key(self, entered_key):
        m_code = self.get_machine_code()
        expected = self.generate_key_for_machine(m_code)
        if entered_key.strip().upper() == expected:
            conn = sqlite3.connect(self.db_path)
            cur = conn.cursor()
            cur.execute(
                "UPDATE license_info SET machine_code = ?, activated = 1, license_key = ? WHERE id = 1",
                (m_code, entered_key.strip().upper()),
            )
            conn.commit()
            conn.close()
            return True
        return False


class DatabaseManager:
    def __init__(self, db_path):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                mrp REAL NOT NULL,
                cost_price REAL NOT NULL,
                stock INTEGER NOT NULL DEFAULT 0
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS bills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                customer_name TEXT,
                product_name TEXT NOT NULL,
                qty INTEGER NOT NULL,
                mrp REAL NOT NULL,
                discount_pct REAL NOT NULL,
                selling_price REAL NOT NULL,
                total_amount REAL NOT NULL,
                net_profit REAL NOT NULL
            )
        """)
        conn.commit()
        conn.close()

    def add_or_update_product(self, name, mrp, cost_price, stock):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT id, stock FROM products WHERE LOWER(name) = LOWER(?)", (name,))
        existing = cur.fetchone()
        if existing:
            new_stock = existing[1] + stock
            cur.execute(
                "UPDATE products SET name = ?, mrp = ?, cost_price = ?, stock = ? WHERE id = ?",
                (name, mrp, cost_price, new_stock, existing[0]),
            )
        else:
            cur.execute(
                "INSERT INTO products (name, mrp, cost_price, stock) VALUES (?, ?, ?, ?)",
                (name, mrp, cost_price, stock),
            )
        conn.commit()
        conn.close()

    def get_products(self):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT id, name, mrp, cost_price, stock FROM products ORDER BY name ASC")
        rows = cur.fetchall()
        conn.close()
        return rows

    def create_bill(self, customer_name, product_name, qty, discount_pct):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT id, name, mrp, cost_price, stock FROM products WHERE LOWER(name) = LOWER(?)", (product_name,))
        prod = cur.fetchone()
        if not prod:
            conn.close()
            return False, "Item not found in stock."

        _, actual_name, mrp, cost_price, stock = prod
        if qty <= 0 or qty > stock:
            conn.close()
            return False, f"Insufficient stock! Available: {stock}"

        disc = max(0.0, min(100.0, discount_pct))
        selling_price = round(mrp * (1.0 - disc / 100.0), 2)
        total_amount = round(selling_price * qty, 2)
        net_profit = round((selling_price - cost_price) * qty, 2)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cust = customer_name.strip() if customer_name.strip() else "Walk-in Customer"

        cur.execute("UPDATE products SET stock = ? WHERE LOWER(name) = LOWER(?)", (stock - qty, actual_name))
        cur.execute(
            """
            INSERT INTO bills
            (created_at, customer_name, product_name, qty, mrp, discount_pct, selling_price, total_amount, net_profit)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (now_str, cust, actual_name, qty, mrp, disc, selling_price, total_amount, net_profit),
        )
        conn.commit()
        conn.close()
        return True, (
            f"Bill Saved!\nCustomer: {cust}\nItem: {actual_name} x {qty}\n"
            f"MRP: Rs.{mrp:.2f} | Disc: {disc:.1f}%\n"
            f"Net Rate: Rs.{selling_price:.2f}\nTotal: Rs.{total_amount:.2f}\n"
            f"Net Profit: Rs.{net_profit:.2f}"
        )

    def get_sales_summary(self):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*), COALESCE(SUM(total_amount), 0), COALESCE(SUM(net_profit), 0) FROM bills")
        count, total_sales, total_profit = cur.fetchone()
        cur.execute(
            "SELECT id, created_at, customer_name, product_name, qty, total_amount, net_profit FROM bills ORDER BY id DESC LIMIT 30"
        )
        recent = cur.fetchall()
        conn.close()
        return count, float(total_sales), float(total_profit), recent

    def export_bills_csv(self, out_csv_path):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute(
            "SELECT id, created_at, customer_name, product_name, qty, mrp, discount_pct, selling_price, total_amount, net_profit FROM bills ORDER BY id ASC"
        )
        rows = cur.fetchall()
        conn.close()

        with open(out_csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Bill_ID", "Date_Time", "Customer", "Product", "Qty",
                "MRP", "Discount_Pct", "Selling_Rate", "Total_Amount", "Net_Profit"
            ])
            writer.writerows(rows)
        return len(rows)


class ActivationScreen(BoxLayout):
    def __init__(self, license_mgr, on_unlocked, **kwargs):
        super().__init__(orientation="vertical", padding=20, spacing=12, **kwargs)
        self.license_mgr = license_mgr
        self.on_unlocked = on_unlocked

        self.add_widget(Label(text=APP_BRAND, font_size="24sp", bold=True, size_hint_y=None, height=45))
        self.add_widget(Label(text="7-Day Trial Expired — License Activation Required", size_hint_y=None, height=35))

        m_code = self.license_mgr.get_machine_code()
        self.add_widget(Label(text="Machine ID:", size_hint_y=None, height=28))
        self.machine_input = TextInput(text=m_code, readonly=True, multiline=False, size_hint_y=None, height=45)
        self.add_widget(self.machine_input)

        self.add_widget(Label(text="Enter Activation Key:", size_hint_y=None, height=28))
        self.key_input = TextInput(hint_text="KEY-XXXX-XXXX-XXXX", multiline=False, size_hint_y=None, height=45)
        self.add_widget(self.key_input)

        btn_activate = Button(text="Activate App", size_hint_y=None, height=50)
        btn_activate.bind(on_press=self._activate)
        self.add_widget(btn_activate)

        self.add_widget(Label(text=f"{APP_CREATOR} | {APP_CONTACT}", size_hint_y=None, height=35))

    def _activate(self, _instance):
        if self.license_mgr.activate_key(self.key_input.text):
            show_message("Success", "License Activated Successfully!")
            self.on_unlocked()
        else:
            show_message("Invalid Key", "Activation key does not match this Machine ID.")


class MainBillingLayout(BoxLayout):
    def __init__(self, db_mgr, license_mgr, status_text, data_dir, **kwargs):
        super().__init__(orientation="vertical", padding=10, spacing=8, **kwargs)
        self.db_mgr = db_mgr
        self.license_mgr = license_mgr
        self.data_dir = data_dir

        header = BoxLayout(orientation="vertical", size_hint_y=None, height=65)
        header.add_widget(Label(text=f"{APP_BRAND}  |  {status_text}", font_size="18sp", bold=True))
        header.add_widget(Label(text=f"{APP_CREATOR} ({APP_CONTACT})", font_size="12sp"))
        self.add_widget(header)

        tabs = TabbedPanel(do_default_tab=False)

        # Tab 1: Billing POS
        tab_pos = TabbedPanelItem(text="POS Billing")
        tab_pos.add_widget(self._build_pos_tab())
        tabs.add_widget(tab_pos)

        # Tab 2: Stock
        tab_stock = TabbedPanelItem(text="Stock")
        tab_stock.add_widget(self._build_stock_tab())
        tabs.add_widget(tab_stock)

        # Tab 3: Reports & License
        tab_rep = TabbedPanelItem(text="Reports")
        tab_rep.add_widget(self._build_reports_tab())
        tabs.add_widget(tab_rep)

        self.add_widget(tabs)
        self.refresh_stock_list()
        self.refresh_reports()

    def _build_pos_tab(self):
        layout = BoxLayout(orientation="vertical", padding=10, spacing=8)
        grid = GridLayout(cols=2, spacing=8, size_hint_y=None, height=210)

        grid.add_widget(Label(text="Customer:"))
        self.pos_customer = TextInput(hint_text="Optional", multiline=False)
        grid.add_widget(self.pos_customer)

        grid.add_widget(Label(text="Product Name:"))
        self.pos_product = TextInput(hint_text="Exact item name", multiline=False)
        grid.add_widget(self.pos_product)

        grid.add_widget(Label(text="Quantity:"))
        self.pos_qty = TextInput(text="1", input_filter="int", multiline=False)
        grid.add_widget(self.pos_qty)

        grid.add_widget(Label(text="Discount (%):"))
        self.pos_disc = TextInput(text="0", input_filter="float", multiline=False)
        grid.add_widget(self.pos_disc)

        layout.add_widget(grid)

        btn_bill = Button(text="Generate & Save Bill", size_hint_y=None, height=50)
        btn_bill.bind(on_press=self._handle_bill)
        layout.add_widget(btn_bill)

        self.pos_output = Label(text="Bill summary will appear here.", halign="left", valign="top")
        self.pos_output.bind(size=self.pos_output.setter("text_size"))
        layout.add_widget(self.pos_output)
        return layout

    def _handle_bill(self, _instance):
        prod = self.pos_product.text.strip()
        if not prod:
            show_message("Input Needed", "Please enter a product name.")
            return
        try:
            qty = int(self.pos_qty.text.strip() or "0")
            disc = float(self.pos_disc.text.strip() or "0")
        except ValueError:
            show_message("Input Error", "Enter valid numbers for Qty and Discount.")
            return

        ok, msg = self.db_mgr.create_bill(self.pos_customer.text, prod, qty, disc)
        if ok:
            self.pos_output.text = msg
            self.pos_product.text = ""
            self.pos_qty.text = "1"
            self.refresh_stock_list()
            self.refresh_reports()
        else:
            show_message("Billing Alert", msg)

    def _build_stock_tab(self):
        layout = BoxLayout(orientation="vertical", padding=10, spacing=8)
        grid = GridLayout(cols=2, spacing=8, size_hint_y=None, height=210)

        grid.add_widget(Label(text="Product Name:"))
        self.stk_name = TextInput(hint_text="e.g. Whey Protein", multiline=False)
        grid.add_widget(self.stk_name)

        grid.add_widget(Label(text="MRP (Rs.):"))
        self.stk_mrp = TextInput(hint_text="0.0", input_filter="float", multiline=False)
        grid.add_widget(self.stk_mrp)

        grid.add_widget(Label(text="Cost Price (Rs.):"))
        self.stk_cost = TextInput(hint_text="0.0", input_filter="float", multiline=False)
        grid.add_widget(self.stk_cost)

        grid.add_widget(Label(text="Add Stock Qty:"))
        self.stk_qty = TextInput(hint_text="0", input_filter="int", multiline=False)
        grid.add_widget(self.stk_qty)

        layout.add_widget(grid)

        btn_save = Button(text="Save / Add Stock", size_hint_y=None, height=48)
        btn_save.bind(on_press=self._handle_stock_save)
        layout.add_widget(btn_save)

        scroll = ScrollView()
        self.stock_list_lbl = Label(text="", size_hint_y=None, halign="left", valign="top")
        self.stock_list_lbl.bind(texture_size=self.stock_list_lbl.setter("size"))
        self.stock_list_lbl.bind(size=self.stock_list_lbl.setter("text_size"))
        scroll.add_widget(self.stock_list_lbl)
        layout.add_widget(scroll)
        return layout

    def _handle_stock_save(self, _instance):
        name = self.stk_name.text.strip()
        if not name:
            show_message("Input Needed", "Please enter product name.")
            return
        try:
            mrp = float(self.stk_mrp.text.strip() or "0")
            cost = float(self.stk_cost.text.strip() or "0")
            qty = int(self.stk_qty.text.strip() or "0")
        except ValueError:
            show_message("Input Error", "Enter valid numeric values.")
            return

        self.db_mgr.add_or_update_product(name, mrp, cost, qty)
        self.stk_name.text = ""
        self.stk_mrp.text = ""
        self.stk_cost.text = ""
        self.stk_qty.text = ""
        self.refresh_stock_list()
        show_message("Saved", f"Stock updated for {name}.")

    def refresh_stock_list(self):
        rows = self.db_mgr.get_products()
        if not rows:
            self.stock_list_lbl.text = "No products in stock yet."
            return
        lines = ["CURRENT STOCK:"]
        for _, name, mrp, cost, stock in rows:
            lines.append(f"- {name} | MRP: Rs.{mrp:.2f} | Cost: Rs.{cost:.2f} | Qty: {stock}")
        self.stock_list_lbl.text = "\n".join(lines)

    def _build_reports_tab(self):
        layout = BoxLayout(orientation="vertical", padding=10, spacing=8)
        self.summary_lbl = Label(text="", size_hint_y=None, height=70, bold=True)
        layout.add_widget(self.summary_lbl)

        btn_export = Button(text="Export Bills to CSV", size_hint_y=None, height=48)
        btn_export.bind(on_press=self._handle_export)
        layout.add_widget(btn_export)

        scroll = ScrollView()
        self.bills_lbl = Label(text="", size_hint_y=None, halign="left", valign="top")
        self.bills_lbl.bind(texture_size=self.bills_lbl.setter("size"))
        self.bills_lbl.bind(size=self.bills_lbl.setter("text_size"))
        scroll.add_widget(self.bills_lbl)
        layout.add_widget(scroll)
        return layout

    def _handle_export(self, _instance):
        out_path = os.path.join(self.data_dir, "alpha_nutrition_bills.csv")
        count = self.db_mgr.export_bills_csv(out_path)
        show_message("CSV Exported", f"Exported {count} bills to:\n{out_path}")

    def refresh_reports(self):
        count, total_sales, total_profit, recent = self.db_mgr.get_sales_summary()
        self.summary_lbl.text = (
            f"Bills: {count}  |  Sales: Rs.{total_sales:.2f}  |  Net Profit: Rs.{total_profit:.2f}"
        )
        if not recent:
            self.bills_lbl.text = "No bills generated yet."
            return
        lines = ["RECENT BILLS:"]
        for bid, dt_str, cust, prod, qty, amt, prof in recent:
            lines.append(f"#{bid} [{dt_str}] {cust}: {prod} x{qty} = Rs.{amt:.2f} (Profit Rs.{prof:.2f})")
        self.bills_lbl.text = "\n".join(lines)


class AlphaNutritionApp(App):
    def build(self):
        self.title = APP_BRAND
        data_dir = self.user_data_dir
        os.makedirs(data_dir, exist_ok=True)
        db_path = os.path.join(data_dir, "alpha_nutrition.db")

        self.db_mgr = DatabaseManager(db_path)
        self.license_mgr = LicenseManager(db_path)
        self.data_dir = data_dir

        self.root_container = BoxLayout()
        self._load_appropriate_screen()
        return self.root_container

    def _load_appropriate_screen(self):
        self.root_container.clear_widgets()
        allowed, status_msg = self.license_mgr.check_status()
        if allowed:
            self.root_container.add_widget(
                MainBillingLayout(self.db_mgr, self.license_mgr, status_msg, self.data_dir)
            )
        else:
            self.root_container.add_widget(
                ActivationScreen(self.license_mgr, self._load_appropriate_screen)
            )


if __name__ == "__main__":
    AlphaNutritionApp().run()