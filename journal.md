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
