# ABOUTME: Admits successful current-main builds before invoking the separate deploy user.
# ABOUTME: Keeps GitHub credentials and release state outside build guests and deploy checkouts.
set -euo pipefail
umask 077
source /etc/photoframe-deploy/environment
export GIT_TERMINAL_PROMPT=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
exec 9>"$STATE_DIRECTORY/deployment.lock"
flock -n 9 || exit 0
revision=$(git ls-remote --exit-code "$REPOSITORY_URL" refs/heads/main | awk '{print $1}')
if [[ -f "$STATE_DIRECTORY/last-success" && "$(cat "$STATE_DIRECTORY/last-success")" == "$revision" ]]; then
    exit 0
fi
if [[ -f "$STATE_DIRECTORY/last-failure" && "$(cat "$STATE_DIRECTORY/last-failure")" == "$revision" ]]; then
    echo 'Current main deployment requires intervention; inspect the recorded failure'
    exit 0
fi
python3 /usr/local/lib/photoframe-runner/github.py --config /etc/photoframe-runner/app.json runs ci.yml >"$STATE_DIRECTORY/ci.json"
python3 /usr/local/lib/photoframe-runner/github.py --config /etc/photoframe-runner/app.json runs build.yml >"$STATE_DIRECTORY/build.json"
approved=$(python3 /usr/local/lib/photoframe-runner/release.py --repository "$REPOSITORY" --revision "$revision" \
    --ci-file "$STATE_DIRECTORY/ci.json" --build-file "$STATE_DIRECTORY/build.json")
if [[ -z "$approved" ]]; then
    echo 'Waiting for successful hosted CI and isolated build for current main'
    exit 0
fi
status=0
setpriv --reuid=photoframe-deploy --regid=photoframe-deploy --init-groups --reset-env \
    /bin/bash /usr/local/lib/photoframe-runner/deploy.sh "$approved" || status=$?
if (( status == 75 )); then
    exit 0
fi
if (( status != 0 )); then
    printf '%s\n' "$approved" >"$STATE_DIRECTORY/last-failure"
    echo 'Deployment failed; success was not recorded and automatic retries for this revision are stopped' >&2
    exit "$status"
fi
printf '%s\n' "$approved" >"$STATE_DIRECTORY/.last-success.tmp"
mv "$STATE_DIRECTORY/.last-success.tmp" "$STATE_DIRECTORY/last-success"
rm -f "$STATE_DIRECTORY/last-failure"
printf 'Deployed and verified main revision %s\n' "$approved"
