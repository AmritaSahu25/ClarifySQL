SELECT c.customer_id, c.full_name, SUM(o.total_amount) AS spend,
       DENSE_RANK() OVER (ORDER BY SUM(o.total_amount) DESC) AS spend_rank
FROM public.customers AS c
JOIN public.orders AS o USING (customer_id)
WHERE o.status = 'completed'
  AND EXISTS (
      SELECT 1 FROM public.payments AS pay
      WHERE pay.order_id = o.order_id AND pay.status = 'successful'
        AND pay.amount = o.total_amount
  )
GROUP BY c.customer_id, c.full_name
ORDER BY spend DESC, c.customer_id
LIMIT 10;
