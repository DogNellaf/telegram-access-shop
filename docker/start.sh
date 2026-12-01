#!/bin/sh
set -eu
python manage.py migrate --noinput
python manage.py seed_catalog
python manage.py purge_demo
exec gunicorn access_shop.wsgi:application --bind 0.0.0.0:8000 --workers "${WEB_CONCURRENCY:-2}" --threads 2 --timeout 30 --access-logfile -
