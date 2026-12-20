// PDF con password: ogni strumento li apre chiedendola (lato server: sblocca.py).
// Il server risponde con X-Serve-Password; qui si chiede la password, si ottiene il PDF aperto e si rifa' la richiesta con quello.
(() => {
  "use strict";
  const vero = window.fetch.bind(window), aperti = new WeakMap();
  let ultima = "", coda = Promise.resolve(), dlg = null;        // la password resta solo in questa pagina
  async function prova(file, nome, password) {
    const r = await vero("/sblocca", { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream",
      "X-Anonimizzatore": "1", "X-Nome": encodeURIComponent(nome), "X-Password": encodeURIComponent(password) } });
    if (!(r.headers.get("Content-Type") || "").includes("application/pdf")) throw new Error((await r.json()).errore || "Non riesco ad aprirlo.");
    return new File([await r.blob()], nome, { type: "application/pdf" });
  }
  function finestra() {
    dlg = document.createElement("dialog"); dlg.id = "dlgPassword"; dlg.setAttribute("aria-labelledby", "pw_titolo");
    dlg.innerHTML = `<form><span class="pw_segno"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3"/></svg></span>
      <h2 id="pw_titolo">Questo PDF ha una password</h2><p id="pw_nome"></p>
      <label for="pw_campo">Password</label>
      <div class="pw_riga"><input type="password" id="pw_campo" autocomplete="off" spellcheck="false" autocapitalize="off"><button type="button" id="pw_vedi" aria-pressed="false">Mostra</button></div>
      <p id="pw_errore" role="alert"></p>
      <p class="pw_nota">La password non viene salvata. Le copie che fai da qui non l'avranno più. L'originale resta com'è.</p>
      <div class="pw_fine"><button type="button" id="pw_no">Annulla</button><button type="submit" class="primario" id="pw_si">Apri</button></div></form>`;
    document.body.append(dlg);
  }
  function chiedi(file, nome) {
    if (!dlg) finestra();
    const $ = x => dlg.querySelector("#pw_" + x), campo = $("campo");
    const visibile = si => { campo.type = si ? "text" : "password"; $("vedi").textContent = si ? "Nascondi" : "Mostra"; $("vedi").setAttribute("aria-pressed", String(si)); };
    $("nome").textContent = nome; $("errore").textContent = ""; campo.value = ""; visibile(false);
    return new Promise(fatto => {
      let esito = null, occupato = false;
      const blocca = si => { occupato = si; for (const b of dlg.querySelectorAll("button")) b.disabled = si; };
      dlg.addEventListener("close", () => { campo.value = ""; fatto(esito); }, { once: true });
      dlg.oncancel = e => { if (occupato) e.preventDefault(); };
      dlg.onkeydown = e => e.stopPropagation();                   // niente scorciatoie della pagina mentre si scrive
      $("no").onclick = () => dlg.close();
      $("vedi").onclick = () => { visibile(campo.type === "password"); campo.focus(); };
      dlg.querySelector("form").onsubmit = async e => {
        e.preventDefault();
        if (occupato) return;
        blocca(true); $("errore").textContent = "";
        try { esito = await prova(file, nome, campo.value); ultima = campo.value; }
        catch (x) { $("errore").textContent = x instanceof TypeError ? "Il programma non risponde: è ancora aperto?" : x.message; }
        blocca(false);
        if (esito) dlg.close(); else campo.select();
      };
      dlg.showModal(); campo.focus();
    });
  }
  function sblocca(file, nome) {                                  // uno alla volta: con tanti file le domande non si accavallano
    const fatto = coda.then(async () => {
      if (ultima) try { return await prova(file, nome, ultima); } catch {}      // piu' PDF con la stessa password: si chiede una volta
      return chiedi(file, nome);
    });
    coda = fatto.catch(() => {});
    return fatto;
  }
  const inBase64 = f => new Promise((ok, ko) => { const l = new FileReader(); l.onload = () => ok(l.result.split(",")[1]); l.onerror = ko; l.readAsDataURL(f); });
  window.passwordPDF = { aperto: f => aperti.get(f) || f, aveva: f => aperti.has(f) };
  window.fetch = async (url, o) => {
    let f = o?.body instanceof Blob ? o.body : null;
    if (f && aperti.has(f)) o = { ...o, body: aperti.get(f) };
    const r = await vero(url, o);
    if (!r.headers.has("X-Serve-Password")) return r;
    let nome = decodeURIComponent(o.headers?.["X-Nome"] || "documento.pdf"), json = null;
    if (!f) {                                                     // Anonimizza manda il file dentro un JSON
      json = JSON.parse(o.body); nome = json.nome;
      f = await (await vero("data:application/pdf;base64," + json.dati)).blob();
    }
    const libero = await sblocca(f, nome);
    if (!libero) return r;                                        // annullato: la pagina mostra che serve la password
    if (json) return vero(url, { ...o, body: JSON.stringify({ ...json, dati: await inBase64(libero) }) });
    aperti.set(f, libero);
    return vero(url, { ...o, body: libero });
  };
})();
