-- Maps the application login to the RaahAi database (Cloud SQL creates logins without database users).
-- Idempotent. db_owner on RaahAi only: needed so EF Core migrations can create the schema.
SET NOCOUNT ON;
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'raah_app')
    CREATE USER [raah_app] FOR LOGIN [raah_app];
ALTER ROLE db_owner ADD MEMBER [raah_app];
SELECT name AS database_user, type_desc FROM sys.database_principals WHERE name = N'raah_app';
