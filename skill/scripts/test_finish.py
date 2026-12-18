"""Offline checks for timing, disclosure, outputs and review fallbacks."""
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import json
import finish as f
import screen
import render


class FinishTests(unittest.TestCase):
    def test_pause(self):
        events=[('start','0'),('end','.51'),('start','1'),('end','2.7')]
        spans=f.regions(events,4)
        self.assertEqual(spans,[(.51,1.0),(2.7,4)])
        data={'phrases':['问','答']}
        with patch.object(f,'gaps',return_value=events):
            lines,silence=f.timing(None,data,4)
        self.assertEqual(silence,[[1,2.7]])
        self.assertIn('00:00:02,708',f.captions(lines))

    def test_boundary(self):
        a,b=f.insert_window([[3.2486621315192745,4.448662131519274]])
        self.assertTrue(3.24<a<b<4.45)
        with self.assertRaises(ValueError):
            f.insert_window([[3,4.19]])

    def test_no_guess(self):
        with self.assertRaises(ValueError):
            f.match([[(1,2)],[(2,3)]],['word'],4)
        with self.assertRaises(ValueError):
            f.match([[(1,2)]]*5,['A','B'],4)
        with self.assertRaises(ValueError):
            f.timing(None,{'phrases':['a','b'],'times':[[1,2],[1.5,3]]},4)

    def test_contact(self):
        self.assertTrue(screen.contact('请拨 １２-３ ４'))
        self.assertTrue(screen.contact('订 餐'))
        self.assertFalse(screen.contact('两束花'))

    def test_no_source_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder)
            (d/'assets').mkdir()
            (d/'outside').touch()
            with self.assertRaises(ValueError):
                f.asset(d/'assets','../outside')

    @unittest.skipUnless(all(Path(render.tool(t)).is_file() for t in ('ffmpeg','ffprobe')), 'media tools unavailable')
    def test_trial(self):
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder)
            render.call('ffmpeg','-f','lavfi','-i','testsrc2=s=256x144:r=24:d=4',
                        '-f','lavfi','-i','sine=frequency=560:duration=4',
                        '-c:v','libx264','-c:a','aac',d/'video.mp4')
            render.call('ffmpeg','-i',d/'video.mp4','-frames:v','1',d/'door.png')
            plan=dict(phrases=['A','B'],times=[[.1,1],[3,3.9]],main='video.mp4',product='video.mp4',
                      door='door.png',ratio='9:16',shop='A & B',place='Demo')
            config=d/'trial.json'
            config.write_text(json.dumps(plan),encoding='utf8')
            dest=d/'result'
            data=f.main(config,dest)
            self.assertEqual((data['A'],data['B']),(5,6))
            self.assertIn('A &amp; B',(dest/'compare.html').read_text('utf8'))
            with self.assertRaises(ValueError):
                f.main(config,dest)
            with patch.object(screen,'motion',side_effect=ImportError),patch.object(screen,'ocr',return_value=None):
                report=screen.screen(config,dest)
                self.assertTrue(report['requires_review'])
                self.assertIsNone(report['contact_review'])
                self.assertIn('unavailable',report['visual'])
            config.write_text(json.dumps(dict(plan,shop='changed')),encoding='utf8')
            with self.assertRaises(ValueError):
                screen.screen(config,dest)


if __name__=='__main__':
    unittest.main()
