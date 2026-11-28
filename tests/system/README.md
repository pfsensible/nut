# pfSense system tests

The playbook installs `pfSense-pkg-nut` when needed. It configures a local
server with NUT's `dummy-ups` driver, checks that the simulated UPS reports
`OL` (online), and confirms that the local monitor logged in. It then switches
pfSense to remote NUT client mode, checks that its local server stopped, and
verifies that the client authenticates to a second NUT server using the same
simulated UPS. The upstream server has its own configuration and state
directory and listens on a separate loopback port on the same VM. Both checks
run without physical UPS hardware.

## Appliance image

Reuse a prepared `pfsensible.core` test image, or prepare a dedicated disposable
pfSense VM with a BIOS boot, a VirtIO disk, WAN on `vtnet0` using DHCP, and LAN on
`vtnet1` at `192.168.100.2/24`. Enable SSH with root public-key login. The guest
needs PF, `/usr/local/bin/php`, and Python 3.7–3.12 under `/usr/local/bin`.
For a fresh installation, the guest's configured pfSense package repository
must provide `pfSense-pkg-nut` and its dependencies for the image's release.
The runner permits outbound networking on the VM's WAN for package downloads.
Before installing NUT, the playbook forces a package catalogue refresh and
retries if a background package update holds the catalogue lock.

Install `files/seed.sh` in the guest as `/usr/local/etc/rc.d/pfsensible-ci.sh`
with mode `0700`, and create `/root/pfsensible-ci-appliance`. At boot, the script
reads the run's generated SSH public key from the seed CD. Shut down the guest
and export a self-contained qcow2 image. Use synthetic configuration and keep
production credentials out of the image.

## Run locally

Install the host packages listed in `apt-packages.txt` and install the Python
requirements. Pass an uncompressed image to the runner.

```sh
python3 -m pip install -r tests/system/requirements.txt
ansible-galaxy collection install 'pfsensible.core:>=0.7.2'
python3 tests/system/run.py --image /path/to/pfsense-ci.qcow2
```

The runner boots a temporary overlay and writes logs to `tests/output/system`.
For another run, use `--output` to select a new or empty directory.
Set `ANSIBLE_COLLECTIONS_PATH` to use a local Core checkout or another
collection installation. The runner loads this checkout of `pfsensible.nut`
first.

## Run in GitHub Actions

Set the repository Actions variables `PFSENSE_VM_IMAGE_URL` to an HTTPS URL
and `PFSENSE_VM_IMAGE_SHA256` to the SHA-256 of the downloaded file. The download
may be an uncompressed qcow2 image or one compressed with gzip or xz. The job
skips when the URL is unset and uploads its logs as `pfsense-system-evidence`.
