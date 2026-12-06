# ABOUTME: Verifies build VM provisioning and isolation from host and LAN resources.
# ABOUTME: Checks real libvirt XML and firewall configuration used by the runner installer.
from pathlib import Path
from xml.etree import ElementTree

from jinja2 import Environment, FileSystemLoader, StrictUndefined
import yaml


ROOT = Path(__file__).resolve().parent.parent
VALUES = {'runner_bridge': 'virbr-pframe', 'runner_gateway': '192.168.140.1',
    'runner_address': '192.168.140.2', 'runner_mac': '52:54:00:50:46:01'}


def render(name):
    environment = Environment(loader=FileSystemLoader(ROOT / 'ansible/templates'), undefined=StrictUndefined)
    return environment.get_template(name).render(**VALUES)


def test_build_network_has_its_own_nat_bridge_and_fixed_guest_address():
    network = ElementTree.fromstring(render('runner-network.xml.j2'))
    assert network.findtext('name') == 'photoframe-build'
    assert network.find('forward').get('mode') == 'nat'
    assert network.find('bridge').get('name') == VALUES['runner_bridge']
    address = network.find('ip/dhcp/host')
    assert address.get('ip') == VALUES['runner_address']
    assert address.get('mac') == VALUES['runner_mac']


def test_build_firewall_limits_only_build_network_and_blocks_private_destinations():
    firewall = render('runner-firewall.nft.j2')
    assert 'flush ruleset' not in firewall
    assert 'destroy table inet photoframe_runner' in firewall
    assert 'iifname "virbr-pframe" jump guest_input' in firewall
    assert 'iifname "virbr-pframe" jump guest_forward' in firewall
    for destination in ['10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', '169.254.0.0/16']:
        assert destination in firewall
    assert 'udp dport { 53, 67 } accept' in firewall
    assert 'tcp dport { 80, 443 } accept' in firewall
    assert firewall.count('counter drop') >= 3


def test_build_storage_does_not_resize_or_reformat_existing_volumes():
    play = yaml.safe_load((ROOT / 'ansible/runner.yml').read_text())[0]
    tasks = play['tasks']
    create = next(task for task in tasks if task['name'] == 'Allocate dedicated build volume')
    assert create['ansible.builtin.command']['creates'] == '/dev/ubuntu-vg/photoframe-build'
    format_task = next(task for task in tasks if task['name'] == 'Format the allocated build volume')
    assert 'runner_volume.changed' in format_task['when']
    assert 'runner_filesystem.rc == 2' in format_task['when']


def test_guest_image_has_dedicated_build_identity_and_no_host_credentials():
    values = dict(VALUES, runner_archive_url='https://github.com/actions/runner/archive.tar.gz', runner_archive_sha256='a' * 64)
    environment = Environment(loader=FileSystemLoader(ROOT / 'ansible/templates'), undefined=StrictUndefined)
    configuration = yaml.safe_load(environment.get_template('runner-base.yml.j2').render(**values))
    user = configuration['users'][0]
    assert user['name'] == 'photoframe-build'
    assert user['lock_passwd'] is True
    assert user['sudo'] is None
    assert configuration['ssh_pwauth'] is False
    assert configuration['disable_root'] is True
    assert 'docker.io' in configuration['packages']
    assert len(configuration['runcmd']) == 1
    commands = str(configuration['runcmd'])
    assert 'sha256sum --check' in commands
    assert 'PHOTOFRAME_BASE_READY' in commands
    assert 'app.pem' not in commands
    assert configuration['power_state']['mode'] == 'poweroff'


def test_guest_runner_stops_after_one_job_as_nonroot():
    service = (ROOT / 'ansible/templates/runner-guest.service.j2').read_text()
    assert 'User=photoframe-build' in service
    assert '--jitconfig' in service
    assert 'ExecStopPost=+/usr/bin/systemctl poweroff' in service
    assert 'Restart=always' not in service


def test_host_cycle_uses_disposable_overlays_and_no_guest_host_mounts():
    import subprocess
    script = ROOT / 'ansible/files/runner-cycle.sh'
    source = script.read_text()
    result = subprocess.run(['bash', '-n', str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ''
    assert 'qemu-img create -f qcow2 -F qcow2 -b "$BASE_IMAGE"' in source
    assert 'register "$domain" >"$instance/registration.json"' in source
    assert '--serial=pty' in source
    assert '--console=pty,target_type=serial' in source
    assert '--filesystem' not in source
    assert 'app.pem' not in source
    assert 'definitions=$(virsh list --all --name)' in source
    assert 'virsh destroy "$domain"' in source
    assert 'remove "$runner_id"' in source


def test_controller_cache_stays_inside_its_writable_state_directory():
    service = (ROOT / 'ansible/templates/runner-controller.service.j2').read_text()
    assert 'ProtectSystem=strict' in service
    assert 'Environment=XDG_CACHE_HOME=/var/lib/photoframe-runner/cache' in service


def test_guest_configuration_is_generated_without_standard_input(tmp_path):
    import json
    import subprocess
    registration = tmp_path / 'registration.json'
    registration.write_text(json.dumps({'encoded_jit_config': 'single-job-configuration'}))
    service = tmp_path / 'guest.service'
    service.write_text('[Service]\nUser=photoframe-build\n')
    source = (ROOT / 'ansible/files/runner-cycle.sh').read_text()
    assert 'jq --null-input --slurpfile registration' in source
    result = subprocess.run(['jq', '--null-input', '--slurpfile', 'registration', str(registration),
        '--rawfile', 'service', str(service), '--from-file', str(ROOT / 'ansible/files/runner-guest.jq')],
        stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ''
    configuration = json.loads(result.stdout)
    assert configuration['write_files'][0]['content'] == 'single-job-configuration'
    assert configuration['write_files'][0]['owner'] == 'photoframe-build:photoframe-build'
    assert configuration['write_files'][1]['content'] == service.read_text()
    assert configuration['runcmd'][-1] == ['systemctl', 'start', 'photoframe-build']
