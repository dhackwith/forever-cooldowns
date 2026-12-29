import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import core

# what the game writes for the addon's Profession Cooldowns part
SAVED = '''
ForeverArmouryDB = {
["note"] = "a line\\nForeverArmouryDB = { \\"x\\" }",
["cooldowns"] = {
["chars"] = {
["D\\195\\169von-Grobbulus"] = {
["class"] = "PRIEST",
["cds"] = {
["s17187"] = { ["ready"] = 5000, ["secs"] = 169200 },
["s17559"] = {
["ready"] = 5001,
}, -- [1]
["s22430"] = { ["ready"] = 5000 },
["s18560"] = { ["ready"] = 900 },
["s999"] = { ["ready"] = 7000 },
["i15846"] = { ["ready"] = 0, ["name"] = "Salt Shaker" },
},
},
},
},
}
'''

# the addon's own list, Data/Cooldowns.lua
LIST = '''-- Written by tools/cooldowns.py
local _, FA = ...
FA.CooldownSpells = {
  { spell = 17187, name = "Transmute: Arcanite", secs = 169200, skill = "Alchemy", group = "Transmute" },
  { spell = 17559, name = "Transmute: Air to Fire", secs = 82800, skill = "Alchemy", group = "Transmute" },
  { spell = 17560, name = "Transmute: Fire to Earth", secs = 82800, skill = "Alchemy", group = "Transmute" },
  { spell = 18560, name = "Mooncloth", secs = 342000, skill = "Tailoring" },
  { spell = 22430, name = "Refined Scale of Onyxia", secs = 7200, skill = "Alchemy" },
}
FA.CooldownItems = {
  { item = 15846, name = "Salt Shaker", secs = 255600 },
}
'''


class Core(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        folder = os.path.join(self.root, "_forever_", "WTF", "Account", "ME#1", "SavedVariables")
        os.makedirs(folder)
        self.list = os.path.join(self.root, "_forever_", "Interface", "AddOns", "ForeverArmoury", "Data", "Cooldowns.lua")
        os.makedirs(os.path.dirname(self.list))
        with open(self.list, "w", encoding="utf-8") as f:
            f.write(LIST)
        self.file = os.path.join(folder, "ForeverArmoury.lua")
        self.write(SAVED)
        self.got, self.failing = [], False
        test = self

        class Ntfy(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                failing = test.failing                  # read once: the test changes it as soon as it has the answer
                if not failing:
                    test.got.append((self.path, body))  # before the answer, so the test finds it there
                self.send_response(500 if failing else 200)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Ntfy)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.now = 1000
        self.w = core.Watcher("a" * 16, self.root, "http://127.0.0.1:%d" % self.http.server_port, lambda: self.now)

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()

    def write(self, text):
        with open(self.file, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def test_reads_and_sends(self):
        self.w.step()
        self.assertEqual(self.got, [("/facd-" + "a" * 16, "FACD1|1000|5001,gAlchemy:Transmute,D%C3%A9von-Grobbulus,Transmute: Arcanite,priest;900,s18560,D%C3%A9von-Grobbulus,Mooncloth,priest")])
        self.w.step()
        self.assertEqual(len(self.got), 1, "nothing changed: not sent again")
        self.now += core.RESEND + 1
        self.w.step()
        self.assertEqual(len(self.got), 2, "said again before ntfy drops it")
        self.write(SAVED.replace("5000", "90000").replace("5001", "90000"))
        self.w.step()
        self.assertIn("|90000,gAlchemy:Transmute", self.got[2][1])

    def test_half_written_file_is_read_later(self):
        self.write(SAVED[:-60])
        self.w.step()
        self.assertEqual(self.got, [])
        self.write(SAVED)
        self.w.step()
        self.assertEqual(len(self.got), 1)

    def test_a_failed_send_is_tried_again(self):
        self.failing = True
        self.w.step()
        self.assertIn("Couldn't send", self.w.status)
        self.failing = False
        self.w.step()
        self.assertEqual(self.got, [], "waits first")
        self.now += 31
        self.w.step()
        self.assertEqual(len(self.got), 1)

    def test_a_character_without_a_class(self):
        self.write(SAVED.replace('["class"] = "PRIEST",\n', ""))
        self.w.step()
        self.assertTrue(self.got[0][1].endswith(",Mooncloth,"), "sent all the same")

    def test_no_record(self):
        self.write("\nForeverArmouryDB = {\n}\n")
        self.w.step()
        self.assertIn("no cooldowns yet", self.w.status)

    def test_an_addon_without_the_part(self):
        os.remove(self.list)
        self.w.step()
        self.assertIn("list of recipes", self.w.status)
        self.assertEqual(self.got, [])

    def test_another_version_without_the_addon_is_passed_over(self):
        old = os.path.join(self.root, "_classic_", "WTF", "Account", "ME#1", "SavedVariables")
        os.makedirs(old)
        with open(os.path.join(old, "ForeverArmoury.lua"), "w", encoding="utf-8") as f:
            f.write(SAVED.replace("5000", "8000"))
        self.w.step()
        self.assertIn("|5001,gAlchemy:Transmute", self.got[0][1])

    def rows(self, cds, skip=None, **rec):
        known = core.read_list(self.file)
        return sorted(core.character_cooldowns(dict(rec, cds={k: v if isinstance(v, dict) else {"ready": float(v)} for k, v in cds.items()}), skip or {}, known))

    def test_a_shared_cooldown_is_one(self):
        both = {"s17559": 90000, "s17560": 90001}
        self.assertEqual(self.rows(both), [("gAlchemy:Transmute", "Transmute", 90001)], "which one isn't known")
        used = {"Alchemy:Transmute": {"spell": 17560.0, "at": 90001.0 - 82800}}
        self.assertEqual(self.rows(both, used=used)[0][1], "Transmute: Fire to Earth", "the one cast last")
        used["Alchemy:Transmute"]["at"] = 5.0
        self.assertEqual(self.rows(both, used=used)[0][1], "Transmute", "a cast that didn't begin this cooldown")
        self.assertEqual(self.rows({"s17187": 5000, "s22430": 9000})[1][0], "s22430", "a scale used by itself is its own")

    def test_what_the_player_hid_is_left_out(self):
        cds = {"s17187": 5000, "s17559": 5000, "s22430": 5000, "s18560": 900}
        self.assertEqual([r[0] for r in self.rows(cds, skip={"gAlchemy:Transmute": True})], ["s18560"], "for every character")
        self.assertEqual([r[0] for r in self.rows(cds, off={"s18560": True})], ["gAlchemy:Transmute"], "for this one")

    def test_message_fits(self):
        many = {("Character%d-Some Long Realm" % i, "r%d" % i): ("Transmute: Something", 2000 + i, "warlock") for i in range(500)}
        text = core.message(many, 1000)
        self.assertLessEqual(len(text.encode()), 4096)
        self.assertTrue(text.startswith("FACD1|1000|2000,"), "the soonest are kept")

    def test_code(self):
        path = os.path.join(self.root, "cfg", "config.json")
        code = core.load_config(path)["code"]
        self.assertEqual(core.load_config(path)["code"], code)
        self.assertEqual(core.shown_code(code).replace("-", "").lower(), code)


if __name__ == "__main__":
    unittest.main()
