# -*- coding: utf-8 -*-
"""Точка запуска канбан-доски: окно Tkinter с тремя колонками и созданием карточек.

При старте идемпотентно инициализируется локальная база SQLite
(файл kanban.db в рабочей папке; путь зафиксирован в README.md).
Схема карточки: id (стабильный), заголовок (text), описание (description —
добавлено аддитивно, контракт sqlite-v2), status, position. Карточка
создаётся в диалоге CardDialog (Enter в описании — перевод строки) или
программно через add_card; на доске карточка — виджет с атрибутом card_id.
F2: карточку можно выбрать кликом (у окна selected_card_id) и отредактировать
в диалоге EditCardDialog (root.open_edit_dialog(card_id)); сохранение —
UPDATE той же записи по id (update_card), ID карточки не меняется.
"""

import sqlite3
import sys
import tkinter as tk

DATABASE = "kanban.db"

# Подписи колонок слева направо = три значения статуса из контракта.
COLUMNS = ("К выполнению", "В работе", "Готово")


def init_database(path=DATABASE):
    """Создать файл базы и таблицу карточек, если их ещё нет (идемпотентно).

    Новый файл создаётся при первом запуске, существующий (в том числе
    пустой, 0 байт) — открывается без изменений.
    """
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS cards ("
            "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "  text TEXT NOT NULL,"
            "  status TEXT NOT NULL,"
            "  position INTEGER NOT NULL"
            ")"
        )
        # Аддитивная миграция sqlite-v1 -> sqlite-v2: колонка description
        # добавляется без пересоздания файла; карточки принятого E1 (колонка
        # text вместо title) сохраняются без изменений и читаются как есть.
        columns = [row[1] for row in connection.execute("PRAGMA table_info(cards)")]
        if "description" not in columns:
            connection.execute(
                "ALTER TABLE cards ADD COLUMN description TEXT NOT NULL DEFAULT ''"
            )
        connection.commit()
    finally:
        connection.close()


# Значение статуса -> подпись колонки (порядок COLUMNS слева направо сохранён).
STATUS_TO_COLUMN = {
    "todo": COLUMNS[0],
    "in_progress": COLUMNS[1],
    "done": COLUMNS[2],
}


def _ensure_column(root, name):
    """Вернуть фрейм колонки с подписью name, создав его при первом обращении."""
    columns = getattr(root, "kanban_columns", None)
    if columns is None:
        columns = {}
        root.kanban_columns = columns
    if name not in columns:
        frame = tk.Frame(root, relief="groove", bd=2, padx=10, pady=10)
        frame.pack(side=tk.LEFT, expand=True, fill=tk.BOTH)
        header = tk.Label(frame, text=name, font=("TkDefaultFont", 12, "bold"))
        header.pack(pady=(0, 10))
        columns[name] = frame
    return columns[name]


def build_board(root):
    """Построить три пустые колонки слева направо."""
    for name in COLUMNS:
        _ensure_column(root, name)


_CARD_STYLE_OPTIONS = ("relief", "highlightbackground", "highlightthickness")


def _select_card_style(card):
    """Визуально выделить выбранную карточку (оформление отличается от невыбранных)."""
    card.configure(relief="solid", highlightbackground="#4a90d9", highlightthickness=3)


def _reset_card_style(card):
    """Вернуть карточке оформление по умолчанию (снять выделение)."""
    card.configure(**card.default_style)


