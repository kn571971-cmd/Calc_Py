import ctypes
import hashlib
import os
import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

BASE = os.path.dirname(os.path.abspath(__file__))
lib = ctypes.CDLL(os.path.join(BASE, "calc.dll" if os.name == "nt" else "libcalc.so"))
lib.CalcPrice.argtypes = [ctypes.c_int, ctypes.c_int]
lib.CalcPrice.restype = ctypes.c_int

db = sqlite3.connect(os.path.join(BASE, "rental.db"))
db.executescript("""
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, login TEXT UNIQUE, hash TEXT, role TEXT);
CREATE TABLE IF NOT EXISTS equipment(
  id INTEGER PRIMARY KEY, name TEXT, price INTEGER, busy INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS clients(
  id INTEGER PRIMARY KEY, name TEXT, phone TEXT);
CREATE TABLE IF NOT EXISTS rentals(
  id INTEGER PRIMARY KEY, client_id INTEGER, equipment_id INTEGER,
  days INTEGER, total INTEGER, returned INTEGER DEFAULT 0);
""")


def run(sql, *args):
    with db:  # commit или rollback
        return db.execute(sql, args).fetchall()


def make_hash(password, salt=None):
    salt = salt or os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
    return salt.hex() + ":" + key.hex()


def register(login, password):
    if not login or len(password) < 6:
        raise ValueError("Введите логин и пароль от 6 символов")
    if run("SELECT id FROM users WHERE login=?", login):
        raise ValueError("Такой логин уже занят")
    # первый пользователь становится администратором
    role = "manager" if run("SELECT id FROM users") else "admin"
    run("INSERT INTO users(login, hash, role) VALUES(?,?,?)",
        login, make_hash(password), role)
    return role


def sign_in(login, password):
    rows = run("SELECT hash, role FROM users WHERE login=?", login)
    if rows:
        saved, role = rows[0]
        if make_hash(password, bytes.fromhex(saved.split(":")[0])) == saved:
            return role
    raise ValueError("Неверный логин или пароль")


def rent(client_id, equipment_id, days):
    rows = run("SELECT price, busy FROM equipment WHERE id=?", equipment_id)
    if not rows or rows[0][1]:
        raise ValueError("Техника занята или не найдена")
    total = lib.CalcPrice(rows[0][0], days)
    if total < 0:
        raise ValueError("Неверные цена или срок (1-365 дней)")
    with db:
        db.execute("INSERT INTO rentals(client_id, equipment_id, days, total) "
                   "VALUES(?,?,?,?)", (client_id, equipment_id, days, total))
        db.execute("UPDATE equipment SET busy=1 WHERE id=?", (equipment_id,))
    return total


