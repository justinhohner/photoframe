#!/bin/bash
set -e

# Wait for database directory to be available
mkdir -p /app/data

# Run migrations
python manage.py migrate

# Create superuser if it doesn't exist
python manage.py shell << EOF
from django.contrib.auth.models import User
if not User.objects.filter(username='admin').exists():
    User.objects.create_superuser('admin', 'admin@example.com', 'admin123')
    print('Superuser created')
else:
    print('Superuser already exists')
EOF

# Start the server
exec python manage.py runserver 0.0.0.0:8000