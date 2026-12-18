"""Non-frame-aligned seek must still yield the requested number of frames."""
from pathlib import Path
import tempfile
import unittest
import render


class Trim(unittest.TestCase):
    @unittest.skipUnless(all(Path(render.tool(t)).is_file() for t in ('ffmpeg','ffprobe')), 'requires FFmpeg')
    def test_fractional_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            render.call('ffmpeg','-f','lavfi','-i','testsrc2=s=160x90:r=24:d=2',
                        '-f','lavfi','-i','sine=frequency=500:duration=2',
                        '-c:v','libx264','-c:a','aac',p/'test.mp4')
            part={'file':'test.mp4','in':0.8,'seconds':1,'require_source_audio':True}
            render.render({'ratio':'16:9','clips':[part],'lines':[[0,1,'clip','Test']]},p,p/'out')
            for name in ('captioned.mp4','clean.mp4'):
                info=render.probe(p/'out'/name)
                render.check_export(info,1)
                self.assertEqual(24,int(next(i for i in info['streams'] if i['codec_type']=='video')['nb_frames']))
