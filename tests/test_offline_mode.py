import tempfile
import unittest
from pathlib import Path

from memory import config_manager


class TestOfflineModeAndModels(unittest.TestCase):
    def setUp(self):
        self._orig_cfg = config_manager.CONFIG_FILE
        self._tmp = tempfile.TemporaryDirectory()
        config_manager.CONFIG_FILE = Path(self._tmp.name) / "api_keys.json"

    def tearDown(self):
        config_manager.CONFIG_FILE = self._orig_cfg
        self._tmp.cleanup()

    def test_offline_mode_toggle(self):
        orig_default = config_manager.DEFAULT_OFFLINE_MODE
        try:
            self.assertEqual(config_manager.get_offline_mode(), orig_default)
            config_manager.set_offline_mode(True, update_code=False)
            self.assertTrue(config_manager.get_offline_mode())
            config_manager.set_offline_mode(False, update_code=False)
            self.assertFalse(config_manager.get_offline_mode())
        finally:
            config_manager.DEFAULT_OFFLINE_MODE = orig_default

    def test_local_model_paths_exist(self):
        paths = config_manager.get_local_model_paths()
        self.assertTrue((paths["whisper_dir"] / "model.bin").is_file())
        self.assertTrue(paths["silma_ckpt"].is_file())
        self.assertTrue(paths["silma_vocab"].is_file())
        self.assertTrue(paths["silma_repo"].is_dir())
        self.assertTrue(paths["silma_ref_audio"].is_file())


if __name__ == "__main__":
    unittest.main()
