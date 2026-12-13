// Checks that the committed layout lands where the gesture's transform showed the page (no jump at the end of a gesture).
const { chromium } = require('playwright');
const [port = '8780', pdf = 'fw.pdf'] = process.argv.slice(2);
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const browser = await chromium.launch(process.env.CHANNEL ? { channel: process.env.CHANNEL } : {});
  const res = [];
  for (const phone of [false, true]) {
    const ctx = await browser.newContext(phone ? { viewport: { width: 393, height: 800 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true, userAgent: 'Mozilla/5.0 (Linux; Android 15; V2338) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36' } : { viewport: { width: 1280, height: 800 } });
    const page = await ctx.newPage(); const cdp = await ctx.newCDPSession(page);
    const errors = []; page.on('pageerror', e => errors.push(String(e).slice(0, 160)));
    await page.goto(`http://127.0.0.1:${port}/parent.html?pdf=${pdf}&page=120`);
    await page.waitForFunction(() => { const w = document.getElementById('v').contentWindow; return w.PDFViewerApplication?.pdfViewer?.pagesCount > 0 && w.PDFViewerApplication.pdfViewer.getPageView(w.PDFViewerApplication.page - 1)?.renderingState === 3; }, null, { timeout: 120000 });
    await sleep(1500);
    const f = page.frames().find(x => x.url().includes('viewer.html'));
    const rect = () => f.evaluate(() => { const a = window.PDFViewerApplication; const d = a.pdfViewer.getPageView(a.page - 1).div; const r = d.getBoundingClientRect(); return { page: a.page, x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), scale: a.pdfViewer.currentScale, tr: a.pdfViewer.viewer.style.transform.slice(0, 50) }; });
    const vp = page.viewportSize(); const cx = Math.round(vp.width * 0.6), cy = Math.round(vp.height * 0.4);
    const step = async (name, during, wait = 700) => { const a = await during(); await sleep(wait); const b = await rect(); res.push({ phone, name, during: a, after: b, jump: [b.x - a.x, b.y - a.y, b.w - a.w] }); };
    if (!phone) {
      await step('wheel-in', async () => { for (let i = 0; i < 6; i++) { await cdp.send('Input.dispatchMouseEvent', { type: 'mouseWheel', x: cx, y: cy, deltaX: 0, deltaY: -100, modifiers: 2 }); await sleep(30); } await sleep(40); return rect(); });
      await step('wheel-out', async () => { for (let i = 0; i < 9; i++) { await cdp.send('Input.dispatchMouseEvent', { type: 'mouseWheel', x: cx, y: cy, deltaX: 0, deltaY: 100, modifiers: 2 }); await sleep(30); } await sleep(40); return rect(); });
      await step('button+', async () => { await page.evaluate(() => document.getElementById('v').contentWindow.postMessage({ source: 'torqa-pdf', v: 1, type: 'zoom', steps: 1 }, location.origin)); await sleep(170); return rect(); });
      await step('button-', async () => { await page.evaluate(() => document.getElementById('v').contentWindow.postMessage({ source: 'torqa-pdf', v: 1, type: 'zoom', steps: -1 }, location.origin)); await sleep(170); return rect(); });
    } else {
      // a pinch held by hand: two touch points, the rect read before the fingers lift
      const pts = d => [{ x: cx - d, y: cy - d, id: 0 }, { x: cx + d, y: cy + d, id: 1 }];
      const pinch = async (from, to) => { await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: pts(from) }); for (let i = 1; i <= 12; i++) { await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: pts(from + (to - from) * i / 12) }); await sleep(20); } await sleep(60); const r = await rect(); await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); return r; };
      await step('pinch-in', () => pinch(40, 110));
      await step('pinch-out', () => pinch(110, 60));
      await step('pinch-out-below-fit', () => pinch(120, 40));
    }
    res.push({ phone, errors });
    await ctx.close();
  }
  for (const r of res) console.log(JSON.stringify(r));
  await browser.close();
})();
