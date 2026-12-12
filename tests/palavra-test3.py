import asyncio, json, os, subprocess, sys, urllib.request
from playwright.async_api import async_playwright
exec(open('/home/hatch/workspace/gs-test-fake.py').read())
# Qualquer tela, nada cortado: na TV o palco inteiro tem que caber em
# 100dvh sem rolar; no celular (apresentador ou palco) a pagina rola e
# nada passa da largura da tela. Pior caso: LIQUIDIFICADOR (14 letras).
STAGING = '/home/hatch/workspace/palavra-auditorio'
SEED = """
window.__fakeStore['palavra/estado'] = {
  mode: 'lobby', role: 'host', roomId: 'PALAVRA',
  players: {1:{name:'Jogador 1', avatar:'\\u{1F981}', score:0}, 2:{name:'Jogador 2', avatar:'\\u{1F988}', score:0}},
  bank: [{word:'LIQUIDIFICADOR', hint:'Um item da cozinha?'}],
  playedIndices: [], currentIndex: -1, hint: '', word: '', revealed: [], triedLetters: [],
  buzzedPlayer: null, turnPlayer: null, phase: 'waitBuzz', lastFlash: null,
  roundWinner: null, roundOver: false, countdown: null, buzzTimeLeft: null
};
window.__fakeStore['palavra/comando'] = null;
"""
MEASURE_JS = """() => {
  const vw = window.innerWidth, vh = window.innerHeight;
  const doc = document.documentElement;
  const out = { vw, vh, scrollW: doc.scrollWidth, scrollH: doc.scrollHeight,
    canScrollY: doc.scrollHeight > vh + 1, hOverflow: doc.scrollWidth > vw + 1, els: {} };
  const pick = (key, el) => {
    if (!el) return;
    const r = el.getBoundingClientRect();
    out.els[key] = { top: Math.round(r.top), bottom: Math.round(r.bottom),
      right: Math.round(r.right), fitsV: r.bottom <= vh + 1, fitsH: r.right <= vw + 1 };
  };
  pick('scoreboard', document.getElementById('card-player-1'));
  pick('stage', document.getElementById('stage-tv-view'));
  pick('lobbyBtn', document.querySelector('#stage-lobby-panel button'));
  pick('presenterBox', document.getElementById('lobby-presenter-box'));
  pick('hint', document.getElementById('tv-hint-text'));
  pick('tiles', document.getElementById('word-tiles'));
  pick('banner', document.getElementById('turn-banner'));
  pick('roundoverTitle', document.getElementById('roundover-title'));
  pick('roundoverWord', document.getElementById('roundover-word'));
  const footer = document.querySelector('#stage-tv-view > div:last-child');
  pick('footer', footer);
  const tiles = document.getElementById('word-tiles');
  if (tiles && tiles.children.length) {
    const tops = [...tiles.children].map(t => Math.round(t.getBoundingClientRect().top));
    out.tilesCount = tiles.children.length;
    out.tilesOneRow = new Set(tops).size === 1;
    out.tilesRight = Math.round(Math.max(...[...tiles.children].map(t => t.getBoundingClientRect().right)));
  }
  const kb = document.getElementById('letter-keyboard');
  if (kb) pick('keyboard', kb);
  return out;
}"""

def build_test_page():
    qr_js = os.path.join(STAGING, 'qrcode.min.js')
    if not os.path.exists(qr_js):
        urllib.request.urlretrieve('https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js', qr_js)
    cli = '/tmp/tailwindcss'
    if not os.path.exists(cli):
        urllib.request.urlretrieve('https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.17/tailwindcss-linux-x64', cli)
        os.chmod(cli, 0o755)
    css_in = '/tmp/tw-input.css'
    if not os.path.exists(css_in):
        open(css_in, 'w').write('@tailwind base;\n@tailwind components;\n@tailwind utilities;\n')
    subprocess.run([cli, '-i', css_in, '-o', os.path.join(STAGING, 'tailwind-built.css'),
                    '--content', os.path.join(STAGING, 'index.html'), '--minify'],
                   check=True, capture_output=True)
    h = open(os.path.join(STAGING, 'index.html')).read()
    h = h.replace('<script src="https://cdn.tailwindcss.com"></script>',
                  '<link rel="stylesheet" href="tailwind-built.css">')
    assert 'tailwind-built.css' in h, 'FALHOU: nao gerou index-test.html'
    # Com a biblioteca do QR local (o CDN nao carrega no sandbox)
    h_qr = h.replace('<script src="https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js"></script>',
                     '<script src="qrcode.min.js"></script>')
    assert 'qrcode.min.js' in h_qr, 'FALHOU: nao trocou o script do QR'
    open(os.path.join(STAGING, 'index-test.html'), 'w').write(h_qr)
    # Sem a biblioteca do QR (CDN inacessivel): tem que mostrar o link
    open(os.path.join(STAGING, 'index-test-noqr.html'), 'w').write(h)

