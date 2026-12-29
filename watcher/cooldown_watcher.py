"""Forever Armoury Cooldowns, the PC half: watches the addon's saved file and sends your profession cooldowns to your phone.

    python cooldown_watcher.py               the window
    python cooldown_watcher.py --minimized   the window, minimized
    python cooldown_watcher.py --background  no window: how Windows keeps it running (the window's "Always running")
    python cooldown_watcher.py --console     no window: prints the pairing code and what it does

Only one copy watches and sends at a time. A window opened while another copy is at it shows what that one says, and
its buttons reach it. "Always running" hands the watching to a Task Scheduler task: started when you sign in, started
again within a few minutes if it ever stops, with no window to close by mistake. What it does is written to
watcher.log beside its settings.
"""
import getpass
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback

import core

NAME = "Forever Armoury Cooldowns"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
EVERY = 5
_held = []                                                  # the mutex, kept for the life of the process


def only_one(name="ForeverArmouryCooldownsWatcher"):
    """True when this copy is the one to watch and send: no other copy is at it."""
    if sys.platform != "win32":
        return True
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, "Local\\" + name)
    if not handle or ctypes.get_last_error() == 183:        # ERROR_ALREADY_EXISTS
        if handle:
            kernel.CloseHandle(ctypes.c_void_p(handle))
        return False
    _held.append(handle)
    return True


# ---- always running: a Task Scheduler task ----
def task_command():
    """The program and its arguments for the task."""
    if getattr(sys, "frozen", False):
        return sys.executable, "--background"
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return (pythonw if os.path.exists(pythonw) else sys.executable), '"%s" --background' % os.path.abspath(__file__)


