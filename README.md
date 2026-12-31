# Recipes for CryoBoost's tool images

CryoBoost Server is a web interface for cryo-electron tomography on a SLURM cluster. It runs each program in a
container image, and this repository holds the [Apptainer](https://apptainer.org) recipes for those images. An image
doesn't need CryoBoost: you can build the one you want and use it by itself.

| What is in the image | Recipe in `images/` | Size |
|---|---|---|
| RELION 5.0.1 with its Python tools | `relion-5.0.1-b16a35b_torch-2.8.0_cuda12.9_ubuntu24.04` | 6.7 GB |
| RELION-5 Neon 5.1.1, a faster fork of RELION 5.1.1, with one change that waits upstream and the same Python tools | `relion-neon-5.1.1-0155e8d_torch-2.8.0_cuda12.9_ubuntu24.04` | 8.4 GB |
| RELION-5 Neon 5.1.1 as released | `relion-neon-5.1.1-01fc770_torch-2.8.0_cuda12.9_ubuntu24.04` | 8.4 GB |
| WarpTools and M 2.0.0dev41 with one correction that Warp made after that release, AreTomo2 1.0.0 | `warp-2.0.0dev41-f8e8876_aretomo2-1.0.0_torch-2.13_cuda12.9_ubuntu24.04` | 7.0 GB |
| WarpTools and M 2.0.0dev41 as released, AreTomo2 1.0.0 | `warp-2.0.0dev41_aretomo2-1.0.0_torch-2.13_cuda12.9_ubuntu24.04` | 7.0 GB |
| pytom-match-pick 0.14.1 with five changes that wait upstream | `pytom-match-pick-0.14.1-012b0ce-5776863-52a3f3a_cupy-13.6.0_cuda12.9_ubuntu24.04` | 2.3 GB |
| pytom-match-pick 0.14.0 as released | `pytom-match-pick-0.14.0_cupy-13.6.0_cuda12.9_ubuntu24.04` | 2.3 GB |
| miss-alignment 0.3.0 | `miss_alignment-0.3.0_torch-2.8.0_cuda12.9_ubuntu24.04` | 4.3 GB |
| miss-alignment 0.2.0 | `miss_alignment-0.2.0_torch-2.8.0_cuda12.9_ubuntu24.04` | 4.5 GB |
| IsoNet2 | `isonet2-a266ff4_torch-2.8.0_cuda12.9_ubuntu24.04` | 5.5 GB |
| cryoCARE 0.3.0 | `cryocare-0.3.0_tensorflow-2.4_cuda11.0_ubuntu24.04` | 2.5 GB |
| easymode 1.2.5 with Ais and Pom | `easymode-1.2.5_tensorflow-2.11_cuda11.2_ubuntu24.04` | 3.0 GB |
| napari 0.10.0 with VirtualGL and a VNC server | `napari-0.10.0_pyqt6_virtualgl-3.1.4_ubuntu24.04` | 0.5 GB |
| PyTorch for CryoBoost's tilt filter | `tilt_filter-torch-2.8.0_cuda12.8_ubuntu24.04` | 4.1 GB |

## Build an image

You need a Linux machine with an x86_64 processor, Apptainer and an internet connection. You don't need to be root. We
build with Apptainer 1.5.

```sh
git clone https://github.com/Klumpe-lab/cryoboost-recipes.git
cd cryoboost-recipes
images/build.sh relion-5.0.1-b16a35b_torch-2.8.0_cuda12.9_ubuntu24.04 ~/containers
```

This makes one file, `~/containers/relion-5.0.1-b16a35b_torch-2.8.0_cuda12.9_ubuntu24.04.sif`. On 16 processor cores
pytom takes one to four minutes, and RELION and Warp take 6 to 15, depending on your connection. RELION needs the most
room while it builds, about 40 GB.

On a cluster the build belongs in a job. [images/README.md](images/README.md) shows one. It also says what to do when
your network inspects encrypted traffic, or when Ubuntu's servers can't be reached.

## Use it

```sh
apptainer exec --nv ~/containers/relion-5.0.1-b16a35b_torch-2.8.0_cuda12.9_ubuntu24.04.sif relion_refine --version
```

`--nv` brings the machine's NVIDIA driver into the image. The driver has to support CUDA 12. `apptainer run-help
<image>.sif` says how each program starts.

Which cards an image serves depends on the program:

- RELION and AreTomo2 are compiled for every generation from Maxwell to Blackwell.
- RELION-5 Neon is compiled for every generation from Turing to Blackwell.
- Warp and M start at Pascal, but they don't run on the P100.
- pytom-match-pick compiles its kernels for the card that it finds.
- IsoNet2, miss-alignment, the tilt filter and RELION's Python tools use PyTorch 2.8, which starts at Volta.
- cryoCARE and easymode use older versions of TensorFlow, with code for cards up to Turing. On a newer card the driver
  compiles that code at the first use, which can take a quarter of an hour. Set `CUDA_CACHE_PATH` to a folder that
  stays, and it happens once. On Blackwell cards cryoCARE can't train.

## Licences

Every program keeps its own licence. Each image carries the licences of everything in it in `/opt/licenses`, with the
place and the version of each source, and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) lists the main parts of
each image. ChimeraX has no recipe here, because its licence doesn't allow us to pass an image on.

The recipes, scripts and texts in this repository are ours. They are under the [Apache License 2.0](LICENSE), copyright
of the CryoBoost contributors.

## If something doesn't work

Open an issue with the last part of the build's output and the output of `apptainer --version`. If you want to change a
recipe, [images/README.md](images/README.md) explains how they are made and which rules they follow.
