WITH purchases AS (
    SELECT o.customer_id, COUNT(*) AS order_count
    FROM public.orders AS o
    WHERE o.status = 'completed'
      AND EXISTS (
          SELECT 1 FROM public.payments AS pay
          WHERE pay.order_id = o.order_id AND pay.status = 'successful'
            AND pay.amount = o.total_amount
      )
    GROUP BY o.customer_id
)
SELECT ROUND(AVG(order_count), 4) AS orders_per_buyer
FROM purchases;
