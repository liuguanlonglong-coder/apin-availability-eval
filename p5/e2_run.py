# -*- coding: utf-8 -*-
"""E2 runner entrypoint: inject forced-answer hint via shim, then use frozen P5 runner mechanics."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import e2_prompt_shim  # noqa: F401  (registers sys.modules['p2_prompts'])
import p5_runner

if __name__ == '__main__':
    p5_runner.main()
