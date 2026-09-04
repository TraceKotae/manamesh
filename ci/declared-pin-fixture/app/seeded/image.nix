# Seeded fixture for ci/declared-pin-lint.py — an UNDECLARED SOURCE HASH (session 33's
# git-rev shape): a build that fetches somebody else's source at a typed rev, with no
# `trackedSource` contract and no `# lockstep:` marker on the hash line. The gate runs the
# lint over this root and requires RED naming it; green here means the source-pin tooth is
# gone and the class can grow back one `fetchFromGitHub` at a time.
{ pkgs }:
pkgs.stdenv.mkDerivation {
  pname = "seeded-source";
  version = "1.0.0";
  src = pkgs.fetchFromGitHub {
    owner = "seeded";
    repo = "example";
    rev = "0123456789abcdef0123456789abcdef01234567";
    hash = "sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=";
  };
}
