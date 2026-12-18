"""Small explicit adapters for 92K. No upload, no channel fallback."""
import json, os, time, subprocess, shutil
from pathlib import Path
from urllib.parse import urlsplit

# label, contract, dialogue modes, delivery
MODELS = {
    'muse': ('Muse 原生', 'direct-model-a9f153a4648f23d709eb4058', ('native','ambient'), 'https'),
    'muse_upload': ('Muse 直传', 'ai18-muse-video', ('native','ambient'), 'upload'),
    'h3': ('H3 通用', 'direct-model-c5bf599fb804eca7ab494847', ('ambient','reference'), 'https'),
    'avatar': ('H3 照片口播', 'ai18-avatar-video', ('audio',), 'upload')
}
def require(test, message):
    if not test:
        raise ValueError(message)

def invoke(*args, body=None):
    cli = (Path(os.environ['LOCALAPPDATA'])/'92k/bin/92k.exe' if os.name=='nt'
           else Path.home()/'.local/bin/92k')
    cmd = str(cli) if cli.is_file() else shutil.which('92k')
    require(cmd, '请先接入 92K CLI')
    result = subprocess.run([cmd,'--site','cn',*map(str,args)], capture_output=True,
                            input=json.dumps(body,ensure_ascii=False).encode() if body else b'', timeout=100)
    data = json.loads(result.stdout or result.stderr)
    require(result.returncode==0 and data.get('success'), 'CLI 操作未完成，检查原单和输入')
    return data['data']

def contract(key):
    slug=MODELS[key][1]
    d=invoke('api','describe',slug)
    a=d['api']
    require(d.get('stale') is False and a['slug']==slug and a['execution']['status']=='ready'
            and a.get('contract_sha256'), '通道尚未就绪或目录过期')
    return a

def options(shot, ratio, key, a=None):
    """Static filter first. Price requires the current live contract and a real quote."""
    _,slug,modes,delivery=MODELS[key]
    driver=shot['drive']
    require(driver in modes,'声音方式不支持')
    require(bool(shot.get('audio')) == (driver in ('audio','reference')), '输入音频与声音方式不符')
    count=len(shot['refs'])
    sec=shot['seconds']
    res=shot.get('resolution','')
    require(type(sec) is int and sec>0,'模型镜长应为整数秒')
    if key=='muse':
        require(sec in (10,20,30) and count<=4 and not res, '10/20/30 秒，至多 4 图，不指定分辨率')
    if key=='h3':
        require(count<=9 and sec<=120 and res in ('480p','720p','1080p','2K'),'请核对 H3 时长、清晰度和参考图')
    if key=='avatar':
        require(count==1 and 3<=sec<=15 and res in ('608p','672p'),'需一图一音，3–15 秒，608p/672p')
    if key=='muse_upload':
        require(count<=9 and 2<=sec<=10 and res=='720p','2–10 秒，720p，至多 9 图')
    if a:
        s=a['task_schema']
        if delivery=='https':
            fields=s['fields']
            duration=fields['duration_seconds']
            require(duration.get('minimum',1)<=sec<=duration.get('maximum',120)
                    and sec in duration.get('values',[sec]),'实时合同不支持镜长')
            require(count<=fields.get('image_urls',{}).get('max_items',0),'实时合同不支持图数')
            if driver=='reference':
                require(fields.get('audio_urls',{}).get('max_items',0)>=1,'缺少声音参考入口')
            if res:
                require(res in fields['resolution']['values'],'实时合同不支持清晰度')
        else:
            v=s['parameters']
            require(v['min_images']<=count<=v['max_images'] and v['min_audio']<=int(bool(shot.get('audio')))<=v['max_audio']
                    and ratio in v['ratios'] and res in v['resolutions'] and v['min_seconds']<=sec<=v['max_seconds']
                    and (not v.get('durations') or sec in v['durations']), '直传规格不满足实时合同')

def prompt(shot):
    parts=[shot['action']]
    if shot['drive']=='native':
        parts.append('画面中的说话人亲自开口，原话“'+shot['line']+'”。')
    elif shot['drive']=='audio':
        parts.append('按授权音轨开口并保留原音，停顿时收口。')
    elif shot['drive']=='reference':
        parts.append('参考所给声线说“'+shot['line']+'”。')
    else:
        parts.append('只保留自然环境音，无对白。')
    return ''.join(parts)+'保留环境声，无配乐，无新增文字或联系方式。'