def _schtasks(*args):
    return subprocess.run(("schtasks",) + args, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def always_running():
    return sys.platform == "win32" and _schtasks("/Query", "/TN", NAME).returncode == 0


def set_always_running(on):
    """Makes or removes the task. Returns None, or what went wrong. The older way of starting, a line in the registry
    that opened the window at sign-in, is taken out either way: the task starts it now."""
    import winreg
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            winreg.DeleteValue(k, NAME)
    except OSError:
        pass
    if not on:
        got = _schtasks("/Delete", "/TN", NAME, "/F")
        return None if got.returncode == 0 or not always_running() else (got.stderr or got.stdout).strip()
    program, arguments = task_command()
    user = getpass.getuser()
    if os.environ.get("USERDOMAIN"):
        user = os.environ["USERDOMAIN"] + "\\" + user
    fd, path = tempfile.mkstemp(suffix=".xml")
    try:
        with os.fdopen(fd, "w", encoding="utf-16") as f:
            f.write(core.task_xml(program, arguments, user))
        got = _schtasks("/Create", "/TN", NAME, "/XML", path, "/F")
        if got.returncode != 0:
            return (got.stderr or got.stdout).strip()
        _schtasks("/Run", "/TN", NAME)                      # now, not at the next look
        return None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


# ---- the watching ----
def run(watcher, stop=None, say=None, cfg_path=None):
    """Steps the watcher until stopped. With cfg_path it also takes what a window asks of it: a new WoW folder in the
    settings, and Send now."""
    said, cfg_seen = None, None
    while not (stop and stop.is_set()):
        try:
            if cfg_path:
                try:
                    st = os.stat(cfg_path)
                    stamp = (st.st_mtime_ns, st.st_size)
                except OSError:
                    stamp = None
                if stamp != cfg_seen:
                    cfg_seen = stamp
                    root = core.load_config(cfg_path).get("wow") or core.guess_root()
                    if root != watcher.root:
                        watcher.root, watcher.seen = root, None
                if os.path.exists(core.again_path(cfg_path)):
                    os.remove(core.again_path(cfg_path))
                    watcher.again()
            watcher.step()
        except Exception as e:                          # one bad reading must not end the watching
            watcher.status = "Something went wrong: %s" % e
        if say and watcher.status != said:
            said = watcher.status
            try:
                say(said)
            except Exception:
                pass
        stop.wait(EVERY) if stop else time.sleep(EVERY)


def background(watcher, path):
    """No window: the status goes to a file a window can show, and to the log."""
    if not only_one():
        return
    core.log(path, "Started (process %d)" % os.getpid())

    def say(text):
        core.write_status(path, text)
        core.log(path, text)

    try:
        run(watcher, say=say, cfg_path=path)
    finally:
        core.log(path, "Stopped")


def window(watcher, cfg, path, minimized):
    import tkinter as tk
    from tkinter import filedialog

    mine = only_one()                                   # else another copy is watching: this window shows what it says
    back, ink, gold, dim = "#17130c", "#f1e8d6", "#e8b84a", "#a89c86"
    top = tk.Tk()
    top.title(NAME)
    top.configure(bg=back, padx=24, pady=20)
    top.resizable(False, False)

    def text(value, color=ink, size=10, bold=False, **kw):
        label = tk.Label(top, text=value, bg=back, fg=color, font=("Segoe UI", size, "bold" if bold else "normal"), justify="left", wraplength=380, **kw)
        label.pack(anchor="w")
        return label

    def button(value, does):
        b = tk.Button(row, text=value, command=does, bg="#2b2416", fg=ink, activebackground="#3a311e", activeforeground=ink, relief="flat", padx=12, pady=5, font=("Segoe UI", 10))
        b.pack(side="left", padx=(0, 8))
        return b

    text("Pairing code", dim)
    text(core.shown_code(cfg["code"]), gold, 22, True)
    text("Type this into the app on your phone, once. Keep it to yourself: anyone with it can see your cooldowns.", dim, 9)
    status = text("", ink, 10, pady=14)
    folder = text("", dim, 9)
    row = tk.Frame(top, bg=back, pady=12)
    row.pack(anchor="w")
    shown = {"root": watcher.root}

    def choose():
        picked = filedialog.askdirectory(title="Your World of Warcraft folder", initialdir=shown["root"] or None)
        if picked:
            cfg["wow"] = shown["root"] = os.path.normpath(picked)
            if mine:
                watcher.root = shown["root"]
            core.save_config(path, cfg)                 # the copy that is watching reads it from there

    def again():
        if mine:
            watcher.again()
        else:
            with open(core.again_path(path), "w"):
                pass

    button("Send now", again)
    button("Choose WoW folder", choose)

    def closing():
        if not mine:
            return "It runs in the background. Closing this window stops nothing."
        if sys.platform == "win32" and always_running():
            return "Closing this stops the updates for a few minutes, until Windows starts it again in the background."
        return "Leave this open or minimized while you play. Closing it stops the updates."

    if sys.platform == "win32":
        on = tk.BooleanVar(value=always_running())

        def toggle():
            wrong = set_always_running(on.get())
            if wrong:
                on.set(always_running())
            note.config(text=("Couldn't set it: " + wrong) if wrong else closing())

        tk.Checkbutton(top, text="Always running: starts with Windows, and again if it stops", variable=on, command=toggle, bg=back, fg=ink,
                       selectcolor="#2b2416", activebackground=back, activeforeground=ink, font=("Segoe UI", 10)).pack(anchor="w")
    note = text(closing(), dim, 9)

    def show():
        if mine:
            status.config(text=watcher.status)
        else:
            got = core.read_status(path)
            status.config(text=got["status"] if got else "Running in the background.")
        folder.config(text="Watching " + shown["root"] if shown["root"] else "No World of Warcraft folder chosen")
        top.after(500, show)

    show()
    if minimized:
        top.iconify()
    stop = threading.Event()
    if mine:
        core.log(path, "Started in a window (process %d)" % os.getpid())

        def say(s):
            core.write_status(path, s)
            core.log(path, s)

        threading.Thread(target=run, args=(watcher, stop, say), daemon=True).start()
    top.mainloop()
    stop.set()
    if mine:
        core.log(path, "Window closed: stopped")


def main(args):
    path = core.config_path()
    try:
        cfg = core.load_config(path)
        root = cfg.get("wow") or core.guess_root()
        watcher = core.Watcher(cfg["code"], root)
        if "--background" in args:
            background(watcher, path)
        elif "--console" in args:
            print("Pairing code: " + core.shown_code(cfg["code"]))
            try:
                run(watcher, say=lambda s: print(s, flush=True))
            except KeyboardInterrupt:
                pass
        else:
            window(watcher, cfg, path, "--minimized" in args)
    except Exception:
        core.log(path, "Stopped by an error:\n" + traceback.format_exc())      # without a console nothing else would say why
        raise


if __name__ == "__main__":
    main(sys.argv[1:])
