#!/bin/bash
set -eu
umask 077

# Wait for database directory to be available
mkdir -p data/images staticfiles

# Run migrations
python manage.py migrate

python manage.py collectstatic --noinput

# Start the server
exec gunicorn photoframe.wsgi:application --bind "${PHOTOFRAME_BIND:-0.0.0.0:8000}" --workers 2 --access-logfile - --error-logfile -