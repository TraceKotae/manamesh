"""Reading the R9700 without touching it — sysfs and /proc only (ADR-0083 §5).

COPIED from app/whisper/app/engine.py, deliberately and with its reasoning intact. The
two engines cannot share a python module: whisper's image is nix-built from nixpkgs and
this one is a vendor image the estate installs nothing into (ADR-0085 §3), so a shared
package would need a build mechanism the estate does not have. The copy is small, it is
pure reads, and it is named here so a fix to one is knowingly applied to the other.
"""
from __future__ import annotations

import os
import re
from typing import Optional


def _read(path: str) -> Optional[str]:
    try:
        with open(path) as fh:
            return fh.read()
    except OSError:
        return None


def runtime_status(bdf: str, sysfs: str = "/sys") -> Optional[str]:
    """`suspended` / `active` / `error` / None (unread). A power/ file: safe on a
    sleeping card (hosts/msa2/dgpu.md, "Reading the card without waking it")."""
    if not bdf:
        return None
    s = _read(f"{sysfs}/bus/pci/devices/{bdf}/power/runtime_status")
    return s.strip() if s is not None else None


def aer_correctable(root_port: str, sysfs: str = "/sys") -> Optional[int]:
    """The root port's correctable AER counters summed, or None (unread). The file is a
    table of `Name count` lines; TOTAL_ERR_COR, when present, IS the sum."""
    if not root_port:
        return None
    s = _read(f"{sysfs}/bus/pci/devices/{root_port}/aer_dev_correctable")
    if s is None:
        return None
    total, acc = None, 0
    for line in s.splitlines():
        m = re.match(r"\s*(\S+)\s+(\d+)\s*$", line)
        if not m:
            continue
        if m.group(1) == "TOTAL_ERR_COR":
            total = int(m.group(2))
        else:
            acc += int(m.group(2))
    return total if total is not None else acc


def render_node(bdf: str, sysfs: str = "/sys", dev: str = "/dev") -> tuple[bool, str]:
    """Is the card's render node present INSIDE this container under the name ROCr will
    open? ROCr finds each GPU in /sys/class/kfd/kfd/topology and opens
    /dev/dri/renderD<drm_render_minor> — the HOST's minor. Docker maps the by-path source
    (stable, ADR-0082) to a TARGET name the pod's unit resolves from it before each start
    (GPU_RENDER_NODE, modules/service-pod.nix), because that name is boot-dependent while
    the source is not. This is the backstop should the two ever disagree: find the KFD node
    at the card's PCI address, read its minor, and refuse BY NAME when the node is missing."""
    if not bdf:
        return False, "no GPU_BDF"
    # Half a grant is its own failure, and worth naming: ADR-0083 §1 is the by-path render
    # node AND /dev/kfd, and ROCr opens both. Without this line the render node alone gets
    # as far as loading torch, which then says only "No CUDA GPUs are available" [measured
    # 2026-09-12] — true, unhelpful, and 8 seconds later.
    if not os.path.exists(f"{dev}/kfd"):
        return False, f"{dev}/kfd is not in this container — the card's grant is half present"
    m = re.fullmatch(r"([0-9a-f]{4}):([0-9a-f]{2}):([0-9a-f]{2})\.([0-7])", bdf.lower())
    if not m:
        return False, f"GPU_BDF {bdf!r} is not a PCI address"
    domain, bus, device, fn = (int(x, 16) for x in m.groups())
    location = (bus << 8) | (device << 3) | fn
    nodes = f"{sysfs}/class/kfd/kfd/topology/nodes"
    try:
        names = sorted(os.listdir(nodes))
    except OSError:
        return False, f"{nodes} unreadable — no KFD topology in this container"
    for n in names:
        props = _read(f"{nodes}/{n}/properties") or ""
        kv = dict(re.findall(r"^(\S+)\s+(\S+)$", props, re.M))
        if int(kv.get("domain", "0") or 0) != domain or int(kv.get("location_id", "-1") or -1) != location:
            continue
        minor = kv.get("drm_render_minor")
        if minor is None or int(minor) < 0:
            return False, f"KFD node {n} at {bdf} has no render minor"
        node = f"{dev}/dri/renderD{int(minor)}"
        if os.path.exists(node):
            return True, node
        return False, (f"KFD says the card at {bdf} is renderD{int(minor)} this boot, and {node} is not in "
                       f"this container — it maps the card under another name; a restart of the pod resolves "
                       f"the name again (ADR-0083 §1)")
    return False, f"no KFD node at {bdf} in {nodes} — is /dev/kfd granted?"


def vram_kb(pid: int, proc: str = "/proc") -> Optional[int]:
    """VRAM held by `pid` through its DRM fds, from /proc fdinfo (ADR-0083 §5's mold —
    touches the driver not at all). None = unread; 0 = no DRM fd open."""
    fds = f"{proc}/{pid}/fd"
    try:
        names = os.listdir(fds)
    except OSError:
        return None
    total = 0
    for fd in names:
        try:
            target = os.readlink(f"{fds}/{fd}")
        except OSError:
            continue
        if not re.search(r"/dri/renderD[0-9]+$", target):
            continue
        info = _read(f"{proc}/{pid}/fdinfo/{fd}") or ""
        m = re.search(r"^drm-memory-vram:\s*(\d+)\s*(\S*)$", info, re.M)
        if not m:
            continue
        n, unit = int(m.group(1)), m.group(2).lower()
        total += n * {"kib": 1, "mib": 1024, "gib": 1024 * 1024}.get(unit, 1)
    return total
