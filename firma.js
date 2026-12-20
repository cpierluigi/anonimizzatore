// Firma disegnata col mouse, col dito o con la penna, nella finestra «Firma» di Modifica e Moduli.
window.firmaAMano = pronta => {                                    // pronta({src, w, h}): PNG trasparente, ritagliato intorno al tratto
  "use strict";
  const $ = id => document.getElementById(id), K = 2, L = 520, H = 190;
  const apri = document.createElement("button");
  apri.type = "button"; apri.id = "disegnaFirma"; apri.textContent = "Disegna la firma…"; apri.setAttribute("aria-expanded", "false");
  $("caricaFirma").before(apri, " ");
  const box = document.createElement("div"); box.id = "aMano"; box.hidden = true;
  box.innerHTML = `<canvas width="${L * K}" height="${H * K}" aria-label="Riquadro dove firmare"></canvas>
    <div class="scelte"><label>Colore <input type="color" id="am_colore" value="#1a2f7a"></label><button type="button" id="am_indietro">Annulla tratto</button><button type="button" id="am_pulisci">Ricomincia</button><button type="button" id="am_usa">Usa questa firma</button></div>`;
  apri.parentElement.after(box);
  const tela = box.querySelector("canvas"), g = tela.getContext("2d");
  let tratti = [], ora = null;
  function ridisegna() {
    g.clearRect(0, 0, tela.width, tela.height); g.lineCap = g.lineJoin = "round"; g.lineWidth = 3 * K; g.strokeStyle = $("am_colore").value;
    for (const t of tratti) {
      g.beginPath(); g.moveTo(...t[0]);
      for (let i = 1; i < t.length - 1; i++) g.quadraticCurveTo(...t[i], (t[i][0] + t[i + 1][0]) / 2, (t[i][1] + t[i + 1][1]) / 2);
      const f = t.at(-1); g.lineTo(f[0] + .01, f[1]); g.stroke();
    }
    $("am_usa").disabled = $("am_pulisci").disabled = $("am_indietro").disabled = !tratti.length;
  }
  const punto = e => { const r = tela.getBoundingClientRect(); return [(e.clientX - r.left) * tela.width / r.width, (e.clientY - r.top) * tela.height / r.height]; };
  tela.onpointerdown = e => { if (e.button || ora) return; e.preventDefault(); tela.setPointerCapture(e.pointerId); ora = [punto(e)]; tratti.push(ora); ridisegna(); };
  tela.onpointermove = e => { if (!ora) return; const v = e.getCoalescedEvents?.() || []; for (const p of v.length ? v : [e]) ora.push(punto(p)); ridisegna(); };
  tela.onpointerup = tela.onpointercancel = () => { ora = null; };
  $("am_colore").oninput = ridisegna;
  $("am_indietro").onclick = () => { tratti.pop(); ridisegna(); };
  $("am_pulisci").onclick = () => { tratti = []; ridisegna(); };
  $("am_usa").onclick = () => {
    const xs = tratti.flat().map(v => v[0]), ys = tratti.flat().map(v => v[1]), m = 3 * K, min = v => v.reduce((a, b) => Math.min(a, b)), max = v => v.reduce((a, b) => Math.max(a, b));
    const x = Math.max(0, Math.floor(min(xs) - m)), y = Math.max(0, Math.floor(min(ys) - m));
    const w = Math.max(1, Math.min(tela.width, Math.ceil(max(xs) + m)) - x), h = Math.max(1, Math.min(tela.height, Math.ceil(max(ys) + m)) - y);
    const t = document.createElement("canvas"); t.width = w; t.height = h; t.getContext("2d").drawImage(tela, x, y, w, h, 0, 0, w, h);
    pronta({ src: t.toDataURL("image/png"), w, h });
  };
  function mostra(si) { box.hidden = !si; apri.setAttribute("aria-expanded", String(si)); if (si) ridisegna(); }
  apri.onclick = () => mostra(box.hidden);
  $("dlgFirma").addEventListener("close", () => { tratti = []; ora = null; mostra(false); });
  ridisegna();
};
