#!/usr/bin/env python3
"""Every licence in an image, gathered while the image is built. build_env.sh's helpers run it; nobody runs it by hand.

    licenses.py conda <miniforge root>   the licence texts and records of every conda package, before `conda clean`
                                         deletes the package folders that hold the texts
    licenses.py pip                      run by an environment's own Python: the texts and records of its pip packages
    licenses.py apt <snapshot>           the record of every Ubuntu package (its copyright file stays where apt put it);
                                         "unpinned" for an image built from that day's archive (CRBOOST_NO_SNAPSHOT)
    licenses.py finish                   packages.tsv and README.md, from those records and the parts the recipe
                                         recorded itself (record_part in build_env.sh)

Everything lands in /opt/licenses (or --out). Standard library only, Python 3.8 or newer: it runs under each image's
own interpreters, cryoCARE's 3.8 among them.
"""

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

OUT = Path("/opt/licenses")
COLUMNS = ("manager", "name", "version", "licence", "texts", "source")
# The `apt` argument of an image whose Ubuntu packages come from no dated snapshot (/opt/crboost/UNPINNED says which).
UNPINNED = "unpinned"
# A file that is a licence text, by its name, in a package's metadata folder.
TEXT_NAME = re.compile(r"^(licen[cs]e|copying|copyright|notice|authors|patents|thirdparty|third_party)", re.I)
SPDX_LINE = re.compile(r"^License:\s*(\S.*)$", re.M)


def _rows(out: Path, kind: str, rows: list) -> None:
    records = out / ".records"
    records.mkdir(parents=True, exist_ok=True)
    n = len(list(records.glob(f"{kind}-*.tsv")))
    with open(records / f"{kind}-{n}.tsv", "w", newline="") as f:
        csv.writer(f, delimiter="\t", lineterminator="\n").writerows(rows)


def _copy_texts(files: list, dest: Path, root: Path) -> str:
    """Copy licence files into dest, keeping their paths under root; the folder, relative to /opt/licenses, or ''."""
    copied = False
    for src in files:
        if not src.is_file():
            continue
        try:
            rel = src.relative_to(root)
        except ValueError:
            rel = Path(src.name)
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        copied = True
    return str(dest.relative_to(dest.parents[1])) if copied else ""


def _one_line(text: str, limit: int = 90) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --- conda -----------------------------------------------------------------------------------------------------------


def _recipe_source(info: Path) -> str:
    """The source a conda package was built from, as its recipe names it: the first URL, or a git URL and revision."""
    # conda-build's rendered meta.yaml, rattler-build's rendered recipe (its source: indented under recipe:), and last
    # the unrendered recipe, whose ${{ version }} placeholders are skipped.
    for name in ("recipe/meta.yaml", "recipe/rendered_recipe.yaml", "recipe/recipe.yaml"):
        recipe = info / name
        if not recipe.is_file():
            continue
        text = recipe.read_text(errors="replace")
        start = re.search(r"^\s*source:\s*$", text, re.M)
        if not start:
            continue
        rest = text[start.end() :]
        # url: <u>, or a list of them; git_url (conda-build) or git (rattler-build) with its revision.
        for m in re.finditer(r"(?<![\w-])(git_url|git|url):\s*(?:-\s+)?(\S+)", rest):
            value = m.group(2).strip("'\"")
            if "{{" in value or not value.startswith(("http", "ftp", "git")):
                continue
            if m.group(1) == "url":
                return value
            rev = re.search(r"(?<![\w-])(git_rev|rev|tag):\s*(\S+)", rest)
            return value + (f"@{rev.group(2)}" if rev else "")
    about = info / "about.json"
    if about.is_file():
        data = json.loads(about.read_text())
        return data.get("dev_url") or data.get("home") or ""
    return ""


