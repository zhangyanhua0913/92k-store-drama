"""One template, one cast member, no network access. All slots are local to the job."""
from pathlib import Path
import argparse
import html
import json
import math
import shutil
import tempfile
import re
from finish import asset, check, captions, timing, duration, fingerprints, insert_window, cut, render, FPS
from screen import contact

TEMPLATE='store-reversal-1'
TITLES={'A':'原声喜剧','B':'门店引导','C':'产品开场','D':'紧凑反转','E':'地标引路','F':'竖屏双景'}
DETAILS={'A':'先看完整表演，最后看产品。','B':'停顿穿插产品，结尾交代门店地址。','C':'先给产品特写，再听人物开口。','D':'只收短中间的留白，用产品遮住跳切。','E':'从附近地标开始，最后回到门头。','F':'上方看表演，下方看产品，适合手机全屏。'}
PHOTOS=('actor','door','landmark','product_photo','interior')
SLOTS=(*PHOTOS,'main','product_video')
NAMES=dict(actor='主角正面照',door='门面照片',landmark='附近地标照',product_photo='产品照片',interior='店内场景照',main='已开口的原声视频',product_video='带环境声的产品视频')
FIELDS={'template','shop','address','product','speaker','landmark_name','phrases','times','variants','ratio',
        'model','mode','seconds','resolution','budget','product_in','ambient_in','focus','assets'}
PICTURES={'.jpg','.jpeg','.png'}
MOVIES={'.mp4','.mov','.mkv','.webm'}


def read(path):
    cfg=json.loads(path.read_text('utf-8-sig'))
    check(type(cfg) is dict and cfg.get('template')==TEMPLATE,'请使用单人到店反转模板')
    check(not set(cfg)-FIELDS,'存在未知参数，请对照模板检查')
    files=cfg.get('assets',{})
    check(type(files) is dict and not set(files)-set(SLOTS),'素材字段无效')
    check(isinstance(cfg.get('variants'),list) and cfg['variants'] and
          all(k in TITLES for k in cfg['variants']) and len(set(cfg['variants']))==len(cfg['variants']),'选择不重复的剪法')
    cfg.setdefault('ratio','16:9')
    cfg.setdefault('focus',.5)
    cfg.setdefault('ambient_in',0)
    cfg.setdefault('product_in',0)
    for field in ('focus','ambient_in','product_in'):
        v=cfg[field]
        check(type(v) in (float,int) and math.isfinite(v) and v>=0,'位置或入点须是非负数')
    check(cfg['focus']<=1 and cfg['ratio'] in ('16:9','9:16'),'检查主角横向位置或画幅')
    for key in ('shop','address','product','speaker','landmark_name'):
        val=cfg.get(key,'')
        check(isinstance(val,str) and len(val)<=48 and not re.search(r'[{}<>\\\r\n]',val),'请精简门店、地址、产品、角色或地标文字')
        cfg[key]=val.strip()
    phrases=cfg.get('phrases',[])
    check(isinstance(phrases,list) and len(phrases)<=80,'请按实听语段分行')
    captions([[n,n+1,t] for n,t in enumerate(phrases)])
    check(not any(contact(t) for t in [cfg['shop'],cfg['address'],cfg['product'],cfg['landmark_name'],*phrases]),
          '文字含疑似联系方式，请复核后移除')
    paths={}
    for key,v in files.items():
        if v in (None,''): continue
        check(isinstance(v,str) and '..' not in Path(v).parts,'只接受本项目素材')
        p=asset(path.resolve().parent,v)
        check(p.suffix.lower() in (PICTURES if key in PHOTOS else MOVIES), NAMES[key]+'格式错误')
        check(p not in paths.values(),'同一个文件不能混用为两种素材')
        paths[key]=p
    return cfg,paths


