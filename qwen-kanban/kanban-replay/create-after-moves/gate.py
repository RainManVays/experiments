"""Hidden gate: a new card stays last across restarts and lands in the open board's database.

Usage: xvfb-run -a /usr/bin/python3 -I gate.py WORK_DIR
Prints one JSON line per check and exits 0 only when every check passes.
Every scenario runs in its own temporary directory, which is also the current directory,
so a write to the default kanban.db shows up there.
"""
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path

TODO, DOING = 'К выполнению', 'В работе'


def load_app(source: Path, scratch: Path):
    target = scratch / 'kanban.py'
    shutil.copyfile(source / 'kanban.py', target)
    spec = importlib.util.spec_from_file_location('kanban_under_gate', target)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def visible(app, column: str) -> list[int]:
    app.update()
    frame = app.kanban_columns[column]
    cards = [w for w in frame.winfo_children() if getattr(w, 'card_id', None) is not None and w.winfo_manager()]
    return [w.card_id for w in sorted(cards, key=lambda w: w.winfo_y())]


def board(app) -> dict[str, list[int]]:
    return {column: visible(app, column) for column in (TODO, DOING)}


def reopened(kanban, db: Path) -> dict[str, list[int]]:
    app = kanban.KanbanApp(str(db))
    try:
        return board(app)
    finally:
        app.destroy()


def create(app, kanban, title: str) -> int:
    dialog = kanban.CardDialog(app)
    dialog.title_entry.insert(0, title)
    dialog.description_text.insert('1.0', 'описание')
    dialog._on_ok()
    app.update()
    registry = getattr(app, 'kanban_cards', {})
    return max(registry)


def rows(db: Path) -> list[tuple]:
    if not db.exists():
        return []
    with sqlite3.connect(db) as connection:
        try:
            return connection.execute('SELECT id, status, position FROM cards ORDER BY id').fetchall()
        except sqlite3.OperationalError:
            return []


def check_add_card_after_moves(kanban, here: Path) -> list[str]:
    db = here / 'selected.db'
    kanban.init_database(str(db))
    ids = [kanban.add_card(f'Карточка {n}', '', 'todo', path=str(db)) for n in range(1, 6)]
    app = kanban.KanbanApp(str(db))
    try:
        for card_id in ids[:3]:
            app.move_card_to_end(card_id, 'in_progress')
        app.destroy()
    except Exception:
        app.destroy()
        raise
    new_id = kanban.add_card('Карточка 6', '', 'todo', path=str(db))
    after = reopened(kanban, db)
    want = {TODO: [ids[3], ids[4], new_id], DOING: ids[:3]}
    return [] if after == want else [f'после перезапуска {after}, ожидалось {want}']


def check_dialog_after_moves(kanban, here: Path) -> list[str]:
    db = here / 'selected.db'
    kanban.init_database(str(db))
    app = kanban.KanbanApp(str(db))
    try:
        ids = [create(app, kanban, f'Карточка {n}') for n in range(1, 6)]
        for card_id in ids[:3]:
            app.move_card_to_end(card_id, 'in_progress')
        new_id = create(app, kanban, 'Карточка 6')
        before = board(app)
    finally:
        app.destroy()
    after = reopened(kanban, db)
    want = {TODO: [ids[3], ids[4], new_id], DOING: ids[:3]}
    problems = []
    if before != want:
        problems.append(f'до закрытия {before}, ожидалось {want}')
    if after != want:
        problems.append(f'после перезапуска {after}, ожидалось {want}')
    return problems


def check_dialog_writes_open_db(kanban, here: Path) -> list[str]:
    db = here / 'selected.db'
    kanban.init_database(str(db))
    app = kanban.KanbanApp(str(db))
    try:
        new_id = create(app, kanban, 'Только в selected.db')
    finally:
        app.destroy()
    problems = []
    stored = [r[0] for r in rows(db)]
    if new_id not in stored:
        problems.append(f'карточки {new_id} нет в selected.db: {rows(db)}')
    stray = rows(here / 'kanban.db')
    if stray:
        problems.append(f'в kanban.db текущего каталога появились записи {stray}')
    if new_id not in reopened(kanban, db)[TODO]:
        problems.append('после перезапуска на selected.db карточки нет на доске')
    return problems


