-- Previous calendar month at the 2026-01-01 evaluation cutoff.
SELECT COALESCE(SUM(o.total_amount), 0) AS revenue
FROM public.orders AS o
WHERE o.status = 'completed'
  AND EXISTS (
      SELECT 1 FROM public.payments AS pay
      WHERE pay.order_id = o.order_id AND pay.status = 'successful'
        AND pay.amount = o.total_amount
  )
  AND o.completed_at >= TIMESTAMPTZ '2025-12-01 00:00 Asia/Kolkata'
  AND o.completed_at < TIMESTAMPTZ '2026-01-01 00:00 Asia/Kolkata';
