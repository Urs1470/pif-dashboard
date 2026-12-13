// Usage: node measure.js <profile desktop|phone> <pdf> [port] [startPage]
const { chromium } = require('playwright');
const [profile, pdf, port = '8765', startPage = '120'] = process.argv.slice(2);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const RECORDER = `(() => { const R = { d: [], on: false, lt: [] };
  try { new PerformanceObserver(l => { if (R.on) for (const e of l.getEntries()) R.lt.push(e.duration); }).observe({ entryTypes: ['longtask'] }); } catch {}
  let last = 0; R.blank = 0; R.blur = 0;
  const vis = () => { const a = window.PDFViewerApplication, c = document.getElementById('viewerContainer').getBoundingClientRect(); const el = document.elementFromPoint(c.left + c.width / 2, c.top + c.height / 2)?.closest('.page'); if (!el) return 'blank'; const pv = a.pdfViewer.getPageView(Number(el.dataset.pageNumber) - 1); const cv = el.querySelector('canvas'); if (!cv || !cv.width || cv.hidden) return 'blank'; const r = cv.getBoundingClientRect(); const ratio = (r.width * devicePixelRatio) / cv.width; const det = el.querySelectorAll('canvas').length > 1; return (ratio > 1.3 && !det) ? 'blur' : (pv.renderingState !== 3 && ratio > 1.3 ? 'blur' : 'sharp'); };
  const tick = t => { if (R.on) { if (last) { R.d.push(t - last); const v = vis(); if (v === 'blank') R.blank += t - last; else if (v === 'blur') R.blur += t - last; } last = t; requestAnimationFrame(tick); } };
  R.mark = () => { R.cut = R.d.length; };
  R.start = () => { R.cut = -1; R.blank = 0; R.blur = 0; R.d = []; R.lt = []; R.on = true; last = 0; requestAnimationFrame(tick); };
  R.stop = () => { R.on = false; const cut = R.cut < 0 ? R.d.length : R.cut; const gd = R.d.slice(0, cut), ad = R.d.slice(cut); const d = R.d.slice().sort((a, b) => a - b); const q = p => d.length ? d[Math.min(d.length - 1, Math.floor(p * d.length))] : 0;
    return { g_max: Math.round(Math.max(0, ...gd)), g_over33: gd.filter(x => x > 34).length, g_over50: gd.filter(x => x > 50).length, g_frames: gd.length, a_max: Math.round(Math.max(0, ...ad)), a_over50: ad.filter(x => x > 50).length, blank_ms: Math.round(R.blank), blur_ms: Math.round(R.blur), frames: d.length, max: Math.round(q(1)), p95: Math.round(q(0.95)), over50: d.filter(x => x > 50).length, over100: d.filter(x => x > 100).length, blocked: Math.round(d.reduce((s, x) => s + Math.max(0, x - 17), 0)), longtasks: R.lt.length, longest_task: Math.round(Math.max(0, ...R.lt)) }; };
  window.__R = R; })()`;
