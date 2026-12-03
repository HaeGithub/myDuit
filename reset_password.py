"""Simple CLI tool to reset a user's password safely using Werkzeug hashing."""

import getpass
import sys

from werkzeug.security import generate_password_hash

from db import get_db


def main():
    username = input("Enter username to reset password for: ").strip()
    if not username:
        print("Username cannot be empty.")
        sys.exit(1)

    new_password = getpass.getpass("Enter new password (min 8 characters): ")
    if len(new_password) < 8:
        print("Password must be at least 8 characters.")
        sys.exit(1)

    confirm = getpass.getpass("Confirm new password: ")
    if new_password != confirm:
        print("Passwords do not match.")
        sys.exit(1)

    password_hash = generate_password_hash(new_password)

    with get_db() as cur:
        cur.execute(
            "UPDATE users SET password_hash = %s WHERE username = %s RETURNING user_id",
            (password_hash, username),
        )
        updated = cur.fetchone()

    if not updated:
        print(f"No user found with username '{username}'.")
        sys.exit(1)

    print(f"Password updated cleanly for '{username}'.")


if __name__ == "__main__":
    main()
