import asyncio, sys, time
from playwright.async_api import async_playwright
files=sys.argv[1:]
async def main():
    async with async_playwright() as p:
        br=await p.chromium.launch(args=['--use-gl=swiftshader'])
        for vp,tag in (({'width':1360,'height':860},'pc'),):
            ctx=await br.new_context(viewport=vp); pg=await ctx.new_page()
            errs=[]; pg.on('pageerror',lambda e: errs.append(str(e))); pg.on('console',lambda m: errs.append('console:'+m.text) if m.type=='error' else None)
            await pg.goto('http://localhost:8765/ppp-sheetmetal/'); await pg.screenshot(path=f'/tmp/smt/app_home_{tag}.png')
            t0=time.time()
            await pg.wait_for_function("document.getElementById('eng').className==='ready'", timeout=240000)
            print('engine ready', round(time.time()-t0,1))
            for f in files:
                t0=time.time()
                await pg.set_input_files('#fi', f'/tmp/smt/{f}.step')
                await pg.wait_for_function("document.querySelector('#paper svg') && document.getElementById('busy').hidden", timeout=600000)
                print(f, 'built', round(time.time()-t0,1), await pg.inner_text('#pgno'), (await pg.inner_text('#errs'))[:200])
                await pg.wait_for_timeout(400); await pg.screenshot(path=f'/tmp/smt/app_{f}_{tag}.png')
            print('errors', errs[:5])
            await ctx.close()
        await br.close()
asyncio.run(main())
