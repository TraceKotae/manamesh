# The agent box's toolbox (ADR-0095 §8): what every box carries, built with the guest at each landing
# and moved by the press — the box is a template, and nothing is installed into it while a run waits.
#
#   * the CLI at the flake's pin, the store path the assistant's container runs;
#   * the rig's toolbox (app/obsidianai/tools/rig/nix/toolbox.nix, which the rig measured with): the
#     commands the rooms' Bash calls failed on for want of them ([[obsidianai-agent-sandbox]]'s
#     Briefing — awk, python3, which, jq, perl, file, diff, cmp, …), poppler-utils for the CLI's
#     page-range PDF reads, git, and what Claude Code's Bash sandbox is made of on Linux: bubblewrap
#     and socat;
#   * Daniel's additions of 2026-10-23 (C6, "agree as recommended"): curl, node with npm, unzip, xz,
#     zstd and sqlite;
#   * the BPMN commands, `bpmn-layout` and `bpmn-check` (./bpmn; ADR-0095 §8, [[obsidianai-bpmn-layout]]):
#     every box's, named in the Research room's prompt alone (Daniel, 2026-10-26: "D6 every box is
#     fine."); bpmn.io's layout command and linter ride along by their store paths, on no PATH, at the
#     release tags the press moves;
#   * python with the packages the rooms reached for (session 21, Daniel: "build the box before its
#     needed as a kind of template", then "go"): read from the retained transcripts on msa2 on
#     2026-10-23 — daily imported bs4, numpy, matplotlib and PIL, research_de pypdf, fitz (PyMuPDF)
#     and lxml, every try failing on `python3: command not found` — and pandas beside numpy. A
#     package a room needs later is one more line here. What a run installs itself goes into its
#     conversation's storage through squid; compiled code installed that way is not provided for.
#
# The NixOS base adds util-linux (rev, column, findmnt — also on the not-found list), procps, less
# and netcat. The self-test asks for every command and module named in `commands` and `modules`.
{ pkgs }:
rec {
  cli = pkgs.claude-code;

  # The daily room's `todoist` command — app/obsidianai/src/todoist_cli.py. Its token is the run's
  # Todoist stand-in and its address the gateway
  # (TODOIST_API_TOKEN, TODOIST_API_BASE: ./job/box_job.py sets both for a run whose profile names
  # Todoist); any other box has neither, and the gateway refuses it ([[obsidianai-gateway-todoist]]).
  # Isolated (-I): the agent runs it with an environment of its choosing.
  todoist = pkgs.runCommand "obsidianai-box-todoist" { } ''
    install -Dm555 ${../obsidianai/src/todoist_cli.py} $out/bin/todoist
    sed -i "1s|^#!.*|#!${pkgs.python3}/bin/python3 -I|" $out/bin/todoist
    grep -qx "#!${pkgs.python3}/bin/python3 -I" $out/bin/todoist
  '';

  bpmn = import ./bpmn { inherit pkgs; };

  python = pkgs.python3.withPackages (ps: [
    ps.beautifulsoup4
    ps.lxml
    ps.numpy
    ps.matplotlib
    ps.pillow
    ps.pypdf
    ps.pymupdf
    ps.pandas
  ]);

  paths = [
    cli
    pkgs.bash
    pkgs.coreutils
    pkgs.findutils
    pkgs.gnugrep
    pkgs.gnused
    pkgs.gawk
    pkgs.diffutils
    pkgs.gzip
    pkgs.gnutar
    pkgs.which
    pkgs.file
    pkgs.bc
    pkgs.unixtools.xxd
    pkgs.jq
    pkgs.ripgrep
    python
    pkgs.perl
    pkgs.git
    pkgs.poppler-utils
    pkgs.bubblewrap
    pkgs.socat
    pkgs.curl
    pkgs.nodejs
    pkgs.unzip
    pkgs.xz
    pkgs.zstd
    pkgs.sqlite
    todoist
    bpmn.commands
  ];

  # What the self-test asks the box for, by name — a command missing from the agent's PATH, or a
  # module python cannot import, reds the box's row.
  commands = [
    "claude" "bash" "sh" "awk" "sed" "grep" "find" "xargs" "diff" "cmp" "gzip" "gunzip" "tar"
    "which" "file" "bc" "xxd" "jq" "rg" "python3" "perl" "git" "pdftotext" "pdftoppm" "bwrap"
    "socat" "curl" "node" "npm" "npx" "unzip" "xz" "zstd" "sqlite3" "rev" "column" "findmnt"
    "todoist"
  ] ++ bpmn.names;
  modules = [ "bs4" "lxml" "numpy" "matplotlib" "PIL" "pypdf" "fitz" "pandas" ];
}
