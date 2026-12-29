"""Checks what keeps the watcher running in the background: the status a window reads, the log, the task's definition,
and a running copy taking a window's Send now and a new WoW folder."""
import json
import os
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET

import cooldown_watcher
import core


class FakeWatcher:
    def __init__(self, root):
        self.root, self.seen, self.status, self.steps, self.agains = root, "old", "Starting", 0, 0

    def step(self):
        self.steps += 1
        self.status = "Step %d" % self.steps
        if self.on_step:
            self.on_step(self)

    def again(self):
        self.agains += 1

    on_step = None


class Background(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self.dir.name, "ForeverArmouryCooldowns", "config.json")

    def tearDown(self):
        self.dir.cleanup()

    def test_status_is_read_back(self):
        self.assertIsNone(core.read_status(self.cfg))
        core.write_status(self.cfg, "Sent at 10:00: 2 running, 1 ready.", now=1234)
        got = core.read_status(self.cfg)
        self.assertEqual((got["status"], got["at"], got["pid"]), ("Sent at 10:00: 2 running, 1 ready.", 1234, os.getpid()))
        with open(core.status_path(self.cfg), "w") as f:
            f.write("{ not json")
        self.assertIsNone(core.read_status(self.cfg))

    def test_log_lines_are_dated_and_a_long_log_is_cut(self):
        core.log(self.cfg, "Started", now=0)
        with open(core.log_path(self.cfg), encoding="utf-8") as f:
            line = f.read()
        self.assertRegex(line, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d  Started\n$")
        with open(core.log_path(self.cfg), "w", encoding="utf-8") as f:
            f.write("old line\n" * (core.LOG_MOST // 9 + 10))
        core.log(self.cfg, "the newest")
        with open(core.log_path(self.cfg), encoding="utf-8") as f:
            text = f.read()
        self.assertLess(len(text), core.LOG_MOST * 0.6)
        self.assertTrue(text.startswith("old line\n") and text.endswith("  the newest\n"))

    def test_a_log_that_cannot_be_written_stops_nothing(self):
        blocker = os.path.join(self.dir.name, "file")
        open(blocker, "w").close()
        core.log(os.path.join(blocker, "config.json"), "nowhere to go")

    def test_the_task_starts_at_logon_looks_every_five_minutes_and_never_runs_twice(self):
        xml = core.task_xml(r"C:\Program Files\Py & Co\pythonw.exe", '"C:\\a <b>\\cooldown_watcher.py" --background', "PC\\me")
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        root = ET.fromstring(xml.replace(' encoding="UTF-16"', ""))
        self.assertEqual(root.find("t:Triggers/t:LogonTrigger/t:UserId", ns).text, "PC\\me")
        self.assertEqual(root.find("t:Triggers/t:TimeTrigger/t:Repetition/t:Interval", ns).text, "PT5M")
        self.assertEqual(root.find("t:Settings/t:MultipleInstancesPolicy", ns).text, "IgnoreNew")
        self.assertEqual(root.find("t:Settings/t:ExecutionTimeLimit", ns).text, "PT0S")
        self.assertEqual(root.find("t:Settings/t:DisallowStartIfOnBatteries", ns).text, "false")
        self.assertEqual(root.find("t:Settings/t:RestartOnFailure/t:Count", ns).text, "3")
        self.assertEqual(root.find("t:Principals/t:Principal/t:RunLevel", ns).text, "LeastPrivilege")
        self.assertEqual(root.find("t:Actions/t:Exec/t:Command", ns).text, r"C:\Program Files\Py & Co\pythonw.exe")
        self.assertEqual(root.find("t:Actions/t:Exec/t:Arguments", ns).text, '"C:\\a <b>\\cooldown_watcher.py" --background')

    def test_the_task_runs_the_background_mode(self):
        program, arguments = cooldown_watcher.task_command()
        self.assertTrue(os.path.exists(program))
        self.assertTrue(arguments.endswith("--background"))

    def run_steps(self, watcher, steps, on_step=None):
        stop, said = threading.Event(), []

        def each(w):
            if on_step:
                on_step(w)
            if w.steps >= steps:
                stop.set()

        watcher.on_step = each
        old, cooldown_watcher.EVERY = cooldown_watcher.EVERY, 0
        try:
            cooldown_watcher.run(watcher, stop, said.append, self.cfg)
        finally:
            cooldown_watcher.EVERY = old
        return said

    def test_a_running_copy_takes_send_now_and_a_new_folder_from_a_window(self):
        core.save_config(self.cfg, {"code": core.new_code(), "wow": "C:\\One"})
        w = FakeWatcher("C:\\One")

        def window_acts(w):
            if w.steps == 1:
                cfg = core.load_config(self.cfg)
                cfg["wow"] = "D:\\Second"       # another length: two saves can share one clock tick
                core.save_config(self.cfg, cfg)
                open(core.again_path(self.cfg), "w").close()

        said = self.run_steps(w, 3, window_acts)
        self.assertEqual((w.root, w.seen, w.agains), ("D:\\Second", None, 1))
        self.assertFalse(os.path.exists(core.again_path(self.cfg)))
        self.assertEqual(said, ["Step 1", "Step 2", "Step 3"])

    def test_a_bad_step_or_a_failing_say_does_not_end_the_watching(self):
        core.save_config(self.cfg, {"code": core.new_code(), "wow": "C:\\One"})
        w = FakeWatcher("C:\\One")
        stop = threading.Event()
        calls = []

        def step():
            calls.append(1)
            if len(calls) >= 3:
                stop.set()
            raise RuntimeError("boom")

        w.step = step
        old, cooldown_watcher.EVERY = cooldown_watcher.EVERY, 0
        try:
            cooldown_watcher.run(w, stop, lambda s: 1 / 0, self.cfg)
        finally:
            cooldown_watcher.EVERY = old
        self.assertEqual((len(calls), w.status), (3, "Something went wrong: boom"))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_only_one_copy_watches(self):
        name = "ForeverArmouryCooldownsTest%d" % os.getpid()      # not the real one: a watcher may be running here
        self.assertTrue(cooldown_watcher.only_one(name))
        self.assertFalse(cooldown_watcher.only_one(name))


if __name__ == "__main__":
    unittest.main()
