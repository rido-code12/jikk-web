import os

# Batasi thread OpenBLAS/numpy supaya tidak gagal mengalokasikan memori
# di laptop dengan RAM atau memori virtual yang terbatas.
for _nama in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_nama, "1")

from app import create_app  # noqa: E402

app = create_app()
