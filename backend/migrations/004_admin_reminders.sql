-- VISTA 004. Run after 003_audit_compatibility.sql in the Supabase SQL Editor.
-- Schedules in-app reminders only. Does not train the model or send email.
begin;
set local lock_timeout = '5s';
create extension if not exists pg_cron with schema pg_catalog;
create schema if not exists vista_private;
revoke all on schema vista_private from public, anon, authenticated;

-- A scheduled action is performed by the system, not a person.
do $$
declare old_rule text;
begin
    if (select relkind from pg_class where oid = 'public.activity_log'::regclass) = 'v' then
        select pg_get_expr(conbin, conrelid) into old_rule from pg_constraint
        where conrelid = 'public.audit_logs'::regclass and contype = 'c'
          and conname = 'vista_audit_logs_user_role_check';
        if old_rule is not null then
            execute format('alter table public.audit_logs
                drop constraint vista_audit_logs_user_role_check,
                add constraint vista_audit_role_with_system check ((%s) or user_role = ''system'')',
                old_rule);
        elsif exists (select 1 from pg_constraint where conrelid = 'public.audit_logs'::regclass
                      and conname = 'audit_logs_user_role_check') then
            raise exception 'Run 003_audit_compatibility.sql first.';
        end if;
    end if;
end $$;

-- Existing training phrases are the starting dataset. Only new inserts get a timestamp.
alter table public.training_phrases add column if not exists vista_added_at timestamptz;
alter table public.training_phrases alter column vista_added_at set default now();
create index if not exists vista_training_added_idx on public.training_phrases(vista_added_at)
    where vista_added_at is not null;

create table if not exists vista_private.reminder_settings (
    singleton boolean primary key default true check (singleton),
    installed_at timestamptz not null default now(),
    training_threshold integer not null default 10 check (training_threshold > 0)
);
insert into vista_private.reminder_settings(singleton) values (true) on conflict do nothing;

-- A key per inquiry, review week or training cycle survives restarts and script reruns.
create table if not exists vista_private.reminder_keys (
    reminder_key text primary key,
    sent_at timestamptz not null default now()
);

create or replace function vista_private.post_reminder(
    kind text, heading text, body text, extra jsonb
) returns void language plpgsql set search_path = '' as $$
declare
    activity_id bigint;
    event_key uuid := gen_random_uuid();
begin
    insert into public.activity_log(actor,role,module,action,description,status)
    values ('VISTA Scheduler','system','Reminders',kind,body,'completed')
    returning id into activity_id;

    insert into public.admin_alerts(event_id,username,category,title,message,status,details)
    select event_key,username,case when kind='inquiries_overdue' then 'unmatched' else 'training' end,
           heading,body,'reminder',extra || jsonb_build_object('activity_id',activity_id,'reminder',kind)
    from public.admin_users;
end $$;

create or replace function vista_private.run_reminders()
returns void language plpgsql set search_path = '' set timezone = 'UTC' as $$
declare
    settings vista_private.reminder_settings%rowtype;
    review_due timestamptz;
    due_count integer;
    cycle_id bigint;
    finished_at timestamptz;
    start_action text;
    cutoff timestamptz;
    examples integer;
begin
    if not pg_try_advisory_xact_lock(hashtextextended('vista-scheduled-reminders',0))
       or not exists (select 1 from public.admin_users) then return; end if;
    select * into strict settings from vista_private.reminder_settings;

    -- Report each still-open inquiry once, grouping a backlog into one notification.
    with due as (
        insert into vista_private.reminder_keys(reminder_key)
        select 'inquiry:' || q.id::text from public.unresolved_queries q
        where q."timestamp"::timestamptz <= now() - interval '24 hours'
        on conflict do nothing returning 1
    ) select count(*) into due_count from due;
    if due_count > 0 then
        perform vista_private.post_reminder('inquiries_overdue','24-hour inquiry reminder',
            case when due_count = 1 then 'One inquiry has been unanswered for at least 24 hours.'
                 else due_count || ' inquiries have been unanswered for at least 24 hours.' end
                 || ' Review Unmatched Queries.',
            jsonb_build_object('overdue_inquiries',due_count));
    end if;

    -- Most recent Monday at 09:00 in Manila. Catch up after downtime, never before installation.
    review_due := (date_trunc('week', (now() at time zone 'Asia/Manila') - interval '9 hours')
                   + interval '9 hours') at time zone 'Asia/Manila';
    if review_due >= settings.installed_at then
        insert into vista_private.reminder_keys(reminder_key)
        values ('review:' || to_char(review_due at time zone 'Asia/Manila','YYYY-MM-DD'))
        on conflict do nothing;
        if found then
            perform vista_private.post_reminder('review_performance','Weekly chatbot performance review',
                'Review query trends, unanswered questions, and citizen feedback for the past week.',
                jsonb_build_object('scheduled_at',review_due));
        end if;
    end if;

    -- Failed jobs do not clear the count. Keep examples added while a model was training.
    select id,created_at,case when action='training_finished' then 'retrain' else 'training_started' end
      into cycle_id,finished_at,start_action
      from public.activity_log
      where action in ('training_finished','trigger_training') and status='completed'
        and created_at >= settings.installed_at
      order by created_at desc,id desc limit 1;
    if exists (select 1 from vista_private.reminder_keys
               where reminder_key = 'training:' || coalesce(cycle_id,0)::text) then return; end if;
    select coalesce(max(created_at),finished_at,settings.installed_at) into cutoff
      from public.activity_log where action=start_action and status='accepted'
        and created_at between settings.installed_at and finished_at;

    -- Count distinct nonblank (intent, phrase) pairs still available to the trainer.
    -- Ignore duplicate case/spacing variants and copies of previously learned examples.
    if not exists (select 1 from public.training_phrases where vista_added_at > cutoff) then return; end if;
    select count(*) into examples from (
        select p.intent_id, lower(btrim(regexp_replace(p.phrase,'[[:space:]]+',' ','g'))) as phrase
        from public.training_phrases p join public.intents i on i.id=p.intent_id
        where p.vista_added_at > cutoff and p.phrase ~ '[^[:space:]]'
        except
        select intent_id, lower(btrim(regexp_replace(phrase,'[[:space:]]+',' ','g')))
        from public.training_phrases where vista_added_at is null or vista_added_at <= cutoff
    ) fresh;
    if examples >= settings.training_threshold then
        insert into vista_private.reminder_keys(reminder_key)
        values ('training:' || coalesce(cycle_id,0)::text) on conflict do nothing;
        if found then
            perform vista_private.post_reminder('retraining_due','New training data available',
                examples || ' new training examples are ready. Review them and retrain the chatbot when ready.',
                jsonb_build_object('new_examples',examples,'threshold',settings.training_threshold));
        end if;
    end if;
end $$;

revoke all on all tables in schema vista_private from public, anon, authenticated;
revoke all on function vista_private.run_reminders(),
    vista_private.post_reminder(text,text,text,jsonb) from public, anon, authenticated;

select cron.schedule('vista-admin-reminders','*/5 * * * *','select vista_private.run_reminders()');
commit;

select 'VISTA reminders scheduled' as result, jobname, schedule, active
from cron.job where jobname = 'vista-admin-reminders';
