import os
import psycopg

url = os.environ.get("DATABASE_URL")

if not url:
    print("DATABASE_URL n'est pas définie sur cet ordinateur.")
else:
    try:
        with psycopg.connect(url) as connexion:
            with connexion.cursor() as curseur:
                curseur.execute("""
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'public'
                """)
                tables = curseur.fetchall()

                print("Tables trouvées :")
                for table in tables:
                    print("-", table[0])

    except Exception as erreur:
        print("Erreur :", erreur)