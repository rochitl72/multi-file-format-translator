"""IIITH onemtbig — SentencePiece + CTranslate2 (same logic as bhashini_iiith-2 Triton `model.py`)."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .languages import normalize_lang

# ISO keys accepted by the bundled model (subset of `iso_to_internal` in upstream).
iso_to_internal: dict[str, str] = {
    "as": "asm_Beng",
    "asm": "asm_Beng",
    "aw": "awa_Deva",
    "awa": "awa_Deva",
    "bn": "ben_Beng",
    "ben": "ben_Beng",
    "bh": "bho_Deva",
    "bho": "bho_Deva",
    "br": "bra_Deva",
    "bra": "bra_Deva",
    "bx": "brx_Deva",
    "brx": "brx_Deva",
    "doi": "doi_Deva",
    "go": "gom_Deva",
    "gom": "gom_Deva",
    "gn": "gon_Deva",
    "gon": "gon_Deva",
    "gu": "guj_Gujr",
    "guj": "guj_Gujr",
    "hi": "hin_Deva",
    "hin": "hin_Deva",
    "hg": "hingh_Deva",
    "hingh": "hingh_Deva",
    "hc": "hoc_Wara",
    "hoc": "hoc_Wara",
    "kn": "kan_Knda",
    "kan": "kan_Knda",
    "ks": "kas_Arab",
    "kas": "kas_Arab",
    "ka": "kas_Deva",
    "kh": "kha_Latn",
    "kha": "kha_Latn",
    "lu": "lus_Latn",
    "lus": "lus_Latn",
    "ma": "mai_Deva",
    "mai": "mai_Deva",
    "mg": "mag_Deva",
    "mag": "mag_Deva",
    "ml": "mal_Mlym",
    "mal": "mal_Mlym",
    "mr": "mar_Deva",
    "mar": "mar_Deva",
    "mn": "mni_Beng",
    "mni": "mni_Beng",
    "np": "npi_Deva",
    "npi": "npi_Deva",
    "or": "ory_Orya",
    "ory": "ory_Orya",
    "pa": "pan_Guru",
    "pan": "pan_Guru",
    "sa": "san_Deva",
    "san": "san_Deva",
    "st": "sat_Olck",
    "sat": "sat_Olck",
    "si": "sin_Sinh",
    "sin": "sin_Sinh",
    "sn": "snd_Arab",
    "snd": "snd_Arab",
    "ta": "tam_Taml",
    "tam": "tam_Taml",
    "tc": "tcy_Knda",
    "tcy": "tcy_Knda",
    "te": "tel_Telu",
    "tel": "tel_Telu",
    "ur": "urd_Arab",
    "urd": "urd_Arab",
    "en": "eng_Latn",
    "eng": "eng_Latn",
    "xr": "xnr_Deva",
    "xnr": "xnr_Deva",
}

familymap: dict[str, str] = {
    "asm_Beng": "Magadhi",
    "awa_Deva": "CentralIndic",
    "ben_Beng": "Magadhi",
    "bho_Deva": "Magadhi",
    "bra_Deva": "CentralIndic",
    "brx_Deva": "TibetoBurman",
    "doi_Deva": "WesternIndic",
    "eng_Latn": "WestGermanic",
    "gom_Deva": "Maharashtri",
    "gon_Deva": "Dravidian",
    "guj_Gujr": "WesternIndic",
    "hin_Deva": "CentralIndic",
    "hingh_Deva": "CentralIndic",
    "hoc_Wara": "AustroAsiatic",
    "kan_Knda": "Dravidian",
    "kas_Arab": "WesternIndic",
    "kas_Deva": "WesternIndic",
    "kha_Latn": "AustroAsiatic",
    "lus_Latn": "TibetoBurman",
    "mag_Deva": "Magadhi",
    "mai_Deva": "Magadhi",
    "mal_Mlym": "Dravidian",
    "mar_Deva": "Maharashtri",
    "mni_Beng": "TibetoBurman",
    "npi_Deva": "CentralIndic",
    "ory_Orya": "Magadhi",
    "pan_Guru": "WesternIndic",
    "san_Deva": "Vedic",
    "sat_Olck": "AustroAsiatic",
    "sin_Sinh": "Maharashtri",
    "snd_Arab": "WesternIndic",
    "tam_Taml": "Dravidian",
    "tcy_Knda": "Dravidian",
    "tel_Telu": "Dravidian",
    "urd_Arab": "CentralIndic",
    "xnr_Deva": "CentralIndic",
}

# Our scheduled-language ISO codes that differ from onemt short keys.
_CANONICAL_TO_ONEMT_KEY: dict[str, str] = {
    "ne": "np",  # Nepali
    "sd": "sn",  # Sindhi (Arabic script in model)
}


def onemt_lang_key(code: str) -> str:
    """Map `languages.normalize_lang` ISO to a key present in `iso_to_internal`."""
    iso = normalize_lang(code)
    return _CANONICAL_TO_ONEMT_KEY.get(iso, iso)


def assert_onemt_supports(iso: str) -> str:
    k = onemt_lang_key(iso)
    if k not in iso_to_internal:
        raise ValueError(
            f"Language {iso!r} is not supported by the IIITH onemtbig model. "
            f"Example supported ISO codes: en, hi, ta, te, bn, kn, ml, mr, gu, ur, pa, or, as, …"
        )
    return k


def default_model_version_dir() -> Path:
    override = os.environ.get("BHASHINI_IIITH_ONEMT_DIR")
    if override:
        return Path(override).expanduser().resolve()
    from .paths import IIITH_ONEMTBIG_VERSION_DIR

    return IIITH_ONEMTBIG_VERSION_DIR


def add_family(lang: str) -> str:
    return familymap[lang] + "+" + lang


def get_model_inputs(
    source_text: str,
    sl: str,
    tl: str,
    sp,
    max_input_subwords: int = 254,
) -> list[list[str]]:
    """Return one or more SentencePiece token lists for CT2, with language-control prefix."""
    model_inputs: list[list[str]] = []
    if source_text == "":
        return model_inputs
    while True:
        nsl = iso_to_internal[sl]
        ntl = iso_to_internal[tl]
        model_input = sp.encode(
            f"###Translate$${add_family(nsl)}-to-{add_family(ntl)}### {source_text}",
            out_type=str,
        )
        if len(model_input) <= max_input_subwords:
            model_inputs.append(model_input)
            break
        latest_end_positions = [
            i for i, m in enumerate(model_input) if ("." in m or "?" in m or "!" in m) and i <= max_input_subwords
        ]
        if latest_end_positions:
            latest_end_position = latest_end_positions[-1]
            model_inputs.append(model_input[: latest_end_position + 1])
            source_text = sp.decode(model_input[latest_end_position + 1 :])
        else:
            if len(model_input) > max_input_subwords:
                model_inputs.append(model_input[:max_input_subwords])
                source_text = sp.decode(model_input[max_input_subwords:])
            else:
                model_inputs.append(model_input)
                break
    return model_inputs


def split_into_sentence_chunks(text: str, max_sentences: int = 5) -> list[str]:
    sentences = re.split(r"(?<=[।.])\s+", text.strip())
    chunks = [" ".join(sentences[i : i + max_sentences]) for i in range(0, len(sentences), max_sentences)]
    return [chunk.strip() for chunk in chunks if chunk.strip()]
