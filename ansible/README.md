# Photo frame application installer

The installer manages application services on Raspberry Pi OS 13 (Trixie), using Python 3.13, systemd, and Nginx HTTPS. The application runs as `photoframe` behind a Unix socket. The local photo display belongs in a separate playbook.

The configured device is `justin@192.168.1.52`. Hardware and OS detection runs before installation changes. ARMv6, ARMv7, and AArch64 Pi hardware is accepted; Raspberry Pi Zero W ARMv6 is the device validated during development. Unsupported releases stop with clean-image guidance. OS package updates stay within Trixie.

## Controller setup

Use Python 3.12 or later on the Mac, SSH key access to the Pi, and the 1Password CLI connected to the personal account. Keep 1Password unlocked while installing.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r ansible/requirements.txt
```

For the full development/test environment, install `requirements-dev.txt` instead. Its controller dependencies require Python 3.12 or later.

Review `inventory.yml` and `vars.yml`. Defaults select personal account `my.1password.com`, vault `Private`, and item title `photoframe admin`. Inventory contains no passwords. SSH host-key verification remains enabled.

## Inspect and install

Run from the repository root:

```sh
.venv/bin/ansible-playbook -i ansible/inventory.yml ansible/install.yml --check
.venv/bin/ansible-playbook -i ansible/inventory.yml ansible/install.yml
```

Add `--ask-become-pass` if sudo requires a password. Check mode performs prerequisite checks only; it does not install packages, configure services, or create vault items. The application must be committed because deployment uses `git archive` of `photoframe_revision`, which defaults to `HEAD`.

Installation:

1. Validates the Pi, system Python, storage, systemd, network, source revision, and personal vault access.
2. Applies supported OS package updates and installs runtime libraries and reviewed, hash-locked Python wheels. ARMv6 does not need local compilation.
3. Deploys a root-owned release under `/opt/photoframe/releases/<commit>` and keeps data under `/var/lib/photoframe`.
4. Creates independent random administrator and Django secrets, or reuses the matching vault item. Duplicate titles, another host's item, and incomplete credentials stop installation.
5. Runs deployment checks, migrations, static collection, and administrator provisioning. Passwords travel through standard input, never command arguments.
6. Saves and reads back `photoframe admin` in the personal Private vault before writing runtime configuration and activating services. Secret tasks disable logs and diffs. Vault failures stop activation.
7. Creates a device certificate, validates Nginx, starts services, and verifies HTTPS with that certificate.

The playbook installs application services only. Google Drive consent is an explicit account authorization step after installation.

## HTTPS and access

Nginx listens on IPv4 ports 80 and 443. HTTPS is allowed from the detected LAN subnet, loopback, and Tailscale's IPv4 address range. The application itself has no TCP listener.

The generated certificate includes the device hostname, `.local` alias, localhost, and detected IPv4 addresses. Add further DNS names to `photoframe_extra_hostnames`. If Tailscale is installed later, rerun the playbook to include its address. Configure its MagicDNS name as an extra hostname when using that name.

The public certificate is fetched to `ansible/certificates/piframe.crt`. Import and trust it on client devices before entering administrator credentials. The private key stays on the Pi. Changes to certificate names or renewal produce a certificate that clients may need to trust again.

Administrator credentials are in the selected personal 1Password item. The Django secret is a separate concealed field. Installation management commands receive configuration and the password through standard input, so secret values are not embedded in shell command arguments or sudo audit messages. The vault entry is created during installation, after application dependencies and database setup succeed.

## Persistent state and updates

- Application code and its virtual environment: `/opt/photoframe/releases/<commit>`.
- Active release link: `/opt/photoframe/current`.
- Database, photos, OAuth credentials, and JSON token: `/var/lib/photoframe` (service-user access only).
- Runtime environment: `/etc/photoframe/environment` (root-only).
- Certificate/private key: `/etc/photoframe/tls` (root-only directory).
- Collected assets: `/var/cache/photoframe/static`.

Repeat installation reuses the administrator password and Django secret. Matching password hashes are preserved. An existing predictable administrator password is replaced using explicit installation provisioning. Existing configuration without the corresponding vault item stops rather than generating replacement secrets.

If a signing key has been exposed, rotate it explicitly in the selected vault, then immediately rerun the installer. Rotation preserves the administrator password and other item fields, verifies readback, and invalidates existing web sessions when applied:

```sh
.venv/bin/python -m installation.vault rotate-key --account my.1password.com --vault Private --title 'photoframe admin' --host piframe --url https://192.168.1.52/admin/
.venv/bin/ansible-playbook -i ansible/inventory.yml ansible/install.yml
```

A consistent SQLite backup is created under `/var/lib/photoframe/backups/<commit>.sqlite3` before migrating to a different release. Photos and OAuth files stay in place. Back up those files separately. Database restoration requires stopping the service and selecting the matching application/schema version; release selection alone is not a database rollback.

OS updates do not automatically reboot the Pi. The final report shows whether the OS requests one. `photoframe_update_os: false` skips the general OS upgrade; required application packages are still managed.

## Dependencies and verification

The runtime lock is `requirements.txt`. For 32-bit ARM, `files/pi-wheels.json` pins the published Piwheels ARMv6 artifacts and their native runtime libraries. The controller verifies their original hashes, checks package identity and archive integrity, and uses the pinned `wheel tags` command to correct compatibility metadata. Every package and binary payload byte must match the published archive; only WHEEL platform tags and RECORD metadata may differ. The prepared wheels must pass the target platform checks and are installed with their generated SHA-256 hashes. Standard `pip check` and native-library tests run before credential creation and service activation. AArch64 installations use official PyPI wheels directly.

Published and prepared artifacts are cached privately under `~/.cache/photoframe/wheels` on the controller. Metadata correction is deterministic, so repeat installation preserves artifact hashes. Dependency updates download and prepare wheels without compiling on the Pi. OS library security updates are managed through APT and do not require rebuilding these wheels. When updating native dependency pins, verify the published ARMv6 aliases, their matching ARMv7 metadata, hashes, native library requirements, and operation on the target Pi.

Controller and virtual-environment installer tooling have separate locks: `ansible/requirements.txt` and `ansible/files/pip.txt`. Refresh their input files using `uv pip compile --generate-hashes`, with Python 3.12 for the controller and Python 3.13 for Pi tooling.

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest tests/test_container.py tests/test_installer_proxy.py -m container --no-cov -q
.venv/bin/pip-audit -r requirements-dev.txt --require-hashes --disable-pip
.venv/bin/python -m pytest tests/test_installer_live_vault.py -m vault --no-cov -q
.venv/bin/python -m pytest tests/test_installer_device.py -m device --no-cov -q
```

