import psycopg2
from psycopg2 import sql
import csv
import json
import sys
import os
import argparse
from datetime import datetime
from dateutil.relativedelta import relativedelta
from dateutil.rrule import rrule, MONTHLY
import boto3
from botocore.exceptions import ClientError


class Logger:
    """Logger class that writes to both console and log file"""
    def __init__(self, log_file):
        self.terminal = sys.stdout
        self.log = open(log_file, 'a', encoding='utf-8')

    def write(self, message):
        self.terminal.write(message)
        self.log.write(message)
        self.log.flush()

    def flush(self):
        self.terminal.flush()
        self.log.flush()

    def close(self):
        self.log.close()


def load_config(config_file):
    """Load configuration from JSON file"""
    try:
        config_path = os.path.join(os.getcwd(), config_file)

        if not os.path.exists(config_path):
            print(f"✗ Configuration file not found: {config_path}")
            return None

        with open(config_path, 'r') as f:
            config = json.load(f)

        print(f"✓ Loaded configuration from: {config_path}")
        return config

    except Exception as e:
        print(f"✗ Error loading configuration file: {e}")
        return None


def get_db_connection(db_config):
    """Create and return PostgreSQL database connection"""
    try:
        conn = psycopg2.connect(
            host=db_config['host'],
            port=db_config['port'],
            database=db_config['database'],
            user=db_config['user'],
            password=db_config['password']
        )
        print(f"✓ Connected to PostgreSQL database: {db_config['database']} at {db_config['host']}")
        return conn

    except Exception as e:
        print(f"✗ Error connecting to PostgreSQL: {e}")
        raise


def build_query(schema, table, date_column, start_date, end_date, additional_filters, join_config=None):
    """Build parameterized SELECT query with date range filtering and optional JOINs"""
    try:
        # Convert end_date to include the entire day (23:59:59)
        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d')
        end_date_with_time = end_date_obj.replace(hour=23, minute=59, second=59).strftime('%Y-%m-%d %H:%M:%S')

        if join_config:
            # Build query with JOINs
            # join_config should have: base_table, join_tables (list of dicts with table, join_condition)
            base_table = join_config.get('base_table', 'messages')
            join_tables = join_config.get('join_tables', [])

            # Start building the query - SELECT only from joined tables, not from messages
            select_clause = "SELECT " + ", ".join([
                f"{jt['alias']}.*" for jt in join_tables
            ])

            from_clause = sql.SQL(" FROM {}.{} m").format(
                sql.Identifier(schema),
                sql.Identifier(base_table)
            )

            # Build JOIN clauses
            join_clauses = []
            for jt in join_tables:
                join_table = jt['table']
                join_alias = jt['alias']
                join_condition = jt.get('join_condition', f'm.messageid = {join_alias}.messageid')

                join_clause = sql.SQL(" INNER JOIN {}.{} {} ON {}").format(
                    sql.Identifier(schema),
                    sql.Identifier(join_table),
                    sql.SQL(join_alias),
                    sql.SQL(join_condition)
                )
                join_clauses.append(join_clause)

            # Build WHERE clause
            where_clause = sql.SQL(" WHERE m.{} >= %s AND m.{} <= %s").format(
                sql.Identifier(date_column),
                sql.Identifier(date_column)
            )

            if additional_filters and additional_filters.strip():
                where_clause = sql.SQL(" WHERE m.{} >= %s AND m.{} <= %s {}").format(
                    sql.Identifier(date_column),
                    sql.Identifier(date_column),
                    sql.SQL(additional_filters)
                )

            # Combine all parts
            query = sql.SQL(select_clause) + from_clause
            for jc in join_clauses:
                query = query + jc
            query = query + where_clause

        else:
            # Simple query without JOINs (original behavior)
            if additional_filters and additional_filters.strip():
                query = sql.SQL(
                    "SELECT * FROM {}.{} WHERE {} >= %s AND {} <= %s {}"
                ).format(
                    sql.Identifier(schema),
                    sql.Identifier(table),
                    sql.Identifier(date_column),
                    sql.Identifier(date_column),
                    sql.SQL(additional_filters)
                )
            else:
                query = sql.SQL(
                    "SELECT * FROM {}.{} WHERE {} >= %s AND {} <= %s"
                ).format(
                    sql.Identifier(schema),
                    sql.Identifier(table),
                    sql.Identifier(date_column),
                    sql.Identifier(date_column)
                )

        params = (start_date, end_date_with_time)
        return query, params

    except Exception as e:
        print(f"✗ Error building query for {schema}.{table}: {e}")
        raise


