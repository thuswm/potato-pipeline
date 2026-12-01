"""Pipeline data model and the ``*.apb.json`` file format (spec 01 §3.2, §3.5)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Final, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

from apb.units import UnitSystem

#: Version of the file layout (spec 12 §3.4). 2 (round 9): groups, connector bends and the
#: connector style (spec 15 §3.3.6); files of version 1 are read and written as 2.
SCHEMA_VERSION: Final = 2
PIPELINE_SUFFIX: Final = ".apb.json"


def new_id(prefix: str = "b") -> str:
    """Return a short unique ID, e.g. ``"b3f9a1c2"``."""
    return f"{prefix}{uuid.uuid4().hex[:8]}"


class _Model(BaseModel):
    """Base model: unknown keys are rejected so that typos in files are found."""

    model_config = ConfigDict(extra="forbid")


class PortRef(_Model):
    """Reference to a port of a block instance."""

    block: str
    port: str

    def __str__(self) -> str:
        return f"{self.block}.{self.port}"


class BlockInstance(_Model):
    """A block placed in a pipeline."""

    id: str = Field(default_factory=new_id)
    type_id: str
    type_version: int = 1
    label: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    position: tuple[float, float] = (0.0, 0.0)
    notes: str = ""


class Connection(_Model):
    """A connector from an output port to an input port."""

    id: str = Field(default_factory=lambda: new_id("c"))
    source: PortRef
    target: PortRef
    name: str = Field(
        default="", description="Name of the value at a multiple input, e.g. a report item"
    )
    bend: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Layout only: position of the vertical part of a right-angled connector, "
        "as a fraction of the way from the output to the input (None: half way; spec 15 §3.2)",
    )

    @model_serializer(mode="wrap")
    def _drop_default_bend(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave ``bend`` out of the file while it is not set (short, diff-friendly files)."""
        data: dict[str, Any] = handler(self)
        if data.get("bend") is None:
            data.pop("bend", None)
        return data


class Group(_Model):
    """Blocks shown as one group block on the canvas (spec 15 §3.3). Layout only.

    The pipeline stays flat: blocks and connections do not change when they are grouped, so
    the engine ignores groups (CS-27).
    """

    id: str = Field(default_factory=lambda: new_id("g"))
    name: str = "Group"
    position: tuple[float, float] = (0.0, 0.0)
    blocks: list[str] = Field(default_factory=list, description="Ids of the blocks inside")
    exposed: list[PortRef] = Field(
        default_factory=list,
        description="Output ports inside that are ports of the group block even while "
        "nothing outside uses them (*Use outside the group…*)",
    )


class PipelineMetadata(_Model):
    """Descriptive data of a pipeline."""

    title: str = ""
    author: str = ""
    created: str = ""
    description: str = ""


class PipelineSettings(_Model):
    """Pipeline-wide settings."""

    default_unit_system: UnitSystem = UnitSystem.SI_MM
    connector_style: Literal["curved", "right_angled"] = Field(
        default="curved",
        description="How connectors are drawn (layout only; spec 15 §3.2). Files without it "
        "keep curved connectors; new pipelines of the GUI start right-angled.",
    )


class PipelineModel(_Model):
    """A complete pipeline: blocks, connections, variables and settings."""

    schema_version: int = SCHEMA_VERSION
    metadata: PipelineMetadata = Field(default_factory=PipelineMetadata)
    settings: PipelineSettings = Field(default_factory=PipelineSettings)
    variables: dict[str, Any] = Field(default_factory=dict)
    blocks: list[BlockInstance] = Field(default_factory=list)
    connections: list[Connection] = Field(default_factory=list)
    groups: list[Group] = Field(default_factory=list)
    macros: list[dict[str, Any]] = Field(
        default_factory=list, description="Reserved for macro blocks (later version)."
    )

    @field_validator("schema_version", mode="before")
    @classmethod
    def _known_schema(cls, value: Any) -> Any:
        """Refuse files written by a newer tool with a clear message (spec 12 §3.4).

        Older layouts are read and upgraded: the returned version is always the current one.
        """
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"unknown file schema {value!r}")
        if value > SCHEMA_VERSION:
            msg = (
                f"made with a newer Potato Pipeline (file schema {value}, this version reads "
                f"schema {SCHEMA_VERSION}); please update"
            )
            raise ValueError(msg)
        return SCHEMA_VERSION

    @model_validator(mode="after")
    def _check_groups(self) -> PipelineModel:
        """Group members must be blocks of the pipeline, each in at most one group."""
        known = {b.id for b in self.blocks}
        seen: set[str] = set()
        for group in self.groups:
            for block_id in group.blocks:
                if block_id not in known:
                    raise ValueError(f"group {group.name!r}: no block with id {block_id!r}")
                if block_id in seen:
                    raise ValueError(f"block {block_id!r} is in more than one group")
                seen.add(block_id)
        return self

    def block(self, block_id: str) -> BlockInstance:
        """Return the block instance with the given ID.

        Raises:
            KeyError: If there is no such block.
        """
        for b in self.blocks:
            if b.id == block_id:
                return b
        raise KeyError(f"No block with id {block_id!r}")

    def add_block(
        self, type_id: str, *, label: str = "", block_id: str | None = None, **params: Any
    ) -> BlockInstance:
        """Append a block instance (convenience for scripts and tests).

        Args:
            type_id: Block type.
            label: Display label.
            block_id: Explicit ID (default: generated).
            **params: Block parameters.

        Returns:
            The new block instance.
        """
        inst = BlockInstance(
            type_id=type_id, label=label, params=params, **({"id": block_id} if block_id else {})
        )
        self.blocks.append(inst)
        return inst

    def connect(self, source: str, target: str, name: str = "") -> Connection:
        """Append a connection given as ``"block.port"`` strings.

        Args:
            source: Output port, e.g. ``"b1.table"``.
            target: Input port, e.g. ``"b2.table"``.
            name: Name of the value at a multiple input (default: derived from the source).

        Returns:
            The new connection.
        """
        s_block, s_port = source.split(".", 1)
        t_block, t_port = target.split(".", 1)
        conn = Connection(
            source=PortRef(block=s_block, port=s_port),
            target=PortRef(block=t_block, port=t_port),
            name=name,
        )
        self.connections.append(conn)
        return conn

    def to_json(self) -> str:
        """Serialise to pretty-printed JSON (stable key order, diff-friendly)."""
        data = self.model_dump(mode="json")
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"

    @classmethod
    def from_json(cls, text: str) -> PipelineModel:
        """Parse a pipeline from JSON text.

        Raises:
            pydantic.ValidationError: If the content does not match the schema.
        """
        return cls.model_validate_json(text)


def load_pipeline(path: Path) -> PipelineModel:
    """Read a pipeline file.

    Args:
        path: ``*.apb.json`` file.

    Returns:
        The pipeline.
    """
    return PipelineModel.from_json(path.read_text(encoding="utf-8"))


def save_pipeline(pipeline: PipelineModel, path: Path) -> None:
    """Write a pipeline file (UTF-8, LF line endings).

    Args:
        pipeline: Pipeline to save.
        path: Target file.
    """
    path.write_text(pipeline.to_json(), encoding="utf-8", newline="\n")
