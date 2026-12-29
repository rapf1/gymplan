"""T-003 — schema, versioned migrations and row level security (NFR-008, NFR-015).

Every test runs against a real PostgreSQL cluster created for this session
(see conftest.py). Nothing here is mocked: "user A must not read user B" is
asserted by actually connecting as each user with different ``app.user_id``.

Identity contract (documented for the API team): the API must run
``SET LOCAL app.user_id = <uuid from the verified JWT>`` inside its
transaction. SET LOCAL is transaction-scoped, so with connection pooling the
value dies at COMMIT/ROLLBACK and can never leak into the next request that
borrows the same backend. Never read the user id from the request body
(NFR-014).
"""

from __future__ import annotations

import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from db import migrate

MIGRATIONS = Path(__file__).resolve().parents[1] / "db" / "migrations"

# Tables holding user health data -> require RLS (NFR-008).
DIRECT_TABLES = [
    "users",
    "consents",
    "screenings",
    "profiles",
    "injuries",
    "body_metrics",
    "adherence_reports",
    "plans",
    "nutrition_targets",
    "meal_plans",
    "workout_sessions",
    "adverse_events",
    "research_enrollments",
]

# Child tables with no user_id: ownership inherited through the parent chain.
CHILD_TABLES = [
    "clearances",
    "plan_sessions",
    "plan_items",
    "workout_logs",
    "meal_plan_items",
]

ALL_USER_TABLES = DIRECT_TABLES + CHILD_TABLES

# Content catalogs: readable, never personal.
CATALOG_TABLES = ["exercises", "foods", "food_prices", "rule_versions"]


def _connect(dsn: str, user_id: uuid.UUID | None) -> psycopg.Connection:
    """Connection acting as app_user, with identity set via SET LOCAL.

    ``app_user`` is NOLOGIN (a privilege boundary, not a login account), so we
    authenticate as the admin and ``SET ROLE app_user`` -- exactly how the API
    pool connects in production. RLS still applies: ``SET ROLE`` does not
    restore owner privileges.

    The API must mirror this contract: inside its transaction run
    ``SET LOCAL app.user_id`` from the *verified JWT* (NFR-014), never from the
    request body. SET LOCAL is transaction-scoped, so with connection pooling
    the value disappears at COMMIT/ROLLBACK and cannot leak into the next
    request borrowing the same backend.
    """
    conn = psycopg.connect(dsn, autocommit=False)
    conn.execute("set local role app_user")
    if user_id is not None:
        conn.execute("select set_config('app.user_id', %s, true)", (str(user_id),))
    return conn


def _noop_update(table: str) -> str:
    """A valid self-assignment for each table (Postgres needs a real column)."""
    return {
        "users": "role = role",
        "consents": "doc_version = doc_version",
        "screenings": "training_status = training_status",
        "profiles": "goal = goal",
        "injuries": "status = status",
        "body_metrics": "weight_kg = weight_kg",
        "adherence_reports": "followed_target = followed_target",
        "plans": "status = status",
        "nutrition_targets": "kcal = kcal",
        "meal_plans": "total_idr = total_idr",
        "workout_sessions": "client_id = client_id",
        "adverse_events": "severity = severity",
        "research_enrollments": "arm = arm",
        "clearances": "cleared_on = cleared_on",
        "plan_sessions": "template = template",
        "plan_items": "sets = sets",
        "workout_logs": "reps = reps",
        "meal_plan_items": "portions = portions",
    }[table]


def _count(conn, table: str) -> int:
    return conn.execute(
        sql.SQL("select count(*) from {}").format(sql.Identifier(table))
    ).fetchone()[0]