Unit tests isolate external API boundaries. The proxy integration test uses actual Nginx, Gunicorn, TLS, and SQLite; the browser test uses the actual application. The opt-in vault contract test uses the real 1Password CLI dry-run and confirms that no preview item is created. The opt-in device test uses the real personal vault entry, fetched device certificate, and administrator login over verified HTTPS. Run it after applying the playbook to the configured Pi.

The locked Ansible controller currently emits an upstream DSA import deprecation warning with cryptography 51. The syntax/task tests capture and validate this specific warning; other output is not suppressed. SSH uses the configured keys and retains host-key verification.

## CI and application delivery

Issue #20 uses hosted GitHub runners for public pull-request checks and disposable server2 VMs for source builds. Build guests receive one-job runner credentials; the repository-scoped GitHub App private key and Pi deployment key remain outside them. Both workflow files pin official Actions by commit. CI requires regression coverage, dependency audits, browser/TLS integration, and actual systemd activation tests. The activation integration combines measured container execution with local tests and checks at least 90 percent helper coverage.

Server2 deployment admission checks the current public `main` SHA and requires the latest matching `push` run of both `ci.yml` and `build.yml` to complete successfully in this repository. It then drops to `photoframe-deploy`, fetches main, checks that its SHA still matches, and runs `release.yml` without Ansible privilege escalation. A changed main waits for its own gates. Build bundles are published for review; delivery checks out the admitted source SHA and installs the reviewed dependency locks.

`release.yml` stages application code and its virtualenv under `/var/lib/photoframe-releases/<sha>`. It prepares the hash-pinned Piwheels artifacts on server2 using the same payload-preserving verification as the administrator installer. It never compiles native dependencies, installs OS packages, reads 1Password, or changes administrator credentials. Missing system libraries require an administrator to run `install.yml`.

The Pi deployment account can invoke only `/usr/bin/python3 -I /usr/local/lib/photoframe-deploy/activation.py <40-character-lowercase-sha>` as root. The program and sudoers policy are root-owned. The helper enables the Nginx maintenance gate, stops the fixed application service, makes a SQLite backup, runs checks/migrations/static collection as `photoframe`, replaces `/opt/photoframe/current`, starts the fixed service, and verifies its admin endpoint over the local Unix socket. Repository Python and package installation never execute as root.

