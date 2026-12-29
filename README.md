# Forever Armoury Cooldowns

A notification on your Android phone when a WoW Forever profession cooldown is ready: transmutes, Mooncloth, the Salt Shaker, on every character.

1. The **Forever Armoury addon** writes down when each cooldown is ready. The game saves that at a logout or a `/reload`.
2. The **watcher** on the PC sees the saved file change and sends the times to your phone through [ntfy.sh](https://ntfy.sh).
3. The **Cooldowns app** picks them up within about 15 minutes and sends a notification when each is ready. From then on the PC can be off.

## Set up

1. Install the addon with the Profession Cooldowns part. Open your profession windows once on each character, then `/reload`. `/fa cooldowns` shows what it has.
2. On the PC, with [Python](https://www.python.org) installed, run `python watcher/cooldown_watcher.py` and tick **Always running**.
3. On the phone, open **Releases**, download `Cooldowns.apk` and install it. Type the pairing code the PC shows, and allow notifications and background checks.

## Good to know

- **Always running** makes a Windows scheduled task, "Forever Armoury Cooldowns": it starts the watcher without a window when you sign in, and starts it again within five minutes if it ever stops. Open the window any time for the pairing code; closing it stops nothing. What the watcher did, and when it started and stopped, is in `%APPDATA%\ForeverArmouryCooldowns\watcher.log`.
- A cooldown is sent when you log out or `/reload`, not when you craft.
- Which cooldowns are sent is the addon's choice: its list of long ones, without those you switched off or hid in its window.
- Recipes that share one cooldown, the transmutes, are one notification.
- The cooldowns pass through ntfy.sh, which keeps them for 12 hours. The pairing code is the only thing protecting them, so keep it private. What passes is character names, realms, craft names and times.
- If the phone is offline for more than 12 hours after the PC was last on, it misses that update.

## Updates

The app looks for a new release here a few times a day and sends a notification when there is one. Tap it to download the new version, then open the file to install it over the old one; the pairing stays.

To publish one: raise `versionCode` in `app/build.gradle.kts`, merge to `main`, push, and run `python tools/release.py`. It runs every test, builds the app, checks its signature and makes the release.

Android only takes an update signed with the same key as the installed app. Releases are signed with the key of the PC they are built on, `~/.android/debug.keystore`; without it, everyone has to uninstall and pair again. In your own fork, change `KEY` in `tools/release.py` and `RELEASES` in `Update.kt`.

## Credits

The class icons are Blizzard Entertainment's. This is a fan project, not affiliated with Blizzard.
