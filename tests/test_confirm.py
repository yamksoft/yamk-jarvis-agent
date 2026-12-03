import threading
import unittest
from core import confirm


class TestConfirmGate(unittest.TestCase):
    def setUp(self):
        confirm._pending = None
        confirm._show_cb = None
        confirm._hide_cb = None
        confirm._log_cb = None

    def test_refuses_when_unbound(self):
        msg = confirm.request("shutdown", "Shutdown", "Turn off PC", lambda: "ok")
        self.assertIn("not available", msg)
        self.assertEqual(confirm.pending_title(), "")

    def test_accept_runs_callable_and_hides(self):
        shown = []
        hidden = []
        done = threading.Event()
        ran = []

        confirm.bind(
            lambda title, detail: shown.append((title, detail)),
            lambda: hidden.append(True),
            lambda _msg: None,
        )

        def action():
            ran.append("executed")
            done.set()
            return "done"

        msg = confirm.request("wifi", "Disable WiFi", "Disconnect network", action)
        self.assertIn("[CONFIRMATION_PENDING]", msg)
        self.assertEqual(shown, [("Disable WiFi", "Disconnect network")])
        self.assertEqual(confirm.pending_title(), "Disable WiFi")

        confirm.resolve(True)
        self.assertTrue(done.wait(timeout=2.0))
        self.assertEqual(ran, ["executed"])
        self.assertEqual(hidden, [True])
        self.assertEqual(confirm.pending_title(), "")

    def test_cancel_does_not_run_callable(self):
        ran = []
        confirm.bind(lambda _t, _d: None, lambda: None, lambda _m: None)
        confirm.request("restart", "Restart", "Reboot PC", lambda: ran.append(1) or "ok")
        confirm.resolve(False)
        self.assertEqual(ran, [])
        self.assertEqual(confirm.pending_title(), "")


if __name__ == "__main__":
    unittest.main()
