from django.db.utils import ConnectionHandler
from django.utils.connection import ConnectionProxy
import pandas as pd
import re


def dictfetchall(cursor):
    columns = [col[0] for col in cursor.description]
    return [
        dict(zip(columns, row))
        for row in cursor.fetchall()
    ]

def query_sql(sql):
    connections = ConnectionHandler()
    connection = ConnectionProxy(connections, "erp3")  #para="erp3"
    cursor = connection.cursor()
    try:
        cursor.execute(sql)
        rs=dictfetchall(cursor)
    finally:
        cursor.close()
        connection.close()
    return rs

def query_sql_chunks(sql, chunksize=10000, progress=None):
    connections = ConnectionHandler()
    connection = ConnectionProxy(connections, "erp3")
    cursor = connection.cursor()

    try:
        # ---------- COUNT ----------
        total = None
        if progress:
            try:
                count_sql = re.sub(
                    r"^\s*select\s+\*\s+from",
                    "SELECT COUNT(*) FROM",
                    sql,
                    flags=re.IGNORECASE,
                )
                cursor.execute(count_sql)
                total = cursor.fetchone()[0]
            except Exception:
                total = None

        # ---------- QUERY ----------
        cursor.execute(sql)

        columns = [c[0] for c in cursor.description]

        fetched = 0
        chunk_no = 0

        while True:
            rows = cursor.fetchmany(chunksize)

            if not rows:
                break

            chunk_no += 1
            fetched += len(rows)

            df = pd.DataFrame.from_records(
                rows,
                columns=columns,
            )

            if progress:
                if total:
                    progress.log(
                        f"Reading {chunk_no} : "
                        f"{fetched:,}/{total:,} "
                        f"({fetched / total * 100:.1f}%)"
                    )
                else:
                    progress.log(
                        f"Reading {chunk_no} : {fetched:,} rows"
                    )

            yield chunk_no, fetched, total, df

        if progress:
            progress.log("Reading : Finished")

    finally:
        cursor.close()
        connection.close()