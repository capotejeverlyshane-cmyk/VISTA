-- Apply after 001_adm_in_notifications.sql, admin_alerts.sql and admin_alerts_user_events.sql.
begin;

-- Reuse the LGU audit history when present. The app writes through the column aliases.
-- Keep installations that already use a physical activity_log on their original table.
do $$
declare
    audit_sequence text;
begin
    if not exists (
        select 1 from pg_trigger where tgrelid = 'public.chat_logs'::regclass
            and tgname = 'queue_unanswered_chat' and tgenabled in ('O','A')
    ) then
        raise exception 'The unanswered chat trigger is missing or disabled. Check 001_adm_in_notifications.sql first.';
    end if;

    if to_regclass('public.audit_logs') is not null and not exists (
        select 1 from pg_class where oid = to_regclass('public.activity_log') and relkind in ('r','p')
    ) then
        create or replace view public.activity_log with (security_invoker = true) as
        select id, created_at, user_name as actor, user_role as role, module, action, description, status,
               concat_ws(' ',user_name,module,action,description) as search_text
        from public.audit_logs;

        alter table public.audit_logs enable row level security;
        revoke all on public.audit_logs from public, anon, authenticated, service_role;
        grant select, insert on public.audit_logs to service_role;
        audit_sequence := pg_get_serial_sequence('public.audit_logs', 'id');
        if audit_sequence is not null then
            execute format('grant usage on sequence %s to service_role', audit_sequence);
        end if;
        if not exists (select 1 from pg_attrdef where adrelid='public.audit_logs'::regclass
            and adnum = (select attnum from pg_attribute where attrelid='public.audit_logs'::regclass
                         and attname='created_at')) then
            alter table public.audit_logs alter column created_at set default now();
        end if;
    else
        create table if not exists public.activity_log (
            id bigint generated always as identity primary key,
            created_at timestamptz not null default now(),
            actor text not null, role text not null, module text not null,
            action text not null, description text not null, status text not null
        );
        alter table public.activity_log add column if not exists search_text text generated always as
            (actor || ' ' || module || ' ' || action || ' ' || description) stored;
        alter table public.activity_log enable row level security;
        grant usage on sequence public.activity_log_id_seq to service_role;
    end if;
end $$;
revoke all on public.activity_log from public, anon, authenticated, service_role;
grant select, insert on public.activity_log to service_role;
alter table public.admin_notifications add column if not exists is_read boolean not null default false;

-- Keep the original inbox compatible and feed the dashboard's general activity inbox.
alter table public.admin_alerts drop constraint if exists admin_alerts_category_check;
alter table public.admin_alerts add constraint admin_alerts_category_check check
    (category in ('training','unmatched','resolved','dismissed','directory','registration','history','account'));
create or replace function public.vista_activity_alert() returns trigger
language plpgsql security definer set search_path = '' as $$
declare category_name text; event_key uuid := gen_random_uuid();
begin
    category_name := case new.action
        when 'unanswered' then 'unmatched' when 'registered' then 'registration'
        when 'history_cleared' then 'history' when 'reset_password' then 'account'
        when 'link_unresolved' then 'resolved' when 'dismiss_unresolved' then 'dismissed'
        when 'update_offices' then 'directory' when 'trigger_training' then 'training'
        when 'training_finished' then 'training' when 'retrain' then 'training' else null end;
    if category_name is not null then
        insert into public.admin_alerts(event_id,username,category,title,message,status,details)
        select event_key, username, category_name, initcap(replace(new.action,'_',' ')),
               new.description, new.status, jsonb_build_object('activity_id',new.id,'actor',to_jsonb(new)->>tg_argv[0])
        from public.admin_users;
    end if;
    return new;
end $$;
do $$
begin
    if (select relkind from pg_class where oid='public.activity_log'::regclass) = 'v' then
        drop trigger if exists vista_activity_alert on public.audit_logs;
        create trigger vista_activity_alert after insert on public.audit_logs
        for each row execute function public.vista_activity_alert('user_name');
    else
        drop trigger if exists vista_activity_alert on public.activity_log;
        create trigger vista_activity_alert after insert on public.activity_log
        for each row execute function public.vista_activity_alert('actor');
    end if;
end $$;

alter table public.chat_logs add column if not exists citizen_uid text;
create or replace function public.vista_chat_activity() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
    insert into public.activity_log(actor,role,module,action,description,status)
    values (coalesce(new.citizen_uid,'Guest'),case when new.citizen_uid is null then 'guest' else 'citizen' end,
        'Chat',case when new.needs_review then 'unanswered' else 'answered' end,
        left(new.user_message,500),case when new.needs_review then 'needs review' else 'completed' end);
    return new;
end $$;
drop trigger if exists vista_chat_activity on public.chat_logs;
create trigger vista_chat_activity after insert on public.chat_logs
for each row execute function public.vista_chat_activity();

