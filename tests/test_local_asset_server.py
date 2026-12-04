import tempfile
import unittest
from pathlib import Path
import urllib.request
from core.local_asset_server import register_file


class TestLocalAssetServer(unittest.TestCase):
    def test_serves_registered_glb_without_base64(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            p = Path(tmp) / "sample.glb"
            payload = b"glTF-binary-test-payload"
            p.write_bytes(payload)

            url = register_file(p)
            self.assertTrue(url.startswith("http://127.0.0.1:"))
            self.assertTrue(url.endswith(".glb"))

            with urllib.request.urlopen(url, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "model/gltf-binary")
                self.assertEqual(resp.read(), payload)


if __name__ == "__main__":
    unittest.main()