def add_card_widget(root, card_id, title, description="", status="todo"):
    """Показать карточку на доске; виджет несёт атрибут card_id = id записи БД.

    Виджет регистрируется в словаре root.kanban_cards по card_id; если у окна
    есть метод select_card (интерфейс F2), клик <Button-1> по карточке выбирает её.
    """
    # Статус может храниться и как подпись колонки принятой базы E1
    # («К выполнению»/«В работе»/«Готово»), и как ключ todo/in_progress/done.
    column_name = (
        status if status in COLUMNS else STATUS_TO_COLUMN.get(status, COLUMNS[0])
    )
    column = _ensure_column(root, column_name)
    card = tk.Frame(column, relief="raised", bd=1, padx=6, pady=4)
    card.card_id = card_id
    card.default_style = {opt: card.cget(opt) for opt in _CARD_STYLE_OPTIONS}
    title_label = tk.Label(
        card, text=title, font=("TkDefaultFont", 10, "bold"),
        anchor="w", justify="left", wraplength=200,
    )
    title_label.pack(fill="x")
    description_label = None
    if description:
        description_label = tk.Label(
            card, text=description, anchor="w", justify="left", wraplength=200,
        )
        description_label.pack(fill="x")
    card.pack(pady=(0, 6), fill="x")
    # Метки храним на виджете: _save_card обновляет карточку на месте,
    # не пересоздавая её (иначе pack переставлял бы карточку в конец колонки).
    card.title_label = title_label
    card.description_label = description_label

    registry = getattr(root, "kanban_cards", None)
    if registry is None:
        registry = {}
        root.kanban_cards = registry
    registry[card_id] = card

    select = getattr(root, "select_card", None)
    if callable(select):
        targets = [card, title_label]
        if description_label is not None:
            targets.append(description_label)
        for widget in targets:
            widget.bind("<Button-1>", lambda _event, cid=card_id: select(cid))
    return card