def give_back(rental_id):
    with db:
        db.execute("UPDATE equipment SET busy=0 WHERE id=(SELECT equipment_id "
                   "FROM rentals WHERE id=? AND returned=0)", (rental_id,))
        db.execute("UPDATE rentals SET returned=1 WHERE id=?", (rental_id,))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Прокат техники")
        self.report_callback_exception = lambda t, e, tb: messagebox.showerror("Ошибка", e)
        self.login_screen()

    def login_screen(self):
        self.frame = ttk.Frame(self, padding=20)
        self.frame.pack()
        login = self.field(self.frame, "Логин")
        password = self.field(self.frame, "Пароль", show="*")

        def enter(action):
            role = action(login.get().strip(), password.get())
            self.frame.destroy()
            self.main_screen(role)

        ttk.Button(self.frame, text="Войти", command=lambda: enter(sign_in)).pack(pady=4)
        ttk.Button(self.frame, text="Регистрация", command=lambda: enter(register)).pack()

    def field(self, parent, label, side="top", **kw):
        ttk.Label(parent, text=label).pack(side=side, padx=3)
        entry = ttk.Entry(parent, **kw)
        entry.pack(side=side, padx=3)
        return entry

    def tab(self, book, title, columns):
        page = ttk.Frame(book)
        book.add(page, text=title)
        bar = ttk.Frame(page, padding=6)
        bar.pack(fill="x")
        table = ttk.Treeview(page, columns=columns, show="headings")
        for c in columns:
            table.heading(c, text=c)
            table.column(c, width=130)
        table.pack(fill="both", expand=True)
        return bar, table

    def button(self, bar, text, action):
        def click():
            action()
            self.refresh()
        ttk.Button(bar, text=text, command=click).pack(side="left", padx=3)

    def selected(self, table):
        if not table.selection():
            raise ValueError("Выберите строку в таблице")
        return table.item(table.selection()[0])["values"][0]

    def main_screen(self, role):
        self.title(f"Прокат техники: {role}")
        book = ttk.Notebook(self)
        book.pack(fill="both", expand=True)
        self.tables = []

        bar, equip = self.tab(book, "Техника", ("ID", "Название", "Цена/день", "Занята"))
        self.tables.append((equip, "SELECT id, name, price, "
                            "CASE busy WHEN 1 THEN 'да' ELSE 'нет' END FROM equipment"))
        if role == "admin":
            name = self.field(bar, "Название", "left")
            price = self.field(bar, "Цена", "left", width=8)

            def add_equipment():
                if not name.get().strip() or not price.get().isdigit() or int(price.get()) == 0:
                    raise ValueError("Введите название и целую цену больше 0")
                run("INSERT INTO equipment(name, price) VALUES(?,?)",
                    name.get().strip(), int(price.get()))

            def delete_equipment():
                item = self.selected(equip)
                if run("SELECT id FROM rentals WHERE equipment_id=?", item):
                    raise ValueError("Техника есть в истории аренд")
                run("DELETE FROM equipment WHERE id=?", item)

            self.button(bar, "Добавить", add_equipment)
            self.button(bar, "Удалить", delete_equipment)

        bar, clients = self.tab(book, "Клиенты", ("ID", "ФИО", "Телефон"))
        self.tables.append((clients, "SELECT * FROM clients"))
        fio = self.field(bar, "ФИО", "left")
        phone = self.field(bar, "Телефон", "left")

        def add_client():
            if not fio.get().strip() or not phone.get().strip():
                raise ValueError("Заполните ФИО и телефон")
            run("INSERT INTO clients(name, phone) VALUES(?,?)",
                fio.get().strip(), phone.get().strip())

        self.button(bar, "Добавить", add_client)

        bar, rentals = self.tab(book, "Аренды",
                                ("ID", "Клиент", "Техника", "Дней", "Сумма", "Возврат"))
        self.tables.append((rentals, """SELECT r.id, c.name, e.name, r.days, r.total,
            CASE r.returned WHEN 1 THEN 'да' ELSE 'нет' END FROM rentals r
            JOIN clients c ON c.id=r.client_id JOIN equipment e ON e.id=r.equipment_id"""))
        days = self.field(bar, "Дней", "left", width=6)

        def new_rental():
            if not days.get().isdigit() or not 1 <= int(days.get()) <= 365:
                raise ValueError("Срок от 1 до 365 дней")
            total = rent(self.selected(clients), self.selected(equip), int(days.get()))
            messagebox.showinfo("Готово", f"К оплате: {total} ₽")

        self.button(bar, "Оформить", new_rental)
        self.button(bar, "Вернуть", lambda: give_back(self.selected(rentals)))
        ttk.Label(bar, text="Сначала выберите клиента и технику").pack(side="left")

        if role == "admin":
            bar, users = self.tab(book, "Пользователи", ("ID", "Логин", "Роль"))
            self.tables.append((users, "SELECT id, login, role FROM users"))

            def make_admin():
                run("UPDATE users SET role='admin' WHERE id=?", self.selected(users))

            self.button(bar, "Сделать админом", make_admin)
        self.refresh()

    def refresh(self):
        for table, sql in self.tables:
            old = [table.item(i)["values"][0] for i in table.selection()]
            table.delete(*table.get_children())
            for row in run(sql):
                item = table.insert("", "end", values=row)
                if row[0] in old:
                    table.selection_set(item)


if __name__ == "__main__":
    App().mainloop()
