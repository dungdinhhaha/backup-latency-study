"""Don dong chet do lan nap du lieu bi loi."""
import psycopg
import experiment as E

E.ensure_shop(restart=True)
with psycopg.connect("host=/tmp port=5433 user=postgres dbname=postgres", autocommit=True) as c:
    q = "select max(id), pg_size_pretty(pg_table_size('orders')), pg_size_pretty(pg_database_size('postgres')) from orders"
    print("truoc:", c.execute(q).fetchone())
    c.execute("VACUUM (ANALYZE) orders")
    c.execute("REINDEX TABLE orders")
    c.execute("CHECKPOINT")
    print("sau:  ", c.execute(q).fetchone())
