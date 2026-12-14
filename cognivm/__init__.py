"""CogniVM: local, user-controlled memory for personal assistants."""

from .action_index import DefaultImpactAnalyzer, ImpactAnalyzer
from .engine import CogniVM
from .preferences import PreferenceMemory
from .correction_memory import CorrectionEvent, CorrectionRegister, ProcedureRecord
from .privacy import (
    EffectiveScopePolicy,
    ExposureContext,
    OnDevicePrivacyDetector,
    PrivacyAction,
    PrivacyAssessment,
    PrivacyDomain,
    PrivacyLevel,
)
from .types import (
    CognitiveEntry,
    CompiledKVPage,
    EpistemicStatus,
    ExactFact,
    MemoryEvent,
    MemoryTier,
    Modality,
    RecallBundle,
    ScopeHeader,
    ScratchpadEntry,
    TrustTier,
    UnlearningCandidate,
    UnlearningReport,
)

__all__ = [
    "CogniVM",
    "PreferenceMemory",
    "CorrectionEvent",
    "CorrectionRegister",
    "ProcedureRecord",
    "DefaultImpactAnalyzer",
    "ImpactAnalyzer",
    "CognitiveEntry",
    "CompiledKVPage",
    "EpistemicStatus",
    "ExactFact",
    "MemoryEvent",
    "MemoryTier",
    "Modality",
    "RecallBundle",
    "ScopeHeader",
    "ScratchpadEntry",
    "TrustTier",
    "UnlearningCandidate",
    "UnlearningReport",
    "EffectiveScopePolicy",
    "ExposureContext",
    "OnDevicePrivacyDetector",
    "PrivacyAction",
    "PrivacyAssessment",
    "PrivacyDomain",
    "PrivacyLevel",
]

__version__ = "0.1.0"
