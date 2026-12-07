"""PostgreSQL workspace adapter for AIDB canonical schemas (no ase_sqlite or sidecar.json)."""
from __future__ import annotations

from copy import deepcopy
import os
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import text

_ENVELOPE_KEY = "_aidb_pg_envelope"


def redact_pg_url(url: str) -> str:
    """Return scheme://host:port/database without credentials."""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        return urlunsplit((parsed.scheme, f"{host}{port}", parsed.path, "", ""))
    except ValueError:
        return "postgresql://<redacted>"


def resolve_postgres_url(pg_cfg: dict[str, Any]) -> str:
    """Resolve PostgreSQL DSN from url_env (preferred) or explicit url."""
    url_env = pg_cfg.get("url_env")
    if isinstance(url_env, str) and url_env.strip():
        env_name = url_env.strip()
        value = os.environ.get(env_name, "").strip()
        if not value:
            raise ValueError(f"PostgreSQL URL environment variable {env_name!r} is not set")
        return value
    url = pg_cfg.get("url")
    if isinstance(url, str) and url.strip():
        return url.strip()
    raise ValueError("PostgreSQL config must set postgres.url_env or postgres.url")


class PostgresWorkspace:
    """Direct PostgreSQL adapter over AIDB's canonical multi-schema layout."""

    def __init__(self, config: dict[str, Any]):
        from ai_ready_db.database.factory import create_database, repository_bundle

        self.config = config
        pg = config["postgres"]
        self.schemas = [
            (pg.get("schema_clean", "bulk_base_pbe"), False),
            (pg.get("schema_dft_u", "bulk_dft_u_archive"), True),
            (pg.get("schema_pbe_d3", "pbe_d3_archive"), True),
            (pg.get("schema_special_settings", "special_settings_archive"), True),
        ]
        self.engine = create_database(config)
        self.bundle = repository_bundle(config, self.engine)

    def _select_sql(self, schema: str, has_hubbard_col: bool, where_clause: str) -> str:
        hubbard_expr = "c.hubbard_u" if has_hubbard_col else "NULL::jsonb AS hubbard_u"
        tm_expr = "c.has_transition_metal" if has_hubbard_col else "false AS has_transition_metal"
        screening_expr = "c.screening_metadata" if schema != self.config["postgres"].get("schema_dft_u", "bulk_dft_u_archive") else "NULL::jsonb AS screening_metadata"
        return f"""
            SELECT
                s.record_id,
                s.source_dataset,
                s.source_id,
                s.formula_pretty,
                s.formula_reduced,
                s.composition,
                s.elements,
                s.nsites,
                s.volume,
                s.density,
                s.structure_json,
                s.structure_hash,
                c.energy,
                c.energy_per_atom,
                c.forces_json,
                c.stress_json,
                c.stress_unit,
                c.stress_convention,
                c.virial_json,
                c.virial_unit,
                c.magmom_json,
                c.charge_json,
                c.functional,
                c.has_hubbard_u,
                {hubbard_expr},
                {tm_expr},
                c.calculation_type,
                c.calculation_parameters,
                c.source_metadata,
                {screening_expr},
                c.provenance
            FROM {schema}.structures s
            JOIN {schema}.calculations c ON c.structure_id = s.id
            {where_clause}
            ORDER BY c.created_at DESC, s.record_id ASC
        """

    @staticmethod
    def _row_to_record(row: Any, schema: str) -> Any:
        from ai_ready_db.core.material_record import MaterialRecord

        m = row._mapping
        screening = deepcopy(dict(m["screening_metadata"])) if isinstance(m["screening_metadata"], dict) else {}
        envelope = screening.pop(_ENVELOPE_KEY, None)
        if not isinstance(envelope, dict):
            envelope = {}

        source_metadata = deepcopy(dict(m["source_metadata"])) if isinstance(m["source_metadata"], dict) else {}
        source_metadata.setdefault("cloud_schema", schema)
        # Recover envelope from source_metadata fallback if stored in dft_u schema (which lacks screening_metadata).
        meta_env = source_metadata.pop(_ENVELOPE_KEY, None)
        if isinstance(meta_env, dict):
            envelope = {**meta_env, **envelope}

        hubbard_u = m["hubbard_u"]
        if hubbard_u == {} and not m["has_hubbard_u"]:
            hubbard_u = None
        if "hubbard_u" in envelope:
            hubbard_u = envelope["hubbard_u"]

        functional = envelope["functional"] if "functional" in envelope else m["functional"]

        return MaterialRecord(
            record_id=m["record_id"],
            source_dataset=m["source_dataset"],
            source_id=m["source_id"],
            structure=m["structure_json"],
            formula_reduced=m["formula_reduced"],
            formula_pretty=m["formula_pretty"],
            composition=m["composition"] or {},
            elements=list(m["elements"] or []),
            nsites=int(m["nsites"]),
            volume=m["volume"],
            density=m["density"],
            structure_hash=m["structure_hash"],
            energy=m["energy"],
            energy_per_atom=m["energy_per_atom"],
            forces=m["forces_json"],
            stress=m["stress_json"],
            stress_unit=m["stress_unit"],
            stress_convention=m["stress_convention"],
            virial=m["virial_json"],
            virial_unit=m["virial_unit"],
            magmom=m["magmom_json"],
            charge=m["charge_json"],
            functional=functional,
            hubbard_u=hubbard_u,
            has_transition_metal=bool(m["has_transition_metal"]),
            calculation_type=m["calculation_type"],
            calculation_parameters=m["calculation_parameters"] or {},
            source_metadata=source_metadata,
            screening=screening,
            provenance=m["provenance"] or {},
            trajectory_id=envelope.get("trajectory_id"),
            frame_index=envelope.get("frame_index"),
            sampling_type=envelope.get("sampling_type"),
            tags=list(envelope.get("tags") or []),
        )

    def get_record(self, record_id: str) -> Any | None:
        with self.engine.connect() as conn:
            for schema, has_hubbard_col in self.schemas:
                sql = self._select_sql(schema, has_hubbard_col, "WHERE c.record_id = :record_id")
                row = conn.execute(text(sql), {"record_id": record_id}).first()
                if row is not None:
                    return self._row_to_record(row, schema)
        return None

    def select_records(self, filters: dict[str, Any]) -> list[Any]:
        clauses: list[str] = []
        params: dict[str, Any] = {}
        if filters.get("record_id"):
            clauses.append("c.record_id = :record_id")
            params["record_id"] = filters["record_id"]
        if filters.get("source_id"):
            clauses.append("s.source_id = :source_id")
            params["source_id"] = filters["source_id"]
        if filters.get("formula_reduced"):
            clauses.append("s.formula_reduced = :formula_reduced")
            params["formula_reduced"] = filters["formula_reduced"]
        if filters.get("functional"):
            clauses.append("c.functional = :functional")
            params["functional"] = filters["functional"]
        where_clause = ("WHERE " + " AND ".join(clauses)) if clauses else ""

        records: list[Any] = []
        seen: set[str] = set()
        with self.engine.connect() as conn:
            for schema, has_hubbard_col in self.schemas:
                sql = self._select_sql(schema, has_hubbard_col, where_clause)
                for row in conn.execute(text(sql), params).all():
                    rec = self._row_to_record(row, schema)
                    if rec.record_id not in seen:
                        seen.add(rec.record_id)
                        records.append(rec)
        return records

    def write_record(
        self,
        record: Any,
        namespace: str | None = None,
        origin: str | None = None,
        sync_status: str | None = None,
    ) -> str:
        # Preserve optional record attributes not mapped to dedicated PG columns for exact readback.
        to_write = record.copy()
        envelope = {
            "frame_index": record.frame_index,
            "trajectory_id": record.trajectory_id,
            "sampling_type": record.sampling_type,
            "tags": record.tags,
            "hubbard_u": record.hubbard_u,
            "functional": record.functional,
        }
        to_write.screening = {**(to_write.screening or {}), _ENVELOPE_KEY: envelope}
        # dft_u schema does not have a screening_metadata column; stash envelope in source_metadata there.
        if to_write.has_hubbard_u:
            to_write.source_metadata = {**(to_write.source_metadata or {}), _ENVELOPE_KEY: envelope}
        self.bundle.routed.insert_routed_record(to_write)
        return record.record_id

    def count(self) -> int:
        total = 0
        with self.engine.connect() as conn:
            for schema, _ in self.schemas:
                total += int(conn.execute(text(f"SELECT count(*) FROM {schema}.calculations")).scalar_one())
        return total

    def probe(self, *, read_only: bool) -> dict[str, Any]:
        result: dict[str, Any] = {"readable": False, "writable": False}
        clean_schema = self.config["postgres"].get("schema_clean", "bulk_base_pbe")
        with self.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            result["record_count"] = self.count()
            result["readable"] = True
            if not read_only:
                can_insert = bool(
                    conn.execute(
                        text("SELECT has_table_privilege(current_user, :tbl, 'INSERT')"),
                        {"tbl": f"{clean_schema}.calculations"},
                    ).scalar_one()
                )
                result["writable"] = can_insert
        return result
