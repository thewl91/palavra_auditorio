# QUAL É A PALAVRA?

Jogo de auditório para adivinhar a palavra letra por letra, com botões físicos da ESP32 e sincronização pelo Firebase. Projeto **separado** do Game Show — não mexe em nada dele.

- **Site (TV / palco):** https://thewl91.github.io/palavra_auditorio/
- **Celular do apresentador:** https://thewl91.github.io/palavra_auditorio/?papel=apresentador
- **Repositório:** https://github.com/thewl91/palavra_auditorio
- **Firebase:** mesmo projeto `golagolwl` do Game Show.
  - `/palavra/estado` — estado completo do jogo (só o palco/TV escreve)
  - `/palavra/comando` — comandos do apresentador (slot único)
  - `/gameshow/buzzer` — botões físicos da ESP32 (**o mesmo do Game Show**: mesmo sketch, não precisa regravar nada; Jogador 1 = GPIO 14, Jogador 2 = GPIO 27)

## Como jogar

1. Abra o site na TV (modo **Palco / TV**) e o link do apresentador no celular.
2. O apresentador toca em **COMEÇAR O JOGO** → contagem de 5 segundos → a TV mostra a **dica** e a palavra em **quadradinhos** (um por letra).
3. Quem apertar o botão primeiro **responde a primeira letra**: o jogador fala a letra em voz alta e o apresentador toca nela no teclado A–Z do celular.
   - **Letra certa:** revela todas as ocorrências — **+10 pontos por ocorrência** (letra que aparece 2x = +20).
   - **Letra errada:** **−10 pontos**.
   - Depois de cada letra julgada, a vez passa **automaticamente** para o outro jogador — não precisa apertar o botão de novo.
4. A qualquer momento, um jogador pode apertar o botão para **adivinhar a palavra inteira**: ele fala a palavra, o apresentador toca em **🎯 Adivinhar a palavra**, digita e toca em **Conferir**.
   - **Palavra certa:** o jogador **ganha a rodada na hora** + bônus de **10 pontos por letra** da palavra (palavra de 9 letras = +90).
   - **Palavra errada:** **−20 pontos**, e a vez da próxima letra passa para o outro jogador.
5. Se a última letra escondida for revelada por um palpite de letra, quem revelou **completa a palavra e ganha a rodada** (com o mesmo bônus).
6. O apresentador pode tocar em **👁️ Revelar palavra** para mostrar a palavra inteira e encerrar a rodada sem vencedor.
7. **➡️ Próxima palavra** sorteia outra palavra (sem repetir até o banco esgotar) mantendo o placar. **🔄 Zerar Placar** volta à tela inicial com o placar zerado.

## Cadastro de palavras (apresentador, aba Banco)

- Digite a palavra e a dica, toque em **Adicionar palavra**.
- Escreva a palavra **com os acentos certinhos** (`FOGÃO`, `SOFÁ`, `LÁPIS`): ela aparece acentuada na TV. O teclado A–Z revela as letras acentuadas junto (tocar em **A** revela A, Á, Â e Ã; tocar em **C** revela C e Ç). Espaço dentro da palavra vira intervalo entre os quadradinhos e hífen já nasce visível (`RUBRO-NEGRO`).
- O banco já vem com 87 palavras (cozinha, quarto, frutas, animais, profissões, festa, Flamengo, anos 90/2000) e fica salvo no celular do apresentador.

## Firebase — regras

O arquivo `firebase-rules.json` é a cópia completa das regras atuais do projeto **mais** o nó `palavra` (leitura e escrita liberadas). Para ativar, cole o conteúdo dele em: Firebase Console → Realtime Database → Regras → Publicar.

## Teste

Teste headless (Playwright, Firebase falso) em `tests/palavra-test1.py` — cobre tela de espera, contagem, buzzer, letra certa/errada, troca de vez, palpite errado/certo, revelar palavra, próxima palavra e zero erros JS:

```bash
cd ~/workspace/palavra-auditorio
python3 -m http.server 8942
~/workspace/.venv-playwright/bin/python tests/palavra-test1.py
```

## Versão

A versão atual aparece no topo da TV (formato `vDD/MM HH:MM`).
