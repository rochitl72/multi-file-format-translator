import os
import shutil
from pathlib import Path

import requests
import zipfile
from tqdm import tqdm

# Define URLs and paths
MODEL_URL = (
    "https://vandanresearch.sgp1.digitaloceanspaces.com/bhashaverse-models/"
    "machine-translation/onemtbig/iiith-onemtbig.zip"
)
MODEL_DIR = "models"
MODEL_ZIP = "iiith-onemtbig.zip"


def download_model() -> None:
    """Downloads the model zip file with progress bar."""
    if not os.path.exists(MODEL_ZIP):
        print(f"Downloading model from {MODEL_URL}...")

        response = requests.get(MODEL_URL, stream=True)
        total_size = int(response.headers.get("content-length", 0))

        with open(MODEL_ZIP, "wb") as file, tqdm(
            desc="Downloading Model",
            total=total_size,
            unit="B",
            unit_scale=True,
            unit_divisor=1024,
        ) as bar:
            for chunk in response.iter_content(chunk_size=1024):
                if chunk:
                    file.write(chunk)
                    bar.update(len(chunk))

        print("Model downloaded successfully.")
    else:
        print("Model zip already exists. Skipping download.")


def extract_model() -> None:
    """Extracts the model zip into `models/` (Triton-style layout with weights)."""
    if not os.path.exists(MODEL_DIR):
        os.makedirs(MODEL_DIR)

    print("Extracting model files...")
    with zipfile.ZipFile(MODEL_ZIP, "r") as zip_ref:
        zip_ref.extractall(MODEL_DIR)

    # Zip layout is models/iiith-onemtbig/model_onemtbig/1/; the bhashini app
    # expects models/model_onemtbig/1/ (see backend/bhashini_translate/paths.py).
    src = Path(MODEL_DIR) / "iiith-onemtbig" / "model_onemtbig" / "1"
    dst = Path(MODEL_DIR) / "model_onemtbig" / "1"
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        (dst / "ct2_model").mkdir(parents=True, exist_ok=True)
        for name in ("onemtbig_spm.model",):
            shutil.copy2(src / name, dst / name)
        for name in ("model.bin", "config.json", "shared_vocabulary.json"):
            p = src / "ct2_model" / name
            if p.is_file():
                shutil.copy2(p, dst / "ct2_model" / name)
        print(f"Synced weights to {dst}/")
    else:
        print(f"Warning: expected extract path missing: {src}")

    print(f"Model ready under {dst}/ (BHASHINI default).")


if __name__ == "__main__":
    download_model()
    extract_model()
