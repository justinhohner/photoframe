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

### Server2 runner and CI/CD — issue #20

- [x] Track prerequisite work in https://github.com/justinhohner/photoframe/issues/20 before implementing cache/display features.
- [x] Inspect repository: public, Actions enabled, no registered runners/environments/workflows, main unprotected.
- [ ] Confirm server2 SSH address/admin identity and trusted host fingerprint; attempted connection stopped at host-key verification.
- [x] Justin approved disposable VM isolation on server2 with a dedicated non-root build account and GitHub-hosted public-PR checks.
- [x] Justin selected automatic Pi deployment after main passes CI.
- [ ] Add failing tests, implement provisioning/workflows minimally, verify real jobs/integration and repeatability, then enable the approved deployment path.
- Keep personal vault access out of ordinary builds. Existing coverage, security audits, native Ansible and real browser/container integration must be CI gates. Server2 OS/architecture/runtime remain unknown; do not bypass SSH host verification.

### Drive cache and independent playback design — issue #10

- [x] Capture the agreed architecture and task order in https://github.com/justinhohner/photoframe/issues/10.
- [x] Create tests-first tasks: #11 metadata catalogue, #12 incremental Drive sync, #13 bounded cache/admission, #14 display-sized image preparation, #15 selection policies, #16 admin configuration/estimates, #17 immediate bounded playback, #18 independent native services, #19 Pi baseline/final validation.
- [x] Cross-link existing correctness/authentication/slideshow/installer work in #6, #7, #8 and #9 without discarding their requirements.
- Agreed: persistent local ready-image cache, separate discovery/preparation/display, first-ready playback, sequential preparation, configurable storage/download/rotation limits, stable favourites/gradual/full-library policies, honest actual/estimated admin storage reporting, current/next protection, offline playback and separate display playbook.
- Open before affected implementation: display resolution/orientation and fit/crop/output defaults; favourites admission semantics; policy/polling/rotation/bandwidth defaults; daily-budget reset semantics; measurable Pi acceptance limits. No Rust rewrite, hosted webhook receiver or native-viewer selection is authorized.
- Every implementation change requires a failing test run before the minimum implementation, then green regression/coverage checks. Real browser/service/device scenarios remain required where specified in each issue.
- Issue planning only; no pipeline application code changed. Branch: `codex/issue-10-cache-design`.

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
- Google sign-in happens from each connection's admin page (sites/signin.py), saving private per-connection JSON tokens. Pickle tokens are never loaded; authenticate again to obtain JSON credentials. Back up the database and protect OAuth credentials before deployment.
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

- CI workflow/tests prepared: immutable official Actions, read-only hosted PR jobs, regression/90% coverage gate, all four dependency-lock audits, real Docker/Chrome/HTTPS integration and aggregate required gate. Red/green tests confirmed; full suite165 passed at96.34%; official checksum-verified actionlint1.7.12 passes. Real GitHub runs, runner provisioning and automatic deployment remain pending. Scoped CI/runner/deployment commit messages approved.

- Server2 is reachable at verified `justin@100.115.94.1` (LAN192.168.1.179), Ubuntu26.04.1/x86_64, KVM/libvirt12,61GiB RAM. Dedicated64GiB `ubuntu-vg/photoframe-build` volume mounted at `/var/lib/photoframe-runner`; isolated `photoframe-build` NAT network/`virbr-pframe` and scoped nftables policy applied. Second real apply changed0/failed0; existing guests untouched.
- Hosted CI green on draft PR https://github.com/justinhohner/photoframe/pull/21 after reproducing/fixing Python3.13 SQLite fixture connection leaks. GitHub App `justinhohner-photoframe-runner` (6074870), installation189427368, approved at browser action time with Administration write/Actions read/Metadata read, installed only on photoframe; private key root-only on server2. Actual App authentication/repository scope verified. Guest-image build and single-job lifecycle integration are in progress.

- Disposable runner is online after tests-first fixes for supported console/cache paths and empty jq payload generation. Build workflow packages committed runtime source plus checksum, uses no deployment environment/secrets, and runs the coverage gate. Actual job execution/teardown and automatic Pi deployment remain pending.
- Source installer regression gate after PATH and temporary-directory fixes:165 passed,96.34 percent aggregate coverage; each installation helper98 percent. CFFI and Pillow built on the actual ARMv6 Pi. Cryptography source compilation is in progress. Personal vault inspection succeeds and confirms no production item exists yet.

### Prebuilt dependency installation — Agent Scratch Space

- Justin explicitly selected the prebuilt approach after discussing recurring source compilation costs. Source-build deployment tasks and their corresponding source-only contracts are superseded by this decision; source implementation remains in Git history.
- Cryptography compilation was stopped intentionally with SIGTERM after about two hours. CFFI/Pillow source outputs remain inactive; no production credentials were created.
- [x] Add failing tests for deterministic compatibility correction, original hash validation, and unchanged package payloads; implement and verify green.
- [x] Verify the helper against all three real hash-pinned Piwheels artifacts; every package/binary payload byte is preserved.
- [x] Replace compiler deployment with controller preparation, strict wheel transfer/install hashes, normal pip consistency checks, and existing native readiness checks.
- [x] Complete regression/coverage/audits, real Pi apply, verified HTTPS administrator login, and same-revision repeat apply.
- Photo display remains a separate future playbook. Application services and generated personal-vault credentials remain the current objective.

