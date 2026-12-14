-- Approval required. Apply as object owner only to an approved isolated target.
GRANT SELECT, INSERT ON TABLE public.customers, public.categories, public.products,
    public.orders, public.order_items, public.payments TO clarifysql_loader;
