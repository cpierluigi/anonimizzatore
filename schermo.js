// Tutto schermo, uguale in tutte le pagine.
// Il browser chiude il tutto schermo chiesto da una pagina ogni volta che si apre la finestra di Windows per scegliere
// un file, e la pagina non puo' impedirlo. Quello di F11 invece resta, anche passando da uno strumento all'altro.
// Percio' il pulsante chiede al programma di premere F11 (schermo.py). Se non si puo', uso quello della pagina:
// tengo l'aspetto a tutto schermo durante la scelta del file e lo riattivo al primo clic.
(() => {
  "use strict";
  const root = document.documentElement, pulsanti = document.querySelectorAll("[data-schermo]");
  const finestra = matchMedia("(display-mode: fullscreen)");
  let simulato = false, attesa = false, occupato = false;
  const pagina = () => !!document.fullscreenElement;
  const f11 = () => finestra.matches && !pagina();

  function aggiornaVista() {
    const attivo = pagina() || finestra.matches || simulato || attesa;
    root.classList.toggle("schermo", attivo);
    for (const b of pulsanti) {
      const testo = attivo ? "Esci da tutto schermo" : "Tutto schermo";
      b.title = testo + " (F11)";
      b.setAttribute("aria-label", testo);
      b.setAttribute("aria-pressed", String(attivo));
      b.querySelector("span").textContent = attivo ? "Esci" : "Tutto schermo";
    }
  }
  async function premiF11() {
    const prima = finestra.matches;
    try {
      const r = await fetch("/schermo", { method: "POST", headers: { "Content-Type": "application/json", "X-Anonimizzatore": "1" }, body: JSON.stringify({ titolo: document.title }) });
      if (!(await r.json()).premuto) return false;
    } catch { return false; }
    for (let i = 0; i < 30 && finestra.matches === prima; i++) await new Promise(ok => setTimeout(ok, 50));
    return finestra.matches !== prima;
  }
  async function rimetti() {
    try { await root.requestFullscreen(); attesa = false; } catch { /* il browser vuole prima un clic */ }
    aggiornaVista();
  }
  async function cambia() {
    if (occupato) return;
    occupato = true;
    try {
      if (simulato || attesa && !pagina()) simulato = attesa = false;
      else if (pagina()) await document.exitFullscreen();
      else if (!await premiF11() && !f11()) {
        try { await root.requestFullscreen(); } catch { simulato = true; }
      }
    } catch { /* gia' uscito */ } finally { occupato = false; aggiornaVista(); }
  }

  pulsanti.forEach(b => b.addEventListener("click", cambia));
  finestra.addEventListener("change", aggiornaVista);
  document.addEventListener("fullscreenchange", aggiornaVista);
  window.addEventListener("keydown", e => {
    if (e.key !== "Escape" || f11() || !(pagina() || simulato || attesa)) return;      // con F11 Esc fa il suo solito lavoro
    e.stopImmediatePropagation();
    simulato = attesa = false;
    if (!pagina()) aggiornaVista();
  }, true);
  const file = e => e.target instanceof HTMLInputElement && e.target.type === "file";
  window.addEventListener("click", e => { if (file(e) && pagina()) attesa = true; }, true);
  for (const t of ["change", "cancel"]) window.addEventListener(t, e => { if (file(e) && attesa) pagina() ? attesa = false : rimetti(); }, true);
  window.addEventListener("pointerup", e => {
    if (attesa && !pagina() && !e.target.closest?.("[data-schermo]")) rimetti();
  }, true);
  aggiornaVista();
})();