(async () => {
  const phone = profile === 'phone';
  const browser = await chromium.launch(process.env.CHANNEL ? { channel: process.env.CHANNEL, headless: !process.env.HEADED } : { args: ['--enable-gpu-rasterization', '--ignore-gpu-blocklist'] });
  const ctx = await browser.newContext(phone
    ? { viewport: { width: 393, height: 800 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true, userAgent: 'Mozilla/5.0 (Linux; Android 15; V2338) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36' }
    : { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const bcdp = await browser.newBrowserCDPSession();
  const traceEvents = [];
  bcdp.on('Tracing.dataCollected', e => { for (const ev of e.value) if (ev.name === 'PipelineReporter' || ev.cat === 'blink.user_timing') traceEvents.push(ev); });
  await bcdp.send('Tracing.start', { transferMode: 'ReportEvents', traceConfig: { includedCategories: ['cc', 'benchmark', 'blink.user_timing'] } });
  const cdp = await ctx.newCDPSession(page);
  if (phone) await cdp.send('Emulation.setCPUThrottlingRate', { rate: Number(process.env.THROTTLE || 4) });
  const errors = [];
  page.on('pageerror', e => errors.push(String(e).slice(0, 200)));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 200)); });
  await page.goto(`http://127.0.0.1:${port}/parent.html?pdf=${encodeURIComponent(pdf)}&page=${startPage}`);
  const frame = () => page.frames().find(f => f.url().includes('viewer.html'));
  await page.waitForFunction(() => { const w = document.getElementById('v').contentWindow; return w.PDFViewerApplication?.pdfViewer?.pagesCount > 0 && w.PDFViewerApplication.pdfViewer.getPageView(w.PDFViewerApplication.page - 1)?.renderingState === 3; }, null, { timeout: 120000 });
  await sleep(2500);
  const f = frame();
  await f.evaluate(RECORDER);
  const idle = async (ms = 2500) => { await sleep(ms); };
  const run = async (name, fn, settle = 1500) => { await f.evaluate(n => { performance.mark('seg-start-' + n); window.__R.start(); }, name); await fn(); await f.evaluate(n => { window.__R.mark(); performance.mark('seg-gesture-end-' + n); }, name); await sleep(settle); const r = await f.evaluate(n => { performance.mark('seg-end-' + n); return window.__R.stop(); }, name); out[name] = r; await idle(); };
  const out = {};
  const vp = page.viewportSize(); const cx = Math.round(vp.width / 2), cy = Math.round(vp.height / 2);
  const src = phone ? 'touch' : 'mouse';
  // scroll: three flings down then one up, ~ 4 screens each
  await run('scroll', async () => {
    for (const dist of [-3200, -3200, -3200, 3200]) {
      await cdp.send('Input.synthesizeScrollGesture', { x: cx, y: cy, yDistance: dist, speed: 2400, gestureSourceType: src });
      await sleep(250);
    }
  });
  // slow reading scroll
  await run('scroll_slow', async () => {
    await cdp.send('Input.synthesizeScrollGesture', { x: cx, y: cy, yDistance: -2400, speed: 600, gestureSourceType: src });
  });
  if (phone) {
    await run('pinch_in', async () => { await cdp.send('Input.synthesizePinchGesture', { x: cx, y: cy, scaleFactor: 2.2, relativeSpeed: 400, gestureSourceType: 'touch' }); });
    await run('scroll_zoomed', async () => {
      for (const dist of [-2400, -2400]) { await cdp.send('Input.synthesizeScrollGesture', { x: cx, y: cy, yDistance: dist, speed: 2400, gestureSourceType: 'touch' }); await sleep(250); }
    });
    await run('pinch_out', async () => { await cdp.send('Input.synthesizePinchGesture', { x: cx, y: cy, scaleFactor: 0.45, relativeSpeed: 400, gestureSourceType: 'touch' }); });
  } else {
    await run('zoom_ctrl_wheel', async () => {
      for (let i = 0; i < 12; i++) { await cdp.send('Input.dispatchMouseEvent', { type: 'mouseWheel', x: cx, y: cy, deltaX: 0, deltaY: -100, modifiers: 2 }); await sleep(40); }
    });
    await run('scroll_zoomed', async () => {
      for (const dist of [-3200, -3200]) { await cdp.send('Input.synthesizeScrollGesture', { x: cx, y: cy, yDistance: dist, speed: 2400, gestureSourceType: 'mouse' }); await sleep(250); }
    });
    for (const [nm, dy] of [['touchpad_out', 3], ['touchpad_in', -3]]) await run(nm, async () => {
      for (let i = 0; i < 60; i++) { await cdp.send('Input.dispatchMouseEvent', { type: 'mouseWheel', x: cx, y: cy, deltaX: 0, deltaY: dy, modifiers: 2 }); await sleep(16); }
    }, 1200);
    await run('zoom_buttons', async () => {
      for (const s of [-1, -1, -1, 1, 1]) { await page.evaluate(st => document.getElementById('v').contentWindow.postMessage({ source: 'torqa-pdf', v: 1, type: 'zoom', steps: st }, location.origin), s); await sleep(350); }
    });
  }
  const info = await f.evaluate(() => { const a = window.PDFViewerApplication; let gpu = ''; try { const g = document.createElement('canvas').getContext('webgl'); gpu = g.getParameter(g.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL); } catch {} return { gpu, pages: a.pagesCount, page: a.page, scale: a.pdfViewer.currentScale, dpr: devicePixelRatio, dom: document.querySelectorAll('*').length }; });
  const done = new Promise(r => bcdp.once('Tracing.tracingComplete', r));
  await bcdp.send('Tracing.end'); await done;
  const marks = {}; for (const e of traceEvents) if (e.cat === 'blink.user_timing' && /^seg-/.test(e.name)) marks[e.name] = e.ts;
  const begins = new Map(); const reps = [];
  for (const e of traceEvents) if (e.name === 'PipelineReporter') { const k = e.id2?.local || e.id; if (e.ph === 'b') begins.set(k, e); else if (e.ph === 'e' && begins.has(k)) { const b = begins.get(k); reps.push({ start: b.ts, end: e.ts, a: b.args?.chrome_frame_reporter || {} }); begins.delete(k); } }
  if (process.env.DUMP) console.error(JSON.stringify(reps.slice(100, 104)), reps.length);
  for (const name of Object.keys(out)) {
    const a = marks['seg-start-' + name], b = marks['seg-gesture-end-' + name];
    const inSeg = reps.filter(r => r.end >= a && r.end <= b + 300000);
    const presented = inSeg.filter(r => !/DROPPED/.test(r.a.state || '') ).map(r => r.end).sort((x, y) => x - y);
    let maxGap = 0; for (let i = 1; i < presented.length; i++) maxGap = Math.max(maxGap, presented[i] - presented[i - 1]);
    const gaps = presented.slice(1).map((t, i) => (t - presented[i]) / 1000);
    out[name] = { shown_max_ms: Math.round(maxGap / 1000), shown_over33: gaps.filter(g => g > 33.5).length, shown_over50: gaps.filter(g => g > 50).length, shown: presented.length, dropped: inSeg.filter(r => /DROPPED/.test(r.a.state || '')).length, dropped_smooth: inSeg.filter(r => /DROPPED/.test(r.a.state || '') && r.a.affects_smoothness).length, checker: inSeg.filter(r => r.a.has_missing_content || r.a.checkerboarded_needs_raster || r.a.checkerboarded_needs_record).length, g_max: out[name].g_max, g_over33: out[name].g_over33, g_over50: out[name].g_over50, g_frames: out[name].g_frames, a_max: out[name].a_max, a_over50: out[name].a_over50, blank_ms: out[name].blank_ms, blur_ms: out[name].blur_ms, main_max_ms: out[name].max, main_over50: out[name].over50, longest_task: out[name].longest_task };
  }
  console.log(JSON.stringify({ profile, pdf, info, out, errors: errors.slice(0, 5) }));
  await browser.close();
})();
