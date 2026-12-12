import asyncio, json, subprocess, sys
from playwright.async_api import async_playwright
exec(open('/home/hatch/workspace/gs-test-fake.py').read())
# Configuracao de palavras por partida (3/5/10/20/livre), sons do
# Game Show (acertou/errou/campeao/empate/comecar + fogos) e aperto
# dos botoes zerado a cada palavra nova / recomeco.
STAGING = '/home/hatch/workspace/palavra-auditorio'
SEED = """
window.__fakeStore['palavra/estado'] = {
  mode: 'lobby', role: 'host', roomId: 'PALAVRA',
  players: {1:{name:'Jogador 1', avatar:'\\u{1F981}', score:0}, 2:{name:'Jogador 2', avatar:'\\u{1F988}', score:0}},
  bank: [{word:'GELADEIRA',hint:'Cozinha'},{word:'SOFÁ',hint:'Sala'},{word:'BANANA',hint:'Fruta'}],
  playedIndices: [], currentIndex: -1, hint: '', word: '', revealed: [], triedLetters: [],
  buzzedPlayer: null, turnPlayer: null, phase: 'waitBuzz', lastFlash: null,
  roundWinner: null, roundOver: false, countdown: null, buzzTimeLeft: null,
  wordsPerMatch: 0, matchWordCount: 0, matchOver: false, matchEndedAt: null,
  gameSoundsMuted: false
};
window.__fakeStore['palavra/comando'] = null;
window.__fakeStore['gameshow/buzzer'] = {jogador: 2, apertadoEm: 12345, seq: 'velho'};
"""
SPY = """
window.__playedGameSounds = [];
HTMLAudioElement.prototype.play = function() {
  try {
    const src = this.src || '';
    for (const [name, data] of Object.entries(GAME_SOUND_DATA)) {
      if (src.length === data.length && src.startsWith(data.slice(0, 80))) {
        window.__playedGameSounds.push(name);
      }
    }
  } catch (e) {}
  return Promise.resolve();
};
"""

