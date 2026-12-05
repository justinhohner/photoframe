# Security work

- Developer: Justin Hohner (git config); user_context module is not available.
- Clean starting tree on main; created codex/security-hardening for issues #1–#4.
- GitHub active account and origin owner: justinhohner; justinh-tcinet is also authenticated.
- Justin requests failing tests before each fix and issue tracking for all review findings.
- Installer target: Raspberry Pi, OS version unknown. Confirm model/OS and supported upgrade path before an OS release upgrade.
- Administrator password must be generated at installation and stored in 1Password Personal vault as photoframe admin. Do not expose passwords in logs or commit secrets.
- Ansible and performance are deferred until security fixes. No backward compatibility for executable pickle tokens; require reauthentication.

- Access controls verified against real Django requests; upload UI template was not selected by Django and its JavaScript block was not rendered. Both were connected while adding CSRF forms.
- Path traversal and symlink writes reproduced through the actual Google API HTTP client against a local test server. Downloads now reject destinations outside the flat cache and use atomic private writes.
- Token persistence uses Google JSON credentials. Pickle files are ignored; reauthentication is required.
- Confirmed password destination: Private vault (tcso2dal7mgdpdch6bzva6e2vu) in personal account my.1password.com. No production password is generated before installation.
- Commit messages approved by Justin for scoped security commits.

- Runtime baseline now uses Django 5.2.20, Pillow 13.0.0, current Google libraries, Gunicorn, and WhiteNoise with hash-locked requirements. Runtime and development dependency audits report no known vulnerabilities.
- Django deployment checks pass with zero issues and no silenced checks. Docker smoke test passes on Python 3.13 as a nonroot user; administrator provisioning is explicit.
- User confirms access primarily from LAN plus Tailscale; TLS/binding remains installer configuration work. User is resolving Raspberry Pi model/OS identification separately.
- Browser regression uncovered a credential file-selector failure; investigate JavaScript initialization before changing handlers.

- Actual browser test reproduced `Maximum call stack size exceeded`: the upload area's handler triggered the nested input click, which bubbled to the upload area. The handler now ignores clicks originating at the input; browser upload and token clearing pass.
- HTTPS configuration fails closed: only the literal value 0 disables redirects/cookie protections. Configuration typos stay secure.
- Provisioning refuses a predictable existing administrator password and supports explicit --reset-password input without logging the secret.
- Full Python application coverage measured at 95.53 percent before the final provisioning/configuration tests; the coverage gate is 90 percent.

- Final validation: 99 regression tests pass, aggregate Python application coverage 95.60 percent; actual Docker/Chrome workflow passes. Runtime and development audits report no known vulnerabilities. Django deployment checks have zero issues and zero silenced checks.
- Security fixes are local commits on codex/security-hardening. No production deployment, Pi OS upgrade, or production vault credential creation has occurred. Installer must complete random password generation/vault persistence, explicit reset where required, volume ownership, and trusted TLS endpoint configuration.

# Ansible installer

- Justin requests issue #9 next: detect Pi hardware/OS, manage dependencies, generate administrator password during installation, and save it as photoframe admin in the confirmed personal Private vault.
- Hardware supplied by Justin: Raspberry Pi Zero W Rev 1.1, ARMv6, revision 9000c1. Serial number is not needed for installer logs.
- Docker official packages do not support ARMv6. Native virtualenv/systemd with Nginx HTTPS and controller-side 1Password is proposed, awaiting architectural approval.
- Raspberry Pi recommends fresh OS installation for major release upgrades; installer must not silently rewrite distribution repositories or perform an untested release upgrade.
- Initial working tree was clean. Branch codex/issue-9-ansible-installer starts from the tested security commits.