### Automatic deployment — Agent Scratch Space

- [x] Validate actual isolated build, artifact publication, and single-job guest teardown/replacement.
- [x] Add tests-first exact-current-main admission using both successful workflows.
- [x] Integrate approved Piwheels installer and update dependency audit gates.
- [ ] Implement unprivileged release staging and bounded root activation; no unrestricted Pi sudo.
- [ ] Provision separate server2 deployment identity and protected timer; verify real successful/failing delivery.
- [ ] Configure repository merge gates, finish reviewable PR, and verify main deployment.
- Installer session is still changing the Pi. Keep this session’s Pi work read-only until it finishes.

- [x] Implement bounded activation and unprivileged Piwheels release staging; actual systemd/Django integration verifies success and migration failure, backup, app UID, and maintenance response.
- [x] Provision separate server2 delivery account/key and protected admission service; real admission check waits for main gates. Timer remains disabled.
- [x] Finish exact-command sudo integration, final review/audits, push and hosted workflow validation.
- [ ] After the other installer session finishes: apply device authorization/helper, verify actual Pi delivery/failure, enable polling, finish protected-main rollout.

- [x] Verify exact sudoers policy with real sudo, server2 repeat apply changed0, dependency audits, and workflow lint.
- [x] Protect main with the two verified GitHub Actions checks, PR requirement and force-push/deletion protection.
- [x] Push bounded deployment implementation6db6ba1 and verify hosted CI47557582477 and isolated Build47557578608. Keep the PR draft and polling disabled pending actual device checks after the installer session finishes.

### Pi resource baseline — Agent Scratch Space (#19)

- [x] Start from clean worktree on codex/issue-19-baseline; review #10/#19 and current playback/download paths.
- [x] Read-only Pi inventory: ARMv6/Raspbian13.6, active application revision4aa1e41; no Chromium/Firefox executable found.
- [x] Write failing real-process resource tests and implement bounded command measurement.
- [ ] Confirm installer session has released the Pi and select display comparison workload.
- [ ] Capture reproducible fixture manifest, idle/server/decoding measurements, cold/warm distributions and limitations.
- [ ] Publish baseline in #19/#10; agree resource targets before affected optimization.
- [ ] Implement #11–#18 in documented dependency order, tests red before each change; preserve unfinished #20 deployment work.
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

### Native WebP compatibility — Agent Scratch Space (#23)

- [x] Capture real SIGILL, identify system-library instruction and matching upstream runtime-dispatch bug.
- [x] Obtain Justin’s explicit exception for an isolated libwebp rebuild; retain Piwheels Python dependencies.
- [x] Write/run failing real-device regression plus local source/build/readiness contracts before implementation.
- [x] Prepare pinned-source, non-root Debian build and private format verification; initial/CD activation gates.
- [x] Obtain Justin’s quiet-window and #23 commit-message approval.
- [ ] Finish native build, inspect logs/staged artifacts, run device regression green, then install and verify repeat apply.
- [ ] Repeat the #19 baseline in a controlled window, publish results and agree acceptance budgets.
- [ ] Resume #11–#18 in dependency order, each change tests-first.
- Timing cohort during active apt-get is diagnostic only. #20 automatic deployment remains unfinished and must not be silently dropped.
### HDMI kiosk — Agent Scratch Space

- Issue #24 tracks the separate kiosk playbook. Justin approved fullscreen Cog in the existing labwc session and asked to leave the local OAuth client file untouched and untracked.
- The Pi has HDMI connected, an active Wayland session, and desktop auto-login. Kiosk contract tests failed before implementation and pass with the separate playbook.
- Verify Cog starts and presents the slideshow on HDMI. Verify downloaded photos against Drive file sizes.
- The photo sync verified all 163 Drive entries against their MD5 checksums. Five same-name pairs are identical, leaving 158 files on disk.
- The kiosk playbook applied successfully. Cog's GPU path crashed at EGL export, so the service uses software rendering. The eager-loading slideshow still saturated the Pi, so the tested on-demand loading fix is committed at 8aa8e9c.
- SSH recovered briefly and the kiosk was masked at runtime. Application deployment started, then the Pi stopped answering SSH again. Confirm deployment status and restore kiosk only after the fixed application serves HTTPS.

### Desktop background activity — Agent Scratch Space (#28)

- [x] Identify duplicate desktop supervisors and record issue28.
- [x] Obtain Justin’s approval and temporarily stop only the redundant supervisors for the rebuild/baseline; preserve stable desktop and GTK slideshow.
- [ ] Trace the duplicate startup origin and fix in a separate tests-first display task; no startup files changed during this measurement.
