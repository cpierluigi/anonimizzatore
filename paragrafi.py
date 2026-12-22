"""I paragrafi di un PDF. Nel file ci sono solo righe staccate: qui si capisce quali vanno insieme, e si riscrivono
andando a capo da sole. Ogni lettera tiene il suo aspetto (grassetti, colori, misure diverse nello stesso paragrafo)."""
import re

_PUNTO = re.compile(r"^(?:[•◦▪▫‣●○■□–—\-*·]|\d{1,3}[.)]|[a-zA-Z][.)])(?=\s|$)")
_CAMPI = ("font", "dim", "colore", "grassetto", "corsivo")


def taglia(c):
    """[[testo, stile], …]. Le lunghezze dei tratti sono quelle del browser, che conta le lettere rare per due."""
    dati, out, i = str(c.get("testo") or "").encode("utf-16-le", "surrogatepass"), [], 0
    for n, s in c.get("tratti") or []:
        out.append([dati[i:i + 2 * int(n)].decode("utf-16-le", "replace"), int(s)])
        i += 2 * int(n)
    return out


def _linee(righe, numeri):
    """Le righe come si vedono: piu' pezzi con la stessa base. None al posto di quelle che sembrano righe di tabella."""
    gruppi = []
    for n in numeri:
        r = righe[n]
        if gruppi and abs(righe[gruppi[-1][-1]]["base"] - r["base"]) < .4 * r["dim"]:
            gruppi[-1].append(n)
        else:
            gruppi.append([n])
    out = []
    for g in gruppi:
        g.sort(key=lambda n: righe[n]["rect"][0])
        p = [righe[n] for n in g]
        capo = max(p, key=lambda r: len(r["testo"]))
        buchi = [b["rect"][0] - a["rect"][2] for a, b in zip(p, p[1:])]
        primo = 1 if len(p) > 1 and _PUNTO.fullmatch(p[0]["testo"].strip()) else 0
        tabella = any(v > 1.6 * capo["dim"] for v in buchi[primo:]) or any(abs(r["base"] - capo["base"]) > .6 for r in p)
        out.append({"n": g, "x0": p[0]["rect"][0], "x1": max(r["rect"][2] for r in p), "base": capo["base"], "dim": capo["dim"],
                    "testo": "".join(r["testo"] for r in p), "tabella": tabella,
                    "parola": max(1, len(p[0]["testo"].split(" ")[0])) * (p[0]["rect"][2] - p[0]["rect"][0]) / max(1, len(p[0]["testo"]))})
    return out


def _vanno_insieme(g, b, destra):
    """La riga b continua il paragrafo g?"""
    a, d = g[-1], b["dim"]
    passo = b["base"] - a["base"]
    if a["tabella"] or b["tabella"] or abs(a["dim"] - d) > .1 * d or not .9 * d < passo < 2.1 * d:
        return False
    if len(g) > 1 and abs(passo - (a["base"] - g[-2]["base"])) > .08 * d + .3:
        return False
    if b["x0"] >= a["x1"] or b["x1"] <= a["x0"] or _PUNTO.match(b["testo"].strip()):
        return False
    if abs(a["x0"] + a["x1"] - b["x0"] - b["x1"]) < 3 and abs(a["x0"] - b["x0"]) > 3:
        return True                                          # al centro
    if abs(a["x1"] - b["x1"]) < 1.5 and abs(a["x0"] - b["x0"]) > 3 * d:
        return True                                          # a destra
    if a["x1"] + .3 * d + b["parola"] < destra - .5:
        return False                                         # la prima parola ci stava ancora: li' il paragrafo finiva
    sinistra = g[1]["x0"] if len(g) > 1 else a["x0"]
    return b["x0"] <= sinistra + (.8 * d if len(g) > 1 or not _PUNTO.match(a["testo"].strip()) else 4 * d)


