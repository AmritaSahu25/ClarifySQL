import psycopg
import pytest

from scripts.init_db import ROOT


@pytest.fixture
def order_db(schema_db):
    schema_db.execute("""
        INSERT INTO public.customers(full_name,email,city,state,created_at)
            VALUES ('Test Buyer','buyer@example.com','Pune','Maharashtra','2025-01-01');
        INSERT INTO public.categories(category_name) VALUES ('Books');
        INSERT INTO public.products(category_id,product_name,sku,unit_price,created_at)
            VALUES (1,'Atlas','AT1',100,'2025-01-01');
        INSERT INTO public.orders(customer_id,order_date,status,total_amount,completed_at)
            VALUES (1,'2025-02-01','completed',180,'2025-02-03');
        INSERT INTO public.order_items(order_id,product_id,quantity,unit_price)
            VALUES (1,1,2,90);
        INSERT INTO public.payments(order_id,transaction_reference,payment_method,status,amount,payment_date)
            VALUES (1,'A','upi','failed',180,'2025-02-01'),
                   (1,'B','upi','successful',180,'2025-02-02');
    """)
    return schema_db


@pytest.mark.parametrize("statement,code", [
    ("UPDATE public.customers SET city=NULL", "23502"),
    ("UPDATE public.customers SET email='Buyer@example.com'", "23514"),
    ("UPDATE public.customers SET state=E'Pune\\t'", "23514"),
    ("INSERT INTO public.categories(category_name) VALUES ('Books')", "23505"),
    ("DELETE FROM public.categories", "23001"),
    ("UPDATE public.products SET category_id=99", "23503"),
    ("UPDATE public.products SET sku='abc'", "23514"),
    ("UPDATE public.products SET unit_price='NaN'", "23514"),
    ("UPDATE public.products SET unit_price=10000000000", "22003"),
    ("UPDATE public.orders SET customer_id=99", "23503"),
    ("UPDATE public.orders SET total_amount=0", "23514"),
    ("UPDATE public.orders SET completed_at=NULL", "23514"),
    ("UPDATE public.orders SET completed_at='2024-01-01'", "23514"),
    ("UPDATE public.orders SET cancelled_at='2025-02-02'", "23514"),
    ("UPDATE public.orders SET status='unknown', completed_at=NULL", "23514"),
    ("UPDATE public.orders SET status='cancelled', completed_at=NULL", "23514"),
    ("UPDATE public.order_items SET product_id=99", "23503"),
    ("UPDATE public.order_items SET order_id=99", "23503"),
    ("UPDATE public.order_items SET quantity=0", "23514"),
    ("UPDATE public.order_items SET unit_price=-1", "23514"),
    ("INSERT INTO public.order_items(order_id,product_id,quantity,unit_price) VALUES(1,1,1,1)", "23505"),
    ("UPDATE public.payments SET order_id=99", "23503"),
    ("UPDATE public.payments SET transaction_reference='B'", "23505"),
    ("UPDATE public.payments SET status='successful'", "23505"),
    ("UPDATE public.payments SET status='pending'", "23505"),
    ("UPDATE public.payments SET status='unknown'", "23514"),
    ("UPDATE public.payments SET payment_method='unknown'", "23514"),
    ("UPDATE public.payments SET amount=0", "23514"),
    ("UPDATE public.payments SET payment_date='infinity'", "23514"),
])
def test_invalid_rows(order_db, statement, code):
    with pytest.raises(psycopg.Error) as error, order_db.transaction():
        order_db.execute(statement)
    assert error.value.sqlstate == code


def test_retry_and_historical_price(order_db):
    assert order_db.execute("""
        SELECT p.is_active, p.unit_price, i.quantity*i.unit_price, o.total_amount
        FROM public.orders o JOIN public.order_items i USING(order_id)
        JOIN public.products p USING(product_id)
    """).fetchone() == (True, 100, 180, 180)
    assert order_db.execute(
        "SELECT status FROM public.payments ORDER BY payment_date"
    ).fetchall() == [("failed",), ("successful",)]


def test_grants(schema_db):
    schema_db.execute((ROOT / "database/permissions/001_read_grants.sql").read_text())
    privileges = schema_db.execute("""
        SELECT has_table_privilege('clarifysql_app', oid, 'SELECT'),
               has_table_privilege('clarifysql_app', oid,
                   'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN')
        FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind='r'
    """).fetchall()
    assert privileges == [(True, False)] * 6
    assert schema_db.execute("""
        SELECT has_schema_privilege('clarifysql_app','public','CREATE'),
               has_database_privilege('clarifysql_app',current_database(),'CREATE,TEMP')
    """).fetchone() == (False, False)
