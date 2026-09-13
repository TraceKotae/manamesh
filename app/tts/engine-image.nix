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
# (2026-09-12: "Also 'not autoupdated' is not really something i want"). [2026-09-13: he
# narrowed it for this image itself — MOVED BY HAND below. Installing nothing still holds:
# a hand move stays one pin.]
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
# msa2 and on nixci's gate volume each time this pin moves. msa2's store was warmed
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
# ⚠ MOVED BY HAND, NEVER BY THE PRESS — Daniel's rule for this image (2026-09-13): "Updates
# that dont break the setup or are needed for security." A new runtime can break the engine
# with no gate noticing: the model port imports `Qwen3Model` from a transformers-internal
# path and runs its own KV-cache loop, its codec is transformers' built-in
# `higgs_audio_v2_tokenizer`, and another ROCm can change how it SOUNDS (ADR-0085 measured a
# different render on 7.2.3). Security rarely asks for one: its only input is text, its door
# is localhost-only and it holds no capabilities. So this recipe declares no `trackedTag` —
# the whole opt-out, minecraft's precedent — and moves when a security fix reaches its text
# path or its local server, or when Daniel picks a newer runtime after listening to it
# (ADR-0085 §3). Nothing watches AMD for it. Do not re-add a shape either: AMD's tag names
# keep changing (at least eight shapes since 2024), and a shape that stops matching new
# releases still matches this old tag, so the walker would read `current` forever, silently
# (measured 2026-09-13 with `pick_version_tag` on the live list).
#
# TO BUMP BY HAND, with the final name and tag you intend to use here — they are not
# cosmetic (they land in the tarball's RepoTags and change the fixed-output hash; the
# kokoro recipe beside this one cost a 5.4 GB refetch learning that):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name rocm/vllm \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name higgs --final-image-tag <version>-rocm-vllm-<first 12 hex>
#
# What a move costs, measured on this image: the prefetch about an hour (the cold gate's own
# log, 2026-09-12: ~41 min of download, then ~16 min writing and hashing the tar), and the
# MR's forge gate the same hour again (pipeline 2553: flake-check 58.7 min; the job allows
# 120). ⚠ THE CONVERGE'S LOAD HAS NEVER BEEN TIMED: msa2's pod unit docker-loads a tag it does
# not hold inside its 300 s start (modules/service-pod.nix), docker there is the containerd
# image store, so a NEW image unpacks every layer — and a unit that fails that start fails
# the live switch, which deploy-pull rolls back and quarantines. The first hand move measures
# the fresh load and decides before it merges: a start budget for this pod, or loading ahead.
{ pkgs }:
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
