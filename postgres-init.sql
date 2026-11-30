\getenv app_password PH_APP_PASSWORD
CREATE ROLE prompthost_app LOGIN PASSWORD :'app_password';
GRANT CONNECT ON DATABASE prompthost TO prompthost_app;
GRANT USAGE, CREATE ON SCHEMA public TO prompthost_app;
