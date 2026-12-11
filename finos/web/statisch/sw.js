// Finance OS: der Service Worker. Er kann eines: Antwortet der Server nicht, zeigt er
// statt der Fehlerseite des Browsers die Seite "nicht erreichbar" (offline.html). Dahinter
// haengt /sw.js den Push-Teil von melden an, die Erinnerung zum Monatsabschluss (ADR 0003).
// Kein Betrag, keine Buchung und keine Seite der App liegt je in einem Cache auf dem
// Telefon -- die Daten bleiben auf dem Rechner, der sie haelt (CLAUDE.md, feste Rahmen).
"use strict";

const HUELLE = "finctl-huelle-v1";   // nur die Seite "nicht erreichbar"; Name von vor finos, bleibt
// Relativ zum Worker: unter einem Basispfad (FINOS_BASE_PATH) liegt die Seite mit ihm.
const OFFLINE = "statisch/offline.html";

self.addEventListener("install", (ereignis) => {
  ereignis.waitUntil(caches.open(HUELLE).then((c) => c.add(OFFLINE)));
  self.skipWaiting();
});

self.addEventListener("activate", (ereignis) => {
  ereignis.waitUntil((async () => {
    for (const name of await caches.keys()) if (name !== HUELLE) await caches.delete(name);
    await self.clients.claim();
  })());
});

// Nur Seitenaufrufe; Speichern, Schnittstellen und Diagramme laufen am Worker vorbei.
self.addEventListener("fetch", (ereignis) => {
  if (ereignis.request.mode !== "navigate") return;
  ereignis.respondWith(fetch(ereignis.request).catch(() => caches.match(OFFLINE)));
});
