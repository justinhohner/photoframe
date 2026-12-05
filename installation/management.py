# ABOUTME: Runs Django management commands using private configuration on standard input.
# ABOUTME: Keeps signing keys and administrator passwords out of process arguments.
import io
import json
import os
from pathlib import Path
import sys


def main():
    configuration = json.load(sys.stdin)
    os.environ.update(configuration['environment'])
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'photoframe.settings')
    sys.stdin = io.StringIO(configuration.get('password', ''))
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path.cwd()))
    from django.core.management import execute_from_command_line
    execute_from_command_line(['manage.py', *sys.argv[1:]])


if __name__ == '__main__':
    main()
