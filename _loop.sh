#!/data/data/com.termux/files/usr/bin/bash
# Mantém o servidor ou o túnel rodando; se cair, sobe de novo. Não rode à mão.
cd "$(dirname "$0")"
set -a; . ./config.env; set +a
export PUBLIC_URL="https://${NGROK_DOMINIO}"
while true; do
  if [ "$1" = "servidor" ]; then
    # Atualiza o yt-dlp sozinho a cada 3 dias (o YouTube muda com frequência)
    if [ -z "$(find .ultima-atualizacao -mtime -3 2>/dev/null)" ]; then
      pip install -q -U yt-dlp yt-dlp-ejs ytmusicapi >> servidor-saida.log 2>&1 && touch .ultima-atualizacao
    fi
    python server.py >> servidor-saida.log 2>&1
  else
    termux-chroot ngrok http "${PORT:-5000}" --url="$NGROK_DOMINIO" --log=stdout --log-level=warn > ngrok.log 2>&1
  fi
  echo "$(date) $1 parou, reiniciando em 10s" >> reinicios.log
  sleep 10
done
