"""What the watcher does, apart from its window: finds the addon's saved file, reads the cooldowns out of it, and sends
them to the phone's topic on ntfy. Standard library only."""
import glob
import json
import os
import re
import secrets
import string
import time
import urllib.parse
import urllib.request

SERVER = "https://ntfy.sh"
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"    # no i, l, o, 0 or 1: the code is typed on a phone
VARIABLE = "ForeverArmouryCooldowns"
MOST_BYTES = 3900                               # ntfy takes 4096 bytes a message
KEEP_READY = 3 * 86400                          # how long a finished cooldown still shows on the phone
RESEND = 3 * 3600                               # ntfy.sh keeps a message 12 hours, so say it again well before that


# ---- the pairing code, which names the topic ----
def new_code():
    return "".join(secrets.choice(ALPHABET) for _ in range(16))


def shown_code(code):
    return "-".join(code[i:i + 4] for i in range(0, 16, 4)).upper()


def topic(code):
    return "facd-" + code


# ---- the game's saved file ----
def find_files(root):
    """The addon's saved file for every account and every version of the game under a World of Warcraft folder."""
    tail = os.path.join("WTF", "Account", "*", "SavedVariables", "ForeverArmoury.lua")
    root = glob.escape(root)
    return sorted(set(glob.glob(os.path.join(root, "_*_", tail)) + glob.glob(os.path.join(root, tail))))


def guess_roots():
    roots = []
    try:
        import winreg
        for key in (r"SOFTWARE\WOW6432Node\Blizzard Entertainment\World of Warcraft", r"SOFTWARE\Blizzard Entertainment\World of Warcraft"):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                    path = winreg.QueryValueEx(k, "InstallPath")[0].rstrip("\\/")
                    # the path may name one version's folder; its parent holds them all
                    roots.append(os.path.dirname(path) if re.fullmatch(r"_.*_", os.path.basename(path)) else path)
            except OSError:
                pass
    except ImportError:
        pass
    for drive in string.ascii_uppercase[2:]:
        for sub in ("Program Files (x86)", "Program Files", "Games", ""):
            roots.append(os.path.join(drive + ":\\", sub, "World of Warcraft"))
    roots.append("/Applications/World of Warcraft")
    return roots


def guess_root():
    there = [r for r in guess_roots() if os.path.isdir(r)]
    return next((r for r in there if find_files(r)), there[0] if there else None)


# ---- Lua, as much of it as a saved variable uses ----
TOKEN = re.compile(r'''\s+|--[^\n]*|(?P<str>"(?:[^"\\]|\\.)*")|(?P<num>-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)|(?P<word>[A-Za-z_]\w*)|(?P<op>[{}\[\]=,;])''', re.S)
ESCAPE = re.compile(rb"\\(\d{1,3}|.)", re.S)


def unquote(text):
    def one(m):
        c = m.group(1)
        return bytes([int(c) & 255]) if c.isdigit() else {b"n": b"\n", b"r": b"\r", b"t": b"\t"}.get(c, c)
    return ESCAPE.sub(one, text[1:-1].encode("utf-8")).decode("utf-8", "replace")


def tokens(text, at):
    while at < len(text):
        m = TOKEN.match(text, at)
        if not m:
            raise ValueError("unreadable at %d" % at)
        at = m.end()
        if m.lastgroup:
            yield m.lastgroup, m.group()
    raise ValueError("ends early")          # the game is still writing it


def read_value(toks, tok):
    kind, text = tok
    if kind == "str":
        return unquote(text)
    if kind == "num":
        return float(text)
    if kind == "word":
        return {"true": True, "false": False}.get(text)
    if text != "{":
        raise ValueError("unexpected " + text)
    table, n = {}, 1
    tok = next(toks)
    while tok[1] != "}" or tok[0] != "op":
        if tok == ("op", "["):
            key = read_value(toks, next(toks))
            if next(toks) != ("op", "]") or next(toks) != ("op", "="):
                raise ValueError("a key without a value")
            table[key] = read_value(toks, next(toks))
        else:
            table[n] = read_value(toks, tok)
            n += 1
        tok = next(toks)
        if tok in (("op", ","), ("op", ";")):
            tok = next(toks)
    return table


