import pytest
from sqlalchemy.exc import IntegrityError

from app.models.agent import Agent
from app.models.integration_record import IntegrationRecord
from app.models.memory import Memory


def test_session_lifecycle_and_model_creation(db_setup):
    factory = db_setup["factory"]
    session = factory()
    try:
        agent = Agent(agent_id="db-agent", name="DB Agent", type="ai", description="test", active=True)
        session.add(agent)
        session.commit()
        memory = Memory(
            title="Title",
            content="content",
            agent_id="db-agent",
            sync_status="pending",
        )
        session.add(memory)
        session.commit()
        assert memory.agent.agent_id == "db-agent"
        assert len(agent.memories) == 1
    finally:
        session.close()


def test_rollback_discards_uncommitted_data(db_setup):
    factory = db_setup["factory"]
    session = factory()
    session.add(Agent(agent_id="rollback-agent", name="Rollback", type="ai"))
    session.rollback()
    session.close()

    session = factory()
    try:
        assert session.query(Agent).filter_by(agent_id="rollback-agent").count() == 0
    finally:
        session.close()


def test_unique_agent_id_constraint(db_setup):
    factory = db_setup["factory"]
    session = factory()
    session.add(Agent(agent_id="dup-agent", name="One", type="ai"))
    session.commit()
    session.add(Agent(agent_id="dup-agent", name="Two", type="ai"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.close()


def test_memory_agent_foreign_key_enforced(db_setup):
    factory = db_setup["factory"]
    session = factory()
    session.add(Memory(content="orphan", agent_id="does-not-exist", sync_status="pending"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.close()


def test_integration_record_uniqueness(db_setup):
    factory = db_setup["factory"]
    session = factory()
    session.add(IntegrationRecord(source_type="external", external_id="record-1", extra_metadata={}))
    session.commit()
    session.add(IntegrationRecord(source_type="external", external_id="record-1", extra_metadata={}))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.close()


def test_persistence_across_sessions(db_setup):
    factory = db_setup["factory"]
    session = factory()
    session.add(Agent(agent_id="persist-agent", name="Persisted", type="human"))
    session.commit()
    session.close()

    session = factory()
    try:
        found = session.query(Agent).filter_by(agent_id="persist-agent").one()
        assert found.name == "Persisted"
    finally:
        session.close()
