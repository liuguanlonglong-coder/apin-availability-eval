# -*- coding: utf-8 -*-
"""E5 runner entrypoint: inject precision hint via shim, then use frozen P5 runner mechanics."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import e5_prompt_shim  # noqa: F401  (registers sys.modules['p2_prompts'])
import p5_runner

if __name__ == '__main__':
    p5_runner.main()
