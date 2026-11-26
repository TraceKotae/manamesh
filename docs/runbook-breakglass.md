# Runbook — the break-glass key

The break-glass key is the spare for both YubiKeys: one line of text that opens every
secret the estate has. It exists only on paper and on metal, away from every machine,
and it is what lets Daniel back in if both YubiKeys are lost or broken. Because it opens
everything, it is typed in one place only: an offline machine started from a stick built
for the purpose. This runbook is the three occasions it touches a machine — the day it is
made, the day a copy is tested, the day it is needed (ADR-0009).

## The rules

- The secret half lives on paper and metal. It is never in a file, a command line, a
  chat, a transcript, a photo or a password manager.
- It is typed at the stick's own prompt and nowhere else. The script behind that prompt
  ([`tools/breakglass-ceremony.sh`](../tools/breakglass-ceremony.sh)) refuses a machine
  that has a network address, and refuses to run where its output could be captured.
- A key that was typed on a networked machine is treated as exposed, and replaced. That
  is how the June 2026 key was lost: a hand-typed format check put it on a command line,
  and the shell history kept it on a plain disk for three months.
- When a key is replaced, the old copies are destroyed last — after every repo lists the
  new key, after a copy of the new key has opened a real file, and after a search has
  found nothing else the old key protects ("Destroying the old copies" below).

## The stick

A live image built from this repo's own nixpkgs pin. It runs from memory, mounts no disk
and asks for no network address, so a cable left in changes nothing; power-off forgets
everything. It holds no secret and is not kept: build it the day it is needed.

```sh
nix build -f tools/breakglass-stick.nix                # from the repo root, on a station
lsblk -o NAME,SIZE,MODEL,TRAN                          # find the stick; it is overwritten
sudo dd if=result/iso/<name>.iso of=/dev/<the stick> bs=4M conv=fsync status=progress
```

Boot any machine from it — not the station the session runs on. The keyboard layout is
German; for another keyboard, `sudo loadkeys us`. `breakglass` is the script.

## Making a key

1. Boot the stick and run `breakglass make`.
2. Copy the key from the screen to paper and to metal, in the numbered groups of five it
   is shown in. After the prefix a key has no letter O, I or B and no digit 1, so a round
   shape is a zero and an upright stroke is an L. Write the public half on the paper too:
   it names the key and is not secret.
3. Type each copy back when asked. The script answers `CORRECT`, or names the groups
   that differ, and it will not finish on a key whose copy was never typed back.
4. The last screen shows the public half. It is the only thing that leaves the machine.
   Power off.
5. On a station, put the public half into `.sops.yaml` as `&breakglass` and re-key —
   "When a recipient leaves" in [`runbook-sops.md`](runbook-sops.md) — here and in
   every box repo.
6. Run the drill below on a re-keyed file. Only then are the old copies destroyed —
   "Destroying the old copies" below.

## Testing a copy — the drill

The drill opens one real sops file with the key typed from a copy, and prints a verdict,
never a value. Run it after a key is made and after the files have been re-keyed.

```sh
nix build -f tools/breakglass-stick.nix --arg drillFile ./secrets/nixsurfer-store.yaml
```

Write that image to the stick, boot it, and run
`breakglass drill /etc/breakglass/drill.yaml`. The answer is `OK. The copy opens …`, or
`FAILED` with the reason; when the file does not list the key that was typed, it prints
the keys the file does list. The file aboard is ciphertext, so it travels the way the
repo does.

## Destroying the old copies

The last step of a replacement, once the other conditions in the rules hold. First walked
on 2026-11-26, for the key lost in June 2026
(`breakglass-key-rotation`'s Log).

1. **Ask what else the old key opens.** A sops file names its recipients, so search every
   object of every repo — unreachable objects and merge-request refs too — for the old
   public half. A hit in a sops file is history, which the YubiKeys open as well; a hit
   anywhere else is a lead. A plain age file names no recipient, and the old key stays
   off every machine, so read each age file's stanzas against the recipients it is known
   to have: an `X25519` stanza names nobody, while a YubiKey's (`piv-p256`) and an SSH
   key's carry a tag. A stanza that no known recipient accounts for is a lead. Look in
   every repo, on both stations and on every host, and leave other people's files alone.
   A lead goes to Daniel before anything is destroyed.
2. **Tell the copies apart.** A key is named by its public half, which is on the paper
   (step 2 of making a key). A copy that does not carry it is named by `breakglass drill`,
   which prints the public half of whatever key is typed.
3. **Destroy every copy.** Paper burns. Stamped metal survives a fire: grind or file off
   every character, then cut or bend the plate. Never photograph a copy — a photo is
   another copy.

## Using it — both YubiKeys are gone

The hosts keep running: each opens its own secrets with its own key. What is lost is
everything Daniel does — editing a secret, opening a station's credential store,
enrolling a new YubiKey. The way back:

1. On a station, build the stick with that station's store file aboard
   (`--arg drillFile ./secrets/<station>-store.yaml`). The clone and nix are on the plain
   disk, so this works with the store closed.
2. On the stick: `breakglass with-key sops decrypt /etc/breakglass/drill.yaml` shows the
   store's recovery key on the offline screen. Type it at the station ("When it will not
   open" in [`runbook-admin-station.md`](runbook-admin-station.md)). The station has its
   mesh, SSH and forge access again.
3. Enroll two new YubiKeys and put their recipients into `.sops.yaml`.
4. Re-key every file to them. Only the break-glass key can open all of them, so this runs
   on the stick, against a copy of the repo on a second stick:
   `breakglass with-key tools/sops-rekey.sh --replace <lost key>=<new key> …`. Carry the
   result back and land it.
5. The break-glass key has now been used. Make a new one.

Steps 1–2 use the same path as the drill. Steps 3–5 have never been walked end to end:
treat them as the route, not as a proven procedure.
