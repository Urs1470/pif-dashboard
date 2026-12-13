const { chromium } = require('playwright');
const [profile, pdf, port = '8765'] = process.argv.slice(2);
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const phone = profile === 'phone';
  const browser = await chromium.launch(process.env.CHANNEL ? { channel: process.env.CHANNEL, headless: !process.env.HEADED } : {});
  const ctx = await browser.newContext(phone ? { viewport: { width: 393, height: 800 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true, userAgent: 'Mozilla/5.0 (Linux; Android 15; V2338) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36' } : { viewport: { width: 1280, height: 800 } });
  const page = await ctx.newPage(); const cdp = await ctx.newCDPSession(page);
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: Number(process.env.THROTTLE || 4) });
  await page.goto(`http://127.0.0.1:${port}/parent.html?pdf=${pdf}&page=120`);
  await page.waitForFunction(() => { const w = document.getElementById('v').contentWindow; return w.PDFViewerApplication?.pdfViewer?.pagesCount > 0 && w.PDFViewerApplication.pdfViewer.getPageView(w.PDFViewerApplication.page - 1)?.renderingState === 3; }, null, { timeout: 120000 });
  await sleep(3000);
  if (process.env.SCEN === 'scrollzoom') { await cdp.send('Input.synthesizePinchGesture', { x: 196, y: 400, scaleFactor: 2.2, relativeSpeed: 400, gestureSourceType: 'touch' }); await sleep(3000); }
  const bcdp = await browser.newBrowserCDPSession(); const ev = [];
  bcdp.on('Tracing.dataCollected', e => ev.push(...e.value));
  await bcdp.send('Tracing.start', { transferMode: 'ReportEvents', traceConfig: { includedCategories: ['devtools.timeline', 'disabled-by-default-devtools.timeline', 'toplevel', 'gpu', 'blink'] } });
  await cdp.send('Profiler.enable'); await cdp.send('Profiler.setSamplingInterval', { interval: 500 }); await cdp.send('Profiler.start');
  if (process.env.SCEN === 'scroll') { for (const d of [-3200, -3200, -3200]) { await cdp.send('Input.synthesizeScrollGesture', { x: phone ? 196 : 640, y: 400, yDistance: d, speed: 2400, gestureSourceType: phone ? 'touch' : 'mouse' }); await sleep(250); } }
  else if (process.env.SCEN === 'scrollzoom') { for (const d of [-2400, -2400]) { await cdp.send('Input.synthesizeScrollGesture', { x: 196, y: 400, yDistance: d, speed: 2400, gestureSourceType: 'touch' }); await sleep(250); } }
  else if (phone) await cdp.send('Input.synthesizePinchGesture', { x: 196, y: 400, scaleFactor: 2.2, relativeSpeed: 400, gestureSourceType: 'touch' });
  else for (let i = 0; i < 12; i++) { await cdp.send('Input.dispatchMouseEvent', { type: 'mouseWheel', x: 640, y: 400, deltaX: 0, deltaY: -100, modifiers: 2 }); await sleep(40); }
  await sleep(1500);
  const { profile: p } = await cdp.send('Profiler.stop');
  const done = new Promise(r => bcdp.once('Tracing.tracingComplete', r)); await bcdp.send('Tracing.end'); await done;
  // self time per function
  const dt = p.timeDeltas, self = new Map(), byId = new Map(p.nodes.map(n => [n.id, n]));
  p.samples.forEach((id, i) => { const n = byId.get(id); const k = `${n.callFrame.functionName || '(anon)'} ${n.callFrame.url.split('/').pop()}:${n.callFrame.lineNumber + 1}`; self.set(k, (self.get(k) || 0) + dt[i] / 1000); });
  console.log('SELF ms'); [...self].sort((a, b) => b[1] - a[1]).slice(0, 22).forEach(([k, v]) => console.log(v.toFixed(0).padStart(6), k));
  const agg = {}; for (const e of ev) if (e.ph === 'X' && e.dur && ['Layout', 'UpdateLayoutTree', 'RecalculateStyles', 'Paint', 'PrePaint', 'Layerize', 'Commit', 'FunctionCall', 'EventDispatch', 'FireAnimationFrame', 'TimerFire', 'RunMicrotasks', 'HitTest', 'IntersectionObserverController::computeIntersections'].includes(e.name)) { const a = agg[e.name] ||= { n: 0, ms: 0, max: 0 }; a.n++; a.ms += e.dur / 1000; a.max = Math.max(a.max, e.dur / 1000); }
  console.log('TIMELINE'); for (const [k, v] of Object.entries(agg).sort((a, b) => b[1].ms - a[1].ms)) console.log(k.padEnd(22), 'n=' + v.n, 'total=' + v.ms.toFixed(0), 'max=' + v.max.toFixed(0));
  const tasks = ev.filter(e => e.ph === 'X' && e.name === 'RunTask' && e.dur > 40000).sort((a, b) => b.dur - a.dur).slice(0, 5);
  for (const t of tasks) { const kids = ev.filter(e => e.ph === 'X' && e.tid === t.tid && e.pid === t.pid && e.ts >= t.ts && e.ts + (e.dur || 0) <= t.ts + t.dur && e.dur > 3000 && e.name !== 'RunTask').map(e => `${e.name}${e.args?.data?.type ? ':' + e.args.data.type : ''}${e.args?.data?.functionName ? ':' + e.args.data.functionName : ''}=${Math.round(e.dur / 1000)}`); console.log('TASK', Math.round(t.dur / 1000), kids.filter(k => !/^(ThreadController|WebFrameWidget|Blink\.|PageAnimator|FrameRequest|AsyncTask|LocalFrameView|Document::)/.test(k)).slice(0, 12).join(' ')); }
  const evd = {}; for (const e of ev) if (e.name === 'EventDispatch' && e.dur) { const t = e.args?.data?.type; const a = evd[t] ||= { n: 0, ms: 0, max: 0 }; a.n++; a.ms += e.dur / 1000; a.max = Math.max(a.max, e.dur / 1000); }
  console.log('EVENTS', JSON.stringify(Object.fromEntries(Object.entries(evd).filter(([, v]) => v.ms > 5).map(([k, v]) => [k, [v.n, Math.round(v.ms), Math.round(v.max)]]))));
  await browser.close();
})();