def inspect(cfg,paths):
    needs=[label for k,label in [('shop','店名'),('product','主推产品'),('speaker','主角身份')]
           if not cfg[k]]
    if len(cfg.get('phrases',[]))<2: needs.append('至少两段台词，笑点单独一行')
    if not ('actor' in paths or 'main' in paths): needs.append('主角正面照或带对白原片')
    variants={}
    for v in cfg['variants']:
        missing=list(needs)
        if 'main' not in paths: missing.append(NAMES['main'])
        if v in 'BE' and 'door' not in paths: missing.append(NAMES['door'])
        if v in 'BEF' and not cfg['address']: missing.append('店址')
        if v=='E':
            if 'landmark' not in paths: missing.append(NAMES['landmark'])
            if not cfg['landmark_name']: missing.append('地标名')
        elif v=='F':
            if 'product_photo' not in paths: missing.append(NAMES['product_photo'])
        elif not ('product_video' in paths or 'product_photo' in paths):
            missing.append('产品照片或产品视频')
        variants[v]=missing
    return {'template':TEMPLATE,'draft_missing':needs,'missing':variants,
            'edit_inputs_ready':[k for k,x in variants.items() if not x],
            'local_model_calls':0,'needs_actor_clip':'main' not in paths}


def draft(cfg,paths):
    check(not inspect(cfg,paths)['draft_missing'],'请先补齐剧本和主角信息')
    check('main' not in paths,'已有主镜头，使用本地试剪，不自动另开项目')
    secs=cfg.get('seconds',10)
    budget=cfg.get('budget',0)
    model=cfg.get('model','muse')
    mode=cfg.get('mode','step')
    check(type(secs) is int and 2<=secs<=90 and type(budget) is int and budget>=0,'检查秒数和视频预算')
    check(mode in ('step','semi','auto') and model in ('muse','muse_upload'),'请选择原生对白通道和审核模式')
    refs=[k for k in ('actor','interior','product_photo') if k in paths]
    context=''.join(f'图{pos}为{NAMES[key]}。' for pos,key in enumerate(refs,1))
    s=dict(id='01',role=cfg['speaker'],drive='native',refs=refs,seconds=secs,
        line='\n'.join(cfg['phrases']),caption=[],
        action=context+f"店内平视中近景。主角是{cfg['speaker']}，沿用图一的成年人物造型。"
               f"认真地看向画外店员，低头看{cfg['product']}，留出约两秒，再抬头说最后一句。"
               "按原话说一遍，换行只表示停顿。"
               "只有主角开口，嘴部清晰。保留现场声。不要加字幕、联系方式或额外对白。")
    if cfg.get('resolution'):s['resolution']=cfg['resolution']
    from drama_models import options
    options(s,cfg['ratio'],model)
    return dict(title=cfg['shop']+' · 单人到店反转',brief='仅制作一条人物原片，先审稿和定妆。取片后按实际声音分句，回到本地多剪。',mode=mode,
                budget=budget,model=model,ratio=cfg['ratio'],shots=[s],assets={k:cfg['assets'][k] for k in refs})


def stamp(t):
    v=round(t*100)
    return f'{v//360000}:{v//6000%60:02}:{v//100%60:02}.{v%100:02}'


