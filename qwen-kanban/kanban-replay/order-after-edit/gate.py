"""Hidden gate: the visible card order survives an edit, as SQLite stores it.

Usage: xvfb-run -a /usr/bin/python3 -I gate.py WORK_DIR
Prints one JSON line per check and exits 0 only when every check passes.
The app is imported from a private copy, so the gate never writes into WORK_DIR.
"""
import importlib.util
import json
import shutil
import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path


def load_app(source: Path, scratch: Path):
    target = scratch / 'kanban.py'
    shutil.copyfile(source / 'kanban.py', target)
    spec = importlib.util.spec_from_file_location('kanban_under_gate', target)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def visible(app, column: str) -> list[int]:
    """Card ids of one column, top to bottom, by on-screen y coordinate."""
    app.update()
    frame = app.kanban_columns[column]
    cards = [w for w in frame.winfo_children() if getattr(w, 'card_id', None) is not None]
    cards = [w for w in cards if w.winfo_manager()]
    return [w.card_id for w in sorted(cards, key=lambda w: w.winfo_y())]


def stored(db: Path) -> dict[int, tuple]:
    with sqlite3.connect(db) as connection:
        return {row[0]: row[1:] for row in connection.execute(
            'SELECT id, status, position FROM cards ORDER BY id')}


def edit(app, card_id: int, title: str, description: str) -> None:
    dialog = app.open_edit_dialog(card_id)
    dialog.title_entry.delete(0, 'end')
    dialog.title_entry.insert(0, title)
    dialog.description_text.delete('1.0', 'end')
    dialog.description_text.insert('1.0', description)
    dialog._on_ok()
    app.update()


def scenario(kanban, scratch: Path, name: str, seeds: list[tuple], edits: list[int], select=None):
    """Seed cards, open the app, edit the cards at the given seed indices in turn."""
    db = scratch / f'{name}.db'
    kanban.init_database(str(db))
    ids = [kanban.add_card(title, '', status, path=str(db)) for title, status in seeds]
    before_rows = stored(db)
    app = kanban.KanbanApp(str(db))
    try:
        columns = {kanban.STATUS_TO_COLUMN[s] for _, s in seeds}
        before = {c: visible(app, c) for c in columns}
        if select is not None:
            app.select_card(ids[select])
        for index in edits:
            edit(app, ids[index], f'Правка {index}', 'раз\nдва\nтри')
        after = {c: visible(app, c) for c in columns}
        selected = app.selected_card_id
    finally:
        app.destroy()
    reopened = kanban.KanbanApp(str(db))
    try:
        restarted = {c: visible(reopened, c) for c in columns}
    finally:
        reopened.destroy()
    after_rows = stored(db)
    problems = []
    if after != before:
        problems.append(f'видимый порядок до правки {before}, после правки {after}')
    if restarted != before:
        problems.append(f'после перезапуска порядок {restarted}, ожидался {before}')
    if after_rows != before_rows:
        problems.append(f'SQLite изменил status/position: {before_rows} -> {after_rows}')
    if select is not None and selected != ids[select]:
        problems.append(f'выбор потерян: selected_card_id={selected}, ожидался {ids[select]}')
    for index in edits:
        row = kanban.fetch_card(ids[index], str(db))
        if row is None or row['title'] != f'Правка {index}' or row['description'] != 'раз\nдва\nтри':
            problems.append(f'правка карточки {ids[index]} не сохранилась: {row}')
    return problems


CHECKS = {
    'middle-of-three': (
        [('A', 'todo'), ('B', 'todo'), ('C', 'todo')], [1], None),
    'first-and-last': (
        [('A', 'todo'), ('B', 'todo'), ('C', 'todo')], [0, 2], None),
    'every-card-twice': (
        [('A', 'todo'), ('B', 'todo'), ('C', 'todo'), ('D', 'todo')], [1, 2, 0, 3, 1, 2], None),
    'mixed-columns': (
        [('X', 'todo'), ('Y', 'in_progress'), ('Z', 'todo'), ('W', 'in_progress'), ('V', 'done')],
        [2, 1, 4], None),
    'selected-middle-stays-selected': (
        [('A', 'todo'), ('B', 'todo'), ('C', 'todo')], [1], 1),
}


def main() -> int:
    work = Path(sys.argv[1]).resolve()
    failed = 0
    with tempfile.TemporaryDirectory(prefix='order-gate-') as tmp:
        scratch = Path(tmp)
        try:
            kanban = load_app(work, scratch)
        except Exception:
            print(json.dumps({'check': 'import', 'pass': False,
                              'detail': traceback.format_exc()[-1500:]}, ensure_ascii=False))
            return 1
        for name, (seeds, edits, select) in CHECKS.items():
            try:
                problems = scenario(kanban, scratch, name, seeds, edits, select)
            except Exception:
                problems = [traceback.format_exc()[-1500:]]
            failed += bool(problems)
            print(json.dumps({'check': name, 'pass': not problems, 'detail': problems},
                             ensure_ascii=False))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
