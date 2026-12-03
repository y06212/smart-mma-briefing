"use strict";

const CACHE_PREFIX = "smart-mma-briefing-";
const CACHE_NAME = CACHE_PREFIX + "v4";
const scope = new URL(self.registration.scope);
const scoped = file => new URL(file, scope).href;
const HOME = scoped("index.html");
const DATA = scoped("data.json");
const assets = new Map([
  [scoped("style.css"), "text/css"],
  [scoped("app.js"), /(?:javascript|ecmascript)/i],
  [scoped("hwpx.js"), /(?:javascript|ecmascript)/i],
  [scoped("hwpx-template.json"), "application/json"],
  [scoped("manifest.webmanifest"), /(?:manifest\+json|application\/json)/i],
  [scoped("emblem.png"), "image/png"],
  [scoped("apple-touch-icon.png"), "image/png"],
  [scoped("app-icon-192.png"), "image/png"],
  [scoped("app-icon-512.png"), "image/png"],
]);
let dataRequest;

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    await cache.addAll([HOME, ...assets.keys()].map(url => new Request(url, { cache: "reload", redirect: "error" })));
    await latestSnapshot(new Request(DATA)).catch(() => {});
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    const saved = await cache.match(DATA);
    let newest = saved ? await snapshotDate(saved).catch(() => 0) : 0;
    for (const key of await caches.keys()) {
      if (key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME) {
        const oldCache = await caches.open(key);
        const previousRequests = (await oldCache.keys()).filter(request => {
          const url = new URL(request.url);
          return url.origin + url.pathname === DATA;
        }).slice(-12);
        for (const request of previousRequests) {
          const response = await oldCache.match(request);
          const generated = response ? await snapshotDate(response).catch(() => 0) : 0;
          if (generated > newest) {
            await remember(cache, DATA, response);
            newest = generated;
          }
        }
        await caches.delete(key);
      }
    }
    await self.clients.claim();
  })());
});

async function fromNetwork(request) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4500);
  try {
    const response = await fetch(request, { cache: "no-store", redirect: "error", signal: controller.signal });
    if (response.ok) await response.clone().arrayBuffer();
    return response;
  } finally {
    clearTimeout(timer);
  }
}

function validResponse(response, type) {
  const contentType = response.headers.get("Content-Type") || "";
  return response.ok && !response.redirected && response.type !== "opaque" &&
    (typeof type === "string" ? contentType.toLowerCase().startsWith(type) : type.test(contentType));
}

async function remember(cache, key, response) {
  try {
    await cache?.put(key, response.clone());
  } catch {
    // 저장 공간이 부족해도 온라인 응답은 그대로 제공한다.
  }
}

function unavailable() {
  return new Response("인터넷 연결을 확인해 주세요.", {
    status: 503, headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
}

async function latestFile(request, key, type) {
  const cache = await caches.open(CACHE_NAME).catch(() => null);
  try {
    const response = await fromNetwork(request);
    if (validResponse(response, type)) {
      await remember(cache, key, response);
      return response;
    }
  } catch {
    // 연결 없이 열 때 마지막 화면을 제공한다.
  }
  return await cache?.match(key) || unavailable();
}

async function snapshotDate(response) {
  const data = await response.clone().json();
  const generated = Date.parse(data?.generated_at);
  if (!Number.isFinite(generated) || !Array.isArray(data.agencies) || !data.agencies.length ||
      !data.agencies.every(name => typeof name === "string" && name.trim()) ||
      !Array.isArray(data.articles) || !data.articles.length || !data.articles.every(article =>
        typeof article?.title === "string" && article.title.trim() && Number.isFinite(Date.parse(article.published_at)))) {
    throw new Error("Invalid briefing data");
  }
  return generated;
}

function savedSnapshot(response) {
  const headers = new Headers(response.headers);
  headers.set("X-Briefing-Offline", "1");
  return new Response(response.body, { status: response.status, headers });
}

async function latestSnapshot(request) {
  const cache = await caches.open(CACHE_NAME).catch(() => null);
  const saved = await cache?.match(DATA);
  try {
    const response = await fromNetwork(request);
    if (validResponse(response, "application/json")) {
      const incomingDate = await snapshotDate(response);
      const savedDate = saved ? await snapshotDate(saved).catch(() => 0) : 0;
      if (incomingDate < savedDate) return savedSnapshot(saved);
      await remember(cache, DATA, response);
      return response;
    }
  } catch {
    // 형식이 잘못된 응답이나 연결 장애에서는 마지막 정상 기사를 제공한다.
  }
  return saved ? savedSnapshot(saved) : unavailable();
}

self.addEventListener("fetch", event => {
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  if (url.origin !== scope.origin || !url.pathname.startsWith(scope.pathname)) return;
  const key = url.origin + url.pathname;
  if (key === DATA) {
    if (!dataRequest) dataRequest = latestSnapshot(event.request).finally(() => { dataRequest = null; });
    event.respondWith(dataRequest.then(response => response.clone()));
  } else if (event.request.mode === "navigate" && (key === scope.href || key === HOME)) {
    event.respondWith(latestFile(event.request, HOME, "text/html"));
  } else if (assets.has(key)) {
    event.respondWith(latestFile(event.request, key, assets.get(key)));
  }
});