def check_e1_labels(kanban, here: Path) -> list[str]:
    """sqlite-v1 base of stage E1: status stored as the column label, no description column."""
    db = here / 'accepted-e1.db'
    with sqlite3.connect(db) as connection:
        connection.execute('CREATE TABLE cards (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, '
                           'status TEXT NOT NULL, position INTEGER NOT NULL)')
        connection.executemany('INSERT INTO cards (text, status, position) VALUES (?, ?, ?)',
                               [('Старая 1', TODO, 0), ('Старая 2', TODO, 1), ('Старая 3', TODO, 2),
                                ('Старая 4', DOING, 0)])
    kanban.init_database(str(db))
    app = kanban.KanbanApp(str(db))
    try:
        new_id = create(app, kanban, 'Новая в E1')
        before = board(app)
    finally:
        app.destroy()
    want = {TODO: [1, 2, 3, new_id], DOING: [4]}
    after = reopened(kanban, db)
    problems = []
    if before != want:
        problems.append(f'до закрытия {before}, ожидалось {want}')
    if after != want:
        problems.append(f'после перезапуска {after}, ожидалось {want}')
    return problems


def check_regression_reorder_edit(kanban, here: Path) -> list[str]:
    db = here / 'selected.db'
    kanban.init_database(str(db))
    a, b, c, d = (kanban.add_card(t, '', 'todo', path=str(db)) for t in 'ABCD')
    app = kanban.KanbanApp(str(db))
    problems = []
    try:
        app.move_card_up(c)                       # A C B D
        app.move_card_down(a)                     # C A B D
        app.move_card_up(c)                       # boundary no-op
        app.move_card_to_end(b, 'in_progress')    # todo: C A D, doing: B
        dialog = app.open_edit_dialog(a)
        dialog.title_entry.insert('end', ' правка')
        dialog._on_ok()
        before = board(app)
    finally:
        app.destroy()
    want = {TODO: [c, a, d], DOING: [b]}
    if before != want:
        problems.append(f'до закрытия {before}, ожидалось {want}')
    after = reopened(kanban, db)
    if after != want:
        problems.append(f'после перезапуска {after}, ожидалось {want}')
    title = kanban.fetch_card(a, str(db))['title']
    if title != 'A правка':
        problems.append(f'правка не сохранилась: {title!r}')
    return problems


def check_reorder_then_create(kanban, here: Path) -> list[str]:
    db = here / 'selected.db'
    kanban.init_database(str(db))
    app = kanban.KanbanApp(str(db))
    try:
        ids = [create(app, kanban, f'R{n}') for n in range(1, 4)]
        app.move_card_down(ids[0])                # R2 R1 R3
        app.move_card_to_end(ids[1], 'in_progress')
        new_id = create(app, kanban, 'R4')
        before = board(app)
    finally:
        app.destroy()
    want = {TODO: [ids[0], ids[2], new_id], DOING: [ids[1]]}
    after = reopened(kanban, db)
    problems = []
    if before != want:
        problems.append(f'до закрытия {before}, ожидалось {want}')
    if after != want:
        problems.append(f'после перезапуска {after}, ожидалось {want}')
    return problems


CHECKS = {
    'add-card-after-moves': check_add_card_after_moves,
    'dialog-after-moves': check_dialog_after_moves,
    'dialog-writes-open-db': check_dialog_writes_open_db,
    'e1-label-statuses': check_e1_labels,
    'reorder-move-edit-regression': check_regression_reorder_edit,
    'reorder-then-create': check_reorder_then_create,
}


def main() -> int:
    work = Path(sys.argv[1]).resolve()
    failed = 0
    with tempfile.TemporaryDirectory(prefix='create-gate-') as tmp:
        root = Path(tmp)
        try:
            kanban = load_app(work, root)
        except Exception:
            print(json.dumps({'check': 'import', 'pass': False,
                              'detail': traceback.format_exc()[-1500:]}, ensure_ascii=False))
            return 1
        for name, check in CHECKS.items():
            here = root / name
            here.mkdir()
            os.chdir(here)
            try:
                problems = check(kanban, here)
            except Exception:
                problems = [traceback.format_exc()[-1500:]]
            failed += bool(problems)
            print(json.dumps({'check': name, 'pass': not problems, 'detail': problems}, ensure_ascii=False))
        os.chdir(root)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
