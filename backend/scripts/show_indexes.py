"""
Script to execute `SHOW INDEX FROM <table>` across all tables in AWS RDS MySQL DB and print Markdown tables.
"""

import sys
import os
import asyncio

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import asyncmy
from asyncmy.cursors import DictCursor
from config.settings import get


async def show_all_table_indexes():
    host = get("DB_HOST")
    port = int(get("DB_PORT"))
    user = get("DB_USER")
    password = get("DB_PASSWORD")
    db = get("DB_NAME")

    conn = await asyncmy.connect(
        host=host, port=port, user=user, password=password, db=db
    )
    async with conn.cursor(DictCursor) as cur:
        await cur.execute("SHOW TABLES")
        tables = await cur.fetchall()
        table_key = list(tables[0].keys())[0]
        table_names = sorted([t[table_key] for t in tables])

        for tbl in table_names:
            await cur.execute(f"SHOW INDEX FROM `{tbl}`")
            indexes = await cur.fetchall()
            print(f"### Table: `{tbl}`")
            print("| Key_name | Column_name | Non_unique | Seq_in_index | Index_type |")
            print("| :--- | :--- | :--- | :--- | :--- |")
            for idx in indexes:
                kn = idx.get("Key_name")
                cn = idx.get("Column_name")
                nu = idx.get("Non_unique")
                seq = idx.get("Seq_in_index")
                it = idx.get("Index_type")
                print(f"| {kn} | {cn} | {nu} | {seq} | {it} |")
            print()

    conn.close()


if __name__ == "__main__":
    asyncio.run(show_all_table_indexes())
