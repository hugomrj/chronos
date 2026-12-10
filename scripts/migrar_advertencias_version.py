#!/usr/bin/env python3
"""Agrega horario_version.advertencias para guardar avisos de generación."""
import os

import psycopg2
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).resolve().parent.parent / '.env', override=True)


def main():
    conn = psycopg2.connect(
        dbname=os.getenv('DB_NAME', 'chronos_db'),
        user=os.getenv('DB_USER', 'postgres'),
        password=os.getenv('DB_PASS', ''),
        host=os.getenv('DB_HOST', 'localhost'),
        port=os.getenv('DB_PORT', '5432'),
    )
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(
        "ALTER TABLE horario_version "
        "ADD COLUMN IF NOT EXISTS advertencias jsonb NOT NULL DEFAULT '[]'::jsonb")
    print('Columna horario_version.advertencias lista.')
    cur.close()
    conn.close()


if __name__ == '__main__':
    main()
