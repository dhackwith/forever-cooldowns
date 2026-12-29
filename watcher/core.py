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
ADDON = "ForeverArmoury"
VARIABLE = "ForeverArmouryDB"                   # its "cooldowns" is the Profession Cooldowns part's record
TOGETHER = 5                                    # seconds: cooldowns that end this close are one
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
    tail = os.path.join("WTF", "Account", "*", "SavedVariables", ADDON + ".lua")
    root = glob.escape(root)
    return sorted(set(glob.glob(os.path.join(root, "_*_", tail)) + glob.glob(os.path.join(root, tail))))


def guess_roots():
    roots = []
    try:
        import winreg
        blizzard, installed = r"Blizzard Entertainment\World of Warcraft", r"Microsoft\Windows\CurrentVersion\Uninstall\World of Warcraft"
        for key, value in ((installed, "InstallLocation"), (installed + " Classic Era", "InstallLocation"), (blizzard, "InstallPath")):
            for software in ("SOFTWARE\\WOW6432Node\\", "SOFTWARE\\"):
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, software + key) as k:
                        path = winreg.QueryValueEx(k, value)[0].rstrip("\\/")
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


# ---- Lua, as much of it as a saved variable and the addon's own lists use ----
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
            after = next(toks) if tok[0] == "word" else None
            if after == ("op", "="):                        # name = value
                table[tok[1]] = read_value(toks, next(toks))
            else:
                table[n] = read_value(toks, tok)
                n += 1
                if after:
                    tok = after
                    if tok in (("op", ","), ("op", ";")):
                        tok = next(toks)
                    continue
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


class NoList(Exception):
    """The addon's list of recipes isn't beside the game's saved files."""


def as_table(value):
    return value if isinstance(value, dict) else {}


