# How the image recipes work

Every image has a recipe, `<name>.def`, and beside it the locks that pin its packages: `<name>.conda.lock` and
`<name>.pip.lock`. `build.sh` turns a recipe into an image. Names that start with `crboost` or `CRBOOST` belong to
CryoBoost Server, which reads the labels.

## Building

```sh
images/build.sh <name> <folder>
```

This makes `<folder>/<name>.sif`. It never overwrites an image, because a running job may have the old one open.

On a cluster, build in a job on a processor node. Where `sbatch` doesn't pass your environment on, the settings go
inside the command:

```sh
sbatch -c 16 --mem=160G -t 3:00:00 -o build_%j.log --wrap \
  'APPTAINER_TMPDIR=/dev/shm/build-$SLURM_JOB_ID images/build.sh <name> <folder>'
```

These environment variables change how it builds:

| Variable | What it does |
|---|---|
| `APPTAINER_TMPDIR` | The folder where the build unpacks. Don't use a parallel filesystem such as BeeGFS or Lustre, where apt fails now and then. A folder under `/dev/shm` counts against the job's memory, RELION's with about 40 GB, and `build.sh` removes it at the end |
| `CRBOOST_BUILD_CA` | The file of certificates (PEM) that every download is checked against. Without it, `build.sh` takes the machine's own. If your network inspects encrypted traffic, name the file that holds your proxy's certificate. The build only borrows it: no image keeps it |
| `CRBOOST_APT_MIRROR` | Another copy of Ubuntu's archive to take the packages from, for example `http://de.archive.ubuntu.com/ubuntu`. You get the same image, because apt checks every file against a signed list. That's also why plain `http` is safe here |
| `CRBOOST_SNAPSHOT_HOST` | Another server that offers Ubuntu's dated snapshots |
| `CRBOOST_NO_SNAPSHOT=1` | Takes today's Ubuntu packages, not those of the recipe's date. Nobody can build the same image again later, and the image says so in `/opt/crboost/UNPINNED` and in its label `crboost.unpinned`. Use it only when the snapshot server can't be reached at all |

`build.sh` first checks whether Ubuntu's servers answer. If one doesn't, it says so and builds anyway: apt tries again
for about 45 minutes, which is longer than most of their outages.

**Without root**, `build.sh` calls Apptainer with `--fakeroot --ignore-fakeroot-command`. Many clusters give their users
no range of user numbers (`/etc/subuid`). Apptainer would then bring the machine's own `fakeroot` program into the
image, and that fails with "GLIBC_2.38 not found" when the machine is newer than the image. With these two options only
root exists during the build, and `apt_install` in `build_env.sh` makes apt work under that condition. A machine that
allows no user namespaces at all can't build without root.

## The rules

`python3 images/check.py` checks them. It takes a second, and GitHub runs it on every change.

- **One base.** Every image ends on `ubuntu:24.04`, pinned by its digest. RELION and AreTomo2 are compiled in a stage of
  their own on NVIDIA's CUDA development image, and only the finished programs move on. They are compiled with GCC 12,
  because the headers of CUDA 12.9 fail with Ubuntu 24.04's GCC 13.
- **Everything is pinned.** Base images by digest, downloads by sha256, git sources by commit, conda packages by md5,
  and pip packages by version, with sha256 wherever PyPI has every file. Ubuntu's packages come from its archive as it
  was on the date in `build_env.sh` (`APT_SNAPSHOT`). A pin moves on purpose, never by a rebuild.
- **Checks at the end of the build.** Versions, imports, missing libraries, and the card generations that are compiled
  in. They stand in `%post`, because a failing `%test` doesn't stop an Apptainer build.
- **The licences go into the image.** `licenses.py` collects the licence texts and sources of every apt, conda and pip
  package in `/opt/licenses`. A recipe records with `record_part` what it builds or downloads itself, and it ends with
  `licenses_finish`. That step also fails if the image holds NVIDIA's compiler, profilers or debugger, because NVIDIA's
  licence keeps those for internal use. The one exception is the `ptxas` that PyTorch's Triton package carries.
- **Never** a certificate check turned off, a "latest" download, Anaconda's channels, `wget`, or apt outside
  `apt_install`.
- **Names** are `<tool>-<version>_<key libraries>_ubuntu24.04`. A new version of the tool or of a key library gets a new
  name. A rebuild that changes neither keeps the name.

`build_env.sh` holds the helpers that every recipe uses, such as `apt_install`, `fetch` and `install_miniforge`. It stays
in the image as `/opt/crboost/build_env.sh`, and `apptainer inspect --deffile <image>.sif` shows the recipe, so an image
always says how it was made.

## Changing a recipe

1. Copy the def and its locks to a new name, and change what you need.
2. If the packages change, write new locks from an image that has them. This only reads the image:

   ```sh
   python3 images/export_locks.py <image.sif> <environment in the image> images/<name> --pypi-hashes
   ```

   Add `--no-conda` for an environment that isn't conda's.
3. Add the image to the table in the main README, and its parts to `THIRD_PARTY_LICENSES.md`.
4. Run `python3 images/check.py`, then build the image.
5. Run the same input through the old image and the new one, on a card if the program uses one, and compare the results.
   A build that passes shows that the programs start. It doesn't show that they still compute the same.

On GitHub, a push to `main` or a pull request builds the recipes that it changed, on GitHub's own machines and without
root. By hand, name the images to build, or none for all of them:

```sh
gh workflow run images.yml -f images="relion pytom-match-pick-0.14.1"
```