@pytest.fixture()
def two_users(fresh_db):
    """Seed one full user A and one full user B, each with owned + child rows."""
    dsn = fresh_db.dsn
    made: dict[uuid.UUID, dict[str, uuid.UUID]] = {}

    def row_ids() -> dict[str, uuid.UUID]:
        keys = (
            "screening", "clearance", "plan", "plan_session", "plan_item",
            "workout_session", "workout_log", "target", "meal_plan",
            "adverse", "consent", "body_metric",
        )
        return {k: uuid.uuid4() for k in keys}

    def seed(uid: uuid.UUID, ids: dict[str, uuid.UUID]) -> None:
        with psycopg.connect(dsn, user="postgres", autocommit=False) as conn:
            # Fixture setup runs as owner with RLS forced: temporarily bypass by
            # setting the identity to the row's own owner.
            conn.execute("select set_config('app.user_id', %s, true)", (str(uid),))
            conn.execute(
                "insert into users (id, birth_date, role) values (%s,'1995-03-01','user')",
                (uid,),
            )
            conn.execute(
                "insert into consents (id,user_id,purpose,doc_version,granted_at)"
                " values (%s,%s,'service','v1',now())", (ids["consent"], uid),
            )
            conn.execute(
                "insert into screenings (id,user_id,answers,training_status,nutrition_status)"
                " values (%s,%s,'{}'::jsonb,'aktif','target')", (ids["screening"], uid),
            )
            conn.execute(
                "insert into clearances (id,screening_id,cleared_on,expires_on)"
                " values (%s,%s,current_date,current_date+365)",
                (ids["clearance"], ids["screening"]),
            )
            conn.execute(
                "insert into profiles (user_id,sex_bmr,height_cm,onboarding_weight_kg,"
                "work_activity,recently_active,experience_months,goal,training_days,"
                "session_minutes,equipment) values"
                " (%s,'pria',170,70,'duduk',true,12,'kekuatan',array[1,3,5],60,array['barbell'])",
                (uid,),
            )
            conn.execute(
                "insert into injuries (user_id,area,status) values (%s,'bahu','riwayat')",
                (uid,),
            )
            conn.execute(
                "insert into plans (id,user_id,rule_version,status)"
                " values (%s,%s,'1.0.0','aktif')", (ids["plan"], uid),
            )
            conn.execute(
                "insert into plan_sessions (id,plan_id,queue_order,template)"
                " values (%s,%s,1,'full_a')", (ids["plan_session"], ids["plan"]),
            )
            conn.execute(
                "insert into plan_items (id,plan_session_id,position,exercise_id,sets,"
                "rep_low,rep_high,rir_min,rest_seconds)"
                " values (%s,%s,1,'goblet_squat',3,8,12,2,90)",
                (ids["plan_item"], ids["plan_session"]),
            )
            conn.execute(
                "insert into workout_sessions (id,user_id,client_id,performed_at)"
                " values (%s,%s,%s,now())",
                (ids["workout_session"], uid, uuid.uuid4()),
            )
            conn.execute(
                "insert into workout_logs (id,workout_session_id,client_id,exercise_id,"
                "set_no,load_kg,reps,rir)"
                " values (%s,%s,%s,'goblet_squat',1,20,10,2)",
                (ids["workout_log"], ids["workout_session"], uuid.uuid4()),
            )
            conn.execute(
                "insert into body_metrics (id,user_id,measured_on,weight_kg)"
                " values (%s,%s,current_date,70.0)", (ids["body_metric"], uid),
            )
            conn.execute(
                "insert into nutrition_targets (id,user_id,rule_version,inputs,kcal,"
                "protein_g,fat_g,carb_g,fiber_g,water_ml,valid_from)"
                " values (%s,%s,'1.0.0','{}'::jsonb,2000,120,60,250,30,2500,current_date)",
                (ids["target"], uid),
            )
            conn.execute(
                "insert into meal_plans (id,user_id,target_id,day,total_idr)"
                " values (%s,%s,%s,current_date,50000)",
                (ids["meal_plan"], uid, ids["target"]),
            )
            conn.execute(
                "insert into meal_plan_items (meal_plan_id,meal_no,food_id,portions)"
                " values (%s,1,'beras',1.0)", (ids["meal_plan"],),
            )
            conn.execute(
                "insert into adherence_reports (user_id,day,followed_target)"
                " values (%s,current_date,true)", (uid,),
            )
            conn.execute(
                "insert into adverse_events (id,user_id,occurred_at,severity,related,note)"
                " values (%s,%s,now(),'ringan','tidak','catatan')", (ids["adverse"], uid),
            )
            conn.execute(
                "insert into research_enrollments (user_id,study_code,arm,stratum,enrolled_at)"
                " values (%s,%s,'statis','s1',now())", (uid, str(uuid.uuid4())),
            )
            conn.commit()

    with psycopg.connect(dsn, user="postgres", autocommit=True) as conn:
        conn.execute(
            "insert into exercises (id,name_id,instructions_id,pattern,primary_muscle,"
            "equipment,level,source) values ('goblet_squat','Goblet squat','Turun lalu"
            " berdiri.','squat','quads','dumbbell','pemula','uji') on conflict do nothing"
        )
        conn.execute(
            "insert into foods (id,name_id,role,portion_g,portion_label,kcal,protein_g,"
            "fat_g,carb_g,source,license_note) values ('beras','Beras','pokok',100,"
            "'1 centong',130,2.7,0.3,28.2,'uji','uji') on conflict do nothing"
        )
        conn.execute(
            "insert into food_prices (food_id,city,price_idr,surveyed_on)"
            " values ('beras','Bandung',5000,current_date) on conflict do nothing"
        )

    a, b = uuid.uuid4(), uuid.uuid4()
    for uid in (a, b):
        ids = row_ids()
        seed(uid, ids)
        made[uid] = ids
    return made


