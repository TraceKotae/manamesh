#!/usr/bin/env python3
"""omada_stats — pull network stats out of the Omada OC200 as a stable JSON snapshot.

Stdlib only (matches the games-control / hoststats house style: no deps to package
on msa2 or the Pi).

Auth is the Open API `client_credentials` grant. TLS is a self-signed TP-Link cert,
so it is PINNED by SHA-256 of the DER certificate — never verify=False. The pin is
checked after the handshake but BEFORE any request bytes are sent, so a swapped cert
never sees the token.

⭐ EVERY call below works at the Open API app's **Viewer** role, and it must stay that
way. The controller admin password is held physically (sealed, with intrusion
detection) and deliberately not stored on the estate, which makes this token the ONLY
remote door into the router/controller/switch triangle — and the Open API's write
surface behind it includes FIRMWARE INSTALL and per-port PoE power. Adding one call
that 403s at Viewer is therefore not a small thing: it argues for re-elevating the app
and re-opening that door. A test pins this by refusing any request the fake controller
does not expect; see the `/gateways/{mac}` guard below for the case that already
happened.

WAN throughput does NOT come from the controller — no Open API version exposes it
(verified on 5.14.26.23 and 6.2.14.11). It comes from the gateway's SNMP counters.
See docs/runbook-omada-stats.md for how the WAN interface was identified and why the
obvious-looking candidate is wrong.

The OC200 is a small ARM box, so a snapshot is deliberately frugal with it (measured
2026-08-02: a TLS handshake to it costs ~60 ms, a request on an open connection
~1.4 ms). Three things keep it that way, and all three are visible in the snapshot's
`timing` block so a regression shows up in the data rather than in a hunch:
  * ONE connection per run, reused for every call
  * the access token is cached BETWEEN runs (--token-cache), not re-minted each time
  * the controller half of the snapshot is only refetched every --inventory-max-age;
    in between, a run is SNMP against the gateway and nothing else

Modes:
  --show-pin    print the controller's current cert fingerprint (no auth needed)
  --discover    fetch the controller's own Swagger spec + probe endpoints, so the
                endpoint set is read off THIS firmware rather than guessed
  --snapshot    emit the stable stats snapshot (default)
  --wan         WAN throughput right now, via SNMP only (no controller credentials)
  --raw PATH    fetch one arbitrary API path (debugging)
  --strangers   page Daniel on ntfy when a device control/lan/members.nix does not name
                is on HouseWiFi (36) or network 31 (`lan-stranger`, hourly; LAN #15)

Config comes from the environment (or an --env-file of KEY=VALUE lines):
  OMADA_HOST             the controller, 192.168.0.2
  OMADA_ID               the omadacId
  OMADA_CLIENT_ID        Open API app client id
  OMADA_CLIENT_SECRET    Open API app client secret
  OMADA_CERT_SHA256      pinned cert fingerprint (hex, colons optional)
  OMADA_SNMP_HOST        the GATEWAY's canonical management address (192.168.0.1) —
                         durable across the querying host moving ports/VLANs. The
                         router also answers on every subnet leg it serves, so the
                         querying host's own gateway (e.g. 192.168.28.1) works as a
                         fallback. Reachable from msa2 since ADR-0063.
  OMADA_SNMP_USER        SNMPv3 user (authNoPriv, MD5)
  OMADA_SNMP_AUTH_PASS   SNMPv3 auth passphrase
  OMADA_SNMP_WAN_IFNAME  the WAN interface's NAME (default eth0) — the IDENTITY.
                         Verified against ifDescr on every run; on mismatch the
                         table is re-walked and the index re-resolved in the same
                         run (the gateway renumbers ifIndexes on firmware upgrades
                         it installs unattended — see resolve_wan_ifindex)
  OMADA_SNMP_WAN_IFINDEX seed ifIndex used before a previous snapshot exists
                         (default 2 = eth0 on gateway fw 1.2.1); a hint, never
                         the identity
  OMADA_SNMP_INTERVAL    minimum sampling window in seconds (default 30)
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

SCHEMA = "omada-stats/v1"
# Daily WAN capacity baseline (hosts/msa2/speedtest.nix) — embedded into the
# snapshot so the hub's saturation colors need no extra route.
SPEEDTEST_LATEST = "/var/lib/speedtest/latest.json"
TIMEOUT = 10

# ⚠ NEVER add `…/sites/{siteId}/internet` to a snapshot. On controller 6.2 that
# endpoint returns wanPortSettings.wanPortIpv4Setting.ipv4Pppoe with the ISP PPPoE
# username AND password in CLEARTEXT. It is config, not telemetry, and it would put
# ISP credentials into every stored snapshot and every dashboard response.
#
# ⚠ NEVER re-add `…/sites/{siteId}/gateways/{mac}` either — this one is a scar, not a
# hypothetical. Viewer cannot read it (errorCode -1005 "Operation forbidden"), so the
# app was ELEVATED above Viewer on 2026-08-01 to unlock it, hunting live WAN throughput.
# The hunt failed: the endpoint is config-only (portConfigs pvid/duplex + `temp`), and
# throughput came from the gateway's SNMP counters instead. What the elevation actually
# bought was `temp` — one "39 °C" on a wall panel — because `showModel`/`uptime` are
# already in the Viewer-readable `/devices` list and `firmwareVersion` was never shown.
# There is no SNMP fallback: the ER7412-M2 implements neither ENTITY-SENSOR-MIB nor
# ENTITY-MIB, and its TP-Link enterprise tree exposes nothing thermal (probed 2026-08-03).
# So the gateway temperature is simply gone, by decision — an always-on credential on the
# network's control plane is not worth a temperature reading.


class OmadaError(RuntimeError):
    pass


class CertPinError(OmadaError):
    """The controller presented a certificate that does not match the pin."""


# ---------------------------------------------------------------- transport


class Controller:
    """A pinned HTTPS connection to the controller, with Open API token handling.

    ONE connection per run, reused for every call. The OC200 is a small ARM box and
    a fresh handshake is expensive on it: measured against 192.168.0.2 on 2026-08-02,
    a TLS handshake costs ~60 ms while a request on an already-open connection costs
    ~1.4 ms. The first version of this class opened (and closed) a connection per
    call, which spent ~360 ms of controller crypto every two minutes for nothing.
    """

    def __init__(self, host: str, omadac_id: str, client_id: str,
                 client_secret: str, cert_sha256: str | None,
                 token_cache: str | None = None):
        self.host = host
        self.omadac_id = omadac_id
        self.client_id = client_id
        self.client_secret = client_secret
        self.pin = _normalise_pin(cert_sha256) if cert_sha256 else None
        self.token_cache = token_cache
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._conn: http.client.HTTPSConnection | None = None
        # Cheap self-measurement, emitted in the snapshot's `timing` block: the point
        # of the connection reuse and the token cache is that these numbers stay low,
        # and a claim nobody can see from the outside is a claim nobody checks.
        self.calls = 0
        self.handshakes = 0
        self.api_seconds = 0.0

    # -- TLS ---------------------------------------------------------------

    def _connect(self) -> http.client.HTTPSConnection:
        # Refuse before opening a socket: with no pin there is no way to establish
        # the controller's identity, so connecting at all is pointless.
        if self.pin is None:
            raise CertPinError(
                "no certificate pin configured. Run with --show-pin and set "
                "OMADA_CERT_SHA256 to the printed value."
            )

        # The cert is self-signed and its own trust anchor, so chain/hostname
        # verification is meaningless here; the pin is what provides identity.
        # Expiry is deliberately not enforced either — a pinned self-signed cert
        # that outlives its notAfter is no weaker than it was the day before.
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        conn = http.client.HTTPSConnection(self.host, 443, timeout=TIMEOUT, context=ctx)
        conn.connect()

        der = conn.sock.getpeercert(binary_form=True)
        if der is None:  # pragma: no cover — only if the peer sends no cert at all
            conn.close()
            raise CertPinError("controller presented no certificate")
        actual = hashlib.sha256(der).hexdigest()

        if actual != self.pin:
            conn.close()
            raise CertPinError(
                "certificate pin MISMATCH — refusing to send credentials.\n"
                f"  expected {self.pin}\n"
                f"  actual   {actual}\n"
                "If the controller legitimately rotated its cert (it regenerates on "
                "expiry), re-pin with --show-pin after confirming out-of-band."
            )
        self.handshakes += 1
        return conn

    def _live(self) -> http.client.HTTPSConnection:
        """The run's one connection, opened (and PINNED) on first use.

        ⭐ The `sock is None` test is a SECURITY check, not tidiness. When the peer
        has closed a keep-alive socket, http.client silently re-dials inside
        request() — and a silent re-dial is an UNPINNED handshake, which is the one
        thing this class exists to prevent. Dropping the reference forces the next
        call back through _connect(), where the fingerprint is checked before any
        request bytes are sent.
        """
        if self._conn is not None and self._conn.sock is None:
            self._conn = None
        if self._conn is None:
            self._conn = self._connect()
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except OSError:  # pragma: no cover — closing an already-dead socket
                pass
            self._conn = None

    def peer_fingerprint(self) -> tuple[str, str]:
        """(sha256_hex, notAfter) of the cert currently served. No pin required."""
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        conn = http.client.HTTPSConnection(self.host, 443, timeout=TIMEOUT, context=ctx)
        try:
            conn.connect()
            der = conn.sock.getpeercert(binary_form=True)
            # getpeercert() only decodes fields when verification is on, so the
            # human-readable notAfter is not available here; the DER hash is.
            return hashlib.sha256(der).hexdigest(), ""
        finally:
            conn.close()

    # -- HTTP --------------------------------------------------------------

    def _request(self, method: str, path: str, *, body: Any = None,
                 headers: dict[str, str] | None = None) -> tuple[int, Any]:
        hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
        hdrs.update(headers or {})
        payload = json.dumps(body).encode() if body is not None else None

        # Two attempts, because a pooled connection can be closed by the peer between
        # our last read and this write — indistinguishable from a real failure until
        # it is retried. Everything here is a GET or the token POST, so a repeat is
        # harmless. CertPinError is NOT caught: a swapped certificate must abort the
        # run, never trigger a retry loop against an unverified controller.
        started = time.monotonic()
        try:
            for attempt in (1, 2):
                conn = self._live()
                try:
                    conn.request(method, path, body=payload, headers=hdrs)
                    resp = conn.getresponse()
                    raw = resp.read()
                except (http.client.HTTPException, OSError):
                    self.close()
                    if attempt == 2:
                        raise
                    continue
                self.calls += 1
                try:
                    return resp.status, json.loads(raw)
                except (ValueError, UnicodeDecodeError):
                    return resp.status, raw[:2000].decode("utf-8", "replace")
            raise OmadaError(f"{method} {path} failed after a reconnect")  # pragma: no cover
        finally:
            self.api_seconds += time.monotonic() - started

    # -- auth --------------------------------------------------------------

    # ⭐⭐ A DEAD TOKEN ARRIVES AS HTTP 200. Learned the hard way on 2026-08-03: lowering
    # the Open API app's role from Administrator to Viewer REVOKED the outstanding
    # access token, and the controller reported that not as 401 but as a 200 whose body
    # read {"errorCode": -44112, "msg": "The access token has expired. Please
    # re-initiate the refreshToken process..."}. Because the retry only looked at the
    # HTTP status, `get()` raised instead of re-minting — and since the CACHED token was
    # the dead one, every single timer tick failed the same way until the cache reached
    # its own expiry. One failed unit turns hosts_msa2 red, which parks the update train.
    #
    # So the re-auth trigger has to read the body as well as the status. Anything that
    # means "this token is no good, get another" belongs in this set.
    TOKEN_DEAD_CODES = frozenset({-44112})

    @classmethod
    def _token_is_dead(cls, status: int, data: Any) -> bool:
        if status == 401:
            return True
        return (isinstance(data, dict)
                and data.get("errorCode") in cls.TOKEN_DEAD_CODES)

    # The cache file names the credential it belongs to by hash, never by value, so
    # rotating the client secret (or re-pointing at another controller) invalidates
    # it without the file ever carrying the secret itself.
    def _cache_key(self) -> str:
        return hashlib.sha256(f"{self.host}\0{self.client_id}".encode()).hexdigest()[:16]

    def _load_cached_token(self) -> None:
        """Adopt a still-valid token from a previous run, if there is one.

        ⚠ CREDENTIAL AT REST. This token is not telemetry-grade: it can read
        `…/sites/{id}/internet`, which returns the ISP PPPoE password in cleartext.
        The unit therefore points --token-cache at /run (tmpfs, 0700, root) and
        NEVER at /var/lib/omada-stats — that directory is bind-mounted into the hub
        pod, and "the pod holds no tokens" is a design invariant of app/hub.
        """
        if not self.token_cache:
            return
        try:
            with open(self.token_cache) as fh:
                cached = json.load(fh)
        except (OSError, ValueError):
            return
        if not isinstance(cached, dict) or cached.get("key") != self._cache_key():
            return
        expires_at = cached.get("expires_at")
        token = cached.get("token")
        if isinstance(token, str) and isinstance(expires_at, (int, float)) \
                and time.time() < expires_at:
            self._token, self._token_expires_at = token, float(expires_at)

    def _store_token(self) -> None:
        if not self.token_cache or not self._token:
            return
        payload = json.dumps({"key": self._cache_key(), "token": self._token,
                              "expires_at": self._token_expires_at})
        tmp = f"{self.token_cache}.tmp"
        try:
            # 0600 from the moment it exists — never chmod after writing.
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(payload)
            os.replace(tmp, self.token_cache)
        except OSError:
            pass  # no cache dir (a hand-run outside the unit) — in-process only

    def _forget_token(self) -> None:
        self._token = None
        self._token_expires_at = 0.0
        if self.token_cache:
            try:
                os.unlink(self.token_cache)
            except OSError:
                pass

    def token(self) -> str:
        if not self._token:
            self._load_cached_token()
        if self._token and time.time() < self._token_expires_at:
            return self._token

        path = "/openapi/authorize/token?" + urlencode({"grant_type": "client_credentials"})
        status, data = self._request("POST", path, body={
            "omadacId": self.omadac_id,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        })
        if status != 200 or not isinstance(data, dict) or data.get("errorCode") != 0:
            raise OmadaError(f"token request failed (HTTP {status}): {_scrub(data)}")

        result = data.get("result") or {}
        self._token = result.get("accessToken")
        if not self._token:
            raise OmadaError(f"token response had no accessToken: {_scrub(data)}")
        # Refresh a minute early so a long poll can't straddle the expiry.
        self._token_expires_at = time.time() + max(60, int(result.get("expiresIn", 7200))) - 60
        self._store_token()
        return self._token

    def get(self, path: str, **params: Any) -> Any:
        """GET an Open API path. Re-mints once if the token turns out to be dead."""
        if params:
            path = f"{path}?{urlencode(params)}"
        for attempt in (1, 2):
            hdr = {"Authorization": f"AccessToken={self.token()}"}
            status, data = self._request("GET", path, headers=hdr)
            if self._token_is_dead(status, data) and attempt == 1:
                # Expired or revoked — drop the CACHED copy too, or every run until the
                # cache's own expiry would re-present the same dead token before retrying.
                self._forget_token()
                continue
            if status != 200:
                raise OmadaError(f"GET {path} -> HTTP {status}: {_scrub(data)}")
            if isinstance(data, dict) and data.get("errorCode") not in (0, None):
                raise OmadaError(f"GET {path} -> {_scrub(data)}")
            return data.get("result") if isinstance(data, dict) and "result" in data else data
        raise OmadaError(f"GET {path} failed after re-auth")  # pragma: no cover

    def api_base(self) -> str:
        return f"/openapi/v1/{self.omadac_id}"


# ---------------------------------------------------------------- SNMP (WAN rate)

# The Open API exposes NO live throughput on any controller version tested (5.14.26.23
# and 6.2.14.11), so the WAN rate comes from the gateway's SNMP interface counters.
#
# WAN interface = eth0, established empirically and RE-PROVEN per firmware:
#   * download traffic ENTERS on eth0, which is what makes eth0 the WAN side
#     (eth1 mirrors it toward the LAN);
#   * confirm-by-load 2026-08-31 (fw 1.2.1): a ~100/39 Mbit cfspeedtest moved 119 MB
#     each way by msa2's own NIC counters; eth0 logged 123 in / 121 MB out (+3%/+1%,
#     PPPoE+ethernet overhead).
# `pe-wan1_poe` is the interface that actually holds the public IP, but its counters
# are bypassed by hardware flow offload: 2 MB of that same 119 MB transfer (~57x
# under; ~50x measured 2026-08-02 on the previous firmware). Do NOT switch to it
# because it "looks like" the WAN — and do NOT trust a low-rate passive sample to
# vouch for it: offload only engages on fast flows, so below ~3 Mbit its counters
# track reality convincingly (they fooled exactly that comparison on 2026-08-31,
# until the load test).
#
# ⭐ The ifIndex is FIRMWARE-COUPLED, and the gateway takes firmware unattended: the
# 2026-08-31 upgrade to 1.2.1 renumbered the whole table. The old firmware offset
# IF-MIB indices by +1024 relative to IP-MIB's ipAdEntIfIndex (eth0 = 1026); 1.2.1
# aligned the two (eth0 = 2). That is why the NAME is the identity here and the
# number only a seed: resolve_wan_ifindex() verifies the name every run and
# re-resolves the index when the table moves. A renumbering that removes the name
# entirely (gateway replaced) still degrades loudly — and the LOAD TEST in
# docs/runbook-omada-stats.md ("Re-deriving the WAN interface") stays the only
# valid assay of WHICH name to trust, per the offload note above.
WAN_IFNAME = "eth0"
WAN_IFINDEX = 2
SNMP_OIDS = {"in": "IF-MIB::ifHCInOctets", "out": "IF-MIB::ifHCOutOctets"}
COUNTER64 = 1 << 64


class SnmpError(OmadaError):
    pass


def _snmp_get(host: str, user: str, auth_pass: str, oid: str) -> int:
    if not shutil.which("snmpget"):
        raise SnmpError("snmpget not found — net-snmp must be on PATH")
    # The passphrase rides snmpget's argv, so it is world-readable in /proc for the
    # milliseconds each query runs. Accepted: msa2 has no untrusted local users (and
    # containers can't see host PIDs), the credential is a LAN-scoped read-only
    # telemetry user, and the alternative — an snmp.conf with defAuthPassphrase — is
    # booby-trapped here because THIS passphrase contains '#', net-snmp's config
    # comment character. Do not "harden" this into a truncated-passphrase outage.
    cmd = ["snmpget", "-v3", "-l", "authNoPriv", "-u", user, "-a", "MD5",
           "-A", auth_pass, "-Oqv", "-t", "3", "-r", "1", host, oid]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        # `from None`, deliberately: TimeoutExpired carries the full argv —
        # passphrase included — and a chained cause prints RAW in any traceback
        # (the obsidianai git_ops lesson, 2026-08-30). A test pins the formatted
        # traceback clean.
        raise SnmpError(f"SNMP timeout querying {host}") from None
    text = (out.stdout or out.stderr).strip()
    if out.returncode != 0 or not text.isdigit():
        # Never echo the command: it carries the auth passphrase.
        raise SnmpError(f"SNMP query for {oid} failed: {text[:160]}")
    return int(text)


def _snmp_get_str(host: str, user: str, auth_pass: str, oid: str) -> str | None:
    """One string-valued GET. Returns None when the instance does not exist.

    The gateway reports a missing instance as ORDINARY OUTPUT ("No Such Instance
    currently exists at this OID", exit 0), never as an error — treated as a value,
    a stale ifIndex would masquerade as an interface name.
    """
    if not shutil.which("snmpget"):
        raise SnmpError("snmpget not found — net-snmp must be on PATH")
    cmd = ["snmpget", "-v3", "-l", "authNoPriv", "-u", user, "-a", "MD5",
           "-A", auth_pass, "-Oqv", "-t", "3", "-r", "1", host, oid]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        raise SnmpError(f"SNMP timeout querying {host}") from None  # argv carries the passphrase
    text = (out.stdout or out.stderr).strip().strip('"')
    if out.returncode != 0:
        raise SnmpError(f"SNMP query for {oid} failed: {text[:160]}")
    if text.startswith("No Such Instance") or text.startswith("No Such Object"):
        return None
    return text


def _snmp_walk_descr(host: str, user: str, auth_pass: str) -> dict[int, str]:
    """ifIndex -> ifDescr for the whole table. Only called to (re-)resolve."""
    if not shutil.which("snmpwalk"):
        raise SnmpError("snmpwalk not found — net-snmp must be on PATH")
    cmd = ["snmpwalk", "-v3", "-l", "authNoPriv", "-u", user, "-a", "MD5",
           "-A", auth_pass, "-t", "3", "-r", "1", host, "IF-MIB::ifDescr"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise SnmpError(f"SNMP timeout walking ifDescr on {host}") from None
    if out.returncode != 0:
        raise SnmpError(f"ifDescr walk failed: {(out.stderr or out.stdout).strip()[:160]}")
    table: dict[int, str] = {}
    for line in out.stdout.splitlines():
        m = re.match(r"\S+\.(\d+) = (?:STRING: )?(.+)$", line.strip())
        if m:
            table[int(m.group(1))] = m.group(2).strip().strip('"')
    if not table:
        raise SnmpError("ifDescr walk returned no rows")
    return table


def _wan_name_matches(descr: str, name: str) -> bool:
    """The identity rule: exact, or the last path component — fw 1.2.1 prefixes a
    VRF-style 'default/' that a future firmware may drop or rename."""
    return descr == name or descr.endswith(f"/{name}")


def resolve_wan_ifindex(host: str, user: str, auth_pass: str, name: str,
                        hint: int) -> tuple[int, str, int | None]:
    """(ifindex, ifDescr, resolved_from) for the interface NAMED `name`.

    ⭐ The NAME is the identity; any pinned NUMBER is only a hint. The gateway
    reassigns ifIndexes on firmware upgrades it installs unattended (measured
    2026-08-31: the whole table renumbered, eth0 1026 -> 2), which gives a bare
    number two failure modes: the LOUD one (the OID vanishes — 12 h of blank wall
    dials that day) and the QUIET one — a renumbering that seats a DIFFERENT
    interface at the pinned number, turning the WAN dials into plausible garbage
    with nothing red anywhere. So every run spends one GET verifying
    ifDescr.<hint> against the name, and walks the table to re-resolve only on
    disagreement. `resolved_from` is None when the hint verified, else the hint
    it replaced — callers surface it, because a SILENT self-heal would hide the
    very event (a firmware move) it exists to survive.

    Absent name (gateway replaced) and ambiguous name both raise: picking an
    interface by guesswork is how the wrong counter gets trusted. The runbook's
    load test remains the only assay of WHICH name deserves trust.
    """
    descr = _snmp_get_str(host, user, auth_pass, f"IF-MIB::ifDescr.{hint}")
    if descr is not None and _wan_name_matches(descr, name):
        return hint, descr, None
    table = _snmp_walk_descr(host, user, auth_pass)
    matches = [(i, d) for i, d in sorted(table.items()) if _wan_name_matches(d, name)]
    if len(matches) == 1:
        idx, d = matches[0]
        return idx, d, hint
    if not matches:
        raise SnmpError(
            f"WAN interface {name!r} is not in the gateway's ifDescr table "
            f"(gateway replaced?) — re-derive per the runbook. Table: "
            + ", ".join(sorted(table.values()))[:300])
    raise SnmpError(f"WAN interface name {name!r} is ambiguous on this gateway: "
                    + ", ".join(f"{i}={d}" for i, d in matches))


def wan_rate(host: str, user: str, auth_pass: str, ifindex: int,
             interval: float, descr: str = "eth0") -> dict[str, Any]:
    """Sample the WAN counters and return the throughput over the sampled window.

    The gateway refreshes these counters only every ~10-17s (measured), so a short
    fixed window can straddle a single refresh period and read a delta of zero —
    indistinguishable from a genuinely idle link. Instead of sleeping a fixed
    interval, poll until the counters actually move, and only conclude "zero" once
    they have stayed put well past the refresh period.
    """
    def sample() -> tuple[float, int, int]:
        # Timestamp between the two reads so the interval brackets both counters.
        a = _snmp_get(host, user, auth_pass, f"{SNMP_OIDS['in']}.{ifindex}")
        t = time.monotonic()
        b = _snmp_get(host, user, auth_pass, f"{SNMP_OIDS['out']}.{ifindex}")
        return t, a, b

    # Wait at least `interval`, then keep going (to a hard cap) until the counters
    # move, so the window always spans a real refresh.
    max_wait = max(interval * 2, 60.0)
    t0, in0, out0 = sample()
    t1, in1, out1 = t0, in0, out0
    while True:
        time.sleep(3)
        t1, in1, out1 = sample()
        elapsed = t1 - t0
        moved = (in1 != in0) or (out1 != out0)
        if elapsed >= interval and moved:
            break
        if elapsed >= max_wait:
            break  # genuinely idle, or the agent has stopped updating

    dt = t1 - t0
    if dt <= 0:  # pragma: no cover — monotonic clock going backwards
        raise SnmpError("non-positive sampling interval")

    def delta(new: int, old: int) -> int:
        # 64-bit counters realistically never wrap, but a gateway reboot resets them
        # to zero, which would otherwise surface as a huge negative rate.
        return new - old if new >= old else new + COUNTER64 - old if new < old < COUNTER64 else 0

    d_in, d_out = delta(in1, in0), delta(out1, out0)
    if in1 < in0 or out1 < out0:
        d_in = d_out = 0  # counter reset (gateway reboot) — report zero, not garbage

    return {
        "source": "snmp",
        # The ifDescr string as READ from the gateway this run (resolve_wan_ifindex),
        # not a constant — so the snapshot always names the counter it measured.
        "interface": descr,
        "ifindex": ifindex,
        "sample_seconds": round(dt, 2),
        # True only if the counters never moved: the link really was idle for the
        # whole window. Distinguishes a real zero from a too-short sample.
        "counters_static": d_in == 0 and d_out == 0,
        "down_bps": round(d_in * 8 / dt),
        "up_bps": round(d_out * 8 / dt),
        "down_bytes_per_s": round(d_in / dt),
        "up_bytes_per_s": round(d_out / dt),
        "counters": {"in_octets": in1, "out_octets": out1},
    }


# ---------------------------------------------------------------- helpers


def _normalise_pin(value: str) -> str:
    return value.replace(":", "").replace(" ", "").strip().lower()


def _scrub(data: Any) -> str:
    """Render an API payload for an error message without leaking the secret."""
    text = json.dumps(data) if not isinstance(data, str) else data
    for secret in filter(None, (os.environ.get("OMADA_CLIENT_SECRET"),
                                os.environ.get("OMADA_CLIENT_ID"))):
        text = text.replace(secret, "***")
    return text[:600]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _pick(d: dict, *names, default=None):
    """First present key among `names` — the Open API is inconsistent about casing."""
    for n in names:
        if isinstance(d, dict) and d.get(n) is not None:
            return d[n]
    return default


def _rows(result: Any) -> list[dict]:
    """Unwrap the paged `{data:[...]}` envelope the Open API uses for lists."""
    if isinstance(result, dict):
        for key in ("data", "list", "records"):
            if isinstance(result.get(key), list):
                return result[key]
        return []
    return result if isinstance(result, list) else []


def _choose_site(ctrl: "Controller", site_filter: str | None) -> dict:
    """The site by name or id — the first one when no filter is given."""
    sites = _rows(ctrl.get(f"{ctrl.api_base()}/sites", page=1, pageSize=100))
    for s in sites:
        name = _pick(s, "name", "siteName")
        if site_filter is None or site_filter in (name, _pick(s, "siteId", "id")):
            return s
    raise OmadaError(f"no site matched {site_filter!r}; saw {[_pick(s,'name') for s in sites]}")


# ---------------------------------------------------------------- modes


def mode_show_pin(ctrl: Controller) -> int:
    fp, _ = ctrl.peer_fingerprint()
    print(f"host            {ctrl.host}")
    print(f"cert sha256     {fp}")
    print()
    print("Set this as the pin:")
    print(f"  OMADA_CERT_SHA256={fp}")
    return 0


def mode_raw(ctrl: Controller, path: str) -> int:
    if not path.startswith("/"):
        path = f"{ctrl.api_base()}/{path.lstrip('/')}"
    print(json.dumps(ctrl.get(path), indent=2))
    return 0


def mode_discover(ctrl: Controller) -> int:
    """Read the endpoint set off this controller rather than guessing it."""
    # Authenticate up front and let a failure propagate. The per-probe handlers
    # below deliberately swallow errors so one dead endpoint can't hide the rest —
    # which would otherwise turn a bad-credentials run into an empty report that
    # reads as "this firmware serves nothing". Auth must fail loudly instead.
    ctrl.token()

    out: dict[str, Any] = {"host": ctrl.host, "collected_at": _now()}

    # 1. The controller serves its own Swagger spec — authoritative for this firmware.
    spec_paths: list[str] = []
    for candidate in ("/openapi/v3/api-docs", "/openapi/v2/api-docs"):
        try:
            spec = ctrl.get(candidate)
        except OmadaError:
            continue
        if isinstance(spec, dict) and isinstance(spec.get("paths"), dict):
            out["spec_source"] = candidate
            out["spec_title"] = (spec.get("info") or {}).get("title")
            for p, methods in sorted(spec["paths"].items()):
                if isinstance(methods, dict) and "get" in methods:
                    summary = (methods["get"] or {}).get("summary", "")
                    spec_paths.append(f"{p}  —  {summary}".rstrip(" —"))
            break
    out["get_endpoints"] = spec_paths
    out["get_endpoint_count"] = len(spec_paths)

    # 2. Sites — needed for every site-scoped call, and proves the token works.
    try:
        sites = _rows(ctrl.get(f"{ctrl.api_base()}/sites", page=1, pageSize=100))
        out["sites"] = [{"siteId": _pick(s, "siteId", "id"),
                         "name": _pick(s, "name", "siteName")} for s in sites]
    except OmadaError as exc:
        out["sites_error"] = str(exc)

    # 3. Probe the endpoints the dashboard card actually needs, and record which
    #    ones this firmware answers — the guessing stops here.
    site_id = (out.get("sites") or [{}])[0].get("siteId")
    if site_id:
        base = f"{ctrl.api_base()}/sites/{site_id}"
        probes = {
            "devices": (f"{base}/devices", {}),
            "clients": (f"{base}/clients", {"page": 1, "pageSize": 1}),
            "gateways": (f"{base}/gateways", {}),
            "dashboard/overview-diagram": (f"{base}/dashboard/overview-diagram", {}),
            "dashboard/network-summary": (f"{base}/dashboard/network-summary", {}),
            "statistics": (f"{base}/statistics", {}),
        }
        results = {}
        for label, (path, params) in probes.items():
            try:
                data = ctrl.get(path, **params)
                rows = _rows(data)
                results[label] = {
                    "ok": True,
                    "rows": len(rows) if rows else None,
                    "sample_keys": sorted(rows[0].keys())[:25] if rows else (
                        sorted(data.keys())[:25] if isinstance(data, dict) else None),
                }
            except OmadaError as exc:
                results[label] = {"ok": False, "error": str(exc)[:200]}
        out["probes"] = results

    print(json.dumps(out, indent=2))
    return 0


# Device `status` is an int enum. 1 == connected is confirmed live against all three
# adopted devices; the rest are left as raw ints rather than guessed at.
STATUS_CONNECTED = 1

# A client is counted as on Wi-Fi by its own `wireless` flag, never by `connectType`. On
# controller 6.2.14.11 `connectType` is 0 for the guest Wi-Fi, 1 for the other Wi-Fi networks
# and 2 for a wire: until 2026-11-30 this counted 0 as "wireless", so `clients.wireless` was the
# guest Wi-Fi alone — 5 of 13 on that day, against overview-diagram's own 13
# ([[omada-stats-wireless-count]]). Every row carries `wireless`, true on each Wi-Fi row.

_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}([:-][0-9A-Fa-f]{2}){5}$")


def talker_name(t: dict) -> Any:
    """Best human-readable name for a client row (wall dashboard, 2026-08-01).

    Omada defaults an unnamed client's `name` to its MAC (wifi guests mostly),
    and hostName can be missing — the wall should say WHO, so a MAC-shaped
    candidate loses to the IP (the subnet at least places the device: .35.x =
    guest wifi). The MAC stays as the last resort rather than an empty cell.
    """
    for cand in (t.get("hostName"), t.get("name")):
        if cand and not _MAC_RE.match(str(cand)):
            return cand
    return t.get("ip") or t.get("name")


def _emit(payload: dict[str, Any], output: str | None) -> None:
    """stdout, or an atomic replace so a reader never sees a half-written file."""
    text = json.dumps(payload, indent=2)
    if not output:
        print(text)
        return
    tmp = f"{output}.tmp"
    with open(tmp, "w") as fh:
        fh.write(text + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, output)


# The controller half of a snapshot: inventory and counts, not rates. These keys are
# carried over verbatim from the previous file while they are young enough (see
# _reusable_inventory), which is what lets most runs touch the OC200 not at all.
INVENTORY_KEYS = ("site", "devices", "overview", "clients")

# How old a carried-over inventory may be before the controller is asked again.
INVENTORY_MAX_AGE = 300


def _read_snapshot(path: str | None) -> dict | None:
    """Our own previous output, if it is there and parses."""
    if not path:
        return None
    try:
        with open(path) as fh:
            prev = json.load(fh)
    except (OSError, ValueError):
        return None
    return prev if isinstance(prev, dict) else None


def _age_seconds(stamp: Any) -> float | None:
    if not isinstance(stamp, str):
        return None
    try:
        when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:  # pragma: no cover — _now() always writes an offset
        when = when.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - when).total_seconds()


def _wan_ifindex_hint(prev: dict | None) -> int:
    """The last run's resolved index — the number most likely still right — else
    the configured seed. Only ever a HINT: resolve_wan_ifindex verifies it by name
    before a single counter is read."""
    wan = (prev or {}).get("wan")
    if isinstance(wan, dict) and isinstance(wan.get("ifindex"), int):
        return wan["ifindex"]
    return int(os.environ.get("OMADA_SNMP_WAN_IFINDEX", WAN_IFINDEX))


def _reusable_inventory(prev: dict | None, max_age: float) -> dict | None:
    """The previous run's controller half, if it is young enough to serve again.

    WHY: the OC200 is a small ARM box, and none of this moves fast enough to be worth
    asking for every two minutes — device list, PoE draw, gateway temperature, client
    counts. The WAN rate does move that fast, but it comes from the GATEWAY over SNMP
    and costs the controller nothing. So the snapshot keeps its 2-minute beat while
    the controller gets asked once per `max_age`.

    Refuses a partial or pre-split file (no inventory_at, missing keys), so the first
    run after a deploy re-fetches rather than shipping half a snapshot.
    """
    if not prev or max_age <= 0:
        return None
    age = _age_seconds(prev.get("inventory_at"))
    if age is None or age < 0 or age > max_age:
        return None
    if any(key not in prev for key in ("site", "devices", "overview", "clients")):
        return None
    return {key: prev[key] for key in INVENTORY_KEYS if key in prev}


def _finish_snapshot(ctrl: Controller, snap: dict[str, Any], output: str | None,
                     prev: dict | None = None) -> int:
    """The half of a snapshot that runs on EVERY beat, reused inventory or not.

    None of this touches the controller: the WAN rate is the gateway's SNMP counters
    and the capacity baseline is a file the speedtest unit writes. `prev` (our own
    previous output) seeds the WAN ifIndex hint that resolve_wan_ifindex verifies.

    NB: there is no `inventory_notes` merge here any more. It existed because ONE
    inventory call (`/gateways/{mac}`) was allowed to fail without failing the run, and
    a note that emptied itself on four beats out of five would have read as "resolved"
    when nothing was. Every remaining inventory call is mandatory and propagates, so the
    mechanism had no producer left once that call was dropped — see its guard above.
    """
    snap["wan"] = None
    snmp_host = os.environ.get("OMADA_SNMP_HOST")
    snmp_user = os.environ.get("OMADA_SNMP_USER")
    snmp_pass = os.environ.get("OMADA_SNMP_AUTH_PASS")
    snmp_started = time.monotonic()
    if snmp_host and snmp_user and snmp_pass:
        try:
            name = os.environ.get("OMADA_SNMP_WAN_IFNAME", WAN_IFNAME)
            idx, descr, resolved_from = resolve_wan_ifindex(
                snmp_host, snmp_user, snmp_pass, name, _wan_ifindex_hint(prev))
            snap["wan"] = wan_rate(snmp_host, snmp_user, snmp_pass, idx,
                                   float(os.environ.get("OMADA_SNMP_INTERVAL", 30)),
                                   descr=descr)
            if resolved_from is not None:
                # Self-heal happened (the gateway renumbered, or the seed was wrong).
                # Recorded in the snapshot AND the journal — a silent self-heal would
                # hide the very event it exists to survive.
                snap["wan"]["ifindex_resolved_from"] = resolved_from
                print(f"WAN ifindex re-resolved {resolved_from} -> {idx} ({descr})",
                      file=sys.stderr)
        except SnmpError as exc:
            snap["degraded"].append(f"SNMP WAN rate unavailable ({exc})")
    else:
        snap["degraded"].append("SNMP not configured — no true WAN throughput")
    snmp_seconds = time.monotonic() - snmp_started

    # -- WAN capacity baseline (hosts/msa2/speedtest.nix, daily 06:12 UTC).
    #    Embedded here so the hub needs no extra route; absent until the first
    #    morning run — silent, not degraded (the card shows uncolored numbers).
    try:
        with open(SPEEDTEST_LATEST) as fh:
            st = json.load(fh)
        snap["speedtest"] = {k: st.get(k) for k in
                             ("measured_at", "ref_down_bps", "ref_up_bps",
                              "down_bps", "up_bps", "latency_ms", "samples")}
    except (OSError, ValueError):
        snap["speedtest"] = None

    # What this run actually cost the controller. `api_handshakes` is the number the
    # connection reuse exists for: it should be 1 on an inventory run and 0 on a
    # carried-over one, never one per call.
    snap["timing"] = {
        "api_calls": ctrl.calls,
        "api_handshakes": ctrl.handshakes,
        "api_ms": round(ctrl.api_seconds * 1000),
        "snmp_ms": round(snmp_seconds * 1000),
    }
    ctrl.close()

    # Restamped at the end: the WAN sample runs for ~30 s, so a timestamp taken
    # before it would age the whole snapshot by the length of its own measurement.
    snap["collected_at"] = _now()
    _emit(snap, output)
    return 0


def mode_snapshot(ctrl: Controller, site_filter: str | None,
                  output: str | None = None,
                  inventory_max_age: float = INVENTORY_MAX_AGE) -> int:
    """The stable contract: one JSON object per invocation, safe to ingest.

    Every endpoint used here was verified live against controller 5.14.26.23.

    Two clocks, and the page reads both: `inventory_at` is when the controller was
    last asked (up to `inventory_max_age` old), `collected_at` is when this snapshot
    was completed — which is also when the WAN sample ended. A single timestamp over
    two ages would have quietly claimed the device rows were 30 s old when they were
    five minutes old.
    """
    snap: dict[str, Any] = {
        "schema": SCHEMA,
        "collected_at": _now(),
        "controller": {"host": ctrl.host, "omadac_id": ctrl.omadac_id},
        "degraded": [],
    }

    prev = _read_snapshot(output)
    carried = _reusable_inventory(prev, inventory_max_age)
    if carried is not None:
        snap.update(carried)
        snap["inventory_at"] = prev["inventory_at"]  # type: ignore[index]
        snap["inventory_reused"] = True
        # Not one byte to the controller on this run — no connection, no token, no
        # query. The rest of the snapshot is the gateway's SNMP counters.
        return _finish_snapshot(ctrl, snap, output, prev=prev)

    snap["inventory_reused"] = False
    chosen = _choose_site(ctrl, site_filter)
    site_id = _pick(chosen, "siteId", "id")
    snap["site"] = {"id": site_id, "name": _pick(chosen, "name", "siteName")}
    base = f"{ctrl.api_base()}/sites/{site_id}"

    # -- devices. The bare path 400s: pagination is mandatory, not optional.
    devices: list[dict] = []
    for d in _rows(ctrl.get(f"{base}/devices", page=1, pageSize=100)):
        dev = {
            "name": _pick(d, "name"),
            "mac": _pick(d, "mac"),
            "model": _pick(d, "model"),
            "type": _pick(d, "type"),
            "ip": _pick(d, "ip"),
            "status": _pick(d, "status"),
            "connected": _pick(d, "status") == STATUS_CONNECTED,
            "cpu_pct": _pick(d, "cpuUtil"),
            "mem_pct": _pick(d, "memUtil"),
            # NB: `uptime` is a human string ("1h 42m 35s"), not a number.
            "uptime": _pick(d, "uptime"),
        }
        devices.append({k: v for k, v in dev.items() if v is not None})
    snap["devices"] = devices

    # -- the site rollup: client counts + device health + PoE draw, one call.
    overview = ctrl.get(f"{base}/dashboard/overview-diagram") or {}
    snap["overview"] = {
        "clients_total": overview.get("totalClientNum"),
        "clients_wired": overview.get("wiredClientNum"),
        "clients_wireless": overview.get("wirelessClientNum"),
        "clients_guest": overview.get("guestNum"),
        "devices_connected": sum(overview.get(k, 0) for k in
                                 ("connectedGatewayNum", "connectedSwitchNum", "connectedApNum")),
        "devices_disconnected": sum(overview.get(k, 0) for k in
                                    ("disconnectedGatewayNum", "disconnectedSwitchNum",
                                     "disconnectedApNum")),
        "ports_total": overview.get("totalPorts"),
        "ports_available": overview.get("availablePorts"),
        "poe_watts": overview.get("powerConsumption"),
        "net_usage": overview.get("netUsage"),
        "net_capacity": overview.get("netCapacity"),
    }

    # NB: neither `{base}/gateways/{mac}` nor `{base}/internet` is fetched here, and
    # neither may be added back — both guards are at the top of this file.

    clients_env = ctrl.get(f"{base}/clients", page=1, pageSize=500)
    rows = _rows(clients_env)
    snap["clients"] = {
        "total": _pick(clients_env, "totalRows") if isinstance(clients_env, dict) else len(rows),
        "wireless": sum(1 for r in rows if r.get("wireless") is True),
        "guest": sum(1 for r in rows if r.get("guest")),
        "activity_bps_sum": sum(r.get("activity") or 0 for r in rows),
        "traffic_down_bytes": sum(r.get("trafficDown") or 0 for r in rows),
        "traffic_up_bytes": sum(r.get("trafficUp") or 0 for r in rows),
    }
    # Top talkers are useful in their own right ("who is using it"), but note that
    # `activity` is LAN-side: it counts LAN-internal traffic and on this site the
    # busiest talker is often the controller itself. It is NOT a WAN substitute.
    talkers = sorted(rows, key=lambda r: r.get("activity") or 0, reverse=True)
    snap["clients"]["top_talkers"] = [
        {"name": talker_name(t), "ip": t.get("ip"),
         "activity_bps": t.get("activity")}
        for t in talkers[:3] if (t.get("activity") or 0) > 0
    ]

    # Stamped where the controller calls END, so the age the page shows against these
    # rows is the age of the data and not of the file.
    snap["inventory_at"] = _now()
    return _finish_snapshot(ctrl, snap, output, prev=prev)


# ---------------------------------------------------------------- strangers (LAN #15)
#
# `--strangers`: is anything on HouseWiFi (36) or the smart-home network 31 (SmartWiFi,
# its Wi-Fi alone since 2026-11-28) that does not belong there? Who belongs is
# control/lan/members.nix, which the unit renders to JSON. A check is two GETs, both read at
# Viewer on 6.2.14.11 (2026-10-18):
# `clients`, who is connected now — SSID, network, switch port, address, uptime — and
# `insight/clients`, the controller's KNOWN clients: one row per MAC that outlives the visit,
# with the network it was last on (`vid`), `wireless`, and `lastSeen` — its join time while it
# is connected, its leave time after. The second list is why an hourly check is enough: a visit
# that begins and ends between two checks is still in it (probepi's wire, unplugged at
# 18:10:32Z, read back at 18:31Z: wired, on 31, 603 s).
#
# What it cannot see, said plainly: a device of ours with one MAC on every network (NixMain,
# WinMain) that visits 36 or 31 and rejoins another network before the next check — its row
# keeps only the last network; a visit while the controller itself was off; a stopped timer.
#
# It speaks through ntfy and never through Gatus — the network gear must not gain a say over
# updates — so the controller's trouble never fails the unit: after STRANGER_UNREAD_AFTER checks
# in a row that could not read it, one note, and one more when it reads again. A fault in this
# code does fail it (a traceback, a failed unit, msa2's health row red): a check that crashes in
# silence reads exactly like a quiet network.

WATCHED_NETWORKS = {36: "HouseWiFi", 31: "SmartWiFi"}
STRANGER_SCHEMA = "lan-stranger/v1"
STRANGER_UNREAD_AFTER = 3
# A known row's lastSeen within this of what a check already accounted for is that same visit:
# the controller writes a leave time minutes after the device dropped (control/lan/README.md,
# "Changing it"), on a clock that is not msa2's.
STRANGER_GRACE_MS = 10 * 60 * 1000
STRANGER_MAX_PAGES = 50
STRANGER_PAGE_LINES = 8
STRANGER_FORGET_MS = 400 * 86400 * 1000


class ShapeError(OmadaError):
    """The controller answered in a shape this check cannot read: unread, never fine."""


def load_members(path: str) -> dict[str, tuple[int, str]]:
    """MAC -> (the network it belongs on, its name). A malformed file is OUR fault: it raises."""
    with open(path) as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: not an object of networks")
    members: dict[str, tuple[int, str]] = {}
    for net, devices in raw.items():
        if not str(net).isdigit() or int(net) not in WATCHED_NETWORKS or not isinstance(devices, dict):
            raise ValueError(f"{path}: {net!r} is not a network this check watches")
        for mac, name in devices.items():
            if not (isinstance(mac, str) and _MAC_RE.match(mac) and mac == mac.upper() and ":" not in mac):
                raise ValueError(f"{path}: {mac!r} is not a MAC as the controller writes it")
            if mac in members:
                raise ValueError(f"{path}: {mac} is listed on two networks")
            members[mac] = (int(net), str(name))
    return members


def _client_row(r: Any, path: str) -> dict:
    if not isinstance(r, dict) or not isinstance(r.get("mac"), str) or not _MAC_RE.match(r["mac"]):
        raise ShapeError(f"GET {path}: a row without a MAC: {_scrub(r)[:160]}")
    vid, seen = r.get("vid"), r.get("lastSeen")
    if vid is not None and not isinstance(vid, int):
        raise ShapeError(f"GET {path}: {r['mac']} has vid {vid!r}")
    if seen is not None and not isinstance(seen, (int, float)):
        raise ShapeError(f"GET {path}: {r['mac']} has lastSeen {seen!r}")
    return {"mac": r["mac"].upper().replace(":", "-"), "vid": vid, "wireless": r.get("wireless"),
            "ssid": r.get("ssid"), "port": r.get("port"), "ip": r.get("ip"),
            "uptime": r.get("uptime"), "last_seen": int(seen) if seen is not None else None,
            "name": r.get("name"), "host": r.get("hostName")}


def _all_rows(ctrl: Controller, path: str, page_size: int) -> list[dict]:
    rows: list[dict] = []
    for page in range(1, STRANGER_MAX_PAGES + 1):
        env = ctrl.get(path, page=page, pageSize=page_size)
        data = env.get("data") if isinstance(env, dict) else None
        total = env.get("totalRows") if isinstance(env, dict) else None
        if not isinstance(data, list) or not isinstance(total, int):
            raise ShapeError(f"GET {path}: not a page of rows: {_scrub(env)[:160]}")
        rows.extend(_client_row(r, path) for r in data)
        if not data or len(rows) >= total:
            return rows
    raise ShapeError(f"GET {path}: more than {STRANGER_MAX_PAGES} pages")


def read_client_lists(ctrl: Controller, site_filter: str | None) -> tuple[list[dict], list[dict]]:
    """(connected now, known) — the only two lists the check reads, both Viewer's."""
    site_id = _pick(_choose_site(ctrl, site_filter), "siteId", "id")
    base = f"{ctrl.api_base()}/sites/{site_id}"
    active = _all_rows(ctrl, f"{base}/clients", 500)
    known = _all_rows(ctrl, f"{base}/insight/clients", 100)
    for c in known:
        if c["vid"] in WATCHED_NETWORKS and c["last_seen"] is None:
            raise ShapeError(f"known client {c['mac']} on {c['vid']} has no lastSeen")
    return active, known


def _stranger_label(c: dict) -> str:
    for cand in (c.get("name"), c.get("host")):
        if cand and not _MAC_RE.match(str(cand)):
            return str(cand)[:40]
    return "unnamed"


def _ms_text(ms: Any) -> str:
    if not isinstance(ms, (int, float)) or ms <= 0:
        return "?"
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%MZ")


def _stranger_why(mac: str, vid: int, members: dict[str, tuple[int, str]]) -> str | None:
    """None for a member on its own network; else why the device is a stranger there."""
    home = members.get(mac)
    if home is None:
        return "not a member"
    if home[0] != vid:
        return f"a member of {home[0]} ({home[1]})"
    return None


def stranger_findings(members: dict[str, tuple[int, str]], active: list[dict],
                      known: list[dict], state: dict, wall_ms: int):
    """What this check has to say: (pages, gones, quiet). A page or a gone is a list of
    (mac, line, entry) whose entries the state takes only once that message went out — a miss
    is said again by the next check; `quiet` is (mac, entry) the state takes regardless."""
    devices = state.get("devices") or {}
    # Seen since the last check that read and said everything; a first check has none, so
    # all the known list holds on 36 and 31 is news to it.
    since = (state.get("last_ok_ms") or 0) - STRANGER_GRACE_MS
    pages: list[tuple[str, str, dict]] = []
    gones: list[tuple[str, str, dict]] = []
    quiet: list[tuple[str, dict]] = []

    here: dict[str, tuple[dict, str]] = {}
    for c in active:
        if c["vid"] in WATCHED_NETWORKS:
            why = _stranger_why(c["mac"], c["vid"], members)
            if why:
                here[c["mac"]] = (c, why)
    known_by_mac = {c["mac"]: c for c in known}

    for mac, (c, why) in sorted(here.items()):
        prev = devices.get(mac) or {}
        entry = {"vid": c["vid"], "active": True, "accounted_ms": wall_ms,
                 "label": _stranger_label(c)}
        if prev.get("active") and prev.get("vid") == c["vid"]:
            quiet.append((mac, entry))  # the visit already paged, still on
            continue
        if c.get("wireless") is False:
            where = f"wired, switch port {c['port']}" if c.get("port") else "wired"
        else:
            where = f"Wi-Fi {c.get('ssid') or '?'}"
        joined = wall_ms - int(c["uptime"]) * 1000 if isinstance(c.get("uptime"), (int, float)) else None
        pages.append((mac, f"{entry['label']} {mac} on {c['vid']} — {where}, "
                           f"{c.get('ip') or 'no address'}, since {_ms_text(joined)}; {why}", entry))

    for mac, prev in sorted(devices.items()):
        if prev.get("active") and mac not in here:
            seen = (known_by_mac.get(mac) or {}).get("last_seen")
            entry = dict(prev, active=False, accounted_ms=max(seen or 0, wall_ms))
            gones.append((mac, f"{prev.get('label', 'unnamed')} {mac} left {prev.get('vid')}, "
                               f"last seen {_ms_text(seen)}", entry))

    for c in known:
        mac, vid, seen = c["mac"], c["vid"], c["last_seen"]
        if vid not in WATCHED_NETWORKS or mac in here:
            continue
        why = _stranger_why(mac, vid, members)
        prev = devices.get(mac)
        if not why or (prev and prev.get("active")):
            continue  # a member at home, or a paged visit whose leaving is a gone above
        if prev and seen <= prev.get("accounted_ms", 0) + STRANGER_GRACE_MS:
            continue
        if not prev and seen <= since:
            continue
        entry = {"vid": vid, "active": False, "accounted_ms": max(seen, wall_ms),
                 "label": _stranger_label(c)}
        where = "Wi-Fi" if c.get("wireless") else "wired"
        pages.append((mac, f"{entry['label']} {mac} was on {vid} ({where}), last seen "
                           f"{_ms_text(seen)}, gone; {why}", entry))
    return pages, gones, quiet


def _stranger_message(kind: str, found: list[tuple[str, str, dict]]) -> tuple[str, str]:
    nets = " and ".join(f"{v} ({WATCHED_NETWORKS.get(v, '?')})"
                        for v in sorted({entry["vid"] for _, _, entry in found}))
    verb = "on" if kind == "page" else "left"
    title = (f"Stranger {verb} {nets}" if len(found) == 1
             else f"{len(found)} strangers {verb} {nets}")
    lines = [line for _, line, _ in found[:STRANGER_PAGE_LINES]]
    if len(found) > STRANGER_PAGE_LINES:
        lines.append(f"... and {len(found) - STRANGER_PAGE_LINES} more: "
                     "journalctl -u lan-stranger on msa2 lists them")
    if kind == "page":
        lines.append("Who belongs: control/lan/members.nix (manamesh).")
    return title, "\n".join(lines)


def ntfy_publish(url: str, title: str, body: str, priority: int, tags: str) -> str | None:
    """POST one message; None once ntfy took it, else why not. Never raises: the state takes
    only what was delivered, so the next check says a miss again."""
    req = urllib.request.Request(url, data=body.encode(), method="POST", headers={
        "X-Title": title, "X-Priority": str(priority), "X-Tags": tags})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        return None
    except Exception as exc:  # noqa: BLE001 — every miss is reported, none is fatal
        return f"{type(exc).__name__}: {exc}"[:200]


def _read_stranger_state(path: str) -> dict:
    """Absent is a first check. Present but unreadable is OUR fault and raises: it holds what
    was already said, and a guess would page everything again, or nothing."""
    try:
        with open(path) as fh:
            state = json.load(fh)
    except FileNotFoundError:
        return {}
    if not isinstance(state, dict) or state.get("schema") != STRANGER_SCHEMA:
        raise ValueError(f"{path}: not a {STRANGER_SCHEMA} state file")
    return state


def _write_stranger_state(path: str, state: dict) -> None:
    state["schema"] = STRANGER_SCHEMA
    state["last_check"] = _now()
    tmp = f"{path}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(state, fh, indent=1, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _checks(n: Any) -> str:
    return f"{n} check" if n == 1 else f"{n} checks"


def _stranger_unread(state: dict, path: str, send, wall_ms: int, unread_after: int,
                     exc: BaseException) -> int:
    u = state.setdefault("unread", {})
    u["checks"] = int(u.get("checks") or 0) + 1
    u.setdefault("since", _ms_text(wall_ms))
    # The error's first line is the sentence; the rest (a pin error's two fingerprints and its
    # advice) belongs to the journal. Cut at a word, never inside one (2026-10-18's drill: "…r").
    first = (_scrub(f"{type(exc).__name__}: {exc}").splitlines() or ["?"])[0]
    u["reason"] = first if len(first) <= 200 else first[:200].rsplit(" ", 1)[0] + " …"
    said = ""
    if u["checks"] >= unread_after and not u.get("noted"):
        err = send("Stranger check cannot read the controller",
                   f"{_checks(u['checks'])} in a row since {u['since']} could not read it: "
                   f"{u['reason']}\nVisits meanwhile show up once it reads again; while the "
                   "controller itself is off, none may be recorded.", 3, "warning")
        said = "; noted on ntfy" if err is None else f"; the note did not go out ({err})"
        u["noted"] = err is None
    _write_stranger_state(path, state)
    print(f"lan-stranger: unread, check {u['checks']} in a row since {u['since']}: "
          f"{_scrub(f'{type(exc).__name__}: {exc}')}{said}")
    return 0


def mode_strangers(ctrl: Controller, site_filter: str | None, members_path: str,
                   state_path: str, ntfy_url: str, unread_after: int = STRANGER_UNREAD_AFTER,
                   publish=None, now: float | None = None) -> int:
    members = load_members(members_path)
    state = _read_stranger_state(state_path)
    wall_ms = int((time.time() if now is None else now) * 1000)
    send = publish or (lambda title, body, priority, tags:
                       ntfy_publish(ntfy_url, title, body, priority, tags))
    try:
        active, known = read_client_lists(ctrl, site_filter)
    except (OmadaError, OSError, http.client.HTTPException) as exc:
        return _stranger_unread(state, state_path, send, wall_ms, unread_after, exc)
    finally:
        ctrl.close()

    pages, gones, quiet = stranger_findings(members, active, known, state, wall_ms)
    devices = state.setdefault("devices", {})
    for mac, entry in quiet:
        devices[mac] = entry
    said, missed = [], []
    for kind, found, priority, tags in (("page", pages, 4, "warning"),
                                        ("gone", gones, 2, "wave")):
        if not found:
            continue
        for _, line, _ in found:
            print(f"lan-stranger: {kind}: {line}")
        err = send(*_stranger_message(kind, found), priority, tags)
        if err is None:
            devices.update({mac: entry for mac, _, entry in found})
            said.append(f"{kind} {len(found)} sent")
        else:
            missed.append(f"{kind} {len(found)} NOT sent ({err})")

    u = state.get("unread") or {}
    if u.get("noted"):
        err = send("Stranger check reads the controller again",
                   f"It could not read the controller from {u.get('since')} to "
                   f"{_ms_text(wall_ms)} ({_checks(u.get('checks'))}); a visit in between is "
                   "paged like any other.", 2, "white_check_mark")
        if err is None:
            state["unread"] = {}
            said.append("reads again, said")
        else:
            missed.append(f"reads-again note NOT sent ({err})")
    else:
        state["unread"] = {}
    if not missed:
        state["last_ok_ms"] = wall_ms  # a miss keeps the window open for the next check
    for mac in [m for m, e in devices.items() if not e.get("active")
                and e.get("accounted_ms", 0) < wall_ms - STRANGER_FORGET_MS]:
        del devices[mac]
    _write_stranger_state(state_path, state)
    on = sum(1 for c in active if c["vid"] in WATCHED_NETWORKS)
    # A stranger paged by an earlier check and still on is said here too: "nobody" would be
    # false while it is there (2026-10-18, the 36 test's second check).
    still = [f"{len(quiet)} paged before and still on ({', '.join(m for m, _ in quiet)})"] if quiet else []
    parts = said + missed + still
    print(f"lan-stranger: read {len(active)} connected ({on} on 36/31) and {len(known)} known; "
          + ("; ".join(parts) if parts else "nobody who does not belong"))
    return 0


# ---------------------------------------------------------------- entry


def load_env_file(path: str) -> None:
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--show-pin", action="store_true",
                      help="print the cert fingerprint to pin (no credentials needed)")
    mode.add_argument("--discover", action="store_true",
                      help="enumerate the endpoints this firmware actually serves")
    mode.add_argument("--snapshot", action="store_true", help="emit the stats snapshot (default)")
    mode.add_argument("--raw", metavar="PATH", help="GET one API path and print it")
    mode.add_argument("--wan", action="store_true",
                      help="WAN throughput right now, via SNMP (no Open API call)")
    mode.add_argument("--strangers", action="store_true",
                      help="page a device on 36 or 31 that --members does not name (LAN #15)")
    ap.add_argument("--members", metavar="PATH",
                    help="--strangers: the members JSON (control/lan/members.nix, rendered)")
    ap.add_argument("--state", metavar="PATH",
                    help="--strangers: what earlier checks saw and said (lan-stranger/v1)")
    ap.add_argument("--ntfy", metavar="URL", help="--strangers: the ntfy topic to page")
    ap.add_argument("--unread-after", type=int, default=STRANGER_UNREAD_AFTER, metavar="N",
                    help="--strangers: checks in a row that could not read the controller "
                         f"before one note (default {STRANGER_UNREAD_AFTER})")
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    ap.add_argument("--interval", type=float, default=30,
                    help="--wan minimum sampling window in seconds (default 30)")
    ap.add_argument("--inventory-max-age", type=float, default=INVENTORY_MAX_AGE,
                    metavar="SECONDS",
                    help="reuse the previous --output snapshot's controller half while it "
                         f"is younger than this, making no Open API call at all "
                         f"(default {INVENTORY_MAX_AGE:.0f}; 0 disables)")
    ap.add_argument("--token-cache", metavar="PATH",
                    help="keep the access token here between runs (tmpfs, 0600). MUST NOT "
                         "live under /var/lib/omada-stats — that is bind-mounted into the "
                         "hub pod, which holds no tokens by design.")
    ap.add_argument("--env-file", help="file of KEY=VALUE config lines")
    ap.add_argument("--site", help="site name or id (default: the first site)")
    args = ap.parse_args(argv)

    if args.env_file:
        load_env_file(args.env_file)

    # --wan talks only to the gateway over SNMP; it needs no controller credentials.
    if args.wan:
        missing = [k for k in ("OMADA_SNMP_HOST", "OMADA_SNMP_USER", "OMADA_SNMP_AUTH_PASS")
                   if not os.environ.get(k)]
        if missing:
            print(f"missing SNMP config: {', '.join(missing)}", file=sys.stderr)
            return 2
        try:
            s_host = os.environ["OMADA_SNMP_HOST"]
            s_user = os.environ["OMADA_SNMP_USER"]
            s_pass = os.environ["OMADA_SNMP_AUTH_PASS"]
            # Same resolve-by-name path as the snapshot, seeded from the env alone
            # (no previous snapshot here) — which also makes this mode the way to
            # FIRE the re-resolve branch on purpose: run with a wrong
            # OMADA_SNMP_WAN_IFINDEX and expect ifindex_resolved_from in the output.
            idx, descr, resolved_from = resolve_wan_ifindex(
                s_host, s_user, s_pass,
                os.environ.get("OMADA_SNMP_WAN_IFNAME", WAN_IFNAME),
                int(os.environ.get("OMADA_SNMP_WAN_IFINDEX", WAN_IFINDEX)))
            res = wan_rate(s_host, s_user, s_pass, idx, args.interval, descr=descr)
            if resolved_from is not None:
                res["ifindex_resolved_from"] = resolved_from
            print(json.dumps(res, indent=2))
            return 0
        except SnmpError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    host = os.environ.get("OMADA_HOST")
    if not host:
        print("OMADA_HOST is not set (see --help)", file=sys.stderr)
        return 2

    ctrl = Controller(
        host=host,
        omadac_id=os.environ.get("OMADA_ID", ""),
        client_id=os.environ.get("OMADA_CLIENT_ID", ""),
        client_secret=os.environ.get("OMADA_CLIENT_SECRET", ""),
        cert_sha256=os.environ.get("OMADA_CERT_SHA256"),
        token_cache=args.token_cache,
    )

    if args.strangers:
        missing = [flag for flag, v in (("--members", args.members), ("--state", args.state),
                                        ("--ntfy", args.ntfy)) if not v]
        if missing:
            print(f"--strangers needs {', '.join(missing)}", file=sys.stderr)
            return 2
        # Outside the try below on purpose: the controller's trouble is handled inside (an
        # unread check, exit 0), so whatever escapes is a fault of this code — a traceback and
        # a failed unit, never an "ERROR: cannot reach" that would blame the controller.
        return mode_strangers(ctrl, args.site, args.members, args.state, args.ntfy,
                              args.unread_after)

    try:
        if args.show_pin:
            return mode_show_pin(ctrl)
        if args.raw:
            return mode_raw(ctrl, args.raw)
        if args.discover:
            return mode_discover(ctrl)
        return mode_snapshot(ctrl, args.site, args.output, args.inventory_max_age)
    except CertPinError as exc:
        print(f"TLS PIN ERROR: {exc}", file=sys.stderr)
        return 4
    except OmadaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"ERROR: cannot reach {host}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
