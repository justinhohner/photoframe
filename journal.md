# Security work

- Developer: Justin Hohner (git config); user_context module is not available.
- Clean starting tree on main; created codex/security-hardening for issues #1–#4.
- GitHub active account and origin owner: justinhohner; justinh-tcinet is also authenticated.
- Justin requests failing tests before each fix and issue tracking for all review findings.
- Installer target: Raspberry Pi, OS version unknown. Confirm model/OS and supported upgrade path before an OS release upgrade.
- Administrator password must be generated at installation and stored in 1Password Personal vault as photoframe admin. Do not expose passwords in logs or commit secrets.
- Ansible and performance are deferred until security fixes. No backward compatibility for executable pickle tokens; require reauthentication.
