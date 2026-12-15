import json,os,sys,tempfile,subprocess,shutil
from pathlib import Path
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as temp:
    h=Path(temp)
    env=dict(os.environ,HOME=temp,USERPROFILE=temp,CODEX_HOME=str(h/'.codex'),PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
    def run(cmd,fail=False):
        proc=subprocess.run(cmd,env=env,capture_output=True,timeout=90)
        if bool(proc.returncode)!=fail:raise RuntimeError(proc.stderr.decode('utf8','replace')[-500:])
    def install(*args,fail=False):
        run([sys.executable,str(root/'installer/setup.py'),'--offline',*args],fail)
    install()
    dest=h/'.agents/skills/92k-store-drama'
    assert (dest/'SKILL.md').exists()
    install()
    install('--check')
    run([sys.executable,str(dest/'scripts/check_plan.py'),str(dest/'assets/voices.json'),'--draft'])
    (dest/'mine.md').write_text('customer')
    install(fail=True)
    install('--uninstall',fail=True)
    assert (dest/'mine.md').read_text()=='customer'
    (dest/'mine.md').unlink()
    install('--uninstall')
    assert not dest.exists()
    if os.name!='nt':
        run(['sh',str(root/'install.sh'),'--offline'])
        assert dest.exists()
    print('PASS isolated install / check / re-install / user file protection / uninstall')
