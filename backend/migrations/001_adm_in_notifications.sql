-- Apply in Supabase SQL Editor before deploying the backend.
-- Configure SUPABASE_SERVICE_ROLE_KEY in the backend environment if SUPABASE_KEY
-- is a publishable key. Keep the service key server-side.
begin;
alter table public.chat_logs
    add column if not exists needs_review boolean not null default false;

create table if not exists public.admin_notifications (
    recipient text not null,
    query_id bigint not null,
    question text not null,
    created_at timestamptz not null default now(),
    is_read boolean not null default false,
    primary key (recipient, query_id)
);
alter table public.admin_notifications enable row level security;
revoke all on public.admin_notifications from public, anon, authenticated;
grant select, update (is_read) on public.admin_notifications to service_role;

-- A single transaction saves the activity, the queue entry and each admin's alert.
create or replace function public.queue_unanswered_chat()
returns trigger language plpgsql security definer set search_path = '' as $$
declare
    new_query_id bigint;
begin
    insert into public.unresolved_queries ("timestamp", question, confidence)
    values (new."timestamp", new.user_message, new.confidence)
    returning id into new_query_id;
    insert into public.admin_notifications (recipient, query_id, question)
    select username, new_query_id, new.user_message from public.admin_users;
    return new;
end;
$$;
revoke all on function public.queue_unanswered_chat() from public, anon, authenticated;
drop trigger if exists queue_unanswered_chat on public.chat_logs;
create trigger queue_unanswered_chat after insert on public.chat_logs
    for each row when (new.needs_review) execute function public.queue_unanswered_chat();

-- Include outstanding work from before the bell was introduced.
insert into public.admin_notifications (recipient, query_id, question, created_at)
select a.username, q.id, q.question, coalesce(q."timestamp"::timestamptz, now())
from public.admin_users a cross join public.unresolved_queries q
on conflict (recipient, query_id) do nothing;

create or replace function public.admin_notification_page(p_recipient text, p_page integer)
returns jsonb language sql stable security invoker set search_path = '' as $$
    select jsonb_build_object(
        'total', count(*), 'unread', count(*) filter (where not is_read),
        'items', coalesce((
            select jsonb_agg(to_jsonb(n) order by n.query_id desc)
            from (select query_id, question, created_at, is_read
                  from public.admin_notifications where recipient = p_recipient
                  order by query_id desc limit 20 offset (p_page::bigint * 20)) n
        ), '[]'::jsonb)
    ) from public.admin_notifications where recipient = p_recipient;
$$;
revoke all on function public.admin_notification_page(text, integer) from public, anon, authenticated;
grant execute on function public.admin_notification_page(text, integer) to service_role;
commit;
