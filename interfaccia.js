(()=>{
const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)];
const icon=(d,size=18)=>'<svg width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+d+'"/></svg>';
const lock=icon('M7 10V7a5 5 0 0 1 10 0v3 M5 10h14v11H5z M12 14v3',16);
const arrow=icon('M4 12h16m-6-6 6 6-6 6',17);
const h=$('header h1');
const versione=h.querySelector('small');
h.innerHTML='<svg width="32" height="34" viewBox="0 0 32 34"><path fill="#48dfc7" d="M2 5 16 0l14 5v10Q30 27 16 34 2 27 2 15Z"/><path d="M8 23 14 9h4l6 14h-5l-3-8-3 8z" fill="#122337"/><path d="M16 21 19 24 16 27 13 24Z" fill="#122337"/></svg>Anonimizzatore';
if(versione)h.append(versione);
const page = location.pathname.slice(1) || 'home';
document.body.classList.add(page==='unisci'?'pagine':page);
for(const a of all('header nav a')) a.setAttribute('aria-label',a.title);
const art=`<svg width="230" height="144" viewBox="0 0 260 168" aria-hidden="true">
<defs>
<linearGradient id="pap" x1="0" x2=".8" y1="0" y2="1"><stop stop-color="white"/><stop offset="1" stop-color="#f0f8ff"/></linearGradient>
<linearGradient id="fold" x2="1" y2=".6"><stop stop-color="#87ebe0"/><stop offset="1" stop-color="#18b4ad"/></linearGradient>
<linearGradient id="mint" x1="0" y1="0" x2=".8" y2="1"><stop stop-color="#37e5c1"/><stop offset=".5" stop-color="#08b7a3"/><stop offset="1" stop-color="#00766f"/></linearGradient>
<filter id="sh" x="-60%" width="220%" y="-50%" height="220%"><feDropShadow dx="0" dy="7" stdDeviation="6" flood-color="#174b60" flood-opacity=".2"/></filter>
</defs>
<g class="orbite" fill="none" stroke="#a3d8d6" stroke-dasharray="3 5"><ellipse cx="130" cy="92" rx="114" ry="38" transform="rotate(-20 130 92)"/><circle cx="126" cy="86" r="80" opacity=".6"/></g>
<path d="M48 43h12m-6-6v12M209 118h10m-5-5v10" stroke="#59c8bf" stroke-width="2.5" stroke-linecap="round"/><circle cx="222" cy="45" r="4" fill="#91d9d4"/><circle cx="32" cy="95" r="3" fill="#8cacc6"/>
<g filter="url(#sh)"><rect x="78" y="29" rx="10" width="87" height="110" transform="rotate(-15 120 90)" fill="#49728f"/><rect x="78" y="26" width="87" height="110" rx="9" transform="rotate(-10 120 90)" fill="url(#fold)"/>
<g transform="rotate(7 130 86)"><path d="M92 26q0-9 10-9h54l25 24v87q0 10-10 10h-69q-10 0-10-10Z" fill="url(#pap)" stroke="#d4e4ec"/><path d="M156 17v17q0 8 8 8h17" fill="#c1d9e7"/>
<g stroke-linecap="round"><path d="M109 46h24M109 86h46M109 99h32M109 113h20" stroke="#b5cddb" stroke-width="5"/><path class="coperta" pathLength="1" d="M110 60h51" stroke="#1b364f" stroke-width="8"/><path class="coperta seconda" pathLength="1" d="M110 74h31" stroke="#1b364f" stroke-width="8"/></g><path class="lettura" d="M96 30h84" stroke="#12c9ae" stroke-width="3" stroke-linecap="round"/></g></g>
<g class="scudo" filter="url(#sh)"><path d="M143 88l30-11 30 11v22q-1 26-30 39-30-14-30-39Z" fill="url(#mint)" stroke="#fff" stroke-width="3"/><path d="M173 82v61q25-13 25-35V92Z" fill="#007069" opacity=".15"/><path class="spunta" pathLength="1" d="M160 111l9 9 17-19" fill="none" stroke="white" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/></g></svg>`;
if($('#incolla')){
 document.body.classList.add('home');
 const card=$('main>.card'),zone=$('#zona');
 card.querySelector('h2').outerHTML='<div class="intro"><div><h2>Anonimizza un documento</h2><p>Individua i dati personali, controlla cosa nascondere e salva una copia protetta.</p></div><div class="segni"><div class="local">'+lock+' Elaborazione locale</div></div></div>';
 card.querySelector('.segni').prepend($('#stato'));
 zone.innerHTML=art+'<strong>Trascina qui il documento</strong><span>PDF, Word o testo · Fino a 40 MB</span><span id="attesa">Sto preparando l’intelligenza artificiale: di solito meno di un minuto.</span><div class="pick">'+icon('M3 19v-14h7l2 3h9v3M3 19l3-8h16l-3 8z')+'Scegli file</div>';
 const paste=$('#incolla').parentElement;
 paste.classList.add('paste');paste.insertAdjacentHTML('afterbegin','<div class="cap">'+icon('M8 5H5v16h14V5h-3M9 3h6v4H9zM8 12h8m-8 4h5',21)+'Incolla un testo</div>');
 $('#incolla').placeholder='Scrivi o incolla qui un’email, un verbale o un messaggio…';
 $('#vai-testo').innerHTML='Anonimizza testo '+arrow;
 card.querySelector(':scope>p').innerHTML=icon('M12 2 3 6v6q0 6 9 10 9-4 9-10V6zM8 12l3 3 5-6',17)+' I documenti restano sul tuo computer. L’analisi funziona anche offline.';
 $('#box-liste summary').innerHTML=icon('M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1',20)+'<div>Liste personali<small>Parole da nascondere sempre o da lasciare visibili</small></div>'+icon('M6 9l6 6 6-6');
 $('#box-lingue summary').innerHTML=icon('M2 12h20M12 2a10 10 0 1 0 .01 0M12 2c-6 5-6 15 0 20 6-5 6-15 0-20',20)+'<div>Lingue delle scansioni<small>Imposta le lingue per il riconoscimento del testo (OCR)</small></div>'+icon('M6 9l6 6 6-6');
}
// I comandi conservano gli eventi originali e gli stati di abilitazione.
if(page==='home'){
 const progress=$('#card-analisi');
 const torna=document.createElement('button');
 torna.type='button';torna.className='torna';torna.textContent='Cambia documento';
 torna.onclick=()=>{$('#zona').focus({preventScroll:true});window.scrollTo(0,0)};
 progress.prepend(torna);
 $('#incolla').setAttribute('aria-label','Testo da anonimizzare');
 $('#card-controllo h2').textContent='Controlla i dati da nascondere';
 $('#anteprima').textContent='Anteprima';
 $('#crea').textContent='Crea e scarica la copia anonima';
}
const descrizioni={
 modifica:['Modifica PDF','Correggi testo e immagini, organizza le pagine e aggiungi la tua firma.'],
 moduli:['Prepara un modulo','Rileva i campi, regola il testo e prova la compilazione prima di salvare.'],
 comprimi:['Comprimi PDF','Scegli il livello di qualità prima di aprire il file.'],
 pagine:['Organizza le pagine','Unisci documenti, cambia l’ordine delle pagine o estrai quelle che ti servono.'],
 immagini:['Immagini e PDF','Crea un documento dalle tue foto o converti le pagine di un PDF in immagini.'],
 pulisci:['Rimuovi i dati nascosti','Verifica metadati, commenti, revisioni e allegati prima di condividere un documento.'],
 sblocca:['Togli password e blocchi','Salva una copia del PDF che si apre senza password e si può stampare, copiare e modificare.'],
 aggiornamenti:['Aggiornamenti','Controlla la versione del programma e dei suoi componenti.']
};
const sezione=page==='unisci'?'pagine':page;
const config=descrizioni[sezione];
if(config){
 const intro=document.createElement('div');
 intro.className='intro';
 intro.innerHTML='<div><h2>'+config[0]+'</h2><p>'+config[1]+'</p></div>';
 if(page!=='aggiornamenti')intro.insertAdjacentHTML('beforeend','<div class="local">'+lock+' Elaborazione locale</div>');
 $('main').prepend(intro);
}
const folder=icon('M3 19v-14h7l2 3h9v3M3 19l3-8h16l-3 8z');
const grande=['modifica','moduli','pulisci','sblocca'].includes(page);
if(grande){
 const box=$('#zona').parentNode;
 const p=box.querySelector('p');
 if(p){
   const dettaglio=document.createElement('details');
   dettaglio.className='spiega';
   dettaglio.innerHTML='<summary>Come funziona</summary>';
   dettaglio.append(p);
   box.append(dettaglio);
 }
}
for(const z of all('#zona, #zona-foto, #zona-pdf')){
 if(page!=='home'){
   const foto=z.id==='zona-foto', multi=foto||['pagine','pulisci','sblocca'].includes(sezione);
   const desc=z.querySelector('.piccolo')?.textContent || '';
   const titolo=foto?'Trascina qui le foto':sezione==='pagine'?'Trascina qui PDF o immagini':page==='pulisci'?'Trascina qui i documenti':page==='sblocca'?'Trascina qui i PDF protetti':'Trascina qui un PDF';
   const simbolo=grande?art:icon('M12 16V3m-5 5 5-5 5 5M3 15v5h18v-5',26);
   z.innerHTML=simbolo+'<div><strong>'+titolo+'</strong><span></span></div><div class="pick">'+folder+(multi?'Scegli file':'Scegli PDF')+'</div>';
   z.querySelector('span').textContent=({moduli:'PDF fino a 60 pagine',modifica:'PDF fino a 300 pagine',pulisci:'PDF e Word (.docx) · Anche più file insieme',sblocca:'Anche più file insieme',comprimi:'Fino a 300 MB',pagine:'PDF, JPG e PNG · Anche più file insieme'})[sezione]||(foto?'JPG e PNG · Anche più foto insieme':desc);
 }
 z.setAttribute('role','button');z.tabIndex=0;
 z.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();z.click()}});
}
if(page==='comprimi'){
 const titoli=['Senza perdita','Qualità alta','Equilibrata','Massima'];
 const note=['Immagini originali, riduzione minima','250 dpi · Per la stampa','150 dpi · Per lo schermo','110 dpi · Per file più leggeri'];
 all('label.liv').forEach((l,i)=>{
   l.title=l.textContent.trim();
   const input=l.querySelector('input');
   l.replaceChildren(input);
   l.insertAdjacentHTML('beforeend','<div><b>'+titoli[i]+'</b><small>'+note[i]+'</small></div>');
 });
 $('.card h2').textContent='Qualità del documento';
 all('.card h2')[1].textContent='Scegli il PDF';
}
if(page==='immagini'){
 const cards=all('main>.card');
 const switcher=document.createElement('div');
 switcher.className='direzione';
 cards[0].before(switcher);
 const scegli=i=>{
    cards.forEach((card,j)=>card.hidden=j!==i);
    [...switcher.children].forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
 };
 ['Foto in PDF','PDF in immagini'].forEach((nome,i)=>{
   const b=document.createElement('button');b.type='button';b.textContent=nome;b.onclick=()=>scegli(i);switcher.append(b);
   cards[i].querySelector('h2').textContent=nome;
 });
 scegli(location.hash==='#continua-pdf'?1:0);
}
if(page==='aggiornamenti'){
 $('#controlla').innerHTML=icon('M20 6v5h-5M4 18v-5h5M20 11a8 8 0 0 0-14-5M4 13a8 8 0 0 0 14 5')+' Controlla adesso';
}
if(sezione==='pagine'){
 $('#crea').textContent='Salva PDF unico';
 $('#dividi').textContent='Dividi in più PDF (.zip)';
 $('#btn-annulla').textContent='Annulla';
 $('#btn-tieni').textContent='Applica';
}
if($('#inizio')&&$('#pagine')){
 const info=$('#info-pdf'),tool=$('#strumenti');
 const mod=!!$('#modalita');
 document.body.classList.add(mod?'form':'edit');
 $('#altro-pdf').innerHTML=folder+'<span>Apri altro</span>';
 $('#altro-pdf').title='Apri un altro PDF';
 $('#altro-pdf').setAttribute('aria-label','Apri un altro PDF');
 const full=tool.querySelector('[data-schermo]');
 if(full) info.append(full);
 for(const id of ['#modalita','#vediPDF','#btnEsporta','#crea'])if($(id))info.append($(id));
 const zoom=$('#meno').parentElement,pages=$('#vaiPagina').parentElement;
 const dock=document.createElement('div');
 dock.className='dock';dock.setAttribute('role','group');dock.setAttribute('aria-label','Pagina e zoom');
 dock.append(pages,zoom);document.body.append(dock);
 const canvas=$('#pagine');
 const pan=$('#pannello');
 if(!mod){
   const toggle=document.createElement('button');
   toggle.id='proprieta-toggle';
   toggle.title='Mostra o nascondi il pannello laterale';
   toggle.setAttribute('aria-controls','pannello');
   toggle.setAttribute('aria-label','Proprietà');
   toggle.innerHTML=icon('M3 4h18v16H3zM14 4v16')+'<span class="et">Proprietà</span>';
   $('#barra').append(toggle);
   const mostra=aperto=>{
      pan.hidden=!aperto;
      toggle.setAttribute('aria-expanded',String(aperto));
   };
   mostra(innerWidth>900);
   toggle.onclick=()=>mostra(pan.hidden);
   for(const k of ['#btnFiligrana','[data-modo="ritaglia"]'])
     $(k)?.addEventListener('click',()=>mostra(true));
 }
 const chiudi=document.createElement('button');
 chiudi.type='button';chiudi.className='chiudi-proprieta';
 chiudi.setAttribute('aria-label','Chiudi pannello');
 chiudi.innerHTML=icon('M5 5l14 14M5 19 19 5');
 chiudi.onclick=()=>$('#proprieta-toggle').click();
 pan.prepend(chiudi);
 const centra=()=>{
   const r=canvas.getBoundingClientRect();
   if(r.width)dock.style.left=(r.x+r.width/2)+'px';
 };
 new ResizeObserver(centra).observe(canvas);
 window.addEventListener('resize',centra);
 const guida=$('#guida');
 const normale=guida.textContent;
 function istruzioni(){
   tool.classList.toggle('istruzioni',!!guida.textContent&&guida.textContent!==normale&&!guida.textContent.startsWith('Clicca una scritta'));
 }
 new MutationObserver(istruzioni).observe(guida,{childList:true,subtree:true,characterData:true});
 const numero=()=>$('#percento').hidden=Number($('#zoom').value)>0;
 new MutationObserver(numero).observe($('#percento'),{childList:true,characterData:true,subtree:true});
 $('#zoom').addEventListener('change',numero);
 if(mod){
   $('#barra').append($('#btnElenco'),$('#proprieta-toggle'));
   $('#pannello-campo h2').innerHTML=icon('M3 7h3m4 0h11M3 17h11m4 0h3M6 5h4v4H6zm8 10h4v4h-4z')+'Proprietà del campo';
 }else{
   const panel=$('#p_vuoto');
   const note=document.createElement('details');
   note.className='spiega';note.innerHTML='<summary>Altri suggerimenti</summary>';
   note.append(...panel.querySelectorAll('p'));
   panel.innerHTML='<h2>'+icon('M4 4l16 8-7 2-2 7z')+' Modifica il documento</h2><div class="help">'+[['M4 5h16M12 5v14m-4 0h8','Correggi il testo','Fai clic su una riga per riscriverla. Trascinala per spostarla.'],['M3 4h18v16H3zM3 16l6-6 5 5 3-3 4 4','Scegli qualsiasi cosa','Clicca immagini, linee e disegni, oppure trascina un riquadro. Canc elimina.'],['M5 3h14v18H5zM9 7h6m-6 4h6m-6 4h4','Organizza le pagine','Trascina le miniature a sinistra per cambiare l’ordine.']].map(([i,t,x])=>'<section>'+icon(i)+'<div><b>'+t+'</b><p>'+x+'</p></div></section>').join('')+'<hr><b>Scorciatoie</b><p>Annulla <kbd>Ctrl + Z</kbd></p><p>Cerca <kbd>Ctrl + F</kbd></p><p>Zoom <kbd>Ctrl + rotella</kbd></p><p>Altri comandi <kbd>Tasto destro</kbd></p></div>';
   panel.append(note);
 }
 for(const b of all('#info-pdf button,#barra button')){
   if(b.title&&!b.hasAttribute('aria-label'))b.setAttribute('aria-label',b.title.split(':')[0]);
 }
 for(const l of all('#pannello label:not([for])')){
   const next=l.nextElementSibling;
   if(!l.querySelector('input,select')&&next?.matches('input[id],select[id],textarea[id]'))l.htmlFor=next.id;
 }
}
})();
