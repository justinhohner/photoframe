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

CFFI and Pillow compiled successfully on ARMv6. Cryptography metadata preparation failed because no-build-isolation does not prepend the build venv to PATH; its backend invokes maturin by name. Added failing PATH regression then explicit build PATH;19 source/artifact tests pass and actual Pi maturin1.16 runs. Resuming the exact cryptography build task before a full cached installer apply.

Full source-installer regression gate after PATH/tmp fixes:165 passed,96.34% aggregate,98% each installation helper. Personal vault inspection succeeds and confirms photoframe admin remains absent. CFFI/Pillow source builds succeeded; Rust cryptography compilation remains active. Justin confirmed the local-devices SSH key works; current SSH connections already succeed.

Justin asked how often source builds recur, then explicitly selected switching to prebuilt wheels after discussing Piwheels metadata correction. Cancelled identified Rust compiler PID10380 with SIGTERM; the async build exited as expected. Replaced source-only deployment tasks/contracts under this explicit strategy change, preserving generic wheel/hash/integrity tests. Controller correction checks published ARMv6 archive hashes, validates matching staged ARMv7 metadata, uses pinned wheel CLI with fixed SOURCE_DATE_EPOCH, proves unchanged payloads and all non-Tag WHEEL headers, validates final platform tags, and emits installation hashes. Real CFFI/Pillow/cryptography artifacts all pass payload-preservation checks. No production credentials or activation yet.

Prebuilt installer commit4aa1e41 applied successfully (ok72 changed30 failed0). Native CFFI/Pillow/cryptography and normal pip check passed, real personal Private vault item was created/read back, and HTTPS/admin login passed. First device test saw a transient vault RuntimeError; direct inspect and subsequent real login passed. Discovered issue22: Ansible task environment is serialized into shell arguments, and a boolean-only privileged audit confirmed current Django key was in sudo logs. No secret values were printed. Added failing tests then a stdin JSON management launcher/private app tmp directories;173 regression tests pass at96.40%. Explicit key rotation is needed to invalidate the logged initial key, preserving the admin password and other vault fields; do not delete audit logs.

Installer milestone complete2026-12-05. Native prebuilt deployment on PiZeroW/Trixie13/Python3.13.5 passes native extensions,pip check,Django deploy checks,migrations,admin provisioning,1Password save/readback,and real verified HTTPS. Fixed issue22 with stdin JSON management launcher and explicit opt-in vault signing-key rotation; rotated initial logged key while preserving administrator password/custom fields. Real device checks2 passed: login/static assets; current key matches vault,root-only0600 environment,key absent from sudo logs/public systemd Environment property. Hardened apply ok71 changed5 failed0; exact same app revision4aa1e4106269cfdac6543d668c55b7c61bd5c863 repeat ok70 changed0 failed0 skipped3.177 regression tests pass at96.48%; helper coverage94–98%; dependency audits clean. No reboot requested. Credentials personal Private/photoframe admin; public trust certificate ansible/certificates/piframe.crt; never print password/signing-key values. Installer code0315662,privacy testc0dc4a3. Run live vault checks after the installer rather than overlapping them; isolated metadata probe and subsequent sequential live tests passed after intermittent CLI access errors. Display playbook and performance remain deferred.

Justin approved Cog in the installed labwc desktop for the separate HDMI kiosk playbook (#24). The Pi already logs into the Wayland desktop at boot. Leave the untracked client_secret.json untouched and exclude it from commits. Sync via the existing download command and verify the resulting cache against Drive file sizes without logging photo names.

Drive sync checksum verification matched all 163 entries. Five pairs have identical bytes and identical names, so the cache contains 158 files. Initial Cog launch failed repeatedly in the Wayland EGL buffer export. A software-rendering probe passed that point and successfully requested photos. Applied the renderer setting in the separate kiosk service.

Kiosk playbook applied with desktop autologin and verified TLS. Software rendering avoided the GPU buffer crash, but the original slideshow requested the whole 158-file cache and the Pi became unresponsive. The on-demand fix at 8aa8e9c passes 180 tests and a real Chrome slideshow test. After SSH briefly recovered, runtime-masked Cog and started deployment with OS upgrade skipped. SSH failed again during the preflight. Next verify transport, application revision and kiosk mask before resuming. All 163 Drive checksums match the 158 cached files.

Pi access recovered after reboot. Applied application release 1560288 with on-demand photo requests and re-applied the kiosk playbook with zero changes or failures. Cog is active with zero restarts after loading the HTTPS slideshow. The deployed page contains 158 cached entries, sends one eager request, and serves the first image as HTTP 200. Local Nginx logs show repeated successful photo requests, but HDMI screen sampling still returned a black frame. Asked Justin to verify directly what the attached display shows before declaring playback verified.

Justin confirmed a physically black HDMI display and approved a native slideshow if Cog failed. Stopping Cog exposed the desktop in HDMI capture. Earlier Cog logs showed repeated Wayland EGL buffer export crashes, and the software-rendered browser fetched successive photos without presenting them. The GTK fallback uses the existing loopback HTTPS feed and one decoded photo at a time. Tailscale is being installed separately from the signed Raspberry Pi OS package repository.

Native GTK deployment completed (ok13 changed3 failed0). HDMI capture checks confirmed two distinct photo frames, and the native service remained active with no restarts. Tailscale 1.106.4 installed from the official signed Raspbian repository, tailscaled active and enabled; tailnet enrollment requires Justin's browser authorization.
