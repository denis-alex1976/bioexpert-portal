import pathlib, py_compile, sqlite3

p = pathlib.Path('auth_rbac.py')
txt = p.read_text(encoding='utf-8')
old_line = '                        subprocess.Popen([sys.executable, "worker.py"]'
new_line = '                        import subprocess, sys\n                        subprocess.Popen([sys.executable, "worker.py"]'
assert old_line in txt, 'Target line 1601 not found'
p.write_text(txt.replace(old_line, new_line, 1), encoding='utf-8')
py_compile.compile(str(p), doraise=True)

cx = sqlite3.connect('knowledge_core/kb.sqlite', timeout=10)
cx.execute("DELETE FROM jobs WHERE job_id LIKE 'STD_BATCH_%' AND status='queued'")
cx.commit()
cx.close()
print('OK: subprocess & sys imported in auth_rbac.py, stale STD_BATCH cleared!')