def conda(root: Path, out: Path) -> None:
    prefixes = [root, *sorted(p for p in (root / "envs").glob("*") if (p / "conda-meta").is_dir())]
    seen, rows = set(), []
    for prefix in prefixes:
        for meta in sorted((prefix / "conda-meta").glob("*.json")):
            d = json.loads(meta.read_text())
            dist = meta.stem
            if dist in seen:
                continue
            seen.add(dist)
            info = root / "pkgs" / dist / "info"
            licence = d.get("license") or ""
            if not licence and (info / "about.json").is_file():
                licence = json.loads((info / "about.json").read_text()).get("license", "")
            texts = sorted(p for p in (info / "licenses").rglob("*") if p.is_file())
            base = info / "licenses"
            if not texts:
                # A package built before conda-forge kept texts in info/licenses: the ones it installed.
                files = [prefix / f for f in d.get("files", [])]
                texts = [p for p in files if "share/licenses/" in str(p) or TEXT_NAME.match(p.name)]
                base = prefix
            dest = out / "conda" / f"{d['name']}-{d['version']}"
            where = _copy_texts(texts, dest, base)
            if not where and not d.get("files"):
                where = "(no files: a metapackage)"
            channel = d.get("channel", "").rstrip("/").rsplit("/", 1)
            channel_name = channel[0].replace("https://conda.anaconda.org/", "") if len(channel) == 2 else ""
            rows.append(
                ("conda", d["name"], d["version"], _one_line(licence), where, _recipe_source(info) or channel_name)
            )
    _rows(out, "conda", rows)
    print(f"licenses.py conda: {len(rows)} packages under {root}")


# --- pip -------------------------------------------------------------------------------------------------------------


def _pip_licence(meta) -> str:
    expr = meta.get("License-Expression")
    if expr:
        return expr
    lic = (meta.get("License") or "").strip()
    if lic and "\n" not in lic and len(lic) < 100 and lic.upper() != "UNKNOWN":
        return lic
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    if classifiers:
        return "; ".join(classifiers)
    return _one_line(lic.splitlines()[0]) if lic else ""


def _pip_source(dist, name: str, version: str) -> str:
    direct = dist.read_text("direct_url.json")
    if direct:
        d = json.loads(direct)
        vcs = d.get("vcs_info")
        if vcs:
            return f"{d['url']}@{vcs.get('commit_id', '')}"
        if d["url"].startswith("file://"):
            return "built from " + d["url"][len("file://") :]  # a part of the image: its folder names the source
        return d["url"]
    return f"pypi:{name}=={version}"


def _conda_owned() -> set:
    """The metadata folders of the Python packages conda installed in this environment (relative to it). A conda
    package built without pip (pyside6) leaves no INSTALLER saying so."""
    owned = set()
    for meta in Path(sys.prefix, "conda-meta").glob("*.json"):
        for f in json.loads(meta.read_text()).get("files", []):
            m = re.match(r"(.+?\.(?:dist|egg)-info)(?:/|$)", f)
            if m:
                owned.add(m.group(1))
    return owned


def pip(out: Path) -> None:
    import importlib.metadata as md

    conda_owned = _conda_owned()
    rows, seen = [], set()
    for dist in md.distributions():
        meta = dist.metadata
        name, version = meta["Name"], dist.version
        if (name.lower(), version) in seen:
            continue
        seen.add((name.lower(), version))
        dist_dir = Path(getattr(dist, "_path", ""))
        try:
            relative = str(dist_dir.relative_to(sys.prefix))
        except ValueError:
            relative = ""
        if (dist.read_text("INSTALLER") or "").strip() == "conda" or relative in conda_owned:
            continue  # a conda package's Python half: its record is conda's
        named = {Path(f).name for f in meta.get_all("License-File") or []}
        texts = []
        if dist_dir.is_dir():
            for p in dist_dir.rglob("*"):
                if p.is_file() and (
                    TEXT_NAME.match(p.name) or p.name in named or "licenses" in p.relative_to(dist_dir).parts
                ):
                    texts.append(p)
        dest = out / "pip" / f"{name}-{version}"
        where = _copy_texts(sorted(texts), dest, dist_dir)
        rows.append(("pip", name, version, _one_line(_pip_licence(meta)), where, _pip_source(dist, name, version)))
    _rows(out, "pip", rows)
    print(f"licenses.py pip: {len(rows)} packages for {sys.executable}")


