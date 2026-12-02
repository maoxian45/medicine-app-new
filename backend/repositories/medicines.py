import json
from fastapi import HTTPException
from repositories.connection import get_connection
from repositories.knowledge import now

def list_medicines_transaction(owner):
    with get_connection() as connection:
        if owner:
            rows = connection.execute('SELECT * FROM medicines WHERE owner = ? ORDER BY id DESC', (owner,)).fetchall()
        else:
            rows = connection.execute('SELECT * FROM medicines ORDER BY id DESC').fetchall()
    return (rows,)

def get_medicine_transaction(medicine_id):
    with get_connection() as connection:
        row = connection.execute('SELECT * FROM medicines WHERE id = ?', (medicine_id,)).fetchone()
    return (row,)

def create_medicine_transaction(
    expiry_date,
    medicine,
    production_date,
    shelf_life,
    *,
    report=None,
):
    with get_connection() as connection:
        # 1. 保存药品基本信息
        cursor = connection.execute(
            """
            INSERT INTO medicines (
                emoji, name, spec, category, owner,
                dose, frequency, meal_time, method,
                location, production_date, shelf_life,
                expiry_date, stock, status, risks,
                note, original_text, created_at
            )
            VALUES (
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, datetime('now')
            )
            """,
            (
                medicine.emoji,
                medicine.name,
                medicine.spec,
                medicine.category,
                medicine.owner,
                medicine.dose,
                medicine.frequency,
                medicine.meal_time,
                medicine.method,
                medicine.location,
                production_date,
                shelf_life,
                expiry_date,
                medicine.stock,
                medicine.status,
                json.dumps(medicine.risks, ensure_ascii=False),
                medicine.note,
                medicine.original_text,
            ),
        )

        # 2. 取得刚生成的药品编号
        medicine_id = cursor.lastrowid

        # 3. 保存该药品的核对状态和成分
        connection.execute(
            """
            INSERT INTO medicine_confirmations (
                medicine_id, confirmed, ingredients, confirmed_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                medicine_id,
                int(medicine.confirmed),
                json.dumps(medicine.ingredients, ensure_ascii=False),
                now(),
            ),
        )

        # 4. 有风险报告时，保存风险确认结果
        if report is not None:
            connection.execute(
                """
                INSERT INTO risk_confirmations (
                    member_id, medicine_id, report, created_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    report["member_id"],
                    medicine_id,
                    json.dumps(report, ensure_ascii=False),
                    now(),
                ),
            )

        # 5. 查询并返回刚保存的药品
        row = connection.execute(
            "SELECT * FROM medicines WHERE id = ?",
            (medicine_id,),
        ).fetchone()

    return (row,)

def update_medicine_transaction(expiry_date, medicine, medicine_id, production_date, shelf_life, *, confirmed=False, report=None, pause_reminders=False, previous_owner_report=None):
    with get_connection() as connection:
        existing = connection.execute('SELECT id FROM medicines WHERE id = ?', (medicine_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail='药品不存在')
        connection.execute('\n            UPDATE medicines\n            SET emoji = ?, name = ?, spec = ?, category = ?, owner = ?,\n                dose = ?, frequency = ?, meal_time = ?, method = ?,\n                location = ?, production_date = ?, shelf_life = ?,\n                expiry_date = ?, stock = ?, status = ?,\n                risks = ?, note = ?, original_text = ?\n            WHERE id = ?\n            ', (medicine.emoji, medicine.name, medicine.spec, medicine.category, medicine.owner, medicine.dose, medicine.frequency, medicine.meal_time, medicine.method, medicine.location, production_date, shelf_life, expiry_date, medicine.stock, medicine.status, json.dumps(medicine.risks, ensure_ascii=False), medicine.note, medicine.original_text, medicine_id))
        connection.execute('INSERT OR REPLACE INTO medicine_confirmations VALUES (?, ?, ?, ?)',
                           (medicine_id, int(confirmed), json.dumps(medicine.ingredients, ensure_ascii=False), now()))
        if report:
            connection.execute('INSERT INTO risk_confirmations(member_id, medicine_id, report, created_at) VALUES (?, ?, ?, ?)',
                               (report['member_id'], medicine_id, json.dumps(report, ensure_ascii=False), now()))
        if pause_reminders:
            connection.execute('UPDATE reminders SET is_active = 0 WHERE medicine_id = ?', (medicine_id,))
        if previous_owner_report is not None:
            connection.execute(
                'INSERT INTO risk_confirmations(member_id, medicine_id, report, created_at) VALUES (?, ?, ?, ?)',
                (previous_owner_report['member_id'], medicine_id,
                 json.dumps(previous_owner_report, ensure_ascii=False), now()),
            )
        row = connection.execute('SELECT * FROM medicines WHERE id = ?', (medicine_id,)).fetchone()
    return (row,)

def delete_medicine_transaction(medicine_id):
    with get_connection() as connection:
        medicine = connection.execute('SELECT id FROM medicines WHERE id = ?', (medicine_id,)).fetchone()
        if medicine is None:
            raise HTTPException(status_code=404, detail='药品不存在')
        connection.execute('\n            UPDATE reminders\n            SET is_active = 0\n            WHERE medicine_id = ? AND is_active = 1\n            ', (medicine_id,))
        connection.execute('DELETE FROM medicines WHERE id = ?', (medicine_id,))
