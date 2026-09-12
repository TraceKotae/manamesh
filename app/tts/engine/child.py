"""The child process: the model's whole life, from load to exit (ADR-0083 §2).

WHY A CHILD (whisper's reasoning, app/whisper/app/engine.py, and the same card): a live
HIP context holds /dev/kfd, and a card whose last handle never closes never goes back to
sleep — BACO silently lost, the fan posture gone, nothing red. Freeing the tensors is not
enough; the process has to exit. So the model lives here, the parent spawns it on the
first job and tells it to quit `hold` minutes after the last, and its exit is what lets
the card sleep. [measured 2026-09-12] `suspended` again 20 s after the container exits,
every run, 0 protection faults. A child that loses its parent exits on its own, so a dead
door never leaves the card held either.

THE PROTOCOL over one multiprocessing Pipe.
  parent -> child:  ("speak", request) | ("quit",)
  child -> parent:  ("ready", facts) | ("chunks", {n, chars}) | ("chunk", {...}) per piece
                    | ("done", {path, audio_s, chunks, attempts}) | ("error", {class, phase, message})
`class` is "card" (the device or its runtime failed — the parent latches and the portal
falls back to Kokoro) or "job" (this text; the caller's 500, blaming nothing).

THE GUARD is round 2's, ported from the rig (app/tts/tools/bakeoff/bench/render.py, class
Higgs) with its measurements: round 1 had a chunk speak ~5 s of its 600 characters and
then emit silence to the 2048-token cap — the port's generation loop stops only on the
model's own end token — losing the chunk's text in both arms and both languages. So: a
token cap sized to the piece's text, a verdict after decoding, up to RETRIES re-seeded
attempts, and the trailing silence trimmed. It took the German clone briefing from WER
0.676 to 0.071. Every attempt is reported, so a piece the guard could not make whole is
still audible in the receipt rather than silently short.

Nothing here is imported by the parent at module level: `torch` and `transformers` load
after the spawn, so the door's process never holds a model and the tests never load one.
"""
from __future__ import annotations

import glob
import logging
import os
import time

# Imported as top-level modules: the package is bind-mounted at <root>/engine and the
# door runs `uvicorn engine.main:app` from <root> (ADR-0085 §3 — the engine is the estate's
# own file on a vendor image, never installed into it).
from . import audio, card, text as textmod

# The guard's constants, measured in round 2 (2026-09-11). CPS is a floor on the speaking
# rate, not an average: the fastest legitimate rate seen in round 1 was ~19.5 chars/s, so
# 16 leaves headroom for a slow-but-honest piece before the verdict calls it short.
CPS = 16.0
MIN_RATIO = 0.6
RETRIES = 2
FRAMES_PER_S = 25          # the port's audio frame rate — what a token cap buys in seconds
TOKEN_CAP = 2048           # the port's own ceiling (modeling_higgs_multimodal_qwen3.py)


def snapshot(repo: str, hf_home: str) -> str:
    """The local snapshot dir of a prefetched repo. HF_HUB_OFFLINE is set, so a missing
    repo fails HERE, by name, instead of reaching for the network mid-job."""
    d = glob.glob(f"{hf_home}/hub/models--{repo.replace('/', '--')}/snapshots/*")
    if not d:
        raise FileNotFoundError(f"weights not in the pod's cache: {repo} (looked in {hf_home}/hub)")
    return sorted(d, key=os.path.getmtime)[-1]


def cap_tokens(piece: str, cps: float = CPS) -> int:
    """A token cap sized to THIS piece: 1.8x the seconds its characters should take, plus
    3 s of slack, in frames. The cap is what stops a fumbled piece from running to 2048
    and filling the answer with silence."""
    return int(min(TOKEN_CAP, FRAMES_PER_S * (len(piece) / cps * 1.8 + 3)))


