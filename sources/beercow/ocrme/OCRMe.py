import sqlite3
import csv


def strtoll(ptr, base):
    try:
        stripped_ptr = ptr.strip()
        result = int(stripped_ptr, base)

        if result < -(2**63):
            raise OverflowError("Underflow: Value too small for long long")
        elif result >= 2**63:
            raise OverflowError("Overflow: Value too large for long long")

        return result
    except ValueError:
        return 0
    except OverflowError as e:
        if "Underflow" in str(e):
            return -(2**63)
        elif "Overflow" in str(e):
            return (2**63) - 1


def column_exists(cursor, table_name, column_name):
    # Check if a column exists in the given table
    cursor.execute(f'PRAGMA table_info("{table_name}")')
    columns = cursor.fetchall()
    for col in columns:
        if col[1] == column_name:  # col[1] is the column name
            return True
    return False


def export_table_to_csv(db_path):
    print(db_path)
    try:
        conn = sqlite3.connect(f'file:/{db_path}?mode=ro', uri=True)
        conn.create_function("strtoll", 2, strtoll, deterministic=True)
        cursor = conn.cursor()

        # Find tables matching a pattern
        cursor.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE '%rows'")
        tables = cursor.fetchall()

        for table in tables:
            table_name = table[0]

            # Check if the table contains the column 'MediaServiceOCR'
            if column_exists(cursor, table_name, "MediaServiceOCR"):
                print(f"Table '{table_name}' contains the column 'MediaServiceOCR'. Exporting...")

                # Fetch all data from the table
                cursor.execute(f'SELECT * FROM "{table_name}"')
                rows = cursor.fetchall()
                column_names = [description[0] for description in cursor.description]  # Get column names

                # Write data to CSV
                with open(f"{table_name}.csv", mode="w", newline="", encoding="utf-8") as file:
                    writer = csv.writer(file)
                    writer.writerow(column_names)  # Write headers
                    writer.writerows(rows)  # Write rows

                print(f"Table '{table_name}' has been exported to '{table_name}.csv' successfully.")
            else:
                print(f"Table '{table_name}' does not contain the column 'MediaServiceOCR'. Skipping export.")

    except sqlite3.Error as e:
        print(f"An error occurred: {e}")
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    db_path = input("Enter full path to Microsoft.ListSync.db: ").strip()
    export_table_to_csv(db_path)
