import sys, json, asyncio, time; sys.path.insert(0,'/home/claude/ppp-sheetmetal/engine')
import app
from playwright.async_api import async_playwright
names=sys.argv[1:]
FONTCSS=''.join(f"@font-face{{font-family:'Plex Thai';src:url('file:///home/claude/ppp-sheetmetal/fonts/ibm-plex-sans-thai-{s}-{w}-normal.woff2');font-weight:{w}}}" for s in ('thai','latin') for w in (400,500,600))
async def main():
    async with async_playwright() as p:
        br=await p.chromium.launch(); pg=await br.new_page(viewport={'width':1200,'height':850}, device_scale_factor=1.5)
        for n in names:
            t0=time.time()
            r=json.loads(app.open_step(open(f'/tmp/smt/{n}.step','rb').read(), n+'.step'))
            if not r['ok']: print(r); continue
            b=json.loads(app.build(json.dumps({'K':0.44})))
            print(n, 'parts', [(q['letter'],q['kind'],q['count']) for q in r['parts']], 'sheets', len(b['sheets']), 'errs', b['errors'], round(time.time()-t0,1),'s')
            for s in b['sheets']: 
                if s.get('warn'): print('   warn', s['title'], s['warn'])
            open('/tmp/smt/_b.json','w').write(json.dumps(b))
            html=f"<html><head><style>{FONTCSS} body{{margin:0}} svg{{display:block;width:1188px;height:840px}}</style><meta charset='utf-8'><script charset='utf-8' src='file:///home/claude/ppp-sheetmetal/render.js'></script></head><body><div id=o></div><script>const B={json.dumps(b)};document.getElementById('o').innerHTML=B.sheets.map(s=>PPPSM.renderSheet(s,{{job:B.job,date:'16/12/2569'}})).join('')</script></body></html>"
            open('/tmp/smt/_r.html','w').write(html)
            await pg.goto('file:///tmp/smt/_r.html'); await pg.wait_for_timeout(300)
            els=await pg.query_selector_all('svg.sheet')
            for i,e in enumerate(els): await e.screenshot(path=f'/tmp/smt/{n}_s{i+1}.png')
        await br.close()
asyncio.run(main())
