// Nenhum dado, sessão ou resposta privada é armazenado em cache.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', event => {
 if (event.request.mode !== 'navigate') return;
 event.respondWith(fetch(event.request).catch(() => new Response(
  '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>UZAR</title><body><h1>UZAR</h1><p>Sem conexão. Conecte-se à internet para continuar.</p></body></html>',
  {status: 503, headers: {'Content-Type': 'text/html; charset=utf-8','Cache-Control':'no-store'}})));
});
