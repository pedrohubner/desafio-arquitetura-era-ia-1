#!/bin/sh
# Sobe o LiteLLM e provisiona as chaves virtuais; o healthcheck só fica verde depois disso.
set -e
rm -f /tmp/ready
litellm --config /gateway/config.yaml --port 4000 &
PID=$!
until python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4000/health/liveliness')" 2>/dev/null; do
  kill -0 "$PID" || exit 1
  sleep 1
done
python /gateway/bootstrap_keys.py
touch /tmp/ready
wait "$PID"
