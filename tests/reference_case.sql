-- Disposable fresh clarifysql_test only. Run as loader in one transaction.
DO $$
BEGIN
    IF current_database() <> 'clarifysql_test' OR current_user <> 'clarifysql_loader'
       OR EXISTS (SELECT FROM public.customers) OR EXISTS (SELECT FROM public.categories)
    THEN
        RAISE EXCEPTION 'Expected an empty isolated test target';
    END IF;
END $$;

SET LOCAL TIME ZONE 'Asia/Kolkata';
INSERT INTO public.customers(full_name, email, city, state, created_at) VALUES
    ('A', 'a@example.org', 'Mumbai', 'Maharashtra', '2025-01-01'),
    ('B', 'b@example.org', 'Pune', 'Maharashtra', '2025-01-01'),
    ('C', 'c@example.org', 'Pune', 'Maharashtra', '2025-01-01'),
    ('D', 'd@example.org', 'Pune', 'Maharashtra', '2025-01-01');
INSERT INTO public.categories(category_name) VALUES ('Accessories');
INSERT INTO public.products(category_id, product_name, sku, unit_price, created_at) VALUES
    (1, 'Keyboard', 'K', 2000, '2025-01-01'),
    (1, 'Mouse', 'M', 500, '2025-01-01'),
    (1, 'Stand', 'S', 499, '2025-01-01');
INSERT INTO public.orders(customer_id, order_date, status, total_amount, completed_at, cancelled_at) VALUES
    (1, '2025-11-29', 'completed', 3750, '2025-12-01 00:00', NULL),
    (1, '2025-12-29', 'completed', 2250, '2025-12-31 23:59:59', NULL),
    (2, '2025-12-29', 'completed', 6000, '2026-01-01 00:00', NULL),
    (3, '2025-12-29', 'cancelled', 499, NULL, '2025-12-30'),
    (2, '2025-12-31', 'processing', 499, NULL, NULL);
INSERT INTO public.order_items(order_id, product_id, quantity, unit_price) VALUES
    (1, 1, 2, 1500), (1, 2, 1, 750), (2, 2, 3, 750),
    (3, 1, 4, 1500), (4, 3, 1, 499), (5, 3, 1, 499);
INSERT INTO public.payments(order_id, transaction_reference, payment_method, status, amount, payment_date) VALUES
    (1, 'A1', 'upi', 'failed', 3750, '2025-11-30'),
    (1, 'A2', 'upi', 'failed', 3750, '2025-11-30'),
    (1, 'A3', 'upi', 'successful', 3750, '2025-11-30'),
    (2, 'B', 'card', 'successful', 2250, '2025-12-30'),
    (3, 'C', 'card', 'successful', 6000, '2025-12-30'),
    (5, 'D', 'card', 'successful', 499, '2025-12-31');
