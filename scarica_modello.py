"""Scarica il modello OpenAI Privacy Filter nella cartella 'modello' (serve internet una volta sola)."""
import shutil
from pathlib import Path
from huggingface_hub import snapshot_download

dest = Path(__file__).resolve().parent / "modello"
if (dest / "config.json").exists():
    print("Il modello c'e' gia':", dest)
else:
    print("Scarico il modello da Hugging Face (openai/privacy-filter): qualche GB, pazienza...")
    tmp = dest.with_name("modello_scaricamento")
    snapshot_download(repo_id="openai/privacy-filter", local_dir=str(tmp), allow_patterns=["original/*"])
    shutil.move(str(tmp / "original"), str(dest))
    shutil.rmtree(tmp, ignore_errors=True)
    print("Fatto:", dest)
