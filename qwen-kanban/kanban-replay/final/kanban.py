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

    Позиция внутри статуса — за конец колонки: max(position) всей целевой
    колонки + 1 по обеим кодировкам статуса (ключу и подписи; в пустой
    колонке — 0). Новая карточка встаёт ПОСЛЕ уже существующих в этой
    колонке и не «всплывает» над ними, даже если часть карточек уже
    перенесена в другие колонки и COUNT() статуса стал меньше.
    """
    init_database(path)
    connection = sqlite3.connect(path)
    try:
        variants = status_variants(status)
        placeholders = ", ".join("?" for _ in variants)
        position = connection.execute(
            "SELECT COALESCE(MAX(position), -1) + 1 FROM cards "
            "WHERE status IN ({})".format(placeholders),
            variants,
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


def status_variants(status):
    """Значения статуса, означающие одну и ту же колонку доски.

    Принятая БД E1 хранит статусы как подписи колонок («В работе»), а новые
    записи и интерфейс — как ключи (in_progress); это разные значения одного
    столбца. Для расчётов «в конец колонки» нужно учитывать обе кодировки.
    """
    label = STATUS_TO_COLUMN.get(status, status)
    variants = [key for key, column in STATUS_TO_COLUMN.items() if column == label]
    if label not in variants:
        variants.append(label)
    return variants


def move_card_to_end_db(card_id, status, path=DATABASE):
    """Перенести запись карточки в конец колонки со значением статуса status.

    Перенос — UPDATE той же записи: меняются только status и position
    (в конец: max position всей целевой колонки + 1 по обеим кодировкам её
    статуса — ключу и подписи, в пустой колонке — 0);
    id, title и description не меняются, записи не пересоздаются, число
    записей в БД не меняется. Изменение коммитется сразу и видно новому
    соединению sqlite3. Вернуть True, если запись перенесена (False — id нет).
    """
    connection = sqlite3.connect(path)
    try:
        row = connection.execute(
            "SELECT id FROM cards WHERE id = ?", (card_id,)
        ).fetchone()
        if row is None:
            return False
        # В одной колонке статус может храниться и как ключ (in_progress),
        # и как подпись («В работе»); MAX(position) считаем по всей колонке,
        # иначе карточка с меньшим position встанет перед своей же колонкой.
        variants = status_variants(status)
        placeholders = ", ".join("?" for _ in variants)
        position = connection.execute(
            "SELECT COALESCE(MAX(position), -1) + 1 FROM cards "
            "WHERE status IN ({})".format(placeholders),
            variants,
        ).fetchone()[0]
        connection.execute(
            "UPDATE cards SET status = ?, position = ? WHERE id = ?",
            (status, position, card_id),
        )
        connection.commit()
        return True
    finally:
        connection.close()


def reorder_card_db(card_id, delta, path=DATABASE):
    """Поменять порядок карточки на delta (−1 — вверх, +1 — вниз) внутри её колонки.

    Перестановка — UPDATE той же записи и, при необходимости, position соседа:
    меняются только значения position, id, заголовок, описание и status не
    меняются, число записей в БД не меняется. Коммит выполняется в том же
    действии и виден новому соединению sqlite3 до перезапуска.

    На границах колонки (поднять верхнюю, опустить нижнюю) и в колонке из
    одной карточки — no-op: никаких записей не меняется, исключение не
    выбрасывается. Вернуть True при перестановке, False — если перестановка
    не выполнена (записи нет или действие на границе).
    """
    if delta not in (-1, 1):
        raise ValueError("delta должна быть -1 (вверх) или +1 (вниз)")
    connection = sqlite3.connect(path)
    try:
        row = connection.execute(
            "SELECT status FROM cards WHERE id = ?", (card_id,)
        ).fetchone()
        if row is None:
            return False
        # Колонка одна, но статус может храниться и ключом, и подписью;
        # порядок в колонке — как в load_cards: (position, id).
        variants = status_variants(row[0])
        placeholders = ", ".join("?" for _ in variants)
        rows = connection.execute(
            "SELECT id, position FROM cards WHERE status IN ({}) "
            "ORDER BY position, id".format(placeholders),
            variants,
        ).fetchall()
        ids = [item[0] for item in rows]
        index = ids.index(card_id)
        target = index + delta
        if target < 0 or target >= len(ids):
            return False  # граница колонки — no-op: без записи в БД
        # Точный обмен соседними карточками ПОЛНОГО порядка колонки:
        # состав нового порядка — ids с поменянными местами index и target;
        # position перезаписываются сквозной нумерацией 0..n-1, чтобы обмен
        # остался видимым и при одинаковых прежних position (иначе tie-break
        # по id вернул бы прежний порядок).
        new_order = list(ids)
        new_order[index], new_order[target] = new_order[target], new_order[index]
        for slot, column_id in enumerate(new_order):
            connection.execute(
                "UPDATE cards SET position = ? WHERE id = ?", (slot, column_id)
            )
        connection.commit()
        return True
    finally:
        connection.close()


def status_for_column(column_label):
    """Значение статуса БД для колонки с подписью column_label (обратный маппинг)."""
    for key, label in STATUS_TO_COLUMN.items():
        if label == column_label:
            return key
    return column_label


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
        # Карточка создаётся в БД открытого окна (argv[1] штатного запуска);
        # если родитель — Tk без db_path, прежний путь DATABASE.
        path = getattr(self._parent, "db_path", DATABASE)
        card_id = add_card(title, description, self._status, path)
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
        # Тулбар разбит на две строки: семь кнопок side=LEFT в одну строку
        # шире штатных 720px окна, из-за чего последние кнопки (в т.ч.
        # «Вниз») не помещались в окно и были недоступны пользователю.
        toolbar = tk.Frame(self)
        toolbar.pack(side=tk.TOP, fill=tk.X)
        toolbar_row1 = tk.Frame(toolbar)
        toolbar_row1.pack(side=tk.TOP, fill=tk.X)
        toolbar_row2 = tk.Frame(toolbar)
        toolbar_row2.pack(side=tk.TOP, fill=tk.X)
        tk.Button(
            toolbar_row1, text="Новая карточка",
            command=lambda: CardDialog(self),
        ).pack(side=tk.LEFT, padx=5, pady=5)
        tk.Button(
            toolbar_row1, text="Редактировать",
            command=self._edit_selected,
        ).pack(side=tk.LEFT, padx=5, pady=5)
        # Кнопки «Перенести в конец: …» (F1) вызывают тот же публичный
        # move_card_to_end для выбранной карточки selected_card_id.
        # Первая кнопка переноса остаётся на первой строке, остальные две —
        # на второй: так все кнопки влезают в штатную ширину окна 720px.
        for index, column_name in enumerate(COLUMNS):
            parent = toolbar_row1 if index == 0 else toolbar_row2
            tk.Button(
                parent, text="Перенести в конец: %s" % column_name,
                command=lambda name=column_name: self._move_selected_to_end(name),
            ).pack(side=tk.LEFT, padx=5, pady=5)
        # Кнопки «Вверх»/«Вниз» (F2) вызывают те же публичные методы
        # move_card_up/move_card_down для выбранной карточки selected_card_id.
        tk.Button(
            toolbar_row2, text="Вверх",
            command=lambda: self._move_selected_up(),
        ).pack(side=tk.LEFT, padx=5, pady=5)
        tk.Button(
            toolbar_row2, text="Вниз",
            command=lambda: self._move_selected_down(),
        ).pack(side=tk.LEFT, padx=5, pady=5)
        build_board(self)
        self._load_cards()

    def _move_selected_to_end(self, column_name):
        """Кнопка «Перенести в конец»: перенести выбранную карточку в эту колонку."""
        if self.selected_card_id is not None:
            self.move_card_to_end(self.selected_card_id, status_for_column(column_name))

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

    def move_card_to_end(self, card_id, status):
        """Перенести карточку в конец колонки со значением статуса status.

        Согласованная точка входа F1: кнопки «Перенести в конец: …» вызывают
        именно этот метод для карточки selected_card_id. Перенос — UPDATE той
        же записи (status и position), карточка не пересоздаётся, id/title/
        description не меняются, число записей в БД не меняется; коммит
        выполняется в том же действии и виден новому соединению sqlite3
        до перезапуска приложения. Перенесённая карточка становится последней
        в целевой колонке (в том числе пустой); относительный порядок остальных
        карточек сохраняется. Вернуть True при переносе, False — если записи нет.
        """
        if not move_card_to_end_db(card_id, status, self.db_path):
            return False
        row = fetch_card(card_id, self.db_path)
        registry = getattr(self, "kanban_cards", {})
        previous = registry.get(card_id)
        if previous is not None:
            previous.destroy()
        if row is not None:
            # Новое место на доске — конец колонки со статусом status;
            # add_card_widget кладёт карточку в конец pack-порядка колонки.
            add_card_widget(self, card_id, row["title"], row["description"] or "", status)
        if self.selected_card_id == card_id:
            self.select_card(card_id)
        return True

    def _move_selected_up(self):
        """Кнопка «Вверх»: поднять выбранную карточку (см. move_card_up)."""
        if self.selected_card_id is not None:
            self.move_card_up(self.selected_card_id)

    def _move_selected_down(self):
        """Кнопка «Вниз»: опустить выбранную карточку (см. move_card_down)."""
        if self.selected_card_id is not None:
            self.move_card_down(self.selected_card_id)

    def move_card_up(self, card_id):
        """Поднять карточку на одну позицию внутри её колонки (точка входа F2).

        Меняются только position карточки и position соседней карточки выше
        (UPDATE в том же действии, коммит сразу — видно новому соединению
        sqlite3); id, title, description и status не меняются, число записей
        в БД то же. На верхней границе колонки — no-op без исключений.
        """
        return self._reorder_card(card_id, -1)

    def move_card_down(self, card_id):
        """Опустить карточку на одну позицию внутри её колонки (точка входа F2).

        Зеркально move_card_up; на нижней границе колонки — no-op без
        исключений, окно остаётся живым.
        """
        return self._reorder_card(card_id, +1)

    def _reorder_card(self, card_id, delta):
        """Общий исполнитель перестановки: reorder_card_db + перестановка виджета на доске."""
        if not reorder_card_db(card_id, delta, self.db_path):
            return False  # граница колонки или записи нет — no-op
        row = fetch_card(card_id, self.db_path)
        if row is None:
            return False
        registry = getattr(self, "kanban_cards", {})
        previous = registry.get(card_id)
        anchor = None
        if previous is not None:
            # Сосед со стороны перемещения задаёт новое место виджета:
            # вниз — after следующего, вверх — before предыдущего.
            column = previous.master
            slaves = column.pack_slaves()
            idx = slaves.index(previous)
            step = 1 if delta > 0 else -1
            cursor = idx + step
            while 0 <= cursor < len(slaves):
                sibling = slaves[cursor]
                if getattr(sibling, "card_id", None) is not None:
                    anchor = sibling
                    break
                cursor += step
            previous.destroy()
        new_card = add_card_widget(
            self, card_id, row["title"], row["description"] or "", row["status"]
        )
        if anchor is not None:
            if delta > 0:
                new_card.pack(after=anchor)
            else:
                new_card.pack(before=anchor)
        if self.selected_card_id == card_id:
            self.select_card(card_id)
        return True

    def _save_card(self, card_id, title, description):
        """Сохранить правку: UPDATE той же записи по id и обновить карточку на доске."""
        update_card(card_id, title, description, self.db_path)
        row = fetch_card(card_id, self.db_path)
        status = row["status"] if row is not None else "todo"
        registry = getattr(self, "kanban_cards", {})
        previous = registry.get(card_id)
        anchor = None
        if previous is not None:
            # Якорь новой карточки — следующий сосед по фактическому порядку
            # pack в той же колонке, чтобы правка не переносила карточку в конец.
            column = previous.master
            slaves = column.pack_slaves()
            idx = slaves.index(previous)
            for sibling in slaves[idx + 1:]:
                if getattr(sibling, "card_id", None) is not None:
                    anchor = sibling
                    break
            previous.destroy()
        new_card = add_card_widget(self, card_id, title, description or "", status)
        if anchor is not None:
            # before=, а не after=: карточка встаёт НА место редактируемой,
            # перед следующим соседом, не меняя видимый порядок.
            new_card.pack(before=anchor)
        if self.selected_card_id == card_id:
            self.select_card(card_id)


def database_path_from_launch():
    """Путь к БД для штатного запуска процесса.

    Согласованный способ F3: argv[1] команды `.venv/bin/python kanban.py <путь>`;
    запасные переменные окружения KANBAN_DB / KANBAN_DB_PATH; по умолчанию —
    kanban.db в рабочей папке (как раньше). Пустой argv[1] игнорируется.
    """
    if len(sys.argv) > 1 and sys.argv[1]:
        return sys.argv[1]
    import os
    for name in ("KANBAN_DB", "KANBAN_DB_PATH"):
        value = os.environ.get(name)
        if value:
            return value
    return DATABASE


def main():
    """Открыть базу (argv[1] либо kanban.db в рабочей папке), показать окно и mainloop."""
    path = database_path_from_launch()
    init_database(path)
    app = KanbanApp(path)
    app.mainloop()


if __name__ == "__main__":
    main()