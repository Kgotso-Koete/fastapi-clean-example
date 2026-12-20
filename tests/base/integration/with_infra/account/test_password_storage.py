"""
What Postgres holds for a password: a bcrypt hash, never the password (docs/plans/17-security.md,
Step 4g).

SEC.D4.AT.J1.A1, an abuse case: an attacker wants to crack the passwords in a stolen copy of the
database, so that they can log in as its users. Stopped by storing only bcrypt hashes, slow on purpose
at the configured work factor, with a pepper kept outside the database (PASSWORD_PEPPER) mixed into
every one. This test signs up through the real route and reads the row back from Postgres, as the
attacker's copy would show it.

Built before plan 17, so this test passes on its first run: no RED possible.
"""

import httpx2
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.main.config.loader import load_password_hasher_settings
from app.base.outbound.persistence_sqla.mappings.user import users_table
from tests.base.integration.with_infra.account.constants import SIGN_UP_ENDPOINT
from tests.base.integration.with_infra.factories import (
    create_raw_email,
    create_raw_password,
    create_raw_phone_number,
    create_raw_username,
)

pytestmark = pytest.mark.story("SEC.D4.AT.J1.A1")


async def test_a_new_account_stores_a_bcrypt_hash_at_the_configured_work_factor(
    it_client: httpx2.AsyncClient, it_session: AsyncSession
) -> None:
    username = create_raw_username()
    password = create_raw_password()
    response = await it_client.post(
        SIGN_UP_ENDPOINT,
        json={
            "username": username,
            "email": create_raw_email(),
            "phone_number": create_raw_phone_number(),
            "password": password,
        },
    )
    assert response.status_code == 200

    stored = await it_session.scalar(select(users_table.c.password_hash).where(users_table.c.username == username))
    assert stored is not None

    # bcrypt's version and the work factor the app runs with (PASSWORD_WORK_FACTOR, 11 by default),
    # then salt and hash: nothing an attacker can turn back into the password without guessing.
    work_factor = load_password_hasher_settings().WORK_FACTOR
    assert stored.startswith(f"$2b${work_factor:02d}$".encode())
    assert password.encode() not in stored
