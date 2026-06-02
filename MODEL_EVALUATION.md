# Model evaluation — IIITH onemtbig v1.0

This document defines how to produce an **official-style benchmark report** for the translation model used by this project, including **BLEU**, **chrF3**, and **COMET-22**.

## Model under test

| Field | Value |
|--------|--------|
| Name | **onemtbig** (general domain) |
| Version | **v1.0** |
| Registry ID | `iiith/onemtbig` |
| Provider | IIIT Hyderabad (LTRC) |
| Runtime | CTranslate2 + SentencePiece (in-process) |
| Weights | `bhashini_iiith-2/onemtbig/models/model_onemtbig/1/` |

## Evaluation scope

Aligned with the product’s **22 scheduled Indian languages** plus English:

### A) English ↔ 22 Indic (44 directions)

- `en →` each of: `as, bn, brx, doi, gu, hi, kn, ks, gom, mai, ml, mni, mr, ne, or, pa, sa, sat, sd, ta, te, ur`
- each Indic language `→ en`

### B) Indic ↔ Indic subset (90 directions)

Representative 10-language set: **hi, bn, gu, mr, ta, te, ml, kn, ur, pa** — all ordered pairs (excluding identity).

**Total: 134 directions** (see `scripts/eval_config.py`).

## Benchmark datasets

| Dataset | Link | Role |
|---------|------|------|
| **IN22-Gen** | https://huggingface.co/datasets/ai4bharat/IN22-Gen | General-domain, 1024 sentences, all 22 Indic + English (primary for full 22-lang coverage) |
| **IN22-Conv** | https://huggingface.co/datasets/ai4bharat/IN22-Conv | Conversational domain (same language coverage) |
| **FLORES-101 devtest** | https://dl.fbaipublicfiles.com/flores101/dataset/flores101_dataset.tar.gz | Standard multilingual MT benchmark (auto-downloaded by script; covers 15 of our 22 languages) |

**IN22 paper:** https://arxiv.org/abs/2305.16307  
**FLORES paper:** https://arxiv.org/abs/2106.03193

## Metrics

| Metric | Tool | Notes |
|--------|------|--------|
| **BLEU** | [sacreBLEU](https://github.com/mjpost/sacrebleu) | Corpus BLEU |
| **chrF3** | sacreBLEU `CHRF(word_order=3)` | chrF++ / chrF3 (morphology-friendly for Indic) |
| **COMET-22** | [Unbabel COMET](https://github.com/Unbabel/COMET) model `Unbabel/wmt22-comet-da` | Reference-based; segment scores averaged to corpus mean |

Decoding settings (document in every report):

- `BHASHINI_BEAM_SIZE` (default **5**)
- `BHASHINI_DEVICE` (`cpu` or `cuda`)
- PII preservation **off** during benchmark (`preserve_pii=False`)

## How to run

```bash
cd /path/to/bhashini
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-eval.txt

# IN22 datasets are GATED on Hugging Face. Two steps required:
#   1. Open each page in a browser while signed in to HF and click "Agree":
#        https://huggingface.co/datasets/ai4bharat/IN22-Gen
#        https://huggingface.co/datasets/ai4bharat/IN22-Conv
#      A confirmation email is sent — wait until access is granted.
#   2. Authenticate the CLI (token from https://huggingface.co/settings/tokens):
#        hf auth login           # or:  huggingface-cli login
#
# FLORES-101 needs no auth (auto-downloaded from Meta).
# COMET-22 weights (~2.3 GB) are downloaded on first use to ~/.cache/huggingface.

export PYTHONPATH="${PWD}/backend:${PWD}"
python scripts/eval_onemtbig.py --output var/eval/onemtbig-v1.0
```

If a dataset request is still pending, the script will **log a warning and skip
the affected direction** instead of crashing — FLORES-only runs are valid.

### Quick smoke test (few sentences, no COMET download)

```bash
python scripts/eval_onemtbig.py \
  --output var/eval/smoke \
  --directions en-hi \
  --datasets IN22-Gen \
  --max-samples 20 \
  --skip-comet
```

### Re-score without re-translating

```bash
python scripts/eval_onemtbig.py --output var/eval/onemtbig-v1.0 --reuse-cache
```

### Options

| Flag | Description |
|------|-------------|
| `--datasets` | `IN22-Gen,IN22-Conv,FLORES-101-devtest` (default: all three) |
| `--directions en-hi hi-en` | Subset only; default = full 134 directions |
| `--max-samples N` | Cap sentences per direction (debug) |
| `--skip-comet` | BLEU + chrF3 only |
| `--device cuda` | GPU inference |
| `--reuse-cache` | Use cached `hypotheses.txt` under output dir |
| `--comet-num-workers N` | DataLoader workers for COMET (default `2`; must be `>=1` on Torch ≥ 2.4) |

## Outputs

Under `--output` (e.g. `var/eval/onemtbig-v1.0/`):

| File | Contents |
|------|----------|
| `results.json` | Full machine-readable results + metadata |
| `results.csv` | Spreadsheet-friendly per-direction scores |
| `SUMMARY.md` | Human-readable summary + table |
| `cache/<dataset>/<src-tgt>/` | `sources.txt`, `hypotheses.txt`, `references.txt` |

## What to put in a formal report

1. **Model identification** (table above)  
2. **Scope** — 134 directions + 3 datasets  
3. **Procedure** — script version, commit hash, hardware, beam size  
4. **Results** — per-direction table from `results.csv`; macro-averages per dataset from `SUMMARY.md`  
5. **Limitations**  
   - Sentence-level MT only (not PDF/layout/format preservation)  
   - FLORES does not cover every scheduled language; IN22 is the primary full-22 benchmark  
   - Manipuri references use **mni_Beng** columns to match the model’s `mn` → `mni_Beng` tag  
   - Published BhashaVerse Table 10 scores are **not** automatically equal to this CT2 checkpoint unless independently verified  

## Related references (not auto-applied scores)

- BhashaVerse ecosystem paper: https://arxiv.org/abs/2412.04351  
- Training corpus: https://huggingface.co/datasets/ltrciiith/bhashik-parallel-corpora-generic  
- Upstream model repo: https://github.com/vmujadia/onemtbig  
