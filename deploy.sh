#!/usr/bin/env bash
set -e

source deploy.conf

IMAGE_NAME=$(echo "$APP_NAME" | tr '[:upper:]' '[:lower:]')

echo "==> Build $IMAGE_NAME"
docker build -t "$IMAGE_NAME" .

echo "==> Stop/remove contenedor previo (si existe)"
docker rm -f "$IMAGE_NAME" 2>/dev/null || true

echo "==> Run $IMAGE_NAME en 127.0.0.1:$HOST_PORT"
docker run -d \
  --name "$IMAGE_NAME" \
  --restart unless-stopped \
  -p 127.0.0.1:"$HOST_PORT":8501 \
  --env-file /opt/config/"$APP_NAME"/.env \
  -v /opt/config/"$APP_NAME":/opt/config/"$APP_NAME":ro \
  "$IMAGE_NAME"

echo "==> Healthcheck"
sleep 5
curl -s -o /dev/null -w "Streamlit health -> %{http_code} (200)\n" \
  "http://127.0.0.1:$HOST_PORT/$BASE_PATH/_stcore/health"
