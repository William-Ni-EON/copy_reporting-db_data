# PostgreSQL Data Retrieval by Timeframe

Extract data from PostgreSQL databases across multiple servers, organize by month/database/table, and upload to S3 with automatic local cleanup.

## Overview

This tool retrieves data from PostgreSQL tables using configurable date range filters, splits results into 10,000-record chunks, and uploads to S3 organized by month, database, and table. Supports complex queries with JOINs between tables for cohort analysis and multi-table data extraction.

## Features

- **Multi-Database Support**: Query multiple PostgreSQL servers and databases in one run
- **Multi-Table Queries**: Extract data from multiple tables per database
- **JOIN Support**: Join tables (e.g., messages with cohort tables) and extract only joined table data
- **Date Range Filtering**: Filter by start/end dates with automatic full-day inclusion (through 23:59:59)
- **Chunked Output**: Splits large result sets into 10,000-record CSV files
- **Real-time S3 Upload**: Uploads each chunk to S3 immediately and deletes local file
- **Monthly Organization**: Files organized by month: `database_table_YYYY_MM.csv`
- **Logging**: Dual logging to console and file for operational tracking

## Prerequisites

### System Requirements
- Python 3.6 or higher
- Network access to PostgreSQL databases and AWS S3
- AWS credentials with S3 permissions

### Python Packages
Install required packages:
```bash
pip install psycopg2-binary python-dateutil boto3
```

### AWS Configuration
1. **IAM Permissions Required**:
   - `s3:PutObject` - Upload files to S3
   - `s3:DeleteObject` - Delete files from S3 (optional)

2. **Credentials Setup** (one of these):
   - AWS CLI configured: `aws configure`
   - Environment variables:
     ```bash
     export AWS_ACCESS_KEY_ID=your_access_key
     export AWS_SECRET_ACCESS_KEY=your_secret_key
     export AWS_SESSION_TOKEN=your_session_token  # If using temporary credentials
     ```
   - EC2 IAM Role (recommended for EC2 instances)

### Database Configuration
- PostgreSQL server accessibility (host, port, credentials)
- READ access to target schemas and tables
- No special permissions needed (SELECT only)

## Files

| File | Purpose |
|------|---------|
| `retrieve_postgres_data_by_timeframe.py` | Main Python script |
| `data_retrieval_config_multi_db.json` | Configuration file with database/table definitions |

## Configuration Files

### Structure
```json
{
  "s3_base_path": "s3://eon-snowflake-source/ehrhub/",
  "servers": {
    "server_name": {
      "database": {
        "host": "db.example.com",
        "port": 5432,
        "database": "database_name",
        "user": "username",
        "password": "password"
      },
      "tables": [
        {
          "table": "table_name",
          "schema": "schema_name",
          "date_column": "created_date",
          "additional_filters": "AND status = 'active'",
          "join_config": {
            "base_table": "messages",
            "join_tables": [
              {
                "table": "taa",
                "alias": "t",
                "join_condition": "m.messageid = t.messageid"
              }
            ]
          }
        }
      ]
    }
  },
  "start_date": "2026-01-01",
  "end_date": "2026-03-31"
}
```

### Key Fields

#### Server Configuration
- **host**: PostgreSQL server hostname or IP
- **port**: PostgreSQL port (default 5432)
- **database**: Database name to connect to
- **user**: Database user (must have SELECT permissions)
- **password**: Database password

#### Table Configuration
- **table**: Table name to query
- **schema**: Schema name (default: 'public')
- **date_column**: Column name for date filtering (e.g., 'created_date', 'updated_at')
- **additional_filters**: Optional WHERE clause additions (e.g., `AND status = 'active'`)
- **join_config**: Optional JOIN configuration for multi-table extraction

#### JOIN Configuration
Used when you need to extract data from a joined table based on criteria in another table:

```json
"join_config": {
  "base_table": "messages",
  "join_tables": [
    {
      "table": "cohort_table_name",
      "alias": "c",
      "join_condition": "m.messageid = c.messageid"
    },
    {
      "table": "taa",
      "alias": "t",
      "join_condition": "m.messageid = t.messageid"
    }
  ]
}
```

**Important**: When using JOINs:
- Only columns from joined tables are extracted (not from messages/base_table)
- Date filtering applied to base_table date_column
- Multiple JOINs supported (all INNER JOINs)

#### Date Range
- **start_date**: Start date (format: `YYYY-MM-DD`)
- **end_date**: End date (format: `YYYY-MM-DD`)
  - Automatically includes full day: end_date becomes `end_date 23:59:59`
  - Example: End date `2026-01-31` retrieves all records through `2026-01-31 23:59:59`

#### S3 Path
- **s3_base_path**: S3 base prefix
- Files save to: `s3_base_path/server_name/database_table_YYYY_MM.csv`

## Usage

### Basic Command
```bash
python3 retrieve_postgres_data_by_timeframe.py --config data_retrieval_config_multi_db.json
```

### Logging Output
Script creates automatic log file: `retrieve_postgres_data_YYYYMMDD_HHMMSS.log`

### Command-line Options
```
--config PATH     Path to JSON configuration file (required)
--help           Show help message
```

