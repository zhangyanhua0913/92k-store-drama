"""No network or real client data. All fixtures are temporary."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
import store
import render
import finish


class Store(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.form=self.root/'store.json'
        self.data=json.loads((Path(__file__).resolve().parents[1]/'assets/store.json').read_text('utf8'))
        for k in self.data['assets'].values():
            (self.root/k).touch()
    def read(self):
        self.form.write_text(json.dumps(self.data),'utf8')
        return store.read(self.form)
    def test_slots(self):
        self.data['assets'].pop('landmark')
        self.data['assets'].pop('door')
        self.data['assets'].pop('actor')
        self.assertEqual(store.inspect(*self.read())['edit_inputs_ready'],['A','C','D','F'])
        with self.assertRaises(ValueError):
            store.draft(*self.read())
    def test_one_shot(self):
        self.data['assets'].pop('main')
        d=store.draft(*self.read())
        self.assertEqual(d['budget'],0)
        self.assertEqual(len(d['shots']),1)
        self.assertEqual(d['shots'][0]['refs'],['actor','product_photo'])
        self.assertEqual(d['shots'][0]['line'].splitlines(),self.data['phrases'])
        self.assertNotIn('door',d['assets'])
    def test_isolation(self):
        self.data['assets']['main']='../other.mp4'
        self.assertRaises(ValueError,self.read)
        self.data['assets'].pop('main')
        self.data['shop']='电话 １２３４'
        self.assertRaises(ValueError,self.read)
        self.data['shop']='安全样例'
        self.data['secret_data']='unexpected'
        self.assertRaises(ValueError,self.read)
    def test_duration_tags(self):
        streams=[dict(codec_type=k,start_time='0.021',tags={'DURATION':'00:00:06.021000000'}) for k in ['audio','video']]
        with patch.object(render,'probe',return_value={'streams':streams}):
            self.assertAlmostEqual(finish.duration('x'),6)
    @unittest.skipUnless(all(Path(render.tool(t)).is_file() for t in ('ffmpeg','ffprobe')), 'media tools unavailable')
    def test_variants(self):
        render.call('ffmpeg','-f','lavfi','-i','testsrc2=s=256x144:r=24:d=4',
                    '-f','lavfi','-i','sine=frequency=440:duration=4','-c:v','libx264',
                    '-c:a','aac','-y',self.root/'main.mp4')
        for f in self.root.glob('*.jpg'):
            render.call('ffmpeg','-f','lavfi','-i','color=c=green:s=320x180','-frames:v','1','-y',f)
        self.data.update(times=[[.25,1],[2.8,3],[3.2,3.8]])
        self.read()
        out=self.root/'preview'
        summary=store.make(self.form,out)
        self.assertEqual(len(summary),6)
        self.assertLess(summary['D'],4)
        self.assertEqual(summary['F'],4)
        self.assertEqual(len(list(out.glob('*/*.mp4'))),12)
        self.assertEqual(len(list(out.glob('*/poster.jpg'))),6)
        self.assertEqual(json.loads((out/'timing.json').read_text('utf8'))['versions']['B']['silent_sections'],['outro'])
        self.assertRaises(ValueError,store.make,self.form,out)
        self.assertEqual(render.probe(out/'F/clean.mp4')['streams'][0]['height'],1280)


if __name__=='__main__':
    unittest.main()
