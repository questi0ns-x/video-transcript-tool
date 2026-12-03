#!/usr/bin/env bash
# Instala/actualiza el servidor de transcripcion en Debian 12.
# Uso (como root, con el repo ya copiado en /opt/video-transcript-tool):
#   bash /opt/video-transcript-tool/server/deploy/install.sh
# Idempotente. No toca Node, Docker ni nginx del sistema.
set -euo pipefail

APP=/opt/video-transcript-tool
ENV_FILE=/etc/vtt.env

# Solo se usa apt si falta algo: en un VPS compartido no queremos tocar el
# estado de dpkg de otros paquetes. ffmpeg no es imprescindible (yt-dlp no
# convierte el audio y faster-whisper lo decodifica con PyAV).
missing=()
for pkg in curl unzip; do command -v "$pkg" >/dev/null || missing+=("$pkg"); done
if [ ${#missing[@]} -gt 0 ]; then
  echo "== paquetes: ${missing[*]}"
  apt-get update -qq
  apt-get install -y -qq "${missing[@]}" ca-certificates >/dev/null
fi

if ! command -v cloudflared >/dev/null; then
  echo "== cloudflared"
  curl -fsSL -o /tmp/cloudflared.deb \
    https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
  dpkg -i /tmp/cloudflared.deb >/dev/null
  rm -f /tmp/cloudflared.deb
fi

if [ ! -x /usr/local/bin/uv ]; then
  echo "== uv"
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh >/dev/null
fi

if [ ! -x /opt/deno/bin/deno ]; then
  echo "== deno"
  curl -fsSL https://deno.land/install.sh | env DENO_INSTALL=/opt/deno sh -s -- -y --no-modify-path >/dev/null
fi

echo "== usuario vtt"
id vtt >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin vtt
# El codigo y el entorno Python son de root (vtt no puede modificar lo que
# root ejecuta); vtt solo escribe en la cache y en los modelos de Whisper.
mkdir -p "$APP/.models" "$APP/.cache/vtt"
chown -R root:root "$APP"
chown -R vtt:vtt "$APP/.models" "$APP/.cache/vtt"

if [ ! -f "$ENV_FILE" ]; then
  echo "== $ENV_FILE (nuevo, con secreto aleatorio)"
  cat > "$ENV_FILE" <<EOF
SERVER_SECRET=$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 40)
WORKER_URL=https://video-transcript-worker.questi0ns-x.workers.dev
WHISPER_MODEL=small
WHISPER_COMPUTE=int8
WHISPER_THREADS=3
MAX_DURATION_MIN=90
JOB_TTL_MIN=60
EOF
fi
chown root:vtt "$ENV_FILE"
chmod 640 "$ENV_FILE"

echo "== dependencias Python"
cd "$APP/server"
env UV_CACHE_DIR=/root/.cache/uv UV_PYTHON_INSTALL_DIR=/opt/vtt-python /usr/local/bin/uv sync --no-dev --quiet

echo "== servicios"
cp "$APP"/server/deploy/vtt-*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now vtt-server vtt-tunnel vtt-register
systemctl restart vtt-server vtt-tunnel vtt-register

echo "== listo"
systemctl --no-pager --lines=0 status vtt-server vtt-tunnel vtt-register | grep -E "^(●|     Active)"