## Operational Steps

### 1. Prepare Configuration File

Create `data_retrieval_config_multi_db.json`:

```json
{
  "s3_base_path": "s3://eon-snowflake-source/ehrhub/",
  "servers": {
    "baptist-db": {
      "database": {
        "host": "baptist-db.company.com",
        "port": 5432,
        "database": "baptist_ehr",
        "user": "etl_user",
        "password": "password123"
      },
      "tables": [
        {
          "table": "messages",
          "schema": "baptist",
          "date_column": "received_date"
        },
        {
          "table": "hl7_messages",
          "schema": "baptist",
          "date_column": "message_date"
        }
      ]
    },
    "lifepoint-db": {
      "database": {
        "host": "lifepoint-db.company.com",
        "port": 5432,
        "database": "lifepoint_ehr",
        "user": "etl_user",
        "password": "password456"
      },
      "tables": [
        {
          "table": "taa",
          "schema": "lcs",
          "date_column": "created_date",
          "join_config": {
            "base_table": "messages",
            "join_tables": [
              {
                "table": "taa",
                "alias": "t",
                "join_condition": "m.messageid = t.messageid"
              }
            ]
          }
        }
      ]
    }
  },
  "start_date": "2026-04-01",
  "end_date": "2026-10-31"
}
```

### 2. Test Database Connectivity

```bash
# Manually test connection to PostgreSQL
psql -h baptist-db.company.com -U etl_user -d baptist_ehr -c "SELECT COUNT(*) FROM baptist.messages WHERE received_date >= '2026-04-01';"
```

### 3. Verify AWS Credentials

```bash
# Test AWS credentials
aws sts get-caller-identity

# Test S3 bucket access
aws s3 ls s3://eon-snowflake-source/
```

### 4. Run Export

```bash
python3 retrieve_postgres_data_by_timeframe.py --config data_retrieval_config_multi_db.json
```

### 5. Monitor Progress

Script outputs in real-time:
- Database connection status
- Query execution and row counts
- CSV file creation
- S3 upload status
- Local file deletion confirmation

Example output:
```
================================================================================
PostgreSQL Data Retrieval by Timeframe
================================================================================
Start time: 2026-10-19 10:30:00

✓ Loaded configuration from: data_retrieval_config_multi_db.json

================================================================================
Server: baptist-db | Database: baptist_ehr | Table: messages
================================================================================
  Connecting to database...
  ✓ Connected to PostgreSQL database: baptist_ehr at baptist-db.company.com
  Querying: 2026-04-01 to 2026-04-30

  ✓ Exported 50,000 rows for baptist_taa_2026_04.csv
    ✓ Uploaded to s3://eon-snowflake-source/ehrhub/baptist-db/baptist_messages_2026_04.csv
    ✓ Deleted local file: baptist_messages_2026_04.csv

  ✓ Exported 45,000 rows for baptist_messages_2026_05.csv
    ✓ Uploaded to s3://eon-snowflake-source/ehrhub/baptist-db/baptist_messages_2026_05.csv
    ✓ Deleted local file: baptist_messages_2026_05.csv

[... more files ...]

================================================================================
SUMMARY
================================================================================
Total rows retrieved: 2,500,000
S3 base path: s3://eon-snowflake-source/ehrhub/
✓ Completed successfully

End time: 2026-10-19 14:45:30
Total duration: 4:15:30
```

### 6. Verify S3 Upload

```bash
# List uploaded files
aws s3 ls s3://eon-snowflake-source/ehrhub/baptist-db/ --recursive

# Count files
aws s3 ls s3://eon-snowflake-source/ehrhub/ --recursive | wc -l

# Verify file content (first 5 lines)
aws s3 cp s3://eon-snowflake-source/ehrhub/baptist-db/baptist_messages_2026_04.csv - | head -5
```

## Common Configuration Patterns

### Pattern 1: Simple Table Export
No JOINs, just extract all data from table with date range:

```json
{
  "table": "messages",
  "schema": "baptist",
  "date_column": "received_date"
}
```

### Pattern 2: With Additional Filter
Extract specific subset with WHERE conditions:

```json
{
  "table": "hl7_messages",
  "schema": "baptist",
  "date_column": "message_date",
  "additional_filters": "AND message_type = 'ORU' AND status IN ('sent', 'received')"
}
```

### Pattern 3: With JOIN (Single)
Extract from joined table using messages base:

```json
{
  "table": "taa",
  "schema": "lcs",
  "date_column": "created_date",
  "join_config": {
    "base_table": "messages",
    "join_tables": [
      {
        "table": "taa",
        "alias": "t",
        "join_condition": "m.messageid = t.messageid"
      }
    ]
  }
}
```

### Pattern 4: With Multiple JOINs
Extract from multiple joined tables:

```json
{
  "table": "taa",
  "schema": "lcs",
  "date_column": "created_date",
  "join_config": {
    "base_table": "messages",
    "join_tables": [
      {
        "table": "taa",
        "alias": "t",
        "join_condition": "m.messageid = t.messageid"
      },
      {
        "table": "hl7_messages",
        "alias": "h",
        "join_condition": "m.messageid = h.messageid"
      }
    ]
  }
}
```

