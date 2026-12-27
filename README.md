# ניטור תחבורה ציבורית בזמן אמת: תכנון מול ביצוע

פרויקט גמר במסלול Cloud Big Data Engineer ב־Naya College (`transit-pipeline`)

המערכת עוקבת אחרי אוטובוסים בישראל בזמן אמת ובודקת אם הם נוסעים לפי התכנון. הנתונים מגיעים מ־OpenBus (הסדנא לידע ציבורי), שמספק גם את לוח הזמנים המתוכנן (GTFS) וגם את הנסיעות שבוצעו בפועל (SIRI) ללא צורך במפתח API.

- **ערוץ Streaming:** מיקומי האוטובוסים עוברים דרך Kafka אל Elasticsearch (`transit-buses`) ומוצגים על מפה חיה ב־Kibana. במקביל, Spark Structured Streaming מחשב מהירות ממוצעת ושיעור עצירות לכל קו בחלונות של 5 דקות (`transit-line-speed`), ובודק כברירת מחדל כל 30 שניות אילו חלונות השתנו.
- **ערוץ Batch:** DAG יומי ב־Airflow אוסף את התכנון ואת הביצוע ל־MongoDB. PySpark מנקה ומחבר ביניהם, שומר Parquet ב־MinIO וטוען Star Schema ל־PostgreSQL. התוצאה: אילו נסיעות מתוכננות לא יצאו, בכמה הנסיעות ארכו יותר מהמתוכנן ובכמה איחרו האוטובוסים לכל תחנה, לפי קו ומפעיל.
- **דשבורד:** Streamlit בעברית מעל ה־Star Schema (משתמש קריאה בלבד `analyst_ro`) עם מדדי היום, דירוג מפעילים, איחורי תחנות על מפה, מגמות לאורך השבוע ומפה חיה מ־Elasticsearch.

