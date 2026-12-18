"""Local regression checks. No API access or customer files."""
import copy,json,unittest
from pathlib import Path
from check_plan import check_voices
from render import source_filter

class Speaking(unittest.TestCase):
    def setUp(self):
        self.plan=json.loads((Path(__file__).resolve().parents[1]/'assets/voices.json').read_text('utf8'))

    def problems(self,**change):
        data=copy.deepcopy(self.plan)
        data['voice_cues'][0].update(change)
        errors=[]
        check_voices(data,errors)
        return errors

    def test_previous_prompt(self):
        self.assertFalse(self.problems())
        self.plan['plans'][0]['parameters']['prompt']='全程同一个男主，闭口不说话，独白后期配入。全程无旁白、无音乐、无对白。'
        self.assertTrue(self.problems())

    def test_quiet_listener(self):
        self.plan['vo'][0]['action']='听者闭口不说话，男主开口说。'
        self.assertFalse(self.problems())

    def test_audio_drive(self):
        self.assertTrue(self.problems(drive='audio'))
        self.assertFalse(self.problems(drive='audio',audio_file='sample.wav'))
        self.assertTrue(self.problems(drive='native',audio_file='sample.wav'))

    def test_preserve(self):
        self.assertIn('volume=1',source_filter({},5,True)[0])
        for changes in (dict(mute=True),dict(source_gain=0),dict(audio_windows=[dict(start=0,end=5,gain=0,reason='bad')])):
            with self.assertRaises(ValueError):source_filter(changes,5,True)
        with self.assertRaises(ValueError):source_filter(dict(require_source_audio=True),5,False)

    def test_window(self):
        win=dict(start=1,end=2,gain=.4,reason='碰撞声')
        self.assertIn('between(t,1,2)',source_filter(dict(audio_windows=[win]),5,True)[0])
        with self.assertRaises(ValueError):source_filter(dict(audio_windows=[win,win]),5,True)
        with self.assertRaises(ValueError):source_filter(dict(audio_windows=[dict(win,end=7)]),5,True)
        with self.assertRaises(ValueError):source_filter(dict(audio_windows=[dict(win,gain=0)],require_source_audio=True),5,True)

if __name__=='__main__':unittest.main()
