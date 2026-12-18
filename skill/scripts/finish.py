"""Local single-speaker timing and performance / storefront cuts. No network."""
import argparse
import html
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import render

FPS = 24


def check(ok, message):
    if not ok:
        raise ValueError(message)


def asset(base, name):
    check(isinstance(name, str) and name and not Path(name).drive, '只接受制作目录内的素材')
    p = (base/name).resolve()
    check(base in p.parents and p.is_file(), '缺少本地素材或素材越界')
    return p


def fingerprints(plan, *files):
    def digest(path):
        h=hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(1048576),b''):
                h.update(chunk)
        return h.hexdigest()
    return [hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest(),*(digest(p) for p in files)]


def duration(path, sound=True):
    streams = render.probe(path)['streams']
    kinds = ('video','audio') if sound else ('video',)
    values = []
    for kind in kinds:
        stream = next((s for s in streams if s['codec_type']==kind), None)
        check(stream, '素材缺少所需的音视频流')
        if stream.get('duration') not in ('N/A','',None):
            values.append(float(stream['duration']))
        else:
            tag=stream.get('tags',{}).get('DURATION','')
            check(re.fullmatch(r'[0-9]+:[0-9]+:[0-9.]+',tag),'素材时长无法核实，请转为带声 MP4')
            h,m,s=tag.split(':')
            values.append(int(h)*3600+int(m)*60+float(s)-float(stream.get('start_time',0)))
    check(all(math.isfinite(x) and x > 0 for x in values), '时长异常')
    if sound:
        check(abs(values[0]-values[1]) < .09, '音画长度差异需复核')
    return values[0]


def gaps(path, db):
    proc = subprocess.run([render.tool('ffmpeg'), '-hide_banner','-nostats','-i',str(path),
                           '-map','0:a:0','-af',f'silencedetect=n={db}dB:d=0.16','-f','null','-'],
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=180, check=True)
    return re.findall(r'\] silence_(start|end): ([0-9.]+)',proc.stderr.decode('utf8','replace'))


def regions(events, length):
    intervals = []
    last = 0.0
    for kind, num in events+[('start',str(length))]:
        t = min(float(num),length)
        if kind=='end':
            last = t
        elif t-last >= .12:
            intervals.append((round(last,3),round(t,3)))
    merged=[]
    for a,b in intervals:
        if merged and a-merged[-1][1]<.219:
            merged[-1]=(merged[-1][0],b)
        else:
            merged.append((a,b))
    return merged


def match(samples, phrases, length):
    # Require repeatable onsets at more than one energy threshold.
    valid = [x for x in samples if len(x)==len(phrases)]
    for spans in valid:
        if sum(all(abs(a-c)<=.12 and abs(b-d)<=.16 for (a,b),(c,d) in zip(spans,y))
               for y in valid) >= 2:
            return [[a,b,t] for (a,b),t in zip(spans,phrases)]
    raise ValueError('语段数量或边界不稳定。请复听后填写 times，不猜字幕时点')


def timing(path, plan, length):
    phrases = plan['phrases']
    check(isinstance(phrases,list) and 0<len(phrases)<=80, '需按实际听到的话分句')
    chosen = plan.get('times')
    if chosen is None:
        samples = [regions(gaps(path,db),length) for db in (-31,-30,-32,-28,-34)]
        lines = match(samples,phrases,length)
    else:
        check(len(chosen)==len(phrases), '人工时点须逐句对应')
        lines = [[a,b,t] for (a,b),t in zip(chosen,phrases)]
    pauses = []
    for i,(a,b,t) in enumerate(lines):
        check(0<=a<b<=length and (not i or a>=lines[i-1][1]),'字幕范围错误')
        if i and a-lines[i-1][1]>=.45:
            pauses.append([lines[i-1][1],a])
    return lines,pauses


def captions(lines):
    parts = []
    for i,(a,b,t) in enumerate(lines,1):
        check(isinstance(t,str) and t.strip() and not re.search(r'[{}<>\\\r\n]',t),'字幕含不支持的符号')
        # Round up to avoid showing the punchline before the speaker.
        start = math.ceil(a*FPS-1e-7)/FPS
        check(b>start, '字幕短于一帧')
        parts.append(f'{i}\n{render.stamp(start)} --> {render.stamp(b)}\n{t}\n')
    return '\n'.join(parts)+'\n'


def insert_window(pauses):
    a,b = max(pauses,key=lambda x:x[1]-x[0],default=(0,0))
    check(b-a+1e-7>=1.2,'没有足够的停顿，请改用常规剪辑')
    start = math.ceil((a+min(.45,(b-a)/4))*FPS)/FPS
    stop = min(start+1,math.floor((b-.3)*FPS)/FPS)
    return start,stop


