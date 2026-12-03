import threading
import time
import unittest
from actions import task_runner


class TestTaskRunner(unittest.TestCase):
    def setUp(self):
        with task_runner._lock:
            task_runner._tasks.clear()

    def test_start_and_retrieve_result(self):
        done = threading.Event()

        def mock_exec(goal, cancel_ev, progress_cb):
            progress_cb("Working")
            done.set()
            return f"Result for: {goal}"

        msg = task_runner.start_background_task(
            "Analyze logs", title="Logs", executor=mock_exec
        )
        self.assertIn("started", msg)
        tid = msg.split("id=")[1].rstrip(").")

        self.assertTrue(done.wait(timeout=2.0))
        # Wait briefly for worker thread to store result
        for _ in range(20):
            res = task_runner.get_task_result(tid)
            if "Result for:" in res:
                break
            time.sleep(0.02)
        self.assertEqual(res, "Result for: Analyze logs")
        self.assertIn("completed", task_runner.get_task_status(tid))

    def test_cancel_running_task(self):
        started = threading.Event()

        def slow_exec(goal, cancel_ev, progress_cb):
            started.set()
            cancel_ev.wait(timeout=2.0)
            return "Cancelled"

        msg = task_runner.start_background_task("Slow job", executor=slow_exec)
        tid = msg.split("id=")[1].rstrip(").")
        self.assertTrue(started.wait(timeout=2.0))

        out = task_runner.cancel_task(tid)
        self.assertIn("Cancelled task", out)


if __name__ == "__main__":
    unittest.main()
