"""Run stock Debian GRUB against the offline signed release in a disposable x86 VM."""
import base64
import io
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import tarfile
import time


ROOT = Path(__file__).resolve().parents[1]
LIVE_CASES = {"valid-media", "source-disk-busy", "ram-mount-failure"}
CASES = LIVE_CASES | {"wrong-digest", "bad-signature", "interrupted-download"}
RELEASE = json.loads((ROOT / "installer/ubuntu/release.json").read_text())

# Bind only the guest's loopback. The QEMU NIC has no outbound route. The
# second optical drive supplies exactly the published release bytes.
SERVER = r'''
from http.server import BaseHTTPRequestHandler, HTTPServer
import os, shutil, ssl
from pathlib import Path
os.chdir('/run/brain-lab')
mode = Path('case').read_text()
class Mirror(BaseHTTPRequestHandler):
    def do_GET(self):
        name = self.path.rsplit('/', 1)[-1]
        if name in ('SHA256SUMS', 'SHA256SUMS.gpg'):
            data = Path(name).read_bytes()
            if name == 'SHA256SUMS' and mode == 'bad-signature':
                data += b'x'
        elif name.endswith('.iso'):
            data = b'broken fixture' if mode in ('wrong-digest', 'interrupted-download') else None
        else:
            self.send_error(404)
            return
        length = 4080486400 if data is None or mode == 'interrupted-download' and name.endswith('.iso') else len(data)
        self.send_response(200)
        self.send_header('Content-Length', str(length))
        self.end_headers()
        if data is None:
            with open('/dev/sr1', 'rb') as media:
                shutil.copyfileobj(media, self.wfile, length=1024*1024)
        else:
            self.wfile.write(data)
server = HTTPServer(('127.0.0.1', 443), Mirror)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain('server.crt', 'server.key')
server.socket = context.wrap_socket(server.socket, server_side=True)
server.serve_forever()
'''