- Approved architecture: native Python/systemd with Nginx HTTPS, generated device certificate, and controller-side 1Password. Display setup is deferred to its own playbook.
- SSH target justin@192.168.1.52 now accepts this Mac's key. Read-only inspection confirmed Raspbian 13 Trixie, armv6l, Python 3.13.5, systemd 257, 426 MB RAM, and passwordless sudo. No target installation changes have been made.
- Personal vault contains no photoframe admin item. Platform checks and exact-title credential generation/reuse tests pass. Installation must persist and verify the vault item before activating the service.
- Verified actual downloaded ARMv6 wheels against piwheels SHA-256 metadata; runtime lock includes those reviewed hashes. Native dependencies come from the signed Trixie package repositories.
- Persistent data and static directories are configurable independently of root-owned release code. Tests reproduced missing-path behavior before implementation. Repeated password reset with the same input preserves the existing password hash.
- Installer commit messages approved by Justin.

- Actual Ansible check mode passes on the Pi: ok=15, changed=0, failed=0. Platform detector file was renamed to device.py after the script run exposed standard-library shadowing by platform.py.
- 1Password item lookup must precede whoami so normal account authorization can be triggered; this was reproduced with the real CLI and corrected. No vault item has been created.
- All 31 locked runtime packages resolve to verified ARMv6/Python 3.13 wheels without source compilation. ARMv7 wheel hashes are also reviewed for architectures accepted by the platform gate.
- Real Nginx/Gunicorn integration passes certificate verification, secure login cookies, network access restrictions, Unix-socket ownership/mode, and systemd unit validation. The HTTP error response is closed explicitly to keep warning-as-error tests pristine.
- Ansible controller 2.20.12 is hash-locked and audits clean. Its cryptography 51 DSA import warning is upstream, captured and validated in tests without suppression or package downgrades.
- Database backup policy is tested by executing the actual task against SQLite files: unchanged releases do not create backups; release changes produce a consistent copy.

- Readiness now exercises native cryptography, CFFI, and Pillow extensions before creating installation credentials; a version-only check was shown insufficient by a failing regression test.
- Compared payload with the real 1Password Login template. Built-in fields are read by purpose, custom fields by unique labels, and custom IDs are assigned by 1Password. Tests cover field-ID normalization and readable labels.
- Actual app/browser and native HTTPS integration suites pass. Full installation is prepared but has not been applied to the Pi; the remaining step updates packages, activates services, and creates the personal vault item.

- Real 1Password CLI creation preview passes using the generated payload, without modifying the vault. The helper uses the documented explicit stdin marker. The opt-in contract test verifies preview content and confirms that its item remains absent.
- Final committed-source preflight again reports ok=15, changed=0, failed=0. No target application services or vault entries have been created.

Justin selected building application native dependencies from source; do not retag Piwheels artifacts. Source hashes verified against runtime lock. Pi Rust 1.85 meets cryptography minimum; Maturin frontend uses genuine official ARMv6 wheel. No production credentials created at the failed apply.

Source-build installer committed as 271e620. Regression gate: 162 passed, 96.34% aggregate, source helper98%. Both dependency audits clean. Pi compiler installation completed; first source build apply uses app revision56da213 to reuse the staged environment. Follow through with verified HTTPS login and same-revision repeat apply.

First source-build apply exposed an Ansible warning for a missing builder remote_tmp directory. Added explicit builder-owned 0700 .ansible and .ansible/tmp directories after a failing regression. Source and artifact checks:17 passed. Build frontend installation is running on the Pi.

Justin approved capturing the Drive cache/display design as issues with tests before each change. Updated #10 as parent; created #11–#19 for catalogue, incremental discovery, bounded cache, sequential image preparation, persistent selection policies, admin controls/estimates, immediate bounded playback, native service deployment and Pi measurements. Existing #6–#9 cross-linked. Playback must start with the first ready image and remain independent/offline. Full Drive library metadata does not imply full local downloads. Policy defaults and display/crop settings remain undecided. Local display deployment stays a separate playbook; no application rewrite is approved.

