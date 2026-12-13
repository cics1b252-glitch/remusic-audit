import os
import tempfile
from pathlib import Path

# Keep JIT cache in the writable workspace, never inside installed libraries.
# This used to walk a fixed number of levels above this file with an indexed
# parents lookup, which only resolves in a checkout of one exact depth and
# raised IndexError in a shallower one, so the entry point could not start at
# all outside the original directory layout. Deriving the location from the
# system temp directory keeps the same policy and assumes nothing about where
# the repository lives.
cache = Path(tempfile.gettempdir()) / 'instrumental-rebuilder' / 'work' / 'numba_cache'
checkout = Path(__file__).resolve()
if cache == checkout or checkout in cache.parents:
    raise AssertionError("NUMBA_CACHE_DIR must not resolve inside the checkout")
cache.mkdir(parents=True, exist_ok=True)
os.environ.setdefault('NUMBA_CACHE_DIR', str(cache))
from .pipeline import main
main()