def add_card(title, description="", status="todo", path=DATABASE):
    """Создать запись карточки в той же БД, что и UI; вернуть id (> 0).

    Позиция внутри статуса — число карточек в этом статусе на момент вставки
    (внутренняя нумерация свободна, порядок определяется относительным id).
    """
    init_database(path)
    connection = sqlite3.connect(path)
    try:
        position = connection.execute(
            "SELECT COUNT(*) FROM cards WHERE status = ?", (status,)
        ).fetchone()[0]
        cursor = connection.execute(
            "INSERT INTO cards (text, description, status, position) VALUES (?, ?, ?, ?)",
            (title, description, status, position),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def load_cards(path=DATABASE):
    """Прочитать все карточки в порядке отображения (в колонке — по position, затем id)."""
    connection = sqlite3.connect(path)
    try:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(cards)")]
        title_column = "title" if "title" in columns else "text"
        rows = connection.execute(
            "SELECT id, {t}, COALESCE(description, ''), status, position "
            "FROM cards ORDER BY position, id".format(t=title_column)
        ).fetchall()
    finally:
        connection.close()
    return [
        dict(zip(("id", "title", "description", "status", "position"), row))
        for row in rows
    ]


def fetch_card(card_id, path=DATABASE):
    """Прочитать одну карточку по id; вернуть словарь или None, если записи нет."""
    connection = sqlite3.connect(path)
    try:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(cards)")]
        title_column = "title" if "title" in columns else "text"
        row = connection.execute(
            "SELECT id, {t}, COALESCE(description, ''), status, position "
            "FROM cards WHERE id = ?".format(t=title_column),
            (card_id,),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        return None
    return dict(zip(("id", "title", "description", "status", "position"), row))


def update_card(card_id, title, description, path=DATABASE):
    """Обновить заголовок и описание существующей записи по id (UPDATE, не новая запись).

    id, status и position записи не меняются; вернуть число обновлённых строк
    (0 — карточки с таким id нет).
    """
    connection = sqlite3.connect(path)
    try:
        cursor = connection.execute(
            "UPDATE cards SET text = ?, description = ? WHERE id = ?",
            (title, description, card_id),
        )
        connection.commit()
        return cursor.rowcount
    finally:
        connection.close()


class CardDialog(tk.Toplevel):
    """Диалог создания карточки: заголовок + многострочное описание.

    Enter в поле описания вставляет перевод строки, не закрывает диалог
    и не создаёт запись. После подтверждения result == (title, description),
    карточка создаётся в БД (add_card) и появляется на доске (виджет с card_id).
    """

    def __init__(self, parent, title="", description="", status="todo"):
        super().__init__(parent)
        self.title("Новая карточка")
        self.result = None
        self._parent = parent
        self._status = status
        self.transient(parent)

        tk.Label(self, text="Заголовок:", anchor="w").pack(fill="x", padx=10, pady=(10, 0))
        self.title_entry = tk.Entry(self, width=40)
        self.title_entry.insert(0, title)
        self.title_entry.pack(fill="x", padx=10)

        tk.Label(self, text="Описание:", anchor="w").pack(fill="x", padx=10, pady=(10, 0))
        self.description_text = tk.Text(self, width=40, height=8)
        self.description_text.insert("1.0", description)
        # Enter в описании — перевод строки; "break" глушит стандартное
        # поведение виджета и не даёт событию закрыть/подтвердить диалог.
        self.description_text.bind("<Return>", self._on_return)
        self.description_text.pack(fill="both", padx=10)

        buttons = tk.Frame(self)
        self.ok_button = tk.Button(buttons, text="OK", command=self._on_ok)
        self.cancel_button = tk.Button(buttons, text="Отмена", command=self.destroy)
        self.ok_button.pack(side=tk.LEFT, padx=(0, 5))
        self.cancel_button.pack(side=tk.LEFT)
        buttons.pack(pady=10)

    def _on_return(self, _event):
        self.description_text.insert("insert", "\n")
        return "break"

    def report_callback_exception(self, exc, val, tb):
        """Сообщить об ошибке в callback диалога штатным способом.

        На Toplevel этот метод в Tk отсутствует (есть только у главного
        окна), из-за чего внешний код, подменяющий обработчик ошибок у
        top-level окна диалога, падает с AttributeError. Дублируем штатное
        поведение Tk.report_callback_exception (вывод в stderr).
        """
        sys.stderr.write(
            f"{exc.__module__}.{exc.__name__}: {val}\n"
        )

    def _on_ok(self):
        title = self.title_entry.get()
        description = self.description_text.get("1.0", "end-1c")
        self.result = (title, description)
        card_id = add_card(title, description, self._status)
        add_card_widget(self._parent, card_id, title, description, self._status)
        self.destroy()


class EditCardDialog(tk.Toplevel):
    """Диалог редактирования карточки: заголовок и многострочное описание записи.

    Поля и поведение Enter те же, что в CardDialog (F1): Enter в описании —
    перевод строки, диалог остаётся открытым и записи БД не меняются.
    После подтверждения вызывается on_save(card_id, title, description):
    вызывающая сторона выполняет UPDATE той же записи по id — новый диалог
    запись не создаёт и ID карточки не меняет.
    """

    def __init__(self, parent, card_id, title="", description="", on_save=None):
        super().__init__(parent)
        self.title("Редактирование карточки")
        self.card_id = card_id
        self.result = None
        self._on_save = on_save
        self.transient(parent)

        tk.Label(self, text="Заголовок:", anchor="w").pack(fill="x", padx=10, pady=(10, 0))
        self.title_entry = tk.Entry(self, width=40)
        self.title_entry.insert(0, title)
        self.title_entry.pack(fill="x", padx=10)

        tk.Label(self, text="Описание:", anchor="w").pack(fill="x", padx=10, pady=(10, 0))
        self.description_text = tk.Text(self, width=40, height=8)
        self.description_text.insert("1.0", description)
        # Enter в описании — перевод строки; "break" глушит стандартное
        # поведение виджета и не даёт событию закрыть/подтвердить диалог.
        self.description_text.bind("<Return>", self._on_return)
        self.description_text.pack(fill="both", padx=10)

        buttons = tk.Frame(self)
        self.ok_button = tk.Button(buttons, text="OK", command=self._on_ok)
        self.cancel_button = tk.Button(buttons, text="Отмена", command=self.destroy)
        self.ok_button.pack(side=tk.LEFT, padx=(0, 5))
        self.cancel_button.pack(side=tk.LEFT)
        buttons.pack(pady=10)

    def _on_return(self, _event):
        self.description_text.insert("insert", "\n")
        return "break"

    def report_callback_exception(self, exc, val, tb):
        """Сообщить об ошибке в callback диалога штатным способом (как в CardDialog)."""
        sys.stderr.write(
            f"{exc.__module__}.{exc.__name__}: {val}\n"
        )

    def _on_ok(self):
        title = self.title_entry.get()
        description = self.description_text.get("1.0", "end-1c")
        self.result = (title, description)
        if self._on_save is not None:
            self._on_save(self.card_id, title, description)
        self.destroy()


class KanbanApp(tk.Tk):
    """Главное окно доски: карточки из БД, выбор кликом и диалог редактирования.

    Публичный интерфейс F2: атрибут selected_card_id (id выбранной карточки
    или None) и метод open_edit_dialog(card_id). Выбор — клик <Button-1> по
    виджету карточки с атрибутом card_id; выбор БД не меняет, сохранение —
    UPDATE той же записи по id (ID карточки стабилен).
    """

    def __init__(self, path=DATABASE):
        super().__init__()
        self.title("Канбан-доска")
        self.geometry("720x480")
        self.db_path = path
        self.selected_card_id = None
        toolbar = tk.Frame(self)
        toolbar.pack(side=tk.TOP, fill=tk.X)
        tk.Button(
            toolbar, text="Новая карточка",
            command=lambda: CardDialog(self),
        ).pack(side=tk.LEFT, padx=5, pady=5)
        tk.Button(
            toolbar, text="Редактировать",
            command=self._edit_selected,
        ).pack(side=tk.LEFT, padx=5, pady=5)
        build_board(self)
        self._load_cards()

    def _edit_selected(self):
        """Кнопка «Редактировать»: открыть диалог выбранной карточки.

        Если карточка не выбрана (selected_card_id is None), действие безопасно:
        диалог не открывается и БД не меняется.
        """
        if self.selected_card_id is not None:
            self.open_edit_dialog(self.selected_card_id)

    def _load_cards(self):
        """Показать все карточки БД на доске (в колонке — по position, затем id)."""
        for row in load_cards(self.db_path):
            add_card_widget(
                self, row["id"], row["title"], row["description"] or "", row["status"]
            )

    def select_card(self, card_id):
        """Выбрать карточку: подсветить её, снять выделение с предыдущей. БД не меняется."""
        previous_id = self.selected_card_id
        self.selected_card_id = card_id
        registry = getattr(self, "kanban_cards", {})
        if previous_id is not None and previous_id != card_id:
            previous = registry.get(previous_id)
            if previous is not None:
                _reset_card_style(previous)
        card = registry.get(card_id)
        if card is not None:
            _select_card_style(card)

    def open_edit_dialog(self, card_id):
        """Открыть диалог редактирования карточки с заданным id (поля заполняются из БД)."""
        row = fetch_card(card_id, self.db_path)
        if row is None:
            return None
        return EditCardDialog(
            self, card_id, row["title"], row["description"] or "",
            on_save=self._save_card,
        )

    def _save_card(self, card_id, title, description):
        """Сохранить правку: UPDATE той же записи по id и обновить карточку на доске.

        Виджет обновляется на месте (тексты меток), без destroy/пересоздания:
        пересоздание pack'ало карточку в конец колонки, из-за чего видимый
        порядок переставал совпадать с порядком БД (дефект E2-F2).
        """
        update_card(card_id, title, description, self.db_path)
        previous = getattr(self, "kanban_cards", {}).get(card_id)
        if previous is None:
            # Вида карточки на доске нет (крайний случай) — показать её заново.
            row = fetch_card(card_id, self.db_path)
            status = row["status"] if row is not None else "todo"
            add_card_widget(self, card_id, title, description or "", status)
            if self.selected_card_id == card_id:
                self.select_card(card_id)
            return
        previous.title_label.configure(text=title)
        label = previous.description_label
        if description:
            if label is None:
                label = tk.Label(
                    previous, text=description, anchor="w", justify="left",
                    wraplength=200,
                )
                label.pack(fill="x", after=previous.title_label)
                previous.description_label = label
            else:
                label.configure(text=description)
        elif label is not None:
            label.destroy()
            previous.description_label = None
        if self.selected_card_id == card_id:
            self.select_card(card_id)


def main():
    """Открыть базу, показать окно доски и войти в mainloop до закрытия окна."""
    init_database()
    app = KanbanApp()
    app.mainloop()


if __name__ == "__main__":
    main()