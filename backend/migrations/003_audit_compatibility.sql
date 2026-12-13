-- VISTA 003. Apply once after 002_accounts_and_audit.sql.
-- Keep legacy audit values valid and also accept the roles and statuses written by VISTA.
-- Only changes the two single-column checks on the legacy audit table.
begin;
set local lock_timeout = '5s';

do $migration$
declare
    item record;
    original text;
begin
    if to_regclass('public.activity_log') is null then
        raise exception 'Run 002_accounts_and_audit.sql first.';
    end if;
    if (select relkind from pg_class where oid = 'public.activity_log'::regclass) <> 'v' then
        -- Fresh installations have an independent activity_log with no legacy checks.
        return;
    end if;

    for item in select * from (values
        ('user_role', 'audit_logs_user_role_check', array['guest','citizen','administrator']),
        ('status', 'audit_logs_status_check', array['completed','failed','accepted','needs review'])
    ) as checks(col, check_name, allowed)
    loop
        select pg_get_expr(c.conbin, c.conrelid) into original
        from pg_constraint c
        join pg_attribute a on a.attrelid = c.conrelid and a.attname = item.col
        where c.conrelid = 'public.audit_logs'::regclass
          and c.contype = 'c' and c.conname = item.check_name
          and c.conkey = array[a.attnum];

        if original is null then
            if exists (select 1 from pg_constraint where conrelid = 'public.audit_logs'::regclass
                       and conname = item.check_name) then
                raise exception 'Unexpected audit constraint definition: %', item.check_name;
            end if;
            continue;
        end if;

        -- A new name makes this migration safe to run again.
        execute format('alter table public.audit_logs drop constraint %I,
                        add constraint %I check ((%s) or %I::text = any (%L::text[]))',
                       item.check_name, 'vista_' || item.check_name, original, item.col, item.allowed);
    end loop;
end
$migration$;
commit;

select 'VISTA audit compatibility update complete' as result;
