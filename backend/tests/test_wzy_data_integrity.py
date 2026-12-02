"""事务失败回滚及本地日期边界回归；使用 conftest 的临时数据库。"""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import database
from main import app
from models.records import RecordCreate
from repositories.records import create_record_transaction

client = TestClient(app)


def snapshot():
    with database.get_connection() as connection:
        return {
            table: [tuple(row) for row in connection.execute(f'SELECT * FROM {table} ORDER BY 1')]
            for table in ('medicines', 'medicine_confirmations', 'risk_confirmations', 'reminders')
        }


def medicine_payload(owner):
    return dict(name='事务测试药', owner=owner, ingredients=['测试成分'],
                dose='测试占位', frequency='测试占位', confirmed=True,
                risk_accepted=True, stock='10', location='原位置')


@pytest.mark.parametrize('table', ['medicine_confirmations', 'risk_confirmations'])
def test_create_medicine_rolls_back_when_related_write_fails(table):
    member = client.post('/api/members', json={'name': '事务新增成员'}).json()
    before = snapshot()
    with database.get_connection() as connection:
        connection.execute(f"""
            CREATE TRIGGER reject_create BEFORE INSERT ON {table}
            BEGIN SELECT RAISE(ABORT, 'forced create failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match='forced create failure'):
        client.post('/api/medicines', json=medicine_payload(member['name']))
    assert snapshot() == before


@pytest.mark.parametrize('stage', ['confirmation', 'current_owner', 'previous_owner'])
def test_owner_change_rolls_back_all_writes_on_failure(stage):
    old = client.post('/api/members', json={'name': '事务转出成员'}).json()
    new = client.post('/api/members', json={'name': '事务转入成员'}).json()
    response = client.post('/api/medicines', json=medicine_payload(old['name']))
    assert response.status_code == 201
    medicine = response.json()
    reminder = client.post('/api/reminders', json={
        'medicine_id': medicine['id'], 'medicine_name': medicine['name'],
        'member_name': old['name'], 'dose': medicine['dose'], 'time': '20:00',
    })
    assert reminder.status_code == 201
    before = snapshot()
    if stage == 'confirmation':
        table, condition = 'medicine_confirmations', '1 = 1'
    else:
        target = new['id'] if stage == 'current_owner' else old['id']
        table, condition = 'risk_confirmations', f'NEW.member_id = {int(target)}'
    with database.get_connection() as connection:
        connection.execute(f"""
            CREATE TRIGGER reject_update BEFORE INSERT ON {table}
            WHEN {condition}
            BEGIN SELECT RAISE(ABORT, 'forced update failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match='forced update failure'):
        client.put(f"/api/medicines/{medicine['id']}", json={
            **medicine_payload(new['name']), 'ingredients': ['变更测试成分'],
            'stock': '8', 'location': '新位置',
        })
    # 药品、成分及核对状态、双方风险依据、提醒启用状态均保持原值。
    assert snapshot() == before


@pytest.mark.parametrize('same_day', [True, False])
def test_reminder_duplicate_confirmation_uses_local_calendar_day(same_day):
    reminder_response = client.post('/api/reminders', json={
        'medicine_name': '日期边界测试药', 'member_name': '我',
        'dose': '测试占位', 'time': '06:30',
    })
    assert reminder_response.status_code == 201
    reminder = reminder_response.json()
    local_zone = datetime.now().astimezone().tzinfo
    first = datetime(2020, 1, 2, 0, 30, tzinfo=local_zone)
    second = first.replace(hour=23, minute=30)
    if not same_day:
        first = first.replace(hour=23, minute=30)
        second = first + timedelta(hours=1)
    utc = lambda value: value.astimezone(timezone.utc).isoformat(timespec='seconds')
    record = RecordCreate(reminder_id=reminder['id'], medicine_name='日期边界测试药',
                          member_name='我', dose='测试占位')
    create_record_transaction(lambda: utc(first), record)
    if same_day:
        with pytest.raises(HTTPException) as exc:
            create_record_transaction(lambda: utc(second), record)
        assert exc.value.status_code == 409
    else:
        create_record_transaction(lambda: utc(second), record)
    with database.get_connection() as connection:
        count = connection.execute('SELECT COUNT(*) FROM records WHERE reminder_id=?',
                                   (reminder['id'],)).fetchone()[0]
    assert count == (1 if same_day else 2)
