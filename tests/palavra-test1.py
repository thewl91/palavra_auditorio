import asyncio, json
from playwright.async_api import async_playwright
exec(open('/home/hatch/workspace/gs-test-fake.py').read())
# QUAL É A PALAVRA? — fluxo completo do jogo novo.
SEED = """
window.__fakeStore['palavra/estado'] = {
  mode: 'lobby', role: 'host', roomId: 'PALAVRA',
  players: {1:{name:'Jogador 1', avatar:'\\u{1F981}', score:0}, 2:{name:'Jogador 2', avatar:'\\u{1F988}', score:0}},
  bank: [{word:'GELADEIRA', hint:'Um item da cozinha?'}],
  playedIndices: [], currentIndex: -1, hint: '', word: '', revealed: [], triedLetters: [],
  buzzedPlayer: null, turnPlayer: null, phase: 'waitBuzz', lastFlash: null,
  roundWinner: null, roundOver: false, countdown: null
};
window.__fakeStore['palavra/comando'] = null;
"""
async def main():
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

        estado = await tv.evaluate("() => JSON.stringify(window.__fakeStore['palavra/estado'])")
        cel = await b.new_page(viewport={'width': 390, 'height': 844})
        cel.on('pageerror', lambda e: errors.append('CEL:' + str(e)))
        await cel.add_init_script(FAKE)
        await cel.add_init_script(f"window.__fakeStore['palavra/estado'] = {estado};")
        await cel.add_init_script("window.__fakeStore['palavra/comando'] = null;")
        await cel.goto('http://127.0.0.1:8942/index.html?papel=apresentador', wait_until='domcontentloaded')
        await cel.wait_for_timeout(2500)

        async def sync_tv_to_cel():
            estado = await tv.evaluate("() => JSON.stringify(window.__fakeStore['palavra/estado'])")
            await cel.evaluate(f"__fakeSet('palavra/estado', {estado})")
            await cel.wait_for_timeout(400)

        async def send_cel_cmd_to_tv():
            cmd = await cel.evaluate("() => window.__fakeStore['palavra/comando']")
            assert cmd and cmd.get('type'), 'FALHOU: celular nao enviou comando'
            await tv.evaluate(f"__fakeSet('palavra/comando', {json.dumps(cmd)})")
            await tv.wait_for_timeout(400)
            return cmd

        buzz_n = [0]
        async def buzz_tv(player):
            import time
            buzz_n[0] += 1
            at = int(time.time() * 1000) + buzz_n[0] * 1000
            await tv.evaluate(f"__fakeSet('gameshow/buzzer', {json.dumps({'jogador': player, 'apertadoEm': at, 'seq': 'b' + str(at)})})")
            await tv.wait_for_timeout(400)

        # 1) Tela de espera + COMECAR + contagem 5s -> palavra sorteada
        st = await tv.evaluate("() => ({lobby: !document.getElementById('stage-lobby-panel').classList.contains('hidden'), home: !document.getElementById('presenter-home-card').classList.contains('hidden')})")
        st_cel = await cel.evaluate("() => !document.getElementById('presenter-home-card').classList.contains('hidden')")
        print('1 espera TV lobby:', st, 'CEL home:', st_cel)
        assert st['lobby'] is True and st_cel is True, 'FALHOU: tela de espera nao apareceu'
        await cel.evaluate("() => { const b = [...document.querySelectorAll('#presenter-home-card button')].find(x => x.textContent.includes('COMEÇAR')); b.click(); }")
        await cel.wait_for_timeout(300)
        cmd = await send_cel_cmd_to_tv()
        print('1 comando COMECAR:', cmd['type'])
        assert cmd['type'] == 'START_GAME', 'FALHOU: COMECAR nao enviou START_GAME'
        st = await tv.evaluate("() => ({cd: appState.countdown, overlay: !document.getElementById('stage-countdown-overlay').classList.contains('hidden')})")
        await sync_tv_to_cel()
        chip = await cel.evaluate("() => !document.getElementById('presenter-countdown-chip').classList.contains('hidden')")
        print('1 contagem TV:', st, 'chip no celular:', chip)
        assert st['cd'] == 5 and st['overlay'] is True and chip is True, 'FALHOU: contagem nao apareceu'
        await tv.evaluate("() => { countdownDeadline = Date.now() - 1000; }")  # simula a aba dormindo
        await tv.wait_for_timeout(1600)
        st = await tv.evaluate("() => ({mode: appState.mode, phase: appState.phase, word: appState.word, tiles: document.querySelectorAll('#word-tiles > div').length, hint: document.getElementById('tv-hint-text').textContent})")
        print('1 palavra sorteada:', st)
        assert st['mode'] == 'playing' and st['phase'] == 'waitBuzz' and st['word'] == 'GELADEIRA' and st['tiles'] == 9, 'FALHOU: palavra nao sorteada apos a contagem'
        await sync_tv_to_cel()

        # 2) Buzzer Jogador 1 -> responde a primeira letra
        await buzz_tv(1)
        st = await tv.evaluate("() => ({buzzed: appState.buzzedPlayer, turn: appState.turnPlayer, phase: appState.phase})")
        print('2 buzzer J1:', st)
        assert st == {'buzzed': 1, 'turn': 1, 'phase': 'letter'}, 'FALHOU: buzzer nao deu a primeira letra ao J1'
        await sync_tv_to_cel()
        live = await cel.evaluate("() => ({box: !document.getElementById('presenter-live-buzzer-box').classList.contains('hidden'), name: document.getElementById('presenter-buzzed-player-name').textContent})")
        print('2 aviso no celular:', live)
        assert live['box'] is True and 'Jogador 1' in live['name'], 'FALHOU: celular nao mostrou quem apertou'

        # 3) Letra certa A (2 ocorrencias) -> +20, revela as 2, vez passa ao J2
        await cel.evaluate("() => judgeLetter('A')")
        await cel.wait_for_timeout(300)
        cmd = await send_cel_cmd_to_tv()
        assert cmd['type'] == 'JUDGE_LETTER' and cmd['letter'] == 'A', 'FALHOU: letra nao enviou o comando certo'
        st = await tv.evaluate("() => ({s1: appState.players[1].score, rev: appState.revealed, turn: appState.turnPlayer, flash: appState.lastFlash.text})")
        print('3 letra A:', st)
        assert st['s1'] == 20 and st['rev'][3] is True and st['rev'][8] is True and st['turn'] == 2 and st['flash'] == 'LETRA CERTA! +20', 'FALHOU: letra certa nao revelou/somou certo'
        await sync_tv_to_cel()
        kb = await cel.evaluate("() => { const b = [...document.querySelectorAll('#letter-keyboard button')].find(x => x.textContent === 'A'); return b.disabled; }")
        print('3 tecla A desabilitada no celular:', kb)
        assert kb is True, 'FALHOU: letra ja tentada nao desabilitou no teclado'

        # 4) Letra errada Z (vez do J2) -> -10, vez volta ao J1
        await cel.evaluate("() => judgeLetter('Z')")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        st = await tv.evaluate("() => ({s2: appState.players[2].score, turn: appState.turnPlayer, flash: appState.lastFlash.text, tried: appState.triedLetters.map(t => t.l + (t.ok ? ':ok' : ':x')).join(',')})")
        print('4 letra Z:', st)
        assert st['s2'] == -10 and st['turn'] == 1 and st['flash'] == 'LETRA ERRADA! −10' and 'Z:x' in st['tried'], 'FALHOU: letra errada nao tirou 10 nem passou a vez'
        await sync_tv_to_cel()

        # 5) Palpite errado: J1 aperta para adivinhar e erra -> -20, vez vai ao J2
        await buzz_tv(1)
        st = await tv.evaluate("() => ({phase: appState.phase, buzzed: appState.buzzedPlayer})")
        print('5 buzzer para palpite:', st)
        assert st == {'phase': 'guess', 'buzzed': 1}, 'FALHOU: buzzer apos a primeira letra nao virou palpite'
        await sync_tv_to_cel()
        await cel.evaluate("() => { document.getElementById('guess-input').value = 'FOGAO'; confirmGuess(); }")
        await cel.wait_for_timeout(300)
        cmd = await send_cel_cmd_to_tv()
        assert cmd['type'] == 'GUESS_WORD' and cmd['word'] == 'FOGAO', 'FALHOU: palpite nao enviou o comando certo'
        st = await tv.evaluate("() => ({s1: appState.players[1].score, turn: appState.turnPlayer, phase: appState.phase, flash: appState.lastFlash.text})")
        print('5 palpite errado:', st)
        assert st['s1'] == 0 and st['turn'] == 2 and st['phase'] == 'letter' and st['flash'] == 'PALAVRA ERRADA! −20', 'FALHOU: palpite errado nao tirou 20 nem passou a vez'

        # 6) Palpite certo: J2 aperta e acerta -> ganha a rodada + bonus 90
        await buzz_tv(2)
        await sync_tv_to_cel()
        await cel.evaluate("() => { document.getElementById('guess-input').value = 'GELADEIRA'; confirmGuess(); }")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        st = await tv.evaluate("() => ({s2: appState.players[2].score, winner: appState.roundWinner, mode: appState.mode, podium: !document.getElementById('stage-roundover-panel').classList.contains('hidden'), title: document.getElementById('roundover-title').textContent, word: document.getElementById('roundover-word').textContent})")
        print('6 palpite certo:', st)
        assert st['s2'] == 80 and st['winner'] == 2 and st['mode'] == 'roundover' and st['podium'] is True and 'ACERTOU A PALAVRA' in st['title'] and st['word'] == 'GELADEIRA', 'FALHOU: palpite certo nao ganhou a rodada com o bonus'

        # 7) Completar a palavra por letra: cadastra PAO, proxima palavra, revela P/A/O
        await cel.evaluate("() => { document.getElementById('new-word-input').value = 'PAO'; document.getElementById('new-hint-input').value = 'Um alimento?'; addWordToBank(); }")
        await cel.wait_for_timeout(300)
        cmd = await send_cel_cmd_to_tv()
        assert cmd['type'] == 'UPDATE_BANK' and len(cmd['bank']) == 2, 'FALHOU: cadastro de palavra nao enviou o banco'
        await cel.evaluate("() => nextWord()")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        st = await tv.evaluate("() => ({word: appState.word, mode: appState.mode, phase: appState.phase})")
        print('7 proxima palavra:', st)
        assert st == {'word': 'PAO', 'mode': 'playing', 'phase': 'waitBuzz'}, 'FALHOU: proxima palavra nao sorteou PAO'
        await tv.wait_for_timeout(800)  # trava do aperto zerado
        await buzz_tv(1)
        await cel.evaluate("() => judgeLetter('P')")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        await cel.evaluate("() => judgeLetter('A')")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        st = await tv.evaluate("() => ({s1: appState.players[1].score, s2: appState.players[2].score, turn: appState.turnPlayer})")
        print('7 letras P e A:', st)
        assert st == {'s1': 10, 's2': 90, 'turn': 1}, 'FALHOU: letras P/A nao somaram 10 cada nem alternaram a vez'
        await cel.evaluate("() => judgeLetter('O')")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        st = await tv.evaluate("() => ({s1: appState.players[1].score, winner: appState.roundWinner, mode: appState.mode, flash: appState.lastFlash.text})")
        print('7 letra O completa a palavra:', st)
        assert st['s1'] == 50 and st['winner'] == 1 and st['mode'] == 'roundover' and st['flash'] == 'COMPLETOU A PALAVRA! +30', 'FALHOU: ultima letra nao completou a palavra com o bonus'

        # 8) Revelar palavra pelo apresentador: proxima palavra + revelar (sem vencedor)
        await cel.evaluate("() => nextWord()")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        await cel.evaluate("() => revealWord()")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        st = await tv.evaluate("() => ({mode: appState.mode, winner: appState.roundWinner, rev: appState.revealed.every(Boolean), title: document.getElementById('roundover-title').textContent})")
        print('8 revelar palavra:', st)
        assert st['mode'] == 'roundover' and st['winner'] is None and st['rev'] is True and 'REVELADA' in st['title'], 'FALHOU: revelar nao encerrou a rodada sem vencedor'

        # 9) Proxima palavra comeca outra rodada mantendo o placar
        await cel.evaluate("() => nextWord()")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        st = await tv.evaluate("() => ({mode: appState.mode, phase: appState.phase, word: appState.word, s1: appState.players[1].score, s2: appState.players[2].score})")
        print('9 proxima palavra mantem placar:', st)
        assert st['mode'] == 'playing' and st['phase'] == 'waitBuzz' and st['word'] and st['s1'] == 50 and st['s2'] == 90, 'FALHOU: proxima palavra nao manteve o placar'

        print('erros JS:', [e for e in errors if 'ERR_TUNNEL' not in e and 'setVolume' not in e])
        print('QUAL É A PALAVRA? — TESTE 1 OK')
        await b.close()
asyncio.run(main())
