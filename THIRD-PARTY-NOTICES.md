# Third-party notices
None of the parts below are in this repository or in its zip file. Setup downloads them from their authors, each under its own license. Most packages bring their full license texts: after setup they are in the data folder, in `runtime\venv\Lib\site-packages`, mostly in the `.dist-info` folders. For the other parts see the source.

## Models
| Component | Version (commit) | License | Source |
| --- | --- | --- | --- |
| VoxCPM2 | 7936080b41163874f38610f46f438e2c0757f9fd | Apache-2.0 | https://huggingface.co/openbmb/VoxCPM2 |
| AudioSeal | 3c19eba53390776cf2cc9ed5f6c9ac67ce72ecba | MIT | https://huggingface.co/facebook/audioseal |

VoxCPM2 also made the twelve samples in the `voices` folder.

## Tools
| Component | Version | License | Source |
| --- | --- | --- | --- |
| uv | 0.14.0 | Apache-2.0 OR MIT | https://github.com/astral-sh/uv |
| Python, from python-build-standalone | 3.12.16 | PSF-2.0, with parts under other licenses | https://github.com/astral-sh/python-build-standalone |
| distlib launcher, comes with Python in pip; `cueline-voice.exe` is made from it | as in that Python | PSF-2.0 | https://github.com/pypa/distlib |

## Python packages
| Component | Version | License | Source |
| --- | --- | --- | --- |
| annotated-doc | 0.0.7 | MIT | https://github.com/fastapi/annotated-doc |
| annotated-types | 0.8.0 | MIT | https://github.com/annotated-types/annotated-types |
| anyio | 4.16.0 | MIT | https://github.com/agronholm/anyio |
| audioseal | 0.2.1 | MIT | https://github.com/facebookresearch/audioseal |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| click | 8.5.1 | BSD-3-Clause | https://github.com/pallets/click/ |
| colorama | 0.4.6 | BSD-3-Clause | https://github.com/tartley/colorama |
| einops | 0.8.2 | MIT | https://github.com/arogozhnikov/einops |
| filelock | 4.7.0 | MIT | https://github.com/tox-dev/filelock |
| fsspec | 2026.9.0 | BSD-3-Clause | https://github.com/fsspec/filesystem_spec |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| hf-xet | 1.8.2 | Apache-2.0 | https://github.com/huggingface/xet-core |
| httpcore2 | 2.18.2 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| httpx2 | 2.18.2 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| huggingface-hub | 2.8.0 | Apache-2.0 | https://github.com/huggingface/huggingface_hub |
| idna | 3.22 | BSD-3-Clause | https://github.com/kjd/idna |
| jinja2 | 3.1.6 | BSD-3-Clause | https://github.com/pallets/jinja/ |
| kernels | 0.19.3 | Apache-2.0 | https://github.com/huggingface/kernels |
| markdown-it-py | 4.4.0 | MIT | https://github.com/executablebooks/markdown-it-py |
| markupsafe | 3.0.4 | BSD-3-Clause | https://github.com/pallets/markupsafe/ |
| mdurl | 0.1.2 | MIT | https://github.com/executablebooks/mdurl |
| mpmath | 1.3.0 | BSD-3-Clause | https://mpmath.org/ |
| networkx | 3.7 | BSD-3-Clause | https://networkx.org/ |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://numpy.org |
| omegaconf | 2.4.0 | BSD-3-Clause | https://github.com/hydra-ecosystem/omegaconf |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pycparser | 3.12 | BSD-3-Clause | https://github.com/eliben/pycparser |
| pydantic | 2.14.4 | MIT | https://github.com/pydantic/pydantic |
| pydantic-core | 2.50.5 | MIT | https://github.com/pydantic/pydantic |
| pygments | 2.21.0 | BSD-2-Clause | https://pygments.org |
| pyyaml | 6.0.5 | MIT | https://pyyaml.org/ |
| regex | 2026.12.19 | Apache-2.0 AND CNRI-Python | https://github.com/mrabarnett/mrab-regex |
| rich | 15.0.0 | MIT | https://github.com/Textualize/rich |
| safetensors | 0.8.0 | Apache-2.0 | https://github.com/huggingface/safetensors |
| setuptools | 84.2.1 | MIT | https://github.com/pypa/setuptools |
| shellingham | 1.5.4 | ISC | https://github.com/sarugaku/shellingham |
| soundfile | 0.14.0 | BSD-3-Clause; contains libsndfile, LAME and mpg123 (LGPL) | https://github.com/bastibe/python-soundfile |
| soxr | 1.2.0 | LGPL-2.1-or-later | https://github.com/dofuuz/python-soxr |
| sympy | 1.14.0 | BSD-3-Clause | https://sympy.org |
| tokenizers | 0.23.3 | Apache-2.0 | https://github.com/huggingface/tokenizers |
| tomlkit | 0.15.3 | MIT | https://github.com/python-poetry/tomlkit |
| torch | 2.15.0+cu132 | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND ISC AND MIT AND Zlib; contains NVIDIA libraries under the [CUDA EULA](https://docs.nvidia.com/cuda/eula/index.html) and the [cuDNN license](https://docs.nvidia.com/cudnn/reference/eula) | https://pytorch.org |
| tqdm | 4.70.2 | MPL-2.0 AND MIT | https://tqdm.github.io |
| transformers | 5.27.1 | Apache-2.0 | https://github.com/huggingface/transformers |
| truststore | 0.10.5 | MIT | https://github.com/sethmlarson/truststore |
| typer | 0.29.5 | MIT | https://github.com/fastapi/typer |
| typing-extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| typing-inspection | 0.4.5 | MIT | https://github.com/pydantic/typing-inspection |
| voxcpm | 2.0.3 | Apache-2.0 | https://github.com/OpenBMB/VoxCPM |
