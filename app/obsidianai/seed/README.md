# obsidianai seed — what a new vault repo starts from

A vault obsidianai works in is a repo under `campaigns/` on gitlab.manamesh.org: the notes
under `vault/`, and at the root the few files that publish them as a site under
`vault.manamesh.org`. The four live ones — obsidianbuddy, manamesh-vault, research-de and
avernus-dm-vault — carry the same set, and a new one starts from it:

| file at the repo's root | where it comes from | what changes in it |
|---|---|---|
| `.gitlab-ci.yml` | [`obsidianbuddy.gitlab-ci.yml`](obsidianbuddy.gitlab-ci.yml), the publish stub | `CAMPAIGN`, `SLUG` and the comment's names |
| `quartz.config.yaml` | [`app/quartz/quartz.config.vault.yaml`](../../quartz/quartz.config.vault.yaml), the vault sites' look | `pageTitle`, the footer link, and the colours if the site has its own |
| `.gitattributes`, `.gitignore`, `.nc-repo-sync` | a live vault repo | nothing — PDFs, images and other files go through Git LFS |
| `vault/index.md` | written for it | the site's front page |

That is how research-de was made on 2026-09-24, from manamesh-vault's first commit
([[obsidianai-research-room]]). A repo with a `quartz.config.yaml` is built by Quartz v5
([`app/quartz/README.md`](../../quartz/README.md)); the publish owns the site's address, so
`baseUrl` in the copy decides nothing. The gate publishes a fixture vault with the same settings
file on every rebuild of the image, so a copy of it builds.

## Steps (they need the mesh and GitLab admin)

1. **Create the project** `campaigns/<repo>` in the estate's GitLab — private, in the same
   group as the other vault repos, so the cross-project `include`, the `pipeline` runner lane
   and the `/var/lib/sites` mount all apply (`docs/runbook-phase8-campaigns.md`, P2.2).
2. **Push the files above** as its first commit on `main`.
3. **Check the access.** research-de needed no member of its own: it was created private, with
   LFS on and `main` protected for Maintainers, and the worker pushes to it as the `campaigns`
   group's bot.
4. **Read the publish:** the push runs the `publish` job alone; when it is green,
   `https://vault.manamesh.org/<slug>/` serves the front page to a peer in `acc_vault`.
5. **The room** is a change in this repo, not in the vault: the vault's profile
   (`config/vault-profiles.yaml`), its prompt, the test pins and its card on the landing page
   (`sites/landing/profiles-vault.yaml`).

## Where obsidianbuddy came from

obsidianbuddy is older than the estate. In June 2026 it was restored from the old GitLab's
backup by a one-off script, `restructure.sh`, which moved the notes under `vault/` and lifted
the vault's Quartz v4 settings (`quartz.config.ts`, `quartz.layout.ts`) to the root. The script
left this folder on 2026-10-03 with the v4 settings it wrote ([[quartz-v5-vault-sites]]); it is
in git's history (`f74ff0e0`). It is not how a vault repo is recovered: the repos live in
GitLab, and GitLab's backup holds them, notes and LFS files alike
([`docs/runbook-backups.md`](../../../docs/runbook-backups.md)) — the old backup is the vault as
it was in June.
