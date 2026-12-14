SELECT ROUND(AVG(o.total_amount), 2) AS average_order_value
FROM public.orders AS o
WHERE o.status = 'completed'
  AND EXISTS (
      SELECT 1 FROM public.payments AS pay
      WHERE pay.order_id = o.order_id AND pay.status = 'successful'
        AND pay.amount = o.total_amount
  );