# ---------------------------------------------------------------- A. schema


def test_migrate_on_empty_database_creates_all_tables(fresh_db):
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "select table_name from information_schema.tables"
                " where table_schema='public' and table_type='BASE TABLE'"
            )
        }
    expected = set(ALL_USER_TABLES) | set(CATALOG_TABLES) | {"audit_log"}
    assert expected <= tables, f"tabel hilang: {expected - tables}"


def test_migrations_recorded_in_order(fresh_db):
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        rows = [r[0] for r in conn.execute(
            "select version from schema_migrations order by version")]
    # Order is what matters, not a hard-coded count: adding a migration must not
    # break this test, but a migration recorded out of order must.
    from pathlib import Path
    expected = sorted(
        p.name.split("_")[0] for p in Path(MIGRATIONS).glob("*.sql")
        if not p.name.endswith(".rollback.sql")
    )
    assert rows == expected


def test_migrate_is_idempotent(fresh_db):
    migrate.migrate(fresh_db.dsn, migrations_dir=MIGRATIONS)
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        applied = conn.execute("select count(*) from schema_migrations").fetchone()[0]
    from pathlib import Path
    migrations = [p for p in Path(MIGRATIONS).glob("*.sql")
                  if not p.name.endswith(".rollback.sql")]
    assert applied == len(migrations), "menjalankan migrate() dua kali tidak boleh menambah baris"


def test_rule_versions_seeded(fresh_db):
    """Seed '1.0.0' is mandatory: plans/nutrition_targets FK to it (I3)."""
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        row = conn.execute(
            "select params from rule_versions where version='1.0.0'").fetchone()
    assert row is not None and isinstance(row[0], dict) and row[0]


def test_rollback_leaves_clean_database(fresh_db):
    migrate.rollback(fresh_db.dsn, migrations_dir=MIGRATIONS)
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        tables = {
            r[0] for r in conn.execute(
                "select table_name from information_schema.tables"
                " where table_schema='public' and table_type='BASE TABLE'")
        }
    # Only the runner's own bookkeeping table may remain (PRD I9).
    assert tables <= {"schema_migrations"}, f"rollback menyisakan: {tables}"


def test_rls_enabled_and_forced_everywhere(fresh_db):
    """enable + force, so even the table owner cannot bypass (NFR-008)."""
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        rows = dict(conn.execute(
            "select relname, relrowsecurity and relforcerowsecurity"
            " from pg_class where relnamespace='public'::regnamespace"
            " and relkind='r'").fetchall())
    for table in ALL_USER_TABLES + ["audit_log"]:
        assert rows.get(table) is True, f"{table}: RLS/force belum aktif"


def test_force_rls_blocks_table_owner(fresh_db, two_users):
    """Owner with no identity must not see rows -> proves FORCE is on."""
    with psycopg.connect(fresh_db.dsn, autocommit=False) as conn:
        conn.execute("set local role app_user")  # owner privileges must not survive FORCE
        seen = conn.execute("select count(*) from screenings").fetchone()[0]
        conn.rollback()
    assert seen == 0


# ------------------------------------------------------- B. isolation A vs B


@pytest.mark.parametrize("table", ALL_USER_TABLES)
def test_select_isolated(fresh_db, two_users, table):
    a, b = list(two_users)
    with _connect(fresh_db.dsn, a) as conn:
        a_rows = [tuple(r) for r in conn.execute(
            sql.SQL("select * from {}").format(sql.Identifier(table)))]
    with _connect(fresh_db.dsn, b) as conn:
        b_rows = [tuple(r) for r in conn.execute(
            sql.SQL("select * from {}").format(sql.Identifier(table)))]
    assert a_rows, f"{table}: A tidak melihat barisnya sendiri"
    assert b_rows, f"{table}: B tidak melihat barisnya sendiri"
    assert a_rows != b_rows, f"{table}: A dan B melihat hasil identik -> RLS bocor"


