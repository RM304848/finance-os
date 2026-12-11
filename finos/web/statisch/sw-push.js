// Finance OS: der Push-Teil des Service Workers (ADR 0003). Er zeigt die Erinnerung zum
// Monatsabschluss und oeffnet beim Tippen darauf den Monatsabschluss. /sw.js haengt ihn an
// den Teil fuer "nicht erreichbar" an; keine Seite kommt in einen Cache.
"use strict";

self.addEventListener("push", function (ereignis) {
  var daten = {};
  try { daten = ereignis.data ? ereignis.data.json() : {}; } catch (fehler) { /* kein JSON */ }
  var optionen = {
    body: daten.text || "",
    data: { url: daten.url || self.registration.scope },
    // Gleiche Kennung: eine neue Erinnerung ersetzt die alte, statt sich zu stapeln.
    tag: daten.tag || "monatsabschluss",
    renotify: true
  };
  // Das Symbol nennt der Server; fehlt es, zeigt der Browser seines.
  if (daten.icon) { optionen.icon = daten.icon; }
  ereignis.waitUntil(self.registration.showNotification(daten.titel || "Finance OS", optionen));
});

self.addEventListener("notificationclick", function (ereignis) {
  ereignis.notification.close();
  // Ohne Adresse: die Startseite der App, unter dem Basispfad (der Umfang des Workers).
  var ziel = new URL((ereignis.notification.data && ereignis.notification.data.url)
                     || self.registration.scope, self.location.origin).href;
  ereignis.waitUntil((async function () {
    var fenster = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (var i = 0; i < fenster.length; i += 1) {
      try {
        await fenster[i].focus();
        if ("navigate" in fenster[i]) { await fenster[i].navigate(ziel); }
        return;
      } catch (fehler) { /* dieses Fenster geht nicht, das naechste oder ein neues */ }
    }
    await self.clients.openWindow(ziel);
  }()));
});
