SELECT c.customer_id, c.full_name, COUNT(*) AS completed_orders
FROM public.customers AS c
JOIN public.orders AS o USING (customer_id)
WHERE o.status = 'completed'
  AND EXISTS (
      SELECT 1 FROM public.payments AS pay
      WHERE pay.order_id = o.order_id AND pay.status = 'successful'
        AND pay.amount = o.total_amount
  )
GROUP BY c.customer_id, c.full_name
HAVING COUNT(*) >= 2
ORDER BY completed_orders DESC, c.customer_id;
