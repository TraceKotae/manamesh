# 98. imagegen reads a prompt's model files beside ComfyUI

- Status: Accepted — Daniel's calls of 2026-11-03, in sessions 6 and 5 of [[kernel-tracks]], on the
  agent's proposals: the route, *"Id say we go with C"*, from the seven in
  [[latest-first-load-investigate]]'s Log; the form, *"alongside"*, over holding the prompt until its
  files are read.
- Date: 2026-11-03
- Deciders: Daniel
- Anchors: [0088](0088-imagegen-comfyui-session-on-the-card.md) (the supervisor every request passes),
  [0097](0097-which-kernel-each-box-runs.md) (msa2 on the newest kernel line),
  [0083](0083-gpu-consumer-shape.md) §6 as amended 2026-10-13 (the weights on the NAS)

## Context

From kernel 7.2 on, once an open file's memory mapping has missed the page cache more than a hundred
times, the kernel stops reading ahead through that mapping until the file is opened again
(`hosts/msa2/dgpu.md`, *First loads on 7.2 and later*). ComfyUI maps each model file and touches it
once per tensor before it reads a single weight, which trips the limit within seconds. The card's
driver then pulls the weights through the mapping one 4 KiB page per round trip to the NAS, about
7 MB/s on a link that carries 90. msa2 runs such a line (ADR-0097) and reads its weights from the NAS
(ADR-0083 §6). Measured on 7.3.1 with msa2's memory cold: Krea 2's first picture took 700 s against
239 s on 6.18, and MiniMax H3's first clip 54 minutes against 13.

The count belongs to ComfyUI's own open file. A plain read of the same file through another open file
is read ahead as usual, and every page it brings in is one ComfyUI's mapping then finds in memory.
Measured: Krea 2's three files read first with `dd`, then the same prompt, 213 s in all.

## Decision

1. **imagegen's supervisor reads every model file a prompt names, start to finish, while ComfyUI
   loads them** (`app/imagegen/supervisor/preread.py`). It reads through an open file of its own, so
   no fault of ComfyUI's counts against it. The pages land in msa2's page cache, which is RAM inside the
   engine container's 72 GB, and nothing is written anywhere: msa2 has no swap, the weights are
   mounted read-only, and a clean page the kernel needs back is dropped.
2. **Alongside, never in front.** The prompt goes to ComfyUI the moment it arrives, so the tab behaves
   as before and the queue keeps its order. Prompts are read one after another in the order they came.
   A read that fails never holds, delays or fails its prompt: ComfyUI then loads that file the way it
   always did. When a prompt leaves ComfyUI's queue, whatever is left of its read stops, because a model
   still loaded on the card needs none of it. When a session ends, every read stops.
3. **Names resolve as ComfyUI resolves them,** from `config/extra_model_paths.yaml`, the one declaration
   both read: msa2's own copies first, then the NAS. A name found nowhere is named, never guessed. Within
   a prompt the VAE comes first, then the text encoder, LoRAs, and the model last, which is roughly the
   order a graph consumes them in.
4. **The self-test reads its files the same way.** Its renders do not pass the door, so each run hands
   its three files to the same reader.
5. **The receipt says how the read went:** `read`, `failed` (each file that could not be read, and why),
   `cancelled` or `unread`, with the bytes and seconds, per file and in all. A self-test run carries the
   same record.

## Consequences

- It works for any kernel and any engine. Nothing in ComfyUI changes, so the engine's hand moves
  (ADR-0088 §3) do not carry a patch, and msa2's kernel stays what the press delivers.
- It has no alarm of its own. If first loads crawl again, the receipts show it, and a self-test on a
  cold box runs out of its 900 s and turns `imagegen-lane` red.
- A read that turns out to be unneeded still costs the link and the NAS until its prompt ends.
- The read's pages count against the engine's 72 GB like the pages ComfyUI's own load would bring in;
  they come in sooner.
- A model whose files and working memory together outgrow msa2 gets most of its time back, not all of
  it. MiniMax H3's first clip took about what it did on 6.18 and its next one two minutes longer,
  because part of what the reader brings in is dropped again before ComfyUI reaches it (Measurements).
- If a fix to the kernel lands, the reader should cost nothing: ComfyUI and the reader then want the
  same pages, and the NAS sends each once `[inferred]`. Whether to keep it then is a later call.

## Alternatives considered

