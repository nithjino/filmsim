"""Runs before the programs in the Mac app: numba keeps what it compiles outside of the app, which must not change once it is sealed."""

import os

os.environ.setdefault("NUMBA_CACHE_DIR", os.path.expanduser("~/Library/Caches/filmsim"))
