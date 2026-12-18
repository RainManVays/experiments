"""Run from a graphical session or with xvfb-run -a python3 -I check.py."""
from pathlib import Path
import importlib.util
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent

def matrix(gate_file, folder, broken):
    spec = importlib.util.spec_from_file_location('order', gate_file)
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    passed = 0
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        app = gate.load_app(folder, scratch)
        for size in range(1, 6):
            for index in range(size):
                seeds = [(ch, 'todo') for ch in 'ABCDE'[:size]]
                issues = gate.scenario(app, scratch, f'case-{size}-{index}', seeds, [index])
                expected_shift = broken and index < size - 1
                ids = list(range(1, size + 1))
                changed = ids.copy()
                changed.append(changed.pop(index))
                if expected_shift:
                    if len(issues) != 1 or 'видимый порядок' not in issues[0] or str(changed) not in issues[0]:
                        raise RuntimeError((size, index, issues))
                elif issues:
                    raise RuntimeError((size, index, issues))
                passed += not issues
                print(' ', size, index + 1, *issues or ['OK'])
    print('Порядок сохранился в', passed, 'из 15 случаев')

def main():
    for task, baseline in [('order-after-edit', [False]*5),
                           ('create-after-moves', [False]*4 + [True, False])]:
        path = ROOT / task
        for version in ('before', 'after', 'final'):
            folder = ROOT / version if version == 'final' else path / version
            with tempfile.TemporaryDirectory() as tmp:
                result = subprocess.run([sys.executable, '-I', str(path / 'gate.py'), str(folder)],
                                        capture_output=True, text=True, cwd=tmp, timeout=60)
            rows = [json.loads(line) for line in result.stdout.splitlines()]
            actual = [row['pass'] for row in rows]
            expected = baseline if version == 'before' else [True] * len(baseline)
            print(task, version, sum(actual), '/', len(actual))
            if actual != expected or result.returncode != int(not all(expected)) or any(
                    'Traceback' in str(row.get('detail')) for row in rows):
                raise RuntimeError((rows, result.stderr))
            if task == 'order-after-edit':
                matrix(path / 'gate.py', folder, version == 'before')
    print('Наблюдения совпали с результатами статьи.')

if __name__ == '__main__':
    main()
