# Librería

Proyecto de la materia Desarrollo Web FullStack 2 (Unidades 3 y 4).
Django 5.2 con PostgreSQL en Docker, cuentas con django-allauth (correo y redes
sociales) y configuración en variables de entorno.

## Requisitos

- Docker con Docker Compose
- Git

## Arrancar el proyecto

1. Clona el repositorio. El nombre de la carpeta da nombre a los contenedores y al
   volumen de la base, así que clónalo en una carpeta propia:

       git clone https://github.com/Mist-08/libreria.git
       cd libreria

2. Crea tu `.env` a partir del ejemplo. Nunca se sube a GitHub:

       cp .env.ejemplo .env

3. Genera una clave secreta y pégala en `SECRET_KEY=` del `.env`:

       python3 -c "import secrets; print(secrets.token_urlsafe(50))"

4. Construye y arranca los contenedores:

       docker compose up -d --build

5. Crea las tablas y un superusuario:

       docker compose exec web python manage.py migrate
       docker compose exec web python manage.py createsuperuser

6. Abre <http://127.0.0.1:8000>. Usa `127.0.0.1` y no `localhost`: las redes
   sociales solo aceptan la URL de retorno que registraste.

7. Corre las pruebas:

       docker compose exec web python manage.py test

Cada vez que cambies el `.env`, aplica los cambios con `docker compose up -d`
(un `restart` no vuelve a leer el archivo).

## Variables de entorno

| Variable | Para qué | En desarrollo |
| --- | --- | --- |
| `DEBUG` | Modo de depuración | `True` |
| `SECRET_KEY` | Clave de Django | La que generaste (obligatoria) |
| `DATABASE_URL` | Conexión a PostgreSQL | `postgres://postgres:postgres@db:5432/postgres` |
| `POSTGRES_PASSWORD` | Contraseña con la que se crea la base | `postgres` |
| `PUERTO` | Puerto de tu equipo donde se publica el sitio | `8000` si no está definida |
| `<PROVEEDOR>_CLIENT_ID` y `<PROVEEDOR>_SECRET` | Llaves de Discord, GitHub, GitLab y Google | Vacías: el botón no aparece |

`POSTGRES_PASSWORD` solo se usa la primera vez, cuando el volumen está vacío. Si
la cambias después, cámbiala también dentro de PostgreSQL:

    docker compose exec db psql -U postgres -c "ALTER USER postgres PASSWORD 'nueva'"

### Otro puerto

Si el 8000 está ocupado, pon por ejemplo `PUERTO=8080` en el `.env`, aplica con
`docker compose up -d` y abre <http://127.0.0.1:8080>. Las URL de retorno de
las redes sociales también cambian de puerto: regístralas con el nuevo.

## Ingreso con redes sociales

Para activar un proveedor, registra la aplicación en su consola de
desarrolladores con esta URL de retorno y pon sus llaves en el `.env`:

    http://127.0.0.1:8000/cuentas/<proveedor>/login/callback/

donde `<proveedor>` es `discord`, `github`, `gitlab` o `google`. Solo aparecen
los botones de los proveedores que tienen `CLIENT_ID`. Las llaves no se dan de
alta en el admin: si una aplicación está en los dos lugares, allauth no sabe
cuál usar.