[להוראות ההרצה](#quick-start) · [למבנה הפרויקט](#project-structure) · [לארכיטקטורה](#architecture)

## צילום מסך מסביבת העבודה

### מפת אוטובוסים בישראל

כל נקודה מייצגת דיווח מיקום מ־OpenBus. הצבע מציין את סיווג המהירות. בצילום מוצגים גם פרטי קו 96 של נתיב אקספרס ומהירותו בעת הדיווח.

![Israel Live Buses Map](docs/images/buses_map.png)

<a id="quick-start"></a>

## הרצת המערכת (Quick Start)

### דרישות מקדימות

- Docker Desktop מותקן ורץ עם Docker Compose.
- Python 3.10 ומעלה נדרש רק להרצה ידנית או לפיתוח מחוץ ל־Docker.
- חיבור לאינטרנט למשיכת נתונים מ־OpenBus Stride API (ללא צורך במפתח API).

### הרצה בפקודה אחת (מומלץ)

כל הצינור רץ ב־Docker על רשת `transit-net` עם קונטיינרים בעלי קידומת `transit-*`. לא צריך Python במחשב המקומי.

בהרצה הראשונה העתיקו את [`.env.example`](.env.example) ל־`.env` בשורש הפרויקט. אם כבר קיים קובץ `.env`, ודאו שמופיעה בו שורת הפרופילים הבאה בלי לדרוס הגדרות אחרות (כגון סיסמאות):

```ini
COMPOSE_PROFILES=batch,spark
```

כך יעלו יחד ערוץ ה־Streaming, שכבת ה־Batch (MongoDB, PostgreSQL, MinIO, Airflow), הדשבורד ו־Spark Streaming. ללא קובץ `.env` או הגדרת פרופילים יעלו רק שירותי הבסיס של ערוץ ה־Streaming. להפעלת הדשבורד והתלויות שלו בלבד אפשר להשתמש בפרופיל `dashboard` (`docker compose --profile dashboard up -d --build dashboard`).

```shell
docker compose up -d
```

בדקו את המצב באמצעות `docker compose ps -a`. שירותי האתחול `setup`, `minio-init` ו־`airflow-init` אמורים להסתיים בהצלחה עם `Exited (0)`. אחרי שינוי בקוד שנארז בתמונות Docker, הריצו `docker compose up -d --build`.

| שירות | שם קונטיינר | תפקיד |
| --- | --- | --- |
| `kafka`, `kafka-ui`, `elasticsearch`, `kibana` | `transit-kafka`, `transit-kafka-ui`, `transit-elasticsearch`, `transit-kibana` | תשתית Streaming וניטור |
| `setup` | `transit-setup` | חד־פעמי: יוצר את האינדקסים (`transit-buses`, `transit-line-speed`), 3 תצוגות נתונים (`transit-buses`, `transit-line-speed`, `pipeline-logs-*`) ומפת האוטובוסים ב־Kibana ומסתיים |
| `bus-producer` | `transit-bus-producer` | מושך מ־OpenBus כל 60 שניות (`BUS_INTERVAL_SEC`, `BUS_LIMIT`) |
| `es-sink` | `transit-es-sink` | Kafka → Elasticsearch (`transit-buses`, קבוצת צרכנים `transit-es-sink`), עבור המפה החיה |
| `landing-sink` | `transit-landing-sink` | Kafka → `data/landing/` כקובצי NDJSON גולמיים (קבוצת צרכנים `transit-landing-sink`), הקלט של שכבת ה־Batch |

לאחר שהשירות `setup` מסיים בהצלחה, המפה זמינה ב־[Kibana → Maps](http://localhost:5601/app/maps): `Israel Live Buses Map`. בדיקת מצב: `docker compose ps`, לוגים: `docker compose logs -f bus-producer es-sink`.

אם פורט 8080 תפוס (למשל על ידי Airflow מקומי), הגדירו ב־`.env` את `KAFKA_UI_PORT=8090`.

### הרצה ידנית (לפיתוח)

הריצו את הפקודות מתיקיית השורש של הפרויקט, שבה נמצא `docker-compose.yml`. כאן שירותי התשתית רצים ב־Docker וסקריפטי Python רצים במחשב המקומי. כדי שהם לא יתנגשו בשירותי הצינור שב־Docker, הפעילו רק את התשתית: `docker compose up -d kafka kafka-ui elasticsearch kibana`.

1. **הקמת סביבה וירטואלית והתקנת תלויות**

   ```bash
   python -m venv .venv
   ```

   הפעילו את הסביבה לפי מערכת ההפעלה.

   **Windows PowerShell**

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   **macOS / Linux**

   ```bash
   source .venv/bin/activate
   ```

   לאחר ההפעלה התקינו את התלויות.

   ```bash
   python -m pip install -r requirements.txt
   ```

2. **הפעלת תשתיות Docker (Kafka, Kafka UI, Elasticsearch, Kibana)**

   ```shell
   docker compose up -d kafka kafka-ui elasticsearch kibana
   ```

   המתינו כ־30–45 שניות לעליית השירותים. האתחול הראשון עשוי להימשך יותר זמן. בדקו באמצעות `docker compose ps` שארבעת השירותים פועלים. לפני שתמשיכו, ודאו ש־[Elasticsearch](http://localhost:9200) מחזיר תשובת JSON ושהאשכול `transit-local` זמין ב־[Kafka UI](http://localhost:8080).

3. **יצירת האינדקסים והמיפוי הגיאוגרפי (`geo_point`) ב־Elasticsearch**

   ```shell
   python setup_es.py
   ```

   הסקריפט יוצר את האינדקסים `transit-buses` ו־`transit-line-speed` ומגדיר את `location` כ־`geo_point` להצגה במפה. הודעת `[SKIP]` מציינת שהאינדקס כבר קיים והמיפוי שלו נשאר ללא שינוי.

4. **הזרמת נתונים ל־Kafka והעברתם ל־Elasticsearch**

   הריצו את ה־Producer ואחריו את הצרכן (ובמידת הצורך גם את `landing_consumer.py` לשמירת NDJSON גולמי):

   ```shell
   python -m transit.bus_producer
   python es_consumer.py
   ```

   ה־Producer מורץ כמודול (`python -m`) כדי לייבא את ההגדרות המשותפות מ־`common/`.

   ה־Producer מבצע משיכה אחת ומסיים (או רץ בלולאה עם `--interval 60`). בשורת `[OK] Produced` מופיע מספר האירועים שנשלחו. הצרכן מאזין לנושא `transit.buses` עד לעצירה ב־`Ctrl+C`. כדי לטעון נתונים נוספים בזמן שהוא פועל, פתחו מסוף נוסף בשורש הפרויקט, הפעילו בו את הסביבה הווירטואלית והריצו שוב את `python -m transit.bus_producer`.

5. **צפייה בממשקים**

   - **Kafka UI** — [http://localhost:8080](http://localhost:8080). באשכול `transit-local` פתחו את `Topics` ובדקו שהגיעו הודעות ל־`transit.buses`.
   - **Elasticsearch** — [http://localhost:9200/_cat/indices?v](http://localhost:9200/_cat/indices?v). לאחר הודעת `Committed` בצרכן בדקו את עמודת `docs.count` באינדקס `transit-buses`. הודעות שלא ניתן לאנדקס (JSON שבור, מזהה חסר, שגיאת מיפוי) לא עוצרות את הצרכן ונשלחות לנושא `pipeline.dlq` יחד עם סיבת הכישלון.
   - **Kibana** — [http://localhost:5601/app/maps](http://localhost:5601/app/maps). הריצו פעם אחת `python setup_kibana.py` (בהרצה ב־Docker השירות `setup` עושה זאת לבד). הסקריפט יוצר כקוד 3 תצוגות נתונים (`transit-buses`, `transit-line-speed`, `pipeline-logs-*`) ומפה אחת: `Israel Live Buses Map` עם צבע לפי `traffic_status`. אין צורך ליצור מפות ידנית.

### משתני סביבה עיקריים

כל ההגדרות (כתובות, נושאים, אינדקסים, גודל batch וסיסמאות) נקראות ממשתני סביבה או מ־`.env`. ראו [`.env.example`](.env.example) ו־[`common/config.py`](common/config.py).

| משתנה | ברירת מחדל | תפקיד |
| --- | --- | --- |
| `COMPOSE_PROFILES` | `batch,spark` (ב־`.env.example`) | פרופילי Docker Compose פעילים (`batch`, `spark`, `dashboard`) |
| `KAFKA_BOOTSTRAP` | `127.0.0.1:9092` (ב־Docker: `kafka:29092`) | כתובת ברוקר Kafka |
| `TRANSIT_TOPIC` / `DLQ_TOPIC` | `transit.buses` / `pipeline.dlq` | נושאי Kafka לנתונים ולשגיאות |
| `CONSUMER_GROUP` / `LANDING_GROUP` | `transit-es-sink` / `transit-landing-sink` | קבוצות הצרכנים ל־Elasticsearch ול־Landing Zone |
| `ES_URL` | `http://127.0.0.1:9200` | כתובת Elasticsearch |
| `TRANSIT_INDEX` / `LINE_SPEED_INDEX` | `transit-buses` / `transit-line-speed` | אינדקסי Elasticsearch לדיווחי מיקום ולחלונות Spark |
| `DWH_HOST` / `DWH_PORT` / `DWH_DB` | `127.0.0.1` / `5434` / `transit_dwh` | חיבור אחיד ל־PostgreSQL DWH מ־Batch, Spark והדשבורד (ב־Docker: `postgres:5432`) |
| `BATCH_MAX_LINES` | `60` | מספר הקווים העמוסים ביותר שנכללים בעיבוד היומי |
| `KAFKA_UI_PORT`, `DASHBOARD_PORT`, `AIRFLOW_PORT`, `SPARK_UI_PORT`, `POSTGRES_PORT`, `MONGO_PORT`, `MINIO_API_PORT`, `MINIO_CONSOLE_PORT` | `8080`, `8501`, `8088`, `8082`, `5434`, `27018`, `9000`, `9001` | פורטים חיצוניים של השירותים על המארח |

### אמינות הצרכן וה־Producer

- **At-least-once:** ה־commit האוטומטי של Kafka כבוי. ה־offsets נשמרים רק אחרי ש־Elasticsearch קיבל את כל ה־batch. אם התהליך נופל לפני ה־commit, ההודעות נקראות שוב, ומזהי המסמך הקבועים הופכים את הקריאה החוזרת לעדכון ולא לכפילות.
- **ניסיונות חוזרים:** שגיאות רשת, 429 ו־5xx מנוסים שוב עם backoff. אם Elasticsearch לא זמין, הצרכן נעצר בלי לבצע commit, כך ששום הודעה לא הולכת לאיבוד.
- **Dead-letter queue:** הודעה פגומה נשלחת ל־`pipeline.dlq` במקום להפיל את הצרכן או להיעלם בשקט.
- **Producer:** `enable.idempotence` ו־`acks=all`, ספירת אישורי מסירה מהברוקר, וניסיונות חוזרים לקריאות ה־API.

### בדיקות ואיכות קוד

הפרויקט מנוהל גם עם [uv](https://docs.astral.sh/uv/) (`pyproject.toml`). בדיקות היחידה לא צריכות Docker או רשת.

```shell
uv sync
uv run pytest               # בדיקות יחידה (transit, consumers, batch, dashboard)
bash scripts/test_spark.sh  # בדיקות טרנספורמציות Spark בתוך אימג' ה־Spark (Python 3.10 + Java 17)
uv run ruff check .         # lint
uv run ruff format .        # עיצוב קוד
uv run pre-commit install   # הפעלת הבדיקות לפני כל commit (פעם אחת)
```

GitHub Actions ([`ci.yml`](.github/workflows/ci.yml)) מריץ על כל Pull Request את ה־lint, בדיקת העיצוב, הבדיקות ואימות של `docker-compose.yml`, ובנוסף את בדיקות ה־Spark ב־job נפרד עם Java 17.

### עצירה

עצרו את הצרכן באמצעות `Ctrl+C` (בהרצה ידנית) ואז עצרו את השירותים:

```bash
docker compose stop
```

## 1. ערוץ ה־Streaming והקליטה

| רכיב | נושא ב־Kafka | קבוצת צרכנים | יעד / אינדקס | מזהה המסמך |
| --- | --- | --- | --- | --- |
| `es-sink` | `transit.buses` | `transit-es-sink` | Elasticsearch: `transit-buses` | שילוב של `vehicle_id` ו־`timestamp` |
| `spark-streaming` | `transit.buses` | Spark checkpoint | Elasticsearch: `transit-line-speed` | שילוב של `line_ref` ו־`window_start` |
| `landing-sink` | `transit.buses` | `transit-landing-sink` | `data/landing/topic=.../dt=.../hour=.../` | טווח offsets בשם הקובץ |

- **המפיק (`bus-producer`)** — [`transit/bus_producer.py`](transit/bus_producer.py) מבקש מ־OpenBus דיווחי מיקום (`BUS_LIMIT`, ברירת מחדל 150 ידנית / 500 ב־Docker) מחלון של 15 דקות שמסתיים חמש דקות לפני ההרצה. הוא משלים פרטי קו מ־GTFS בקבוצות של 50 קווים עם מטמון פנימי ושמות מפעילים מ־`agency_name` (עם מילון גיבוי), ומדלג על רשומות ללא קואורדינטות. `traffic_status` נגזר מהמהירות בלבד: מהירות אפס או חסרה מסווגת כ־`STOPPED`, מהירות חיובית מתחת ל־15 כ־`CONGESTED` ומהירות של 15 ומעלה כ־`FLOWING`.
- **כתיבה ל־Elasticsearch (`es-sink`)** — [`es_consumer.py`](es_consumer.py) שולח בקשת Bulk כשהצטברו 50 הודעות או כשחלפו כשתי שניות ויש הודעות ממתינות. כתיבה חוזרת עם אותו מזהה מעדכנת את המסמך הקיים, ולכן מספר המסמכים עשוי להיות קטן ממספר ההודעות שנשלחו.
- **חלונות זמן ב־Spark (`spark-streaming`)** — [`spark_jobs/streaming_line_speed.py`](spark_jobs/streaming_line_speed.py) צורך מ־`transit.buses`, מפעיל watermark של 20 דקות ומחשב אגרגציות בחלונות של 5 דקות לכל קו אל `transit-line-speed`.
- **Landing zone (`landing-sink`)** — [`landing_consumer.py`](landing_consumer.py) שומר כל הודעה כפי שהגיעה לקובץ NDJSON תחת `data/landing/topic=<topic>/dt=<date>/hour=<hour>/`, בקבוצת צרכנים נפרדת (`transit-landing-sink`). הכתיבה אטומית וה־offsets נשמרים רק אחריה, כך ששכבת ה־Batch יכולה להיבנות מחדש מההיסטוריה הגולמית.

<a id="project-structure"></a>

## 2. מבנה הפרויקט

```text
transit-pipeline/
├── transit/                 # מפיק Streaming מ־OpenBus (bus_producer.py)
├── common/                  # קונפיגורציה מרכזית, HTTP עם retry ולוגים ל־Elasticsearch
├── batch/                   # שליפת GTFS/SIRI מ־OpenBus, טעינה ל־MongoDB ובדיקות איכות נתונים
├── dags/                    # Airflow DAG יומי (transit_daily_batch.py)
├── spark_jobs/              # PySpark Batch ETL, טרנספורמציות ו־Spark Structured Streaming
├── dashboard/               # דשבורד Streamlit בעברית (app.py, data.py)
├── scripts/                 # סקריפטי בדיקת Spark וניתוח ביצועים
├── docker/                  # Dockerfiles וסקריפטי אתחול והרשאות ל־PostgreSQL ו־MongoDB
├── tests/                   # בדיקות יחידה (pytest) ובדיקות Spark
├── docs/                    # תיעוד אבטחה, ביצועים, שאלות ותשובות וחומרי הצגה
├── es_consumer.py           # צרכן Kafka → Elasticsearch (at-least-once + DLQ)
├── landing_consumer.py      # צרכן Kafka → NDJSON Landing Zone
├── setup_es.py              # יצירת אינדקסים ומיפויי geo_point ב־Elasticsearch
├── setup_kibana.py          # יצירת תצוגות נתונים ומפת האוטובוסים ב־Kibana כקוד
└── docker-compose.yml       # תזמור מלא של שירותי Streaming, Batch, Spark והדשבורד
```

---

<a id="architecture"></a>

## 3. ארכיטקטורת המערכת

המערכת בנויה בארכיטקטורת Lambda מלאה (נתיב Streaming בזמן אמת ונתיב Batch יומי) ורצה מקומית ב־Docker Compose. היא מבצעת ניתוח **תכנון מול ביצוע** בתחבורה הציבורית בישראל בשתי רמות פירוט:
- **רמת נסיעה וקו:** השוואת נסיעות מתוכננות (`GTFS`) מול נסיעות שבוצעו בפועל (`SIRI`), כולל חישוב אחוז נסיעות חסרות וחריגת משך נסיעה.
- **רמת תחנה:** חישוב איחור הגעה בפועל לכל תחנה (`gtfs_ride_stops` מול `siri_ride_stops`), אחוזון `P90` ושיעור עמידה בזמנים (עד 5 דק' איחור).

```mermaid
flowchart LR
    subgraph sources["OpenBus Stride API"]
        SIRI[SIRI vehicle locations]
        PLAN[GTFS rides + stops + routes]
        ACT[SIRI rides + stops]
    end

    subgraph streaming["Streaming path"]
        Prod[bus-producer<br/>every 60s] --> Kafka[(Kafka KRaft<br/>transit.buses)]
        Kafka --> ESsink[es-sink<br/>at-least-once + DLQ]
        Kafka --> SparkS[Spark Structured Streaming<br/>5-min line windows]
        Kafka --> Land[landing-sink<br/>raw NDJSON]
        ESsink --> ES[(Elasticsearch)]
        SparkS --> ES
        ES --> Kibana[Kibana maps + logs]
    end

    subgraph batch["Batch path - Airflow DAG, daily at 07:00 IST"]
        Land --> Mongo[(MongoDB raw zone)]
        PLAN --> Mongo
        ACT --> Mongo
        Mongo --> SparkB[PySpark batch ETL]
        SparkB --> MinIO[(MinIO lake<br/>Parquet silver/gold)]
        SparkB --> PG[(PostgreSQL<br/>star schema + views)]
        PG --> DQ[8 data quality checks]
    end

    subgraph bi["Analytics & BI"]
        PG -->|analyst_ro| Dash[Streamlit Dashboard<br/>5 tabs + PyDeck maps]
        ES --> Dash
    end

    SIRI --> Prod
```

### מודל הנתונים ב־PostgreSQL

כל שורה ב־`dwh.fact_ride` מייצגת נסיעה מתוכננת. המפתח `gtfs_ride_id` מקשר אותה לתחנות שלה ב־`dwh.fact_ride_stop`. בטעינה חוזרת מוחקים את רשומות התחנות לפני הנסיעות, באותה טרנזקציה. הסיכומים היומיים ב־`agg_line_daily` וב־`agg_stop_daily` מזינים את התצוגות `v_operator_daily` ו־`v_stop_delays`. [הגדרות הטבלאות, האילוצים והתצוגות](docker/postgres/sql/dwh_schema.sql)

```mermaid
erDiagram
    dim_date {
        integer date_key PK
        date full_date UK
        smallint day_of_week
        text day_name
        boolean is_weekend
        smallint month
        smallint year
    }
    dim_operator {
        integer operator_key PK
        text operator_name
        timestamptz updated_at
    }
    dim_line {
        integer line_key PK
        integer operator_key FK
        text line_number
        text route_name
        text route_mkt
        text route_direction
        timestamptz updated_at
    }
    fact_ride {
        bigint gtfs_ride_id PK
        integer date_key FK
        integer line_key FK
        integer operator_key FK
        timestamptz planned_start
        timestamptz planned_end
        numeric planned_duration_min
        smallint planned_start_hour
        boolean is_executed
        bigint siri_ride_id
        text vehicle_ref
        numeric actual_duration_min
        numeric duration_delta_min
        boolean duration_outlier
        timestamptz loaded_at
    }
    agg_line_daily {
        integer date_key PK, FK
        integer line_key PK, FK
        integer operator_key FK
        integer planned_rides
        integer executed_rides
        integer missed_rides
        numeric missed_pct
        numeric avg_duration_delta_min
        integer gps_pings
        numeric avg_speed_kmh
        numeric stopped_pct
        timestamptz loaded_at
    }
    dim_stop {
        integer stop_key PK
        text stop_name
        text city
        numeric lat
        numeric lon
        timestamptz updated_at
    }
    fact_ride_stop {
        bigint gtfs_ride_stop_id PK
        bigint gtfs_ride_id FK
        integer date_key FK
        integer line_key FK
        integer operator_key FK
        integer stop_key FK
        smallint stop_sequence
        timestamptz planned_arrival
        smallint planned_arrival_hour
        timestamptz actual_arrival
        numeric gps_distance_m
        numeric arrival_delay_min
        boolean is_observed
        boolean delay_outlier
        timestamptz loaded_at
    }
    agg_stop_daily {
        integer date_key PK, FK
        integer line_key PK, FK
        integer operator_key FK
        integer stop_key PK, FK
        integer planned_stops
        integer observed_stops
        integer valid_delay_stops
        numeric avg_delay_min
        numeric p90_delay_min
        numeric on_time_pct
        numeric late_5m_pct
        timestamptz loaded_at
    }
    dim_operator ||--o{ dim_line : "operator_key"
    dim_date ||--o{ fact_ride : "date_key"
    dim_line ||--o{ fact_ride : "line_key"
    dim_operator ||--o{ fact_ride : "operator_key"
    dim_date ||--o{ agg_line_daily : "date_key"
    dim_line ||--o{ agg_line_daily : "line_key"
    dim_operator ||--o{ agg_line_daily : "operator_key"
    fact_ride ||--o{ fact_ride_stop : "gtfs_ride_id"
    dim_date ||--o{ fact_ride_stop : "date_key"
    dim_line ||--o{ fact_ride_stop : "line_key"
    dim_operator ||--o{ fact_ride_stop : "operator_key"
    dim_stop ||--o{ fact_ride_stop : "stop_key"
    dim_date ||--o{ agg_stop_daily : "date_key"
    dim_line ||--o{ agg_stop_daily : "line_key"
    dim_operator ||--o{ agg_stop_daily : "operator_key"
    dim_stop ||--o{ agg_stop_daily : "stop_key"
```

### רכיבי המערכת

| שכבה | רכיב | קוד |
| --- | --- | --- |
| Ingestion | Producer ל־Kafka, שולף כל דקה מ־OpenBus | [`transit/bus_producer.py`](transit/bus_producer.py) |
| Streaming | צרכן ל־Elasticsearch (at-least-once + DLQ) ו־Spark Structured Streaming לחלונות של 5 דקות | [`es_consumer.py`](es_consumer.py), [`spark_jobs/streaming_line_speed.py`](spark_jobs/streaming_line_speed.py) |
| Landing | צרכן שכותב NDJSON גולמי ומחולק לפי תאריך ושעה כקלט ל־Batch | [`landing_consumer.py`](landing_consumer.py) |
| Raw zone | MongoDB: נקודות GPS, נסיעות ולוחות זמנים לתחנות (`GTFS`/`SIRI`) ומטא־דאטה של קווים | [`batch/openbus.py`](batch/openbus.py), [`batch/raw_zone.py`](batch/raw_zone.py) |
| Silver & Gold | PySpark Batch ETL → MinIO Parquet + מיזוג אטומי ל־Star Schema ב־PostgreSQL (`dim_stop`, `fact_ride`, `fact_ride_stop`, `agg_line_daily`, `agg_stop_daily`, `v_stop_delays`) | [`spark_jobs/transforms.py`](spark_jobs/transforms.py), [`spark_jobs/batch_etl.py`](spark_jobs/batch_etl.py) |
| Orchestration & DQ | Airflow DAG יומי (`07:00` שעון ישראל): `load_pings → extract_plan_actual → spark_batch_etl → data_quality` (8 בדיקות איכות) | [`dags/transit_daily_batch.py`](dags/transit_daily_batch.py), [`batch/quality.py`](batch/quality.py) |
| BI Dashboard | דשבורד Streamlit בעברית (RTL) עם 5 טאבים: מפעילים וקווים, איחורי תחנות במפת PyDeck, מגמות רב־יומיות (ימי חול מול סופ״ש), פילוח שעתי ומפה חיה | [`dashboard/app.py`](dashboard/app.py), [`dashboard/data.py`](dashboard/data.py) |
| Logs | לוגים מובנים משירותי ה־Python שהוגדרו עם `LOG_TO_ES` נשלחים ל־Elasticsearch (`pipeline-logs-*`) | [`common/es_logging.py`](common/es_logging.py) |

### מה רואים בדשבורד?

- **טאבים 1 עד 4** מציגים מפעילים, תחנות, מגמות ופילוח שעתי מ־PostgreSQL. הריצה ב־07:00 מעבדת את יום השירות הקודם. בהקמה חדשה אין היסטוריה עד לטעינה הראשונה. ימים חסרים דורשים הרצה ידנית כי `catchup=False`.
- **טאב 5** מציג מיקומים מ־`transit-buses` ומדדי מהירות לפי קו מ־`transit-line-speed`. המפיק דוגם מדי דקה. חותמות הזמן של OpenBus עשויות להיות מוקדמות יותר. Spark מחשב חלונות של חמש דקות.
- **רענון** מתבצע בהרצה חוזרת של הדשבורד. לחיצה על **רענן נתונים** מנקה את המטמון, שתוקפו 60 שניות לנתונים היסטוריים ו־15 שניות לנתונים חיים.
- **לוגים** זמינים ב־[Kibana Discover](http://localhost:5601/app/discover). בחרו בתצוגה `Pipeline logs` (`pipeline-logs-*`) ובטווח 15 הדקות האחרונות. לדוגמה, חפשו `service : "es-sink"` והציגו את השדות `@timestamp`, `level`, `service` ו־`message`.

### הרצת שכבת ה־Batch, ה־Spark והדשבורד

השירותים האלה כלולים בהרצה עם `.env` לפי הדוגמה (`COMPOSE_PROFILES=batch,spark`). אפשר להפעיל אותם גם ללא קובץ `.env` באמצעות הפקודה הבאה:

```shell
docker compose --profile batch --profile spark up -d --build
```

| ממשק | כתובת | משתמש / הערות |
| --- | --- | --- |
| **Streamlit Dashboard** | http://localhost:8501 | מתחבר ל־PostgreSQL כ־`analyst_ro` (קריאה בלבד) ול־Elasticsearch |
| Airflow | http://localhost:8088 | `admin` / `admin` |
| Spark Master UI | http://localhost:8082 | ניטור ריצות Batch ו־Streaming |
| MinIO Console | http://localhost:9001 | `minioadmin` / `minioadmin` |
| Kibana | http://localhost:5601 | מפה חיה (`Israel Live Buses Map`) ולוגים (`pipeline-logs-*`) |
| Kafka UI | http://localhost:8080 | אשכול `transit-local`, נושאי `transit.buses` ו־`pipeline.dlq` |
| PostgreSQL | `localhost:5434`, DB `transit_dwh` | `analyst_ro` (קריאה בלבד) / `etl_writer` |
| MongoDB | `localhost:27018`, DB `transit_raw` | `analyst` (קריאה בלבד) / `etl` |

ה־DAG רץ אוטומטית כל יום ב־**07:00 שעון ישראל** עבור יום השירות שהסתיים (לאחר סיום גלישת הלילה ותהליך השידוך הלילי ב־OpenBus). להרצה ידנית או Backfill של תאריך מסוים, לחצו **Trigger DAG w/ config** והזינו `{"service_date": "2026-12-15"}`. כל המשימות אידמפוטנטיות, כך שניתן להריץ מחדש כל יום בבטחה.

- **קבוצת קווים קבועה ל־Backfill:** כברירת מחדל כל יום מנותחים הקווים העמוסים של אותו יום, כך שבשבת נבדקים קווים אחרים לגמרי. כדי שההשוואה בין ימים תהיה הוגנת, הריצו `uv run python -m batch.cli top-lines --date 2026-12-19`, העתיקו את השורה `BATCH_LINE_REFS=...` ל־`.env` והריצו את ה־Backfill מחדש.
- **נתוני תחנות חלקיים:** OpenBus משלים את נקודת ה־GPS הקרובה רק לחלק קטן מהתחנות (כ־7%–10% ביום רגיל), וליום האחרון גם זה עדיין בעיבוד. הדשבורד מציג "כיסוי תחנות" לכל יום, ויום שהכיסוי שלו נמוך מחצי מהכיסוי החציוני (`STOP_COVERAGE_MIN_RATIO`) לא נכלל בממוצעי האיחור. הריצו יום כזה מחדש אחרי יומיים.
- **התקנה קיימת:** הטבלאות `dim_stop`, `fact_ride_stop`, `agg_stop_daily` והאינדקסים החדשים ב־MongoDB נוצרים רק באתחול של volume ריק. בסביבה קיימת הריצו ידנית את קטע `stop-level delays` מתוך [`dwh_schema.sql`](docker/postgres/sql/dwh_schema.sql), או `docker compose down -v` (מוחק את כל הנתונים) ו־Backfill מחדש.

### דוגמאות שאילתות על ה־DWH (`analyst_ro`)

```sql
-- דירוג מפעילים יומי (נסיעות חסרות וחריגת משך)
SELECT operator_name, planned_rides, missed_rides, missed_pct, avg_duration_delta_min
FROM dwh.v_operator_daily
WHERE full_date = '2026-12-15'
ORDER BY missed_pct DESC;

-- התחנות בעלות איחור ההגעה הממוצע הגבוה ביותר
SELECT operator_name, line_number, stop_name, city, avg_delay_min, p90_delay_min, on_time_pct
FROM dwh.v_stop_delays
WHERE full_date = '2026-12-15'
ORDER BY avg_delay_min DESC
LIMIT 10;
```

### אתגרי נתוני אמת שטופלו בפרויקט (OpenBus Stride)

- **זנב לילה ותזמון ריצה:** יום שירות בתחבורה הציבורית בישראל גולש עד ~04:00 בבוקר, ותהליך השידוך הלילי של OpenBus מסתיים לפנות בוקר — לכן ה־DAG תוזמן ל־`07:00` שעון ישראל ונסיעות לילה משויכות נכון ליום השירות.
- **Fallback לשידוך `route_gtfs_ride_id`:** במהלך Backfill שבועי (`2026-12-13`–`2026-12-19`) התגלה שביום ראשון `2026-12-13` השדה `journey_gtfs_ride_id` במקור הוסט ביום קדימה (מה שגרם ל־`96.37%` נסיעות חסרות שגויות). נוספה ב־PySpark וב־Extractor לוגיקת Fallback ל־`route_gtfs_ride_id` כאשר המזהה הראשי אינו קיים בלוח הזמנים של היום — שהחזירה את היום ל־`4.51%` נסיעות חסרות, בעקביות מלאה עם שאר ימי החול.
- **נסיעות SIRI כפולות:** כשכמה נסיעות SIRI מצביעות על אותה נסיעה מתוכננת, נבחרת זו ששעת היציאה המתוכננת שלה הקרובה ביותר לתכנון (ולא הארוכה ביותר, שהייתה מנפחת את חריגת המשך).
- **סינון חריגים (Outliers):** חריגות משך קיצוניות ואיחורי תחנה מחוץ לטווח `[-30, 120]` דק' או מעל מרחק GPS של `200m` מהתחנה מסומנים ומסוננים מהממוצעים ונבדקים אוטומטית ב־8 בדיקות האיכות.

תוצאות שבוע מלא (`2026-12-13`–`2026-12-20`) עם צילומי מסך מהדשבורד: [docs/results.md](docs/results.md).

ההחלטות התכנוניות מתועדות ב־[NOTES.md](NOTES.md), הביצועים ב־[docs/performance.md](docs/performance.md), והאבטחה ב־[docs/security.md](docs/security.md).

---

## 4. מפת דרכים (סטטוס הפרויקט)

### שלב 1: תשתית Streaming ראשונית וקליטת נתונים
- [x] הקמת מבנה הפרויקט, סביבה וירטואלית (`.venv`) ואבטחת הגדרות (`.env`, `.gitignore`).
- [x] חיבור ל־OpenBus Stride API, ניקוי והעשרת דיווחי מיקום ([`transit/bus_producer.py`](transit/bus_producer.py)).
- [x] הקמת תשתית ה־Streaming ב־`docker-compose.yml` (Kafka, Kafka UI, Elasticsearch, Kibana).
- [x] טעינת נתונים מקצה לקצה באמצעות Bulk API ובניית תצוגות הנתונים ומפת האוטובוסים כקוד ב־Kibana.

### שלב 2: הרחבת התשתיות ב־Docker Compose
- [x] שירותי **MongoDB**, **PostgreSQL**, **MinIO**, **Apache Spark** (Master + Worker), **Apache Airflow** ו־**Streamlit Dashboard**, עם פרופילים, healthchecks ומשתני סביבה ב־`.env`.
- [x] Bucket ב־MinIO לשכבות `silver`/`gold` ואזור גולמי (`raw`) ב־MongoDB.

### שלב 3: Streaming ב־Spark
- [x] **Spark Structured Streaming** שקורא ישירות מ־Kafka (`transit.buses`).
- [x] אגרגציות בחלונות זמן של 5 דקות לכל קו (מספר נקודות, מהירות ממוצעת ושיעור עצירות) הנכתבות ל־**Elasticsearch** (`transit-line-speed`).

### שלב 4: ערוץ ה־Batch והמחסן (Star Schema)
- [x] קליטת JSON גולמי ל־**MongoDB**: נקודות GPS מה־landing zone, ונסיעות, תחנות וקווים מ־OpenBus (`GTFS`/`SIRI`).
- [x] **PySpark Batch ETL**: ניקוי, הסרת כפילויות, Join של תכנון מול ביצוע (כולל Fallback ל־`route_gtfs_ride_id`), חישוב איחורי הגעה ברמת התחנה וזיהוי חריגים.
- [x] **אגם נתונים** ב־MinIO (Parquet מחולק לפי `service_date` / `operator_ref`) ו־**Star Schema** ב־PostgreSQL (`dim_date`, `dim_operator`, `dim_line`, `dim_stop`, `fact_ride`, `fact_ride_stop`, `agg_line_daily`, `agg_stop_daily`, ו־Views אנליטיים).

### שלב 5: תזמור, איכות נתונים ו־Backfill היסטורי
- [x] **Airflow DAG** יומי עם `pool`, ניסיונות חוזרים ופרמטר `service_date` אידמפוטנטי.
- [x] **8 בדיקות איכות נתונים** אוטומטיות (נסיעות ותחנות) שמכשילות את הריצה בכל הפרה.
- [x] **8 ימי שירות רצופים** (`2026-12-13`–`2026-12-20`) ובהם **25,627 נסיעות מתוכננות**. שבעת הימים הראשונים נטענו ב־Backfill, והיום השמיני נוסף בריצה היומית של Airflow.

במדגם נכללו הקווים העמוסים שנבחרו בכל יום. הרכב הקווים וכיסוי דיווחי התחנות משתנים בין ימים. היעדר התאמה לדיווח ביצוע אינו מוכיח שהנסיעה בוטלה.

### שלב 6: ויזואליזציה, בונוסים והגשה
- [x] **דשבורד Streamlit אינטראקטיבי** (5 טאבים בעברית, מפות PyDeck לפי חומרת איחור, והשוואת ימי חול מול סוף שבוע).
- [x] **ניטור ולוגים מרכזיים** ב־Kibana (`pipeline-logs-*`), מפה כקוד ואינדקס אגרגציות Spark.
- [x] **Performance Tuning:** אינדקסים (כולל partial index) וניתוחי `EXPLAIN ANALYZE` ב־[docs/performance.md](docs/performance.md).
- [x] **Security:** הפרדת Roles והרשאות (`analyst_ro` / `etl_writer` ב־PostgreSQL ו־`analyst` / `etl` ב־MongoDB) ב־[docs/security.md](docs/security.md).
- [x] חבילת בדיקות מלאה (`pytest` + טסטי PySpark ב־Docker + `ruff` ב־GitHub Actions CI).
- [x] הכנת מצגת וצילומי גיבוי להדגמה.
- [ ] הצגה והדגמה חיה בכיתה.

---

### איך עובדים על הקוד (Git workflow)

- `main` תמיד במצב שעובד. כל שינוי נעשה ב־branch נפרד ונכנס דרך **Pull Request**.
- על כל Pull Request רץ CI ([`ci.yml`](.github/workflows/ci.yml)) עם lint, עיצוב, בדיקות יחידה, בדיקות Spark ואימות של `docker-compose.yml`. ממזגים רק כשהכול ירוק.
- לפני commit מריצים `uv run pytest` ו־`uv run ruff check .`. אחרי `uv run pre-commit install`, בדיקות Ruff רצות אוטומטית על קובצי Python שנכללים ב־commit. את `pytest` עדיין מריצים בנפרד.
- הקוד, ההערות וה־commits כתובים באנגלית. ה־README בעברית.
- הסודות נמצאים רק ב־`.env`, שלא נכנס ל־git. ב־`.env.example` יש רק ערכי דוגמה.