Justin requested a server2 local GitHub runner under a dedicated build account and full CI/CD before further features. Tracked as #20. Repo is PUBLIC, Actions enabled, zero runners/environments, main unprotected, no workflows. server2 SSH stopped at host-key verification. Asked for trusted SSH details, approval of disposable VM isolation/hosted public-PR checks, and deployment target/trigger semantics. Do not provision or enable deployments until those decisions/access are resolved.

Justin approved disposable server2 VM isolation with dedicated non-root build identity, hosted public-PR checks, and automatic Pi deployment after main passes. Server2 was rebooting; retry trusted100.115.94.1 now. CI tests were run red before implementation, then green:165 tests96.34% coverage; official checksum-verified actionlint passes. Scoped CI/runner/deployment commit messages approved. Runner and CD are not enabled yet.

Hosted CI exposed SQLite fixture connections left open: sqlite3 connection contexts commit but do not close; Python3.13 emits ResourceWarning. Reproduced under local3.13 before changing fixture to contextlib.closing; targeted and full suite pass (168 tests,96.34%). Hosted audits and actual browser/container/HTTPS jobs passed in the first run.

Provisioned64GiB dedicated LVM volume and private VM NAT/firewall; real repeatapply changed0. App created/installed onlyphotoframe after explicit action-time confirmation, privatekeyserver2root0600; actual short-lived installation token scope verified. Hosted CI green (all four gates) afterSQLitefixturefix. Guest cloud-config uses typed MIME packaging so source files retain ABOUTME comments; readiness must be one fail-fast command. Host schema reports sudo:false deprecated in favor of null; replace and validate before final base-image acceptance. Baseimage build is running with source inputs pinned by hash.

Actual base guest booted, verified public HTTPS/DNS plus blocked host/LAN/Tailscale/private-VM SSH endpoints, then powered off; base published read-only. Replaced deprecated cloud-init sudo:false with supported null after failing regression; actual schema now validates without deprecation output. Guest base must be rebuilt from the updated template before final acceptance.

Disposable host controller startup exposed unsupported serial=none and a read-only default virt-install cache. Corrected with tested PTY configuration and XDG_CACHE_HOME inside build storage; protections retained. Guest remained offline because jq without null-input generated an empty payload. Preserved its disk, inspected cloud-init logs read-only via disconnected-after-use NBD, identified missing unit/empty MIME, then added real jq serialization regression and null-input generation with an explicit guest filter. Corrected guest is ONLINE in GitHub; real source-build workflow and per-job teardown validation next. Root App credentials remain outside all guests. Both workflows now pass actionlint with the explicit custom runner label.
CFFI and Pillow compiled successfully on ARMv6. Cryptography metadata preparation failed because no-build-isolation does not prepend the build venv to PATH; its backend invokes maturin by name. Added failing PATH regression then explicit build PATH;19 source/artifact tests pass and actual Pi maturin1.16 runs. Resuming the exact cryptography build task before a full cached installer apply.

Full source-installer regression gate after PATH/tmp fixes:165 passed,96.34% aggregate,98% each installation helper. Personal vault inspection succeeds and confirms photoframe admin remains absent. CFFI/Pillow source builds succeeded; Rust cryptography compilation remains active. Justin confirmed the local-devices SSH key works; current SSH connections already succeed.

Justin asked how often source builds recur, then explicitly selected switching to prebuilt wheels after discussing Piwheels metadata correction. Cancelled identified Rust compiler PID10380 with SIGTERM; the async build exited as expected. Replaced source-only deployment tasks/contracts under this explicit strategy change, preserving generic wheel/hash/integrity tests. Controller correction checks published ARMv6 archive hashes, validates matching staged ARMv7 metadata, uses pinned wheel CLI with fixed SOURCE_DATE_EPOCH, proves unchanged payloads and all non-Tag WHEEL headers, validates final platform tags, and emits installation hashes. Real CFFI/Pillow/cryptography artifacts all pass payload-preservation checks. No production credentials or activation yet.