def read_list(saved_file):
    """The addon's own list of long cooldowns, {key: {name, secs, skill, group}}: s and a spell's id, or i and an item's."""
    game = saved_file
    for _ in range(5):                                      # <game>/WTF/Account/<account>/SavedVariables/<file>
        game = os.path.dirname(game)
    try:
        with open(os.path.join(game, "Interface", "AddOns", ADDON, "Data", "Cooldowns.lua"), encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        raise NoList from None
    known = {}
    for variable, kind in (("FA.CooldownSpells", "spell"), ("FA.CooldownItems", "item")):
        for entry in as_table(read_variable(text, variable)).values():
            known["%s%d" % (kind[0], entry[kind])] = entry
    return known


def shared_name(rec, group, ready, secs, members, known):
    """What to call recipes on one cooldown, by the addon's own rule: the one cast last, if this cooldown began with it;
    else the only one as long as the cooldown; else the group's name."""
    used = as_table(as_table(rec.get("used")).get(group))
    spell, at = used.get("spell"), used.get("at")
    if isinstance(spell, float) and isinstance(at, float):
        key = "s%d" % spell
        if key in members and abs(ready - (secs or known[key]["secs"]) - at) <= 120:
            return known[key]["name"]
    same = [k for k in members if secs and abs(known[k]["secs"] - secs) <= TOGETHER]
    return known[same[0]]["name"] if len(same) == 1 else known[members[0]]["group"]


def character_cooldowns(rec, skip, known):
    """[(id, name, ready)] of one character: recipes that share a cooldown are one, and what the player hid is left out."""
    cds = {k: cd for k, cd in as_table(rec.get("cds")).items()
           if isinstance(k, str) and isinstance(cd, dict) and isinstance(cd.get("ready"), float) and (k in known or k[:1] == "i")}
    off, rows, groups = as_table(rec.get("off")), [], {}
    for key in sorted(cds):
        entry = known.get(key, {})
        if entry.get("group"):
            groups.setdefault("%s:%s" % (entry["skill"], entry["group"]), []).append(key)

    def hidden(*keys):
        return any(off.get(k) or skip.get(k) for k in keys)

    done = set()
    for group, members in groups.items():
        last = max(members, key=lambda k: cds[k]["ready"])
        ready = cds[last]["ready"]
        secs = next((cds[k]["secs"] for k in members if isinstance(cds[k].get("secs"), float) and ready - cds[k]["ready"] <= TOGETHER), None)
        done.update(members)
        # a recipe outside the group that the game stopped with it: same profession, same end (Refined Scale of Onyxia)
        done.update(k for k in cds if known.get(k, {}).get("skill") == known[last]["skill"] and ready and abs(cds[k]["ready"] - ready) <= TOGETHER)
        if not hidden("g" + group):
            rows.append(("g" + group, shared_name(rec, group, ready, secs, members, known), int(ready)))
    for key, cd in cds.items():
        if key not in done and not hidden(key):
            rows.append((key, str(cd.get("name") or known.get(key, {}).get("name") or "Item " + key[1:]), int(cd["ready"])))
    return rows


def read_cooldowns(paths):
    """{(character, id): (name, ready, class)} from every file, or None when no file has the record. One never used is ready 0."""
    found, any_record, no_list = {}, False, False
    for path in paths:
        try:
            known = read_list(path)
        except NoList:                                      # another version of the game, without the addon now
            no_list = True
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            record = as_table(read_variable(f.read(), VARIABLE)).get("cooldowns")
        if not isinstance(record, dict):
            continue
        any_record = True
        chars, skip = as_table(record.get("chars")), as_table(record.get("skip"))
        for char, rec in chars.items():
            cls = as_table(rec).get("class")                # "PRIEST"
            cls = cls.lower() if isinstance(cls, str) else ""
            for key, name, ready in character_cooldowns(as_table(rec), skip, known):
                if (char, key) not in found or ready > found[(char, key)][1]:
                    found[(str(char), key)] = (name, ready, cls)
    if no_list and not any_record:
        raise NoList
    return found if any_record else None


# ---- the message: FACD1|when|ready,id,character,name,class;ready,id,character,name,class ----
def message(cooldowns, now):
    def field(s):
        return urllib.parse.quote(s, safe=" ':()-")

    rows = [(ready, key, char, name, cls) for (char, key), (name, ready, cls) in cooldowns.items() if ready and ready > now - KEEP_READY]
    # running ones first, the soonest first; then finished ones, the latest first: what doesn't fit is the oldest
    rows.sort(key=lambda r: (0, r[0]) if r[0] > now else (1, -r[0]))
    text, sep = "FACD1|%d|" % now, ""
    for ready, key, char, name, cls in rows:
        entry = sep + "%d,%s,%s,%s,%s" % (ready, field(key), field(char), field(name), field(cls))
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


# ---- running in the background: what it last said, a log, and the task that keeps it running ----
LOG_MOST = 200_000


def status_path(cfg_path):
    return os.path.join(os.path.dirname(cfg_path), "status.json")


def log_path(cfg_path):
    return os.path.join(os.path.dirname(cfg_path), "watcher.log")


def again_path(cfg_path):
    return os.path.join(os.path.dirname(cfg_path), "send-now")


def write_status(cfg_path, text, now=None):
    """What the running watcher last said, for a window that isn't the one running."""
    path = status_path(cfg_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump({"status": text, "at": int(now if now is not None else time.time()), "pid": os.getpid()}, f)
    os.replace(path + ".new", path)


def read_status(cfg_path):
    try:
        with open(status_path(cfg_path), encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, dict) and isinstance(got.get("status"), str) else None
    except (OSError, ValueError):
        return None


def log(cfg_path, text, now=None):
    """A line in the log. The log is cut to its newer half when it grows long."""
    path = log_path(cfg_path)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > LOG_MOST:
            with open(path, encoding="utf-8", errors="replace") as f:
                kept = f.read()[-LOG_MOST // 2:]
            with open(path, "w", encoding="utf-8") as f:
                f.write(kept[kept.find("\n") + 1:])
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now if now is not None else time.time())), text))
    except OSError:
        pass                                            # a log that can't be written must not stop the watching


def task_xml(program, arguments, user, every_minutes=5):
    """The Task Scheduler task that keeps the watcher running: started at logon and looked at every few minutes, when it is
    started again if it has stopped (a second copy is never started), and restarted if it fails."""
    esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    repeat = "<Repetition><Interval>PT%dM</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>" % every_minutes
    return """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Sends your WoW profession cooldowns to your phone. Started again if it stops.</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>%(user)s</UserId></LogonTrigger>
    <TimeTrigger>%(repeat)s<StartBoundary>2026-01-01T00:00:00</StartBoundary><Enabled>true</Enabled></TimeTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>%(user)s</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure><Interval>PT1M</Interval><Count>3</Count></RestartOnFailure>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author"><Exec><Command>%(program)s</Command><Arguments>%(arguments)s</Arguments></Exec></Actions>
</Task>
""" % {"user": esc(user), "repeat": repeat, "program": esc(program), "arguments": esc(arguments)}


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
        except NoList:
            self.status = "Found the addon's saved file, but not its list of recipes. Check that the installed addon has the Profession Cooldowns part."
            return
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
        times = [ready for _, ready, _ in self.cooldowns.values()]
        running, over = sum(t > now for t in times), sum(t > 0 and now - KEEP_READY < t <= now for t in times)
        self.status = "Sent at %s: %d running, %d ready." % (time.strftime("%H:%M", time.localtime(now)), running, over)

    def again(self):
        self.sent, self.retry_at = None, 0