def cut(main, length, product, end, plan, folder, lines, insert=None):
    tag = end is not None
    seconds = plan.get('outro_seconds',2) if tag else plan.get('food_seconds',1)
    seek = plan.get('food_in',0)
    check(0.25<=seconds<=10 and 0<=seek, '检查结尾和产品入点')
    seconds = round(seconds*FPS)/FPS
    total = round(length*FPS)/FPS + seconds
    width,height = (1280,720) if plan['ratio']=='16:9' else (720,1280)
    t = total-seconds
    inputs = ['-i',main,'-i',product]
    if tag:
        inputs += ['-loop','1','-framerate','24','-i',end]
    tail = plan.get('ambience_in',seek) if tag else seek
    check(0<=tail and tail+seconds<=duration(product)+.001, '环境声素材不足')
    check(seek+(seconds if not tag else insert[1]-insert[0])<=duration(product)+.001, '产品片段不足')
    norm = (f'setpts=PTS-STARTPTS,fps=24,scale={width}:{height}:force_original_aspect_ratio=decrease:'
            f'out_color_matrix=bt709:out_range=tv,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,'
            'setsar=1,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709')
    graph = [f'[0:v:0]{norm},trim=end_frame={round(t*FPS)}[base]']
    if tag:
        a,b = insert
        graph += [f'[1:v:0]trim=start={seek},{norm},trim=end_frame={round((b-a)*FPS)},setpts=PTS+{round(a*FPS)}[food]',
                  f"[base][food]overlay=eof_action=pass:repeatlast=0:enable='gte(n,{round(a*FPS)})*lt(n,{round(b*FPS)})'[body]",
                  f'[2:v:0]{norm},trim=end_frame={round(seconds*FPS)}[tail]']
        title = plan['place']
        base = 'body'
    else:
        graph += [f'[1:v:0]trim=start={seek},{norm},trim=end_frame={round(seconds*FPS)}[tail]']
        title = plan['shop']
        base = 'base'
    graph += [f'[{base}][tail]concat=n=2:v=1:a=0,split=2[clean][cc]',
              "[cc]subtitles=lines.srt:force_style='FontName=Noto Sans SC,FontSize=26,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H0014100E,Outline=1.8,Shadow=0.5,MarginV=22'[sub]",
              f'[0:a:0]atrim=end={t},asetpts=PTS-STARTPTS,aresample=48000,afade=t=out:st={t-.04}:d=0.04[a]',
              f'[1:a:0]atrim=start={tail}:duration={seconds},asetpts=PTS-STARTPTS,aresample=48000,'
              f'volume=0.65,afade=t=in:d=0.04,afade=t=out:st={seconds-.16}:d=0.16[b]',
              '[a][b]concat=n=2:v=0:a=1,asplit=2[s1][s2]']
    folder.mkdir()
    (folder/'lines.srt').write_text(captions(lines+[[t,total,title]]),'utf8')
    args = []
    for v,a,f in [('clean','s1','clean.mp4'),('sub','s2','captioned.mp4')]:
        args += ['-map',f'[{v}]','-map',f'[{a}]','-map_metadata',-1,'-c:v','libx264','-preset','veryfast',
                 '-crf',17,'-threads',3,'-pix_fmt','yuv420p','-c:a','aac','-b:a','160k','-movflags','+faststart',f]
    render.call('ffmpeg',*inputs,'-filter_complex',';'.join(graph),*args,cwd=folder)
    for f in ('clean.mp4','captioned.mp4'):
        render.check_export(render.probe(folder/f),total)
    return total

def main(plan_path, out):
    base = plan_path.resolve().parent
    plan = json.loads(plan_path.read_text('utf-8-sig'))
    check(not out.exists(),'请选择全新输出目录')
    primary = asset(base, plan['main'])
    product = asset(base, plan['product'])
    door = asset(base, plan['door'])
    check(door.suffix.lower() in ('.png','.jpg','.jpeg') and plan['ratio'] in ('16:9','9:16'),'检查门面和画幅')
    length = duration(primary)
    check(1<=length<=90, '本流程仅限单人短片')
    lines,pauses = timing(primary,plan,length)
    captions(lines)
    start,stop=insert_window(pauses)
    refs=[asset(base,plan['reference'])] if plan.get('reference') else []
    report = dict(inputs=fingerprints(plan,primary,product,door,*refs),lines=lines,pauses=pauses,insert=[start,stop],manual='times' in plan)
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as wd:
        p = Path(wd)/'result'
        p.mkdir()
        report['A']=cut(primary,length,product,None,plan,p/'A',lines)
        report['B']=cut(primary,length,product,door,plan,p/'B',lines,[start,stop])
        report['outputs']=fingerprints(lines,p/'A/captioned.mp4',p/'B/captioned.mp4')
        (p/'timing.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),'utf8')
        cards=''
        for variant,label,desc in [('A','原声喜剧','保留人物表演，最后切到产品'),('B','门店篇','停顿时切入产品，最后展示门店与地址')]:
            cards+=f'''<article><h2>{variant}　{label}<small>{report[variant]:g} 秒</small></h2>
<video controls playsinline preload="metadata" src="{variant}/captioned.mp4"></video>
<p>{desc}</p><a href="{variant}/clean.mp4">无后加字幕版</a>　<a href="{variant}/lines.srt" download>保存字幕</a></article>'''
        page=f'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>双版审片</title><style>body{{background:#101916;color:#faf8ee;max-width:1280px;padding:4vw;margin:auto;font:16px/1.6 system-ui}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:22px}}
article{{padding:20px;background:#202e2b;border-radius:16px}}video{{width:100%;border-radius:7px}}
h2{{margin:0 0 12px}}small{{float:right;font:14px/2 system-ui;color:#adbeb7}}a,b{{color:#ffd17b}}p{{color:#d1ddd7}}</style>
<b>双版审片　/　原声</b><h1>{html.escape(plan['shop'])}</h1><main>{cards}</main>
<p>请对比人物、笑点、店名和地址。两版使用同一条主镜头，B 版产品切入 {start:.2f}–{stop:.2f} 秒，结尾为静态门面图。请复核原声、口型和禁露信息。</p>
<script>for(const v of document.querySelectorAll('video'))v.onplay=()=>document.querySelectorAll('video').forEach(o=>{{if(v!==o)o.pause()}})</script>'''
        (p/'compare.html').write_text(page,'utf8')
        p.rename(out)
    return report


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('plan',type=Path)
    ap.add_argument('out',type=Path)
    args=ap.parse_args()
    try:
        print(json.dumps(main(args.plan,args.out),ensure_ascii=False))
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc) if type(exc)==ValueError else '请检查清单、素材和 FFmpeg')
