"""What the AI machine is made of: a computer in the computer, where an AI may do what it likes.

It has a network of its own, behind which the firewall leaves only the internet
(build/stages/20-overlay.sh), and is handed nothing of this computer.
"""
import json
from pathlib import Path

NAME, USER, CLEAN = "ai-machine", "ai", "clean"
FOLDER, READY = Path("/var/lib/libvirt/bi-ai"), "ready"  # READY: a file that says it was finished
NETWORK, BRIDGE = "bi-ai", "virbr-ai"
HOST, GUEST, CARD = "10.213.77.1", "10.213.77.2", "52:54:00:a1:00:02"  # also in the firewall's rules and ssh's settings
DISK = 40  # GB at most; it only takes what is written


def size(memory: int, threads: int) -> tuple[int, int]:
    """Memory in MB and processors: half of what this computer has, and no more than is of use."""
    return min(8192, memory // 2 // 256 * 256), max(2, min(8, threads // 2))


def network() -> str:
    return f"""<network>
  <name>{NETWORK}</name>
  <forward mode='nat'/>
  <bridge name='{BRIDGE}' stp='off' delay='0'/>
  <ip address='{HOST}' netmask='255.255.255.0'>
    <dhcp>
      <range start='{GUEST}' end='{GUEST}'/>
      <host mac='{CARD}' name='{NAME}' ip='{GUEST}'/>
    </dhcp>
  </ip>
</network>
"""


def domain(disk: Path, uuid: str, memory: int, threads: int, seed: Path | None = None) -> str:
    """The machine for libvirt. With "seed", a disc that tells it at its first start who may come in."""
    # Not as a CD drive: Ubuntu's small image does not know the hardware behind one.
    disc = f"""
    <disk type='file' device='disk'>
      <driver name='qemu' type='raw'/><source file='{seed}'/><target dev='vdb' bus='virtio'/><readonly/>
    </disk>""" if seed else ""
    return f"""<domain type='kvm'>
  <name>{NAME}</name>
  <uuid>{uuid}</uuid>
  <title>AI machine</title>
  <description>Made by bi-os, for an AI that works by itself. "AI machine" in the menu opens it.</description>
  <memory unit='MiB'>{memory}</memory>
  <vcpu>{threads}</vcpu>
  <os><type arch='x86_64' machine='q35'>hvm</type><boot dev='hd'/></os>
  <features><acpi/><apic/></features>
  <cpu mode='host-passthrough' check='none' migratable='on'>
    <feature policy='disable' name='vmx'/>
    <feature policy='disable' name='svm'/>
  </cpu>
  <clock offset='utc'/>
  <on_crash>destroy</on_crash>
  <devices>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2' discard='unmap'/><source file='{disk}'/><target dev='vda' bus='virtio'/>
    </disk>{disc}
    <interface type='network'>
      <mac address='{CARD}'/><source network='{NETWORK}'/><model type='virtio'/>
    </interface>
    <console type='pty'/>
    <graphics type='vnc'><listen type='none'/></graphics>
    <video><model type='virtio'/></video>
    <rng model='virtio'><backend model='random'>/dev/urandom</backend></rng>
    <memballoon model='virtio' freePageReporting='on'/>
  </devices>
</domain>
"""


def instructions(key: str, host_key: str, host_public: str) -> str:
    """For cloud-init, at the first start. JSON is YAML too."""
    return "#cloud-config\n" + json.dumps({
        "hostname": NAME,
        "users": [{"name": USER, "gecos": "AI", "shell": "/bin/bash", "groups": ["sudo"], "sudo": "ALL=(ALL) NOPASSWD:ALL",
                   "lock_passwd": True, "ssh_authorized_keys": [key]}],
        "disable_root": True,
        "ssh_pwauth": False,
        "ssh_deletekeys": True,
        "ssh_keys": {"ed25519_private": host_key, "ed25519_public": host_public},
    }, indent=1) + "\n"
