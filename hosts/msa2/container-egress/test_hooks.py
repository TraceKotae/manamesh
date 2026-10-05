"""The chains the module says it installs are the chains its two scripts install.

`manamesh.containerEgress.hooks` is the list the fence's reporter asks the live box for on
every look (hosts/msa2/container-fence-reporter.nix, the row `mesh_container-fence`). It is
written beside the scripts, not derived from them, so the two could part: a chain added to a
script and left off the list would be installed and never watched; a chain on the list that
no script hooks would turn the row red on a healthy box. This suite reads both from the
EVALUATED config and requires them to be the same set, parent and family included.
"""

import os
import re
import unittest


def _env(name):
    value = os.environ.get(name)
    if not value:
        raise AssertionError(
            f"{name} is unset — this suite must be handed the rendered unit scripts and the "
            "module's own list of hooks. It fails loudly rather than skipping."
        )
    return value


def declared():
    hooks = set()
    for item in _env("FENCE_HOOKS").split():
        family, parent, chain = item.split(":")
        hooks.add((family, parent, chain))
    return hooks


def installed():
    """Every `<family> -I <parent> <n> -j MANAMESH-…` in the two rendered scripts."""
    hooks = set()
    for var in ("EGRESS_RULES", "HOST_RULES"):
        with open(_env(var), encoding="utf-8") as fh:
            text = re.sub(r"\\\n\s*", " ", fh.read())
        for family, parent, chain in re.findall(
                r"\b(ip6?tables) -I (\S+) \d+ -j (MANAMESH-[A-Z-]+)", text):
            hooks.add((family, parent, chain))
    return hooks


class TestTheListIsTheScripts(unittest.TestCase):
    def test_every_installed_chain_is_declared_and_every_declared_one_installed(self):
        self.assertEqual(declared(), installed())

    def test_the_list_is_not_empty(self):
        # An empty list on an enabled fence would make the reporter watch nothing; msa2's
        # eval refuses that too (container-fence-reporter.nix's assertion).
        self.assertTrue(declared())

    def test_each_hook_is_tested_before_it_is_inserted(self):
        # `-C` then `-I`: without the test a restart of the unit would stack a second jump,
        # and the reporter's `-C` would still read hooked.
        for var in ("EGRESS_RULES", "HOST_RULES"):
            with open(_env(var), encoding="utf-8") as fh:
                text = re.sub(r"\\\n\s*", " ", fh.read())
            for family, parent, chain in sorted(declared()):
                if f"{family} -I {parent} " not in text or f"-j {chain}" not in text:
                    continue
                if re.search(rf"\b{family} -I {parent} \d+ -j {chain}\b", text):
                    self.assertRegex(text, rf"\b{family} -C {parent} -j {chain}\b")


if __name__ == "__main__":
    unittest.main()
