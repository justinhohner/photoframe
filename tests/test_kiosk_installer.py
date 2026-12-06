# ABOUTME: Checks the separate kiosk playbook and fullscreen launch contract.
# ABOUTME: Guards certificate verification and startup inside the Wayland session.
from pathlib import Path
import subprocess
import sys

import yaml


ANSIBLE = Path(__file__).resolve().parents[1] / 'ansible'


def test_kiosk_is_a_separate_playbook():
    play = yaml.safe_load((ANSIBLE / 'kiosk.yml').read_text())[0]
    names = {task['name'] for task in play['tasks']}
    assert 'Verify local slideshow with device certificate' in names
    assert 'Launch kiosk in the active desktop session' in names
    assert 'kiosk.yml' not in (ANSIBLE / 'install.yml').read_text()
    result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')),
        '-i', str(ANSIBLE / 'inventory.yml'), str(ANSIBLE / 'kiosk.yml'), '--syntax-check'],
        capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'playbook:' in result.stdout


def test_kiosk_service_uses_fullscreen_and_verified_loopback_https():
    unit = (ANSIBLE / 'files/photoframe-kiosk.service').read_text()
    assert 'Environment=GDK_BACKEND=wayland' in unit
    assert 'ExecStart=/usr/bin/python3 /usr/local/bin/photoframe-slideshow' in unit
    assert 'ignore' not in unit
    assert 'Restart=on-failure' in unit


def test_kiosk_autostart_holds_only_kiosk_lines():
    # Raspberry Pi OS runs labwc in merge mode, so the system autostart and the
    # personal one both run. Copying the system file duplicates every desktop
    # supervisor (#28); the personal file must carry only the kiosk start.
    play = yaml.safe_load((ANSIBLE / 'kiosk.yml').read_text())[0]
    tasks = [task for entry in play['tasks'] for task in entry.get('block', [entry])]
    sources = [task.get('ansible.builtin.copy', {}).get('src') for task in tasks]
    assert '/etc/xdg/labwc/autostart' not in sources
    start = next(task for task in tasks if task['name'] == 'Start the kiosk when labwc starts')
    assert start['ansible.builtin.blockinfile']['create'] is True
    cleanup = next(task for task in tasks if task['name'] == 'Remove a copied system autostart from earlier kiosk versions')
    assert any('kiosk_system_autostart' in condition for condition in cleanup['when'])
