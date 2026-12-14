-- Separate, approval-gated step. Requires existing CONNECT and schema USAGE.
GRANT SELECT ON TABLE public.customers, public.categories, public.products,
    public.orders, public.order_items, public.payments TO clarifysql_app;
