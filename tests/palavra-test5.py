import asyncio, json, subprocess, sys
from playwright.async_api import async_playwright
exec(open('/home/hatch/workspace/gs-test-fake.py').read())
# Acentos certinhos em pt: banco antigo sem acento migra sozinho,
# teclado A-Z revela as letras acentuadas junto (A -> Ã, C -> Ç),
# palpite digitado sem acento vale, hifen nasce visivel.
STAGING = '/home/hatch/workspace/palavra-auditorio'
SEED = """
window.__fakeStore['palavra/estado'] = {
  mode: 'lobby', role: 'host', roomId: 'PALAVRA',
  players: {1:{name:'Jogador 1', avatar:'\\u{1F981}', score:0}, 2:{name:'Jogador 2', avatar:'\\u{1F988}', score:0}},
  bank: [{word:'FOGAO',hint:'Cozinha'},{word:'RUBRONEGRO',hint:'Flamengo'},{word:'SOFA',hint:'Sala'}],
  playedIndices: [], currentIndex: -1, hint: '', word: '', revealed: [], triedLetters: [],
  buzzedPlayer: null, turnPlayer: null, phase: 'waitBuzz', lastFlash: null,
  roundWinner: null, roundOver: false, countdown: null, buzzTimeLeft: null
};
window.__fakeStore['palavra/comando'] = null;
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

            # 1 - Banco antigo sem acento migra sozinho ao abrir
            words = await tv.evaluate("() => appState.bank.map(e => e.word)")
            print('1 banco migrado:', words)
            assert words == ['FOGÃO', 'RUBRO-NEGRO', 'SOFÁ'], f'FALHOU: migracao de acentos: {words}'

            # 2 - FOGÃO: tocar em A revela o Ã; tocar em O revela os dois O
            await tv.evaluate("() => { appState.bank = [{word:'FOGÃO', hint:'Cozinha'}]; appState.playedIndices = []; drawWord(); }")
            await tv.wait_for_timeout(900)
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(300)
            await sync_tv_to_cel()
            await cel.evaluate("judgeLetter('A')")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('2 apos A: revealed', est['revealed'], 'J1', est['players']['1']['score'])
            assert est['revealed'] == [False, False, False, True, False], 'FALHOU: A nao revelou o Ã'
            assert est['players']['1']['score'] == 10, 'FALHOU: +10 do Ã'
            await cel.evaluate("judgeLetter('O')")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('2 apos O: revealed', est['revealed'], 'J2', est['players']['2']['score'])
            assert est['revealed'] == [False, True, False, True, True], 'FALHOU: O nao revelou os dois O'
            assert est['players']['2']['score'] == 20, 'FALHOU: +20 dos dois O'
            tiles = await tv.evaluate("() => [...document.querySelectorAll('#word-tiles > div')].map(d => d.textContent)")
            print('2 quadradinhos:', tiles)
            assert tiles[3] == 'Ã', f'FALHOU: quadradinho nao mostra Ã: {tiles}'

            # 3 - Palpite digitado sem acento vale: "fogao" ganha FOGÃO
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(300)
            await sync_tv_to_cel()
            await cel.evaluate("judgeGuess('fogao')")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('3 palpite fogao: mode', est['mode'], 'winner', est.get('roundWinner'), 'J1', est['players']['1']['score'])
            assert est['mode'] == 'roundover' and est.get('roundWinner') == 1, 'FALHOU: fogao sem acento nao valeu'
            assert est['players']['1']['score'] == 10 + 50, 'FALHOU: bonus de 5 letras'

            # 4 - RUBRO-NEGRO: hifen nasce visivel, bonus conta 10 letras
            await tv.evaluate("() => { appState.bank = [{word:'RUBRO-NEGRO', hint:'Flamengo'}]; appState.playedIndices = []; drawWord(); }")
            await tv.wait_for_timeout(900)
            est = await tv_estado()
            print('4 rubro-negro: revealed', est['revealed'])
            assert est['revealed'][5] is True and sum(est['revealed']) == 1, 'FALHOU: hifen nao nasceu visivel'
            score_j2 = est['players']['2']['score']
            await tv.evaluate("triggerBuzzer(2)")
            await tv.wait_for_timeout(300)
            await tv.evaluate("triggerBuzzer(2)")
            await tv.wait_for_timeout(300)
            await sync_tv_to_cel()
            await cel.evaluate("judgeGuess('rubro negro')")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('4 palpite rubro negro: mode', est['mode'], 'J2', est['players']['2']['score'])
            assert est['mode'] == 'roundover' and est.get('roundWinner') == 2, 'FALHOU: rubro negro nao valeu'
            assert est['players']['2']['score'] == score_j2 + 100, 'FALHOU: bonus de 10 letras'

            # 5 - Palavra nova com acento cadastrada no celular: MAÇÃ
            await sync_tv_to_cel()
            await cel.evaluate("""() => {
              document.getElementById('new-word-input').value = 'maçã';
              document.getElementById('new-hint-input').value = 'Uma fruta?';
              addWordToBank();
            }""")
            await send_cel_cmd_to_tv()
            words = await tv.evaluate("() => appState.bank.map(e => e.word)")
            print('5 banco apos cadastrar:', words)
            assert 'MAÇÃ' in words, f'FALHOU: MAÇÃ nao entrou acentuada: {words}'
            await tv.evaluate("() => { appState.bank = [{word:'MAÇÃ', hint:'Uma fruta?'}]; appState.playedIndices = []; drawWord(); }")
            await tv.wait_for_timeout(900)
            await tv.evaluate("triggerBuzzer(1)")
            await tv.wait_for_timeout(300)
            await sync_tv_to_cel()
            await cel.evaluate("judgeLetter('C')")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('5 apos C: revealed', est['revealed'])
            assert est['revealed'] == [False, False, True, False], 'FALHOU: C nao revelou o Ç'
            await cel.evaluate("judgeLetter('A')")
            await send_cel_cmd_to_tv()
            est = await tv_estado()
            print('5 apos A: revealed', est['revealed'], 'mode', est['mode'])
            assert est['revealed'] == [False, True, True, True], 'FALHOU: A nao revelou A e Ã juntos'

            print('ERROS JS:', errors)
            assert not errors, f'FALHOU: erros JS: {errors}'
            print('palavra-test5 OK')
            await b.close()
    finally:
        server.terminate()

asyncio.run(main())
