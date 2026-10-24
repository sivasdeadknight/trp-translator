# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""trp vendored stub for the real `spacy` package.

argostranslate imports spacy in a try/except (optional) and only *uses* it for
the SpaCy sentence-splitting path (ARGOS_CHUNK_TYPE=SPACY). trp always runs
with ARGOS_CHUNK_TYPE=MINISBD, so spacy code is never executed. Installing the
real spacy adds ~100MB of dependencies and slow imports to every CLI call.

The stub exists so `import spacy` succeeds and fails loudly if ever used.
"""

__version__ = "0.0.0"


def load(*args, **kwargs):
    raise RuntimeError(
        "trp: vendored 'spacy' stub does not provide a real pipeline. "
        "trp uses MiniSBD for sentence splitting (ARGOS_CHUNK_TYPE=MINISBD)."
    )
