// Static bench server: /pdfjs/* from a given vendor dir, /f/* PDFs (Range), /parent.html
const http = require('http'), fs = require('fs'), path = require('path');
const [vendor, pdfDir, port] = [process.argv[2], process.argv[3], Number(process.argv[4] || 8765)];
const types = { '.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.css': 'text/css', '.pdf': 'application/pdf', '.json': 'application/json', '.wasm': 'application/wasm', '.svg': 'image/svg+xml', '.ftl': 'text/plain' };
http.createServer((req, res) => {
  const u = new URL(req.url, 'http://x');
  let file;
  if (u.pathname === '/parent.html') {
    res.writeHead(200, { 'content-type': 'text/html' });
    return res.end(`<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><style>html,body{margin:0;height:100%;overflow:hidden}iframe{border:0;width:100%;height:100%;display:block}</style><iframe id=v src="/pdfjs/web/viewer.html?file=${encodeURIComponent('/f/' + u.searchParams.get('pdf'))}&bridge=1&po=${encodeURIComponent('http://127.0.0.1:' + port)}#page=${u.searchParams.get('page') || 1}&zoom=page-width&pagemode=none"></iframe>`);
  }
  if (u.pathname.startsWith('/pdfjs/')) file = path.join(vendor, decodeURIComponent(u.pathname.slice(7)));
  else if (u.pathname.startsWith('/f/')) file = path.join(pdfDir, path.basename(decodeURIComponent(u.pathname)));
  else { res.writeHead(404); return res.end(); }
  fs.stat(file, (e, st) => {
    if (e || !st.isFile()) { res.writeHead(404); return res.end(); }
    const h = { 'content-type': types[path.extname(file)] || 'application/octet-stream', 'accept-ranges': 'bytes', 'cache-control': 'no-store' };
    const r = /bytes=(\d+)-(\d*)/.exec(req.headers.range || '');
    if (r) {
      const a = Number(r[1]), b = r[2] ? Math.min(Number(r[2]), st.size - 1) : st.size - 1;
      res.writeHead(206, { ...h, 'content-range': `bytes ${a}-${b}/${st.size}`, 'content-length': b - a + 1 });
      fs.createReadStream(file, { start: a, end: b }).pipe(res);
    } else { res.writeHead(200, { ...h, 'content-length': st.size }); fs.createReadStream(file).pipe(res); }
  });
}).listen(port, '127.0.0.1', () => console.log('up', port));
