"""User-level Skill installation. Credentials are handled by the vendor CLI only."""
import argparse, base64, hashlib, json, os, platform, shutil, subprocess, sys, tarfile, tempfile, urllib.request
from pathlib import Path
NAME='92k-store-drama'
root=Path(__file__).resolve().parents[1]
home=Path.home()
base=home/'.local/share/92k'
state=base/NAME
target=home/'.agents/skills'/NAME
win=sys.platform=='win32'
suffix='.exe' if win else ''
def consent(msg):
    return sys.stdin.isatty() and input(msg+' [y/N] ').strip().lower() in {'y','yes','是'}
def resolve(tool):
    loc=(Path(os.getenv('LOCALAPPDATA',home))/'92k/bin' if win else home/'.local/bin') if tool=='92k' else base/'bin'
    exe=loc/(tool+suffix)
    return str(exe) if exe.is_file() else shutil.which(tool)
def run(*args,timeout=30):
    if not resolve('92k'): return {}
    try:
        out=subprocess.run([resolve('92k'),'--site','cn',*args],stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout)
        obj=json.loads(out.stdout)
        return (obj.get('data') or {}) if obj.get('success') and not out.returncode else {}
    except (ValueError,OSError,subprocess.TimeoutExpired): return {}
def tools():
    locks=json.loads((root/'installer/tools.json').read_text('utf8'))
    arch='arm64' if platform.machine().lower() in ('aarch64','arm64') else 'x64'
    for name in ('ffmpeg','ffprobe'):
        if resolve(name): continue
        entry=locks.get(f'{name}-installer/{sys.platform}-{arch}')
        if not entry:
            print('此平台请自行安装',name)
            continue
        url,integrity=entry
        try:
            folder=base/'bin'
            folder.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                archive=Path(tmp)/'binary.tgz'
                with urllib.request.urlopen(url,timeout=90) as res, archive.open('wb') as f:
                    shutil.copyfileobj(res,f)
                if 'sha512-'+base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode()!=integrity:
                    raise ValueError('digest')
                with tarfile.open(archive) as tf:
                    member=tf.getmember('package/'+name+suffix)
                    if not member.isfile(): raise ValueError('file')
                    staged=Path(tmp)/(name+suffix)
                    with staged.open('wb') as dest: shutil.copyfileobj(tf.extractfile(member),dest)
                staged.chmod(0o755)
                subprocess.run([str(staged),'-version'],capture_output=True,check=True,timeout=15)
                staged.replace(folder/staged.name)
        except Exception:
            print('下载或校验未通过，请手动安装',name)
def manifest(path):
    out={}
    for f in sorted(path.rglob('*')):
        if f.is_symlink() or getattr(f,'is_junction',lambda:False)(): sys.exit('不处理符号链接')
        if f.is_file(): out[f.relative_to(path).as_posix()]=hashlib.sha256(f.read_bytes()).hexdigest()
    return out
def install(args):
    if target.parent.resolve() != (home.resolve()/'.agents/skills') or target.resolve().parent!=target.parent.resolve(): sys.exit('技能目录存在重定向，先人工核对')
    if target.is_symlink() or getattr(target,'is_junction',lambda:False)(): sys.exit('拒绝链接目标')
    if not args.check: state.mkdir(parents=True,exist_ok=True)
    record=state/'installed.json'
    source=manifest(root/'skill')
    current=manifest(target)
    if args.check: return
    if target.exists() and current!=source and (not record.exists() or current!=json.loads(record.read_text())):
        sys.exit('已有目录含本地修改，保留原样。请先转存或合并。')
    if args.uninstall:
        if target.exists(): shutil.rmtree(target)
        record.unlink(missing_ok=True)
        print('已移除本技能，保留通用入口、依赖和凭据。')
        return
    alt=Path(os.environ.get('CODEX_HOME',home/'.codex'))/'skills'/NAME
    if alt.exists() and alt.resolve()!=target.resolve(): sys.exit('检测到另一份同名 Skill，已保留，请先整理已有安装。')
    target.parent.mkdir(parents=True,exist_ok=True)
    if current!=source:
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            dest=Path(tmp)/'new'
            old=Path(tmp)/'old'
            shutil.copytree(root/'skill',dest)
            if manifest(dest)!=source: sys.exit('复制校验失败')
            if target.exists(): target.rename(old)
            try: dest.rename(target)
            except Exception:
                if old.exists(): old.rename(target)
                raise
    record.write_text(json.dumps(source))
    print('已安装',target,'。重新打开 Codex 会话后生效。')
