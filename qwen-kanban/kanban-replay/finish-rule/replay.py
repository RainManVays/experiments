"""Recompute the counts and replay the recorded three tests in one disposable directory."""
from pathlib import Path
import csv
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing

HERE = Path(__file__).resolve().parent


def counts():
    with (HERE/'turns.csv').open(encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    for variant in 'AB':
        total = [0,0,0,0]
        for seed in range(42,47):
            run = [r for r in rows if r['variant']==variant and int(r['seed'])==seed]
            final = run[-1]
            passed = int(final['score']) == 5
            ready = final['result_status']=='ready'
            touches = any(r['db_present']=='1' or
                          set(r['db_events'].split()) & {'create','modify','moved_to','moved_from','delete'}
                          for r in run)
            flags = [passed, passed and ready, passed and ready and final['db_present']=='0',
                     passed and ready and not touches]
            total = [a+int(b) for a,b in zip(total,flags)]
        print(variant, '5/5, ready, clean at end, clean throughout', total, flush=True)
        if total != {'A':[5,2,2,1],'B':[5,5,4,1]}[variant]:
            raise RuntimeError('Unexpected counts')


def replay():
    with tempfile.TemporaryDirectory() as name:
        work = Path(name)
        (work/'checks').mkdir()
        for i,(turn,board,test) in enumerate([
            (3,HERE.parent/'order-after-edit/before/kanban.py','test44_first.py'),
            (6,HERE/'board44.py','test44_first.py'),
            (8,HERE/'board44.py','test44_last.py'),
        ],1):
            shutil.copyfile(board, work/'kanban.py')
            shutil.copyfile(HERE/test,work/'checks/test.py')
            result = subprocess.run([sys.executable,'-I','-B','checks/test.py'], cwd=work,
                                    text=True,capture_output=True,timeout=40)
            db = work/'kanban.db'
            if not db.is_file():
                raise RuntimeError(result.stdout+result.stderr)
            with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as conn:
                cards = conn.execute('select id, text from cards order by id').fetchall()
            print('44B',turn,'exit',result.returncode,'kanban.db',cards)
            if cards != [(idx,'D') for idx in range(1,i+1)] or result.returncode != (1 if turn==3 else 0):
                raise RuntimeError(result.stdout+result.stderr)


if __name__ == '__main__':
    counts()
    replay()
