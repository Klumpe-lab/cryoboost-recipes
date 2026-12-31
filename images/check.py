#!/usr/bin/env python3
"""Check that every image recipe follows the rules in images/README.md. It builds nothing.

    python3 images/check.py

It needs only Python 3.8 or newer. It prints one line for each problem and ends with exit code 1 if there is any.
"""

import re
import sys
from pathlib import Path

IMAGES = Path(__file__).resolve().parent
ROOT = IMAGES.parent
ADDRESS = "https://github.com/Klumpe-lab/cryoboost-recipes"

UBUNTU = "ubuntu@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b"
CUDA_DEVEL = "nvidia/cuda@sha256:020bc241a628776338f4d4053fed4c38f6f7f3d7eb5919fecb8de313bb8ba47c"
# The value of the label crboost.tool: the name CryoBoost Server knows the program by.
TOOLS = {
    "cryocare",
    "easymode",
    "isonet",
    "miss_alignment",
    "napari",
    "pytom",
    "relion",
    "relion_neon",
    "tilt_filter",
    "warp_aretomo",
}
# What no recipe does, and why not.
FORBIDDEN = {
    "--no-check-certificate": "a certificate check turned off: a site's own certificate goes in through CRBOOST_BUILD_CA",
    "ssl_verify": "a certificate check turned off: a site's own certificate goes in through CRBOOST_BUILD_CA",
    "sslVerify": "a certificate check turned off: a site's own certificate goes in through CRBOOST_BUILD_CA",
    "/latest/": "a download that changes: name the version and check its sha256 with fetch",
    "repo.anaconda.com": "Anaconda's channels have terms of their own: use install_miniforge and conda-forge",
    "Miniconda": "Anaconda's installer has terms of its own: use install_miniforge",
    "apt-get install": "apt on its own fails without root: use apt_install",
    "wget ": "a download without a check: use fetch <url> <sha256> <file>",
    "conda clean": "this deletes the licence texts of the conda packages: use conda_clean, which keeps them first",
}
# CUDA's developer tools, which NVIDIA's licence keeps for internal use. The build looks at the finished image too
# (no_cuda_toolkit in build_env.sh).
CUDA_TOOLS = re.compile(
    r"(cuda-toolkit|cuda-nvcc\S*|cuda-crt-tools|cuda-nvvm-tools|cuda-cuobjdump|cuda-nvdisasm|cuda-gdb|cuda-nvprof|"
    r"cuda-nvvp|cuda-tools|cuda-command-line-tools|cuda-visual-tools|\S*nsight\S*|nvidia-cuda-nvcc\S*)"
)
# What gives away the place where a file was written. Nothing of the kind belongs in a public recipe.
TRACES = {
    "a home folder": re.compile(r"/(?:users|home|Users)/[a-z]+[._-]?[a-z]+"),
    "a group's folder": re.compile(r"/groups/\w"),
    "a scratch folder": re.compile(r"/scratch\w*/\w"),
    "an e-mail address": re.compile(r"[\w.%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}\b"),
}


def recipes() -> list:
    return sorted(IMAGES.glob("*.def"))


