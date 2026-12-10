#!/data/data/com.termux/files/usr/bin/bash
# Instala tudo o que a Alexa Tubo precisa no Termux. Rode uma vez:
#   bash ~/alexa-tubo/instalar.sh
set -e
cd "$(dirname "$0")"

echo ">> Atualizando o Termux (pode demorar alguns minutos)..."
yes | pkg update
yes | pkg upgrade

echo ">> Instalando Python, Node.js e ferramentas..."
pkg install -y python nodejs proot resolv-conf curl tar nano

echo ">> Instalando bibliotecas Python..."
pip install -U -r requirements.txt

echo ">> Instalando o ngrok..."
case "$(uname -m)" in
  aarch64|arm64) ARQ="arm64" ;;
  armv7l|armv8l|arm) ARQ="arm" ;;
  x86_64) ARQ="amd64" ;;
  *) echo "Arquitetura $(uname -m) não reconhecida"; exit 1 ;;
esac
curl -fsSL "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-${ARQ}.tgz" -o /tmp/ngrok.tgz \
  || curl -fsSL "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-${ARQ}.tgz" -o "$HOME/ngrok.tgz"
tar -xzf /tmp/ngrok.tgz -C "$PREFIX/bin" 2>/dev/null || tar -xzf "$HOME/ngrok.tgz" -C "$PREFIX/bin"
chmod +x "$PREFIX/bin/ngrok"
rm -f /tmp/ngrok.tgz "$HOME/ngrok.tgz"

echo ">> Configurando início automático (app Termux:Boot)..."
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/iniciar-tubo.sh" <<BOOT
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
sleep 20
bash $HOME/alexa-tubo/iniciar.sh
BOOT
chmod +x "$HOME/.termux/boot/iniciar-tubo.sh" iniciar.sh parar.sh atualizar.sh _loop.sh

echo ""
echo "============================================================"
echo " Instalação concluída!"
echo " Próximo passo: preencha o config.env com"
echo "   nano ~/alexa-tubo/config.env"
echo " e depois inicie com"
echo "   bash ~/alexa-tubo/iniciar.sh"
echo "============================================================"
