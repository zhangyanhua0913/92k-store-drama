"""Versioned, local project control for 92K Store Drama. Uses only Python stdlib."""
import subprocess, argparse, hashlib, json, re, sqlite3, sys, time, uuid
from pathlib import Path
import drama_models as api
from drama_models import require, MODELS
import render

STEPS=('需求与素材','剧本对白','人物与场景','分镜与报价','逐镜审片','成片交付')
MODES={'step':set(range(1,7)), 'semi':{2,3}, 'auto':set()}
def read(p):
    return json.loads(Path(p).read_text('utf-8-sig'))
def encode(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,allow_nan=False)
def digest(v):
    return hashlib.sha256(encode(v).encode()).hexdigest()
def checksum(p):
    h=hashlib.sha256()
    with p.open('rb') as stream:
        for block in iter(lambda:stream.read(1048576),b''):
            h.update(block)
    return h.hexdigest()
def media(root,name):
    require(isinstance(name,str) and name and not Path(name).is_absolute() and not Path(name).drive and not name.startswith(('/',chr(92))), '素材必须用项目内相对路径')
    p=(root/name).resolve()
    require(root in p.parents and p.is_file(),'找不到项目内素材，请先补齐文件')
    return p
def inspect_video(path,shot):
    info=render.probe(path)
    require({'video','audio'} <= {s['codec_type'] for s in info['streams']},'视频缺画面或原声音轨')
    start=shot.get('in',0)
    require(0<=start and start+shot['seconds']<=float(info['format']['duration'])+.05,'片段不足，请人工复核时长')
    render.call('ffmpeg','-xerror','-i',path,'-map','0:v:0','-map','0:a:0','-f','null','-')

def snapshot(root,p):
    require(p['mode'] in MODES and p['ratio'] in ('16:9','9:16') and p['title'].strip(),'检查模式、画幅和标题')
    require(type(p['budget']) is int and p['budget']>=0,'预算须为非负整数')
    require(p['shots'] and isinstance(p['assets'],dict),'缺少镜头或素材表')
    hashes={k:checksum(media(root,v)) for k,v in p['assets'].items()}
    keys={}
    for s in p['shots']:
        i=s['id']
        require(re.fullmatch('[a-zA-Z0-9_-]{1,40}',i) and i not in keys,'镜号必须唯一')
        require(s['drive'] in ('ambient','native','audio','reference') and s['action'].strip(),'检查镜头动作和声音方式')
        require(bool(s['line'].strip())==(s['drive']!='ambient'),'对白需与声音方式一致')
        require(type(s['seconds']) in (int,float) and 0.05<=s['seconds']<=3600,'镜长异常')
        require(isinstance(s['refs'],list) and s.get('in',0)>=0,'检查图序和入点')
        m=s.get('model',p.get('model'))
        require(m in MODELS or m=='reuse','必须选具体通道或复用')
        refs=s['refs']+([s['audio']] if s.get('audio') else [])
        require(all(k in hashes for k in refs),'镜头引用的素材不存在')
        if s.get('audio') and m=='avatar':
            n=float(render.probe(media(root,p['assets'][s['audio']]))['format']['duration'])
            require(n<=s['seconds']+.02,'口播音频长于镜头，请重定镜长')
        body={k:v for k,v in s.items() if k not in ('caption','gain','windows','source','in','model')}
        keys[i]=digest([body,m,p['ratio'],[(k,hashes[k]) for k in refs]])
    return dict(plan=p,hashes=hashes,keys=keys)

