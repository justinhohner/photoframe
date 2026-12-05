# ABOUTME: Deploys an admitted main commit as the dedicated host deployment user.
# ABOUTME: Checks the fetched revision and stages releases without general root privileges.
set -euo pipefail
umask 077
revision=${1:-}
if [[ ! "$revision" =~ ^[0-9a-f]{40}$ ]]; then
    echo 'Invalid deployment revision' >&2
    exit 2
fi
source /etc/photoframe-deploy/environment
export GIT_TERMINAL_PROMPT=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
export ANSIBLE_HOST_KEY_CHECKING=True
export ANSIBLE_PRIVATE_KEY_FILE="$DEPLOY_KEY"
export ANSIBLE_SSH_ARGS='-C -o ControlMaster=auto -o ControlPersist=60s -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes'
if [[ ! -d "$REPOSITORY_DIRECTORY/.git" ]]; then
    git clone --no-checkout "$REPOSITORY_URL" "$REPOSITORY_DIRECTORY"
fi
git -C "$REPOSITORY_DIRECTORY" remote set-url origin "$REPOSITORY_URL"
git -C "$REPOSITORY_DIRECTORY" fetch --no-tags --depth=1 origin main
fetched=$(git -C "$REPOSITORY_DIRECTORY" rev-parse FETCH_HEAD)
if [[ "$fetched" != "$revision" ]]; then
    echo 'Main changed before deployment; waiting for its validation' >&2
    exit 75
fi
git -C "$REPOSITORY_DIRECTORY" checkout --detach --force "$revision"
cd "$REPOSITORY_DIRECTORY"
"$CONTROLLER_VENV/bin/python" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: -r ansible/files/pip.txt
"$CONTROLLER_VENV/bin/python" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: -r ansible/requirements.txt
parameters=$(printf '{"photoframe_revision":"%s","ansible_user":"photoframe-deploy"}' "$revision")
"$CONTROLLER_VENV/bin/ansible-playbook" -i "$DEPLOY_INVENTORY" ansible/release.yml --extra-vars "$parameters"
