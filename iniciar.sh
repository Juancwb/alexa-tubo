#!/data/data/com.termux/files/usr/bin/bash
# Liga a Alexa Tubo:  bash ~/alexa-tubo/iniciar.sh
cd "$(dirname "$0")"
set -a; . ./config.env; set +a

if [ -z "$NGROK_TOKEN" ] || [ -z "$NGROK_DOMINIO" ]; then
  echo "Preencha NGROK_TOKEN e NGROK_DOMINIO no config.env antes (nano ~/alexa-tubo/config.env)"
  exit 1
fi
[ -z "$SKILL_ID" ] && echo "Aviso: SKILL_ID vazio. Funciona para testar, mas preencha depois por segurança."

bash ./parar.sh >/dev/null 2>&1
termux-wake-lock 2>/dev/null

# Registra o token do ngrok (só precisa uma vez, mas não faz mal repetir)
termux-chroot ngrok config add-authtoken "$NGROK_TOKEN" >/dev/null 2>&1

nohup bash ./_loop.sh servidor >/dev/null 2>&1 &
nohup bash ./_loop.sh ngrok >/dev/null 2>&1 &

echo "Iniciando... aguarde uns 15 segundos."
sleep 15
if curl -fs "http://127.0.0.1:${PORT:-5000}/" >/dev/null; then
  echo "OK: servidor local respondendo."
else
  echo "ERRO: servidor local não respondeu. Veja: tail -n 30 ~/alexa-tubo/servidor-saida.log"
fi
if curl -fs "https://${NGROK_DOMINIO}/" >/dev/null; then
  echo "OK: túnel funcionando em https://${NGROK_DOMINIO}"
  echo "Endpoint para colar na skill: https://${NGROK_DOMINIO}/alexa"
else
  echo "O túnel ainda não respondeu. Espere um pouco e teste de novo, ou veja: cat ~/alexa-tubo/ngrok.log"
fi
