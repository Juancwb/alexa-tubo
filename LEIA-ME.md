# Alexa Tubo: YouTube Music no seu Echo, usando um Android velho

Como funciona: você fala com o Echo → a Alexa manda o pedido para o seu celular (pelo túnel HTTPS do ngrok) → o celular busca a música no YouTube Music → o Echo toca o áudio.

Como usar quando estiver pronto:
- "Alexa, peça ao tubo musical para tocar Legião Urbana"
- "Alexa, peça ao tubo musical para tocar a playlist rock nacional"
- Durante a música: "Alexa, próxima" / "Alexa, voltar" / "Alexa, pausar" / "Alexa, continuar"

Depois da música pedida, a fila segue no estilo "rádio" do YouTube Music, com músicas parecidas.

Tempo estimado: 40 a 60 minutos na primeira vez.

---

## Parte 1: Preparar o celular (10 min)

1. **Instale o Termux e o Termux:Boot**, os dois pela **mesma fonte**: os dois pelo F-Droid (f-droid.org) ou os dois pelo GitHub (github.com/termux). **Não use a Play Store.**
2. **Libere a bateria.** Em Configurações → Apps → **Termux** → Bateria, escolha **"Sem restrições"** (o nome muda conforme a marca: "Não otimizar", "Permitir atividade em segundo plano"). Faça o mesmo para o **Termux:Boot**.
3. **Abra o Termux:Boot uma vez.** Isso ativa o início automático quando o celular liga.
4. **Deixe o celular na tomada.** Se ele tiver a opção de limitar a carga (por exemplo "Proteger bateria" ou "Carga otimizada"), ative para a bateria não estufar.
5. **Mantenha o Wi-Fi ligado com a tela apagada.** Em alguns aparelhos isso fica em Wi-Fi → Avançado.

## Parte 2: Criar a conta no ngrok (5 min, grátis)

1. Crie uma conta em **ngrok.com**.
2. No painel, em **"Your Authtoken"**, copie o token.
3. Em **Domains**, pegue o seu **domínio estático grátis**. Ele tem um formato como `gato-azul-feliz.ngrok-free.app`. Anote-o.

## Parte 3: Instalar no celular (15 min)

1. Baixe o arquivo **alexa-tubo.zip** no celular. Ele vai para a pasta Downloads.
2. Abra o Termux e rode, uma linha por vez:
   ```
   termux-setup-storage
   ```
   (permita o acesso aos arquivos quando o celular pedir)
   ```
   pkg install -y unzip
   cd ~ && cp ~/storage/downloads/alexa-tubo.zip . && unzip -o alexa-tubo.zip
   bash ~/alexa-tubo/instalar.sh
   ```
3. Espere terminar (pode levar uns 10 minutos). Se aparecer alguma pergunta, aperte Enter.

## Parte 4: Criar a skill na Amazon (15 min)

Faça isto no computador, que é mais fácil. **Use a mesma conta Amazon do seu Echo.**

1. Acesse **developer.amazon.com/alexa/console/ask** e clique em **Create Skill**.
2. Preencha:
   - Nome: **Tubo Musical**
   - Idioma (locale): **Portuguese (BR)**
   - Tipo de experiência: **Other** → modelo **Custom**
   - Hosting: **Provision your own** (você vai usar o seu próprio servidor)
   - Template: **Start from Scratch**
3. No menu da esquerda, abra **Interaction Model → JSON Editor**. Apague o que estiver lá, cole todo o conteúdo do arquivo `skill/modelo-de-interacao.json` e clique em **Save**.
4. Abra **Interfaces**, ative **Audio Player** e clique em **Save**.
5. Abra **Endpoint** e configure:
   - Escolha **HTTPS**.
   - Em **Default Region**, coloque `https://SEU-DOMINIO.ngrok-free.app/alexa`.
   - No certificado SSL, escolha: **"My development endpoint is a sub-domain of a domain that has a wildcard certificate from a certificate authority"**.
   - Clique em **Save**.
6. Nessa mesma página aparece o **Skill ID** (começa com `amzn1.ask.skill.`). Copie-o.
7. Volte em Interaction Model e clique em **Build Skill**. Espere aparecer "Build Successful".
8. Na aba **Test**, mude "Off" para **"Development"**.

## Parte 5: Configurar e ligar (5 min)

1. No Termux, abra a configuração:
   ```
   nano ~/alexa-tubo/config.env
   ```
   Preencha `SKILL_ID`, `NGROK_TOKEN` e `NGROK_DOMINIO` (o domínio vai sem `https://`). Para salvar, aperte **Ctrl+O** e Enter. Para sair, **Ctrl+X**. No Termux, o Ctrl fica na barra de teclas extras.
2. Ligue o servidor:
   ```
   bash ~/alexa-tubo/iniciar.sh
   ```
   Deve aparecer **"OK: servidor local"** e **"OK: túnel funcionando"**.
3. **Teste a busca.** No navegador do celular, abra:
   `http://localhost:5000/teste/legiao urbana`
   O resultado precisa mostrar `"link_ok": true`. O campo `segundos_para_resolver` mostra quanto o celular demora para preparar cada música.
4. **Teste no Echo:** "Alexa, abrir tubo musical". 🎵

A partir daqui, se o celular reiniciar, o Termux:Boot liga tudo sozinho. O yt-dlp também se atualiza sozinho a cada 3 dias.

---

## Comandos úteis

| Para quê | Comando |
|---|---|
| Ligar | `bash ~/alexa-tubo/iniciar.sh` |
| Desligar | `bash ~/alexa-tubo/parar.sh` |
| Atualizar tudo (quando parar de tocar) | `bash ~/alexa-tubo/atualizar.sh` |
| Ver o que está acontecendo | `tail -n 40 ~/alexa-tubo/servidor.log` |
| Ver erros do túnel | `cat ~/alexa-tubo/ngrok.log` |

## Problemas comuns

**A Alexa diz que "houve um problema com a resposta da skill"**
- Rode o `iniciar.sh` e veja se as duas linhas aparecem com OK.
- Confira se o endpoint na skill termina em `/alexa`.
- Confira se o `SKILL_ID` está certo, sem espaços.

**A Alexa fala "Tocando..." mas não sai som (ou pula música)**
O Echo não conseguiu baixar o áudio direto do YouTube. Troque para `MODO="proxy"` no config.env e rode o `iniciar.sh` de novo. Nesse modo o áudio passa pelo celular. Atenção: o plano grátis do ngrok tem limite mensal de tráfego, por isso esse modo não é o padrão.

**O log mostra "Sign in to confirm you're not a bot"**
Exporte os cookies do YouTube de um navegador onde você está logado. A extensão "Get cookies.txt LOCALLY" faz isso. De preferência, use uma conta secundária. Salve o arquivo como `cookies.txt` dentro da pasta `alexa-tubo` e reinicie.

**Parou de funcionar depois de semanas**
O YouTube mudou alguma coisa. Rode `bash ~/alexa-tubo/atualizar.sh`.

**Para mudar o nome da skill ("tubo musical")**
No console, troque o `invocationName` no JSON Editor e faça Build de novo. O nome precisa ter duas palavras ou mais.

## Observações

- A skill fica em modo de desenvolvimento: só funciona nos Echos da sua conta e não precisa ser publicada.
- Extrair áudio do YouTube vai contra os termos de uso dele. É uma solução para uso pessoal.
- O servidor só aceita pedidos vindos da sua skill (pelo `SKILL_ID`).
