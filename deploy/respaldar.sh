#!/usr/bin/env bash
# Respaldo de la Librería (reto 4.11): base de datos y portadas, con la fecha en el nombre.
# Borra los respaldos de más de 7 días. Se instala como ~/respaldar.sh.
set -euo pipefail
PROYECTO=/srv/libreria
DESTINO="$HOME/respaldos"
FECHA=$(date +%F)
mkdir -p "$DESTINO"
cd "$PROYECTO"

# Base de datos: -T para que la salida no pase por una terminal.
docker compose exec -T db pg_dump -U postgres postgres | gzip > "$DESTINO/libreria-$FECHA.sql.gz"

# Portadas: se copian del contenedor y se empaquetan.
TEMPORAL=$(mktemp -d)
docker compose cp web:/code/media "$TEMPORAL/media"
tar czf "$DESTINO/media-$FECHA.tgz" -C "$TEMPORAL" media
rm -rf "$TEMPORAL"

# Solo se conservan 7 días.
find "$DESTINO" -maxdepth 1 \( -name 'libreria-*.sql.gz' -o -name 'media-*.tgz' \) -mtime +7 -delete

echo "$(date '+%F %T') respaldo listo:"
ls -lh "$DESTINO"