def commands(text: str) -> str:
    """A def without its comments, which may well name what the recipe avoids."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def check_shape(recipe: Path) -> list:
    text, name = recipe.read_text(), recipe.stem
    code = commands(text)
    problems = []
    if not name.endswith("_ubuntu24.04"):
        problems.append("the name of an image ends in _ubuntu24.04, the base it is built on")
    stages = len(re.findall(r"^Bootstrap:", text, re.M))
    bases = re.findall(r"^From:\s*(\S+)", text, re.M)
    if not bases or len(bases) != stages:
        problems.append(f"it has {stages} stages and {len(bases)} base images")
    elif bases[-1] != UBUNTU:
        problems.append(f"the image has to end on ubuntu:24.04 by its digest, not on {bases[-1]}")
    for base in bases[:-1]:
        if base not in (UBUNTU, CUDA_DEVEL):
            problems.append(f"a stage builds on {base}, which is not one of the two pinned base images")
    for line, section in (
        ("build_env.sh /opt/crboost/build_env.sh", "%files"),
        ("licenses.py /opt/crboost/licenses.py", "%files"),
        (". /opt/crboost/build_env.sh", "%post"),
    ):
        if text.count(line) != stages:
            problems.append(f"every stage needs `{line}` in its {section}")
    for word, why in FORBIDDEN.items():
        if word in code:
            problems.append(f"`{word.strip()}`: {why}")
    for ref in re.findall(r"git checkout (\S+)", code):
        if not re.fullmatch(r"[0-9a-f]{40}", ref):
            problems.append(f"`git checkout {ref}`: name the whole commit, because a branch or a tag can move")
    for block in re.findall(r"^%files[ \t]*\n((?:[ \t]+\S.*\n)+)", text, re.M):
        for line in block.splitlines():
            if not (IMAGES / line.split()[0]).exists():
                problems.append(f"%files names {line.split()[0]}, which is not in images/")
    labels = dict(re.findall(r"^\s+(\S+)\s+(\S+)", text[text.rfind("%labels") :], re.M))
    if labels.get("crboost.def") != name:
        problems.append("the label crboost.def has to be the recipe's own name")
    if labels.get("crboost.tool") not in TOOLS:
        problems.append(f"the label crboost.tool has to be one of {', '.join(sorted(TOOLS))}")
    if labels.get("org.opencontainers.image.source") != ADDRESS:
        problems.append(f"the label org.opencontainers.image.source has to be {ADDRESS}")
    return problems


COPIED_LOCK = r"^\s+(\S+\.lock)\s+/opt/locks/"


def packages(lock: Path) -> list:
    names = []
    for line in lock.read_text().splitlines():
        if line.startswith("http"):  # conda: <url>/<name>-<version>-<build>.conda#<md5>
            dist = re.sub(r"\.(conda|tar\.bz2)$", "", line.split("#")[0].rsplit("/", 1)[-1])
            names.append(dist.rsplit("-", 2)[0])
        elif re.match(r"[A-Za-z0-9]", line):  # pip: <name>==<version> or <name> @ <url>
            names.append(re.split(r"[ =<>@\[;]", line, maxsplit=1)[0].lower())
    return names


def check_locks(recipe: Path) -> list:
    problems = []
    text = recipe.read_text()
    locks = re.findall(COPIED_LOCK, text, re.M)
    # A stage that compiles may install compilers; only what the last stage installs is in the image.
    in_image = set(re.findall(COPIED_LOCK, re.split(r"^Stage: ", text, flags=re.M)[-1], re.M))
    if not locks:
        problems.append("it copies no lock to /opt/locks")
    for name in locks:
        lock = IMAGES / name
        if not lock.exists():
            continue  # check_shape has said so
        found = sorted({p for p in packages(lock) if CUDA_TOOLS.fullmatch(p)})
        if found and name in in_image:
            problems.append(f"{name} installs {', '.join(found)}, which NVIDIA's licence keeps for internal use")
    return problems


def parts(text: str) -> dict:
    """What a def records with record_part <folder> <licence> <source> <revision>, by folder."""
    joined = re.sub(r"\\\n\s*", " ", text)
    # The pytom recipe names its fork and its commits once, as shell variables.
    values = dict(re.findall(r"^\s*([A-Z]+)=(\S+)$", joined, re.M))
    joined = re.sub(r"\$([A-Z]+)\b", lambda m: values.get(m.group(1), m.group(0)), joined)
    arg = r'("[^"]*"|\S+)'
    found = {}
    for m in re.finditer(rf"^\s*record_part\s+{arg}\s+{arg}\s+{arg}\s+{arg}", joined, re.M):
        found[m.group(1)] = [g.strip('"') for g in m.groups()[1:]]
    if re.search(r"^\s*record_python \S+", joined, re.M):
        found["python"] = ["PSF-2.0", "python-build-standalone", ""]
    return found


def check_licences(recipe: Path) -> list:
    text, name = recipe.read_text(), recipe.stem
    problems = []
    if not re.search(r"^\s*licenses_finish \S+", text[text.rfind("Bootstrap:") :], re.M):
        problems.append("its last stage has to end with licenses_finish")
    recorded = parts(text)
    label = re.search(r"org\.opencontainers\.image\.licenses (.+)", text)
    if not label:
        problems.append("it has no label org.opencontainers.image.licenses")
    for programs in re.findall(r"(?<!L)GPL[-\w.]* \(([^)]+)\)", label.group(1) if label else ""):
        for program in programs.split(", "):
            if program.lower() not in recorded:
                problems.append(f"its label calls {program} GPL, so it needs `record_part {program.lower()} ...`")
    third_party = (ROOT / "THIRD_PARTY_LICENSES.md").read_text()
    if f"`{name}`" not in third_party:
        problems.append("THIRD_PARTY_LICENSES.md has no section for it")
    for folder, (_licence, source, revision) in recorded.items():
        if "github.com" not in source:
            continue
        commits = re.findall(r"\b[0-9a-f]{40}\b", revision)
        if not commits:
            problems.append(f"{folder} comes from git, so record_part has to name its commit")
        for commit in commits:
            if commit not in third_party:
                problems.append(f"THIRD_PARTY_LICENSES.md doesn't name {folder}'s commit {commit}")
    return problems


def check_helpers() -> list:
    problems = []
    build_env = (IMAGES / "build_env.sh").read_text()
    if not re.search(r"^APT_SNAPSHOT=\d{8}T\d{6}Z$", build_env, re.M):
        problems.append("build_env.sh: APT_SNAPSHOT has to be a moment such as 20261125T180000Z")
    if 'snap="https://snapshot.ubuntu.com/ubuntu/$APT_SNAPSHOT"' not in build_env:
        problems.append("build_env.sh: apt_install has to read the package lists of APT_SNAPSHOT")
    if ADDRESS not in (IMAGES / "licenses.py").read_text():
        problems.append(f"licenses.py: the README it writes into an image has to name {ADDRESS}")
    return problems


def check_readme() -> list:
    names = {r.stem for r in recipes()}
    listed = set(re.findall(r"^\|[^|\n]+\| `([^`]+)` \|", (ROOT / "README.md").read_text(), re.M))
    problems = [f"README.md: the table lacks {name}" for name in sorted(names - listed)]
    return problems + [f"README.md: the table names {name}, which has no recipe" for name in sorted(listed - names)]


def check_traces() -> list:
    """The problem names the file, the line and the kind, never the text: the log of this check is public."""
    problems = []
    for path in sorted(ROOT.rglob("*")):
        relative = path.relative_to(ROOT)
        if not path.is_file() or relative.parts[0] == ".git" or "__pycache__" in relative.parts:
            continue
        if path.suffix == ".sif":
            continue
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            for kind, pattern in TRACES.items():
                if pattern.search(line):
                    problems.append(f"{relative}:{number}: {kind}")
    return problems


def main() -> int:
    problems = check_helpers() + check_readme() + check_traces()
    for recipe in recipes():
        for problem in check_shape(recipe) + check_locks(recipe) + check_licences(recipe):
            problems.append(f"{recipe.name}: {problem}")
    for problem in problems:
        print(problem)
    print(f"{len(recipes())} recipes checked, {len(problems)} problem{'' if len(problems) == 1 else 's'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
