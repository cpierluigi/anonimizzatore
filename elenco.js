// Moduli, «Da elenco»: un PDF per ogni riga di un foglio Excel o CSV (lato server: elenco.py).
(() => {
  "use strict";
  const TIPI = ["testo", "riquadro", "caselle", "paragrafo", "menu", "lista", "spunta", "radio"];
  const stile = document.createElement("style");
  stile.textContent = `
    #dlgElenco{width:min(860px,96vw);max-height:94vh;border:0;border-radius:12px;padding:0;box-shadow:0 12px 50px #1b1f4a55;color:#202040}
    #dlgElenco[open]{display:flex;flex-direction:column}
    #dlgElenco::backdrop{background:#1b1f4a66}
    #dlgElenco .corpo{overflow:auto;padding:18px 24px 8px;flex:1;min-height:0}
    #dlgElenco h2{margin:0 0 4px;font-size:1.25rem} #dlgElenco h3{margin:18px 0 6px;font-size:1rem}
    #dlgElenco :is(select,input[type=text]){font:inherit;font-size:.92rem;padding:6px 8px;border:1px solid #cbd4e4;border-radius:7px;background:#fff;min-width:0;max-width:100%}
    #dlgElenco .fila{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px}
    #dlgElenco .abbina{display:grid;grid-template-columns:minmax(110px,1fr) minmax(150px,1fr) minmax(0,1.4fr);gap:6px 12px;align-items:center}
    #dlgElenco .abbina b{overflow-wrap:anywhere;font-weight:600}
    #dlgElenco .abbina small{color:#59607a;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #dlgElenco .righe{max-height:230px;overflow:auto;border:1px solid #dbe0ec;border-radius:8px}
    #dlgElenco table{border-collapse:collapse;width:100%;font-size:.86rem}
    #dlgElenco :is(th,td){text-align:left;padding:5px 9px;border-bottom:1px solid #edf0f6;max-width:210px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #dlgElenco th{position:sticky;top:0;background:#f1f3fa;z-index:1}
    #dlgElenco tr.no td{color:#9aa0b4}
    #dlgElenco td button{padding:3px 9px;font-size:.82rem}
    #dlgElenco .piede{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:12px 24px;border-top:1px solid #dbe0ec;background:#f8f9fd}
    #dlgElenco .piede [role=status]{flex:1 1 240px;font-size:.88rem;overflow-wrap:anywhere}
    #dlgElenco .guaio{color:#a12716} #dlgElenco .bene{color:#235846}
    #dlgElenco label{cursor:pointer}
    @media(max-width:620px){#dlgElenco .abbina{grid-template-columns:1fr 1fr}#dlgElenco .abbina :is(small,div){grid-column:1/-1}}`;
  document.head.append(stile);
  const dlg = document.createElement("dialog");
  dlg.id = "dlgElenco"; dlg.setAttribute("aria-labelledby", "e_titolo");
  dlg.innerHTML = `<div class="corpo">
    <h2 id="e_titolo">Un PDF per ogni riga di un elenco</h2>
    <p class="piccolo" style="margin:0 0 12px">Per esempio un attestato per ogni alunno. L'elenco resta su questo PC.</p>
    <div class="fila"><button id="e_carica" class="grande">📂 Scegli Excel o CSV…</button><b id="e_nome"></b>
      <label id="e_conFoglio" hidden>Foglio <select id="e_foglio"></select></label>
      <label id="e_conTitoli" hidden>Titoli delle colonne <select id="e_titoli"></select></label></div>
    <input type="file" id="e_file" accept=".xlsx,.xlsm,.csv,.tsv,.txt" hidden>
    <div id="e_resto" hidden>
      <h3>1. Cosa scrivere nei campi</h3>
      <div class="abbina" id="e_campi"></div>
      <div id="e_mancano" class="fila" style="margin-top:10px"></div>
      <h3>2. Per chi <span id="e_conto" class="piccolo"></span></h3>
      <div class="righe"><table><thead></thead><tbody></tbody></table></div>
      <h3>3. Come li vuoi</h3>
      <div class="fila"><label><input type="radio" name="e_uscita" value="cartella" checked> Un PDF per ogni nome, in una cartella</label>
        <label><input type="radio" name="e_uscita" value="zip"> Un PDF per ogni nome, in uno ZIP</label>
        <label><input type="radio" name="e_uscita" value="unico"> Tutti in un solo PDF, da stampare</label></div>
      <div class="fila" style="margin-top:8px"><label id="e_conDove">Salva in <select id="e_dove"><option value="download">Download</option><option value="desktop">Desktop</option><option value="documenti">Documenti</option></select></label>
        <label id="e_conNomi">Nome dei file <input type="text" id="e_nomi" size="30" spellcheck="false" title="Tra «» i titoli delle colonne"></label>
        <label>Carattere <select id="e_font"></select></label></div>
      <p style="margin:8px 0"><label id="e_conAltri"><input type="checkbox" id="e_altri"> Lascia compilabili gli altri campi <span class="piccolo">(per moduli da far finire a qualcun altro)</span></label></p>
    </div></div>
    <div class="piede"><span id="e_stato" role="status"></span><button id="e_chiudi">Chiudi</button><button id="e_prova" hidden>Anteprima</button><button id="e_crea" class="grande" hidden>Crea</button></div>`;
  $("dlgFirma").after(dlg);

  let elenco = null, foglio = 0, titoli = 0, colonne = [], righe = [], tolte = new Set(), lavoro = false, perDoc = null, miei = false, famiglie = [];
  let scelte = new Map();                          // chiave del campo -> "" oppure «Colonna»; se manca, decido io dal nome
  const liberi = new Set();                        // campi col testo scritto a mano
  const semplice = s => String(s).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
  const colonna = (...nomi) => colonne.find(c => nomi.includes(semplice(c)));
  const chiave = c => c.tipo === "radio" ? "g:" + c.gruppo : "c:" + c.uid;
  const stato = (t, tipo = "") => { $("e_stato").textContent = t; $("e_stato").className = tipo; };

  function destinazioni() {                        // un gruppo di opzioni e i campi ripetuti contano una volta
    const visti = new Set();
    return campi.filter(c => {
      if (!TIPI.includes(c.tipo) || c.calcolo || c.fisso) return false;
      const k = c.tipo === "radio" ? chiave(c) : c.legame ? "l:" + c.legame : chiave(c);
      return !visti.has(k) && visti.add(k);
    });
  }
  function proposta(c) {
    const n = semplice(c.tipo === "radio" ? c.gruppo : c.nome).replace(/\d+$/, ""), esatta = colonne.find(x => semplice(x) === semplice(c.nome)) || colonna(n);
    if (esatta) return `«${esatta}»`;
    const nome = colonna("nome"), cognome = colonna("cognome");
    if (nome && cognome && /^(nomeecognome|nomecognome|alunno|alunna|studente|studentessa|nominativo|partecipante|ilsottoscritto|lasottoscritta)$/.test(n)) return `«${nome}» «${cognome}»`;
    if (nome && cognome && /^cognomee?nome$/.test(n)) return `«${cognome}» «${nome}»`;
    return "";
  }
  const modello = c => scelte.get(chiave(c)) ?? proposta(c);
  const compila = (m, r) => m.replace(/«([^«»]*)»/g, (t, c) => colonne.includes(c) ? r[colonne.indexOf(c)] || "" : t).replace(/\s+/g, " ").trim();
  const attive = () => righe.map((r, i) => i).filter(i => !tolte.has(i));

  function usaFoglio(n) {
    foglio = n;
    const f = elenco.fogli[n], prime = f.righe.slice(0, 10), piene = prime.map(r => r.filter(Boolean).length), max = Math.max(...piene);
    titoli = f.righe.length > 1 ? Math.max(0, piene.findIndex(x => x >= Math.max(1, max * .6))) : -1;       // sopra i titoli c'e' spesso il nome della classe
    $("e_titoli").replaceChildren(new Option("non ci sono", -1), ...prime.map((r, i) => new Option(`riga ${i + 1}: ` + r.filter(Boolean).join(", ").slice(0, 40), i)));
    usaTitoli(titoli);
  }
  function usaTitoli(n) {
    titoli = n;
    const f = elenco.fogli[foglio], larga = Math.max(...f.righe.map(r => r.length)), usati = new Set();
    colonne = Array.from({ length: larga }, (_, i) => {
      const base = (n >= 0 && f.righe[n][i] || "Colonna " + (i + 1)).replace(/[«»]/g, "").replace(/\s+/g, " ").trim();
      let nome = base, k = 2; while (usati.has(nome)) nome = base + " (" + k++ + ")";
      usati.add(nome); return nome;
    });
    righe = f.righe.slice(n + 1); tolte = new Set(f.nascoste.map(i => i - n - 1).filter(i => i >= 0));   // filtrate in Excel: senza spunta
    scelte.clear(); liberi.clear(); miei = false;
    $("e_titoli").value = n; disegna();
    stato(tolte.size ? `In Excel ${tolte.size === 1 ? "una riga è nascosta" : tolte.size + " righe sono nascoste"}: le ho lasciate senza spunta.` : "");
  }
  function disegna() {
    $("e_resto").hidden = $("e_crea").hidden = $("e_prova").hidden = $("e_conTitoli").hidden = !elenco;
    if (!elenco) return;
    $("e_nome").textContent = elenco.nome;
    $("e_conFoglio").hidden = elenco.fogli.length < 2;
    $("e_foglio").replaceChildren(...elenco.fogli.map((f, i) => new Option(f.nome, i, false, i === foglio)));
    const font = $("e_font").value, suoi = (doc.aspetto?.caratteri || []).filter(c => c.cercabile && !famiglie.includes(c.al_posto)), opzioni = new Map();
    for (const c of suoi) if (c.presente && c.al_posto !== "helv" && c.al_posto !== "tiro" && c.al_posto !== "cour") opzioni.set(c.al_posto, new Option(c.al_posto + " (del PDF)", c.al_posto));
      else if (!c.presente) opzioni.set("manca " + c.nome, Object.assign(new Option(c.nome + " (del PDF, non installato)", "manca " + c.nome), { disabled: true }));
    $("e_font").replaceChildren(new Option("quello dei campi", ""), ...opzioni.values(), ...famiglie.map(x => new Option(x, x)));
    $("e_font").value = font; if ($("e_font").selectedIndex < 0) $("e_font").value = "";
    const dove = destinazioni(), griglia = $("e_campi");
    griglia.replaceChildren();
    if (!dove.length) griglia.innerHTML = '<span class="piccolo" style="grid-column:1/-1">Sul foglio non ci sono ancora campi: scegli qui sotto cosa mettere.</span>';
    for (const c of dove) {
      const k = chiave(c), m = modello(c), nome = document.createElement("b"), s = document.createElement("select"), es = document.createElement("small");
      const una = /^«([^«»]*)»$/.exec(m)?.[1], mano = liberi.has(k) || m && !colonne.includes(una);
      nome.textContent = c.tipo === "radio" ? c.gruppo : c.nome;
      s.setAttribute("aria-label", "Colonna per " + nome.textContent);
      s.append(new Option("— lascia com'è —", "\u0001"), ...colonne.map(x => new Option(x, x)), new Option("Più colonne o testo…", "\u0002"));
      s.value = mano ? "\u0002" : una ?? "\u0001";
      s.onchange = () => {
        liberi.delete(k);
        if (s.value === "\u0002") { liberi.add(k); scelte.set(k, m || (colonna("nome") && colonna("cognome") ? `«${colonna("nome")}» «${colonna("cognome")}»` : `«${colonne[0]}»`)); }
        else scelte.set(k, s.value === "\u0001" ? "" : `«${s.value}»`);
        disegna(); if (liberi.has(k)) griglia.querySelector(`[data-k="${CSS.escape(k)}"]`)?.focus();
      };
      const esempio = () => {
        const r = righe[attive()[0] ?? 0], v = r && modello(c) ? compila(modello(c), r) : "";
        es.textContent = !modello(c) ? "" : c.tipo === "spunta" ? `spuntata se c'è «sì» o «x» (${v || "vuoto"})` : c.tipo === "radio" ? `sceglie la risposta con lo stesso nome (${v || "vuoto"})` : "es. " + (v || "(vuoto)");
        es.title = es.textContent;
      };
      esempio(); griglia.append(nome, s);
      if (mano) {
        const giu = document.createElement("div"), t = document.createElement("input"); t.type = "text"; t.value = m; t.dataset.k = k; t.style.width = "100%"; t.spellcheck = false;
        t.title = "Scrivi i titoli delle colonne tra «»: " + colonne.map(x => `«${x}»`).join(" "); t.setAttribute("aria-label", "Testo per " + nome.textContent);
        t.oninput = () => { scelte.set(k, t.value); liberi.add(k); esempio(); };
        giu.append(t, es); giu.style.minWidth = 0; es.style.display = "block"; griglia.append(giu);
      } else griglia.append(es);
    }
    const usate = new Set(dove.flatMap(c => [...modello(c).matchAll(/«([^«»]*)»/g)].map(x => x[1]))), n = colonna("nome"), g = colonna("cognome");
    const resta = colonne.filter(c => !usate.has(c) && righe.some(r => r[colonne.indexOf(c)]));
    const bottone = (testo, nome, m) => { const b = document.createElement("button"); b.textContent = "+ " + testo; b.onclick = () => mettiCampo(nome, m); return b; };
    $("e_mancano").replaceChildren(...resta.length ? [Object.assign(document.createElement("span"), { className: "piccolo", textContent: "Metti sul foglio:" }),
      ...n && g && resta.includes(n) && resta.includes(g) ? [bottone(`${n} e ${g}`, "Nome e cognome", `«${n}» «${g}»`)] : [], ...resta.slice(0, 12).map(c => bottone(c, c, `«${c}»`))] : []);
    if (!miei) $("e_nomi").value = doc.nome.replace(/(_compilabile)?\.pdf$/i, "") + " " + (g && n ? `«${g}» «${n}»` : `«${colonne[0]}»`);
    const testa = dlg.querySelector("thead"), corpo = dlg.querySelector("tbody"), poche = colonne.slice(0, 6);
    testa.innerHTML = '<tr><th><input type="checkbox" aria-label="Tutte le righe"></th>' + poche.map(c => `<th>${esc(c)}</th>`).join("") + "<th></th></tr>";
    corpo.innerHTML = righe.map((r, i) => `<tr data-i="${i}"><td><input type="checkbox" aria-label="Riga ${i + 1}"></td>` + poche.map((_, k) => `<td title="${esc(r[k] || "")}">${esc(r[k] || "")}</td>`).join("") + '<td><button title="Guarda il PDF di questa riga">Vedi</button></td></tr>').join("");
    testa.querySelector("input").onchange = e => { tolte = e.target.checked ? new Set() : new Set(righe.keys()); conta(); };
    conta();
  }
  function conta() {
    const n = attive().length;
    for (const tr of dlg.querySelectorAll("tbody tr")) { const si = !tolte.has(+tr.dataset.i); tr.querySelector("input").checked = si; tr.classList.toggle("no", !si); }
    const tutte = dlg.querySelector("thead input"); if (tutte) { tutte.checked = n === righe.length; tutte.indeterminate = n > 0 && n < righe.length; }
    $("e_conto").textContent = `${n} di ${righe.length}`;
    const unico = dlg.querySelector("[name=e_uscita]:checked").value === "unico";
    $("e_crea").textContent = unico ? `Crea il PDF con ${n === 1 ? "una copia" : n + " copie"}` : n === 1 ? "Crea 1 PDF" : `Crea ${n} PDF`;
    $("e_crea").disabled = $("e_prova").disabled = lavoro || !n;
    $("e_conNomi").hidden = $("e_conAltri").hidden = unico;
    testata();
    $("e_conDove").hidden = dlg.querySelector("[name=e_uscita]:checked").value !== "cartella";
  }
  dlg.querySelector("tbody").onclick = e => {
    const tr = e.target.closest("tr"); if (!tr) return; const i = +tr.dataset.i;
    if (e.target.tagName === "BUTTON") return prova(i);
    tolte.has(i) ? tolte.delete(i) : tolte.add(i); conta();
  };

  function mettiCampo(nome, m) {                   // un campo largo e centrato, pronto da trascinare
    const P = doc.pagine[paginaAttuale] || doc.pagine[0], n = doc.pagine.indexOf(P), l = P.w * .6, h = 34;
    let y = P.h * .42; while (campi.some(c => c.pagina === n && Math.abs(c.rect[1] - y) < 8) && y < P.h - 2 * h) y += h + 6;
    salvaStato();
    const c = { xref: null, uid: prossimo++, pagina: n, rect: [(P.w - l) / 2, y, (P.w + l) / 2, y + h], tipo: "testo", nome: campi.some(c => c.nome === nome) ? nomeLibero(nome) : nome,
      font: "helv", grassetto: false, corsivo: false, dim: 20, colore: "#000000", allinea: 1, formato: "libero", maxlen: 0, obbligatorio: false };
    preparaTipo(c, "testo", null); inserisci(c); scelte.set(chiave(c), m);
    scelti.clear(); scelti.add(c.uid); dlg.close(); impostaModo(null); aggiorna(); pannelloVisibile(innerWidth > 800);
    $("esito").innerHTML = `<div class="ok">✅ Ho messo il campo <b>${esc(c.nome)}</b>: trascinalo al suo posto, poi premi <b>${esc(scritta.textContent)}</b>.</div>`;
  }

  function corpo(quali, uscita) {
    const abbina = {}, gruppi = {};
    for (const c of destinazioni()) { const m = modello(c); if (m.trim()) c.tipo === "radio" ? gruppi[c.gruppo] = m : abbina[c.uid] = m; }
    return JSON.stringify({ ...JSON.parse(corpoPDF()), abbina, gruppi, colonne, righe: quali.map(i => righe[i]), uscita, dove: $("e_dove").value, nomi: $("e_nomi").value, carattere: $("e_font").value, compilabile: $("e_altri").checked });
  }
  async function chiedi(quali, uscita) {
    const r = await fetch("/moduli/elenco/crea", { method: "POST", headers: { "Content-Type": "application/json", "X-Anonimizzatore": "1" }, body: corpo(quali, uscita) });
    if ((r.headers.get("Content-Type") || "").startsWith("application/json")) { const j = await r.json(); if (j.errore) throw new Error(j.errore); return { info: j }; }
    if (!r.ok) throw new Error("Creazione non riuscita. Riprova.");
    return { blob: await r.blob(), nome: decodeURIComponent(r.headers.get("X-Nome-File")), info: JSON.parse(decodeURIComponent(r.headers.get("X-Info"))) };
  }
  async function lavora(testo, fn) {
    if (lavoro) return; lavoro = true; conta(); stato(testo);
    try { await fn(); } catch (e) { stato(e instanceof TypeError ? "Programma non raggiungibile: riavvialo con AVVIA.bat e riprova, l'elenco resta qui." : e.message, "guaio"); }
    finally { lavoro = false; conta(); }
  }
  const elencoNomi = (v, n) => v.slice(0, 4).join(", ") + (n > 4 ? ` e altri ${n - 4}` : "");
  const prova = i => lavora("⏳ Preparo l'anteprima…", async () => {
    const { blob, info } = await chiedi([i], "prova");
    urlProva = URL.createObjectURL(blob); $("linkProva").href = urlProva;
    $("pdfProva").querySelector("iframe").src = urlProva; $("pdfProva").showModal();
    stato(info.ridotti.length ? "Il testo era lungo: l'ho rimpicciolito per farlo stare nel campo." : "");
  });
  $("e_prova").onclick = () => prova(attive()[0]);
  $("e_crea").onclick = () => {
    const quali = attive(), uscita = dlg.querySelector("[name=e_uscita]:checked").value;
    lavora(`⏳ Preparo ${quali.length === 1 ? "il PDF" : quali.length + " PDF"}…` + (quali.length > 60 ? " Può volerci qualche decina di secondi." : ""), async () => {
      const { blob, nome, info } = await chiedi(quali, uscita);
      if (blob) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = nome; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); }
      const note = [];
      if (info.n_ridotti) note.push("testo rimpicciolito per " + elencoNomi(info.ridotti, info.n_ridotti));
      if (info.n_vuoti) note.push("manca un dato per " + elencoNomi(info.vuoti, info.n_vuoti));
      const quanti = info.quanti === 1 ? "1 documento" : info.quanti + " documenti";
      stato((blob ? `✅ «${nome}» è nella cartella Download: ${quanti}.` : `✅ ${info.quanti === 1 ? "1 PDF" : info.quanti + " PDF"} in ${$("e_dove").selectedOptions[0].text}, cartella «${info.nome}».`) + (note.length ? " ⚠ " + note.join("; ") + "." : ""), "bene");
      if (blob) return;
      const b = document.createElement("button"); b.id = "e_apri"; b.textContent = "📂 Apri la cartella"; b.title = info.cartella; b.style.marginLeft = "8px";
      b.onclick = async () => {
        try { const j = await (await fetch("/moduli/elenco/apri", { method: "POST", headers: { "Content-Type": "application/json", "X-Anonimizzatore": "1" }, body: "{}" })).json(); if (j.errore) stato(j.errore, "guaio"); }
        catch { stato("Programma non raggiungibile: riavvialo con AVVIA.bat.", "guaio"); }
      };
      $("e_stato").append(b);
    });
  };
  $("e_carica").onclick = () => $("e_file").click();
  $("e_file").onchange = async e => {
    const f = e.target.files[0]; e.target.value = ""; if (!f) return;
    await lavora("⏳ Leggo l'elenco…", async () => {
      const r = await (await fetch("/moduli/elenco/leggi", { method: "POST", headers: { "Content-Type": "application/octet-stream", "X-Nome": encodeURIComponent(f.name) }, body: f })).json();
      if (r.errore) throw new Error(r.errore);
      elenco = r;
      famiglie = r.caratteri;
      usaFoglio(0);
    });
  };
  $("e_foglio").onchange = e => usaFoglio(+e.target.value);
  $("e_titoli").onchange = e => usaTitoli(+e.target.value);
  $("e_nomi").oninput = () => { miei = !!$("e_nomi").value.trim(); };
  for (const r of dlg.querySelectorAll("[name=e_uscita]")) r.onchange = conta;
  try { $("e_dove").value = localStorage.getItem("elencoDove") || "download"; } catch { /* resta Download */ }
  if (!$("e_dove").value) $("e_dove").value = "download";
  $("e_dove").onchange = () => { try { localStorage.setItem("elencoDove", $("e_dove").value); } catch { /* pazienza */ } };
  $("e_chiudi").onclick = () => dlg.close();
  const apri = () => {
    impostaModo(null);
    if (perDoc !== doc.id) { perDoc = doc.id; scelte.clear(); liberi.clear(); miei = false; }    // stesso elenco, altro PDF
    stato(""); disegna(); if (!elenco) conta(); dlg.showModal();
  };
  $("btnElenco").onclick = apri;

  // Con un elenco collegato il pulsante verde crea i PDF compilati; la freccetta accanto lascia salvare il modulo vuoto.
  const crea = $("crea"), soloModulo = crea.onclick, scritta = crea.querySelector(".et"), primaScritta = scritta.textContent, primoTitolo = crea.title;
  const freccia = document.createElement("button"), menu = document.createElement("div"), conto = document.createElement("b");
  freccia.id = "creaAltro"; freccia.type = "button"; freccia.title = "Altri modi di creare il PDF"; freccia.setAttribute("aria-label", freccia.title); freccia.setAttribute("aria-haspopup", "menu");
  freccia.innerHTML = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
  menu.id = "menuCrea"; menu.popover = "auto"; menu.setAttribute("role", "menu");
  menu.innerHTML = `<button role="menuitem" id="e_compilati"><svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="3" width="12" height="14" rx="1.5"/><path d="M4 7v13a1 1 0 0 0 1 1h11M11 8h6M11 12h6"/></svg><span><b></b><small>Compilati con i dati dell'elenco</small></span></button>
    <button role="menuitem" id="e_vuoto"><svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3H7a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V7zM14 3v4h4"/></svg><span><b>Solo il modulo vuoto</b><small>Con i campi da compilare a mano</small></span></button>`;
  document.body.append(menu);
  conto.className = "conto"; conto.hidden = true; $("btnElenco").append(conto);
  const quanti = () => elenco && doc && perDoc === doc.id && destinazioni().some(c => modello(c).trim()) ? attive().length : 0;
  function testata() {
    const n = quanti(), testo = n === 1 ? "Crea 1 PDF" : `Crea ${n} PDF`;
    scritta.textContent = n ? testo : primaScritta;
    crea.title = n ? testo + " dall'elenco" : primoTitolo; crea.setAttribute("aria-label", crea.title);
    crea.classList.toggle("doppio", !!n); freccia.hidden = !n; conto.hidden = !n; conto.textContent = n;
    $("btnElenco").classList.toggle("collegato", !!n);
    menu.querySelector("#e_compilati b").textContent = n === 1 ? "1 PDF dall'elenco" : `${n} PDF, uno per ogni riga`;
    if (crea.nextSibling !== freccia) crea.after(freccia);
  }
  crea.onclick = () => quanti() ? apri() : soloModulo();
  freccia.onclick = () => {
    if (menu.matches(":popover-open")) return menu.hidePopover();
    menu.showPopover(); const r = freccia.getBoundingClientRect();
    menu.style.top = r.bottom + 6 + "px"; menu.style.left = Math.max(8, r.right - menu.offsetWidth) + "px"; menu.querySelector("button").focus();
  };
  menu.addEventListener("keydown", e => {
    const v = [...menu.querySelectorAll("button")], i = v.indexOf(document.activeElement);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); v[(i + (e.key === "ArrowDown" ? 1 : -1) + v.length) % v.length].focus(); }
    if (e.key !== "Tab") e.stopPropagation();
  });
  $("e_compilati").onclick = () => { menu.hidePopover(); apri(); };
  $("e_vuoto").onclick = () => { menu.hidePopover(); soloModulo(); };
  const aggiornaPrima = aggiorna;                  // ogni cambio ai campi puo' togliere o mettere il legame con l'elenco
  aggiorna = function (...v) { const r = aggiornaPrima(...v); testata(); return r; };
  testata();
})();
