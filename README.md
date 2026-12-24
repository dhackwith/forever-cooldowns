# Forever Armoury Cooldowns

A notification on your Android phone when a WoW Forever profession cooldown is ready: transmutes, Mooncloth, the Salt Shaker, on every character.

1. The **Forever Armoury addon** writes down when each cooldown is ready. The game saves that at a logout or a `/reload`.
2. **CooldownWatcher** on the PC sees the saved file change and sends the times to your phone through [ntfy.sh](https://ntfy.sh).
3. The **Cooldowns app** picks them up within about 15 minutes and sets an alarm for each. From then on the PC can be off.

## Set up

1. Install the addon with the Profession Cooldowns part. Open your profession windows once on each character, then `/reload`. `/fa cooldowns` shows what it has.
2. From this repository's **Releases**, run `CooldownWatcher.exe` on the PC and tick **Start with Windows**. Windows may warn about it because it isn't signed. Or run the source: `python watcher/cooldown_watcher.py`.
3. On the phone, open **Releases**, download `Cooldowns.apk` and install it. Type the pairing code the PC shows, and allow notifications and background checks.

## Good to know

- A cooldown is sent when you log out or `/reload`, not when you craft.
- Which cooldowns are sent is the addon's choice: its list of long ones, without those you switched off or hid in its window.
- Recipes that share one cooldown, the transmutes, are one notification.
- The cooldowns pass through ntfy.sh, which keeps them for 12 hours. The pairing code is the only thing protecting them, so keep it private. What passes is character names, realms, craft names and times.
- If the phone is offline for more than 12 hours after the PC was last on, it misses that update.

## Updating the app

Without a signing key of your own, each build is signed with a throwaway key and Android won't install it over the last one: uninstall first, then pair again. To avoid that, make a key once, and add two repository secrets (Settings, Secrets and variables, Actions):

    keytool -genkeypair -keystore key.jks -alias cooldowns -keyalg RSA -keysize 3072 -validity 20000
    base64 -w0 key.jks

`KEYSTORE_BASE64` is what the second command prints, and `KEYSTORE_PASSWORD` the password you chose. Keep `key.jks` safe and out of the repository.
