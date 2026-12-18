"""Offline acceptance. No CLI, network, real media or credential access."""
import copy, contextlib, io, json, os, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
import studio as s
import drama_models as m

class Flow(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.folder=Path(t.name)
        self.st=s.Studio(self.folder,True)
        self.addCleanup(lambda:self.st.db.close())
        for name in ['actor.jpg','food.jpg','actor2.jpg','x.mp4','y.mp4']:
            (self.folder/name).write_text(name)
        self.plan=dict(title='演练',brief='测试',assets={'a':'actor.jpg','b':'food.jpg'},budget=20,
                       mode='step',model='muse',ratio='16:9',shots=[
            dict(id=k,refs=[k],seconds=10,drive='native',line='第一句',action='微笑',caption=[[0,2,'第一句']]) for k in 'ab'])
        self.n=0
        for target,kw in [('studio.inspect_video',{}),('drama_models.invoke',{'side_effect':AssertionError('offline')}),
                          ('drama_models.contract',{'return_value':{'contract_sha256':'v'}}),
                          ('drama_models.quote',{'side_effect':self.fakequote})]:
            ctx=patch(target,**kw)
            ctx.start()
            self.addCleanup(ctx.stop)
    def fakequote(self,*args):
        self.n+=1
        return dict(limit=10,expires=time.time()+200,note='',estimate=None,handle=str(self.n),slug='fake',review='ok',contract='v',model='muse')
    def start(self,reuse=False,mode='step'):
        p=copy.deepcopy(self.plan)
        p['mode']=mode
        if reuse:
            p['model']='reuse'
            for shot,name in zip(p['shots'],['x.mp4','y.mp4']):shot['source']=name
        self.st.edit(p,True)
        self.st.save()
    def change(self):
        return copy.deepcopy(self.st.plan)
    def reload(self):
        self.st.db.close()
        self.st=s.Studio(self.folder)
    def test_step(self):
        self.start(True)
        for n in range(1,6):
            self.assertEqual(self.st.stage(),n)
            self.st.approve(n)
        self.assertRaises(ValueError,self.st.approve,6)
    def test_semi(self):
        self.start(True,'semi')
        self.st.approve(2)
        self.st.approve(3)
        self.assertEqual(self.st.stage(),6)
    def test_changes_and_restore(self):
        self.start(True,'auto')
        p=self.change()
        p['shots'][0]['caption'][0][2]='改字幕'
        self.assertEqual(self.st.edit(p),[])
        self.assertEqual(self.st.missing(),[])
        p=self.change()
        p['shots'][0]['line']='改台词'
        self.assertEqual(self.st.edit(p),['a'])
        self.assertEqual(self.st.status()['missing'],['a'])
        self.st.edit(copy.deepcopy(self.st.d['revs'][0]['plan']),restore=1)
        self.assertEqual(self.st.missing(),[])
        p=self.change()
        p['assets']['a']='actor2.jpg'
        self.assertEqual(self.st.edit(p),['a'])
    def test_file_changed(self):
        self.start()
        (self.folder/'food.jpg').write_text('changed')
        self.assertRaises(ValueError,self.st.check)
    def test_over_budget(self):
        self.plan['budget']=19
        self.start(False,'auto')
        self.st.quote({})
        self.assertRaises(ValueError,self.st.dispatch,self.st.review())
        self.assertFalse(self.st.pending())
    def test_expired(self):
        self.start(False,'auto')
        self.st.quote({})
        key=self.st.review()
        self.st.d['offers']['a']['expires']=0
        self.assertRaises(ValueError,self.st.dispatch,key)
    def test_edit_cancels(self):
        self.start(False,'auto')
        self.st.quote({})
        approval_code=self.st.review()
        p=self.change()
        p['shots'][0]['line']='不同'
        self.st.edit(p)
        self.assertRaises(ValueError,self.st.dispatch,approval_code)
    def test_timeout_and_original_only(self):
        self.start(False,'auto')
        self.st.quote({})
        approval_code=self.st.review()
        with patch.object(m,'invoke',side_effect=TimeoutError):
            self.assertRaises(TimeoutError,self.st.dispatch,approval_code)
        self.reload()
        self.assertEqual(self.st.totals()['held'],10)
        self.assertRaises(ValueError,self.st.dispatch,approval_code)
        self.assertRaises(ValueError,self.st.edit,self.change())
        with patch.object(m,'settled',return_value=None):self.st.poll()
        self.assertTrue(self.st.pending())
        with patch.object(m,'settled',return_value=('released',0)):self.st.poll()
        self.assertEqual(self.st.totals()['held'],0)
        self.assertTrue(self.st.d['paused'])
    def test_auto(self):
        self.start(False,'auto')
        self.st.quote({})
        self.st.save()
        calls=[]
        def cli(*args):
            calls.append(args[1])
            if args[1]=='result':Path(args[-1]).write_bytes(b'sample')
        with patch.object(m,'invoke',side_effect=cli),patch.object(m,'settled',return_value=('paid',7)),patch.object(s.Studio,'export') as ex,contextlib.redirect_stdout(io.StringIO()):
            s.batch(self.folder,self.st.d['serial'],self.st.review(),0)
            ex.assert_called_once()
        self.reload()
        self.assertEqual(calls,['create','result']*2)
        self.assertEqual(self.st.totals()['spent'],14)
        p=self.change()
        p['shots'][1]['take']='new'
        self.st.edit(p)
        self.st.quote({})
        self.assertRaises(ValueError,self.st.dispatch,self.st.review())
    def test_bad_audio_mode(self):
        shot=self.plan['shots'][0]
        shot.update(drive='audio',audio='voice')
        self.assertRaises(ValueError,m.options,shot,'16:9','muse')
    def test_handoff(self):
        self.start(False,'auto')
        self.st.d['paused']=True
        self.st.save()
        self.reload()
        self.assertRaises(ValueError,self.st.quote,{})
    def test_truncated(self):
        info=dict(streams=[dict(codec_type='audio',duration=14),dict(codec_type='video',duration=8,nb_frames=192)])
        self.assertRaises(ValueError,s.render.check_export,info,14)
    def test_hash_binding(self):
        self.assertRaises(ValueError,m.request,self.plan['shots'][0],'16:9','muse',{'a':{'https':'https://example.invalid','sha256':'bad'}},{'a':'correct'})
    def test_contradictory_bill(self):
        res=dict(status='succeeded',points_charged=10,result_count=1,
                 billing=dict(state='completed',reserved_points=10,refunded_points=0,charged_points=0))
        with patch.object(m,'invoke',return_value=dict(quote_handle='q',result=res)):
            self.assertRaises(ValueError,m.settled,dict(slug='fake',handle='q',limit=10))
            del res['points_charged']
            self.assertRaises(ValueError,m.settled,dict(slug='fake',handle='q',limit=10))
    def test_reselect_actor(self):
        self.start(True,'semi')
        self.st.approve(2)
        self.st.approve(3)
        p=self.change()
        p['shots'][0]['refs']=['b']
        self.st.edit(p)
        self.assertEqual(self.st.stage(),3)
    def test_audio_line(self):
        self.plan['shots'][0].update(drive='audio',audio='a')
        self.start(True)
        p=self.change()
        p['shots'][0]['line']='换词'
        self.assertRaises(ValueError,self.st.edit,p)
    def test_download_timeout(self):
        self.start(False,'auto')
        self.st.quote({})
        with patch.object(m,'invoke',return_value={}):
            self.st.dispatch(self.st.review())
        self.reload()
        with patch.object(m,'settled',return_value=('paid',7)),patch.object(m,'invoke',side_effect=TimeoutError):
            self.assertRaises(TimeoutError,self.st.poll)
        self.reload()
        self.assertEqual(self.st.totals()['spent'],7)
        self.assertEqual(self.st.totals()['held'],0)
        self.assertRaises(ValueError,self.st.dispatch,self.st.review())
    def test_storage_hold(self):
        self.start(False,'auto')
        self.st.quote({})
        with patch.object(m,'invoke',return_value={}):
            self.st.dispatch(self.st.review())
        self.reload()
        q=self.st.pending()[0]['q']
        result=dict(status='queued',error_code='RESULT_STORAGE_PROTECTED',billing_status='reserved',
                    points_charged=0,reserved_points=10,wallet_released=0,result_ready=False)
        with patch.object(m,'invoke',return_value=dict(quote_handle=q['handle'],result=result)):
            self.st.poll()
        self.st.save()
        self.reload()
        self.assertTrue(self.st.status()['protected'])
        self.assertEqual(self.st.totals()['held'],10)
        self.assertEqual(self.st.totals()['spent'],0)
        self.assertRaises(ValueError,self.st.dispatch,self.st.review())
    def test_direct_release_requires_wallet_amount(self):
        q=dict(slug='test',handle='q',limit=10)
        res=dict(status='failed',billing_status='released',points_charged=0,
                 reserved_points=10,wallet_released=10,result_ready=False)
        with patch.object(m,'invoke',return_value=dict(quote_handle='q',result=res)):
            self.assertEqual(m.settled(q),('released',0))
            for amt in (0,True,9,'10',11,None):
                res['wallet_released']=amt
                self.assertIsNone(m.settled(q))
            res.update(wallet_released=10,billing_status='reserved')
            self.assertIsNone(m.settled(q))
            res.update(billing_status='released',status='queued')
            self.assertIsNone(m.settled(q))
    def test_direct_recovery(self):
        q=dict(slug='test',handle='q',limit=10)
        res=dict(status='queued',billing_status='reserved',points_charged=0,
                 reserved_points=10,wallet_released=0,result_ready=False,error_code='RESULT_STORAGE_PROTECTED')
        with patch.object(m,'invoke',return_value=dict(quote_handle='q',result=res)):
            self.assertIsNone(m.settled(q))
            self.assertTrue(q['protected'])
            res.update(status='succeeded',billing_status='settled',result_ready=True,points_charged=10,error_code='')
            self.assertEqual(m.settled(q),('paid',10))
            self.assertFalse(q['protected'])
    def test_batch_stops_on_storage_protection(self):
        self.start(False,'auto')
        self.st.quote({})
        self.st.save()
        def held(q):
            q['protected']=True
        with patch.object(m,'invoke',return_value={}) as cli,patch.object(m,'settled',side_effect=held) as checks:
            with self.assertRaisesRegex(ValueError,'只查原单'):
                s.batch(self.folder,self.st.d['serial'],self.st.review(),0)
            self.assertEqual(checks.call_count,1)
            self.assertEqual(cli.call_count,1)
        self.reload()
        self.assertEqual(len(self.st.d['orders']),1)
        self.assertTrue(self.st.status()['protected'])
        self.assertEqual(self.st.totals()['held'],10)
    def test_receipts(self):
        for status,pay in [('succeeded',('paid',8)),('rejected',('released',0)),('pending',None)]:
            cost=8 if status=='succeeded' else 0
            res=dict(status=status,billing=dict(state='completed',charged_points=cost,refunded_points=10-cost,reserved_points=10),result_count=1)
            with patch.object(m,'invoke',return_value=dict(quote_handle='q',result=res)):
                self.assertEqual(m.settled(dict(slug='test',handle='q',limit=10)),pay)
if __name__=='__main__':unittest.main()
