// Caratteri e colori originali del documento, per Modifica e Moduli (lato server: modifica.aspetto).
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const NOMI = { helv: "Helvetica", tiro: "Times", cour: "Courier" };
  const stile = document.createElement("style");
  stile.textContent = `
    .aspetto h3{font-size:.92rem;margin:18px 0 6px} .aspetto ul{list-style:none;margin:0;padding:0;display:grid;gap:8px;font-size:.86rem}
    .aspetto li b{overflow-wrap:anywhere} .aspetto li small{display:block;color:#55607a;font-size:.8rem;line-height:1.35} .aspetto .manca b{color:#8a4b00}
    .aspetto summary{cursor:pointer;margin-top:12px;font-weight:600;font-size:.88rem}
    .tinte{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
    #pannello .tinte button{width:26px;height:26px;min-height:0;padding:0;border:1px solid #8fa0b3;border-radius:6px;cursor:pointer}
    #pannello .tinte button[aria-pressed=true]{outline:2px solid #007d74;outline-offset:2px}
    .tinta{display:inline-block;width:12px;height:12px;border:1px solid #8fa0b3;border-radius:3px;vertical-align:-1px}`;
  document.head.append(stile);

  const sostituto = c => NOMI[c.al_posto] || c.al_posto;
  // il nome del carattere esce dal PC solo se si clicca
  const cerca = nome => `<a href="https://www.google.com/search?q=${encodeURIComponent('font "' + nome + '" download')}" target="_blank" rel="noopener noreferrer" title="Cerca «${esc(nome)}» su Internet">Cerca</a>`;
  const mancanti = doc => (doc.aspetto?.caratteri || []).filter(c => !c.presente);

  function tinte(doc, scelto, testo) {             // un quadratino per colore, dal piu' usato
    const d = document.createElement("div"); d.className = "tinte";
    for (const c of doc.aspetto.colori) {
      const b = document.createElement("button"); b.type = "button"; b.style.background = c; b.title = testo + c.toUpperCase(); b.setAttribute("aria-label", b.title);
      b.dataset.colore = c; b.onclick = () => scelto(c, b); d.append(b);
    }
    return d;
  }
  window.aspettoPDF = {
    avviso(doc) {
      const v = mancanti(doc).map(c => c.nome); if (!v.length) return "";
      return ` ⚠️ Su questo PC ${v.length === 1 ? "manca il carattere" : "mancano i caratteri"} <b>${esc(v.slice(0, 4).join(", "))}${v.length > 4 ? "…" : ""}</b>.`;
    },
    riepilogo(doc, dove, chiuso) {                         // in fondo al pannello, quando non c'e' niente di scelto
      $("aspettoDoc")?.remove();
      const a = doc.aspetto; if (!a || !a.caratteri.length) return;
      const d = document.createElement(chiuso ? "details" : "div"); d.id = "aspettoDoc"; d.className = "aspetto";
      d.innerHTML = (chiuso ? "<summary>Caratteri e colori del PDF</summary>" : "") + "<h3>Caratteri del PDF</h3><ul>" + a.caratteri.map(c => c.presente ? `<li>✅ <b>${esc(c.nome)}</b></li>`
        : `<li class="manca">⚠️ <b>${esc(c.nome)}</b>${c.cercabile ? " · " + cerca(c.nome) : ""}<small>Non è su questo PC: al suo posto uso ${esc(sostituto(c))}.</small></li>`).join("") + "</ul>" +
        (mancanti(doc).length ? '<p class="piccolo">Dopo averlo installato in Windows riapri il PDF. Se trovi più file, installa quelli «Regular», «Bold» e «Italic».</p>' : "") +
        "<h3>Colori del testo</h3>";
      const detto = document.createElement("p"); detto.className = "piccolo"; detto.textContent = "Clicca un colore per copiarne il codice."; detto.setAttribute("role", "status");
      d.append(tinte(doc, async c => {
        try { await navigator.clipboard.writeText(c.toUpperCase()); detto.textContent = `${c.toUpperCase()} copiato.`; } catch { detto.textContent = `Codice del colore: ${c.toUpperCase()}`; }
      }, "Copia "), detto);
      dove.append(d);
    },
    tavolozza(doc, input) {                        // i colori del PDF sotto la scelta del colore
      const id = input.id + "_tinte"; $(id)?.remove();
      if (!doc.aspetto?.colori.length) return;
      const d = tinte(doc, c => { input.value = c; input.dispatchEvent(new Event("input", { bubbles: true })); input.dispatchEvent(new Event("change", { bubbles: true })); }, "Usa il colore del PDF ");
      d.id = id; input.closest(".riga").after(d);
    },
    segna(input) { for (const b of $(input.id + "_tinte")?.children || []) b.setAttribute("aria-pressed", String(b.dataset.colore === input.value)); },
    origine(riga) {                                // com'era la scritta scelta
      const c = riga.originale;
      return `Nel PDF: <b>${esc(c.nome)}</b>, ${String(riga.dim).replace(".", ",")} pt, <i class="tinta" style="background:${esc(riga.colore)}"></i> ${esc(riga.colore.toUpperCase())}` +
        (c.presente ? "" : `<br>⚠️ <b>${esc(c.nome)}</b> non è su questo PC: qui vedi ${esc(sostituto(c))}. Nel file salvato resta l'originale, se il PDF contiene tutte le lettere che scrivi.` + (c.cercabile ? " " + cerca(c.nome) : ""));
    },
  };
})();