def execute_query_and_get_data(conn, query, params):
    """Execute query and return column names, rows, and row count"""
    try:
        cursor = conn.cursor()

        # Execute query with parameters
        cursor.execute(query, params)

        # Get column names
        column_names = [desc[0] for desc in cursor.description]

        # Fetch all rows
        rows = cursor.fetchall()
        row_count = len(rows)

        cursor.close()

        return column_names, rows, row_count

    except Exception as e:
        print(f"✗ Error executing query: {e}")
        # Rollback the transaction to recover from error
        conn.rollback()
        raise


def upload_to_s3(local_file, s3_bucket, s3_key):
    """Upload file to S3 and delete local file"""
    try:
        s3_client = boto3.client('s3')

        # Upload file
        s3_client.upload_file(local_file, s3_bucket, s3_key)
        print(f"    ✓ Uploaded to s3://{s3_bucket}/{s3_key}")

        # Delete local file to free up space
        os.remove(local_file)
        print(f"    ✓ Deleted local file: {os.path.basename(local_file)}")

        return True

    except ClientError as e:
        print(f"    ✗ S3 upload error: {e}")
        return False
    except Exception as e:
        print(f"    ✗ Error: {e}")
        return False


def export_to_csv(rows, column_names, output_file):
    """Export data to CSV file using csv.DictWriter"""
    try:
        # Convert rows (tuples) to list of dicts
        data_dicts = []
        for row in rows:
            row_dict = {}
            for i, col_name in enumerate(column_names):
                # Handle None/NULL values
                value = row[i] if row[i] is not None else ''
                row_dict[col_name] = value
            data_dicts.append(row_dict)

        # Write to CSV
        with open(output_file, 'w', newline='', encoding='utf-8') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=column_names)
            writer.writeheader()
            writer.writerows(data_dicts)

        print(f"    ✓ Exported to local file: {os.path.basename(output_file)}")
        return True

    except Exception as e:
        print(f"    ✗ Error exporting to CSV: {e}")
        return False


def get_month_ranges(start_date_str, end_date_str):
    """Generate list of (month_start, month_end, month_label) tuples for the date range"""
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d')

    month_ranges = []

    for dt in rrule(MONTHLY, dtstart=start_date, until=end_date):
        # First day of month
        month_start = dt.replace(day=1)

        # Last day of month
        if month_start.month == 12:
            month_end = month_start.replace(year=month_start.year + 1, month=1, day=1) - relativedelta(days=1)
        else:
            month_end = month_start.replace(month=month_start.month + 1, day=1) - relativedelta(days=1)

        # Adjust to actual date range
        actual_start = max(month_start, start_date)
        actual_end = min(month_end, end_date)

        # Month label for filename (e.g., "2026_02" for February 2026)
        month_label = dt.strftime('%Y_%m')

        month_ranges.append((
            actual_start.strftime('%Y-%m-%d'),
            actual_end.strftime('%Y-%m-%d'),
            month_label
        ))

    return month_ranges


def process_table(conn, table_config, start_date, end_date, export_dir, filename_format, database_name):
    """Process a single table: query data and export to CSV"""
    schema = table_config['schema']
    table = table_config['table']
    date_column = table_config['date_column']
    additional_filters = table_config.get('additional_filters', '')
    description = table_config.get('description', '')
    join_config = table_config.get('join_config', None)

    try:
        table_start_time = datetime.now()

        print(f"\n{'='*60}")
        if join_config:
            base_table = join_config.get('base_table', 'messages')
            join_tables = join_config.get('join_tables', [])
            print(f"Query: {schema}.{base_table} with JOINs")
            print(f"Joined tables: {', '.join([jt['table'] for jt in join_tables])}")
        else:
            print(f"Table: {schema}.{table}")

        if description:
            print(f"Description: {description}")
        print(f"Date column: {date_column}")
        print(f"Date range: {start_date} to {end_date}")
        if additional_filters:
            print(f"Filters: {additional_filters}")
        print(f"{'='*60}")

        # Build query
        query, params = build_query(schema, table, date_column, start_date, end_date, additional_filters, join_config)

        # Execute query
        print(f"  Executing query...")
        column_names, rows, row_count = execute_query_and_get_data(conn, query, params)
        print(f"  ✓ Retrieved {row_count:,} rows")

        # Generate output filename
        filename = filename_format.format(
            database=database_name,
            schema=schema,
            table=table,
            start_date=start_date,
            end_date=end_date
        )
        output_file = os.path.join(export_dir, filename)

        # Export to CSV
        print(f"  Exporting to CSV...")
        success = export_to_csv(rows, column_names, output_file)

        table_end_time = datetime.now()
        duration = table_end_time - table_start_time
        print(f"  Duration: {duration}")

        return row_count if success else 0, success

    except Exception as e:
        print(f"  ✗ Failed to process table {schema}.{table}: {e}")
        import traceback
        traceback.print_exc()
        return 0, False


