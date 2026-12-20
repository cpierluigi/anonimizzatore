// Passaggio di una copia PDF tra due schede della stessa applicazione locale.
// Il file non passa tramite URL, appunti o archivi persistenti del browser.
(() => {
  "use strict";
  const percorso = p => p === "/unisci" ? "/pagine" : p;
  const qui = percorso(location.pathname);
  const nomi = new Map(Object.entries({
    "/":"Anonimizza", "/modifica":"Modifica", "/moduli":"Moduli",
    "/pagine":"Pagine", "/comprimi":"Comprimi", "/pulisci":"Dati nascosti", "/sblocca":"Sblocca", "/immagini":"Immagini"
  }));
  const risultati = new Map(), attese = new Map();
  const id = s => document.getElementById(s);
  function elemento(tag, testo) {
    const e = document.createElement(tag);
    if (testo) e.textContent = testo;
    return e;
  }
  window.passaggioPDF = {
    reset(){ risultati.clear(); },
    risultato(blob,nome,chiave="ultimo",selezione=null){
      if (!/\.pdf$/i.test(nome)) return;
      risultati.set(chiave, {file:new File([blob],nome,{type:"application/pdf"}),selezione});
    },
    ritira(scheda) {
      const r = attese.get(scheda);
      if (!r || scheda.location.origin !== location.origin ||
          percorso(scheda.location.pathname) !== r.destinazione) return null;
      clearTimeout(r.timer);
      attese.delete(scheda);
      return r.file;
    }
  };

  const stile = elemento("style");
  stile.textContent = [
    "#passaPDF{box-sizing:border-box;width:min(460px,94vw);padding:24px;border:0;border-radius:16px;color:#202040;background:white;box-shadow:0 12px 64px #12123355;font:15px/1.45 'Segoe UI',sans-serif}",
    "#passaPDF::backdrop{background:#12123370}",
    "#passaPDF h2{color:#202040;font-size:21px;margin:0 0 10px}",
    "#passaPDF p{margin:8px 0 15px;overflow-wrap:anywhere}",
    "#passaPDF button,#passaPDF select,#riceviPDF button{display:block;width:100%;margin:7px 0 0;border:1px solid #d5d9e8;border-radius:9px;padding:10px;color:#25264a;background:#f5f6fb;cursor:pointer;font:600 14px 'Segoe UI',sans-serif;white-space:normal}",
    "#passaPDF .principale,#riceviPDF button{background:#ffd460;border-color:#ffd460}",
    "#passaPDF button:hover,#riceviPDF button:hover{filter:brightness(.95)}",
    "#passaPDF button:disabled{opacity:.55;cursor:progress}",
    "#passaPDF [role=alert]{color:#a12716}",
    "#riceviPDF{max-width:640px;margin:12px auto;padding:12px;background:#fff7d9;color:#262547;border-radius:10px;overflow-wrap:anywhere}"
  ].join("\n");
  document.head.append(stile);

  async function crea(url, corpo) {
    const r = await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:corpo});
    if (r.headers.get("Content-Type")?.includes("application/json"))
      throw new Error((await r.json()).errore || "Non è stato possibile creare il PDF.");
    if (!r.ok || !r.headers.get("Content-Type")?.includes("application/pdf"))
      throw new Error("Il risultato non è un PDF.");
    return r.blob();
  }

  function sorgenti() {
    if (qui === "/modifica" && doc) return [{
      nome:doc.nome, prepara:async()=>{
        if (salvataggio) throw new Error("Attendi la fine del salvataggio.");
        return (await creaPDF()).blob;
      }
    }];
    if (qui === "/moduli" && doc) return [{
      nome:doc.nome, prepara:()=>crea("/moduli/crea",corpoPDF())
    }];
    if (qui === "/pagine" && pagine.length) {
      const nome = (id("nome-uscita").value.trim() || "pagine").replace(/\.pdf$/i,"")+".pdf";
      return [{nome,prepara:()=>crea("/unisci/crea",JSON.stringify({sequenza:pagine,nome,dividi:false}))}];
    }
    return Array.from(risultati.values())
      .filter(r=>!r.selezione || r.selezione===richiesta())
      .map(({file})=>({nome:file.name, prepara:()=>file}));
  }

  function scegli(destinazione, disponibili) {
    const d = elemento("dialog");
    d.id = "passaPDF";
    const titolo = elemento("h2","Continua in "+nomi.get(destinazione));
    titolo.id="titoloPassa";
    d.setAttribute("aria-labelledby",titolo.id);
    d.append(titolo);
    const elenco = elemento("select");
    elenco.setAttribute("aria-label","PDF da trasferire");
    disponibili.forEach((f,i)=>elenco.add(new Option((i+1)+". "+f.nome,i)));
    if (disponibili.length>1) d.append(elenco);
    else if (disponibili.length) d.append(elemento("strong",disponibili[0].nome));
    const nota = qui==="/moduli" ? "Passano i campi e i valori iniziali. Le risposte di prova restano qui." :
      qui==="/pagine" ? "Passa un unico PDF con le pagine nell’ordine attuale. Controlla i campi e le formule dopo il riordino." :
      qui==="/" ? "Passa l’ultimo PDF anonimizzato creato. Se hai cambiato le selezioni, ricrealo e verifica il rapporto prima di proseguire." :
      qui==="/pulisci" ? "Puoi scegliere fra le copie prodotte e i PDF risultati già puliti. Verifica gli avvisi di pulizia." :
      qui==="/sblocca" ? "Passa la copia senza password." :
      qui==="/immagini" || qui==="/comprimi" ? "Passa l’ultimo PDF ricevuto o prodotto. Le immagini e gli archivi ZIP restano esclusi." :
      "Passano le modifiche attuali. La cronologia di Annulla resta qui.";
    if (disponibili.length) {
      d.append(elemento("p",nota),elemento("p","Si aprirà una copia temporanea in una nuova scheda. Le due versioni sono indipendenti. Scarica quella definitiva prima di chiudere."));
    } else {
      d.append(elemento("p",qui==="/" ? "Crea prima il PDF anonimizzato e verifica il rapporto. Il PDF originale non viene trasferito." :
        "Completa prima la pulizia del PDF. La scheda con il documento rimane aperta."));
    }
    const errore = elemento("div");
    errore.setAttribute("role","alert");
    const continua = elemento("button","Continua con il PDF");
    continua.className="principale";
    const vuota = elemento("button","Apri senza documento");
    const annulla = elemento("button","Annulla");
    d.append(errore);
    if (disponibili.length) d.append(continua);
    d.append(vuota,annulla);
    document.body.append(d);
    d.onclose=()=>d.remove();
    annulla.onclick=()=>d.close();
    vuota.onclick=()=>{
      if (window.open(destinazione,"_blank")) d.close();
      else errore.textContent="Consenti l’apertura di nuove schede per Anonimizzatore.";
    };
    continua.onclick=async()=>{
      const f=disponibili[Number(elenco.value)];
      const scheda=window.open("about:blank","_blank");
      if (!scheda) { errore.textContent="Consenti l’apertura di nuove schede per Anonimizzatore."; return; }
      scheda.document.title="Preparo il PDF";
      scheda.document.body.textContent="Preparo il PDF per "+nomi.get(destinazione)+"…";
      d.oncancel=e=>e.preventDefault();
      for (const e of d.querySelectorAll("button,select")) e.disabled=true;
      try {
        const blob=await f.prepara();
        if (!blob.size) throw new Error("PDF vuoto.");
        if (scheda.closed || scheda.location.href!=="about:blank") throw new Error("Passaggio annullato.");
        const file=new File([blob],f.nome,{type:"application/pdf"});
        const timer=setTimeout(()=>attese.delete(scheda),60000);
        attese.set(scheda,{file,destinazione,timer});
        scheda.location.replace(destinazione+"#continua-pdf");
        d.close();
      } catch(e) {
        attese.delete(scheda);
        try { if (!scheda.closed && scheda.location.href==="about:blank") scheda.close(); } catch {}
        errore.textContent=e instanceof TypeError ? "Passaggio interrotto. Verifica che il programma sia aperto." : e.message;
        d.oncancel=null;
        for (const b of d.querySelectorAll("button,select")) b.disabled=false;
      }
    };
    d.showModal();
  }

  document.addEventListener("click",e=>{
    const a=e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button!==0 ||
        a.origin!==location.origin || (!a.closest("nav") && a.getAttribute("href")!=="/moduli")) return;
    const dest=percorso(a.pathname);
    if (!nomi.has(dest) && dest!=="/aggiornamenti") return;
    const lista=sorgenti();
    if (!lista.length && !(qui==="/" && lavoro && tipoFile==="pdf") &&
        !(qui==="/pulisci" && id("risultati").childElementCount)) return;
    e.preventDefault();
    if (dest==="/aggiornamenti") {
      window.open(dest,"_blank","noopener");
      return;
    }
    if (dest!==qui && !id("passaPDF")) scegli(dest,lista);
  });

  function ricevi() {
    let file;
    try { file=window.opener?.passaggioPDF?.ritira(window); } catch {}
    window.opener=null;
    history.replaceState(null,"",location.pathname);
    if (!file) {
      alert("Copia temporanea non disponibile. Torna alla scheda di partenza e riprova.");
      return;
    }
    if (qui==="/modifica" || qui==="/moduli") return carica(file);
    if (qui==="/pagine") return carica([file]);
    if (qui==="/pulisci" || qui==="/sblocca") return analizza(file);
    if (qui==="/" && pronto) return carica(file);
    if (qui==="/comprimi" || qui==="/immagini")
      window.passaggioPDF.risultato(file,file.name);
    // Compressione e conversione scaricano subito un file. Lascia scegliere le impostazioni.
    const box=elemento("div","Copia temporanea · "+file.name);
    box.id="riceviPDF";
    const usa=elemento("button",qui==="/"?"Analizza quando il modello è pronto":qui==="/comprimi"?"Comprimi questo PDF":"Converti questo PDF in immagini");
    box.append(usa);
    const zona=id(qui==="/immagini"?"zona-pdf":"zona");
    zona.before(box);
    box.scrollIntoView({block:"center"});
    usa.onclick=async()=>{
      if (qui==="/" && !pronto) {usa.textContent="Modello non ancora pronto. Riprova tra poco.";return;}
      usa.disabled=true;
      try {
        if (qui==="/") {await carica(file);box.remove();}
        else if (qui==="/comprimi") await comprimi(file);
        else await convertiElencoPDF([file]);
      } finally {usa.disabled=false;}
    };
  }
  if (location.hash==="#continua-pdf") ricevi();
})();