def verdict(wav, sr: int, piece: str, cap: int, cps: float = CPS, min_ratio: float = MIN_RATIO) -> dict:
    """What the engine says about one piece's audio: too little speech for its characters,
    or the generation loop having run to its cap, is a piece to try again."""
    spoken = audio.spoken_seconds(wav, sr)
    expected = len(piece) / cps
    hit_cap = len(wav) / sr >= (cap - 12) / FRAMES_PER_S      # the delay pattern eats a few frames
    short = spoken < min_ratio * expected
    return {"ok": not (short or hit_cap), "spoken_s": round(spoken, 2),
            "expected_s": round(expected, 1), "cap_tokens": cap, "hit_cap": hit_cap, "short": short}


def _classify(exc: BaseException, phase: str) -> str:
    """card = the device or its runtime failed (the portal falls back); job = this text."""
    t = f"{type(exc).__name__}: {exc}".lower()
    if phase == "load":
        return "card"
    if any(k in t for k in ("cuda", "hip", "rocm", "hsa", "device", "out of memory", "illegal")):
        return "card"
    return "job"


def child_main(conn, spec: dict) -> None:
    """The child's whole life. Every exit path closes the process, i.e. every handle."""
    import faulthandler

    faulthandler.enable()
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] tts-engine(child): %(message)s")
    log = logging.getLogger("tts-engine.child")

    try:
        ok, detail = card.render_node(spec["gpu_bdf"], spec.get("sysfs", "/sys"), spec.get("dev", "/dev"))
        if not ok:
            conn.send(("error", {"class": "card", "phase": "load", "message": detail}))
            return
        t0 = time.monotonic()
        import numpy as np
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        hf_home = spec["hf_home"]
        model_dir = snapshot(spec["model_repo"], hf_home)
        # trust_remote_code on BOTH calls, and not as a formality: the port IS custom code
        # (modeling_higgs_multimodal_qwen3.py), transformers materialises it into
        # HF_MODULES_CACHE on first load, and a call that omits the flag PROMPTS on stdin
        # ("Do you wish to run the custom code? [y/N]") — in a container that is a hang or
        # an EOF error, and it only appears when the module cache is cold. It was invisible
        # through the whole bake-off because that cache had been warm since round 1
        # (2026-09-12, found by seeding a clean one).
        tok = AutoTokenizer.from_pretrained(model_dir, trust_remote_code=True)
        model = AutoModelForCausalLM.from_pretrained(
            model_dir, trust_remote_code=True, dtype=torch.bfloat16).to("cuda").eval()
        # The codec loads lazily from this id, in fp32 — the port's own arrangement.
        model.config.audio_tokenizer_id = snapshot(spec["tokenizer_repo"], hf_home)
        sr = int(getattr(model.config, "sample_rate", audio.SAMPLE_RATE))
        load_s = round(time.monotonic() - t0, 1)
        # ⚠ EXPECTED, NOT A DEFECT: the load prints `audio_head.weight | MISSING | … newly
        # initialized`. It is the community port's own (ADR-0085 §1) — the same line sits in
        # every round-3 run Daniel scored 5, in a different image with a different
        # transformers. Do not re-diagnose it.
        log.info("model loaded on the card in %.1fs (sr=%d, %s)", load_s, sr, spec["model_repo"])
        conn.send(("ready", {"load_s": load_s, "sample_rate": sr, "pid": os.getpid(),
                             "torch": torch.__version__}))
    except BaseException as exc:  # noqa: BLE001 — the parent decides, the child only reports
        try:
            conn.send(("error", {"class": _classify(exc, "load"), "phase": "load",
                                 "message": f"{type(exc).__name__}: {exc}"}))
        except Exception:  # noqa: BLE001 — a pipe that cannot carry the reason must still exit
            pass
        return

    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            log.info("parent gone — exiting, closing the card")
            return
        if msg[0] == "quit":
            log.info("hold expired — exiting, closing the card")
            return
        if msg[0] != "speak":
            continue
        req = msg[1]
        try:
            _speak(conn, model, tok, sr, req, np, torch, log)
        except BaseException as exc:  # noqa: BLE001
            kind = _classify(exc, "job")
            conn.send(("error", {"class": kind, "phase": "job",
                                 "message": f"{type(exc).__name__}: {exc}"}))
            if kind == "card":
                return          # a card-class failure ends the residence; the parent latches