# --- apt -------------------------------------------------------------------------------------------------------------


def _dep5_licences(text: str) -> str:
    names = []
    for m in SPDX_LINE.finditer(text):
        name = m.group(1).strip()
        if name not in names:
            names.append(name)
    return _one_line(", ".join(names)) if names else ""


def apt(snapshot: str, out: Path) -> None:
    query = subprocess.run(
        [
            "dpkg-query",
            "-W",
            "-f",
            "${db:Status-Abbrev}\t${Package}\t${Version}\t${source:Package}\t${source:Version}\n",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    rows = []
    for line in query.splitlines():
        status, name, version, src, src_version = line.split("\t")
        if not status.startswith("ii"):
            continue
        copyright = Path("/usr/share/doc") / name / "copyright"
        texts = str(copyright.resolve()) if copyright.is_file() else ""
        licence = _dep5_licences(copyright.read_text(errors="replace")) if texts else ""
        rows.append(
            (
                "apt",
                name,
                version,
                licence or ("see " + texts if texts else ""),
                texts,
                f"{src}={src_version}@ubuntu archive, unpinned"
                if snapshot == UNPINNED
                else f"{src}={src_version}@snapshot.ubuntu.com/ubuntu/{snapshot}",
            )
        )
    _rows(out, "apt", rows)
    where = "no dated snapshot (unpinned)" if snapshot == UNPINNED else f"snapshot {snapshot}"
    print(f"licenses.py apt: {len(rows)} packages, sources at {where}")


# --- finish ----------------------------------------------------------------------------------------------------------


def _parts(out: Path) -> list:
    parts = []
    for source in sorted(out.glob("*/SOURCE")):
        fields = dict(line.split(": ", 1) for line in source.read_text().splitlines() if ": " in line)
        folder = source.parent
        texts = [p.name for p in folder.iterdir() if p.name != "SOURCE"]
        if not texts:
            raise SystemExit(f"licenses.py: {folder} holds no licence text")
        parts.append((folder.name, fields))
    return parts


def finish(out: Path) -> None:
    rows = []
    for records in sorted((out / ".records").glob("*.tsv")):
        with open(records, newline="") as f:
            rows += [tuple(r) for r in csv.reader(f, delimiter="\t")]
    parts = _parts(out)
    order = {"apt": 1, "conda": 2, "pip": 3}
    rows = sorted(set(rows), key=lambda r: (order.get(r[0], 9), r[1].lower(), r[2]))
    # A package the recipe fetched itself (a .deb outside the archive) has its texts in the part's folder.
    part_names = {name for name, _ in parts}
    rows = [r if r[4] or r[1].lower() not in part_names else (*r[:4], r[1].lower(), r[5]) for r in rows]
    part_rows = [
        ("part", name, f.get("revision", ""), f.get("licence", ""), name, f.get("source", "")) for name, f in parts
    ]
    with open(out / "packages.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(part_rows + rows)
    shutil.rmtree(out / ".records")

    counts = {}
    for r in rows:
        counts[r[0]] = counts.get(r[0], 0) + 1
    no_text = [f"{r[0]} {r[1]} {r[2]}" for r in rows if not r[4]]
    gpl = sorted(
        {f"{r[1]} {r[2]} ({r[3]})" for r in rows if r[0] != "apt" and re.search(r"\bA?GPL|General Public", r[3])}
    )
    snapshot = next(
        (UNPINNED if r[5].endswith(", unpinned") else r[5].split("/ubuntu/")[-1] for r in rows if r[0] == "apt"), ""
    )
    (out / "README.md").write_text(_readme(parts, counts, no_text, gpl, snapshot))
    print(
        f"licenses.py finish: {len(parts)} parts, {counts}; {len(no_text)} packages without a licence text of their own"
    )
    for line in no_text:
        print("  no licence text:", line)


def _readme(parts: list, counts: dict, no_text: list, gpl: list, snapshot: str) -> str:
    lines = [
        "# The licences in this image",
        "",
        "Every program and package in this image keeps its own licence. The recipe that built the image is in it:",
        "`apptainer inspect --deffile <image>.sif` shows it, with /opt/crboost/build_env.sh and the locks in",
        "/opt/locks beside it. It comes from https://github.com/Klumpe-lab/cryoboost-recipes (images/).",
        "",
        "## What the recipe builds or downloads itself",
        "",
    ]
    if parts:
        lines += ["| Part | Licence | Source | Commit or version |", "|---|---|---|---|"]
        for name, f in parts:
            lines.append(f"| {name} | {f.get('licence', '')} | {f.get('source', '')} | {f.get('revision', '')} |")
        lines += ["", "Each has a folder here with its licence texts and a SOURCE file naming where its source is.", ""]
    else:
        lines += ["Nothing: everything in this image comes from apt, conda or pip.", ""]
    changed = [(name, f["changes"]) for name, f in parts if f.get("changes")]
    if changed:
        lines += ["What the recipe changed in them (its %post shows the edits):", ""]
        lines += [f"- {name}: {what}" for name, what in changed] + [""]
    lines += [
        "## Packages",
        "",
        f"`packages.tsv` lists every package ({', '.join(f'{n} {k}' for k, n in counts.items())}): its version, its",
        "licence as the package declares it, where its licence texts are, and where its source is.",
        "",
        *(
            [
                "- Ubuntu 24.04 packages, installed from Ubuntu's archive as it was on the day the image was built,",
                "  not from a dated snapshot (/opt/crboost/UNPINNED says the day and the mirror): the texts in",
                "  /usr/share/doc/<package>/copyright. The source: `apt-get source <package>=<version>` from",
                "  https://snapshot.ubuntu.com/ubuntu/ at that day.",
            ]
            if snapshot == UNPINNED
            else [
                f"- Ubuntu 24.04 packages, installed from Ubuntu's archive as it was at {snapshot}: the texts in",
                "  /usr/share/doc/<package>/copyright. The source: `apt-get source <package>=<version>` from",
                f"  https://snapshot.ubuntu.com/ubuntu/{snapshot}.",
            ]
        ),
        "- conda packages (conda-forge, and the channels packages.tsv names): the texts in conda/<name>-<version>/,",
        "  the source at the URL the package's recipe names.",
        "- pip packages: the texts in pip/<name>-<version>/, the source on PyPI at that version, or at the git",
        "  commit named.",
        "",
        "## NVIDIA's libraries",
        "",
        "The CUDA libraries in this image come unmodified from conda-forge, from NVIDIA's own pip packages or from",
        "NVIDIA's CUDA toolkit, under NVIDIA's licence for them (the texts are with each package). They are for use",
        "with NVIDIA GPUs. The image holds no CUDA compiler, profiler or debugger; the one compiler part in it is the",
        "ptxas that Triton carries inside its own package, which torch.compile needs.",
        "",
        "## GPL source",
        "",
        "The source of every GPL program in this image is at the place packages.tsv names, at the commit or version",
        "named. If one is no longer there, open an issue at https://github.com/Klumpe-lab/cryoboost-recipes and we",
        "send it, for three years after this image was published.",
        "",
    ]
    if gpl:
        lines += [
            "The conda and pip packages that declare a GPL licence (Ubuntu's say theirs in their copyright files):",
            "",
        ]
        lines += [f"- {g}" for g in gpl] + [""]
    if no_text:
        lines += (
            [
                "## Packages that ship no licence text of their own",
                "",
                "Their licence is the one packages.tsv names. The standard texts of the common licences (GPL, LGPL,",
                "Apache, BSD and others) are in /usr/share/common-licenses.",
                "",
            ]
            + [f"- {n}" for n in no_text]
            + [""]
        )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=OUT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("conda").add_argument("root", type=Path)
    sub.add_parser("pip")
    sub.add_parser("apt").add_argument("snapshot")
    sub.add_parser("finish")
    args = ap.parse_args()
    if args.cmd == "conda":
        conda(args.root, args.out)
    elif args.cmd == "pip":
        pip(args.out)
    elif args.cmd == "apt":
        apt(args.snapshot, args.out)
    else:
        finish(args.out)


if __name__ == "__main__":
    main()
