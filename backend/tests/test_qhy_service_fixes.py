"""qhy 服务包三项补齐行为的回归测试。"""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

import database
from main import app
from repositories import knowledge as repo

client = TestClient(app)


def _publish_seed_rules():
    for entry in repo.entries(True):
        repo.change_state(entry['id'], 'approved', 1)


def test_owner_change_rechecks_previous_member():
    """使用者变更时，原成员和新成员都保留一份风险检查依据。"""
    _publish_seed_rules()
    member_a = client.post('/api/members', json={'name': '转出成员'}).json()
    member_b = client.post('/api/members', json={'name': '转入成员'}).json()
    base = {
        'dose': '按说明书', 'frequency': '每日一次', 'confirmed': True,
        'risk_accepted': True,
    }
    first = client.post('/api/medicines', json={
        **base, 'name': '华法林片', 'owner': member_a['name'], 'ingredients': ['华法林'],
    }).json()
    second = client.post('/api/medicines', json={
        **base, 'name': '布洛芬片', 'owner': member_a['name'], 'ingredients': ['布洛芬'],
    }).json()
    response = client.put(f"/api/medicines/{second['id']}", json={
        **base, 'name': '布洛芬片（改主）', 'owner': member_b['name'],
        'ingredients': ['布洛芬'],
    })
    assert response.status_code == 200

    with database.get_connection() as connection:
        rows = connection.execute(
            'SELECT member_id FROM risk_confirmations WHERE medicine_id=?',
            (second['id'],),
        ).fetchall()
    checked = {row['member_id'] for row in rows}
    assert member_a['id'] in checked
    assert member_b['id'] in checked
    assert first['id'] != second['id']


def test_population_rule_matches_age_derived_group_and_food_notes_are_reported():
    """角色写“长期用药”、年龄写“73 岁”的成员也能命中老人规则。"""
    _publish_seed_rules()
    member = client.post('/api/members', json={
        'name': '年龄匹配成员', 'role': '长期用药', 'age': '73 岁',
    }).json()
    client.post('/api/medicines', json={
        'name': '布洛芬', 'owner': member['name'], 'ingredients': ['布洛芬'],
        'dose': '按说明书', 'frequency': '每日一次', 'confirmed': True,
    })
    rule = repo.save({
        'kind': 'population_rule', 'name': '老人布洛芬提示', 'left': '布洛芬',
        'right': '老人', 'level': '需关注', 'impact': '老年人需关注消化道风险',
        'source_name': '测试来源', 'source_url': 'https://example.com',
        'chapter': '测试章节', 'source_version': '1', 'original': '测试原文',
    })
    repo.change_state(rule['id'], 'approved', 1)

    report = client.post('/api/interactions/check', json={
        'member_id': member['id'],
    }).json()
    assert any(item['id'] == rule['id'] for item in report['items'])
    assert any(n['drug'] == '布洛芬' for n in report['food_notes'])


def test_ai_session_context_expires_after_idle_timeout(monkeypatch):
    """超过 30 分钟无操作的会话不复用旧上下文。"""
    from services import ai
    monkeypatch.setattr(ai, 'config', lambda: {
        'base_url': '', 'model': '', 'api_key': '',
    })
    first = client.post('/api/ai/chat', json={'question': '未收录的问题'}).json()
    old_id = first['session_id']
    stale = (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat(timespec='seconds')
    with database.get_connection() as connection:
        connection.execute('UPDATE ai_messages SET created_at=? WHERE session_id=?', (stale, old_id))

    second = client.post('/api/ai/chat', json={
        'question': '未收录的问题', 'session_id': old_id,
    }).json()
    assert second['session_id'] != old_id
    messages = client.get(f"/api/ai/sessions/{second['session_id']}").json()
    assert len(messages) == 2


def test_ai_messages_older_than_retention_are_purged(monkeypatch):
    """历史问答消息保留 30 天，超期后物理清理。"""
    from services import ai
    monkeypatch.setattr(ai, 'config', lambda: {
        'base_url': '', 'model': '', 'api_key': '',
    })
    first = client.post('/api/ai/chat', json={'question': '未收录的问题'}).json()
    old_id = first['session_id']
    stale = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat(timespec='seconds')
    with database.get_connection() as connection:
        connection.execute('UPDATE ai_messages SET created_at=? WHERE session_id=?', (stale, old_id))

    client.post('/api/ai/chat', json={'question': '另一次提问'})
    with database.get_connection() as connection:
        count = connection.execute(
            'SELECT COUNT(*) FROM ai_messages WHERE session_id=?', (old_id,)
        ).fetchone()[0]
    assert count == 0
