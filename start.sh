#!/bin/sh
# Production start script (Railway, or any Linux host).
# 1. apply database migrations  2. add sample data only if the catalogue is empty  3. start Gunicorn
set -e
flask db upgrade
flask seed --if-empty
# Gunicorn binds to 0.0.0.0:$PORT automatically when the platform sets PORT.
exec gunicorn run:app --workers 2 --threads 2 --timeout 120 --access-logfile -
