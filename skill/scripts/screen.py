"""Offline visual triage for a single-speaker cut. Never grants approval."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unicodedata

from finish import asset, check, duration, render


def contact(text):
    text=unicodedata.normalize('NFKC',text)
    return bool(re.search(r'电话|订餐|联系|微信|扫码|热线|[0-9]{4,}',re.sub(r'[\s().+_-]','',text)))


def ocr(images, work):
    try:
        if os.name=='nt':
            manifest=work/'files.json'
            manifest.write_text(json.dumps([str(p.resolve()) for p in images]),'utf8')
            r=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',
                              str(Path(__file__).with_name('contact.ps1')),str(manifest)],
                             capture_output=True,timeout=150,check=True)
            rows=json.loads(r.stdout)
            check(len(rows)==len(images),'OCR 缺帧')
            return [bool(x['possible_contact']) for x in rows]
        if shutil.which('tesseract'):
            return [contact(subprocess.check_output(['tesseract',str(p),'stdout','--psm','11'],
                            stderr=subprocess.DEVNULL,timeout=20).decode('utf8')) for p in images]
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        pass
    return None


def motion(primary, reference, lines, work):
    import cv2 as cv
    import numpy as np
    cascade=cv.CascadeClassifier(cv.data.haarcascades+'haarcascade_frontalface_default.xml')
    alt=cv.CascadeClassifier(cv.data.haarcascades+'haarcascade_frontalface_alt2.xml')
    hog=cv.HOGDescriptor((96,96),(32,32),(16,16),(16,16),9)
    def detect(img):
        gray=cv.cvtColor(img,cv.COLOR_BGR2GRAY)
        scale=min(1,640/max(gray.shape))
        small=cv.resize(gray,None,fx=scale,fy=scale)
        faces=cascade.detectMultiScale(small,1.1,5,minSize=(48,48))
        if len(faces)==0 and not alt.empty():
            faces=alt.detectMultiScale(small,1.08,5,minSize=(48,48))
        if len(faces)!=1:
            return None
        x,y,w,h=[int(v/scale) for v in faces[0]]
        return cv.resize(gray[y:y+h,x:x+w],(128,128))
    def signature(face):
        # Upper and central face, excluding most mouth changes. No embedding stored.
        v=hog.compute(face[8:104,16:112].copy()).ravel()
        return v/(np.linalg.norm(v)+1e-8)
    ref=None
    if reference:
        frame=cv.imdecode(np.fromfile(str(reference),dtype=np.uint8),cv.IMREAD_COLOR)
        crop=detect(frame)
        if crop is not None:
            ref=signature(crop)
    # Decode at a known cadence instead of assuming input timestamps or FPS.
    render.call('ffmpeg','-i',primary,'-an','-vf','fps=8,scale=640:-2','-q:v','3',work/'face%05d.jpg')
    missing,drift,intervals=[],[],[]
    prev=anchor=None
    measures=[]
    for i,f in enumerate(sorted(work.glob('face*.jpg'))):
        t=(i+.5)/8
        face=detect(cv.imdecode(np.fromfile(str(f),dtype=np.uint8),cv.IMREAD_COLOR))
        if face is None:
            missing.append(t)
            prev=None
            continue
        sig=signature(face)
        if anchor is None:
            anchor=sig
        if float(sig@anchor)<.73 or (ref is not None and float(sig@ref)<.64):
            drift.append(t)
        if prev is not None:
            flow=cv.calcOpticalFlowFarneback(prev,face,None,.5,3,13,3,5,1.2,0)
            # Score local lip-area movement relative to nearby cheek movement.
            v=flow[78:113,35:93]-np.median(flow[58:92,17:110],axis=(0,1))
            measures.append((t,float(np.percentile(np.linalg.norm(v,axis=2),80))))
        prev=face
    for a,b,_ in lines:
        vs=[x for t,x in measures if a<=t<b]
        status='review_missing' if len(vs)<max(2,(b-a)*4) else (
            'review_still' if max(vs)<.65 else 'motion_seen')
        intervals.append(dict(start=a,end=b,status=status))
    return dict(no_single_face=missing,appearance_review=drift,
                reference_detected=ref is not None,dialogue=intervals)


def screen(config, folder):
    root=config.resolve().parent
    plan=json.loads(config.read_text('utf-8-sig'))
    if plan.get('template')=='store-reversal-1':
        return multi(config,folder)
    primary=asset(root,plan['main'])
    door=asset(root,plan['door'])
    product=asset(root,plan['product'])
    ref=asset(root,plan['reference']) if plan.get('reference') else None
    report=json.loads((folder/'timing.json').read_text('utf8'))
    from finish import fingerprints
    check(report['inputs']==fingerprints(plan,primary,product,door,*([ref] if ref else [])),'素材或分句变化，请重新生成本地剪辑')
    check(report['outputs']==fingerprints(report['lines'],folder/'A/captioned.mp4',folder/'B/captioned.mp4'),'视频或时间表已更改，请先核实来源')
    result={'requires_review':True,'contact_in_captions':contact(' '.join(
        [*plan['phrases'],plan['place'],plan['shop']]))}
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        targets=[door]
        labels=['door']
        for variant in ('A','B'):
            clip=folder/variant/'captioned.mp4'
            check(abs(duration(clip)-report[variant])<.05,'片长不一致')
            render.call('ffmpeg','-i',clip,'-an','-vf','fps=1','-q:v','2',work/(variant+'%04d.jpg'))
            samples=sorted(work.glob(variant+'*.jpg'))
            targets.extend(samples)
            labels.extend(f'{variant}@{i+.5}' for i in range(len(samples)))
        hits=ocr(targets,work)
        result['ocr_samples']=len(labels) if hits is not None else 0
        result['contact_review']=None if hits is None else [n for n,hit in zip(labels,hits) if hit]
        try:
            result['visual']=motion(primary,ref,report['lines'],work)
        except Exception as e:
            result['visual']={'unavailable':type(e).__name__}
    dest=folder/'checks.json'
    with dest.open('x',encoding='utf8') as out:
        json.dump(result,out,ensure_ascii=False,indent=2)
    return result


def multi(config,folder):
    from store import read, PHOTOS
    from finish import fingerprints
    cfg,paths=read(config)
    report=json.loads((folder/'timing.json').read_text('utf8'))
    check(report['inputs']==fingerprints(cfg,*[paths[k] for k in sorted(paths)]),'原片或参数已变化')
    check(set(report['versions'])==set(cfg['variants']),'缺少已选剪法')
    result={'requires_review':True,'contact_review':[],'ocr_samples':0,'unavailable':[]}
    def scan(items,labels,work,group):
        if not items:return
        hits=ocr(items,work)
        if hits is None:
            result['unavailable'].append(group)
        else:
            result['ocr_samples']+=len(hits)
            result['contact_review'].extend(k for k,v in zip(labels,hits) if v)
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        keys=[k for k in PHOTOS if k in paths]
        scan([paths[k] for k in keys],keys,work,'photos')
        for v in cfg['variants']:
            part=report['versions'][v]
            a,b,sub=[asset(folder.resolve(),v+'/'+n) for n in ('captioned.mp4','clean.mp4','lines.srt')]
            check(part['outputs']==fingerprints(report['lines'],a,b,sub),'成片变动，需重新核对')
            check(abs(duration(a)-part['duration'])<.05,'片长变化')
            render.call('ffmpeg','-i',a,'-an','-vf','fps=1','-q:v','2',work/(v+'%04d.jpg'))
            samples=sorted(work.glob(v+'*.jpg'))
            scan(samples,[f'{v}@{i+.5}' for i in range(len(samples))],work,v)
        try:
            result['visual']=motion(paths['main'],paths.get('actor'),report['lines'],work)
        except Exception as exc:
            result['visual']={'unavailable':type(exc).__name__}
    with (folder/'checks.json').open('x',encoding='utf8') as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('plan',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    print(json.dumps(screen(a.plan,a.output),ensure_ascii=False))
