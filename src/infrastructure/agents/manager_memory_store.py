"""Native filesystem backends cannot bypass the dedicated memory approval path."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from langgraph.store.base import BaseStore, GetOp, ListNamespacesOp, Op, PutOp, SearchOp

from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_memory import MEMORY_NAMESPACE, MEMORY_RECEIPT_NAMESPACE

_PROTECTED = frozenset({MEMORY_NAMESPACE, MEMORY_RECEIPT_NAMESPACE})


class ProtectedManagerMemoryStore(BaseStore):
    def __init__(self, store: BaseStore) -> None:
        self._store = store

    @staticmethod
    def _validate(ops: list[Op]) -> None:
        for op in ops:
            namespace = (
                op.namespace
                if isinstance(op, GetOp | PutOp)
                else op.namespace_prefix
                if isinstance(op, SearchOp)
                else ()
            )
            if namespace and namespace[0] in _PROTECTED:
                raise PermissionDenied("store memory requires its dedicated owner tools")

    @staticmethod
    def _filter(ops: list[Op], results: list[Any]) -> list[Any]:
        for index, op in enumerate(ops):
            if isinstance(op, ListNamespacesOp):
                results[index] = [
                    namespace
                    for namespace in results[index]
                    if namespace and namespace[0] not in _PROTECTED
                ]
            elif isinstance(op, SearchOp):
                results[index] = [
                    item
                    for item in results[index]
                    if item.namespace and item.namespace[0] not in _PROTECTED
                ]
        return results

    def batch(self, ops: Iterable[Op]) -> list[Any]:
        operations = list(ops)
        self._validate(operations)
        return self._filter(operations, self._store.batch(operations))

    async def abatch(self, ops: Iterable[Op]) -> list[Any]:
        operations = list(ops)
        self._validate(operations)
        return self._filter(operations, await self._store.abatch(operations))
