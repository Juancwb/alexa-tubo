#!/data/data/com.termux/files/usr/bin/bash
# Desliga a Alexa Tubo:  bash ~/alexa-tubo/parar.sh
pkill -f "_loop.sh" 2>/dev/null
pkill -f "server.py" 2>/dev/null
pkill -f "ngrok http" 2>/dev/null
termux-wake-unlock 2>/dev/null
echo "Alexa Tubo parada."
