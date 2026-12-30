from __future__ import annotations

from typing import Literal, TypeAlias

JsonValue: TypeAlias = (
    bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"] | None
)
JsonObject: TypeAlias = dict[str, JsonValue]

Decision: TypeAlias = Literal["ALLOW", "HOLD_FOR_APPROVAL", "DENY"]
ConnectDecision: TypeAlias = Literal["CONTINUE", "STEP_UP", "TRANSFER_HUMAN", "DENY"]
