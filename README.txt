herramientas-cogancevalle
=========================

Dos servicios en el mismo repositorio:

  backend/    Django: el API JSON, la sesión, las descargas de Excel y /admin/.
              No sirve pantallas: cada URL de pantalla solo valida el permiso y responde JSON
              (el front lo consulta con /api/pantalla/?ruta=...).
  frontend/   React (Vite). server.js sirve la build y le pasa a Django todo lo que no es una
              pantalla ni un archivo del front (el API, las descargas, /admin/, /logout/).
              El navegador ve un solo dominio: la sesión y el CSRF funcionan sin CORS.

Desarrollo local
----------------
Backend (las pruebas necesitan PostgreSQL y PYTHONUTF8=1; el .env puede quedar en la raíz):

    python -m venv venv
    venv\Scripts\activate
    pip install -r backend\requirements.txt      (está en UTF-16)
    cd backend
    python manage.py runserver

Front (en otra terminal; pasa el API a Django en 127.0.0.1:8000):

    cd frontend
    pnpm install
    pnpm dev           -> http://localhost:5173
    pnpm lint
    pnpm test

Como en producción: pnpm build y luego, con BACKEND_URL=http://127.0.0.1:8000, node server.js

Despliegue (Railway)
--------------------
- Servicio backend (Django): directorio raíz /backend. Arranca con backend/Procfile
  (gunicorn escucha en [::]:$PORT, también en la red privada). Fijar PORT=8000.
- Servicio de carga (bot_bd, CARGA_BD=1): directorio raíz /backend.
- Servicio front: directorio raíz /frontend. Railpack ejecuta pnpm install, pnpm build y
  pnpm start (node server.js). Variable BACKEND_URL con la dirección privada del backend,
  p. ej. http://${{backend.RAILWAY_PRIVATE_DOMAIN}}:8000. El dominio público va en este servicio.
- Django conserva el dominio público en ALLOWED_HOSTS y CSRF_TRUSTED_ORIGINS (el front reenvía
  el Host original). Otro dominio: variables ALLOWED_HOSTS_EXTRA y CSRF_TRUSTED_ORIGINS_EXTRA.
