#!/usr/bin/env python3
"""Build Blorp.app, a double-clickable wrapper around this folder.

    .venv/bin/python make_app.py

As a proper app it can ask macOS for its own permissions (calendar, microphone,
accessibility), so they apply to the bubble alone and not to everything run from
Terminal. Run this again if you move the folder or change the name. It needs
Apple's command line tools."""
import os
import plistlib
import subprocess
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))

# Starts Python as a child, so macOS sees this app as the one responsible for it.
LAUNCHER = r"""
#include <fcntl.h>
#include <signal.h>
#include <spawn.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
static pid_t child;
static void pass_on(int s) { if (child) kill(child, s); }
int main(void) {
    char *args[] = {HERE "/.venv/bin/python", HERE "/bubble.py", NULL};
    setenv("BUBBLE_APP", "1", 1);
    setenv("PYTHONUNBUFFERED", "1", 1);
    int log = open(HERE "/bubble.log", O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (log >= 0) { dup2(log, 1); dup2(log, 2); }
    signal(SIGTERM, pass_on);
    signal(SIGINT, pass_on);
    if (posix_spawn(&child, args[0], NULL, NULL, args, environ)) return 1;
    int status = 0;
    while (waitpid(child, &status, 0) < 0) {}
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
"""


def main():
    with open(os.path.join(HERE, "config.yaml"), encoding="utf-8") as f:
        name = yaml.safe_load(f).get("name", "Blorp")
    app = os.path.join(HERE, f"{name}.app")
    contents = os.path.join(app, "Contents")
    os.makedirs(os.path.join(contents, "MacOS"), exist_ok=True)
    weather = "To know your weather, from a position rounded to about 10 km."
    with open(os.path.join(contents, "Info.plist"), "wb") as f:
        plistlib.dump({
            "CFBundleExecutable": "bubble",
            "CFBundleIdentifier": "local.desktop.bubble",
            "CFBundleName": name,
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": "1.0",
            "LSUIElement": True,                       # menu bar only, no Dock icon
            "NSCalendarsFullAccessUsageDescription":
                "To announce your meetings with too much drama. Event titles are "
                "sent to Lumen to write the line.",
            "NSMicrophoneUsageDescription":
                "To hear you while you hold the talk shortcut, and only then.",
            "NSLocationUsageDescription": weather,
            "NSLocationWhenInUseUsageDescription": weather,
            "NSDocumentsFolderUsageDescription":
                "The bubble's own files are kept in your Documents folder.",
        }, f)
    with tempfile.TemporaryDirectory() as d:
        source = os.path.join(d, "launcher.c")
        with open(source, "w", encoding="utf-8") as f:
            f.write(LAUNCHER)
        subprocess.run(["clang", f'-DHERE="{HERE}"', source, "-o",
                        os.path.join(contents, "MacOS", "bubble")], check=True)
    subprocess.run(["codesign", "--force", "-s", "-", app], check=True)
    print(f"Built {app}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"Could not build the app: {e}")
