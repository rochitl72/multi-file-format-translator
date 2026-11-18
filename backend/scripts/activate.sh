# Shared-server environment: everything lives under one folder.
#   <MFT_HOME>/env       Python 3.11 + Node 20 + pip packages
#   <MFT_HOME>/model     translation weights (onemtbig/…)
#   <MFT_HOME>/tools     tesseract binary + tessdata + micromamba
# Source this from ~/.bashrc:  source <MFT_HOME>/activate.sh
BASE="${MFT_HOME:-/home/virtal_envs/multi-file-format-translator}"
export MAMBA_ROOT_PREFIX="$BASE/mamba-root"
export PATH="$BASE/env/bin:$BASE/tools/bin:$PATH"
export TESSDATA_PREFIX="$BASE/tools/tessdata"
SP="$BASE/env/lib/python3.11/site-packages/nvidia"
export LD_LIBRARY_PATH="$SP/cublas/lib:$SP/cudnn/lib:${LD_LIBRARY_PATH:-}"
export BHASHINI_IIITH_ONEMT_DIR="$BASE/model/onemtbig/models/model_onemtbig/1"
