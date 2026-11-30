"""Public package API for Hiro UST."""

__version__ = "0.6.0"
__author__ = "Ilya Minin (Eli)"

from .core import HiroUSTProcessor
from .config import GeneratorConfig, HiroConfig
from .melody.phrase_engine import MelodyPolicy, PhraseMelodyEngine, PhrasePlan
from .melody import MelodyBrain, SCALES
from .composition import HarmonyPlanner, MelodyConstraintOptimizer, RhythmPlanner
from .score import Score, TimeSignature
from .voice.profile import VocalProfile

__all__ = [
    "__version__",
    "__author__",
    "HiroUSTProcessor",
    "GeneratorConfig",
    "HiroConfig",
    "MelodyPolicy",
    "PhraseMelodyEngine",
    "PhrasePlan",
    "MelodyBrain",
    "SCALES",
    "HarmonyPlanner",
    "MelodyConstraintOptimizer",
    "RhythmPlanner",
    "Score",
    "TimeSignature",
    "VocalProfile",
]
