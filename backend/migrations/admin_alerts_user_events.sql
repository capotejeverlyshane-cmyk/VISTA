-- Run after admin_alerts.sql. Adds the user notification categories and keeps all existing rows.
ALTER TABLE public.admin_alerts DROP CONSTRAINT IF EXISTS admin_alerts_category_check;
ALTER TABLE public.admin_alerts ADD CONSTRAINT admin_alerts_category_check
    CHECK (category IN ('training', 'unmatched', 'resolved', 'dismissed', 'directory', 'registration', 'history'));

-- The signed-in user who asked an unmatched query, used to email them once it is resolved.
ALTER TABLE public.unresolved_queries
    ADD COLUMN IF NOT EXISTS user_name text,
    ADD COLUMN IF NOT EXISTS user_email text;
