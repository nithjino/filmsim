# only the kinds of compression that TIFF pictures have, the others are three quarters of its 38 MB
from importlib.util import find_spec

needed = ("ccitt", "deflate", "imcd", "jpeg", "jpeg8", "jpeg2k", "jpegxl", "jpegxr", "lerc", "lzma", "shared", "shared_cython", "webp", "zlib", "zstd")
hiddenimports = [f"imagecodecs._{n}" for n in needed if find_spec(f"imagecodecs._{n}")]