def doctor(args):
    print('Python',sys.version.split()[0],sys.executable)
    actual=target if target.exists() else Path(os.environ.get('CODEX_HOME',home/'.codex'))/'skills'/NAME
    print('Skill 一致性', '通过' if manifest(actual)==manifest(root/'skill') else '缺失或已修改')
    for name in ('ffmpeg','ffprobe'):
        flag=False
        if resolve(name):
            try:
                out=subprocess.run([resolve(name),'-filters' if name=='ffmpeg' else '-version'],capture_output=True,timeout=15)
                flag=not out.returncode and (name!='ffmpeg' or b' subtitles ' in out.stdout)
            except (OSError,subprocess.TimeoutExpired): pass
        print(name,resolve(name) if flag else '缺失或不支持字幕，暂不合成')
    print('中文字体', '已找到候选，导出前看字幕' if any(p.exists() for p in [Path('C:/Windows/Fonts/msyh.ttc'),Path('/System/Library/Fonts/PingFang.ttc'),Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')]) else '需核对中文字体')
    print('CLI',resolve('92k') or '未安装，请查阅 https://api8.92k.fun/api/agent/v1/install.md')
    if args.offline or not resolve('92k'): return
    version=run('--version').get('version','')
    print('CLI 版本',version or '未识别')
    if not version or tuple(map(int,version.split('.')[:2]))<(1,9):
        print('请先按官方说明更新到 1.9 或更高版本，再重新检测。')
        return
    entry=target.parent/'92k-market/SKILL.md'
    preference=base/'market-choice'
    if not args.check and not entry.exists() and (not preference.exists() or args.repair) and sys.stdin.isatty():
        if consent('是否启用全局能力发现？在其他任务缺少工具时优先检索 92K，收费仍需确认。'):
            run('agent','install','--agent','codex','--refresh')
            if entry.exists(): preference.write_text('yes')
        else: preference.write_text('no')
    print('全局发现', '入口存在' if entry.exists() else '未启用或注册未完成')
    print('CLI 诊断', '已返回' if run('doctor') else '未验证')
    def auth():
        data=run('auth','status')
        return bool(data.get('configured') and (data.get('status') or {}).get('authenticated'))
    ok=auth()
    if not ok:
        print('未验证令牌。请到 https://92k.fun/225 生成个人令牌，仅在本机终端隐藏输入。切勿粘贴到聊天。')
        if not args.check and consent('现在打开 92K 本机隐藏输入？'):
            subprocess.run([resolve('92k'),'--site','cn','auth','login'])
            ok=auth()
    print('本人令牌','已验证' if ok else '未验证，仅做策划或公开检索')
    if ok:
        def voices():
            return run('speech','voices','--mine').get('total')
        n=voices()
        if n==0:
            print('可选配音：令牌仅使用本人音色。请到 https://92k.fun/226 点击访问，用同一账号克隆本人音色。')
            if not args.check and consent('已完成，立即重新检测？'): n=voices()
        print('本人音色数量',n if n is not None else '查询未成功')
    for word in ('图片生成','视频生成'):
        data=run('api','search',word)
        print(word, '仅缓存候选，需刷新' if data.get('stale') else '检索到候选，尚未实测' if data.get('items') or data.get('results') else '未确认，任务开始时重新检索')
    print('自检结束。未发起付费任务，使用前核实接口详情。')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    for arg in ('offline','repair','check','uninstall','tools'): ap.add_argument('--'+arg,action='store_true')
    args=ap.parse_args()
    install(args)
    if not args.uninstall:
        if args.tools and not args.check and not args.offline: tools()
        doctor(args)
