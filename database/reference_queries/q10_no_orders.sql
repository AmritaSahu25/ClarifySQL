SELECT c.customer_id, c.full_name
FROM public.customers AS c
WHERE NOT EXISTS (SELECT 1 FROM public.orders AS o WHERE o.customer_id = c.customer_id)
ORDER BY c.customer_id;
