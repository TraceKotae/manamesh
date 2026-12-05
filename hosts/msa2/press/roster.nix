# hosts/msa2/press/roster.nix — the press's repos and boxes, declared once (ADR-0102).
#
# Every part of the press reads this list and none spells a box: the old press named msa2, nas
# and kopia in its code and forgebee and wallbee nowhere (ADR-0102, Context), and one mechanism
# for every box (ADR-0101) starts with one list of them. A box that joins the press is an entry
# here, plus its repo's entry and that repo's read-only token when the repo is new.
#
# Data only: no path of a secret, no store path. `token` names the sops secret that holds the
# repo's read-only deploy token, and `<token>_user` the secret that holds its username;
# `merge_token` names the secret that holds the token that merges there, which part 2 pushes
# and opens its merge request with. The module that reads this file (../press.nix) turns all
# three into paths, so a token nobody declared fails the evaluation and not the run.
{
  # WHEN PART 1 RUNS BY ITSELF — never, for now: `null`, and part 1 runs when a hand starts it,
  # from the wall's menu or `systemctl start manamesh-press-prepare` on msa2. Daniel, 2026-11-30:
  # "Part 1 will NOT run automatically at all for now. If i dont go through with the update its
  # just wasted download and disk." (ADR-0102's amendment of that day; [[pi-consolidation]] #61).
  # It ran daily at 06:45 UTC from 2026-11-15 while the press was built. The press starting
  # itself waits for boot counting, with his inputs: [[press-starts-itself]], [[press-refinements]].
  #
  # A calendar line here gives part 1 its timer again, and the Gatus row reads its lateness from
  # the same line, so a merge of this line is the whole change: systemd's calendar words
  # (`man systemd.time`, «Calendar Events»), always ending in UTC — the module refuses any
  # other line. To see what a line means before merging it:
  #   systemd-analyze calendar --iterations=3 'Fri *-*-* 09:30:00 UTC'
  schedule.prepare = null;

  # WHERE THE PRESS'S PAGES GO — the ntfy address for what a person is to read on a phone: a
  # hold of the press, by name and with what lifts it, which the reporter pages once
  # (press/report.py, A HOLD'S PAGE; Daniel, 2026-11-22). The old press paged here until its
  # units went on 2026-11-15, and the door stayed (Daniel, that day). checks.ntfy-door holds the
  # address to a door that takes a page (app/ntfy/config/nginx.conf, its page doors): an address that
  # takes only a poke would answer a page with 413 — which the reporter's row then says.
  pages = "https://ntfy.manamesh.org/manamesh-update";

  # WHO THE PRESS'S COMMITS ARE BY. Part 1 makes one commit per repo for every update it
  # prepares — the lock moved, or nothing where nothing moved — and part 2 will merge that very
  # commit, fast-forward, so this is the name `main`'s history shows for an update. (The old
  # press wrote as `manamesh update-press`; a new name tells the two apart in a log.)
  committer = {
    name = "manamesh press";
    email = "press@manamesh.org";
  };

  # THE PRESS'S BRANCH, AND HOW OFTEN AN UPDATE IS TAKEN (Daniel, 2026-11-17; press/stage.py,
  # THE GATES). Part 2 pushes each repo's commit to this one branch in that repo and opens
  # one merge request from it; a run that ends without merging closes the request and deletes
  # the branch, so between runs it exists nowhere. It is the old press's name, and no repo
  # protects it or builds from it. `rounds`: a `main` that moves under a run sends the run
  # back to take the update again — this many times in all, then the run ends by name.
  gates = {
    branch = "press/update";
    rounds = 3;
  };

  # HOW FAR PART 2 WALKS ON THIS BOX — the one line that keeps a start from merging, by hand
  # or from the wall (Daniel, 2026-11-18; press/stage.py, HOW FAR A RUN WALKS). The station a
  # run stops after: `gates`, `merge`, or `stage` — the part whole: merged, `main` closed,
  # every box read as staged, which only part 3's reboots end. Part 2's merge and its read of
  # the boxes were proven on the two drill projects, one on each GitLab, with lanes of the
  # drill's own, before the repos below; a drill's roster says `merge` or `stage`
  # (press/README.md, «Firing its sad paths»). The program refuses a word that is no station
  # it is built to stop after, where msa2's system is built. The wall's menu follows this line
  # too: its second row starts part 2 only where it says `stage`, and says the roster stops
  # the part otherwise (Daniel, 2026-11-21; press/feed.py, PART 2'S ANSWER) — a hand's start
  # is not held to that.
  #   It said `gates` between the part's real runs, each of which moved it to `stage` and
  # back — #16's, #17's ladder on an update that moves nothing (the press whole from the
  # wall, 2026-11-27) and probepi's first (D3 of [[pi-consolidation]] #28: "B") — so that no
  # tap staged a morning's update with moves before the first run took what moved during the
  # wait (ADR-0102, decision 10's third step; Daniel, D3 of [[pi-consolidation]] #17). It says
  # `stage` from that first run on, and stays so: the press is built, and the wall runs it
  # whole (Daniel, D3 of [[pi-consolidation]] #13: "A"). So a start by hand —
  # `systemctl start manamesh-press-stage@newest` — merges and stages too.
  through = "stage";

  # AN INPUT THAT IS READ FROM TWO PLACES IS ONE INPUT — each copy, with its home. estate-lib,
  # the code the repos share, lives on the forge; msa2's GitLab keeps a read-only copy that the
  # forge's push mirror feeds, for the repos that live there (nixci's, and forgebee's: the forge
  # cannot hold the config of the box it runs on — ADR-0070 §4, ADR-0096). Part 1 decides such
  # an input once, at its home, and writes a lock that reads the copy only once the copy holds
  # that commit with the same content. The addresses are spelled as a lock's node has them:
  # `git+` and the repo's address, without its branch.
  copies = {
    "git+https://gitlab.manamesh.org/architecture/estate-lib" = "git+https://forge.manamesh.org/architecture/estate-lib";
  };

  # A PIN THAT IS IN TWO REPOS IS ONE PIN — each recipe that follows another, with the one it
  # follows (Daniel, 2026-11-16: the NetBird sidecar is one pin estate-wide). wallbee's Gatus
  # pod runs the sidecar manamesh's pods run, as a recipe of its own in wallbee's repo. The
  # rules decide the sidecar once, in manamesh, by the host agent's version; part 1 then gives
  # wallbee's recipe the same three pin lines, in the same update, and counts the two as one
  # move. A follower is never moved backwards, and one that names another image is held by
  # name (press/pins.py, `same`). Paths are as the repos have them, from each repo's root.
  pins.same = [
    {
      repo = "wallbee";
      path = "app/gatus/sidecar-image.nix";
      as = { repo = "manamesh"; path = "modules/netbird-sidecar-image.nix"; };
    }
  ];

  # WHAT A HAND HOLDS BACK — two lines, each `null` or the reason in a few words (ADR-0102,
  # decisions 10 and 11; Daniel, 2026-11-21). A merge of a line is the whole change, as the
  # schedule's is. It holds from the first run after msa2 has taken that merge until a merge
  # takes it out again: every run in between reads it and writes the reason into its record
  # (press/README.md, «What a hand holds back»). A hold without a reason fails the build —
  # an empty line is never read as no hold.
  #
  #   update   the whole update: part 1 asks nobody and prepares an update that moves
  #            nothing — an empty commit with the stage marker in each repo, the six systems
  #            built from them — for a later part to take. The rebuilt press's first runs
  #            are proven on one (decision 10).
  #   gitlab   GitLab whole: both instances, msa2's runner image and nixci's runner stay
  #            where they are, and everything else moves as on any day. The rules read both
  #            instances' pins, the forge's in forgebee's repo (since 2026-11-29,
  #            [[press-reads-forge-pin]]); this line holds GitLab whatever they read.
  #
  # Neither reds a row nor pages anyone: a hold is a decision, not a fault. The wall says a
  # held update — `held by hand` on its chip, where a quiet morning reads `nothing to move`
  # — and counts GitLab's hold among the held pins. An input has no hold of its own (Daniel,
  # 2026-11-16); a recipe is held by dropping its `trackedTag`, an image line by `# held:
  # <reason>` (update-guide.md).
  #
  # GITLAB WAS HELD from 2026-11-21 (Daniel: landed and left standing; [[pi-consolidation]]
  # #44) to 2026-11-29, when the rebuilt press's first run had taken everything that moved
  # during the wait and took the line out for its last step, GitLab's hop by itself (ADR-0102,
  # decision 10; [[press-after-the-pis]]). The rules read both instances' pins — the forge's in
  # forgebee's repo since 2026-11-29 ([[press-reads-forge-pin]]) — and move GitLab one legal hop
  # at a time from now on, as they always did.
  #
  # THE UPDATE WAS HELD on 2026-12-05, from !2140 to the closing merge of the same session, for
  # msa2's, nas's and kopia's move to NixOS 26.11 ([[release-2611-triangle]]; Daniel's "P"): the
  # release landed by hand under it and part 1 prepared an update that moved nothing, which part 2
  # staged. Part 3 refused that update — a held update names no pins, and its landing bars are
  # read from them ([[press-part3-held-update]]) — and the move went live by `manamesh-press lift
  # --anyway` and part 3 with nothing staged (ADR-0102's amendment of 2026-12-05).
  holds = {
    update = null;
    gitlab = null;
  };

  # The repos part 1 reads, each at `main`: the branch a merge lands on, and the one part 2 will
  # put its own commit on. (msa2, nas and kopia deploy from `deploy`, which the forge's gate
  # moves to `main` after every green pipeline.) A repo's address says which GitLab it is on
  # and which project it is there: the module reads both off it for part 2, which asks that
  # GitLab's API. `merge_token` is `update-press` on that project — a project access token,
  # Maintainer, `api` (press/README.md, «The roster», has the four).
  #
  # `open` is HOW A REPO'S `main` STANDS WHILE IT IS OPEN, as its GitLab's own rule for the
  # branch has it: who may push to it and who may merge into it, in GitLab's levels — 0 no
  # one, 30 Developers, 40 Maintainers. Part 2 closes `main` on each GitLab from its merge
  # on and a hand's lift opens it (press/gitlab.py, HOW A BRANCH STANDS): the lift puts back
  # exactly this, and a merge is refused beforehand where a `main` stands any other way. The
  # four are as each GitLab had them on 2026-11-18, read over the API: the estate's own repo
  # takes no push at all, the three box repos take a Maintainer's. Changing a line here
  # changes nothing on a GitLab by itself: the rule there is changed to match, by hand.
  #
  # `gated_main` says that a repo's boxes take a merge only once the repo's OWN gate has
  # passed on `main` — true of this repo alone: msa2, nas and kopia read `deploy`, which the
  # forge gate's last job moves to `main` after every green pipeline there
  # (ci/forge-gate.yml, `advance-deploy`). Part 2 merges such a repo first and the others
  # only once that pipeline has passed (Daniel, 2026-11-23; press/stage.py, THE MERGE): the
  # gate runs on nixci, and nixci, forgebee and wallbee then build their own systems after
  # it. A red one holds the press with no other repo merged. nixci, forgebee and wallbee
  # take their repo's `main` itself, whatever its pipeline says, so the line is left out
  # there.
  repos = {
    # msa2's own pull pair, `msa2-deploy-pull` on architecture/manamesh (hosts/msa2/configuration.nix).
    # The token that merges is the old press's, which ../press.nix declares.
    manamesh = {
      url = "https://forge.manamesh.org/architecture/manamesh.git";
      token = "forge_deploy_token";
      merge_token = "forge_update_token";
      open = { push = 0; merge = 40; };
      gated_main = true;
    };
    # `msa2-nixcache-pull` on manamesh/nixci: the pair the cache builder read this repo with
    # until nixci left its targets on 2026-11-15. ../press.nix declares the secret, under the
    # name it was minted with.
    # The token that merges is the old press's too (../press.nix).
    nixci = {
      url = "https://gitlab.manamesh.org/manamesh/nixci.git";
      token = "nixcache_token_nixci";
      merge_token = "gitlab_nixci_update_token";
      open = { push = 40; merge = 40; };
    };
    # `msa2-press-read` (deploy token 8) on manamesh/forgebee, msa2's GitLab — minted 2026-11-14.
    # `update-press` (project access token 59) there — minted 2026-11-17.
    forgebee = {
      url = "https://gitlab.manamesh.org/manamesh/forgebee.git";
      token = "press_token_forgebee";
      merge_token = "press_merge_token_forgebee";
      open = { push = 40; merge = 40; };
    };
    # `msa2-press-read` (deploy token 18) on architecture/wallbee, the forge — minted 2026-11-14.
    # `update-press` (project access token 41) there — minted 2026-11-17.
    wallbee = {
      url = "https://forge.manamesh.org/architecture/wallbee.git";
      token = "press_token_wallbee";
      merge_token = "press_merge_token_wallbee";
      open = { push = 40; merge = 40; };
    };
    # `msa2-nixcache-pull` (read_repository) on architecture/probepi, the forge: the pair msa2's cache
    # builder reads this repo with to build probepi's systems (../nixcache.nix declares it).
    # `update-press` (project access token 48) there — minted 2026-11-27, when probepi joined the
    # press ([[probepi-in-the-press]]); `main` as the forge had it that day, read over the API.
    probepi = {
      url = "https://forge.manamesh.org/architecture/probepi.git";
      token = "nixcache_token_probepi";
      merge_token = "press_merge_token_probepi";
      open = { push = 40; merge = 40; };
    };
  };

  # The boxes, in the press's order (ADR-0102, decision 5): nas, kopia, msa2, then nixci, probepi,
  # wallbee, and the forge's box last — probepi in ADR-0101's place for the routers, after nixci and
  # before the watch-tower (Daniel, 2026-11-27, D2 of [[pi-consolidation]] #28). Part 1 builds them in this order and part 3 reboots them in it.
  # Part 2 asks each what it staged, through the press's lane: the command for a box is made
  # where this file is read (../press.nix, `laneOf`), from the address msa2 pins that box's
  # host key for — so a box that joins needs that pin, and none is typed here.
  # Part 2 merges the repos in it too — each repo at its first box, so the estate's own
  # first (Daniel, 2026-11-18: its `main` moves most, and a merge its GitLab refuses there is
  # refused while nothing is merged anywhere).
  # `attr` defaults to nixosConfigurations.<name>.config.system.build.toplevel.
  #
  # `prebuilt`: the box builds no system of its own and takes the one msa2 builds for it whole,
  # under msa2's key — probepi, a Pi 3 (ADR-0078; estate-lib's self-update, THE SYSTEM,
  # READY-BUILT). Part 1 builds its aarch64 system here under emulation like any other and reads
  # no view for it (press/prepare.py, VIEWS); part 2 holds it to that very system, as every box.
  #
  # FOR THE WALL (press/walk.py, THE BOXES; [[press-boxes-after-msa2]]): `away`, what a box's
  # reboot takes away, in the band's few words under its station while it is still ahead — the
  # stills' words of 2026-11-15, taken by Daniel on 2026-11-25 (D5 of [[pi-consolidation]] #59);
  # `wall`, the box the wall's kiosk runs on, and `watch`, the box Gatus runs on — at most one
  # each, never msa2. Part 3 waits a beat before it reboots the wall's box, so that the page on
  # the wall says it goes dark before it does (D2 of #59; ../press.nix, `wallBeatS`), and the
  # page reads a Gatus it cannot reach as expected while the watch-tower's box reboots. A box
  # that moves the wall or Gatus moves these two words with it.
  boxes = [
    { name = "nas"; repo = "manamesh"; }
    { name = "kopia"; repo = "manamesh"; }
    { name = "msa2"; repo = "manamesh"; }
    { name = "nixci"; repo = "nixci"; away = "ci away"; }
    { name = "probepi"; repo = "probepi"; away = "the printers"; prebuilt = true; }
    { name = "wallbee"; repo = "wallbee"; away = "this wall, gatus"; wall = true; watch = true; }
    { name = "forgebee"; repo = "forgebee"; away = "the forge"; }
  ];
}
