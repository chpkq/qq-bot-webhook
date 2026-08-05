from app.database import Database


def create_database(tmp_path):
    database = Database(str(tmp_path / "qq-bot.db"))
    database.connect()
    database.initialize()
    return database


def test_register_binding_is_idempotent_and_rejects_conflicts(tmp_path):
    database = create_database(tmp_path)

    created = database.register_binding("app-1", "123456", "openid-1")
    unchanged = database.register_binding("app-1", "123456", "openid-1")
    qq_conflict = database.register_binding("app-1", "123456", "openid-2")
    openid_conflict = database.register_binding("app-1", "654321", "openid-1")

    assert created.status == "created"
    assert unchanged.status == "unchanged"
    assert qq_conflict.status == "qq_conflict"
    assert openid_conflict.status == "openid_conflict"
    assert database.get_user_openid("app-1", "123456") == "openid-1"
    assert database.get_user_openid("app-1", "654321") is None

    database.close()


def test_bindings_are_scoped_to_bot_app_id(tmp_path):
    database = create_database(tmp_path)

    database.register_binding("app-1", "123456", "openid-1")
    database.register_binding("app-2", "123456", "openid-2")

    assert database.get_user_openid("app-1", "123456") == "openid-1"
    assert database.get_user_openid("app-2", "123456") == "openid-2"

    database.close()


def test_event_deduplication(tmp_path):
    database = create_database(tmp_path)

    assert database.mark_event_processed("app-1", "message-1") is True
    assert database.mark_event_processed("app-1", "message-1") is False
    assert database.mark_event_processed("app-2", "message-1") is True

    database.close()