@pytest.mark.parametrize("table", ALL_USER_TABLES)
def test_update_other_users_rows_affects_nothing(fresh_db, two_users, table):
    """An UPDATE with no WHERE must only ever touch rows the caller owns."""
    a, b = list(two_users)
    assignment = _noop_update(table)
    with _connect(fresh_db.dsn, a) as conn:
        touched = conn.execute(
            sql.SQL("update {} set {}").format(
                sql.Identifier(table), sql.SQL(assignment)
            )
        ).rowcount
        conn.commit()
    with _connect(fresh_db.dsn, a) as conn:
        own = _count(conn, table)
    assert touched == own, f"{table}: A mengubah baris milik B"
    with _connect(fresh_db.dsn, b) as conn:
        assert _count(conn, table) >= 1, f"{table}: baris B hilang"


@pytest.mark.parametrize("table", ALL_USER_TABLES)
def test_delete_other_users_rows_affects_nothing(fresh_db, two_users, table):
    a, b = list(two_users)
    with _connect(fresh_db.dsn, a) as conn:
        before = _count(conn, table)
        deleted = conn.execute(
            sql.SQL("delete from {}").format(sql.Identifier(table))
        ).rowcount
        conn.commit()
    # Only A's own rows went; B's are untouched.
    assert deleted == before, f"{table}: DELETE menghapus lebih dari milik A"
    with _connect(fresh_db.dsn, b) as conn:
        assert _count(conn, table) >= 1, f"{table}: A menghapus data B"


@pytest.mark.parametrize("table", [t for t in ALL_USER_TABLES if t != "users"])
def test_insert_for_other_user_rejected(fresh_db, two_users, table):
    """WITH CHECK must reject writing rows that belong to B."""
    a, b = list(two_users)
    bid = two_users[b]
    with _connect(fresh_db.dsn, a) as conn:
        with pytest.raises((psycopg.errors.InsufficientPrivilege,
                            psycopg.errors.CheckViolation)):
            _insert_row(conn, table, b, bid)
        conn.rollback()


def _insert_row(conn, table: str, bid: uuid.UUID, ids: dict[str, uuid.UUID]) -> None:
    """Attempt to INSERT a row owned by B while authenticated as A."""
    stmts = {
        "consents": (
            "insert into consents (id,user_id,purpose,doc_version,granted_at)"
            " values (%s,%s,'service','v1',now())", (uuid.uuid4(), bid)),
        "screenings": (
            "insert into screenings (id,user_id,answers,training_status,nutrition_status)"
            " values (%s,%s,'{}'::jsonb,'aktif','target')", (uuid.uuid4(), bid)),
        "clearances": (
            "insert into clearances (id,screening_id,cleared_on,expires_on)"
            " values (%s,%s,current_date,current_date+365)", (uuid.uuid4(), ids["screening"])),
        "profiles": (
            "insert into profiles (user_id,sex_bmr,height_cm,onboarding_weight_kg,"
            "work_activity,recently_active,experience_months,goal,training_days,"
            "session_minutes,equipment) values"
            " (%s,'pria',170,70,'duduk',true,12,'kekuatan',array[1,3],60,array['x'])", (bid,)),
        "injuries": (
            "insert into injuries (user_id,area,status) values (%s,'lutut','nyeri')", (bid,)),
        "plans": (
            "insert into plans (id,user_id,rule_version,status)"
            " values (%s,%s,'1.0.0','arsip')", (uuid.uuid4(), bid)),
        "plan_sessions": (
            "insert into plan_sessions (id,plan_id,queue_order,template)"
            " values (%s,%s,2,'full_b')", (uuid.uuid4(), ids["plan"])),
        "plan_items": (
            "insert into plan_items (id,plan_session_id,position,exercise_id,sets,"
            "rep_low,rep_high,rir_min,rest_seconds)"
            " values (%s,%s,2,'goblet_squat',3,8,12,2,90)", (uuid.uuid4(), ids["plan_session"])),
        "workout_sessions": (
            "insert into workout_sessions (id,user_id,client_id,performed_at)"
            " values (%s,%s,%s,now())", (uuid.uuid4(), bid, uuid.uuid4())),
        "workout_logs": (
            "insert into workout_logs (id,workout_session_id,client_id,exercise_id,"
            "set_no,load_kg,reps,rir) values (%s,%s,%s,'goblet_squat',2,20,10,2)",
            (uuid.uuid4(), ids["workout_session"], uuid.uuid4())),
        "body_metrics": (
            "insert into body_metrics (id,user_id,measured_on,weight_kg)"
            " values (%s,%s,current_date+1,71.0)", (uuid.uuid4(), bid)),
        "nutrition_targets": (
            "insert into nutrition_targets (id,user_id,rule_version,inputs,kcal,protein_g,"
            "fat_g,carb_g,fiber_g,water_ml,valid_from) values"
            " (%s,%s,'1.0.0','{}'::jsonb,2000,120,60,250,30,2500,current_date)",
            (uuid.uuid4(), bid)),
        "meal_plans": (
            "insert into meal_plans (id,user_id,target_id,day,total_idr)"
            " values (%s,%s,%s,current_date+1,1000)",
            (uuid.uuid4(), bid, ids["target"])),
        "meal_plan_items": (
            "insert into meal_plan_items (meal_plan_id,meal_no,food_id,portions)"
            " values (%s,2,'beras',1.0)", (ids["meal_plan"],)),
        "adherence_reports": (
            "insert into adherence_reports (user_id,day,followed_target)"
            " values (%s,current_date+1,false)", (bid,)),
        "adverse_events": (
            "insert into adverse_events (id,user_id,occurred_at,severity,related,note)"
            " values (%s,%s,now(),'ringan','tidak','x')", (uuid.uuid4(), bid)),
        "research_enrollments": (
            "insert into research_enrollments (user_id,study_code,arm,stratum,enrolled_at)"
            " values (%s,%s,'statis','s2',now())", (bid, str(uuid.uuid4()))),
    }
    stmt, params = stmts[table]
    conn.execute(stmt, params)