def _speak(conn, model, tok, sr, req, np, torch, log) -> None:
    """One request: the text split, each piece guarded, the pieces joined, one WAV written.

    The pieces stream back as they finish — that is the progress the lane alarm keys on
    (ADR-0085 §7: "no chunk finished in N minutes" is the wedge, not a wall-clock ceiling
    that an audiobook trips while working perfectly)."""
    pieces = textmod.chunks(req["text"], req["max_chars"])
    conn.send(("chunks", {"n": len(pieces), "chars": len(req["text"])}))

    ref_wav = ref_text = None
    ref_sr = 0
    if req.get("ref_path"):
        y, ref_sr = audio.read_wav(req["ref_path"])
        ref_wav, ref_text = torch.from_numpy(np.asarray(y, dtype=np.float32)), req.get("ref_text")

    seed = int(req.get("seed", 1))
    out, all_attempts = [], []
    for i, piece in enumerate(pieces):
        t0 = time.monotonic()
        wav, attempts = _render_piece(model, tok, sr, piece, ref_wav, ref_text, ref_sr, req, seed, i, np, torch)
        out.append(audio.trim_trailing(wav, sr))
        all_attempts.append(attempts)
        conn.send(("chunk", {"i": i, "n": len(pieces), "chars": len(piece),
                             "audio_s": round(len(out[-1]) / sr, 2),
                             "engine_s": round(time.monotonic() - t0, 1),
                             "attempts": attempts}))

    joined = audio.join(out, sr, req.get("gap_s", audio.GAP_S))
    written = audio.write_wav(req["out_path"], joined, sr)
    conn.send(("done", {"path": req["out_path"], "bytes": written, "sample_rate": sr,
                        "audio_s": round(len(joined) / sr, 2), "chunks": len(pieces),
                        "attempts": all_attempts}))


def _render_piece(model, tok, sr, piece, ref_wav, ref_text, ref_sr, req, seed, index, np, torch):
    """One piece through the guard: up to 1 + retries attempts, each re-seeded, each
    recorded. The first attempt the verdict accepts wins, else the one with the most
    spoken seconds — never a silent drop."""
    retries = int(req.get("retries", RETRIES))
    cps, min_ratio = float(req.get("cps", CPS)), float(req.get("min_ratio", MIN_RATIO))
    cap = cap_tokens(piece, cps)
    attempts, best = [], None
    for k in range(1 + retries):
        if k:
            torch.manual_seed(seed + 1000 * k + index)
        kw = dict(max_new_tokens=cap, temperature=0.7, top_p=0.95)
        if ref_wav is not None:
            wav = model.generate_speech(piece, tok, reference_audio=ref_wav,
                                        reference_sample_rate=ref_sr,
                                        reference_text=ref_text, **kw)
        else:
            wav = model.generate_speech(piece, tok, **kw)
        wav = _to_np(wav, np, torch)
        v = (verdict(wav, sr, piece, cap, cps, min_ratio) if wav.size
             else {"ok": False, "spoken_s": 0.0, "empty": True, "cap_tokens": cap})
        attempts.append({"seed": seed if not k else seed + 1000 * k + index,
                         "audio_s": round(len(wav) / sr, 2), **v})
        if best is None or v["spoken_s"] > best[1]["spoken_s"]:
            best = (wav, v)
        if v["ok"]:
            best = (wav, v)
            break
    wav, _ = best
    if not wav.size:
        raise RuntimeError(f"the model returned an empty waveform on every attempt ({len(attempts)}) "
                           f"for a {len(piece)}-character piece")
    return wav, attempts


def _to_np(x, np, torch):
    """torch tensor / list / ndarray -> 1-D float32 numpy on the CPU."""
    if torch.is_tensor(x):
        x = x.detach().float().cpu().numpy()
    if isinstance(x, (list, tuple)):
        x = np.concatenate([_to_np(y, np, torch) for y in x]) if x else np.zeros(0, dtype=np.float32)
    x = np.asarray(x, dtype=np.float32)
    return x.reshape(-1)
