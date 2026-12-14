WITH sales AS (
    SELECT o.order_id, o.total_amount
    FROM public.orders AS o
    WHERE o.status = 'completed'
      AND EXISTS (
          SELECT 1 FROM public.payments AS pay
          WHERE pay.order_id = o.order_id AND pay.status = 'successful'
            AND pay.amount = o.total_amount
      )
)
SELECT order_id, total_amount
FROM sales
WHERE total_amount > (SELECT AVG(total_amount) FROM sales)
ORDER BY total_amount DESC, order_id;