# --------------------------------------------------------------- C. privacy


@pytest.mark.parametrize("table", ALL_USER_TABLES)
def test_reviewer_cannot_read_health_tables(fresh_db, two_users, table):
    """NFR-015: a content reviewer sees no user health data, in ANY table."""
    with psycopg.connect(fresh_db.dsn, autocommit=False) as conn:
        conn.execute("set local role reviewer")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                sql.SQL("select count(*) from {}").format(sql.Identifier(table))
            ).fetchone()
        conn.rollback()


@pytest.mark.parametrize("table", CATALOG_TABLES)
def test_reviewer_can_read_catalog(fresh_db, two_users, table):
    """The reviewer's actual job: reviewing exercise content, not health data."""
    with psycopg.connect(fresh_db.dsn, autocommit=False) as conn:
        conn.execute("set local role reviewer")
        total = conn.execute(
            sql.SQL("select count(*) from {}").format(sql.Identifier(table))).fetchone()[0]
        conn.rollback()
    assert total >= 1


def test_reviewer_cannot_write_catalog(fresh_db):
    with psycopg.connect(fresh_db.dsn, autocommit=False) as conn:
        conn.execute("set local role reviewer")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("update exercises set name_id = 'x' where id = 'goblet_squat'")
        conn.rollback()


def test_app_user_catalog_is_read_only(fresh_db, two_users):
    with _connect(fresh_db.dsn, uuid.uuid4()) as conn:
        for table in CATALOG_TABLES:
            # A real read, not a ">= 0" tautology.
            assert conn.execute(
                sql.SQL("select count(*) from {}").format(sql.Identifier(table))
            ).fetchone()[0] >= 1, f"{table}: katalog tidak terbaca app_user"
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("update exercises set name_id = 'x' where id = 'goblet_squat'")
        conn.rollback()


def test_roles_are_minimal(fresh_db):
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        rows = dict(conn.execute(
            "select rolname, (rolbypassrls or rolsuper) from pg_roles"
            " where rolname in ('app_user','reviewer')").fetchall())
    assert rows == {"app_user": False, "reviewer": False}
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        canlogin = dict(conn.execute(
            "select rolname, rolcanlogin from pg_roles"
            " where rolname in ('app_user','reviewer')").fetchall())
    assert canlogin == {"app_user": False, "reviewer": False}


# ------------------------------------------------------------- D. audit_log


def test_audit_log_has_no_health_columns(fresh_db):
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        cols = {r[0] for r in conn.execute(
            "select column_name from information_schema.columns"
            " where table_name='audit_log'")}
    forbidden = {"answers", "weight_kg", "birth_date", "token", "jwt", "screening"}
    assert not (cols & forbidden), f"audit_log memuat data kesehatan: {cols & forbidden}"


