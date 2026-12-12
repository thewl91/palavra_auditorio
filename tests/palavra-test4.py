import asyncio, json, subprocess, sys, time
from playwright.async_api import async_playwright
exec(open('/home/hatch/workspace/gs-test-fake.py').read())
# Regressao dos bugs de sincronia + palpite rapido.
# O sync TV->celular SIMULA o Firebase de verdade: null e lista vazia
# somem do estado gravado. Era isso que deixava as letras de A-Z
# marcadas da rodada anterior no celular do apresentador.
STAGING = '/home/hatch/workspace/palavra-auditorio'
SEED = """
window.__fakeStore['palavra/estado'] = {
  mode: 'lobby', role: 'host', roomId: 'PALAVRA',
  players: {1:{name:'Jogador 1', avatar:'\\u{1F981}', score:0}, 2:{name:'Jogador 2', avatar:'\\u{1F988}', score:0}},
  bank: [{word:'GELADEIRA',hint:'Cozinha'},{word:'SOFA',hint:'Sala'},{word:'BANANA',hint:'Fruta'},
         {word:'LAPIS',hint:'Escola'},{word:'MOCHILA',hint:'Escola'},{word:'ABAJUR',hint:'Sala'}],
  playedIndices: [], currentIndex: -1, hint: '', word: '', revealed: [], triedLetters: [],
  buzzedPlayer: null, turnPlayer: null, phase: 'waitBuzz', lastFlash: null,
  roundWinner: null, roundOver: false, countdown: null, buzzTimeLeft: null
};
window.__fakeStore['palavra/comando'] = null;
"""

def sanitize(estado):
    # O que o Firebase faz ao gravar: null e lista vazia somem.
    return {k: v for k, v in estado.items() if v is not None and v != []}