def command(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def make_seed(case, media, result):
    seed = result / "seed"
    seed.mkdir()
    base = result / "base"
    base.write_text('#cloud-config\n{"autoinstall":{"version":1,"late-commands":[["false"]],'
                    '"ssh":{"install-server":false,"authorized-keys":[],"allow-pw":false}}}')
    command("python3", ROOT / "installer/ubuntu/render.py", "--run-id", "qemu-test",
            "--base-profile", base, "--out", seed, "--recipient", "age1" + "q"*58)
    config = json.loads((seed / "user-data").read_text().split("\n", 1)[1])
    bundle = config["write_files"][0]
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(bundle["content"])), mode="r:xz") as archive:
        assets = {entry.name: archive.extractfile(entry).read() for entry in archive}
    hashes = [f"{hashlib.sha256(assets[name]).hexdigest()}  {name}\n" for name in ("bootstrap.sh", "ram-iso.sh")]
    (result / "source-sha256.txt").write_text("".join(hashes))
    # NoCloud replaces the provider datasource in the guest lab. Redirect its
    # virtual console to a serial log while retaining the production GRUB entry.
    original = assets["bootstrap.sh"]
    assert original.count(b"ci.ds=Hetzner") == 1
    if case == "ram-mount-failure":
        # After authenticating the copy, present a zero-length file at the only
        # permitted mount path. A genuine bootable optical ISO is still visible.
        guard = b"select_brain_media || stop_brain_media"
        assert original.count(guard) == 1
        original = original.replace(guard, b"umount /run/brain-media || stop_brain_media\n"
                                    b": > /run/brain-media/ubuntu.iso || stop_brain_media\n" + guard)
    assets["bootstrap.sh"] = original.replace(b"ci.ds=Hetzner", b"ds=nocloud console=tty0 console=ttyS0,115200")
    sys.path.insert(0, str(ROOT / "installer/ubuntu"))
    from render import archive as pack_assets
    bundle["content"] = base64.b64encode(pack_assets(assets)).decode()
    files = {name: (media / name).read_bytes() for name in ("SHA256SUMS", "SHA256SUMS.gpg")}
    files.update({"case": case.encode(), "mirror.py": SERVER.encode()})
    for name, content in files.items():
        config["write_files"].append({"path": "/run/brain-lab/" + name, "permissions": "0600",
                                      "encoding": "b64", "content": base64.b64encode(content).decode()})
    config["users"] = []
    config["ssh_genkeytypes"] = []
    bootcmd = shlex.join(config["runcmd"][0])
    config["runcmd"] = [["bash", "-ec", r'''
. /etc/os-release
[[ $ID == debian ]] || exit 0
# agetty hangs up prior writers when it takes ownership of the serial test log.
systemctl mask --runtime --now serial-getty@ttyS0.service
exec >/dev/ttyS0 2>&1
trap 'echo QEMU-FAILED-Debian; poweroff -f' ERR
cd /run/brain-lab
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
    -keyout server.key -out server.crt -subj /CN=releases.ubuntu.com \
    -addext subjectAltName=DNS:releases.ubuntu.com -days 1 >/dev/null 2>&1
echo '127.0.0.1 releases.ubuntu.com' >> /etc/hosts
export CURL_CA_BUNDLE=/run/brain-lab/server.crt
python3 mirror.py >mirror.log 2>&1 &
for i in $(seq 1 25); do curl -fsS https://releases.ubuntu.com/24.04/SHA256SUMS >/dev/null && break; sleep 1; done
echo QEMU-Debian-bootstrap
sfdisk --dump /dev/vda > /disk-before
set -o pipefail
if BOOTCMD 2>&1 | tee /run/brain-lab/boot.log; then exit 0; fi
saved=$(grub-editenv - list)
if grep -q '^next_entry=.' <<< "$saved"; then echo QEMU-UNEXPECTED-SELECTION; exit 1; fi
case "$(cat case)" in
  wrong-digest) grep -Fq 'ubuntu.partial: FAILED' boot.log ;;
  bad-signature) grep -Fq 'Message has been manipulated' boot.log ;;
  interrupted-download)
    grep -Eq '^curl: \((18|56)\)' boot.log
    cmp <(printf 'broken fixture') /var/lib/brain-netboot/ubuntu.partial
    [[ ! -e /var/lib/brain-netboot/ubuntu.iso ]]
    ;;
  *) echo QEMU-UNEXPECTED-BOOT-FAILURE; poweroff -f; exit 1 ;;
esac
echo "QEMU-PASS-$(cat case)"
poweroff -f
'''.replace("BOOTCMD", bootcmd)]]
    early = config["autoinstall"]["early-commands"]
    unpack, release, _ = early
    check = shlex.join(release)
    probe = r'''
exec >/dev/ttyS0 2>&1
set -euo pipefail
trap 'echo QEMU-FAILED-live; poweroff -f' ERR
part=/dev/disk/by-uuid/$(sed -n 's/.* brain.source=\([a-f0-9-]*\).*/\1/p' /proc/cmdline)
. /run/brain-netboot/ram-iso.sh
ro=/sys/class/block/$(basename "$(readlink -e "$part")")/ro
before=$(cat "$ro")
mount_brain_source "$part" /mnt
[[ $(cat "$ro") = 1 ]]
cmp /mnt/disk-before <(sfdisk --dump /dev/vda)
if [[ $(cat /run/brain-lab/case) == source-disk-busy ]]; then
    losetup --find --show --read-only /mnt/var/lib/brain-netboot/ubuntu.iso
    umount -l /mnt
    brain_mounted=no
fi
release_brain_source
[[ $(cat "$ro") = "$before" ]]
lsblk -o NAME,MAJ:MIN,TYPE,MOUNTPOINTS,SERIAL
losetup -lO NAME,BACK-FILE,BACK-MAJ:MIN
'''
    probe += f'if {check} 2>&1 | tee /run/brain-lab/release.log; then\n'
    probe += '''
    [[ $(cat /run/brain-lab/case) == valid-media ]]
else
    [[ $(cat /run/brain-lab/case) == source-disk-busy ]]
    grep -Fq 'Device or resource busy' /run/brain-lab/release.log
fi
echo "QEMU-PASS-$(cat /run/brain-lab/case)"
poweroff -f
'''
    early[:] = [unpack, ["bash", "-ec", probe], ["false"]]
    (seed / "user-data").write_text("#cloud-config\n" + json.dumps(config))
    (seed / "meta-data").write_text("instance-id: '98765'\nlocal-hostname: netboot-test\n")
    command("xorriso", "-as", "mkisofs", "-quiet", "-V", "cidata", "-J", "-r", "-o",
            result / "seed.iso", seed)


