# License and redistribution audit

This inventory supports engineering selection. Obtain jurisdiction-specific review before shipping codecs or model weights commercially.

| Component | Current finding | Distribution action |
|---|---|---|
| PyAV, NumPy, Pillow | PyAV reports BSD-3-Clause. NumPy additionally reports 0BSD, MIT, Zlib and CC0-1.0. Pillow's pinned wheel reports MIT-CMU. Decode and fixture encode use the libraries in the installed PyAV wheel. | Preserve notices, inspect the exact wheel and bundled FFmpeg libraries and enumerate transitive dependencies. [PyAV](https://github.com/PyAV-Org/PyAV/blob/main/LICENSE.txt) · [NumPy](https://numpy.org/doc/stable/license.html) · [Pillow](https://pillow.readthedocs.io/en/stable/about.html#license) |
| PyTorch | BSD-style upstream license with separately licensed bundled code and libraries. | Inspect wheel third-party notices. Audit AMD and NVIDIA runtime terms independently before distributing any vendor components. [PyTorch](https://github.com/pytorch/pytorch/blob/main/LICENSE) |
| Transformers, Hugging Face Hub, Safetensors | Apache-2.0 upstream. Dependencies include Rust-backed tokenizers and download helpers. | Include required license and NOTICE material, and register packaged dependencies by exact version. [Transformers](https://github.com/huggingface/transformers/blob/main/LICENSE) · [Hub](https://github.com/huggingface/huggingface_hub/blob/main/LICENSE) · [Safetensors](https://github.com/huggingface/safetensors/blob/main/LICENSE) |
| CLIP weights and alternatives | The selected artifact is pinned and downloaded separately. See the model table for upstream declared weight and code licenses. Conversion and dataset provenance require individual review. | Retain upstream notices and distribution records per model. Prefer verified safe tensor assets in production. No model weights in Git or in the Stage 0 source distribution. |
| Tauri, React, TypeScript and native inference | Proposed only. Tauri is MIT/Apache-2.0, React MIT, TypeScript Apache-2.0, ONNX Runtime MIT and llama.cpp MIT upstream. | Audit locked ecosystem dependencies, bundled Windows redistributables and notices at packaging. [Tauri](https://github.com/tauri-apps/tauri) · [React](https://github.com/facebook/react) · [TypeScript](https://github.com/microsoft/TypeScript) · [ORT](https://github.com/microsoft/onnxruntime) · [llama.cpp](https://github.com/ggml-org/llama.cpp) |
| Fixture | Original programmatically drawn shapes and written annotations, with no external footage or audio. | Regenerate locally. Preserve author and source permission records when adding real footage. |

For a proprietary installer, evaluate a verified LGPL FFmpeg build without GPL or nonfree flags or GPL-linked encoders such as x264. Prefer a replaceable subprocess or dynamically linked libraries with a packaging design that allows replacement and debugging of modifications under applicable license terms. Record exact source revision, patches, build config and dependency licenses. Provide corresponding source and required license texts and notices using a compliant distribution method. Review installer and EULA terms alongside the FFmpeg obligations. The research wheel's x264 availability is evidence to inspect its build, and the wheel is unaudited for redistribution. [FFmpeg legal checklist](https://ffmpeg.org/legal.html)

Patent exposure is separate from copyright licensing. Review decoding and encoding, device and distribution territories, and H.264, HEVC, AAC, MPEG-4 and other offered codecs before committing to shipping profiles. Remux can preserve an existing stream but has its own product and distribution considerations. Prefer OS APIs or externally installed tooling where they meet quality and legal requirements after review. A codec's availability on Windows is insufficient evidence of coverage for this application. [FFmpeg legal considerations](https://ffmpeg.org/legal.html)

Before packaging, generate an SBOM from the actual wheel, runtime, browser and installer manifests. Archive exact package hashes, license texts, obligations, notices, and corresponding source locations. Stage 0 distributes source code only in a private repository.

The installed Python package metadata identifies the remaining pinned dependencies as follows. These declarations cover the package metadata inventory. Binary-level corroboration remains part of the installer audit.

- MIT or MIT-labeled packages include annotated-doc, annotated-types, anyio, filelock, h11, markdown-it-py, mdurl, pydantic, pydantic-core, PyYAML, rich, truststore, typer and typing-inspection.
- BSD variants cover click, colorama, fsspec, httpcore2, httpx2, idna and Pygments. Confirm colorama's BSD variant from its license text when generating notices.
- Apache-2.0 or Apache-labeled packages include hf-xet and tokenizers. Packaging offers Apache-2.0 or BSD-2-Clause. Regex reports Apache-2.0 and CNRI-Python.
- Shellingham reports ISC, typing-extensions reports PSF-2.0, and tqdm reports MPL-2.0 and MIT. Review tqdm's file-level obligations if distributing it.
- The CPU PyTorch environment also pins BSD-family Jinja2, MarkupSafe, mpmath, NetworkX and SymPy, and MIT-licensed setuptools.

The research media path exercised MPEG-4 Part 2 and H.264 decode and encode. The H.264 fixture uses x264 in the research wheel. Neither codec configuration has been cleared for an installer.

## Stage 1 additions

Stage 1 adds SQLite from the Python standard library, NumPy audio DSP, and code from this repository. SQLite is public domain. The audio path adds no pretrained checkpoint or runtime distribution. The reference HIP environment pins AMD PyTorch and torchvision wheels. Installed Torch metadata lists multiple third-party licenses, including BSD, MIT, Apache-2.0, Zlib, ISC and BSL. Several ROCm component wheels do not declare a license expression in package metadata. Treat each actual driver, redistributable library and kernel wheel separately. [SQLite copyright](https://sqlite.org/copyright.html) · [AMD deployment guidance](https://rocm.docs.amd.com/projects/install-on-windows/en/latest/conceptual/deployment-guidelines.html)

AMD's Windows SDK deployment instructions describe separate commercial deployment dependencies. The legacy installer includes components subject to a no-redistribution agreement. This does not establish blanket permissions for the differently packaged 10.2 PyTorch wheels. For Stage 1, install the public wheels directly from AMD and keep them outside VectoClip distribution. Verify the exact redistribution terms and required notices with AMD before bundling any AMD binaries. [AMD Windows SDK manual](https://rocm.docs.amd.com/_/downloads/install-on-windows/en/develop/pdf/) · [ROCm 10.2 release notes](https://rocm.docs.amd.com/en/docs-10.2.0/about/release-notes.html)

The validation corpus exercises Theora, H.264, VP9 and AV1 video and Vorbis, AAC or other audio depending on the asset. [The corpus manifest](../validation/sources.json) records attribution, license, source and digest for each input. Downloaded files and visual contact sheets stay outside Git.

## Stage 2A additions

The optional Google `siglip2-base-patch16-224` checkpoint declares Apache-2.0. The Stage 2A lock pins immutable revision `75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2`, safetensors SHA-256, and preprocessing/tokenizer file hashes. Model weights stay in the local Hugging Face cache. Preserve the upstream model attribution, license and notices if redistributing it, and review applicable provenance requirements for the target market. The CLI uses the pinned Transformers, tokenizers, PyTorch, Pillow and PyAV stack without new runtime dependencies. [SigLIP 2 checkpoint](https://huggingface.co/google/siglip2-base-patch16-224)

New corpus footage includes CC BY 3.0 and 4.0 works and sources marked as government or public-domain material. Keep artwork and source media outside the source distribution, and retain source-specific credit and usage conditions for any public excerpts. [Stage 2A provenance](../validation/stage2a.json) · [NASA media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/) · [DVIDS copyright guidance](https://www.dvidshub.net/about/copyright)

## Stage 2B additions

Qwen declares Apache-2.0 for both Qwen3-VL Instruct checkpoints. Each lock records the immutable revision, safetensors hashes and processor/tokenizer file hashes. The model is downloaded directly from Hugging Face and loaded locally with the existing Transformers and PyTorch stack. Preserve Apache-2.0 license and notice material if distributing the checkpoints. Review the AMD binaries independently before redistribution. [Qwen3-VL 2B](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) · [Qwen3-VL 4B](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct)

The fresh evaluation includes two CC BY 3.0 shorts. The manifest records credits, original source pages and media hashes. Downloaded media and derived frames remain local. [Stage 2B provenance](../validation/stage2b.json)

## Stage 2C additions

Stage 2C uses the existing PyAV, NumPy, SQLite and pinned CLIP stack. The offline review file uses browser-native media controls and repository JavaScript. It adds no media package, external script or hosted service. Browser codec support depends on the local browser and the source codec.

The two new evaluation assets are *Caminandes: Gran Dillama*, credited to its creators and caminandes.com under CC BY-SA 3.0, and *Amateur football goal from above*, credited to Maximilian Schönherr under CC BY-SA 4.0. The videos stay outside Git. Follow the corresponding attribution and share-alike terms if distributing adapted media. [Gran Dillama source](https://commons.wikimedia.org/wiki/File:Caminandes_-_Gran_Dillama_-_Blender_Foundation%27s_new_Open_Movie.webm) · [Football source](https://commons.wikimedia.org/wiki/File:Amateurfu%C3%9Fball_Torschuss_von_oben.webm) · [Frozen manifest](../validation/stage2c.json)

YAMNet was the sole pretrained option screened. Its upstream research code declares Apache-2.0, and the documented implementation uses 16 kHz mono waveforms, TensorFlow and legacy Keras support. It could distinguish sound classes beyond this stage's heuristics. The current experiment has no independent event-level sound labels to justify the new runtime or download. We did not run the checkpoint, verify its deployment artifact, or measure its RAM and processing cost. [Model documentation](https://www.tensorflow.org/hub/tutorials/yamnet) · [Upstream requirements](https://github.com/tensorflow/models/blob/master/research/audioset/yamnet/README.md) · [Upstream code license](https://github.com/tensorflow/models/blob/master/LICENSE)