Provision server2 from the Mac using its administrator account and a previously verified Pi known-host entry:

```sh
ansible-playbook -i ansible/runner-inventory.yml ansible/deployment.yml --extra-vars @/path/to/deployment-vars.json
```

The JSON file supplies `deployment_known_hosts` and may set `deployment_enabled`; it defaults to false. The playbook reports only the dedicated public SSH key. After the initial personal-vault-backed Pi installation is complete, apply `deployment-device.yml` from the Mac with `deployment_public_key` set to that public key. Device authorization limits the key to server2's LAN/Tailscale addresses and disables forwarding and PTYs. Keep the device administrator identity separate from delivery.

Before enabling polling, verify the root helper, exact sudo command restrictions, successful application delivery, and failure behavior on the actual device. Set `deployment_enabled=true` only after those checks. The timer runs once a minute after the previous invocation finishes; admission also uses a lock. A failed SHA is recorded in `/var/lib/photoframe-deployment/last-failure` and is not automatically retried. Logs are available through `journalctl -u photoframe-deployment.service` on server2 and the root-only `/var/log/photoframe-deployment.log` on the Pi.

A migration/activation failure leaves HTTP 503 maintenance enabled and does not record success. The pre-migration SQLite backup is `/var/lib/photoframe/backups/<sha>.sqlite3`. There is no automatic database rollback: an administrator must inspect the failure, select a schema-compatible release or restore the backup with the service stopped, verify application health, and then remove `/run/photoframe-maintenance`. Clear server2's failed-SHA record only after resolving the problem. The separate display playbook remains outside this delivery scope.

## ARMv6 WebP repair (#23)

The signed Raspbian Trixie libwebp 1.5.0-0.1 build selects NEON without checking the CPU at runtime. A real Pi Zero decode reproduced SIGILL inside that system library; see [the upstream report](https://github.com/raspberrypi/trixie-feedback/issues/122). Python/Piwheels payloads remain unchanged.

Justin approved an isolated rebuild for this library. `webp-rebuild.yml` uses the original hash-pinned upstream archive and Debian packaging. It builds as `photoframe-build`, with no application credentials, one job and explicit ARMv6/VFP flags. `WEBP_HAVE_NEON_RTCD=1` enables the upstream runtime check. Debian packaging retains dependency metadata; the local version is 1.5.0-0.1+photoframe1. Sources with other installed package versions require review instead of an automatic downgrade.

The standalone playbook defaults to staging only:

```sh
ansible-playbook -i ansible/inventory.yml ansible/webp-rebuild.yml
```

After reviewing `build.log` and testing staged libraries on the actual device, use `--extra-vars photoframe_webp_install=true` to install all required runtime and already-installed companion packages in one APT transaction with removals prohibited. The application is restarted after successful installed-library decoding checks. Coordinate this operation with other administrators: do not compile, install packages or restart services during performance measurements or another deployment.

The application installer probes actual WebP decoding before creating credentials. Only SIGILL on the reviewed ARMv6/package combination triggers this rebuild. It then verifies real JPEG, PNG, lossy WebP and lossless WebP decoding before provisioning. Application-only CD performs the format checks but has no permission to rebuild/install system libraries; an incompatible runtime fails before activation. The rest of the Python dependencies continue to use verified Piwheels.

Build logs and packages remain under `/var/cache/photoframe-build/webp-<package-version>-<input-hash>`; protected installation copies go to `/var/cache/photoframe-native`. The script refuses root execution and uses the standard Debian binary build, including its normal check phase. Actual image decoding remains the required hardware acceptance test even if upstream's build has no registered tests.

## Local HDMI kiosk

With the application installed and the Pi logged into its labwc desktop, run:

```sh
.venv/bin/ansible-playbook -i ansible/inventory.yml ansible/kiosk.yml
```

The playbook installs the GTK slideshow dependencies, adds the device's public certificate to the Pi's trust store, and starts the fullscreen viewer in the inventory user's existing Wayland session. The viewer reads a photo catalogue over local HTTPS and displays one cached photo at a time. Labwc starts the service on desktop login. When desktop auto-login is configured, this happens at boot. Rerun the kiosk playbook after the application installer renews the device certificate.

To exit the current kiosk session from SSH, run `systemctl --user stop photoframe-kiosk.service` as the desktop user. To disable startup, also remove the marked Photo Frame block in `~/.config/labwc/autostart`.
