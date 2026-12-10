#!/data/data/com.termux/files/usr/bin/bash
# Atualiza yt-dlp e cia. Rode quando as músicas pararem de tocar:
#   bash ~/alexa-tubo/atualizar.sh
cd "$(dirname "$0")"
yes | pkg upgrade
pip install -U -r requirements.txt
bash ./iniciar.sh
