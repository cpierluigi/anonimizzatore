"""Selezione universale in «Modifica PDF»: linee, riquadri, disegni, sfumature, immagini di ogni tipo, scritte girate, annotazioni.

Perche' non bastano le cancellazioni di MuPDF: lavorano a zone, e togliendo un riquadro sparisce anche quello che c'e' dentro.
Qui leggo i comandi di disegno della pagina uno per uno e tolgo solo quelli dell'oggetto scelto: i vicini non si toccano.

Codici degli oggetti (valgono sul PDF di partenza, pagina gia' raddrizzata):
  d12  dodicesimo disegno o immagine nell'ordine in cui la pagina li disegna (anche dentro i «moduli» grafici)
  g3   terza riga di testo girata          a45  annotazione, o campo di un modulo, con numero interno 45
"""
import re

MASSIMO = 12_000_000            # comandi di una pagina, in byte: oltre (mappe enormi) ci vorrebbe troppo
_PEZZI = re.compile(rb"""[\x00\t\n\x0c\r ]+|%[^\r\n]*|(?P<num>[+-]?(?:\d+\.?\d*|\.\d+)(?=[\x00\t\n\x0c\r ()<>\[\]{}/%]|$))|/(?P<nome>[^\x00\t\n\x0c\r ()<>\[\]{}/%]*)
|(?P<str>\()|<<|>>|<[^<>]*>|[\[\]{}]|(?P<op>[^\x00\t\n\x0c\r ()<>\[\]{}/%]+)|.""", re.X | re.S)
_PARENTESI = re.compile(rb"\\.|[()]", re.S)
_FINE_IMMAGINE = re.compile(rb"[\x00\t\n\x0c\r ]EI(?=[\x00\t\n\x0c\r ]|$)")
_TRATTO, _PIENO = {b"S", b"s", b"B", b"B*", b"b", b"b*"}, {b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"}


def _comandi(dati):
    """(operatore, argomenti, inizio, fine) di ogni comando; inizio e' quello del primo argomento."""
    i, tot, arg, inizio = 0, len(dati), [], None
    while i < tot:
        m = _PEZZI.match(dati, i)
        a, i = i, m.end()
        tipo = m.lastgroup
        if tipo is None:
            if dati[a:a + 1] in b"\x00\t\n\x0c\r %":
                continue
            inizio = a if inizio is None else inizio
            arg.append(None)
        elif tipo == "num":
            inizio = a if inizio is None else inizio
            arg.append(float(m["num"]))
        elif tipo == "nome":
            inizio = a if inizio is None else inizio
            arg.append(m["nome"])
        elif tipo == "str":
            inizio, livello = a if inizio is None else inizio, 1
            while livello:
                p = _PARENTESI.search(dati, i)
                if not p:
                    return
                i = p.end()
                livello += {b"(": 1, b")": -1}.get(p[0], 0)
            arg.append(None)
        else:
            op = m["op"]
            if op in (b"true", b"false", b"null"):
                inizio = a if inizio is None else inizio
                arg.append(None)
                continue
            da = a if inizio is None else inizio
            if op == b"ID":                                  # immagine scritta dentro la pagina: i suoi byte non sono comandi
                f = _FINE_IMMAGINE.search(dati, i)
                while f and re.search(rb"[^\t\n\r -~]", dati[f.end():f.end() + 12]):
                    f = _FINE_IMMAGINE.search(dati, f.end())
                if not f:
                    return
                i = f.end()
            yield op, arg, da, i
            arg, inizio = [], None


def _per(m, n):
    """Trasformazione m seguita da n."""
    return (m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3], m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
            m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5])


def _cassa(m, punti):
    x, y = [m[0] * a + m[2] * b + m[4] for a, b in punti], [m[1] * a + m[3] * b + m[5] for a, b in punti]
    return (min(x), min(y), max(x), max(y))


def _taglia(a, b):
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


_QUADRATO = ((0, 0), (1, 0), (0, 1), (1, 1))


def _numeri(testo, quanti):
    v = [float(x) for x in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)", testo or "")]
    return tuple(v) if len(v) == quanti else None


