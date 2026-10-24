"""Stub for spacy.cli, see argostranslate.networking.cache_spacy.

Only reached when ARGOS_CHUNK_TYPE=SPACY, which trp never uses.
"""


def download(*args, **kwargs):
    raise RuntimeError(
        "trp: vendored 'spacy' stub does not provide model downloads. "
        "trp uses MiniSBD for sentence splitting (ARGOS_CHUNK_TYPE=MINISBD)."
    )
