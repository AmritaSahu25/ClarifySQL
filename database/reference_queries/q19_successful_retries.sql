SELECT s.order_id
FROM public.payments AS s
WHERE s.status = 'successful'
  AND EXISTS (
      SELECT 1 FROM public.payments AS f
      WHERE f.order_id = s.order_id AND f.status = 'failed'
        AND (f.payment_date, f.payment_id) < (s.payment_date, s.payment_id)
  )
ORDER BY s.order_id;
