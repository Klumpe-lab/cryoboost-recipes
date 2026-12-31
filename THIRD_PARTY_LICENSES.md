# What the container images contain, and under which licences

Every image is built from a recipe in `images/`. Each program and package in an image keeps its own licence, and the
image carries those licences in `/opt/licenses`:

- `README.md`: the parts below, with where their source is and what the recipe changed in them;
- `packages.tsv`: every package in the image (apt, conda, pip) with its version, its licence as the package declares
  it, where its licence texts are, and where its source is;
- a folder for each part the recipe builds or downloads itself, holding its licence texts and a `SOURCE` file that
  names its source and the commit or version it was built from;
- `conda/` and `pip/`: the licence texts that came with each conda and pip package. Ubuntu's packages keep theirs in
  `/usr/share/doc/<package>/copyright`.

`apptainer exec <image>.sif cat /opt/licenses/README.md` shows them; `apptainer inspect --deffile <image>.sif` shows
the recipe that built the image. The recipe's helpers and locks are in the image at `/opt/crboost/` and `/opt/locks/`.

## What every image follows

- **GPL programs**: the recipe names each one's source and the commit or version it was built from, both in the image
  and in the tables below. If a source named here is no longer available, open an issue at
  https://github.com/Klumpe-lab/cryoboost-recipes and we provide it, for three years after the image was published.
- **NVIDIA's libraries**: an image holds NVIDIA's CUDA libraries unmodified. They come from conda-forge, from
  NVIDIA's pip packages, or (the cuFFT of RELION and RELION-5 Neon, and Neon's CUDA runtime and cuBLAS) from the CUDA
  toolkit, and they are used under NVIDIA's licence for them, with NVIDIA GPUs. An image holds no CUDA compiler,
  profiler or debugger, because NVIDIA's licence keeps those for internal use. The one exception is the ptxas that
  Triton carries inside its own package, which torch.compile needs. The build fails if it finds any other.
- **conda packages** come from conda-forge through Miniforge, never from Anaconda's channels. Warp's environment
  also takes Warp from its own channel and CUDA runtime libraries from NVIDIA's.
- **Ubuntu 24.04 packages** come from Ubuntu's archive as it was on the date that `APT_SNAPSHOT` in `build_env.sh`
  names. Their source is `apt-get source <package>=<version>` from https://snapshot.ubuntu.com at that date.
- **ChimeraX** has no recipe here, because UCSF's licence does not allow it to be redistributed.

## The images

### relion: `relion-5.0.1-b16a35b_torch-2.8.0_cuda12.9_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| RELION | GPL-2.0-or-later | https://github.com/3dem/relion | b16a35b0038336e6631b7a97b922f8c629b0b6f7 |
| FLTK, which RELION's build downloads | LGPL-2.0 with the FLTK exceptions | https://www.fltk.org/pub/fltk/1.3.5/fltk-1.3.5-source.tar.gz | 1.3.5 |
| cuFFT, copied from CUDA 12.9.1 | NVIDIA's CUDA licence | the CUDA toolkit | 11.4.1.4 |
| Qt, which PyQt5 loads | LGPL-3.0 | https://download.qt.io/archive/qt/5.15/5.15.19/single/ | 5.15.19 |

RELION's Python tools come from pip, at these commits: topaz (GPL-3.0,
https://github.com/3dem/topaz at c8dd487cbf9d27139d0d430068033fb90dd9a393), the class ranker (GPL-3.0,
https://github.com/3dem/relion-classranker at 352adf8b690ba56e9f4073cfee41c8fcad3dfb81), Blush (MIT), DynaMight
(BSD-3-Clause) and ModelAngelo (MIT). PyQt5 5.15.9 is GPL-3.0, and its source is on PyPI. PyTorch is BSD-3-Clause,
with NVIDIA's CUDA libraries from pip.

