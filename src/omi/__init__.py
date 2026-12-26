"""Experimental Open Mahjong Interoperability reference toolkit."""

from omi.adapters.mjai import export_mjai, import_mjai
from omi.agent import RiichiSession
from omi.copies import audit_copies
from omi.dataset import DatasetExport, build_dataset, iter_dataset, write_dataset
from omi.decisions import audit_learning, iter_decisions, iter_outcomes, iter_transitions
from omi.io import read_record, write_record
from omi.migration import migrate_record
from omi.objective import Objective, chip_ledger, chip_payment
from omi.observation import Observation, iter_visible_events, observe
from omi.replay import Frame, replay
from omi.rules import RuleProfile, riichi_rules
from omi.scoring import MahjongPythonProvider, ScoreRequest, ScoreResult, enrich_scores, score
from omi.scoring_native import NativeScoreResult, ron_ledger
from omi.shapes import audit_shapes
from omi.training import hand_features, iter_teacher_targets, training_bundle
from omi.types import (
    CURRENT_FORMAT_VERSION,
    FORMAT_VERSION,
    ConversionReport,
    Event,
    ExportResult,
    ImportResult,
    Issue,
    MigrationResult,
    NativeRecord,
    OMIError,
    Record,
    RuleSet,
    ValidationReport,
)
from omi.validation import validate, validate_archive

__version__ = "0.3.0b1"

__all__ = [
    "FORMAT_VERSION",
    "CURRENT_FORMAT_VERSION",
    "ConversionReport",
    "DatasetExport",
    "Event",
    "ExportResult",
    "ImportResult",
    "Issue",
    "Frame",
    "MahjongPythonProvider",
    "MigrationResult",
    "NativeRecord",
    "NativeScoreResult",
    "OMIError",
    "Observation",
    "Objective",
    "chip_ledger",
    "chip_payment",
    "Record",
    "RuleSet",
    "RuleProfile",
    "RiichiSession",
    "ScoreRequest",
    "ScoreResult",
    "ValidationReport",
    "audit_copies",
    "audit_shapes",
    "audit_learning",
    "iter_decisions",
    "iter_outcomes",
    "iter_transitions",
    "iter_teacher_targets",
    "hand_features",
    "training_bundle",
    "iter_visible_events",
    "build_dataset",
    "iter_dataset",
    "write_dataset",
    "enrich_scores",
    "export_mjai",
    "import_mjai",
    "migrate_record",
    "observe",
    "read_record",
    "replay",
    "riichi_rules",
    "ron_ledger",
    "score",
    "validate",
    "validate_archive",
    "write_record",
]
