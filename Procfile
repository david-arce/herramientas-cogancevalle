web: python manage.py collectstatic --no-input && MALLOC_ARENA_MAX=2 gunicorn herramientas_cg.wsgi:application --workers 4 --threads 4 --timeout 400 --max-requests 300 --max-requests-jitter 50