class Studio:
    def __init__(self,folder,init=False):
        self.root=Path(folder).resolve()
        db=self.root/'studio.sqlite3'
        require(init or db.exists(),'尚未初始化')
        self.db=sqlite3.connect(db,timeout=8,isolation_level=None)
        self.db.execute('begin immediate')
        self.db.execute('create table if not exists project (id integer primary key, doc text not null)')
        row=self.db.execute('select doc from project where id=1').fetchone()
        require(bool(row)!=init,'项目已存在或尚未初始化')
        self.d=json.loads(row[0]) if row else dict(revs=[],orders=[],offers={},clips={},accepted=[],paused=False,serial=0,exports={})
    def save(self):
        self.d['serial']+=1
        self.db.execute('insert or replace into project values(1,?)',(encode(self.d),))
        self.db.commit()
    @property
    def current(self):return self.d['revs'][-1]
    @property
    def plan(self):return self.current['plan']
    def check(self):
        require(snapshot(self.root,self.plan)==self.current,'文件或内容有变化，请先创建新版本')
    def pending(self):
        return [o for o in self.d['orders'] if o['state'] in ('pending','paid')]
    def clip(self,key):
        c=self.d['clips'].get(key)
        if c:
            require(checksum(media(self.root,c['file']))==c['sha'],'样片已被替换，请重新核验')
        return c
    def edit(self,p,init=False,restore=None):
        d=self.d
        require(not self.pending(),'请先核对原单，不能改版或重交')
        v=snapshot(self.root,p)
        if restore:
            require(v==d['revs'][restore-1],'历史素材已经改变，请恢复文件')
        before={} if init else self.current['keys']
        if not init and v==self.current:return []
        if not init and not restore:
            for k,name in p['assets'].items():
                if name==self.plan['assets'].get(k):
                    require(v['hashes'][k]==self.current['hashes'][k],'原文件已被覆盖。请保留原件，新素材使用新文件名')
        changes=[i for i,k in v['keys'].items() if before.get(i)!=k]
        for s in p['shots']:
            if s.get('source'):
                if init:
                    require(s.get('model',p.get('model'))=='reuse','只可为复用镜导入旧素材')
                    self.attach(s,v['keys'][s['id']],s['source'])
                elif not restore:
                    require(any(t.get('source')==s['source'] and t['id']==s['id'] for t in self.plan['shots']),
                            '替换片段请用 attach，不能自动采信旧片')
        if not init:
            prev=self.plan
            stage=6
            if changes or list(before)!=list(v['keys']):stage=4
            if v['hashes']!=self.current['hashes'] or prev['assets']!=p['assets']:stage=3
            old={s['id']:s for s in prev['shots']}
            for s in p['shots']:
                prior=old.get(s['id'],{})
                if any(s.get(k)!=prior.get(k) for k in ('refs','audio')):stage=min(stage,3)
                if not restore and prior.get('drive')==s['drive']=='audio' and s['line']!=prior.get('line'):
                    require(v['hashes'].get(s.get('audio'))!=self.current['hashes'].get(prior.get('audio')),
                            '口播换词请同步更换音频。若只校对字幕请只改 caption')
            def script(plan):
                return [(s['id'],s['line'],s.get('role'),s['drive']) for s in plan['shots']]
            if script(prev)!=script(p):stage=2
            if any(p.get(k)!=prev.get(k) for k in ('brief','title','ratio','budget','mode')):stage=1
            self.reset(stage)
        d['revs'].append(v)
        d['offers']={}
        return changes
    def reset(self,step):
        self.d['accepted']=[n for n in self.d['accepted'] if n<step]
    def attach(self,s,key,file):
        p=media(self.root,file)
        inspect_video(p,s)
        require(key not in self.d['clips'],'已有样片，重做时请先生成新版本')
        self.d['clips'][key]=dict(file=file,sha=checksum(p))
        self.reset(5)
    def model(self,s):return s.get('model',self.plan.get('model'))
    def missing(self):
        return [s for s in self.plan['shots'] if not self.clip(self.current['keys'][s['id']])]
    def stage(self):
        for n in range(1,7):
            if n in self.d['accepted']:continue
            if n==5 and self.missing():return 5
            if n==6 and not self.output():return 6
            if n in MODES[self.plan['mode']]:return n
        return 7
    def output(self):
        return self.d['exports'].get(digest(self.current))
    def totals(self):
        spent=sum(o.get('cost',0) for o in self.d['orders'])
        held=sum(o['q']['limit'] for o in self.pending() if o['state']=='pending')
        needs=self.missing()
        entries=[self.d['offers'].get(s['id']) for s in needs]
        fresh=all(q and q['expires']>time.time()+5 for q in entries)
        extra=sum(q['limit'] for q in entries) if fresh and not self.pending() else None
        return dict(spent=spent,held=held,extra=extra,budget=self.plan['budget'],
                    available=self.plan['budget']-spent-held)
    def review(self):
        t=self.totals()
        if t['extra'] is None or not self.missing() or self.pending():return None
        return digest([self.current,self.d['offers'],len(self.d['orders'])])[:20]
    def approve(self,step):
        require(not self.d['paused'] and step==self.stage() and 1<=step<=6,'阶段已改变或流程暂停')
        if step==4 and self.missing():
            require(self.review(),'先取得全部所需视频报价')
        if step==5:require(not self.missing(),'样片未齐')
        if step==6:require(self.output(),'尚未导出')
        self.d['accepted'].append(step)
    def quote(self,bindings):
        require(not self.pending() and not self.d['paused'],'原单未决或已暂停')
        offers={}
        for s in self.missing():
            m=self.model(s)
            require(m in MODELS,'请先为待重做镜头选模型或提供新片')
            offers[s['id']]=api.quote(s,self.plan['ratio'],m,bindings,self.current['hashes'])
        self.d['offers']=offers
        self.reset(4)
    def dispatch(self,confirm):
        self.check()
        require(not self.d['paused'] and not self.pending() and self.stage()==5,'请检查审核进度与在途订单')
        t=self.totals()
        require(confirm and t['extra'] is not None and confirm==self.review() and t['extra']<=t['available'],'报价过期、未确认或超预算')
        # Submit one order per invocation. Persist first, even if the CLI times out.
        s=self.missing()[0]
        i=s['id']
        q=self.d['offers'][i]
        require(api.contract(q['model'])['contract_sha256']==q['contract'] and q['expires']>time.time()+5,
                '通道或报价已改变')
        require(all(o['q']['handle']!=q['handle'] for o in self.d['orders']),'报价已提交')
        self.d['orders'].append(dict(shot=i,key=self.current['keys'][i],q=q,state='pending'))
        self.save()
        api.invoke('api','create',q['slug'],'--quote',q['handle'],'--confirm',q['review'])
    def poll(self):
        require(len(self.pending())==1,'没有可查询的未决单')
        o=self.pending()[0]
        q=o['q']
        if o['state']=='pending':
            result=api.settled(q)
            if not result:return
            o['state'],o['cost']=result
            self.d['offers'].pop(o['shot'],None)
            if o['state']=='released':
                self.d['paused']=True
                self.reset(4)
                return
            # Preserve confirmed cost even if the result download fails.
            self.save()
            self.db.execute('begin immediate')
            saved=json.loads(self.db.execute('select doc from project where id=1').fetchone()[0])
            require(saved['serial']==self.d['serial'],'项目已改变，请重新读取原单')
        # A bad download must leave the original order recoverable.
        file='take-'+uuid.uuid4().hex+'.mp4'
        api.invoke('api','result',q['slug'],'--quote',q['handle'],'--save',self.root/file)
        s=next(s for s in self.plan['shots'] if s['id']==o['shot'])
        self.attach(s,o['key'],file)
        o['state']='delivered'
    def export(self):
        require(not self.d['paused'] and self.stage()==6 and not self.pending(),'请先完成前序步骤')
        self.check()
        clips,lines,t=[],[],0
        for s in self.plan['shots']:
            c=self.clip(self.current['keys'][s['id']])
            length=round(s['seconds']*24)/24
            clips.append({'file':c['file'],'in':s.get('in',0),'seconds':length,'require_source_audio':True,
                          'source_gain':s.get('gain',1),'audio_windows':s.get('windows',[])})
            for a,b,txt in s['caption']:
                require(0<=a<b<=length+.02 and (not lines or t+a>=lines[-1][1]-.0001),'检查字幕区间和顺序')
                lines.append([a+t,b+t,s['id'],txt])
            t+=length
        target='cut-'+uuid.uuid4().hex[:12]
        render.render(dict(ratio=self.plan['ratio'],clips=clips,lines=lines),self.root,self.root/target)
        self.d['exports'][digest(self.current)]=target
    def status(self):
        return dict(serial=self.d['serial'],version=len(self.d['revs']),step=self.stage(),paused=self.d['paused'],
                    missing=[s['id'] for s in self.missing()],pending=[o['shot'] for o in self.pending()],
                    protected=any(o['q'].get('protected') and o['state']=='pending' for o in self.pending()),
                    cost=self.totals(),confirm=self.review(),output=self.output())