def process_table_by_month(conn, table_config, month_start, month_end, month_label, export_dir, database_name, s3_config):
    """Process a single table for one month, export to CSV, upload to S3, and delete local file"""
    schema = table_config['schema']
    table = table_config['table']
    date_column = table_config['date_column']
    additional_filters = table_config.get('additional_filters', '')
    join_config = table_config.get('join_config', None)

    try:
        # Build query
        query, params = build_query(schema, table, date_column, month_start, month_end, additional_filters, join_config)

        # Execute query
        column_names, rows, row_count = execute_query_and_get_data(conn, query, params)

        if row_count == 0:
            print(f"    No data for {month_label}")
            return 0, False

        # Generate output filename: database_table_month_year.csv
        # Remove "messages_with_" prefix from table name if present
        clean_table_name = table.replace('messages_with_', '')
        filename = f"{database_name}_{clean_table_name}_{month_label}.csv"
        output_file = os.path.join(export_dir, filename)

        # Export to CSV
        success = export_to_csv(rows, column_names, output_file)

        if not success:
            print(f"    ✗ Failed to export {month_label}")
            return 0, False

        # Upload to S3 and delete local file
        if s3_config and s3_config.get('enabled', False):
            s3_bucket = s3_config['bucket']
            s3_prefix = s3_config.get('prefix', '')
            s3_key = f"{s3_prefix}{filename}".lstrip('/')

            s3_success = upload_to_s3(output_file, s3_bucket, s3_key)

            if s3_success:
                print(f"    {month_label}: {row_count:,} rows → s3://{s3_bucket}/{s3_key}")
            else:
                print(f"    {month_label}: {row_count:,} rows → {filename} (S3 upload failed, local file kept)")
                success = False
        else:
            print(f"    {month_label}: {row_count:,} rows → {filename}")

        return row_count if success else 0, success

    except Exception as e:
        print(f"    ✗ Error processing {month_label}: {e}")
        return 0, False


def validate_config(config):
    """Validate configuration has all required fields"""
    required_fields = ['databases', 'timeframe', 'tables', 'export_directory']

    for field in required_fields:
        if field not in config:
            print(f"✗ Missing required field in config: {field}")
            return False

    if not config['databases']:
        print(f"✗ No databases defined in configuration")
        return False

    if not config['tables']:
        print(f"✗ No tables defined in configuration")
        return False

    # Validate each database config
    db_required = ['name', 'host', 'port', 'database', 'user', 'password']
    for db_config in config['databases']:
        for field in db_required:
            if field not in db_config:
                print(f"✗ Missing required database field: {field}")
                return False

    return True


