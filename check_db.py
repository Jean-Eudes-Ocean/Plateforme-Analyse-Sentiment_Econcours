import psycopg2

conn = psycopg2.connect(dbname='sentiment_db', user='postgres', password='Jean5555', host='localhost')
cur = conn.cursor()

cur.execute("SELECT count(*) FROM publication")
print(f"Publications en base    : {cur.fetchone()[0]}")

cur.execute("SELECT count(*) FROM analyse_sentiment")
print(f"Analyses sentiment      : {cur.fetchone()[0]}")

cur.execute("SELECT polarite, count(*) FROM analyse_sentiment GROUP BY polarite ORDER BY count(*) DESC")
print(f"Repartition sentiments  : {cur.fetchall()}")

cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name")
print(f"Tables en base          : {[r[0] for r in cur.fetchall()]}")

conn.close()
