SELECT status, COUNT(*) AS order_count
FROM public.orders
GROUP BY status
ORDER BY status COLLATE "C";