def _paragrafo(righe, g):
    sin, des = [r["x0"] for r in g], [r["x1"] for r in g]
    largo = lambda v: max(v) - min(v)
    d = g[0]["dim"]
    punto = _PUNTO.match(g[0]["testo"].strip())
    if largo(sin) > 3 and largo([a + b for a, b in zip(sin, des)]) < 3:
        allinea = 1
    elif largo(des) < 1.5 and largo(sin) > 3 and (largo(sin[1:]) > 1.5 or len(g) == 2 and sin[0] - sin[1] > 3 * d):
        allinea = 2
    else:
        allinea = 3 if len(g) > 2 and largo(des[:-1]) < 1 else 0
    x0, x1 = (min(sin[1:]) if allinea in (0, 3) else min(sin)), max(des)
    duro = x1 - x0 < 15 * d                                   # indirizzi, intestazioni strette: ogni riga resta com'e'
    testo, mappa, stili = "", [], []

    def stile(n):
        r = righe[n]
        s = {"riga": n, **{k: r[k] for k in _CAMPI}}
        for i, t in enumerate(stili):
            if righe[t["riga"]]["carattere"] == r["carattere"] and all(t[k] == s[k] for k in _CAMPI):
                return i
        stili.append(s)
        return len(stili) - 1
    capo, rientro = None, sin[0] - x0 if allinea in (0, 3) else 0
    for i, linea in enumerate(g):
        for j, n in enumerate(linea["n"]):
            r, t, s = righe[n], righe[n]["testo"], stile(n)
            if i == j == 0 and punto and sin[1] > sin[0] + 2 and allinea in (0, 3):
                capo = {"testo": punto[0], "x": sin[0], "stile": s}
                t, rientro = t.strip()[punto.end():].lstrip(), 0
            elif capo and i == 0:
                t = t if testo else t.lstrip()
            if j and testo and not testo.endswith((" ", "\n")) and not t.startswith(" ") \
                    and r["rect"][0] - righe[linea["n"][j - 1]]["rect"][2] > .15 * r["dim"]:
                testo, mappa = testo + " ", mappa + [mappa[-1]]
            elif i and not j and testo:
                if duro:
                    testo, mappa = testo + "\n", mappa + [mappa[-1]]
                elif testo.endswith("-") and testo[-2:-1].isalpha() and t[:1].islower():
                    testo, mappa = testo[:-1], mappa[:-1]      # parola spezzata a fine riga
                elif not testo.endswith(" "):
                    testo, mappa = testo + " ", mappa + [mappa[-1]]
            testo, mappa = testo + t, mappa + [s] * len(t)
    tratti = []
    for lettera, s in zip(testo, mappa):
        if not tratti or tratti[-1][1] != s:
            tratti.append([0, s])
        tratti[-1][0] += 1 + (ord(lettera) > 0xffff)
    if not testo.strip():
        return None
    return {"indici": [n for linea in g for n in linea["n"]], "x0": x0, "x1": x1 + (1 if allinea == 0 else 0), "base": g[0]["base"],
            "passo": (g[-1]["base"] - g[0]["base"]) / (len(g) - 1), "quante": len(g),
            "rect": [min(sin), min(righe[n]["rect"][1] for n in g[0]["n"]), x1, max(righe[n]["rect"][3] for n in g[-1]["n"])],
            "allinea": allinea, "rientro": rientro if abs(rientro) > .5 else 0, "capo": capo, "testo": testo, "tratti": tratti, "stili": stili}


def trova(righe):
    """I paragrafi di almeno due righe. «righe» viene da modifica._righe."""
    blocchi, out = {}, []
    for n, r in enumerate(righe):
        blocchi.setdefault(r["blocco"], []).append(n)
    for numeri in blocchi.values():
        gruppi = []
        linee = _linee(righe, numeri)
        for b in linee:
            if gruppi:
                a = gruppi[-1][-1]
                destra = max(x["x1"] for x in linee if not x["tabella"] and abs(x["x0"] - a["x0"]) < 4 * a["dim"] or x is a)
                if _vanno_insieme(gruppi[-1], b, destra):
                    gruppi[-1].append(b)
                    continue
            gruppi.append([b])
        out += [x for g in gruppi if len(g) > 1 for x in [_paragrafo(righe, g)] if x]
    return out


# ---------------------------------------------------------------- scrittura

