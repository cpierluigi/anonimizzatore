"""Lingue dell'OCR di riserva (Tesseract): quali sono installate, quali usare, e scaricarne di nuove.
Il motore principale e' in lettore.py e conosce gia' le lingue con l'alfabeto latino, il cinese e il giapponese.

I file delle lingue stanno in tessdata/ accanto al programma. Sono i modelli «best» di Tesseract
(i piu' precisi), presi dal sito ufficiale del progetto su GitHub. Scaricare una lingua e' l'unico
momento in cui serve internet: si scarica solo il file della lingua, nessun documento lascia il computer.
"""
import json
import os
import re
import threading
import urllib.request
from pathlib import Path

CARTELLA = Path(__file__).resolve().parent
TESSDATA = CARTELLA / "tessdata"
SCELTA = CARTELLA / "lingue_ocr.json"
URL = "https://github.com/tesseract-ocr/tessdata_best/raw/main/{}.traineddata"
PREDEFINITE = ["ita", "eng"]

# lingue piu' utili a scuola (famiglie e documenti): codice Tesseract -> nome
LINGUE = {
    "ita": "Italiano", "eng": "Inglese", "fra": "Francese", "deu": "Tedesco", "spa": "Spagnolo",
    "por": "Portoghese", "ron": "Romeno", "sqi": "Albanese", "ukr": "Ucraino", "rus": "Russo",
    "pol": "Polacco", "ara": "Arabo", "chi_sim": "Cinese (semplificato)", "urd": "Urdu",
    "ben": "Bengalese", "hin": "Hindi", "pan": "Punjabi", "tgl": "Filippino (tagalog)",
    "srp_latn": "Serbo (latino)", "hrv": "Croato", "slv": "Sloveno", "nld": "Olandese",
    "tur": "Turco", "ell": "Greco", "lat": "Latino", "fas": "Persiano", "bul": "Bulgaro",
    "mkd": "Macedone", "kor": "Coreano", "jpn": "Giapponese", "vie": "Vietnamita",
}
_lock = threading.Lock()
_in_corso = {}          # codice -> {"fatto": byte scaricati, "totale": byte}


def installate():
    if not TESSDATA.exists():
        return []
    return sorted(p.stem for p in TESSDATA.glob("*.traineddata") if p.stat().st_size > 100_000)


def scelte():
    """Le lingue da usare (solo quelle installate). L'italiano c'e' sempre, se installato."""
    try:
        voluto = json.loads(SCELTA.read_text(encoding="utf-8")).get("lingue", PREDEFINITE)
        if not isinstance(voluto, list):
            voluto = PREDEFINITE
    except Exception:
        voluto = PREDEFINITE
    ci_sono = set(installate())
    usate = [c for c in dict.fromkeys(["ita"] + [str(c) for c in voluto]) if c in ci_sono]
    return usate or sorted(ci_sono)[:1]


def stringa():
    """Per PyMuPDF/Tesseract, es. «ita+eng+ron»."""
    return "+".join(scelte()) or "ita"


def elenco():
    ci_sono, usate = set(installate()), set(scelte())
    import lettore
    comprese = lettore.CONOSCIUTE if lettore.pronto() else set()
    codici = list(LINGUE) + sorted(c for c in ci_sono if c not in LINGUE)
    return {"lingue": [{"codice": c, "nome": LINGUE.get(c, c), "installata": c in ci_sono, "usata": c in usate,
                        "compresa": c in comprese,
                        "scarico": _in_corso.get(c)} for c in codici],
            "cartella": str(TESSDATA)}


def scegli(codici):
    if not isinstance(codici, list) or not all(isinstance(c, str) for c in codici):
        raise ValueError("Scelta delle lingue non valida.")
    ci_sono = set(installate())
    codici = [c for c in dict.fromkeys(["ita"] + codici) if c in ci_sono]
    if len(codici) > 6:
        raise ValueError("Scegli al massimo 6 lingue insieme: con troppe lingue l'OCR diventa lento e sbaglia di piu'.")
    tmp = SCELTA.with_suffix(".tmp")
    tmp.write_text(json.dumps({"lingue": codici}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, SCELTA)
    return elenco()


def scarica(codice):
    """Scarica una lingua (alcuni MB) e la attiva. Scrive prima su .tmp: un download interrotto non rovina nulla."""
    if not re.fullmatch(r"[a-z]{3}(_[a-z]+)?", codice or "") or codice not in LINGUE:
        raise ValueError("Lingua sconosciuta.")
    with _lock:
        if codice in _in_corso:
            raise ValueError("Sto gia' scaricando questa lingua: aspetta.")
        _in_corso[codice] = {"fatto": 0, "totale": 0}
    TESSDATA.mkdir(exist_ok=True)
    destinazione = TESSDATA / f"{codice}.traineddata"
    tmp = TESSDATA / f"{codice}.traineddata.tmp"
    try:
        req = urllib.request.Request(URL.format(codice), headers={"User-Agent": "anonimizzatore-locale"})
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            _in_corso[codice]["totale"] = int(r.headers.get("Content-Length") or 0)
            while True:
                pezzo = r.read(256 * 1024)
                if not pezzo:
                    break
                f.write(pezzo)
                _in_corso[codice]["fatto"] += len(pezzo)
        if tmp.stat().st_size < 100_000:
            raise ValueError("il file scaricato e' troppo piccolo")
        _prova(tmp, codice)
        os.replace(tmp, destinazione)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise ValueError(f"Non sono riuscito a scaricare la lingua {LINGUE[codice]} ({e}). "
                         "Controlla la connessione a internet e riprova.") from e
    finally:
        _in_corso.pop(codice, None)
    return scegli(scelte() + [codice])


def _prova(file, codice):
    """Controllo che Tesseract riesca davvero a usare il file (non un errore HTML o un file a meta')."""
    import shutil
    import tempfile
    import pymupdf
    with tempfile.TemporaryDirectory() as cartella:
        shutil.copy(file, Path(cartella) / f"{codice}.traineddata")
        d = pymupdf.open()
        p = d.new_page(width=200, height=60)
        p.insert_text((10, 35), "Prova 123", fontsize=18)
        p.get_textpage_ocr(language=codice, dpi=150, full=True, tessdata=cartella)
