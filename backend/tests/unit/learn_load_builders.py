"""Snapshot builders shared by the Learn load, review and check unit tests.

Synthetic ids for the 30 Part III Articles and the eight module slots, and the snapshots a
database would hold before and after a completed load. Nothing here connects anywhere.
"""

from __future__ import annotations

import dataclasses
import uuid
from typing import Any

from scripts.part_iii.articles import EXPECTED_NUMBERS
from scripts.part_iii.learn_artifact import read_learn_artifact
from scripts.part_iii.learn_load import (
    LearnSnapshot,
    StoredArticle,
    StoredModule,
    StoredRelation,
    StoredSource,
)
from scripts.part_iii.source import SOURCE_ROW

LEARN = read_learn_artifact()
SOURCE = uuid.UUID(int=1)
OTHER_SOURCE = uuid.UUID(int=2)
ARTICLE_IDS = {
    number: uuid.uuid5(uuid.NAMESPACE_URL, f"article/{number}") for number in EXPECTED_NUMBERS
}
MODULE_IDS = {order: uuid.uuid5(uuid.NAMESPACE_URL, f"module/{order}") for order in range(1, 9)}
NOT_LINKED = {ARTICLE_IDS[number] for number in ("31", "31D", "32A")}


def _source(**changes: Any) -> StoredSource:
    return dataclasses.replace(StoredSource(SOURCE, str(SOURCE_ROW["checksum"]), ()), **changes)


def _articles() -> dict[str, StoredArticle]:
    return {number: StoredArticle(ARTICLE_IDS[number], number, True) for number in EXPECTED_NUMBERS}


def empty() -> LearnSnapshot:
    """Part III loaded for the approved source; no module and no relation yet."""
    return LearnSnapshot(source=_source(), articles=_articles())


def _module(order: int, **changes: Any) -> StoredModule:
    committed = LEARN.by_order()[order]
    row = StoredModule(
        MODULE_IDS[order], order, committed.title, committed.topic, None, None, "draft"
    )
    return dataclasses.replace(row, **changes)


def _relation(module_id: uuid.UUID, article_id: uuid.UUID, **changes: Any) -> StoredRelation:
    relation = StoredRelation(
        uuid.uuid5(uuid.NAMESPACE_URL, f"{module_id}->{article_id}"),
        "learning_module",
        module_id,
        "article",
        article_id,
        "explains",
    )
    return dataclasses.replace(relation, **changes)


def full() -> LearnSnapshot:
    """What a completed load leaves: the eight modules and their 27 relations."""
    relations = tuple(
        _relation(MODULE_IDS[module.order_index], ARTICLE_IDS[number])
        for module in LEARN.modules
        for number in module.article_numbers
    )
    return LearnSnapshot(
        source=_source(),
        articles=_articles(),
        modules=tuple(_module(order) for order in range(1, 9)),
        relations=relations,
        module_sources=dict.fromkeys(MODULE_IDS.values(), SOURCE),
        article_sources=dict.fromkeys(ARTICLE_IDS.values(), SOURCE),
    )
