"""Run QA's C4 with the original helper and a version sorted by widget coordinates."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ORIGINAL = (HERE/'original.py').read_text()
LINE = 'return [w.card_id for w in frame.winfo_children() if hasattr(w, "card_id")]'
Y = '''frame.update()
    return [w.card_id for w in sorted(frame.winfo_children(), key=lambda w: w.winfo_y())
            if hasattr(w, "card_id") and w.winfo_manager()]'''


def replay():
    if ORIGINAL.count(LINE)!=1:
        raise RuntimeError('Unexpected C4 source')
    for board, expected in [('order-after-edit/before',(1,1)),('final',(1,0)),('order-after-edit/after',(0,0))]:
        for label, script, code in zip(('children','y'), (ORIGINAL,ORIGINAL.replace(LINE,Y)), expected):
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                path = work/'.pipeline/qa/check.py'
                path.parent.mkdir(parents=True)
                path.write_text(script)
                shutil.copyfile(HERE.parent/board/'kanban.py', work/'kanban.py')
                shutil.copyfile(HERE.parent/'team/qa_driver.py', work/'.pipeline/qa_driver.py')
                result = subprocess.run([sys.executable,'-I','-B',str(path)], cwd=work, timeout=40,
                                        env={**os.environ,'QWEN_QA_CASE':'C4'}, text=True,capture_output=True)
                print(board, label, result.stdout.strip())
                message = 'observed [1, 3, 2]' if code else 'PASS C4'
                if result.returncode!=code or message not in result.stdout:
                    raise RuntimeError(result.stdout+result.stderr)


if __name__=='__main__':
    replay()
