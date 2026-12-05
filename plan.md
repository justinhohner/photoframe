## Background

This Python Django 5.2 project to display and manage access to images. Access to various sites and the images hosted on those sites is be managed through a web interface. Images are displayed in a kiosk like mode that selects images based on user preferences for a user specified duration.

## Goals
- [x] Create admin interface to connect to various sites, specifically google drive
- [x] Connect to google drive to read and display images
  - [x] allow use to select folder to iterate through images, including subfolders
  - [x] storage images locally for quicker changes between Images
- [x] Display images
  - [x] adjust images to fit the display dimensions
  - [x] rotate images for display orientation
  - [x] image display should run in a kiosk like mode with no user interaction

## Scratch Space

## Agent Scratch Space

- Security work: branch `codex/security-hardening`, issues #1–#4 first.
- [x] Review repository and create issues #1–#10.
- [x] #1 Write failing access-control/CSRF tests, restrict management endpoints, verify.
- [x] #2 Write failing path/token tests, confine downloads and replace pickle, verify.
- [x] #3 Test and harden settings, startup, and administrator provisioning.
- [x] #4 Upgrade supported dependencies, audit, and verify regressions.
- [x] Run coverage and deployment checks; review and commit changes.
- Deferred: Ansible (#9), performance (#10), maintainability follow-ups (#5–#8).

## Security deployment contract

- Install runtime dependencies from `requirements.txt` with `python -m pip install --require-hashes -r requirements.txt`. The Ansible installer must consume this reviewed lockfile; dependency updates require regenerating and auditing it.
- Dependency input files are `requirements.in` and `requirements-dev.in`. Refresh locks with `uv pip compile requirements.in --python-version 3.11 --upgrade --generate-hashes --output-file requirements.txt` and the corresponding development command.
- Required configuration: a randomly generated `SECRET_KEY` and explicit comma-separated `ALLOWED_HOSTS`. `DEBUG` defaults off. HTTPS redirects, secure cookies, and HSTS default on; only `PHOTOFRAME_HTTPS=0` disables them for explicit local HTTP use.
- Compose publishes port 8001 on loopback. LAN and Tailscale access must use the installer's selected TLS endpoint. No proxy headers are trusted by the application by default.
- Startup runs migrations and collects admin static assets, then starts Gunicorn as UID 10001. Persistent `/app/data` must be writable by that service user. Existing volume ownership needs verification during installation.
- Provision the administrator after migrations using `python manage.py provision_admin`, supplying the generated password through standard input. The command preserves an existing administrator password; `--reset-password` explicitly replaces it. Installation must not silently retain `admin123`.
- The installer must generate a cryptographically random administrator password at installation and save it in personal account `my.1password.com`, Private vault, item title `photoframe admin`. Pass the password through standard input and suppress secret output. Reuse the saved password on repeat installation; do not create a vault entry for an uninstalled instance. Fail installation if vault persistence fails.
- Google authentication uses the standalone `authenticate.py` script and private `data/token.json` storage. Pickle tokens are never loaded; authenticate again to obtain JSON credentials. Back up the database and protect OAuth credentials before deployment.
- Hardware and OS identification are being handled by Justin. Check the installed OS, architecture, and supported upgrade path before an installer changes OS releases.

## Validation commands

- Development setup: `uv venv .venv` then `uv pip sync --python .venv/bin/python requirements-dev.txt`.
- Regression and coverage gate: `.venv/bin/python -m pytest -q` (minimum 90 percent Python coverage).
- Targeted TDD runs: add `--no-cov` when running an individual regression test.
- Actual Docker and Chrome workflow: `.venv/bin/python -m pytest tests/test_container.py -m container --no-cov -q`. This checks nonroot startup, admin login, CSRF-protected uploads, and token clearing. Requires Docker and installed Google Chrome.
- Dependency audit: `.venv/bin/pip-audit -r requirements-dev.txt --require-hashes --disable-pip`.
- Deployment checks: `python manage.py check --deploy --fail-level WARNING` with the intended production environment.
- Google service unit tests isolate OAuth setup and use a local HTTP fixture. The Docker/browser test uses the actual application and database. Live Google consent and token refresh require a real OAuth account and are not exercised automatically.

## Security validation results

- 99 regression tests pass; full Python application coverage is 95.60 percent.
- Actual Docker/Chrome workflow passes, including nonroot Python 3.13 startup, static assets, newly synchronized photos, administrator provisioning/login, credential selection/upload with CSRF, and token clearing.
- Runtime and development lockfile audits report no known vulnerabilities; installed dependencies are consistent.
- Django deployment checks report zero issues and zero silenced checks; shell syntax and Git diff checks pass.
- Security hardening is committed; native application deployment and personal-vault provisioning are verified in the installer results below.

## Ansible installer — issue #9

- [x] Confirm hardware from Justin: Raspberry Pi Zero W Rev 1.1, revision 9000c1, ARMv6.
- [x] Confirm deployment architecture, SSH target, kiosk scope, and LAN certificate configuration.
- [x] Write and run failing tests for hardware/OS detection and compatibility decisions.
- [x] Implement supported-platform detection and dependency installation with reviewed lockfiles.
- [x] Write and run failing tests for installation-time password generation, vault persistence, and repeat installation.
- [x] Implement application service, protected configuration, HTTPS, migrations, and administrator provisioning.
- [x] Test Ansible syntax, actual installation behavior, repeat installation, and secret handling. Real HTTPS administrator login and signing-key privacy pass; same-revision repeat apply reports zero changes and failures.
- [x] Document usage and verification, then review and commit scoped changes.
- Architecture approved by Justin: native virtualenv/systemd plus Nginx HTTPS; generated device certificate; controller-side 1Password; display setup deferred to a separate playbook. Target justin@192.168.1.52 runs Raspbian 13 Trixie and Python 3.13.5.

### Installer validation

- Actual Pi preflight: Raspberry Pi Zero W Rev 1.1, ARMv6, Raspbian 13 Trixie, Python 3.13.5; changed=0 and failed=0.
- Initial ARMv6 wheel download/hash verification succeeded, but three Piwheels artifacts had filename/internal platform tag mismatches and failed pip consistency checks. Justin selected source builds of CFFI, Pillow, and cryptography instead of metadata normalization.
- Native HTTPS integration uses real Nginx, Gunicorn, TLS, SQLite, Unix permissions, and systemd unit validation. Browser integration uses the actual app and database. Both pass.
- Python regression coverage includes installation helpers. Controller/runtime/installer dependency audits report no known vulnerabilities.
- 1Password payload uses official built-in field purposes and human-readable custom labels; server-assigned field IDs are supported by the current protocol. Production credentials are saved and verified in the personal Private vault as photoframe admin.
- Reviewable entry points: `ansible/install.yml`, `ansible/README.md`, and `installation/vault.py`. Applying the playbook updates supported OS packages, installs services, creates credentials, and publishes LAN HTTPS.

### Source dependency builds — superseded by Justin’s prebuilt decision

- Justin selected source compilation instead of wheel metadata normalization.
- Initial apply stopped at pip consistency checking, before credentials or activation.
- Implementing isolated, single-job builds of hash-verified CFFI/Pillow/cryptography archives; genuine official Maturin build frontend.
- Pending: source build integration, full regression/coverage/audits, real Pi build/apply, HTTPS login, repeat apply.

- Source-build implementation committed as `271e620`; 162 tests pass, aggregate coverage 96.34 percent, source helper coverage 98 percent. Build-tool and development lock audits report no known vulnerabilities. Real Pi toolchain installation completed; source compilation and final device validation remain in progress.

- Source installer regression gate after PATH and temporary-directory fixes:165 passed,96.34 percent aggregate coverage; each installation helper98 percent. CFFI and Pillow built on the actual ARMv6 Pi. Cryptography source compilation is in progress. Personal vault inspection succeeds and confirms no production item exists yet.

### Prebuilt dependency installation — Agent Scratch Space

- Justin explicitly selected the prebuilt approach after discussing recurring source compilation costs. Source-build deployment tasks and their corresponding source-only contracts are superseded by this decision; source implementation remains in Git history.
- Cryptography compilation was stopped intentionally with SIGTERM after about two hours. CFFI/Pillow source outputs remain inactive; no production credentials were created.
- [x] Add failing tests for deterministic compatibility correction, original hash validation, and unchanged package payloads; implement and verify green.
- [x] Verify the helper against all three real hash-pinned Piwheels artifacts; every package/binary payload byte is preserved.
- [x] Replace compiler deployment with controller preparation, strict wheel transfer/install hashes, normal pip consistency checks, and existing native readiness checks.
- [x] Complete regression/coverage/audits, real Pi apply, verified HTTPS administrator login, and same-revision repeat apply.
- Photo display remains a separate future playbook. Application services and generated personal-vault credentials remain the current objective.

### Installation signing-key transport — issue #22

- Initial prebuilt installation succeeded: native extensions and pip consistency checks passed, personal vault persistence/readback succeeded, HTTPS service responded, and real administrator login passed.
- Confirmed Ansible environment prefixes expose SECRET_KEY in process arguments and sudo audit messages. Tracked in GitHub issue #22.
- [x] Write/run failing configuration-transport and private automation directory tests; implement stdin-based management launcher and private directories; verify green with actual Django execution and child argument inspection.
- [x] Test explicit vault signing-key rotation/readback while preserving administrator credentials and custom fields; rotate the exposed initial key, apply the hardening, verify the current key is absent from setup logs, and repeat the installer to prove idempotency.

### Verified installer result — 2026-12-05

- Application: https://192.168.1.52/admin/ ; native systemd/Gunicorn/Nginx HTTPS services active on Raspberry Pi Zero W Rev 1.1, Raspbian13, Python3.13.5.
- Credentials: personal account, Private vault, photoframe admin. Administrator password was generated during installation, persisted/read back, and preserved through signing-key rotation and repeat application.
- Runtime application revision:4aa1e4106269cfdac6543d668c55b7c61bd5c863. Installer hardening:0315662; real-device privacy test:c0dc4a3.
- Regression gate:177 passed,96.48 percent aggregate coverage. Installation helpers:94–98 percent coverage. Controller and development lock audits found no known vulnerabilities.
- Real device checks:2 passed (HTTPS admin login/static assets and vault/configuration/private-file/sudo-log/public-systemd-property privacy).
- Hardened apply:ok71 changed5 failed0. Final same-revision repeat:ok70 changed0 failed0 skipped3. No reboot requested; no compilation occurs in the active installer.
- Public certificate:ansible/certificates/piframe.crt (ignored generated artifact). Client devices must trust this certificate. The HTTPS private key remains on the Pi.
- Signing-key exposure fixed in issue22. The initial signing key was invalidated by verified rotation; the current key is absent from sudo setup logs/public unit properties. Audit logs were preserved.
- Display configuration remains a separate future playbook. Performance work remains deferred.

### HDMI kiosk — Agent Scratch Space

- Issue #24 tracks the separate kiosk playbook. Justin approved fullscreen Cog in the existing labwc session and asked to leave the local OAuth client file untouched and untracked.
- The Pi has HDMI connected, an active Wayland session, and desktop auto-login. Kiosk contract tests failed before implementation and pass with the separate playbook.
- Verify Cog starts and presents the slideshow on HDMI. Verify downloaded photos against Drive file sizes.
- The photo sync verified all 163 Drive entries against their MD5 checksums. Five same-name pairs are identical, leaving 158 files on disk.
- The kiosk playbook applied successfully. Cog's GPU path crashed at EGL export, so the service uses software rendering. The eager-loading slideshow still saturated the Pi, so the tested on-demand loading fix is committed at 8aa8e9c.
- SSH recovered briefly and the kiosk was masked at runtime. Application deployment started, then the Pi stopped answering SSH again. Confirm deployment status and restore kiosk only after the fixed application serves HTTPS.
