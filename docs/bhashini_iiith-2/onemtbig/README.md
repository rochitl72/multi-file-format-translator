# onemtbig: Indian Subcontinent machine translation (IIITH / Bhashaverse)

## How this folder is used in the **bhashini** repo

The **translation app does not use Docker or Triton by default**. When you run the CLI or backend on your Mac (or any host), Python loads **CTranslate2** + **SentencePiece** directly from disk (`backend/bhashini_translate/translator.py`). The model runs **in the same process** as your app, on **CPU or GPU** of that machine (`BHASHINI_DEVICE`, default `cpu`).

The **Dockerfiles** that used to live here were only for an **optional** upstream workflow: packaging the same weights for **NVIDIA Triton Inference Server** on a GPU server. That path is redundant for this project and has been removed to avoid confusion.

## Model bundle (what you must keep)

Weights for inference live here:

`models/model_onemtbig/1/`

- `onemtbig_spm.model` — SentencePiece tokenizer  
- `ct2_model/` — CTranslate2 checkpoint (`model.bin`, etc.)

Point the app at this directory with **`BHASHINI_IIITH_ONEMT_DIR`** (absolute path to the `1` folder), or rely on the default in `backend/bhashini_translate/paths.py`.

## Download weights

From this directory:

```bash
python download_models.py
```

That downloads `iiith-onemtbig.zip` (if missing) and extracts under `models/`. Align the result with `model_onemtbig/1/` as in this tree, or set `BHASHINI_IIITH_ONEMT_DIR` to your extracted `1` folder.

## Model information

- **Model ID**: onemtbig
- **Version**: v1.0
- **Name**: onemtbig (general domain)
- **Description**: Transformer-based multilingual translation (many Indic pairs in one checkpoint).  
- **Upstream repository**: [github.com/vmujadia/onemtbig](https://github.com/vmujadia/onemtbig) (full Triton/Docker/training material may live there).

## Training stack (reference)

- fairseq 0.12.2
- torch 2.4.0+cu121

## Supported languages (ISO → internal tags)

Same mapping as in `backend/bhashini_translate/iiith_onemtbig.py` (derived from IIITH). Representative rows:

| ISO | Internal |
|-----|----------|
| as | asm_Beng |
| bn | ben_Beng |
| en | eng_Latn |
| gu | guj_Gujr |
| hi | hin_Deva |
| kn | kan_Knda |
| ml | mal_Mlym |
| mr | mar_Deva |
| or | ory_Orya |
| pa | pan_Guru |
| ta | tam_Taml |
| te | tel_Telu |
| ur | urd_Arab |

See the original long table in git history or upstream README for all 36 directions.

## Data

Built with **[Bhashik Parallel Corpora - Generic](https://huggingface.co/datasets/ltrciiith/bhashik-parallel-corpora-generic)**.

## License

CC BY-NC 4.0.

## Ownership

**IIIT Hyderabad** — NLP-MT Lab, LTRC. Contributors include Vandan Mujadia and Dipti Misra Sharma. Acknowledgments: Himangy, Bhashini.
