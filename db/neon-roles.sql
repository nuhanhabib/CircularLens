-- Run once in the Neon SQL editor, connected as the project owner (neondb_owner),
-- after creating the role "circularlens_app" in the Neon console (Roles tab).
-- The owner role runs migrations; circularlens_app is what the API uses at runtime.

CREATE EXTENSION IF NOT EXISTS vector;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO circularlens_app;

ALTER DEFAULT PRIVILEGES FOR ROLE neondb_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO circularlens_app;
ALTER DEFAULT PRIVILEGES FOR ROLE neondb_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO circularlens_app;

-- If migrations already ran before this script, grant on the existing objects too.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO circularlens_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO circularlens_app;