def labels(folder,rows,total,cfg):
    # Text stays in ASS files, never interpolated into the FFmpeg command.
    def event(start,end,style,text):
        return f'Dialogue: 0,{stamp(start)},{stamp(end)},{style},,0,0,0,,{text}\n'
    style="""[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Shop,Noto Sans SC,54,&H00B1E4FF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,3,0,1,0,0,8,16,16,20,1
Style: Address,Noto Sans SC,30,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,1,0,1,0,0,8,16,16,92,1
Style: Talk,Noto Sans SC,52,&H00FFFFFF,&H00FFFFFF,&H0017120F,&H6617120F,-1,0,0,0,100,100,0,0,1,3,1,2,28,28,460,1
Style: Food,Noto Sans SC,36,&H00B1E4FF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,0,0,2,16,16,41,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    for k,limit in [('shop',11),('address',20),('product',16)]:
        check(len(cfg[k])<=limit,'竖屏标题太长，请精简店名、地址或产品')
    for a,b,t in rows:style+=event(math.ceil(a*FPS)/FPS,b,'Talk',t)
    for k,style_name in [('shop','Shop'),('address','Address'),('product','Food')]:
        style+=event(0,total,style_name,cfg[k])
    (folder/'portrait.ass').write_text(style,encoding='utf8')

def compose(v,c,p,out,lines,pauses,length):
    """Build a cut list on a 24-frame clock. Only D shortens a pause."""
    n=round(length*FPS)
    w,h=(1280,720) if c['ratio']=='16:9' else (720,1280)
    args=['-i',p['main']]
    graph=[]
    info={'stills':[],'silent_sections':[]}
    index=0

    def source(k):
        nonlocal index
        if k in PHOTOS:
            args.extend(['-loop','1','-framerate',FPS])
            info['stills'].append(k)
        args.extend(['-i',p[k]])
        index+=1
        return index

    def norm(x,y,fill=False):
        scale='increase' if fill else 'decrease'
        box=f"crop={x}:{y}:x='(iw-ow)*{c['focus']}':y=(ih-oh)/2" if fill else f'pad={x}:{y}:(ow-iw)/2:(oh-ih)/2'
        return (f'setpts=PTS-STARTPTS,fps=24,scale={x}:{y}:force_original_aspect_ratio={scale}:out_color_matrix=bt709:out_range=tv,'
                f'{box},setsar=1,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709')

    def side(k,frames,name,at=0):
        j=source(k)
        if k not in PHOTOS:check(at+frames/FPS<=duration(p[k])+.001,'产品视频不够长，检查入点')
        graph.append(f'[{j}:v:0]trim=start={at},{norm(w,h)},trim=end_frame={frames}[{name}]')

    def ambience(frames,name,seek):
        dur=frames/FPS
        if 'product_video' in p:
            check(seek+dur<=duration(p['product_video'])+.001,'环境声区间超出素材')
            j=source('product_video')
            graph.append(f'[{j}:a:0]atrim=start={seek}:duration={dur},asetpts=PTS-STARTPTS,aresample=48000,'
                         f'volume=0.6,afade=t=in:d=0.04,afade=t=out:st={dur-.16}:d=0.16[{name}]')
        else:
            info['silent_sections'].append(name)
            graph.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={dur}[{name}]')

    def voice(start,end,name):
        graph.append(f'[0:a:0]atrim=start={start/FPS}:end={end/FPS},asetpts=PTS-STARTPTS,aresample=48000[{name}]')

    food='product_video' if 'product_video' in p else 'product_photo'
    seek=c['product_in'] if food=='product_video' else 0
    place=c['shop']+'  ·  '+c['address']
    rows=lines
    if v=='F':
        j=source('product_photo')
        graph.append(f'[0:v:0]{norm(720,708,True)},trim=end_frame={n},pad=720:1280:0:152:color=0x1f1a18[main]')
        graph.append(f'[{j}:v:0]{norm(720,296,True)},trim=end_frame={n}[bottom]')
        graph.append('[main][bottom]overlay=y=864:shortest=1[video]')
        voice(0,n,'audio')
        labels(out,rows,n/FPS,c)
    elif v=='D':
        a,b=max(pauses,key=lambda pair:pair[1]-pair[0],default=(0,0))
        check(b-a>=1.2-1e-7,'快剪需要至少 1.2 秒的句间留白')
        left=math.ceil(a*FPS)+9
        right=math.floor(b*FPS)-9
        removed=right-left
        check(removed>0 and left<n and right<n,'不能切到对白')
        info['trimmed_pause']=[left/FPS,right/FPS]
        graph.append(f"[0:v:0]{norm(w,h)},select='lt(n,{left})+gte(n,{right})',setpts=N/(24*TB)[main]")
        voice(0,left,'first')
        voice(right,n,'last')
        graph.append(f'[first]afade=t=out:st={left/FPS-.02}:d=0.02[fade]')
        graph.append('[last]afade=t=in:d=0.02[rise]')
        graph.append('[fade][rise]concat=n=2:v=0:a=1[audio]')
        side(food,16,'cover',seek)
        graph.append(f'[cover]setpts=PTS+{left-8}[shift]')
        graph.append(f"[main][shift]overlay=eof_action=pass:repeatlast=0:enable='gte(n,{left-8})*lt(n,{left+8})'[video]")
        rows=[[x-removed/FPS,y-removed/FPS,t] if x>=b-.0001 else [x,y,t] for x,y,t in lines]
        n-=removed
        if n/FPS-rows[-1][1]>=.9:
            rows.append([rows[-1][1]+.12,n/FPS,c['shop']])
    else:
        graph.append(f'[0:v:0]{norm(w,h)},trim=end_frame={n}[main]')
        voice(0,n,'voice')
        begin=0
        end=0
        stream='main'
        if v=='B':
            a,b=insert_window(pauses)
            side(food,round((b-a)*FPS),'cutaway',seek)
            graph.append(f'[cutaway]setpts=PTS+{round(a*FPS)}[shift]')
            graph.append(f"[main][shift]overlay=eof_action=pass:repeatlast=0:enable='gte(n,{round(a*FPS)})*lt(n,{round(b*FPS)})'[body]")
            stream='body'
        if v in 'CE':
            begin=36 if v=='E' else 24
            side('landmark' if v=='E' else food,begin,'opening',0 if v=='E' else seek)
            ambience(begin,'intro',c['ambient_in'] if v=='E' else seek)
            rows=[[0,begin/FPS,c['landmark_name'] if v=='E' else c['shop']+' · '+c['product']]]+[
                  [x+begin/FPS,y+begin/FPS,t] for x,y,t in lines]
        if v in 'ABE':
            end=24 if v=='A' else 48
            side(food if v=='A' else 'door',end,'ending',seek if v=='A' else 0)
            ambience(end,'outro',seek if v=='A' else c['ambient_in']+(begin/FPS if v=='E' else 0))
            rows=rows+[[(begin+n)/FPS,(begin+n+end)/FPS,c['shop'] if v=='A' else place]]
        count=1+bool(begin)+bool(end)
        vs=('[opening]' if begin else '')+'['+stream+']'+('[ending]' if end else '')
        au=('[intro]' if begin else '')+'[voice]'+('[outro]' if end else '')
        graph.extend([vs+f'concat=n={count}:v=1:a=0[video]',au+f'concat=n={count}:v=0:a=1[audio]'])
        n+=begin+end
    (out/'lines.srt').write_text(captions(rows),'utf8')
    style="subtitles=lines.srt:force_style='FontName=Noto Sans SC,FontSize=26,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H0014100E,Outline=1.8,Shadow=0.5,MarginV=22'"
    graph+=['[video]split=2[clear][base]','[base]'+('ass=portrait.ass' if v=='F' else style)+'[sub]','[audio]asplit=2[s1][s2]']
    opts=[]
    for video,audio,name in [('clear','s1','clean.mp4'),('sub','s2','captioned.mp4')]:
        opts+=['-map',f'[{video}]','-map',f'[{audio}]','-map_metadata',-1,'-c:v','libx264','-crf',17,
               '-preset','veryfast','-threads',3,'-pix_fmt','yuv420p','-c:a','aac','-b:a','160k','-movflags','+faststart',name]
    render.call('ffmpeg',*args,'-filter_complex',';'.join(graph),*opts,cwd=out)
    for name in ('captioned.mp4','clean.mp4'):
        render.check_export(render.probe(out/name),n/FPS)
    return dict(info,duration=n/FPS)

def gallery(cfg,report,folder):
    cards=''
    for k,item in report['versions'].items():
        duration_label=f"{item['duration']:.2f}".rstrip('0').rstrip('.')
        preview_at={'A':.4,'B':item['duration']-1,'C':.36,'D':item['duration']*.64,'E':.6,'F':.75}[k]
        render.call('ffmpeg','-ss',max(0,preview_at),'-i',folder/k/'captioned.mp4',
                    '-frames:v','1','-vf','scale=720:-2','-q:v','3',folder/k/'poster.jpg')
        cards+=f"""<article data-id="{k}"><div class="preview"><video src="{k}/captioned.mp4" poster="{k}/poster.jpg" preload="metadata" playsinline controls></video></div>
        <h2><b>{k}</b>{TITLES[k]}<small>{duration_label} 秒</small></h2>
        <p>{DETAILS[k]}</p><footer><a href="{k}/captioned.mp4" download>保存带字版</a><a href="{k}/clean.mp4" download>无后加字版</a><a href="{k}/lines.srt" download>字幕</a></footer></article>"""
    page="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>到店反转 · 审片</title><style>
body{background:#f6f1e6;color:#272623;max-width:1280px;margin:auto;padding:4vw;font:16px/1.5 system-ui}
header{border-bottom:2px solid;margin-bottom:24px}strong,small{color:#9c361f;font-size:15px}h1{font-size:clamp(30px,4vw,55px);margin:.25em 0}
main{display:grid;gap:1.6rem;grid-template-columns:repeat(2,minmax(0,1fr))}article{border-bottom:1px solid #bdb5a7;padding:0 0 23px}
.preview{background:#191815;aspect-ratio:16/9;display:flex;border-radius:14px;overflow:hidden}
video{width:100%;height:100%;min-width:0;object-fit:contain}h2{margin:16px 0 0}b{font-size:18px;color:white;padding:4px 11px;background:#993e25;border-radius:8px;margin-right:12px}
small{float:right;font-weight:500}p{margin:.6em 0 1em;color:#554f47}footer{display:flex;gap:16px;flex-wrap:wrap}a{font-size:15px;color:#773321}
@media(max-width:750px){main{grid-template-columns:1fr}article[data-id=F] .preview{aspect-ratio:9/16}}</style>
<header><strong>到店反转　/　同一条原声，多种剪法</strong><h1>SHOP</h1><p>选择一版播放，其他版本会自动暂停。点击播放器的全屏按钮可放大竖版。</p></header>
<main>CARDS</main><p>预览不收费。请核对原声、口型、门面、地址与联系方式。照片按静态画面使用。</p>
<script>const list=document.querySelectorAll('video');for(const v of list)v.onplay=()=>list.forEach(t=>{if(v!==t)t.pause()})</script></html>"""
    (folder/'compare.html').write_text(page.replace('CARDS',cards).replace('SHOP',html.escape(cfg['shop'])),'utf8')