def main():
    """Main function"""
    # Parse command-line arguments
    parser = argparse.ArgumentParser(
        description='Retrieve data from PostgreSQL tables with timeframe filtering and export to CSV'
    )
    parser.add_argument('--config', required=True, help='Path to configuration JSON file')
    parser.add_argument('--start-date', help='Start date (YYYY-MM-DD) - overrides config file')
    parser.add_argument('--end-date', help='End date (YYYY-MM-DD) - overrides config file')
    parser.add_argument('--output-dir', help='Output directory - overrides config file')

    args = parser.parse_args()

    # Record start time
    start_time = datetime.now()

    # Set up logging
    timestamp = start_time.strftime("%Y%m%d_%H%M%S")
    log_file = os.path.join(os.getcwd(), f"data_retrieval_{timestamp}.log")
    logger = Logger(log_file)
    sys.stdout = logger
    sys.stderr = logger

    print("=" * 80)
    print("PostgreSQL Data Retrieval with Timeframe Filtering")
    print("=" * 80)
    print(f"Start time: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Log file: {log_file}")
    print("=" * 80)

    try:
        # Load configuration
        print("\nLoading configuration...")
        config = load_config(args.config)

        if not config:
            print("✗ Failed to load configuration. Exiting.")
            logger.close()
            return

        # Validate configuration
        if not validate_config(config):
            print("✗ Invalid configuration. Exiting.")
            logger.close()
            return

        # Get timeframe - command-line overrides config
        start_date = args.start_date if args.start_date else config['timeframe']['start_date']
        end_date = args.end_date if args.end_date else config['timeframe']['end_date']

        # Get export directory - command-line overrides config
        export_dir = args.output_dir if args.output_dir else config['export_directory']

        # Ensure export directory exists
        if not os.path.exists(export_dir):
            os.makedirs(export_dir)
            print(f"✓ Created export directory: {export_dir}")

        # Get month ranges
        month_ranges = get_month_ranges(start_date, end_date)

        # Get S3 configuration
        s3_config = config.get('s3', {})
        s3_enabled = s3_config.get('enabled', False)

        print(f"\nConfiguration:")
        print(f"  Databases: {len(config['databases'])}")
        print(f"  Timeframe: {start_date} to {end_date}")
        print(f"  Months to process: {len(month_ranges)}")
        print(f"  Export directory: {export_dir}")
        print(f"  Tables per database: {len(config['tables'])}")
        if s3_enabled:
            print(f"  S3 Upload: ENABLED")
            print(f"  S3 Bucket: {s3_config.get('bucket', 'N/A')}")
            print(f"  S3 Prefix: {s3_config.get('prefix', 'N/A')}")
        else:
            print(f"  S3 Upload: DISABLED")

        # Global counters
        total_databases = len(config['databases'])
        total_tables_per_db = len(config['tables'])
        total_files_exported = 0
        total_rows_all = 0
        successful_exports = 0
        failed_exports = 0

        # Process each database
        for db_idx, db_config in enumerate(config['databases'], 1):
            database_name = db_config['name']

            print(f"\n" + "=" * 80)
            print(f"DATABASE {db_idx}/{total_databases}: {database_name}")
            print("=" * 80)
            print(f"Host: {db_config['host']}")
            print(f"Database: {db_config['database']}")

            try:
                # Connect to database
                print(f"\nConnecting to {database_name}...")
                conn = get_db_connection(db_config)

                # Process each table
                for table_idx, table_config in enumerate(config['tables'], 1):
                    table_name = table_config['table']

                    print(f"\n{'─'*60}")
                    print(f"Table {table_idx}/{total_tables_per_db}: {table_name}")
                    if table_config.get('description'):
                        print(f"  {table_config['description']}")
                    print(f"{'─'*60}")

                    # Process each month
                    table_total_rows = 0
                    for month_start, month_end, month_label in month_ranges:
                        row_count, success = process_table_by_month(
                            conn,
                            table_config,
                            month_start,
                            month_end,
                            month_label,
                            export_dir,
                            database_name,
                            s3_config
                        )

                        table_total_rows += row_count
                        total_rows_all += row_count

                        if success:
                            successful_exports += 1
                            total_files_exported += 1
                        elif row_count == 0:
                            # No data for this month - not counted as failure
                            pass
                        else:
                            failed_exports += 1

                    print(f"  Total rows for {table_name}: {table_total_rows:,}")

                # Close connection
                conn.close()
                print(f"\n✓ Closed connection to {database_name}")

            except Exception as e:
                print(f"\n✗ Error processing database {database_name}: {e}")
                import traceback
                traceback.print_exc()

        # Print overall summary
        print(f"\n" + "=" * 80)
        print("OVERALL SUMMARY")
        print("=" * 80)
        print(f"Timeframe: {start_date} to {end_date}")
        print(f"Months processed: {len(month_ranges)}")
        print(f"Export directory: {export_dir}")
        print(f"\nDatabases processed: {total_databases}")
        print(f"Tables per database: {total_tables_per_db}")
        print(f"Total possible files: {total_databases * total_tables_per_db * len(month_ranges)}")
        print(f"\nFiles exported: {total_files_exported}")
        print(f"  Successful: {successful_exports}")
        print(f"  Failed: {failed_exports}")
        print(f"  No data: {(total_databases * total_tables_per_db * len(month_ranges)) - successful_exports - failed_exports}")
        print(f"\nTotal rows retrieved: {total_rows_all:,}")
        print("=" * 80)

    except Exception as e:
        print(f"\n✗ ERROR: {e}")
        import traceback
        traceback.print_exc()

    # Calculate and display duration
    end_time = datetime.now()
    duration = end_time - start_time

    print(f"\nStart time: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"End time: {end_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Total duration: {duration}")
    print(f"Log file saved to: {log_file}")

    # Close logger
    logger.close()


if __name__ == "__main__":
    main()
