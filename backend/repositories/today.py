from repositories.connection import get_connection


def get_today_status_transaction(target_date):
    with get_connection() as connection:
        reminders = connection.execute(
            """
            SELECT *
            FROM reminders
            WHERE is_active = 1
            ORDER BY time, id
            """
        ).fetchall()

        records = connection.execute(
            """
            SELECT *
            FROM records
            WHERE date(taken_at, 'localtime') = ?
            ORDER BY taken_at, id
            """,
            (target_date,),
        ).fetchall()

    return (records, reminders)