def make(path,out):
    c,p=read(path)
    needs=inspect(c,p)
    check(not any(needs['missing'].values()),json.dumps(needs['missing'],ensure_ascii=False))
    check(not out.exists(),'请选择新目录，旧版和原片不会覆盖')
    length=duration(p['main'])
    check(1<=length<=90,'主片时长应在 1 到 90 秒内')
    lines,pauses=timing(p['main'],c,length)
    report=dict(template=TEMPLATE,inputs=fingerprints(c,*[p[k] for k in sorted(p)]),
                lines=lines,pauses=pauses,versions={},model_calls=0)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        folder=Path(temp)/'result'
        folder.mkdir()
        for k in c['variants']:
            target=folder/k
            if k in 'AB' and 'product_video' in p:
                plan=dict(c,food_in=c['product_in'],ambience_in=c['ambient_in'],place=c['shop']+'  ·  '+c['address'])
                sec=cut(p['main'],length,p['product_video'],p.get('door') if k=='B' else None,plan,target,lines,
                        insert_window(pauses) if k=='B' else None)
                item=dict(duration=sec,stills=['door'] if k=='B' else [],silent_sections=[])
            else:
                target.mkdir()
                item=compose(k,c,p,target,lines,pauses,length)
            item['outputs']=fingerprints(lines,target/'captioned.mp4',target/'clean.mp4',target/'lines.srt')
            report['versions'][k]=item
        (folder/'timing.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
        gallery(c,report,folder)
        folder.rename(out)
    return {v:item['duration'] for v,item in report['versions'].items()}


def run():
    parser=argparse.ArgumentParser()
    parser.add_argument('op',choices=('new','check','draft','edit','screen'))
    parser.add_argument('form',type=Path)
    parser.add_argument('output',type=Path,nargs='?')
    a=parser.parse_args()
    if a.op=='new':
        check(not a.form.exists() and not a.output,'请使用全新的门店目录')
        a.form.mkdir(parents=True)
        shutil.copyfile(Path(__file__).resolve().parent.parent/'assets/store.html',a.form/'资料填写.html')
        return dict(form='资料填写.html',template=TEMPLATE,submitted=False)
    cfg,paths=read(a.form)
    if a.op=='check':
        return inspect(cfg,paths)
    check(a.output,'缺少输出路径')
    if a.op=='draft':
        check(a.form.resolve().parent==a.output.resolve().parent,'制作单应放在参数文件旁')
        plan=draft(cfg,paths)
        with a.output.open('x',encoding='utf8') as f:json.dump(plan,f,ensure_ascii=False,indent=2)
        return dict(primary_shots=1,submitted=False)
    if a.op=='screen':
        from screen import screen
        return screen(a.form,a.output)
    return make(a.form,a.output)


if __name__=='__main__':
    try:
        print(json.dumps(run(),ensure_ascii=False,indent=2))
    except (ValueError,TypeError,KeyError,OSError) as ex:
        raise SystemExit(str(ex) if isinstance(ex,ValueError) else '文件或参数错误，请检查素材和输出目录')
