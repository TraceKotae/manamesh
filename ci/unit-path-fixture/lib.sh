# ci/unit-path-fixture/lib.sh — the file two seeds source, as deploy-pull and pibuilder-fetch
# source forge-retry.sh: lib_echo needs nothing off a unit's PATH; lib_tar needs tar, which
# seed-library calls and no seed's PATH holds; lib_git needs git, and no seed names it.
lib_echo() { echo "$@"; }
lib_tar() { tar --version; }
lib_git() { git --version; }
