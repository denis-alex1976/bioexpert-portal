@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=D:\BIOEXPERT_PORTABLE\PYTHON_PORTABLE\python.exe"
set "PATH=D:\BIOEXPERT_PORTABLE\GIT_PORTABLE\cmd;D:\BIOEXPERT_PORTABLE\GIT_PORTABLE\bin;%PATH%"
echo [1/3] Checking cloud DB snapshot...
"%PY%" -c "import gzip, sqlite3, tempfile; from pathlib import Path; from kb_engine.cloud_sync_pack import build_cloud_snapshot; db=Path('knowledge_core/kb.sqlite'); gz=Path('knowledge_core/kb_cloud.sqlite.gz'); need=(not gz.exists() or db.stat().st_mtime > gz.stat().st_mtime); res=build_cloud_snapshot() if need else {'status':'skipped'}; assert res.get('status') != 'error'; tf=Path(tempfile.mktemp(suffix='.sqlite')); tf.write_bytes(gzip.decompress(gz.read_bytes())); cx=sqlite3.connect(str(tf)); assert cx.execute('PRAGMA integrity_check').fetchone()[0]=='ok'; cx.close(); tf.unlink(missing_ok=True); print('Cloud snapshot verified OK:', res)"
if errorlevel 1 (
    echo [ERROR] Cloud snapshot verification failed! Push aborted.
    pause
    exit /b 1
)
echo [2/3] Staging and committing to Git...
git add -A
git commit -m "Update Bioexpert Portal %date% %time%"
echo [3/3] Pushing to origin/main...
git push
pause
