import asyncio, json, re
from playwright.async_api import async_playwright
exec(open('/home/hatch/workspace/gs-test-fake.py').read())
# Timer de 10s para apertar no fim da contagem e decidir quem comeca.
SEED = """
window.__fakeStore['palavra/estado'] = {
  mode: 'lobby', role: 'host', roomId: 'PALAVRA',
  players: {1:{name:'Jogador 1', avatar:'\\u{1F981}', score:0}, 2:{name:'Jogador 2', avatar:'\\u{1F988}', score:0}},
  bank: [{word:'GELADEIRA', hint:'Um item da cozinha?'}],
  playedIndices: [], currentIndex: -1, hint: '', word: '', revealed: [], triedLetters: [],
  buzzedPlayer: null, turnPlayer: null, phase: 'waitBuzz', lastFlash: null,
  roundWinner: null, roundOver: false, countdown: null, buzzTimeLeft: null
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

        # 1) COMECAR -> contagem -> palavra + timer de 10s na TV e no celular
        await cel.evaluate("() => { const b = [...document.querySelectorAll('#presenter-home-card button')].find(x => x.textContent.includes('COMEÇAR')); b.click(); }")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        await tv.evaluate("() => { countdownDeadline = Date.now() - 1000; }")  # simula a aba dormindo
        await tv.wait_for_timeout(700)
        st = await tv.evaluate("() => ({phase: appState.phase, buzz: appState.buzzTimeLeft, banner: document.getElementById('turn-banner-text').textContent})")
        print('1 timer apos a contagem:', st)
        assert st['phase'] == 'waitBuzz' and st['buzz'] is not None and 9 <= st['buzz'] <= 10, 'FALHOU: timer nao comecou em 10s'
        assert re.search(r'— \d+s!', st['banner']), 'FALHOU: banner da TV nao mostra os segundos'
        await sync_tv_to_cel()
        lbl = await cel.evaluate("() => document.getElementById('presenter-turn-label').textContent")
        print('1 vez no celular:', lbl)
        assert re.search(r'\(\d+s\)', lbl), 'FALHOU: celular nao mostra o timer'

        # 2) O timer anda (2s depois, menor que antes)
        t1 = st['buzz']
        await tv.wait_for_timeout(2200)
        st = await tv.evaluate("() => ({buzz: appState.buzzTimeLeft, banner: document.getElementById('turn-banner-text').textContent})")
        print('2 timer andando:', st)
        assert st['buzz'] is not None and st['buzz'] < t1 and st['buzz'] >= 7, 'FALHOU: timer nao contou para baixo'

        # 3) J1 aperta -> vez dele dizer a letra, timer para
        await buzz_tv(1)
        st = await tv.evaluate("() => ({phase: appState.phase, turn: appState.turnPlayer, buzz: appState.buzzTimeLeft, banner: document.getElementById('turn-banner-text').textContent})")
        print('3 J1 apertou:', st)
        assert st['phase'] == 'letter' and st['turn'] == 1 and st['buzz'] is None, 'FALHOU: aperto nao deu a vez nem parou o timer'
        assert 'Vez de Jogador 1' in st['banner'] and 'diga uma letra' in st['banner'], 'FALHOU: tela nao mostra de quem e a vez da letra'

        # 4) Letra errada Z -> vez passa ao J2; J2 aperta -> palpite (qualquer um pode adivinhar)
        await cel.evaluate("() => judgeLetter('Z')")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        await buzz_tv(2)
        st = await tv.evaluate("() => ({phase: appState.phase, buzzed: appState.buzzedPlayer, turn: appState.turnPlayer})")
        print('4 J2 aperta para adivinhar:', st)
        assert st == {'phase': 'guess', 'buzzed': 2, 'turn': 2}, 'FALHOU: aperto depois da letra nao virou palpite'
        await cel.evaluate("() => cancelGuess()")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        st = await tv.evaluate("() => ({phase: appState.phase, buzzed: appState.buzzedPlayer})")
        assert st == {'phase': 'letter', 'buzzed': None}, 'FALHOU: cancelar palpite nao voltou para a letra'

        # 5) Proxima palavra -> timer recomeca em 10s
        await cel.evaluate("() => nextWord()")
        await cel.wait_for_timeout(300)
        await send_cel_cmd_to_tv()
        st = await tv.evaluate("() => ({phase: appState.phase, buzz: appState.buzzTimeLeft})")
        print('5 proxima palavra, timer de novo:', st)
        assert st['phase'] == 'waitBuzz' and st['buzz'] is not None and 9 <= st['buzz'] <= 10, 'FALHOU: timer nao recomecou na proxima palavra'

        # 6) Deixa esgotar (11s) -> 0, banner de esgotado, mas o botao ainda vale
        await tv.wait_for_timeout(11500)
        st = await tv.evaluate("() => ({phase: appState.phase, buzz: appState.buzzTimeLeft, banner: document.getElementById('turn-banner-text').textContent})")
        print('6 timer esgotado:', st)
        assert st['phase'] == 'waitBuzz' and st['buzz'] == 0, 'FALHOU: timer nao chegou a 0'
        assert 'Tempo esgotado' in st['banner'], 'FALHOU: banner nao avisou o esgotamento'
        await buzz_tv(2)
        st = await tv.evaluate("() => ({phase: appState.phase, turn: appState.turnPlayer})")
        print('6 aperto apos esgotar:', st)
        assert st == {'phase': 'letter', 'turn': 2}, 'FALHOU: janela nao ficou aberta apos o timer'

        print('ERROS JS:', errors)
        assert not errors, f'FALHOU: erros JS: {errors}'
        print('palavra-test2 OK 6/6')
        await b.close()

asyncio.run(main())
