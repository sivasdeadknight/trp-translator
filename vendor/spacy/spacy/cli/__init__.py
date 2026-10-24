# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""Stub for spacy.cli, see argostranslate.networking.cache_spacy.

Only reached when ARGOS_CHUNK_TYPE=SPACY, which trp never uses.
"""


def download(*args, **kwargs):
    raise RuntimeError(
        "trp: vendored 'spacy' stub does not provide model downloads. "
        "trp uses MiniSBD for sentence splitting (ARGOS_CHUNK_TYPE=MINISBD)."
    )
