# app/tts/engine-image.nix — the Higgs engine's runtime as a pullImage recipe (ADR-0075's
# pure-pullImage body; ADR-0085 §3). AMD's own vLLM build, VERBATIM, used as a python
# environment and never as a server: the estate installs NOTHING into it, and the engine
# it runs is `app/tts/engine/`, bind-mounted from the pod's own source tree (compose.yaml).
#
# ⭐ WHY A VENDOR IMAGE AT ALL — the question ADR-0085 §3 settled, and the reasoning is
# negative-first. whisper's shape (a nix-built image, torch from nixpkgs) is not available
# to a torch-class engine here: `python3Packages.torchWithRocm` does not build at the
# estate's pin, and its documented escape wants ~44 GB of RAM against the forge gate's
# 5 GiB docker cap (hosts/msa2/dgpu.md). So the userspace comes from a vendor, and the only
# real question was WHICH vendor image leaves nothing to add — because anything added by
# hand is a pin the press does not walk, and that was Daniel's explicit bound
# (2026-09-12: "Also 'not autoupdated' is not really something i want").
#
# ⭐ WHY THIS ONE, measured rather than argued (app/tts/tools/bakeoff/records/shape/).
# Two images carry the whole dependency set; they differ by ROCm generation, and THAT
# decides the speed. On identical work — same weights, text, voice, chunking, hour —
# ROCm 10.0 / torch 2.12 renders at 0.893x realtime and ROCm 7.2.3 / torch 2.11 at 0.504x,
# a factor of 1.77, peak VRAM identical to the megabyte. The older runtime is not merely
# slower: the two ROCm 10 images produce the SAME 124.9 s render and the same transcript
# score, the 7.2.3 one a different 120.1 s render scoring three times worse — a different
# numeric path. The image declares gfx1201 in PYTORCH_ROCM_ARCH, so the R9700 is a build
# target rather than a fallback.
#
# ⚠ WHAT IT COSTS, stated plainly and measured 2026-09-12: 27.2 GB pulled (44 minutes on
# msa2's 11.7 MB/s line), **58 GB as this derivation's output tar in the nix store**, 89.4 GB
# unpacked in docker — the estate's largest image by far, and all three are paid again on
# msa2 and on nixci's gate volume each time the press moves this pin. msa2's store was warmed
# by hand at the build so its first converge had nothing to download; nixci's gate pays the
# 27 GB once, on the MR that introduces this file.
#
# ⚠ WHAT IT DOES NOT CARRY [measured 2026-09-12, inside the image]: no ffmpeg, no
# soundfile. Both are deliberate consequences, not gaps — the engine reads and writes WAV
# with the stdlib's `wave`, and the PORTAL transcodes with nixpkgs' ffmpeg (ADR-0085 §5).
# Installing either here would cost exactly the property that chose this image. What it
# DOES carry, and what the engine therefore uses: python 3.14, torch 2.12.0+rocm10.0.0,
# transformers 5.16.1, tokenizers, safetensors, huggingface_hub, accelerate, numpy,
# fastapi and uvicorn.
#
# MOVED BY THE PRESS — the version-tag class ([[press-recipe-versions]] part 2): the walker
# lists the registry's tags, keeps the FULL matches of `trackedTag` (one `*` per numeric
# run), takes the highest and HEADs it for the digest; the version IS the tag. The shape
# below was CHECKED against the press's own `pick_version_tag` on the live registry
# (2026-09-12): of the 39 tags rocm/vllm publishes it matches exactly one — this one — and
# reports no newer-looking tag outside it. The compound tag is the reason the label reads
# as a numeric run-on: `next_label` rewrites the leading version and keeps the suffix, so
# the label's shape survives a move without a table. The day AMD moves `ubuntu24.04` or
# `py3.14` the shape still matches (every component is a `*`); the day AMD changes the tag
# SCHEME, zero tags match and this recipe HOLDS BY NAME in the receipt — loudly, never
# silently, which is the trade ADR-0085 §3 accepted.
#
# TO BUMP BY HAND, with the final name and tag you intend to use here — they are not
# cosmetic (they land in the tarball's RepoTags and change the fixed-output hash; the
# kokoro recipe beside this one cost a 5.4 GB refetch learning that):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name rocm/vllm \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name higgs --final-image-tag <version>-rocm-vllm-<first 12 hex>
{ pkgs }:
let
  # The walker's contract lines (regex-parsed, one attr per line, a literal double-quoted
  # string, exactly once; nix never reads them — pullImage's argument set is closed).
  trackedTag = "rocm*.*.*_ubuntu*.*_py*.*_pytorch_*.*.*_vllm_*.*.*";
  versionFrom = "tag";
in
pkgs.dockerTools.pullImage {
  imageName = "rocm/vllm";
  imageDigest = "sha256:b8a082f346d069376d35784250e38b23a043efe979408ae3a33d7c6b62ee3276";
  hash = "sha256-AGxlklOG9AeUREAQj2j0Jmq1KEGV7LT8LZ6wmepDJYg=";
  # The pod's name for it is the engine it runs, not the vendor's product — the kokoro
  # recipe's convention, and what renders HIGGS_IMAGE for compose to interpolate.
  finalImageName = "higgs";
  finalImageTag = "10.0.0.24.4.3.14.2.12.0.0.27.0-rocm-vllm-b8a082f346d0";
  os = "linux";
  arch = "amd64";
}