async def main():
    server = subprocess.Popen([sys.executable, '-m', 'http.server', '8942'],
                              cwd=STAGING, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch()
            errors = []
            tv = await b.new_page(viewport={'width': 1280, 'height': 720})
            tv.on('pageerror', lambda e: errors.append('TV:' + str(e)))
            await tv.add_init_script(FAKE)
            await tv.add_init_script(SEED)
            await tv.goto('http://127.0.0.1:8942/index.html', wait_until='domcontentloaded')
            await tv.wait_for_timeout(2500)
            await tv.evaluate("startAsHost()")
            await tv.wait_for_timeout(500)

            async def tv_estado():
                return await tv.evaluate("() => window.__fakeStore['palavra/estado']")

            estado = await tv_estado()
            cel = await b.new_page(viewport={'width': 390, 'height': 844})
            cel.on('pageerror', lambda e: errors.append('CEL:' + str(e)))
            await cel.add_init_script(FAKE)
            await cel.add_init_script(f"window.__fakeStore['palavra/estado'] = {json.dumps(sanitize(estado))};")
            await cel.add_init_script("window.__fakeStore['palavra/comando'] = null;")
            await cel.goto('http://127.0.0.1:8942/index.html?papel=apresentador', wait_until='domcontentloaded')
            await cel.wait_for_timeout(2500)

            async def sync_tv_to_cel():
                estado = await tv_estado()
                await cel.evaluate(f"__fakeSet('palavra/estado', {json.dumps(sanitize(estado))})")
                await cel.wait_for_timeout(300)

            async def send_cel_cmd_to_tv():
                cmd = await cel.evaluate("() => window.__fakeStore['palavra/comando']")
                await tv.evaluate(f"__fakeSet('palavra/comando', {json.dumps(cmd)})")
                await tv.wait_for_timeout(400)

            async def cel_marks():
                return await cel.evaluate("""() => [...document.querySelectorAll('#letter-keyboard button')]
                    .filter(b => b.className.includes('line-through')).map(b => b.textContent)""")

            # 1 - Rodada 1: J1 aperta, letra certa; J2 erra a letra Z
            await tv.evaluate("startGame()")
            await tv.wait_for_timeout(300)
            await tv.evaluate("() => { countdownDeadline = Date.now() - 1000; }")
            await tv.wait_for_timeout(800)
            await sync_tv_to_cel()
            w1 = (await tv_estado())['word']
            print('1 palavra 1:', w1)
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(300)
            await sync_tv_to_cel()
            await cel.evaluate(f"judgeLetter('{w1[0]}')")
            await send_cel_cmd_to_tv()
            await cel.evaluate("judgeLetter('Z')")
            await send_cel_cmd_to_tv()
            await sync_tv_to_cel()
            marks = await cel_marks()
            live_hidden = await cel.evaluate("() => document.getElementById('presenter-live-buzzer-box').classList.contains('hidden')")
            print('1 marcas no teclado:', marks, 'live box escondida:', live_hidden)
            assert set(marks) == {w1[0], 'Z'}, f'FALHOU: marcas esperadas {w1[0]}/Z, veio {marks}'
            assert live_hidden, 'FALHOU: caixa Botao acionado ficou presa apos julgar as letras'

            # 2 - Proxima palavra: as marcas TEM que sumir do teclado
            await cel.evaluate("nextWord()")
            await send_cel_cmd_to_tv()
            await sync_tv_to_cel()
            w2 = (await tv_estado())['word']
            marks = await cel_marks()
            badge_hidden = await tv.evaluate("() => document.getElementById('p1-turn-badge').classList.contains('hidden') && document.getElementById('p2-turn-badge').classList.contains('hidden')")
            turn_label = await cel.evaluate("() => document.getElementById('presenter-turn-label').textContent")
            print('2 palavra 2:', w2, 'marcas:', marks, 'selo escondido:', badge_hidden, 'vez:', turn_label)
            assert w2 != w1, 'FALHOU: proxima palavra nao sorteou outra'
            assert marks == [], f'FALHOU: letras da rodada anterior continuam marcadas: {marks}'
            assert badge_hidden, 'FALHOU: selo SUA VEZ aparecendo na janela de aperto'
            assert 'aperte' in turn_label.lower(), f'FALHOU: rotulo da vez errado na janela de aperto: {turn_label}'

            # 3 - Palpite rapido: J1 aperta (letra), J2 aperta (palpite), ACERTOU
            score_j2_antes = (await tv_estado())['players']['2']['score']
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(300)
            await tv.evaluate("triggerBuzzer(2)")
            await tv.wait_for_timeout(300)
            await sync_tv_to_cel()
            quick_visible = await cel.evaluate("() => !document.getElementById('guess-quick-row').classList.contains('hidden')")
            print('3 botoes rapidos visiveis:', quick_visible)
            assert quick_visible, 'FALHOU: botoes Acertou/Errou nao apareceram no palpite'
            destaque = await tv.evaluate("""() => {
              const banner = document.getElementById('turn-banner');
              return {
                classes: banner.className,
                texto: document.getElementById('turn-banner-text').textContent,
                selo: document.getElementById('p2-turn-badge').textContent,
                cartao: document.getElementById('card-player-2').classList.contains('turn-guess')
              };
            }""")
            print('3 destaque do palpite na TV:', destaque)
            assert 'banner-p2' in destaque['classes'] and 'banner-guess' in destaque['classes'], 'FALHOU: banner do palpite sem destaque'
            assert 'ADIVINHAR A PALAVRA' in destaque['texto'] and 'ADIVINHANDO' in destaque['selo'] and destaque['cartao'], 'FALHOU: destaque do palpite incompleto'
            await cel.evaluate("judgeGuessQuick(true)")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('3 apos ACERTOU: mode', est['mode'], 'winner', est.get('roundWinner'), 'J2', est['players']['2']['score'])
            assert est['mode'] == 'roundover' and est.get('roundWinner') == 2, 'FALHOU: Acertou nao ganhou a rodada'
            assert est['players']['2']['score'] == score_j2_antes + 10 * len(w2), 'FALHOU: bonus do acerto errado'
            await sync_tv_to_cel()
            quick_visible = await cel.evaluate("() => !document.getElementById('guess-quick-row').classList.contains('hidden')")
            assert not quick_visible, 'FALHOU: botoes rapidos continuam visiveis apos a rodada'

            # 4 - Palpite rapido ERROU: -20 e a vez da letra passa
            await tv.wait_for_timeout(1000)  # passa o cooldown da proxima palavra
            await cel.evaluate("nextWord()")
            await send_cel_cmd_to_tv()
            await sync_tv_to_cel()
            score_j2_antes = (await tv_estado())['players']['2']['score']
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(300)
            await tv.evaluate("triggerBuzzer(2)")
            await tv.wait_for_timeout(300)
            await sync_tv_to_cel()
            await cel.evaluate("judgeGuessQuick(false)")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('4 apos ERROU: phase', est['phase'], 'turn', est.get('turnPlayer'), 'J2', est['players']['2']['score'])
            assert est['players']['2']['score'] == score_j2_antes - 20, 'FALHOU: Errou nao tirou 20'
            assert est['phase'] == 'letter' and est.get('turnPlayer') == 1, 'FALHOU: vez nao passou apos o erro'

            # 5 - Toque duplo em Proxima palavra nao pula duas palavras
            await tv.wait_for_timeout(1000)
            played_antes = len((await tv_estado())['playedIndices'])
            await tv.evaluate("nextWord(); nextWord();")
            await tv.wait_for_timeout(400)
            played_depois = len((await tv_estado())['playedIndices'])
            print('5 toque duplo proxima:', played_antes, '->', played_depois)
            assert played_depois == played_antes + 1, 'FALHOU: toque duplo pulou duas palavras'

            # 6 - Toque duplo em COMECAR nao reinicia a contagem;
            #     Proxima palavra durante a contagem nao sorteia duas vezes
            await tv.evaluate("goToLobby()")
            await tv.wait_for_timeout(300)
            await tv.evaluate("startGame()")
            await tv.wait_for_timeout(300)
            deadline1 = await tv.evaluate("() => countdownDeadline")
            await tv.evaluate("startGame()")
            await tv.wait_for_timeout(300)
            deadline2 = await tv.evaluate("() => countdownDeadline")
            print('6 contagem nao reiniciou:', deadline1 == deadline2)
            assert deadline1 == deadline2, 'FALHOU: toque duplo em COMECAR reiniciou a contagem'
            await tv.evaluate("nextWord()")
            await tv.wait_for_timeout(400)
            est = await tv_estado()
            interval_null = await tv.evaluate("() => countdownInterval === null")
            print('6 proxima durante contagem: mode', est['mode'], 'palavra', est['word'], 'intervalo parado:', interval_null)
            assert est['mode'] == 'playing' and est['word'], 'FALHOU: proxima palavra durante a contagem nao sorteou'
            assert interval_null, 'FALHOU: contagem continuou rodando e sortearia outra palavra'

            print('ERROS JS:', errors)
            assert not errors, f'FALHOU: erros JS: {errors}'
            print('palavra-test4 OK')
            await b.close()
    finally:
        server.terminate()

asyncio.run(main())