class _Risorse:
    """Il dizionario delle risorse di una pagina o di un modulo grafico, anche quando e' diviso in piu' oggetti."""

    def __init__(self, doc, xref, sopra=None):
        self.doc, self.sopra = doc, sopra
        self.posto, self.tenuti, self.tolti, self.nuovi, self.motivi = None, set(), set(), {}, {}
        x, visti = xref, set()
        while x and x not in visti:                          # le pagine possono ereditarle
            visti.add(x)
            t, v = doc.xref_get_key(x, "Resources")
            if t == "xref":
                self.posto = (int(v.split()[0]), "")
            elif t == "dict":
                self.posto = (x, "Resources/")
            if self.posto:
                break
            t, v = doc.xref_get_key(x, "Parent")
            x = int(v.split()[0]) if t == "xref" else 0

    def _grafici(self, tipo):
        t, v = self.doc.xref_get_key(self.posto[0], self.posto[1] + tipo)
        return (int(v.split()[0]), "") if t == "xref" else (self.posto[0], self.posto[1] + tipo + "/") if t == "dict" else None

    def oggetto(self, nome, tipo="XObject"):
        if self.posto is None:
            return self.sopra.oggetto(nome, tipo) if self.sopra else 0
        g = self._grafici(tipo)
        nome = _nome(nome)
        if not g or "/" in nome:
            return 0
        t, v = self.doc.xref_get_key(g[0], g[1] + nome)
        return int(v.split()[0]) if t == "xref" else 0

    def segna(self, nome, tolto):
        if self.posto is None:
            return self.sopra and self.sopra.segna(nome, tolto)
        (self.tolti if tolto else self.tenuti).add(_nome(nome))

    def aggiungi(self, xref):
        if self.posto is None:
            return self.sopra.aggiungi(xref)
        self.nuovi[f"Anon{xref}"] = xref
        return b"Anon%d" % xref

    def motivo(self, nome, dx, dy):
        """Una sfumatura usata come colore resta ferma mentre la forma si sposta: ne serve una copia spostata anche lei."""
        if self.posto is None:
            return self.sopra.motivo(nome, dx, dy) if self.sopra else None
        x = self.oggetto(nome, "Pattern")
        if not x:
            return None
        y = self.doc.get_new_xref()
        self.doc.update_object(y, "<<>>")
        self.doc.xref_copy(x, y)
        m = _numeri(self.doc.xref_get_key(x, "Matrix")[1], 6) or (1, 0, 0, 1, 0, 0)
        self.doc.xref_set_key(y, "Matrix", "[%.6f %.6f %.6f %.6f %.4f %.4f]" % _per(m, (1, 0, 0, 1, dx, dy)))
        self.motivi[f"AnonP{y}"] = y
        return b"AnonP%d" % y

    def isola(self, chi):
        """Risorse proprie per la pagina (o il modulo) «chi», senza le immagini tolte: cosi' spariscono anche dal file,
        e le altre pagine che usavano le stesse risorse non cambiano."""
        via = self.tolti - self.tenuti
        if self.posto is None or not (via or self.nuovi or self.motivi):
            return
        x, dove = self.posto
        mie = self.doc.get_new_xref()
        self.doc.update_object(mie, self.doc.xref_get_key(x, "Resources")[1] if dove else self.doc.xref_object(x, compressed=True))
        t, v = self.doc.xref_get_key(mie, "XObject")
        testo = self.doc.xref_object(int(v.split()[0]), compressed=True) if t == "xref" else v
        voci = [f"/{n} {r} 0 R" for n, r in re.findall(r"/([^\s/<>\[\]()]+)\s+(\d+)\s+0\s+R", testo) if _nome(n.encode("latin-1")) not in via]
        voci += [f"/{n} {r} 0 R" for n, r in self.nuovi.items()]
        self.doc.xref_set_key(mie, "XObject", "<<" + " ".join(voci) + ">>")
        if self.motivi:
            t, v = self.doc.xref_get_key(mie, "Pattern")
            testo = self.doc.xref_object(int(v.split()[0]), compressed=True) if t == "xref" else v if t == "dict" else "<<>>"
            self.doc.xref_set_key(mie, "Pattern", testo.rstrip()[:-2] + "".join(f"/{n} {x} 0 R" for n, x in self.motivi.items()) + ">>")
        self.doc.xref_set_key(chi, "Resources", f"{mie} 0 R")


