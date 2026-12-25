"""Publishes the version in app/build.gradle.kts as a GitHub release, which phones are then told of.
Run it on main, committed and pushed: python tools/release.py"""
import glob
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# the certificate phones have: Android refuses an update signed with another
KEY = "1486fec1df2500f5bbdf64bb213b60264f789f62f2d72d3ba8fd351f5e7c5d02"
APK = os.path.join(ROOT, "app", "build", "outputs", "apk", "release", "app-release.apk")


def run(*args, cwd=ROOT, **kw):
    return subprocess.run(args, cwd=cwd, check=True, **kw)


def out(*args):
    return run(*args, capture_output=True, text=True).stdout.strip()


def main():
    env = dict(os.environ)
    env.pop("COOLDOWNS_VERSION", None)
    env.setdefault("ANDROID_HOME", os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk"))
    studio = r"C:\Program Files\Android\Android Studio\jbr"
    if "JAVA_HOME" not in env and os.path.isdir(studio):
        env["JAVA_HOME"] = studio

    with open(os.path.join(ROOT, "app", "build.gradle.kts"), encoding="utf-8") as f:
        version = re.search(r"versionCode = .*\?: (\d+)", f.read()).group(1)
    tag = "v1.0." + version
    if out("git", "branch", "--show-current") != "main" or out("git", "status", "--porcelain"):
        sys.exit("Be on main with everything committed.")
    run("git", "fetch", "-q", "--tags", "origin")
    head = out("git", "rev-parse", "HEAD")
    if head != out("git", "rev-parse", "origin/main"):
        sys.exit("Push main first.")
    if out("git", "tag", "-l", tag):
        sys.exit(tag + " is already out: raise versionCode in app/build.gradle.kts.")

    run(sys.executable, "-m", "unittest", cwd=os.path.join(ROOT, "watcher"))
    gradle = os.path.join(ROOT, "gradlew.bat" if os.name == "nt" else "gradlew")
    run(gradle, "--no-daemon", "--console=plain", "-q", "testReleaseUnitTest", "assembleRelease", env=env)

    tools = max(glob.glob(os.path.join(env["ANDROID_HOME"], "build-tools", "*")), key=lambda p: [int(n) for n in re.findall(r"\d+", os.path.basename(p))])
    signer = [os.path.join(env.get("JAVA_HOME", ""), "bin", "java"), "-jar", os.path.join(tools, "lib", "apksigner.jar")]
    signed = run(*signer, "verify", "--print-certs", APK, capture_output=True, text=True).stdout
    if KEY not in signed:
        sys.exit("Signed with another key than the phones' version: they would refuse it.")
    badging = run(os.path.join(tools, "aapt2"), "dump", "badging", APK, capture_output=True, text=True, encoding="utf-8").stdout
    if "versionCode='%s'" % version not in badging:
        sys.exit("The APK isn't version " + version)

    named = os.path.join(ROOT, "Cooldowns.apk")
    shutil.copyfile(APK, named)
    run("gh", "release", "create", tag, named, "--target", head, "--title", tag, "--notes", "Download Cooldowns.apk on the phone and open it. It installs over the old version.")


if __name__ == "__main__":
    main()
