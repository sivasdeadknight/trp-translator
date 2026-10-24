# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""trp vendored stub for the real `stanza` package.

argostranslate imports stanza unconditionally at module import time, but at
runtime only uses it when a translation package bundles its own stanza SBD
model. trp always runs with ARGOS_CHUNK_TYPE=MINISBD, so stanza code is never
executed -- but the import must succeed.

Installing the real stanza would drag in torch (gigabytes) and slow every CLI
invocation down by seconds. This stub keeps `import stanza` cheap. If some
future argostranslate version actually calls stanza.Pipeline, this stub fails
loudly instead of silently misbehaving.
"""

__version__ = "1.10.1"


class Pipeline:  # noqa: N818 - mirrors real stanza's API name
    def __init__(self, *args, **kwargs):
        raise RuntimeError(
            "trp: vendored 'stanza' stub does not provide a real Pipeline. "
            "trp uses MiniSBD for sentence splitting; install the full "
            "argostranslate stack if you need stanza."
        )
