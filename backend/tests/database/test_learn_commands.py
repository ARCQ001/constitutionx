"""The Learn module commands against the suite's test database — ADR 0013 (A9, A10; addendum
R1–R7).

These run the real commands, which commit: the module load and its ``--dry-run`` and
``--expect-no-changes``, applying reviews (and rolling back every decision when one fails),
and the read-only validator. The URL is the suite's ``TEST_DATABASE_URL``, passed
explicitly: never the application's ``DATABASE_URL``. Every Learn, review and Part III row,
and every synthetic ``*@example.test`` account, is removed before and after each test, so the
Part III command tests can still clear their own rows. Reviewers and decisions are
synthetic fixtures, never the Content Reviewer's.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.sql.expression import Executable

import scripts.apply_learn_module_reviews as apply_cli
import scripts.load_learn_modules as load_cli
import scripts.load_part_iii as part_iii_cli
import scripts.validate_learn_modules as validate_cli
from app.db.models.content import (
    Article,
    ContentRelation,
    ContentReview,
    ContentSource,
    LearningModule,
)
from app.db.models.enums import ContentType, RelationType, UserStatus, VerificationStatus
from app.db.models.identity import User
from scripts.part_iii import learn_review
from scripts.part_iii.db import session_scope
from scripts.part_iii.learn_ledger import LearnLedgerEntry
from scripts.part_iii.learn_review import LearnReviewPlan
from tests.database.factories import PLACEHOLDER_HASH
from tests.database.test_learn_review import NOW, REVIEWER, decision, rejection

SYNTHETIC = "%@example.test"


async def _clear(url: str) -> None:
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.begin() as connection:
            await connection.execute(delete(ContentReview))
            await connection.execute(delete(ContentRelation))
            await connection.execute(delete(LearningModule))
            await connection.execute(delete(Article))
            await connection.execute(delete(ContentSource))
            await connection.execute(delete(User).where(User.email.like(SYNTHETIC)))
    finally:
        await engine.dispose()


@pytest.fixture
def url(migrated_url: SecretStr) -> Iterator[str]:
    raw = migrated_url.get_secret_value()
    asyncio.run(_clear(raw))
    yield raw
    asyncio.run(_clear(raw))


async def _counts(url: str) -> tuple[int, int, int, int]:
    """(modules, relations touching a module, module review rows, verified modules)."""
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            modules = await connection.scalar(select(func.count()).select_from(LearningModule))
            relations = await connection.scalar(
                select(func.count())
                .select_from(ContentRelation)
                .where(
                    (ContentRelation.from_type == ContentType.LEARNING_MODULE)
                    | (ContentRelation.to_type == ContentType.LEARNING_MODULE)
                )
            )
            reviews = await connection.scalar(
                select(func.count())
                .select_from(ContentReview)
                .where(ContentReview.content_type == ContentType.LEARNING_MODULE)
            )
            verified = await connection.scalar(
                select(func.count())
                .select_from(LearningModule)
                .where(LearningModule.verification_status == VerificationStatus.VERIFIED)
            )
            return int(modules or 0), int(relations or 0), int(reviews or 0), int(verified or 0)
    finally:
        await engine.dispose()


def counts(url: str) -> tuple[int, int, int, int]:
    return asyncio.run(_counts(url))


async def _execute(url: str, *statements: Executable) -> None:
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with AsyncSession(engine) as session, session.begin():
            for statement in statements:
                await session.execute(statement)
    finally:
        await engine.dispose()


def execute(url: str, *statements: Executable) -> None:
    asyncio.run(_execute(url, *statements))


async def _reviewer(url: str, status: UserStatus) -> uuid.UUID:
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with AsyncSession(engine) as session, session.begin():
            user = User(email=REVIEWER, password_hash=PLACEHOLDER_HASH, status=status)
            session.add(user)
            await session.flush()
            return user.id
    finally:
        await engine.dispose()


def loaded(url: str) -> None:
    assert part_iii_cli.main([], url=url) == 0
    assert load_cli.main([], url=url) == 0


def reviewable(url: str, status: UserStatus = UserStatus.ACTIVE) -> uuid.UUID:
    """Everything loaded, every Part III Article verified, one synthetic reviewer."""
    loaded(url)
    reviewer = asyncio.run(_reviewer(url, status))
    execute(
        url,
        update(Article)
        .where(Article.part == "III")
        .values(
            verification_status=VerificationStatus.VERIFIED,
            reviewer_id=reviewer,
            reviewed_at=datetime(2026, 10, 4, 9, 0, 0, tzinfo=UTC),
        ),
    )
    return reviewer


def ledger(tmp_path: Path, *entries: LearnLedgerEntry) -> str:
    path = tmp_path / "learn_modules.jsonl"
    path.write_text("".join(f"{entry.model_dump_json()}\n" for entry in entries), encoding="utf-8")
    return str(path)


def apply(*args: str, url: str) -> int:
    return apply_cli.main(list(args), url=url, clock=lambda: NOW)


def validate(*args: str, url: str) -> int:
    return validate_cli.main(list(args), url=url, clock=lambda: NOW)


# ------------------------------------------------------------------- loading


def test_a_dry_run_writes_nothing(url: str) -> None:
    assert part_iii_cli.main([], url=url) == 0

    assert load_cli.main(["--dry-run"], url=url) == 0
    assert counts(url) == (0, 0, 0, 0)
    assert load_cli.main(["--expect-no-changes"], url=url) == 1  # all eight still to load
    assert counts(url) == (0, 0, 0, 0)


def test_the_load_is_idempotent(url: str) -> None:
    loaded(url)
    assert counts(url) == (8, 27, 0, 0)

    assert load_cli.main([], url=url) == 0
    assert load_cli.main(["--expect-no-changes"], url=url) == 0
    assert counts(url) == (8, 27, 0, 0)


def test_the_load_needs_part_iii_first(url: str) -> None:
    assert load_cli.main([], url=url) == 1
    assert counts(url) == (0, 0, 0, 0)


def test_a_conflict_writes_nothing_even_where_inserts_were_due(url: str) -> None:
    loaded(url)
    execute(
        url,
        update(LearningModule).where(LearningModule.order_index == 1).values(title="Generals"),
        delete(ContentRelation).where(
            ContentRelation.from_id.in_(
                select(LearningModule.id).where(LearningModule.order_index == 8)
            )
        ),
        delete(LearningModule).where(LearningModule.order_index == 8),
    )
    assert counts(url) == (7, 23, 0, 0)

    assert load_cli.main([], url=url) == 1
    assert counts(url) == (7, 23, 0, 0)  # module 8 is not inserted beside the conflict


async def test_a_read_only_session_refuses_a_module_write(url: str) -> None:
    with pytest.raises(DBAPIError, match="read-only"):
        async with session_scope(url, read_only=True) as session:
            session.add(
                ContentRelation(
                    from_type=ContentType.LEARNING_MODULE,
                    from_id=uuid.uuid4(),
                    to_type=ContentType.ARTICLE,
                    to_id=uuid.uuid4(),
                    relation_type=RelationType.EXPLAINS,
                )
            )
            await session.flush()


# ------------------------------------------------------------------- applying reviews


def test_check_dry_run_apply_and_apply_again(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reviewable(url)
    path = ledger(tmp_path, rejection(7), decision(7), decision(1))

    assert apply("--check", "--ledger", path, url=url) == 0
    assert apply("--dry-run", "--ledger", path, url=url) == 0
    assert counts(url) == (8, 27, 0, 0)
    assert apply("--ledger", path, url=url) == 0
    assert counts(url) == (8, 27, 6, 2)
    capsys.readouterr()

    assert apply("--ledger", path, url=url) == 0
    assert "decisions to apply: 0" in capsys.readouterr().out
    assert counts(url) == (8, 27, 6, 2)  # no duplicate review row


def test_a_failure_rolls_back_every_decision(
    url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reviewable(url)
    real = learn_review.apply_learn_reviews

    async def failing(session: AsyncSession, plan: LearnReviewPlan) -> int:
        await real(session, LearnReviewPlan(decisions=plan.pending[:1]))  # the first is written
        raise RuntimeError("synthetic failure after the first decision")

    monkeypatch.setattr(apply_cli, "apply_learn_reviews", failing)

    with pytest.raises(RuntimeError, match="synthetic failure"):
        apply("--ledger", ledger(tmp_path, decision(1), decision(7)), url=url)
    assert counts(url) == (8, 27, 0, 0)  # the first decision went with the transaction


def test_a_problem_applies_nothing(url: str, tmp_path: Path) -> None:
    reviewable(url)

    stale = ledger(tmp_path, decision(1), decision(7, review_sha256="0" * 64))
    assert apply("--ledger", stale, url=url) == 1
    assert counts(url) == (8, 27, 0, 0)


def test_an_inactive_reviewer_cannot_apply(url: str, tmp_path: Path) -> None:
    reviewable(url, UserStatus.DISABLED)

    assert apply("--ledger", ledger(tmp_path, decision(7)), url=url) == 1
    assert counts(url) == (8, 27, 0, 0)


# ------------------------------------------------------------------- the validator


def test_the_validator_fails_before_any_load(url: str, tmp_path: Path) -> None:
    assert validate("--ledger", str(tmp_path / "absent.jsonl"), url=url) == 1


def test_the_validator_passes_a_load_and_writes_nothing(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    loaded(url)
    before = counts(url)

    assert validate("--ledger", str(tmp_path / "absent.jsonl"), url=url) == 0
    assert "OK: Learn modules valid" in capsys.readouterr().out
    assert counts(url) == before


def test_the_validator_passes_applied_reviews(url: str, tmp_path: Path) -> None:
    reviewable(url)
    path = ledger(tmp_path, rejection(7), decision(7))
    assert apply("--ledger", path, url=url) == 0

    assert validate("--ledger", path, url=url) == 0


def test_the_validator_flags_a_review_outside_the_ledger(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reviewer = reviewable(url)
    execute(
        url,
        update(LearningModule)
        .where(LearningModule.order_index == 3)
        .values(
            verification_status=VerificationStatus.VERIFIED, reviewer_id=reviewer, reviewed_at=NOW
        ),
    )
    before = counts(url)

    assert validate("--ledger", str(tmp_path / "absent.jsonl"), url=url) == 1
    out = capsys.readouterr().out
    assert "FAILED: 1" in out and "module 3: its stored status" in out
    assert counts(url) == before


def test_the_validator_enforces_r3(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reviewable(url)
    path = ledger(tmp_path, decision(7))
    assert apply("--ledger", path, url=url) == 0
    execute(
        url,
        update(Article)
        .where(Article.number == "31B")
        .values(verification_status=VerificationStatus.DRAFT, reviewer_id=None, reviewed_at=None),
    )
    capsys.readouterr()

    assert validate("--ledger", path, url=url) == 1
    assert "module 7: verified, but Article 31B is not verified and unsuperseded (R3)" in (
        capsys.readouterr().out
    )