## Output File Organization

After export, S3 structure looks like:

```
s3://eon-snowflake-source/ehrhub/
├── baptist-db/
│   ├── baptist_messages_2026_04.csv
│   ├── baptist_messages_2026_05.csv
│   ├── baptist_hl7_messages_2026_04.csv
│   └── baptist_hl7_messages_2026_05.csv
├── lifepoint-db/
│   ├── lifepoint_taa_2026_04.csv
│   ├── lifepoint_taa_2026_04_part2.csv  # If >10k rows per month
│   └── ...
└── ...
```

## Troubleshooting

### Error: "Connection refused" or "Cannot reach server"
**Cause**: Database host/port incorrect or network unreachable
**Solution**:
- Verify host/port: `telnet host port`
- Check firewall rules allow connection
- Test with psql: `psql -h host -U user -d database -c "SELECT 1;"`

### Error: "FATAL: role 'username' does not exist"
**Cause**: Database user credentials incorrect
**Solution**:
- Verify username in config matches database user
- Reset password if needed
- Test credentials: `psql -h host -U user -W -d database`

### Error: "Permission denied" or "column does not exist"
**Cause**: Schema name wrong or table/column doesn't exist
**Solution**:
- List schemas: `SELECT schema_name FROM information_schema.schemata;`
- List tables: `SELECT table_name FROM information_schema.tables WHERE table_schema = 'schema_name';`
- List columns: `SELECT column_name FROM information_schema.columns WHERE table_schema = 'schema' AND table_name = 'table';`

### Error: "The security token included in the request is expired"
**Cause**: AWS credentials expired (for temporary credentials)
**Solution**:
- Re-authenticate: `aws sso login` or `aws configure`
- Use EC2 IAM role for long-running jobs

### Error: "S3 upload error: Access Denied"
**Cause**: Insufficient S3 permissions
**Solution**:
- Verify IAM role has `s3:PutObject` permission on bucket
- Check S3 bucket policy allows your principal
- Test upload: `aws s3 cp test.txt s3://bucket/test.txt`

### Script Runs Slowly
**Cause**: Large datasets, slow network, or database load
**Solution**:
- Query a smaller date range first to test
- Check database query performance: `EXPLAIN ANALYZE` on the query
- Run during off-peak hours
- Consider splitting into smaller batches in config

### "No data collected" for specific table
**Cause**: Date range has no data or WHERE conditions too strict
**Solution**:
- Check actual data date range: 
  ```sql
  SELECT MIN(date_column), MAX(date_column) FROM schema.table;
  ```
- Loosen additional_filters temporarily to test
- Verify date_column name is correct

### Disk Space Issues
**Cause**: Temporary local files not uploading before next file created
**Solution**:
- Ensure S3 connectivity is stable
- Reduce date range per run
- Increase disk space on machine
- Run sequential exports with smaller date ranges

## Performance Tuning

### Expected Performance
- **Query Speed**: 10K-100K rows/second depending on database load
- **Upload Speed**: 10-50 MB/second to S3
- **Overall**: For 1M rows across 2 databases/5 tables: ~10-30 minutes

### Optimization Tips
1. **Database Indexing**: Ensure date_column is indexed for faster filtering
2. **Network**: Run on EC2 in same region as PostgreSQL and S3
3. **Batch Timing**: 10,000 rows per file is optimized; don't change unless necessary
4. **Date Ranges**: Splitting by month is already optimal

## Deployment to EC2

1. **Copy files to EC2**:
   ```bash
   scp -i key.pem retrieve_postgres_data_by_timeframe.py config.json ec2-user@instance:/home/ec2-user/
   ```

2. **Install dependencies**:
   ```bash
   ssh -i key.pem ec2-user@instance
   pip3 install psycopg2-binary python-dateutil boto3
   ```

3. **Attach IAM role** to EC2 instance with:
   - `s3:PutObject` on target S3 bucket
   - `s3:DeleteObject` on target S3 bucket

4. **Test database connectivity**:
   ```bash
   psql -h baptist-db.company.com -U etl_user -d baptist_ehr -c "SELECT COUNT(*) FROM baptist.messages;"
   ```

5. **Run script**:
   ```bash
   python3 retrieve_postgres_data_by_timeframe.py --config config.json
   ```

6. **Monitor with nohup** (for long-running):
   ```bash
   nohup python3 retrieve_postgres_data_by_timeframe.py --config config.json > export.log 2>&1 &
   tail -f export.log
   ```

7. **Check log file**:
   ```bash
   ls -lt retrieve_postgres_data_*.log | head -1  # Find latest
   tail -f retrieve_postgres_data_YYYYMMDD_HHMMSS.log
   ```

## Support & Questions

- **Check logs**: Both console and log file (`retrieve_postgres_data_*.log`)
- **Verify config**: Validate JSON syntax with `jq config.json`
- **Test database**: Connect manually with psql to verify credentials and tables
- **Test S3**: `aws s3 ls s3://bucket/` should list without errors
- **Check permissions**: Run `aws sts get-caller-identity` to verify AWS user/role