def read_variable(text, name):
    """One saved variable's value, or None when the file hasn't it. A line break in a string is written \\n, so the name
    at the start of a line is the variable."""
    m = re.search(r"^%s = " % re.escape(name), text, re.M)
    if not m:
        return None
    toks = tokens(text, m.end())
    return read_value(toks, next(toks))


def read_cooldowns(paths):
    """{(character, id): (name, ready)} from every file, or None when no file has the record."""
    found, any_record = {}, False
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as f:
            db = read_variable(f.read(), VARIABLE)
        if not isinstance(db, dict):
            continue
        any_record = True
        chars = db.get("chars")
        for char, cds in (chars.items() if isinstance(chars, dict) else ()):
            for key, cd in (cds.items() if isinstance(cds, dict) else ()):
                ready = cd.get("ready") if isinstance(cd, dict) else None
                if isinstance(ready, float) and (char, key) not in found or isinstance(ready, float) and ready > found[(char, key)][1]:
                    found[(str(char), str(key))] = (str(cd.get("name") or key), int(ready))
    return found if any_record else None


# ---- the message: FACD1|when|ready,id,character,name;ready,id,character,name ----
def message(cooldowns, now):
    def field(s):
        return urllib.parse.quote(s, safe=" ':()-")

    rows = [(ready, key, char, name) for (char, key), (name, ready) in cooldowns.items() if ready > now - KEEP_READY]
    # running ones first, the soonest first; then finished ones, the latest first: what doesn't fit is the oldest
    rows.sort(key=lambda r: (0, r[0]) if r[0] > now else (1, -r[0]))
    text, sep = "FACD1|%d|" % now, ""
    for ready, key, char, name in rows:
        entry = sep + "%d,%s,%s,%s" % (ready, field(key), field(char), field(name))
        if len(text) + len(entry) > MOST_BYTES:
            break
        text, sep = text + entry, ";"
    return text


def send(code, text, server=SERVER):
    req = urllib.request.Request(server + "/" + topic(code), data=text.encode("utf-8"), method="POST",
                                 headers={"User-Agent": "ForeverArmouryCooldowns", "Content-Type": "text/plain; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


# ---- settings ----
def config_path():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "ForeverArmouryCooldowns", "config.json")


def load_config(path):
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    if not re.fullmatch("[%s]{16}" % ALPHABET, str(cfg.get("code", ""))):
        cfg["code"] = new_code()
        save_config(path, cfg)
    return cfg


def save_config(path, cfg):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(path + ".new", path)


class Watcher:
    """step() is called every few seconds: it reads the files when they change and sends what changed."""

    def __init__(self, code, root, server=SERVER, clock=time.time):
        self.code, self.root, self.server, self.clock = code, root, server, clock
        self.seen = self.cooldowns = self.sent = None
        self.sent_at = self.retry_at = 0
        self.wait = 30
        self.status = "Starting"

    def step(self):
        now = self.clock()
        files = find_files(self.root) if self.root else []
        if not files:
            self.status = "Can't find the addon's saved file. Choose your World of Warcraft folder, or log in once with the addon on."
            return
        try:
            stamp = [(p, os.stat(p).st_mtime_ns, os.stat(p).st_size) for p in files]
            if stamp != self.seen:
                self.cooldowns = read_cooldowns(files)
                self.seen = stamp
        except (OSError, ValueError, StopIteration):
            return                                      # being written: the next step reads it
        if self.cooldowns is None:
            self.status = "Found the addon, but it has no cooldowns yet. Open your profession window in game, then /reload."
            return
        if self.cooldowns == self.sent and now - self.sent_at < RESEND or now < self.retry_at:
            return
        try:
            send(self.code, message(self.cooldowns, int(now)), self.server)
        except OSError as e:
            self.retry_at, self.wait = now + self.wait, min(self.wait * 2, 1800)
            self.status = "Couldn't send (%s). Trying again soon." % (getattr(e, "reason", None) or e)
            return
        self.sent, self.sent_at, self.retry_at, self.wait = dict(self.cooldowns), now, 0, 30
        running = sum(1 for _, ready in self.cooldowns.values() if ready > now)
        self.status = "Sent at %s: %d running, %d ready." % (time.strftime("%H:%M", time.localtime(now)), running, len(self.cooldowns) - running)

    def again(self):
        self.sent, self.retry_at = None, 0
