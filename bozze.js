// Salvataggio automatico di «Modifica» e «Moduli» (lato server: bozze.py).
// La pagina prepara window.lavoroBozza = {tipo, id, nome, file, modificato, stato, immagini, ripristina}.
(() => {
  "use strict";
  const L = window.lavoroBozza, $ = id => document.getElementById(id);
  let mia = null, ultima = "", occupato = false, attivo = true, presa = null;
  const vero = window.fetch.bind(window);

  // Il server tiene il PDF per un'ora, e lo perde se il programma viene riavviato: la scheda glielo ridà da sola.
  let rimettendo = null;
  function rimetti() {
    const f = L.file(), id = L.id();
    if (!f || !id) return Promise.resolve(false);
    rimettendo ??= vero("/" + L.tipo + "/carica", { method: "POST", body: f,
      headers: { "Content-Type": "application/octet-stream", "X-Nome": encodeURIComponent(L.nome()), "X-Id": id } })
      .then(r => r.json()).then(r => r.id === id).catch(() => false).finally(() => { rimettendo = null; });
    return rimettendo;
  }
  window.fetch = async (url, opzioni) => {
    const r = await vero(url, opzioni);
    return r.headers.has("X-Scaduto") && await rimetti() ? vero(url, opzioni) : r;
  };
  async function posta(url, corpo) {
    const r = await (await window.fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Anonimizzatore": "1" }, body: JSON.stringify(corpo) })).json();
    if (r.errore) throw new Error(r.errore);
    return r;
  }

  const stile = document.createElement("style");
  stile.textContent = `
    #bozze:not(:empty){margin:14px 0;padding:14px 16px;border:1px solid #e6cf85;border-radius:12px;background:#fffaea}
    #bozze h2{margin:0 0 8px;font-size:1.02rem;color:#202040}
    #bozze .bozza{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;padding:8px 0;border-top:1px solid #f0e3b8}
    #bozze .bozza span{flex:1 1 220px;min-width:0;overflow-wrap:anywhere}
    #bozze small{color:#59607a}
    #bozze button{border:1px solid #d5d9e8;border-radius:8px;padding:7px 13px;background:#fff;color:#25264a;font:600 .9rem "Segoe UI",sans-serif;cursor:pointer}
    #bozze .riprendi{background:#007d74;border-color:#007d74;color:#fff}
    #bozze button:disabled{opacity:.55;cursor:progress}
    #autosalva{display:block;margin-top:12px;font-size:.86rem;color:#59607a;cursor:pointer}
    #copiaAuto{flex:none;font-size:.78rem;color:#59607a;white-space:nowrap}
    #copiaAuto.guasto{color:#a12716}
    @media(max-width:700px){#copiaAuto:not(.guasto){display:none}}`;
  document.head.append(stile);
  const riquadro = document.createElement("div");
  riquadro.id = "bozze";
  $("zona").before(riquadro);
  const scelta = document.createElement("label");
  scelta.id = "autosalva";
  scelta.innerHTML = '<input type="checkbox"> <b>Salvataggio automatico</b> · tiene su questo PC una copia cifrata del lavoro non ancora salvato. Sparisce quando salvi il PDF o dopo 7 giorni.';
  $("zona").after(scelta);
  const spunta = scelta.querySelector("input"), segno = document.createElement("span");
  segno.id = "copiaAuto";
  $("altro-pdf").before(segno);
  const ora = s => new Date(s * 1000).toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" });
  function mostra(testo, guasto) {
    segno.textContent = testo;
    segno.title = guasto ? "Salva il PDF per non perdere il lavoro" : testo ? "Se chiudi per sbaglio, riapri questa pagina: il lavoro si può riprendere" : "";
    segno.classList.toggle("guasto", !!guasto);
  }

  // Una bozza aperta in una scheda non si propone nelle altre: il blocco si libera da solo quando la scheda si chiude.
  function prendi(id) {
    if (presa?.id === id) return Promise.resolve(true);
    presa?.libera?.();
    const mio = presa = { id };
    if (!id || !navigator.locks) return Promise.resolve(true);
    return new Promise(fatto => navigator.locks.request("bozza-" + id, { ifAvailable: true }, b => {
      if (!b) { if (presa === mio) presa = null; return fatto(false); }
      fatto(true);
      if (presa === mio) return new Promise(r => { mio.libera = r; });
    }));
  }

  async function giro() {
    if (occupato) return;
    occupato = true;
    try {
      const id = L.id();
      if (id) await prendi(id);
      if (mia && mia !== id) { const v = mia; mia = null; ultima = ""; mostra(""); await posta("/bozze/elimina", { id: v }); }
      if (!id) return await elenca();              // pagina iniziale: un'altra scheda puo' essersi appena chiusa
      if (!attivo) return;
      if (!L.modificato()) {
        if (mia) { await posta("/bozze/elimina", { id: mia }); mia = null; ultima = ""; }
        return mostra("");
      }
      const stato = L.stato(), s = JSON.stringify(stato);
      if (s === ultima) return;
      const r = await posta("/bozze/salva", { tipo: L.tipo, id, nome: L.nome(), stato, immagini: L.immagini() });
      if (!r.attivo) { attivo = false; return mostra(""); }
      mia = id; ultima = s;
      mostra("Copia automatica " + ora(r.quando));
    } catch { if (L.id() && L.modificato()) mostra("⚠ Copia automatica non riuscita", true); }
    finally { occupato = false; }
  }
  setInterval(giro, 3000);
  document.addEventListener("visibilitychange", giro);

  async function riprendi(b, bottoni) {
    for (const x of bottoni) x.disabled = true;
    try {
      if (!await prendi(b.id)) throw new Error("Questo lavoro è già aperto in un'altra scheda.");
      const [r, f] = await Promise.all([posta("/bozze/apri", { id: b.id }),
        vero("/bozze/pdf", { method: "POST", headers: { "Content-Type": "application/json", "X-Anonimizzatore": "1" }, body: JSON.stringify({ id: b.id }) })]);
      if (!f.headers.get("Content-Type")?.includes("pdf")) throw new Error("Il PDF di questa copia non si può leggere.");
      occupato = true;                             // niente salvataggi a meta' del ripristino
      try { await L.ripristina(r, new File([await f.blob()], b.nome, { type: "application/pdf" })); mia = b.id; ultima = ""; }
      finally { occupato = false; }
    } catch (e) {
      if (!L.id()) prendi(null);
      for (const x of bottoni) x.disabled = false;
      alert("Non sono riuscito a riprendere il lavoro. " + e.message);
    }
  }
  let mostrate = null;
  async function elenca() {
    let r;
    try { r = await (await vero("/bozze?tipo=" + L.tipo)).json(); } catch { return; }
    if (L.id()) return;
    attivo = spunta.checked = r.attivo;
    const aperte = new Set(((await navigator.locks?.query())?.held || []).map(l => l.name));
    const lista = r.bozze.filter(b => b.id === presa?.id || !aperte.has("bozza-" + b.id));
    const uguali = JSON.stringify(lista) === mostrate;
    mostrate = JSON.stringify(lista);
    if (uguali) return;                            // niente pulsanti che cambiano sotto il mouse
    riquadro.replaceChildren();
    if (!lista.length) return;
    const t = document.createElement("h2");
    t.textContent = lista.length === 1 ? "Hai un lavoro non salvato" : "Hai " + lista.length + " lavori non salvati";
    riquadro.append(t);
    for (const b of lista) {
      const riga = document.createElement("div"), testo = document.createElement("span"), nome = document.createElement("b"), quando = document.createElement("small");
      riga.className = "bozza"; nome.textContent = b.nome;
      quando.textContent = " · " + new Date(b.quando * 1000).toLocaleString("it-IT", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
      testo.append(nome, quando);
      const si = document.createElement("button"), no = document.createElement("button");
      si.className = "riprendi"; si.textContent = "Riprendi"; no.textContent = "Elimina";
      si.onclick = () => riprendi(b, [si, no]);
      no.onclick = async () => {
        if (!confirm("Elimino la copia di «" + b.nome + "»? Le modifiche non salvate non si potranno più recuperare.")) return;
        try { await posta("/bozze/elimina", { id: b.id }); } catch (e) { alert(e.message); }
        elenca();
      };
      riga.append(testo, si, no); riquadro.append(riga);
    }
  }
  spunta.onchange = async () => {
    const si = spunta.checked;
    if (!si && !confirm("Spengo il salvataggio automatico? Le copie dei lavori non salvati vengono cancellate.")) { spunta.checked = true; return; }
    try { attivo = (await posta("/bozze/attivo", { attivo: si })).attivo; mia = null; ultima = ""; } catch (e) { alert(e.message); }
    elenca();
  };
  elenca();
  window.bozzeProva = { async giro() {             // per i test automatici
    while (occupato) await new Promise(r => setTimeout(r, 50));
    await giro();
  } };
})();
