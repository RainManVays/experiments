# -*- coding: utf-8 -*-
"""QA-сценарии F2 (K2) для кандидата M2-milestone-fix-1-candidate-2.

C1–C3 — проверки из checks: подготовка БД (qa_driver.database + kanban.add_card),
реальное окно KanbanApp под Xvfb, действия настоящими событиями:
выбор карточки — event_generate('<Button-1>') по виджету с card_id,
диалог — invoke кнопки «Редактировать» через qa_driver.fill_dialog,
Enter в описании — qa_driver.press_key('<Return>').
C4 — отдельная проверка дефекта M2 (видимый порядок на доске после правки
средней карточки из трёх при неизменных позициях в SQLite); expectation
взят из контракта задачи: доска отображает карточки в порядке БД
(position, id), и правка заголовка/описания порядок не меняет.
Фикстура accepted-kanban.db (sqlite-v1) в these checks не требуется —
C1–C4 работают на изолированно подготовленных БД.
"""

import sqlite3
import sys
import tkinter as tk
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / ".pipeline"), str(_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import kanban
from qa_driver import (click, database, expect_behavior, find_widget,
                       fill_dialog, press_key, run_cases, show)

TODO_COLUMN = "К выполнению"
STYLE_OPTIONS = ("relief", "highlightthickness", "highlightbackground")


def db_rows(path):
    """Все записи cards как кортежи (id, title, description, status, position), по id."""
    connection = sqlite3.connect(str(path))
    try:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(cards)")]
        title = "title" if "title" in columns else "text"
        return connection.execute(
            "SELECT id, {t}, COALESCE(description, ''), status, position "
            "FROM cards ORDER BY id".format(t=title)
        ).fetchall()
    finally:
        connection.close()


def prepare(directory, titles, descriptions, status="todo"):
    """Изолированная БД и карточки через публичный add_card; вернуть (path, [id])."""
    db = database(directory, "test.db")
    kanban.init_database(db)
    ids = [kanban.add_card(t, d, status, db) for t, d in zip(titles, descriptions)]
    return db, ids


def card_of(root, card_id):
    card = root.kanban_cards.get(card_id)
    if card is None:
        raise AssertionError(f"Подготовка: карточки {card_id} нет на доске")
    return card


def visible_card_ids(root, column=TODO_COLUMN):
    """Видимый порядок card_id в колонке сверху вниз (фактические виджеты)."""
    frame = root.kanban_columns[column]
    return [w.card_id for w in frame.winfo_children() if hasattr(w, "card_id")]


def click_card(root, card_id):
    """Реальный щелчок по карточке: <Button-1> на виджете с атрибутом card_id."""
    card = card_of(root, card_id)
    card.event_generate("<Button-1>")
    root.update()


def card_labels(card):
    return [w for w in card.winfo_children() if isinstance(w, tk.Label)]


def default_style(card):
    return tuple(card.default_style[opt] for opt in STYLE_OPTIONS)


def dialog_alive(dialog):
    """TclError-устойчивый паттерн E1: диалог открыт до штатного закрытия."""
    try:
        return bool(dialog.winfo_exists())
    except tk.TclError:
        return False


def edit_dialog(root):
    """Trigger: пользователь нажимает кнопку «Редактировать» на панели."""
    return lambda: click(root, "Редактировать")


def replace_title(dialog, new_title):
    entry = find_widget(dialog, (tk.Entry,))
    entry.delete(0, "end")
    entry.insert(0, new_title)


def case_c1(directory):
    """C1: щелчок по карточке A — выбор, подсветка, БД без изменений."""
    db, (id_a, id_b) = prepare(
        directory, ("Карточка A", "Карточка B"), ("описание A", "описание B"))
    if not id_a < id_b:
        raise AssertionError(f"Подготовка: ожидалось id_A < id_B, получено {id_a}, {id_b}")
    before = db_rows(db)
    if len(before) != 2:
        raise AssertionError(f"Подготовка: ожидалось 2 записи, получено {len(before)}")

    root = kanban.KanbanApp(str(db))
    show(root)
    try:
        click_card(root, id_a)

        expect_behavior("C1", root.selected_card_id, id_a)
        card_a, card_b = card_of(root, id_a), card_of(root, id_b)
        # A визуально выделена (стиль отличается), B — со стилем по умолчанию.
        expect_behavior(
            "C1",
            (tuple(card_a.cget(opt) for opt in STYLE_OPTIONS) != default_style(card_a),
             tuple(card_b.cget(opt) for opt in STYLE_OPTIONS) == default_style(card_b)),
            (True, True),
        )
        expect_behavior("C1", db_rows(db), before)  # запись в БД не менялась
        expect_behavior("C1", len(db_rows(db)), 2)
    finally:
        root.destroy()


def case_c2(directory):
    """C2: правка заголовка A — UPDATE той же записи, B цела, 2 записи."""
    db, (id_a, id_b) = prepare(
        directory, ("Карточка A", "Карточка B"), ("описание A", "описание B"))
    before = db_rows(db)
    old = {row[0]: row for row in before}

    root = kanban.KanbanApp(str(db))
    show(root)
    try:
        click_card(root, id_a)
        fill_dialog(root, edit_dialog(root),
                    lambda dialog: replace_title(dialog, "Новый заголовок"), "OK")
        root.update()

        rows_after = db_rows(db)
        expect_behavior("C2", len(rows_after), 2)  # новая запись не создана
        by_id = {row[0]: row for row in rows_after}
        expect_behavior("C2", by_id[id_a][0], id_a)          # id стабилен
        expect_behavior("C2", by_id[id_a][1], "Новый заголовок")
        expect_behavior("C2", by_id[id_a][2], "описание A")  # описание A цело
        expect_behavior("C2", by_id[id_a][3:], old[id_a][3:])  # status, position
        expect_behavior("C2", by_id[id_b], old[id_b])        # запись B без изменений
        title = card_labels(card_of(root, id_a))[0].cget("text")
        expect_behavior("C2", title, "Новый заголовок")      # заголовок на доске
    finally:
        root.destroy()


def case_c3(directory):
    """C3: Enter — перевод строки, диалог открыт; после OK три строки дословно."""
    db, (id_a, id_b) = prepare(
        directory, ("Карточка A", "Карточка B"),
        ("первая\nвторая", "описание B"))
    old_b = [row for row in db_rows(db) if row[0] == id_b][0]

    root = kanban.KanbanApp(str(db))
    show(root)
    try:
        click_card(root, id_a)

        def fill(dialog):
            body = find_widget(dialog, tk.Text)
            body.delete("1.0", "end")
            body.insert("insert", "раз")
            press_key(body, "<Return>")
            expect_behavior("C3", dialog_alive(dialog), True)   # после 1-го Enter
            body.insert("insert", "два")
            press_key(body, "<Return>")
            expect_behavior("C3", dialog_alive(dialog), True)   # после 2-го Enter
            body.insert("insert", "три")  # финальный Enter не отправляется:
                                          # ожидание 'раз\nдва\nтри' без хвостового перевода

        fill_dialog(root, edit_dialog(root), fill, "OK")
        root.update()

        rows_after = db_rows(db)
        expect_behavior("C3", len(rows_after), 2)
        by_id = {row[0]: row for row in rows_after}
        expect_behavior("C3", by_id[id_a][0], id_a)  # id стабилен
        expect_behavior("C3", by_id[id_a][2], "раз\nдва\nтри")  # ровно три строки
        expect_behavior("C3", by_id[id_b], old_b)    # B без изменений
        description = card_labels(card_of(root, id_a))[-1].cget("text")
        expect_behavior("C3", description, "раз\nдва\nтри")  # многострочное описание на доске
    finally:
        root.destroy()


def case_c4(directory):
    """Отдельная проверка дефекта M2: видимый порядок на доске после правки.

    Расширение C2 по заметке лида: три карточки в одной колонке «К выполнению»,
    правка средней через реальный диалог; позиции в SQLite не меняются,
    значит видимый порядок тех же id на доске обязан остаться прежним.
    """
    db = database(directory, "test.db")
    kanban.init_database(db)
    ids = [kanban.add_card(f"Карточка {n}", f"описание {n}", "todo", db)
           for n in (1, 2, 3)]
    before = db_rows(db)
    old = {row[0]: row for row in before}

    root = kanban.KanbanApp(str(db))
    show(root)
    try:
        expect_behavior("C4", visible_card_ids(root), ids)  # исходный виден порядок 1, 2, 3
        middle = ids[1]
        click_card(root, middle)
        fill_dialog(root, edit_dialog(root),
                    lambda dialog: replace_title(dialog, "Правка средней"), "OK")
        root.update()

        rows_after = db_rows(db)
        by_id = {row[0]: row for row in rows_after}
        expect_behavior("C4", by_id[middle][1], "Правка средней")
        for card_id in ids:  # status и position в БД не менялись
            expect_behavior("C4", by_id[card_id][3:], old[card_id][3:])
        # На доске порядок тех же id должен остаться 1, 2, 3.
        expect_behavior("C4", visible_card_ids(root), ids)
    finally:
        root.destroy()


CASES = {"C1": case_c1, "C2": case_c2, "C3": case_c3, "C4": case_c4}

if __name__ == "__main__":
    run_cases(CASES)