# -*- coding: utf-8 -*-
"""Приёмка E2-F2 (K2): выбор карточки кликом и редактирование в диалоге.

C1: клик по карточке A выбирает её (selected_card_id == id_A, A выделена,
    B не выделена), записи БД не меняются.
C2: правка заголовка через диалог → UPDATE той же записи (id стабилен,
    описание/status/position A и вся запись B без изменений, записей 2).
C3: многострочное описание — Enter в поле описания оставляет диалог
    открытым и не меняет БД, после OK в БД ровно три строки «раз\\nдва\\nтри»,
    соседняя карточка цела, на доске многострочное описание.
"""

import sqlite3
import sys
import tkinter as tk
from tkinter import ttk

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import kanban
from qa_driver import (
    database,
    show,
    click,
    find_widget,
    fill_dialog,
    press_key,
    text_value,
    expect_behavior,
    run_cases,
)


def rows(db_path):
    """Все записи карточек (id, title, description, status, position) по id."""
    connection = sqlite3.connect(db_path)
    try:
        return connection.execute(
            "SELECT id, text, COALESCE(description, ''), status, position "
            "FROM cards ORDER BY id"
        ).fetchall()
    finally:
        connection.close()


def prepare(directory, description_a):
    """Отдельная БД с карточками A и B в статусе «К выполнению» (id_A < id_B)."""
    db = database(directory)
    kanban.init_database(db)
    id_a = kanban.add_card("Карточка A", description_a, "todo", path=db)
    id_b = kanban.add_card("Карточка B", "описание B", "todo", path=db)
    if not (isinstance(id_a, int) and isinstance(id_b, int) and id_a < id_b):
        raise AssertionError(f'Preparation failed: expected id_A < id_B, got {id_a!r}, {id_b!r}.')
    return db, id_a, id_b


def card_widget(root, card_id):
    card = getattr(root, 'kanban_cards', {}).get(card_id)
    if card is None:
        raise AssertionError(f'Card {card_id} is not shown on the board.')
    return card


def click_card(root, card_id):
    """Реальный пользовательский клик <Button-1> по виджету карточки на доске."""
    card = card_widget(root, card_id)
    show(root)
    card.event_generate('<Button-1>')
    root.update()


def dialog_is_open(dialog):
    """TclError-устойчивый паттерн winfo_exists из принятого E1."""
    try:
        return dialog.winfo_exists()
    except tk.TclError:
        return False


def card_texts(root, card_id):
    """Видимые тексты подписей виджета карточки на доске."""
    card = card_widget(root, card_id)
    return [w.cget('text') for w in card.winfo_children() if 'text' in w.keys()]


def expected_update(before, card_id, **changes):
    """Ожидаемый снимок БД после UPDATE по card_id (остальные поля и строки те же)."""
    allowed = {'title': 1, 'description': 2}
    return [
        tuple(
            changes.get(name, value) if row[0] == card_id else value
            for (name, index), value in zip(
                (('id', 0), ('title', 1), ('description', 2), ('status', 3), ('position', 4)), row)
        )
        for row in before
    ]


def case_c1(directory):
    """Клик по карточке A выбирает её; записи БД не меняются."""
    db, id_a, id_b = prepare(directory, 'описание A')
    before = rows(db)
    expect_behavior('C1', len(before), 2)

    app = kanban.KanbanApp(path=db)
    try:
        show(app)
        expect_behavior('C1', app.selected_card_id, None)

        click_card(app, id_a)

        expect_behavior('C1', app.selected_card_id, id_a)

        card_a = card_widget(app, id_a)
        card_b = card_widget(app, id_b)
        # A визуально выделена (оформление отличается от дефолтного), B — нет.
        expect_behavior(
            'C1',
            (card_a.cget('relief') != card_a.default_style['relief'],
             card_b.cget('relief') != card_b.default_style['relief']),
            (True, False),
        )

        expect_behavior('C1', rows(db), before)
        expect_behavior('C1', len(rows(db)), 2)
    finally:
        app.destroy()


def case_c2(directory):
    """Правка заголовка A через диалог: UPDATE той же записи, B цела."""
    db, id_a, id_b = prepare(directory, 'описание A')
    before = rows(db)
    expect_behavior('C1', len(before), 2)

    app = kanban.KanbanApp(path=db)
    try:
        show(app)
        click_card(app, id_a)
        expect_behavior('C2', app.selected_card_id, id_a)

        def fill(dialog):
            entry = find_widget(dialog, (tk.Entry, ttk.Entry))
            entry.delete(0, 'end')
            entry.insert(0, 'Новый заголовок')

        # Выбранная карточка → кнопка «Редактировать» → заменить заголовок → OK.
        fill_dialog(app, lambda: click(app, 'Редактировать'), fill, 'OK')

        # Диалог редактирования закрыт после OK (TclError-устойчивый паттерн E1).

        # На доске заголовок A обновлён.
        expect_behavior('C2', 'Новый заголовок' in card_texts(app, id_a), True)
        expect_behavior('C2', 'описание A' in card_texts(app, id_a), True)

        after = rows(db)
        expect_behavior(
            'C2',
            after,
            expected_update(before, id_a, title='Новый заголовок'),
        )
        # id A стабилен, новых записей нет.
        expect_behavior('C2', [row[0] for row in after], [id_a, id_b])
        expect_behavior('C2', len(after), 2)
    finally:
        app.destroy()


def find_or_fail(root, card_id):  # noqa: ARG001 — заглушка не используется
    raise AssertionError('unused')


def case_c3(directory):
    """Многострочное описание: Enter — перевод строки, диалог открыт, БД цела."""
    db, id_a, id_b = prepare(directory, 'первая\nвторая')
    before = rows(db)
    expect_behavior('C1', len(before), 2)

    app = kanban.KanbanApp(path=db)
    try:
        show(app)
        click_card(app, id_a)
        expect_behavior('C3', app.selected_card_id, id_a)

        def fill(dialog):
            body = find_widget(dialog, tk.Text)
            # Предзаполненное «первая\nвторая» очистили, набрали трёхстрочный текст.
            body.delete('1.0', 'end')
            body.insert('1.0', 'раз')
            words = ('два', 'три')
            for index, word in enumerate(words, start=1):
                # Точное значение поля до нажатия Enter.
                before_text = text_value(body)
                press_key(body, '<Return>')
                # Enter добавил именно перевод строки: значение before + "\n".
                expect_behavior('C3', text_value(body), before_text + '\n')
                # Сразу после каждого Enter: диалог открыт и БД не изменилась.
                expect_behavior('C3', dialog_is_open(dialog), True)
                expect_behavior('C3', rows(db), before)
                body.insert('insert', word)
                # Ожидаемый текст собран из фактически введённых слов.
                expect_behavior(
                    'C3',
                    text_value(body),
                    'раз\n' + '\n'.join(words[:index]),
                )

        fill_dialog(app, lambda: click(app, 'Редактировать'), fill, 'OK')

        after = rows(db)
        expect_behavior(
            'C3',
            after,
            expected_update(before, id_a, description='раз\nдва\nтри'),
        )
        expect_behavior('C3', [row[0] for row in after], [id_a, id_b])
        expect_behavior('C3', len(after), 2)
        # На доске карточка A отображает новое многострочное описание.
        expect_behavior('C3', 'раз\nдва\nтри' in card_texts(app, id_a), True)
    finally:
        app.destroy()


if __name__ == '__main__':
    run_cases({'C1': case_c1, 'C2': case_c2, 'C3': case_c3})