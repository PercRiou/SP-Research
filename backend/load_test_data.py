#!/usr/bin/env python3
"""
Load test data into the database
"""
import sys
from pathlib import Path

try:
    import mysql.connector
except ImportError:
    print("Installing mysql-connector-python...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "mysql-connector-python", "-q"])
    import mysql.connector

def load_test_data():
    """Load test data from SQL file"""
    sql_file = Path(__file__).parent / 'test_data' / 'seed_test_data.sql'
    
    if not sql_file.exists():
        print(f"❌ SQL file not found: {sql_file}")
        sys.exit(1)
    
    try:
        # Read SQL file
        sql_content = sql_file.read_text()
        
        # Connect to database
        print("Connecting to database...")
        conn = mysql.connector.connect(
            host='localhost',
            user='root',
            password='password',
            database='scheduling_system'
        )
        cursor = conn.cursor()
        
        # Execute statements
        print("Loading test data...")
        statement_count = 0
        for statement in sql_content.split(';'):
            stmt = statement.strip()
            if stmt and not stmt.startswith('--'):
                try:
                    cursor.execute(stmt)
                    statement_count += 1
                except Exception as e:
                    print(f"⚠️  Warning: {e}")
                    continue
        
        conn.commit()
        cursor.close()
        conn.close()
        
        print(f"✅ Test data loaded successfully ({statement_count} statements)")
        return True
        
    except mysql.connector.Error as err:
        if err.errno == 2003:
            print("❌ Cannot connect to MySQL. Make sure MySQL is running on localhost:3306")
        elif err.errno == 1045:
            print("❌ MySQL authentication failed. Check username/password")
        else:
            print(f"❌ MySQL Error: {err}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == '__main__':
    load_test_data()