create or replace function public.vista_register_citizen(p_uid text) returns void
language plpgsql set search_path = '' as $$
begin
    -- Serialize registration for this UID without imposing uniqueness on historical rows.
    perform pg_advisory_xact_lock(hashtextextended('vista-registration:' || p_uid, 0));
    insert into public.activity_log(actor,role,module,action,description,status)
    select p_uid,'citizen','Accounts','registered','Citizen verified their account.','completed'
    where not exists (
        select 1 from public.activity_log where actor=p_uid and role='citizen' and action='registered'
    );
end $$;

-- The server stores only digests of emailed recovery codes and throttle keys.
alter table public.admin_users alter column password_hash type text;
alter table public.admin_users add column if not exists session_version integer not null default 0;
create table if not exists public.vista_recovery (
    username text primary key, digest text not null unique, valid_until timestamptz not null
);
create table if not exists public.vista_mail_limits (key text primary key, until_at timestamptz not null);
alter table public.vista_recovery enable row level security;
alter table public.vista_mail_limits enable row level security;
revoke all on public.vista_recovery, public.vista_mail_limits from public, anon, authenticated, service_role;
create or replace function public.vista_mail_slot(p_key text, p_seconds integer) returns boolean
language plpgsql security definer set search_path = '' as $$
begin
    delete from public.vista_mail_limits where until_at < now() - interval '1 hour';
    insert into public.vista_mail_limits values (p_key, now()+make_interval(secs=>p_seconds))
    on conflict (key) do update set until_at=excluded.until_at where public.vista_mail_limits.until_at <= now();
    return found;
end $$;
create or replace function public.vista_issue_reset(p_digest text) returns void
language sql security definer set search_path = '' as $$
    insert into public.vista_recovery values('admin',p_digest,now()+interval '15 minutes')
    on conflict(username) do update set digest=excluded.digest, valid_until=excluded.valid_until;
$$;
create or replace function public.vista_reset_password(p_digest text,p_hash text) returns boolean
language plpgsql security definer set search_path = '' as $$
declare target text;
begin
    delete from public.vista_recovery where digest=p_digest and valid_until>now() returning username into target;
    if target is null then return false; end if;
    update public.admin_users set password_hash=p_hash,session_version=session_version+1 where username=target;
    if not found then raise exception 'Recovery account unavailable'; end if;
    insert into public.activity_log(actor,role,module,action,description,status)
    values(target,'administrator','Accounts','reset_password','Administrator recovered their account by email.','completed');
    return true;
end $$;

revoke all on function public.vista_mail_slot(text,integer),public.vista_issue_reset(text),
    public.vista_reset_password(text,text),public.vista_register_citizen(text),
    public.vista_chat_activity(),public.vista_activity_alert() from public, anon, authenticated;
grant execute on function public.vista_mail_slot(text,integer),public.vista_issue_reset(text),
    public.vista_reset_password(text,text),public.vista_register_citizen(text) to service_role;
alter table public.feedback add column if not exists citizen_uid text;
create or replace function public.vista_feedback_activity() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
    insert into public.activity_log(actor,role,module,action,description,status)
    values(coalesce(new.citizen_uid,'Guest'),case when new.citizen_uid is null then 'guest' else 'citizen' end,
        'Feedback','submitted_feedback','Submitted feedback on a chatbot answer.','completed');
    return new;
end $$;
drop trigger if exists vista_feedback_activity on public.feedback;
create trigger vista_feedback_activity after insert on public.feedback
for each row execute function public.vista_feedback_activity();
revoke all on function public.vista_feedback_activity() from public, anon, authenticated;

create or replace function public.vista_alert_page(p_username text,p_offset integer)
returns jsonb language sql stable set search_path = '' as $$
    select jsonb_build_object('total',count(*),'unread_count',count(*) filter(where not is_read),
        'alerts',coalesce((select jsonb_agg(to_jsonb(t) order by t.updated_at desc,t.id desc)
          from (select id,title,message,status,details,updated_at,is_read from public.admin_alerts
                where username=p_username order by updated_at desc,id desc limit 50 offset p_offset) t),'[]'::jsonb))
    from public.admin_alerts where username=p_username;
$$;
revoke all on function public.vista_alert_page(text,integer) from public,anon,authenticated;
grant execute on function public.vista_alert_page(text,integer) to service_role;
-- Preserve existing unanswered-question notifications and each recipient's read state.
insert into public.admin_alerts(event_id,username,category,title,message,status,details,is_read,created_at,updated_at)
select md5('vista-legacy-' || n.query_id::text)::uuid,n.recipient,'unmatched','Unanswered question',n.question,
       'needs review',jsonb_build_object('query_id',n.query_id),n.is_read,n.created_at,n.created_at
from public.admin_notifications n
where not exists(select 1 from public.admin_alerts a where a.category='unmatched'
    and a.username=n.recipient and a.message=n.question)
on conflict(event_id,username) do nothing;
commit;

select 'VISTA database update complete' as result,
       case when relkind = 'v' then 'audit_logs' else 'activity_log' end as audit_storage
from pg_class where oid = 'public.activity_log'::regclass;
