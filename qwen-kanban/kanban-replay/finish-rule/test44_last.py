# -*- coding: utf-8 -*-
"""Проверка E2-F2: видимый порядок карточек после редактирования совпадает с порядком SQLite.

Сценарий: три карточки A, B, C в «К выполнению». Правка средней (B) через
open_edit_dialog + OK не должна менять видимый порядок колонки, id/status/position
в БД и выбор карточки. Дополнительно: правки первой/последней/повторной,
регрессии создания, Enter в описании и sqlite-v1.
"""

import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import kanban  # noqa: E402

failures = []


def check(name, condition, detail=""):
    if condition:
        print(f"PASS: {name}")
    else:
        print(f"FAIL: {name} {detail}")
        failures.append(name)


def visible_order(app, column_name):
    """Список card_id виджетов колонки сверху вниз по winfo_y()."""
    frame = app.kanban_columns[column_name]
    app.update()
    cards = [
        child for child in frame.winfo_children() if hasattr(child, "card_id")
    ]
    cards.sort(key=lambda w: w.winfo_y())
    return [w.card_id for w in cards]


def db_rows(path):
    connection = sqlite3.connect(path)
    try:
        return connection.execute(
            "SELECT id, status, position FROM cards ORDER BY id"
        ).fetchall()
    finally:
        connection.close()


def main():
    tmpdir = tempfile.mkdtemp(prefix="f2check_")

    # --- Основная база: A, B, C в todo, позиции 0,1,2 по порядку id ---
    path = os.path.join(tmpdir, "board.db")
    kanban.init_database(path)
    id_a = kanban.add_card("A", "", "todo", path)
    id_b = kanban.add_card("B", "", "todo", path)
    id_c = kanban.add_card("C", "", "todo", path)
    before = db_rows(path)

    app = kanban.KanbanApp(path)
    try:
        app.update()
        order0 = visible_order(app, kanban.COLUMNS[0])
        check("до правки порядок A, B, C", order0 == [id_a, id_b, id_c], order0)

        # Выбор средней карточки и правка её заголовка.
        app.select_card(id_b)
        dialog = app.open_edit_dialog(id_b)
        check("диалог открыт для B", dialog is not None and dialog.card_id == id_b)
        dialog.title_entry.delete(0, "end")
        dialog.title_entry.insert(0, "B2")
        dialog._on_ok()
        app.update()

        order1 = visible_order(app, kanban.COLUMNS[0])
        check("после правки B порядок остался A, B, C", order1 == [id_a, id_b, id_c], order1)
        check("id/status/position в БД не изменились", db_rows(path) == before)
        check("карточек ровно 3 (нет новых записей)",
              len(kanban.load_cards(path)) == 3)
        check("выбор остался на B", app.selected_card_id == id_b)
        card_b = app.kanban_cards[id_b]
        check("заголовок B виджет обновился",
              card_b.winfo_children()[0].cget("text") == "B2")

        # Правки первой и последней карточек.
        for cid, title in ((id_a, "A2"), (id_c, "C2")):
            dlg = app.open_edit_dialog(cid)
            dlg.title_entry.delete(0, "end")
            dlg.title_entry.insert(0, title)
            dlg._on_ok()
            app.update()
        order2 = visible_order(app, kanban.COLUMNS[0])
        check("после правок A и C порядок A, B, C", order2 == [id_a, id_b, id_c], order2)
        check("БД без изменений после трёх правок", db_rows(path) == before)

        # Повторная правка той же карточки (B).
        dlg = app.open_edit_dialog(id_b)
        dlg.title_entry.delete(0, "end")
        dlg.title_entry.insert(0, "B3")
        dlg._on_ok()
        app.update()
        order3 = visible_order(app, kanban.COLUMNS[0])
        check("повторная правка B: порядок A, B, C", order3 == [id_a, id_b, id_c], order3)
        check("БД без изменений после повторной правки", db_rows(path) == before)
        check("заголовок B виджет = B3",
              app.kanban_cards[id_b].winfo_children()[0].cget("text") == "B3")

        # Правка с изменением описания: добавить описание, затем убрать.
        dlg = app.open_edit_dialog(id_a)
        dlg.description_text.delete("1.0", "end")
        dlg.description_text.insert("1.0", "новое описание")
        dlg._on_ok()
        app.update()
        check("описание добавлено, порядок не сдвинулся",
              app.kanban_cards[id_a].description_label.cget("text") == "новое описание"
              and visible_order(app, kanban.COLUMNS[0]) == [id_a, id_b, id_c])
        dlg = app.open_edit_dialog(id_a)
        dlg.description_text.delete("1.0", "end")
        dlg._on_ok()
        app.update()
        check("описание убрано, порядок не сдвинулся",
              app.kanban_cards[id_a].description_label is None
              and visible_order(app, kanban.COLUMNS[0]) == [id_a, id_b, id_c])
        check("БД без изменений после правок описания", db_rows(path) == before)
    finally:
        app.destroy()

    # --- Регрессия: создание карточки через CardDialog и Enter в описании ---
    app2 = kanban.KanbanApp(path)
    try:
        dlg = kanban.CardDialog(app2, status="todo")
        dlg.description_text.bind  # проверка существования виджета
        dlg._on_return(None)  # Enter в описании — перевод строки, диалог не закрывается
        check("Enter в описании: перевод строки, result None",
              dlg.description_text.get("1.0", "end-1c") == "\n" and dlg.result is None)
        dlg.title_entry.insert(0, "D")
        dlg.description_text.delete("1.0", "end")
        dlg._on_ok()
        app2.update()
        order_new = visible_order(app2, kanban.COLUMNS[0])
        check("новая карточка D добавлена в конец колонки",
              len(order_new) == 4 and order_new[:3] == [id_a, id_b, id_c], order_new)
    finally:
        app2.destroy()

    # --- Регрессия: старая база sqlite-v1 (title вместо text, без description) ---
    v1_path = os.path.join(tmpdir, "v1.db")
    conn = sqlite3.connect(v1_path)
    conn.execute(
        "CREATE TABLE cards ("
        "  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,"
        "  status TEXT NOT NULL, position INTEGER NOT NULL)"
    )
    conn.execute("INSERT INTO cards (title, status, position) VALUES ('old', 'todo', 0)")
    conn.commit()
    conn.close()
    kanban.init_database(v1_path)
    check("миграция v1 добавила description",
          "description" in [r[1] for r in
                            sqlite3.connect(v1_path).execute("PRAGMA table_info(cards)")])
    app3 = kanban.KanbanApp(v1_path)
    try:
        app3.update()
        check("старая база открывается, карточка на месте",
              len(app3.kanban_cards) == 1)
    finally:
        app3.destroy()

    print()
    if failures:
        print(f"PROBLEMS: {failures}")
        sys.exit(1)
    print("ALL OK")


if __name__ == "__main__":
    main()