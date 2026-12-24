import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import core

SAVED = '''
ForeverArmouryDB = {
["note"] = "a line\\nForeverArmouryCooldowns = { \\"x\\" }",
}
ForeverArmouryCooldowns = {
["v"] = 1,
["chars"] = {
["D\\195\\169von-Grobbulus"] = {
["r17187"] = {
["name"] = "Transmute: Arcanite",
["ready"] = 5000,
}, -- [1]
["r18560"] = { ["ready"] = 900, ["name"] = "Mooncloth" },
},
},
}
'''


class Core(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        folder = os.path.join(self.root, "_forever_", "WTF", "Account", "ME#1", "SavedVariables")
        os.makedirs(folder)
        self.file = os.path.join(folder, "ForeverArmoury.lua")
        self.write(SAVED)
        self.got, self.fail = [], False
        test = self

        class Ntfy(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                self.send_response(500 if test.fail else 200)
                self.end_headers()
                if not test.fail:
                    test.got.append((self.path, body))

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
        self.assertEqual(self.got, [("/facd-" + "a" * 16, "FACD1|1000|5000,r17187,D%C3%A9von-Grobbulus,Transmute: Arcanite;900,r18560,D%C3%A9von-Grobbulus,Mooncloth")])
        self.w.step()
        self.assertEqual(len(self.got), 1, "nothing changed: not sent again")
        self.now += core.RESEND + 1
        self.w.step()
        self.assertEqual(len(self.got), 2, "said again before ntfy drops it")
        self.write(SAVED.replace("5000", "90000"))
        self.w.step()
        self.assertIn("|90000,r17187", self.got[2][1])

    def test_half_written_file_is_read_later(self):
        self.write(SAVED[:-60])
        self.w.step()
        self.assertEqual(self.got, [])
        self.write(SAVED)
        self.w.step()
        self.assertEqual(len(self.got), 1)

    def test_a_failed_send_is_tried_again(self):
        self.fail = True
        self.w.step()
        self.assertIn("Couldn't send", self.w.status)
        self.fail = False
        self.w.step()
        self.assertEqual(self.got, [], "waits first")
        self.now += 31
        self.w.step()
        self.assertEqual(len(self.got), 1)

    def test_no_record(self):
        self.write("\nForeverArmouryDB = {\n}\n")
        self.w.step()
        self.assertIn("no cooldowns yet", self.w.status)

    def test_message_fits(self):
        many = {("Character%d-Some Long Realm" % i, "r%d" % i): ("Transmute: Something", 2000 + i) for i in range(500)}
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