The seven routes laid out for Daniel on 2026-11-03, with what each would buy
([[latest-first-load-investigate]]'s Log):

- **ComfyUI tells the kernel** (`madvise(MADV_SEQUENTIAL)` after each mapping). About ten lines, but a
  patch on the engine, which runs AMD's image and ComfyUI verbatim and moves by hand. Measured at
  52 MiB/s on the test program, unmeasured on the card, and it also turns off page ageing for the file.
- **ComfyUI's own `--disable-mmap`.** One flag, but every weight becomes anonymous memory inside the
  72 GB, where H3 already peaks at 54 GiB.
- **Hold each prompt until its files are read.** This was the measured form (213 s). Rejected
  (*"alongside"*): the tab shows nothing for the whole read, three minutes for Krea 2 and about nine
  for H3, a browser may give up on a request that long, and it needs a check that a model's files
  are already in memory and a lock to keep prompts in order.
- **Only the self-test reads its files first.** It can no longer run out of time on a cold box, but
  no prompt is helped.
- **Copies on msa2's NVMe.** These exist, per model, at Daniel's call. They run at 278 MiB/s even when
  read-ahead is off, but they use the disk.
- **Upstream.** A report to linux-mm, which is Daniel's to send. A revert carried on msa2 would mean a
  kernel compile per press, a shape ADR-0097 turned down for the speech fix. Moving msa2 back to 6.18
  would wait on stable taking the speech fix. *(Stable took it in 6.18.63, the estate's 6.18 since the
  press of 2026-11-29; msa2 stays on the newest line by Daniel's call, ADR-0097's amendment of
  2026-11-22.)*
- **Keep the cost** and say so in the docs.

## Measurements

On msa2, kernel 7.3.1, 2026-11-03. The rows marked *bench* ran this supervisor on the real card from
`app/imagegen/tools/bench/`, before the merge; the rows marked *door* went through
`imagegen.manamesh.org` after it landed. Each model's files were dropped from memory before each cold
run, and each row is one run.

| Krea 2 Turbo, one picture (18.6 GB) | Run to picture | The read |
|---|---|---|
| 6.18, cold, through the door (2026-10-13) | 239 s | — |
| 7.3.1, cold, nothing read first (session 6) | 700 s | — |
| 7.3.1, cold, the files read first with `dd`, then the prompt (session 6) | 213 s in all | 175 s |
| **7.3.1, cold, the reader beside it** (bench / door) | **190.0 s / 190.4 s** | 18.6 GB in 177.1 s / 178.0 s |
| the same, warm (bench / door) | 11.1 s / 11.0 s | 0.6 s, from memory |
| the self-test, cold: first run, then second (bench / door) | 184.2 s then 21.9 s / 184.7 s then 22.0 s, `identical`, the reference | 178.5 s / 178.6 s |

| MiniMax H3, `h3-t2v`, a 5 s clip (55.9 GB) | 6.18 (2026-10-13) | 7.3.1, nothing read first (session 6) | **7.3.1, the reader beside it** (door) |
|---|---|---|---|
| the first clip, cold | 12 min 38 s | 54 min 17 s | **13 min 26 s**, the read 591 s |
| the next clip | 10 min 42 s | — | **12 min 58 s**, the read 477 s |

For Krea 2 the reader took the VAE in 2.5 s, the text encoder in 49.9 s and the model in 124.7 s, and
ComfyUI kept pace with it: its text encoding ended 2 s after the encoder's file was in, its sampler 12 s
after the model's. H3 does not fit: its working memory peaked at 58 GB beside its 56 GB of files, and
with the rest of msa2 that is more than the box's 91 GB. So part of what the reader brought in was
dropped again before ComfyUI reached it — the model's file fell from 20.7 GB in memory to 13 within half
a minute in the first clip, and was dropped while it was still being read in the second — while the
engine's own 72 GB was never reached (`memory.events`: `high` and `max` 0). In the second clip ComfyUI
still held the VAEs and went to the text encoder first, while the reader spent 92 s re-reading the
5.2 GB video VAE: the order costs there what it saves in a first clip, where ComfyUI's VAE loader runs
first.

The failure fired on the bench: an unreadable stand-in for the VAE in the NVMe folder, which ComfyUI
and the reader both look at first, made the receipt `failed` with `PermissionError` and the path. The
other two files were still read, and the prompt rendered in 11.0 s.
