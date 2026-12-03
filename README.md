# ARCUEROS CONTROL recuperado

Copia reconstruida del código probado en el chat. Incluye inventario, reservas, producción e ingreso a Bodega. Refrescado sigue pendiente. Los datos y las migraciones históricas se recuperan del equipo original.

Para probar localmente con SQLite, crea .venv, instala requirements.txt y ejecuta manage.py makemigrations inventario produccion, migrate, createsuperuser y runserver. El panel está en http://127.0.0.1:8000/admin/. Para habilitar PostgreSQL, define ARCUEROS_DB_ENGINE=postgresql y ARCUEROS_DB_NAME en la sesión. En pruebas, usa una base distinta y vacía. Respalda la original con pg_dump y conserva las migraciones de OneDrive para restaurarla de forma fiel.
