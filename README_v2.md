# ניטור תחבורה ציבורית בזמן אמת: תכנון מול ביצוע

פרויקט גמר במסלול Cloud Big Data Engineer ב־Naya College (`transit-pipeline`)

המערכת עוקבת אחרי אוטובוסים בישראל בזמן אמת ובודקת אם הם נוסעים לפי התכנון. הנתונים מגיעים מ־OpenBus (הסדנא לידע ציבורי), שמספק גם את לוח הזמנים המתוכנן (GTFS) וגם את הנסיעות שבוצעו בפועל (SIRI) ללא צורך במפתח API.

- **ערוץ Streaming:** מיקומי האוטובוסים עוברים דרך Kafka אל Elasticsearch (`transit-buses`) ומוצגים על מפה חיה ב־Kibana. במקביל, Spark Structured Streaming מחשב מהירות ממוצעת ושיעור עצירות לכל קו בחלונות של 5 דקות (`transit-line-speed`), ובודק כברירת מחדל כל 30 שניות אילו חלונות השתנו.
- **ערוץ Batch:** DAG יומי ב־Airflow אוסף את התכנון ואת הביצוע ל־MongoDB. PySpark מנקה ומחבר ביניהם, שומר Parquet ב־MinIO וטוען Star Schema ל־PostgreSQL. התוצאה: לאילו נסיעות מתוכננות לא נמצא דיווח ביצוע (ללא קביעה אוטומטית שמדובר בביטול), בכמה הנסיעות ארכו יותר מהמתוכנן ובכמה איחרו האוטובוסים לכל תחנה, לפי קו ומפעיל.
- **דשבורד:** Streamlit בעברית מעל ה־Star Schema (משתמש קריאה בלבד `analyst_ro`) עם מדדי היום, דירוג מפעילים, איחורי תחנות על מפה, מגמות לאורך השבוע, מפה חיה מ־Elasticsearch וטאב שישי להשוואת קווים.
- **השוואת קווים:** מנוע השוואה אחד בפייתון (ללא תלויות חיצוניות) משרת גם את הדשבורד, גם API ב־FastAPI וגם אפליקציית Expo לנייד. הוא משווה שני קווים ישירים בין אותן שתי תחנות לפי שעת יציאה, מעשיר את הנתונים בגשם היסטורי (`source_kind='archive'`) מ־Open-Meteo, ומסרב לבחור מנצח כשאין מספיק ראיות.
- **בדיקות ו־CI:** `238` בדיקות Python (`225` ללא Spark + `13` בדיקות PySpark), `30` בדיקות Jest למובייל (`268` בדיקות אוטומטיות ייחודיות), Ruff ושש משימות ב־GitHub Actions.