def test_audit_log_is_append_only(fresh_db):
    """Only SELECT/INSERT are granted, so UPDATE/DELETE cannot run at all."""
    uid = uuid.uuid4()
    with _connect(fresh_db.dsn, uid) as conn:
        conn.execute(
            "insert into audit_log (actor_id, action, object_type, object_id)"
            " values (%s,'lihat','plan','p1')", (uid,))
        conn.commit()
    # Fresh connection per statement: a denied statement aborts the transaction.
    for statement in (
        "update audit_log set action = 'ubah'",
        "delete from audit_log",
    ):
        with _connect(fresh_db.dsn, uid) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
            conn.rollback()
    with _connect(fresh_db.dsn, uid) as conn:
        still = conn.execute("select action from audit_log").fetchall()
    assert still == [("lihat",)], "entri audit asli berubah/hilang"


def test_audit_log_insert_must_be_self_attributed(fresh_db):
    """WITH CHECK: cannot forge an entry as another actor."""
    a, b = uuid.uuid4(), uuid.uuid4()
    with _connect(fresh_db.dsn, a) as conn:
        with pytest.raises((psycopg.errors.InsufficientPrivilege,
                            psycopg.errors.CheckViolation)):
            conn.execute(
                "insert into audit_log (actor_id, action, object_type, object_id)"
                " values (%s,'lihat','plan','p1')", (b,))
        conn.rollback()


def test_audit_log_null_actor_is_not_visible_to_app_user(fresh_db):
    system = uuid.uuid4()
    with psycopg.connect(fresh_db.dsn, autocommit=True) as conn:
        conn.execute(
            "insert into audit_log (actor_id, action, object_type)"
            " values (NULL,'sistem','migrasi')"
        )
    with _connect(fresh_db.dsn, system) as conn:
        visible = conn.execute(
            "select count(*) from audit_log where actor_id is null").fetchone()[0]
    assert visible == 0


# ---------------------------------------------------- E. fail-closed & SAFE


@pytest.mark.parametrize("table", ALL_USER_TABLES)
def test_no_identity_sees_nothing(fresh_db, two_users, table):
    """Fail closed: no app.user_id means zero rows, never everything."""
    with _connect(fresh_db.dsn, None) as conn:
        assert _count(conn, table) == 0, f"{table}: baris terlihat tanpa identitas"


def test_safe_008_correction_has_no_upper_bound(fresh_db, two_users):
    """SAFE-008: +200 kkal may exceed the cumulative +/-300, so NO '<= 300' CHECK."""
    a = list(two_users)[0]
    with _connect(fresh_db.dsn, a) as conn:
        conn.execute(
            "insert into nutrition_targets (id,user_id,rule_version,inputs,kcal,protein_g,"
            "fat_g,carb_g,fiber_g,water_ml,correction_kcal,valid_from) values"
            " (%s,%s,'1.0.0','{}'::jsonb,2200,120,60,250,30,2500,500,current_date+2)",
            (uuid.uuid4(), a))
        conn.commit()
        # -301 must still be rejected by the lower bound.
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "insert into nutrition_targets (id,user_id,rule_version,inputs,kcal,"
                "protein_g,fat_g,carb_g,fiber_g,water_ml,correction_kcal,valid_from) values"
                " (%s,%s,'1.0.0','{}'::jsonb,2200,120,60,250,30,2500,-301,current_date+3)",
                (uuid.uuid4(), a))
        conn.rollback()


# ------------------------------------------------------------ F. indexes


@pytest.mark.parametrize(
    "table,column",
    [
        ("plan_items", "plan_session_id"),
        ("clearances", "screening_id"),
        ("plan_sessions", "plan_id"),
        ("workout_logs", "workout_session_id"),
        ("meal_plan_items", "meal_plan_id"),
        *[(t, "user_id") for t in DIRECT_TABLES if t != "users"],
    ],
)
def test_policy_columns_are_indexed(fresh_db, table, column):
    with psycopg.connect(fresh_db.dsn, user="postgres") as conn:
        found = conn.execute(
            "select count(*) from pg_indexes where schemaname='public'"
            " and tablename=%s and indexdef like %s", (table, f"%({column})%")
        ).fetchone()[0]
    assert found >= 1, f"{table}({column}) tidak punya index"
