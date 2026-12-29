# Security (bonus 10)

Least privilege: every process gets the narrowest role that still lets it do its job, and
human readers get read-only roles. Roles are created on the first start of an empty
volume by [`docker/postgres/init.sh`](../docker/postgres/init.sh),
[`dwh_schema.sql`](../docker/postgres/sql/dwh_schema.sql) and
[`docker/mongo/init-users.js`](../docker/mongo/init-users.js).

## Roles

| Store | Role | Used by | Can | Cannot |
| --- | --- | --- | --- | --- |
| Postgres | `etl_writer` | Spark batch job, quality checks | own and write `staging` and `dwh` in `transit_dwh` | connect to `airflow`, use `public` |
| Postgres | `analyst_ro` | dashboards, ad-hoc SQL | `SELECT` on `dwh` (incl. tables created later, via default privileges) | write anything, read `staging`, create objects |
| Postgres | `postgres` | Airflow metadata DB only | superuser | - |
| MongoDB | `etl` | Airflow extract / load tasks, Spark | `readWrite` on `transit_raw` | anything outside `transit_raw` (e.g. `admin`) |
| MongoDB | `analyst` | exploration | `read` on `transit_raw` | insert / update / delete |
| MongoDB | `root` | container init only | everything | - |

Hardening that is easy to miss:

- `REVOKE ALL ON SCHEMA public FROM PUBLIC` in `transit_dwh`: nobody can create tables
  in `public` by accident.
- New databases grant `CONNECT` to `PUBLIC` by default. The first verification run below
  found that `etl_writer` could connect to the `airflow` database, so `init.sh` now
  revokes it on both databases.
- `ALTER DEFAULT PRIVILEGES ... GRANT SELECT ON TABLES TO analyst_ro`: tables the ETL role
  creates later are readable without a manual `GRANT`.
- Secrets come from `.env` (git-ignored); the values in `docker-compose.yml` are dev-only
  defaults. `detect-private-key` runs as a pre-commit hook.

## Comparison services

The `dashboard` and `batch` profiles start FastAPI with Streamlit. The `api` profile also supports running FastAPI independently. [`docker-compose.yml`](../docker-compose.yml) binds the API port to host loopback (`127.0.0.1`), just like the database and admin ports. The dashboard and API use `analyst_ro` for transit and weather reads. Only the batch writer provisions site mappings and stores weather hours. The mobile app needs only a public API origin. Never put database or ingestion credentials into `EXPO_PUBLIC_*` values.

Keep `COMPARE_DEMO_ENABLED` off outside a demonstration. Configure `API_CORS_ORIGINS` with the exact browser origins needed for the preview. CORS does not authenticate clients. The development API has no account system. Keep it on a trusted network and add TLS and access controls before exposing it publicly. The container disables Uvicorn access logs. Its middleware logs the matched route template, status, duration and request ID without query strings or request bodies.

Verify the current role and weather permissions through a connection authenticated as the reader. Expect `analyst_ro`, true and false.

```sql
SELECT current_user,
       has_table_privilege(current_user, 'dwh.weather_hour', 'SELECT') AS can_read,
       has_table_privilege(current_user, 'dwh.weather_hour', 'INSERT') AS can_write;
```

## Verification (read-only privilege checks)

To verify `analyst_ro` privileges safely against a populated warehouse without executing any write statement, run the read-only privilege query through the reader connection. Expect `analyst_ro`, `t`, and `f`:

```shell
docker exec -e PGPASSWORD=analyst_dev_password transit-postgres \
  psql -h 127.0.0.1 -U analyst_ro -d transit_dwh -c \
  "SELECT current_user,
          has_table_privilege(current_user, 'dwh.fact_ride', 'SELECT') AS can_read,
          has_table_privilege(current_user, 'dwh.fact_ride', 'DELETE') AS can_delete;"
```

Never run `DELETE`, `INSERT`, or `UPDATE` against a real warehouse to verify permission denial — if privileges ever drift, the check itself can modify or remove data. Keep write-based role tests strictly in a disposable database.

Historical role checks run in a disposable verification environment confirmed:

```text
-- analyst_ro: SELECT current_user,
--   has_table_privilege(current_user, 'dwh.fact_ride', 'SELECT') AS can_read,
--   has_table_privilege(current_user, 'dwh.fact_ride', 'DELETE') AS can_delete;
 analyst_ro | t | f
-- analyst_ro: SELECT count(*) FROM dwh.fact_ride
3951
-- analyst_ro: SELECT count(*) FROM staging.fact_ride
ERROR:  permission denied for schema staging
-- analyst_ro: CREATE TABLE public.t (x int)
ERROR:  permission denied for schema public
-- etl_writer: connect to database airflow (after the fix)
DETAIL:  User does not have CONNECT privilege.
-- mongo analyst: db.gtfs_rides.countDocuments({})
3951
-- mongo etl: db.getSiblingDB("admin").system.users.find()
Unauthorized
```