def batch(folder,serial,confirm,wait=8):
    """One explicitly approved set. No implicit refresh, retry, or alternate route."""
    def open_current():
        st=Studio(folder)
        if st.d['serial']!=serial or st.d['paused']:
            st.db.close()
            raise ValueError('项目已更改或暂停。重新核对，不自动续单')
        return st
    st=open_current()
    try:
        require(st.plan['mode'] in ('auto','semi') and st.stage()==5 and
                confirm and st.review()==confirm,'本次生产单尚未确认')
        authorized={i:q['handle'] for i,q in st.d['offers'].items()}
        order=[s['id'] for s in st.missing()]
    finally:st.db.close()
    for i in order:
        st=open_current()
        try:
            require(st.d['offers'][i]['handle']==authorized[i] and st.missing()[0]['id']==i,'分镜或报价已改变')
            st.dispatch(st.review())
            serial=st.d['serial']
        finally:st.db.close()
        for _ in range(90):
            time.sleep(wait)
            st=open_current()
            try:
                before=st.pending()[0]['q'].get('protected',False)
                st.poll()
                if st.pending() and before!=st.pending()[0]['q'].get('protected',False):
                    st.save()
                    serial=st.d['serial']
                    preview(st)
                if st.pending() and st.pending()[0]['q'].get('protected'):
                    raise ValueError('平台保存视频受阻，本批停止。只查原单，勿重新生成')
                if not st.pending():
                    st.save()
                    serial=st.d['serial']
                    preview(st)
                    require(not st.d['paused'],'原单已释放，暂停后续镜头')
                    break
            finally:st.db.close()
        else:
            raise ValueError('等待超时，仅可继续查原单')
    st=open_current()
    try:
        if st.stage()==6 and not st.output():st.export()
        st.save()
        preview(st)
        print(encode(st.status()))
    finally:st.db.close()

