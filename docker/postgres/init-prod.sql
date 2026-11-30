-- Crea dos bases y dos roles distintos. Solo se ejecuta cuando el volumen está vacío.
\getenv app_db_name APP_DB_NAME
\getenv app_db_user APP_DB_USER
\getenv app_db_password APP_DB_PASSWORD
\getenv kc_db_name KEYCLOAK_DB_NAME
\getenv kc_db_user KEYCLOAK_DB_USER
\getenv kc_db_password KEYCLOAK_DB_PASSWORD

CREATE ROLE :"app_db_user" LOGIN PASSWORD :'app_db_password';
CREATE ROLE :"kc_db_user" LOGIN PASSWORD :'kc_db_password';

CREATE DATABASE :"app_db_name" OWNER :"app_db_user";
CREATE DATABASE :"kc_db_name" OWNER :"kc_db_user";

-- Ningún rol puede conectarse a la base del otro.
REVOKE ALL ON DATABASE :"app_db_name" FROM PUBLIC;
REVOKE ALL ON DATABASE :"kc_db_name" FROM PUBLIC;