def _a_capo(pezzi, largo, x0x1, rientro):
    """Va a capo con le misure vere del carattere. pezzi = [[testo, stile]] di tutto il paragrafo."""
    righe, ora, usato = [], [], 0
    posto = lambda: x0x1 - (rientro if not righe else 0)
    parole = []                                               # ogni parola e' una lista di pezzi, con gli spazi in coda
    for testo, s in pezzi:
        for t in re.findall(r"\n|[^\s]+|[^\S\n]+", testo):
            if t == "\n":
                parole.append(None)
            elif parole and parole[-1] and (t.isspace() or not parole[-1][-1][0][-1:].isspace()):
                parole[-1].append([t, s])
            else:
                parole.append([[t, s]])
    for w in parole:
        if w is None:
            righe.append({"p": ora, "fine": True})
            ora, usato = [], 0
            continue
        netta = sum(largo(t, s) for t, s in w if not t.isspace())
        if ora and usato + netta > posto() + .01:
            righe.append({"p": ora, "fine": False})
            ora, usato = [], 0
        ora, usato = ora + w, usato + sum(largo(t, s) for t, s in w)
    return righe + [{"p": ora, "fine": True}]


def _pulita(riga, quanti):
    p = [[str(t).replace("\n", ""), int(s)] for t, s in riga.get("p") or [] if 0 <= int(s) < quanti]
    while p and not p[-1][0].rstrip():
        p.pop()
    if p:
        p[-1][0] = p[-1][0].rstrip()
    return {"p": p, "fine": bool(riga.get("fine"))}


def scrivi(p, c, font, colori, numero):
    """font e colori: uno per stile. numero(chiave, minimo, massimo, altrimenti) legge un valore controllato."""
    import pymupdf
    x0, x1 = numero("x0", -5000, 5000, 0), numero("x1", -5000, 5000, 100)
    base, passo, rientro = numero("base", -5000, 5000, 0), numero("passo", 1, 900, 14), numero("rientro", -500, 500, 0)
    dim = [min(300, max(2, float(s.get("dim") or 12))) for s in c["stili"]]
    largo = lambda t, s: font[s].text_length(t, dim[s])
    righe = [_pulita(r, len(font)) for r in list(c.get("righe") or [])[:2000]]
    spazio = x1 - x0

    def misure(r, i):
        posto = spazio - (rientro if i == 0 else 0)
        return posto, sum(largo(t, s) for t, s in r["p"]), sum(t.count(" ") for t, _ in r["p"])
    # la pagina misura con il carattere del PC: se quello vero e' molto diverso si va a capo di nuovo
    piene = [(posto, usato, spazi, max((dim[s] for _, s in r["p"]), default=12)) for i, r in enumerate(righe) if r["p"] for posto, usato, spazi in [misure(r, i)]]
    corte = [u / q for (q, u, _, _), r in zip(piene, [r for r in righe if r["p"]]) if not r["fine"]]
    if any(u - .12 * d * k > q * 1.01 and k for q, u, k, d in piene) or len(corte) > 1 and sum(corte) / len(corte) < .86:
        pezzi = taglia(c)
        if "".join(t for t, _ in pezzi) == str(c.get("testo") or "") and all(0 <= s < len(font) for _, s in pezzi):
            righe = [_pulita(r, len(font)) for r in _a_capo(pezzi, largo, spazio, rientro)]
    penne = []                                                # una dopo l'altra: cosi' il testo resta nell'ordine giusto

    def metti(x, y, t, s):
        k = (id(font[s]), dim[s], colori[s])
        if not penne or penne[-1][0] != k:
            penne.append((k, pymupdf.TextWriter(p.rect), colori[s]))
        penne[-1][1].append((x, y), t, font=font[s], fontsize=dim[s])
    capo = c.get("capo")
    if capo and 0 <= int(capo.get("stile", -1)) < len(font) and str(capo.get("testo") or "").strip():
        metti(float(capo["x"]), base, str(capo["testo"])[:20] + " ", int(capo["stile"]))
    for i, r in enumerate(righe):
        if not r["p"]:
            continue
        posto, usato, spazi = misure(r, i)
        d, extra = max(dim[s] for _, s in r["p"]), 0
        if spazi and (c.get("allinea") == 3 and not r["fine"] or usato > posto):
            extra = max(-.15 * d, min((posto - usato) / spazi, 1.5 * d))
        x = x0 + (rientro if i == 0 else 0)
        if c.get("allinea") in (1, 2):
            x += (posto - usato - extra * spazi) * c["allinea"] / 2
        for t, s in r["p"]:
            for w in re.findall(r"[^ ]* |[^ ]+", t) if extra else [t]:
                if w:
                    metti(x, base + i * passo, w, s)
                    x += largo(w, s) + (extra if w.endswith(" ") and extra else 0)
    for _, tw, colore in penne:
        tw.write_text(p, color=colore)
