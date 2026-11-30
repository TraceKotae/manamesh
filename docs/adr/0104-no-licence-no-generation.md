# 104. No licence, no generation

- Status: Accepted — Daniel's calls of 2026-11-30, at session 14 of [[imagegen-on-the-card]]: *"if i
  dont have the license i dont generate. my licenses do explicitly cover and govern "private,
  noncommercial" use."*
- Date: 2026-11-30
- Deciders: Daniel
- Anchors: [0088](0088-imagegen-comfyui-session-on-the-card.md) (the pod that runs the image and video
  models)

## Context

Some open-weight models come under a licence that grants nothing in the European Union, where the
estate runs and Daniel lives. MiniMax's (H3, H3-Image) names the EU, the United Kingdom, Korea and the
United States its Excluded Territories and forbids using the model or its output outside the rest of
the world; Tencent's Hunyuan licence *"DOES NOT APPLY IN THE EUROPEAN UNION, UNITED KINGDOM AND SOUTH
KOREA"*. In both the limit sits in the grant itself, neither carves out private use, and running the
model is one of the acts that accepts the agreement. The AI Act's exemption for a person's *"purely
personal non-professional activity"* (Art. 2(10)) lifts only that person's duties under the Act; it
grants no licence. MiniMax's text invites a request from an excluded territory, and Daniel has held
MiniMax's grant since 2026-09-22 ([[imagegen-territory-licences]]). Other licences reach the EU but not
every use: Qwen's Research License says *"for research or evaluation purposes only"*.

## Decision

1. **A model generates on the estate only under a licence that covers Daniel's private, non-commercial
   use here** — its public licence where that reaches him, otherwise a grant he holds. Without one it
   is not fetched.
2. **A licence that excludes the EU reaches nothing built on its model either**: a finetune, merge or
   LoRA of it, or a model that needs one of its files. That holds however the exclusion is worded —
   where the model runs, where the agreement applies, or where its user lives — and whatever licence
   the derivative's own page names.
3. **The repo records that a grant exists, its date and what it covers in Daniel's words — never its
   text**, and no session asks for the text: he may not share it (2026-09-22). The grant is named
   where the licence already is: the fetch list's header and the model's card in
   `app/imagegen/MODELS.md`.

## Consequences

- **What it reaches**, read 2026-11-30:
  - MiniMax H3's nine files on msa2 run under Daniel's grant, which covers H3-Image, finetunes and
    LoRAs too: *"Yes it already does, including finetunes and LoRAs."*
  - Every other generating model on the estate is under a public licence with no territory clause that
    allows private, non-commercial use: on the imagegen pod as each card's *Terms* line records — the
    custom licences re-read that day, FLUX Non-Commercial v2.1, the Krea 2 Community License,
    CircleStone Non-Commercial v1.2 with NVIDIA's Open Model License, CreativeML Open RAIL++-M and
    FAIPL-1.0-SD, have none — and on the tts pod, whose Higgs Audio v3 licence names *"personal use"*
    and mentions a territory only for U.S. trade sanctions.
  - Tencent's Hunyuan family stays off — HunyuanVideo 1.5; Capybara, built on it though its own page
    says MIT; the Hunyuan video VAE that Kandinsky 5's video models decode through; Hunyuan3D;
    HunyuanImage: *"So hunyuan - not yet until we know if we get a license or not."* Tencent's text names
    no way to ask from the EU, so Daniel asks through his own contacts ([[imagegen-licence-requests]]).
  - Whether Qwen's research licence covers his use of Qwen-Image-2.1 and Noct Q stays
    [[imagegen-engine-move]]'s session-3 question, unless a grant answers it first.
- **The household question is not asked**: what German law allows someone who runs such a model
  without a licence matters only to someone who does, and nobody here does.
- **Where it sits**: step 1 of *Getting a model onto the box* in `app/imagegen/README.md`, where a
  fetch list already names its licence, and each card's *Terms* line.
- **Nothing enforces it.** The downloader cannot read a licence, and a check on a fetch list would see
  only what its author already wrote; as with ADR-0100, the rule is kept by the session that writes
  the list.

## Alternatives considered

- **Private use at Daniel's own risk, without a licence.** Not chosen: *"if i dont have the license i
  dont generate."*
- **No rule for the class, each model argued afresh.** Not chosen: that is what
  [[imagegen-territory-licences]] was opened to stop.