[הדגמה: קו 71 מול קו 83](#featured-demo) · [להוראות ההרצה](#quick-start) · [למבנה הפרויקט](#project-structure) · [לארכיטקטורה](#architecture)

<a id="featured-demo"></a>

## הדגמה מרכזית: איזה אוטובוס כדאי לקחת? קו 71 מול קו 83 בתל אביב

**מודול השוואת הקווים** עונה על שאלה יומיומית אחת בעזרת נתונים מדודים: *מקניון עזריאלי (תחנה `21472`) לתחנת רכבת ההגנה (תחנה `20353`), האם עדיף לקחת את קו 71 או את קו 83 בשעה נתונה?* הדירוג מחושב במקום אחד בלבד — [`dashboard/comparison.py`](dashboard/comparison.py) — כך שטאב 6 ב־Streamlit, שירות ה־FastAPI ואפליקציית ה־Expo מציגים תמיד את אותה התשובה בדיוק.

**תוצאות מדודות על נתוני אמת (היסטורי).** מחסן הנתונים המקומי (`transit_dwh`, כ־86 MB), סינון מפורש לטווח `2026-10-30` עד `2026-12-22` (ולעומתו צילום המסך [`route-comparison-71-83.png`](docs/images/results/route-comparison-71-83.png) מציג את חלון ברירת המחדל של 84 ימים: `2026-09-30` עד `2026-12-22`; שני הטווחים מכסים את אותם 11 תאריכים משותפים הטעונים במחסן המקומי עם כיסוי תחנות תקין לשני הקווים), ו־200 מתוך 200 נסיעות הותאמו לנתוני המשקעים ההיסטוריים (`source_kind='archive'`) של Open-Meteo.

**ציון אמינות (0–100)** משלב שני מדדים. הראשון הוא שיעור הנסיעות המתוכננות שנמצא להן דיווח ביצוע. השני הוא שיעור ההגעות בזמן מתוך מדידות ההגעה התקינות בתחנת היעד. הגעה נחשבת בזמן בטווח שבין שתי דקות לפני המועד המתוכנן לחמש דקות אחריו. כדי לקבל את הציון מכפילים את שני השיעורים זה בזה וב־100.

**זמן נסיעה ב־`P90`** פירושו שכ־9 מתוך 10 נסיעות שנמדדו בין התחנות ארכו עד הזמן המוצג.

| שעת עלייה | חתך ימים | קו 83 | קו 71 | מסקנה |
| --- | --- | --- | --- | --- |
| `08:00-08:59` | כל ימי השירות | **77**/100, ‏P90 ‏10.2 דק' | 52/100, ‏P90 ‏15.6 דק' | **קו 83 מנצח, עם P90 נמוך ב־5.4 דקות** |
| `07:00-07:59` | כל ימי השירות | **70**/100 | 68/100 | לקו 83 ציון אמינות גבוה יותר, אבל קו 71 מהיר מעט יותר (בפחות מדקה) בנסיעה האופיינית |
| `07:00-07:59` | ימי שישי | **73**/100 | 70/100 | אותו שיקול: אמינות (83) מול מהירות אופיינית (71) |
| `11:00-11:59` | ימי שישי | 42/100 | **45**/100 | **קו 71 מנצח** — הבחירה הנכונה תלויה בשעת היציאה |

[צילום מסך מ־Expo להשוואת קווים 71 ו־83 בשעה 08:00 על סמך 11 ימי שירות משותפים (חלון ברירת מחדל 84 ימים: 2026-09-30 עד 2026-12-22)](docs/images/results/route-comparison-71-83.png)

**המערכת אומרת "אין מספיק נתונים" במקום לנחש:**

- כדי להכריז על מנצח נדרשים לפחות 4 תאריכים משותפים עם כיסוי תחנות תקין. בשחזור השבועי הראשוני (`13–20` בדצמבר 2026, `08:00-08:59`) רק יומיים עמדו בסף, ולכן המערכת לא המליצה על אף קו. ראו [תוצאות הפיילוט](docs/results_v2.md#route-comparison-pilot).
- ביום ראשון `2026-11-08` כיסוי התחנות במקור של OpenBus עמד על 1%–2% בלבד (`44` מתוך `3,782` ו־`68` מתוך `4,410` עצירות מתוכננות), ולכן נסיעות אלו מסומנות ככיסוי חלקי ואינן נספרות כראיה.
- בחתכים של מזג אוויר גשום בלבד (`3–4` ימי גשם משותפים) המערכת מחזירה שאין מספיק ראיות עם הפירוט המדויק של מה שחסר (מעט מדי תאריכים גשומים, נסיעות מתוכננות או תצפיות יעד), תוך המשך הצגת התוצאה למזג אוויר יבש באותה השעה.

**דוגמאות הדגמה קבועות ללא מסד נתונים.** כאשר מפעילים `COMPARE_DEMO_ENABLED=true`, שלוש דוגמאות סינתטיות רצות ישירות דרך מנוע ההשוואה האמיתי ללא צורך בנתוני מחסן — לצורכי הדגמה ובדיקת חישוב ותצוגה בלבד (אלו אינן מדידות אמת):

- **דוגמה מלאה (`complete`):** קו A מקבל 86/100 (זמן אופייני 14 דק', ‏P90 ‏18 דק') וקו B מקבל 80/100 (זמן אופייני 11 דק', ‏P90 ‏21 דק') — מדגים מקרה שבו האוטובוס האיטי יותר הוא האמין יותר.
- **דוגמה חלקית (`sparse`):** מבנה הפיילוט של תל אביב עם מעט מדי תאריכים משותפים לבחירה.
- **מזג אוויר (`weather`):** שמונה ימי שלישי (ארבעה יבשים וארבעה גשומים) להדגמת פיצול מזג האוויר (בדשבורד בלבד).

אפשר לפתוח אותן ב־Streamlit ([דוגמה מלאה](http://localhost:8501/?focus=1&view=compare&fixture=complete), ‏[דוגמה חלקית](http://localhost:8501/?focus=1&view=compare&fixture=sparse), ‏[מזג אוויר](http://localhost:8501/?focus=1&view=compare&fixture=weather)), דרך FastAPI (`/v1/examples/complete`, `/v1/examples/sparse`) או באפליקציית Expo (**דוגמה מלאה**). פקודות ההרצה מופיעות ב־[הרצת השוואת הקווים](#route-comparison-quick-start).

![השוואת זמני מקטע יבשים מול גשומים בדוגמה הסינתטית בטאב השישי ב־Streamlit](docs/images/results/route-comparison.png)

![תצוגת Expo בדפדפן לדוגמת האמינות הסינתטית בעברית](docs/images/results/route-comparison-mobile.png)

> נתוני מזג האוויר מסופקים על ידי [Open-Meteo](https://open-meteo.com/) ברישיון [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). מנוע ההשוואה משתמש בנתוני ארכיון היסטוריים (`source_kind='archive'`), בעוד קליטת תחזיות (`source_kind='forecast'`) נשמרת בנפרד להרחבות עתידיות. משקעים שעתיים מסווגים כיבש (מתחת ל־`0.1 mm`) או גשום; ערכים חסרים נשמרים בנפרד. מחסן הנתונים הוא מקומי, כך ששיבוט חדש של הריפו אינו כולל היסטוריה עד לטעינה היסטורית (ראו [הוראות שחזור](docs/results_v2.md#reproduce)), אך דוגמאות ההדגמה עובדות מיד.

## צילום מסך מסביבת העבודה

### מפת אוטובוסים בישראל

כל נקודה מייצגת דיווח מיקום מ־OpenBus. הצבע מציין את סיווג המהירות. בצילום מוצגים גם פרטי קו 96 של נתיב אקספרס ומהירותו בעת הדיווח (לכידה היסטורית מ־Kibana Maps).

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

כך יעלו יחד ערוץ ה־Streaming, שכבת ה־Batch (MongoDB, PostgreSQL, MinIO, Airflow), הדשבורד, שרת ה־API של אפליקציית המובייל ו־Spark Streaming. ללא הגדרת פרופילים יעלו רק שירותי הבסיס של ערוץ ה־Streaming.

```shell
docker compose up -d
```

בדקו את המצב באמצעות `docker compose ps -a`. שירותי האתחול `setup`, `minio-init` ו־`airflow-init` אמורים להסתיים בהצלחה עם `Exited (0)`. אחרי שינוי בקוד שנארז בתמונות Docker, הריצו `docker compose up -d --build`.

| שירות | שם קונטיינר | תפקיד |
| --- | --- | --- |
| `kafka`, `kafka-ui`, `elasticsearch`, `kibana` | `transit-kafka`, `transit-kafka-ui`, `transit-elasticsearch`, `transit-kibana` | תשתית Streaming וניטור |
| `setup` | `transit-setup` | חד־פעמי: יוצר את האינדקסים (`transit-buses`, `transit-line-speed`, `pipeline-logs`), 3 תצוגות נתונים (`transit-buses`, `transit-line-speed`, ו־`pipeline-logs` בשם התצוגה `Pipeline logs`) ומפת האוטובוסים ב־Kibana ומסתיים |
| `bus-producer` | `transit-bus-producer` | מושך מ־OpenBus כל 60 שניות (`BUS_INTERVAL_SEC`, `BUS_LIMIT`) |
| `es-sink` | `transit-es-sink` | Kafka → Elasticsearch (`transit-buses`, קבוצת צרכנים `transit-es-sink`), עבור המפה החיה |
| `landing-sink` | `transit-landing-sink` | Kafka → `data/landing/` כקובצי NDJSON גולמיים (קבוצת צרכנים `transit-landing-sink`), הקלט של שכבת ה־Batch |

לאחר שהשירות `setup` מסיים בהצלחה, המפה זמינה ב־[Kibana → Maps](http://localhost:5601/app/maps): `Israel Live Buses Map`. בדיקת מצב: `docker compose ps`, לוגים: `docker compose logs -f bus-producer es-sink`.

אם פורט 8080 תפוס (למשל על ידי Airflow מקומי), הגדירו ב־`.env` את `KAFKA_UI_PORT=8090`.

<a id="route-comparison-quick-start"></a>

### הרצת השוואת הקווים: API, Expo ו־Open-Meteo

מריצים מתיקיית השורש. מצב ההדגמה (`COMPARE_DEMO_ENABLED=true`) מגיש דוגמאות סינתטיות ללא נתוני מחסן, והוא כבוי כברירת מחדל.

**1. FastAPI** עולה אוטומטית עם הדשבורד בפרופילים `dashboard` ו־`batch`. אפשר לבדוק את [זמינות השרת](http://127.0.0.1:8000/healthz). את Expo מפעילים בנפרד לפי שלב 2.

להפעלת ה־API עם PostgreSQL בלבד במצב הדגמה השתמשו בפרופיל `api`:

```powershell
$env:COMPARE_DEMO_ENABLED = "true"
$env:API_CORS_ORIGINS = "http://localhost:8081"
docker compose --profile api up -d --build api
Invoke-RestMethod "http://127.0.0.1:8000/v1/examples/complete?preference=reliable"
```

ב־bash/zsh: `COMPARE_DEMO_ENABLED=true API_CORS_ORIGINS=http://localhost:8081 docker compose --profile api up -d --build api`. תיעוד Swagger: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). הנתיבים: `/healthz`, `/v1/stops`, `/v1/candidates`, `/v1/comparisons`, `/v1/lines`, `/v1/lines/{line_key}/history` ו־`/v1/examples/{name}`. הנתיב האחרון זמין רק במצב הדגמה.

**2. אפליקציית Expo** (נדרש Node 20 ומעלה, אין צורך בחשבון `expo.dev`). UI בלבד בעברית (RTL) ובאנגלית, וכל חישובי התחבורה נעשים ב־Python:

```shell
cd mobile
npm install
npx expo start --web
```

הדפדפן ייפתח ב־`http://localhost:8081`. בחרו **דוגמה מלאה** ואז **הנסיעה המהירה ביותר**. לשינוי כתובת ה־API העתיקו את [`mobile/.env.example`](mobile/.env.example) ל־`mobile/.env.local` (`EXPO_PUBLIC_API_URL`, ללא סודות). אם Metro בוחר פורט אחר, עדכנו את `API_CORS_ORIGINS` להתאמה מדויקת והריצו `docker compose --profile api up -d --no-deps api`.

**3. הדשבורד, לשונית 6** (`⚖️ השוואת קווים`). הפקודה הבאה מפעילה יחד את Streamlit, שרת ה־API, PostgreSQL ו־Elasticsearch:

```shell
docker compose --profile dashboard up -d --build dashboard
```

ואז [http://localhost:8501/?focus=1&view=compare&fixture=complete](http://localhost:8501/?focus=1&view=compare&fixture=complete). בלי `fixture` הלשונית קוראת מהמחסן האמיתי.

**4. העשרת מזג אוויר מ־Open-Meteo** (נדרשים Airflow image, גישה לאינטרנט, ותחנת הפיילוט ב־`dwh.dim_stop`):

```shell
docker compose --profile batch up -d --wait postgres mongo
docker compose --profile batch run --rm --no-deps airflow-scheduler python -m batch.weather archive --from 2026-12-13 --to 2026-12-20 --site tlv-azrieli-v1
docker compose --profile batch run --rm --no-deps airflow-scheduler python -m batch.weather forecast --site tlv-azrieli-v1
```

בסביבה שכבר קיימת יש להחיל פעם אחת את [`weather.sql`](docker/postgres/sql/weather.sql) מול `transit_dwh`. הרצה מתוזמנת ב־Airflow (`transit_weather_archive` מדי יום ב־04:15 ו־`transit_weather_forecast` בכל שעה בדקה 10) פועלת רק עם `WEATHER_ENABLED=true`.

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

   הסקריפט יוצר את האינדקסים `transit-buses`, `transit-line-speed` ו־`pipeline-logs` ומגדיר את `location` כ־`geo_point` להצגה במפה. הודעת `[SKIP]` מציינת שהאינדקס כבר קיים והמיפוי שלו נשאר ללא שינוי.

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
   - **Kibana** — [http://localhost:5601/app/maps](http://localhost:5601/app/maps). הריצו פעם אחת `python setup_kibana.py` (בהרצה ב־Docker השירות `setup` עושה זאת לבד). הסקריפט יוצר כקוד 3 תצוגות נתונים (`transit-buses`, `transit-line-speed`, ו־`pipeline-logs` בשם התצוגה `Pipeline logs`) ומפה אחת: `Israel Live Buses Map` עם צבע לפי `traffic_status`. אין צורך ליצור מפות ידנית.

### משתני סביבה עיקריים

כל ההגדרות (כתובות, נושאים, אינדקסים, גודל batch וסיסמאות) נקראות ממשתני סביבה או מ־`.env`. ראו [`.env.example`](.env.example) ו־[`common/config.py`](common/config.py).

| משתנה | ברירת מחדל | תפקיד |
| --- | --- | --- |
| `COMPOSE_PROFILES` | `batch,spark` (ב־`.env.example`) | פרופילי Docker Compose פעילים (`batch`, `spark`, `dashboard`, `api`) |
| `KAFKA_BOOTSTRAP` | `127.0.0.1:9092` (ב־Docker: `kafka:29092`) | כתובת ברוקר Kafka |
| `TRANSIT_TOPIC` / `DLQ_TOPIC` | `transit.buses` / `pipeline.dlq` | נושאי Kafka לנתונים ולשגיאות |
| `CONSUMER_GROUP` / `LANDING_GROUP` | `transit-es-sink` / `transit-landing-sink` | קבוצות הצרכנים ל־Elasticsearch ול־Landing Zone |
| `ES_URL` | `http://127.0.0.1:9200` | כתובת Elasticsearch |
| `TRANSIT_INDEX` / `LINE_SPEED_INDEX` / `LOG_INDEX` | `transit-buses` / `transit-line-speed` / `pipeline-logs` | אינדקסי Elasticsearch לדיווחי מיקום, לחלונות Spark וללוגים |
| `DWH_HOST` / `DWH_PORT` / `DWH_DB` | `127.0.0.1` / `5434` / `transit_dwh` | חיבור אחיד ל־PostgreSQL DWH מ־Batch, Spark והדשבורד (ב־Docker: `postgres:5432`) |
| `BATCH_MAX_LINES` | `60` | מספר הקווים העמוסים ביותר שנכללים בעיבוד היומי |
| `COMPARE_DEMO_ENABLED` | `false` | מפעיל את דוגמאות ההדגמה הסינתטיות (`fixture=`, `/v1/examples/*`) |
| `COMPARE_HISTORY_DAYS` | `84` | חלון ההיסטוריה (בימים) שמנוע ההשוואה קורא |
| `WEATHER_ENABLED` / `WEATHER_FORECAST_MAX_AGE_MIN` | `false` / `120` | העשרת מזג אוויר ב־DAGs, בדשבורד וב־API, וגיל מקסימלי של תחזית |
| `API_PORT` / `API_CORS_ORIGINS` | `8000` / `http://localhost:8081,http://127.0.0.1:8081` | פורט ה־API על `127.0.0.1` ומקורות CORS מותרים (ערך ריק מכבה CORS) |
| `EXPO_PUBLIC_API_URL` | `http://127.0.0.1:8000` (ב־`mobile/.env.example`) | כתובת ה־API של אפליקציית Expo, משתנה ציבורי ללא סודות |
| `KAFKA_UI_PORT`, `DASHBOARD_PORT`, `AIRFLOW_PORT`, `SPARK_UI_PORT`, `POSTGRES_PORT`, `MONGO_PORT`, `MINIO_API_PORT`, `MINIO_CONSOLE_PORT` | `8080`, `8501`, `8088`, `8082`, `5434`, `27018`, `9000`, `9001` | פורטים חיצוניים של השירותים על המארח |

### אמינות הצרכן וה־Producer

- **At-least-once:** ה־commit האוטומטי של Kafka כבוי. ה־offsets נשמרים רק אחרי ש־Elasticsearch קיבל את כל ה־batch. אם התהליך נופל לפני ה־commit, ההודעות נקראות שוב, ומזהי המסמך הקבועים הופכים את הקריאה החוזרת לעדכון ולא לכפילות.
- **ניסיונות חוזרים:** שגיאות רשת, 429 ו־5xx מנוסים שוב עם backoff. אם Elasticsearch לא זמין, הצרכן נעצר בלי לבצע commit, כך ששום הודעה לא הולכת לאיבוד.
- **Dead-letter queue:** הודעה פגומה נשלחת ל־`pipeline.dlq` במקום להפיל את הצרכן או להיעלם בשקט.
- **Producer:** `enable.idempotence` ו־`acks=all`, ספירת אישורי מסירה מהברוקר, וניסיונות חוזרים לקריאות ה־API.

### בדיקות ואיכות קוד

הפרויקט מנוהל גם עם [uv](https://docs.astral.sh/uv/) (`pyproject.toml`). בדיקות היחידה לא צריכות Docker או רשת.

```shell
uv sync --group api                                   # תלויות ה־API (FastAPI, TestClient)
uv pip install "streamlit>=1.65,<2"                   # לבדיקות ה־UI של הדשבורד (AppTest)
uv run pytest -q                                      # 225 בדיקות Python ללא Spark (238 כולל 13 בדיקות PySpark)
bash scripts/test_spark.sh                            # 13 בדיקות טרנספורמציות Spark בתוך transit-pipeline/spark:local
uv run ruff check . && uv run ruff format --check .   # lint ועיצוב
cd mobile && npm ci && npx tsc --noEmit && npm test -- --runInBand   # 30 בדיקות Jest
uv run pre-commit install                             # בדיקות לפני כל commit (פעם אחת)
```

סך הכול קיימות בריפו **`268` בדיקות אוטומטיות ייחודיות**: `238` בדיקות Python (`225` ללא Spark + `13` בדיקות PySpark) ו־`30` בדיקות Jest במובייל.

| חבילה | קבצים | מה נבדק |
| --- | --- | --- |
| Streaming ו־Batch | `tests/test_transit.py`, `test_consumers.py`, `test_es_consumer.py`, `test_landing_consumer.py`, `test_es_logging.py`, `test_batch.py`, `test_dashboard.py` | המפיק, הצרכנים וה־DLQ, חילוץ OpenBus, בדיקות האיכות ושאילתות הדשבורד |
| מנוע ההשוואה והמזג אוויר | `tests/test_comparison.py`, `test_weather.py` | דירוג וציון אמינות, כללי ראיות מינימליות, עיגול ושעון קיץ, המרות UTC ושחזור נתוני Open-Meteo |
| UI, API ו־Compose | `tests/test_compare_ui.py`, `test_api.py`, `test_compose_config.py` | טאבים והדוגמאות ב־Streamlit `AppTest`, חוזה ה־API ב־FastAPI `TestClient`, והעברת משתנים/פורטים ב־Compose |
| Spark | `tests/test_spark_transforms.py` | 13 בדיקות טרנספורמציות PySpark (Python 3.10 + Java 17) |
| נייד | `mobile/__tests__/` | 10 בדיקות לקוח API ו־20 בדיקות ממשק ההשוואה (Jest + `tsc`) |

בדיקות ה־API וה־UI מדלגות כשהחבילה החסרה לא מותקנת, ולכן ההתקנות שלמעלה נחוצות להרצה מלאה. GitHub Actions ([`ci.yml`](.github/workflows/ci.yml)) מריץ על כל Pull Request שש משימות: lint, עיצוב, בדיקות יחידה ואימות `docker-compose.yml` כולל דריסת משתני סביבה (`lint-and-test`), בדיקות Spark עם Java 17 (`spark-transforms`), `api-tests`, `dashboard-ui-tests`, `mobile-tests` (Node 20) ובדיקת עשן משולבת `e2e-api-mobile-smoke`.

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

- **המפיק (`bus-producer`)** — [`transit/bus_producer.py`](transit/bus_producer.py) מבקש מ־OpenBus דיווחי מיקום (`BUS_LIMIT`, ברירת מחדל 150 ידנית / 500 ב־Docker) מחלון של 15 דקות שמסתיים חמש דקות לפני ההרצה. הוא משלים פרטי קו מ־GTFS בקבוצות של 50 קווים עם מטמון פנימי ושמות מפעילים מ־`agency_name` (עם מילון גיבוי), מאמת `event_id` ו־`timestamp`, ומדלג על רשומות ללא קואורדינטות. `traffic_status` נגזר מהמהירות: מהירות חסרה נשמרת כ־`None` ומסווגת כ־`UNKNOWN`, אפס כ־`STOPPED`, מהירות חיובית מתחת ל־15 כ־`CONGESTED` ומהירות של 15 ומעלה כ־`FLOWING`.
- **כתיבה ל־Elasticsearch (`es-sink`)** — [`es_consumer.py`](es_consumer.py) שולח בקשת Bulk כשהצטברו 50 הודעות או כשחלפו כשתי שניות ויש הודעות ממתינות. כתיבה חוזרת עם אותו מזהה מעדכנת את המסמך הקיים, ולכן מספר המסמכים עשוי להיות קטן ממספר ההודעות שנשלחו.
- **חלונות זמן ב־Spark (`spark-streaming`)** — [`spark_jobs/streaming_line_speed.py`](spark_jobs/streaming_line_speed.py) צורך מ־`transit.buses`, מפעיל watermark של 20 דקות ומחשב אגרגציות בחלונות של 5 דקות לכל קו אל `transit-line-speed`.
- **Landing zone (`landing-sink`)** — [`landing_consumer.py`](landing_consumer.py) שומר כל הודעה כפי שהגיעה לקובץ NDJSON תחת `data/landing/topic=<topic>/dt=<date>/hour=<hour>/`, בקבוצת צרכנים נפרדת (`transit-landing-sink`). הכתיבה אטומית וה־offsets נשמרים רק אחריה, כך ששכבת ה־Batch יכולה להיבנות מחדש מההיסטוריה הגולמית.

<a id="project-structure"></a>

## 2. מבנה הפרויקט

```text
transit-pipeline/
├── transit/                 # מפיק Streaming מ־OpenBus (bus_producer.py)
├── common/                  # קונפיגורציה מרכזית, HTTP עם retry ולוגים ל־Elasticsearch
├── batch/                   # שליפת GTFS/SIRI מ־OpenBus, MongoDB, בדיקות איכות (quality.py) ומזג אוויר (weather.py)
├── dags/                    # Airflow: transit_daily_batch.py ו־transit_weather.py
├── spark_jobs/              # PySpark Batch ETL, טרנספורמציות ו־Spark Structured Streaming
├── dashboard/               # Streamlit בעברית: app.py, compare_ui.py, data.py ומנוע ההשוואה (comparison.py, comparison_examples.py)
├── api/                     # FastAPI לקריאה בלבד: main.py, schemas.py
├── mobile/                  # אפליקציית Expo Router (TypeScript): app/, src/, __tests__/
├── scripts/                 # test_spark.sh, ניתוח ביצועים (perf_report.py) ובדיקת עשן (smoke_mobile.py)
├── docker/                  # Dockerfiles (stream, spark, dashboard, api), אתחול PostgreSQL (dwh_schema.sql, weather.sql) ו־MongoDB
├── tests/                   # 13 קובצי pytest (238 בדיקות): streaming, batch, comparison, weather, API, UI, Compose ו־Spark
├── docs/                    # results_v2.md, run_manifest.json, performance.md, security.md ותמונות הדשבורד והמובייל
├── es_consumer.py           # צרכן Kafka → Elasticsearch (at-least-once + DLQ)
├── landing_consumer.py      # צרכן Kafka → NDJSON Landing Zone
├── setup_es.py              # יצירת אינדקסים ומיפויי geo_point ב־Elasticsearch
├── setup_kibana.py          # יצירת תצוגות נתונים ומפת האוטובוסים ב־Kibana כקוד
└── docker-compose.yml       # תזמור Streaming, Batch, Spark, הדשבורד וה־API (פרופילים)
```

---

<a id="architecture"></a>

## 3. ארכיטקטורת המערכת

המערכת בנויה בארכיטקטורת Lambda מלאה (נתיב Streaming בזמן אמת ונתיב Batch יומי) ורצה מקומית ב־Docker Compose. היא מבצעת ניתוח **תכנון מול ביצוע** בתחבורה הציבורית בישראל בשתי רמות פירוט:
- **רמת נסיעה וקו:** השוואת נסיעות מתוכננות (`GTFS`) מול נסיעות שבוצעו בפועל (`SIRI`), כולל חישוב אחוז נסיעות ללא תיעוד ביצוע (העמודה הטכנית ב־DWH: `missed_rides`) וחריגת משך נסיעה.
- **רמת תחנה:** חישוב איחור הגעה בפועל לכל תחנה (`gtfs_ride_stops` מול `siri_ride_stops`), אחוזון `P90` ושיעור עמידה בזמנים (עד 5 דק' איחור).

```mermaid
---
title: Israel Transit Data Pipeline
---
flowchart TB
    subgraph streaming["Live streaming"]
        SIRI[OpenBus Stride API<br/>SIRI vehicle locations] --> Prod[bus-producer<br/>Every 60 seconds]
        Prod --> Kafka[(Kafka KRaft<br/>transit.buses)]
        Kafka --> ESsink[es-sink<br/>At-least-once + DLQ]
        Kafka --> SparkS[Spark Structured Streaming<br/>5-minute windows per line]
        Kafka --> Land[landing-sink<br/>Raw NDJSON]
        ESsink --> ES[(Elasticsearch)]
        SparkS --> ES
        ES ---> Kibana[Kibana<br/>Maps and logs]
    end

    subgraph batch["Daily batch"]
        Plan[OpenBus Stride API<br/>GTFS routes, rides and stops<br/>SIRI rides and stops] --> Daily[Airflow<br/>Daily at 07:00 Israel time]
        Daily ----> Mongo[(MongoDB<br/>Raw transit data)]
        Land --> Mongo
        Mongo --> SparkB[PySpark batch ETL<br/>Match GTFS and SIRI]
        SparkB --> MinIO[(MinIO<br/>Silver and gold Parquet)]
        SparkB --> PG[(PostgreSQL<br/>Star schema and views)]
        PG --> DQ[8 data quality checks]
    end

    subgraph weather["Optional weather data"]
        Meteo[Open-Meteo<br/>Archive and forecast] --> Air[Airflow weather DAGs<br/>Daily archive<br/>Hourly forecast]
        Air ----> Snap[(MongoDB<br/>Weather snapshots)]
        Snap ---> Wx[(PostgreSQL<br/>weather_hour)]
    end

    PG --> Engine[Route comparison<br/>Shared Python engine<br/>dashboard/comparison.py]
    Wx -->|Historical precipitation| Engine
    Engine --> Dash[Streamlit dashboard<br/>6 tabs and PyDeck maps]
    Engine --> Api[FastAPI<br/>Read-only API]
    Api --> Expo[Expo mobile app<br/>Hebrew and English]
    PG -->|analyst_ro| Dash
    ES --> Dash

    classDef compute fill:#123d62,stroke:#123d62,color:#fff
    classDef storage fill:#e7f0ff,stroke:#5080bd,color:#153559
    classDef product fill:#ccf4ec,stroke:#128476,color:#094d49
    classDef source fill:#fff1cf,stroke:#ce923a,color:#704513
    class Engine compute
    class Kafka,ES,Mongo,PG,MinIO,Wx,Snap storage
    class Kibana,Dash,Expo product
    class SIRI,Plan,Meteo source
```

להורדת התרשים [בפורמט PNG](docs/images/Architecture.png) · [בפורמט SVG](docs/images/Architecture.svg) · [קוד המקור ב־Mermaid](docs/images/Architecture.mmd)

### מודל הנתונים ב־PostgreSQL

כל שורה ב־`dwh.fact_ride` מייצגת נסיעה מתוכננת. המפתח `gtfs_ride_id` מקשר אותה לתחנות שלה ב־`dwh.fact_ride_stop`. בטעינה חוזרת מוחקים את רשומות התחנות לפני הנסיעות, באותה טרנזקציה. הסיכומים היומיים ב־`agg_line_daily` וב־`agg_stop_daily` מזינים את התצוגות `v_operator_daily` ו־`v_stop_delays`, וטבלאות `weather_*` שומרות את נתוני המשקעים השעתיים של Open-Meteo לפי אתר ותחנה. [סכימת המחסן](docker/postgres/sql/dwh_schema.sql) · [סכימת מזג האוויר](docker/postgres/sql/weather.sql) (דיאגרמת ERD מרונדרת מעודכנת: `docs/presentation/DWH-ERD_v2.png`)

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
    weather_site {
        text site_key PK
        double latitude
        double longitude
    }
    stop_weather_site {
        integer stop_key PK, FK
        text site_key FK
    }
    weather_hour {
        text site_key PK, FK
        timestamptz hour_start_utc PK
        text source_kind PK
        timestamptz fetched_at PK
        timestamptz model_run_at
        numeric precipitation_mm
        smallint probability_pct
        text raw_id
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
    dim_stop ||--o| stop_weather_site : "stop_key"
    weather_site ||--o{ stop_weather_site : "site_key"
    weather_site ||--o{ weather_hour : "site_key"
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
| BI Dashboard | שש לשוניות בעברית (RTL): מפעילים וקווים, איחורי תחנות, מגמות, פילוח שעתי, מיקומים חיים והשוואת קווים ישירים | [`dashboard/app.py`](dashboard/app.py), [`dashboard/data.py`](dashboard/data.py) |
| Route comparison | מנוע השוואה משותף (stdlib בלבד): ציון אמינות, חציון ו־P90, כללי ראיות מינימליות ודוגמאות סינתטיות | [`dashboard/comparison.py`](dashboard/comparison.py), [`dashboard/comparison_examples.py`](dashboard/comparison_examples.py) |
| Weather | העשרה היסטורית (`source_kind='archive'`, משמשת להשוואה) ותחזית (`source_kind='forecast'`) מ־[Open-Meteo](https://open-meteo.com/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) לטבלאות `weather_site`, `stop_weather_site`, `weather_hour` | [`batch/weather.py`](batch/weather.py), [`dags/transit_weather.py`](dags/transit_weather.py), [`weather.sql`](docker/postgres/sql/weather.sql) |
| API | FastAPI לקריאה בלבד (`analyst_ro`), פרופיל Docker `api` | [`api/main.py`](api/main.py), [`api/schemas.py`](api/schemas.py), [`docker/Dockerfile.api`](docker/Dockerfile.api) |
| Mobile | Expo Router + TypeScript, עברית RTL ואנגלית. ה־UI מציג בלבד ומאציל את כל החישוב ל־API | [`mobile/app/`](mobile/app/), [`mobile/src/`](mobile/src/) |
| Logs | לוגים מובנים משירותי ה־Python שהוגדרו עם `LOG_TO_ES` נשלחים ל־Elasticsearch (`pipeline-logs`) | [`common/es_logging.py`](common/es_logging.py) |

### מה רואים בדשבורד?

- **טאבים 1 עד 4** מציגים מפעילים, תחנות, מגמות ופילוח שעתי מ־PostgreSQL. הריצה ב־07:00 מעבדת את יום השירות הקודם. בהקמה חדשה אין היסטוריה עד לטעינה הראשונה. ימים חסרים דורשים הרצה ידנית כי `catchup=False`.
- **טאב 5** מציג מיקומים מ־`transit-buses` ומדדי מהירות לפי קו מ־`transit-line-speed`. המפיק דוגם מדי דקה. חותמות הזמן של OpenBus עשויות להיות מוקדמות יותר. Spark מחשב חלונות של חמש דקות.
- **טאב 6 (`⚖️ השוואת קווים`)** משווה שני קווים ישירים בין תחנות לפי שעת יציאה, עם פירוט יבש מול גשום מ־Open-Meteo וקישורי `?focus=1&view=compare`. כשאין מספיק ראיות הוא מציג מה חסר. ראו [הדגמה](#featured-demo).
- **רענון** מתבצע בהרצה חוזרת של הדשבורד. לחיצה על **רענן נתונים** מנקה את המטמון, שתוקפו 60 שניות לנתונים היסטוריים ו־15 שניות לנתונים חיים.
- **לוגים** זמינים ב־[Kibana Discover](http://localhost:5601/app/discover). בחרו בתצוגה `Pipeline logs` (אינדקס `pipeline-logs`) ובטווח 15 הדקות האחרונות. לדוגמה, חפשו `service : "es-sink"` והציגו את השדות `@timestamp`, `level`, `service` ו־`message`.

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
| Kibana | http://localhost:5601 | מפה חיה (`Israel Live Buses Map`) ולוגים (`pipeline-logs`, שם תצוגה `Pipeline logs`) |
| FastAPI | http://127.0.0.1:8000/docs | עולה עם הדשבורד או בנפרד בפרופיל `api`. מאזין רק ל־loopback, `/healthz` לבדיקת מצב |
| Expo web | http://localhost:8081 | רץ על המארח (`npx expo start --web`), לא ב־Docker |
| Kafka UI | http://localhost:8080 | אשכול `transit-local`, נושאי `transit.buses` ו־`pipeline.dlq` |
| PostgreSQL | `localhost:5434`, DB `transit_dwh` | `analyst_ro` (קריאה בלבד) / `etl_writer` |
| MongoDB | `localhost:27018`, DB `transit_raw` | `analyst` (קריאה בלבד) / `etl` |

ה־DAG רץ אוטומטית כל יום ב־**07:00 שעון ישראל** עבור יום השירות שהסתיים (לאחר סיום גלישת הלילה ותהליך השידוך הלילי ב־OpenBus). להרצה ידנית או Backfill של תאריך מסוים, לחצו **Trigger DAG w/ config** והזינו `{"service_date": "2026-12-15"}`. כל המשימות אידמפוטנטיות, כך שניתן להריץ מחדש כל יום בבטחה.

- **קבוצת קווים קבועה ל־Backfill:** כברירת מחדל כל יום מנותחים הקווים העמוסים של אותו יום, כך שבשבת נבדקים קווים אחרים לגמרי. כדי שההשוואה בין ימים תהיה הוגנת, הריצו `uv run python -m batch.cli top-lines --date 2026-12-19`, העתיקו את השורה `BATCH_LINE_REFS=...` ל־`.env` והריצו את ה־Backfill מחדש.
- **נתוני תחנות חלקיים:** OpenBus משלים את נקודת ה־GPS הקרובה רק לחלק קטן מהתחנות (כ־7%–10% ביום רגיל), וליום האחרון גם זה עדיין בעיבוד. הדשבורד מציג "כיסוי תחנות" לכל יום, ויום שהכיסוי שלו נמוך מחצי מהכיסוי החציוני (`STOP_COVERAGE_MIN_RATIO`) לא נכלל בממוצעי האיחור. הריצו יום כזה מחדש אחרי יומיים.
- **התקנה קיימת:** הטבלאות `dim_stop`, `fact_ride_stop`, `agg_stop_daily` והאינדקסים החדשים ב־MongoDB נוצרים רק באתחול של volume ריק. בסביבה קיימת הריצו ידנית את קטע `stop-level delays` מתוך [`dwh_schema.sql`](docker/postgres/sql/dwh_schema.sql), או `docker compose down -v` (מוחק את כל הנתונים) ו־Backfill מחדש.

### דוגמאות שאילתות על ה־DWH (`analyst_ro`)

```sql
-- דירוג מפעילים יומי (נסיעות ללא תיעוד ביצוע וחריגת משך; העמודה הטכנית היא missed_rides)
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
- **Fallback לשידוך `route_gtfs_ride_id`:** במהלך Backfill שבועי (`2026-12-13`–`2026-12-19`) התגלה שביום ראשון `2026-12-13` השדה `journey_gtfs_ride_id` במקור הוסט ביום קדימה (מה שגרם ל־`96.37%` נסיעות ללא התאמה). נוספה ב־PySpark וב־Extractor לוגיקת Fallback ל־`route_gtfs_ride_id` כאשר המזהה הראשי אינו קיים בלוח הזמנים של היום — שהחזירה את היום ל־`4.51%` בריצת הבדיקה הראשונית מאותו שבוע (ובריצת 60 הקווים הקבועה שב־[`docs/results_v2.md`](docs/results_v2.md) השיעור ליום זה הוא `2.84%`).
- **נסיעות SIRI כפולות:** כשכמה נסיעות SIRI מצביעות על אותה נסיעה מתוכננת, נבחרת זו ששעת היציאה המתוכננת שלה הקרובה ביותר לתכנון (ולא הארוכה ביותר, שהייתה מנפחת את חריגת המשך).
- **סינון חריגים (Outliers):** חריגות משך קיצוניות ואיחורי תחנה מחוץ לטווח `[-30, 120]` דק' או מעל מרחק GPS של `200m` מהתחנה מסומנים ומסוננים מהממוצעים ונבדקים אוטומטית ב־8 בדיקות האיכות.

תוצאות שבוע מלא (`2026-12-13`–`2026-12-20`) והשוואות הקווים מתועדות ב־[docs/results_v2.md](docs/results_v2.md) (צילומי המסך [`trends.png`](docs/images/results/trends.png), [`stops.png`](docs/images/results/stops.png) ו־[`ops.png`](docs/images/results/ops.png) הם לכידות היסטוריות של 5 טאבים מגרסת `9895bff` עם `28,175` נסיעות, טרם הוספת טאב 6 וה־manifest של `28,337`).

ההחלטות התכנוניות מתועדות ב־[NOTES_v2.md](NOTES_v2.md), הביצועים ב־[docs/performance.md](docs/performance.md), והאבטחה ב־[docs/security.md](docs/security.md).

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
- [x] **8 ימי שירות רצופים** (`2026-12-13`–`2026-12-20`) ובהם **28,337 נסיעות מתוכננות** על קבוצה קבועה של 60 קווים (כולל קו 143), שנטענו ב־Backfill דרך ה־DAG.

כיסוי דיווחי התחנות משתנה בין ימים (ולכן מסונן מול החציון), והיעדר התאמה לדיווח ביצוע אינו מוכיח שהנסיעה בוטלה.

### שלב 6: ויזואליזציה, בונוסים והגשה
- [x] **דשבורד Streamlit אינטראקטיבי** (6 טאבים בעברית, מפות PyDeck לפי חומרת איחור, והשוואת ימי חול מול סוף שבוע).
- [x] **ניטור ולוגים מרכזיים** ב־Kibana (`pipeline-logs`, שם תצוגה `Pipeline logs`), מפה כקוד ואינדקס אגרגציות Spark.
- [x] **Performance Tuning:** אינדקסים (כולל partial index) וניתוחי `EXPLAIN ANALYZE` ב־[docs/performance.md](docs/performance.md).
- [x] **Security:** הפרדת Roles והרשאות (`analyst_ro` / `etl_writer` ב־PostgreSQL ו־`analyst` / `etl` ב־MongoDB) ב־[docs/security.md](docs/security.md).
- [x] חבילת בדיקות מלאה (`238` בדיקות Python + `30` בדיקות Jest במובייל + `ruff` ב־GitHub Actions CI).
- [x] הכנת מצגת וצילומי גיבוי להדגמה.
- [ ] הצגה והדגמה חיה בכיתה.

### שלב 7: השוואת קווים, מזג אוויר, API ואפליקציית נייד
- [x] מנוע השוואה משותף ב־Python (`dashboard/comparison.py`) עם כללי ראיות מינימליות ודוגמאות סינתטיות דטרמיניסטיות.
- [x] העשרת Open-Meteo (ארכיון היסטורי `source_kind='archive'` ותחזית `source_kind='forecast'`) עם DAGs נפרדים, טבלאות `weather_*` ושיוך נכון של הרישיון CC BY 4.0.
- [x] לשונית שישית בדשבורד, FastAPI לקריאה בלבד (פרופיל `api`) ואפליקציית Expo (עברית RTL ואנגלית).
- [x] תוצאות אמת מעזריאלי לתחנת ההגנה (קווים 71 ו־83), כולל המקרים שבהם המנוע מסרב לבחור. ראו [הדגמה](#featured-demo).
- [ ] הרחבות עתידיות: התראות הגעה לפי דד־ליין (על בסיס לוח זמנים עתידי מאומת), נתוני תנועה ולוח שנה/חגים.

---

### איך עובדים על הקוד (Git workflow)

- `main` תמיד במצב שעובד. כל שינוי נעשה ב־branch נפרד ונכנס דרך **Pull Request**.
- על כל Pull Request רץ CI ([`ci.yml`](.github/workflows/ci.yml)) עם lint, עיצוב, בדיקות יחידה, בדיקות Spark ואימות של `docker-compose.yml`. ממזגים רק כשהכול ירוק.
- לפני commit מריצים `uv run pytest` ו־`uv run ruff check .`. אחרי `uv run pre-commit install`, בדיקות Ruff רצות אוטומטית על קובצי Python שנכללים ב־commit. את `pytest` עדיין מריצים בנפרד.
- הקוד, ההערות וה־commits כתובים באנגלית. ה־README בעברית.
- הסודות נמצאים רק ב־`.env`, שלא נכנס ל־git. ב־`.env.example` יש רק ערכי דוגמה.