### relion_neon: `relion-neon-5.1.1-01fc770_torch-2.8.0_cuda12.9_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| RELION-5 Neon | GPL-2.0-or-later | https://github.com/LabBMH/relion-5-neon | 01fc770f984dda4ee51d57dc912728ed1b71edbf (5.1.1) |
| The CUDA runtime (cudart), copied from CUDA 12.9.1 | NVIDIA's CUDA licence | the CUDA toolkit | 12.9.79 |
| cuFFT, copied from CUDA 12.9.1 | NVIDIA's CUDA licence | the CUDA toolkit | 11.4.1.4 |
| cuBLAS, copied from CUDA 12.9.1 | NVIDIA's CUDA licence | the CUDA toolkit | 12.9.1.4 |
| Qt, which PyQt5 loads | LGPL-3.0 | https://download.qt.io/archive/qt/5.15/5.15.19/single/ | 5.15.19 |

Neon is a fork of RELION 5.1.1 and holds work of other projects under the same licence. Its own list of them,
ATTRIBUTION.md, is in the image beside its licence. The Python tools are those of the RELION image above, at the same
commits.

### relion_neon: `relion-neon-5.1.1-0155e8d_torch-2.8.0_cuda12.9_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| RELION-5 Neon | GPL-2.0-or-later | https://github.com/LabBMH/relion-5-neon | 0155e8d2084175caeb40cdef011e1530611ca201 (5.1.1 with pull request 9) |

Neon 5.1.1 (01fc770f984dda4ee51d57dc912728ed1b71edbf) with one change that waits there as pull request 9; the recipe
says what it does. The same commit is on https://github.com/rtviii/relion-5-neon. The rest of the image is that of the
one above.

### warp_aretomo: `warp-2.0.0dev41-f8e8876_aretomo2-1.0.0_torch-2.13_cuda12.9_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| Warp (WarpTools, M) | GPL-3.0-only | https://github.com/warpem/warp | 9984e1ec1b825d5c9f87c6a104239ad63f0cae4e (v2.0.0dev41), its FFTW header corrected as in f8e8876cda4638067f7454b2013f6cfc729f5f06 |
| AreTomo2 | BSD-3-Clause | https://github.com/czimaginginstitute/AreTomo2 | f7d1d44c6cb68756be4776b4c3a79a02f491e278 (v1.0.0) |

The environment is conda-forge's PyTorch 2.13 with Intel's MKL (Intel Simplified Software License) and CUDA 12.9
runtime libraries. Warp's native library is compiled here; the change to its source is
`/opt/licenses/warp/fftw-header.patch` in the image. The compilers stay out of it.

### warp_aretomo: `warp-2.0.0dev41_aretomo2-1.0.0_torch-2.13_cuda12.9_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| Warp (WarpTools, M) | GPL-3.0-only | https://github.com/warpem/warp | 9984e1ec1b825d5c9f87c6a104239ad63f0cae4e (v2.0.0dev41) |
| AreTomo2 | BSD-3-Clause | https://github.com/czimaginginstitute/AreTomo2 | f7d1d44c6cb68756be4776b4c3a79a02f491e278 (v1.0.0) |

The environment is conda-forge's PyTorch 2.13 with Intel's MKL (Intel Simplified Software License) and CUDA 12.9
runtime libraries.

### isonet: `isonet2-a266ff4_torch-2.8.0_cuda12.9_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| IsoNet2 | GPL-3.0 | https://github.com/IsoNet-cryoET/IsoNet2 | a266ff498aeeb614d6a262829b30b3f1700cdf5b |

### pytom: `pytom-match-pick-0.14.0_cupy-13.6.0_cuda12.9_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| pytom-match-pick | GPL-2.0 | https://github.com/SBC-Utrecht/pytom-match-pick | 86ee8edd17258718d26f4240c60b7ce6cf80c523 (0.14.0) |

cupy (MIT) compiles pytom's kernels at run time with NVIDIA's NVRTC and CUDA headers from conda-forge, which NVIDIA's
licence lets an application carry for that purpose.

### pytom: `pytom-match-pick-0.14.1-012b0ce-5776863-52a3f3a_cupy-13.6.0_cuda12.9_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| pytom-match-pick | GPL-2.0 | https://github.com/rtviii/pytom-match-pick | 012b0cec11ca1e1ccfafd8ee10aef5c685cbc5fa with 57768638ca042abd60e1be0b327002b72c9a5ed2, f414b07b1f32dd421837776cdbc239fb44937dfb and 52a3f3a8d9037c8abdcb5bacca500c0cf03fda5b applied |