def request(shot,ratio,key,bindings,hashes):
    delivery=MODELS[key][3]
    def bind(name):
        info=bindings.get(name,{})
        value=info.get(delivery)
        require(info.get('sha256')==hashes[name] and isinstance(value,str) and value.strip(),
                '需要匹配本地摘要且获准使用的素材，不能擅自上传或使用旧链接')
        if delivery=='https':
            u=urlsplit(value)
            require(u.scheme=='https' and u.hostname and not u.username and not u.password,'仅支持合法 HTTPS 素材')
        else:
            require('://' not in value and '/' not in value and chr(92) not in value,'需要直传资产 ID')
        return value
    imgs=[bind(x) for x in shot['refs']]
    audio=[bind(shot['audio'])] if shot.get('audio') else []
    p=dict(prompt=prompt(shot))
    if shot.get('resolution'):
        p['resolution']=shot['resolution']
    if delivery=='https':
        p.update(duration_seconds=shot['seconds'],aspect_ratio=ratio)
        if imgs:p['image_urls']=imgs
        if audio:p['audio_urls']=audio
        return dict(parameters=p)
    p.update(seconds=shot['seconds'],ratio=ratio)
    if imgs:p['approved_images']=imgs
    if audio:p['approved_audio']=audio
    return dict(video=p)

def quote(shot,ratio,key,bindings,hashes):
    a=contract(key)
    options(shot,ratio,key,a)
    body=request(shot,ratio,key,bindings,hashes)
    q=invoke('api','quote',a['slug'],'--input','-',body=body)
    require(q['wallet']=='premium_points' and type(q['points']) is int and q['points']>0 and
            q['quote_handle'] and q['review_hash'] and q['expires']>time.time(),'无法确认积分上限或有效期')
    return dict(limit=q['points'],estimate=q.get('estimated_points'),expires=q['expires'],
                handle=q['quote_handle'],review=q['review_hash'],contract=a['contract_sha256'],
                note=q.get('billing_note',''),model=key,slug=a['slug'])

def settled(q):
    status=invoke('api','status',q['slug'],'--quote',q['handle'])
    require(status['quote_handle']==q['handle'],'回执不属于原单')
    result=status['result']
    # Store only a safe diagnostic. A queued order is never a failed order.
    q['protected']=result.get('error_code')=='RESULT_STORAGE_PROTECTED'
    b=result.get('billing') or {}
    cost=b.get('charged_points',result.get('points_charged'))
    if result.get('review_required') or b.get('review_required'):
        return None
    if result['status'] not in ('succeeded','failed','rejected','cancelled'):
        return None
    for name,expected in [('charged_points',cost),('points_charged',cost),('reserved_points',q['limit'])]:
        for part in [result,b]:
            if name in part:
                require(type(part[name]) is int and 0<=part[name]==expected,'原单积分字段冲突')
    if b:
        if b.get('state')!='completed':return None
        refund=b.get('refunded_points')
        require(type(refund) is int and type(cost) is int and refund>=0 and
                b.get('reserved_points')==cost+refund==q['limit'],'预占与退差不一致')
    elif result.get('billing_status')=='settled':
        require(type(cost) is int and cost==q['limit']==result.get('reserved_points')
                and result.get('wallet_released',0)==0,'固定报价结算需人工复核')
    if result['status'] in ('failed','rejected','cancelled') and cost==0 and (
        (b.get('state')=='completed' and b.get('reserved_points')==b.get('refunded_points')==q['limit'])
        or (not b and result.get('billing_status')=='released'
            and type(result.get('wallet_released')) is int
            and result['wallet_released']==q['limit']==result.get('reserved_points')
            and not result.get('result_ready') and not q['protected'])):
        return ('released',0)
    if result['status']=='succeeded' and (
        (b.get('state')=='completed' and result.get('result_count',0)>0)
        or (result.get('billing_status')=='settled' and result.get('result_ready') is True)):
        require(type(cost) is int and 0<=cost<=q['limit'],'结算异常，需要核对原单')
        return ('paid',cost)
    return None
