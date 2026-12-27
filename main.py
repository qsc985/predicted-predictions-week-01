"""Sandbox entrypoint for Quiet Favorite Harvest.

The grader runs this offline, twice, with no network and no secrets.
Its whole job is to hand the scorer the bind receipt unchanged:
copy PREDICTED.json from beside this file to /output/PREDICTED.json,
byte for byte. The live favourite-harvesting bot is bot.py and runs
on the entrant's own machine during the race week.
"""

import os
import shutil


def bind_file_path():
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (os.path.join(here, "PREDICTED.json"),
                      "/bot/PREDICTED.json",
                      os.path.join(os.getcwd(), "PREDICTED.json")):
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError("PREDICTED.json not found beside main.py")


def main():
    source = bind_file_path()
    # Refuse an empty or truncated receipt rather than scoring air.
    if os.path.getsize(source) < 100:
        raise ValueError("PREDICTED.json looks truncated")
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(source, "/output/PREDICTED.json")


if __name__ == "__main__":
    main()
