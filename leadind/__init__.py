"""leadind — orchestration for the Thai leading-indicator discovery pipeline.

This package is the *orchestration* layer only. It builds around, and never
reimplements, the existing project assets:
  - extract.py   (data fetching)
  - pipeline.py  (quantitative scoring, run_pair)
  - econ-theory-kb / quant-interpretation-kb / crisis-events-kb (knowledge)
  - crisis-events-kb/spike_detect.py (episode detection)
"""

__version__ = "0.1.0"
