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
    assert 'Environment=COG_PLATFORM_WL_VIEW_FULLSCREEN=1' in unit
    assert 'Environment=LIBGL_ALWAYS_SOFTWARE=1' in unit
    assert 'ExecStart=/usr/bin/cog --platform=wl https://127.0.0.1/kiosk/' in unit
    assert 'ignore' not in unit
    assert 'Restart=on-failure' in unit