def sanitize(estado):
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
            await tv.add_init_script(SPY)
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
            await cel.add_init_script(SPY)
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

            async def tv_sounds():
                return await tv.evaluate("() => window.__playedGameSounds")

            # 1 - Configura partida de 2 palavras pelo celular
            await cel.evaluate("setWordsPerMatch(2)")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('1 wordsPerMatch:', est.get('wordsPerMatch'))
            assert est.get('wordsPerMatch') == 2, 'FALHOU: configuracao nao chegou na TV'

            # 2 - Comecar: voz do comecar, aperto zerado, trava de 700ms
            await tv.evaluate("startGame()")
            await tv.wait_for_timeout(500)
            sounds = await tv_sounds()
            print('2 sons apos COMECAR:', sounds)
            assert 'comecar' in sounds, 'FALHOU: voz do comecar nao tocou'
            buzzer = await tv.evaluate("() => window.__fakeStore['gameshow/buzzer']")
            print('2 buzzer apos recomecar:', buzzer)
            assert buzzer is None, 'FALHOU: aperto antigo nao foi zerado no recomeco'
            await tv.evaluate("() => { countdownDeadline = Date.now() - 1000; }")
            await tv.wait_for_timeout(600)
            est = await tv_estado()
            w1 = est['word']
            print('2 palavra 1:', w1, 'phase', est['phase'])
            assert est['mode'] == 'playing' and est['phase'] == 'waitBuzz'
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(200)
            est = await tv_estado()
            print('2 aperto imediato (travado):', est['phase'], est.get('buzzedPlayer'))
            assert est['phase'] == 'waitBuzz' and not est.get('buzzedPlayer'), 'FALHOU: aperto imediato nao foi ignorado'
            await tv.wait_for_timeout(800)
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(300)
            est = await tv_estado()
            assert est['phase'] == 'letter' and est.get('turnPlayer') == 1, 'FALHOU: aperto apos a trava nao valeu'
            await sync_tv_to_cel()
            await cel.evaluate(f"judgeLetter('{w1[0]}')")
            await send_cel_cmd_to_tv()
            await cel.evaluate("judgeLetter('Z')")
            await send_cel_cmd_to_tv()
            sounds = await tv_sounds()
            print('2 sons apos letras:', sounds)
            assert 'acertou' in sounds and 'errou' in sounds, 'FALHOU: acertou/errou nao tocaram'

            # 3 - J1 adivinha a palavra 1: conta 1 de 2, partida continua
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(300)
            await sync_tv_to_cel()
            await cel.evaluate("judgeGuessQuick(true)")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            counter = await tv.evaluate("() => document.getElementById('stage-word-counter').textContent")
            print('3 apos palavra 1: count', est.get('matchWordCount'), 'over', est.get('matchOver'), 'contador', counter)
            assert est.get('matchWordCount') == 1 and not est.get('matchOver'), 'FALHOU: contagem da partida'
            assert counter == 'Palavra 1 de 2', f'FALHOU: contador de progresso: {counter}'

            # 4 - Palavra 2 revelada: fim da partida, campeao, fogos
            await tv.wait_for_timeout(1000)
            await cel.evaluate("nextWord()")
            await send_cel_cmd_to_tv()
            counter = await tv.evaluate("() => document.getElementById('stage-word-counter').textContent")
            print('4 contador palavra 2:', counter)
            assert counter == 'Palavra 2 de 2', f'FALHOU: contador palavra 2: {counter}'
            await sync_tv_to_cel()
            await cel.evaluate("revealWord()")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            title = await tv.evaluate("() => document.getElementById('roundover-title').textContent")
            next_label = await tv.evaluate("() => document.getElementById('stage-next-btn').textContent")
            fireworks = await tv.evaluate("() => !document.getElementById('fireworks-canvas').classList.contains('hidden')")
            sounds = await tv_sounds()
            print('4 fim da partida: over', est.get('matchOver'), 'titulo', title, 'botao', next_label, 'fogos', fireworks, 'sons', sounds)
            assert est.get('matchOver') is True, 'FALHOU: partida nao acabou na 2a palavra'
            assert 'CAMPEÃO' in title and 'JOGADOR 1' in title, f'FALHOU: podio do campeao: {title}'
            assert 'Jogar de novo' in next_label, f'FALHOU: botao nao virou Jogar de novo: {next_label}'
            assert 'campeao' in sounds, 'FALHOU: musica do campeao nao tocou'
            assert fireworks, 'FALHOU: fogos nao apareceram no podio'

            # 5 - Jogar de novo pelo botao Proxima palavra: tudo zerado
            await cel.evaluate("nextWord()")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('5 jogar de novo: scores', est['players']['1']['score'], est['players']['2']['score'],
                  'count', est.get('matchWordCount'), 'over', est.get('matchOver'), 'countdown', est.get('countdown'))
            assert est['players']['1']['score'] == 0 and est['players']['2']['score'] == 0, 'FALHOU: placar nao zerou'
            assert est.get('matchWordCount') == 0 and not est.get('matchOver'), 'FALHOU: contagem nao zerou'
            assert est.get('countdown') is not None, 'FALHOU: contagem nao comecou no jogar de novo'
            await tv.evaluate("() => { countdownDeadline = Date.now() - 1000; }")
            await tv.wait_for_timeout(600)

            # 6 - Empate: partida de 1 palavra, placar igual, revela
            await cel.evaluate("setWordsPerMatch(1)")
            await send_cel_cmd_to_tv()
            await tv.evaluate("() => { appState.players[1].score = 50; appState.players[2].score = 50; }")
            await tv.evaluate("revealWord()")
            await tv.wait_for_timeout(500)
            est = await tv_estado()
            title = await tv.evaluate("() => document.getElementById('roundover-title').textContent")
            sounds = await tv_sounds()
            print('6 empate: over', est.get('matchOver'), 'titulo', title, 'sons', sounds)
            assert est.get('matchOver') is True and 'EMPATE' in title, f'FALHOU: podio de empate: {title}'
            assert 'empate' in sounds, 'FALHOU: som de empate nao tocou'

            # 7 - Silenciar: letra certa nao toca mais o acertou
            await sync_tv_to_cel()
            await cel.evaluate("toggleGameSounds()")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('7 muted:', est.get('gameSoundsMuted'))
            assert est.get('gameSoundsMuted') is True, 'FALHOU: silenciar nao chegou na TV'
            await cel.evaluate("setWordsPerMatch(0)")
            await send_cel_cmd_to_tv()
            await cel.evaluate("nextWord()")  # podio -> jogar de novo
            await send_cel_cmd_to_tv()
            await tv.evaluate("() => { countdownDeadline = Date.now() - 1000; }")
            await tv.wait_for_timeout(600)
            await tv.wait_for_timeout(800)  # passa a trava do aperto
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(300)
            sounds_antes = await tv_sounds()
            w = (await tv_estado())['word']
            await sync_tv_to_cel()
            await cel.evaluate(f"judgeLetter('{w[0]}')")
            await send_cel_cmd_to_tv()
            sounds_depois = await tv_sounds()
            print('7 sons antes/depois silenciado:', sounds_antes, sounds_depois)
            assert sounds_depois == sounds_antes, 'FALHOU: som tocou mesmo silenciado'

            print('ERROS JS:', errors)
            assert not errors, f'FALHOU: erros JS: {errors}'
            print('palavra-test6 OK')
            await b.close()
    finally:
        server.terminate()

asyncio.run(main())