def _nome(n):
    return re.sub(rb"#([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]), n).decode("latin-1")


# comandi che cambiano lo stato della grafica: servono per ricostruirlo dopo aver spostato qualcosa
_STATO = {b"cm", b"w", b"J", b"j", b"M", b"d", b"ri", b"i", b"gs", b"CS", b"cs", b"SC", b"SCN", b"sc", b"scn", b"G", b"g", b"RG", b"rg",
          b"K", b"k", b"Tc", b"Tw", b"Tz", b"TL", b"Tf", b"Tr", b"Ts"}


_COLORI = {b"CS", b"cs", b"SC", b"SCN", b"sc", b"scn", b"G", b"g", b"RG", b"rg", b"K", b"k"}
# comandi dopo i quali il testo riparte da un punto noto
_POSTO = {b"BT", b"ET", b"Tm", b"Td", b"TD", b"T*", b"'", b'"', b"cm", b"q", b"Q", b"Do", b"BI", b"sh"}
_DUE_NUMERI = re.compile(rb"\s*[^\s(<]+\s+[^\s(<]+\s*")


def _verso(m, quanto):
    """Lo spostamento sul foglio, con le misure in uso dentro la trasformazione m."""
    i = _inversa(m)
    return quanto[0] * i[0] + quanto[1] * i[2], quanto[0] * i[1] + quanto[1] * i[3]


def _inversa(m):
    d = m[0] * m[3] - m[1] * m[2]
    if abs(d) < 1e-12:
        raise ValueError
    a, b, c, e = m[3] / d, -m[1] / d, -m[2] / d, m[0] / d
    return (a, b, c, e, -(m[4] * a + m[5] * c), -(m[4] * b + m[5] * e))


class _Lettore:
    def __init__(self, doc, via=(), mossi=None, corse_mosse=None, corse_via=()):
        self.doc, self.via, self.trovati = doc, set(via), []
        self.mossi, self.arrivi = mossi or {}, []
        # corsa = un pezzo di testo scritto di seguito: (punto di partenza, direzione, altezza delle lettere)
        self.foglio = None
        self.corse, self.corse_mosse, self.corse_via = [], corse_mosse or {}, set(corse_via)

    def _sposta(self, m, quanto, livelli, comandi, adesso=None):
        """Lo stesso oggetto un po' piu' in la', allo stesso livello di prima: esce dai ritagli in corso, si disegna, e rimette tutto."""
        dx, dy = _verso(m, quanto)
        stato = b" ".join(x[1] for livello in livelli for x in livello if x[0] == "s")
        return (b" " + b"Q " * len(livelli) + b"q " + stato + b" 1 0 0 1 %.4f %.4f cm " % (dx, dy) + comandi + b" Q "
                + self._riapri(adesso or livelli))

    @staticmethod
    def _riapri(livelli):
        return b" ".join(b"q " + b" ".join(x[1] for x in livello) for livello in livelli) + b" "

    def _sposta_sfumatura(self, base, quanto, livelli, comandi, foglio):
        """Una sfumatura riempie il ritaglio in corso: si spostano insieme (non i ritagli grandi quasi come il foglio)."""
        grande = .8 * (foglio[2] - foglio[0]) * (foglio[3] - foglio[1])
        tutto = b" ".join(x[1] for livello in livelli for x in livello if x[0] == "s" or (x[2][2] - x[2][0]) * (x[2][3] - x[2][1]) < grande)
        return (b" " + b"Q " * len(livelli) + b"q 1 0 0 1 %.4f %.4f cm " % _verso(base, quanto) + tutto + b" " + comandi + b" Q "
                + self._riapri(livelli))

    def leggi(self, dati, risorse, m, clip, dentro=()):
        """Aggiunge gli oggetti a self.trovati e restituisce i comandi senza quelli da togliere."""
        base, foglio = m, self.foglio or clip
        tm, tlm, scrive, corsa = None, None, [0.0, 1.0], None      # testo: dove si scrive, inizio riga, [interlinea, misura], corsa aperta
        motivi, pila_testo = {}, []                                # motivi: il colore di riempimento e di contorno, se e' una sfumatura

        def chiudi_corsa():
            nonlocal corsa, spostato
            if corsa and corsa["n"] in self.corse_via:
                cambi.append((corsa["da"], corsa["fine"], b" " + b" ".join(corsa["stati"]) + b" "))
            elif corsa and corsa["n"] in self.corse_mosse:
                quanto, r = self.corse_mosse[corsa["n"]]
                testo = b"BT %.6f %.6f %.6f %.6f %.4f %.4f Tm " % corsa["tm"] + corsa["prima"] + dati[corsa["inizio"]:corsa["fine"]] + b" ET"
                cambi.append((corsa["da"], corsa["fine"], b" ET" + self._sposta(m, quanto, corsa["livelli"], testo, livelli)
                              + b"BT %.6f %.6f %.6f %.6f %.4f %.4f Tm " % tlm))
                self.arrivi.append((r[0] + quanto[0], r[1] + quanto[1], r[2] + quanto[0], r[3] + quanto[1]))
                spostato = True
            corsa = None
        stato, pila = (m, clip, 1.0), []
        punti, angoli, solo_re, ora, taglia = [], 0, True, (0, 0), False
        cambi, livelli, spostato, inizio, inizio_bi = [], [[]], False, None, 0
        for op, a, da, fine in _comandi(dati):
            m, clip, spesso = stato
            try:
                if op in _POSTO and corsa:
                    chiudi_corsa()
                if op in _STATO:
                    livelli[-1].append(("s", dati[da:fine]))
                    if corsa:
                        corsa["attesa"].append(dati[da:fine])
                    if op == b"TL":
                        scrive[0] = a[-1]
                    elif op == b"Tf":
                        scrive[1] = a[-1]
                    elif op in _COLORI:
                        motivi[op.islower()] = \
                            a[0] if op in (b"scn", b"SCN") and len(a) == 1 and isinstance(a[0], bytes) else None
                elif op in (b"m", b"l", b"c", b"v", b"y", b"re", b"h") and inizio is None:
                    inizio = da
                if op == b"q":
                    pila.append(stato)
                    pila_testo.append((list(scrive), dict(motivi)))
                    livelli.append([])
                elif op == b"Q":
                    if pila:
                        stato = pila.pop()
                        scrive, motivi = pila_testo.pop()
                        livelli.pop()
                    elif self.mossi:
                        cambi.append((da, fine, b" "))       # una chiusura di troppo: i lettori la saltano
                elif op == b"BT":
                    tm = tlm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
                elif op == b"ET":
                    tm = tlm = None
                elif op == b"Tm":
                    tm = tlm = tuple(a[-6:]) if len(a) >= 6 else None
                elif op in (b"Td", b"TD", b"T*"):
                    x, y = a[-2:] if op != b"T*" else (0, -scrive[0])
                    if op == b"TD":
                        scrive[0] = -y
                    tm = tlm = _per((1, 0, 0, 1, x, y), tlm)
                elif op in (b"Tj", b"TJ", b"'", b'"') and tlm:
                    if op in (b"'", b'"'):
                        tm = tlm = _per((1, 0, 0, 1, 0, -scrive[0]), tlm)
                    if corsa is None:
                        q = _per(tm, m)
                        s = -1 if scrive[1] < 0 else 1
                        self.corse.append(((q[4], q[5]), (q[0] * s, q[1] * s), abs(scrive[1]) * (q[2] ** 2 + q[3] ** 2) ** .5))
                        corsa = {"n": len(self.corse) - 1, "da": da, "inizio": da, "tm": tm, "prima": b"", "stati": [], "attesa": [],
                                 "livelli": [list(x) for x in livelli] if self.corse_mosse else []}
                        if op in (b"'", b'"'):               # «a capo e scrivi»: a capo ci sono gia'; con " prima ci sono due spaziature
                            testo = dati[da:fine - 1]
                            if op == b'"':
                                corsa["prima"] = b"%.4f Tw %.4f Tc " % (a[0], a[1])
                                corsa["stati"].append(corsa["prima"])
                                livelli[-1].append(("s", corsa["prima"]))
                                testo = testo[_DUE_NUMERI.match(testo).end():]
                            corsa["prima"] += testo + b" Tj "
                            corsa["inizio"] = fine
                    corsa["stati"] += corsa["attesa"]
                    corsa["attesa"], corsa["fine"] = [], fine
                elif op == b"cm":
                    stato = (_per(tuple(a[-6:]), m), clip, spesso)
                elif op == b"w":
                    stato = (m, clip, a[-1])
                elif op in (b"m", b"l"):
                    ora = (a[-2], a[-1])
                    punti.append(ora)
                    angoli += 1
                    solo_re = False
                elif op in (b"c", b"v", b"y"):
                    v = a[-6:] if op == b"c" else a[-4:]
                    punti += _curva(ora, v, op)
                    ora = (v[-2], v[-1])
                    solo_re = False
                elif op == b"re":
                    x, y, w, h = a[-4:]
                    punti += [(x, y), (x + w, y), (x, y + h), (x + w, y + h)]
                    angoli += 1
                    ora = (x, y)
                elif op in (b"W", b"W*"):
                    taglia = True
                elif op == b"n" or op in _TRATTO or op in _PIENO:
                    if op != b"n" and punti:
                        b = _cassa(m, punti)
                        k = spesso * max(abs(m[0] * m[3] - m[1] * m[2]) ** .5, .01) / 2 if op in _TRATTO else 0
                        cornice = op not in _PIENO and solo_re and angoli == 1
                        esito = self._nuovo("d", _taglia((b[0] - k, b[1] - k, b[2] + k, b[3] + k), clip), cornice)
                        if esito is True:
                            cambi.append((da, fine, b" n "))
                        elif esito:
                            forma = re.sub(rb"\sW\*?\s*$", b" ", dati[inizio:da]) if taglia else dati[inizio:da]
                            resta = dati[inizio:da] + b" n " if taglia else b""
                            tinte = b""
                            for riempi, chi, spazio, comando in ((True, _PIENO, b"cs", b"scn"), (False, _TRATTO, b"CS", b"SCN")):
                                nuovo = risorse.motivo(motivi[riempi], *_verso(base, esito)) if op in chi and motivi.get(riempi) else None
                                if nuovo:
                                    tinte += b"/Pattern " + spazio + b" /" + nuovo + b" " + comando + b" "
                            cambi.append((inizio, fine, self._sposta(m, esito, livelli, tinte + forma + b" " + op) + resta))
                            spostato = True
                    if taglia and punti:
                        stato = (m, _taglia(clip, _cassa(m, punti)), spesso)
                        livelli[-1].append(("t", dati[inizio:da] + b" n", _cassa(m, punti)))
                    punti, angoli, solo_re, taglia, inizio = [], 0, True, False, None
                elif op == b"sh":
                    esito = self._nuovo("s", clip)
                    if esito is True:
                        cambi.append((da, fine, b" "))
                    elif esito:
                        cambi.append((da, fine, self._sposta_sfumatura(base, esito, livelli, dati[da:fine], foglio)))
                        spostato = True
                elif op == b"BI":
                    inizio_bi = da
                elif op == b"ID":
                    esito = self._nuovo("i", _taglia(_cassa(m, _QUADRATO), clip))
                    if esito is True:
                        cambi.append((inizio_bi, fine, b" "))
                    elif esito:
                        cambi.append((inizio_bi, fine, self._sposta(m, esito, livelli, dati[inizio_bi:fine])))
                        spostato = True
                elif op == b"Do" and a and isinstance(a[-1], bytes):
                    x = risorse.oggetto(a[-1])
                    tipo = self.doc.xref_get_key(x, "Subtype")[1] if x else ""
                    if tipo == "/Image":
                        esito = self._nuovo("i", _taglia(_cassa(m, _QUADRATO), clip))
                        risorse.segna(a[-1], esito is True)
                        if esito is True:
                            cambi.append((da, fine, b" "))
                        elif esito:
                            cambi.append((da, fine, self._sposta(m, esito, livelli, dati[da:fine])))
                            spostato = True
                    elif tipo == "/Form" and x not in dentro and len(dentro) < 12:
                        mio = _numeri(self.doc.xref_get_key(x, "Matrix")[1], 6) or (1, 0, 0, 1, 0, 0)
                        cassa = _numeri(self.doc.xref_get_key(x, "BBox")[1], 4)
                        n = _per(mio, m)
                        c = _taglia(clip, _cassa(n, [(cassa[i], cassa[j]) for i in (0, 2) for j in (1, 3)])) if cassa else clip
                        vecchi = self.doc.xref_stream(x) or b""
                        sue, prima = _Risorse(self.doc, x, risorse), len(self.arrivi)
                        nuovi = self.leggi(vecchi, sue, n, c, (*dentro, x))
                        risorse.segna(a[-1], nuovi != vecchi)
                        if nuovi != vecchi:                  # una copia: lo stesso modulo puo' servire anche altrove
                            y = self.doc.get_new_xref()
                            self.doc.update_object(y, self.doc.xref_object(x, compressed=True))
                            self.doc.update_stream(y, nuovi)
                            sue.isola(y)
                            if cassa and self.arrivi[prima:]:        # il modulo si allarga fin dove arrivano gli oggetti spostati
                                q = [_cassa(_inversa(n), [(r[i], r[j]) for i in (0, 2) for j in (1, 3)]) for r in self.arrivi[prima:]]
                                q.append((min(cassa[0], cassa[2]), min(cassa[1], cassa[3]), max(cassa[0], cassa[2]), max(cassa[1], cassa[3])))
                                self.doc.xref_set_key(y, "BBox", "[%.3f %.3f %.3f %.3f]" % (min(r[0] for r in q), min(r[1] for r in q), max(r[2] for r in q), max(r[3] for r in q)))
                            cambi.append((da, fine, b" /" + risorse.aggiungi(y) + b" Do "))
            except (TypeError, IndexError, ValueError):      # comando rovinato: i lettori PDF lo saltano
                continue
        if not cambi:
            return dati
        pezzi, i = [], 0
        for da, fine, nuovo in cambi:
            pezzi += [dati[i:da], nuovo]
            i = fine
        nuovi = b"".join(pezzi) + dati[i:]
        return b"q " + nuovi + b" Q" * len(livelli) if spostato else nuovi

    def _nuovo(self, tipo, r, cornice=False):
        n = len(self.trovati)
        self.trovati.append((tipo, r, cornice))
        if n in self.via:
            return True
        quanto = self.mossi.get(n)
        if quanto:
            self.arrivi.append((r[0] + quanto[0], r[1] + quanto[1], r[2] + quanto[0], r[3] + quanto[1]))
        return quanto


def _curva(p, v, op):
    """Punti lungo la curva: con i soli punti di controllo il riquadro verrebbe troppo grande."""
    c = [p, *zip(v[::2], v[1::2])]
    if op == b"v":
        c = [p, p, c[1], c[2]]
    elif op == b"y":
        c = [p, c[1], c[2], c[2]]
    return [tuple((1 - t) ** 3 * c[0][k] + 3 * (1 - t) ** 2 * t * c[1][k] + 3 * (1 - t) * t * t * c[2][k] + t ** 3 * c[3][k] for k in (0, 1))
            for t in (0, .15, .3, .5, .7, .85, 1)]


def _leggi_pagina(p, via=(), mossi=None, corse_mosse=None, corse_via=()):
    """(oggetti trovati, comandi di prima, comandi nuovi, corse di testo)"""
    dati = p.read_contents()
    if len(dati) > MASSIMO:
        return None, dati, dati, []
    r = p.rect
    l, risorse = _Lettore(p.parent, via, mossi, corse_mosse, corse_via), _Risorse(p.parent, p.xref)
    l.foglio = (r.x0, r.y0, r.x1, r.y1)
    nuovi = l.leggi(dati, risorse, tuple(p.transformation_matrix), (r.x0, r.y0, r.x1, r.y1))
    if nuovi != dati:
        risorse.isola(p.xref)
    return l.trovati, dati, nuovi, l.corse


def testo_del_foglio(p, come, flags):
    """Come p.get_text, ma senza le scritte dei campi e delle annotazioni: non sono nel foglio, e li' non si potrebbero cambiare."""
    import pymupdf
    if p.rotation:
        return p.get_text(come, flags=flags)
    t = p.get_displaylist(annots=0).get_textpage(flags)
    if not isinstance(t, pymupdf.TextPage):
        t = pymupdf.TextPage(t)
    return t.extractRAWDICT() if come == "rawdict" else t.extractDICT()


def _girate(p):
    """Righe di testo che non sono dritte: [(riquadro, centri delle lettere, direzione, primo e ultimo punto, misura)]."""
    out = []
    for b in testo_del_foglio(p, "rawdict", 0)["blocks"]:
        for riga in b.get("lines", []):
            if abs(riga["dir"][0] - 1) <= 1e-3 and abs(riga["dir"][1]) <= 1e-3:
                continue
            lettere = [c["bbox"] for s in riga["spans"] if s.get("alpha", 255) and s.get("char_flags", 16) & 48 for c in s["chars"] if c["c"].strip()]
            if lettere:
                punti = [c["origin"] for s in riga["spans"] for c in s["chars"]]
                out.append((riga["bbox"], [((x0 + x1) / 2, (y0 + y1) / 2) for x0, y0, x1, y1 in lettere], riga["dir"], (punti[0], punti[-1]),
                            max(s["size"] for s in riga["spans"])))
    return out


def _dritte(righe):
    """Le righe di modifica._righe nella stessa forma di _girate."""
    return [(r["rect"], None, (1, 0), ((r["x"], r["base"]), (r["rect"][2], r["base"])), r["dim"]) for r in righe]


def _gruppi(linee, corse):
    """Le righe con le corse di testo che le disegnano: [(righe, corse)]. Righe disegnate dalla stessa corsa stanno insieme.
    Senza corse (caratteri verticali, comandi strani) la riga non si puo' spostare cosi' com'e'."""
    capo, mie = list(range(len(linee))), {}

    def radice(k):
        while capo[k] != k:
            k = capo[k]
        return k

    def rispetto(k, x, y):
        """(quanto e' fuori dalla riga, quanto e' avanti dal suo inizio, quanto e' lunga la riga)"""
        _, _, (u, v), (p0, p1), _ = linee[k]
        return abs((x - p0[0]) * v - (y - p0[1]) * u), (x - p0[0]) * u + (y - p0[1]) * v, (p1[0] - p0[0]) * u + (p1[1] - p0[1]) * v
    if len(linee) * len(corse) > 3_000_000:
        corse = []
    iniziate = set()
    for n, ((x, y), (a, b), alta) in enumerate(corse):
        lungo = (a * a + b * b) ** .5
        if lungo < 1e-9 or alta < .1:
            continue
        a, b, migliore = a / lungo, b / lungo, None
        for k, (_, _, (u, v), _, misura) in enumerate(linee):
            if a * u + b * v < .999:
                continue
            fuori, dove, lunga = rispetto(k, x, y)
            # dentro la riga, o prima (comincia con degli spazi); poco dopo la fine puo' esserci solo uno spazio
            if fuori < .45 * misura and -20 * misura < dove < lunga + 1.5 * misura:
                voto = (0 if -1 < dove < lunga else -dove if dove < 0 else 2 * dove - lunga, fuori)
                if migliore is None or voto < migliore[0]:
                    migliore = voto, k, dove
        if migliore:
            mie.setdefault(migliore[1], set()).add(n)
            if migliore[2] < 1:
                iniziate.add(migliore[1])
    for k, (_, _, (u, v), (p0, _), misura) in enumerate(linee):
        if k in iniziate:
            continue                                         # altrimenti la comincia la corsa della riga prima, sulla stessa base
        prima = None
        for j, (_, _, (a, b), _, _) in enumerate(linee):
            if j != k and a * u + b * v > .999:
                fuori, dove, lunga = rispetto(j, *p0)
                if fuori < .45 * misura and dove > 0 and (prima is None or dove - lunga < prima[0]) and mie.get(j):
                    prima = dove - lunga, j
        if prima:
            capo[radice(k)] = radice(prima[1])
        else:
            mie.pop(k, None)
    out = {}
    for k in range(len(linee)):
        righe, sue = out.setdefault(radice(k), (set(), set()))
        righe.add(k)
        sue |= mie.get(k, set())
    return list(out.values())


def testi_mossi(p, mossi, righe):
    """Le righe di testo da spostare (g girate, r dritte) come sono adesso: [(linee, {numero: spostamento})] per sposta_testi."""
    mossi, out = _spostamenti(mossi), []
    for tipo, linee in (("g", lambda: _girate(p)), ("r", lambda: _dritte(righe))):
        quali = {int(k[1:]): v for k, v in mossi.items() if k[0] == tipo}
        if quali:
            out.append((linee(), quali))
    return out


def sposta_testi(p, preparati):
    """Sposta i testi cosi' come sono scritti nel file: stesso carattere, stesse lettere. Va per ultima: le trova dal posto in cui sono."""
    if not preparati:
        return p
    corse, mosse = _leggi_pagina(p)[3], {}
    for linee, quali in preparati:
        for righe, sue in _gruppi(linee, corse):
            quanto = next((quali[k] for k in sorted(righe) if k in quali), None)
            if quanto:
                q = [linee[k][0] for k in righe]
                r = (min(x[0] for x in q), min(x[1] for x in q), max(x[2] for x in q), max(x[3] for x in q))
                mosse.update({n: (quanto, r) for n in sue})
    return _riscrivi(p, corse_mosse=mosse) if mosse else p


def _riscrivi(p, *che, **corse):
    doc = p.parent
    _, vecchi, nuovi, _ = _leggi_pagina(p, *che, **corse)
    if nuovi == vecchi:
        return p
    x = doc.get_new_xref()                                   # non riscrivo i comandi vecchi: altre pagine possono usare gli stessi
    doc.update_object(x, "<<>>")
    doc.update_stream(x, nuovi)
    p.set_contents(x)
    return doc.reload_page(p)


def _annotazioni(p):
    import pymupdf
    fuori = (pymupdf.PDF_ANNOT_WIDGET, pymupdf.PDF_ANNOT_LINK, pymupdf.PDF_ANNOT_POPUP, pymupdf.PDF_ANNOT_REDACT)
    return [a for a in p.annots() or [] if a.type[0] not in fuori]


def elenco(p, figure=(), righe=()):
    """[[codice, x0, y0, x1, y1, che], …] nell'ordine in cui si disegnano. che: 0 disegno, 1 solo cornice (dentro e' vuota), 2 immagine,
    3 scritta girata che si puo' solo eliminare, 4 annotazione, 5 sfumatura, 6 scritta girata, 7 campo di un modulo (non si sceglie: segue
    il testo che scende); +10 se copre quasi tutta la pagina. «figure»: immagini gia' selezionabili."""
    r = p.rect
    grande = .8 * r.width * r.height
    trovati, _, _, corse = _leggi_pagina(p)
    out = []

    def metti(codice, q, che):
        x0, y0, x1, y1 = _taglia(tuple(q), (r.x0, r.y0, r.x1, r.y1))
        if x1 < x0 or y1 < y0 or max(x1 - x0, y1 - y0) < .3:
            return                                           # fuori dal foglio, o invisibile
        out.append([codice, *(round(v, 2) for v in (x0, y0, x1, y1)), che + (10 if (x1 - x0) * (y1 - y0) > grande else 0)])
    for n, (tipo, q, cornice) in enumerate(trovati or []):
        if tipo == "i" and any(all(abs(a - b) < 1.5 for a, b in zip(q, f)) for f in figure):
            continue
        metti(f"d{n}", q, {"i": 2, "s": 5}.get(tipo, int(cornice)))
    girate = _girate(p)
    for quali, sue in _gruppi(girate, corse):
        q = [girate[k][0] for k in quali]
        metti(f"g{min(quali)}", (min(r[0] for r in q), min(r[1] for r in q), max(r[2] for r in q), max(r[3] for r in q)), 6 if sue else 3)
    for a in _annotazioni(p):
        metti(f"a{a.xref}", a.rect, 4)
    for w in p.widgets() or []:
        metti(f"a{w.xref}", w.rect, 7)
    # come si possono spostare le scritte dritte senza riscriverle: «fisse» = non si puo', «legate» = solo tutte insieme
    fisse, legate = [], []
    for quali, sue in _gruppi(_dritte(righe), corse):
        if not sue:
            fisse += quali
        elif len(quali) > 1:
            legate.append(sorted(quali))
    return {"oggetti": out, "troppi": trovati is None, "fisse": sorted(fisse), "legate": legate}


def immagini(p, riquadri):
    """I codici delle immagini che stanno in quei riquadri (una per riquadro)."""
    liberi, out = [(n, q) for n, (tipo, q, _) in enumerate(_leggi_pagina(p)[0] or []) if tipo == "i"], []
    for r in riquadri:
        trovata = next((x for x in liberi if all(abs(a - b) < 1.5 for a, b in zip(x[1], r))), None)
        if trovata is None:
            raise ValueError(f"A pagina {p.number + 1} un'immagine è tutta coperta da altre: non riesco a toglierla da sola.")
        liberi.remove(trovata)
        out.append(f"d{trovata[0]}")
    return out


def _spostamenti(mossi):
    out = {}
    for k, v in (mossi or {}).items():
        dx, dy = float(v[0]), float(v[1])
        if re.fullmatch(r"[dgar]\d{1,9}", str(k)) and abs(dx) < 1e5 and abs(dy) < 1e5 and (dx or dy):
            out[str(k)] = (dx, dy)
    return out


def _sposta_nota(p, a, dx, dy):
    """Cambia solo i numeri della posizione: l'aspetto dell'annotazione resta quello che era."""
    m = ~p.transformation_matrix
    dx, dy = dx * m.a + dy * m.c, dx * m.b + dy * m.d
    for chiave in ("Rect", "QuadPoints", "InkList", "L", "Vertices", "CL"):
        t, v = p.parent.xref_get_key(a.xref, chiave)
        if t == "array":
            giro = iter(range(10 ** 7))
            p.parent.xref_set_key(a.xref, chiave, re.sub(r"[+-]?(?:\d+\.?\d*|\.\d+)", lambda x: "%.3f" % (float(x[0]) + (dy if next(giro) % 2 else dx)), v))


def togli(p, codici, mossi=None):
    """Toglie dal file gli oggetti indicati, sposta disegni e annotazioni in «mossi» ({codice: [dx, dy]}), e nient'altro.
    I testi (g, r) li sposta sposta_testi. Restituisce la pagina (riletta)."""
    import fogli
    import pymupdf
    codici = {str(c) for c in codici if re.fullmatch(r"[dga]\d{1,9}", str(c))}
    mossi = {k: v for k, v in _spostamenti(mossi).items() if k not in codici}
    if not codici and not mossi:
        return p
    numeri = lambda k: {int(c[1:]) for c in codici if c[0] == k}
    doc = p.parent
    note, girate, via = numeri("a"), numeri("g"), numeri("d")
    disegni = {int(k[1:]): v for k, v in mossi.items() if k[0] == "d"}
    corse_via, centri_via = set(), []
    if girate:
        righe = _girate(p)
        _, dati, _, corse = _leggi_pagina(p)
        for sue_righe, sue in _gruppi(righe, corse):
            if sue_righe & girate:
                if sue and b"ActualText" not in dati:        # li' il testo e' scritto due volte: ci pensa la cancellazione vera
                    corse_via |= sue
                else:
                    centri_via += [q for k in sue_righe for q in righe[k][1]]
    if via or disegni or corse_via:
        p = _riscrivi(p, via, disegni, corse_via=corse_via)
    da_spostare = {int(k[1:]): v for k, v in mossi.items() if k[0] == "a"}
    if da_spostare:
        for a in _annotazioni(p) + list(p.widgets() or []):
            if a.xref in da_spostare:
                _sposta_nota(p, a, *da_spostare[a.xref])
        p = doc.reload_page(p)
    for x in [a.xref for a in _annotazioni(p) if a.xref in note]:
        for a in _annotazioni(p):
            if a.xref == x:
                p.delete_annot(a)
                break
    if centri_via:
        for x, y in centri_via:
            p.add_redact_annot(pymupdf.Rect(x - .1, y - .1, x + .1, y + .1), fill=False, cross_out=False)
        fogli.ferma_link(p, lambda: p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=0, text=pymupdf.PDF_REDACT_TEXT_REMOVE))
    return p