Upstream 0.14.1 (https://github.com/SBC-Utrecht/pytom-match-pick, a0b1e4b8ff199c47c88d1c23dafd25f8da30b74f) with five
changes that wait there as pull requests 385, 386, 387, 388 and 391; the recipe says what each one does. The source as
built is in the image at `/opt/src/pytom-match-pick`, and the three applied commits are in
`/opt/licenses/pytom-match-pick` as patches beside the licence. The rest of the environment is the 0.14.0 image's.

### easymode: `easymode-1.2.5_tensorflow-2.11_cuda11.2_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| easymode | GPL-3.0-or-later | https://github.com/mgflast/easymode | 544572cfc071869113eb0567ef607791946a81c1 (v1.2.5) |
| Ais | GPL-3.0 | https://github.com/mgflast/Ais | 7ff72a330830033f2f6da7ba1d0b7b20c05fa1f4 (v1.2.38) |
| Pom | GPL-3.0 | https://github.com/mgflast/Pom | 885d27284426dda5875d058d8487265d8d462cfc (v1.2.1) |

The recipe changes one file in easymode and one in Ais, so that their settings and models live in a folder the
image is given (`EASYMODE_CACHE_DIR`, `AIS_CONFIG_DIR`). Each changed file starts with a line that says so. The
image holds no model weights. TensorFlow is Apache-2.0, and CUDA 11.2 and cuDNN 8 come from conda-forge.

### cryocare: `cryocare-0.3.0_tensorflow-2.4_cuda11.0_ubuntu24.04`

cryoCARE 0.3.0 (BSD-3-Clause) and TensorFlow 2.4 (Apache-2.0) from PyPI, with CUDA 11.0 and cuDNN 8 from
conda-forge. Nothing in this image is built or downloaded outside its package managers.

### miss_alignment: `miss_alignment-0.3.0_torch-2.8.0_cuda12.9_ubuntu24.04`

miss-alignment 0.3.0 (BSD-3-Clause), torch-projectors 0.13.1 (MIT) and warpylib 1.3.0 (MIT), with PyTorch 2.8.0
and NVIDIA's CUDA libraries from pip. Nothing in this image is built or downloaded outside its package managers.

### miss_alignment: `miss_alignment-0.2.0_torch-2.8.0_cuda12.9_ubuntu24.04`

miss-alignment 0.2.0 (BSD-3-Clause), torch-projectors 0.12.0 (MIT) and warpylib 1.0.1 (MIT), with PyTorch 2.8.0
and NVIDIA's CUDA libraries from pip. Nothing in this image is built or downloaded outside its package managers.

### tilt_filter: `tilt_filter-torch-2.8.0_cuda12.8_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| Python | PSF-2.0, and its built-in libraries (OpenSSL 3: Apache-2.0) under their own | https://github.com/astral-sh/python-build-standalone | 3.11.18 (release 20261026) |

PyTorch 2.8.0 and torchvision (BSD-3-Clause), with NVIDIA's CUDA libraries from pip. CryoBoost Server's tilt filter
runs in this image and is not part of it.

### napari: `napari-0.10.0_pyqt6_virtualgl-3.1.4_ubuntu24.04`

| Part | Licence | Source | Commit or version |
|---|---|---|---|
| PyQt6 | GPL-3.0-only | https://pypi.org/project/PyQt6/6.12.1/#files | 6.12.1 |
| Qt, which PyQt6 loads | LGPL-3.0 | https://download.qt.io/archive/qt/6.12/6.12.0/single/ | 6.12.0 |
| VirtualGL | wxWindows Library Licence 3.1 | https://github.com/VirtualGL/virtualgl | c041878557cb6572b8059d6319f37f212d0af0d6 (3.1.4) |
| Python | PSF-2.0, and its built-in libraries (OpenSSL 3: Apache-2.0) under their own | https://github.com/astral-sh/python-build-standalone | 3.12.3 (release 20240415) |

napari 0.10.0 is BSD-3-Clause. TigerVNC (GPL-2.0) and fluxbox (MIT) come from Ubuntu.
