import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, JpegImagePlugin
import f12shot as app


class OutputTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ini = self.root / 'hotkey.ini'
        state = patch.multiple(app, HOTKEY_FILE=str(self.ini), SHOT_DIR=tmp.name,
                               _capture_q=queue.Queue(), _save_q=queue.Queue(maxsize=6),
                               _alloc_names=set(), last_shot=0, output_ext='.jpg',
                               hotkey_vk=app.VK_F12, hotkey_mods=0)
        state.start()
        self.addCleanup(state.stop)

    def test_settings_and_menu(self):
        self.ini.write_text('[Hotkey]\nvk=112\nmods=2\n', encoding='utf-8')
        app.load_hotkey_config()
        self.assertEqual(app.output_ext, '.jpg')
        for cmd, ext in [(app.ID_PNG, '.png'), (app.ID_JPEG, '.jpg')]:
            app.wnd_proc(0, app.WM_COMMAND, cmd, 0)
            app.load_hotkey_config()
            self.assertEqual((app.hotkey_vk, app.hotkey_mods, app.output_ext), (112, 2, ext))
            with patch.object(app, 'user32') as ui:
                app.show_menu(0)
                checked = [call.args[2] for call in ui.AppendMenuW.call_args_list
                           if call.args[1] & app.MF_CHECKED]
                self.assertEqual(checked, [cmd])

    def test_queue_keeps_trigger_format(self):
        rows = [bytes(range(192))] * 32
        with patch.object(app, '_pipeline_start'), patch.object(app, 'foreground_app_name', return_value='Test'):
            for ext in ('.png', '.jpg', '.png'):
                app.output_ext = ext
                app.request_shot(force_dxgi=True)
        app.output_ext = '.jpg'
        app._capture_q.put(None)
        with patch.object(app, 'dxgi_capture', return_value=(64, 32, rows)), \
                patch.object(app, 'play_shutter'), patch.object(app, 'toast_show'):
            app._capture_worker()
        app._save_q.put(None)
        app._save_worker()
        files = list((self.root / 'Test').iterdir())
        self.assertCountEqual([p.suffix for p in files], ['.png', '.png', '.jpg'])
        self.assertFalse(app._alloc_names)
        for p in files:
            with Image.open(p) as image:
                image.load()
                self.assertEqual(image.size, (64, 32))
                if p.suffix == '.png':
                    self.assertEqual(image.format, 'PNG')
                    self.assertEqual(image.tobytes(), b''.join(rows))
                else:
                    self.assertEqual(image.format, 'JPEG')
                    self.assertEqual(JpegImagePlugin.get_sampling(image), 0)
                    self.assertTrue(image.info['progressive'])

    def test_bad_config_and_failed_write(self):
        self.ini.write_bytes(b'\xff\xfe')
        app.load_hotkey_config()
        self.assertEqual(app.output_ext, '.jpg')
        with patch.object(app.os, 'replace', side_effect=PermissionError):
            app.wnd_proc(0, app.WM_COMMAND, app.ID_PNG, 0)
        self.assertEqual(app.output_ext, '.png')
        self.assertEqual(self.ini.read_bytes(), b'\xff\xfe')
        self.assertEqual(list(self.root.iterdir()), [self.ini])


if __name__ == '__main__':
    unittest.main()
