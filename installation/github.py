# ABOUTME: Authenticates the host controller and registers single-job GitHub runners.
# ABOUTME: Keeps App credentials outside guest VMs and sanitizes API failures.
import argparse
import base64
import json
from pathlib import Path
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def app_token(app_id, private_key, now=None):
    now = int(time.time()) if now is None else now
    encode = lambda value: base64.urlsafe_b64encode(value).rstrip(b'=').decode()
    header = encode(json.dumps({'alg': 'RS256', 'typ': 'JWT'}, separators=(',', ':')).encode())
    payload = encode(json.dumps({'iat': now - 60, 'exp': now + 540, 'iss': str(app_id)}, separators=(',', ':')).encode())
    message = (header + '.' + payload).encode()
    signature = subprocess.run(['openssl', 'dgst', '-sha256', '-sign', str(private_key)],
        input=message, capture_output=True, check=True).stdout
    return message.decode() + '.' + encode(signature)


class GitHubApp:
    def __init__(self, app_id, installation_id, repository, private_key, endpoint='https://api.github.com'):
        self.app_id = app_id
        self.installation_id = installation_id
        self.repository = repository
        self.private_key = Path(private_key)
        self.endpoint = endpoint.rstrip('/')

    def request(self, method, path, data=None, token=None, missing_ok=False):
        if token is None:
            token = self.installation_token()
        body = None if data is None else json.dumps(data).encode()
        request = Request(self.endpoint + path, data=body, method=method, headers={
            'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
            'Content-Type': 'application/json', 'User-Agent': 'photoframe-runner',
            'X-GitHub-Api-Version': '2026-03-10'})
        try:
            with urlopen(request, timeout=30) as response:
                payload = response.read()
                return json.loads(payload) if payload else None
        except HTTPError as error:
            status = error.code
            error.close()
            if missing_ok and status == 404:
                return None
            raise RuntimeError('GitHub request failed with HTTP ' + str(status)) from None
        except URLError:
            raise RuntimeError('GitHub network request failed') from None

    def installation_token(self):
        result = self.request('POST', '/app/installations/' + str(self.installation_id) + '/access_tokens', {
            'repositories': [self.repository.split('/')[1]],
            'permissions': {'administration': 'write', 'actions': 'read'}},
            token=app_token(self.app_id, self.private_key))
        return result['token']

    def register_runner(self, name):
        return self.request('POST', '/repos/' + self.repository + '/actions/runners/generate-jitconfig', {
            'name': name, 'runner_group_id': 1,
            'labels': ['self-hosted', 'Linux', 'X64', 'photoframe-build'], 'work_folder': '_work'})

    def remove_runner(self, runner_id):
        self.request('DELETE', '/repos/' + self.repository + '/actions/runners/' + str(runner_id), missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('operation', choices=['register', 'remove', 'runs'])
    parser.add_argument('value')
    args = parser.parse_args()
    try:
        configuration = json.loads(Path(args.config).read_text())
        app = GitHubApp(**configuration)
        if args.operation == 'register':
            print(json.dumps(app.register_runner(args.value)))
        elif args.operation == 'remove':
            app.remove_runner(int(args.value))
        else:
            if args.value not in ['ci.yml', 'build.yml']:
                raise ValueError('Unknown workflow')
            result = app.request('GET', '/repos/' + app.repository + '/actions/workflows/' + args.value
                + '/runs?branch=main&event=push&per_page=20', missing_ok=True)
            print(json.dumps(result or {'workflow_runs': []}))
    except RuntimeError as error:
        parser.exit(1, str(error) + '\n')
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError):
        parser.exit(1, 'Runner configuration or signing failed\n')


if __name__ == '__main__':
    main()
