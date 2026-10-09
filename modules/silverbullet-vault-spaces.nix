{ lib, ... }:
# Which SilverBullet space shows which vault — one fact with two readers, an option so that neither
# spells the other's file. hosts/msa2/silverbullet-users.nix, where every space is declared, sets it
# from that declaration; app/obsidianai/container.nix hands it to the vault assistant, which puts an
# `edit` link into the space behind each note it names (app/obsidianai/src/note_links.py,
# [[obsidianai-silverbullet-links]]). So a space's hostname is typed once, and a further synced
# space gets its links with its declaration.
#
# Keyed by the address of the vault's own repo — what an obsidianai profile calls its `git_url` —
# because that is the one name both sides already hold.
{
  options.manamesh.silverbullet.vaultSpaces = lib.mkOption {
    default = { };
    description = "The synced SilverBullet spaces, by the address of the vault repo each one shows.";
    type = lib.types.attrsOf (lib.types.submodule {
      options = {
        url = lib.mkOption {
          type = lib.types.str;
          description = "The space's address, without a trailing slash.";
        };
        subdir = lib.mkOption {
          type = lib.types.str;
          description = "The folder of the vault repo that is the space's root.";
        };
      };
    });
  };
}
