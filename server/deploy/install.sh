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

echo "== proxy WARP (wireproxy, solo en 127.0.0.1:40000)"
# YouTube limita por IP la descarga de subtitulos; yt-dlp sale por Cloudflare WARP y,
# si falla, el servidor reintenta por acceso directo (ver README).
BIN="$APP/bin"
mkdir -p "$BIN"
gh_asset() { curl -fsSL "https://api.github.com/repos/$1/releases/latest" | grep -oE "https://[^\"]+$2\"" | tr -d '"' | head -1; }
[ -x "$BIN/wgcf" ] || { curl -fsSL -o "$BIN/wgcf" "$(gh_asset ViRb3/wgcf 'linux_amd64')"; chmod 755 "$BIN/wgcf"; }
[ -x "$BIN/wireproxy" ] || { curl -fsSL "$(gh_asset pufferffish/wireproxy 'wireproxy_linux_amd64\.tar\.gz')" | tar -xz --no-same-owner -C "$BIN" wireproxy; chmod 755 "$BIN/wireproxy"; }
WARP=/etc/vtt-warp
install -d -m 700 -o vtt -g vtt "$WARP"
if [ ! -f "$WARP/wgcf-profile.conf" ]; then
  (cd "$WARP" && "$BIN/wgcf" register --accept-tos >/dev/null && "$BIN/wgcf" generate >/dev/null)
fi
printf 'WGConfig = %s/wgcf-profile.conf\n\n[Socks5]\nBindAddress = 127.0.0.1:40000\n' "$WARP" > "$WARP/wireproxy.conf"
chown -R vtt:vtt "$WARP"
chmod 600 "$WARP"/*
grep -q '^YTDLP_PROXY=' "$ENV_FILE" || echo 'YTDLP_PROXY=socks5://127.0.0.1:40000' >> "$ENV_FILE"

echo "== dependencias Python"
cd "$APP/server"
env UV_CACHE_DIR=/root/.cache/uv UV_PYTHON_INSTALL_DIR=/opt/vtt-python /usr/local/bin/uv sync --no-dev --quiet

echo "== servicios"
cp "$APP"/server/deploy/vtt-*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now vtt-warp vtt-server vtt-tunnel vtt-register
systemctl restart vtt-warp vtt-server vtt-tunnel vtt-register

echo "== listo"
systemctl --no-pager --lines=0 status vtt-warp vtt-server vtt-tunnel vtt-register | grep -E "^(●|     Active)"
