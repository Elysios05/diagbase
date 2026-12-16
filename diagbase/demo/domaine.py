"""What a domain gives the demo generator (docs/domaines.md §2.2). Leaf module."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DemoSpec:
    # generate(out_dir, n, seed, **options) writes the documents, the ground truth (written
    # and canonical values) and the reference CSV files with their deliberate mistakes.
    # ``Callable[..., Any]``: each domain has its own options (Word share, bundles...).
    generate: Callable[..., Any]
