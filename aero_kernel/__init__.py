"""Aerodynamic calculation kernel of da3Dalus.

Interprets the machine-readable canon model and computes aircraft quantities on request.
The kernel is independent of the application: it never imports from ``app``,
``cad_designer`` or ``scripts`` (ARCHITECTURE ch. 3, test Q9).

The package configures no logging; it only attaches a ``logging.NullHandler`` to the
``aero_kernel`` logger, so handlers and levels are the caller's decision (ARCHITECTURE
ch. 8.14).
"""

import logging

from aero_kernel.api import CachedKernel, compute

# The logger is process-global but the package can be executed more than once (a reload, or
# coverage importing it and dropping it from ``sys.modules``), so attach the handler only once.
_logger = logging.getLogger("aero_kernel")
if not any(isinstance(handler, logging.NullHandler) for handler in _logger.handlers):
    _logger.addHandler(logging.NullHandler())

__all__ = ["CachedKernel", "compute"]

# gh-1502 probe: a kernel-only change, to see the kernel test scope on CI. Not to be merged.
