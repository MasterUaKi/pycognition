# File: src/pycognition/__init__.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Root package exports for the PyCognition neuro-symbolic cognitive runtime (v1.5.0).
# DE: Hauptpaket-Exporte für die neuro-symbolische kognitive Laufzeitumgebung PyCognition (v1.5.0).

from pycognition.engine.runtime import CognitiveRuntime
from pycognition.schemas import (
    CognitiveTrack,
    ExecutionResult,
    ExecutionStatus,
    RoutingDecision,
    SkillSignature,
    Task,
)

__version__ = "1.5.0"
__author__ = "Oleh Riabtsev"
__license__ = "LGPL-3.0-or-later"

__all__ = [
    "CognitiveRuntime",
    "CognitiveTrack",
    "ExecutionResult",
    "ExecutionStatus",
    "RoutingDecision",
    "SkillSignature",
    "Task",
]