def boot(disk, ubuntu, seed, serial):
    with subprocess.Popen([
        "qemu-system-x86_64", "-machine", "q35,accel=kvm:tcg", "-cpu", "max", "-smp", "3", "-m", "8704",
        "-drive", f"file={disk},if=none,id=source,format=qcow2,discard=unmap",
        "-device", "virtio-blk-pci,drive=source,serial=NETBOOT-FIXTURE,bootindex=1",
        "-drive", f"file={seed},media=cdrom,readonly=on,format=raw",
        "-drive", f"file={ubuntu},media=cdrom,readonly=on,format=raw",
        "-nic", "user,model=virtio-net-pci,restrict=on", "-display", "none", "-monitor", "none",
        "-no-reboot", "-serial", f"file:{serial}"]) as guest:
        deadline = time.monotonic() + 2400
        try:
            while guest.poll() is None and time.monotonic() < deadline:
                time.sleep(2)
        finally:
            if guest.poll() is None:
                guest.kill()
                guest.wait()
                raise SystemExit(f"Guest timed out: {serial}")
    if guest.returncode:
        raise SystemExit(f"Guest exited {guest.returncode}: {serial}")
    return serial.read_text(errors="replace").replace("\r", "")


def marker(log, line):
    return re.search(r"^" + re.escape(line) + r"$", log, re.MULTILINE)


def main():
    case, media_dir, out = sys.argv[1:]
    if case not in CASES:
        raise SystemExit(f"Expected one of {sorted(CASES)}")
    media = Path(media_dir).resolve(strict=True)
    result = Path(tempfile.mkdtemp(prefix=case + "-", dir=out)).resolve()
    print("Guest evidence at", result, flush=True)
    debian = (media / "debian-13-genericcloud-amd64.qcow2").resolve(strict=True)
    ubuntu = (media / RELEASE["filename"]).resolve(strict=True)
    make_seed(case, media, result)
    seed = result / "seed.iso"
    disk = result / "system.qcow2"
    serial = result / "debian.log"
    prepared = os.getenv("NETBOOT_PREPARED_DISK")
    if prepared:
        if case != "source-disk-busy":
            raise SystemExit("Only the busy-disk scenario can reuse the verified Debian checkpoint.")
        disk = Path(prepared).resolve(strict=True)
        if (disk.parent / "source-sha256.txt").read_bytes() != (result / "source-sha256.txt").read_bytes():
            raise SystemExit("The prepared boot checkpoint belongs to different installer sources.")
    else:
        command("qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", debian, disk, "12G")
        log = boot(disk, ubuntu, seed, serial)
    if case in LIVE_CASES:
        if not prepared and not marker(log, "BRAIN-NETBOOT selected verified media"):
            raise SystemExit(f"Debian failed to select the verified GRUB boot: {serial}")
        # A cold start exercises the saved GRUB entry. Keep the offline staging
        # checkpoint read-only, so the negative test gets an independent disk.
        target = result / "live.qcow2"
        command("qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", disk, target)
        serial = result / "live.log"
        log = boot(target, ubuntu, seed, serial)
        if not marker(log, "BRAIN-NETBOOT verified RAM copy"):
            raise SystemExit(f"Missing the verified RAM-copy checkpoint: {serial}")
        if not marker(log, "BRAIN-NETBOOT initramfs source block ro=1"):
            raise SystemExit(f"Missing initramfs block-level read-only evidence: {serial}")
        if case == "ram-mount-failure":
            if (not marker(log, "BRAIN-NETBOOT stopped before media handoff")
                    or "Attempt interactive netboot" in log or "Running /scripts/casper-bottom" in log):
                raise SystemExit(f"Failed RAM mount did not stop before fallback: {serial}")
            print(case, "passed")
            return
        if not marker(log, "BRAIN-NETBOOT installer source block ro=1"):
            raise SystemExit(f"Missing installer block-level read-only evidence: {serial}")
    elif marker(log, "BRAIN-NETBOOT selected verified media"):
        raise SystemExit("Rejected input selected the installer")
    if not marker(log, "QEMU-PASS-" + case):
        raise SystemExit(f"Guest did not reach the required pre-partition checkpoint: {serial}")
    print(case, "passed")


if __name__ == "__main__":
    main()
