"""Offline photo and speaking-shot comparison. Reads trusted project files only."""
import argparse, html, json, math, sys
from pathlib import Path
from urllib.parse import quote
from render import probe

PAGE="""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; media-src 'self' file:; img-src 'self' file:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>本人出镜 · 逐镜对照</title>
<style>
*{box-sizing:border-box}body{background:#f4f1ea;color:#29271f;margin:0;font:16px/1.7 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1240px;margin:auto;padding:36px 4vw}header{border-top:4px solid #123c36;padding:19px 0}h1{font-size:clamp(26px,4vw,42px);margin:6px 0}h2{font-size:20px;margin:0 0 9px}small{color:#55645b;letter-spacing:.06em}aside{background:#e7e5da;border-radius:12px;padding:16px 20px;margin-bottom:20px}audio{vertical-align:middle;max-width:100%}p{margin:5px 0 12px}
.grid{display:grid;grid-template-columns:1fr 1.2fr;gap:3vw;align-items:start}
article{padding:18px 0 25px;border-top:1px solid #b9b7ad}.still{position:sticky;top:10px}video,img{display:block;width:100%;background:#171c1a;aspect-ratio:16/9;object-fit:contain;border-radius:8px;margin:8px 0 12px}
button{border:0;border-radius:6px;padding:9px 13px;background:#123c36;color:white;margin:1px 7px 5px 0;cursor:pointer;font-size:14px}
button:hover{background:#296459}b{color:#964120}footer{padding:20px 0;color:#565b53;font-size:14px;border-top:1px solid #b9b7ad}
@media(max-width:720px){.grid{display:block}.still{position:static}main{padding:20px}button{font-size:13px}}
</style><main><header><small>门店短剧　 /　本人出镜测试</small><h1>@@title@@</h1><p>@@line@@</p></header>
<div class="grid"><article class="still"><h2>本人参考照片</h2><img src="@@photo@@" alt="参考原照"><aside>@@voice@@</aside>
<p>先关声音看眼睛、脸宽和下颌，再听原音。暂停后用前后帧检查开口、闭唇和句尾。最后单独听环境音。</p>
<p>@@note@@</p></article><section>@@takes@@</section></div><footer>仅供本机审阅。视频在同目录中，请保留相对路径。浏览器按时间近似定位，精确帧请以原始文件为准。</footer></main>
<script>
const all=document.querySelectorAll("audio,video");
all.forEach(x=>x.onplay=()=>all.forEach(y=>{if(y!==x)y.pause()}));
document.querySelectorAll("section article").forEach(box=>{
 const v=box.querySelector("video"), buttons=box.querySelectorAll("button"), out=box.querySelector("output");
 v.addEventListener("timeupdate",()=>{out.textContent=v.currentTime.toFixed(2)+" 秒"});
 buttons[0].onclick=()=>{v.currentTime=0;v.muted=false;v.play()};
 buttons[1].onclick=()=>{v.currentTime=0;v.muted=true;v.play()};
 buttons[2].onclick=()=>{v.currentTime=Math.max(0,v.duration-1.7);v.muted=false;v.play()};
 [-1,1].forEach((d,i)=>buttons[3+i].onclick=()=>{v.pause();v.currentTime=Math.min(v.duration,Math.max(0,v.currentTime+d/Number(v.dataset.fps)))});
});
</script></html>"""

def build(manifest):
    root=manifest.resolve().parent
    data=json.loads(manifest.read_text('utf-8-sig'))
    def local(name,ext):
        p=(root/name).resolve()
        if root not in p.parents or not p.is_file() or p.suffix.lower() not in ext:
            raise ValueError('请在审阅目录内放置有效媒体副本')
        return p,quote(p.relative_to(root).as_posix())
    def safe(s):return html.escape(str(s),quote=True)
    photo=local(data['photo'],{'.png','.jpg','.jpeg','.webp'})[1]
    audio='未附声音参考。'
    if data.get('audio'):
        src=local(data['audio'],{'.wav','.m4a','.mp3'})[1]
        audio=f'<strong>声音参考</strong><audio controls preload="metadata" src="{src}"></audio>'
    takes=[]
    for n,x in enumerate(data['takes'],1):
        p,url=local(x['file'],{'.mp4','.mov','.webm'})
        streams=probe(p)['streams']
        v=next(s for s in streams if s['codec_type']=='video')
        if not any(s['codec_type']=='audio' for s in streams):
            raise ValueError('参评样片缺少音轨，请核实原声')
        num,den=map(int,v['avg_frame_rate'].split('/'))
        fps=num/den
        if not math.isfinite(fps) or fps<=0:raise ValueError('视频帧率异常')
        takes.append(f"""<article><small>{n:02d}　 /　{safe(x['source'])}　 /　{float(v['duration']):.2f} 秒</small>
        <h2>{safe(x['label'])}</h2><video preload="metadata" playsinline controls data-fps="{fps}" src="{url}#t=0.30"></video>
        <button>从头听看</button><button>静音看脸</button><button>听结尾</button><button>前一帧</button><button>后一帧</button><output></output>
        <p>{safe(x['note'])}</p></article>""")
    if not takes:raise ValueError('至少提供一条带声音的样片')
    import re
    keys=dict(title=safe(data['title']),line=safe(data['line']),note=safe(data.get('note','')),photo=photo,voice=audio,takes=''.join(takes))
    return re.sub(r'@@([a-z]+)@@',lambda m:keys[m.group(1)],PAGE)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('manifest',type=Path)
    args=p.parse_args()
    document=build(args.manifest)
    with (args.manifest.parent/'review.html').open('x',encoding='utf8') as f:f.write(document)
    print('已生成本地 review.html。请保留媒体和相对路径。')