Real isolated Build run47550317103 and hosted CI47550324123 passed for7702710; the one-job guest was removed and replaced by an idle runner. Justin approved server2 deployment admission and a bounded Pi activation helper. Automatic review rejected unrestricted passwordless root for the deploy account; do not use root Ansible or unrestricted interpreters as a substitute. Only administrator-run installation may change OS/system configuration.

Integrated Justin’s Piwheels installer commit4aa1e41 from the other checkout, retaining both journal histories. The installer session is still working on the Pi: this session must keep Pi operations read-only until that completes. The missing cryptography source output was intentional, not an unexplained build failure. CI now audits only existing lockfiles; the removed source-build lock was caught with a failing regression before correction. Release admission tests require successful latest main/push CI and Build results for the exact same current repository SHA.

Bounded deployment implemented tests-first locally: unprivileged release staging reuses the committed Piwheels preparation; the root-owned isolated Python entry point accepts only one SHA and only executes repository commands after setpriv to photoframe. Activation uses fixed service/pointer/config paths, a SQLite backup, maintenance gating, and real socket health. Failures remain in maintenance; no automatic database rollback. Real Docker/systemd/Django success and rejected-migration cases passed, including migration UID and backup checks. Full regression/browser/TLS/systemd integration255 passed with96.24% aggregate and94% activation helper coverage. Container trace coverage is accepted only after comparing the installed source hash; pytest-cov combines its data automatically.

Server2 deployment account993/group981 created without supplemental groups; dedicated private key remains in its0700 home and is unreadable by libvirt-qemu. Root App key is unreadable by the deploy user. Provisioning exposed absent python3-venv; failing regression added, prerequisite installed, partial setup retried using bin/pip as the completion condition. Protected admission service ran successfully and waited for main CI/Build, with no Pi operations. Polling remains disabled. systemd-analyze also reported preexisting xfs_scrub CPUAccounting deprecation warnings; unrelated host unit cleanup is deferred. Pi device setup, actual delivery, branch protection and merging remain pending.

Exact production sudoers policy passed real visudo and sudo checks inside the systemd container: SHA activation is permitted, arbitrary id/Python-code/path traversal commands are denied. Server2 second deployment apply changed0/failed0. Main protection now requires GitHub Actions App15368 checks Required CI gates and Isolated source build, up-to-date PRs, resolved conversations, and blocks admin bypass/force pushes/deletion; review count0 permits the sole owner to merge green PRs. Verified temporary App-key download matched the protected server2 key and removed only that download. All current lock audits report no known vulnerabilities; both workflows pass official checksum-verified actionlint1.7.12. Final default regression252 passed at92.48%; full integration255 passed at96.24% with helper94%.

Pushed implementation6db6ba1: hosted CI47557582477 and isolated Build47557578608 both succeeded. Hosted real integration confirms255 passed,96.24% aggregate,94% activation coverage. Build guest0jcAxSEJ was removed and replacement5G8FIkNE is online/idle. Main gates are enforced; PR21 stays draft and polling stays disabled until the other installer session completes and the actual Pi bounded delivery is verified. No Pi changes were made in this continuation.

Final review extended the real partial-venv reproduction from server2 to unprivileged Pi release staging. A real venv created with --without-pip was incorrectly skipped by Ansible because bin/python existed. The new test ran red, the completion marker changed to bin/pip, and the actual Ansible task now repairs the environment. This prevents retrying an incomplete release from getting permanently stuck before pip installation. No Pi access was required.

Privilege-boundary review found subprocess cwd was set to the deployment-owned release before setpriv executed. That privileged directory traversal is unnecessary and could race a deploy-user path change. Real systemd/Django migration test was extended to record cwd and ran red. Root helper now uses fixed public cwd=/ and absolute manage.py paths; repository interpreter/code still executes only after dropping to photoframe. The full real regression/browser/TLS/systemd integration passed:256 tests,96.24% aggregate,94% activation-helper coverage. Actual Pi setup still waits for the other installer session.
