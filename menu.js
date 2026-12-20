// Il logo apre il menu del programma: informazioni, novita', guida, aggiornamenti. Uguale in tutte le pagine.
(() => {
  "use strict";
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const ico = d => `<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
  const GITHUB = "https://github.com/cpierluigi/anonimizzatore";
  const h1 = document.querySelector("header h1"), apri = document.createElement("button");
  apri.type = "button"; apri.id = "logo"; apri.title = "Menu del programma"; apri.setAttribute("aria-haspopup", "dialog"); apri.setAttribute("aria-label", "Anonimizzatore: menu del programma");
  apri.append(...h1.childNodes); apri.insertAdjacentHTML("beforeend", ico("M6 9l6 6 6-6")); h1.append(apri);

  const d = document.createElement("dialog"); d.id = "menuLogo"; d.setAttribute("aria-label", "Menu del programma");
  const attiva = location.pathname === "/aggiornamenti";
  d.innerHTML = `<nav aria-label="Menu del programma">
      <button type="button" data-torna>${ico("M19 12H5m6-6-6 6 6 6")}Torna al lavoro</button>
      <button type="button" data-voce="info">${ico("M12 3a9 9 0 1 0 .01 0M12 11v5M12 7.500v.1")}Informazioni</button>
      <button type="button" data-voce="novita">${ico("M12 3l2.600 5.600 6 .700-4.500 4.100 1.200 6L12 16.400 6.700 19.400l1.200-6L3.400 9.300l6-.700z")}Novità</button>
      <button type="button" data-voce="guida">${ico("M4 5a2 2 0 0 1 2-2h14v15H6a2 2 0 0 0-2 2zM4 20a2 2 0 0 0 2 1h14v-3")}Guida</button>
      <a href="/aggiornamenti"${attiva ? ' aria-current="page"' : ""}>${ico("M20 11A8 8 0 0 0 6 6L4 8M4 4v4h4M4 13a8 8 0 0 0 14 5l2-2M20 20v-4h-4")}Aggiornamenti</a>
      <button type="button" data-chiudi>${ico("M12 3v9M7 6a8 8 0 1 0 10 0")}Chiudi il programma</button>
    </nav><section tabindex="-1" aria-live="polite"></section>`;
  document.body.append(d);
  const parte = d.querySelector("section");
  let dati = null;

  function grassetto(s) { return esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>"); }
  const voci = {
    info: r => `<h2>Informazioni</h2>
      <div class="ml_testa">${document.querySelector("#logo svg").outerHTML}<div><b>Anonimizzatore</b><span>Versione ${esc(r.versione)}</span></div></div>
      <p>Strumenti per PDF e Word che lavorano <b>tutto su questo computer</b>: i tuoi documenti non vanno su Internet.</p>
      <dl><dt>Cartella del programma</dt><dd>${esc(r.cartella)}</dd>
        <dt>Licenza</dt><dd>Software libero, AGPL-3.0, senza alcuna garanzia. <a href="${GITHUB}" target="_blank" rel="noopener">Codice e licenza su GitHub</a></dd>
        <dt>Componenti</dt><dd>OpenAI Privacy Filter (Apache-2.0), PyMuPDF e MuPDF (AGPL-3.0), PyTorch, python-docx, Pillow, Tesseract. <a href="${GITHUB}/blob/main/AVVISI_LEGALI.md" target="_blank" rel="noopener">Avvisi legali</a></dd>
        <dt>Da ricordare</dt><dd>L’anonimizzazione automatica può sbagliare: rileggi sempre il file prima di condividerlo.</dd></dl>
      <button type="button" class="ml_azione" data-icona>Rimetti l’icona sul Desktop</button><p class="ml_esito" role="status"></p>`,
    novita: r => {
      let html = "", aperta = false;
      for (const riga of r.novita.split(/\r?\n/)) {
        const m = riga.match(/^- (?:\*\*Versione ([\d.]+)\*\*: )?(.+)/);
        if (!m) continue;
        if (m[1]) { html += (aperta ? "</ul>" : "") + `<h3>Versione ${m[1]}${m[1] === r.versione ? " <small>la tua</small>" : ""}</h3><ul>`; aperta = true; }
        else if (!aperta) { html += "<ul>"; aperta = true; }
        html += `<li>${grassetto(m[2][0].toUpperCase() + m[2].slice(1))}</li>`;
      }
      return `<h2>Novità</h2>${html}${aperta ? "</ul>" : ""}`;
    },
    guida: r => {
      const pezzi = [{ t: "Per cominciare", x: [] }];
      for (const riga of r.guida.split(/\r?\n/).slice(1)) {          // la prima riga e' il titolo del file
        const m = riga.match(/^\d+\) (.+)/);
        if (m || /^[A-ZÀ-Ú][A-ZÀ-Ú ,'’()]{7,}/.test(riga)) pezzi.push({ t: (m ? m[1] : riga).replace(/ \(http.*\)/, ""), x: [] });
        else pezzi.at(-1).x.push(riga);
      }
      return `<h2>Guida</h2>${pezzi.filter(p => p.x.join("").trim()).map((p, i) => `<details${i ? "" : " open"}><summary>${esc(p.t)}</summary><pre>${esc(p.x.join("\n").replace(/^\n+|\s+$/g, ""))}</pre></details>`).join("")}`;
    },
  };
  async function mostra(voce) {
    for (const b of d.querySelectorAll("[data-voce]")) b.setAttribute("aria-current", String(b.dataset.voce === voce));
    try {
      dati ||= await (await fetch("/info", { headers: { "X-Anonimizzatore": "1" } })).json();
      parte.innerHTML = voci[voce](dati); parte.scrollTop = 0;
    } catch { dati = null; parte.innerHTML = '<h2>Programma chiuso</h2><p>Riaprilo con l’icona «Anonimizzatore» o con AVVIA.bat.</p>'; }
  }
  apri.onclick = () => { d.showModal(); mostra("info"); };
  d.addEventListener("keydown", e => e.stopPropagation());           // niente scorciatoie della pagina sotto
  d.addEventListener("click", async e => {
    if (e.target === d) return d.close();                             // clic fuori
    const b = e.target.closest("button,nav a"); if (!b) return;
    if (b.dataset.voce) return mostra(b.dataset.voce);
    if (b.dataset.icona !== undefined) {
      const esito = d.querySelector(".ml_esito"); b.disabled = true; esito.textContent = "Un momento…";
      try { esito.textContent = (await (await fetch("/icona", { method: "POST", headers: { "X-Anonimizzatore": "1" } })).json()).messaggio; }
      catch { esito.textContent = "Il programma non risponde: è ancora aperto?"; }
      b.disabled = false; return;
    }
    d.close();                                                        // Torna, Aggiornamenti (il link va da solo), Chiudi
    if (b.dataset.chiudi !== undefined) document.getElementById("spegni").click();
  });
})();
