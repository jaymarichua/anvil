from __future__ import annotations

from dataclasses import dataclass, field

from anvil.receipts import canonical_json, sha256_hex
from anvil.types import JsonObject, JsonValue

GENESIS_HASH = "0" * 64


@dataclass(frozen=True)
class LedgerEntry:
    seq: int
    prev_hash: str
    payload: JsonObject
    entry_hash: str

    def to_json(self) -> JsonObject:
        return {
            "seq": self.seq,
            "prev_hash": self.prev_hash,
            "payload": self.payload,
            "entry_hash": self.entry_hash,
        }


def compute_entry_hash(seq: int, prev_hash: str, payload: JsonObject) -> str:
    material = f"{seq}|{prev_hash}|{canonical_json(payload)}"
    return sha256_hex(material)


@dataclass
class HashChainLedger:
    """Append-only SHA-256 hash chain. Mutation of a committed entry is detectable."""

    _entries: list[LedgerEntry] = field(default_factory=list)

    @property
    def entries(self) -> tuple[LedgerEntry, ...]:
        return tuple(self._entries)

    @property
    def tip_hash(self) -> str:
        if not self._entries:
            return GENESIS_HASH
        return self._entries[-1].entry_hash

    def append(self, payload: JsonObject) -> LedgerEntry:
        seq = len(self._entries) + 1
        prev = self.tip_hash
        entry = LedgerEntry(
            seq=seq,
            prev_hash=prev,
            payload=payload,
            entry_hash=compute_entry_hash(seq, prev, payload),
        )
        self._entries.append(entry)
        return entry

    def verify(self) -> tuple[bool, str]:
        prev = GENESIS_HASH
        for index, entry in enumerate(self._entries, start=1):
            if entry.seq != index:
                return False, f"sequence gap at {index}"
            if entry.prev_hash != prev:
                return False, f"prev_hash mismatch at seq {entry.seq}"
            expected = compute_entry_hash(entry.seq, entry.prev_hash, entry.payload)
            if entry.entry_hash != expected:
                return False, f"entry_hash mismatch at seq {entry.seq}"
            prev = entry.entry_hash
        return True, "ok"

    def tamper(self, seq: int, payload: JsonObject) -> None:
        """Replace a payload without recomputing hashes. Used only by audit tests."""
        if seq < 1 or seq > len(self._entries):
            raise IndexError(f"no ledger entry at seq {seq}")
        current = self._entries[seq - 1]
        self._entries[seq - 1] = LedgerEntry(
            seq=current.seq,
            prev_hash=current.prev_hash,
            payload=payload,
            entry_hash=current.entry_hash,
        )

    def export(self) -> list[JsonValue]:
        return [entry.to_json() for entry in self._entries]
