# One-off database admin job (Cloud Run job in the VPC). sqlcmd reads the password from SQLCMDPASSWORD (Secret Manager);
# -N encrypts (Cloud SQL is ENCRYPTED_ONLY), -C trusts the Cloud SQL server certificate, -b fails on SQL errors.
FROM mcr.microsoft.com/mssql-tools
COPY grant.sql /grant.sql
ENTRYPOINT ["sh", "-c", "exec /opt/mssql-tools/bin/sqlcmd -S \"$SQL_HOST,1433\" -U sqlserver -d RaahAi -N -C -b -i /grant.sql"]