async def open_host(b, w, h):
    pg = await b.new_page(viewport={'width': w, 'height': h})
    await pg.add_init_script(FAKE)
    await pg.add_init_script(SEED)
    await pg.goto('http://127.0.0.1:8942/index-test.html', wait_until='domcontentloaded')
    await pg.wait_for_timeout(2000)
    await pg.evaluate("startAsHost()")
    await pg.wait_for_timeout(800)
    return pg

async def start_round(pg):
    await pg.evaluate("startGame()")
    await pg.wait_for_timeout(300)
    await pg.evaluate("() => { countdownDeadline = Date.now() - 1000; }")
    await pg.wait_for_timeout(1600)

async def main():
    build_test_page()
    server = subprocess.Popen([sys.executable, '-m', 'http.server', '8942'],
                              cwd=STAGING, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch()
            errors = []
            # TV: espera + palavra de 14 letras + podio cabem em 100dvh sem rolar
            for (w, h) in [(1280, 720), (1366, 768), (1024, 600), (800, 600), (1920, 1080)]:
                pg = await open_host(b, w, h)
                pg.on('pageerror', lambda e: errors.append(f'{w}x{h}:' + str(e)))
                st = await pg.evaluate(MEASURE_JS)
                print(f'lobby {w}x{h}:', json.dumps(st))
                assert not st['hOverflow'], f'FALHOU: overflow horizontal no lobby em {w}x{h}'
                assert not st['canScrollY'], f"FALHOU: TV {w}x{h} precisa rolar no lobby (scrollH={st['scrollH']} vh={st['vh']})"
                assert st['els']['lobbyBtn']['fitsV'] and st['els']['presenterBox']['fitsV'] and st['els']['footer']['fitsV'], f"FALHOU: lobby cortado em {w}x{h}"
                turn0 = await pg.evaluate("() => ({b1: document.getElementById('p1-turn-badge').classList.contains('hidden'), b2: document.getElementById('p2-turn-badge').classList.contains('hidden')})")
                assert turn0['b1'] and turn0['b2'], f'FALHOU: selo SUA VEZ aparecendo na espera em {w}x{h}'
                qr = await pg.evaluate("() => ({has: !!document.querySelector('#lobby-qrcode canvas, #lobby-qrcode img'), link: document.getElementById('presenter-link-text').textContent})")
                print(f'QR {w}x{h}:', qr)
                assert qr['has'] and 'papel=apresentador' in qr['link'], f'FALHOU: QR Code do apresentador nao apareceu em {w}x{h}'
                await start_round(pg)
                st = await pg.evaluate(MEASURE_JS)
                print(f'palavra {w}x{h}:', json.dumps(st))
                assert not st['hOverflow'] and not st['canScrollY'], f"FALHOU: palavra nao cabe em {w}x{h} (scrollH={st['scrollH']})"
                assert st['tilesCount'] == 14 and st['tilesOneRow'], f"FALHOU: 14 letras nao cabem numa linha em {w}x{h}"
                assert st['els']['banner']['fitsV'] and st['els']['footer']['fitsV'], f"FALHOU: banner/rodape cortado em {w}x{h}"
                # Vez de jogar: J1 aperta -> selo SUA VEZ + brilho no cartao dele
                await pg.evaluate("triggerBuzzer(1)")
                await pg.wait_for_timeout(400)
                turn1 = await pg.evaluate("() => ({b1: !document.getElementById('p1-turn-badge').classList.contains('hidden'), b2: !document.getElementById('p2-turn-badge').classList.contains('hidden'), c1: document.getElementById('card-player-1').classList.contains('turn-active'), banner: document.getElementById('turn-banner-text').textContent})")
                print(f'vez J1 {w}x{h}:', turn1)
                assert turn1['b1'] and not turn1['b2'] and turn1['c1'] and 'VEZ DE JOGADOR 1' in turn1['banner'], f"FALHOU: vez de J1 nao apareceu no cartao em {w}x{h}"
                # Letra certa A -> vez passa ao J2
                await pg.evaluate("judgeLetter('A')")
                await pg.wait_for_timeout(400)
                turn2 = await pg.evaluate("() => ({b1: !document.getElementById('p1-turn-badge').classList.contains('hidden'), b2: !document.getElementById('p2-turn-badge').classList.contains('hidden'), c2: document.getElementById('card-player-2').classList.contains('turn-active')})")
                print(f'vez J2 {w}x{h}:', turn2)
                assert turn2['b2'] and not turn2['b1'] and turn2['c2'], f"FALHOU: vez nao passou para o J2 em {w}x{h}"
                # J2 aperta para adivinhar a palavra inteira: destaque maximo
                # (banner na cor dele pulsando + selo ADIVINHANDO) e cabe na tela
                await pg.evaluate("triggerBuzzer(2)")
                await pg.wait_for_timeout(400)
                guess = await pg.evaluate("""() => {
                  const banner = document.getElementById('turn-banner');
                  return {
                    classes: banner.className,
                    texto: document.getElementById('turn-banner-text').textContent,
                    selo: document.getElementById('p2-turn-badge').textContent,
                    cartao: document.getElementById('card-player-2').classList.contains('turn-guess')
                  };
                }""")
                print(f'palpite J2 {w}x{h}:', guess)
                assert 'banner-p2' in guess['classes'] and 'banner-guess' in guess['classes'], f"FALHOU: banner do palpite sem destaque em {w}x{h}"
                assert 'ADIVINHAR A PALAVRA' in guess['texto'] and 'ADIVINHANDO' in guess['selo'] and guess['cartao'], f"FALHOU: destaque do palpite incompleto em {w}x{h}"
                st = await pg.evaluate(MEASURE_JS)
                assert not st['hOverflow'] and not st['canScrollY'], f"FALHOU: palpite nao cabe em {w}x{h} (scrollH={st['scrollH']})"
                assert st['els']['banner']['fitsV'] and st['els']['footer']['fitsV'], f"FALHOU: banner/rodape cortado no palpite em {w}x{h}"
                await pg.evaluate("revealWord()")
                await pg.wait_for_timeout(500)
                st = await pg.evaluate(MEASURE_JS)
                print(f'podio {w}x{h}:', json.dumps(st))
                assert not st['hOverflow'] and not st['canScrollY'], f"FALHOU: podio nao cabe em {w}x{h}"
                assert st['els']['roundoverWord']['fitsV'] and st['els']['footer']['fitsV'], f"FALHOU: podio cortado em {w}x{h}"
                await pg.close()
            # Celular como palco: a pagina rola (nada preso fora do alcance)
            for (w, h) in [(390, 844), (390, 700)]:
                pg = await open_host(b, w, h)
                pg.on('pageerror', lambda e: errors.append(f'cel-palco {w}x{h}:' + str(e)))
                st = await pg.evaluate(MEASURE_JS)
                print(f'celular palco {w}x{h}:', json.dumps(st))
                assert not st['hOverflow'], f'FALHOU: overflow horizontal no celular-palco {w}x{h}'
                # Nada preso fora de alcance: rodape e caixa do apresentador
                # estao dentro do documento (a pagina rola quando precisa)
                assert st['scrollH'] >= st['els']['footer']['bottom'], f"FALHOU: rodape fora de alcance no celular-palco {w}x{h}"
                assert st['scrollH'] >= st['els']['presenterBox']['bottom'], f"FALHOU: caixa do apresentador fora de alcance no celular-palco {w}x{h}"
                await start_round(pg)
                st = await pg.evaluate(MEASURE_JS)
                print(f'celular palco palavra {w}x{h}:', json.dumps(st))
                assert not st['hOverflow'], f'FALHOU: palavra com overflow horizontal no celular-palco {w}x{h}'
                assert st['tilesRight'] <= w + 1, f"FALHOU: quadradinhos passam da tela no celular-palco {w}x{h}"
                assert st['scrollH'] >= st['els']['footer']['bottom'], f"FALHOU: rodape fora de alcance na palavra no celular-palco {w}x{h}"
                await pg.close()
            # Celular do apresentador: sem overflow horizontal, teclado alcancavel
            pg = await b.new_page(viewport={'width': 390, 'height': 844})
            pg.on('pageerror', lambda e: errors.append('cel-apres:' + str(e)))
            await pg.add_init_script(FAKE)
            await pg.add_init_script(SEED)
            await pg.goto('http://127.0.0.1:8942/index-test.html?papel=apresentador', wait_until='domcontentloaded')
            await pg.wait_for_timeout(2500)
            st = await pg.evaluate(MEASURE_JS)
            print('celular apresentador:', json.dumps(st))
            assert not st['hOverflow'], 'FALHOU: overflow horizontal no celular do apresentador'
            assert st['scrollH'] >= st['els']['keyboard']['bottom'], 'FALHOU: teclado fora de alcance no celular do apresentador'
            assert st['els']['keyboard']['right'] <= 390 + 1, 'FALHOU: teclado passa da tela'
            await pg.close()
            # Sem a biblioteca do QR (CDN inacessivel): o link aparece no lugar
            pg = await b.new_page(viewport={'width': 1280, 'height': 720})
            pg.on('pageerror', lambda e: errors.append('sem-qr:' + str(e)))
            await pg.add_init_script(FAKE)
            await pg.add_init_script(SEED)
            await pg.goto('http://127.0.0.1:8942/index-test-noqr.html', wait_until='domcontentloaded')
            await pg.wait_for_timeout(2000)
            await pg.evaluate("startAsHost()")
            await pg.wait_for_timeout(800)
            qr = await pg.evaluate("() => ({has: !!document.querySelector('#lobby-qrcode canvas, #lobby-qrcode img'), texto: document.getElementById('lobby-qrcode').textContent})")
            print('QR fallback (sem biblioteca):', qr)
            assert not qr['has'] and 'papel=apresentador' in qr['texto'], 'FALHOU: sem a biblioteca, o link nao apareceu no lugar do QR'
            await pg.close()
            print('ERROS JS:', errors)
            assert not errors, f'FALHOU: erros JS: {errors}'
            print('palavra-test3 OK')
            await b.close()
    finally:
        server.terminate()
        for f in ['index-test.html', 'index-test-noqr.html', 'tailwind-built.css', 'qrcode.min.js']:
            try: os.remove(os.path.join(STAGING, f))
            except OSError: pass

asyncio.run(main())