def summary_view(st):
    meta=st.status()
    rows=[]
    for s in st.plan['shots']:
        key=st.current['keys'][s['id']]
        q=st.d['offers'].get(s['id'])
        c=st.clip(key)
        choices={}
        for k,(label,slug,modes,transfer) in MODELS.items():
            try:
                api.options(s,st.plan['ratio'],k)
                reason=''
            except ValueError as e:reason=str(e)
            choices[k]=dict(label=label,reason=reason,transfer=transfer)
        rows.append(dict(id=s['id'],choices=choices,file=c['file'] if c else '',
                         price={k:q[k] for k in ('estimate','limit','expires','note')} if q else None))
    return dict(meta=meta,steps=STEPS,rows=rows,plan=st.plan,keys=st.current['keys'])

def preview(st):
    template=(Path(__file__).resolve().parent.parent/'assets/studio.html').read_text('utf8')
    html=template.replace('__STUDIO_DATA__',encode(summary_view(st)).replace('<',r'\u003c'))
    target=st.root/'review.html'
    tmp=st.root/('preview-'+uuid.uuid4().hex+'.tmp')
    tmp.write_text(html,encoding='utf8')
    for attempt in range(5):
        try:
            tmp.replace(target)
            break
        except PermissionError:
            if attempt==4:raise
            time.sleep(.15*(attempt+1))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    p.add_argument('action',choices='init status plan edit restore redo pause resume approve quote send poll run attach compare batch'.split())
    p.add_argument('--file',type=Path)
    p.add_argument('--serial',type=int)
    p.add_argument('--number',type=int)
    p.add_argument('--shot')
    p.add_argument('--confirm')
    p.add_argument('--models',nargs='+',choices=list(MODELS))
    p.add_argument('--bindings',type=Path)
    p.add_argument('--live',action='store_true')
    args=p.parse_args()
    a=args.action
    if a=='batch':
        return batch(args.folder,args.serial,args.confirm)
    st=Studio(args.folder,a=='init')
    try:
        if a=='init':
            require(not (st.root/'review.html').exists(),'请使用独立项目目录，避免覆盖审片页')
            st.edit(read(args.file),True)
        elif a in ('status','plan','compare'):
            if a=='plan':
                with args.file.open('x',encoding='utf8') as f:
                    json.dump(dict(serial=st.d['serial'],plan=st.plan),f,ensure_ascii=False,indent=2)
            if a=='compare':
                st.check()
                s=next(s for s in st.plan['shots'] if s['id']==args.shot)
                for m in args.models or MODELS:
                    try:
                        api.options(s,st.plan['ratio'],m)
                        row=dict(model=m,label=MODELS[m][0],slug=MODELS[m][1],transfer=MODELS[m][3])
                        if args.live:
                            require(not st.pending(),'请先核对未决单')
                            q=api.quote(s,st.plan['ratio'],m,read(args.bindings) if args.bindings else {},st.current['hashes'])
                            row.update({k:q[k] for k in ('limit','estimate','expires','note')})
                        print(encode(row))
                    except (ValueError,KeyError,subprocess.SubprocessError) as e:
                        print(encode(dict(model=m,blocked=str(e) if isinstance(e,ValueError) else '合同或网络需复核')))
        elif a=='edit':
            edit=read(args.file)
            require(edit['serial']==st.d['serial'],'修改单过期，请用最新审片页')
            print('变动镜号',st.edit(edit['plan']))
        else:
            if a!='poll':
                require(args.serial==st.d['serial'],'操作版本过期，请先 status')
            if a not in ('poll','pause','restore'):st.check()
            if a in ('pause','resume'):st.d['paused']=a=='pause'
            if a=='approve':st.approve(args.number)
            if a=='restore':
                require(args.number and 1<=args.number<=len(st.d['revs']),'无此版本')
                st.edit(st.d['revs'][args.number-1]['plan'],restore=args.number)
            if a=='redo':
                plan=json.loads(encode(st.plan))
                next(s for s in plan['shots'] if s['id']==args.shot)['take']=uuid.uuid4().hex
                st.edit(plan)
            if a=='attach':
                require(not st.pending(),'先核对未决订单')
                s=next(s for s in st.plan['shots'] if s['id']==args.shot)
                st.attach(s,st.current['keys'][args.shot],args.file.resolve().relative_to(st.root).as_posix())
                st.d['offers'].pop(args.shot,None)
            if a=='quote':st.quote(read(args.bindings) if args.bindings else {})
            if a=='send':st.dispatch(args.confirm)
            if a=='poll':st.poll()
            if a=='run':
                require(not st.d['paused'] and not st.pending(),'暂停或原单未决')
                if st.stage()==6 and not st.output():st.export()
        if a not in ('status','plan','compare','send'):st.save()
        preview(st)
        print(encode(st.status()))
    finally:st.db.close()

if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,IndexError,TypeError,StopIteration,sqlite3.Error,OSError,subprocess.SubprocessError) as ex:
        print('停止。',str(ex) if type(ex)==ValueError else type(ex).__name__,'检查项目、文件及原单，不自动重试。',file=sys.stderr)
        sys.exit(1)
