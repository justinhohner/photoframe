# ABOUTME: Exercises installer HTTPS templates against real nginx and Gunicorn processes.
# ABOUTME: Verifies certificates, proxy scheme handling, network restrictions, and socket permissions.
import secrets
import ssl
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined


ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.container
def test_installer_https_proxy(tmp_path):
    identity = secrets.token_hex(4)
    base_image = 'photoframe-proxy-base:' + identity
    image = 'photoframe-proxy-test:' + identity
    container = None
    log = tmp_path / 'build.log'
    with log.open('w') as output:
        build = subprocess.run(['docker', 'build', '-t', base_image, str(ROOT)],
            stdout=output, stderr=subprocess.STDOUT)
    assert build.returncode == 0, log.read_text()
    try:
        environment = Environment(loader=FileSystemLoader(ROOT / 'ansible/templates'), undefined=StrictUndefined)
        values = {'ansible_facts': {'hostname': 'piframe'},
            'photoframe_platform': {'workers': 1},
            'photoframe_names': ['piframe', 'piframe.local', 'localhost', '127.0.0.1'],
            'photoframe_allowed_networks': ['127.0.0.1/32'],
            'photoframe_credentials': {'secret_key': secrets.token_urlsafe(64)}}
        for template, name in [('openssl.cnf.j2', 'openssl.cnf'), ('nginx.conf.j2', 'nginx.conf'),
                ('photoframe.service.j2', 'photoframe.service'), ('environment.j2', 'environment')]:
            (tmp_path / name).write_text(environment.get_template(template).render(**values))
        key = tmp_path / 'device.key'
        certificate = tmp_path / 'device.crt'
        result = subprocess.run(['openssl', 'req', '-new', '-x509', '-newkey', 'rsa:2048', '-nodes',
            '-days', '1', '-keyout', str(key), '-out', str(certificate), '-config', str(tmp_path / 'openssl.cnf')],
            capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        (tmp_path / 'Dockerfile').write_text('''# ABOUTME: Runs actual native proxy services for installer verification.
# ABOUTME: Validates the unit and runtime permissions without a device or password vault.
ARG PHOTOFRAME_IMAGE
FROM ${PHOTOFRAME_IMAGE}
USER root
RUN apt-get update && apt-get install -y --no-install-recommends nginx systemd openssl && rm -rf /var/lib/apt/lists/*
COPY nginx.conf /etc/nginx/sites-enabled/photoframe
COPY openssl.cnf device.key device.crt /etc/photoframe/tls/
COPY environment /etc/photoframe/environment
COPY photoframe.service /etc/systemd/system/photoframe.service
RUN mkdir -p /opt/photoframe /var/lib/photoframe/images /var/cache/photoframe/static /run/photoframe \\
    && ln -s /app /opt/photoframe/current && ln -s /opt/venv /app/venv \\
    && chown -R photoframe:photoframe /var/lib/photoframe /var/cache/photoframe \\
    && chown photoframe:www-data /run/photoframe && chmod 750 /run/photoframe \\
    && chmod 600 /etc/photoframe/tls/device.key /etc/photoframe/environment \\
    && systemd-analyze verify /etc/systemd/system/photoframe.service
ENV PHOTOFRAME_DATA_DIR=/var/lib/photoframe PHOTOFRAME_STATIC_ROOT=/var/cache/photoframe/static PHOTOFRAME_HTTPS=1
ENTRYPOINT ["/bin/sh", "-c", "runuser -u photoframe -g www-data -- python manage.py migrate --noinput && runuser -u photoframe -g www-data -- python manage.py collectstatic --noinput && nginx -t && nginx && exec runuser -u photoframe -g www-data -- gunicorn photoframe.wsgi:application --bind unix:/run/photoframe/gunicorn.sock --umask 007 --pid /run/photoframe/gunicorn.pid --access-logfile - --error-logfile -"]
''')
        with log.open('w') as output:
            build = subprocess.run(['docker', 'build', '--build-arg', 'PHOTOFRAME_IMAGE=' + base_image,
                '-t', image, str(tmp_path)], stdout=output, stderr=subprocess.STDOUT)
        assert build.returncode == 0, log.read_text()
        container = subprocess.check_output(['docker', 'run', '-d', '-p', '127.0.0.1::443',
            '-e', 'SECRET_KEY=' + values['photoframe_credentials']['secret_key'],
            '-e', 'ALLOWED_HOSTS=127.0.0.1,localhost,piframe,piframe.local', image], text=True).strip()
        port = subprocess.check_output(['docker', 'port', container, '443/tcp'], text=True).strip().rsplit(':', 1)[1]
        context = ssl.create_default_context(cafile=str(certificate))
        for _ in range(120):
            try:
                with pytest.raises(HTTPError) as denied:
                    urlopen('https://127.0.0.1:' + port + '/', context=context, timeout=1)
                assert denied.value.code == 403
                denied.value.close()
                break
            except (URLError, TimeoutError, ConnectionError):
                time.sleep(0.25)
        else:
            pytest.fail(subprocess.check_output(['docker', 'logs', container], text=True, stderr=subprocess.STDOUT))
        check = subprocess.run(['docker', 'exec', container, 'python', '-c',
            'import ssl, urllib.request; context=ssl.create_default_context(cafile="/etc/photoframe/tls/device.crt"); '
            'response=urllib.request.urlopen("https://127.0.0.1/admin/login/", context=context, timeout=5); '
            'assert response.status == 200; assert "Secure" in response.headers.get("Set-Cookie", ""); '
            'response.close(); print("HTTPS login and secure cookies verified")'], capture_output=True, text=True)
        assert check.returncode == 0, check.stdout + check.stderr
        maintenance = subprocess.run(['docker', 'exec', container, 'python', '-c',
            'from pathlib import Path; import ssl, urllib.request, urllib.error; '
            'flag=Path("/run/photoframe-maintenance"); flag.touch(); '
            'context=ssl.create_default_context(cafile="/etc/photoframe/tls/device.crt"); '
            'request=urllib.request.Request("https://127.0.0.1/admin/login/"); '
            'response=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), urllib.request.HTTPErrorProcessor()).open(request)'],
            capture_output=True, text=True)
        assert maintenance.returncode == 1
        assert 'HTTP Error 503: Service Temporarily Unavailable' in maintenance.stderr
        assert maintenance.stdout == ''
        subprocess.run(['docker', 'exec', container, 'rm', '/run/photoframe-maintenance'], check=True, capture_output=True)
        permissions = subprocess.check_output(['docker', 'exec', container, 'stat', '-c', '%a %U %G',
            '/run/photoframe/gunicorn.sock'], text=True).strip()
        assert permissions == '770 photoframe www-data'
    finally:
        if container:
            subprocess.run(['docker', 'rm', '-f', container], check=True, capture_output=True)
        for tag in [image, base_image]:
            inspect = subprocess.run(['docker', 'image', 'inspect', tag], capture_output=True)
            if inspect.returncode == 0:
                subprocess.run(['docker', 'image', 'rm', tag], check=True, capture_output=True)
