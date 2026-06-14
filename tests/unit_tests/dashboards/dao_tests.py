# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.

from collections.abc import Iterator

import pytest
from pytest_mock import MockerFixture
from sqlalchemy.orm.session import Session


@pytest.fixture
def session_with_data(session: Session) -> Iterator[Session]:
    from superset.models.dashboard import Dashboard

    engine = session.get_bind()
    Dashboard.metadata.create_all(engine)  # pylint: disable=no-member

    dashboard_obj = Dashboard(
        id=100,
        dashboard_title="test_dashboard",
        slug="test_slug",
        slices=[],
        published=True,
    )

    session.add(dashboard_obj)
    session.commit()
    yield session
    session.rollback()


def test_add_favorite(session: Session) -> None:
    from superset.daos.dashboard import DashboardDAO

    dashboard = DashboardDAO.find_by_id(100, skip_base_filter=True)
    if not dashboard:
        return
    assert len(DashboardDAO.favorited_ids([dashboard])) == 0

    DashboardDAO.add_favorite(dashboard)
    assert len(DashboardDAO.favorited_ids([dashboard])) == 1

    DashboardDAO.add_favorite(dashboard)
    assert len(DashboardDAO.favorited_ids([dashboard])) == 1


def test_remove_favorite(session: Session) -> None:
    from superset.daos.dashboard import DashboardDAO

    dashboard = DashboardDAO.find_by_id(100, skip_base_filter=True)
    if not dashboard:
        return
    assert len(DashboardDAO.favorited_ids([dashboard])) == 0

    DashboardDAO.add_favorite(dashboard)
    assert len(DashboardDAO.favorited_ids([dashboard])) == 1

    DashboardDAO.remove_favorite(dashboard)
    assert len(DashboardDAO.favorited_ids([dashboard])) == 0

    DashboardDAO.remove_favorite(dashboard)
    assert len(DashboardDAO.favorited_ids([dashboard])) == 0


def test_get_by_id_or_slug_dedupes_owners_and_roles(
    session: Session, mocker: MockerFixture
) -> None:
    """
    `get_by_id_or_slug` outer-joins both the (many-to-many) owners and roles
    relationships. With multiple owners/roles the join fans out to several rows
    per dashboard. The 2.0-style ``scalars().one_or_none()`` must keep the legacy
    ``Query`` behaviour of de-duplicating entities (via ``.unique()``); otherwise
    it raises ``MultipleResultsFound`` and the dashboard fails to load.
    """
    from flask_appbuilder.security.sqla.models import Role, User

    from superset import security_manager
    from superset.daos.dashboard import DashboardDAO
    from superset.models.dashboard import Dashboard

    engine = session.get_bind()
    Dashboard.metadata.create_all(engine)  # pylint: disable=no-member

    owners = [
        User(
            username=f"owner_{i}",
            first_name=f"Owner{i}",
            last_name="Test",
            email=f"owner_{i}@example.com",
        )
        for i in range(2)
    ]
    roles = [Role(name=f"role_{i}") for i in range(2)]

    dashboard_obj = Dashboard(
        id=200,
        dashboard_title="multi_owner_dashboard",
        slug="multi_owner_slug",
        slices=[],
        published=True,
        owners=owners,
        roles=roles,
    )
    session.add(dashboard_obj)
    session.commit()

    # Admin short-circuits DashboardAccessFilter (the outer joins still run), and
    # we bypass the per-object access check which needs a full security context.
    mocker.patch.object(security_manager, "is_admin", return_value=True)
    mocker.patch.object(security_manager, "raise_for_access")

    dashboard = DashboardDAO.get_by_id_or_slug(200)

    assert isinstance(dashboard, Dashboard)
    assert dashboard.id == 200
    # Sanity check the fan-out condition actually existed for this query.
    assert len(dashboard.owners) == 2
    assert len(dashboard.roles) == 2
