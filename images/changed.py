#!/usr/bin/env python3
"""Print the names of the recipes that differ between two commits, one on each line.

    python3 images/changed.py <old commit> <new commit>

The build on GitHub (.github/workflows/images.yml) asks this which images to build. A recipe counts as changed when its
def changed, or a file that the def copies in under %files. build_env.sh and licenses.py are among those files in every
recipe, and build.sh runs every build, so a change to one of these three names all recipes.
"""

import re
import subprocess
import sys
from pathlib import Path

IMAGES = Path(__file__).resolve().parent


def changed_files(old: str, new: str) -> set:
    run = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", old, new, "--", "images"],
        cwd=IMAGES.parent,
        check=True,
        stdout=subprocess.PIPE,
        universal_newlines=True,
    )
    return {Path(line).name for line in run.stdout.splitlines()}


def ingredients(recipe: Path) -> set:
    files = {recipe.name, "build.sh"}
    for block in re.findall(r"^%files[ \t]*\n((?:[ \t]+\S.*\n)+)", recipe.read_text(), re.M):
        files.update(line.split()[0] for line in block.splitlines())
    return files


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    changed = changed_files(sys.argv[1], sys.argv[2])
    for recipe in sorted(IMAGES.glob("*.def")):
        if ingredients(recipe) & changed:
            print(recipe.stem)
    return 0


if __name__ == "__main__":
    sys.exit(main())
