"""Forever Armoury Cooldowns, the PC half: watches the addon's saved file and sends your profession cooldowns to your phone.

    python cooldown_watcher.py               the window
    python cooldown_watcher.py --minimized   the window, minimized: how it starts with Windows
    python cooldown_watcher.py --console     no window: prints the pairing code and what it does
"""
import os
import sys
import threading
import time

import core

NAME = "Forever Armoury Cooldowns"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
EVERY = 5


def start_command():
    if getattr(sys, "frozen", False):
        return '"%s" --minimized' % sys.executable
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return '"%s" "%s" --minimized' % (pythonw if os.path.exists(pythonw) else sys.executable, os.path.abspath(__file__))


def starts_with_windows():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            return winreg.QueryValueEx(k, NAME)[0] == start_command()
    except OSError:
        return False


def set_start_with_windows(on):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, start_command())
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except OSError:
                pass


def run(watcher, stop=None, say=None):
    said = None
    while not (stop and stop.is_set()):
        try:
            watcher.step()
        except Exception as e:                          # one bad reading must not end the watching
            watcher.status = "Something went wrong: %s" % e
        if say and watcher.status != said:
            said = watcher.status
            say(said)
        stop.wait(EVERY) if stop else time.sleep(EVERY)


def window(watcher, cfg, path, minimized):
    import tkinter as tk
    from tkinter import filedialog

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

    def choose():
        picked = filedialog.askdirectory(title="Your World of Warcraft folder", initialdir=watcher.root or None)
        if picked:
            cfg["wow"] = watcher.root = os.path.normpath(picked)
            core.save_config(path, cfg)

    button("Send now", watcher.again)
    button("Choose WoW folder", choose)
    if sys.platform == "win32":
        on = tk.BooleanVar(value=starts_with_windows())
        tk.Checkbutton(top, text="Start with Windows", variable=on, command=lambda: set_start_with_windows(on.get()), bg=back, fg=ink,
                       selectcolor="#2b2416", activebackground=back, activeforeground=ink, font=("Segoe UI", 10)).pack(anchor="w")
    text("Leave this open or minimized while you play. Closing it stops the updates.", dim, 9)

    def show():
        status.config(text=watcher.status)
        folder.config(text="Watching " + watcher.root if watcher.root else "No World of Warcraft folder chosen")
        top.after(500, show)

    show()
    if minimized:
        top.iconify()
    stop = threading.Event()
    threading.Thread(target=run, args=(watcher, stop), daemon=True).start()
    top.mainloop()
    stop.set()


def main(args):
    path = core.config_path()
    cfg = core.load_config(path)
    root = cfg.get("wow") or core.guess_root()
    watcher = core.Watcher(cfg["code"], root)
    if "--console" in args:
        print("Pairing code: " + core.shown_code(cfg["code"]))
        try:
            run(watcher, say=lambda s: print(s, flush=True))
        except KeyboardInterrupt:
            pass
    else:
        window(watcher, cfg, path, "--minimized" in args)


if __name__ == "__main__":
    main(sys.argv[1:])
