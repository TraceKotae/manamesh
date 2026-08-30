# tests/exit-egress-snakeoil.nix — THROWAWAY WireGuard keypairs for tests/exit-egress.nix.
#
# SNAKEOIL, NOT SECRETS: minted with `wg genkey` on 2026-08-30 for the VM test and used nowhere
# else — they secure four links that exist for two minutes inside three throwaway VMs on one
# workstation. nixpkgs' own wireguard tests commit theirs the same way
# (nixos/tests/wireguard/snakeoil-keys.nix). The exit's REAL Mullvad key lives only in sops
# (app/exit/secrets-container.yaml, decrypted inside the container) and never in any test.
{
  # the opted-in device, on the mesh stub
  phone = {
    privateKey = "KKBvw/BKGwFD3MtyKfYf/Hod16yyPxQchyOC2a3oUVg=";
    publicKey = "2T+URUcPe7VftFBHJ6Zp+zqMPqhcxAyukZcTq7n9vHw=";
  };
  # the exit's mesh side — a WireGuard interface named wt0, standing in for netbird's
  exitWt0 = {
    privateKey = "aAcYPmAOFMSWxtz6lrdy6lGnPd5Wd9Ugq/GZTvfVs0s=";
    publicKey = "pPBw19iHfsd1p58NIuoqF2CDF6NOaD4BUcENQpx6KDw=";
  };
  # the exit's tunnel side — what app/exit/egress.nix configures as mlv0
  exitMlv0 = {
    privateKey = "wEjLKCV6XGmqVIQwCdcPj/KFhTa1rcUErt5LDvAaJ08=";
    publicKey = "KyMS1hbdG2AFDg6yvwscEa8uOUCRBBkdgWBlV28E9BU=";
  };
  # the stub "Mullvad" server
  mullvad = {
    privateKey = "AMDAHxvrpHgarmUbvHFH4D4KT9BFkUifeMAjamA2MU0=";
    publicKey = "/UdA9VF1r3g+NrrNLXmqBZhKi4kV4rMEnbZGhiEkICE=";
  };
}
