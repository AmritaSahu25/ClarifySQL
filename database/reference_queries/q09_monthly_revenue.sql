SELECT date_trunc('month', o.completed_at AT TIME ZONE 'Asia/Kolkata')::date AS month_start,
       SUM(o.total_amount) AS revenue
FROM public.orders AS o
WHERE o.status = 'completed'
  AND EXISTS (
      SELECT 1 FROM public.payments AS pay
      WHERE pay.order_id = o.order_id AND pay.status = 'successful'
        AND pay.amount = o.total_amount
  )
GROUP BY month_start
ORDER BY month_start;
