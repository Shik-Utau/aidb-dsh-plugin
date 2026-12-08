"""Pydantic v2 input schemas for AIDB operations exposed through OAW."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class StatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BindInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    config_path: str | None = Field(
        default=None,
        min_length=1,
        max_length=4096,
        description="External AIDB YAML path for explicit binding. Omit to inspect the card's binding and readiness.",
    )


class QueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conditions: dict[str, Any] = Field(
        description=(
            "Object filters: record_id, formula, elements, functional, calculation_type, "
            "source_dataset, source_id, has_hubbard_u, has_forces, has_stress, domain, "
            "formulas, tags/prototypes, allow_dft_u, limit, structure_role/spacegroup, "
            "target_kelvin. logical_namespace is forbidden."
        ),
    )
    deduplicate: bool = Field(default=True)


class ResultInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_id: str = Field(min_length=1, max_length=256)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=20, ge=1, le=50)


class DetailInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: str | None = Field(default=None, min_length=1, max_length=512)
    result_id: str | None = Field(default=None, min_length=1, max_length=256)
    index: int | None = Field(default=None, ge=1)
    binding_id: str | None = Field(default=None, min_length=1, max_length=256)


class ArchiveVaspInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    directory: str = Field(
        min_length=1,
        max_length=4096,
        description="One user-specified existing VASP output directory inside the workspace.",
    )


class ArchiveBatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    directories: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Explicit list of 1–100 workspace VASP directories, or a single parent directory to scan.",
    )
    parent_directory: str | None = Field(
        default=None,
        min_length=1,
        max_length=4096,
        description="Optional workspace parent directory; recursively discovers subdirectories containing vasprun.xml.",
    )


class ArchiveBatchReceiptInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_id: str | None = Field(default=None, min_length=1, max_length=256)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=20, ge=1, le=50)
    item_index: int | None = Field(default=None, ge=1)
    attempt_offset: int = Field(default=0, ge=0)


class ArchiveBatchRetryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_id: str = Field(min_length=1, max_length=256)
    indices: list[int] | None = Field(
        default=None,
        description="Optional list of unresolved 1-based item positions; omitted retries all unresolved items.",
    )


class RecordVaspTaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_snapshot: dict[str, Any] = Field(
        description=(
            "Object: source {provider, task_id}, domain?, status "
            "(pending/running/succeeded/failed/cancelled/unknown), result_dir?."
        ),
    )


class ExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    formats: list[Literal["extxyz", "poscar", "html", "temperature"]] = Field(
        min_length=1,
        description="Requested export formats; duplicates are removed.",
    )
    record_id: str | None = Field(default=None, min_length=1, max_length=512)
    result_id: str | None = Field(default=None, min_length=1, max_length=256)
    index: int | None = Field(default=None, ge=1)
    binding_id: str | None = Field(default=None, min_length=1, max_length=256)


class PrepareFinetuneInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: str = Field(min_length=1, max_length=256)
    filter: dict[str, Any] | None = Field(
        default=None,
        description="Optional elements, formulas, functional, allow_dft_u and tags filters.",
    )
    model: str | None = Field(default=None, min_length=1, max_length=4096)
    branch: str | None = Field(default=None, min_length=1, max_length=256)
    steps: int | None = Field(default=None, ge=1)
    confirm: Literal["skip"] | None = Field(
        default=None,
        description="Only 'skip' is supported; omitted requires explicit confirmation.",
    )


class ConfirmFinetuneInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_id: str = Field(min_length=1, max_length=256)
