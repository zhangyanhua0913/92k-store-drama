"""Assemble approved local shots with their own audio, optional voice tracks and captions."""
import argparse, json, os, shutil, subprocess as sp, tempfile, re
from pathlib import Path
BIN=Path.home()/'.local/share/92k/bin'
def tool(name):
    p=BIN/(name+('.exe' if os.name=='nt' else ''))
    return str(p) if p.is_file() else shutil.which(name) or name
def call(name,*args,cwd=None):
    return sp.run([tool(name),'-v','error',*map(str,args)],check=True,stdin=sp.DEVNULL,stdout=sp.PIPE,cwd=cwd,timeout=240).stdout
def probe(path):
    return json.loads(call('ffprobe','-show_streams','-show_format','-of','json',path))
def stamp(t):
    ms=round(t*1000)
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
def render(plan,folder,output):
    folder=folder.resolve()
    output=output.resolve()
    if output.exists(): raise ValueError('请选择尚不存在的输出目录')
    output.parent.mkdir(parents=True,exist_ok=True)
    def asset(name):
        p=(folder/name).resolve()
        if not p.is_file() or folder not in p.parents: raise ValueError('素材须位于项目目录内')
        return p
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        w=Path(work)
        result=w/'export'
        result.mkdir()
        total=0
        parts=[]
        width,height=(720,1280) if plan.get('ratio')=='9:16' else (1280,720)
        for i,part in enumerate(plan['clips']):
            path=asset(part['file'])
            info=probe(path)
            src=float(info['format']['duration'])
            start=float(part.get('in',0))
            length=float(part.get('seconds',src-start))
            if not (0<=start<src and 0.04<=length<=src-start+.05): raise ValueError('裁切范围异常')
            total+=round(length*24)/24
            args=['-ss',start,'-i',path]
            if part.get('mute') or not any(s['codec_type']=='audio' for s in info['streams']):
                args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-map','0:v:0','-map','1:a']
            else: args+=['-map','0:v:0','-map','0:a:0']
            name=f'part{i}.mp4'
            vf=f'fps=24,scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1'
            call('ffmpeg',*args,'-t',length,'-vf',vf,'-af','aresample=48000,apad','-ac',2,
                 '-pix_fmt','yuv420p','-c:v','libx264','-threads',2,'-preset','veryfast','-crf',18,'-c:a','aac',name,cwd=w)
            parts.append('file '+name)
        (w/'parts.txt').write_text('\n'.join(parts)+'\n','ascii')
        lines=plan['lines']
        if not lines: raise ValueError('缺少字幕')
        srt=''
        for i,(a,b,role,text) in enumerate(lines,1):
            if not 0<=a<b<=total+.05 or any(c in text for c in '{}\r\n<>\\'): raise ValueError('字幕时间或内容异常')
            srt+=f'{i}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n'
        if not ''.join(l[3] for l in lines).endswith(plan.get('last','')): raise ValueError('结尾有改字')
        (result/'lines.srt').write_text(srt,'utf8')
        inputs=['-f','concat','-safe',1,'-i','parts.txt']
        vf="subtitles=export/lines.srt:force_style='FontName=Noto Sans SC,FontSize=19,PrimaryColour=&H0034EAFF,OutlineColour=&H00161616,Outline=1,MarginV=25'"
        filters=['[0:a]aresample=48000,apad,atrim=duration='+str(total)+'[a0]']
        tracks=plan.get('tracks',[])
        for i,track in enumerate(tracks,1):
            ms=round(1000*float(track.get('at',0)))
            gain=float(track.get('gain',1))
            if not 0<=ms<total*1000 or not 0<=gain<=3: raise ValueError('音轨范围错误')
            inputs+=['-i',asset(track['file'])]
            filters.append(f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo,volume={gain},adelay={ms}|{ms}[a{i}]')
        mix=f'amix=inputs={len(tracks)+1}:duration=first:dropout_transition=0,volume={len(tracks)+1},' if tracks else ''
        filters.append(''.join(f'[a{i}]' for i in range(len(tracks)+1))+mix+'alimiter=limit=0.94,asplit=2[ac][as]')
        filters.append('[0:v]split=2[clean][caption];[caption]'+vf+'[burned]')
        args=[]
        for v,a,name in [('clean','ac','clean.mp4'),('burned','as','captioned.mp4')]:
            args+=['-map',f'[{v}]','-map',f'[{a}]','-c:v','libx264','-preset','veryfast','-threads',2,
                   '-crf',18,'-c:a','aac','-b:a','160k','-movflags','+faststart','-t',total,'export/'+name]
        call('ffmpeg',*inputs,'-filter_complex',';'.join(filters),*args,cwd=w)
        for path in result.glob('*.mp4'):
            info=probe(path)
            if abs(float(info['format']['duration'])-total)>.12: raise ValueError('导出时长偏差')
            call('ffmpeg','-xerror','-i',path,'-map','0:v:0','-map','0:a:0','-f','null','-')
        result.rename(output)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('plan',type=Path)
    ap.add_argument('output',type=Path)
    args=ap.parse_args()
    render(json.loads(args.plan.read_text('utf-8-sig')),args.plan.parent,args.output)
    print('已导出双版 MP4 与字幕。请回看字幕、口型和首尾音。')
