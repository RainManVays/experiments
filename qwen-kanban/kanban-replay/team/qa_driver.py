"""Tk operations and independent acceptance cases for the kanban harness."""

import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk


def widgets(root):
    """Return the widget tree below root in breadth-first order."""
    found = list(root.winfo_children())
    for child in found:
        found.extend(child.winfo_children())
    return found


def find_widget(root, classes, *, text=None):
    """Find one real widget by class and optionally its visible text."""
    matches = [
        widget for widget in widgets(root)
        if isinstance(widget, classes) and (text is None or 'text' in widget.keys() and widget.cget('text') == text)
    ]
    if len(matches) != 1:
        raise AssertionError(f'Expected one widget for {classes!r}, {text!r}, found {len(matches)}.')
    return matches[0]


def show(root):
    root.deiconify()
    root.update()
    if not root.winfo_viewable():
        raise AssertionError('The test window is not visible.')
    return root


def press_key(widget, sequence):
    root = widget.winfo_toplevel()
    show(root)
    widget.focus_force()
    root.update()
    if widget.focus_get() != widget:
        raise AssertionError('The test widget could not gain focus.')
    widget.event_generate(sequence)
    root.update()


def text_value(widget):
    return widget.get('1.0', 'end-1c')


def click(root, label):
    button = find_widget(root, (tk.Button, ttk.Button), text=label)
    failures = []
    top = root._root()
    previous = top.report_callback_exception
    top.report_callback_exception = lambda _kind, error, _trace: failures.append(error)
    try:
        button.invoke()
    finally:
        top.report_callback_exception = previous
    if failures:
        raise failures[0]


def complete_dialog(root, trigger, fill, *, timeout_ms=1800):
    """Open a modal dialog through the application and fill its Toplevel."""
    before = set(widgets(root))
    outcome = []
    deadline = time.monotonic() + timeout_ms / 1000
    pending = None

    def new_dialogs():
        return [widget for widget in widgets(root)
                if isinstance(widget, tk.Toplevel) and widget not in before]

    def handle():
        nonlocal pending
        pending = None
        dialogs = new_dialogs()
        if time.monotonic() >= deadline:
            outcome.append(AssertionError('The test did not complete the dialog within its deadline.'))
            for dialog in dialogs:
                dialog.destroy()
            return
        if not dialogs:
            pending = root.after(15, handle)
            return
        dialog = dialogs[0]
        try:
            fill(dialog)
            if dialog.winfo_exists():
                raise AssertionError('The filled dialog is still open. Invoke its confirmation button.')
        except Exception as error:
            outcome.append(error)
            for incomplete in new_dialogs():
                incomplete.destroy()
        else:
            outcome.append(None)

    pending = root.after(0, handle)
    try:
        trigger()
        while not outcome:
            root.update()
            time.sleep(.01)
    finally:
        if pending is not None:
            root.after_cancel(pending)
    if outcome[0] is not None:
        raise outcome[0]
    root.update()


def fill_dialog(root, trigger, fill, label, *, timeout_ms=1800):
    """Populate fields, invoke the terminal button and finish without walking destroyed children."""
    def finish(dialog):
        fill(dialog)
        click(dialog, label)

    complete_dialog(root, trigger, finish, timeout_ms=timeout_ms)


def expect_behavior(criterion, actual, expected):
    """Report a product mismatch after the test has performed the public action."""
    if actual != expected:
        # Keep the evidence on one line even for multiline application data.
        print(f'BEHAVIOR {criterion} · expected {expected!r} · observed {actual!r}', flush=True)
        raise AssertionError(f'{criterion}: expected {expected!r}, observed {actual!r}')


def database(directory, name='test.db', *, fixture=None):
    """Allocate a private database path or make a private copy of a named input fixture."""
    if Path(name).name != name or name in ('', '.', '..'):
        raise ValueError('Choose a database filename inside the scenario directory.')
    destination = Path(directory)/name
    if fixture is not None:
        shutil.copyfile(fixture, destination)
    return destination


def run_cases(cases):
    """Run scenario functions case(directory) with independent temporary data."""
    selected = os.environ.get('QWEN_QA_CASE')
    order = [selected] if selected else list(cases)
    if selected and selected not in cases:
        raise ValueError(f'Unknown test case {selected!r}. Available cases: {list(cases)}.')
    for case in order:
        with TemporaryDirectory(prefix='kanban-qa-') as scratch:
            cases[case](Path(scratch))
        print(f'PASS {case}', flush=True)


def selftest():
    root = show(tk.Tk())
    observed = []

    def open_dialog():
        dialog = tk.Toplevel(root)
        entry = ttk.Entry(dialog)
        entry.pack()
        body = tk.Text(dialog)
        body.pack()

        def save():
            observed.append((entry.get(), text_value(body)))
            dialog.destroy()

        ttk.Button(dialog, text='Save', command=save).pack()
        ttk.Button(dialog, text='Cancel', command=dialog.destroy).pack()

    def fill(dialog):
        find_widget(dialog, (tk.Entry, ttk.Entry)).insert(0, 'label')
        body = find_widget(dialog, tk.Text)
        body.insert('1.0', 'first')
        body.mark_set('insert', 'end-1c')
        press_key(body, '<Return>')
        body.insert('insert', 'second')

    try:
        fill_dialog(root, open_dialog, fill, 'Save')
        fill_dialog(root, open_dialog, lambda _dialog: None, 'Cancel')
        assert observed == [('label', 'first\nsecond')]
    finally:
        root.destroy()


if __name__ == '__main__':
    selftest()
