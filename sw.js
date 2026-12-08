// 홈 화면 설치를 위한 최소한의 서비스 워커. 아무것도 저장하지 않아서 항상 최신 내용을 받는다.
self.addEventListener('install', function () { self.skipWaiting(); });
self.addEventListener('activate', function (e) { e.waitUntil(self.clients.claim()); });
self.addEventListener('fetch', function () {});
